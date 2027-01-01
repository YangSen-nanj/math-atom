"""PDF region questions against the local build. No model traffic leaves Chromium."""
import base64
import json
from pathlib import Path
import shutil
import struct
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_analysis import BASE, GATED_RESPONSE, KEY

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.crop import validate_image

PDF = Path(__file__).resolve().parents[1] / "examples" / "heat-flow.pdf"
PHRASE = "prescribed initial value"
QUESTION = "这里的初值条件如何使用？"


def crop_area(page):
    # Measure a substring of the real PDF.js text layer. Surrounding words on
    # the same line must not be sent, even at non-default zoom.
    span = page.locator(".proof .pdf-text-layer span").filter(has_text=PHRASE).first
    expect(span).to_be_visible()
    span.evaluate("el => el.scrollIntoView({block:'center',inline:'center'})")
    return span.evaluate("""(span, phrase) => {
        const text = span.firstChild, start = text.data.indexOf(phrase);
        const range = new Range();
        range.setStart(text, start);
        range.setEnd(text, start + phrase.length);
        const b = range.getBoundingClientRect();
        return [Math.round(b.left), Math.floor(b.top)-1,
                Math.round(b.right), Math.ceil(b.bottom)+1];
    }""", PHRASE)


def drag(page, *, touch=False, no_layer=False):
    toolbar = page.locator(".proof .pdf-crop-toggle")
    toolbar.tap() if touch else toolbar.click()
    expect(toolbar).to_have_attribute("aria-pressed", "true")
    x, y, right, bottom = crop_area(page)
    bounds = page.locator('.proof canvas').bounding_box()
    if no_layer:
        page.locator(".proof .pdf-text-layer").evaluate("layer => layer.remove()")
    if touch:
        cdp = page.context.new_cdp_session(page)
        for action, points in [
            ("touchStart", [{"x": x, "y": y}]),
            ("touchMove", [{"x": right, "y": bottom}]),
            ("touchEnd", []),
        ]:
            cdp.send("Input.dispatchTouchEvent", {"type": action, "touchPoints": points})
        cdp.detach()
    else:
        # Drag bottom right to top left, also exercising pointer capture.
        page.mouse.move(right, bottom)
        page.mouse.down()
        page.mouse.move(x, y, steps=6)
        expect(page.locator(".pdf-crop-box")).to_be_visible()
        page.mouse.up()
    expect(toolbar).to_have_attribute("aria-pressed", "false")
    preview = page.locator(".ask-crop-preview img")
    expect(preview).to_be_visible()
    if not no_layer:
        expect(page.locator(".ask-crop-layer blockquote")).to_have_text(PHRASE)
    encoded = preview.get_attribute("src")
    assert encoded.startswith("data:image/png;base64,")
    raw = base64.b64decode(encoded.split(",", 1)[1], validate=True)
    assert len(raw) <= 4 * 1024 * 1024 and raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", raw[16:24])
    assert right - x < width <= 3000 and bottom - y < height <= 3000
    assert width * height <= 5_000_000
    # Compare the preview with the high-resolution source pixels. A screenshot
    # of the visible DOM or an entire page masquerading as a crop must fail.
    assert preview.evaluate("""async (img, [x,y,bounds]) => {
        await img.decode();
        const canvas = document.querySelector('.proof .pdf-frame canvas');
        const w = img.naturalWidth, h = img.naturalHeight;
        if (w >= canvas.width || h >= canvas.height) return false;
        const c = document.createElement('canvas');
        c.width = w; c.height = h;
        const ctx = c.getContext('2d');
        ctx.drawImage(img,0,0);
        const preview = ctx.getImageData(0,0,w,h).data;
        const src = canvas.getContext('2d').getImageData(
          Math.ceil((x - bounds.x) * canvas.width / bounds.width),
          Math.ceil((y - bounds.y) * canvas.height / bounds.height), w, h).data;
        return preview.some(v => v < 80) && preview.every((v,i) => v === src[i]);
    }""", [x, y, bounds])
    return encoded


