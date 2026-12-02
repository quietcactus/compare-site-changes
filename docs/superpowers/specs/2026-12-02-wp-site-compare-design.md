# WP Site Compare - Design

Date: 2026-12-02
Status: reviewed, awaiting user approval

## Intent

Staging WordPress sites get pushed over live. Before that push, we need to know
what changed on live since staging was cloned (client edits, new posts, plugin
writes) so nothing gets silently overwritten. This tool compares a staging copy
against a live copy, shows every difference, and lets the user pull selected
live content into a new, merged staging output that is then imported/deployed.

Users: PaperStreet developers, on Windows, working entirely locally.

## Goals

- Compare two folders (usually two theme folders, any directory works) file by file.
- Compare two MySQL dump files (`.sql`, from WP Engine / WP-CLI / phpMyAdmin).
- Focus on `wp_posts`: list changed pages/posts/CPT posts by title and type, with
  side-by-side content diffs.
- Also diff every other table, row by row.
- Let the user act on differences:
  - Post exists only on live: bring it (and its related data) into staging.
  - Post exists on both but differs: pick which version to keep.
  - Other table rows: pick live or staging per row.
  - Theme files: pick live or staging per file.
- Write results to a separate output folder. Inputs are never modified.
- Clean, easy-to-read UI.

## Non-goals

- Connecting to live servers, SSH, or running MySQL databases. Input is files only.
- Importing the output SQL. The user imports it themselves.
- Pushing anything from staging to live.
- Merging within a single file or post (line-level cherry-picking). Choices are whole file / whole post / whole row.
- Non-WordPress sites (folder diff still works, DB view assumes WP schema).
- Multisite-specific handling (v1).

## Anti-goals (failure even if it "works")

- Corrupting serialized PHP data (breaks widgets, ACF, theme options).
- Bringing a post over without its postmeta / terms, so it shows up broken.
- ID collisions that overwrite an unrelated staging post.
- A diff list so noisy (URL differences, transients, cron) that real changes get lost.
- Uploading site data anywhere. Everything stays on the machine.

## Approach (decided)

Considered:

1. **Python local web app, packaged as a single `.exe`** (chosen). Double-click
   starts a local server on `127.0.0.1` and opens the browser. Python handles
   large dumps well and has `phpserialize`. Browser gets a ready-made
   side-by-side diff viewer. Trade-off: browser tab instead of own window,
   ~30MB exe, possible antivirus false positives from PyInstaller.
2. **Electron desktop app.** Own window, Monaco diff editor. Trade-off: ~150MB,
   more build plumbing, more custom code for serialized data.
3. **Native C#/WPF app.** Most native feel. Trade-off: most code, diff UI built
   nearly from scratch. **User wants to revisit this later**: record it in the
   README under "Possible future updates".

## How it works

### Inputs (chosen in the UI)

- Staging theme folder, live theme folder (optional pair).
- Staging `.sql`, live `.sql` (optional pair).
- Output folder (default: `<tool dir>/output/<timestamp>/`).
- Staging site URL and live site URL (auto-detected from `wp_options` `siteurl`
  in each dump, editable).
- Table prefix (auto-detected, editable; not always `wp_`).

Either pair can be run alone.

### File compare

- Walk both folders, match by relative path.
- Status per file: added on live, missing on live, changed, identical (hidden).
- Changed files default to `Keep staging`. Live-only files have no pre-selected
  choice; the user decides each one (builder call, matches posts).
- Ignore by default: `.git`, `node_modules`, `.DS_Store`, `*.map`, editable list.
- Text files: side-by-side diff. Binary files (images, fonts): show "changed" with size/hash only.
- Line ending (CRLF vs LF) and BOM differences are normalized for comparison and
  shown as a single "whitespace only" flag, not a full-file diff.

### DB compare

- Parse both dumps (mysqldump `INSERT` format, extended and single inserts).
  Stream the file; dumps can be hundreds of MB.
- Row matching (builder call): auto-increment IDs drift after the clone, so core
  tables match on natural keys, not raw IDs:
  - `options`: `option_name`
  - `postmeta`: `post_id` + `meta_key` (+ occurrence index for repeated keys)
  - `usermeta`: `user_id` + `meta_key`; `termmeta`: `term_id` + `meta_key`
  - `terms` + `term_taxonomy`: `slug` + `taxonomy`
  - `users`: `user_login`
  - `posts`: see Posts view
  - all other tables: primary key. A live-only row whose key is taken on
    staging is inserted with a new auto-increment ID (remapped, reported).
