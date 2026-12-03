"""End-to-end runs on mysqldump-style fixtures: alphabetical tables, AUTO_INCREMENT ids, zero dates."""
from pathlib import Path

import pytest

from tests.conftest import FIX
from wpcompare.dbdiff import RowDiff
from wpcompare.ops import IdAllocator, plan_row_live
from wpcompare.output import write_output
from wpcompare.posts import load_acf_json
from wpcompare.session import Session
from wpcompare.workspace import Dump

REAL = {
    "staging_sql": str(FIX / "real-staging.sql"), "live_sql": str(FIX / "real-live.sql"),
    "staging_theme": str(FIX / "real-theme-staging"), "live_theme": str(FIX / "real-theme-live"),
}
CHOICES = {"post:50:post": "live", "post:51:post": "live", "post:61:post": "staging",
           "file:acf-json/group_x.json": "live"}


@pytest.fixture
def real(tmp_path):
    s = Session()
    s.compare(workdir=str(tmp_path / "work"), **REAL)
    for key, choice in CHOICES.items():
        s.select(key, choice)
    paths = write_output(s, str(tmp_path / "out"))
    staging = (FIX / "real-staging.sql").read_text(encoding="utf-8")
    sql = Path(paths["sql"]).read_text(encoding="utf-8")
    assert sql.startswith(staging)
    yield s, sql[len(staging):], Path(paths["report"]).read_text(encoding="utf-8")
    s.close()


def _section(report, title):
    return report.split("## " + title + "\n")[1].split("\n## ")[0]


def test_block_sets_sql_mode_before_any_statement(real):
    _, block, _ = real
    mode = block.index("/*!40101 SET SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;")
    first = min(i for i in (block.find("CREATE TABLE"), block.find("INSERT INTO")) if i >= 0)
    assert mode < first
    assert "'Client Draft', '', 'draft', '', '2026-11-20 10:00:00', '0000-00-00 00:00:00'" in block


def test_live_only_category_with_parent(real):
    _, block, report = real
    assert "INSERT INTO `wp_terms` (`term_id`, `name`, `slug`, `term_group`) VALUES ('4', 'Clients', 'clients', '0');" in block
    assert "VALUES ('3', 'Client News', 'client-news', '0');" in block
    tt = "INSERT INTO `wp_term_taxonomy` (`term_taxonomy_id`, `term_id`, `taxonomy`, `description`, `parent`, `count`) VALUES "
    assert tt + "('4', '4', 'category', '', '0', '0');" in block
    assert tt + "('3', '3', 'category', '', '4', '1');" in block
    assert "INSERT INTO `wp_term_relationships` (`object_id`, `term_taxonomy_id`, `term_order`) VALUES ('62', '3', '0');" in block
    assert "category/client-news not on staging" not in report
    applied = _section(report, "Live versions applied")
    assert "row term_taxonomy clients / category" in applied and "row terms client-news / category" in applied


def test_unmappable_term_parent_set_to_zero(tmp_path):
    with Dump.load(FIX / "real-staging.sql", str(tmp_path / "s.db")) as staging, \
            Dump.load(FIX / "real-live.sql", str(tmp_path / "l.db")) as live:
        row = {"term_taxonomy_id": "9", "term_id": "1", "taxonomy": "category", "description": "", "parent": "99",
               "count": "0"}
        d = RowDiff("term_taxonomy", ("uncategorized", "category"), "live_only", None, row)
        ops, notes = plan_row_live(d, staging, live, IdAllocator(staging, live), {})
    assert ops[0].row["parent"] == "0"
    assert any("parent" in n and "99" in n for n in notes)


