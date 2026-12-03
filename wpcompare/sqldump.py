import re
from dataclasses import dataclass

CHUNK = 1 << 20
ENCODING = {"encoding": "utf-8-sig", "errors": "surrogateescape", "newline": ""}

_QUOTE_END = {q: re.compile(r"[\\" + q + "]") for q in ("'", '"', "`")}
_CREATE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`((?:[^`]|``)+)`", re.I)
_PK = re.compile(r"PRIMARY\s+KEY\s*\(([^)]*)\)", re.I)
_COLUMN = re.compile(r"`((?:[^`]|``)+)`")
_INSERT = re.compile(
    r"(?:INSERT|REPLACE)\s+(?:IGNORE\s+)?INTO\s+(?:`(?:[^`]|``)+`\.)?`((?:[^`]|``)+)`\s*(?:\(([^)]*)\))?\s*VALUES\s*", re.I
)
_STRING = {
    q: re.compile(q + r"((?:[^" + q + r"\\]|\\.|" + q + q + ")*)" + q, re.S)
    for q in ("'", '"')
}
_INTRODUCER = re.compile(r"_[A-Za-z0-9]+\s*(?=['\"])")
_BARE = re.compile(r"[^,)\s]+")
_ESCAPE = {q: re.compile(r"\\(.)|" + q + q, re.S) for q in ("'", '"')}
_UNESCAPES = {"0": "\0", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a"}
_LITERAL_ESCAPES = {"\\": "\\\\", "'": "\\'", "\n": "\\n", "\r": "\\r", "\0": "\\0", "\x1a": "\\Z"}


@dataclass
class Table:
    name: str
    columns: list[str]
    pk: list[str]
    create_sql: str


def sql_literal(v):
    if v is None:
        return "NULL"
    return "'" + "".join(_LITERAL_ESCAPES.get(c, c) for c in v) + "'"


def _statements(f):
    """Yield statements with comments removed; only the current statement is held."""
    parts = []
    state = "normal"
    quote = ""
    text = ""
    while True:
        chunk = f.read(CHUNK)
        eof = not chunk
        text += chunk
        # hold back 2 chars so two/three char tokens never straddle chunks
        limit = len(text) if eof else len(text) - 2
        i = 0
        start = 0
        while i < limit:
            if state == "normal":
                c = text[i]
                if c in "'\"`":
                    state, quote = "quote", c
                    i += 1
                elif c == ";":
                    parts.append(text[start:i])
                    yield "".join(parts)
                    parts = []
                    i += 1
                    start = i
                elif c == "#" or (c == "-" and text[i + 1:i + 2] == "-" and text[i + 2:i + 3] in (" ", "\t", "\n", "\r", "")):
                    parts.append(text[start:i])
                    state = "line"
                    i += 1
                elif c == "/" and text[i + 1:i + 2] == "*":
                    parts.append(text[start:i])
                    state = "block"
                    i += 2
                else:
                    i += 1
            elif state == "quote":
                m = _QUOTE_END[quote].search(text, i, limit)
                if not m:
                    i = limit
                elif m.group() == "\\" and quote != "`":
                    i = m.end() + 1
                else:
                    state = "normal"
                    i = m.end()
            elif state == "line":
                j = text.find("\n", i, limit)
                if j < 0:
                    i = limit
                else:
                    state = "normal"
                    i = start = j
            else:
                j = text.find("*/", i, limit + 1)
                if j < 0:
                    i = limit
                else:
                    state = "normal"
                    i = start = j + 2
        if state in ("normal", "quote"):
            parts.append(text[start:i])
        text = text[i:]
        if eof:
            break
    tail = "".join(parts).strip()
    if tail:
        yield tail


def _unquote(s, quote):
    return _ESCAPE[quote].sub(lambda m: _UNESCAPES.get(m.group(1), m.group(1)) if m.group(1) else quote, s)


def _parse_create(stmt):
    m = _CREATE.match(stmt)
    columns = []
    pk = []
    for line in stmt.splitlines()[1:]:
        line = line.strip()
        if line.startswith("`"):
            columns.append(_COLUMN.match(line).group(1).replace("``", "`"))
        else:
            pm = _PK.match(line)
            if pm:
                pk = [n.replace("``", "`") for n in _COLUMN.findall(pm.group(1))]
    return Table(m.group(1).replace("``", "`"), columns, pk, stmt)


def _parse_values(s, i):
    """Yield one list of values per parenthesised tuple in s starting at i."""
    try:
        yield from _parse_tuples(s, i)
    except IndexError:
        raise ValueError("truncated VALUES list") from None


def _parse_tuples(s, i):
    n = len(s)
    while i < n:
        while i < n and s[i] in " \t\r\n,":
            i += 1
        if i >= n:
            return
        if s[i] != "(":
            raise ValueError("unexpected %r in VALUES" % s[i:i + 20])
        i += 1
        row = []
        while True:
            while s[i] in " \t\r\n":
                i += 1
            b = _INTRODUCER.match(s, i)
            if b:
                i = b.end()
            if s[i] in "'\"":
                m = _STRING[s[i]].match(s, i)
                if not m:
                    raise ValueError("unterminated string in VALUES")
                row.append(_unquote(m.group(1), s[i]))
            else:
                m = _BARE.match(s, i)
                if not m:
                    raise ValueError("bad token %r in VALUES" % s[i:i + 20])
                row.append(None if m.group().upper() == "NULL" else m.group())
            i = m.end()
            while s[i] in " \t\r\n":
                i += 1
            i += 1
            if s[i - 1] == ")":
                break
            if s[i - 1] != ",":
                raise ValueError("expected , or ) in VALUES")
        yield row


def iter_dump(path):
    tables = {}
    with open(path, "r", **ENCODING) as f:
        for stmt in _statements(f):
            stmt = stmt.strip()
            head = stmt[:20].upper()
            if head.startswith("CREATE") and _CREATE.match(stmt):
                table = _parse_create(stmt)
                tables[table.name] = table
                yield "table", table
            elif head.startswith(("INSERT", "REPLACE")):
                m = _INSERT.match(stmt)
                if not m:
                    raise ValueError("unsupported INSERT/REPLACE: %r" % stmt[:80])
                name = m.group(1).replace("``", "`")
                listed = [n.replace("``", "`") for n in _COLUMN.findall(m.group(2) or "")]
                table = tables.get(name)
                order = None
                if listed and table and listed != table.columns:
                    unknown = [c for c in listed if c not in table.columns]
                    if unknown:
                        raise ValueError("INSERT into %s lists unknown columns %s" % (name, unknown))
                    order = [listed.index(c) if c in listed else None for c in table.columns]
                for row in _parse_values(stmt, m.end()):
                    if order is not None:
                        if len(row) != len(listed):
                            raise ValueError("INSERT into %s: value count does not match column list" % name)
                        row = [None if k is None else row[k] for k in order]
                    yield "row", (name, row)
