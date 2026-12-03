import re
from dataclasses import dataclass

import phpserialize

from wpcompare.dbdiff import EXTRA_IGNORED, NATURAL_KEYS, _auto_increment_cols
from wpcompare.posts import IGNORED_META, _has_term_tables, acf_field_type

ATTACHMENT_TYPES = {"image", "gallery", "file"}
POST_REF_TYPES = {"post_object", "relationship", "page_link"}
META_TABLES = {"postmeta", "usermeta", "termmeta"}
# live-only rows of these tables carry a foreign id that must point at the staging owner
FOREIGN = {"usermeta": ("user_id", "users"), "termmeta": ("term_id", "terms"), "term_taxonomy": ("term_id", "terms")}


@dataclass
class Op:
    kind: str
    table: str
    row: dict


class IdAllocator:
    """Hands out ids above both dumps' max and holds the run-wide id maps.

    posts: live post ID -> staging ID for every post reserved or brought this run.
    inserted: live post IDs whose rows have been planned for insert.
    ids: (base, live id) -> staging id for users / terms / term_taxonomy rows inserted this run.
    """

    def __init__(self, staging, live):
        self.staging = staging
        self.dumps = (staging, live)
        self.last = {}
        self.posts = {}
        self.inserted = set()
        self.ids = {}

    def reserve_posts(self, post_ids):
        """Fix staging ids up front for every live post the run brings (not use-live posts)."""
        for pid in post_ids:
            if pid not in self.posts:
                free = _one(self.staging, "posts", {"ID": pid}) is None
                self.posts[pid] = pid if free else self.next("posts", "ID")

    def unbrought_reserved(self):
        """Live IDs reserved but never inserted; references to them would dangle."""
        return [pid for pid in self.posts if pid not in self.inserted]

    def next(self, base, col):
        key = (base, col)
        if key not in self.last:
            self.last[key] = max([d.max_id(base, col) for d in self.dumps if base in d.tables] or [0])
        self.last[key] += 1
        return str(self.last[key])


def _strip_auto(dump, base, row):
    table = dump.tables[base]
    drop = set(_auto_increment_cols(table) or table.pk)
    return {k: v for k, v in row.items() if k not in drop}


def _one(dump, base, where):
    if base not in dump.tables:
        return None
    rows = dump.find(base, where)
    return rows[0] if rows else None


def _ref_kind(live, post_id, meta_key, acf_fields=None):
    if meta_key == "_thumbnail_id":
        return "attachment"
    if meta_key.startswith("_"):
        return None
    t = acf_field_type(live, post_id, meta_key, acf_fields)
    if t in ATTACHMENT_TYPES:
        return "attachment"
    return "post" if t in POST_REF_TYPES else None


def _parse_ids(value):
    """Return (ids, data) for a single id or a serialized array; data is None for a single id.

    Raises ValueError when a serialized value does not survive a byte-identical redump.
    """
    if value is None or not value.strip():
        return [], None
    if value.isdigit():
        return [value], None
    if not value.startswith("a:"):
        return [], None
    raw = value.encode("utf-8", "surrogateescape")
    try:
        data = phpserialize.loads(raw, decode_strings=False)
    except Exception:
        raise ValueError(value)
    if phpserialize.dumps(data) != raw:
        raise ValueError(value)
    ids = [v.decode() for v in data.values() if isinstance(v, bytes) and v.isdigit()]
    return ids, data


def _remap(value, id_map):
    ids, data = _parse_ids(value)
    if data is None:
        return id_map.get(value, value) if ids else value
    for k, v in data.items():
        if isinstance(v, bytes) and v.decode() in id_map:
            data[k] = id_map[v.decode()].encode()
    return phpserialize.dumps(data).decode("utf-8", "surrogateescape")


def _on_staging(staging, live_row):
    s = _one(staging, "posts", {"ID": live_row["ID"]}) if live_row else None
    return s is not None and s["post_type"] == live_row["post_type"]


def _suspect_id(staging, live, value, refs):
    """True when value is a bare live post ID that is remapped this run or missing on staging."""
    if not (value and value.isdigit() and value != "0"):
        return False
    if value in refs:
        return refs[value] != value
    row = _one(live, "posts", {"ID": value})
    return row is not None and not _on_staging(staging, row)


