import hashlib
import json
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

import phpserialize

COMPARED_FIELDS = ["post_title", "post_content", "post_excerpt", "post_status", "post_name", "post_parent", "menu_order"]
MODIFIED_FIELDS = ["post_modified", "post_modified_gmt"]
IGNORED_META = ("_edit_lock", "_edit_last")


@dataclass
class PostSummary:
    id: str
    post_type: str
    title: str
    status: str
    state: str
    noise: bool


def _digest(row, cols):
    return hashlib.md5(repr([row.get(c) for c in cols]).encode("utf-8", "surrogatepass")).digest()


def _posts(dump, rewrite=None):
    """post_id -> light summary; full rows (post_content) are not kept."""
    out = {}
    if "posts" in dump.tables:
        for r in dump.rows("posts"):
            if rewrite:
                r = rewrite(r, ("posts", r["ID"]))
            out[r["ID"]] = {
                "ID": r["ID"], "post_type": r["post_type"], "post_title": r["post_title"],
                "post_status": r["post_status"],
                "fields": _digest(r, COMPARED_FIELDS), "modified": _digest(r, MODIFIED_FIELDS),
            }
    return out


def _meta_items(rows, rewrite=None):
    """Yield ((meta_key, occurrence), value) for non-ignored meta rows of one post, in order."""
    seen = {}
    for r in rows:
        key = r["meta_key"]
        if key in IGNORED_META:
            continue
        value = r["meta_value"]
        if rewrite:
            value = rewrite({"v": value}, ("postmeta", "%s/%s" % (r["post_id"], key)))["v"]
        n = seen.get(key, 0)
        seen[key] = n + 1
        yield (key, n), value


def _meta_signatures(dump, rewrite=None):
    """post_id -> digest of its comparable meta, streamed once over postmeta."""
    sigs = {}
    if "postmeta" not in dump.tables:
        return sigs
    cur = dump.conn.execute("SELECT post_id, meta_key, meta_value FROM postmeta ORDER BY post_id, _ord")
    for post_id, rows in groupby(cur, key=lambda r: r["post_id"]):
        h = hashlib.md5()
        empty = True
        for item in sorted(_meta_items(rows, rewrite)):
            h.update(repr(item).encode("utf-8", "surrogatepass"))
            empty = False
        if not empty:
            sigs[post_id] = h.digest()
    return sigs


def _term_sql():
    return (
        "SELECT tr.object_id AS object_id, tt.taxonomy AS taxonomy, t.slug AS slug "
        "FROM term_relationships tr "
        "JOIN term_taxonomy tt ON tt.term_taxonomy_id = tr.term_taxonomy_id "
        "JOIN terms t ON t.term_id = tt.term_id"
    )


def _has_term_tables(dump):
    return all(t in dump.tables for t in ("term_relationships", "term_taxonomy", "terms"))


def _term_sets(dump):
    out = {}
    if _has_term_tables(dump):
        for r in dump.conn.execute(_term_sql()):
            out.setdefault(r["object_id"], set()).add((r["taxonomy"], r["slug"]))
    return out


def _post_terms(dump, post_id):
    """taxonomy -> comma-joined sorted slugs for one post."""
    if not _has_term_tables(dump):
        return {}
    by_tax = {}
    for r in dump.conn.execute(_term_sql() + " WHERE tr.object_id = ?", (post_id,)):
        by_tax.setdefault(r["taxonomy"], []).append(r["slug"])
    return {k: ",".join(sorted(v)) for k, v in by_tax.items()}


def _post_meta(dump, post_id, rewrite=None):
    if "postmeta" not in dump.tables:
        return {}
    return dict(_meta_items(dump.find("postmeta", {"post_id": post_id}), rewrite))


def _summary(row, state, noise=False):
    return PostSummary(row["ID"], row["post_type"], row["post_title"], row["post_status"], state, noise or row["post_type"] == "revision")


