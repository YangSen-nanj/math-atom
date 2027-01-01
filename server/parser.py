"""Deterministic, source-based paper extraction. Model annotations are optional."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

from .equations import EquationIndex, GOAL, PLACEHOLDER, annotate_methods, proof_context
from .structure import initialize_structure
from .tex_macros import read_macros
from .chapters import chapter_spans
from .paper_source import (
    ALIASES, LABEL, NUM, Span, command, declarations, extract_text,
    pdf_spans, strip_comments, tex_spans,
)

CITE = re.compile(
    r"\\(?:[Cc]ite[pt]?|[Tt]extcite|[Pp]arencite|[Aa]utocite|[Cc]itealp|[Cc]itealt)\*?"
    r"\s*(?:\[([^\]]*)\]\s*)?(?:\[([^\]]*)\]\s*)?\{([^{}]+)\}"
)
BIB = re.compile(r"\\bibitem\s*(?:\[([^\]]*)\]\s*)?\{([^{}]+)\}")
REF = re.compile(r"\\(ref|eqref|autoref|[Cc]ref)\*?\s*\{([^{}]+)\}")
MENTION = re.compile(
    r"(?<![A-Za-z])(theorem|thm|lemma|lem|proposition|prop|corollary|cor|claim|fact|定理|引理|命题|推论|断言)"
    r"s?\.?[\s~]*(" + NUM + r")(?![A-Za-z0-9]|\.\d)", re.I
)
RANGE = r"(?:-{1,3}|[–—−~至到]|to\b|through\b)"
JOIN = rf"\s*(?:({RANGE})|(?:,|，|、|and|与|和|及)(?:\s*and\b)?)\s*"
EQ_NUMBER = r"(?:[A-Z]\.)?\d+(?:\.\d+)*[a-zA-Z]?"
NEXT_NUMBER = re.compile(JOIN + "(" + NUM + r")(?![A-Za-z0-9]|\.\d)", re.I)
NEXT_EQUATION = re.compile(JOIN + rf"[（(]\s*({EQ_NUMBER})\s*[）)]", re.I)
FORMULA = re.compile(
    rf"(?:\b(?:equations?|eqs?\.?)|公式|式)\s*[（(]?\s*({EQ_NUMBER})\s*[）)]?"
    rf"|(?<![A-Za-z0-9^])[（(]\s*({EQ_NUMBER})\s*[）)]", re.I)
REF_RANGE = re.compile(r"\\[Cc]refrange\*?\s*\{([^{}]+)\}\s*\{([^{}]+)\}")
BRACKET = re.compile(r"\[([^\[\]\n]{1,200})\]")
MATH = re.compile(r"\$\$.*?\$\$|\$[^$]*\$", re.S)
METHOD = re.compile(
    r"方法|手法|技巧|证明(?:思路|过程|手法)|思路|仿照|沿用|模仿|类似|借鉴|灵感|记号|"
    r"\b(?:methods?|techniques?|proofs?|strategy|arguments?|ideas?|approach|adapt(?:ing|ed)?|"
    r"similarly|similar to|inspir(?:ed|ation)|notation|cf\.)\b", re.I
)
NOT_A_PREMISE = re.compile(
    r"(?:\b(?:as in|analogous to|similarly to|compare(?:d)? (?:to|with)|see also|"
    r"(?:the )?(?:proof|method|technique|argument|analogue) of|we (?:will )?(?:prove|show)|"
    r"in order to prove|unlike|recall the statement of|without (?:using|invoking))"
    r"|仿照|类似于|证明|为证|借鉴|不使用|参见|对比)\s*$", re.I
)
ATTRIBUTION = re.compile(
    r"\b(?:taken from|due to|found in|proved (?:in|by)|shown in|established (?:in|by)|"
    r"quoted from|given in|see)\b[^;.!?]{0,60}$"
    r"|\b(?:inequalit(?:y|ies)|lemma|bound|result|theorem|estimate|proposition)s?\s*[(]?\s*$"
    r"|(?:见|引自|出自|来自|源于|已证明于)\s*(?:文献)?\s*$", re.I)
PREMISE = re.compile(
    r"由|根据|利用|应用|运用|使用|结合|引用|得益于|推出|可知|给出|成立|可得|结论|"
    r"\b(?:by|from|applying|apply|invoking|invoke|using|use|implies|gives|ensures|yields|"
    r"established in|shown in|proved in|result of|due to|as a consequence of|according to)\b", re.I
)
RESULT = re.compile(
    r"定理|引理|命题|推论|结论|\b(?:theorem|thm|lemma|lem|proposition|prop|corollary|result|cor)\b", re.I
)
CONDITION = re.compile(
    r"^(?:设|假(?:定|设)|令|取|若|如果|给定|当|假如|对于|对任意|考虑|"
    r"(?:let|suppose|assume|given|if|whenever|for any|for all|under|consider)\b)", re.I
)
SEPARATOR = re.compile(r"(?:[,，。；;:：]|\.(?=\s))\s*(?:则|那么就|那么|可得|有|then\b|we have\b)", re.I)


def _keys(raw: str) -> list[str]:
    return [k.strip() for k in raw.split(",") if k.strip()]


def _sequence(first, text, end, known, *, equation=False):
    """Expand a same-section numeric range only between two known endpoints."""
    pattern = NEXT_EQUATION if equation else NEXT_NUMBER
    numbers = [first]
    while m := pattern.match(text, end):
        last, new = numbers[-1], m[2]
        end = m.end()
        if m[1] and last in known and new in known and len(last) < 32 and len(new) < 32:
            prefix, _, a = last.rpartition(".")
            other, _, b = new.rpartition(".")
            if prefix == other and a.isdecimal() and b.isdecimal() and 0 < int(b) - int(a) <= 500:
                stem = prefix + "." if prefix else ""
                numbers.extend(stem + str(i) for i in range(int(a) + 1, int(b)) if stem + str(i) in known)
        numbers.append(new)
    return numbers, end


def _excluded_reference(text, start, end):
    """Reject external numbering, proof-method allusions and goal references."""
    before, after = text[max(0, start - 100):start], text[end:end + 60]
    return bool(NOT_A_PREMISE.search(before)
                or re.match(r"\s*(?:(?:of|in|from)\s*)?\[\]", after, re.I)
                or re.match(r"\s*(?:的证明|的技巧|的方法|的思路|is proved|will be proved)", after, re.I))


def _plain(raw: str) -> str:
    """Remove typesetting commands around prose, keeping mathematical macros."""
    text = LABEL.sub("", raw)
    text = re.sub(r"\\(?:begin|end)\{(?:enumerate|itemize|description|center)\}", " ", text)
    text = re.sub(r"\\(?:qedhere|qed|noindent|smallskip|medskip|bigskip|hfill|par|newblock|maketitle)\b", " ", text)
    text = re.sub(r"\\(?:item|and)\b", " · ", text)
    text = re.sub(r"\\(?:thanks|footnote|email|affiliation)\{[^{}]*\}", "", text)
    text = re.sub(r"\\(?:emph|textbf|textit|textrm|textsc|textsf|underline|url)\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\{\\(?:em|it|bf)\s+([^{}]*)\}", r"\1", text)
    text = text.replace(r"\(", "$").replace(r"\)", "$")
    text = text.replace(r"\%", "%").replace(r"\&", "&").replace("~", " ")
    return re.sub(r"\s+", " ", text).strip()


def _bibliography(source: str) -> dict[str, tuple[str, str]]:
    found = {}
    items = list(BIB.finditer(source))
    for index, item in enumerate(items):
        end = items[index + 1].start() if index + 1 < len(items) else len(source)
        body = source[item.end():end].split(r"\end{thebibliography}")[0]
        key = item[2].strip()
        found[key] = (_plain(item[1] or key), body.strip())
    return found


def _reference(key: str, bibliography: dict) -> dict:
    label, text = bibliography.get(key, (key, ""))
    # Do not fabricate bibliographic metadata when BibTeX is in another file.
    result = {"id": key, "label": f"[{label}]", "title": _plain(text) or key, "authors": ""}
    title = re.search(r"\\(?:emph|textit|textbf)\{([^{}]{4,})\}", text)
    if title and text[:title.start()].strip():
        result.update(title=title[1], authors=_plain(text[:title.start()]).rstrip(". ,"))
    year = re.search(r"\b(?:18|19|20)\d{2}\b", text)
    if year:
        result["year"] = year[0]
    return result


def _premise(text: str, start: int, end: int, heading: bool) -> bool:
    """A citation is not evidence of dependence by itself.

    Look in the local clause only. Method/technique markers take precedence
    over 'using' or 'by'. A source in a proposition heading is a restatement.
    """
    breaks = (r"。|[；;！？!?]|[，,](?!\s*(?:定理|引理|Theorem|Lemma))|\.(?=\s+[A-Z（“])"
              r"|\b(?:and|but)\s+(?=(?:the )?(?:by|us(?:e|ing)|apply|from|result|method|technique|theorem))")
    left = re.split(breaks, text[max(0, start - 140):start])[-1]
    right = re.split(breaks, text[end:end + 120])[0]
    # Do not infer a role from a BibTeX key such as "theorem" or "method".
    middle = CITE.sub(lambda m: (m[1] or "") + " " + (m[2] or ""), text[start:end])
    context = left + middle + right
    if METHOD.search(context) or re.search(r"\bas in\s*$", left, re.I):
        return False
    if heading:
        return True
    if re.search(r"(?:参见|见|详见|see|compare|cf\.)\s*\(?\s*$", left, re.I):
        return False
    return bool(PREMISE.search(context) or (
        RESULT.search(context) and not re.search(r"(?:mentioned|recall|回顾|提及)", context, re.I)
    ))


def _short(text: str, limit: int = 90) -> str:
    # A truncated phrase such as "the remainder satisfies…" loses the
    # mathematical conclusion. Prefer the final display in that case.
    if text.endswith("$$"):
        pos = text.rfind("$$", 0, -2)
        if pos >= 0 and len(text) - pos < 180:
            formula = re.sub(r"\\tag\{[^{}]+\}", "", text[pos + 2:-2])
            return "$" + formula.rstrip(".。,， ") + "$"
    if len(text) <= limit:
        return text
    cut = limit
    for m in MATH.finditer(text):
        if m.start() < limit < m.end():
            cut = m.start() if m.start() > 15 else m.end()
            break
    return text[:cut].rstrip() + ("…" if cut < len(text) else "")


def _split_statement(statement: str) -> tuple[list[str], str]:
    # Protect punctuation inside formulae, in particular commas and quantifiers.
    formulas = []
    def mask(m):
        formulas.append(m[0])
        return f"\ue000{len(formulas) - 1}\ue001"
    def restore(s):
        return PLACEHOLDER.sub(lambda m: formulas[int(m[1])], s.strip())
    masked = MATH.sub(mask, statement).strip()
    if not CONDITION.match(masked):
        return [], statement
    marker = SEPARATOR.search(masked)
    if not marker:
        marker = re.search(r"\bthen\b|则|那么", masked, re.I)
    if not marker:
        marker = re.search(r"(?:。|\.\s+)\s*(?=\S)", masked)
    if not marker and re.match(r"^(?:if\b|若|如果|设|令)", masked, re.I):
        marker = re.search(r"[,，]\s*(?=\S)", masked)
    if marker and masked[marker.end():].strip():
        premises = [restore(part) for part in re.split(r"。|；|\.\s+", masked[:marker.start()]) if part.strip()]
        return premises, restore(masked[marker.end():])
    return [], statement


class _Resolver:
    def __init__(self, spans: list[Span], equations: EquationIndex, bibliography: dict, pdf: bool):
        self.spans = spans
        self.equations = equations
        self.bibliography = bibliography
        self.cite_keys = {label: key for key, (label, _) in bibliography.items()}
        self.pdf = pdf
        self.references = {}
        self.labels = {key: i for i, span in enumerate(spans) for key in LABEL.findall(span.statement)}
        self.numbers = {(span.kind, span.number): i for i, span in enumerate(spans) if span.number}
        self.formulas = {}
        self.owners = {}
        counts = Counter(e.number for e in equations.equations if e.number)
        for i, span in enumerate(spans):
            for source in ("statement", "proof"):
                numbers = [equations.equations[int(k)].number
                           for k in PLACEHOLDER.findall(getattr(span, source))]
                self.formulas[i, source] = [n for n in numbers if n]
                for n in self.formulas[i, source]:
                    if counts[n] == 1:
                        self.owners[n] = (i, source)
        self.equations.numbers = set(self.owners)

    def clean(self, text: str) -> str:
        def before(match):
            labels = []
            for key in _keys(match[2]):
                if key in self.labels:
                    span = self.spans[self.labels[key]]
                    labels.append(span.label if match[1] != "ref" else span.number or span.label)
                elif key in self.equations.labels:
                    number = self.equations.labels[key]
                    labels.append(f"({number})" if match[1] == "eqref" else number)
                else:
                    labels.append(key)
            return "、".join(labels)

        def cited(match):
            labels = [self.bibliography.get(k, (k, ""))[0] for k in _keys(match[3])]
            return "[" + ", ".join(x for x in [*labels, match[1], match[2]] if x) + "]"
        return _plain(CITE.sub(cited, REF.sub(before, text)))

    def links(self, text: str, dependencies: list[int], external: list[str], heading=False, statement=False):
        def cite(match, keys):
            if not keys:
                return
            leading = statement and not text[:match.start()].strip(" \n（({")
            premise = _premise(text, match.start(), match.end(), heading or leading)
            for key in keys:
                if len(key) > 240 or len(self.references) > 2000:
                    raise ValueError("参考文献的数量或引用键长度超过限制，请按章节上传。")
                if key not in self.references:
                    self.references[key] = _reference(key, self.bibliography)
                if premise and key not in external:
                    external.append(key)

        text = self.equations.expand(text)
        for m in CITE.finditer(text):
            cite(m, _keys(m[3]))
        if self.pdf or self.cite_keys:
            # Match literal [AB20] references, avoiding TeX optional arguments
            # and math intervals by masking those spans without shifting offsets.
            def mask(match):
                return " " * len(match[0])
            prose = text if self.pdf else MATH.sub(mask, CITE.sub(mask, text))
            for m in BRACKET.finditer(prose):
                keys = []
                for k in re.split("[,，;；]", m[1]):
                    k = k.strip()
                    if k in self.cite_keys:
                        keys.append(self.cite_keys[k])
                    elif self.pdf and re.fullmatch(r"[1-9]\d{0,3}|[A-Z][A-Za-z+.-]*\d{2,4}", k):
                        keys.append(k)
                if not re.fullmatch(r"0\s*,\s*1", m[1]):
                    cite(m, keys)
        # Exclude "Lemma 1 of [Foo]" and "[Foo, Lemma 1]" from local links.
        stripped = BRACKET.sub("[]", CITE.sub("[]", text))
        stripped = REF_RANGE.sub(r"\\cref{\1}--\\ref{\2}", stripped)

        def local(match):
            labels = []
            for key in _keys(match[2]):
                if key not in self.labels or match[1] == "eqref":
                    continue
                i = self.labels[key]
                span = self.spans[i]
                if not span.number:
                    if not _excluded_reference(match.string, match.start(), match.end()):
                        dependencies.append(i)
                    continue
                before = match.string[max(0, match.start() - 40):match.start()]
                # Preserve "Lemmas 3.1--3.4" as a group while retaining a
                # complete type and number for a bare \ref in running prose.
                grouped = re.search(
                    rf"(?:{RANGE}|(?:lemmas?|theorems?|propositions?|corollaries|claims?|"
                    r"引理|定理|命题|推论|断言)[~\s]*)$", before.replace("~", " "), re.I)
                labels.append(span.number if grouped else span.label)
            return "、".join(labels)

        stripped = REF.sub(local, stripped)
        for match in MENTION.finditer(stripped):
            kind = ALIASES[match[1].lower()]
            known = {n for k, n in self.numbers if k == kind}
            numbers, end = _sequence(match[2], stripped, match.end(), known)
            if _excluded_reference(stripped, match.start(), end):
                continue
            for number in numbers:
                key = (kind, number)
                if key in self.numbers:
                    dependencies.append(self.numbers[key])

    def equation_links(self, index: int, source: str):
        """Only proof uses can yield an edge. Never link duplicate numbers or
        make a theorem depend on a result merely sharing its hypotheses."""
        def equation_ref(match):
            numbers = [self.equations.labels[k] for k in _keys(match[2]) if k in self.equations.labels]
            return ", ".join(f"Eq. ({n})" for n in numbers)

        source = BRACKET.sub("[]", CITE.sub("[]", source))
        source = REF.sub(equation_ref, source).replace("~", " ")
        edges = []
        seen = set()
        end = 0
        for m in FORMULA.finditer(source):
            if m.start() < end:
                continue
            number = m[1] or m[2]
            numbers, end = _sequence(number, source, m.end(), self.owners, equation=True)
            if _excluded_reference(source, m.start(), end):
                continue
            before = source[max(0, m.start() - 75):m.start()]
            if GOAL.search(before):
                continue
            if not m[1] and number.isdecimal() and not re.search(
                r"(?:\b(?:by|using|from|apply|applying|substituting|estimate|inequality|combining|with|in)|"
                r"由|根据|利用|使用|应用|结合|代入)\s*$", before, re.I):
                continue
            for n in numbers:
                if n in seen or n not in self.owners:
                    continue
                target, location = self.owners[n]
                if target != index:
                    edges.append({"target": f"n{target + 1}", "number": n, "source": location})
                    seen.add(n)
        return edges

    def proof(self, source: str) -> list[dict]:
        blocks = []
        parts = PLACEHOLDER.split(source)
        for i in range(0, len(parts), 2):
            text = self.clean(parts[i])
            if text:
                if blocks and blocks[-1]["type"] == "equation":
                    annotate_methods(blocks[-1], text, self.equations.numbers)
                blocks.append({"type": "text", "text": text})
            if i + 1 < len(parts):
                context = proof_context(text)
                blocks.append(self.equations.block(int(parts[i + 1]), context, self.clean))
        return blocks

    def node(self, index: int, span: Span) -> dict:
        dependencies, external = list(span.children), []
        if self.pdf and span.lead_in and not METHOD.search(span.lead_in):
            # An explicitly attributed restatement belongs to this lemma.
            # Never turn a source of the author's *argument* into a premise.
            for m in BRACKET.finditer(span.lead_in):
                if ATTRIBUTION.search(span.lead_in[:m.start()]):
                    for key in _keys(m[1]):
                        if key in self.bibliography and key not in external:
                            self.references[key] = _reference(key, self.bibliography)
                            external.append(key)
        self.links(span.heading, dependencies, external, heading=True)
        self.links(LABEL.sub("", span.statement), dependencies, external, statement=True)
        self.links(span.proof, dependencies, external)
        title = self.clean(span.heading)
        statement = self.clean(self.equations.expand(span.statement))
        assumptions, conclusion = _split_statement(statement)
        summary = _short(conclusion or title or span.label)
        if self.pdf and title and any(self.equations.equations[int(i)].raw_layout
                                      for i in PLACEHOLDER.findall(span.statement)):
            summary = title
        node = {
            "id": f"n{index + 1}", "label": span.label, "kind": span.kind,
            "title": title or span.label, "statement": statement,
            "summary": summary, "meaning": conclusion,
            "assumptions": assumptions, "external": external, "proof": self.proof(span.proof),
            "dependencies": [f"n{i + 1}" for i in dict.fromkeys(dependencies) if i != index],
        }
        if span.lead_in:
            node["leadIn"] = span.lead_in
        if span.section:
            node["section"] = self.clean(span.section)[:160]
        if span.proof_heading:
            node["proofHeading"] = self.clean(span.proof_heading)[:160]
        for part in ("statement", "proof"):
            if numbers := self.formulas[index, part]:
                node[part + "Equations"] = numbers
        if edges := self.equation_links(index, span.proof):
            node["equationDependencies"] = edges
            node["dependencies"] = list(dict.fromkeys([*node["dependencies"], *(e["target"] for e in edges)]))
        if span.page:
            node["page"] = span.page
            node["statementEndPage"] = span.statement_end_page or span.page
            if span.proof_page:
                node["proofPage"] = span.proof_page
                node["proofEndPage"] = span.proof_end_page or span.proof_page
        return node


def _graph(nodes: list[dict], spans: list[Span], warnings: list[str]) -> str:
    by_id = {node["id"]: node for node in nodes}
    referenced = {k for n in nodes for k in n["dependencies"]}
    main = max(zip(nodes, spans), key=lambda pair: (
        pair[1].main, pair[1].kind == "theorem",
        pair[0]["id"] not in referenced, len(pair[0]["dependencies"])
    ))[0]
    # Textual references occasionally point forward to a consequence.
    # Keep a DAG for the viewer, recording any dropped back edges.
    active, finished = set(), set()
    def visit(key):
        if key in finished:
            return
        active.add(key)
        node = by_id[key]
        for target in list(node["dependencies"]):
            if target in active:
                node["dependencies"].remove(target)
                if "equationDependencies" in node:
                    node["equationDependencies"] = [edge for edge in node["equationDependencies"]
                                                      if edge["target"] != target]
                if len(warnings) < 8:
                    warnings.append(f'{node["label"]} 与 {by_id[target]["label"]} 的引用形成环，已忽略一条连线。')
            else:
                visit(target)
        active.remove(key)
        finished.add(key)

    visit(main["id"])
    for key in by_id:
        visit(key)
    return main["id"]


def _organize_chapters(nodes, spans, owners):
    """Proof sections are navigation units. Only source uses create dependencies."""
    primary, *sections = nodes
    primary["label"] = "定理（未编号）"
    primary["proofSections"] = []
    primary["proofOutline"] = []
    for i, (span, node) in enumerate(zip(spans[1:], sections), 1):
        primary_part = not span.is_supplement
        node["sectionType"] = "proof" if primary_part else "supplement"
        node["label"] = ("证明 " if primary_part else "补充 ") + span.number
        node["subsections"] = [
            _plain(m[1]) for m in re.finditer(
                r"(?m)^[ \t]*0*" + str(int(span.number)) + r"[.．]\d+(?:\.\d+)*[ \t]+([^\n]{2,100})$", span.proof)
            if not PLACEHOLDER.search(m[1]) and re.search(r"[a-zA-Z\u4e00-\u9fff]{2}", m[1])
        ][:12]
        if primary_part:
            primary["proofSections"].append(node["id"])
            primary["proofOutline"].append(node["label"] + " " + node["title"] + "。"
                                          + "、".join(node["subsections"]))
        # This structured layout has a single sequence of named equation tags.
        # Only match real uses from earlier sections, not estimates presented as goals.
        edges = []
        seen = set()
        for m in FORMULA.finditer(span.proof):
            num = m[1] or m[2]
            if num in seen or num not in owners:
                continue
            pos, source = owners[num]
            if pos >= i or (primary_part and pos == 0):
                continue
            before = span.proof[max(0, m.start() - 90):m.start()]
            after = span.proof[m.end():m.end() + 45]
            if _excluded_reference(span.proof, m.start(), m.end()) or GOAL.search(before):
                continue
            # A function evaluated at an integer, e.g. v(0), is not a citation.
            if not m[1] and re.search(r"[a-zA-Z0-9_]$", before):
                continue
            clause = re.split(r"[。；;!？?]|\n\n", before)[-1]
            if not (m[1] or re.search(
                    r"由|使用|应用|用了|用到|利用|结合|根据|代入|对|将|从|再由|取|等式|估计|作用到|代回|成|"
                    r"\b(?:by|from|using|apply|see|in|substitute)\b", re.sub(r"[ \t]+(?=[\u4e00-\u9fff])", "", clause), re.I)
                    or re.match(r"\s*(?:给出|可得|推出|有|取|得|关于|乘|改写)", after)):
                continue
            if re.search(r"(?:另给出|另外|未用到|无需|不需要|without|compare)", after[:8]+clause[-6:]):
                continue
            seen.add(num)
            edges.append({"target": nodes[pos]["id"], "number": num, "source": source})
        node["equationDependencies"] = edges
        node["dependencies"] = list(dict.fromkeys(e["target"] for e in edges))
    # Distinguish containment (root to proof branches) from cited prerequisites.
    cited = {d for n in sections if n["sectionType"] == "proof" for d in n["dependencies"]}
    primary["proofRoots"] = [k for k in primary["proofSections"] if k not in cited]


class NoResults(ValueError):
    """There is readable text but the local outline was inconclusive."""


def body_text(text: str, is_pdf: bool) -> str:
    if is_pdf:
        return text
    text = strip_comments(text)
    _, marker, body = text.partition(r"\begin{document}")
    return (body if marker else text).split(r"\end{document}")[0]


def _index_recovered(source, spans, equations, within):
    """Track all counters, even for math outside a selected passage.

    Insert temporary span boundaries before indexing the entire document.
    A boundary lost inside an equation signals an incomplete source range.
    """
    offsets = set()
    selections = []
    for span in spans:
        for attr in ("statement", "proof"):
            bounds = getattr(span, "_" + attr + "_range", None)
            if bounds:
                offsets.update(bounds)
                selections.append((span, attr, *bounds))
    marks = {offset: f"\ue002{i}\ue003" for i, offset in enumerate(sorted(offsets))}
    parts, pos = [], 0
    for offset, mark in marks.items():
        parts.extend([source[pos:offset], mark])
        pos = offset
    parts.append(source[pos:])
    indexed = equations.tex("".join(parts), within)
    split = re.compile("\ue002[0-9]+\ue003")
    positions = {m[0]: m.span() for m in split.finditer(indexed)}
    for span, attr, first, last in selections:
        l, r = positions.get(marks[first]), positions.get(marks[last])
        if not l or not r:
            raise ValueError("定位的段落在公式中间截断。请换用 PDF 或截取包含完整公式的章节。")
        setattr(span, attr, split.sub("", indexed[l[1]:r[0]]).strip())


def parse_paper(data: bytes, filename: str, *, text: str | None = None,
                recovered: list[Span] | None = None) -> dict:
    """Create a graph with source excerpts and direct references. Never execute TeX."""
    text = extract_text(data, filename) if text is None else text
    is_pdf = filename.lower().endswith(".pdf")
    equations = EquationIndex()
    warnings = []
    authors, year = "", ""
    chapters = chapter_spans(text) if is_pdf and recovered is None else None
    if is_pdf:
        title, spans, bibliography = pdf_spans(text)
        if chapters:
            title, spans = chapters
        if recovered is not None:
            spans = recovered
        equations.index_pdf_pages(text)
        for span in spans:
            span.statement = equations.pdf(span.statement, span.page, span.statement_end_page)
            span.proof = equations.pdf(span.proof, span.proof_page, span.proof_end_page)
        warnings.append("PDF 按文字层识别，公式排版、断行或双栏顺序可能有误，建议对照原文。")
    else:
        text = strip_comments(text)
        title, authors = command(text, "title"), command(text, "author")
        date = re.search(r"\b(?:18|19|20)\d{2}\b", command(text, "date"))
        if date:
            year = date[0]
        bibliography = _bibliography(text)
        within = re.search(r"\\(?:numberwithin|counterwithin)\{equation\}\{(section|chapter)\}", text)
        source = body_text(text, False)
        if recovered is not None:
            spans = recovered
            _index_recovered(source, spans, equations, within[1] if within else "")
        else:
            source = equations.tex(source, within[1] if within else "")
            spans = tex_spans(source, declarations(text))
        if not spans and recovered is None:
            # Plain TeX papers sometimes typeset theorem headings in bold manually.
            plain = re.sub(r"\\(?:textbf|emph|textit)\{([^{}]*)\}", r"\1", source)
            _, spans, _ = pdf_spans(plain)
            for span in spans:
                span.page = None
        if re.search(r"\\(?:input|include)\s*[{ ]", source):
            warnings.append("仅解析当前文件，未读取外部 TeX 子文件。")
    if not spans or not any(span.statement.strip() for span in spans):
        if not is_pdf and not re.search(r"[\w\u4e00-\u9fff]", re.sub(
                r"\\(?:input|include)\s*\{[^{}]*\}|\\[A-Za-z]+", "", body_text(text, False))):
            raise ValueError("当前 TeX 没有可读正文。若使用了子文件，请合并为单个 TeX 或上传编译后的 PDF。")
        raise NoResults("已读取正文，本地规则没找到明确的结论段落。可以让 AI 在正文中查找未编号的结果。")
    if len(spans) > 300 or len(equations.equations) > 5000:
        raise ValueError("节点或公式数量过多，请分章节上传。")
    resolver = _Resolver(spans, equations, bibliography, is_pdf)
    nodes = [resolver.node(i, span) for i, span in enumerate(spans)]
    if chapters:
        _organize_chapters(nodes, spans, resolver.owners)
    if recovered is not None:
        for node in nodes:
            node["locatedBy"] = "model"
    main = _graph(nodes, spans, warnings)
    if not any(node["proof"] for node in nodes):
        warnings.append("未找到独立证明环境，可能缺少证明或依赖关系。")
    title = _plain(title).replace(r"\\", " ").strip()
    paper = {
        "id": sha256(data).hexdigest()[:16],
        "title": title or Path(filename).stem,
        "authors": _plain(authors).replace(r"\\", " "),
        "mainId": main, "nodes": nodes, "references": list(resolver.references.values()),
        "warnings": warnings,
    }
    if not is_pdf:
        # Rendering metadata only. Never expand macros in the original text, IDs,
        # equation numbers, dependency evidence.
        paper["texMacros"] = read_macros(text)
    if not title:
        paper["titleFromFile"] = True
    if year:
        paper["year"] = year
    if is_pdf:
        from .pdf_text import prepare_pdf
        prepare_pdf(paper)
        if chapters:
            for n in nodes[1:]:
                parts = n["subsections"]
                n["summary"] = n["meaning"] = " · ".join(parts) if parts else n["title"]
            nodes[0]["summary"] = nodes[0]["title"]
    initialize_structure(paper, spans, text, is_pdf)
    return paper

