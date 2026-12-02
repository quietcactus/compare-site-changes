from tests.conftest import FIX
from wpcompare.workspace import Dump


def test_load_detects_prefix_and_siteurl(tmp_path):
    d = Dump.load(FIX / "live.sql", str(tmp_path / "l.sqlite"))
    assert d.prefix == "wpx_"
    assert d.siteurl == "https://example.test"
    assert "posts" in d.tables and d.full_name("posts") == "wpx_posts"
    assert d.find("posts", {"ID": "20"})[0]["post_title"] == "New Live Page"
    assert d.max_id("posts", "ID") == 40


def test_staging_and_rows_order(tmp_path):
    d = Dump.load(FIX / "staging.sql", str(tmp_path / "s.sqlite"))
    assert d.prefix == "wp_"
    assert d.siteurl == "https://staging.example.test"
    ids = [r["ID"] for r in d.rows("posts")]
    assert ids == sorted(ids, key=int) and "20" not in ids
    assert list(d.rows("gf_entry")) == []


def test_reload_same_path_does_not_duplicate(tmp_path):
    p = str(tmp_path / "l.sqlite")
    first = Dump.load(FIX / "live.sql", p)
    n = len(list(first.rows("posts")))
    first.conn.close()
    d = Dump.load(FIX / "live.sql", p)
    assert len(list(d.rows("posts"))) == n
