# Math Atom

**Read a paper backwards from its main theorem.**

## 📥 Download & Get Started

No development environment or installation required. Simply download, unzip, and start exploring.

- 🌐 [Download the Web Version (Windows / macOS / Linux)](https://github.com/YangSen-nanj/math-atom/releases/download/campus-v0.9.2/Math-Atom-Campus-v0.9.2.html.zip)
- 🪟 [Download the Windows Desktop App](https://github.com/YangSen-nanj/math-atom/releases/download/campus-v0.9.2/Math-Atom-Campus-v0.9.2-Windows-x64.zip)



[简体中文](README.md) · English · [Examples](examples/) · [User and developer guide in Chinese](docs/guide.zh-CN.md)

When a proof says “by Lemmas 2.3 and 2.4,” how do the two estimates fit together? Math Atom turns a PDF or LaTeX paper into an interactive graph of the results its proofs rely on. Follow a dependency, jump to a cited equation, or ask an AI model about the few lines where you got stuck.

![A theorem about the stability of the sample mean points to a triangle inequality lemma. The original proof appears beside the graph.](docs/reader.png)

*This [example](examples/two-theorems.tex) uses a simulated model response. The least-squares theorem appears separately because the stability proof does not use it.*

## Run locally

The interface is in Chinese. **No API key is required** to explore the built-in example, parse a structured paper locally, or reopen a saved reading.

You need Python 3.11 or later. The first installation downloads dependencies.

| What you downloaded | What to do |
| --- | --- |
| `Math-Atom-v0.9.0-Ready.zip` attached to a GitHub release | Extract the archive. The web interface is already built. Skip the frontend build below. |
| A Git clone, **Code → Download ZIP**, or GitHub's automatic **Source code** archive | Install Node.js 22.13+ and npm. Build the frontend before starting the server. |

**Build the frontend from source** in the directory containing `package.json`.

```bash
npm ci
npm run build
```

**On macOS**, run `bash start-mac.sh`. The launcher reuses a compatible virtual environment or creates `.venv` and installs the Python dependencies. Run the same command next time.

**On Linux or macOS**, you can also start the backend manually.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m server.run
```

<details>
<summary>Windows PowerShell</summary>

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m server.run
```

</details>

Open <http://127.0.0.1:3000>. Stop the server with `Ctrl+C`. If the port is busy, use `MATH_ATOM_PORT=3001 bash start-mac.sh` or append `--port 3001` to `python -m server.run`.

**PDF import** needs Poppler's `pdftotext` on your PATH. Check with `pdftotext -v`. Install it with `brew install poppler` on macOS with Homebrew or `sudo apt install poppler-utils` on Debian and Ubuntu. Neither Poppler nor a TeX distribution is required for the built-in example or TeX import.

## Follow a proof in one minute

1. In the built-in [gradient descent paper](examples/gradient-descent.tex), click **方法** (proof) on Theorem 3.1.
2. Click **(4)** in the list of cited equations. Lemma 2.3 bounds the decrease in one step in terms of the squared gradient norm.
3. Go back and open Lemma 2.4. It bounds that squared norm from below using the current objective gap. Together, the estimates show why the gap shrinks by a factor of at most $1-\mu/L$ per step.
4. To try a second paper, click **导入论文** (import), select [two-theorems.tex](examples/two-theorems.tex), uncheck **AI 解读** (AI analysis), then click **Go Atom**. Look for three results, with one theorem pointing to a lemma and another standing alone.

An arrow **A → B** means A uses B. A dashed edge points to a result from another paper. Link a copy of that paper to open its graph. Assumptions are listed under **依赖关系** (dependencies). For proofs organized by section, the graph may also show a proof outline or citations between sections.

## Ask about a step

With AI enabled, the initial import builds the graph and short summaries. Click a result for an explanation of its meaning and role. A pale green card with a check mark means the explanation is available. It does not certify the proof.

Try the [energy estimate example](examples/energy-estimate.pdf). Open **原文** (original), select equation (4) and the sentence that follows it, and ask about the integrating factor.

> Why can we drop the weight in the dissipation integral? What changes if $a(t)$ can change sign?

![A reader reviews a selection on page three of a PDF before sending a question.](docs/original-pdf-rectangle.png)

*The screenshot shows the [heat flow example](examples/heat-flow.pdf). Image questions need a vision-capable model. Choose **仅发文字** to send only text and correct the extraction before sending.*

## Models and privacy

- **Settings.** AI analysis is checked by default. The initial local option expects a separately running compatible service at `http://127.0.0.1:11434/v1`. Click the model name to choose DeepSeek, Kimi, GPT, GLM, Qwen, or Doubao and enter your own API key. Switching providers clears the key.
- **Costs.** An import can make several billable requests. Detailed explanations are requested on demand. A ChatGPT subscription does not include OpenAI API credits.
- **Data flow.** The local FastAPI server receives the original file. For hosted models, it forwards your key and relevant content to the selected provider. Short papers or a sequence of excerpt searches may expose the entire text. A question may include a screenshot. Check that you have permission to share the material.
- **Saving.** The browser caches completed readings. Use **保存结果** (save results) to download a `.mathatom` file, then **导入论文 → 导入结果** to resume without a model call. The unencrypted file includes the original paper and can include questions, screenshots, and linked papers. The app does not save API key settings in its reading cache or exports.

> [!IMPORTANT]
> Run the app on your own machine. The backend has no multi-user authentication or spending limits. Keep it off the public internet. GitHub Pages cannot run the Python backend.

## Limits

Use a single TeX file or a PDF with selectable text. Scans need OCR first. The parser does not compile TeX or follow external includes. Each import is limited to 12 MiB, 400 PDF pages, 2 million characters, 300 result nodes, and 5,000 equation blocks. Long papers may be analyzed using selected excerpts.

Implicit assumptions, ambiguous citations, and complex formulas can be misread. Verify the graph and explanations against the original paper.

## Important Notice
- Currently, this version is suitable for analyzing mathematics papers in areas such as PDE, algebraic number theory, and graph theory/combinatorics, where the connections between theorems and lemmas are clearly defined. It is not suitable for papers that emphasize experimental data, charts, or other information that provides key proof details or serves as part of the proof process.
- For papers that are lengthy due to complex logical processes (over 50 pages), it is recommended to use models with stronger mathematical reasoning capabilities and longer context windows, such as gpt-5.6 sol, etc.
- Interpreting mathematics papers is a relatively difficult task for current (2026-12) AI models, so the speed and accuracy of the results depend heavily on the model's capabilities. In the case of PDE theory, using the deepseekv4pro model on a paper of about 30 pages with relatively complex logical derivations, the first generation of the dependency graph and conclusion excerpts typically takes 4-6 minutes.

## Development

The frontend uses React, TypeScript, Vite, KaTeX, and PDF.js. The backend uses Python and FastAPI. The experimental [MAKB library](knowledge/) is separate from the v0.9.0 reading workflow.

Run `python -m unittest discover -s tests` in the configured Python environment with Poppler available. For live development, run `python -m uvicorn server.app:app --reload --port 3000` and `npm run dev` in separate terminals, then visit <http://127.0.0.1:5173>.

Issues and pull requests are welcome. For a missing or incorrect edge, include a minimal example you may share and the expected direction of the edge. Please keep API keys, private manuscripts, and sensitive reading archives out of reports.

## License

Code and original teaching examples are available under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.txt) for frontend dependencies.