def _author(staging, live, alloc, live_author):
    if ("users", live_author) in alloc.ids:
        return alloc.ids[("users", live_author)], None
    user = _one(live, "users", {"ID": live_author})
    login = user["user_login"] if user else None
    if login:
        s = _one(staging, "users", {"user_login": login})
        if s:
            return s["ID"], None
    admin = None
    if "usermeta" in staging.tables:
        admin = staging.conn.execute(
            "SELECT user_id FROM usermeta WHERE meta_key = ? AND meta_value LIKE '%administrator%' "
            "ORDER BY CAST(user_id AS INTEGER) LIMIT 1",
            (staging.prefix + "capabilities",),
        ).fetchone()
    new = admin[0] if admin else "0"
    who = login or "user ID %s" % live_author
    return new, "author %s not on staging, assigned to user ID %s" % (who, new)


def _staging_tt(staging, taxonomy, slug):
    r = staging.conn.execute(
        "SELECT tt.term_taxonomy_id FROM term_taxonomy tt JOIN terms t ON t.term_id = tt.term_id "
        "WHERE tt.taxonomy = ? AND t.slug = ?",
        (taxonomy, slug),
    ).fetchone()
    return r[0] if r else None


def _term_ops(staging, live, live_pid, new_pid, rewrite, alloc, notes):
    ops = []
    if not (_has_term_tables(staging) and _has_term_tables(live)):
        return ops
    for rel in live.find("term_relationships", {"object_id": live_pid}):
        tt = _one(live, "term_taxonomy", {"term_taxonomy_id": rel["term_taxonomy_id"]})
        term = _one(live, "terms", {"term_id": tt["term_id"]}) if tt else None
        if term is None:
            notes.append("term_taxonomy_id %s missing on live, skipped" % rel["term_taxonomy_id"])
            continue
        key = (tt["taxonomy"], term["slug"])
        # a live term_taxonomy id stands for one (taxonomy, slug), so alloc.ids also covers rows plan_row_live inserted
        tt_id = alloc.ids.get(("term_taxonomy", tt["term_taxonomy_id"])) or _staging_tt(staging, *key)
        if tt_id is None:
            term_id = alloc.ids.get(("terms", term["term_id"]))
            if term_id is None:
                term_id = alloc.next("terms", "term_id")
                ops.append(Op("insert", "terms", {**rewrite(term, ("terms", term["term_id"])), "term_id": term_id}))
                alloc.ids[("terms", term["term_id"])] = term_id
            tt_id = alloc.next("term_taxonomy", "term_taxonomy_id")
            tt_row = {**rewrite(tt, ("term_taxonomy", tt["term_taxonomy_id"])),
                      "term_taxonomy_id": tt_id, "term_id": term_id}
            tt_row.update({c: "0" for c in ("parent", "count") if c in tt_row})
            ops.append(Op("insert", "term_taxonomy", tt_row))
            alloc.ids[("term_taxonomy", tt["term_taxonomy_id"])] = tt_id
            notes.append("created term %s/%s (term_id %s)" % (key[0], key[1], term_id))
        ops.append(Op("insert", "term_relationships", {**rel, "object_id": new_pid, "term_taxonomy_id": tt_id}))
    return ops


