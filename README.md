# wp-site-compare

A local Windows tool that compares a staging WordPress site against the live site, in your browser, and writes a merged staging output folder.

## Why

Live keeps changing while staging is being built: new posts, form entries, edited pages, theme tweaks. If you push staging over live, those live changes are lost. This tool shows what changed on live, lets you pick what to bring into staging, and produces files you import into staging first. Nothing is sent to any server and nothing is pushed to live.

## Quick start

Either:

- Double-click `wp-site-compare.exe` (build it with `build.bat`, result is `dist/wp-site-compare.exe`), or
- From the repo: `.venv/Scripts/python run.py`

A console window opens and shows the URL, and your browser opens to it. Press Ctrl+C in the console (or close it) to quit.

## Inputs

All inputs are local files, and you can give any combination:

- Staging theme folder and live theme folder
- Staging `.sql` and live `.sql` (mysqldump files)
- Staging URL and live URL (used to remove domain-only differences)
- Staging and live table prefix (optional): detected from each dump, type one to override it

Use the Browse buttons or type the paths. Then click Compare.

## Defaults and "must decide"

- Changed posts, rows and files default to Keep staging.
- Live-only rows default to Use live (brought into staging). Press Keep staging (skip) on a row to leave it out.
- Live-only posts and live-only files have no default. Each one must be decided (Bring to staging or skip) before you can write the output.
- Staging-only items are never deleted. They always stay in the output.
- Noisy data is hidden by default (toggle to show): transients, the `cron` option, Action Scheduler, sessions, Wordfence logs, Yoast indexable tables, `post_modified` only changes, revisions and autosaves.

## Output folder

Written to `output/<YYYYMMDD-HHMMSS>/` next to the exe (or the current folder when run with Python), unless you choose another folder.

- `staging-merged.sql`: the full staging dump plus an appended block of your chosen changes.
- `theme/`: the staging theme with your chosen live files applied.
- `changes-report.md`: what was changed, the uploads you need to copy, and notes to review.
- `selections.json`: your inputs and choices. Use Reopen to restore them later.

## Applying the output

1. Import the SQL: `wp db import staging-merged.sql`, or use phpMyAdmin or Adminer. It is the full staging dump with a change block appended, so importing it replaces the staging database.
2. Copy `theme/` over the staging theme folder.
3. Copy the uploads listed under "Required uploads" in `changes-report.md` from live to staging.

## Limits

- No deletes: staging-only posts, rows and files always stay.
- IDs inside `post_content` (shortcodes, block attributes) are not rewritten when a post gets a new ID.
- Uploads are not copied, only listed.
- Multisite is not supported.
- Term counts are not recalculated. After the import, run `wp term recount <taxonomy>` with WP-CLI (for example `wp term recount category post_tag`).
- Dumps made with `--hex-blob` may not round-trip binary columns.

## Security

The server binds to 127.0.0.1 only and every API call needs a per-launch token. Site data stays on your machine. Temporary SQLite copies are created under `%TEMP%\wpcompare-*` and removed on exit. If you close the console window instead of pressing Ctrl+C, they can be left behind, so the next launch deletes any older than one day.

## Troubleshooting

- Antivirus may flag the exe. This is a common false positive for PyInstaller one-file apps. Build it yourself from this repo with `build.bat`, or run `python run.py`.
- If the browser does not open, open the URL shown in the console. Set `WPC_NO_BROWSER=1` to stop it opening automatically.
- If the Browse dialog fails, type the path instead.

## Tests

`.venv/Scripts/python -m pytest`

## Possible future updates

- A native C#/WPF desktop app, to replace the local web UI and the PyInstaller exe.
