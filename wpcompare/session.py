import json
import os

from wpcompare.dbdiff import diff_all, row_ref
from wpcompare.files import diff_folders
from wpcompare.ops import IdAllocator, plan_bring, plan_row_live, plan_use_live
from wpcompare.phpser import make_rewriter
from wpcompare.posts import list_posts, load_acf_json
from wpcompare.workspace import Dump

CHOICES = ("staging", "live", None)
EARLY_TABLES = ("users", "terms", "term_taxonomy")
REWRITE_SKIPPED = "URL rewrite skipped (serialized value could not be safely rewritten): "


def post_key(p):
    return "post:%s:%s" % (p.id, p.post_type)


def row_key(d):
    return "row:%s:%s" % (d.table, json.dumps(list(d.key)))


def file_key(f):
    return "file:%s" % f.path


class Session:
    def __init__(self):
        self.staging = self.live = self.rewrite = None
        self._reset()

    def _reset(self):
        self.compared = False
        self.inputs = {}
        self.posts = []
        self.table_diffs = {}
        self.file_diffs = []
        self.acf_fields = {}
        self.selections = {}
        self.skipped = []
        self.compare_failures = []

    def close(self):
        for dump in (self.staging, self.live):
            if dump is not None:
                dump.close()
        self.staging = self.live = self.rewrite = None

    def compare(self, *, workdir, staging_theme=None, live_theme=None, staging_sql=None, live_sql=None,
                staging_url=None, live_url=None, staging_prefix=None, live_prefix=None):
        if (staging_theme is None) != (live_theme is None) or (staging_sql is None) != (live_sql is None):
            raise ValueError("give both the staging and the live side of a pair")
        if staging_theme is None and staging_sql is None:
            raise ValueError("nothing to compare: give a theme pair, a database pair or both")
        self.close()
        self._reset()
        try:
            self._compare(workdir, staging_theme, live_theme, staging_sql, live_sql, staging_url, live_url,
                          staging_prefix, live_prefix)
        except BaseException:
            self.close()
            self._reset()
            raise
        self.compared = True

    def _compare(self, workdir, staging_theme, live_theme, staging_sql, live_sql, staging_url, live_url,
                 staging_prefix, live_prefix):
        if staging_sql is not None:
            os.makedirs(workdir, exist_ok=True)
            self.staging = Dump.load(staging_sql, os.path.join(workdir, "staging.sqlite"), staging_prefix)
            self.live = Dump.load(live_sql, os.path.join(workdir, "live.sqlite"), live_prefix)
            staging_url = (staging_url or self.staging.siteurl or "").rstrip("/")
            live_url = (live_url or self.live.siteurl or "").rstrip("/")
            if not staging_url or not live_url:
                raise ValueError("site URL not found in the dump, enter it by hand")
            self.rewrite = make_rewriter(live_url, staging_url)
            self.posts = list_posts(self.staging, self.live, self.rewrite)
            self.table_diffs = diff_all(self.staging, self.live, self.rewrite)
            self.compare_failures = list(dict.fromkeys(self.rewrite.failures))
        if staging_theme is not None:
            self.file_diffs = diff_folders(staging_theme, live_theme)
            self.acf_fields = load_acf_json(live_theme, staging_theme)
        self.inputs = {
            "staging_theme": staging_theme and str(staging_theme), "live_theme": live_theme and str(live_theme),
            "staging_sql": staging_sql and str(staging_sql), "live_sql": live_sql and str(live_sql),
            "staging_url": staging_url, "live_url": live_url,
            "staging_prefix": staging_prefix, "live_prefix": live_prefix,
        }
        self.selections = self._defaults()

    def _defaults(self):
        sel = {}
        seen = set()
        for p in self.posts:
            if p.state == "staging_only":
                continue
            if p.state == "collision":
                # list_posts emits the staging side of a collision first; only the live side can be brought
                first = p.id not in seen
                seen.add(p.id)
                if first:
                    continue
                sel[post_key(p)] = "staging" if p.noise else None
            else:
                sel[post_key(p)] = None if p.state == "live_only" and not p.noise else "staging"
        for diffs in self.table_diffs.values():
            for d in diffs:
                if d.status != "staging_only":
                    sel[row_key(d)] = "live" if d.status == "live_only" and not d.noise else "staging"
        for f in self.file_diffs:
            if f.status != "staging_only":
                sel[file_key(f)] = None if f.status == "live_only" else "staging"
        return sel

    def select(self, key, choice):
        if key not in self.selections:
            raise KeyError(key)
        if choice not in CHOICES:
            raise ValueError("choice must be 'staging', 'live' or None, got %r" % (choice,))
        self.selections[key] = choice

    def undecided(self):
        return [k for k, v in self.selections.items() if v is None]

    def chosen(self, choice):
        """(kind, item) pairs whose selection equals choice, in list order."""
        out = [("post", p) for p in self.posts if self.selections.get(post_key(p), "") == choice]
        out += [("row", d) for ds in self.table_diffs.values() for d in ds if self.selections.get(row_key(d), "") == choice]
        out += [("file", f) for f in self.file_diffs if self.selections.get(file_key(f), "") == choice]
        return out

    def build_ops(self):
        if self.staging is None:
            return [], []
        live = self.chosen("live")
        posts = [p for kind, p in live if kind == "post"]
        rows = [d for kind, d in live if kind == "row"]
        use_live = [p for p in posts if p.state == "changed"]
        bring = [p for p in posts if p.state != "changed"]
        alloc = IdAllocator(self.staging, self.live)
        alloc.reserve_posts([p.id for p in bring])
        id_map = {}
        ops, notes = [], []
        self.skipped = []
        start = len(self.rewrite.failures)

        def add(item, planned):
            ops.extend(planned[0])
            notes.extend(planned[1])
            if not planned[0]:
                self.skipped.append(item)

        # dumps list tables alphabetically (term_taxonomy before terms), but each map needs its owner first
        for d in sorted((d for d in rows if d.table in EARLY_TABLES), key=lambda d: EARLY_TABLES.index(d.table)):
            add(d, plan_row_live(d, self.staging, self.live, alloc, id_map))
        for p in use_live:
            add(p, plan_use_live(self.staging, self.live, p.id, self.rewrite, alloc, self.acf_fields))
        for p in bring:
            add(p, plan_bring(self.staging, self.live, p.id, self.rewrite, alloc, self.acf_fields))
        # commentmeta also sorts before comments, and its comment_id follows the comments id map
        for d in sorted((d for d in rows if d.table not in EARLY_TABLES), key=lambda d: d.table == "commentmeta"):
            add(d, plan_row_live(d, self.staging, self.live, alloc, id_map))
        if alloc.unbrought_reserved():
            raise RuntimeError("posts reserved but never planned: %s" % alloc.unbrought_reserved())
        # posts are rewritten again while planning; table rows were rewritten during compare
        failures = self.rewrite.failures[start:]
        skipped = {id(x) for x in self.skipped}
        written = {}
        for d in rows:
            ref = row_ref(self.live.tables[d.table], d.live)
            if ref is not None and id(d) not in skipped:
                written[(d.table, ref)] = "/".join("NULL" if k is None else str(k) for k in d.key)
        failures += [((where[0], written[where]), text) for where, text in self.compare_failures if where in written]
        notes += [REWRITE_SKIPPED + "%s %s: %s" % (t, k, text) for (t, k), text in dict.fromkeys(failures)]
        return ops, notes
