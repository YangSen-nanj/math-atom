"""Import only the graph and short conclusions. Deeper work requires a node click."""
from __future__ import annotations

from collections import deque
import json
import re

from .model import _BAD_GLYPH, _Failure, _damaged, _excerpt, _narration
from .structure import prompt_title


_RULES = (
    " summaries 为对象，键只能来自 summaryIds，值为对应节点的一句简洁中文结论。"
    "用原文编号区分各条。保留对象、关键假设、量词和结果，尽量控制在 70 字内。数学使用 $...$。"
    "文中的声明以 statement 为准。章节节点只摘录该节建立的结果，不当作新的定理。"
    "不展开证明、含义或用途。文字缺损时只摘录能确认的部分，不猜测。"
)
_BAD_CONTENT = re.compile(r"(?:\b[nTR]\d+\b|<\s*/?\s*think\b|\ufffd|\x60{3}|"
                          r"^\s*(?:无|略|待补充|不详|未知|无法判断|未提供|N/?A|null|none)[。.]?\s*$)", re.I)


def clear_details(paper):
    """The parser's navigation heuristics are not completed model explanations."""
    for node in paper["nodes"]:
        node.update(meaning="", role="")
        for key in ("modelFields", "modelAnnotated", "makb"):
            node.pop(key, None)


def _size(local, small=False):
    return 4 if small else 8 if local else 24


def _record(node, limit):
    entry = {"label": node["label"], "title": node.get("title", "")[:110],
             "statement": _excerpt(node["statement"], limit)}
    if node.get("pdfLayoutLoss") or node.get("statementLayoutLoss"):
        entry["layoutLoss"] = True
    if node.get("sectionType"):
        entry["sectionType"] = node["sectionType"]
        prose = " ".join(b["text"] for b in node["proof"] if b["type"] == "text")
        entry["excerpt"] = _excerpt(prose, limit)
    return entry


