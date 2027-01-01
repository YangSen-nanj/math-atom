"""Run against a built server. Requires playwright and Chromium. No paid model use."""
from pathlib import Path
import os
import re
import shutil
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

BASE = os.getenv("MATH_ATOM_URL", "http://127.0.0.1:3000")
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def check_formula_search(page):
    page.keyboard.press("/")
    page.locator(".search-wrap input").fill("(4)")
    page.keyboard.press("Enter")
    expect(page.locator(".highlight")).to_have_attribute("data-number", "4")
    expect(page.locator(".reader h1")).to_have_text("单步下降估计")
    page.locator('[title="返回上一次阅读位置"]').click()
    expect(page.locator(".reader h1")).to_have_text("梯度下降的线性收敛")


def check(page):
    blocked = []

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {k for k in req.headers if k.startswith("x-atom-")}
        local_parse = (url.path == "/api/parse" and req.method == "POST"
                       and req.headers.get("x-atom-workflow") == "focus"
                       and headers == {"x-atom-filename", "x-atom-workflow"})
        if url.netloc == urlsplit(BASE).netloc and ((req.method == "GET" and not headers) or local_parse):
            return route.continue_()
        blocked.append(url.path)
        return route.abort()

    page.route("**/*", offline)
    page.goto(BASE)
    expect(page.locator(".node")).to_have_count(6)
    expect(page.locator(".wire.external")).to_have_count(1)
    expect(page.locator(".reader h1")).to_have_text("梯度下降的线性收敛")
    for card in page.locator(".node").all():
        bounds = card.bounding_box()
        assert 65 < bounds["y"] and bounds["y"] + bounds["height"] < page.viewport_size["height"] - 55
    check_formula_search(page)
    page.locator(".root-node .method").click()
    expect(page.locator(".proof .equation[data-number='8']")).to_be_visible()
    expect(page.locator(".step, .ask-step, .explain")).to_have_count(0)
    expect(page.get_by_role("switch", name="MAKB")).to_have_count(0)
    expect(page.locator("body")).not_to_contain_text("Atomization")
    page.locator(".proof .equation-basis button").filter(has_text="(4)").click()
    expect(page.locator(".reader h1")).to_have_text("单步下降估计")
    expect(page.locator(".highlight")).to_have_attribute("data-number", "4")
    page.locator('[title="返回上一次阅读位置"]').click()
    expect(page.locator(".reader h1")).to_have_text("梯度下降的线性收敛")
    expect(page.locator(".proof .equation[data-number='8']")).to_be_visible()
    page.locator(".root-node .show-conditions").click()
    expect(page.locator(".assumptions li")).to_have_count(3)
    expect(page.locator(".reader .row-entry")).to_have_count(2)
    page.locator(".reader .row-entry").nth(1).click()
    expect(page.locator(".reader h1")).to_have_text("梯度支配不等式")
    page.keyboard.press("/")
    page.locator(".search-wrap input").fill("二次上界")
    page.keyboard.press("Enter")
    expect(page.locator(".reader h1")).to_have_text("光滑函数的二次上界")
    page.get_by_text("大纲", exact=True).click()
    expect(page.locator(".outline-list button")).to_have_count(6)
    page.locator(".outline-list button").first.click()
    page.locator(".upload").click()
    page.locator("input[type=file]").set_input_files(EXAMPLES / "least-squares.tex")
    page.locator(".upload-option input").uncheck()
    page.locator("dialog .primary").click()
    expect(page.locator(".reader h1")).to_have_text("样本均值的最优性")
    expect(page.locator(".citation")).to_contain_text("[MA-S]")
    page.locator(".citation").click()
    page.locator("input[type=file]").set_input_files(EXAMPLES / "shift.tex")
    page.locator(".upload-option input").uncheck()
    page.get_by_text("解析并关联", exact=True).click()
    expect(page.locator(".wire.linked")).to_have_count(1)
    page.locator(".citation").click()
    expect(page.locator(".reader h1")).to_have_text("平移恒等式")
    page.locator('[title="返回引用论文"]').click()
    expect(page.locator(".wire.linked")).to_have_count(1)
    page.locator(".settings").click()
    expect(page.locator("dialog select[name=scope], dialog .kb-check")).to_have_count(0)
    provider = page.locator("dialog select[name=provider]")
    options = provider.locator("option").evaluate_all("opts => opts.map(o => o.value)")
    assert sorted(options) == ["deepseek", "doubao", "glm", "kimi", "local", "openai", "qwen"]
    provider.select_option("deepseek")
    expect(page.locator('dialog input:not([type])')).to_have_value("deepseek-v4-pro")
    page.locator("dialog input[type=password]").fill("mock-key")
    provider.select_option("kimi")
    expect(page.locator('dialog input:not([type])')).to_have_value("kimi-k3.1-pro")
    expect(page.locator("dialog input[type=password]")).to_have_value("")
    page.locator("dialog input[type=password]").fill("test-key")
    provider.select_option("local")
    expect(page.locator("dialog input[type=password]")).to_have_value("")
    page.locator("dialog .primary").click()
    for ext in ("tex","pdf"):
        page.locator(".upload").click()
        page.locator("input[type=file]").set_input_files(EXAMPLES / ("gradient-descent."+ext))
        page.locator(".upload-option input").uncheck()
        page.locator("dialog .primary").click()
        expect(page.locator("dialog")).to_have_count(0)
        expect(page.locator(".node")).to_have_count(6)
        expect(page.locator(".wire.external")).to_have_count(1)
        expect(page.locator(".reader h1")).to_have_text("梯度下降的线性收敛")
        expect(page.locator(".reader .conclusion")).to_contain_text("本地提取")
        expect(page.locator(".reader .understand, .reader .role")).to_have_count(0)
        if ext=="pdf":
            expect(page.locator(".source")).to_have_count(1)
        else:
            page.locator(".reader .analyze button").click()
            expect(page.locator("dialog h2")).to_contain_text("解读")
            page.locator("dialog .secondary").click()
            check_formula_search(page)
    # The main result should not hide the independent last lemma.
    page.locator(".upload").click()
    page.locator("input[type=file]").set_input_files(EXAMPLES / "heat-flow.pdf")
    page.locator(".upload-option input").uncheck()
    page.locator("dialog .primary").click()
    expect(page.locator(".node")).to_have_count(5)
    expect(page.locator(".reader .conclusion .markdown")).to_contain_text("unique global strong solution")
    expect(page.locator(".statement .pdf-layer canvas")).to_have_attribute("aria-label", "PDF 原文第 1 页")
    assert page.locator(".statement .pdf-layer canvas").evaluate("""c => {
        const ctx = c.getContext("2d");
        const {data} = ctx.getImageData(0,0,c.width,c.height);
        return data.some((v,i) => i%4===0 && v<110);
    }""")
    expect(page.locator(".proof .pdf-layer canvas")).to_have_attribute("aria-label", "PDF 原文第 3 页")
    page.locator('[title="仅显示主定理及其前提"]').click()
    expect(page.locator(".node")).to_have_count(4)
    page.locator('[title="显示全文的所有结论"]').click()
    expect(page.locator(".node")).to_have_count(5)
    page.locator(".tabs button").nth(2).click()
    expect(page.locator(".pdf-layer canvas")).to_have_attribute("aria-label", "PDF 原文第 3 页")
    expect(page.locator(".pdf-text-layer[data-page='3'] span").first).to_be_attached()
    expect(page.locator(".pdf-step, .pdf-steps")).to_have_count(0)
    page.locator('[title="查看整页"]').click()
    expect(page.locator('[title="定位段落"]')).to_be_visible()
    page.locator('[title="放大原文"]').click()
    expect(page.locator(".pdf-layer")).to_have_attribute("style", re.compile(".*140%.*"))
    expect(page.locator(".pdf-text-layer[data-page='3'] span").first).to_be_attached()
    page.set_viewport_size({"width":390,"height":844})
    page.reload()
    page.locator(".root-node .method").click()
    expect(page.locator(".proof")).to_be_visible()
    page.locator('[title="关闭详情"]').click()
    expect(page.locator(".reader")).to_have_count(0)
    expect(page.locator(".node")).to_have_count(6)
    assert not blocked, blocked


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser=engine.chromium.launch(executable_path=shutil.which("chromium"))
        tab=browser.new_page(viewport={"width":1280,"height":720}, service_workers="block")
        tab.set_default_timeout(6500)
        errors=[]
        tab.on("pageerror",lambda exc:errors.append(str(exc)))
        check(tab)
        assert not errors,errors
        print("Math Atom browser smoke passed")
        browser.close()
