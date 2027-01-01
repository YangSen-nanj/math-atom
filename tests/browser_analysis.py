"""Run against a local Math Atom build with Playwright + Chromium.

The app parses the real TeX example. Every model request is intercepted in
the browser; even a malformed request with a model header is never forwarded.
"""
import json
import os
import sys
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

BASE = os.getenv("MATH_ATOM_URL", "http://127.0.0.1:3000").rstrip("/")
PAPER = Path(__file__).resolve().parents[1] / "examples" / "two-theorems.tex"
KEY = "browser-test-only"

# Playwright route.fulfill sends one body. Expose it to the app as real
# stream chunks released on demand, so progress and cancellation need no sleeps.
GATED_RESPONSE = """
const originalFetch = window.fetch.bind(window);
window.fetch = async (url, init) => {
  const r = await originalFetch(url, init);
  const job = r.headers.get('x-mock-job');
  if (!job) return r;
  const events = (await r.text()).trimEnd().split('\\n');
  const bytes = new TextEncoder();
  return new Response(new ReadableStream({
    start(controller) {
      window.mockJob = Number(job);
      window.flush = () => { while (events.length) window.advance(); };
      window.advance = () => {
        const record = bytes.encode(events.shift() + '\\n');
        const firstWide = record.findIndex(byte => byte >= 0xc0);
        const split = firstWide < 0 ? 7 : firstWide + 1;
        controller.enqueue(record.slice(0, split));
        controller.enqueue(record.slice(split));
        if (!events.length) controller.close();
      };
      init.signal.addEventListener('abort', () => {
        window.abortedJob = Number(job);
        controller.error(init.signal.reason);
      });
    }
  }));
};
"""


