"""Extract structural spans without ever interpreting or compiling uploaded TeX."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import re
import subprocess


KINDS = {
    "theorem": "定理", "lemma": "引理", "proposition": "命题",
    "corollary": "推论", "claim": "断言",
}
ALIASES = {
    **{key: key for key in KINDS},
    **{label: key for key, label in KINDS.items()},
    "thm": "theorem", "mainthm": "theorem", "maintheorem": "theorem",
    "主定理": "theorem", "lem": "lemma", "prop": "proposition", "propo": "proposition",
    "cor": "corollary", "corol": "corollary", "clm": "claim", "fact": "claim",
    "proof": "proof", "pf": "proof", "证明": "proof",
}
MAIN = re.compile(
    r"主(?:定理|命题|推论)|主要(?:定理|结果|结论|贡献)|核心(?:定理|命题|结论)|"
    r"\b(?:main|principal|primary|central)[ _-]*(?:theorem|result|thm|conclusion|proposition|corollary)s?\b", re.I)
AUXILIARY = re.compile(
    r"副(?:定理|命题|推论)|次要(?:定理|结果|结论)|辅助(?:定理|命题|结果|结论)|"
    r"\b(?:auxiliary|secondary|subsidiary|supporting|intermediate|technical|preliminary)"
    r"[ _-]*(?:theorem|result|thm|conclusion|proposition|corollary)s?\b"
    r"|^(?:auxiliary|secondary|subsidiary)$", re.I)
NUM = r"(?:[A-Z]\.)?\d+(?:\.\d+)*[a-zA-Z]?|[A-Z]|[一二三四五六七八九十百]{1,8}"
LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")


@dataclass
class Span:
    kind: str
    number: str
    heading: str
    statement: str = ""
    proof: str = ""
    page: int | None = None
    main: bool = False
    children: list[int] = field(default_factory=list)
    statement_end_page: int | None = None
    proof_page: int | None = None
    proof_end_page: int | None = None
    lead_in: str = ""
    section: str = ""
    proof_heading: str = ""
    designation: str = ""
    unnumbered_index: int = 0

    @property
    def label(self) -> str:
        # This is an interface disambiguator only. A synthetic number must
        # never resolve a citation to e.g. the author's actual Theorem 1.
        if not self.number and self.unnumbered_index:
            return f"{KINDS[self.kind]}（未编号·{self.unnumbered_index}）"
        return f"{KINDS[self.kind]} {self.number}".strip()


def extract_text(data: bytes, filename: str) -> str:
    """Read the text layer only. File names are never used as shell arguments."""
    if not data:
        raise ValueError("文件为空，请重新选择论文。")
    if len(data) > 12 * 1024 * 1024:
        raise ValueError("文件超过 12 MB，请上传较小的 PDF 或 TeX 源文件。")
    if filename.lower().endswith(".pdf"):
        if b"%PDF-" not in data[:1024]:
            raise ValueError("文件不是有效的 PDF。")
        try:
            result = subprocess.run(
                ["pdftotext", "-enc", "UTF-8", "-layout", "-l", "401", "-", "-"],
                input=data, capture_output=True, timeout=20, check=True,
            )
        except FileNotFoundError as exc:
            raise ValueError("服务器缺少 pdftotext，请安装 poppler-utils 或改用 TeX。") from exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError("PDF 文本提取失败，文件可能损坏、加密或过大。") from exc
        text = result.stdout.decode("utf-8", "replace")
        text = re.sub(r"[\x00-\x08\x0b\x0e-\x1f]", "", text)
        if text.count("\f") > 400:
            raise ValueError("PDF 超过 400 页，请截取需要分析的章节。")
        if not text.strip():
            raise ValueError("PDF 没有可读取的文字层。请先进行 OCR，或上传 TeX。")
    elif filename.lower().endswith(".tex"):
        if b"\0" in data or data.startswith(b"%PDF-"):
            raise ValueError("TeX 应为纯文本文件，请检查格式和编码。")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = data.decode("gb18030")
            except UnicodeDecodeError as exc:
                raise ValueError("请将 TeX 源文件另存为 UTF-8 编码后重试。") from exc
    else:
        raise ValueError("请上传 .tex 或 .pdf 论文。")
    if len(text) > 2_000_000:
        raise ValueError("正文过长，请拆分为少于 200 万个字符的章节。")
    return re.sub("[\ue000-\ue003]", "", text.replace("\r\n", "\n"))


def arg(text: str, pos: int, left: str = "{", right: str = "}") -> tuple[str, int]:
    """Read one balanced TeX argument, including commands nested in titles."""
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos >= len(text) or text[pos] != left:
        return "", pos
    depth, braces, i = 1, 0, pos + 1
    while i < min(len(text), pos + 16_384):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if left == "[" and ch in "{}":
            braces += 1 if ch == "{" else -1
        if not braces:
            depth += (ch == left) - (ch == right)
            if depth == 0:
                return text[pos + 1:i], i + 1
        i += 1
    return "", pos


def command(source: str, name: str) -> str:
    match = re.search(r"\\" + name + r"\s*(?:\[[^\]]*\]\s*)?\{", source)
    return arg(source, match.end() - 1)[0] if match else ""


def strip_comments(source: str) -> str:
    source = re.sub(r"(?<!\\)%[^\n]*", "", source)
    return re.sub(r"\\begin\{(comment|verbatim\*?|lstlisting)\}.*?\\end\{\1\}", "", source, flags=re.S)


def _designation(text: str) -> str:
    if AUXILIARY.search(text):
        return "secondary"
    if MAIN.search(text):
        return "main"
    return ""


def declarations(source: str) -> dict[str, tuple[str, str, str, bool, str]]:
    """Map an environment to its kind, counter, scope, star and author designation."""
    result = {alias: (kind, alias, "", False, _designation(alias)) for alias, kind in ALIASES.items()}
    pattern = re.compile(
        r"\\(?:new|renew|provide)theorem(\*?)\s*\{([^{}]+)\}\s*(?:\[([^\]]+)\]\s*)?"
        r"\{((?:[^{}]|\{[^{}]*\})+)\}\s*(?:\[([^\]]+)\])?"
        r"|\\declaretheorem\s*(?:\[([^\]]*)\]\s*)?\{([^{}]+)\}"
    )
    for match in pattern.finditer(source):
        star, name, shared, label, within, options, declared = match.groups("")
        if declared:
            # thmtools. Read only literal keys; do not expand option macros.
            opts = dict(re.findall(r"(?:^|,)\s*(\w+)\s*=\s*\{?([^,}]+)", options))
            name = declared
            label = opts.get("name") or opts.get("title") or name
            shared = opts.get("sibling") or opts.get("numberlike", "")
            within = opts.get("numberwithin") or opts.get("within", "")
            star = opts.get("numbered", "").strip() in {"no", "false"}
        key = name.strip().lower()
        label = re.sub(r"\\(?:textbf|textsc|textit|emph)\s*\{([^{}]*)\}", r"\1", label).strip()
        kind = ALIASES.get(label.lower().replace(" ", "").rstrip(".:：。")) or ALIASES.get(key)
        designation = _designation(label)
        if not kind and designation:
            if re.search(r"命题|proposition", label, re.I):
                kind = "proposition"
            elif re.search(r"推论|corollary", label, re.I):
                kind = "corollary"
            else:
                kind = "theorem"
        # Also count e.g. definitions that share a numbering sequence with lemmas.
        counter = shared.strip().lower() or key
        scope = within.strip() or result.get(counter, ("", "", "", False, ""))[2]
        result[key] = (kind or "", counter, scope, bool(star), designation)
    return result


@dataclass
class _Frame:
    env: str
    owner: int | None
    body: list[str] = field(default_factory=list)
    explicit: bool = False


RESULT_NAME = (r"(?:theorem|thm\.?|lemma|lem\.?|proposition|prop\.?|corollary|cor\.?|"
               r"claim|fact|定理|引理|命题|推论|断言)")
NAMED_RESULT = re.compile(
    rf"({RESULT_NAME})[~\s]*({NUM})(?![a-zA-Z0-9]|\.\d)", re.I)
LABEL_REF = re.compile(r"\\(?:[Cc]ref|autoref|ref)\*?\s*\{([^{}]+)\}")
PROOF_SECTION = re.compile(
    r"^(?:(?:a\s+)?proofs?\s+of\b|(?:主?定理|引理|命题|推论|断言).{0,100}的证明|证明[：:\s])", re.I)
PROOF_COMPLETE = re.compile(
    r"(?:\b(?:complet(?:es?|ing)|conclud(?:es?|ing)|finish(?:es|ing)?)\s+(?:the\s+)?proof"
    r"(?:\s+of\s+.{1,130}?)?|\b(?:the\s+)?proof(?:\s+of\s+.{1,130}?)?\s+is\s+(?:now\s+)?complete"
    r"|\b(?:this|we)\s+(?:have\s+)?prov(?:es?|ed)\s+(?:the\s+)?(?:main\s+)?"
    + RESULT_NAME + r"\s*[\w.]+|(?:定理|引理|命题|推论|断言).{0,25}证毕|"
    r"(?:完成|结束)了?.{0,50}的证明|证毕)\s*[.!。！]?\s*$", re.I)


def _unique(indices):
    found = list(indices)
    return found[0] if len(found) == 1 else None


def proof_target(spans: list[Span], heading: str, recent: int | None) -> int | None:
    """An unresolved explicit target must never fall back to the last result."""
    ref = LABEL_REF.search(heading)
    if ref:
        return _unique(i for i, span in enumerate(spans) if ref[1] in LABEL.findall(span.statement))
    # An unnumbered result can be identified by a unique literal title.
    # Do this before searching for numbered mentions inside the title.
    titled = re.search(rf"({RESULT_NAME})\s*[（(]([^）)]+)[）)]", heading, re.I)
    if titled:
        kind = ALIASES[titled[1].lower().rstrip(".")]
        title = " ".join(titled[2].lower().split())
        return _unique(i for i, span in enumerate(spans)
                       if span.kind == kind and " ".join(span.heading.lower().split()) == title)
    named = NAMED_RESULT.search(heading)
    if named:
        kind = ALIASES[named[1].lower().rstrip(".")]
        return _unique(i for i, span in enumerate(spans) if span.kind == kind and span.number == named[2])
    if MAIN.search(heading):
        primary = [i for i, span in enumerate(spans) if span.main and span.kind == "theorem"]
        return _unique(primary or [i for i, span in enumerate(spans) if span.kind == "theorem"])
    bare = re.fullmatch(rf"(?:(?:a\s+)?proofs?\s+of\s+)?(?:the\s+)?({RESULT_NAME})(?:的证明)?[.。:：]?",
                        heading.strip(), re.I)
    if bare:
        kind = ALIASES[bare[1].lower().rstrip(".")]
        return _unique(i for i, span in enumerate(spans) if span.kind == kind)
    if PROOF_SECTION.search(heading):
        return None
    return recent


def closing_target(spans: list[Span], body: str) -> int | None:
    end = PROOF_COMPLETE.search(body[-220:])
    return proof_target(spans, end[0], None) if end else None


def _append_proof(span: Span, body: str):
    if body.strip():
        span.proof = (span.proof + "\n" + body).strip()


def _with_statements(spans: list[Span]) -> list[Span]:
    """Never expose a freestanding heading or empty environment as a result."""
    remap = {}
    found = []
    for i, span in enumerate(spans):
        if LABEL.sub("", span.statement).strip(" \r\n\t.:：。"):
            remap[i] = len(found)
            found.append(span)
    if len(found) < len(spans):
        for span in found:
            span.children = [remap[i] for i in span.children if i in remap]
    return found


def tex_spans(source: str, envs: dict) -> list[Span]:
    """Keep theorem, proof and named proof-section scopes separate.

    A proof section can contain ordinary paragraphs, explicit proof environments
    and independently proved helper results. Only its own paragraphs go to the
    section's target. Helper results still require a citation to produce an edge.
    """
    spans: list[Span] = []
    stack: list[_Frame] = []
    counters = defaultdict(int)
    recent = None
    manual: tuple[int | None, bool] | None = None
    section_main = False
    current_section = ""
    sections = {}
    levels = {"chapter": 0, "section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}
    pos = 0
    events = re.compile(
        r"\\(?:(begin|end)\s*\{([\w*.-]+)\}|(section|subsection|subsubsection|chapter|paragraph)(\*?)"
        r"\s*(?:\[[^\]]*\]\s*)?\{|setcounter\{([\w]+)\}\{(\d{1,5})\}"
        r"|(appendix|bibliography|printbibliography|backmatter)\b)"
        # Literal styled headings at paragraph starts, including older TeX's
        # {\bf ...} form. Never treat emphasis inside a sentence as a result.
        r"|(?m:(?:^|(?<=[。.!?]))[ \t]*(?:\\(?:noindent|par|smallskip|medskip|bigskip)\b[ \t]*)*"
        r"(?:\\(?:textbf|textsc|textit|emph|underline)\s*\{|\{\\(?:bf|it|bfseries|itshape)\s+)"
        r"((?:[^{}\n]|\{[^{}\n]{1,100}\}){1,220})\})"
    )
    if len(envs) > 500:
        raise ValueError("声明的环境过多，请精简 TeX 导言区。")

    def section_owner():
        return sections[max(sections)] if sections else None

    def collect(fragment):
        nonlocal manual
        if manual is not None:
            owner, proof = manual
            manual = None
            if owner is None:
                return
            fragment = fragment.lstrip(" \t.:：。")
            if proof:
                body = re.split(r"\\(?:qed|qedhere)\b|[□∎■]", fragment, maxsplit=1)[0]
                _append_proof(spans[owner], body)
            else:
                spans[owner].statement = (spans[owner].statement + " " + fragment).strip()
        elif stack:
            stack[-1].body.append(fragment)
        elif (owner := section_owner()) is not None:
            # Never emit the section's metadata as proof text.
            fragment = LABEL.sub("", fragment)
            fragment = re.sub(r"\\(?:newpage|clearpage|pagebreak|qed)\b", "", fragment)
            _append_proof(spans[owner], fragment)
            if PROOF_COMPLETE.search(fragment.strip()[-220:]):
                sections.pop(max(sections))

    for m in events.finditer(source):
        if m.start() < pos:
            continue
        action, env, section, starred, counter, value, boundary, styled = m.groups()
        if styled and stack:
            continue
        if styled or (section == "paragraph" and not stack):
            title, end = (styled, m.end()) if styled else arg(source, m.end() - 1)
            title = _heading_text(title.strip().replace("~", " "))
            span = _pdf_heading(title, source[max(pos, m.start() - 90):m.start()], set())
            proof = PDF_PROOF.match(title) or (LABEL_REF.search(title) and PROOF_SECTION.match(title))
            if span and not title.endswith((".", "。", ":", "：")) and RUNNING_HEAD.match(
                    source[end:end + 80].lstrip()):
                span = None
            if proof or span:
                collect(source[pos:m.start()])
                pos = end
                if proof:
                    target = proof_target(spans, title, recent)
                    if target is not None:
                        spans[target].proof_heading = title
                    manual = (target, True)
                    recent = section_owner()
                else:
                    if len(spans) >= 300:
                        raise ValueError("定理或引理超过 300 个，请分章节上传。")
                    if not span.number:
                        counters["*" + span.kind] += 1
                        span.unnumbered_index = counters["*" + span.kind]
                    span.main |= section_main and span.kind == "theorem" and not span.designation
                    span.section = current_section
                    recent = len(spans)
                    spans.append(span)
                    manual = (recent, False)
                continue
            if styled:
                continue
        if boundary or (action == "begin" and env == "thebibliography"):
            collect(source[pos:m.start()])
            if boundary != "appendix":
                return _with_statements(spans)
            sections.clear()
            recent = None
            pos = m.end()
            continue
        if section:
            collect(source[pos:m.start()])
            heading, pos = arg(source, m.end() - 1)
            current_section = heading
            level = levels[section]
            sections = {k: v for k, v in sections.items() if k < level}
            proof_heading = PROOF_SECTION.search(heading)
            section_main = bool(MAIN.search(heading)) and not proof_heading
            if proof_heading:
                sections[level] = proof_target(spans, heading, None)
                if sections[level] is not None:
                    spans[sections[level]].proof_heading = heading
            recent = section_owner()
            if not starred:
                counters[section] += 1
                if section == "section":
                    counters["subsection"] = 0
                for _, name, scope, _, _ in envs.values():
                    if scope == section or (section == "section" and scope == "subsection"):
                        counters[name] = 0
            continue
        if counter:
            counters[counter.lower()] = int(value)
            continue
        key = env.lower() if env.lower() in envs else env.lower().rstrip("*")
        kind, name, scope, unnumbered, designation = envs.get(key, ("", "", "", False, ""))
        if not name:
            continue
        if not kind:
            if action == "begin" and not unnumbered and not env.endswith("*"):
                counters[name] += 1
            continue
        fragment = source[pos:m.start()]
        collect(fragment)
        pos = m.end()
        if action == "end":
            if not stack or stack[-1].env != key:
                continue
            frame = stack.pop()
            body = "".join(frame.body).strip()
            owner = frame.owner
            if kind == "proof":
                if not frame.explicit and (target := closing_target(spans, body)) is not None:
                    owner = target
                if owner is not None:
                    _append_proof(spans[owner], body)
                recent = section_owner()
                if recent == owner and sections:
                    sections.pop(max(sections))
                    recent = section_owner()
            elif owner is not None:
                spans[owner].statement = body
                recent = owner
                if kind in ("theorem", "proposition", "corollary") and not spans[owner].designation:
                    for label in LABEL.findall(body):
                        if re.search(r"(?:^|[:._-])main(?:\d+|$|[:._-])", label, re.I):
                            spans[owner].main = True
                            spans[owner].designation = "main"
                        elif re.search(r"(?:^|[:._-])(?:aux|secondary)(?:\d+|$|[:._-])", label, re.I):
                            spans[owner].designation = "secondary"
            continue

        heading, pos = arg(source, pos, "[", "]")
        if kind == "proof":
            owner = proof_target(spans, heading, recent)
            if heading and owner is not None:
                spans[owner].proof_heading = heading
        else:
            if unnumbered or env.endswith("*"):
                number = ""
                counters["*" + kind] += 1
            else:
                counters[name] += 1
                prefix = f"{counters[scope]}." if scope else ""
                if scope == "subsection":
                    prefix = f"{counters['section']}." + prefix
                number = f"{prefix}{counters[name]}"
            owner = len(spans)
            if owner >= 300:
                raise ValueError("定理或引理超过 300 个，请分章节上传。")
            intro = fragment.rstrip()[-130:].split("\n")[-1]
            designation = _designation(heading) or designation or _designation(key)
            if not designation and re.search(r"(?:as follows|the following|如下|以下)[.:：。 ]*$", intro, re.I):
                designation = _designation(intro)
            primary = designation == "main" or (not designation and kind == "theorem" and section_main)
            span = Span(kind, number, heading, main=primary, section=current_section, designation=designation)
            if not number:
                span.unnumbered_index = counters["*" + kind]
            spans.append(span)
            if stack and stack[-1].owner is not None:
                spans[stack[-1].owner].children.append(owner)
                stack[-1].body.append(f"\n（见{span.label}）\n")
        stack.append(_Frame(key, owner, explicit=bool(heading) or owner is not None and owner == section_owner()))
    collect(source[pos:])
    return _with_statements(spans)


# Prefixes like "4.", "§4.1" and "IV." are optional on named proofs.
SECTION_NO = r"(?:§\s*)?(?:\d+(?:\.\d+)*|[IVX]+)"
PROOF_NAME = (
    rf"(?:(?:the\s+)?(?:main\s+)?{RESULT_NAME}(?:\s*(?:{NUM}|[（(][^）)]{{1,130}}[）)]))?"
    rf"|(?:the\s+)?main\s+result|主定理)"
)
RESULT_TAG = rf"(?:(?:(?:Main|Principal|Auxiliary|Secondary|Supporting)\s+|主|副|辅助)?{RESULT_NAME}|Main\s+Result)"
PDF_HEAD = re.compile(
    rf"^({RESULT_TAG})\s*({NUM})(?=[\s.:：。()（\[、\u4e00-\u9fff]|$)(.*)$", re.I)
PDF_BARE = re.compile(rf"^({RESULT_TAG})\s*([.:：。—（(\[].*|)$", re.I)
PDF_PROOF = re.compile(
    rf"^(?:({SECTION_NO})[.):]?\s+)?"
    rf"(?:proofs?\s+of\s+({PROOF_NAME})|({PROOF_NAME})\s*的证明|证明\s*[（(]({PROOF_NAME})[）)]|Proof|证明)"
    rf"(?:[.:：。—]\s*(.*)|\s*)$", re.I)
PDF_PARTIAL = re.compile(
    rf"^(?:{SECTION_NO}[.):]?\s+)?(?:proofs?\s+of(?:\s+(?:the\s+)?(?:main\s+)?{RESULT_NAME})?"
    rf"|{RESULT_TAG})\s*$", re.I)
PDF_SECTION = re.compile(
    r"^(?P<number>\d{1,3}(?:\.\d{1,3})*)[.)]?\s+(?P<name>(?:[A-Z][A-Za-z-]{2,}|A\s+[a-z]{3,}|[\u4e00-\u9fff]{2,}).{0,105})$")
PDF_END = re.compile(
    r"^(?:(?:Remark|Example|Definition|Observation|Note|Notation|注|例|定义|说明)\s*(?:\d|[.：:。])"
    r"|Acknowledg(?:e)?ments?\b|Appendix(?:\s+[A-Z])?[.:\s]*$|Conclusions?\s*$|致谢|附录)", re.I)
PDF_BIB = re.compile(r"^(?:\d+\.?\s+)?(?:References|Bibliography|参考文献)\s*$", re.I)
QED = re.compile(r"(?:[□∎■▢]|\bQ\.?E\.?D\.?)\s*$", re.I)
INTRODUCES_RESULT = re.compile(
    r"(?:(?:the following|we (?:need|use|recall|restate))\b|下述|下列|如下|以下|下面的|先证)"
    r"[^.!?。！？]{0,100}[：:。.]?\s*$", re.I)
RESUMES_PROOF = re.compile(
    r"^(?:by|applying|using|combining|from|由|根据|应用|利用|结合)\s*"
    r"(proposition|lemma|claim|命题|引理|断言)\s*(" + NUM + r")(?![\d]|\.\d)", re.I)
CONTINUING_REF = re.compile(
    r"(?:(?:\b(?:by|in|from|apply|applying|using|of|invoke|see|and|combining|with|to))"
    r"|结合|引自|根据|应用|利用|参见|使用|以及|可由|由)\s*$", re.I)
RUNNING_HEAD = re.compile(
    r"^(?:shows?|gives?|states?|implies|provides?|says?|of|is|are|and|or|was|follows?|yields?|"
    r"establishes?|can|has|will|leads?|allows?|applies|from|in|asserts?|ensures?|proves?)\b"
    r"|^(?:说明|给出|指出|表明|得出|可知|中|的|与|和|及|成立|可得|推出|即可)", re.I)
TOC_ROW = re.compile(r"(?:(?:[.·…]\s*){3,}|\s{3,})\d{1,4}\s*$")
TRANSITION = re.compile(
    r"^(?:(?:(?:Next|Then),\s*)?(?:the following|we (?:also )?(?:need|state|recall) the following)\b"
    r"|we (?:also )?need the .{0,100} below\.|(?:our|the) (?:first|second|third|fourth) (?:main )?result\b"
    r"|before proving (?:theorem|proposition|lemma)\b|a few remarks are in order"
    r"|next,\s+let .{1,90}\bdenote\b|then (?:lemma|proposition) .{1,30}\byields the following\b"
    r"|finally, .{0,100}\bwe (?:can )?(?:obtain|deduce) from .{0,45}\bthe following\b)", re.I)


# PDF small caps and spaced CJK titles can arrive as individual letters.
# Match only heading tokens, leaving prose, displays and indentation untouched.
_SPACED_WORDS = ("Theorem", "Lemma", "Proposition", "Corollary", "Claim", "Proof", "Main", "Result",
                 "定理", "命题", "引理", "推论", "断言", "证明")
_SPACED_TAG = re.compile(
    r"(?:(?:主|副|辅助)\s*)?(?:"
    + "|".join(r"\s*".join(word) for word in _SPACED_WORDS) + r")(?![a-zA-Z])", re.I)
_SPACED_PREFIX = re.compile(
    rf"^(?:{SECTION_NO}[.):]?\s+)?(?:proofs?\s+of\s+(?:the\s+)?)?(?:(?:main|auxiliary|secondary)\s+)?",
    re.I)


def _heading_text(line: str) -> str:
    """Relax spacing and fullwidth punctuation only in the prefix under test."""
    if not line:
        return line
    for _ in range(3):  # P R O O F of M A I N T H E O R E M
        prefix = _SPACED_PREFIX.match(line).end()
        word = _SPACED_TAG.match(line, prefix)
        if not word:
            break
        compact = re.sub(r"\s+", "", word[0])
        head = line[:prefix] + compact
        rest = line[word.end():]
        number = re.match(r"\s*([A-Z\d]+(?:\s*[.．]\s*\d+)+|\d+)．?", rest)
        if number:
            value = re.sub(r"\s+", "", number[0]).replace("．", ".")
            rest = " " + value + rest[number.end():]
        line = head + rest
        if compact == word[0]:
            break
    return line


def _front_title(source: str) -> str:
    """Use a repeated title page or a clear title/author boundary before falling back."""
    front = source[:3500].split("\f", 1)[0]
    # Books commonly repeat just the title on the half-title page.
    if "\f" in source[:3500]:
        half = " ".join(source[len(front) + 1:len(front) + 600].split("\f", 1)[0].split())
        if 35 <= len(half) <= 280 and half in " ".join(front.split()) and len(half.split()) >= 6:
            return half
    if not re.search(r"\(\d{4}\)\s*\d+\s*[-–—]\s*\d+", front[:250]):
        lines = [line.strip() for line in front.splitlines()[:9] if line.strip()]
        # A wrapped title followed by a distinct upper-case author line.
        if lines and not lines[0].isupper() and re.search(r"(?im)^\s*abstract\s*$", front):
            for i, line in enumerate(lines[1:], 1):
                if line.isupper() and re.fullmatch(r"[A-Z][A-Z.'-]+(?: [A-Z][A-Z.'-]+){1,3}", line):
                    title = " ".join(lines[:i])
                    if (i >= 2 and 24 <= len(title) <= 280 and
                            re.match(r"^(?:of|to|for|and|in|under|with|on)\s", lines[1])):
                        return title
                    break
        return ""
    url = re.search(r"(?im)^\s*(?:journal homepage\s*:\s*)?(?:https?://|www\.)\S+\s*$", front)
    if not url:
        # A journal masthead, blank line, then a title separated from authors.
        blocks = re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", front.strip())
        if len(blocks) >= 3 and re.search(r"\b(?:Communicated by|Abstract)\b", front, re.I):
            value = " ".join(blocks[1].split())
            if (25 <= len(value) <= 280 and not re.search(r"(?i)^(?:abstract|doi)|[@©]", value)
                    and re.match(r"[A-Z]", value)):
                return value
        return ""
    lines = front[url.end():].strip().splitlines()[:6]
    parts = []
    for line in lines:
        line = line.strip()
        if not line or re.match(r"^(?:abstract|article info)\b", line, re.I):
            break
        if parts and re.match(r"^[A-Z][\w'-]+ [A-Z][\w'-]+(?: [a-z],?|,|\s+and\b|$)", line):
            break
        title = line.rstrip(" ✩☆★*†‡")
        parts.append(title)
        if title != line:
            break
    value = " ".join(parts)
    return value if 15 <= len(value) <= 360 else ""


def _pdf_lines(source: str):
    """Keep physical page numbers and display indentation through line joining."""
    toc = False
    partial, start = "", 0
    # Some math fonts map QED squares to "2". Only treat it as punctuation
    # in papers with repeated, explicit proof-closing phrases and that suffix.
    square_as_two = len(re.findall(
        r"(?im)(?:\bproof of (?:lemma|theorem|proposition) [\w.]+|is (?:completed|(?:fi|ﬁ)nished))\. +2 *$", source)) >= 2
    for page, text in enumerate(source.split("\f"), 1):
        text = re.sub(r"(?<=[。.!?]) *(?=(?:Proof|证明)[.。:：])", "\n", text, flags=re.I)
        lines = text.strip("\n").splitlines()
        for i, line in enumerate(lines):
            s = line.strip()
            if (square_as_two and re.search(r"[.。] +2$", s)
                    and re.search(r"\bproof\b", " ".join(lines[max(0, i-1):i+1])[-300:], re.I)):
                line = re.sub(r" +2 *$", " □", line)
                s = line.strip()
            if i in (0, len(lines) - 1) and (
                s.isdigit() or re.search(r"\s{3,}\d+$", s) or re.match(r"^\d+\s{4,}[A-Z][A-Z ]{5,}$", s)
                or re.match(r"^\d+\s{4,}.{1,160}\(\d{4}\)\s*\d+[-–—]\d+$", s)
            ):
                continue
            if re.fullmatch(r"(?:table of )?contents|目\s*录", s, re.I):
                toc = True
                continue
            if s and (toc and re.search(r"\s+\d{1,4}$", s)
                      or TOC_ROW.search(s) and re.match(r"^(?:\d+[. ]|[a-zA-Z\u4e00-\u9fff]{3,})", s)):
                partial = ""
                continue
            if s:
                toc = False
            s = _heading_text(s)
            if partial:
                if not s:
                    continue
                combined = partial + " " + s
                if RUNNING_HEAD.match(s) and not PDF_PROOF.match(partial):
                    # Keep both halves of e.g. 'Theorem / is also known as …'
                    # as prose, without turning the isolated word into a node.
                    line = s = combined
                elif (_pdf_heading(combined, "", set()) or PDF_PROOF.match(combined)
                        or PDF_PARTIAL.match(combined) or PDF_BARE.match(combined)
                        or partial.count("(") > partial.count(")")):
                    line = s = combined
                else:
                    # A bare title on its own line may precede an unnumbered
                    # statement. Do not swallow a new heading or a proof.
                    if not (PDF_HEAD.match(s) or PDF_PROOF.match(s)
                            or PDF_BARE.match(s) or PDF_SECTION.match(s) or PDF_BIB.match(s)):
                        yield start, start, partial
                    start = page
                partial = ""
            else:
                start = page
            if (PDF_PARTIAL.match(s) or re.fullmatch(r"(?:\d+\.\s+)?Proof", s, re.I)
                    and i + 1 < len(lines) and lines[i + 1].lstrip().lower().startswith("of ")
                    or PDF_HEAD.match(s) and s.count("(") > s.count(")") and len(s) < 90
                    and re.match(r"^[^(.]+\d+(?:\.\d+)*\s+\(", s)):
                partial = s
                continue
            # Use the normalised prefix only for an actual heading. The
            # second pass needs the original columns for display equations.
            if s != line.strip() and (PDF_HEAD.match(s) or PDF_PROOF.match(s) or PDF_BARE.match(s)):
                line = s
            yield start, page, line
    if partial:
        yield start, start, partial


def _pdf_heading(line: str, previous: str, known: set):
    match = PDF_HEAD.match(line)
    if match:
        name, number, rest = match.groups()
    elif (bare := PDF_BARE.match(line)) and not bare[1].islower():
        name, number, rest = bare[1], "", bare[2]
    else:
        return None
    # A citation can wrap after the comma, leaving a line that looks like
    # a result heading, e.g. "Smith [18,\nTheorem 5.1.21]:".
    if re.search(r"\[[^\[\]]{1,80},\s*$", previous) and re.match(r"^[^\[\]]{0,55}\]", rest):
        return None
    raw_kind = re.sub(r"^(?:\w+\s+|主|副|辅助)", "", name.lower()).rstrip(".")
    kind = "theorem" if raw_kind == "result" else ALIASES[raw_kind]
    if ((number and (kind, number) in known) or number.islower() or CONTINUING_REF.search(previous)
            or RUNNING_HEAD.match(rest.strip()) or number == "一" and rest.startswith(("定", "个"))):
        return None
    if rest.strip() and not rest.lstrip().startswith((".", ":", "：", "。", "（", "(", "[", "、", "—")):
        if re.match(r"[a-z]+(?:\s|$)", rest.strip()):
            return None
    heading, body = "", rest.lstrip(".:：。 、—")
    if h := re.match(r"^[（(]([^）)]+)[）)][.:：。 ]*|^(\[[^\]]+\])[.:：。 ]*", body):
        heading, body = h[1] or h[2], body[h.end():]
    designation = _designation(heading) or _designation(name)
    if not designation and re.search(r"(?:as follows|the following|如下|以下)[.:：。 ]*$", previous, re.I):
        designation = _designation(previous[-140:])
    return Span(kind, number, heading, body, main=designation == "main", designation=designation)


def pdf_spans(source: str) -> tuple[str, list[Span], dict[str, tuple[str, str]]]:
    spans: list[Span] = []
    known = set()
    unnumbered = defaultdict(int)
    recent = owner = section_owner = None
    section_prefix = ""
    section_main = False
    current_section = ""
    title, previous = _front_title(source), ""
    bibliography = {}
    in_bib = False
    current_ref = ""
    pending = []
    prelude = []
    field_name = "statement"
    wrapped_in = {}
    start_page = last_page = None
    explicit = False

    def flush():
        nonlocal start_page, last_page
        body = "\n".join(pending).rstrip()
        destination = owner
        if not explicit and (owner is None or field_name == "proof"):
            # A named closing sentence can identify a proof with no opener.
            # Never override an explicit proof heading with another result.
            target = closing_target(spans, body)
            if target is not None:
                destination = target
        if destination is not None and body.strip():
            span = spans[destination]
            if owner is not None and field_name == "statement":
                span.statement += "\n" + body
                span.statement_end_page = last_page or span.page
            else:
                _append_proof(span, body)
                span.proof_page = span.proof_page or start_page
                span.proof_end_page = last_page or span.proof_page
        pending.clear()
        start_page = last_page = None

    for page, end_page, line in _pdf_lines(source):
        s = line.strip()
        if not s:
            if pending:
                pending.append("")
            continue
        before, previous = previous, s
        if PDF_BIB.match(s):
            flush()
            in_bib = True
            owner = None
            continue
        if in_bib:
            entry = re.match(r"^(?:\[([^\]]+)\]|(\d+)\.)\s*(.*)", s)
            if entry:
                current_ref = entry[1] or entry[2]
                bibliography[current_ref] = (current_ref, entry[3])
            elif current_ref:
                prior = bibliography[current_ref][1]
                bibliography[current_ref] = (current_ref, (prior + " " + s)[:2000])
            continue

        # Parse named proofs before theorem and section headings. Never let an
        # unresolved explicit target attach the proof to a preceding lemma.
        if m := PDF_PROOF.match(s):
            section, named, chinese, parenthesized, body = m.groups()
            name = named or chinese or parenthesized
            continuation = not name and owner is not None and field_name == "proof"
            if not continuation:
                flush()
                owner = proof_target(spans, name or "", recent)
                recent = owner
                explicit = bool(name)
                field_name = "proof"
                start_page = page
            if section:
                section_owner = owner
                section_prefix = section + "."
            if name and owner is not None:
                spans[owner].proof_heading = s[:m.start(5)] if body else s
            line = body or ""
            if not line:
                continue
        elif span := _pdf_heading(s, before, known):
            if not span.number:
                unnumbered[span.kind] += 1
                span.unnumbered_index = unnumbered[span.kind]
            if not span.heading:
                lead = " ".join(x.strip() for x in (pending[-5:] if spans else prelude) if x.strip()) or before
                intro = re.search(
                    r"(?:\bthe following\b|\bwe (?:also )?need\b|\bour main result"
                    r"|\b(?:our|the) (?:first|ﬁrst|second|third|fourth) (?:main )?result\b|以下|下列|下面的)"
                    r".{0,330}$", lead[-360:], re.I)
                if intro:
                    span.lead_in = intro[0].replace("- ", "")
            flush()
            recent = len(spans)
            if recent >= 300:
                raise ValueError("定理或引理超过 300 个，请分章节上传。")
            if owner is not None and field_name == "proof" and span.kind in ("proposition", "lemma", "claim"):
                if INTRODUCES_RESULT.search(spans[owner].proof[-150:]):
                    wrapped_in[recent] = owner
                    spans[owner].children.append(recent)
                    spans[owner].proof += f"\n（见{span.label}）"
            known.add((span.kind, span.number))
            owner = recent
            explicit = False
            field_name = "statement"
            span.page = page
            span.statement_end_page = end_page
            span.section = current_section
            span.main |= section_main and span.kind == "theorem" and not span.designation
            spans.append(span)
            continue
        else:
            section = PDF_SECTION.match(s)
            if section and (re.search(r"[=<>≤≥]|\.\s+[A-Z]", section["name"])
                            or re.search(r"\b(?:Lemma|Theorem|Proposition|Corollary)\s*$", before, re.I)):
                section = None
            subsection = section and section_owner is not None and section["number"].startswith(section_prefix)
            if (section and not subsection) or PDF_END.match(s):
                flush()
                section_main = bool(section and MAIN.search(s))
                if section:
                    current_section = s
                section_owner = owner = recent = None
                explicit = False
                continue
            if owner is not None and field_name == "statement" and TRANSITION.match(s):
                flush()
                owner = None
            if not title and not spans:
                title = s
            elif (not spans and before and title.endswith(before) and s.isupper()
                  and before.isupper() and len(title) + len(s) < 360 and len(s) > 20):
                title += " " + s
            if owner in wrapped_in and field_name == "statement" and (m := RESUMES_PROOF.match(s)):
                if ALIASES[m[1].lower()] == spans[owner].kind and spans[owner].number == m[2]:
                    flush()
                    owner = recent = wrapped_in[owner]
                    field_name = "proof"
        if owner is None and not spans:
            prelude = [*prelude[-2:], s]
            continue
        start_page = start_page or page
        last_page = end_page
        pending.append(QED.sub("", line))
        if QED.search(line) or (field_name == "proof" or owner is None) and PROOF_COMPLETE.search(s[-220:]):
            flush()
            if section_owner == owner:
                section_owner = None
            owner = recent = wrapped_in.get(owner, section_owner)
            field_name = "proof"
            explicit = owner is not None
    flush()
    return title, _with_statements(spans), bibliography
