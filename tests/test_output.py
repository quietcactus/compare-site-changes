import json
from pathlib import Path

import pytest

from tests.conftest import FIX
from wpcompare.ops import Op
from wpcompare.output import UndecidedError, render_op, write_output
import wpcompare.session
from wpcompare.session import Session

STAGING_SQL = FIX / "staging.sql"


def _decide_all(session, choice):
    for k in session.undecided():
        session.select(k, choice)


def test_defaults(session):
    sel = session.selections
    assert sel["post:10:page"] == "staging"
    assert sel["post:11:page"] == "staging"
    assert sel["post:20:page"] is None
    assert sel["post:30:post"] is None
    assert "post:30:page" not in sel
    assert sel["post:31:revision"] == "staging"
    assert sel['row:gf_entry:["5"]'] == "live"
    assert sel['row:options:["blogname"]'] == "staging"
    assert sel['row:options:["_transient_x"]'] == "staging"
    assert sel["file:style.css"] == "staging"
    assert sel["file:template-new.php"] is None


def test_select_validation(session):
    with pytest.raises(KeyError):
        session.select("post:30:page", "live")
    with pytest.raises(ValueError):
        session.select("post:20:page", "both")
    session.select("post:20:page", "live")
    session.select("post:20:page", None)
    assert "post:20:page" in session.undecided()


def test_compare_needs_both_sides(tmp_path):
    with pytest.raises(ValueError):
        Session().compare(workdir=str(tmp_path), staging_sql=str(STAGING_SQL))


def test_output_refused_when_undecided(session, tmp_path):
    with pytest.raises(UndecidedError) as e:
        write_output(session, str(tmp_path))
    assert "post:20:page" in e.value.items and "file:template-new.php" in e.value.items


def test_output_written(session, tmp_path):
    for k in session.undecided():
        session.select(k, "live")
    paths = write_output(session, str(tmp_path))
    sql = Path(paths["sql"]).read_text(encoding="utf-8")
    assert sql.startswith(STAGING_SQL.read_text(encoding="utf-8"))
    assert "INSERT INTO `wp_posts`" in sql and "wpx_" not in sql.split("START TRANSACTION;")[1]
    assert (tmp_path / "theme" / "template-new.php").exists()
    assert "Staging Draft" in STAGING_SQL.read_text(encoding="utf-8")
    block = sql[len(STAGING_SQL.read_text(encoding="utf-8")):]
    assert block.splitlines()[:6] == [
        "-- wp-site-compare changes", "/*!40101 SET NAMES utf8mb4 */;",
        "/*!40101 SET SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;", "SET TIME_ZONE='+00:00';",
        "SET FOREIGN_KEY_CHECKS=0;", "START TRANSACTION;",
    ]
    assert block.endswith("COMMIT;\nSET FOREIGN_KEY_CHECKS=1;\n")
    data = json.loads(Path(paths["selections"]).read_text(encoding="utf-8"))
    assert data["selections"]["post:20:page"] == "live"
    assert data["inputs"]["live_url"] == "https://example.test"
    report = Path(paths["report"]).read_text(encoding="utf-8")
    assert "wp-content/uploads/2026/11/hero.jpg" in report and "New Live Page" in report
    assert "\u2013" not in report and "\u2014" not in report


def test_render_delete_is_null(session):
    op = Op("delete", "op`tions", {"a": None, "b": "x'y"})
    assert render_op(op, session.staging) == r"DELETE FROM `wp_op``tions` WHERE `a` IS NULL AND `b` = 'x\'y';"


def test_op_order(session):
    _decide_all(session, "live")
    ops, notes = session.build_ops()
    tables = [o.table for o in ops]
    first = {t: tables.index(t) for t in ("users", "terms", "posts", "usermeta")}
    assert first["users"] < first["posts"] and first["terms"] < first["posts"] < first["usermeta"]


def test_output_refuses_non_empty_dir(session, tmp_path):
    _decide_all(session, "staging")
    (tmp_path / "x.txt").write_text("x")
    with pytest.raises(ValueError):
        write_output(session, str(tmp_path))


def test_output_refuses_input_folders(session):
    _decide_all(session, "staging")
    with pytest.raises(ValueError):
        write_output(session, str(FIX / "theme-live" / "out"))
    with pytest.raises(ValueError):
        write_output(session, str(FIX))
    assert not (FIX / "theme-live" / "out").exists()