def _plan_posts(staging, live, post_id, keep_main, rewrite, alloc, acf_fields=None):
    main = _one(live, "posts", {"ID": post_id})
    if main is None:
        raise ValueError("post %s not on live" % post_id)
    if post_id in alloc.inserted:
        note = "%s %s: live ID %s already brought in this run, skipped" % (main["post_type"], main["post_title"], post_id)
        return [], [note], {}
    if keep_main:
        if alloc.posts.get(post_id, post_id) != post_id:
            raise ValueError("post %s was reserved for bringing, cannot use live" % post_id)
        alloc.posts[post_id] = post_id
    notes = []
    brought = [main]

    def meta_of(pid):
        return live.find("postmeta", {"post_id": pid}) if "postmeta" in live.tables else []

    for m in meta_of(post_id):
        if _ref_kind(live, post_id, m["meta_key"], acf_fields) != "attachment":
            continue
        try:
            ids, _ = _parse_ids(m["meta_value"])
        except ValueError:
            continue
        for t in ids:
            row = _one(live, "posts", {"ID": t})
            known = t in alloc.inserted or any(b["ID"] == t for b in brought)
            if row and row["post_type"] == "attachment" and not known and not _on_staging(staging, row):
                brought.append(row)
    metas = {p["ID"]: meta_of(p["ID"]) for p in brought}

    alloc.reserve_posts([p["ID"] for p in brought])
    alloc.inserted.update(p["ID"] for p in brought)
    id_map = {p["ID"]: alloc.posts[p["ID"]] for p in brought}
    for p in brought:
        if id_map[p["ID"]] != p["ID"]:
            notes.append("%s %s: live ID %s -> staging ID %s" % (p["post_type"], p["post_title"], p["ID"], id_map[p["ID"]]))
    refs = alloc.posts

    ops = []
    for p in brought:
        old, new = p["ID"], id_map[p["ID"]]
        row = {**rewrite(p, ("posts", old)), "ID": new}
        label = "%s %s" % (p["post_type"], p["post_title"])
        if "post_author" in row:
            row["post_author"], note = _author(staging, live, alloc, p["post_author"])
            if note:
                notes.append("%s: %s" % (label, note))
        parent = row.get("post_parent")
        if parent and parent != "0":
            if parent in refs:
                row["post_parent"] = refs[parent]
            elif not _on_staging(staging, _one(live, "posts", {"ID": parent})):
                row["post_parent"] = "0"
                notes.append("%s: parent ID %s not on staging, set to 0" % (label, parent))
        ops.append(Op("insert", "posts", row))
        for m in metas[old]:
            where = ("postmeta", "%s/%s" % (old, m["meta_key"]))
            mrow = {**_strip_auto(live, "postmeta", rewrite(m, where)), "post_id": new}
            kind = _ref_kind(live, old, m["meta_key"], acf_fields)
            if kind:
                try:
                    ids, _ = _parse_ids(mrow["meta_value"])
                    mrow["meta_value"] = _remap(mrow["meta_value"], refs)
                except ValueError:
                    ids = []
                    notes.append("%s: %s is not a plain serialized id list, left unchanged" % (label, m["meta_key"]))
                for t in ids:
                    if t not in refs and not _on_staging(staging, _one(live, "posts", {"ID": t})):
                        notes.append("%s: %s references post ID %s, not on staging" % (label, m["meta_key"], t))
            elif (m["meta_key"] not in IGNORED_META and _suspect_id(staging, live, m["meta_value"], refs)
                  and (m["meta_key"].startswith("_") or acf_field_type(live, old, m["meta_key"], acf_fields) is None)):
                notes.append("%s: meta %s = %s may reference post %s; check by hand"
                             % (label, m["meta_key"], m["meta_value"], m["meta_value"]))
            if m["meta_key"] == "_wp_attached_file" and m["meta_value"]:
                notes.append("upload required: wp-content/uploads/%s" % m["meta_value"])
            ops.append(Op("insert", "postmeta", mrow))
        ops += _term_ops(staging, live, old, new, rewrite, alloc, notes)

    for old, new in refs.items():
        if old == new:
            continue
        pattern = re.compile(r"(?<![0-9])%s(?![0-9])" % old)
        for p in brought:
            if pattern.search(p.get("post_content") or ""):
                notes.append("%s %s: post_content mentions remapped ID %s (now %s), check manually"
                             % (p["post_type"], p["post_title"], old, new))
    return ops, notes, id_map


def plan_bring(staging, live, post_id, rewrite, alloc, acf_fields=None):
    return _plan_posts(staging, live, post_id, False, rewrite, alloc, acf_fields)


def plan_use_live(staging, live, post_id, rewrite, alloc, acf_fields=None):
    if not _on_staging(staging, _one(live, "posts", {"ID": post_id})):
        raise ValueError("post %s is not the same post type on both sides, use plan_bring" % post_id)
    if post_id in alloc.inserted:
        return [], ["post %s: already planned in this run, use live skipped" % post_id]
    deletes = [Op("delete", "posts", {"ID": post_id})]
    for base, col in (("postmeta", "post_id"), ("term_relationships", "object_id")):
        if base in staging.tables:
            deletes.append(Op("delete", base, {col: post_id}))
    ops, notes, _ = _plan_posts(staging, live, post_id, True, rewrite, alloc, acf_fields)
    return deletes + ops, notes


