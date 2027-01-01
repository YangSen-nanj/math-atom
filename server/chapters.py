"""Find a single named theorem proved in numbered stages in a PDF text layer.

Only opt in to this layout when the document has an unambiguous formal heading
and independent evidence of the proof structure. Section titles are navigational
anchors, not newly inferred mathematical propositions.
"""
from __future__ import annotations

from collections import Counter
import re

from .paper_source import PDF_BIB, QED, RESULT_TAG, Span, TOC_ROW


_THEOREM = re.compile(
    r"^(?:(?:main\s+)?theorem|主?定理)(?:\s*[:：.。—]\s*|\s+|(?=[（(]))"
    r"(?P<heading>.{2,140})$", re.I)
_RESULT = re.compile(rf"^{RESULT_TAG}(?=[\s\d.。:：\(（一二三四五六七八九十]|$)", re.I)
_SECTION = re.compile(r"^(?:[§第]\s*)?(\d{1,3})(?:\s*[节章]\s*|[.)、．]?\s+)([A-Za-z\u4e00-\u9fff].{0,120})$")
_NON_TITLE = re.compile(r"[=<>≤≥≈∈∑∫∇∥∞→∂]|[，,。；;!！：:]\s*$|[。；]|[.]\s+[A-Z]")
_REMARK = re.compile(r"^(?:备注|注记|说明|讨论|背景|为什么|注[:：. ]|remarks?\b|discussion\b|why\b|notes?\b)", re.I)
_PROOF = re.compile(r"^(?:证明|主?定理的证明|proof(?:\s+of\s+the\s+(?:main\s+)?theorem)?)[.。:：]?$", re.I)
_END = re.compile(
    r"(?:主?定理(?:得证|证毕|的证明(?:完毕|结束|完成))|(?:完成|结束)了?(?:主?定理)?的?证明|证毕"
    r"|(?:completes?|concludes?)\s+the\s+proof(?:\s+of\s+(?:the\s+)?(?:main\s+)?theorem)?"
    r"|(?:the\s+)?proof\s+is\s+(?:now\s+)?complete)[。.!！\s□∎■▢]*$", re.I)
_EXTRA = re.compile(r"^(?:补充|附录|补遗|附加|supplement\w*\b|appendix\b|addendum\b|postscript\b)", re.I)
_STOP = re.compile(r"^(?:\d+\.?\s+)?(?:致谢|acknowledg[e]?ments?)\s*$", re.I)


def _compact(line: str) -> str:
    return " ".join(line.split())


def _edge(line: str) -> str:
    """Compare running heads and feet even when their page numbers change."""
    return re.sub(r"^\d+\s+|\s+\d+$", "", _compact(line))