def test_report_lists_live_only_kept_staging(session, tmp_path):
    _decide_all(session, "staging")
    paths = write_output(session, str(tmp_path))
    report = Path(paths["report"]).read_text(encoding="utf-8")
    kept = report.split("## Live-only items kept as staging")[1]
    assert "New Live Page" in kept and "template-new.php" in kept
    assert "INSERT INTO `wp_posts`" not in Path(paths["sql"]).read_text(encoding="utf-8").split("START TRANSACTION;")[1]


def test_theme_only_compare(tmp_path):
    s = Session()
    s.compare(workdir=str(tmp_path / "work"), staging_theme=str(FIX / "theme-staging"), live_theme=str(FIX / "theme-live"))
    try:
        assert set(s.selections) == {"file:style.css", "file:functions.php", "file:template-new.php", "file:img/logo.png"}
        _decide_all(s, "live")
        paths = write_output(s, str(tmp_path / "out"))
        assert "sql" not in paths and (tmp_path / "out" / "theme" / "template-new.php").exists()
    finally:
        s.close()


def test_block_starts_on_new_line(tmp_path):
    sql = tmp_path / "in" / "staging.sql"
    sql.parent.mkdir()
    sql.write_bytes(STAGING_SQL.read_bytes().rstrip(b"\n"))
    s = Session()
    s.compare(workdir=str(tmp_path / "work"), staging_sql=str(sql), live_sql=str(FIX / "live.sql"))
    try:
        _decide_all(s, "staging")
        out = Path(write_output(s, str(tmp_path / "out"))["sql"]).read_bytes()
        assert out.startswith(sql.read_bytes() + b"\n-- wp-site-compare changes\n")
    finally:
        s.close()


def test_live_only_table_created(tmp_path):
    live = tmp_path / "in" / "live.sql"
    live.parent.mkdir()
    extra = [
        "CREATE TABLE `wpx_cf_log` (",
        "  `id` bigint(20) NOT NULL,",
        "  `msg` text,",
        "  PRIMARY KEY (`id`)",
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;",
        "INSERT INTO `wpx_cf_log` VALUES (1,'café');",
        "",
    ]
    live.write_bytes((FIX / "live.sql").read_bytes() + "\n".join(extra).encode("utf-8"))
    s = Session()
    s.compare(workdir=str(tmp_path / "work"), staging_sql=str(STAGING_SQL), live_sql=str(live))
    try:
        assert s.selections['row:cf_log:["1"]'] == "live"
        _decide_all(s, "staging")
        paths = write_output(s, str(tmp_path / "out"))
        block = Path(paths["sql"]).read_text(encoding="utf-8").split("-- wp-site-compare changes")[1]
        fk = block.index("SET FOREIGN_KEY_CHECKS=0;")
        create = block.index("CREATE TABLE IF NOT EXISTS `wp_cf_log` (\n  `id` bigint(20) NOT NULL,")
        start = block.index("START TRANSACTION;")
        insert = block.index("INSERT INTO `wp_cf_log` (`id`, `msg`) VALUES ('1', 'café');")
        assert fk < create < start < insert
        assert block.count("CREATE TABLE") == 1 and "wpx_" not in block
        assert "table wp_cf_log created from the live definition" in Path(paths["report"]).read_text(encoding="utf-8")
    finally:
        s.close()


def test_failed_compare_leaves_clean_session(tmp_path, monkeypatch):
    def boom(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(wpcompare.session, "diff_all", boom)
    s = Session()
    with pytest.raises(RuntimeError):
        s.compare(workdir=str(tmp_path / "work"), staging_sql=str(STAGING_SQL), live_sql=str(FIX / "live.sql"),
                  staging_theme=str(FIX / "theme-staging"), live_theme=str(FIX / "theme-live"))
    assert s.staging is None and s.live is None and not s.compared
    assert s.posts == [] and s.selections == {} and s.inputs == {}
    (tmp_path / "work" / "staging.sqlite").unlink()
    with pytest.raises(ValueError):
        write_output(s, str(tmp_path / "out"))
    assert not (tmp_path / "out").exists()