def joint_request(base, paper, run, compact):
    """Fill a bounded first group in the existing structure request, without a second index."""
    plan = (
        "根据作者陈述、标题、摘要、证明线索与依赖识别主副定理。只输出 JSON，"
        "含 mainIds、secondaryIds 字符串数组和 summaries。"
        "mainIds 给出全部并列主定理，最核心者在首位，遵守 explicitMainIds 和 explicitSecondaryIds。"
        "secondaryIds 只列其余定理及作者明确标为次要的结果，不含普通引理。只用 index 的键。"
        "如有遗漏的直接前提，可附 links 数组，每项含 from（使用者 ID）、to（前提 ID）、"
        "quote（使用者证明中含所用结论及用途的逐字原句）。不添加方法、背景或间接依赖。"
    )
    if paper["nodes"][0].get("proofSections"):
        root = paper["mainId"]
        plan += (f"本篇只有一个无编号主定理，mainIds 必须为 [\"{root}\"]，secondaryIds 为空。"
                 "其他节点是证明章节或补充章节。使用原文章节号，不虚构定理号。")
    # The local overview duplicates the abstract and the leading statements.
    base.pop("overview", None)
    if "correction" in base:
        base["correction"] = "上次主次关系未通过检查。逐一核对 mainIds、secondaryIds 和原文明确指定的主次关系。"
    base["request"] = plan + _RULES
    size = _size(run.local, run.small)
    if compact:
        size = max(2, size // 2)
    requested = [n for n in paper["nodes"] if not _damaged(n)][:size]
    base["summaryIds"] = [n["id"] for n in requested]
    # One entry per ID even in chapter-style papers. Avoid duplicate local excerpts.
    limit = (220 if run.local else 600) if compact else (440 if run.local else 1150)
    for node in paper["nodes"]:
        key = node["id"]
        if key not in base["index"]:
            base["index"][key] = {"label": node["label"], "sectionType": node.get("sectionType")}
        if key in base["summaryIds"]:
            entry = base["index"][key]
            if not isinstance(entry, dict):
                entry = base["index"][key] = {}
            entry.update(_record(node, limit))
            entry.pop("summary", None)


def graph_caption(paper, answer):
    """Preserve the shared plan format without requesting another generated field."""
    ids = answer.get("mainIds")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return ""
    labels = {n["id"]: n["label"] for n in paper["nodes"]}
    main = [labels[k] for k in ids[:8] if k in labels]
    return "本文依赖图的主结论为" + "、".join(main) + ("等。" if len(ids) > 8 else "。")


def _batch_request(paper, nodes, local, compact):
    limit = (240 if local else 600) if compact else (690 if local else 1600)
    payload = {
        "task": "summaries", "title": prompt_title(paper)[:180],
        "request": "只返回含 summaries 的 JSON 对象。" + _RULES,
        "index": {n["id"]: _record(n, limit) for n in nodes},
        "summaryIds": [n["id"] for n in nodes],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")), {}


def usable(value, limit, small, aliases):
    text = _narration(value, limit, small, aliases)
    if (not text or len(text) < 4 or _BAD_GLYPH.search(text)
            or _BAD_CONTENT.search(re.sub(r"\$\$.*?\$\$|\$[^$]*\$", "", text, flags=re.S))
            or not re.search(r"[\u3400-\u9fff]", text)):
        return ""
    return text


def _apply_summaries(nodes, answer, run):
    summaries = answer.get("summaries")
    if not isinstance(summaries, dict):
        return
    for node in nodes:
        text = usable(summaries.get(node["id"]), 320, run.small, {})
        if not text or "$$" in text or text == node["label"]:
            continue
        node["summary"] = " ".join(text.split())
        node["modelFields"] = ["summary"]


async def finish_import(paper, run, answer, requested_ids):
    """Never request node explanations here. Fill missing summaries only in batches."""
    clear_details(paper)
    _apply_summaries([n for n in paper["nodes"] if n["id"] in requested_ids], answer, run)
    missing = [n for n in paper["nodes"] if not _damaged(n) and not n.get("modelFields")]
    size = _size(run.local, run.small)
    count = (len(missing) + size - 1) // size
    for batch, pos in enumerate(range(0, len(missing), size), 1):
        group = missing[pos:pos + size]
        meta = {"batch": batch, "batches": count, "label": "结论摘录"}
        run.emit("summaries", detail=f"补充 {len(group)} 个节点的结论摘录", **meta)
        try:
            result = await run.ask("summaries", lambda compact: _batch_request(
                paper, group, run.local, compact), meta)
        except _Failure as exc:
            # The graph has already passed validation. Keep it and stop on a provider refusal.
            run.warnings.append(str(exc))
            break
        if result:
            _apply_summaries(group, result[0], run)
    fallback = len([n for n in paper["nodes"] if not n.get("modelFields")])
    if fallback:
        run.warnings.append(f"{fallback} 个节点未获得可用的 AI 结论摘录，已保留本地摘录，请核对原文。")


def _route(paper, nodes, selected):
    """Trace one shortest chain of recorded uses. Never infer edges from similar wording."""
    # Search from all main results through their premises, so that following
    # the parent pointers goes from the selected premise toward a main result.
    roots = paper["structure"]["mainIds"]
    parent = dict.fromkeys(roots)
    queue = deque(roots)
    while queue and selected not in parent:
        key = queue.popleft()
        for premise in nodes[key]["dependencies"]:
            if premise in nodes and premise not in parent:
                parent[premise] = key
                queue.append(premise)
    if not parent.get(selected):
        return []
    route = [nodes[selected]]
    while parent[selected]:
        selected = parent[selected]
        route.append(nodes[selected])
    return route


async def explain(run, paper, node_id, prior, on_node):
    """Reuse the verified graph. Never plan or generate the other nodes on a click."""
    from .model import _context, _equations, _order, _prepare
    from .structure import apply_plan
    if prior and not apply_plan(paper, prior):
        run.warnings.append("原文结构与缓存不一致，请重新导入。未调用模型。")
        return
    clear_details(paper)
    nodes = {n["id"]: n for n in paper["nodes"]}
    node = nodes[node_id]
    if _damaged(node):
        run.warnings.append(node["label"] + " 无法辨认陈述中的字符，未调用模型。")
        return
    run.total = 1
    order = _order(paper, nodes)
    targets = {f"T{i}": nodes[k] for i, k in enumerate(order, 1)}
    targets.update({f"R{i}": r for i, r in enumerate(paper["references"], 1)})
    proof = _prepare(node)
    route = _route(paper, nodes, node_id)
    equations = _equations(nodes)
    meta = {"nodeId": node_id, "label": node["label"]}
    run.emit("overview", detail="解读直观含义与对主定理的作用", **meta)

    def build(compact):
        data, aliases = _context(paper, node, targets, equations, proof, local=run.local, compact=compact)
        data["task"] = "detail"
        data.pop("nodeTask")
        if route:
            data["current"]["pathToMain"] = [n["label"] for n in route]
            if len(route) > 2 and not compact:
                # Show what the next step establishes, without sending its whole proof.
                data["current"]["nextResult"] = _record(route[1], 160 if run.local else 400)
        data["request"] = "只解释 current 对应节点的 meaning 与 role。无需重述摘要或重新判定依赖。"
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")), aliases

    response = await run.ask("detail", build, meta, has_proof=proof.readable)
    run.completed = 1
    if not response:
        return
    answer, aliases = response
    # A click must not alter the graph, excerpts, original proof or other nodes.
    values = {}
    for field, limit in (("meaning", 1500), ("role", 1000)):
        text = usable(answer.get(field), limit, run.small, aliases)
        if text and text not in (node["statement"], node.get("summary")) and text not in values.values():
            values[field] = text
    if len(values) < 2:
        run.warnings.append(node["label"] + (" 仅返回了部分解读，请核对原文。" if values else " 没有返回可用的解读。"))
    if values:
        delta = {"id": node_id, "modelFields": list(values), "modelAnnotated": True, **values}
        node.update(delta)
        paper["modelUsed"] = run.model
        if on_node:
            on_node(delta)