def _rows(text: str) -> list[tuple[int, str]]:
    pages = []
    for page, raw in enumerate(text.split("\f"), 1):
        if raw.strip():
            lines = raw.strip("\r\n").split("\n")
            first = next(i for i, line in enumerate(lines) if line.strip())
            last = next(i for i, line in enumerate(reversed(lines)) if line.strip())
            pages.append((page, lines[first:len(lines) - last]))
    heads = Counter(_edge(lines[0]) for _, lines in pages)
    feet = Counter(_edge(lines[-1]) for _, lines in pages)
    threshold = max(2, (len(pages) + 1) // 2)
    rows = []
    for page, lines in pages:
        for i, line in enumerate(lines):
            if (i == 0 and heads[_edge(line)] >= threshold
                    or i == len(lines) - 1 and feet[_edge(line)] >= threshold
                    or i in (0, len(lines) - 1) and re.fullmatch(
                        r"(?:[-–—]?\s*\d+\s*[-–—]?|page\s+\d+(?:\s+of\s+\d+)?|第\s*\d+\s*页)",
                        line.strip(), re.I)):
                continue
            if PDF_BIB.match(line.strip()) or _STOP.fullmatch(line.strip()):
                return rows
            rows.append((page, line.rstrip()))
    return rows


def _statement(rows: list[tuple[int, str]]) -> tuple[str, int, bool]:
    """Stop at an explicit proof/remark or a separate short commentary heading."""
    proof = any(_PROOF.match(line.strip()) for _, line in rows)
    stop = 0
    for i, (_, line) in enumerate(rows):
        s = line.strip()
        if not s:
            continue
        if _PROOF.match(s) or _REMARK.match(s):
            break
        if (stop and i > stop and i + 1 < len(rows) and len(s) <= 80
                and re.match(r"^[A-Z\u4e00-\u9fff]", s) and not _NON_TITLE.search(s)
                and not s.endswith(".") and re.search(r"[。.!！?？]$", rows[stop - 1][1])
                and len(rows[i + 1][1]) - len(rows[i + 1][1].lstrip()) > len(line) - len(s)):
            break
        stop = i + 1
    return ("\n".join(line for _, line in rows[:stop]).strip("\n"),
            rows[stop - 1][0] if stop else 0, proof)


def chapter_spans(text: str) -> tuple[str, list[Span]] | None:
    """Return one unnumbered theorem plus one source span per major proof section."""
    if not re.search(r"(?im)(?:^|\f)[ \t]*(?:(?:main\s+)?theorem|主?定理)", text):
        return None
    rows = _rows(text)
    theorem = None
    sections = []
    for i, (_, line) in enumerate(rows):
        s = line.strip()
        if not s or len(s) > 180 or TOC_ROW.search(s):
            continue
        if _RESULT.match(s):
            match = _THEOREM.match(s)
            if theorem is not None or not match:
                return None
            heading = _compact(match["heading"]).rstrip("。.")
            if (not heading or re.match(r"^(?:\d|[A-Z](?:[.]|$)|[一二三四五六七八九十]+[、.：: ])", heading)
                    or _NON_TITLE.search(heading)):
                return None
            if (heading[0], heading[-1]) in (("(", ")"), ("（", "）")):
                heading = heading[1:-1].strip()
                if not heading:
                    return None
            theorem = i, heading
        elif theorem and (m := _SECTION.match(s)):
            # "Supplement. Other norms" has a period separating label and title.
            label_free = _EXTRA.sub("", m[2]).lstrip(".:： ")
            if _NON_TITLE.search(label_free):
                continue
            # No decimals (subsections), display tags, or continuation lines.
            if len(line) - len(s) > 8 or int(m[1]) != len(sections) + 1:
                continue
            sections.append((i, m[1], _compact(m[2])))
    if not theorem or not 2 <= len(sections) <= 100:
        return None
    at, heading = theorem
    statement, last, proof_open = _statement(rows[at + 1:sections[0][0]])
    if not statement.strip():
        return None

    stages = []
    stop = len(sections)
    closes, marks = {}, {}
    nested = 0
    for index, (start, number, name) in enumerate(sections):
        end = sections[index + 1][0] if index + 1 < len(sections) else len(rows)
        body = rows[start + 1:end]
        ink = [p for p, line in body if line]
        if not ink:
            return None
        proof = "\n".join(line for _, line in body).strip("\n")
        if _EXTRA.match(name):
            stop = min(stop, index)
        for page, line in body:
            if _END.search(line.strip()[-150:]):
                closes[index + 1] = page
                stop = min(stop, index + 1)
            if QED.search(line):
                marks[index + 1] = page
        if re.search(rf"(?m)^[ \t]*0*{int(number)}[.．]\d+\s+\S", proof):
            nested += 1
        page = rows[start][0]
        stages.append(Span("claim", number, name, statement=name, proof=proof,
                           section=f"{number} {name}", page=page, statement_end_page=page,
                           proof_page=ink[0], proof_end_page=ink[-1]))
    if not closes and stop == len(sections) and len(marks) == 1:
        stop = next(iter(marks))
    # Loose chapter numbering alone is insufficient evidence of a proof.
    if stop < 2 or not (proof_open or stop in marks or stop in closes or nested >= 2):
        return None
    primary = Span("theorem", "", heading, statement=statement, page=rows[at][0],
                   statement_end_page=last, proof_page=stages[0].proof_page,
                   proof_end_page=closes.get(stop) or marks.get(stop) or stages[stop - 1].proof_end_page, main=True,
                   designation="main", unnumbered_index=1)
    primary.is_supplement = False
    for index, span in enumerate(stages):
        span.is_supplement = index >= stop
    title = next((_compact(line) for _, line in rows[:at] if line.strip()), heading)
    return title, [primary, *stages]
