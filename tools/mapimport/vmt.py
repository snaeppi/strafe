"""Reads Source material files (.vmt), a text format of nested "key" "value" pairs."""

import re

_TOKEN = re.compile(r'//[^\n]*|"([^"]*)"|([{}])|([^\s{}"]+)')


def parse(text):
    """(shader name, {key: text or nested dict}), keys in lower case."""
    # A brace stands for itself, everything else is (None, text).
    tokens = [(m.group(2), m.group(1) if m.group(1) is not None else m.group(3) or "")
              for m in _TOKEN.finditer(text) if not m.group(0).startswith("//")]
    if not tokens:
        return "", {}
    has_body = len(tokens) > 1 and tokens[1][0] == "{"
    return tokens[0][1].lower(), _block(tokens, 2)[0] if has_body else {}


def _block(tokens, at):
    out = {}
    while at < len(tokens) and tokens[at][0] != "}":
        key = tokens[at][1].lower()
        at += 1
        if at < len(tokens) and tokens[at][0] == "{":
            value, at = _block(tokens, at + 1)
            out[key] = value
        elif at < len(tokens) and tokens[at][0] is None:
            out[key] = tokens[at][1]
            at += 1
    return out, at + 1


def load(files, name, depth=0):
    """The material `name` with includes followed and patches applied, or None if the map lacks it."""
    data = files.get(f"materials/{name}.vmt")
    if data is None or depth > 8:
        return None
    shader, body = parse(data.decode("latin1"))
    if shader == "patch":
        base = body.get("include", "").replace("\\", "/").lower()
        base = re.sub(r"^materials/|\.vmt$", "", base)
        found = load(files, base, depth + 1)
        if not found:
            return ("missing", {"include": base, **_flat(body.get("insert"), body.get("replace"))})
        return found[0], {**found[1], **_flat(body.get("insert"), body.get("replace"))}
    return shader, body


def _flat(*parts):
    out = {}
    for part in parts:
        if isinstance(part, dict):
            out.update(part)
    return out


def number(value, default=0.0):
    found = re.search(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", value) if isinstance(value, str) else None
    return float(found.group(0)) if found else default


def color(value, default=(1.0, 1.0, 1.0)):
    """[r g b] with 1 for full, or {r g b} with 255 for full."""
    if not isinstance(value, str):
        return default
    parts = [float(v) for v in re.findall(r"-?\d*\.?\d+", value)]
    if len(parts) == 1:
        parts *= 3
    if len(parts) < 3:
        return default
    scale = 255 if "{" in value else 1
    return tuple(p / scale for p in parts[:3])


def flag(body, key):
    return number(body.get(key), 0) != 0
