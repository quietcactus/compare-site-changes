from wpcompare.posts import acf_field_type, acf_label, list_posts, post_detail
from wpcompare.workspace import Dump


def identity(row):
    return row


def _states(dumps, rewrite):
    return {(p.id, p.post_type): p for p in list_posts(*dumps, rewrite)}


def test_states(dumps, rw):
    s = _states(dumps, rw)
    assert s[("10", "page")].state == "changed"
    assert s[("10", "page")].noise is False
    assert s[("11", "page")].state == "changed"
    assert s[("11", "page")].noise is True
    assert s[("20", "page")].state == "live_only"
    assert s[("30", "page")].state == "collision" and s[("30", "post")].state == "collision"
    assert s[("31", "revision")].noise is True


def test_identical_post_not_listed(dumps, rw):
    assert not any(p.id == "40" for p in list_posts(*dumps, rw))


def test_detail_has_acf_label_and_terms(dumps, rw):
    d = post_detail(*dumps, "20", "page", rw)
    assert any(m["label"].endswith("(hero_link)") and m["staging"] is None for m in d["meta"])
    assert {"label": "category", "staging": None, "live": "services"} in d["terms"]


def test_detail_fields_only_differing(dumps, rw):
    d = post_detail(*dumps, "10", None, rw)
    assert [f["label"] for f in d["fields"]] == ["post_content"]
    assert d["fields"][0]["live"] == "<p>About our firm. Visit https://staging.example.test/contact</p>"
    assert d["meta"] == [] and d["terms"] == []


def test_detail_collision_side(dumps, rw):
    d = post_detail(*dumps, "30", "post", rw)
    assert {"label": "post_title", "staging": None, "live": "Other"} in d["fields"]
    d = post_detail(*dumps, "30", "page", rw)
    assert {"label": "post_title", "staging": "Staging Draft", "live": None} in d["fields"]


def test_acf_helpers(dumps):
    staging, live = dumps
    assert acf_label(live, "20", "hero_link") == "Hero Link (hero_link)"
    assert acf_label(live, "20", "_thumbnail_id") == "_thumbnail_id"
    assert acf_field_type(live, "20", "hero_link") == "post_object"
    assert acf_field_type(live, "20", "nope") is None


def _pair(tmp_path, staging_meta, live_meta):
    def table(name, cols, pk, rows):
        body = ",\n".join("  `%s` %s" % c for c in cols)
        return "CREATE TABLE `wp_%s` (\n%s,\n  PRIMARY KEY (`%s`)\n) ENGINE=InnoDB;\nINSERT INTO `wp_%s` VALUES %s;\n" % (name, body, pk, name, rows)

    def sql(meta):
        return (
            table("options", [("option_id", "bigint(20)"), ("option_name", "longtext"), ("option_value", "longtext")], "option_id", "('1','siteurl','https://x.test')")
            + table("posts", [("ID", "bigint(20)"), ("post_title", "longtext"), ("post_type", "longtext"), ("post_status", "longtext")], "ID", "('1','T','page','publish')")
            + table("postmeta", [("meta_id", "bigint(20)"), ("post_id", "longtext"), ("meta_key", "longtext"), ("meta_value", "longtext")], "meta_id", meta)
        )

    (tmp_path / "s.sql").write_text(sql(staging_meta))
    (tmp_path / "l.sql").write_text(sql(live_meta))
    return (
        Dump.load(tmp_path / "s.sql", str(tmp_path / "s.db")),
        Dump.load(tmp_path / "l.sql", str(tmp_path / "l.db")),
    )


def test_meta_only_difference_marks_changed(tmp_path):
    s, l = _pair(tmp_path, "('1','1','color','red'),('2','1','_edit_lock','a')", "('1','1','color','blue'),('2','1','_edit_lock','b')")
    with s, l:
        posts = list_posts(s, l, identity)
        assert [(p.id, p.state, p.noise) for p in posts] == [("1", "changed", False)]
        d = post_detail(s, l, "1", None, identity)
        assert d["meta"] == [{"label": "color", "staging": "red", "live": "blue"}]


def test_repeated_meta_keyed_by_occurrence(tmp_path):
    s, l = _pair(tmp_path, "('1','1','k','a'),('2','1','k','b')", "('1','1','k','a')")
    with s, l:
        d = post_detail(s, l, "1", None, identity)
        assert d["meta"] == [{"label": "k #1", "staging": "b", "live": None}]
