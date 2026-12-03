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


def _mini(tmp_path, name, prefix, sql_body):
    from wpcompare.workspace import Dump
    p = tmp_path / (name + ".sql")
    p.write_text(
        "CREATE TABLE `%soptions` (\n  `option_id` bigint,\n  `option_name` text,\n  `option_value` text,\n"
        "  PRIMARY KEY (`option_id`)\n);\n"
        "INSERT INTO `%soptions` VALUES (1,'siteurl','https://a.test');\n" % (prefix, prefix) + sql_body,
        encoding="utf-8",
    )
    return Dump.load(p, str(tmp_path / (name + ".sqlite")))


def test_usermeta_matched_by_user_login_not_user_id(tmp_path, rw):
    def body(p, uid, extra=""):
        return (
            "CREATE TABLE `%susers` (\n  `ID` bigint,\n  `user_login` text,\n  PRIMARY KEY (`ID`)\n);\n"
            "INSERT INTO `%susers` VALUES (%d,'bob');\n"
            "CREATE TABLE `%susermeta` (\n  `umeta_id` bigint,\n  `user_id` text,\n  `meta_key` text,\n"
            "  `meta_value` text,\n  PRIMARY KEY (`umeta_id`)\n);\n"
            "INSERT INTO `%susermeta` VALUES (%d,'%d','nick','b');\n" % (p, p, uid, p, p, uid + 50, uid)
        )
    with _mini(tmp_path, "s", "wp_", body("wp_", 2)) as s, _mini(tmp_path, "l", "wp_", body("wp_", 7)) as l:
        assert diff_table(s, l, "usermeta", rw) == []


def test_extra_live_duplicates_reported_live_only(tmp_path, rw):
    def body(n):
        return (
            "CREATE TABLE `wp_log` (\n  `msg` text\n);\n"
            "INSERT INTO `wp_log` VALUES %s;\n" % ",".join(["('x')"] * n)
        )
    with _mini(tmp_path, "s", "wp_", body(1)) as s, _mini(tmp_path, "l", "wp_", body(3)) as l:
        assert [r.status for r in diff_table(s, l, "log", rw)] == ["live_only", "live_only"]


def test_staging_only_status(tmp_path, rw):
    body = "CREATE TABLE `wp_log` (\n  `msg` text\n);\nINSERT INTO `wp_log` VALUES ('x');\n"
    with _mini(tmp_path, "s", "wp_", body) as s, _mini(tmp_path, "l", "wp_", "") as l:
        rows = diff_table(s, l, "log", rw)
        assert [(r.status, r.live) for r in rows] == [("staging_only", None)]


def test_postmeta_occurrence_index(tmp_path, rw):
    body = (
        "CREATE TABLE `wp_postmeta` (\n  `meta_id` bigint,\n  `post_id` text,\n  `meta_key` text,\n"
        "  `meta_value` text,\n  PRIMARY KEY (`meta_id`)\n);\n"
        "INSERT INTO `wp_postmeta` VALUES (1,'9','k','a'),(2,'9','k','b');\n"
    )
    with _mini(tmp_path, "s", "wp_", body) as s, _mini(tmp_path, "l", "wp_", "") as l:
        assert [r.key for r in diff_table(s, l, "postmeta", rw)] == [("9", "k", "0"), ("9", "k", "1")]


def test_term_taxonomy_count_ignored(tmp_path, rw):
    def body(count):
        return (
            "CREATE TABLE `wp_terms` (\n  `term_id` bigint,\n  `slug` text,\n  PRIMARY KEY (`term_id`)\n);\n"
            "INSERT INTO `wp_terms` VALUES (1,'a');\n"
            "CREATE TABLE `wp_term_taxonomy` (\n  `term_taxonomy_id` bigint,\n  `term_id` text,\n"
            "  `taxonomy` text,\n  `count` text,\n  PRIMARY KEY (`term_taxonomy_id`)\n);\n"
            "INSERT INTO `wp_term_taxonomy` VALUES (1,'1','category','%d');\n" % count
        )
    with _mini(tmp_path, "s", "wp_", body(1)) as s, _mini(tmp_path, "l", "wp_", body(9)) as l:
        assert diff_table(s, l, "term_taxonomy", rw) == []


def test_live_prefix_normalized_in_usermeta(dumps, rw):
    rows = diff_table(*dumps, "usermeta", rw)
    assert [(r.key, r.status) for r in rows] == [(("bob", "wp_capabilities", "0"), "live_only")]
    assert rows[0].live["meta_key"] == "wp_capabilities"


def test_plugin_option_with_live_prefix_not_renamed(tmp_path, rw):
    row = "INSERT INTO `%soptions` VALUES (2,'wp_mail_smtp','x');\n"
    with _mini(tmp_path, "s", "wpstg0_", row % "wpstg0_") as s, _mini(tmp_path, "l", "wp_", row % "wp_") as l:
        assert diff_table(s, l, "options", rw) == []