def check(page):
    errors, posts = [], []

    def route_request(route):
        request = route.request
        url = urlsplit(request.url)
        headers = {k: v for k, v in request.headers.items() if k.startswith("x-atom-")}
        if url.netloc != urlsplit(BASE).netloc:
            errors.append(url.netloc)
            return route.abort()
        if (request.method == "GET" and not headers) or (
            request.method == "POST" and url.path == "/api/parse"
            and set(headers) == {"x-atom-filename", "x-atom-workflow"}
            and headers["x-atom-workflow"] == "focus"
        ):
            return route.continue_()
        if request.method != "POST" or url.path != "/api/ask":
            errors.append(url.path)
            return route.abort()
        assert headers["x-atom-key"] == KEY and KEY not in request.post_data
        assert headers["x-atom-workflow"] == "focus" and headers["x-atom-provider"] == "kimi"
        assert not {"x-atom-makb", "x-atom-knowledge", "x-atom-fast-model"}.intersection(headers)
        posts.append(request.post_data_json)
        event = {"done": True, "answer": r"**转写** $u_0$。解释初值条件。"}
        if len(posts) == 3:
            event = {"done": True, "error": "模型不支持图片，请改用仅发文字。"}
        return route.fulfill(content_type="application/x-ndjson", body=json.dumps(event) + "\n",
                             headers={"x-mock-job": str(len(posts))})

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(GATED_RESPONSE)
    page.route("**/*", route_request)
    page.goto(BASE)
    page.locator(".settings").click()
    dialog = page.locator("dialog")
    dialog.locator('[name="provider"]').select_option("kimi")
    dialog.locator("input[type=password]").fill(KEY)
    dialog.locator(".primary").click()
    page.locator(".upload").click()
    dialog.locator("input[type=file]").set_input_files(PDF)
    dialog.get_by_role("checkbox").uncheck()
    dialog.locator(".primary").click()
    page.locator(".root-node .method").click()
    expect(page.locator(".proof canvas")).to_be_visible()
    page.locator('[title="放大原文"]').click()
    panel = page.locator(".ask-panel")
    send = panel.locator(".ask-send")
    expect(page.get_by_role("switch", name="MAKB")).to_have_count(0)

    # Arming, tapping too small a region, Escape and dismissing the preview
    # should not send a request or close the reader.
    page.locator(".proof .pdf-crop-toggle").click()
    x, y, _, _ = crop_area(page)
    page.mouse.click(x, y)
    expect(page.locator(".pdf-crop-hint")).to_contain_text("选区太小")
    page.keyboard.press("Escape")
    expect(page.locator(".pdf-crop-overlay")).to_have_count(0)
    drag(page)
    panel.locator(".ask-close").click()
    expect(panel).to_have_count(0)
    image = drag(page)
    panel.locator(".ask-label textarea").fill(QUESTION)
    assert not posts
    send.click()
    page.wait_for_function("window.mockJob === 1")
    payload = posts[0]
    assert payload["image"] == image and payload["selection"] == PHRASE
    assert payload["pdf"] is True and payload["page"] == 3
    assert validate_image(image, dict(payload)).startswith("data:image/png;base64,")
    assert not payload.get("before") and not payload.get("after") and "crop" not in payload
    assert payload["question"] == QUESTION and "%PDF-" not in json.dumps(payload)
    page.evaluate("window.flush()")
    expect(panel.locator(".ask-answer .katex")).to_have_count(1)
    expect(panel.locator(".makb-trace")).to_have_count(0)
    panel.locator(".ask-again").click()
    send.click()
    page.wait_for_function("window.mockJob === 2")
    panel.locator(".ask-stop").click()
    page.wait_for_function("window.abortedJob === 2")
    expect(panel.locator(".ask-error")).to_contain_text("已停止")
    assert len(posts) == 2 and posts[1]["image"] == image

    # Model rejects image. No automatic retry. Switching modes preserves the
    # question, but only user-approved text is transmitted on the next send.
    panel.locator(".ask-label textarea").fill(QUESTION)
    send.click()
    page.wait_for_function("window.mockJob === 3")
    page.evaluate("window.flush()")
    expect(panel.locator(".ask-error")).to_contain_text("模型不支持图片")
    panel.get_by_role("button", name="仅发文字").click()
    layer = panel.locator(".ask-crop-text")
    expect(layer).to_have_value(PHRASE)
    layer.fill(" corrected initial value ")
    assert len(posts) == 3 and posts[2]["image"] == image
    send.click()
    page.wait_for_function("window.mockJob === 4")
    payload = posts[3]
    assert payload["selection"].strip() == "corrected initial value"
    assert payload["question"] == QUESTION
    assert "image" not in payload and "data:image/" not in json.dumps(payload)
    page.evaluate("window.flush()")
    expect(panel.locator(".ask-answer")).to_be_visible()
    panel.locator(".ask-close").click()

    # A touch drag on a page lacking selectable text still supports vision.
    page.set_viewport_size({"width": 390, "height": 844})
    image = drag(page, touch=True, no_layer=True)
    expect(send).to_be_enabled()
    panel.get_by_role("button", name="仅发文字").tap()
    expect(send).to_be_disabled()
    panel.get_by_role("button", name="识图提问").tap()
    for control in (panel, send, page.locator(".pdf-crop-toggle")):
        b = control.bounding_box()
        assert b["x"] >= 0 and b["x"] + b["width"] <= 390
    send.tap()
    page.wait_for_function("window.mockJob === 5")
    assert len(posts) == 5 and posts[-1]["image"] == image and posts[-1]["selection"] == ""
    page.evaluate("window.flush()")
    expect(panel.locator(".ask-answer")).to_be_visible()
    storage = page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    assert "data:image/" not in storage and KEY not in storage
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1380, "height": 920}, has_touch=True,
                                service_workers="block")
        page.set_default_timeout(10000)
        check(page)
        browser.close()
    print("Math Atom PDF region selection and visual Q&A passed")

