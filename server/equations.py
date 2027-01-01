"""Index formulae in source order before matching theorem/proof environments."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from textwrap import dedent

from .paper_source import LABEL

DISPLAYS = r"equation|align|alignat|eqnarray|gather|multline|displaymath|flalign"
DELIMITER = re.compile(
    r"\\(begin|end)\s*\{(" + DISPLAYS + r")([*]?)\}|(\\\[|\\\]|\$\$)"
    r"|\\(section|chapter)\s*\{|\\setcounter\{equation\}\{(\d{1,5})\}"
)
PLACEHOLDER = re.compile("\ue000(\\d+)\ue001")
TAG = re.compile(r"\\tag\*?\s*\{([^{}]+)\}")
ROW = re.compile(r"\\\\(?:\[[^\]]*\])?")
EQUATION_REF = re.compile(
    r"(?:(?:式|公式|equations?|eq\.?)\s*|(?<![\w^]))[（(]((?:[A-Z]\.)?\d+(?:\.\d+)*[a-zA-Z]?)[）)]"
    r"|(?:式|公式|equations?|eq\.?)\s*((?:[A-Z]\.)?\d+(?:\.\d+)*[a-zA-Z]?)", re.I)
GOAL = re.compile(
    r"\b(?:prove|show|establish|deduce|derive|verify|goal is)\b"
    r"(?:(?!\b(?:using|from|by|via|applying|with)\b)[^,.;。；，()\n]){0,80}$"
    r"|\b(?:obtain|yields?|gives?|implies)\s*(?:the\s+(?:estimate|bound)\s*)?$"
    r"|(?:证明|要证|需证|推出|可得|得到|目标是)\s*(?:式|公式)?\s*$", re.I)


def proof_context(text: str) -> str:
    """Use the current sentence; carry over a setup only for a continuation."""
    clauses = re.split(r"[。；;!?！？]|\.(?=\s+(?!\s*[（(]))", text[-480:])
    last = clauses[-1].strip()
    if (len(clauses) > 1 and not EQUATION_REF.search(last)
            and re.match(r"(?:代入|将其代入|将上式|整理上式|两边|由此|substitut(?:e|ing)|"
                         r"simplifying|rearranging|taking (?:the )?limit)", last, re.I)):
        last = clauses[-2] + "。" + last
    return last[-240:]


TAG_NUMBER = r"((?:[A-Z]\.)?\d+(?:\.\d+)*[a-zA-Z]?)"
LEFT_TAG = re.compile(r"^\s*[（(]" + TAG_NUMBER + r"[）)](\s+)")
RIGHT_TAG = re.compile(r"(^|\s+)[（(]" + TAG_NUMBER + r"[）)]\s*$")
RELATION = re.compile(r"[=≤≥<>≈≃≠→∑∫∈≡]")
ROW_RELATION = re.compile(r"<=|>=|[=≤≥<>≈≃≠≡≲≳]")
PROSE = re.compile(
    r"[\u4e00-\u9fff]|\b(?:[A-Za-z]{5,}|if|due|we|then|by|from|with|note|that|any|such|thus|"
    r"this|let|has|have|for|see|when|need|can|into|the)\b", re.I)
_JOINED_OPERATORS = re.compile(r"\b[A-Za-z]?(?:div|rot|curl)[a-z](?:dx)?\b")
_RANGE = re.compile(r"^\s*\d+\s*[≤<]\s*[\w,]+\s*[≤<]\s*\w+\b")


def _pdf_tag(line: str) -> tuple[str, str]:
    """Identify both margin styles, excluding line-final prose references."""
    if m := RIGHT_TAG.search(line):
        before = line[:m.start()]
        if (not before.strip()
                or (len(m[1]) >= 8 and before.startswith("        ")
                    and re.search(r"[∇∂∫∥α-ωΑ-Ω]", before) and re.search(r"[+−×∑]", before))
                or (len(m[1]) >= 6 and before.startswith("     ") and RELATION.search(before)
                    and len(re.findall(r"[\u4e00-\u9fff]", before)) <= 2)
                or (RELATION.search(before) and len(re.findall(r"[∇∂∫∥]", before)) >= 2)
                or (len(m[1]) >= 3 or RELATION.search(before))
                and not PROSE.search(before)):
            return m[2], before
    if m := LEFT_TAG.match(line):
        rest = line[m.end():]
        if (len(m[2]) >= 3 or RELATION.search(rest)) and not PROSE.search(rest):
            return m[1], " " * m.end() + rest
    return "", line


def _aligned_rows(layout: str) -> list[dict]:
    """Anchor each row at an observed relation, without repairing PDF math.

    Fragments for powers, integrals or denominators remain in rawLayout. Lines
    with different left sides are not a chain of consecutive transformations.
    """
    rows = layout.splitlines()
    continuations = []
    for i, text in enumerate(rows):
        m = ROW_RELATION.search(text)
        if m and not text[:m.start()].strip() and text[m.end():].strip():
            continuations.append((i, m))
    if not continuations:
        return []
    col = continuations[0][1].start()
    if any(abs(m.start() - col) > 3 for _, m in continuations):
        return []
    start = continuations[0][0]
    if any((m := ROW_RELATION.search(row)) and abs(m.start() - col) <= 3
           and row[:m.start()].strip() for row in rows[start + 1:]):
        return []
    first = [(i, m) for i, row in enumerate(rows[:start])
             if (m := ROW_RELATION.search(row)) and abs(m.start() - col) <= 3]
    if len(first) > 1:
        return []
    anchors = first + continuations
    if len(anchors) < 2:
        return []
    return [{"tex": rows[i].strip(), "rawRow": i, "relation": m[0], "relationColumn": m.start()}
            for i, m in anchors]


@dataclass
class Equation:
    number: str
    lines: list[str]
    raw_layout: str = ""
    page: int | None = None

    def display(self) -> str:
        if self.raw_layout:
            return self.raw_layout + (f" ({self.number})" if self.number else "")
        tex = self.lines[0] if len(self.lines) == 1 else (
            r"\begin{aligned}" + r" \\ ".join(self.lines) + r"\end{aligned}"
        )
        if self.number:
            tex += r"\tag{" + self.number + "}"
        return "$$" + tex + "$$"


@dataclass
class EquationIndex:
    equations: list[Equation] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    numbers: set[str] = field(default_factory=set)
    counter: int = 0
    page_by_line: dict[str, int | None] = field(default_factory=dict)

    def index_pdf_pages(self, source: str) -> None:
        """Repeated headers or symbols cannot serve as unique anchors."""
        for page, content in enumerate(source.split("\f"), 1):
            for line in content.splitlines():
                text = line.strip().rstrip("□∎■▢").rstrip()
                if len(text) < 4:
                    continue
                if self.page_by_line.setdefault(text, page) != page:
                    self.page_by_line[text] = None

    def add(self, body: str, numbered: bool, prefix: str) -> str:
        tag = TAG.search(body)
        if numbered and not re.search(r"\\(?:notag|nonumber)\b", body) and not tag:
            self.counter += 1
            number = f"{prefix}{self.counter}"
        else:
            number = tag[1].strip("() ") if tag else ""
        if number:
            self.numbers.add(number)
            for label in LABEL.findall(body):
                self.labels[label] = number
        tex = TAG.sub("", LABEL.sub("", body))
        tex = re.sub(r"\\(?:begin|end)\s*\{(?:aligned|gathered|split|alignedat)\}(?:\{\d+\})?", "", tex)
        tex = re.sub(r"\\(?:notag|nonumber|qedhere)\b", "", tex).strip()
        if not tex:
            return ""
        # An array or cases environment is a single formula with internal row breaks.
        if re.search(r"\\begin\{(?:\w*matrix|array|cases|subarray)\}", tex):
            lines = [tex]
        else:
            lines = [re.sub(r"(?<!\\)&", "", part).strip() for part in ROW.split(tex) if part.strip()]
        if not lines:
            return ""
        index = len(self.equations)
        self.equations.append(Equation(number, lines))
        return f"\ue000{index}\ue001"

    def tex(self, source: str, scope: str = "") -> str:
        opening = None
        pos, section = 0, 0
        parts = []
        for match in DELIMITER.finditer(source):
            direction, env, star, delimiter, counter, reset = match.groups()
            if reset:
                self.counter = int(reset)
            elif counter:
                if counter == scope:
                    section += 1
                    self.counter = 0
            elif opening is None:
                if direction == "begin" or delimiter in (r"\[", "$$"):
                    opening = match
            elif ((direction == "end" and opening[2] == env)
                  or (delimiter == r"\]" and opening[4] == r"\[")
                  or (delimiter == "$$" and opening[4] == "$$")):
                parts.append(source[pos:opening.start()])
                body = source[opening.end():match.start()]
                numbered = bool(env and env != "displaymath" and not star)
                prefix = f"{section}." if scope else ""
                if env == "alignat":
                    body = re.sub(r"^\s*\{\d+\}", "", body)
                # In amsmath align each row has its own number. A nested
                # aligned or split inside equation shares the outer number.
                if (env in {"align", "alignat", "eqnarray", "gather", "flalign"}
                        and (numbered or len(TAG.findall(body)) > 1)
                        and r"\begin{" not in body):
                    parts.extend(self.add(row, numbered, prefix) for row in ROW.split(body) if row.strip())
                else:
                    parts.append(self.add(body, numbered, prefix))
                pos = match.end()
                opening = None
        return "".join(parts) + source[pos:]

    def pdf(self, source: str, first_page=None, last_page=None) -> str:
        """Retain geometry for stacked fragments instead of inventing operators."""
        parts, group = [], []

        def emit(lines, number, page):
            layout = dedent("\n".join(lines)).strip("\n")
            if not layout.strip() or (not number and not RELATION.search(layout)):
                parts.append(layout + (f" ({number})" if number else ""))
                return
            index = len(self.equations)
            # One or more pieces without a relation, e.g. an isolated
            # denominator, are a sign of lost 2-D layout.
            if any(not RELATION.search(line) for line in lines):
                equation = Equation(number, [layout], layout)
            else:
                table = str.maketrans({
                    "−": "-", "≤": r"\le ", "≥": r"\ge ", "∈": r"\in ",
                    "≠": r"\ne ", "→": r"\to ", "∞": r"\infty ", "≈": r"\approx ",
                    "∑": r"\sum ", "∫": r"\int ", "·": r"\cdot ", "µ": r"\mu ",
                })
                equation = Equation(number, [line.strip().translate(table) for line in lines])
            equation.page = page
            self.equations.append(equation)
            if number:
                self.numbers.add(number)
            parts.append(f"\ue000{index}\ue001")

        def flush():
            positions = [i for i, (tag, _, _) in enumerate(group) if tag]
            # A number can sit on its own row between stacked expressions.
            # Split a run of such displays between consecutive marker rows.
            boundaries = [0]
            for prior, current in zip(positions, positions[1:]):
                boundaries.append((prior + current + 1) // 2 if not group[current][1].strip() else current)
            boundaries.append(len(group))
            for start, end in zip(boundaries, boundaries[1:]):
                chunk = group[start:end]
                lines = [line.rstrip() for _, line, _ in chunk if line.strip()]
                if lines:
                    pages = {p for _, _, p in chunk if p}
                    page = first_page if first_page and first_page == last_page else None
                    if len(pages) == 1:
                        candidate = next(iter(pages))
                        if (not first_page or candidate >= first_page) and (not last_page or candidate <= last_page):
                            page = candidate
                    emit(lines, next((tag for tag, _, _ in chunk if tag), ""), page)
            group.clear()

        gap = False
        rows = source.splitlines()
        for index, line in enumerate(rows):
            # Blank baseline gaps are common before the next aligned sign.
            # Defer a flush only for a continuation at the same column.
            if not line.strip() and group:
                gap = True
                continue
            if gap:
                # An isolated exponent sometimes precedes the next baseline.
                probe = line
                if (index + 1 < len(rows) and line.startswith("        ")
                        and "/" in line and not RELATION.search(line) and not PROSE.search(line)):
                    probe = rows[index + 1]
                sign = re.match(r"^\s*([≤≥=<>])", probe)
                continued_sum = (index + 1 < len(rows) and line.startswith("        ")
                                 and re.search(r"[α-ωΑ-Ω]", line)
                                 and not ROW_RELATION.search(line) and not PROSE.search(line)
                                 and re.match(r"^ {8,}[+−-]", rows[index + 1])
                                 and any(ROW_RELATION.search(r) for _, r, _ in group))
                aligned = sign and any((m := ROW_RELATION.search(row))
                                       and abs(m.start() - sign.start(1)) <= 2
                                       for _, row, _ in group[-5:])
                if any(t for t, _, _ in group) or not (continued_sum or aligned):
                    flush()
                gap = False
            tag, formula = _pdf_tag(line)
            if (line.strip() and len(line) < 600 and (tag or (
                    line.startswith("        ") and re.search(r"\b(?:weakly|strongly)\b", line)
                    and re.search(r"[→⇀δ∞]", line)) or (
                    (line.startswith("   ") or RELATION.search(line))
                    and not PROSE.search(_JOINED_OPERATORS.sub("", line))))):
                group.append((tag, formula, self.page_by_line.get(line.strip())))
            else:
                flush()
                parts.append(line)
        flush()
        return "\n".join(parts)

    def expand(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.equations[int(m[1])].display(), text)

    def block(self, index: int, context: str, clean) -> dict:
        equation = self.equations[index]
        refs = []
        for m in EQUATION_REF.finditer(context):
            number = m[1] or m[2]
            if (number in self.numbers and number != equation.number and number not in refs
                    and not GOAL.search(context[:m.start()])):
                refs.append(number)
        lines = _aligned_rows(equation.raw_layout) if equation.raw_layout else []
        if not lines:
            lines = [{"tex": clean(line)} for line in equation.lines]
            if equation.number and equation.raw_layout:
                # One identifiable comparison is still a useful target for
                # a context-only hint. Preserve every damaged row verbatim.
                matches = []
                for i, row in enumerate(equation.raw_layout.splitlines()):
                    # Ignore bounds on a time supremum or summation index.
                    row = re.sub(r" {4,}[ijkn]\s*=\s*[01]\s*$", "", row)
                    lower = _RANGE.match(row)
                    matches.extend((i, m) for m in ROW_RELATION.finditer(row, lower.end() if lower else 0))
                if len(matches) == 1:
                    i, m = matches[0]
                    lines[0].update(rawRow=i, relation=m[0], relationColumn=m.start())
        if refs:
            lines[0]["refs"] = refs
        block = {"type": "equation", "lines": lines}
        if equation.raw_layout:
            block["rawLayout"] = equation.raw_layout
        if equation.number:
            block["number"] = equation.number
        if equation.page:
            block["page"] = equation.page
        if (re.search(r":=|≔|\\(?:coloneqq|triangleq|defeq)\b", lines[0]["tex"])
                or re.search(r"(?:记|定义(?:为)?|令|(?:we )?define|denote|let)\s*[:：,，]?\s*$", context, re.I)):
            # In D := a+b followed by aligned ≤ / = rows, only the
            # introducing row defines D. Keep its later derivations selectable.
            if len(lines) > 1 and all(re.match(
                    r"^(?:[=≤≥<>≈≃≠≡≲≳]|\\(?:le|ge|lt|gt|[lg]eq(?:slant)?|lesssim|gtrsim|approx)\b)",
                    row["tex"]) for row in lines[1:]):
                lines[0]["trivial"] = True
            else:
                block["definition"] = True
        return block


def annotate_methods(block: dict, following: str, numbers) -> None:
    """Use only an explicit, ordered list immediately after an aligned chain."""
    lines = block.get("lines", [])
    if (not 2 <= len(lines) <= 12 or block.get("definition")
            or not all(row.get("relation") for row in lines)):
        return
    m = re.match(r"^\s*(?:这里|其中|上式中?|以上各步|各步|上述各步)?[，,]?\s*"
                 r"依次(?:使用|利用|应用|用到|用)了?\s*([^。；;]{3,240})[。；;]", following)
    if not m:
        return
    methods = [part.strip() for part in re.split(r"[、，,]|以及|及|和", m[1])]
    if len(methods) != len(lines) or any(not part or len(part) > 60 for part in methods):
        return
    # Reject ambiguous segmentation, such as the 和 in a longer noun.
    if not all(re.fullmatch(r"(?:公式|式)?\s*[（(][A-Za-z0-9.]+[)）]", part)
               or re.search(r"(?:不等式|恒等式|定理|引理|公式|估计|法则|定义|积分|变换|插值|展开|求和)$", part)
               for part in methods):
        return
    for row, method in zip(lines, methods):
        row["authorMethod"] = method
        tag = re.fullmatch(r"(?:公式|式)?\s*[（(]([A-Za-z0-9.]+)[)）]", method)
        if tag and tag[1] in numbers and tag[1] != block.get("number"):
            row["refs"] = list(dict.fromkeys([*row.get("refs", []), tag[1]]))
