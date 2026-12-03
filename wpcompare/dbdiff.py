from dataclasses import dataclass, field
from fnmatch import fnmatchcase

NATURAL_KEYS = {
    "options": ["option_name"],
    "postmeta": ["post_id", "meta_key", "#"],
    "usermeta": ["@user_login", "meta_key", "#"],
    "termmeta": ["@slug", "@taxonomy", "meta_key", "#"],
    "terms": ["slug", "@taxonomy"],
    "term_taxonomy": ["@slug", "taxonomy"],
    "users": ["user_login"],
}
# WordPress core keys named after the table prefix; plugin keys merely starting with it stay as they are
PREFIXED_KEYS = {
    "usermeta": ("meta_key", {"capabilities", "user_level", "user-settings", "user-settings-time",
                              "dashboard_quick_press_last_post_id", "persisted_preferences"}),
    "options": ("option_name", {"user_roles"}),
}
POST_TABLES = {"posts", "postmeta", "term_relationships"}
NOISE_TABLES = [
    "actionscheduler_*", "wfls*", "wf*", "yoast_indexable*", "yoast_seo_links",
    "*_sessions", "wc_sessions", "redirection_logs", "redirection_404",
]
NOISE_OPTIONS = ["_transient_*", "_site_transient_*", "cron", "rewrite_rules"]
# term_id on term_taxonomy is a foreign auto-increment id that drifts between sites
# count changes with post membership and would only add spurious diffs
EXTRA_IGNORED = {
    "term_taxonomy": ["term_id", "count"],
    "usermeta": ["user_id"],
    "termmeta": ["term_id"],
}


@dataclass
class RowDiff:
    table: str
    key: tuple
    status: str
    staging: dict
    live: dict
    changed_cols: list = field(default_factory=list)
    noise: bool = False


def row_ref(table, row):
    """The row's primary key as text, or None for a table without one."""
    return "/".join(str(row[c]) for c in table.pk) if table.pk else None


def _matches(name, patterns):
    return any(fnmatchcase(name, p) for p in patterns)


def _auto_increment_cols(table):
    return [c for c in table.columns if "AUTO_INCREMENT" in _create_line(table, c).upper()]


def _create_line(table, col):
    for line in table.create_sql.splitlines():
        if line.strip().startswith("`%s`" % col):
            return line
    return ""


def _term_maps(dump):
    """term_id -> taxonomy (first row wins), term_id -> slug, user_id -> user_login."""
    tax, slug, login = {}, {}, {}
    if "users" in dump.tables:
        for r in dump.rows("users"):
            login[r["ID"]] = r["user_login"]
    if "term_taxonomy" in dump.tables:
        for r in dump.rows("term_taxonomy"):
            tax.setdefault(r["term_id"], r["taxonomy"])
    if "terms" in dump.tables:
        for r in dump.rows("terms"):
            slug[r["term_id"]] = r["slug"]
    return tax, slug, login


def _keyed(dump, base, rows):
    """Return [(key, row)] in order; rows are the (possibly rewritten) dicts."""
    table = dump.tables[base]
    spec = NATURAL_KEYS.get(base)
    if spec:
        tax, slug, login = _term_maps(dump)
        seen = {}
        out = []
        for r in rows:
            parts = []
            for c in spec:
                if c == "#":
                    base_key = tuple(parts)
                    parts.append(str(seen.get(base_key, 0)))
                    seen[base_key] = seen.get(base_key, 0) + 1
                elif c == "@taxonomy":
                    parts.append(tax.get(r["term_id"]))
                elif c == "@user_login":
                    parts.append(login.get(r["user_id"]))
                elif c == "@slug":
                    parts.append(slug.get(r["term_id"]))
                else:
                    parts.append(r[c])
            out.append((tuple(parts), r))
        return out
    if table.pk:
        return [(tuple(r[c] for c in table.pk), r) for r in rows]
    # shortcut: no pk and no natural key, whole row is the key so only live_only/staging_only show, add a key if needed
    return [(tuple(r.values()), r) for r in rows]


def _ignored_cols(table, base):
    cols = list(EXTRA_IGNORED.get(base, []))
    if base in NATURAL_KEYS:
        # shortcut: dumps without AUTO_INCREMENT in CREATE TABLE fall back to the
        # table's pk, which is the surrogate id for every natural-keyed WP table
        cols += _auto_increment_cols(table) or table.pk
    return cols


def _unprefix(staging, live, base, row):
    """Rename a live <prefix>key (e.g. wpx_capabilities) to the staging prefix so both sides key alike."""
    if base not in PREFIXED_KEYS or staging.prefix == live.prefix:
        return row
    col, names = PREFIXED_KEYS[base]
    value = row.get(col)
    if value and value.startswith(live.prefix) and value[len(live.prefix):] in names:
        row = {**row, col: staging.prefix + value[len(live.prefix):]}
    return row


def diff_table(staging, live, base, rewrite):
    # shortcut: columns referencing other auto-increment ids (e.g. term_taxonomy.parent) are compared as-is
    ref = staging.tables.get(base) or live.tables[base]
    ignored = set(_ignored_cols(ref, base))
    noise_table = _matches(base, NOISE_TABLES)

    s_rows = list(staging.rows(base)) if base in staging.tables else []
    l_rows = []
    if base in live.tables:
        table = live.tables[base]
        l_rows = [_unprefix(staging, live, base, rewrite(r, (base, row_ref(table, r)))) for r in live.rows(base)]
    s_keyed = _keyed(staging, base, s_rows) if s_rows else []
    l_keyed = _keyed(live, base, l_rows) if l_rows else []
    l_map = {}
    for k, r in l_keyed:
        l_map.setdefault(k, []).append(r)

    def is_noise(key, row):
        if noise_table:
            return True
        return base == "options" and _matches(row["option_name"] or "", NOISE_OPTIONS)

    out = []
    for key, s in s_keyed:
        l = l_map[key].pop(0) if l_map.get(key) else None
        if l is None:
            out.append(RowDiff(base, key, "staging_only", s, None, [], is_noise(key, s)))
            continue
        cols = [c for c in {**s, **l} if c not in ignored and s.get(c) != l.get(c)]
        if cols:
            out.append(RowDiff(base, key, "changed", s, l, cols, is_noise(key, s)))
    for key, l in l_keyed:
        if l_map[key] and any(l is x for x in l_map[key]):
            out.append(RowDiff(base, key, "live_only", None, l, [], is_noise(key, l)))
    return out


def diff_all(staging, live, rewrite):
    bases = list(staging.tables) + [b for b in live.tables if b not in staging.tables]
    result = {}
    for base in bases:
        if base in POST_TABLES:
            continue
        rows = diff_table(staging, live, base, rewrite)
        if rows:
            result[base] = rows
    return result
