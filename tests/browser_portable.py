"""Offline end-to-end tests for model palettes and portable reading sessions."""
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_original import BASE, EXAMPLES, KEY, PHRASE, rectangle, upload


def check(page):
    errors, calls = [], []
    origin = urlsplit(BASE)
    assert origin.hostname in {"localhost", "127.0.0.1", "::1"}

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        if (url.scheme, url.netloc) == (origin.scheme, origin.netloc):
            if req.method == "GET":
                return route.continue_()
            calls.append(url.path)
            if (url.path == "/api/parse" and
                    {k for k in req.headers if k.startswith("x-atom-")}
                    == {"x-atom-workflow", "x-atom-filename"}):
                return route.continue_()
            if url.path == "/api/ask" and req.headers["x-atom-key"] == KEY:
                assert req.post_data_json["page"] == 3
                answer = {"done": True, "answer": "原文回答示例"}
                return route.fulfill(content_type="application/x-ndjson", body=json.dumps(answer) + "\n")
        errors.append((req.method, url.path))
        return route.abort()

    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.context.route("**/*", offline)
    page.goto(BASE)
    dialog = page.locator("dialog")
    settings = page.locator(".settings")
    provider = dialog.locator("select[name=provider]")
    root = page.locator("html")
    colors = set()
    for name in ("qwen", "deepseek", "glm", "openai", "doubao", "kimi"):
        settings.click()
        expect(dialog.locator(".toggle-row input")).to_be_checked()
        provider.select_option(name)
        expect(root).to_have_attribute("data-theme", name)
        field = dialog.locator("input[type=password]")
        expect(field).to_have_value("")
        field.fill(KEY)
        dialog.locator(".primary").click()
        expect(dialog).to_have_count(0)
        expect(root).to_have_attribute("data-theme", name)
        colors.add(root.evaluate("""el => {
          const s = getComputedStyle(el)
          return ['--canvas','--action','--accent','--surface'].map(v=>s.getPropertyValue(v)).join()
        }"""))
        if os.environ.get("MATH_ATOM_SCREENSHOTS"):
            page.evaluate("document.fonts.ready")
            page.screenshot(path=Path(os.environ["MATH_ATOM_SCREENSHOTS"]) / f"theme-{name}.png",
                            style=".toast{visibility:hidden}", animations="disabled")
    assert len(colors) == 6
    settings.click()
    provider.select_option("qwen")
    expect(root).to_have_attribute("data-theme", "qwen")
    dialog.locator("button.secondary").click()
    expect(root).to_have_attribute("data-theme", "kimi")
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 800})
        for selector in [".save-results", ".open-original", ".settings", ".upload"]:
            button = page.locator(selector)
            expect(button).to_be_visible()
            box = button.bounding_box()
            assert -1 <= box["x"] and box["x"] + box["width"] <= width + 1, (width, selector, box)
    page.set_viewport_size({"width": 1360, "height": 880})

    def save(option, include):
        page.locator(".save-results").click()
        dialog.locator("label").filter(has_text=option).locator("input").set_checked(include)
        with page.expect_download() as download:
            dialog.locator(".primary").click()
        expect(dialog).to_have_count(0)
        file = download.value
        assert file.suggested_filename.endswith(".mathatom")
        data = file.path().read_bytes()
        assert KEY.encode() not in data
        return data

    def reopen(data):
        page.reload()
        page.locator(".paper-select").click()
        page.get_by_text("导入结果", exact=True).click()
        dialog.locator("input[type=file]").set_input_files({
            "name": "保存的结果.mathatom", "mimeType": "application/octet-stream", "buffer": data})
        dialog.locator(".primary").click()
        expect(dialog).to_have_count(0)

    upload(page, "heat-flow.pdf")
    reader = page.locator(".original-reader")
    number = reader.locator(".original-page")
    number.fill("3")
    number.press("Enter")
    span = reader.locator(".pdf-text-layer[data-page='3'] span").filter(has_text=PHRASE).first
    rectangle(page, span, PHRASE)
    preview = reader.locator(".ask-crop-preview img").get_attribute("src")
    reader.locator(".ask-panel .ask-label textarea").fill("请说明这里的初值条件")
    reader.locator(".ask-send").click()
    expect(reader.locator(".ask-answer")).to_have_text("原文回答示例")
    reader.locator(".ask-close").click()
    data = save("包含已完成的问答", True)
    assert preview.encode() in data and "请说明这里的初值条件".encode() in data
    reopen(data)
    expect(number).to_have_value("3")
    expect(reader.locator(".pdf-text-layer[data-page='3']")).to_be_visible()
    reader.locator(".ask-log").click()
    expect(reader.locator(".ask-answer")).to_have_text("原文回答示例")
    assert reader.locator(".ask-crop-preview img").get_attribute("src") == preview
    reader.locator(".ask-close").click()
    plain = save("包含已完成的问答", False)
    assert preview.encode() not in plain and "请说明这里的初值条件".encode() not in plain
    reopen(plain)
    expect(number).to_have_value("3")
    expect(reader.locator(".ask-log")).to_have_count(0)
    reader.locator(".original-back").click()
    assert calls == ["/api/parse", "/api/ask"]

    for button, name in [(".upload", "least-squares.tex"), (".citation", "shift.tex")]:
        page.locator(button).click()
        dialog.locator(".upload-option input").uncheck()
        dialog.locator("input[type=file]").set_input_files(EXAMPLES / name)
        dialog.locator(".primary").click()
        expect(dialog).to_have_count(0)
    expect(page.locator(".wire.linked")).to_have_count(1)
    paper = (EXAMPLES / "shift.tex").read_bytes()
    assert paper not in save("包含关联文献", False)
    linked = save("包含关联文献", True)
    assert paper in linked
    reopen(linked)
    expect(page.locator(".wire.linked")).to_have_count(1)
    page.locator(".citation").click()
    expect(page.locator(".reader h1")).to_have_text("平移恒等式")
    page.locator('[title="返回引用论文"]').click()
    expect(page.locator(".reader h1")).to_have_text("样本均值的最优性")
    assert calls == ["/api/parse", "/api/ask", "/api/parse", "/api/parse"]
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1360, "height": 880}, service_workers="block")
        page.set_default_timeout(9000)
        check(page)
        browser.close()
    print("Math Atom portable session and palette tests passed")
