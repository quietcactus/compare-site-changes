# WP Site Compare Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local Windows tool (single `.exe`, browser UI) that diffs a staging vs live WordPress site (theme folders + `.sql` dumps) and writes a merged staging output folder from the user's per-post / per-row / per-file choices.

**Architecture:** Python package `wpcompare`. Each dump is streamed once into its own SQLite workspace file (stdlib `sqlite3`) so 1GB dumps never sit in memory. Diff logic reads the two workspaces; choices become a list of SQL ops appended to a copy of the staging dump. Flask serves a vanilla HTML/JS UI on `127.0.0.1`; diffs are rendered server-side with stdlib `difflib.HtmlDiff`.

**Tech Stack:** Python 3.12+, Flask, phpserialize, pytest, PyInstaller. Stdlib: sqlite3, difflib, tkinter (file pickers), webbrowser.

**Spec:** `docs/superpowers/specs/2026-12-02-wp-site-compare-design.md`

## Global Constraints

- Windows 10/11, fully local, server binds `127.0.0.1` only.
- Single `.exe` via PyInstaller; user needs no Python install.
- Inputs are never modified. All writes go to the output folder (default `<tool dir>/output/<timestamp>/`).
- No deletes of staging-only posts, rows or files. `Use live` only offered where live has something.
- Defaults: changed post/row/file = `staging`; live-only post = undecided (must be decided); live-only file = undecided (must be decided); live-only row in non-noise table = `live`.
- Live values are rewritten live URL -> staging URL (serialization-safe) before diffing and in output.
- No em or en dashes anywhere (code, comments, UI copy, docs). 2-space indent in JS/CSS/HTML, 4-space in Python (PEP 8). Class names use dashes.
- Conventional Commits: `type(scope): description`.

## Review Focus

1. Dump strings containing `;`, `),(`, `\'`, `\\`, newlines and `/*! */` comments must parse to the exact original values. Test in Task 1.
2. Serialized values with multibyte UTF-8 (e.g. `é`, curly quotes) must get byte-correct `s:N:` lengths after URL replace. Test in Task 3.
3. A corrupt serialized value must be left untouched (not plain-replaced, which would break it further) and flagged. Test in Task 3.
4. URLs stored JSON-escaped (`https:\/\/live.com`, block editor / Elementor data) must be rewritten too. Test in Task 3.
5. Writing output while live-only posts or files are undecided must be refused with the list of undecided items, not silently treated as `staging`. Test in Task 7.

---

## File Structure

```
wpcompare/
  __init__.py
  sqldump.py     # stream-parse mysqldump: CREATE TABLE + INSERT rows; sql_literal()
  workspace.py   # Dump: load .sql into SQLite, prefix + siteurl detection, row access
  phpser.py      # serialization-safe URL replace, pretty display of serialized values
  dbdiff.py      # natural keys, noise rules, per-table row diff
  posts.py       # post list, post detail diff (fields, meta w/ ACF labels, terms)
  ops.py         # Op type, IdAllocator, plan_use_live / plan_bring / plan_row_live
  files.py       # folder diff, html file diff, theme output
  output.py      # write staging-merged.sql, theme/, changes-report.md, selections.json
  session.py     # Session: holds dumps, diffs, selections, defaults, undecided check
  app.py         # Flask routes + browse dialogs + main()
  static/index.html, static/app.js, static/app.css
run.py           # entry point for PyInstaller
build.bat        # PyInstaller one-file build
requirements.txt
README.md
tests/
  fixtures/staging.sql, fixtures/live.sql
  fixtures/theme-staging/, fixtures/theme-live/
  test_sqldump.py, test_workspace.py, test_phpser.py, test_dbdiff.py,
  test_posts.py, test_ops.py, test_files.py, test_output.py, test_app.py
```

Values are kept as the dump gives them: every cell is `str` or `None` (SQL NULL). Numbers stay strings.

---

### Task 1: Project setup + SQL dump parser

**Files:**
- Create: `requirements.txt`, `wpcompare/__init__.py`, `wpcompare/sqldump.py`, `tests/test_sqldump.py`, `.gitignore`

