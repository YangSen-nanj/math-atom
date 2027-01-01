"""End-to-end focus imports against a built local UI and an offline model.

Only static assets and public same-origin GETs reach MATH_ATOM_URL. Browser
POSTs are handled by the real ASGI parser with the mock transport from test_focus.
"""
import json
import re
from pathlib import Path
import shutil
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser_analysis import BASE, GATED_RESPONSE
from test_focus import ANSWER, FocusTests, KEY, SUM
from test_reading import EXAMPLES, FORMAL, INFORMAL, PLAN, RANGE_PLAN, informal_results


RANGE_MAP = {
    **RANGE_PLAN,
    "summaries": {"n1": "给定均值时方差不超过端点距离之积。",
                  "n2": "方差至多为区间长度平方的四分之一。"},
}
RANGE_DETAIL = {
    "meaning": "区间两端各占一半时，样本方差取得最大值。",
    "role": "这是全文的主结论，它给出了只依赖区间长度的最优上界。",
}


def check(page, api):
    errors, imports, replays = [], [], []

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {k: v for k, v in req.headers.items() if k.startswith("x-atom-")}
        if url.netloc == urlsplit(BASE).netloc:
            if req.method == "GET" and not headers:
                return route.continue_()
            if url.path == "/api/parse" and req.method == "POST":
                return parse(route, req.post_data_buffer, headers)
        errors.append(url.path)
        return route.abort()

    def parse(route, data, headers):
        assert headers["x-atom-workflow"] == "focus"
        assert not {"x-atom-scope", "x-atom-makb", "x-atom-knowledge", "x-atom-fast-model"} & headers.keys()
        prefix = int(headers.get("x-atom-context", 0))
        meta = json.loads(data[:prefix]) if prefix else {}
        content = data[prefix:]
        assert content in (FORMAL, INFORMAL)
        assert not api.replies
        if not headers.get("x-atom-provider"):
            assert not headers.get("x-atom-key")
            before = api.tasks()
            reply = api.client.post("/api/parse", headers=headers, content=data)
            assert before == api.tasks()
            if meta:
                assert meta["anchors"] and meta["plan"]["mainIds"] == RANGE_PLAN["mainIds"]
                assert reply.status_code == 200
                replays.append(meta["digest"])
            else:
                assert reply.status_code == 422 and reply.headers["x-atom-recoverable"] == "1"
            return route.fulfill(status=reply.status_code, content_type="application/json",
                                 headers={"x-atom-recoverable": reply.headers.get("x-atom-recoverable", "0")},
                                 body=reply.content)

        assert headers["x-atom-provider"] == "kimi" and headers["x-atom-key"] == KEY
        assert "x-atom-metrics" not in headers and headers["x-atom-stream"] == "1"
        control = {}
        if headers.get("x-atom-prepare"):
            assert not meta and "x-atom-node" not in headers
            imports.append(content)
            if content == INFORMAL:
                api.replies = [informal_results, RANGE_MAP]
            elif imports.count(FORMAL) == 1:
                # Two missing excerpts. The supplement recovers only one and
                # must neither overwrite n1 nor mark the fallback n2 as AI.
                api.replies = [{**PLAN, "summaries": {"n1": SUM["n1"]}},
                               {"summaries": {"n1": "错误覆盖。", "n2": "未知", "n3": SUM["n3"]}}]
            else:
                api.replies = [ANSWER]
            control["x-mock-job"] = str(len(imports))
        else:
            assert headers["x-atom-node"] == "n2" and content == INFORMAL
            assert meta["anchors"] and meta["plan"]["mainIds"] == RANGE_PLAN["mainIds"]
            api.replies = [RANGE_DETAIL]

        reply = api.client.post("/api/parse", headers=headers, content=data)
        assert reply.status_code == 200 and not api.replies, reply.text[:150]
        events = [json.loads(line) for line in reply.text.splitlines() if line.strip()]
        assert events[-1].get("done") and not events[-1].get("error")
        # Keep final usage but gate visible stages independently of heartbeats.
        body = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events if set(e) != {"usage"})
        assert KEY not in body and "private reasoning" not in body
        return route.fulfill(content_type="application/x-ndjson", headers=control, body=body)

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(GATED_RESPONSE)
    page.route("**/*", offline)
    page.goto(BASE)
    dialog = page.locator("dialog")
    nodes = page.locator(".node")
    conclusion = page.locator(".reader .conclusion")
    bar = dialog.get_by_role("progressbar")
    start = dialog.locator(".primary")

    def select(name):
        page.locator(".upload").click()
        dialog.locator("input[type=file]").set_input_files(EXAMPLES / name)

    def advance(job, count):
        page.wait_for_function("job => window.mockJob === job", arg=job)
        for _ in range(count):
            page.evaluate("window.advance()")

    # A local miss should be recoverable, with explicit consent before discovery.
    select("informal.tex")
    dialog.locator(".upload-option input").uncheck()
    start.click()
    expect(dialog.locator(".recovery")).to_be_visible()
    assert not api.calls
    dialog.locator(".recovery button").click()
    settings = page.get_by_role("dialog", name="模型设置")
    settings.locator("select[name=provider]").select_option("kimi")
    settings.locator("input[type=password]").fill(KEY)
    settings.get_by_role("checkbox").check()
    settings.locator(".primary").click()
    expect(dialog.locator(".upload-option input")).to_be_checked()
    start.click()
    advance(1, 3)
    expect(bar).to_have_attribute("aria-valuetext", re.compile("按原文查找"))
    expect(page.locator(".paper-select")).not_to_contain_text("variance")
    dialog.get_by_text("停止分析").click()
    assert page.evaluate("window.abortedJob") == 1
    expect(dialog.locator(".dropzone")).to_contain_text("informal.tex")
    start.click()
    advance(2, 5)
    expect(dialog.locator(".first-read")).to_contain_text("核对原文依据")
    expect(page.locator(".paper-select")).not_to_contain_text("variance")
    page.evaluate("window.flush()")
    expect(nodes).to_have_count(2)
    expect(page.locator(".wire")).to_have_count(1)
    expect(page.locator(".overview")).to_have_count(0)
    expect(conclusion).to_contain_text(RANGE_MAP["summaries"]["n2"])
    expect(page.locator(".understand, .role")).to_have_count(0)
    assert api.tasks() == ["discovery", "structure"] * 2

    # Original proof and equation jumps require no paid interpretation.
    page.locator(".root-node .method").click()
    proof = page.locator(".proof")
    expect(proof).to_contain_text("To prove this bound")
    expect(proof.locator('.equation[data-number="3"]')).to_be_visible()
    proof.locator(".inline-link").filter(has_text="(1)").first.click()
    expect(page.locator(".highlight")).to_have_attribute("data-number", "1")
    page.locator('[title="返回上一次阅读位置"]').click()
    expect(proof).to_contain_text("The two readings")
    assert api.tasks() == ["discovery", "structure"] * 2

    page.locator(".root-node .hit").click()
    expect(page.locator(".understand")).to_contain_text(RANGE_DETAIL["meaning"])
    expect(page.locator(".role")).to_contain_text(RANGE_DETAIL["role"])
    expected = ["discovery", "structure"] * 2 + ["detail"]
    assert api.tasks() == expected
    select("informal.tex")
    expect(start).to_contain_text("从缓存打开")
    start.click()
    expect(dialog).to_have_count(0)
    expect(nodes).to_have_count(2)
    expect(page.locator(".wire")).to_have_count(1)
    page.locator(".root-node .hit").click()
    expect(conclusion.locator(".cached")).to_be_visible()
    expect(page.locator(".role")).to_contain_text(RANGE_DETAIL["role"])
    assert len(replays) == 1 and api.tasks() == expected

    # A supplement with a remaining invalid entry preserves the local excerpt.
    select("two-theorems.tex")
    start.click()
    advance(3, 5)
    expect(dialog.locator(".first-read")).to_contain_text("补充 2 个节点的结论摘录")
    expect(nodes).to_have_count(2)
    page.evaluate("window.flush()")
    expect(nodes).to_have_count(3)
    expect(nodes.locator(".node-ai")).to_have_count(2)
    expect(conclusion.locator(".map-model")).to_have_text("本地提取")
    expect(nodes.filter(has_text=SUM["n1"])).to_have_count(1)
    expect(nodes.filter(has_text=SUM["n3"])).to_have_count(1)
    expect(page.locator(".understand, .role")).to_have_count(0)
    expected += ["structure", "summaries"]
    assert api.tasks() == expected and api.calls[-1]["summaryIds"] == ["n2", "n3"]
    expect(page.locator(".stats-button, .stat-row")).to_have_count(0)
    expect(page.locator(".node.completed")).to_have_count(0)

    # The partial import was never cached as complete. Re-import can recover it.
    select("two-theorems.tex")
    start.click()
    advance(4, 1)
    page.evaluate("window.flush()")
    expect(dialog).to_have_count(0)
    expect(nodes.locator(".node-ai")).to_have_count(3)
    expect(conclusion.locator(".map-model")).to_contain_text("kimi-k3.1-pro")
    expect(conclusion.locator(".markdown .katex").first).to_be_visible()
    assert api.tasks() == expected + ["structure"]
    assert not errors, errors


if __name__ == "__main__":
    api = FocusTests()
    api.setUp()
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
            tab = browser.new_page(viewport={"width": 1380, "height": 860}, service_workers="block")
            tab.set_default_timeout(10000)
            check(tab, api)
            browser.close()
        api.tearDown()
        print("Offline discovery, replay and partial-summary browser tests passed")
    finally:
        api.doCleanups()