def _staging_owner(staging, live, base, live_id, id_map):
    """Map a live user/term id to the staging id of the same user_login / (slug, taxonomy)."""
    if (base, live_id) in id_map:
        return id_map[(base, live_id)], live_id
    if base == "users":
        user = _one(live, "users", {"ID": live_id})
        s = _one(staging, "users", {"user_login": user["user_login"]}) if user else None
        return (s["ID"] if s else None), (user["user_login"] if user else live_id)
    sql = ("SELECT t.term_id, t.slug, tt.taxonomy FROM terms t JOIN term_taxonomy tt ON tt.term_id = t.term_id "
           "WHERE t.slug = ? AND tt.taxonomy = ?")
    term = _one(live, "terms", {"term_id": live_id})
    tt = _one(live, "term_taxonomy", {"term_id": live_id})
    if not (term and tt and _has_term_tables(staging)):
        return None, live_id
    r = staging.conn.execute(sql, (term["slug"], tt["taxonomy"])).fetchone()
    return (r[0] if r else None), "%s/%s" % (tt["taxonomy"], term["slug"])


def _comment_refs(diff, row, staging, live, alloc, known, notes):
    """Point a live-only comment / commentmeta row at staging ids; False when it has nothing to attach to."""
    label = "%s %s" % (diff.table, "/".join(map(str, diff.key)))
    if diff.table == "commentmeta":
        cid = row.get("comment_id")
        if ("comments", cid) in known:
            row["comment_id"] = known[("comments", cid)]
        elif _one(staging, "comments", {"comment_ID": cid}) is None:
            notes.append("%s: comment %s not on staging and not brought, skipped" % (label, cid))
            return False
        return True
    pid = row.get("comment_post_ID")
    if pid in alloc.posts and pid in alloc.inserted:
        row["comment_post_ID"] = alloc.posts[pid]
    elif pid and pid != "0":
        post = _one(live, "posts", {"ID": pid})
        if not _on_staging(staging, post):
            name = "%s (live ID %s)" % (post["post_title"], pid) if post else "live ID %s" % pid
            notes.append("%s: post %s is not on staging and not brought, skipped" % (label, name))
            return False
    uid = row.get("user_id")
    if uid and uid != "0":
        new, who = _staging_owner(staging, live, "users", uid, known)
        if new is None:
            new = "0"
            notes.append("%s: user %s not on staging, user_id set to 0" % (label, who))
        row["user_id"] = new
    parent = row.get("comment_parent")
    if parent and parent != "0":
        row["comment_parent"] = known.get(("comments", parent), parent)
    return True


def plan_row_live(diff, staging, live, alloc, id_map):
    base = diff.table
    table = staging.tables.get(base) or live.tables[base]
    pk = table.pk
    notes = []
    known = {**alloc.ids, **id_map}
    if diff.status == "changed":
        where = {c: diff.staging[c] for c in pk} if pk else diff.staging
        keep = pk + (EXTRA_IGNORED.get(base, []) if base in NATURAL_KEYS else [])
        row = {**diff.live, **{c: diff.staging[c] for c in keep if c in diff.staging}}
        return [Op("delete", base, where), Op("insert", base, row)], notes
    if diff.status != "live_only":
        return [], notes

    row = dict(diff.live)
    if base in FOREIGN:
        col, owner = FOREIGN[base]
        new, who = _staging_owner(staging, live, owner, row[col], known)
        if new is None:
            notes.append("%s %s: %s %s not on staging, skipped" % (base, diff.key, owner, who))
            return [], notes
        row[col] = new
    if base == "term_taxonomy" and row.get("parent") not in (None, "", "0"):
        new, who = _staging_owner(staging, live, "terms", row["parent"], known)
        if new is None:
            notes.append("%s %s: parent term %s not on staging, set to 0" % (base, diff.key, who))
        row["parent"] = new or "0"
    if base in ("comments", "commentmeta") and not _comment_refs(diff, row, staging, live, alloc, known, notes):
        return [], notes
    if base in META_TABLES:
        return [Op("insert", base, _strip_auto(live, base, row))], notes
    if len(pk) == 1:
        # shortcut: other id columns (plugin foreign keys) are copied as-is, map them if they matter
        old = row[pk[0]]
        if (base, old) in known:
            id_map[(base, old)] = known[(base, old)]
            notes.append("%s %s: already inserted in this run, skipped" % (base, "/".join(map(str, diff.key))))
            return [], notes
        new = old
        if base in staging.tables and _one(staging, base, {pk[0]: old}) is not None:
            new = alloc.next(base, pk[0])
            notes.append("%s %s: live ID %s -> staging ID %s" % (base, "/".join(map(str, diff.key)), old, new))
        row[pk[0]] = new
        id_map[(base, old)] = alloc.ids[(base, old)] = new
    return [Op("insert", base, row)], notes