**Interfaces:**
- Produces:
  - `@dataclass Table: name: str; columns: list[str]; pk: list[str]; create_sql: str`
  - `iter_dump(path: str) -> Iterator[tuple[str, Table | tuple[str, list[str | None]]]]` yields `("table", Table)` on each `CREATE TABLE`, `("row", (table_name, values))` for every row of every `INSERT`.
  - `sql_literal(v: str | None) -> str`: `NULL` or single-quoted MySQL-escaped string.

- [ ] **Step 1: Init repo + deps**

`git init`. `requirements.txt`: `flask`, `phpserialize`, `pytest`, `pyinstaller`. `.gitignore`: `output/`, `build/`, `dist/`, `__pycache__/`, `*.sqlite`, `.venv/`. `python -m venv .venv && .venv/Scripts/pip install -r requirements.txt`.

- [ ] **Step 2: Write failing tests**

```python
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

def test_insert_with_column_list(tmp_path): ...
    # "INSERT INTO `t` (`a`,`b`) VALUES ('1','2');" yields values in the dump's order;
    # the column list must match table.columns or the row is reordered to table.columns.

def test_sql_literal_roundtrip():
    assert sql_literal(None) == "NULL"
    assert sql_literal("it's\n\\") == "'it\\'s\\n\\\\'"
```

- [ ] **Step 3: Run to verify fail**

Run: `.venv/Scripts/python -m pytest tests/test_sqldump.py -v` - Expected: FAIL (import error).

- [ ] **Step 4: Implement `iter_dump` and `sql_literal`**

Read the file in 1MB text chunks (`encoding="utf-8", errors="surrogateescape"`, write back with the same). Statement splitter is a char state machine: states `normal`, `in_quote(q)` with backslash escape, `line_comment` (`-- ` / `#` to newline), `block_comment` (`/* */`, includes `/*! */`). A statement ends at `;` in `normal`. For `CREATE TABLE` statements: columns are lines starting with a backtick name; `PRIMARY KEY (...)` gives pk. For `INSERT INTO ... VALUES`: tuple parser over the values text, tokens: `NULL`, unquoted number/hex (`0x...`, keep as text), `_binary '...'`, quoted string with MySQL unescapes `\0 \' \" \b \n \r \t \Z \\ \% \_`. Do not accumulate whole dump; keep only the current statement.

- [ ] **Step 5: Run tests, expect PASS**

- [ ] **Step 6: Commit**

`git add -A && git commit -m "feat(sqldump): stream-parse mysqldump tables and rows"`

---

### Task 2: Workspace (dump into SQLite) + test fixtures

**Files:**
- Create: `wpcompare/workspace.py`, `tests/test_workspace.py`, `tests/fixtures/staging.sql`, `tests/fixtures/live.sql`

**Interfaces:**
- Consumes: `iter_dump`, `Table`.
- Produces:
  - `class Dump:` `load(sql_path: str, db_path: str) -> Dump` (classmethod); attributes `sql_path: str`, `prefix: str`, `siteurl: str | None`, `tables: dict[str, Table]` keyed by **base name** (prefix stripped, e.g. `"posts"`); `rows(base: str) -> Iterator[dict[str, str | None]]`; `find(base: str, where: dict[str, str]) -> list[dict]`; `max_id(base: str, col: str) -> int`; `full_name(base: str) -> str`.

- [ ] **Step 1: Write fixtures**

Hand-written mysqldump files, ~60 lines each. Staging prefix `wp_`, siteurl `https://staging.example.test`. Live prefix `wpx_`, siteurl `https://example.test`. Tables: `options`, `posts`, `postmeta`, `terms`, `term_taxonomy`, `term_relationships`, `users`, `gf_entry`. Content to include (later tasks rely on these exact IDs):
- Post 10 `page` "About": live `post_content` differs and contains `https://example.test/contact`; only `post_modified` differs otherwise in post 11.
- Post 20 `page` "New Live Page": live only, has `_thumbnail_id` = 21, ACF meta `hero_link` (= post 10) with `_hero_link` = `field_abc`, term `services`/`category`.
- Post 21 `attachment`: live only.
- Post 30: staging `page` "Staging Draft", live `post` "Other" (collision).
- Post 31 `revision`: live only (noise).
- `acf-field` post 40 on both: `post_name` `field_abc`, serialized content with `"type";s:11:"post_object"`.
- Option `blogname` differs; option `_transient_x` live only (noise); option `widget_text` serialized containing live URL with `é`.
- `gf_entry` row id 5 live only.
- User `bob` live only (author of post 20).

