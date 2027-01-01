# Math Atom v0.9.0 · 使用与开发手册

[回到首页](../README.md) · [English](../README.en.md)

## 读第一篇论文

1. 点击顶部的模型名称。新会话默认勾选「导入时启用 AI 解读」，初始选中本地服务。使用在线模型时，先选服务，再填自己的 API Key 并保存。切换服务会清空密钥。网页包月与 API 计费可能相互独立。
2. 点「导入论文」，选择 [均值稳定性示例 TeX](../examples/two-theorems.tex) 或 [同文 PDF](../examples/two-theorems.pdf)，点 **Go Atom**。如果暂时只想试用本机解析，在导入框取消勾选「AI 解读」。打开应用时显示的内置示例也可直接阅读。
3. 启用 AI 后，导入阶段生成依赖图和各节点的结论摘录。v0.9.0 保留单模型、按需解读的工作方式。没有快速模型预处理，MAKB 保持关闭。长文、无编号论文、重试或摘录补齐可能需要多次请求。
4. 图上自动选中的主定理只展示摘录和原文。点击节点正文、「结论」标签或「解读当前节点」再请求详细解读。**浅绿色背景和对勾**代表已有完整的直观理解和作用。点击编号查看「依赖关系」，点击「方法」读证明。公式跳转、单纯查看证明和返回都不会自动请求解读。
5. 需要重做某个节点时，点「重新解读」并确认。已发出的请求仍可能计费。模型可能遗漏假设或误读公式，请核对原文。

## 保存和继续阅读

- 点顶部 **保存结果 → 保存到本地**，浏览器会下载一个 `.mathatom` 文件。它含原始 PDF 或 TeX、依赖图、结论摘录、已有解读、补充数学宏和当前节点与标签。保存时若在原文阅读页，还会恢复该视图和 PDF 页码。
- 有问答时可取消勾选问答记录及截图。已经关联的其他论文默认不放入文件，勾选「包含关联文献原文与解读」后可带上关联文献及其连线。未完成的任务不会随文件继续运行。
- 下次启动后点 **导入论文 → 导入结果 → 打开结果**，也可以直接在导入框拖入结果文件。原文、图和解读在浏览器中恢复。打开和浏览不要求 API Key，不重做解析，也不调用模型。需要继续解读时，选择节点，点「解读当前节点」并确认。读完后请重新保存一份文件，原下载文件不会自动更新。
- 文件上限为 128 MB。校验可以发现损坏，不能验证来源。请只打开可信文件，使用本机地址或 HTTPS。结果文件**未加密**，不写入模型密钥设置。分享前检查原文授权、宏、问答及截图中可能含有的隐私。

![保存结果窗口](save.png)

## 模型与主题

在设置中切换服务即可预览主题，取消会恢复原来的配色。下表列出预设模型，可按账户实际开通情况改填模型 ID 或接入点 ID。思考强度、图片输入、权限和费用以服务商为准。

| 服务 | 预设模型 | 配色 |
| --- | --- | --- |
| 千问 · 阿里云百炼 | `qwen3.7-plus` | 白、紫 |
| DeepSeek | `deepseek-v4-pro` | 白、浅蓝 |
| Kimi · 月之暗面 | `kimi-k3.1-pro` | 浅灰、深灰和少量浅蓝 |
| GLM · 智谱 | `glm-5.4` | 白、深蓝 |
| GPT · OpenAI | `gpt-5.4` | 白、黑 |
| 豆包 · 火山方舟 | `doubao-seed-2-2-turbo-261215` | 米色、浅蓝 |
| 本地服务 | `qwen3:4b` | 白、紫 |

本地服务需自行运行兼容接口，默认地址为 `http://127.0.0.1:11434/v1`。API Key 只用于本页会话，刷新后需重新填写。新设置只影响后续请求。

[查看六套主题](themes.png)

## 查看原文

点击顶部「原文」。PDF 可翻页、输入页码、放大、适合整页或适合宽度。框选任意页面的一段公式或文字时，先预览，再点「发送」。包含截图的请求需要支持图片的模型，也可以选择「仅发文字」并校对文字层。TeX 页直接显示完整源码，框选会提取选中的源码文字。点击「返回依赖图」可继续读节点。

![在 PDF 原文第 3 页框选并检查提问内容](original-pdf-rectangle.png)

## 本地缓存和隐私

