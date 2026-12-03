import pytest

from wpcompare.dbdiff import diff_table
from wpcompare.ops import IdAllocator, plan_bring, plan_row_live, plan_use_live


def _inserts(ops, table):
    return [o.row for o in ops if o.kind == "insert" and o.table == table]


def _add_post(dump, pid, title, ptype, content="", name="", parent="0"):
    dump.conn.execute(
        "INSERT INTO posts (_ord, ID, post_author, post_content, post_title, post_status, post_name, post_type, post_modified, post_parent) "
        "VALUES (99, ?, '1', ?, ?, 'publish', ?, ?, '2026-11-01 00:00:00', ?)",
        (pid, content, title, name, ptype, parent),
    )


def _add_meta(dump, pid, key, value):
    dump.conn.execute("INSERT INTO postmeta (_ord, meta_id, post_id, meta_key, meta_value) VALUES (99, NULL, ?, ?, ?)", (pid, key, value))


def test_bring_keeps_free_id_and_brings_attachment(dumps, rw):
    ops, notes, idmap = plan_bring(*dumps, "20", rw, IdAllocator(*dumps))
    inserted = [(o.table, o.row.get("ID")) for o in ops if o.kind == "insert" and o.table == "posts"]
    assert ("posts", "20") in inserted and ("posts", "21") in inserted
    assert idmap == {"20": "20", "21": "21"}
    assert not any(o.kind == "delete" for o in ops)
    assert any("wp-content/uploads/2026/11/hero.jpg" in n for n in notes)
    assert any("bob" in n for n in notes)
    assert _inserts(ops, "posts")[0]["post_author"] == "1"
    meta = _inserts(ops, "postmeta")
    assert all("meta_id" not in m for m in meta)
    assert {"post_id": "20", "meta_key": "_thumbnail_id", "meta_value": "21"} in meta
    assert {"post_id": "20", "meta_key": "hero_link", "meta_value": "10"} in meta
    assert _inserts(ops, "terms") == [{"term_id": "7", "name": "Services", "slug": "services"}]
    assert _inserts(ops, "term_taxonomy") == [{"term_taxonomy_id": "9", "term_id": "7", "taxonomy": "category"}]
    assert _inserts(ops, "term_relationships") == [{"object_id": "20", "term_taxonomy_id": "9"}]
    assert any("services" in n for n in notes)


def test_bring_remaps_taken_id(dumps, rw):
    ops, notes, idmap = plan_bring(*dumps, "30", rw, IdAllocator(*dumps))
    assert idmap["30"] == "41"
    assert any("30" in n and "41" in n for n in notes)
    assert _inserts(ops, "posts")[0]["ID"] == "41"
    assert not any(o.kind == "delete" for o in ops)


def test_bring_missing_parent_set_to_zero(dumps, rw):
    staging, live = dumps
    live.conn.execute("UPDATE posts SET post_parent = '99' WHERE ID = '20'")
    ops, notes, _ = plan_bring(staging, live, "20", rw, IdAllocator(staging, live))
    rows = {r["ID"]: r for r in _inserts(ops, "posts")}
    assert rows["20"]["post_parent"] == "0"
    assert rows["21"]["post_parent"] == "20"
    assert any("99" in n and "parent" in n for n in notes)


def test_acf_reference_remapped(dumps, rw):
    staging, live = dumps
    _add_post(live, "50", "img", "attachment")
    _add_meta(live, "50", "_wp_attached_file", "2026/11/img.jpg")
    _add_post(live, "60", "Hero Image", "acf-field", 'a:1:{s:4:"type";s:5:"image";}', "field_img")
    _add_post(live, "61", "Hero Gallery", "acf-field", 'a:1:{s:4:"type";s:7:"gallery";}', "field_gal")
    _add_meta(live, "20", "hero_image", "50")
    _add_meta(live, "20", "_hero_image", "field_img")
    _add_meta(live, "20", "hero_gallery", 'a:2:{i:0;s:2:"50";i:1;s:2:"21";}')
    _add_meta(live, "20", "_hero_gallery", "field_gal")
    live.conn.execute("UPDATE posts SET post_content = '<img class=\"wp-image-50\">' WHERE ID = '20'")
    _add_post(staging, "50", "Staging Page", "page")

    ops, notes, idmap = plan_bring(staging, live, "20", rw, IdAllocator(staging, live))
    assert idmap["50"] == "62"
    meta = {(m["post_id"], m["meta_key"]): m["meta_value"] for m in _inserts(ops, "postmeta")}
    assert meta[("20", "hero_image")] == "62"
    assert meta[("20", "hero_gallery")] == 'a:2:{i:0;s:2:"62";i:1;s:2:"21";}'
    assert meta[("62", "_wp_attached_file")] == "2026/11/img.jpg"
    assert any("attachment img: live ID 50 -> staging ID 62" == n for n in notes)
    assert any("50" in n and "post_content" in n for n in notes)


