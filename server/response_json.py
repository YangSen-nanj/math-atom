"""Decode a single final answer before validating its fields and source references."""
from __future__ import annotations

import json
import re


# These TeX commands can silently decode as a JSON control escape and a suffix.
# Keep the list narrow. For example, an ordinary \n followed by prose stays a newline.
_TEX = re.compile(
    r"(?:\\(?:begin|beta|big|bigg|bigl|bigr|binom|bar|boldsymbol|bm|bmu|bmd|bmod|"
    r"frac|forall|flat|nabla|neq|notin|norm|rho|ref|right|rightarrow|rangle|"
    r"text|textbf|textrm|tfrac|theta|times|tilde|tau|triangle|tag|tanh)|"
    r'(?<=["$({=+\-])\\(?:nu|to))(?![A-Za-z])'
)
_U_COMMAND = re.compile(r"\\(?:underbrace|underline|underset|uparrow|upsilon|usepackage)(?![A-Za-z])")
_THINK = re.compile(r"<\s*/?\s*think\b", re.I)
_FENCE = re.compile(r"\x60{3}(?:json)?\s*$", re.I)
_LINES = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError
        result[k] = v
    return result


def _invalid(_):
    raise ValueError


def _body(text):
    # Use the outermost braces only. Never search inside broken objects for
    # a plausible answer, or choose one of two adjacent JSON documents.
    start, stop = text.find("{"), text.rfind("}") + 1
    if not 0 <= start < stop or start > 256 or len(text) - stop > 256:
        raise ValueError
    prefix, suffix = text[:start], text[stop:].lstrip()
    if fence := _FENCE.search(prefix):
        if not suffix.startswith("\x60" * 3):
            raise ValueError
        prefix, suffix = prefix[:fence.start()], suffix[3:]
    if any(c in prefix + suffix for c in '{}[]"\x60'):
        raise ValueError
    return text[start:stop]


def _repair(text):
    """One lexical pass. Never add missing quotes, values or closing delimiters."""
    out = []
    quoted = False
    last = None
    i = 0
    while i < len(text):
        c = text[i]
        if quoted and c == "\\" and i + 1 < len(text):
            escape = text[i + 1]
            if escape == "u":
                double = _U_COMMAND.match(text, i)
            else:
                double = escape not in '"\\/bfnrt' or _TEX.match(text, i)
            out.append(("\\\\" if double else "\\") + escape)
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        elif quoted:
            c = _LINES.get(c, c)
        elif c == "," and last not in (None, "[", "{", ","):
            j = i + 1
            while j < len(text) and text[j] in " \t\r\n":
                j += 1
            if j < len(text) and text[j] in "]}":
                i = j
                continue
        if not quoted and not c.isspace():
            last = c
        out.append(c)
        i += 1
    return "".join(out)


def loads(content: str) -> dict:
    """Return one object or a generic ValueError, never a model response in an error."""
    if isinstance(content, str) and len(content) <= 1_000_000 and not _THINK.search(content):
        try:
            text = content.strip().lstrip("\ufeff").strip()
            try:
                result = json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid)
                if not isinstance(result, dict):
                    raise ValueError
                if not _TEX.search(text):
                    return result
            except json.JSONDecodeError:
                text = _body(text)
            result = json.loads(_repair(text), object_pairs_hook=_unique, parse_constant=_invalid)
            if isinstance(result, dict):
                return result
        except (ValueError, RecursionError):
            pass
    raise ValueError("无效的模型 JSON")
