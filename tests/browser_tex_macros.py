"""Offline browser regression for two papers that reuse the same vector macros.

Run MATH_ATOM_URL=http://127.0.0.1:3000 python tests/browser_tex_macros.py
against a built server. No model request or external network is allowed.
"""
import os
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


BASE = os.environ.get("MATH_ATOM_URL", "http://127.0.0.1:3000").rstrip("/")
SOURCE = r"""\documentclass{article}
\usepackage{amsmath,amsthm,bm}
\newtheorem{lemma}{Lemma}
\newtheorem{theorem}{Theorem}
\newcommand{\bmu}{\bm{u}}
\def\bmd{\boldsymbol{d}}
\newcommand{\Lnorm}[1]{\left\Vert #1\right\Vert_{L^2}}
\title{Initial data}
\begin{document}
\begin{lemma}[Translations]
For smooth $f$ on the torus and a standard mollifier $j_\delta$,
the approximation error vanishes in $L^2$.
\end{lemma}
\begin{proof}
The support of $j_\delta$ shrinks to zero. By uniform continuity,
\begin{equation}\label{eq:conv}
\Lnorm{j_\delta*f-f}\le\sup_{|y|\le\delta}\Lnorm{f(\cdot-y)-f}\to0.
\end{equation}
\end{proof}
\begin{theorem}[Initial data]
For smooth data with $\rho_0\ge 0$, the pair
$(\bmu_0^\delta,\bmd_0^\delta)$ converges in $L^2$.
\end{theorem}
\begin{proof}
For $\delta>0$, set
\[
\begin{aligned}
\rho_0^\delta &=j_\delta*\rho_0+\delta\ge\delta>0,\\
\bmu_0^\delta &=j_\delta*\bmu_0,\\
\bmd_0^\delta &=j_\delta*\bmd_0.
\end{aligned}
\]
Hence $(\rho_0^\delta,\bmu_0^\delta,\bmd_0^\delta)\in H^\infty$.
Applying \eqref{eq:conv} to each component gives
\begin{equation}
\lim_{\delta\rightarrow 0}
(\Vert\rho_0^\delta-\rho_0\Vert_{L^2}
+\Lnorm{\bmu_0^\delta-\bmu_0}+\Lnorm{\bmd_0^\delta-\bmd_0})=0.
\end{equation}
\end{proof}
\end{document}
"""
SECOND = (SOURCE.replace("Initial data", "Other notation")
          .replace(r"\bm{u}", r"\bm{v}").replace(r"\boldsymbol{d}", r"\boldsymbol{w}"))


def source_file(text):
    return {"name": "data.tex", "mimeType": "text/plain", "buffer": text.encode()}


def upload(page, text):
    page.locator(".upload").click()
    page.locator("dialog input[type=file]").set_input_files(source_file(text))
    page.locator(".upload-option input").uncheck()
    page.locator("dialog .primary").click()
    expect(page.locator("dialog")).to_have_count(0)


def vectors(container, expected):
    # Inspect the typeset symbols. Hidden MathML annotations can legitimately
    # contain raw TeX for the reader's copy and selection tools.
    expect(container.locator(".katex-html .boldsymbol")).to_have_text(list(expected))


def clean(container):
    expect(container.locator(".unparsed, .katex-error, [mathcolor='#cc0000']")).to_have_count(0)
    for fragment in container.locator(".katex-html").all_text_contents():
        assert "\\" not in fragment, fragment


def check_paper(page, title, pair):
    expect(page.locator(".reader h1")).to_have_text(title)
    expect(page.locator(".node")).to_have_count(2)
    for selector in (".root-node .summary", ".statement", ".conclusion"):
        vectors(page.locator(selector), pair)
    clean(page.locator(".graph"))
    clean(page.locator(".reader"))

    page.locator(".tabs button").nth(2).click()
    proof = page.locator(".proof")
    expect(proof.locator(".math-row .katex")).to_have_count(4)
    vectors(proof.locator(".markdown"), pair)
    vectors(proof.locator(".math-row"), pair[0] * 2 + pair[1] * 2 + pair[0] * 2 + pair[1] * 2)
    limit = proof.locator('.equation[data-number="2"]')
    expect(limit.locator(".katex-html")).to_contain_text("lim")
    expect(limit.locator(".katex-html")).to_contain_text("→")
    clean(proof)

    proof.locator(".equation-basis button").filter(has_text="(1)").click()
    expect(page.locator(".reader h1")).to_have_text("Translations")
    expect(page.locator(".highlight")).to_have_attribute("data-number", "1")
    expect(page.locator(".highlight .katex-html")).to_contain_text("sup")
    clean(page.locator(".proof"))
    page.locator('[title="返回上一次阅读位置"]').click()
    expect(page.locator(".reader h1")).to_have_text(title)
    vectors(page.locator(".proof .markdown"), pair)