def list_posts(staging, live, rewrite):
    s_posts = _posts(staging)
    l_posts = _posts(live, rewrite)
    s_meta = _meta_signatures(staging)
    l_meta = _meta_signatures(live, rewrite)
    s_terms = _term_sets(staging)
    l_terms = _term_sets(live)

    out = []
    for pid in sorted(set(s_posts) | set(l_posts), key=lambda x: (int(x) if x.isdigit() else 0, x)):
        s, l = s_posts.get(pid), l_posts.get(pid)
        if s and l and s["post_type"] != l["post_type"]:
            out.append(_summary(s, "collision"))
            out.append(_summary(l, "collision"))
        elif s and not l:
            out.append(_summary(s, "staging_only"))
        elif l and not s:
            out.append(_summary(l, "live_only"))
        else:
            changed = (
                s["fields"] != l["fields"]
                or s_meta.get(pid) != l_meta.get(pid)
                or s_terms.get(pid, set()) != l_terms.get(pid, set())
            )
            if changed:
                out.append(_summary(s, "changed"))
            elif s["modified"] != l["modified"]:
                out.append(_summary(s, "changed", noise=True))
    return out


def _walk_acf(fields, out):
    for f in fields if isinstance(fields, list) else []:
        if not isinstance(f, dict) or not f.get("key"):
            continue
        out.setdefault(f["key"], {"label": f.get("label") or f.get("name"), "type": f.get("type")})
        _walk_acf(f.get("sub_fields"), out)
        layouts = f.get("layouts") or []
        for layout in layouts.values() if isinstance(layouts, dict) else layouts:
            if isinstance(layout, dict):
                _walk_acf(layout.get("sub_fields"), out)


def load_acf_json(*theme_dirs):
    """Field key -> {"label", "type"} from each theme's acf-json folder; earlier folders win."""
    out = {}
    for d in theme_dirs:
        for path in sorted(Path(d, "acf-json").glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                _walk_acf(data.get("fields"), out)
    return out


def _acf_field(dump, post_id, meta_key, acf_fields=None):
    """{"label", "type"} of the ACF field behind meta_key: its acf-field post, else its acf-json definition."""
    if "postmeta" not in dump.tables:
        return None
    ref = dump.find("postmeta", {"post_id": post_id, "meta_key": "_" + meta_key})
    if not ref:
        return None
    key = ref[0]["meta_value"]
    found = dump.find("posts", {"post_name": key, "post_type": "acf-field"}) if "posts" in dump.tables else []
    if not found:
        return (acf_fields or {}).get(key)
    try:
        data = phpserialize.loads((found[0]["post_content"] or "").encode("utf-8"), decode_strings=True)
        ftype = data["type"]
    except Exception:
        ftype = None
    return {"label": found[0]["post_title"], "type": ftype}


def acf_label(dump, post_id, meta_key, acf_fields=None):
    field = _acf_field(dump, post_id, meta_key, acf_fields)
    return "%s (%s)" % (field["label"], meta_key) if field else meta_key


def acf_field_type(dump, post_id, meta_key, acf_fields=None):
    field = _acf_field(dump, post_id, meta_key, acf_fields)
    return field["type"] if field else None


def _diff(label, s, l, out):
    if s != l:
        out.append({"label": label, "staging": s, "live": l})


def post_detail(staging, live, post_id, side_type, rewrite, acf_fields=None):
    s = _posts_one(staging, post_id)
    l = _posts_one(live, post_id, rewrite)
    if s and l and s["post_type"] != l["post_type"]:
        if side_type is None:
            raise ValueError("post %s is a type collision, side_type is required" % post_id)
        if s["post_type"] == side_type:
            l = None
        else:
            s = None

    fields = []
    for c in COMPARED_FIELDS:
        _diff(c, s.get(c) if s else None, l.get(c) if l else None, fields)

    s_meta = _post_meta(staging, post_id) if s else {}
    l_meta = _post_meta(live, post_id, rewrite) if l else {}
    meta = []
    for key in list(s_meta) + [k for k in l_meta if k not in s_meta]:
        sv, lv = s_meta.get(key), l_meta.get(key)
        if sv == lv:
            continue
        label = acf_label(live if key not in s_meta else staging, post_id, key[0], acf_fields)
        _diff(label + (" #%d" % key[1] if key[1] else ""), sv, lv, meta)

    s_terms = _post_terms(staging, post_id) if s else {}
    l_terms = _post_terms(live, post_id) if l else {}
    terms = []
    for tax in sorted(set(s_terms) | set(l_terms)):
        _diff(tax, s_terms.get(tax), l_terms.get(tax), terms)
    return {"fields": fields, "meta": meta, "terms": terms}


def _posts_one(dump, post_id, rewrite=None):
    if "posts" not in dump.tables:
        return None
    rows = dump.find("posts", {"ID": post_id})
    if not rows:
        return None
    return rewrite(rows[0]) if rewrite else rows[0]
