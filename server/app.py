"""Math Atom's stateless, same-origin API and production front end."""
from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import ask, focus, knowledge, usage
from .structure import apply_plan
from .model import enrich_paper, attach_estimates
from .reading import preview, read_source
from .tex_macros import read_macros
from .providers import PROVIDERS, PROFILES, defaults, describe

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 12 * 1024 * 1024
MAX_CONTEXT = 768 * 1024
app = FastAPI(title="Math Atom", docs_url=None, redoc_url=None, openapi_url=None)
slots = asyncio.Semaphore(3)
model_slots = asyncio.Semaphore(2)


@app.get("/api/providers")
def providers():
    return [describe(key) for key in PROVIDERS]


@app.get("/api/example")
def example():
    return json.loads((ROOT / "server/sample.json").read_text(encoding="utf-8"))


@app.get("/api/example/source")
def source():
    return FileResponse(ROOT / "examples/gradient-descent.tex", filename="gradient-descent.tex")


async def events_for(work, meter=None):
    """One NDJSON record at a time. Cancellation also stops the upstream HTTP call."""
    events = asyncio.Queue()

    async def supervise():
        def send(data):
            if meter and data.get("done"):
                data = {**data, "usage": meter.snapshot()}
            events.put_nowait(data)

        if meter:
            meter.on_change = send
        try:
            with usage.track(meter):
                await work(send)
        except Exception:
            send({"done": True, "error": "分析意外中断，未完成的结果没有展示。请重试。"})
        finally:
            if meter:
                meter.on_change = None
    task = asyncio.create_task(supervise())
    try:
        while True:
            try:
                event = await asyncio.wait_for(events.get(), timeout=8)
            except TimeoutError:
                yield b"\n"
                continue
            yield json.dumps(event, ensure_ascii=False).encode() + b"\n"
            if event.get("done"):
                break
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def stream(work, meter=None):
    return StreamingResponse(events_for(work, meter), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


async def annotations(paper, options, send):
    async with model_slots:
        result = await enrich_paper(
            paper, **options, on_node=lambda n: send({"node": n}),
            on_event=lambda event: send({"progress": event}))
    warnings = result.get("warnings", [])[len(paper.get("warnings", [])):]
    send({"done": True, "warnings": warnings})


def model_options(request, provider, saved):
    _, url, default = PROVIDERS[provider]
    node_id = request.headers.get("x-atom-node") or None
    effort = request.headers.get("x-atom-effort") or defaults(provider)
    if effort not in PROFILES.get(provider, ("default",)):
        raise HTTPException(422, "所选服务不支持这个思考强度。")
    timeout = request.headers.get("x-atom-timeout", "600")
    if timeout not in ("180", "300", "600", "1200", "1800"):
        raise HTTPException(422, "请选择有效的单次请求超时时间。")
    if ("x-atom-focus" in request.headers or request.headers.get("x-atom-scope", "all") != "all"
            or request.headers.get("x-atom-knowledge") == "1"):
        raise HTTPException(422, "旧版解读选项已停用，请刷新页面后重新导入。")
    makb = request.headers.get("x-atom-makb", "0")
    if makb not in ("0", "1"):
        raise HTTPException(422, "请检查 MAKB 开关。")
    key = request.headers.get("x-atom-key", "").strip()
    if describe(provider)["keyRequired"] and not key:
        raise HTTPException(422, "请先在模型设置中输入所选服务的 API Key。")
    model = unquote(request.headers.get("x-atom-model", "")).strip() or default
    if (not model or not model.isprintable() or len(model) > 200 or (key and not re.fullmatch(r"[!-~]+", key))
            or (len(key) >= 8 and key in model)):
        raise HTTPException(422, "请检查模型名称或 API Key 的格式。")
    if provider == "deepseek" and model.lower() == "deepseek-v4pro":
        raise HTTPException(422, "请在模型设置里将 DeepSeek Pro 的模型名改为 deepseek-v4-pro。本次未调用模型。")
    prior = None
    plan = request.headers.get("x-atom-plan", "")
    if plan and len(plan) <= 6500:
        try:
            value = json.loads(unquote(plan))
            if isinstance(value, dict):
                prior = {k: value[k] for k in ("mainIds", "secondaryIds", "overview") if k in value}
        except (ValueError, RecursionError):
            pass  # Re-plan when a local cached plan is malformed.
    if saved and isinstance(saved.get("plan"), dict):
        plan = saved["plan"]
        prior = {k: plan[k] for k in ("mainIds", "secondaryIds", "overview") if k in plan}
    return dict(base_url=url, node_id=node_id, provider=provider, effort=effort,
                timeout=int(timeout), structure=prior, model=model, api_key=key, makb=False,
                focus=request.headers.get("x-atom-workflow") == "focus")


def decode_context(data: bytearray, size: int):
    if size == 0:
        return None
    try:
        metadata = json.loads(data[:size])
        if isinstance(metadata, dict):
            del data[:size]
            return metadata
    except (ValueError, RecursionError):
        pass
    raise HTTPException(400, "原文定位信息无效，请重新导入。")


async def inspect_source(data, filename, saved):
    async with slots:
        try:
            return await asyncio.to_thread(read_source, data, filename, saved)
        except ValueError:
            raise
        except Exception:
            raise ValueError("无法读取正文，请检查文件格式或尝试使用 TeX 源码。") from None


async def prepare_stream(data, filename, options, send):
    # While reading, send only progress metadata, never a preliminary graph.
    def emit(step):
        send({"progress": step})

    try:
        emit({"stage": "extract", "detail": "提取正文与公式位置"})
        source = await inspect_source(data, filename, None)
        emit({"stage": "waiting", "detail": "准备文章结构分析"})
        async with model_slots:
            paper = await preview(data, filename, source, options, emit)
        paper["id"] = uuid4().hex
        send({"done": True, "paper": paper})
    except ValueError as exc:
        send({"done": True, "error": str(exc)})


@app.post("/api/parse")
async def parse(request: Request):
    meter = None
    if request.headers.get("x-atom-metrics") == "1" and request.headers.get("x-atom-provider"):
        meter = usage.Meter(timed=request.headers.get("x-atom-workflow") == "focus")
    with usage.track(meter):
        return await _parse(request, meter)


async def _parse(request: Request, meter):
    # A required custom header prevents cross-site HTML form submissions.
    filename = unquote(request.headers.get("x-atom-filename", ""))[:500]
    if not filename.lower().endswith((".tex", ".pdf")):
        raise HTTPException(400, "请上传 .tex 或 .pdf 论文。")
    provider = request.headers.get("x-atom-provider", "")
    if provider and provider not in PROVIDERS:
        raise HTTPException(400, "请在模型设置中选择可用的服务。")
    preparing = request.headers.get("x-atom-prepare") == "1"
    workflow = request.headers.get("x-atom-workflow", "")
    if workflow not in ("", "focus"):
        raise HTTPException(422, "无法识别工作流，请刷新页面后重试。")
    focused = workflow == "focus"
    replay = focused and not provider and "x-atom-context" in request.headers
    if focused and provider and preparing == bool(request.headers.get("x-atom-node")):
        raise HTTPException(422, "导入和单节点解读需分别提交。")
    if preparing and not provider:
        raise HTTPException(422, "请先选择用于分析文章的模型。")
    try:
        prefix = int(request.headers.get("x-atom-context", "0"))
    except ValueError:
        prefix = -1
    if (prefix < 0 or prefix > MAX_CONTEXT or (replay and not prefix)
            or (prefix and (preparing or not provider and not replay))):
        raise HTTPException(422 if focused else 400, "原文定位信息无效，请重新导入。")
    data = bytearray()
    async for batch in request.stream():
        if len(data) + len(batch) > MAX_BYTES + prefix:
            raise HTTPException(413, "单份论文不能超过 12 MB。")
        data.extend(batch)
    try:
        saved = decode_context(data, prefix)
    except HTTPException as exc:
        if focused:
            raise HTTPException(422, "原文定位信息无效，请重新导入。") from None
        raise
    if not data:
        raise HTTPException(400, "文件为空。")
    if filename.lower().endswith(".pdf") and b"%PDF-" not in data[:1024]:
        raise HTTPException(400, "无法识别 PDF 文件头，请检查文件。")
    raw, filename = bytes(data), Path(filename).name
    if focused and saved is not None:
        if ((replay or "digest" in saved) and saved.get("digest") != sha256(raw).hexdigest()
                or set(saved) - {"plan", "digest", "anchors", "links"}
                or not all(isinstance(saved.get(k, []), list) for k in ("anchors", "links"))):
            raise HTTPException(422, "缓存与当前文件不匹配，请重新导入。")
    options = model_options(request, provider, saved) if provider else {}
    if preparing:
        return stream(lambda send: prepare_stream(raw, filename, options, send), meter)
    try:
        source = await inspect_source(raw, filename, saved)
        paper = source[0]
        if not paper:
            if not provider:
                raise HTTPException(422, "已读取正文，本地规则没找到明确的结论段落。可勾选 AI 解读，让模型从正文查找。视情况会分多次请求。",
                                    headers={"X-Atom-Recoverable": "1"})
            if options["node_id"]:
                raise HTTPException(422, "缺少结论的原文定位信息，请重新导入。")
            async with model_slots:
                paper = await preview(raw, filename, source, options, lambda _: None)
            options["structure"] = paper["structure"]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    paper["id"] = uuid4().hex
    if focused and saved is not None:
        if saved.get("links", []) != paper.get("sourceMap", {}).get("links", []):
            raise HTTPException(422, "未能从原文核对缓存中的引用，请重新导入。")
        if saved.get("anchors", []) != paper.get("sourceMap", {}).get("anchors", []):
            raise HTTPException(422, "未能核对原文定位，请重新导入。")
    if not provider:
        if replay:
            plan = saved.get("plan")
            if (not isinstance(plan, dict) or set(plan) != {"mainIds", "secondaryIds", "overview"}
                    or not apply_plan(paper, plan)):
                raise HTTPException(422, "原文结构与缓存不一致，请重新导入。")
            paper["sourceMap"] = {"digest": saved["digest"], "anchors": saved.get("anchors", []),
                                  "links": saved.get("links", [])}
        if focused:
            focus.clear_details(paper)
        attach_estimates(paper)
        return paper
    if options["node_id"] and not any(n["id"] == options["node_id"] for n in paper["nodes"]):
        raise HTTPException(422, "未找到需要解读的节点。")
    if request.headers.get("x-atom-stream") == "1":
        return stream(lambda send: annotations(paper, options, send), meter)
    async with model_slots:
        result = await enrich_paper(paper, **options)
    attach_estimates(result)
    if meter:
        result["usage"] = meter.snapshot()
    return result


@app.post("/api/ask")
async def ask_selection(request: Request):
    provider = request.headers.get("x-atom-provider", "")
    if provider not in PROVIDERS:
        raise HTTPException(422, "请在模型设置中选择可用的服务。")
    if any(h in request.headers for h in ("x-atom-filename", "x-atom-context", "x-atom-prepare",
                                          "x-atom-plan", "x-atom-node")):
        raise HTTPException(422, "提问只需发送选段与相关上下文。")
    opts = model_options(request, provider, None)
    data = bytearray()
    async for batch in request.stream():
        if len(data) + len(batch) > ask.MAX_BODY:
            raise HTTPException(413, "选段与问题过长，请缩短后再试。")
        data.extend(batch)
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError):
        raise HTTPException(413 if len(data) > ask.MAX_BYTES else 400, "提问数据格式有误。") from None
    try:
        has_image = isinstance(payload, dict) and "image" in payload
        image = payload.pop("image") if has_image else None
        if len(data) - (len(image) if isinstance(image, str) else 0) > ask.MAX_BYTES:
            raise HTTPException(413, "选段与问题过长，请缩短后再试。")
        if has_image:
            opts["image"] = await asyncio.to_thread(ask.validate_image, image, payload)
        prompt = ask.prepare(payload, opts["api_key"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    async def work(send):
        async with model_slots:
            send(await ask.answer(prompt, opts))
    meter = usage.Meter(timed=opts["focus"]) if request.headers.get("x-atom-metrics") == "1" else None
    return stream(work, meter)


@app.post("/api/tex-macros")
async def preview_macros(request: Request):
    """Read supplementary macro declarations without running TeX or calling a model."""
    if request.headers.get("x-atom-tex-macros") != "1":
        raise HTTPException(400, "请从 TeX 公式设置中补充定义。")
    data = bytearray()
    async for batch in request.stream():
        if len(data) + len(batch) > 128 * 1024:
            raise HTTPException(413, "补充定义最多 128 KB，请只粘贴所需的数学宏。")
        data.extend(batch)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "请使用 UTF-8 编码的 TeX 文本。") from None
    async with slots:
        macros = await asyncio.to_thread(read_macros, text)
    if not macros:
        raise HTTPException(422, "未识别到可用的数学宏。请检查命令、花括号及参数，或粘贴简单的定义。")
    return {"texMacros": macros}


@app.get("/api/makb")
def makb_catalogue():
    return knowledge.catalogue()


if (ROOT / "dist/index.html").is_file():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="ui")