- Table prefix detected per dump; prefixes may differ. Tables are mapped by
  their unprefixed name and live rows are written under the staging prefix.
- Before comparing, replace the live URL with the staging URL in live values
  (serialization-safe: unserialize, replace, reserialize with correct lengths).
  This removes the domain noise.
- Noisy data hidden by default (toggle to show): `_transient_*` and
  `_site_transient_*` options, `cron` option, `wp_actionscheduler_*`,
  sessions, `wp_wfls*` / Wordfence logs, Yoast indexable tables,
  `post_modified` / `post_modified_gmt` only changes, revisions
  (`post_type = revision`), autosaves. List is editable.
- Tables present in only one dump are listed as such.

### Posts view (main screen)

- List grouped by post type (page, post, each CPT): title, ID, status, and badge:
  `only on live`, `only on staging`, `changed`.
- Selecting a post shows side-by-side diffs of `post_title`, `post_content`,
  `post_excerpt`, `post_status`, slug, plus its postmeta (ACF fields shown by
  field name) and assigned terms.
- Actions: `Keep staging` (default for changed posts), `Use live`, and for
  live-only posts `Bring to staging`. Live-only posts have no pre-selected
  choice: they are flagged and the user must decide each one (decided by user).
- No deletes (decided by user): staging-only posts, rows and files always stay
  in the output. `Use live` is only offered where live has something.
- Matching posts across the two dumps (builder call): same ID and same
  `post_type` = same post; a slug change shows as a diff. Same ID but different
  `post_type` = collision: two different posts (one only-on-live, one
  only-on-staging), flagged.
- `Use live` on a post that exists on both sides (builder call): the output gets
  live's exact version, meaning the row, its full postmeta set and its full term
  set are replaced. Staging-only meta/terms for that post are dropped.

### Other tables view

- Table list with counts of differing rows.
- Row diff per table, column-level highlighting, serialized values shown unserialized (pretty-printed).
- Per row: `Keep staging` / `Use live`. Default for changed rows: `Keep staging`.
- Live-only rows (form entries, comments, users, plugin data): `Use live`
  (brought into staging) by default, user can untick (decided by user). Hidden
  noisy tables are excluded from this default.

### Bringing a live post into staging

Copies the `wp_posts` row plus: all its `wp_postmeta` rows, its
`wp_term_relationships` (and any `wp_terms` / `wp_term_taxonomy` it needs that
staging lacks), its featured image and attachment rows it references.
If its ID is free on staging, keep the ID. If taken, assign the next free ID and
rewrite `post_parent` of its children and `_thumbnail_id`-style references
among the rows being copied. Report every ID that was remapped.
Remap reach (builder call): `post_parent`, `_thumbnail_id`, and ACF field values
whose field type is a post reference (post_object, relationship, gallery, image,
file, page_link), including serialized arrays. IDs inside `post_content` (block
attributes, shortcodes) are not rewritten; any remapped ID found there is listed
in the report for manual checking. If the post's author does not exist on
staging, it is assigned to the first administrator and reported. Parents and
comments are not pulled in automatically; a missing parent is reported.
Attachment files themselves (`wp-content/uploads`) are not copied; the tool lists
which upload paths are needed.

### Output (separate folder, inputs untouched)

- `staging-merged.sql`: the full staging dump with the chosen live rows applied
  (replaced/inserted). Live values carry the staging URL (the rewritten form),
  so it imports onto staging with no search-replace. Importable as-is.
- `theme/`: full copy of the staging theme with the chosen live files applied.
- `changes-report.html` (or `.md`): every applied choice, remapped IDs, required
  upload files.
- `selections.json`: saved choices, so a session can be reopened.

## Constraints

- Windows 10/11, fully local, binds to `127.0.0.1` only.
- Single `.exe` (PyInstaller); no Python install needed by the user.
- Python 3.12+, small dependency set (web framework, `phpserialize`); frontend
  uses an existing diff library (e.g. diff2html), no frontend build step.
- Dumps up to ~1GB should work without loading everything into the browser.

## Left to the builder

- Web framework choice (Flask / FastAPI / stdlib), frontend structure.
- SQL dump parser details (hand-written tokenizer for mysqldump format is expected).
- Exact noisy-table default list beyond what is named above.
- Report format (HTML vs Markdown).
- Test fixtures: small hand-made staging/live dump pair and theme pair.

## README must include

- How to run, inputs, what the output folder contains, how to import the SQL.
- "Possible future updates": native C#/WPF desktop app (option 3 above).
