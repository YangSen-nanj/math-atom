"""Read a bounded subset of literal, document-level TeX math declarations.

Values are KaTeX string macros, never executed or expanded on the server.
"""
from __future__ import annotations

import re

from .paper_source import arg, strip_comments

_TOKEN = re.compile(r"\\(?:[A-Za-z@]+|.)|[{}$]")
_DECLARE = re.compile(
    r"\\(newcommand|renewcommand|providecommand|DeclareRobustCommand|DeclareMathOperator|def)"
    r"(?:\s*(\*))?\s*(?:\{\s*(\\[A-Za-z]{1,48})\s*\}|(\\[A-Za-z]{1,48})(?![A-Za-z@]))"
    r"(?:\s*(?:\[\s*([0-9])\s*\]|((?:#[1-9]){1,9})))?\s*(?=\{)"
)
# No I/O, expansion primitives, assignments, environments, or trusted HTML.
_UNSAFE = re.compile(
    r"\\(?:input|include\w*|usepackage|write\w*|openin|openout|read|special|catcode|csname|"
    r"endcsname|expandafter|noexpand|global|long|futurelet|let|[xge]?def|[a-z]*command|"
    r"declare\w*|begin|end|url|href|html\w*|class|style|require|if\w*|else|fi)(?![A-Za-z])",
    re.I,
)
# Keep core parsing, grouping and math layout commands under KaTeX's control.
_RESERVED = set(r"""
frac dfrac tfrac cfrac binom dbinom tbinom genfrac over atop choose sqrt root
left middle right big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr
limits nolimits displaystyle textstyle scriptstyle scriptscriptstyle
mathrm mathit mathbf mathsf mathtt mathcal mathbb mathfrak mathscr bm boldsymbol
operatorname mathop mathbin mathrel mathord mathopen mathclose mathpunct mathinner
text textrm textbf textit bf rm it sf tt cal overline underline hat bar vec dot ddot
overset underset overbrace underbrace tag label ref eqref cite relax
sum prod int iint iiint oint lim inf sup min max log exp sin cos tan
color textcolor colorbox fcolorbox backslash mathchoice rule phantom verb
begingroup endgroup bgroup egroup
""".split())


def _safe(name: str, body: str, arity: int) -> bool:
    if (name[1:] in _RESERVED or not body or len(body) > 512
            or _UNSAFE.search(name) or _UNSAFE.search(body) or "$" in body
            or any(ord(c) < 32 and c not in "\n\r\t" for c in body)):
        return False
    # KaTeX infers arity from consecutive placeholders. Never silently eat
    # fewer arguments than the source definition declares.
    params = re.findall(r"#(.)", body, re.S)
    return (body.count("#") == len(params) and len(params) <= 24
            and set(params) == {str(i + 1) for i in range(arity)})


def read_macros(text: str) -> dict[str, str]:
    """Collect global shorthand without importing local definitions from proofs."""
    source = strip_comments(text[:262144])
    macros: dict[str, str] = {}
    depth = envs = pos = 0
    inline = False
    while len(macros) < 256 and (token := _TOKEN.search(source, pos)):
        pos = token.end()
        word = token[0]
        if word in ("{", r"\begingroup", r"\bgroup", r"\(", r"\["):
            depth += 1
        elif word in ("}", r"\endgroup", r"\egroup", r"\)", r"\]"):
            depth = max(0, depth - 1)
        elif not (depth or envs) and word == "$":
            if source.startswith("$", pos):
                pos += 1
            inline = not inline
        if depth or inline:
            continue
        if word in (r"\begin", r"\end"):
            env, pos = arg(source, pos)
            if env == "document":
                if word == r"\end":
                    break
            elif env:
                envs = max(0, envs + (1 if word == r"\begin" else -1))
            continue
        if envs or not (match := _DECLARE.match(source, token.start())):
            continue
        kind, star, braced, bare, count, params = match.groups("")
        name = braced or bare
        body, pos = arg(source, match.end())
        if pos == match.end():
            # A malformed/oversized group must not expose nested declarations.
            break
        body = body.strip()
        arity = int(count or 0)
        if kind == "def":
            arity = len(params) // 2
            if count or star or params != "".join(f"#{i+1}" for i in range(arity)):
                continue
        elif params:
            continue
        elif kind == "DeclareMathOperator":
            if count:
                continue
            body = r"\operatorname" + star + "{" + body + "}"
        if kind == "providecommand" and name in macros:
            continue
        if _safe(name, body, arity):
            macros[name] = body
        else:
            macros.pop(name, None)

    # Check once after collecting definitions to cover forward aliases too.
    active, valid = set(), {}

    def acyclic(name):
        if name in active:
            return False
        if name not in valid:
            active.add(name)
            valid[name] = all(acyclic(dep) for dep in re.findall(r"\\[A-Za-z]+", macros[name])
                              if dep in macros)
            active.remove(name)
        return valid[name]

    return {key: value for key, value in macros.items() if acyclic(key)}
