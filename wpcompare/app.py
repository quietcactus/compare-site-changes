import atexit
import json
import os
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, jsonify, request

from wpcompare.files import html_diff
from wpcompare.output import UndecidedError, write_output
from wpcompare.phpser import pretty
from wpcompare.posts import post_detail
from wpcompare.session import Session, file_key, post_key, row_key

LABELS = ("Staging", "Live")
PATH_KEYS = ("staging_theme", "live_theme", "staging_sql", "live_sql")


def static_dir():
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "wpcompare", "static")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def default_output_dir():
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.getcwd()
    return os.path.join(base, "output", datetime.now().strftime("%Y%m%d-%H%M%S"))


def browse(kind):
    import tkinter
    from tkinter import filedialog

    root = tkinter.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        if kind == "sql":
            path = filedialog.askopenfilename(parent=root, filetypes=[("SQL dump", "*.sql"), ("All files", "*.*")])
        else:
            path = filedialog.askdirectory(parent=root)
    finally:
        root.destroy()
    return path or None


def _count(items, attr):
    out = {}
    for item in items:
        out[getattr(item, attr)] = out.get(getattr(item, attr), 0) + 1
    return out


def counts(session):
    out = {}
    rows = [d for ds in session.table_diffs.values() for d in ds]
    for prefix, items, attr in (("posts", session.posts, "state"), ("rows", rows, "status"),
                                ("files", session.file_diffs, "status")):
        per = _count(items, attr)
        for state in ("changed", "live_only", "staging_only", "collision"):
            if prefix == "posts" or state != "collision":
                out["%s_%s" % (prefix, state)] = per.get(state, 0)
    return out


def _row_text(row):
    return "\n".join("%s: %s" % (c, pretty(v)) for c, v in row.items()) if row else ""


def _read_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace")


def _report_notes(report_path):
    lines = _read_text(report_path).splitlines()
    notes = lines[lines.index("## Notes") + 1:]
    return sum(1 for line in notes if line.startswith("- ") and line != "- none")


def _clean_inputs(data):
    keys = PATH_KEYS + ("staging_url", "live_url", "staging_prefix", "live_prefix")
    inputs = {k: (str(data.get(k) or "").strip() or None) for k in keys}
    for key in ("staging_theme", "live_theme"):
        if inputs[key] and not os.path.isdir(inputs[key]):
            raise ValueError("%s is not a folder: %s" % (key.replace("_", " "), inputs[key]))
    for key in ("staging_sql", "live_sql"):
        if inputs[key] and not os.path.isfile(inputs[key]):
            raise ValueError("%s is not a file: %s" % (key.replace("_", " "), inputs[key]))
    return inputs