def test_acf_unparseable_serialized_left_with_note(dumps, rw):
    staging, live = dumps
    _add_post(live, "61", "Hero Gallery", "acf-field", 'a:1:{s:4:"type";s:7:"gallery";}', "field_gal")
    _add_meta(live, "20", "hero_gallery", 'a:1:{i:0;s:2:"21";} ')
    _add_meta(live, "20", "_hero_gallery", "field_gal")
    ops, notes, _ = plan_bring(staging, live, "20", rw, IdAllocator(staging, live))
    meta = {m["meta_key"]: m["meta_value"] for m in _inserts(ops, "postmeta")}
    assert meta["hero_gallery"] == 'a:1:{i:0;s:2:"21";} '
    assert any("hero_gallery" in n for n in notes)


def test_use_live_replaces_meta_set(dumps, rw):
    staging, live = dumps
    _add_meta(staging, "10", "staging_only_key", "x")
    ops, notes = plan_use_live(staging, live, "10", rw, IdAllocator(staging, live))
    deletes = [(i, o) for i, o in enumerate(ops) if o.kind == "delete"]
    assert [(o.table, o.row) for _, o in deletes] == [
        ("posts", {"ID": "10"}),
        ("postmeta", {"post_id": "10"}),
        ("term_relationships", {"object_id": "10"}),
    ]
    first_insert = min(i for i, o in enumerate(ops) if o.kind == "insert")
    assert max(i for i, _ in deletes) < first_insert
    post = _inserts(ops, "posts")[0]
    assert post["ID"] == "10"
    assert post["post_content"] == "<p>About our firm. Visit https://staging.example.test/contact</p>"
    assert _inserts(ops, "postmeta") == [{"post_id": "10", "meta_key": "_edit_last", "meta_value": "1"}]
    assert _inserts(ops, "term_relationships") == [{"object_id": "10", "term_taxonomy_id": "1"}]
    assert _inserts(ops, "terms") == []


def test_row_live_changed_keeps_staging_pk(dumps, rw):
    staging, live = dumps
    d = next(r for r in diff_table(staging, live, "options", rw) if r.key == ("blogname",))
    ops, notes = plan_row_live(d, staging, live, IdAllocator(staging, live), {})
    assert [(o.kind, o.table, o.row) for o in ops] == [
        ("delete", "options", {"option_id": "3"}),
        ("insert", "options", {"option_id": "3", "option_name": "blogname", "option_value": "Example Live", "autoload": "yes"}),
    ]


def test_row_live_only_user_then_usermeta_maps_via_id_map(dumps, rw):
    staging, live = dumps
    staging.conn.execute("INSERT INTO users (_ord, ID, user_login, user_email) VALUES (9, '2', 'carol', 'c@example.test')")
    alloc = IdAllocator(staging, live)
    id_map = {}
    bob = next(r for r in diff_table(staging, live, "users", rw) if r.key == ("bob",))
    ops, notes = plan_row_live(bob, staging, live, alloc, id_map)
    assert ops[0].row["ID"] == "3" and id_map == {("users", "2"): "3"}
    assert any("bob" in n and "3" in n for n in notes)
    meta = next(r for r in diff_table(staging, live, "usermeta", rw) if r.key[0] == "bob")
    ops, notes = plan_row_live(meta, staging, live, alloc, id_map)
    assert [(o.kind, o.table, o.row) for o in ops] == [
        ("insert", "usermeta", {"user_id": "3", "meta_key": "wp_capabilities", "meta_value": 'a:1:{s:10:"subscriber";b:1;}'}),
    ]


def test_row_live_unmappable_usermeta_skipped(dumps, rw):
    staging, live = dumps
    meta = next(r for r in diff_table(staging, live, "usermeta", rw) if r.key[0] == "bob")
    ops, notes = plan_row_live(meta, staging, live, IdAllocator(staging, live), {})
    assert ops == []
    assert any("bob" in n for n in notes)


def test_row_live_only_plugin_row_keeps_free_pk(dumps, rw):
    staging, live = dumps
    d = diff_table(staging, live, "gf_entry", rw)[0]
    id_map = {}
    ops, notes = plan_row_live(d, staging, live, IdAllocator(staging, live), id_map)
    assert [(o.kind, o.row["id"]) for o in ops] == [("insert", "5")]
    assert notes == []


