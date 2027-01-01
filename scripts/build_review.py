"""Build a standalone offline MAKB reader, including the exact tips shipped with this app."""
from pathlib import Path
from html import escape
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server.knowledge import catalogue

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:">
<title>MAKB · 证明原子库 | Math Atom</title>
<style>{css}</style>
<style>
body{{background:#f5f5fb; color:#26283c; margin:0; padding:clamp(12px,3vw,44px); font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif}}
main{{margin:auto;max-width:1120px}} .review{{background:#fff;border:1px solid #e3e4ef; box-shadow:0 5px 26px #26265008;border-radius:16px;padding:clamp(12px,2vw,24px)}}
.intro{{display:flex;align-items:center;gap:14px;margin-bottom:20px}} .intro svg{{width:44px;height:44px}}
.intro h1{{font-size:clamp(23px,3vw,30px);letter-spacing:-1px;font-weight:700;margin:0}}
.intro p{{color:#6c7186;font-size:13px;line-height:1.65;margin-top:4px}}
.kb-content{{height:clamp(380px,calc(100dvh - 280px),960px)}} .kb-detail small{{line-height:1.9}}
.legal{{font-size:11px;color:#656b86;margin:15px 0;cursor:pointer}}.legal pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
@media(max-width:740px){{.intro svg{{display:none}}.kb-content{{height:calc(100dvh - 245px)}}}}
</style></head>
<body><main>
<div class="intro">{icon}<div><h1>MAKB · 证明原子库</h1>
<p>Math Atom v0.9.0　/　离线查阅　·　选取卡片查看推导和使用边界。紫色区域是匹配后交给模型的方法提示。</p></div></div>
<div class="review" id="reader"></div>
<details class="legal"><summary>开源许可与第三方声明</summary><pre>{notices}</pre></details></main>
<script type="application/json" id="cards">{data}</script><script>{js}</script></body></html>"""

ENTRY = """
import {createRoot} from 'react-dom/client'
import './src/styles.css'
import {Explorer} from './src/Knowledge'
const data=JSON.parse(document.getElementById('cards').textContent)
createRoot(document.getElementById('reader')).render(<Explorer data={data}/>)
"""


def build(dest):
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "review.js"
        subprocess.run([str(ROOT / "node_modules/.bin/esbuild"), "--bundle", "--minify",
                        "--loader=tsx", "--jsx=automatic", "--loader:.woff2=dataurl",
                        "--loader:.woff=dataurl", "--loader:.ttf=dataurl",
                        "--legal-comments=inline", "--outfile=" + str(out)], input=ENTRY.encode(),
                       cwd=ROOT, check=True)
        css = out.with_suffix(".css").read_text()
        js = out.read_text().replace("</script", r"<\/script")
    data = json.dumps(catalogue(), ensure_ascii=False).replace("<", r"\u003c")
    notices = "\n\n".join((ROOT / f).read_text(encoding="utf-8") for f in ("LICENSE","THIRD_PARTY_NOTICES.txt"))
    dest.write_text(PAGE.format(css=css, js=js, notices=escape(notices), data=data,
                                icon=(ROOT / "public/atom.svg").read_text()), encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "MAKB-review.html")

