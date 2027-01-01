"""Local full-paper reader, navigation and question regression.

MATH_ATOM_URL=http://127.0.0.1:3000 python tests/browser_original.py
All model traffic is intercepted. No API key or provider connection is needed.
"""
import json
import os
import re
from pathlib import Path
import shutil
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.crop import validate_image


BASE = os.environ.get("MATH_ATOM_URL", "http://127.0.0.1:3000").rstrip("/")
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
KEY = "original-test-key"
PHRASE = "prescribed initial value"


def center(item):
    # Finish the viewport adjustment before selecting. A scroll event dismisses
    # the floating selection menu and PDF.js resizes the text layer on zoom.
    item.evaluate("""async el => {
        el.scrollIntoView({block: 'center', inline: 'center'});
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }""")


def rectangle(page, item, phrase):
    page.locator(".original-reader .pdf-crop-toggle").click()
    expect(page.locator(".pdf-crop-overlay")).to_be_visible()
    center(item)
    x, y, right, bottom = item.evaluate("""(span, phrase) => {
        const text = span.firstChild, i = text.data.indexOf(phrase);
        const r = document.createRange();
        r.setStart(text, i);
        r.setEnd(text, i + phrase.length);
        const b = r.getBoundingClientRect();
        return [Math.round(b.left), Math.floor(b.top) - 1,
                Math.round(b.right), Math.ceil(b.bottom) + 1];
    }""", phrase)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(right, bottom, steps=6)
    expect(page.locator(".pdf-crop-box")).to_be_visible()
    page.mouse.up()
    expect(page.locator(".pdf-crop-overlay")).to_have_count(0)
    expect(page.locator(".ask-panel")).to_be_visible()
    expect(page.locator(".ask-panel .ask-quote")).to_have_text(phrase)


def select(page, item, phrase):
    center(item)
    left, right, y = item.evaluate("""(el, phrase) => {
        const node = el.firstChild, i = node.data.indexOf(phrase);
        const r = new Range();
        r.setStart(node, i);
        r.setEnd(node, i + phrase.length);
        const bounds = r.getBoundingClientRect();
        return [bounds.left + 1, bounds.right - 1, bounds.y + bounds.height / 2];
    }""", phrase)
    page.mouse.move(left, y)
    page.mouse.down()
    page.mouse.move(right, y, steps=10)
    page.mouse.up()
    assert page.evaluate("String(getSelection())") == phrase
    page.locator(".ask-selection-menu button").filter(has_text="问 AI").click()
    expect(page.locator(".ask-panel .ask-quote")).to_have_text(phrase)


def upload(page, name):
    page.locator(".upload").click()
    dialog = page.locator("dialog")
    dialog.locator(".upload-option input[type=checkbox]").uncheck()
    dialog.locator("input[type=file]").set_input_files(EXAMPLES / name)
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    page.locator(".open-original").click()
    expect(page.locator(".original-reader")).to_be_visible()
    expect(page.locator(".original-reader .ask-log")).to_have_count(0)


