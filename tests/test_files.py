import pytest

from tests.conftest import FIX
from wpcompare.files import diff_folders, html_diff, write_theme

STG = FIX / "theme-staging"
LIVE = FIX / "theme-live"


def test_folder_diff():
    d = {f.path: f for f in diff_folders(STG, LIVE)}
    assert d["style.css"].status == "changed"
    assert d["style.css"].whitespace_only is False
    assert d["functions.php"].whitespace_only is True
    assert d["template-new.php"].status == "live_only"
    assert d["img/logo.png"].binary is True
    assert not any(p.startswith("node_modules") for p in d)


def test_bom_and_nested_ignore(tmp_path):
    s, l = tmp_path / "s", tmp_path / "l"
    for root in (s, l):
        (root / "js").mkdir(parents=True)
        (root / "js" / "app.js.map").write_text(str(root))
    (s / "a.txt").write_bytes(b"x\n")
    (l / "a.txt").write_bytes(b"\xef\xbb\xbfx\n")
    (s / "only.txt").write_bytes(b"s")
    assert [(f.path, f.status, f.whitespace_only) for f in diff_folders(s, l)] == [
        ("a.txt", "changed", True), ("only.txt", "staging_only", False),
    ]


def test_html_diff_none_side():
    html = html_diff(None, "new line", ("staging", "live"))
    assert html.startswith("\n    <table") and "new&nbsp;line" in html


def test_write_theme(tmp_path):
    write_theme(tmp_path, STG, LIVE, ["template-new.php", "style.css"])
    out = tmp_path / "theme"
    assert (out / "template-new.php").read_bytes() == (LIVE / "template-new.php").read_bytes()
    assert (out / "style.css").read_bytes() == (LIVE / "style.css").read_bytes()
    assert (out / "functions.php").read_bytes() == (STG / "functions.php").read_bytes()
    with pytest.raises(ValueError):
        write_theme(tmp_path, STG, LIVE, [])


def test_write_theme_refuses_inside_input(tmp_path):
    with pytest.raises(ValueError):
        write_theme(STG / "out", STG, LIVE, [])
    assert not (STG / "out").exists()


def test_write_theme_refuses_escaping_path(tmp_path):
    with pytest.raises(ValueError):
        write_theme(tmp_path, STG, LIVE, ["../style.css"])
