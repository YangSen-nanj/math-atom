"""Make prose previews readable without guessing the missing geometry of PDF math.

Use these previews for navigation only. The reader renders the uploaded PDF
directly, so superscripts and large braces remain part of the source page.
"""
import re

# Computer Modern and Symbol fonts sometimes encode extensible delimiters as a
# column of private glyphs. Do not guess what a private glyph was intended to say.
_BAD = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd\ufffd\x00-\x08\x0b\x0e-\x1f]")
_LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "\u00ad": ""})
_OPS = re.compile(r"[∥∇∩∈≤≥√∞∂∫∑=∏→∪]|\\(?:le|ge|in|frac|sum|lim)\b")
_DISPLAY_START = re.compile(
    r"\$\$|(?:\s+(?:satisfying|such\s+that|with\s+the\s+following\s+(?:estimates?|regularity)"
    r"|such\s+that\s+the\s+following\s+holds?)\b|满足(?:如下|下列|以下)?|使得|且有)(?=.{0,110}"
    r"(?:[∥∇∩∈≤≥√∞∂∫∑=∏→∪]|\$\$))", re.I
)


def _clean(text: str, *, keep_lines=False) -> str:
    text = _BAD.sub(" ", text.translate(_LIGATURES))
    return text if keep_lines else " ".join(text.split())


def _subject(lead: str) -> str:
    """Use a short descriptive phrase explicitly supplied by the authors."""
    if not lead or len(lead) > 450:
        return ""
    match = re.search(r"(?:\bthe following\b|\bwe (?:also )?need\b)\s+(?:the following\s+)?(.+)", lead, re.I)
    if not match:
        return ""
    topic = re.split(
        r"\s+(?:\(?see\b|\[|(?:can|could|cound|will)\s+be\b|will\s+play\b|"
        r"(?:follows?|found)\s+(?:from|in)\b|in terms of\b|below\b|which\b)|[;:,]",
        match[1], 1, flags=re.I)[0].strip(" .")
    if (len(topic) > 85 or re.search(r"[∥∇∈∂∞$=]|\bL\d|\bL estimates\b", topic)
            or topic.count("(") != topic.count(")")):
        return ""
    if re.search(r"\b(?:inequalit(?:y|ies)|bounds?|estimates?|existence|regularity|stability|convergence|uniqueness|identity|identities|principle)\b", topic, re.I):
        return topic
    return ""


def _preview(conclusion: str, damaged: bool, numbers: list[str]) -> str:
    """Quote only an intact prose fragment, with an explicit truncation mark."""
    text = _clean(conclusion)
    boundary = _DISPLAY_START.search(text)
    result = text[:boundary.start()] if boundary else text
    if damaged or len(_OPS.findall(result)) >= 4:
        # Exponents, fractions and multi-line arrays are not recoverable from
        # layout text. Avoid putting the entire flattened formula in two places.
        operator = _OPS.search(result)
        if operator:
            result = result[:operator.start()].rsplit(" ", 1)[0]
    result = result.strip(" ,，;；:：")
    if len(result) > 140:
        match = re.search(r"[。；]|\.(?=\s)", result[:140])
        if match and match.end() >= 18:
            result = result[:match.end()]
        else:
            result = result[:135]
            if " " in result[-24:]:
                result = result.rsplit(" ", 1)[0]
    if (len(re.findall(r"[A-Za-z]{2,}|[\u4e00-\u9fff]", result)) < 2
            or re.fullmatch(r"(?:we have|it holds? that|there holds|we obtain|for (?:any|all) [\w <>≤≥]+[<>≤≥])", result, re.I)
            or (numbers and damaged and re.search(r"\bconstant(?:s| [A-Z]\w*)?.{0,12}depending (?:only )?(?:on )?", result, re.I))
            or result.count("$") % 2):
        marker = "、".join(f"({n})" for n in numbers[:4])
        return "见原文公式 " + marker if marker else "结论见 PDF 原页"
    if len(result) < len(text) and not result.endswith((".", "。", "…")):
        result += "…"
    return result


def prepare_pdf(paper: dict) -> None:
    """Sanitize display strings after references have already been resolved."""
    paper["format"] = "pdf"
    for field in ("title", "authors"):
        paper[field] = _clean(paper.get(field, ""))
    for ref in paper.get("references", []):
        for field in ("label", "title", "authors"):
            ref[field] = _clean(ref.get(field, ""))
    for node in paper["nodes"]:
        raw = node["statement"]
        damaged = bool(_BAD.search(raw) or len(_OPS.findall(raw)) >= 5 or "$$" in raw)
        numbers = node.get("statementEquations", [])
        conclusion = node.get("meaning") or raw
        excerpt = _preview(conclusion, damaged, numbers)
        for field in ("title", "statement", "leadIn"):
            if field in node:
                node[field] = _clean(node[field])
        node["assumptions"] = [_clean(a) for a in node["assumptions"]]
        node["meaning"] = excerpt
        subject = _subject(node.get("leadIn", "")) if node["title"] == node["label"] else ""
        marker = "、".join(f"({n})" for n in numbers[:3])
        node["summary"] = (subject + (" · " + marker if marker else "")) if subject else excerpt
        if subject and excerpt.startswith(("结论见 PDF", "见原文公式")):
            node["meaning"] = node["summary"]
        if damaged:
            node["statementLayoutLoss"] = True
        for block in node["proof"]:
            if block["type"] == "text":
                damaged |= bool(_BAD.search(block["text"]))
                block["text"] = _clean(block["text"])
            else:
                if block.get("rawLayout"):
                    damaged = True
                    block["rawLayout"] = _clean(block["rawLayout"], keep_lines=True)
                for line in block["lines"]:
                    damaged |= bool(_BAD.search(line["tex"]))
                    line["tex"] = _clean(line["tex"])
        if damaged:
            node["pdfLayoutLoss"] = True
    if any(n.get("pdfLayoutLoss") for n in paper["nodes"]):
        paper["warnings"] = [w for w in paper.get("warnings", []) if not w.startswith("PDF 按文字层识别")]
        paper["warnings"].append(
            "部分数学符号在文字层丢失了上下标或位置。阅读区优先显示 PDF 原页，摘录和 AI 解读仅供定位。"
        )

