import json
import os
from pathlib import Path

import pytest

from tests.conftest import FIX
from wpcompare.app import clean_stale, create_app

PORT = 5123
TOKEN = "test-token"
FIXTURE_PATHS = {
    "staging_theme": str(FIX / "theme-staging"), "live_theme": str(FIX / "theme-live"),
    "staging_sql": str(FIX / "staging.sql"), "live_sql": str(FIX / "live.sql"),
}


@pytest.fixture
def app(tmp_path_factory):
    app = create_app(PORT, TOKEN, str(tmp_path_factory.mktemp("work")))
    yield app
    app.config["WPC_SESSION"].close()


@pytest.fixture
def client(app):
    app.config["SERVER_NAME"] = "127.0.0.1:%d" % PORT
    c = app.test_client()
    c.environ_base["HTTP_X_WPC_TOKEN"] = TOKEN
    return c


def test_compare_then_output_flow(client, tmp_path):
    r = client.post("/api/compare", json=FIXTURE_PATHS)
    assert r.status_code == 200 and r.json["counts"]["posts_live_only"] >= 1
    assert client.post("/api/output", json={"out_dir": str(tmp_path)}).status_code == 409
    for k in client.post("/api/output", json={"out_dir": str(tmp_path)}).json["undecided"]:
        client.post("/api/select", json={"key": k, "choice": "staging"})
    r = client.post("/api/output", json={"out_dir": str(tmp_path)})
    assert r.status_code == 200
    assert set(r.json["paths"]) == {"sql", "theme", "selections", "report"}
    assert isinstance(r.json["notes"], int)


def test_compare_passes_prefix_override(client, app):
    r = client.post("/api/compare", json={**FIXTURE_PATHS, "staging_prefix": " wp_ ", "live_prefix": "wpx_"})
    assert r.status_code == 200
    assert r.json["inputs"]["staging_prefix"] == "wp_" and r.json["inputs"]["live_prefix"] == "wpx_"
    assert app.config["WPC_SESSION"].live.prefix == "wpx_"


def test_reopen_restores_choices(client, tmp_path):
    client.post("/api/compare", json=FIXTURE_PATHS)
    assert client.post("/api/select", json={"key": "post:20:page", "choice": "live"}).status_code == 200
    for k in client.post("/api/output", json={"out_dir": str(tmp_path)}).json["undecided"]:
        client.post("/api/select", json={"key": k, "choice": "staging"})
    paths = client.post("/api/output", json={"out_dir": str(tmp_path)}).json["paths"]
    sel = json.loads(Path(paths["selections"]).read_text(encoding="utf-8"))
    sel["selections"]["row:gone:[\"x\"]"] = "live"
    reopen_file = tmp_path.parent / "reopen.json"
    reopen_file.write_text(json.dumps(sel), encoding="utf-8")

    client.post("/api/compare", json=FIXTURE_PATHS)
    post = next(p for p in client.get("/api/posts").json if p["key"] == "post:20:page")
    assert post["choice"] is None

    r = client.post("/api/reopen", json={"path": str(reopen_file)})
    assert r.status_code == 200
    assert r.json["skipped"] == ["row:gone:[\"x\"]"]
    post = next(p for p in client.get("/api/posts").json if p["key"] == "post:20:page")
    assert post["choice"] == "live"
    assert r.json["undecided"] == 0


def test_compare_bad_path(client):
    assert client.post("/api/compare", json={"staging_sql": "Z:/nope.sql"}).status_code == 400


def test_missing_token_forbidden(client):
    del client.environ_base["HTTP_X_WPC_TOKEN"]
    assert client.get("/api/posts").status_code == 403
    assert client.get("/api/posts", headers={"X-WPC-Token": "wrong"}).status_code == 403


def test_bad_host_forbidden(client):
    assert client.get("/", headers={"Host": "evil.test:%d" % PORT}).status_code == 403
    assert client.get("/api/posts", headers={"Host": "127.0.0.1:1"}).status_code == 403
    assert client.get("/", headers={"Host": "localhost:%d" % PORT}).status_code == 200


def test_index_has_token(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b'<meta name="wpc-token" content="test-token">' in r.data


def test_post_detail_has_html(client):
    client.post("/api/compare", json=FIXTURE_PATHS)
    post = next(p for p in client.get("/api/posts").json if p["state"] == "changed" and not p["noise"])
    r = client.get("/api/posts/%s/%s" % (post["id"], post["post_type"]))
    assert r.status_code == 200
    entries = r.json["fields"] + r.json["meta"] + r.json["terms"]
    assert entries and all("<table" in e["html"] for e in entries)


def test_tables_files_and_select(client):
    client.post("/api/compare", json=FIXTURE_PATHS)
    tables = client.get("/api/tables").json
    assert tables and {"table", "changed", "live_only", "staging_only", "noise"} <= set(tables[0])
    rows = client.get("/api/tables/%s?noise=1" % tables[0]["table"]).json
    assert rows and all("<table" in r["html"] and "choice" in r for r in rows)
    files = client.get("/api/files").json
    changed = next(f for f in files if f["status"] == "changed" and not f["binary"])
    assert "<table" in client.get("/api/files/diff", query_string={"path": changed["path"]}).json["html"]
    assert client.get("/api/files/diff", query_string={"path": "../../secret.txt"}).status_code == 404
    assert client.post("/api/select", json={"key": "nope", "choice": "live"}).status_code == 400


def test_non_ascii_token_forbidden(client):
    assert client.get("/api/posts", headers={"X-WPC-Token": "t\u00e9st"}).status_code == 403


def test_browse_bad_kind(client):
    assert client.post("/api/browse", json={"kind": "exe"}).status_code == 400


def test_output_into_non_empty_dir(client, tmp_path):
    client.post("/api/compare", json=FIXTURE_PATHS)
    for k in client.post("/api/output", json={"out_dir": str(tmp_path)}).json["undecided"]:
        client.post("/api/select", json={"key": k, "choice": "staging"})
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    r = client.post("/api/output", json={"out_dir": str(tmp_path)})
    assert r.status_code == 400 and "not empty" in r.json["error"]


def test_clean_stale_removes_only_old_wpcompare_dirs(tmp_path):
    old, new, other = tmp_path / "wpcompare-old", tmp_path / "wpcompare-new", tmp_path / "other-old"
    for d in (old, new, other):
        d.mkdir()
        (d / "x.sqlite").write_text("data")
    now = 10 * 86400
    for d, mtime in ((old, now - 2 * 86400), (new, now - 3600), (other, now - 2 * 86400)):
        os.utime(d, (mtime, mtime))
    clean_stale(str(tmp_path), now=now)
    assert not old.exists()
    assert new.exists() and other.exists()