def check(page):
    errors, calls = [], []
    origin = urlsplit(BASE)
    assert origin.hostname in {"localhost", "127.0.0.1", "::1"}

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {k: v for k, v in req.headers.items() if k.startswith("x-atom-")}
        if (url.scheme, url.netloc) == (origin.scheme, origin.netloc):
            if req.method == "GET" and not headers:
                return route.continue_()
            if (req.method == "POST" and url.path == "/api/parse"
                    and set(headers) == {"x-atom-workflow", "x-atom-filename"}
                    and headers["x-atom-workflow"] == "focus"):
                return route.continue_()
            if req.method == "POST" and url.path == "/api/ask":
                assert headers["x-atom-key"] == KEY and headers["x-atom-provider"] == "kimi"
                assert KEY not in req.post_data and "%PDF-" not in req.post_data
                data = req.post_data_json
                assert data["label"] == "论文原文" and not data["statement"]
                assert data["question"] == "请解释这里"
                calls.append(data)
                event = {"done": True, "answer": f"原文解答 {len(calls)}"}
                return route.fulfill(content_type="application/x-ndjson", body=json.dumps(event) + "\n")
        errors.append((req.method, url.path))
        return route.abort()

    def submit(number):
        page.locator(".ask-panel .ask-label textarea").fill("请解释这里")
        assert len(calls) == number - 1
        page.locator(".ask-send").click()
        expect(page.locator(".ask-answer")).to_have_text(f"原文解答 {number}")
        assert len(calls) == number
        page.locator(".ask-close").click()
        return calls[-1]

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.context.route("**/*", offline)
    page.goto(BASE)
    page.locator(".settings").click()
    dialog = page.locator("dialog")
    dialog.locator("select[name=provider]").select_option("kimi")
    dialog.locator("input[type=password]").fill(KEY)
    dialog.locator(".primary").click()
    reader = page.locator(".original-reader")
    page.locator(".open-original").click()
    code = reader.locator(".original-code")
    expect(code).to_contain_text(r"\documentclass")
    assert code.text_content() == (EXAMPLES / "gradient-descent.tex").read_text()
    reader.locator(".pdf-crop-toggle").click()
    expect(reader.locator(".pdf-crop-overlay")).to_be_visible()
    page.keyboard.press("Escape")
    expect(reader.locator(".pdf-crop-overlay")).to_have_count(0)
    expect(code).to_be_visible()
    reader.locator(".original-back").click()

    # A source selection need not belong to a theorem. A TeX rectangle
    # transmits only the exact enclosed characters, never a synthetic image.
    upload(page, "two-theorems.tex")
    expect(code).to_contain_text(r"\end{document}")
    assert code.text_content() == (EXAMPLES / "two-theorems.tex").read_text()
    phrase = "实数样本的微小改变"
    select(page, code.locator("span").filter(has_text=phrase), phrase)
    body = submit(1)
    assert body["selection"] == phrase and not body["pdf"] and not body.get("page")
    assert body["before"] and body["after"]
    tex = r"\usepackage"
    rectangle(page, code.locator("span").filter(has_text=tex).first, tex)
    body = submit(2)
    assert body["selection"] == tex and not body["pdf"] and "image" not in body
    assert not body["before"] and not body["after"]
    reader.locator(".original-back").click()
    page.locator(".open-original").click()
    reader.locator(".ask-log").click()
    expect(reader.locator(".ask-answer")).to_have_text("原文解答 2")
    reader.locator(".ask-close").click()
    reader.locator(".original-back").click()

    upload(page, "heat-flow.pdf")
    canvas = reader.locator(".pdf-layer canvas")
    number = reader.locator(".original-page")
    expect(canvas).to_be_visible()
    number.fill("1")
    number.press("Enter")
    expect(canvas).to_have_attribute("aria-label", "PDF 原文第 1 页")
    # The author lies outside the theorem's vertically cropped source.
    expect(reader.locator(".pdf-text-layer")).to_contain_text(re.compile(r"Math\s*Atom"))
    expect(reader.locator('[title="上一页"]')).to_be_disabled()
    reader.locator('[title="下一页"]').click()
    expect(canvas).to_have_attribute("aria-label", "PDF 原文第 2 页")
    reader.locator('[title="上一页"]').click()
    expect(number).to_have_value("1")
    number.fill("999")
    number.press("Enter")
    expect(number).to_have_value("3")
    expect(canvas).to_have_attribute("aria-label", "PDF 原文第 3 页")
    expect(reader.locator('[title="下一页"]')).to_be_disabled()
    reader.locator('[title="适合整页"]').click()
    expect(reader.locator(".original-body")).to_have_class("original-body fit")
    assert reader.locator(".original-body").evaluate("el => el.scrollHeight <= el.clientHeight + 1")
    reader.locator('[title="适合宽度"]').click()
    width = canvas.bounding_box()["width"]
    reader.locator('[title="放大原文"]').click()
    assert canvas.bounding_box()["width"] > width

    span = reader.locator(".pdf-text-layer[data-page='3'] span").filter(has_text=PHRASE).first
    select(page, span, PHRASE)
    body = submit(3)
    assert body["selection"] == PHRASE and body["pdf"] is True and body["page"] == 3
    assert "image" not in body
    rectangle(page, span, PHRASE)
    preview = reader.locator(".ask-crop-preview img").get_attribute("src")
    # Turning pages while a draft is open must not change the quoted page.
    reader.locator('[title="上一页"]').click()
    expect(number).to_have_value("2")
    expect(reader.locator(".ask-meta")).to_contain_text("第 3 页")
    body = submit(4)
    assert body["image"] == preview and body["page"] == 3 and body["pdf"] is True
    assert body["selection"] == PHRASE and not body["before"] and not body["after"]
    assert validate_image(preview, dict(body)).startswith("data:image/png;base64,")
    reader.locator(".original-back").click()
    page.locator(".open-original").click()
    expect(canvas).to_have_attribute("aria-label", "PDF 原文第 2 页")
    page.set_viewport_size({"width": 390, "height": 844})
    for control in (number, reader.locator(".pdf-crop-toggle"), reader.locator(".ask-log"),
                    reader.locator(".original-back")):
        box = control.bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= 390, box
    reader.locator(".ask-log").tap()
    expect(reader.locator(".ask-answer")).to_have_text("原文解答 4")
    expect(reader.locator(".ask-meta")).to_contain_text("第 3 页")
    reader.locator(".ask-close").tap()
    reader.locator(".original-back").tap()
    expect(reader).to_have_count(0)
    assert len(calls) == 4 and not errors, errors


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1360, "height": 880}, has_touch=True,
                                service_workers="block")
        page.set_default_timeout(9000)
        check(page)
        browser.close()
    print("Math Atom original PDF and TeX browser regression passed")
