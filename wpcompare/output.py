import json
import os
import shutil
from pathlib import Path

from wpcompare.files import inside, write_theme
from wpcompare.session import REWRITE_SKIPPED
from wpcompare.sqldump import _CREATE, sql_literal

UPLOAD = "upload required: "
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape", "newline": ""}


class UndecidedError(Exception):
    def __init__(self, items):
        super().__init__("undecided items: %s" % ", ".join(items))
        self.items = items


def _q(name):
    return "`" + name.replace("`", "``") + "`"


def render_op(op, staging):
    table = _q(staging.full_name(op.table))
    if not op.row:
        raise ValueError("op on %s has no columns" % op.table)
    if op.kind == "delete":
        where = " AND ".join(_q(c) + (" IS NULL" if v is None else " = " + sql_literal(v)) for c, v in op.row.items())
        return "DELETE FROM %s WHERE %s;" % (table, where)
    if op.kind == "insert":
        cols = ", ".join(_q(c) for c in op.row)
        values = ", ".join(sql_literal(v) for v in op.row.values())
        return "INSERT INTO %s (%s) VALUES (%s);" % (table, cols, values)
    raise ValueError("unknown op kind %r" % op.kind)


def render_create(base, session):
    """The live CREATE TABLE renamed to the staging prefix, as CREATE TABLE IF NOT EXISTS."""
    name = "CREATE TABLE IF NOT EXISTS " + _q(session.staging.full_name(base))
    return _CREATE.sub(lambda m: name, session.live.tables[base].create_sql, count=1) + ";"


def new_tables(session, ops):
    """Tables that get inserts but do not exist in the staging dump, in first-insert order."""
    return list(dict.fromkeys(o.table for o in ops if o.kind == "insert" and o.table not in session.staging.tables))


def _check_out_dir(session, out):
    inputs = session.inputs
    for key in ("staging_theme", "live_theme"):
        if inputs.get(key) and inside(out, inputs[key]):
            raise ValueError("output folder is inside the input folder %s" % inputs[key])
    for key in ("staging_sql", "live_sql"):
        if inputs.get(key) and out.resolve() == Path(inputs[key]).resolve().parent:
            raise ValueError("output folder is the folder of the input %s" % inputs[key])
    if out.exists() and any(out.iterdir()):
        raise ValueError("output folder %s is not empty" % out)


def _write_sql(session, path, ops):
    shutil.copyfile(session.staging.sql_path, path)
    with open(path, "rb") as f:
        f.seek(max(os.path.getsize(path) - 1, 0))
        last = f.read(1)
    lines = [] if last in (b"", b"\n") else [""]
    # the dump's footer restores the client charset, time zone and SQL mode, so set them again for the block;
    # the server default mode (NO_ZERO_DATE, strict) rejects WordPress zero dates
    lines += ["-- wp-site-compare changes", "/*!40101 SET NAMES utf8mb4 */;",
              "/*!40101 SET SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;", "SET TIME_ZONE='+00:00';",
              "SET FOREIGN_KEY_CHECKS=0;"]
    # CREATE TABLE commits implicitly in MySQL, so it must run before the transaction opens
    lines += [render_create(t, session) for t in new_tables(session, ops)]
    lines += ["START TRANSACTION;"] + [render_op(op, session.staging) for op in ops]
    lines += ["COMMIT;", "SET FOREIGN_KEY_CHECKS=1;", ""]
    with open(path, "a", **ENCODING) as f:
        f.write("\n".join(lines))


def _label(kind, item):
    if kind == "post":
        return "post %s (%s, ID %s)" % (item.title, item.post_type, item.id)
    if kind == "row":
        return "row %s %s" % (item.table, " / ".join("NULL" if k is None else str(k) for k in item.key))
    return "file %s" % item.path


def _is_live_only(kind, item):
    if kind == "post":
        return item.state in ("live_only", "collision")
    return item.status == "live_only"


def _report(session, ops, notes):
    uploads = [n[len(UPLOAD):] for n in notes if n.startswith(UPLOAD)]
    failures = [n[len(REWRITE_SKIPPED):] for n in notes if n.startswith(REWRITE_SKIPPED)]
    other = [n for n in notes if not n.startswith((UPLOAD, REWRITE_SKIPPED))]
    rows = sum(len(d) for d in session.table_diffs.values())
    kept = [(k, i) for k, i in session.chosen("staging") if _is_live_only(k, i)]
    skipped = {id(i) for i in session.skipped}
    live = session.chosen("live")

    def section(title, items):
        return ["", "## " + title, ""] + (["- " + i for i in items] or ["- none"])

    lines = ["# wp-site-compare changes report"]
    lines += section("Inputs", ["%s: %s" % (k, v) for k, v in session.inputs.items()])
    lines += section("Counts", [
        "posts with differences: %d" % len(session.posts),
        "table rows with differences: %d" % rows,
        "files with differences: %d" % len(session.file_diffs),
        "URL rewrite failures during compare: %d" % len(session.compare_failures),
        "SQL statements appended: %d inserts, %d deletes" % (
            sum(o.kind == "insert" for o in ops), sum(o.kind == "delete" for o in ops)),
    ])
    lines += section("Live versions applied", [_label(k, i) for k, i in live if id(i) not in skipped])
    lines += section("Skipped (see notes)", [_label(k, i) for k, i in live if id(i) in skipped])
    lines += section("Live-only items kept as staging", [_label(k, i) + ": not brought" for k, i in kept])
    lines += section("Required uploads", uploads)
    lines += section("URL rewrite failures", failures)
    lines += section("Notes", other)
    return "\n".join(lines) + "\n"


def write_output(session, out_dir):
    if not session.compared:
        raise ValueError("no completed compare in this session")
    if session.undecided():
        raise UndecidedError(session.undecided())
    out = Path(out_dir)
    _check_out_dir(session, out)
    ops, notes = session.build_ops()
    if session.staging is not None:
        notes += ["table %s created from the live definition (not in the staging dump)"
                  % session.staging.full_name(t) for t in new_tables(session, ops)]
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    if session.staging is not None:
        paths["sql"] = str(out / "staging-merged.sql")
        _write_sql(session, paths["sql"], ops)
    if session.inputs.get("staging_theme"):
        use_live = [i.path for k, i in session.chosen("live") if k == "file"]
        paths["theme"] = write_theme(out, session.inputs["staging_theme"], session.inputs["live_theme"], use_live)
    paths["selections"] = str(out / "selections.json")
    with open(paths["selections"], "w", encoding="utf-8") as f:
        json.dump({"inputs": session.inputs, "selections": session.selections}, f, indent=2)
    paths["report"] = str(out / "changes-report.md")
    with open(paths["report"], "w", **ENCODING) as f:
        f.write(_report(session, ops, notes))
    return paths
