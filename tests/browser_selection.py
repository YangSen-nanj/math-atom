"""Selection-to-question UI, using the real ask API with an offline model.

Run against a local build with Playwright and Chromium. Only uncredentialed
file parsing and local assets can reach the running server.
"""
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser_analysis import BASE, GATED_RESPONSE, PAPER
from test_reading import EXAMPLES, KEY, ReadingTests


ANSWER = r"""**逐项估计**。根据式 (1)，$|a_i-b_i|\le\varepsilon$。

[不跟随](javascript:alert) ![不加载](https://blocked.invalid/asset.png)
<img src="https://blocked.invalid/image" onerror="window.badHTML=true">"""
QUESTION = "为什么这里可以用同一个误差界？"
PASSAGE = "再使用误差上界"


def drag_text(page, container, phrase):
    """Use a DOM range only to locate the endpoints, then drag with the mouse."""
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    bounds = container.evaluate("""(root, phrase) => {
      const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let text; text = walk.nextNode();) {
        const i = text.data.indexOf(phrase);
        if (i === -1) continue;
        const range = new Range();
        range.setStart(text, i);
        range.setEnd(text, i + phrase.length);
        const rects = Array.from(range.getClientRects());
        if (rects.length) return [rects[0].toJSON(), rects.at(-1).toJSON()];
      }
    }""", phrase)
    assert bounds, f"Visible text not found: {phrase}"
    start, end = bounds
    page.mouse.move(start["left"] + 1, start["y"] + start["height"] / 2)
    page.mouse.down()
    page.mouse.move(end["right"] - 1, end["y"] + end["height"] / 2, steps=15)
    page.mouse.up()
    assert page.evaluate("String(getSelection()).trim()") == phrase


def open_question(page, *, right_click=True):
    if right_click:
        x, y = page.evaluate("""() => {
           const rect = getSelection().getRangeAt(0).getClientRects()[0];
           return [rect.left + rect.width / 2, rect.top + rect.height / 2];
        }""")
        page.mouse.click(x, y, button="right")
    menu = page.locator(".ask-selection-menu button, button.ask-selection-menu").filter(has_text="问 AI")
    expect(menu).to_be_visible()
    if right_click:
        menu.click()
    else:
        menu.tap()
    expect(page.locator(".ask-panel")).to_be_visible()
    expect(page.locator(".ask-panel textarea")).to_have_attribute("placeholder", re.compile(".+"))
    expect(page.locator(".ask-send")).to_contain_text("发送")


def upload_proof(page, source):
    page.locator(".upload").click()
    dialog = page.locator("dialog")
    dialog.locator("input[type=file]").set_input_files(source)
    dialog.get_by_role("checkbox").uncheck()
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    page.locator(".root-node .method").click()
    expect(page.locator(".proof")).to_be_visible()
    expect(page.locator(".step, .ask-step, .pdf-step, .explain, .kb-toggle")).to_have_count(0)