def check_supplement(page):
    # A file with the same body but no definitions in the main .tex.
    external = SOURCE.replace(r"\newcommand{\bmu}{\bm{u}}", r"\input{symbols.tex}").replace(
        r"\def\bmd{\boldsymbol{d}}", "")
    upload(page, external)
    notice = page.locator(".tex-notice")
    expect(notice).to_contain_text(r"\bmu")
    expect(notice).to_contain_text(r"\bmd")
    expect(page.locator(".proof .math-row .katex")).to_have_count(4)
    expect(page.locator(".proof .unparsed, .proof [mathcolor='#cc0000']")).to_have_count(0)
    notice.click()
    page.locator(".tex-bold").click()
    expect(page.locator(".tex-input")).to_have_value(
        "\\newcommand{\\bmu}{\\bm{u}}\n\\newcommand{\\bmd}{\\bm{d}}")
    page.locator(".tex-apply").click()
    expect(notice).to_have_count(0)
    vectors(page.locator(".statement"), "ud")
    clean(page.locator(".reader"))
    page.locator(".paper-select").click()
    page.locator(".tex-menu").click()
    page.locator(".tex-input").fill("")
    page.locator(".tex-settings input[type=file]").set_input_files({
        "name": "symbols.sty", "mimeType": "text/plain",
        "buffer": br"\def\bmu{\bm{v}}\def\bmd{\bm{w}}" })
    expect(page.locator(".tex-input")).to_have_value(r"\def\bmu{\bm{v}}\def\bmd{\bm{w}}")
    page.locator(".tex-apply").click()
    vectors(page.locator(".statement"), "vw")
    page.locator(".paper-select").click()
    page.locator(".tex-menu").click()
    page.locator(".tex-input").fill("")
    page.locator(".tex-apply").click()
    expect(notice).to_be_visible()


def check(page):
    origin = urlsplit(BASE)
    assert origin.hostname in {"localhost", "127.0.0.1", "::1"}
    errors = []

    def offline(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {k for k in req.headers if k.startswith("x-atom-")}
        if ((url.scheme, url.netloc) == (origin.scheme, origin.netloc)
                and req.method == "POST" and url.path == "/api/tex-macros"
                and headers - {"x-atom-workflow"} == {"x-atom-tex-macros"}
                and req.headers.get("x-atom-workflow", "focus") == "focus"):
            return route.continue_()
        if (url.scheme, url.netloc) == (origin.scheme, origin.netloc):
            local_parse = (req.method == "POST" and url.path == "/api/parse"
                           and headers == {"x-atom-filename", "x-atom-workflow"}
                           and req.headers.get("x-atom-workflow") == "focus")
            if (req.method == "GET" and not headers) or local_parse:
                return route.continue_()
        errors.append((req.method, url.path))
        return route.abort()

    page.context.route("**/*", offline)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    upload(page, SOURCE)
    check_paper(page, "Initial data", "ud")
    upload(page, SECOND)
    check_paper(page, "Other notation", "vw")
    for title, pair in (("Initial data", "ud"), ("Other notation", "vw")):
        page.locator(".paper-select").click()
        page.locator(".papers button").filter(has_text=title).click()
        expect(page.locator(".reader h1")).to_have_text(title)
        vectors(page.locator(".statement"), pair)
    page.locator(".paper-select").click()
    page.locator(".papers button").filter(has_text="Initial data").click()
    check_paper(page, "Initial data", "ud")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".proof")).to_be_visible()
    expect(page.locator(".proof .math-row .katex")).to_have_count(4)
    clean(page.locator(".proof"))
    assert page.locator(".reader").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    pan = page.locator('.equation[data-number="2"] .formula-pan')
    pan.locator('button').last.click()
    expect(pan.locator('button').first).to_be_enabled()
    page.set_viewport_size({"width": 1360, "height": 860})
    check_supplement(page)
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        tab = browser.new_page(viewport={"width": 1360, "height": 860}, service_workers="block")
        tab.set_default_timeout(9000)
        check(tab)
        browser.close()
    print("Math Atom TeX macro browser regression passed")