- **普通阅读** 浏览器在 IndexedDB 保存已核验的图结构、原文定位与引用片段、模型生成的摘录，以及已完成节点的直观理解和作用。按文件内容、服务、模型、思考强度隔离，节点还会核对定理与依赖上下文。仅改文件名不影响指纹。重复点击正在处理的同一节点不会重复提交。
- **再次打开** 用同一个浏览器、同一个地址及端口，重新选择相同文件。配置相同并启用 AI 时可直接「从缓存打开」。刷新后没有密钥，也可以在导入框点「打开本地缓存」。此时点已保存节点会读取讲解，未解读节点需要手动配置或确认。恢复时本机重新解析原文，核对文件指纹、定位与引用。若核对失败，不会自动改用收费模型重做。
- **完整性** 摘录缺失时会保留可用的本地摘录，并标明来源。缺少摘录的导入不会写成完整图缓存，失败、取消或未完整返回的解读不会存成成功记录。浏览器禁用存储或空间不足时，结果可能只在当前页面可用。
- **清理** 从顶部论文菜单进入「本地缓存」，可按论文或全部清除，已打开的页面保留内存中的内容。清除站点数据或关闭隐私浏览窗口也可能丢失缓存。缓存可能含论文片段，使用共享设备时注意清理。
- **保留范围** 自动缓存不含整份原文件、API Key 和选段问答。若无结果文件，刷新后需重新选原文件。Math Atom 服务在本机接收原文件。启用在线解读时，后端会将相关文字发送给所选服务，短论文或分段查找无编号结论时可能涉及全文。请先核实有权分享这些材料。
- **资料边界** 这是个人研究工具，模型可能误读公式、遗漏条件或错误归因。请核对原文。服务没有多用户认证或费用配额，请勿直接暴露到公网。

## 在证明中提问

在右侧选中文字或公式后右键「问 AI」，发送前可核对选段。文字问题会附带附近文字、节点信息与能定位的公式。PDF 框选会连同框内图片、可提取的文字和必要上下文一起发送，选「仅发文字」后不含图片。

1. 导入 [能量估计示例 PDF](../examples/energy-estimate.pdf)，可以先关闭「导入时启用 AI 解读」。点主定理的「方法」，原文证明会显示在右侧。
2. 在「模型设置」选择支持图片输入的模型和接口，配置需要的 API Key。点击原文工具栏「框选问 AI」，在 PDF 原页上拖过式 (4) 和下一行，松开即可预览。Esc 可退出框选。触摸屏上可直接按住拖动。
3. 输入「这个能量估计从式 (4) 到式 (3)，为什么能去掉耗散积分里的权重？如果 a 变号呢？」点击「发送」。一次请求内先请模型转写截图，再解释问题。请核对转写中的正负号、上下标和积分区间。
4. 若当前接口不接收图片，可点「仅发文字」，校正文字层后手动发送。也可直接用 [同文 TeX](../examples/energy-estimate.tex) 验证。TeX 保留选段问答和公式跳转。

## TeX 公式与自定义命令

直接导入 [向量场光滑逼近示例](../examples/vector-macros.tex)，打开主定理的「原文证明」。式 (2) 的三行卷积、正文里带上下标的向量和式 (3) 的极限共用同一组宏。点击「引用公式」中的 (1) 可以回看引理的估计。长式超出栏宽时，可横向滚动、点击左右箭头，或放大右栏。

![示例中的公式排版](tex-proof.png)

本版从主文件读取常用的文档级数学宏。依赖图、原文表述、依赖关系、证明与问答均使用对应论文的定义。同名命令可以在不同论文中表示不同的量。原始 TeX、公式编号、选区中的 TeX 源码与文件指纹保持不变。

### 遇到未识别命令

1. 查看「补充定义」，也可点击顶部论文标题后选择「TeX 公式设置」。展开已读列表核对宏名和定义。
2. 若作者把命令放在另一个文件中，可以粘贴对应几行，或载入 UTF-8 编码的 .sty 或 .tex 文件。补充文本上限为 128 KiB。点击「应用到本文」重新排版。
3. 仅当原文中 `\bmu` 和 `\bmd` 确实表示粗体向量 u、d 时，可用「填入粗体示例」生成下面的两行。示例需要确认才生效。

~~~tex
\newcommand{\bmu}{\bm{u}}
\newcommand{\bmd}{\bm{d}}
~~~

[查看补充定义窗口](tex-settings.png)

补充内容仅影响当前会话里的这篇论文，清空补充并应用可恢复原设置。若已保存到 .mathatom 文件，重新导入结果时会一同恢复。补充定义交给本机运行的 Math Atom 服务处理，节点解读与问答不会额外携带这部分文本。若使用 AI 解读，论文主文件中原本的定义仍可能随正文一起分享。