def check(page, api):
    errors, submissions = [], []

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        if url.netloc != urlsplit(BASE).netloc:
            errors.append(url.netloc)
            return route.abort()
        headers = {k: v for k, v in req.headers.items() if k.startswith("x-atom-")}
        if req.method == "GET" and not headers:
            return route.continue_()
        if (req.method == "POST" and url.path == "/api/parse"
                and set(headers) == {"x-atom-filename", "x-atom-workflow"}
                and headers["x-atom-workflow"] == "focus"):
            return route.continue_()
        if req.method != "POST" or url.path != "/api/ask":
            errors.append(url.path)
            return route.abort()
        assert headers["x-atom-provider"] == "kimi" and headers["x-atom-key"] == KEY
        assert unquote(headers["x-atom-model"]) == "kimi-k3.1-pro"
        assert headers["x-atom-workflow"] == "focus"
        assert not {"x-atom-scope", "x-atom-focus", "x-atom-knowledge",
                    "x-atom-makb", "x-atom-fast-model"}.intersection(headers)
        assert KEY not in req.post_data and "\\documentclass" not in req.post_data
        submissions.append(req.post_data_json)
        job = len(submissions)
        api.replies = [429 if job == 2 else {"answer": ANSWER}]
        reply = api.client.post("/api/ask", headers=headers, content=req.post_data_buffer)
        event = api.stream(reply)[-1]
        assert (("error" in event) if job == 2 else event["answer"].startswith(ANSWER))
        assert not api.replies and api.tasks() == ["ask"] * job
        return route.fulfill(content_type="application/x-ndjson", body=reply.text,
                             headers={"x-mock-job": str(job)})

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(GATED_RESPONSE)
    page.route("**/*", offline)
    page.goto(BASE)
    page.locator(".settings").click()
    dialog = page.locator("dialog")
    dialog.locator('[name="provider"]').select_option("kimi")
    dialog.locator("input[type=password]").fill(KEY)
    expect(dialog.get_by_role("checkbox")).to_be_checked()
    dialog.locator(".primary").click()
    upload_proof(page, PAPER)

    # Neither importing locally, navigating nor selecting sends anything.
    proof = page.locator(".proof")
    original = proof.inner_text()
    # Re-render App during the selection, just like a dismissing toast or
    # a progress event. The highlighted Markdown must keep its text nodes.
    drag_text(page, proof, PASSAGE)
    for expanded in ["true", "false"]:
        page.locator(".paper-select").evaluate("button => button.click()")
        expect(page.locator(".paper-select")).to_have_attribute("aria-expanded", expanded)
        assert page.evaluate("String(getSelection()).trim()") == PASSAGE
    open_question(page)
    panel = page.locator(".ask-panel")
    expect(panel).to_contain_text(PASSAGE)
    textarea = panel.locator("textarea")
    textarea.press("/")
    expect(textarea).to_have_value("/")
    textarea.fill(QUESTION)
    send = panel.locator(".ask-send")
    assert not submissions
    send.click()
    page.wait_for_function("window.mockJob === 1")
    body = submissions[0]
    assert body["selection"] == PASSAGE and body["question"] == QUESTION
    assert "有限样本" in body["title"] and "定理 1" in body["label"]
    assert body["statement"] and body["before"] and body["after"] and not body.get("pdf")
    assert r"\sum" in body["equations"]["1"]
    assert api.prompts[0]["selection"] == PASSAGE and api.prompts[0]["question"] == QUESTION
    # A second activation while waiting must not issue another request.
    expect(send).to_have_count(0)
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    drag_text(page, proof, PASSAGE)
    open_question(page)
    expect(send).to_be_disabled()
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    page.locator(".ask-log").click()
    panel.locator(".ask-stop").click()
    page.wait_for_function("window.abortedJob === 1")
    assert len(submissions) == 1
    expect(textarea).to_have_value(QUESTION)

    # A rate limit never triggers an implicit retry or loses the question.
    send.click()
    page.wait_for_function("window.mockJob === 2")
    page.evaluate("window.flush()")
    expect(panel).to_contain_text("限流")
    expect(textarea).to_have_value(QUESTION)
    assert len(submissions) == 2
    send.click()
    page.wait_for_function("window.mockJob === 3")
    page.evaluate("window.flush()")
    answer = panel.locator(".ask-answer")
    expect(answer.locator("strong")).to_have_text("逐项估计")
    expect(panel.locator(".makb-trace")).to_have_count(0)
    expect(answer.locator(".katex")).to_have_count(1)
    expect(answer.locator("a, img, script, .katex-error")).to_have_count(0)
    assert submissions[:3] == [body] * 3
    answer.locator(".inline-link").filter(has_text="(1)").click()
    expect(page.locator(".reader h1")).to_have_text("和的绝对值估计")
    expect(page.locator(".highlight")).to_have_attribute("data-number", "1")
    expect(page.locator(".statement .katex-display .tag")).to_have_text("(1)")
    expect(panel).to_have_count(0)
    page.locator('[title="返回上一次阅读位置"]').click()
    expect(proof).to_contain_text(PASSAGE)
    assert proof.inner_text() == original

    # A selection inside the rendered equation must transmit TeX, never
    # concatenated KaTeX MathML, visual glyphs or duplicate copies of a row.
    equation = proof.locator('.equation[data-number="2"]')
    first_row = equation.locator(".katex-html").first
    first_row.scroll_into_view_if_needed()
    first_row.evaluate("""row => {
      const selection = getSelection();
      const range = new Range();
      range.selectNodeContents(row);
      selection.removeAllRanges();
      selection.addRange(range);
    }""")
    open_question(page)
    assert len(submissions) == 3
    send.click()
    page.wait_for_function("window.mockJob === 4")
    tex = submissions[3]["selection"]
    assert r"\frac" in tex and r"\sum" in tex and tex.count(r"\bar a") == 1, tex
    assert "katex" not in tex and "∑" not in tex
    assert submissions[3]["question"] == "" and r"\sum" in submissions[3]["equations"]["1"]

    # Complete a request while the reader is on a different node. History
    # stays with the originating node and reopening it never triggers a call.
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    page.locator('.node [title="引理 1 的证明方法"]').click()
    expect(proof).to_contain_text("反复使用三角不等式")
    page.evaluate("window.flush()")
    expect(page.locator(".ask-log, .ask-panel")).to_have_count(0)
    page.locator('[title="返回上一次阅读位置"]').click()
    page.locator(".ask-log").click()
    expect(answer).to_be_visible()
    expect(panel.locator(".ask-quote .katex annotation")).to_have_text(tex.strip("$"))
    panel.locator('[title="上一条问答"]').click()
    expect(panel.locator(".ask-question")).to_have_text(QUESTION)
    expect(panel.locator(".ask-quote")).to_have_text(PASSAGE)
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    assert proof.inner_text() == original

    # The PDF itself stays local. Select real PDF.js text on page 3 after
    # zooming, and open the floating action directly (no right mouse button).
    upload_proof(page, EXAMPLES / "heat-flow.pdf")
    expect(page.locator(".ask-log")).to_have_count(0)
    page.locator('[title="放大原文"]').click()
    layer = page.locator(".proof .pdf-text-layer[data-page='3']")
    phrase = "prescribed initial value"
    span = layer.locator("span").filter(has_text=phrase).first
    span.scroll_into_view_if_needed()
    drag_text(page, layer, phrase)
    open_question(page, right_click=False)
    assert len(submissions) == 4
    expect(panel).to_contain_text(phrase)
    expect(panel.locator(".ask-warning")).to_contain_text("PDF")
    panel.get_by_text("校正选段").click()
    expect(send).to_be_disabled()
    panel.locator(".ask-edit").fill(phrase + " g(x)")
    panel.get_by_text("完成校正").click()
    textarea.fill("Which initial value?")
    send.click()
    page.wait_for_function("window.mockJob === 5")
    pdf = submissions[4]
    assert pdf["selection"] == phrase + " g(x)" and pdf["page"] == 3 and pdf["pdf"] is True
    assert api.prompts[4]["page"] == 3 and api.prompts[4]["pdf"] is True
    page.evaluate("window.flush()")
    expect(answer).to_be_visible()
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    assert len(submissions) == 5
    assert KEY not in page.locator("body").inner_text()
    assert KEY not in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    assert not page.evaluate("Boolean(window.badHTML)")

    # A narrow touch screen can also select statement prose. Dismissing
    # this draft should keep the reader open and issue no request.
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.locator(".root-node .method").tap()
    page.locator(".tabs button").first.tap()
    statement = page.locator(".statement")
    drag_text(page, statement, "从任意初始点")
    open_question(page, right_click=False)
    expect(panel.locator(".ask-quote")).to_have_text("从任意初始点")
    for control in (panel, send):
        box = control.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(statement).to_be_visible()
    assert len(submissions) == 5
    assert not errors, errors


if __name__ == "__main__":
    api = ReadingTests()
    api.setUp()
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
            tab = browser.new_page(viewport={"width": 1380, "height": 920}, service_workers="block", has_touch=True)
            tab.set_default_timeout(10000)
            check(tab, api)
            browser.close()
        print("Math Atom selection and question tests passed")
    finally:
        api.doCleanups()
