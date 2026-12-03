import json
import re

import phpserialize

SERIALIZED = re.compile(r"^[aOsCEibdRr]:")


def _is_serialized(value):
    value = value.strip()
    if value == "N;":
        return True
    return bool(SERIALIZED.match(value)) and value[-1] in ";}"


def _forms(old, new):
    return ((old, new), (old.replace("/", "\\/"), new.replace("/", "\\/")))


def _plain(value, old, new):
    for o, n in _forms(old, new):
        value = re.sub(re.escape(o) + r"(?![A-Za-z0-9\-]|\.[A-Za-z0-9\-])", lambda _: n, value)
    return value


def _walk(node, old, new):
    """Return (node, changed, ok), mutating containers in place."""
    if isinstance(node, bytes):
        text = node.decode("utf-8", "surrogateescape")
        out, ok = replace_url(text, old, new)
        if not ok:
            return node, False, False
        return out.encode("utf-8", "surrogateescape"), out != text, True
    if isinstance(node, phpserialize.phpobject):
        _, changed, ok = _walk(node.__php_vars__, old, new)
        return node, changed, ok
    if isinstance(node, dict):
        changed = False
        for key, item in list(node.items()):
            item, c, ok = _walk(item, old, new)
            if not ok:
                return node, False, False
            if c:
                node[key] = item
                changed = True
        return node, changed, True
    return node, False, True


def replace_url(value, old, new):
    """Swap old for new in value, keeping PHP serialized lengths valid.

    Returns (new_value, ok). ok=False means the value looked serialized but
    could not be handled, and it is returned unchanged.
    """
    if value is None or not any(o in value for o, _ in _forms(old, new)):
        return value, True
    if not _is_serialized(value):
        return _plain(value, old, new), True
    try:
        data = phpserialize.loads(
            value.encode("utf-8", "surrogateescape"),
            decode_strings=False,
            object_hook=phpserialize.phpobject,
        )
        raw = value.encode("utf-8", "surrogateescape")
        if phpserialize.dumps(data) != raw:
            return value, False
        data, changed, ok = _walk(data, old, new)
        if not ok:
            return value, False
        if not changed:
            return value, True
        return phpserialize.dumps(data).decode("utf-8", "surrogateescape"), True
    except Exception:
        return value, False


def make_rewriter(old, new):
    def rewrite(row, where=None):
        """where names the row, e.g. ("posts", "12"); failures are kept as (where, first 80 chars)."""
        out = {}
        for key, value in row.items():
            out[key], ok = replace_url(value, old, new)
            if not ok:
                rewrite.failures.append((where, value[:80]))
        return out

    rewrite.failures = []
    return rewrite


def _to_text(node):
    if isinstance(node, bytes):
        return node.decode("utf-8", "replace")
    if isinstance(node, phpserialize.phpobject):
        return {"__class__": _to_text(node.__name__), **_to_text(node.__php_vars__)}
    if isinstance(node, dict):
        return {_to_text(k) if isinstance(k, bytes) else k: _to_text(v) for k, v in node.items()}
    return node


def pretty(value):
    if value is None:
        return ""
    if not _is_serialized(value):
        return value
    try:
        data = phpserialize.loads(
            value.encode("utf-8", "surrogateescape"),
            decode_strings=False,
            object_hook=phpserialize.phpobject,
        )
        return json.dumps(_to_text(data), indent=2, ensure_ascii=False, default=str)
    except Exception:
        return value