- [ ] **Step 2: Failing tests**

```python
def test_load_detects_prefix_and_siteurl(tmp_path):
    d = Dump.load(FIX / "live.sql", str(tmp_path / "l.sqlite"))
    assert d.prefix == "wpx_"
    assert d.siteurl == "https://example.test"
    assert "posts" in d.tables and d.full_name("posts") == "wpx_posts"
    assert d.find("posts", {"ID": "20"})[0]["post_title"] == "New Live Page"
    assert d.max_id("posts", "ID") == 40
```

- [ ] **Step 3: Run, expect FAIL**

- [ ] **Step 4: Implement `Dump`**

One SQLite table per dump table, named by base name, all columns `TEXT`, plus `_ord INTEGER` insert order; index on pk columns. Prefix = full name of the table ending in `options` that has an `option_name` column, minus `options`. Siteurl = `option_value` where `option_name='siteurl'`, trailing `/` stripped. `executemany` in batches of 1000.

- [ ] **Step 5: Run, expect PASS; commit** `feat(workspace): load dumps into sqlite workspaces`

---

### Task 3: Serialization-safe URL rewrite

**Files:**
- Create: `wpcompare/phpser.py`, `tests/test_phpser.py`

**Interfaces:**
- Produces:
  - `replace_url(value: str | None, old: str, new: str) -> tuple[str | None, bool]` returns `(new_value, ok)`; `ok=False` means value looked serialized but failed to parse and was returned unchanged.
  - `make_rewriter(old: str, new: str) -> Callable[[dict], dict]` applies `replace_url` to every value of a row dict; collects failures in `rewriter.failures: list[str]`.
  - `pretty(value: str | None) -> str` unserialized values as indented text (else value as is).

- [ ] **Step 1: Failing tests**

```python
def test_plain():
    assert replace_url("see https://example.test/a", "https://example.test", "https://staging.example.test")[0] == "see https://staging.example.test/a"

def test_serialized_multibyte_lengths():
    v = 'a:1:{s:4:"text";s:26:"café https://example.test";}'
    out, ok = replace_url(v, "https://example.test", "https://s.example.test")
    assert ok and out == 'a:1:{s:4:"text";s:28:"café https://s.example.test";}'

def test_json_escaped():
    out, _ = replace_url('{"u":"https:\\/\\/example.test\\/x"}', "https://example.test", "https://s.example.test")
    assert out == '{"u":"https:\\/\\/s.example.test\\/x"}'

def test_corrupt_serialized_untouched():
    v = 'a:1:{s:4:"text";s:99:"https://example.test";}'
    assert replace_url(v, "https://example.test", "https://s.example.test") == (v, False)

def test_old_url_not_present_is_noop(): ...  # returns (value, True) identical object
```

- [ ] **Step 2: Run, expect FAIL**

- [ ] **Step 3: Implement**

Serialized check: regex `^(a|O|s|i|b|d|N):`. Parse with `phpserialize.loads(value.encode("utf-8"), decode_strings=False, object_hook=phpserialize.phpobject)`, walk recursively replacing in `bytes` values (both `old` and its `\/`-escaped form), `phpserialize.dumps` back, decode utf-8. Nested serialized strings inside values: recurse via `replace_url` on the decoded string. Non-serialized: plain `str.replace` for both forms. Byte strings that are not valid UTF-8: keep with `surrogateescape`.

- [ ] **Step 4: PASS; commit** `feat(phpser): serialization-safe url rewrite`

---

### Task 4: Table diff (natural keys + noise)

**Files:**
- Create: `wpcompare/dbdiff.py`, `tests/test_dbdiff.py`

