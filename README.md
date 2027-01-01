# Math Atom

## 📥 下载与使用

无需安装开发环境，下载后解压即可使用。

- 🌐 [下载网页版（Windows / macOS / Linux）](https://github.com/YangSen-nanj/math-atom/releases/download/campus-v0.9.2/Math-Atom-Campus-v0.9.2.html.zip)
- 🪟 [下载 Windows 桌面版](https://github.com/YangSen-nanj/math-atom/releases/download/campus-v0.9.2/Math-Atom-Campus-v0.9.2-Windows-x64.zip)

**从主定理出发，沿着证明读论文。**

简体中文 · [English](README.en.md) · [使用与开发手册](docs/guide.zh-CN.md) · [示例论文](examples/)

读到「由引理 2.3 和 2.4 可得」时，你会不会想知道这两个引理究竟是怎样合在一起的？

Math Atom 在本机运行，把 PDF 或 LaTeX 论文中的定理、引理和命题连成一张交互式依赖图。沿箭头回到证明用到的结果，点击公式编号核对原文。遇到看不懂的一步，可以选中那几行单独问 AI。

![均值稳定性示例。左侧是主定理及其依赖的引理，右侧是结论、直观理解和原文证明](docs/reader.png)

*图中使用[均值稳定性示例](examples/two-theorems.tex)和模拟解读。主定理用到了三角不等式，同文中关于最小二乘的副定理独立列出。*

## 第一次使用

应用界面为中文。**不需要 API Key 就能读内置示例、解析有明确结构的论文和打开已有结果。** 首次安装依赖需要联网。

### 在 Mac 上启动

解压后打开终端，输入 `cd `，将含有 `start-mac.sh` 的文件夹拖入终端，按回车。需要 Python 3.11 或更新版本。

| 你拿到的文件 | 启动方式 |
| --- | --- |
| GitHub 的 **Releases** 中附带的 `Math-Atom-v0.9.0-Ready.zip` | 已包含网页，直接运行 `bash start-mac.sh` |
| `git clone`、**Code → Download ZIP** 或自动生成的 **Source code** | 需要 Node.js 22.13+ 和 npm。首次按下方顺序构建并启动 |

```bash
npm ci
npm run build
bash start-mac.sh
```

打开 <http://127.0.0.1:3000>。脚本会复用兼容的 Python 环境，或创建 `.venv` 并安装依赖。按 `Ctrl+C` 停止。下次在同一目录运行 `bash start-mac.sh` 即可。

**导入 PDF** 还需要 Poppler 提供的 `pdftotext`。可用 `pdftotext -v` 检查。已安装 Homebrew 的 Mac 可运行 `brew install poppler`。内置示例与 TeX 导入无需 Poppler 或 LaTeX 环境。

<details>
<summary>Linux、Windows 与手动启动</summary>

从源码运行时，先在项目根目录用 Node.js 22.13+ 依次执行 `npm ci` 和 `npm run build`。带有 `dist/index.html` 的预构建包可跳过这一步。后端需要 Python 3.11+。

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m server.run
```

Debian / Ubuntu 的 PDF 解析依赖可用 `sudo apt install poppler-utils` 安装。

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m server.run
```

如需读取 PDF，请确认终端能找到 `pdftotext.exe`。启动后访问 <http://127.0.0.1:3000>。端口被占用时，在启动命令末尾加 `--port 3001`，并把浏览器地址中的端口改为 3001。

</details>

## 用一分钟读一条证明

1. 打开应用里的[梯度下降示例](examples/gradient-descent.tex)。找到主定理 3.1，点击卡片上的 **方法**。
2. 在右栏的「原文证明」里点引用公式 **(4)**。页面会跳到引理 2.3，显示每一步迭代能让函数值下降多少。
3. 返回主定理，再点引理 2.4。它用当前的函数值误差给出了梯度范数平方的下界。把两个估计合起来，就能看出误差为什么每步至多剩下原来的 $1-\mu/L$ 倍。
4. 想换一篇试试，点 **导入论文**，选择 [two-theorems.tex](examples/two-theorems.tex)，取消勾选 **AI 解读**，再点 **Go Atom**。你会看到上图中的三个结论。

### 怎样读图

| 图上的标记 | 含义 |
| --- | --- |
| A → B | A 的证明用到了 B。多个结论可共用同一条引理 |
| 虚线指向文献 | 识别到对外部结论的调用。关联文献后变成绿色实线，可进入另一篇论文的依赖图 |
| 「依赖关系」中的假设 | 当前定理自身的条件，不另画节点 |
| 浅绿色节点和对勾 | 已有该节点的直观理解和作用说明。它不代表证明已被验证 |

分节证明还可能显示证明路线和跨节公式引用。章节间的引用不一定是不可省略的逻辑前提。

## 只在需要的地方深入

启用 AI 时，v0.9.0 先生成依赖图和各节点的结论摘录。点击尚未解读的结论，才进一步解释它讲了什么、在主定理中起什么作用。只看证明或跳转公式不会触发节点解读。

例如，打开[带扩散的输运方程](examples/energy-estimate.pdf)，框选式 (4) 和紧接着的一句话，向模型提问。

> 为什么能去掉耗散积分里的权重？如果 $a(t)$ 可以变号，这一步还成立吗？

![在热流方程示例的 PDF 原页框选文字，检查将要发送给模型的选区](docs/original-pdf-rectangle.png)

*图为[热流方程示例](examples/heat-flow.pdf)的框选预览。图片提问需要支持视觉输入的模型，也可以选择「仅发文字」并先校对选段。*

## 模型与数据

- **配置**　默认勾选 AI 解读，初始选择本地服务。使用本地模型需要自行启动兼容服务，默认地址为 `http://127.0.0.1:11434/v1`。点击顶部模型名也可改用 DeepSeek、Kimi、GPT、GLM、千问或豆包。先选服务，再填写相应的 API Key。切换服务会清空密钥。
- **费用**　云端 API 可能按量收费。一次导入可能产生多次请求。ChatGPT 订阅不包含 OpenAI API 额度。
- **传输**　原始文件由本机的 FastAPI 服务接收。使用在线模型时，后端会把密钥和相关内容发给所选服务商。短文或分段查找时，发出的文字可能覆盖全文。框选问答可能包含截图。请先确认你有权发送这些材料。
- **继续阅读**　浏览器缓存可复用已有解读。点 **保存结果** 可下载 `.mathatom`，下次从 **导入论文 → 导入结果** 恢复阅读位置。结果文件包含原文，可含问答、截图和关联论文。文件未加密，应用不会把 API Key 设置写入缓存或结果文件。

> [!IMPORTANT]
> 本项目面向本机个人使用。后端没有多用户身份验证或费用配额，请勿直接暴露到公网。GitHub Pages 无法运行本项目所需的 Python 后端。

## 重要提醒
- 目前该版本适合分析与PDE，代数数论类，图论组合类等定理引理衔接明确的数学类论文。对于强调实验数据，图表等提供关键证明信息或作为证明环节的论文并不适用。
- 对于因为逻辑过程复杂而导致篇幅较长的论文（超过50页），建议议使用具有较强数学推理能力和较长上下文窗口的模型，如gpt-5.6 sol等。
- 数学论文的解读是对当前（2026-12）AI模型来说比较困难的任务，因此产生结果的速度和准确性很依赖模型的能力。就PDE理论而言，使用deepseekv4pro模型，对30页左右的具有相对复杂逻辑推导的论文，首次生成依赖图及结论摘录通常需要 4-6分钟。
  
## 适用范围

- 单文件 TeX 和带文字层的 PDF 效果更好。扫描件需先做 OCR。TeX 不会自动展开外部文件或执行宏包，可[补充数学宏](docs/guide.zh-CN.md)。
- 单篇上限为 12 MiB、400 页 PDF、200 万字符、300 个结论节点、5,000 个公式块。长文可能只对部分上下文做模型分析。
- 图与解读是阅读辅助。模型或解析器可能漏掉隐含假设、误判引用或读错公式。请始终以原文为准。


## 开发与贡献

前端采用 React、TypeScript、Vite、KaTeX 和 PDF.js，后端采用 Python 和 FastAPI。参阅[开发手册](docs/guide.zh-CN.md)了解双终端开发、模块位置与浏览器测试。实验性 [MAKB 方法库](knowledge/) 保留了独立工具，v0.9.0 的阅读界面未启用它。

在已安装依赖的 Python 环境中运行测试。PDF 测试需要 `pdftotext`。

```bash
python -m unittest discover -s tests
```

欢迎提交 Issue 或 Pull Request。报告漏连或误连时，请给出最小可分享样例、实际连线和预期连线，例如「定理 1 应指向引理 1，定理 2 应独立」。请勿上传密钥、未公开稿件或未获授权的结果文件。

## 许可

项目代码和原创教学示例采用 [MIT 许可](LICENSE)。第三方前端依赖见 [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)。