def test_comments_follow_their_post(real):
    _, block, report = real
    cols = ("INSERT INTO `wp_comments` (`comment_ID`, `comment_post_ID`, `comment_author`, `comment_date`, "
            "`comment_date_gmt`, `comment_content`, `comment_approved`, `comment_parent`, `user_id`) VALUES ")
    date = "'2026-11-10 09:00:00', '2026-11-10 09:00:00'"
    assert cols + "('8', '62', 'Visitor', %s, 'Great news', '1', '0', '1');" % date in block
    assert cols + "('9', '62', 'Visitor', %s, 'Agreed', '1', '8', '0');" % date in block
    assert "Promo comment" not in block
    meta = "INSERT INTO `wp_commentmeta` (`meta_id`, `comment_id`, `meta_key`, `meta_value`) VALUES "
    assert meta + "('2', '8', 'akismet_result', 'false');" in block
    assert "('3', '10'," not in block
    notes = _section(report, "Notes")
    assert "post Old Promo (live ID 61)" in notes
    skipped = _section(report, "Skipped (see notes)")
    assert "row comments 10" in skipped and "row commentmeta 3" in skipped
    applied = _section(report, "Live versions applied")
    assert "row comments 10" not in applied and "row comments 8" in applied


def test_acf_json_fields_remap_post_refs(real):
    _, block, report = real
    meta = "INSERT INTO `wp_postmeta` (`post_id`, `meta_key`, `meta_value`) VALUES "
    assert meta + "('51', 'related_post', '62');" in block
    assert meta + "('51', 'links_0_page', '62');" in block
    assert meta + "('51', 'legacy_ref', '50');" in block
    notes = _section(report, "Notes")
    assert "meta legacy_ref = 50 may reference post 50; check by hand" in notes
    assert "meta promo_ref = 61 may reference post 61; check by hand" in notes
    assert "meta related_post" not in notes and "meta links_0_page" not in notes


def test_load_acf_json_walks_nested_and_prefers_live(tmp_path):
    staging = tmp_path / "s" / "acf-json"
    staging.mkdir(parents=True)
    (staging / "group_y.json").write_text(
        '{"fields": [{"key": "field_rel", "label": "Old", "name": "related_post", "type": "text"},'
        ' {"key": "field_only_staging", "label": "S", "name": "s", "type": "file"}]}', encoding="utf-8")
    (staging / "broken.json").write_text("{", encoding="utf-8")
    fields = load_acf_json(REAL["live_theme"], str(tmp_path / "s"))
    assert fields["field_rel"] == {"label": "Related post", "type": "post_object"}
    assert fields["field_links_page"]["type"] == "page_link"
    assert fields["field_hero_image"]["type"] == "image"
    assert fields["field_only_staging"]["type"] == "file"


def test_rewrite_failures_listed_only_for_written_rows(real):
    _, _, report = real
    failures = _section(report, "URL rewrite failures")
    assert 'options broken_widget: a:1:{s:3:"url";s:2:"https://example.test/x";}' in failures
    assert 'postmeta 51/broken_meta: a:1:{' in failures
    assert "_transient_broken" not in failures and "61/broken_meta" not in failures
    assert "URL rewrite failures during compare: 4" in _section(report, "Counts")


def test_prefix_override_is_honored(tmp_path):
    sql = tmp_path / "in" / "staging.sql"
    sql.parent.mkdir()
    extra = ("\nCREATE TABLE `wpx_options` (\n  `option_id` bigint unsigned NOT NULL AUTO_INCREMENT,\n"
             "  `option_name` varchar(191) NOT NULL DEFAULT '',\n  `option_value` longtext NOT NULL,\n"
             "  PRIMARY KEY (`option_id`)\n);\nINSERT INTO `wpx_options` VALUES (1,'siteurl','https://other.test');\n")
    sql.write_text((FIX / "real-staging.sql").read_text(encoding="utf-8") + extra, encoding="utf-8")
    with Dump.load(sql, str(tmp_path / "d.db")) as d:
        assert d.prefix == "wp_"
    s = Session()
    try:
        s.compare(workdir=str(tmp_path / "work"), staging_sql=str(sql), live_sql=REAL["live_sql"],
                  staging_prefix="wpx_", live_prefix="wp_")
        assert s.staging.prefix == "wpx_" and s.live.prefix == "wp_"
        assert s.inputs["staging_prefix"] == "wpx_" and s.inputs["staging_url"] == "https://other.test"
    finally:
        s.close()