**Interfaces:**
- Consumes: `Dump`, `make_rewriter`.
- Produces:
  - `NATURAL_KEYS: dict[str, list[str]] = {"options": ["option_name"], "postmeta": ["post_id", "meta_key", "#"], "usermeta": ["user_id", "meta_key", "#"], "termmeta": ["term_id", "meta_key", "#"], "terms": ["slug", "@taxonomy"], "term_taxonomy": ["@slug", "taxonomy"], "users": ["user_login"]}` where `"#"` = occurrence index of that (post_id, meta_key) in `_ord` order, `"@x"` = joined value (terms <-> term_taxonomy on term_id).
  - `POST_TABLES = {"posts", "postmeta", "term_relationships"}` (handled by posts view, excluded from `diff_all`).
  - `NOISE_TABLES: list[str]` glob patterns on base names: `actionscheduler_*`, `wfls*`, `wf*`, `yoast_indexable*`, `yoast_seo_links`, `*_sessions`, `wc_sessions`, `redirection_logs`, `redirection_404`. Noise options: `_transient_*`, `_site_transient_*`, `cron`, `rewrite_rules`.
  - `@dataclass RowDiff: table: str; key: tuple; status: str ("changed" | "live_only" | "staging_only"); staging: dict | None; live: dict | None; changed_cols: list[str]; noise: bool`
  - `diff_table(staging: Dump, live: Dump, base: str, rewrite) -> list[RowDiff]`
  - `diff_all(staging, live, rewrite) -> dict[str, list[RowDiff]]` every base table in either dump except `POST_TABLES`; tables only in one dump give all rows as live_only / staging_only.

- [ ] **Step 1: Failing tests** (against fixtures, rewriter live->staging URL)

```python
def test_options_matched_by_name_and_url_noise_removed(dumps):
    d = {r.key: r for r in diff_table(*dumps, "options", rw)}
    assert d[("blogname",)].status == "changed"
    assert ("siteurl",) not in d and ("home",) not in d      # equal after rewrite
    assert d[("_transient_x",)].noise is True
    assert ("widget_text",) not in d                          # differs only by URL

def test_auto_increment_id_not_compared(dumps): ...  # same option_name, different option_id => not in diff
def test_live_only_row_in_plugin_table(dumps):
    rows = diff_table(*dumps, "gf_entry", rw)
    assert [(r.key, r.status) for r in rows] == [(("5",), "live_only")]
```

- [ ] **Step 2: FAIL. Step 3: Implement.** Natural-keyed tables: build key -> row dicts for both sides, compare all columns except the table's auto-increment pk. Other tables: key = pk tuple, compare all columns. Rewrite live row before compare.
- [ ] **Step 4: PASS; commit** `feat(dbdiff): row diff with natural keys and noise rules`

---

### Task 5: Posts view model

**Files:**
- Create: `wpcompare/posts.py`, `tests/test_posts.py`

**Interfaces:**
- Consumes: `Dump`, rewriter, `pretty`.
- Produces:
  - `@dataclass PostSummary: id: str; post_type: str; title: str; status: str; state: str ("changed" | "live_only" | "staging_only" | "collision"); noise: bool`
  - `list_posts(staging, live, rewrite) -> list[PostSummary]` (collision gives two entries: one `live_only`-like with `state="collision"` per side; `id` same, `post_type` differs).
  - `post_detail(staging, live, post_id: str, side_type: str | None, rewrite) -> dict` with keys `fields`, `meta`, `terms`; each a list of `{"label": str, "staging": str | None, "live": str | None}`, only differing entries.
  - `acf_label(dump, post_id, meta_key) -> str` returns `"<field label> (<meta_key>)"` when `_<meta_key>` points to an `acf-field` post, else `meta_key`.
  - `acf_field_type(dump, post_id, meta_key) -> str | None` (used by Task 6).
- Compared fields: `post_title, post_content, post_excerpt, post_status, post_name, post_parent, menu_order`. Ignored meta keys: `_edit_lock`, `_edit_last`. Noise: `post_type == "revision"`, or only `post_modified`/`post_modified_gmt` differ.

- [ ] **Step 1: Failing tests**

```python
def test_states(dumps):
    s = {(p.id, p.post_type): p for p in list_posts(*dumps, rw)}
    assert s[("10", "page")].state == "changed"
    assert s[("11", "page")].noise is True
    assert s[("20", "page")].state == "live_only"
    assert s[("30", "page")].state == "collision" and s[("30", "post")].state == "collision"
    assert s[("31", "revision")].noise is True

def test_detail_has_acf_label_and_terms(dumps):
    d = post_detail(*dumps, "20", "page", rw)
    assert any(m["label"].endswith("(hero_link)") and m["staging"] is None for m in d["meta"])
    assert {"label": "category", "staging": None, "live": "services"} in d["terms"]
```