支持常见的 `\newcommand`、`\renewcommand`、`\providecommand`、`\DeclareRobustCommand`、`\def` 和 `\DeclareMathOperator`，包括简单别名、嵌套定义和必选参数。宏提取最多扫描前 262144 个字符，保留最多 256 条定义，宏名仅含英文字母，长度最多 48，每个替换体最多 512 个字符。公式由 KaTeX 在浏览器内排版。无法解析的命令尽可能保留原名并标色，语法损坏的公式保留原文。

Math Atom 不运行完整 TeX 引擎，不会自动读取外部文件或执行宏包。局部作用域、条件分支、可选参数默认值、复杂排版宏及某些宏包命令可能无法正确还原。请结合编译后的原文核对。

## 一条连线代表什么

图中的箭头由需要证明的结论指向它直接使用的前提。共享的前提只画一次。分节证明还有两类连线，从主定理进入证明路线，以及从使用公式的章节回到给出公式的章节。章节之间有公式引用不一定意味着逻辑上不可省略。

| 原文中的关系 | 图中的呈现 |
| --- | --- |
| 调用本文的定理、引理或命题 | 实线指向文内节点 |
| 定理本身的假设 | 「依赖关系」中的假设列表，无连线 |
| 明确调用外部文献的结论 | 虚线指向带引用简称的文献，关联后为绿色实线 |
| 只借用证明方法、记号或思路 | 保留引用文本，不作为外部前提 |
| 作者把外部结论写成独立命题 | 当前定理依赖该命题，外部来源接在命题上 |
| 找到证明且未发现引用前提和单列假设 | 显示「直接推导」，并提示未识别到其他结论 |

### 已知边界

- 优先导入带有 `theorem`、`lemma`、`proof`、`label`、`ref`、`eqref` 等标记的单文件 TeX。支持常用自定义定理环境和部分数学宏，不运行 TeX，不自动读取子文件、外部图片或单独的 BibTeX 文件。
- PDF 需要可用的文字层。多栏文本、根号、分式和上下标可能失真。排版不明确时保留可提取的文本，在右侧使用「查看 PDF 原文」核查。局部截图问答需要已打开的 PDF 原页，不能对整篇扫描件做 OCR 导入。
- 主定理识别、证明对应关系、假设切分、引用角色均有启发式规则。隐含前提和不规范的交叉引用容易遗漏。带编号的陈述公式和证明公式都可作为跳转目标。缺少内部链接的 PDF 可能只能跳到所在的定理或证明。重号或有歧义的公式不一定能直接跳转。
- 模型判断新增依赖时必须给出可以在对应片段中找到的引用证据。检查可以过滤一部分编造的引用和循环依赖，但不能验证数学正确性。实际测试中甚至出现过模型把不相关的式 (5) 一并列为参考的情况。
- 单次导入最多 12 MB、400 页、200 万个文本字符、300 个节点、5000 个公式块。长文会按结构索引截取上下文。模型先读标题、摘要、章节、作者的贡献说明、结论索引与依赖，不保证逐字处理每一页。能定位到的证明按原文展示，TeX 使用浏览器重新排版，原始版式请核对 PDF。
- 结构分析结合本地证据与可选的模型建议。模型不能新增不存在的定理编号。主副定理的判断仍有误差，建议对照原文核查。PDF 文字层中分式、上下标或根号可能失真，可靠性受排版影响。

## 启动与开发环境

运行 `pdftotext -v` 可检查 Poppler。Debian / Ubuntu 安装 `poppler-utils`，macOS 如已安装 Homebrew 可用 `brew install poppler`。内置示例和 TeX 解析都无需安装 LaTeX。

**手动启动**时，先确认项目根目录有 `dist/index.html`。从 GitHub 克隆或下载源码后，先使用 Node.js 22.13+ 和 npm 在项目根目录依次执行 `npm ci` 和 `npm run build`。再运行下面的命令。Windows PowerShell 可用 `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m server.run
```

更改前端代码后重新构建。更改 Python 后端后需要重启服务。

浏览器打开 <http://127.0.0.1:3000>，按 Ctrl+C 停止服务。若端口被其他应用占用，可换用 `python -m server.run --port 3001`。

## 开发与验证

