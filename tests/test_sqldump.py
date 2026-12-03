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


def _rows(tmp_path, sql):
    p = tmp_path / "d.sql"
    p.write_bytes(sql.encode("utf-8"))
    return [r[1][1] for r in iter_dump(str(p)) if r[0] == "row"]


def test_other_quote_not_collapsed(tmp_path):
    assert _rows(tmp_path, "INSERT INTO `t` VALUES ('<a alt=\"\">x',\"it''s\");\n") == [['<a alt="">x', "it''s"]]


def test_crlf_preserved(tmp_path):
    assert _rows(tmp_path, "INSERT INTO `t` VALUES ('r1\r\nr2');\n") == [["r1\r\nr2"]]


def test_replace_and_db_qualified(tmp_path):
    sql = "REPLACE INTO `t` VALUES (1);\nINSERT INTO `db`.`t` VALUES (2);\n"
    assert _rows(tmp_path, sql) == [["1"], ["2"]]


def test_unsupported_insert_raises(tmp_path):
    with pytest.raises(ValueError):
        _rows(tmp_path, "INSERT INTO t2 SELECT * FROM t;\n")


@pytest.mark.parametrize("tail", ["(1,'a'", "(1,", "(1", "("])
def test_truncated_tuple_raises(tmp_path, tail):
    with pytest.raises(ValueError):
        _rows(tmp_path, "INSERT INTO `t` VALUES " + tail)


def test_charset_introducer(tmp_path):
    assert _rows(tmp_path, "INSERT INTO `t` VALUES (_utf8mb4'z',_binary 'b',_latin1 \"q\");\n") == [["z", "b", "q"]]


def test_bom_before_create(tmp_path):
    p = tmp_path / "d.sql"
    p.write_bytes(b"\xef\xbb\xbfCREATE TABLE `t` (\n  `a` int\n);\n")
    assert [i[0] for i in iter_dump(str(p))] == ["table"]
