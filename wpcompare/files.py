import difflib
import os
import shutil
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

DEFAULT_IGNORE = [".git", "node_modules", ".DS_Store", "*.map"]
BOM = b"\xef\xbb\xbf"


@dataclass
class FileDiff:
    path: str
    status: str
    whitespace_only: bool = False
    binary: bool = False


def inside(path, root):
    """True when path is root or below it, after resolving both."""
    path, root = Path(path).resolve(), Path(root).resolve()
    return path == root or root in path.parents


def _files(root, ignore):
    """posix rel path -> absolute path; symlinks are neither followed nor listed."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _ignored(d, ignore) and not os.path.islink(os.path.join(dirpath, d)))
        for name in filenames:
            full = os.path.join(dirpath, name)
            if not _ignored(name, ignore) and not os.path.islink(full):
                out[Path(os.path.relpath(full, root)).as_posix()] = full
    return out


def _ignored(segment, ignore):
    return any(fnmatchcase(segment, p) for p in ignore)


def _normalize(data):
    if data.startswith(BOM):
        data = data[len(BOM):]
    return data.replace(b"\r\n", b"\n")


def diff_folders(staging_dir, live_dir, ignore=DEFAULT_IGNORE):
    s_files, l_files = _files(staging_dir, ignore), _files(live_dir, ignore)
    out = []
    for path in sorted(set(s_files) | set(l_files)):
        if path not in l_files:
            out.append(FileDiff(path, "staging_only"))
            continue
        if path not in s_files:
            out.append(FileDiff(path, "live_only"))
            continue
        with open(s_files[path], "rb") as f:
            s = f.read()
        with open(l_files[path], "rb") as f:
            l = f.read()
        if s == l:
            continue
        binary = b"\0" in s[:8192] or b"\0" in l[:8192]
        ws = not binary and _normalize(s) == _normalize(l)
        out.append(FileDiff(path, "changed", ws, binary))
    return out


def html_diff(a, b, labels):
    return difflib.HtmlDiff(wrapcolumn=100).make_table(
        (a or "").splitlines(), (b or "").splitlines(), labels[0], labels[1], context=True
    )


def write_theme(out_dir, staging_dir, live_dir, use_live):
    target = Path(out_dir) / "theme"
    if inside(out_dir, staging_dir) or inside(out_dir, live_dir):
        raise ValueError("output folder %s is inside an input theme folder" % out_dir)
    if target.exists():
        raise ValueError("%s already exists" % target)
    for path in use_live:
        if not inside(target / path, target):
            raise ValueError("file path %s leaves the theme folder" % path)
    shutil.copytree(staging_dir, target, symlinks=True)
    for path in use_live:
        dest = target / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(live_dir) / path, dest)
    return str(target)