前端采用 React、TypeScript、Vite、react-markdown、KaTeX 和 PDF.js，依赖图由 SVG 和 HTML 绘制。后端为 FastAPI。开发时在一个终端运行 `python -m uvicorn server.app:app --reload --port 3000`，另一个终端运行 `npm run dev`。访问 <http://127.0.0.1:5173>。

| 文件 | 负责的工作 |
| --- | --- |
| [tex_macros.py](../server/tex_macros.py) · [TexSettings.tsx](../src/TexSettings.tsx) | 读取文档级数学宏，补充外部定义并按论文隔离 |
| [Knowledge.tsx](../src/Knowledge.tsx) · [knowledge.py](../server/knowledge.py) | 保留的知识库模块，本版暂停接入 |
| [PdfCrop.tsx](../src/PdfCrop.tsx) · [crop.py](../server/crop.py) | 按原页像素框选、校验图片和大小 |
| [selection.ts](../src/selection.ts) · [Ask.tsx](../src/Ask.tsx) | 从 PDF 文字层和 KaTeX 选区提取内容，预览、校正并回看记录 |
| [ask.py](../server/ask.py) | 限定选段与上下文，单次提问、引用检查与错误处理 |
| [paper_source.py](../server/paper_source.py) · [equations.py](../server/equations.py) | 识别环境、证明段落、公式编号与换行 |
| [parser.py](../server/parser.py) | 构建依赖、区分引文角色、选择主定理和去环 |
| [chapters.py](../server/chapters.py) · [discovery.py](../server/discovery.py) | 分节证明、未编号结论的原文查找与定位 |
| [archive.ts](../src/archive.ts) · [SaveDialog.tsx](../src/SaveDialog.tsx) | 本机保存、格式校验与恢复阅读 |
| [Original.tsx](../src/Original.tsx) · [themes.css](../src/themes.css) | 全文阅读与模型配色 |
| [check_makb.py](../scripts/check_makb.py) | 校验、检索、安装新卡与导出扩库包 |
| [focus.py](../server/focus.py) | 合并结构和结论摘录、补齐缺项、按需解读和通向主结论的路径 |
| [localCache.ts](../src/localCache.ts) · [CacheDialog.tsx](../src/CacheDialog.tsx) | 文件指纹、IndexedDB、缓存复用与清理 |
| [reading.py](../server/reading.py) | 首次通读、依赖证据检查、结构复用 |
| [structure.py](../server/structure.py) | 主副定理分类、并列主定理与结构规划校验 |
| [providers.py](../server/providers.py) | 指定服务地址、推理参数和输出额度 |
| [useAnalysis.ts](../src/useAnalysis.ts) · [AnalysisBar.tsx](../src/AnalysisBar.tsx) | 读取进度、累计用时、跨文稿任务与取消 |
| [Markdown.tsx](../src/Markdown.tsx) | Markdown、公式及文内交叉引用 |
| [model.py](../server/model.py) · [app.py](../server/app.py) | 约束模型输入输出、校验原文证据并逐节点传输 |
| [layout.ts](../src/layout.ts) · [Graph.tsx](../src/Graph.tsx) | 从主定理向下分层，绘制、搜索和缩放 |
| [pdf_text.py](../server/pdf_text.py) · [PdfSource.tsx](../src/PdfSource.tsx) | PDF 文字清理、原页定位、高亮与内部跳转 |
| [Reader.tsx](../src/Reader.tsx) · [Math.tsx](../src/Math.tsx) | 原文阅读、公式排版和编号跳转 |

```bash
npm run build
python -m unittest discover -s tests
# 浏览器测试另需启动网页服务
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
python tests/browser_analysis.py
python tests/browser_reading.py
python tests/browser_selection.py
python tests/browser_crop.py
python tests/browser_knowledge.py
python tests/browser_original.py
python tests/browser_portable.py
python tests/browser_tex_macros.py
```

浏览器测试使用本地网页与离线模拟模型。默认地址为 <http://127.0.0.1:3000>，可用 MATH_ATOM_URL 调整。测试包含无编号结论、部分完成、节点去重、取消重试、跨刷新复用、结果文件校验、关联文献恢复、原文问答、模型主题、公式跳转、PDF 框选与 MAKB 关闭检查。

欢迎提交匿名且有权分享的最小样例，说明期望的节点和连线，并为修复补充回归测试。请不要提交密钥或未授权的论文。

## 许可

本项目代码及原创教学示例采用 [MIT 许可](../LICENSE)。发布包中各第三方前端依赖的许可见 [THIRD_PARTY_NOTICES.txt](../THIRD_PARTY_NOTICES.txt)。自行加载的模型遵循各自许可证。
