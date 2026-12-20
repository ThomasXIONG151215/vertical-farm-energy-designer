# 空调与除湿机验证锚点（hvac-deh-validation）

本目录保存 VFED 空调、除湿机和湿空气模型的验证锚点。锚点是带出处的参考数值。
W1、W4、W5 和 W6b 用这些数值写测试断言。任务说明见
`.scratchpad/2026-12-18_validation-phase1-handoff.md`。

本目录的锚点属于 S2 级。S2 表示与外部标准或外部工具一致。

## 目录结构

```
docs/references/hvac-deh-validation/
├── README.md                       # 本文件。说明用途、来源、抓取日期和使用方式。
└── anchors/
    ├── psychrometrics_ashrae.yaml  # W0① 湿空气参考值。
    ├── standards_deh_hvac.yaml     # W0② 空调与除湿机标准原文。
    └── energyplus_objects.yaml     # W0③ EnergyPlus 对象参考值。
```

## anchors/standards_deh_hvac.yaml

**用途。** 这个文件保存中国和美国关于房间空调器、除湿机的工况、限值、公式和试验方法。
每条带印刷页码、PDF 页序号和条款号。
W4 用它写空调额定点和季节能效的断言。W5 用它写除湿机额定工况的断言。

**来源和抓取日期。**

| 来源 | 本地文件或网址 | 日期 | 完整性 |
|---|---|---|---|
| GB 21455-2019 房间空气调节器能效限定值及能效等级 | `docs/references/hvac-deh-validation/raw/standards/GB+21455-2019.pdf`。34 页。中文原件（本地忽略）。 | 2026-12-18 读入并复核 | 完整 |
| GB/T 19411-2024 除湿机 | `docs/references/hvac-deh-validation/raw/standards/GBT+19411-2024(EN).pdf`。59 页。英译本（本地忽略）。 | 2026-12-18 读入并复核 | 完整 |
| GB/T 7725-2022 房间空气调节器 | `docs/references/hvac-deh-validation/raw/standards/GBT7725-2022EN-P13P-H10296H-489287.pdf`。13 页。英译本预览（本地忽略）。 | 2026-12-18 读入并复核 | 只有预览。完整标准 161 页 |
| 10 CFR 430 Appendix X1。美国能源部的除湿机试验方法。 | eCFR 网页。网址在 YAML 的 `documents.ecfr_appendix_x1.url`。 | 2026-12-18 抓取 | 当前版本 |
| ENERGY STAR 除湿机规范 v6.0 | 规范 PDF 和网页。网址在 YAML 的 `documents.energystar_v6_0`。 | 2026-12-18 抓取 | 完整 |

三个 PDF 留在 `benchmarks/`，没有移动。它们目前没有入 git。是否入库由用户决定。

**内容分组。** YAML 的顶层键如下。

| 键 | 内容 |
|---|---|
| `gb21455_2019` | 能效等级表（表 1、表 2、表 3）。能效限定值。试验工况（表 A.1）。试验允差（表 A.2）。部分负荷点（表 A.3、表 A.4）。负荷线。PLF 公式。季节能效公式。温度发生时间（表 B.1、表 B.2）。非稳态制热试验（附录 C）。 |
| `gbt7725_2022` | 预览页里能读到的定义、允差和试验要求。读不到的三项单列在 `not_obtained`。 |
| `gbt19411_2024` | 名义工况和高温工况（表 2）。单位输入功率除湿量限值（表 3）。试验方法（附录 A）。静压修正（附录 C）。 |
| `us_appendix_x1` | 试验条件。修正公式。IEF 公式。另记 26%/54%/20% 权重的真实出处。 |
| `energystar_v6_0` | IEF 门槛表。 |
| `computed_crosscheck` | PsychroLib 算出的换算值。它们不是原文数值。 |
| `open_issues` | 缺口和注意事项。 |
| `review_changes` | 2026-12-18 复核的修正清单。 |

**另外两个锚点文件。**

- `psychrometrics_ashrae.yaml`（W0①）保存 PsychroLib 2.5.0 算出的湿空气参考值，用来校验 `vfed/physics/psychrometrics.py`。
- `energyplus_objects.yaml`（W0③）保存 EnergyPlus 文档里盘管、除湿机和湿度控制对象的参考值，供 W4、W5、W6b 写断言。

## 使用方式

1. 测试和脚本用 `yaml.safe_load` 读锚点文件。不要把数值复制进测试代码。不要用锚点改模型默认值。
2. 先看定位字段。`page` 是页脚的印刷页码。`pdf_page` 是 PDF 文件的物理页序号。`clause` 是条款号、表号或公式号。网页来源用条号和表名定位。
3. 再看状态词。状态词的含义见下表。
4. 数值是 `null` 的条目表示未获取。不要用记忆值填补。
5. 修改锚点时保留每条的定位。把改动追加到 `review_changes` 或等价的记录里。
6. PDF 解析库只装在临时虚拟环境 `%TEMP%/opencode/psychro_venv`。项目依赖不变。提取和校验脚本在 `.scratchpad/pdf_extract/w0b_standards/`。这个目录被 git 忽略。

| 状态 | 含义 |
|---|---|
| `verified` | 在原文里读到了这条数值或表述。 |
| `computed` | 由参考工具算出。只用于交叉核对。 |
| `not_obtained` | 原文的对应页不在本地。数值是 `null`。 |
| `unverified` | 数值只来自交接文件。没有找到原文。 |

## 已知缺口

- GB/T 7725-2022 只有 13 页预览。完整标准 161 页。缺 149 页。名义试验工况表（印刷页 33 到 35）、APF 权重（印刷页 66 到 96）和部分负荷试验点（附录 D，印刷页 97 到 120）都没有拿到。
- GB 21455-2019 引用 GB/T 7725-2004。本地没有 GB/T 7725-2004。
- GB/T 19411-2024 引用 GB/T 17758。本地没有 GB/T 17758。
- GB/T 19411-2024 和 GB/T 7725-2022 的本地文件是英译本。正式引用前建议对照中文原件。
- 交接文件把 26%/54%/20% 温度权重归到 Appendix X1。这个归属不成立。权重来自 2022 年的建议规则 87 FR 35286。

## 复核记录

2026-12-18 第二个执行者逐项复核了三个 PDF 的条目。GB 21455-2019 的 34 页全部读图。
GB/T 19411-2024 读了 45 页，另有 5 页空白。只剩附录 B 的噪声测点（PDF 第 46 到 54 页）没有读。
GB/T 7725-2022 的 13 页重新抽取文字层核对。
美国侧条目只同本地保存的快照比对，没有重新抓取。
修正和补充的清单在 YAML 的 `review_changes`。
