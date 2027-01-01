"""Verify that MAKB stays off throughout import, questions and history.

Run with MATH_ATOM_URL pointing at a local build. The browser's credentialed
requests are intercepted and handled by the in-process API and MockTransport.
"""
import json
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from browser_analysis import BASE, GATED_RESPONSE, PAPER
from browser_selection import PASSAGE, drag_text, open_question, upload_proof
from test_reading import KEY, ReadingTests


QUESTION = "怎样通过二维插值的互补指数得到乘积不等式？"


def check_library_absent(page):
    expect(page.get_by_role("switch", name="MAKB")).to_have_count(0)
    expect(page.locator(".library-menu, .makb-toggle, .kb-toggle, .makb-trace")).to_have_count(0)
    expect(page.locator("body")).not_to_contain_text("MAKB")
    expect(page.locator("body")).not_to_contain_text("证明原子库")


def check(page, api):
    errors, calls = [], []

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {k: v for k, v in req.headers.items() if k.startswith("x-atom-")}
        if url.netloc != urlsplit(BASE).netloc or url.path.startswith("/api/makb"):
            errors.append((url.netloc, url.path))
            return route.abort()
        if req.method == "GET" and not headers:
            return route.continue_()
        if (req.method != "POST" or headers.get("x-atom-workflow") != "focus"
                or {"x-atom-knowledge", "x-atom-makb", "x-atom-fast-model"}.intersection(headers)):
            errors.append((req.method, url.path, sorted(headers)))
            return route.abort()
        if url.path == "/api/parse" and set(headers) == {"x-atom-filename", "x-atom-workflow"}:
            return route.continue_()
        if url.path != "/api/ask":
            errors.append(url.path)
            return route.abort()
        assert headers["x-atom-provider"] == "kimi" and headers["x-atom-key"] == KEY
        job = len(calls) + 1
        api.replies = [{"answer": f"离线回答 {job}"}]
        response = api.client.post("/api/ask", headers=headers, content=req.post_data_buffer)
        trace = api.stream(response)[-1].get("makb") or {}
        assert not trace.get("enabled") and not trace.get("hits")
        calls.append(req.post_data_json)
        return route.fulfill(content_type="application/x-ndjson", body=response.text,
                             headers={"x-mock-job": str(job)})

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script(GATED_RESPONSE)
    page.route("**/*", offline)
    page.goto(BASE)
    page.locator(".paper-select").click()
    expect(page.locator(".papers")).to_be_visible()
    check_library_absent(page)
    page.locator(".paper-select").click()

    page.locator(".settings").click()
    dialog = page.locator("dialog")
    dialog.locator('[name="provider"]').select_option("kimi")
    dialog.locator("input[type=password]").fill(KEY)
    check_library_absent(page)
    dialog.locator(".primary").click()
    upload_proof(page, PAPER)
    check_library_absent(page)
    drag_text(page, page.locator(".proof"), PASSAGE)
    open_question(page)
    panel = page.locator(".ask-panel")
    answer = panel.locator(".ask-answer")
    panel.locator("textarea").fill(QUESTION)
    assert not calls and not api.requests

    # A formerly matching question must stay free of library hints on retry too.
    for job in (1, 2):
        if job == 2:
            panel.locator(".ask-again").click()
        expect(panel.locator("textarea")).to_have_value(QUESTION)
        check_library_absent(page)
        panel.locator(".ask-send").click()
        page.wait_for_function(f"window.mockJob === {job}")
        page.evaluate("window.flush()")
        expect(answer).to_have_text(f"离线回答 {job}")
        check_library_absent(page)

    assert calls[0] == calls[1]
    assert calls[0]["selection"] == PASSAGE and calls[0]["question"] == QUESTION
    for req in api.requests:
        system = json.loads(req.content)["messages"][0]["content"]
        assert all(term not in system for term in ("MAKB", "NS-04", "证明原子库"))

    panel.locator(".ask-close").click()
    page.locator(".ask-log").click()
    expect(answer).to_have_text("离线回答 2")
    panel.locator('[title="上一条问答"]').click()
    expect(answer).to_have_text("离线回答 1")
    check_library_absent(page)
    assert len(calls) == len(api.requests) == 2
    assert not errors, errors


if __name__ == "__main__":
    api = ReadingTests()
    api.setUp()
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=shutil.which("chromium"))
            tab = browser.new_page(viewport={"width": 1380, "height": 920}, service_workers="block")
            tab.set_default_timeout(10000)
            check(tab, api)
            browser.close()
        print("Math Atom MAKB disabled for imports and questions")
    finally:
        api.doCleanups()