def create_app(port, token, workdir):
    app = Flask(__name__, static_folder=static_dir(), static_url_path="/static")
    session = Session()
    app.config["WPC_SESSION"] = session
    hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    @app.before_request
    def guard():
        # the API reads and writes local paths, so block other pages (CSRF) and DNS rebinding
        if request.host not in hosts:
            abort(403)
        if request.path.startswith("/api/") and not secrets.compare_digest(
                request.headers.get("X-WPC-Token", "").encode("utf-8"), token.encode("utf-8")):
            abort(403)

    @app.errorhandler(ValueError)
    def bad_request(e):
        return jsonify(error=str(e)), 400

    def compared():
        if not session.compared:
            raise ValueError("run a compare first")

    def compare(inputs):
        session.compare(workdir=workdir, **inputs)
        return {"counts": counts(session), "staging_url": session.inputs["staging_url"],
                "live_url": session.inputs["live_url"], "inputs": session.inputs,
                "undecided": len(session.undecided())}

    @app.get("/")
    def index():
        with open(os.path.join(static_dir(), "index.html"), encoding="utf-8") as f:
            return f.read().replace("{{TOKEN}}", token)

    @app.post("/api/browse")
    def api_browse():
        kind = (request.get_json(silent=True) or {}).get("kind")
        if kind not in ("folder", "sql"):
            raise ValueError("kind must be 'folder' or 'sql'")
        try:
            return {"path": browse(kind)}
        except Exception as e:
            # ImportError or TclError: no tkinter or no display, the user types the path instead
            return jsonify(error="file dialog unavailable (%s), type the path instead" % e), 501

    @app.post("/api/compare")
    def api_compare():
        return compare(_clean_inputs(request.get_json(silent=True) or {}))

    @app.post("/api/reopen")
    def api_reopen():
        path = str((request.get_json(silent=True) or {}).get("path") or "").strip()
        if not os.path.isfile(path):
            raise ValueError("selections file not found: %s" % path)
        try:
            saved = json.loads(_read_text(path))
            inputs, selections = saved["inputs"], saved["selections"]
            if not isinstance(inputs, dict) or not isinstance(selections, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise ValueError("not a selections.json file: %s" % path) from None
        result = compare(_clean_inputs(inputs))
        skipped = []
        for key, choice in selections.items():
            try:
                session.select(key, choice)
            except (KeyError, ValueError):
                skipped.append(key)
        result.update(skipped=skipped, undecided=len(session.undecided()))
        return result

    @app.get("/api/posts")
    def api_posts():
        return jsonify([{**p.__dict__, "key": post_key(p), "choice": session.selections.get(post_key(p)),
                         "selectable": post_key(p) in session.selections} for p in session.posts])

    @app.get("/api/posts/<post_id>/<post_type>")
    def api_post_detail(post_id, post_type):
        compared()
        if session.staging is None:
            abort(404)
        detail = post_detail(session.staging, session.live, post_id, post_type, session.rewrite, session.acf_fields)
        for name, entries in detail.items():
            show = pretty if name == "meta" else (lambda v: v)
            for e in entries:
                e["html"] = html_diff(show(e["staging"]), show(e["live"]), LABELS)
        return detail

    @app.get("/api/tables")
    def api_tables():
        out = []
        for table, diffs in session.table_diffs.items():
            per = _count(diffs, "status")
            out.append({"table": table, "changed": per.get("changed", 0), "live_only": per.get("live_only", 0),
                        "staging_only": per.get("staging_only", 0), "noise": sum(d.noise for d in diffs)})
        return jsonify(out)

    @app.get("/api/tables/<base>")
    def api_table(base):
        if base not in session.table_diffs:
            abort(404)
        noise = request.args.get("noise") == "1"
        return jsonify([{
            "key": row_key(d), "id": list(d.key), "status": d.status, "changed_cols": d.changed_cols,
            "noise": d.noise, "choice": session.selections.get(row_key(d)),
            "selectable": row_key(d) in session.selections,
            "html": html_diff(_row_text(d.staging), _row_text(d.live), LABELS),
        } for d in session.table_diffs[base] if noise or not d.noise])

    @app.get("/api/files")
    def api_files():
        return jsonify([{**f.__dict__, "key": file_key(f), "choice": session.selections.get(file_key(f)),
                         "selectable": file_key(f) in session.selections} for f in session.file_diffs])

    @app.get("/api/files/diff")
    def api_file_diff():
        # only paths from the compare result, so this cannot read arbitrary files
        f = next((f for f in session.file_diffs if f.path == request.args.get("path")), None)
        if f is None:
            abort(404)
        if f.binary:
            return {"html": None, "binary": True}
        side = [_read_text(Path(session.inputs[k]) / f.path) if f.status in ok else ""
                for k, ok in (("staging_theme", ("changed", "staging_only")), ("live_theme", ("changed", "live_only")))]
        return {"html": html_diff(side[0], side[1], LABELS), "binary": False}

    @app.post("/api/select")
    def api_select():
        data = request.get_json(silent=True) or {}
        try:
            session.select(data.get("key"), data.get("choice"))
        except KeyError:
            raise ValueError("unknown item %s" % data.get("key")) from None
        return {"undecided": len(session.undecided())}

    @app.post("/api/output")
    def api_output():
        out_dir = str((request.get_json(silent=True) or {}).get("out_dir") or "").strip() or default_output_dir()
        try:
            paths = write_output(session, out_dir)
        except UndecidedError as e:
            return jsonify(error=str(e), undecided=e.items), 409
        return {"paths": paths, "notes": _report_notes(paths["report"])}

    return app


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def clean_stale(temp_root=None, max_age=86400, now=None):
    # closing the console window skips atexit, so old session dirs hold leftover SQLite copies
    root = temp_root or tempfile.gettempdir()
    cutoff = (time.time() if now is None else now) - max_age
    for path in Path(root).glob("wpcompare-*"):
        try:
            if path.is_dir() and path.stat().st_mtime < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def main():
    clean_stale()
    port = _free_port()
    workdir = tempfile.mkdtemp(prefix="wpcompare-")
    app = create_app(port, secrets.token_urlsafe(32), workdir)

    def cleanup():
        app.config["WPC_SESSION"].close()
        shutil.rmtree(workdir, ignore_errors=True)

    atexit.register(cleanup)
    url = "http://127.0.0.1:%d/" % port
    print("wp-site-compare running at %s (close this window to quit)" % url)
    if not os.environ.get("WPC_NO_BROWSER"):
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    # threaded=False keeps each Tk file dialog on the request thread, one at a time
    # pinned so FLASK_DEBUG or a .env file can never turn on the Werkzeug debugger
    app.run(host="127.0.0.1", port=port, threaded=False, debug=False, load_dotenv=False, use_reloader=False)
