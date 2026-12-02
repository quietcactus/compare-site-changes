from wpcompare.dbdiff import diff_all, diff_table


def test_options_matched_by_name_and_url_noise_removed(dumps, rw):
    d = {r.key: r for r in diff_table(*dumps, "options", rw)}
    assert d[("blogname",)].status == "changed"
    assert d[("blogname",)].changed_cols == ["option_value"]
    assert ("siteurl",) not in d and ("home",) not in d
    assert d[("_transient_x",)].noise is True
    assert d[("_transient_x",)].status == "live_only"
    assert d[("blogname",)].noise is False
    assert ("widget_text",) not in d


def test_auto_increment_id_not_compared(dumps, rw):
    staging, live = dumps
    assert staging.find("options", {"option_name": "siteurl"})[0]["option_id"] != \
        live.find("options", {"option_name": "siteurl"})[0]["option_id"]
    rows = diff_table(staging, live, "options", rw)
    assert all("option_id" not in r.changed_cols for r in rows)
    assert {r.key for r in rows} == {("blogname",), ("_transient_x",)}


def test_live_only_row_in_plugin_table(dumps, rw):
    rows = diff_table(*dumps, "gf_entry", rw)
    assert [(r.key, r.status) for r in rows] == [(("5",), "live_only")]


def test_table_only_in_live_is_all_live_only(dumps, rw):
    staging, live = dumps
    staging.tables.pop("gf_entry")
    staging.conn.execute("DROP TABLE gf_entry")
    rows = diff_table(staging, live, "gf_entry", rw)
    assert [r.status for r in rows] == ["live_only"]


def test_diff_all_skips_post_tables_and_has_users_and_terms(dumps, rw):
    d = diff_all(*dumps, rw)
    assert not {"posts", "postmeta", "term_relationships"} & set(d)
    assert [(r.key, r.status) for r in d["users"]] == [(("bob",), "live_only")]
    assert [(r.key, r.status) for r in d["terms"]] == [(("services", "category"), "live_only")]
    assert all(r.key[0] != "uncategorized" for r in d["terms"])
