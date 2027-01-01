# MAKB · 证明方法与文献索引

公开版包含 85 张中文方法卡。它们由 AI 根据 7 份公开文献和通用方法整理，尚待人工校读。v0.9.0 的阅读界面未启用 MAKB。这里保留数据格式、独立检索工具和测试，供研究与复核。原始论文不随软件分发。

## 读一条方法链

从 [FLOW-01](routes.json) 的能量估计开始，先检查测试函数与边界条件。无散输运项的抵消见 FLOW-08，Young 不等式中小参数的选择见 FLOW-03。应用 Grönwall 前须证明时间系数可积。若增长率含有能量的对数，对读 FLOW-07 和 TAO-08。若初始时刻没有高阶界，对读 FLOW-05 和 HL16-08。

## 来源与编号

| 文件 | 编号 | 数量 | 重点 |
| --- | --- | ---: | --- |
| [通用推导](routes.json) | FLOW | 8 | 能量、唯一性、吸收、延拓、初始层、乘积极限、Osgood、输运 |
| [Huang 与 Li](hl16.json) | HL16 | 10 | 有效黏性通量、密度界、真空。保留完整推导、反例和自测。[J. Math. Pures Appl. 106 (2016)](https://doi.org/10.1016/j.matpur.2016.02.003) |
| [Tao](tao.json) | TAO | 8 | 对数超临界超耗散 Navier–Stokes 方程、高低频分解、积分发散准则。[arXiv:0906.3070v4](https://arxiv.org/abs/0906.3070v4) |
| [Cheskidov、Constantin、Friedlander 与 Shvydkoy](ccfs.json) | CCFS | 7 | Euler 能量守恒、临界 Besov 尾项、能量通量。[arXiv:0704.0759v1](https://arxiv.org/abs/0704.0759v1) |
| [Lin (1998)](lin98.json) | LIN98 | 10 | 局部能量、Stokes 极限、压力分解、Campanato 衰减和奇异集覆盖 |
| [Feireisl、Novotný 与 Petzeltová (2001)](fnp01.json) | FNP01 | 10 | 人工扩散、Bogovskii 测试、截断通量、重整化及密度强收敛 |
| [Huang、Li 与 Xin (2012)](hlx12.json) | HLX12 | 13 | 大振荡与真空、初始层时间权重、密度上界、BKM 估计与大时间行为 |
| [Bedrossian 与 Vicol (2022)](bv22.json) | BV | 19 | GSM 225 教材六章选讲，流映射、弱强唯一性、临界初值、Euler 能量守恒 |

## 新材料中值得对读的三组卡

- FNP01-04 先在固定人工压力下识别压力弱极限。FNP01-07 至 10 换成截断密度，控制振荡缺陷后再恢复对数熵。请对照两个阶段所需的可积指数。
- HLX12-09 和 10 同样沿粒子轨道用 Zlotnik 比较。初始层靠时间权重得到小增量，后期可以容许线性增长。HLX12-12 另标出刊页 581 的一处系数疑点供复核。
- BV-12 研究奇异时刻的集合，LIN98-10 研究时空奇异集。两者的覆盖尺度、测度和所用先验量不同。BV-19 可与 CCFS 的临界频率尾项对读。

## 如何复核与改卡

先按下方说明生成离线查阅页，核对原文定位、维数、边界、正则性、指数、极限交换与常数依赖，再检查短提示是否遗漏关键限制。

每个 JSON 文件保存一组卡。source 和 citation 标注材料与版本。cards 数组中每项含以下字段。

| 字段 | 用途 |
| --- | --- |
| id、title、tags | 唯一编号、标题、识别关键词。英文和中文均可 |
| locator、cue、conditions | 原文定位、何时想到这个方法、适用条件 |
| steps、result、boundary | 有序推导、所得结果和失效边界。数学使用美元符号包围的 TeX |
| tip | 命中时随标题和编号送入系统提示的短文。建议 100 至 200 字，保留关键假设与防误用说明 |
| next、details | 关联卡片编号和可选的完整教学笔记 |

匹配由 [knowledge.py](../server/knowledge.py) 在本地执行。问题和选段权重高于节点上下文。公式触发包括能量微分不等式等有限模式。检索仅读取文字，不提前调用视觉模型。七份收录材料还可用 titleKey 和 anchors 识别已知节点，依据标准化标题的 SHA-256 与节点标签联合匹配。标题相同的不同版本可能重编号，须核对原文。若没有命中，附加提示为空。全文结构规划和依赖证据仍由原文提供。

只把受信任的开发者笔记放进这个目录。上传的文件不能增改卡片。修改 JSON 后重启服务即可生效，内容变动会改变版本指纹。新卡应附带代表性命中与反例测试。新对话请阅读[扩库提示词](../docs/MAKB-expansion-prompt.txt)。扩库包仅含资料与离线检索工具，不含主程序或原文。解压后在包含 scripts 和 knowledge 的那一层运行以下命令。试搜支持重复写 --query，候选文件放在 knowledge 以外。安装到扩库包的卡片不会自动同步回项目。

~~~bash
python3 scripts/check_makb.py --query "为什么弱强唯一性涉及 Prodi-Serrin 指数？"
python3 scripts/check_makb.py ~/Downloads/abc23.json --query "你的新问题"
~~~

检查器会核对字段类型、重复编号、链接、短提示长度、公式定界符、原文定位格式等，不能验证数学推导或阻止全部恶意提示。只在审阅通过后安装。完整项目另可在项目根目录运行下列命令。

~~~bash
python -B -m unittest discover -s tests
~~~

制作独立查阅页需要安装前端依赖。项目根目录运行以下命令后可直接打开生成的 HTML，公式字体和内容均内嵌。

~~~bash
npm ci
python -B scripts/build_review.py MAKB-review.html
~~~