- [ ] **Step 2: FAIL. Step 3: Implement. Step 4: PASS. Step 5: commit** `feat(posts): post list and post detail diff`

---

### Task 6: Change ops (use live, bring over, row live) with ID remap

**Files:**
- Create: `wpcompare/ops.py`, `tests/test_ops.py`

**Interfaces:**
- Consumes: `Dump`, `RowDiff`, `acf_field_type`, rewriter.
- Produces:
  - `@dataclass Op: kind: str ("delete" | "insert"); table: str (base name); row: dict` (for delete, `row` = where-columns).
  - `class IdAllocator(staging, live)`: `next(base: str, col: str) -> str`, starts above max of both dumps.
  - `plan_use_live(staging, live, post_id, rewrite) -> tuple[list[Op], list[str]]`: delete staging posts row, its postmeta, its term_relationships; insert live row, live postmeta (omit `meta_id`), live term relationships mapped to staging `term_taxonomy_id` (create missing terms via allocator).
  - `plan_bring(staging, live, post_id, rewrite, alloc) -> tuple[list[Op], list[str], dict[str, str]]` returns ops, notes, id_map (live id -> new id). Copies post + postmeta + terms + attachments it references (`_thumbnail_id`, ACF image/gallery/file values). Keeps ID if free on staging, else allocates. Rewrites `post_parent`, `_thumbnail_id`, ACF post-reference fields (types `post_object, relationship, gallery, image, file, page_link`, incl. serialized arrays) through `id_map`. Notes: remapped IDs, remapped IDs found in `post_content`, missing parent, author missing (assigned to first user with `wp_capabilities` containing `administrator`), required upload paths (`_wp_attached_file`).
  - `plan_row_live(diff: RowDiff, staging: Dump, alloc) -> list[Op]`: changed = delete staging row by its pk, insert live values with staging's pk; live_only = insert, pk allocated if taken (note).

- [ ] **Step 1: Failing tests**

```python
def test_bring_keeps_free_id_and_brings_attachment(dumps):
    ops, notes, idmap = plan_bring(*dumps, "20", rw, IdAllocator(*dumps))
    inserted = [(o.table, o.row.get("ID")) for o in ops if o.kind == "insert" and o.table == "posts"]
    assert ("posts", "20") in inserted and ("posts", "21") in inserted
    assert any("uploads" in n or "_wp_attached_file" in n for n in notes)
    assert any("bob" in n for n in notes)   # author missing on staging

def test_bring_remaps_taken_id(dumps):
    ops, notes, idmap = plan_bring(*dumps, "30", rw, IdAllocator(*dumps))   # collision id
    assert idmap["30"] == "41"
    assert any("30" in n and "41" in n for n in notes)

def test_acf_reference_remapped(): ...  # build case where hero_link target is remapped; meta value updated
def test_use_live_replaces_meta_set(dumps): ...  # delete ops for postmeta post_id=10 precede live inserts
def test_row_live_changed_keeps_staging_pk(dumps): ...  # blogname: delete option_id=<staging>, insert same option_id
```

- [ ] **Step 2: FAIL. Step 3: Implement. Step 4: PASS. Step 5: commit** `feat(ops): plan live-to-staging changes with id remap`

---

### Task 7: Folder diff, session, output writer

**Files:**
- Create: `wpcompare/files.py`, `wpcompare/session.py`, `wpcompare/output.py`, `tests/test_files.py`, `tests/test_output.py`, `tests/fixtures/theme-staging/`, `tests/fixtures/theme-live/`

**Interfaces:**
- Produces (files.py):
  - `DEFAULT_IGNORE = [".git", "node_modules", ".DS_Store", "*.map"]`
  - `@dataclass FileDiff: path: str (posix rel); status: str ("changed" | "live_only" | "staging_only"); whitespace_only: bool; binary: bool`
  - `diff_folders(staging_dir, live_dir, ignore=DEFAULT_IGNORE) -> list[FileDiff]` (identical omitted; CRLF/LF and BOM normalized; binary = contains NUL in first 8KB)
  - `html_diff(a: str | None, b: str | None, labels: tuple[str, str]) -> str` via `difflib.HtmlDiff(wrapcolumn=100).make_table(..., context=True)` (shared with posts/rows in the UI)
  - `write_theme(out_dir, staging_dir, live_dir, use_live: list[str])`: copytree staging to `out_dir/theme`, then copy chosen live files over.