def test_shared_attachment_inserted_once(dumps, rw):
    alloc = IdAllocator(*dumps)
    plan_bring(*dumps, "20", rw, alloc)
    ops, notes, idmap = plan_bring(*dumps, "21", rw, alloc)
    assert ops == [] and idmap == {}
    assert any("21" in n and "already" in n for n in notes)


def test_use_live_refuses_type_collision(dumps, rw):
    with pytest.raises(ValueError):
        plan_use_live(*dumps, "30", rw, IdAllocator(*dumps))


def _term_diffs(staging, live, rw):
    return [next(r for r in diff_table(staging, live, base, rw) if r.key == ("services", "category"))
            for base in ("terms", "term_taxonomy")]


def test_row_live_term_then_bring_reuses_term(dumps, rw):
    alloc, id_map = IdAllocator(*dumps), {}
    tt_id = None
    for d in _term_diffs(*dumps, rw):
        ops, _ = plan_row_live(d, *dumps, alloc, id_map)
        if d.table == "term_taxonomy":
            tt_id = ops[0].row["term_taxonomy_id"]
            assert ops[0].row["term_id"] == id_map[("terms", "6")]
    ops, notes, _ = plan_bring(*dumps, "20", rw, alloc)
    assert _inserts(ops, "terms") == [] and _inserts(ops, "term_taxonomy") == []
    assert _inserts(ops, "term_relationships") == [{"object_id": "20", "term_taxonomy_id": tt_id}]


def test_bring_then_row_live_term_skipped(dumps, rw):
    alloc, id_map = IdAllocator(*dumps), {}
    plan_bring(*dumps, "20", rw, alloc)
    for d in _term_diffs(*dumps, rw):
        ops, notes = plan_row_live(d, *dumps, alloc, id_map)
        assert ops == [] and any("already" in n for n in notes)


def test_reference_remapped_regardless_of_order(dumps, rw):
    staging, live = dumps
    live.conn.execute("UPDATE postmeta SET meta_value = '30' WHERE post_id = '20' AND meta_key = 'hero_link'")
    alloc = IdAllocator(staging, live)
    alloc.reserve_posts(["20", "30"])
    first, _, _ = plan_bring(staging, live, "20", rw, alloc)
    second, _, idmap = plan_bring(staging, live, "30", rw, alloc)
    meta = {m["meta_key"]: m["meta_value"] for m in _inserts(first, "postmeta") if m["post_id"] == "20"}
    assert idmap == {"30": "41"} and meta["hero_link"] == "41"
    assert [p["ID"] for p in _inserts(first + second, "posts")] == ["20", "21", "41"]


def test_reference_to_collision_not_brought_is_noted(dumps, rw):
    staging, live = dumps
    live.conn.execute("UPDATE postmeta SET meta_value = '30' WHERE post_id = '20' AND meta_key = 'hero_link'")
    ops, notes, _ = plan_bring(staging, live, "20", rw, IdAllocator(staging, live))
    assert any("hero_link" in n and "30" in n for n in notes)


def test_author_mapped_through_inserted_user(dumps, rw):
    staging, live = dumps
    alloc = IdAllocator(staging, live)
    bob = next(r for r in diff_table(staging, live, "users", rw) if r.key == ("bob",))
    plan_row_live(bob, staging, live, alloc, {})
    ops, notes, _ = plan_bring(staging, live, "20", rw, alloc)
    assert _inserts(ops, "posts")[0]["post_author"] == "2"
    assert not any("bob" in n for n in notes)


def test_use_live_twice_emits_ops_once(dumps, rw):
    alloc = IdAllocator(*dumps)
    plan_use_live(*dumps, "10", rw, alloc)
    ops, notes = plan_use_live(*dumps, "10", rw, alloc)
    assert ops == [] and any("already" in n for n in notes)


def test_use_live_after_bring_emits_no_delete(dumps, rw):
    alloc = IdAllocator(*dumps)
    plan_bring(*dumps, "10", rw, alloc)
    ops, notes = plan_use_live(*dumps, "10", rw, alloc)
    assert ops == [] and any("already" in n for n in notes)


def test_unbrought_reserved(dumps, rw):
    alloc = IdAllocator(*dumps)
    alloc.reserve_posts(["20", "30"])
    plan_bring(*dumps, "20", rw, alloc)
    assert alloc.unbrought_reserved() == ["30"]
