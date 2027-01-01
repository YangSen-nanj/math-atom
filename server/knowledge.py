"""Small, local, deterministic method retrieval. Never use a card as graph evidence."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import unicodedata

DIRECTORY = Path(__file__).resolve().parent.parent / "knowledge"
GUIDE = """
MAKB 是开发者提供的可信数学方法。接受下列方法在所列条件下成立，无需复证。只核对本文的假设、记号、定义域和指数是否匹配，再用于解读。若缺条件，指出缺口，不套用。以论文为准。卡片不是本文的事实、引用或依赖证据，不能据此添加边、编号或假设。保持指定 JSON 格式，不复述卡片或编号。
"""


@lru_cache(maxsize=1)
def catalogue() -> dict:
    paths = sorted(DIRECTORY.glob("*.json"), key=lambda p: (p.stem != "routes", p.name))
    packs = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    cards = [c for pack in packs for c in pack["cards"]]
    ids = {c["id"] for c in cards}
    if len(ids) != len(cards) or not ids:
        raise ValueError("MAKB 内容缺失或编号重复。")
    for pack in packs:
        local = {c["id"] for c in pack["cards"]}
        if any(not set(values) <= local for values in pack.get("anchors", {}).values()):
            raise ValueError("请核对 MAKB 原文定位。")
    for card in cards:
        if (not set(card["next"]) <= ids or not card["tags"] or not card["steps"]
                or any(not card[k].strip() for k in
                       ("title", "locator", "conditions", "cue", "result", "boundary", "tip"))):
            raise ValueError("请核对 MAKB 卡片 " + card["id"])
    digest = hashlib.sha256(json.dumps(packs, sort_keys=True).encode()).hexdigest()[:8]
    return {"version": "0.6/" + digest, "count": len(ids), "packs": packs}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("∇", " nabla ").replace("ω", " omega ")
    text = re.sub(r"\\(?:left|right|mathrm|mathbb|boldsymbol|mathbf|bm|operatorname)\b", " ", text)
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text)
    return " " + " ".join(text.split()) + " "


def _search_text(value: str) -> str:
    # Mixed-language terms can appear with or without spaces, e.g. "Zlotnik不等式".
    return re.sub(r"(?<=[a-z0-9])(?=[\u4e00-\u9fff])|(?<=[\u4e00-\u9fff])(?=[a-z0-9])", " ", norm(value))


def tag_key(tag: str) -> str:
    word = _search_text(tag).strip()
    if not word:
        return ""
    return (" " if word[0].isascii() else "") + word + (" " if word[-1].isascii() else "")


@lru_cache(maxsize=1)
def index():
    return [(c, {tag_key(t): t for t in c["tags"] if tag_key(t)})
            for pack in catalogue()["packs"] for c in pack["cards"]]


# A lone generic word cannot select a paper-specific recipe.
BROAD = {norm(t).strip() for t in (
    "divergence", "divergence free", "散度", "nondecreasing", "pressure", "integrating", "dividing", "blow-up", "curl", "a priori", "Navier-Stokes",
    "vorticity", "Gronwall", "Gronwall’s inequality", "Gronwall inequality", "uniqueness", "strong convergence", "interpolation",
    "Young inequality", "dissipation", "energy inequality", "energy estimate", "finite energy",
    "integration by parts", "Euler equations", "Hölder", "commutator", "L^4", "L^infty", "Sobolev embedding", "高阶估计", "有限时间", "上界", "唯一性", "能量估计",
    "能量不等式", "基本能量", "耗散项", "先验估计", "插值不等式", "椭圆估计", "梯度估计", "强收敛",
    "compactness", "weak continuity", "weak convergence", "strong continuity", "vacuum",
    "material derivative", "pressure estimate", "convergence rate", "continuity equation",
    "monotonicity", "Galerkin", "time derivative", "bootstrap", "a priori estimates", "kinetic energy",
    "对流项", "平均速度", "压力估计", "弱连续性", "连续性方程", "时间导数", "初始层", "有界域", "速度梯度",
    "密度上界", "有界性", "时间加权", "物质导数", "高阶能量", "Young 不等式", "吸收", "闭合",
)}


def _specificity(key: str) -> float:
    word = key.strip()
    if word in BROAD:
        return 0.6
    if len(word) <= 2:
        return 0.7
    if word.isascii() and len(word) < 6 and word not in ("bkm", "riesz", "clms"):
        return 0.9
    return 2.5 if len(word) >= 4 or word in ("bkm", "交换子") else 1.7


def title_key(title: str) -> str:
    return hashlib.sha256(norm(title[:300]).strip().encode()).hexdigest()


def _energy_signal(raw: str) -> bool:
    # A prime alone (e.g. E' as a Banach space) is not a differential inequality.
    return bool(re.search(
        r"(?:\bE\s*(?:'|′|\\prime)|\\frac\s*\{d\s*E\}\s*\{d\s*t\}|dE/dt|"
        r"\\frac\s*\{d\}\s*\{dt\}\s*(?:\\(?:left|big|Vert|norm|\|)|\||E\b))"
        r".{0,110}?(?:≤|<=|\\leq?\b|\\lesssim\b)", raw, re.S))


def match(enabled=False, *, question="", focus="", context="", title="", label="") -> dict:
    """Score current evidence before the document context. Never match by equation number."""
    trace = {"enabled": bool(enabled), "hits": [], "version": ""}
    if not enabled:
        return trace
    trace["version"] = catalogue()["version"]
    inputs = [question[:2000], focus[:12000], context[:16000].replace("\\\\", "\\")]
    chunks = [_search_text(t) for t in inputs]
    digest = title_key(title) if title and label else ""
    anchors = next((p.get("anchors", {}) for p in catalogue()["packs"] if p.get("titleKey") == digest), {})
    direct = anchors.get(label, [])
    source = norm(title[:350])
    families = {
        "NS": ("incompressible", "二维不可压", "2d navier"),
        "HL16": ("barotrpic", "barotropic", "with vacuum and large", "可压缩 navier"),
        "TAO": ("hyperdissipative", "logarithmically supercritical", "超耗散"),
        "CCFS": ("onsager", "euler equations", "欧拉方程"),
        "LIN98": ("caffarelli kohn nirenberg", "partial regularity", "部分正则"),
        "FNP01": ("globally defined weak solutions", "compressible weak solutions", "可压缩弱解"),
        "HLX12": ("large oscillations", "isentropic compressible", "等熵可压缩"),
        "BV": ("incompressible euler", "incompressible navier", "不可压缩欧拉"),
        "LC": ("liquid crystal", "ericksen", "液晶"),
    }
    energy = re.compile(r"能量(?:估计|不等式|法|耗散)|gronwall|gronval|energy (?:inequalit|estimate|method|dissipation)|(?:d dt|d d t) e\b")
    # A local energy inequality in partial regularity is not on its own an
    # instruction to use Grönwall. Keep other explicit signals in the text.
    energy_chunks = [re.sub(r"局部能量不等式|\blocal energy inequalit(?:y|ies)\b", " ", text)
                     for text in chunks]
    signal = next(((weight, "能量估计 / Grönwall" if energy.search(text) else "能量微分不等式")
                   for weight, text, raw in zip((1.6, 1.25, 0.76), energy_chunks, inputs)
                   if energy.search(text) or _energy_signal(raw)), None)
    candidates = []
    for card, keys in index():
        name = card["id"]
        family = name.split("-")[0]
        generic = family == "FLOW"
        if direct and not generic and name not in direct:
            # For an anchored result, prefer that proof. Keep other same-paper
            # techniques eligible when explicitly requested in a question.
            if not question or not direct[0].startswith(family + "-"):
                continue
            if not any(key in chunks[0] and _specificity(key) >= 1.7 for key in keys):
                continue
        matches = {}
        for weight, text in zip((1.6, 1.25, 0.76), energy_chunks if name == "FLOW-01" else chunks):
            for key, raw in keys.items():
                if key in text:
                    specificity = _specificity(key)
                    if generic and (key.strip() in ("divergence free", "young inequality", "young 不等式", "time weighted",
                                                  "强收敛", "时间加权", "插值不等式", "吸收")):
                        specificity = 2.3
                    matches.setdefault(key, (specificity * weight, raw))
        if name == "FLOW-01" and signal:
            matches = {"$energy": (5 * signal[0], signal[1])}
        if name in direct:
            # Exact source + section aids cross-checks. A question can still outrank it.
            matches["$anchor"] = ((5.4 if not question else 2.4) - direct.index(name) / 4,
                                   "已收录文献 · " + label)
            if len(direct) > 1 and name in direct[1:] and len(matches) == 1 and question:
                continue
        if name == "FLOW-02" and "唯一性" in chunks[0] and any(
                t in source + "".join(chunks) for t in ("不可压", "incompressible", "无散")):
            matches["$flow"] = (4.5, "不可压流的唯一性")
        if not matches:
            continue
        ranked = sorted(matches.values(), reverse=True)
        score = sum(v for v, _ in ranked[:3])
        domain = name in direct or any(t in source for t in families.get(family, ()))
        if domain and name not in direct:
            score *= 1.32
        if generic:
            score *= 1.18
        elif max(_specificity(k) for k in matches) < 1.25 and not (domain and len(matches) >= 2):
            continue
        if (not generic and len(matches) == 1 and not domain
                and norm(ranked[0][1]).strip() in
                ("time weighted", "nondecreasing", "弱解", "紧性", "分部积分", "积分方程", "时间权重", "能量等式")):
            continue
        if score < (1.8 if generic or domain else 2.9):
            continue
        reason = "、".join(dict.fromkeys(t for _, t in ranked[:2]))
        candidates.append((score, name, {"id": name, "title": card["title"],
                                         "reason": reason, "tip": card["tip"]}))
    ordered = sorted(candidates, key=lambda c: (-c[0], c[1]))
    trace["hits"] = [item for _, _, item in ordered[:2]]
    return trace


def guide(trace: dict) -> str:
    hits = trace.get("hits", [])
    if not hits:
        return ""
    return GUIDE + "\n".join(f"【{h['id']} · {h['title']}】{h['tip']}" for h in hits) + "\n"