- Produces (session.py):
  - `class Session`: `compare(staging_theme, live_theme, staging_sql, live_sql, staging_url=None, live_url=None, workdir)`; attributes `posts`, `table_diffs`, `file_diffs`, `selections: dict[str, str | None]`; `select(key, choice)`; `undecided() -> list[str]`; `build_ops() -> tuple[list[Op], list[str]]`.
  - Selection keys: `post:<id>:<post_type>`, `row:<base>:<json.dumps(key)>`, `file:<path>`. Choices: `"staging"`, `"live"`, `None`. Defaults per Global Constraints; noise rows default `staging`.
- Produces (output.py):
  - `write_output(session, out_dir: str) -> dict[str, str]` paths written. Raises `UndecidedError(items: list[str])` if `session.undecided()` is non-empty.
  - `staging-merged.sql` = staging dump copied byte for byte, then appended block: `SET FOREIGN_KEY_CHECKS=0;`, `START TRANSACTION;`, each op as `DELETE FROM `<staging full name>` WHERE ...;` / `INSERT INTO `<staging full name>` (cols) VALUES (...);` via `sql_literal`, `COMMIT;`.
  - `changes-report.md`: every applied choice, notes from ops, URL-rewrite failures, required uploads.
  - `selections.json`: `{"inputs": {...}, "selections": {...}}`.

- [ ] **Step 1: Theme fixtures**: `style.css` (changed), `functions.php` (CRLF on live only, else identical), `template-new.php` (live only), `img/logo.png` (binary, changed), `node_modules/x.js` (ignored).
- [ ] **Step 2: Failing tests**

```python
def test_folder_diff():
    d = {f.path: f for f in diff_folders(STG, LIVE)}
    assert d["style.css"].status == "changed"
    assert d["functions.php"].whitespace_only is True
    assert d["template-new.php"].status == "live_only"
    assert d["img/logo.png"].binary is True
    assert not any(p.startswith("node_modules") for p in d)

def test_output_refused_when_undecided(session, tmp_path):
    with pytest.raises(UndecidedError) as e:
        write_output(session, str(tmp_path))
    assert "post:20:page" in e.value.items and "file:template-new.php" in e.value.items

def test_output_written(session, tmp_path):
    for k in session.undecided():
        session.select(k, "live")
    paths = write_output(session, str(tmp_path))
    sql = open(paths["sql"], encoding="utf-8").read()
    assert sql.startswith(open(STAGING_SQL, encoding="utf-8").read())
    assert "INSERT INTO `wp_posts`" in sql and "wpx_" not in sql.split("START TRANSACTION;")[1]
    assert (tmp_path / "theme" / "template-new.php").exists()
    assert "Staging Draft" in open(STAGING_SQL).read()   # input untouched
```

- [ ] **Step 3: FAIL. Step 4: Implement. Step 5: PASS. Step 6: commit** `feat(output): folder diff, session and merged output writer`

Optional end-to-end check, if a local MySQL is available: import `staging-merged.sql` into an empty DB with no errors. Skip if no MySQL; say so in the task report.

---

### Task 8: Flask API + UI

**Files:**
- Create: `wpcompare/app.py`, `wpcompare/static/index.html`, `wpcompare/static/app.js`, `wpcompare/static/app.css`, `tests/test_app.py`

