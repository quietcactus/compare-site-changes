import pytest

from wpcompare.sqldump import iter_dump, sql_literal


def test_parses_tricky_values(tmp_path):
    sql = (
        "/*!40101 SET NAMES utf8mb4 */;\n"
        "-- comment line\n"
        "CREATE TABLE `wp_options` (\n"
        "  `option_id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,\n"
        "  `option_name` varchar(191) NOT NULL DEFAULT '',\n"
        "  `option_value` longtext NOT NULL,\n"
        "  PRIMARY KEY (`option_id`)\n"
        ") ENGINE=InnoDB;\n"
        "INSERT INTO `wp_options` VALUES "
        "(1,'a;b','it\\'s),(x'),(2,'line\\nbreak','back\\\\slash'),(3,'n',NULL);\n"
    )
    p = tmp_path / "d.sql"
    p.write_text(sql, encoding="utf-8")
    items = list(iter_dump(str(p)))
    table = items[0][1]
    assert table.name == "wp_options"
    assert table.columns == ["option_id", "option_name", "option_value"]
    assert table.pk == ["option_id"]
    rows = [r[1][1] for r in items if r[0] == "row"]
    assert rows == [["1", "a;b", "it's),(x"], ["2", "line\nbreak", "back\\slash"], ["3", "n", None]]


def test_insert_with_column_list(tmp_path):
    sql = (
        "CREATE TABLE `t` (\n"
        "  `a` int NOT NULL,\n"
        "  `b` int NOT NULL,\n"
        "  PRIMARY KEY (`a`)\n"
        ");\n"
        "INSERT INTO `t` (`a`,`b`) VALUES ('1','2');\n"
        "INSERT INTO `t` (`b`,`a`) VALUES ('4',3),(0x05,NULL);\n"
    )
    p = tmp_path / "d.sql"
    p.write_text(sql, encoding="utf-8")
    rows = [r[1] for r in iter_dump(str(p)) if r[0] == "row"]
    assert rows == [("t", ["1", "2"]), ("t", ["3", "4"]), ("t", [None, "0x05"])]


def test_insert_unknown_column(tmp_path):
    sql = "CREATE TABLE `t` (\n  `a` int\n);\nINSERT INTO `t` (`zz`) VALUES (1);\n"
    p = tmp_path / "d.sql"
    p.write_text(sql, encoding="utf-8")
    with pytest.raises(ValueError):
        list(iter_dump(str(p)))


def test_sql_literal_roundtrip():
    assert sql_literal(None) == "NULL"
    assert sql_literal("it's\n\\") == "'it\\'s\\n\\\\'"


@pytest.mark.parametrize("chunk", [1, 2, 3, 7])
def test_chunk_boundaries(tmp_path, monkeypatch, chunk):
    monkeypatch.setattr("wpcompare.sqldump.CHUNK", chunk)
    sql = (
        "-- c; 'x\n/* a;b */CREATE TABLE `t` (\n  `a` text\n);\n"
        "INSERT INTO `t` VALUES ('x\\\\','y''z;'); # tail\n"
    )
    p = tmp_path / "d.sql"
    p.write_text(sql, encoding="utf-8")
    rows = [r[1][1] for r in iter_dump(str(p)) if r[0] == "row"]
    assert rows == [["x\\", "y'z;"]]