def check(page, api):
    from test_focus import ANSWER, DETAIL, KEY as credential
    errors, traffic = [], []
    waiting = set()

    def offline(route):
        req = route.request
        u = urlsplit(req.url)
        headers = {k: v for k, v in req.headers.items() if k.startswith("x-atom-")}
        if u.netloc == urlsplit(BASE).netloc:
            if req.method == "GET" and not headers:
                return route.continue_()
            if req.method == "POST" and u.path == "/api/parse":
                assert headers["x-atom-workflow"] == "focus"
                assert not {"x-atom-metrics","x-atom-makb", "x-atom-fast-model"}.intersection(headers)
                if "x-atom-provider" in headers:
                    assert headers["x-atom-provider"] == "deepseek"
                    assert headers["x-atom-model"] == "deepseek-v4-pro"
                    assert headers["x-atom-key"] == credential
                traffic.append(headers)
                response = api.client.post(u.path, headers=headers, content=req.post_data_buffer)
                job = len(traffic)
                return route.fulfill(status=response.status_code, body=response.text,
                                     headers={"x-mock-job": str(job)} if job in waiting else {},
                                     content_type=response.headers["content-type"])
        errors.append(u.path)
        return route.abort()

    def shot(name):
        if not os.getenv("MATH_ATOM_SCREENSHOTS"):
            return
        page.mouse.move(1, 1)
        page.evaluate("document.fonts.ready")
        expect(page.locator(".toast")).to_have_count(0, timeout=7000)
        page.screenshot(path=str(Path(os.environ["MATH_ATOM_SCREENSHOTS"]) / (name + ".png")),
                        animations="disabled")

    def setup():
        page.locator(".settings").click()
        dialog.locator('[name="provider"]').select_option("deepseek")
        expect(dialog.locator('select[name=provider] option')).to_have_count(7)
        expect(dialog.locator("input[name=model]")).to_have_value("deepseek-v4-pro")
        dialog.locator('input[type=password]').fill(credential)
        dialog.locator(".models-form input[type=checkbox]").check()
        dialog.locator(".primary").click()

    def select():
        page.locator(".upload").click()
        dialog.locator("input[type=file]").set_input_files(PAPER)

    def disk():
        return page.evaluate("""async () => new Promise((resolve,reject) => {
          const req = indexedDB.open("math-atom-readings");
          req.onsuccess = () => {
            const data = req.result.transaction("results").objectStore("results").getAll();
            data.onsuccess = () => resolve(data.result);
            data.onerror = reject;
          };
          req.onerror = reject;
        })""")

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script(GATED_RESPONSE)
    page.route("**/*", offline)
    page.goto(BASE)
    dialog = page.locator("dialog")
    root = page.locator(".root-node .hit").first
    reader = page.locator(".reader")
    meaning = reader.locator(".understand")
    setup()
    select()
    expect(dialog.locator('.upload-option input')).to_be_checked()
    expect(dialog.locator('[name=testMode]')).to_have_count(0)
    expect(dialog.locator('.primary')).to_contain_text('Go Atom')
    expect(page.locator('.stats-button')).to_have_count(0)
    shot("import")
    api.replies.append(ANSWER)
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    expect(reader.locator(".conclusion .markdown")).to_contain_text("单项误差")
    expect(reader.locator(".conclusion .katex").first).to_be_visible()
    expect(page.locator(".root-node .summary").first).to_contain_text("单项误差")
    expect(reader.locator(".understand, .role")).to_have_count(0)
    expect(page.locator(".analysis-bar")).to_have_count(0)
    page.locator(".root-node .method").first.click()
    expect(reader.locator(".proof")).to_be_visible()
    page.locator(".root-node .show-conditions").first.click()
    expect(reader.locator(".row-entry").first).to_be_visible()
    assert api.tasks() == ["structure"]
    api.replies.append(DETAIL)
    waiting.add(2)
    root.click()
    page.wait_for_function("window.mockJob === 2")
    expect(page.locator(".analysis-bar")).to_be_visible()
    root.click()
    page.evaluate("window.flush()")
    expect(meaning).to_contain_text(DETAIL["meaning"])
    expect(reader.locator(".role")).to_contain_text(DETAIL["role"])
    expect(reader.locator(".conclusion .markdown")).to_contain_text("单项误差")
    assert api.tasks() == ["structure", "detail"]
    expect(page.locator(".root-node.completed")).to_have_count(1)
    expect(page.locator(".node.completed")).to_have_count(1)
    expect(page.locator(".tabs")).to_contain_text("依赖关系")
    shot("reader")
    page.locator(".save-results").click()
    shot("save")
    with page.expect_download() as download:
        dialog.locator(".primary").click()
    result=download.value
    assert result.suggested_filename.endswith(".mathatom")
    blob=result.path().read_bytes()
    assert credential.encode() not in blob and blob.endswith(PAPER.read_bytes())
    assert blob.startswith(b"MathAtom/1")
    expect(dialog).to_have_count(0)
    root.click()
    expect(page.locator(".analyze .cached")).to_be_visible()
    original = disk()
    assert sorted(e["kind"] for e in original) == ["detail", "map"]
    assert credential not in json.dumps(original) and "\\documentclass" not in json.dumps(original)
    assert len(traffic) == 2

    # A resumed session has no API key and can open a saved graph and detail.
    page.reload()
    select()
    dialog.locator(".restore-row button").click()
    expect(dialog).to_have_count(0)
    expect(reader.locator(".conclusion .markdown")).to_contain_text("单项误差")
    expect(page.locator(".root-node.completed")).to_have_count(1)
    expect(page.locator(".analyze .cached")).to_be_visible()
    expect(meaning).to_contain_text(DETAIL["meaning"])
    page.locator(".node .hit[aria-label^=引理]").first.click()
    expect(reader.locator(".analyze button")).to_contain_text("解读当前节点")
    assert len(traffic) == 3 and "x-atom-key" not in traffic[-1]
    assert api.tasks() == ["structure", "detail"]

    # Remove IndexedDB state and read the file without a key, parser or model.
    page.locator(".paper-select").click()
    page.locator(".cache-menu").click()
    dialog.get_by_text("清除本篇", exact=True).click()
    dialog.locator(".primary").click()
    expect(dialog).to_have_count(0)
    assert not disk()
    page.reload()
    page.locator(".upload").click()
    dialog.get_by_text("导入结果",exact=True).click()
    expect(dialog.locator(".upload-option")).to_have_count(0)
    def load(contents):
        dialog.locator("input[type=file]").set_input_files({
            "name":result.suggested_filename,"mimeType":"application/octet-stream","buffer":contents})
        dialog.locator(".primary").click()
    load(blob[:-100])
    expect(dialog.locator('[role=alert]')).to_contain_text("损坏")
    load(blob)
    expect(dialog).to_have_count(0)
    expect(meaning).to_contain_text(DETAIL["meaning"])
    expect(page.locator(".root-node.completed")).to_have_count(1)
    expect(reader.locator(".role")).to_contain_text(DETAIL["role"])
    root.click()
    assert len(traffic)==3 and not disk()
    # Explicitly resume analysis on a different node. Cancel and retry.
    setup()
    page.locator(".node .hit[aria-label^=引理]").first.click()
    expect(meaning).to_have_count(0)
    assert len(traffic)==3
    api.replies.extend([DETAIL,{**DETAIL,"meaning":"重新生成的节点解读。"}])
    waiting.add(4)
    reader.locator('.analyze button').click()
    dialog.locator(".primary").click()
    page.wait_for_function("window.mockJob === 4")
    page.locator(".cancel-job").click()
    expect(page.locator(".detail-error")).to_contain_text("已停止")
    expect(meaning).to_have_count(0)
    expect(page.locator(".node.completed")).to_have_count(1)
    reader.locator('.analyze button').click()
    dialog.locator(".primary").click()
    expect(meaning).to_contain_text("重新生成")
    expect(page.locator(".node.completed")).to_have_count(2)
    root.click()
    expect(meaning).to_contain_text(DETAIL["meaning"])
    assert len(traffic)==5 and api.tasks()==["structure","detail","detail","detail"]
    assert not errors, errors


if __name__ == "__main__":
    sys.path.insert(0, str(PAPER.parents[1]))
    from test_focus import FocusTests
    api = FocusTests()
    api.setUp()
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
            tab = browser.new_page(viewport={"width": 1440, "height": 940}, service_workers="block")
            tab.set_default_timeout(10000)
            check(tab, api)
            browser.close()
        api.tearDown()
        print("Math Atom import, on-demand analysis, retry, cache and portable results passed")
    finally:
        api.doCleanups()