**Interfaces:**
- Consumes: `Session`, `html_diff`, `post_detail`, `write_output`, `UndecidedError`.
- Produces routes (JSON unless noted):
  - `GET /` index.html
  - `POST /api/browse` `{"kind": "folder" | "sql"}` -> `{"path": str | null}` (tkinter dialog, topmost, on main-thread-safe Tk instance)
  - `POST /api/compare` `{staging_theme, live_theme, staging_sql, live_sql, staging_url?, live_url?}` -> `{counts: {...}, staging_url, live_url}`; 400 with message on missing/invalid paths
  - `GET /api/posts` -> list of PostSummary + `choice`
  - `GET /api/posts/<id>/<post_type>` -> `{fields, meta, terms}` each entry with `html` from `html_diff`
  - `GET /api/tables` -> `[{table, changed, live_only, staging_only, noise}]`; `GET /api/tables/<base>?noise=0|1` -> rows with `html` and `choice`
  - `GET /api/files` / `GET /api/files/diff?path=` -> list / `{html}`
  - `POST /api/select` `{key, choice}`; `POST /api/output` `{out_dir?}` -> paths, 409 `{undecided: [...]}`
  - `POST /api/reopen` `{"path": selections.json}` -> reruns compare with its `inputs`, then applies its `selections` (keys no longer present are reported, not applied)
  - `main()`: pick free port, `webbrowser.open`, `app.run(host="127.0.0.1")`.
- UI layout:

```
+--------------------------------------------------------------------------------+
| Staging theme [....][Browse]  Live theme [....][Browse]                        |
| Staging .sql  [....][Browse]  Live .sql  [....][Browse]  URLs: stg -> live     |
| [Compare]                            3 undecided   [Write output]              |
+-------------------+------------------------------------------------------------+
| Posts | Tables | Files                                                         |
| [ ] show noise    |  About (page #10)     [Keep staging] [Use live]            |
| page              |  post_content                                              |
|  * About   changed|  staging                     | live                        |
|  * New..  live only|  ...side by side diff...                                   |
| post ...          |  Meta: Hero Link (hero_link) ...                           |
+-------------------+------------------------------------------------------------+
```

  Badges: `changed` amber, `live only` blue, `staging only` grey, `collision` red; undecided items marked until chosen. System font, light theme, no build step, vanilla JS `fetch`.

- [ ] **Step 1: Failing tests** (Flask test client on fixtures)

```python
def test_compare_then_output_flow(client, tmp_path):
    r = client.post("/api/compare", json=FIXTURE_PATHS)
    assert r.status_code == 200 and r.json["counts"]["posts_live_only"] >= 1
    assert client.post("/api/output", json={"out_dir": str(tmp_path)}).status_code == 409
    for k in client.post("/api/output", json={"out_dir": str(tmp_path)}).json["undecided"]:
        client.post("/api/select", json={"key": k, "choice": "staging"})
    assert client.post("/api/output", json={"out_dir": str(tmp_path)}).status_code == 200

def test_reopen_restores_choices(client, tmp_path): ...
    # write output after choosing "live" for post:20:page, then /api/reopen on its selections.json;
    # GET /api/posts shows post 20 choice == "live"

def test_compare_bad_path(client):
    assert client.post("/api/compare", json={"staging_sql": "Z:/nope.sql"}).status_code == 400
```

- [ ] **Step 2: FAIL. Step 3: Implement API, then UI. Step 4: PASS.**
- [ ] **Step 5: Manual check:** `python run.py`, compare fixtures in browser, choose all undecided, write output, open report. Screenshot or describe result.
- [ ] **Step 6: Commit** `feat(app): flask api and comparison ui`

---

### Task 9: Packaging + README

**Files:**
- Create: `run.py`, `build.bat`, `README.md`

- [ ] **Step 1:** `run.py` calls `wpcompare.app.main()`. `build.bat`: `.venv\Scripts\pyinstaller --onefile --name wp-site-compare --add-data "wpcompare/static;wpcompare/static" run.py`. Static path resolved via `sys._MEIPASS` when frozen. Default output dir = folder of the `.exe` (`sys.executable` when frozen) + `output/<YYYYMMDD-HHMMSS>/`.
- [ ] **Step 2:** Run `build.bat`; launch `dist/wp-site-compare.exe`; browser opens; compare fixtures works.
- [ ] **Step 3:** README: what it does, run (`.exe` or `python run.py`), inputs, defaults and the "must decide" rule, output folder contents, importing `staging-merged.sql` (`wp db import` or phpMyAdmin), copying `theme/` and listed uploads, limits (no deletes, no IDs rewritten inside post_content, uploads not copied, multisite unsupported), antivirus false-positive note, **Possible future updates: native C#/WPF desktop app**.
- [ ] **Step 4: Commit** `build(package): pyinstaller exe and readme`
