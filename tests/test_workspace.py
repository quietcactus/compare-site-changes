import pytest

from tests.conftest import FIX
from wpcompare.workspace import Dump


def test_load_detects_prefix_and_siteurl(tmp_path):
    with Dump.load(FIX / "live.sql", str(tmp_path / "l.sqlite")) as d:
        assert d.prefix == "wpx_"
        assert d.siteurl == "https://example.test"
        assert "posts" in d.tables and d.full_name("posts") == "wpx_posts"
        assert d.find("posts", {"ID": "20"})[0]["post_title"] == "New Live Page"
        assert d.max_id("posts", "ID") == 40


def test_staging_and_rows_order(tmp_path):
    with Dump.load(FIX / "staging.sql", str(tmp_path / "s.sqlite")) as d:
        assert d.prefix == "wp_"
        assert d.siteurl == "https://staging.example.test"
        ids = [r["ID"] for r in d.rows("posts")]
        assert ids == sorted(ids, key=int) and "20" not in ids
        assert list(d.rows("gf_entry")) == []


def test_reload_same_path_does_not_duplicate(tmp_path):
    p = str(tmp_path / "l.sqlite")
    first = Dump.load(FIX / "live.sql", p)
    n = len(list(first.rows("posts")))
    first.close()
    with Dump.load(FIX / "live.sql", p) as d:
        assert len(list(d.rows("posts"))) == n


def test_prefix_ignores_earlier_plugin_options_table(tmp_path):
    sql = tmp_path / "d.sql"
    sql.write_text(
        "CREATE TABLE `wp_aioseo_options` (\n  `option_name` text,\n  PRIMARY KEY (`option_name`)\n);\n"
        "INSERT INTO `wp_aioseo_options` VALUES ('x');\n"
        "CREATE TABLE `wp_options` (\n  `option_id` bigint,\n  `option_name` text,\n  `option_value` text,\n"
        "  PRIMARY KEY (`option_id`)\n);\n"
        "INSERT INTO `wp_options` VALUES (1,'siteurl','https://a.test/');\n",
        encoding="utf-8",
    )
    with Dump.load(sql, str(tmp_path / "d.sqlite")) as d:
        assert d.prefix == "wp_"
        assert d.siteurl == "https://a.test"
        assert "aioseo_options" in d.tables


def test_failed_load_releases_db_file(tmp_path):
    sql = tmp_path / "bad.sql"
    sql.write_text("CREATE TABLE `t` (\n  `a` int,\n  PRIMARY KEY (`a`)\n);\nINSERT INTO `t` VALUES (1;\n", encoding="utf-8")
    db = tmp_path / "b.sqlite"
    with pytest.raises(ValueError):
        Dump.load(sql, str(db))
    db.unlink()


def test_lookup_indexes_created(tmp_path):
    with Dump.load(FIX / "live.sql", str(tmp_path / "l.sqlite")) as d:
        names = {r[0] for r in d.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"ix_postmeta_post_id", "ix_posts_post_type", "ix_usermeta_user_id", "ix_term_relationships_object_id"} <= names
