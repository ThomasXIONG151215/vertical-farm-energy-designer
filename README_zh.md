# Vertical Farm Energy Designer (VFED)

[中文版](./README_zh.md) | [English](./README.md)

> 面向**人工光植物工厂 (PFALs)** 的开源设计模拟器 — 将基于第一性原理的建筑能耗模型与光伏-电池-电网（PVBES）系统耦合，实现最低 LCOE 的光伏+储能容量优化。

[![GitHub stars](https://img.shields.io/github/stars/ThomasXIONG151215/vertical-farm-energy-designer?style=social)](https://github.com/ThomasXIONG151215/vertical-farm-energy-designer/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)

**目录：**[背景](#背景) · [仓库结构](#仓库结构) · [快速开始](#快速开始) · [最新进展](#最新进展) · [工作原理](#vfed-工作原理) · [与其他仿真引擎的对比](#与其他仿真引擎的对比) · [天气数据](#天气数据--联网缓存与离线) · [DIY / 个人用户指南](#diy--个人用户指南) · [CLI 命令参考](#cli-命令参考) · [配置](#配置) · [输出结果解读](#输出结果解读) · [故障排除](#故障排除) · [引用](#引用)

## 背景

人工光植物工厂 (PFALs) — 用 LED 替代阳光的封闭式多层种植设施 — 是能耗最高的农业系统之一，照明、空调和除湿的合计能耗高达 **200–500 kWh/m²/年**。电网电力在运营成本中占主导地位，往往超过总生产成本的 30%。

将屋顶光伏 (PV) 与电池储能 (BES) 结合，可以显著降低电网依赖和运营成本。但最优光伏阵列面积和电池容量取决于多个复杂因素的交织：地理位置、当地气候、建筑围护结构、作物光周期安排以及分时电价。没有放之四海而皆准的经验法则 — 每个设施都需要因地制宜的设计。

**VFED** 解决了这个问题。它使用第一性原理物理（湿空气热力学、围护结构传热、基于 ODE 的房间模型）模拟植物工厂的逐时能量平衡，然后扫描光伏面积 × 电池容量，找到使**平准化能源成本 (LCOE)** 最小的设计。

> 📄 本工具配套论文：
> **Xiong, T., Cai, W., Hu, Y., Song, M., Qian, T., & Bao, H. (2026).** *Photovoltaic-battery integration strategy in plant factories with artificial lighting.* Energy and Buildings, 361, 117462.
> [DOI: 10.1016/j.enbuild.2026.117462](https://doi.org/10.1016/j.enbuild.2026.117462)

`research/xiong-pvbes-photoperiod-2026/` 目录包含该论文的归档代码和实验数据。当前活跃代码库 (`vfed/`) 用纯 Python 第一性原理 ODE 求解器替代了基于 EnergyPlus 的负荷生成器，并增加了参数化设计扫描 — 详见 [research/xiong-pvbes-photoperiod-2026/](research/xiong-pvbes-photoperiod-2026/)。

## 仓库结构

```text
vertical-farm-energy-designer/
├── vfed/        # 仿真器主包
│   ├── physics/ # 湿空气热力学、围护结构、ODE 求解器、SHR
│   ├── devices/ # HVAC、除湿机、LED、CO2
│   ├── plants/  # 蒸腾（5 种方法）、Van Henten 生长（1-/3-状态）
│   ├── weather/ # Open-Meteo 拉取 + 缓存、城市表
│   ├── pvbes/   # 光伏、电池、电网电价、能源系统
│   ├── design/  # 配置契约、引擎（枢纽）、预设、扫描
│   ├── agent/   # 评估器（agent-cli 契约）
│   └── calibration/ # 可辨识性 + 拟合工具
├── tests/       # pytest 测试套件（1,305 用例，CI：Python 3.10–3.12）
├── tools/       # 维护工具（download_weather_db.py）
├── benchmarks/  # 验证基准（BESTEST、生长模型）
├── examples/    # 示例项目 YAML（sweep / LCOE 演示）
├── data/        # 城市天气 CSV + 公开数据集
├── docs/        # architecture.md · reports/ · references/ · planning/
└── research/    # 论文归档代码（冻结）
```

完整地图 — 跟踪目录 vs 仅本地目录、模块分层规则、依赖图与数据流 — 见 [docs/architecture.md](docs/architecture.md)。

## 快速开始

### 安装

```bash
git clone https://github.com/ThomasXIONG151215/vertical-farm-energy-designer.git
cd vertical-farm-energy-designer
pip install -e .
# 或安装开发/测试依赖：
pip install -e ".[dev]"
```

### 1. 创建设计

```bash
vfed design new my_farm --preset 609 --city Shanghai --year 2025
```

从奉贤生菜预设创建 `my_farm.yaml`。默认输出名为 `<name>.yaml` — 可用 `--out path.yaml` 更改。`--city` 会从内置城市表（`vfed design cities` 列出）填入纬度/经度/时区，并使用预下载的 `data/weather/Shanghai_2025.csv`，使整个快速体验**完全离线**。如需任意地点，改用 `--lat <度> --lon <度> [--year YYYY]`；此时首次运行需联网（见下文"天气数据"）。`--year` 默认 2025。没有预设的个人用户（prosumer）？默认预设就是一个可**完全离线**运行的 ~10 m² 小型种植间——见下方《DIY / 个人用户指南》。

### 2. 校验配置

```bash
vfed validate my_farm.yaml
```

在不运行仿真的情况下，对照项目 schema 校验 YAML。

### 3. 评估配置

```bash
vfed evaluate my_farm.yaml --cache weather_cache
```

对单一配置运行建筑仿真，报告年负荷、生物量与能耗强度（kWh/kg，即每千克鲜重的千瓦时）。`609` 预设自带 `pv_area_m2=0` / `battery_kwh=0`，因此此处能源系统为禁用状态 — 输出会显示 `Energy system = disabled`。若项目声明了 `pv` / `battery`（如 `examples/example_lcoe_full.yaml`），本步骤还会报告光伏发电量与电网购电/售电量。单次全年仿真（8760 个逐时步长）在普通笔记本上约 10 秒（视机器而定）。

### 4. 参数化扫描 — 寻找 LCOE 最优的光伏+电池装机

`609` 预设未声明任何扫描范围，因此 `sweep my_farm.yaml` 只会重新评估这一组固定配置。为演示核心的光伏-电池容量优化，请使用仓库内已声明 `space.parameter_ranges` 的示例文件：

```bash
# 3 个参数（ppfd_target × pv_area × battery）= 100 组配置，约 6 秒（普通笔记本）
vfed sweep examples/example_sweep.yaml --cache weather_cache --out results.csv
```

`--out results.csv` 将完整枚举表写入 CSV（每行一组配置）。控制台打印使目标最小化的最优设计 — 目标可选 `lcoe`（默认）、`kwh_per_kg_fresh` 或 `cost_per_kg_fresh` — 包括最优 `pv_area` 与 `battery` 装机。更完整的 225 组配置（含全资本成本）演示见 `examples/example_lcoe_full.yaml`。Python 协同优化 API（`vfed.design.optimize`）现已同时暴露为 `vfed optimize` 命令：可重复的 `--grid KEY=SPEC` 扫描平铺设计/控制参数，内层 `--pv` / `--battery` 列表毫秒级重调度，`--policy-json` 挂载已注册策略 — 见[最新进展](#最新进展)。

## 最新进展

### 2026-11 — 多分区、控制协议、协同优化

仿真器新增建筑控制协议、多分区房间与协同优化 Python API。全部特性均为增量设计且默认关闭 — 已发布基线逐位不变（预设 oracle 哈希不变）。

- **控制协议（`vfed/design/control.py`）** — 叠加在逐时循环之上的纯标准库策略层。`ZoneAction` 携带可选的分区指令（LED 开启/调光、温湿度设定点、HVAC/DEH 质量流量覆盖、经济器覆盖、ERV 风量、CO₂ 设定点）；`Observation` 与 `PolicyContext` 定义策略可见的信息；`BuildingPolicy` 是 `reset` / `plan_daily` / `step` 协议。动作按字段三层合并：step > 日计划 > 无，因此全空策略与 legacy 循环逐位一致。策略按名注册，从 `{"type", "params"}` 配置规格加载（未知类型快速失败）；首个内置策略为 `setpoint_offset`。新增 `control.period_s` 字段（`timestep_s` 的整数倍，60–3600 s，默认无 = 物理步长）设定控制周期；`EnergySystem` 接受冻结的 `dispatch_policy` 钩子用于电池充放电请求。
- **多分区房间（`zones:` 配置）** — 顶层 `zones:` 映射：分区 id → 覆盖增量（`{section: {field: value}}`），描述与全局配置不同的房间；`from_dict` 逐分区校验增量，未知 section、字段或分区 id 快速失败。声明分区后，引擎在每个分区自己的合并视图上各跑一次全年仿真，报告设施总量、OR 合并标志、分区前缀逐时列与 `summary["zones"]` 块。空映射保持单房间 legacy 行为；分区在 v1 不可扫描。
- **协同优化 API（`vfed/design/optimize.py`）** — `evaluate_candidate()` 将声明式候选（扁平参数覆盖 + `zones` 深合并增量 + 策略规格，带 schema 版本）应用到基础项目，跑一次仿真，并用 sweep 经济学助手打分 — LCOE 口径与 `vfed sweep` 逐位一致。`optimize()` 执行笛卡尔积网格搜索 — 每个建筑组合一次引擎运行，再做内层 PV × 电池再调度，与 `sweep_design` 相同的两阶段模式 — 支持可选进程池并行。wave 7 起同时提供 `vfed optimize` CLI 命令（`--grid KEY=SPEC` 扫描、内层 `--pv`/`--battery` 再调度列表、`--policy-json`）；zones 与逐分区策略仍仅限 Python API。

### 2026-10 — 验证与标定能力

论文发表之后，引擎已从一个负荷生成器成长为一个带验证、可标定的 PFAL 仿真器。以下各项均为增量特性，除特别说明外默认关闭 — 已发布的基线结果逐位不变。

- **Van Henten 3 状态生长模型**（`growth.model: van_henten_3state`）— 在站立干重 `X_d` 之上增加冠层结构状态：同化物缓冲 `C_buf` 与叶面积指数，移植自已发表的 BJAAF MATLAB 参考实现（配置块 `growth.three_state`）。在配对 LAI/X_d 观测上，结构诊断将生物量 RMSE 从 15.75 g 降到 6.27 g。默认 1 状态（`growth.model: van_henten`）保持全部 609 基线不变。
- **最小 CO₂ 平衡（M1）** — `co2:` 配置块（`co2.enabled`，默认关）新增室内 CO₂ 状态与带容量限制的注入器设备。源汇包括注入、作物光合吸收、作物呼吸与渗风；注入器电耗计入建筑总电耗；输出 `co2_mean_ppm` / `annual_co2_injected_kg` 及钳制诊断。
- **标定引擎**（`vfed/calibration/`）— 数据集适配器（适配器 A 以 BJAAF 配对 LAI/X_d 比值为锚）、参数可辨识性规则、黄金分割拟合。参考用例：复现 BJAAF Exp_c 标定（`c_pl_d` = 32.7，`c_rad_phot` = 5.17e-9）。
- **验证与基准**
  - `benchmarks/bestest/` — EnergyPlus BESTEST 验证台（ASHRAE 140 Cases 600/600FF/900/900FF，Denver TMY3）。在干工况下使用一维有限差分（1-D FD）墙体时，Case 600 通过全部 4 项参考指标（年供热、年供冷同时落在参考带与 Standard 140 验收限值内，峰值供热、峰值供冷落在参考带内，详见 `benchmarks/bestest/README.md`）。
  - 公开数据生长基准：UC Davis 生菜（3 状态模型生物量 RMSE 21.49 g → 14.26 g）；BJAAF 分阶段留出集（3 状态 −1.6 %/+11.5 %，1 状态外推失败 +27 %）。
  - 1,305 个 pytest 用例全部通过。
- **本地化的公开数据集**（`data/datasets/`）— AGC 2018/2019 温室（WUR，CC0）、UC Davis 生菜（30 分钟环境 + 逐日生物量 + 冠层 RGB）、BJAAF 北京生菜（配对 LAI/X_d）、CERTH 垂直农场能源（CC BY 4.0）、UniBo VF LCA、Frontiers 能耗强度基准表。
- **DEH 调试模式** — `609_identified` 预设内置奉贤辨识的设定值调制 map（留出集 DEH 功率 MAE 389 W，优于此前标定模型的 507 W）。`609` 预设保持原厂 DEH 不变。

## VFED 工作原理

| 挑战 | VFED 方法 |
|------|-----------|
| PFAL 负荷取决于气候、围护结构和光照计划 | 第一性原理 ODE 求解器 — 房间热湿平衡，无 EnergyPlus 依赖 |
| 光伏输出随位置、倾角和天气变化 | 单二极管 PV 模型 + Open-Meteo 逐时天气数据 |
| 电池容量是成本与自给率之间的权衡 | 对 (光伏面积 × 电池容量) 进行参数化扫描 → LCOE 最优设计 |
| 电价结构影响经济性 | 分时电价模型（24 小时价格表 + 售电价格） |
| 植物蒸腾增加潜热负荷 | 5 种蒸腾方法 — 1 种模型耦合（Van Henten）与 4 种直接设定（daily / per_plant / daily_per_period / per_plant_per_period） |

## 与其他仿真引擎的对比

PFAL 能耗建模分散在三个割裂的世界里：通用建筑引擎（EnergyPlus、TRNSYS、Modelica）、温室-作物框架（GreenLight 一系）、以及从不公开代码的论文型 PFAL 模型。下面三张表把 VFED 与各组逐一对照。仓库状态与 star 数为 2026 年 10 月核查值。

### 开源仿真框架

| 框架 | 定位 | 建筑物理 | HVAC 与除湿 | 作物模型 | 光伏·电池·经济性 | 验证 | 许可证 |
|---|---|---|---|---|---|---|---|
| **VFED**（本仓库） | PFAL 优先：不透明、LED 主导的房间 | 纯 Python ODE 热湿围护模型，可选 2R2C 墙体热质量 | COP 四模式（carnot / constant / linear / table）+ 软顶、曲轴箱加热、除霜；专用除湿机带 DOE/E+ SMER 曲线与 map | Van Henten 1 或 3 状态，5 种蒸腾方法 | 光伏 + 电池 + 分时电网，LCOE/NPV/IRR 容量扫描 | 1,305 个测试；ASHRAE 140（BESTEST）验证台；UC Davis + BJAAF 生长基准 | MIT |
| [GreenLight](https://github.com/davkat1/GreenLight)（瓦赫宁根大学） | 自然光番茄温室 | 已验证的 ODE 状态（空气/冠层/覆盖层/土壤） | 锅炉 + 管道加热、通风窗、保温幕；无变 COP 热泵；除湿仅靠通风 | 机理番茄模型（干物质分配、LAI） | 无 | 热需求已验证（Katzin et al. 2020） | BSD-3 |
| [GreenLight-Gym2](https://github.com/BartvLaatum/GreenLight-Gym2)（瓦赫宁根大学） | 温室强化学习控制基准 | 经 CasADi 的 GreenLight ODE | 同 GreenLight，外加机械除湿规则开关 | 继承番茄模型 | 含能源/CO₂ 价格的利润奖励；无光伏/电池/LCOE | 已发表 IFAC AgriControl 2025 基准 | AGPL-3 |
| [Greenhouses-Library](https://github.com/queraltab/Greenhouses-Library) | 自然光温室 + 热力系统 | Modelica 物理组件 | CHP + 热泵性能 map、锅炉、储热、区域供热 | TOMGRO 类产量模型 | 仅热力集成 | 同行评审（Altes-Buch et al. 2019） | BSD-3（2023 年起停更） |
| [GreenLightPlus](https://github.com/greenpeer/GreenLightPlus) | 温室 | GreenLight ODE + EnergyPlus 联合仿真 | 以锅炉为中心（继承自 GreenLight） | 继承番茄模型 | 仅 MJ/m² 与 MJ/kg 记账 | 封装层本身未验证 | GPL-3 |
| [OPV 温室模型](https://github.com/kensaku-okada/Greenhouse-with-OPV-film-Model) | 温室 + 半透明光伏 | 稳态能量平衡 | 无 COP 模型 | 经验生菜模型 | 光伏发电 + 利润，MINLP 优化 | 硕论文级 | MIT（2020 年起不活跃） |
| [vfmc](https://github.com/dungnotnull/vertical-farming-mobile-container-agent-skill) | 集装箱农场选型 | 静态负荷计算，无动态 | 恒定效率 HVAC 选型 | 生育期查表 | 仅运行成本 | 未验证 | MIT |
| [GaiaKnowledge/VerticalFarming](https://github.com/GaiaKnowledge/VerticalFarming) | 仅垂直农场经济/风险 | 无（电子表格 + 概率盒） | — | 产量查表 | CapEx/OpEx/回本期 + 生存风险 | 无物理可验 | MIT |

### 通用建筑引擎

| 引擎 | 作物 / CEA 支持 | HVAC 与除湿 | 验证 | 能源系统经济性 | PFAL 应用的现实门槛 |
|---|---|---|---|---|---|
| **EnergyPlus**（美国能源部，开源，v26.2） | v26.1 对象索引中无原生温室/作物对象 — 已发表的 CEA 研究经 Python API 耦合外部作物模型 | 深厚：性能曲线 DX 盘管、`ZoneHVAC:Dehumidifier:DX`、ERV、除霜与曲轴箱行为 | ASHRAE 140（BESTEST）血统 | 有原生光伏发电机与电池储能对象；无面向 LCOE 的光伏×电池容量扫描 | IDF 编写负担；作物耦合需逐项目写码；编译运行时 |
| **TRNSYS**（商业，报价制） | 无原生温室对象；作物靠 Type 56 加自定义 Type | 约 150 个组件，含随环境温湿度变化的 COP 性能 map | 满足 ASHRAE 140-2023 验收准则（v18.06） | 光伏/风组件与经济性例程；无 LCOE 选型环 | 许可证费用；逐项目胶水代码 |
| **Modelica Buildings**（LBNL） | 无温室/作物范围 | 深厚 HVAC、Spawn E+ 耦合、DC/AC 电力系统 | 自带回归测试 | 仅电力系统 | 需要 Modelica 工具链 |
| **ESP-r**（斯特拉斯克莱德大学） | 无公开 CEA 应用 | 完整建筑物理 | IEA BESTEST 原始参与方 | 有限 | Linux 优先、学习曲线陡 |
| **OpenStudio / Ladybug Tools** | 无原生支持（EnergyPlus 之上的 SDK） | 继承 EnergyPlus | 继承 EnergyPlus | — | 继承 EnergyPlus 的作物空白 |

### 已发表的 PFAL 模型（代码未公开）

| 模型 | 范围 | 方法 | 关键验证结果 | 代码 |
|---|---|---|---|---|
| EnergyCEA — Xia et al. 2026, Applied Energy 415:127824 | 三区草莓 PFAL，杭州商业农场 | 耦合气候/HVAC 框架 | HVAC 占能耗 65.3 %；60.9–70 kWh/kg | 未公开 |
| StrawberryGRO-E — Fu et al. 2027, Computers and Electronics in Agriculture 256:112405 | 草莓 PFAL 技术经济 | 基于 EnergyCEA 扩展 | 利润最优花序管理；83.7 kWh/kg | 未公开 |
| Graamans et al. 2017–2020（瓦赫宁根/代尔夫特理工） | PFAL 能耗与作物蒸腾 | MATLAB 能量平衡；2020 年论文耦合 EnergyPlus | 蒸腾模型对照 NASA Biomass Production Chamber 与 EDEN-ISS 验证；PFAL 247 kWh/kg 干重 vs 温室 70–211 | 未公开 |
| MIT 集装箱农场 — Liebman-Pelaez et al. 2021, Energy and Buildings 250:111192 | 水培集装箱农场 | EnergyPlus + 实测设备曲线（DX 除湿机、小型热泵） | 对照集装箱实测数据验证（ASHRAE Guideline 14 框架） | 未公开 |
| Weidner et al. 2021, Energy Conversion and Management 243:114336 | PFAL 与温室，10 个地点 | 含空调动态的产量-能源柔性模型 | 开放温室比 PFAL 比能耗低 45–94 % | 未公开 |
| KIMM 集装箱模型 — Choi et al. 2023, Horticulture, Environment, and Biotechnology | 生菜集装箱 PFAL，韩国与印尼 | 耦合作物-能量平衡 | 除湿超过总能耗的 50 % | 未说明 |
| Keyvan & Roshandel 2024, Computers and Electronics in Agriculture 219:108809 | 垂直农场 + 清洁能源选型 | EnergyPlus + Van Henten 作物 + 光伏/储能经济 | 德黑兰案例 | 未公开 |
| CERTH 垂直农场 — Ketikidis et al. | 单区垂直农场，希腊 | TRNSYS 18 + 光伏/电池/照明柔度 | 实测设施；数据集以 CC BY 4.0 公开 | 模型不公开（数据集公开） |

### VFED 的位置 — 以及它不做什么

下述六条轴线中，被调研的框架最多同时占两条；VFED 六条全占：

1. PFAL 优先的围护物理 — 不透明、保温、LED 主导的房间，不是太阳温室。
2. 随温度变化的变 COP（卡诺模式、软顶、曲轴箱、除霜）加专用除湿机（SMER 曲线 / EnergyPlus 式性能 map）。
3. 与房间平衡耦合的动态作物生长（1 或 3 状态 Van Henten，5 种蒸腾方法）。
4. 含分时电价的光伏-电池-电网调度与 LCOE/NPV/IRR 容量扫描。
5. 公开的验证工件：ASHRAE 140（BESTEST）围护验证台与公开数据集生长基准。
6. MIT 许可的纯 Python，可同时跑在浏览器（Pyodide）里。

两条如实的边界。第一，VFED 刻意**不**建模太阳温室 — 没有太阳驱动的冠层、自然通风或保温幕；做那些场景请用 GreenLight 或 TRNSYS/EnergyPlus 工作流。第二，围护侧与作物侧各自有公开验证，但对照一个完整运行 PFAL 季度的端到端验证仍是路线图的首位事项。

<details>
<summary><strong>参考文献</strong>（2026-10 核查）</summary>

课题组论文置顶，其余按与 VFED 的相关性排序。

1. **Xiong et al. 2026**（VFED 配套论文）— 人工光植物工厂的光伏-电池集成策略，*Energy and Buildings* 361, 117462, [DOI 10.1016/j.enbuild.2026.117462](https://doi.org/10.1016/j.enbuild.2026.117462)
2. Yu et al. 2024 — 集装箱农场的能量审查与优化工作流（上海案例），*Applied Energy* 374, 124038, [DOI 10.1016/j.apenergy.2024.124038](https://doi.org/10.1016/j.apenergy.2024.124038)
3. Cai et al. 2025 — 人工光植物工厂的能耗：挑战与机遇（综述），*Renewable and Sustainable Energy Reviews* 210, 115235, [DOI 10.1016/j.rser.2024.115235](https://doi.org/10.1016/j.rser.2024.115235)
4. Cai et al. 2025 — 反光材料集成显著提升人工光植物工厂能效，*Applied Energy* 377, 124587, [DOI 10.1016/j.apenergy.2024.124587](https://doi.org/10.1016/j.apenergy.2024.124587)
5. Bu et al. 2024 — 集装箱植物工厂多因素节能效果的数据驱动（随机森林）评估，*Cleaner Energy Systems* 8, 100122, [DOI 10.1016/j.cles.2024.100122](https://doi.org/10.1016/j.cles.2024.100122)
6. Yu et al. 2026 — CFD 驱动的贝叶斯优化：植物工厂局部通风实现目标微气候，*Computers and Electronics in Agriculture* 240, 111225, [DOI 10.1016/j.compag.2025.111225](https://doi.org/10.1016/j.compag.2025.111225)
7. Zeng et al. 2026 — 基于热阻网络的电池储能系统热评估与热管理（与 CATL 合作），*Applied Thermal Engineering* 298, 131182, [DOI 10.1016/j.applthermaleng.2026.131182](https://doi.org/10.1016/j.applthermaleng.2026.131182)
8. Keyvan & Roshandel 2024 — 垂直农场清洁能源的能源-产量-成本集成模型（EnergyPlus + Van Henten 作物 + 光伏/储能经济性），*Computers and Electronics in Agriculture* 219, 108809, [DOI 10.1016/j.compag.2024.108809](https://doi.org/10.1016/j.compag.2024.108809)
9. Xia et al. 2026（EnergyCEA）— 经商业农场验证的三区草莓植物工厂耦合能量框架，*Applied Energy* 415, 127824, [DOI 10.1016/j.apenergy.2026.127824](https://doi.org/10.1016/j.apenergy.2026.127824)
10. Graamans et al. 2017 — 植物工厂作物蒸腾与能量平衡（经 NASA BPC 与 EDEN-ISS 验证），*Agricultural Systems* 153, 138–147, [DOI 10.1016/j.agsy.2017.01.003](https://doi.org/10.1016/j.agsy.2017.01.003)
11. Graamans et al. 2018 — 植物工厂与温室的资源利用效率对比，*Agricultural Systems* 160, 31–39, [DOI 10.1016/j.agsy.2017.11.003](https://doi.org/10.1016/j.agsy.2017.11.003)
12. Graamans et al. 2020 — EnergyPlus 耦合的植物工厂能耗与立面设计，*Applied Energy* 262, 114544, [DOI 10.1016/j.apenergy.2020.114544](https://doi.org/10.1016/j.apenergy.2020.114544)
13. Liebman-Pelaez et al. 2021 — 基于实测设备曲线并经验证的水培集装箱农场 EnergyPlus 模型，*Energy and Buildings* 250, 111192, [DOI 10.1016/j.enbuild.2021.111192](https://doi.org/10.1016/j.enbuild.2021.111192)
14. Weidner et al. 2021 — 含详细空调动态的植物工厂与温室能量优化，*Energy Conversion and Management* 243, 114336, [DOI 10.1016/j.enconman.2021.114336](https://doi.org/10.1016/j.enconman.2021.114336)
15. Choi et al. 2023（KIMM）— 韩国与印尼气候下生菜集装箱农场能量需求；除湿占比超 50%，*Horticulture, Environment, and Biotechnology*, [DOI 10.1007/s13580-023-00529-8](https://doi.org/10.1007/s13580-023-00529-8)
16. Larochelle Martin & Monfet 2025 — EnergyPlus 中受控环境农业的作物-建筑集成仿真，*Energy Nexus*, 100592, [DOI 10.1016/j.nexus.2025.100592](https://doi.org/10.1016/j.nexus.2025.100592)
17. Katzin et al. 2020 — GreenLight：开源且经验证的温室 + 番茄作物模型，*Biosystems Engineering* 194, 61–81, [DOI 10.1016/j.biosystemseng.2020.03.010](https://doi.org/10.1016/j.biosystemseng.2020.03.010)

引擎与工具来源（2026-10 核查）：EnergyPlus v26.1 Input Output Reference 对象索引（无温室/作物对象）<https://bigladdersoftware.com/epx/docs/26-1/input-output-reference/>，发布页 <https://github.com/NatLabRockies/EnergyPlus/releases>；TRNSYS 验证（ASHRAE 140-2023）<https://trnsys.org/validation/>；Modelica Buildings Library <https://github.com/lbl-srg/modelica-buildings>；Greenhouses-Library <https://github.com/queraltab/Greenhouses-Library>（Altes-Buch et al., Modelica 2019）；ESP-r <https://en.wikipedia.org/wiki/ESP-r>（BESTEST 参与、GPL）；表中开源仓库经 GitHub API 核查（2026-10-22）。

</details>

## 天气数据 — 联网、缓存与离线

天气按 lat/lon/year 在首次使用时从 Open-Meteo 逐时拉取，并缓存为 CSV 到 `weather_cache/`（可用 `--cache <dir>` 指定其他目录）。数据来源按优先级：

1. **预下载城市 CSV** — `data/weather/{城市}_{年份}.csv`，全部 51 座内置城市均含 **2025** 年数据（见 `vfed design cities`）。无需联网；当项目的 `site.city` 与年份匹配时自动使用。
2. **`weather_cache/`** — 之前拉取过的结果，按 lat/lon/year/tilt/azimuth/timezone 键复用。
3. **Open-Meteo 在线** — 用于任意 (lat, lon, year) 组合。需要联网；失败时 CLI 以 `[ERROR E003]` 终止。断网时请使用已缓存的年份或 `--cache`。

离线快速体验：使用内置城市 + `--year 2025` 即可。任意地点离线运行：先联网预取一次（`vfed evaluate <yaml> --cache weather_cache`），之后复用缓存。显式坐标优先于内置城市：`vfed design new --lat <度> --lon <度>` 会清除预设自带的 `site.city`（创建时打印 `[WARN] clearing preset city ...`）——lat/lon 缓存键与城市 CSV 描述的是两个不同地点，保留 city 会悄悄仿真错误的气候。生成的 YAML 随后以坐标作为天气缓存键（`weather_<lat>_<lon>_<year>_*.csv`），首次运行联网走 Open-Meteo 拉取（`tz_hours` 仍为预设值，除非自行修改）。反之，若在仍带 `site.city` 的 YAML 里手工修改 `lat`/`lon`，只要年份匹配，城市 CSV 依旧优先——想强制走 lat/lon（在线）路径，请在 YAML 中把 `site.city` 置为 null。示例扫描文件（`examples/example_sweep.yaml` / `examples/example_lcoe_full.yaml`）使用 2023 年 + 显式 lat/lon（不在预下载城市数据内），首次运行需联网（几秒，取决于网络），之后命中缓存即可离线。

#### 天气数据源与 GHI 订正（round 22）

`site.weather_provider` 选择逐时天气数据源；`site.ghi_scale`（区间 (0.5, 1.5]）是 GHI 平均偏差订正乘子——GHI 与由它派生的 POA 场同比例缩放，因此 POA、光伏发电量、年度 GHI 按同一系数整体平移。默认值（`open-meteo`，`1.0`）与此前所有基线逐位一致。两者均可在不改 YAML 的情况下按次覆盖（`evaluate` 与 `sweep`）：

```bash
vfed evaluate my_farm.yaml --provider nasa-power              # 临时换源
vfed evaluate my_farm.yaml --provider nasa-power --ghi-scale 0.9
```

两源在磁盘上永不混用：NASA POWER 缓存带 `_power` 后缀（`weather_..._z8.000_power.csv`），POWER 城市文件命名为 `{City}_{year}_power.csv`。订正在天气数据出口统一施加，缓存本身始终存未订正的原始值——改 `ghi_scale` 不会作废任何缓存。

#### 预下载双源城市文件（round 23）

51 城在 `data/weather/` 中同时内置两种数据源的 2025 逐时文件——`{City}_{year}.csv` 为 Open-Meteo/ERA5 再分析，`{City}_{year}_power.csv` 为 NASA POWER（MERRA-2 气象 + CERES 辐射卫星）。YAML 中设 `site.weather_provider: nasa-power` 后引擎自动命中 `_power` 文件：完全离线、零 API 调用、无需命令行旗标；`site.ghi_scale` 订正开关照常生效（见上节）。每个文件的来源、坐标、行数、GHI 年累计与生成日期见 `data/weather/MANIFEST.md`；可用 `python tools/download_weather_db.py --provider nasa-power` 重新生成（不加旗标即 ERA5，行为不变）。POWER 仅提供逐时 GHI，故 `_power` 文件中 `direct_radiation`/`diffuse_radiation` 两列为 0 占位，引擎加载时按设计的倾角/方位角由 GHI 重建 POA 直散分量（Erbs 分解），文件本身与几何无关。使用 `_power` 文件的发表物须按 NASA POWER 的引用要求标注该服务及 MERRA-2/CERES 文献（完整引文清单见 MANIFEST.md）。

**什么参数用哪个源？** 独立验证研究并不支持全面换源：

| 变量 | Open-Meteo (ERA5) | NASA POWER (MERRA-2/CERES) |
|---|---|---|
| GHI 年总量 | 华东偏高（上海 2025：~1570 kWh/m²/yr，CMA 气候态 ~1370） | 气候态更接近（实测 1524.3） |
| GHI 逐时日循环 | 高估最小（Wang & Wang 2025） | 逐时散布更宽 |
| T2M | 略优（RMSE 2.04 vs 2.66 K；Huang 2023） | 略差 |
| RH2M | 相当 | 相当 |
| WS10M | 明确更优（Mi & Liu 2025） | 最弱变量（NRMSE ≥ 20%） |

推荐用法：耦合仿真默认保持 `open-meteo`（逐时温/湿/风更优）；用 `--provider nasa-power` 做 GHI 独立对照；用 `ghi_scale` 把所用数据源对齐当地 GHI 气候态——例：上海 2025 ERA5 1570 → CMA ~1370，取 `ghi_scale: 0.873`。

NASA POWER 实用注意：(1) 逐时 `ALLSKY_SFC_SW_DWN` 单位为 Wh/m²/小时——数值上等于该小时平均 W/m²，直接使用（勿 ×3600）；(2) VFED 始终请求 `time-standard=UTC`（POWER 默认 LST 会悄悄平移一天）；(3) 任一变量任一行出现 `-999` 填充值即快速失败。辐射类参数滞后真实时间约 3–4 个月（气象类约 2 天）；API 无 key、无限额。

参考文献：Wang & Wang 2025（ERA5 vs POWER 逐时 GHI 验证）；Huang 2023（ERA5 vs POWER 近地面气温）；Mi & Liu 2025（再分析风速互评）。

## DIY / 个人用户指南

VFED 是一个研究工具，但**默认预设**现在就是一个可直接上手的小型种植间起点：约 10 m² 光照冠层、40 m³ 房间，HVAC 与除湿机均为 `auto_size`，位于上海并附带 2025 年天气数据——下述全流程**完全离线**可用。

### 1. 离线快速开始

```bash
vfed design new my_farm              # 默认预设：10 m² 房间，上海 2025
vfed evaluate my_farm.yaml --cache weather_cache
```

无需 `--preset` 也无需 `--city`：默认预设已设 `site.city: Shanghai`，会自动使用预下载的 `data/weather/Shanghai_2025.csv`。生成的 YAML 带完整注释（每个小节都有单位与填写指引）。

### 2. 按你的种植间调整规模

打开 `my_farm.yaml`，把数字改成你的设施参数：

| 你的硬件 | 修改字段 |
|---|---|
| 光照冠层面积 | `led.covered_area`（m²） |
| 房间尺寸 / 保温 | `envelope.V_room`（m³）、`envelope.U_wall_A`（W/K） |
| 灯具 | `led.ppfd_target`、`led.efficacy`、`led.photoperiod_hours` |
| 气候目标 | `setpoints.T_light` / `setpoints.T_dark` / `setpoints.RH` |
| 种植周期 | `growth.crop_cycle_days`、`transpiration.method` |

`hvac.auto_size: true` 与 `deh.auto_size: true` 会根据设计负荷自动推导设备容量——除非你已确定具体机型，否则保持开启。

### 3. 按 datasheet 术语填入真实设备参数

VFED 接受真实设备说明书上印的参数。除了内部命名（`Q_cool_nom` kW、`P_rated_w` / `P_ref_w` W、`M_deh_nom` L/天），还可以直接写：

```yaml
hvac:
  auto_size: false
  cooling_capacity_kw: 3.5     # 说明书额定制冷量（kW）→ Q_cool_nom
  cop: 3.2                     # 说明书 COP → cop_value
  power_w: 1200                # 额定电功率（W）→ P_rated_w
deh:
  capacity_l_per_day: 12       # 说明书除湿量（L/天）→ M_deh_nom
  power_w: 260                 # 额定电功率（W）→ P_ref_w
  smer: 2.0                    # 比除湿率（kg 水/kWh）
```

完整别名表见 `vfed/design/project.py`（`HARDWARE_ALIASES`）。规范名始终可用；同一字段两种写法给了不同值时会被拒绝（歧义配置）。指定固定设备时请设置 `auto_size: false`——否则引擎会用自动选型值覆盖。

### 4. 相信经济性结论前先填入真实成本

`capital_total` 为 0 时 `vfed evaluate` 会给出警告——此时 LCOE 只含运营成本，不是设计级指标。请为各组件填入资本成本；**计价基准包含在模式名里**（LED / HVAC / DEH 按额定瓦数计价，光伏按 kWp，电池按 kWh）：

```yaml
led:      { capital: { mode: per_watt, rate_per_watt: 1.5 } }    # 每 W 额定功率
hvac:     { capital: { mode: per_watt, rate_per_watt: 1.0 } }    # 每 W 额定功率
deh:      { capital: { mode: per_watt, rate_per_watt: 2.0 } }    # 每 W 额定功率
pv:       { capital: { mode: per_kwp,  rate_per_kwp: 3500 } }    # 每 kWp（= 3.5 /W）
battery:  { capital: { mode: per_kwh,  rate_per_kwh: 500 } }     # 每 kWh
```

在 `pv` 或 `battery` 上使用 `per_watt` 会在加载时被拒绝并给出迁移提示：在 P0-1 修复之前，这种写法会悄悄把 **kWp** 当瓦数计（字段名偏差 1000 倍——46.5 kWp 阵列按"3.5/W"算出 162 而非 162,000），电池则是 **kWh**。组件没有 `capital:` 块时套用 legacy 回退计价（`pv.C_pv` 每 kWp，默认 500 为市场锚定；`battery.c_energy` 每 kWh）。

`evaluate` 与 `sweep` 都会为每个计价组件打印单价自检行（如 `PV unit cost = 162792 RMB / 46.5 kWp = 3500.00 RMB/kWp (3.50 RMB/Wp)`），可手工验算计价基准。（`examples/example_lcoe_full.yaml` 是完整成本模型示例。）然后调 `opex`——尤其是 `labor_cost_per_year` 与 `misc_opex_per_year`，它们主导小规模场景的经济性。

### 5. 为你的选址配置光伏 + 电池

```yaml
space:
  parameter_ranges:
    pv_area: [0, 50, 10]      # m²
    battery: [0, 20, 5]       # kWh
```

```bash
vfed sweep my_farm.yaml --cache weather_cache --out results.csv
```

`results.csv` 按目标值排序（默认 LCOE），首行即最优光伏 × 电池组合。扫描范围同样支持别名（接受 `pv_area_m2` / `battery_kwh`）。换一个地点还想离线？从 51 座内置城市中选一个并设置 `site.city`——2025 年天气已全部内置。

**光伏损失栈（`eta_inv` × `eta_system`）。** 交流功率在组件最大功率点输出之后乘两个系数：`pv.eta_inv`（逆变器效率）与 `pv.eta_system`（积灰、直流线损、组件失配的综合折减；植物工厂屋顶阵列平铺，忽略自遮挡）。默认 `0.97 × 0.95 = 0.9215` 对应近新装、定期清洁、无遮挡的阵列。与 PVWatts 对标**绝对**发电量时，注意其默认为 96 % 逆变 × 86 %（14 % 系统损失）= **0.8256**，比我们的默认低约 11.6 %（layerD 基准 D6），需显式对齐：

```yaml
pv:
  eta_inv: 0.96      # PVWatts 默认逆变效率
  eta_system: 0.86   # PVWatts 默认：14 % 系统损失
```

同一轮 sweep 内该折减是所有行的公共乘子，LCOE 最优的光伏 × 电池排序不变，只影响绝对节能量与回收期。

**光伏温度系数（`gamma_pmp`）。** MPP 功率的温度依赖由单一铭牌系数 `pv.gamma_pmp`（相对值，/K）驱动，默认 `-0.0030`（−0.30 %/K，TOPCon 级铭牌）。它替代了此前 `alpha_sc + beta_voc` 的隐式叠加（−0.205 %/K，高温时段温度损失少计约 32 %，layerD 基准 D5）；`alpha_sc` / `beta_voc` 保留为数据手册元数据。需复现 P2-5 之前的行为可用 `pv: {gamma_pmp: -0.00205}`（残差为二阶交叉项，ΔT = 30 K 时约 0.1 %）。

**电池容量衰减（`soh_eol`）。** 调度循环内电池可用容量随累计等效满循环数线性衰减：可用 = `battery_kwh × (1 − k·cycles)`，`k = (1 − soh_eol)/cycle_life`。默认 `battery.soh_eol: 0.80`（业界通用的 80 % 寿命终了标准）；`battery: {soh_eol: 1.0}` 关闭衰减并逐位复现 P2-4 之前的调度。衰减不改变 `battery_cycles` 的铭牌分母定义，因此 P4-15 替换年份经济性不受影响。此项收口 layerD 基准 B4（原无 SOH 模型在 1 循环/日下隐含 11.0 年寿命，而带衰减的 Sandia 类模型为 6.7–10 年）。

### 湿度与水分结果

`vfed evaluate` 输出的不止是能耗：年用水量、RH 钳制事件、除湿机利用率，以及除湿机与 HVAC 表冷器各自除掉的水分（含义见"输出结果解读"下的 **Output Glossary**）。`vfed evaluate ... --export out/` 还会写出 `summary.csv`、`timeseries.csv`（8,760 行逐时数据）和 `monthly.csv` 供自行分析。

### 除湿机工况 SMER 修正（`deh.smer_curve`，默认 `false`）

额定 `deh.smer` 只在 DOE 额定工况点（10 CFR 430 Appendix X1：26.7 °C / 60 % RH）成立。空气越干，盘管每 kWh 凝结的水越少，因此恒定 SMER 在冷干房间里会把效率高估 1.5–2 倍。设置 `deh.smer_curve: true` 后，每个步长应用：

```
SMER_eff = smer × clamp(0.25 + 0.75 × (W_z / W_nom)^0.7, 0.25, 1.0)
```

- `W_z` — 当前步长的室内含湿量（kg/kg，由引擎现有湿空气库逐时计算）
- `W_nom` — 额定工况含湿量 `W(26.7 °C, 60 % RH) ≈ 0.01318 kg/kg`，用 `vfed/physics/psychrometrics.py` 计算（不硬编码锚点）
- 除湿容量不变；同等凝水量下压缩机功率按 `1/SMER_eff` 上升——例如 15 °C / 40 % RH 修正系数 ≈ 0.59，即比恒定 SMER 假设多耗约 1.7 倍电
- 两种控制模式都生效：`vfd` 与 DOE 部分负荷转速曲线相乘叠加，`on_off` 满速运行时只乘空气侧系数
- `deh_smer` 汇总块报告 `smer_curve` 开关以及修正口径下的有效/送达 SMER
- 默认 `false` = 恒定额定 SMER，与既有全部基线逐位一致

### 除湿机 EnergyPlus (T, RH) 性能 map（`deh.smer_map`，默认 `false`）

R33 幂律只按湿度修正 SMER 且容量不变。设置 `deh.smer_map: true` 后切换为 EnergyPlus `ZoneHVAC:Dehumidifier:DX` 同构模型——两条关于进风状态 (T_z, RH_z) 的归一化双二次曲线，系数取 E+ 参考曲线（v9.5.0 `SingleFamilyHouse_HP_Slab_Dehumidification.idf`，NREL 按 DOE 10 CFR 430 Appendix X1 测试矩阵拟合；输入钳制在曲线定义域 21–32.22 °C × 40–80 % RH，不外推）：

```
M        = M_nom × m × WR(T_z, RH_z)        （容量同样降额）
SMER_eff = smer × smer_speed_mod(m) × EF(T_z, RH_z)
P_comp   = M × 3.6e6 / SMER_eff             （口径同上，压缩机输入）
```

- `WR(T,RH) = a + b·T + c·T² + d·RH + e·RH² + f·T·RH`，系数 `(-2.724878664080, 0.100711983591, -0.000990538285, 0.050053043874, -0.000203629282, -0.000341750531)`；`EF` 系数 `(-2.388319068955, 0.093047739452, -0.001369700327, 0.066533716758, -0.000343198063, -0.000562490295)`
- 两条 map 在 DOE 额定点 26.7 °C / 60 % RH 处严格等于 1.0（E+ 公布曲线在该点原值约 0.981/0.975，运行时按额定原值归一）
- 角点行为：15 °C/40 % RH（钳制到 21/40）→ `wr` 0.349 / `ef` 0.617，即 `SMER_eff = 0.617 × 额定`（落在 R33 修复带内）且容量降到 35 %；21 °C/68 % RH → `ef` 1.124——比额定更湿的空气可能优于额定值（额定点是锚点不是上限，遵循 E+ 口径）
- 与 `deh.smer_curve` 互斥（同一 DOE 干空气物理的两种函数形式——加载时 fail-fast）
- `deh_smer` 汇总块报告 `smer_map`；默认 `false` = 与既有全部基线逐位一致

### HVAC COP 软顶、曲轴箱加热、除霜（默认全关）

三个 additive HVAC 开关，默认全关（基线逐位一致；`hvac_upgrades` 汇总块无论开关状态都报告各标志与除霜事件/电量计量）：

**`hvac.cop_soft_cap: true`** — 用随温升（lift）变化的软顶替换 4.5 平顶（平顶曾把温和气候房间约 25% 的制冷小时钉在顶上），仅 carnot 模式生效：

```
COP_cool = min(卡诺 COP, 5.25 - 0.16 × max(lift - 21, 0))    [lift = T_cond - T_evap, K]
```

- A25/A27 拐点温升（默认盘管逼近下 21 K）以下平顶 5.25，落在 5.0-5.5 温和气候带内；A25/A27 点的实际 COP 为解除钉顶后的卡诺值 4.87（真实多联机温和天气可达 5-6）
- 拐点以上斜率 0.16/K，在 A35/A27 温升（31 K）处收敛到 3.65；该点卡诺项（3.30）仍然主导，额定 EER 保持不变
- 标定锚：GB 21455-2019 IPLV(C) 四点权重 0.023/0.415/0.461/0.101（100/75/50/25% 负荷）——曲线的 GB 权重 IPLV 为 4.18（含 VFD 部分负荷加成）

**`hvac.crankcase_heat_w`**（默认 0，典型 30-80 W）— 压缩机停机期间的曲轴箱加热寄生功率：压缩机停机的每个步长按恒功率计入 HVAC 电耗并作为室内得热（冬季停机保护）。

**`hvac.defrost: timed | on_demand`**（默认 `off`）— 热泵制热除霜降额，仅在制热模式且 `defrost_threshold_c`（默认 4 °C，DOE-2.1E timed 阈值）以下生效：

- `timed` — 离散逆循环除霜事件：每 `defrost_interval_min`（90）分钟结霜工况制热运行触发一次 `defrost_duration_min`（5）分钟事件，期间停止供热、按 DOE-2.1E 逆循环负荷公式 `0.01 × t_frac × (7.222 - T_ext) × (Q_heat_rated/1.01667)` 从室内吸热、压缩机按额定功率耗电（年化乘子 = duration/interval；事件时长小于步长时按时间比例混合，电量保持精确）
- `on_demand` — DOE-2.1E 连续结霜修正因子：`T_coil = 0.82 × T_ext - 8.589`，`d_omega = max(1e-6, W_out - W_sat(T_coil))`，`t_frac = 1/(1 + 0.01446/d_omega)`，制热量 × `0.875(1 - t_frac)`、功率 × `0.954(1 - t_frac)` 并叠加时间平均逆循环负荷；干空气（无结霜势）时该步长不受影响
- 恒定 −7 °C / 80% RH 探针：制热电量 +13.7%（timed）/ +11.4%（on_demand）；上海房间制热小时数为 0，609 基线不受影响

### 机械新风 + ERV/HRV 热回收（`envelope.erv_*`，默认关）

密闭植物工厂本就有少量渗风（`envelope.ach`，不受控、无回收）。当设计明确要求机械新风——CO₂ 补给、气味/正压控制——若不回收，室外空气会以全强度落在房间热湿平衡上。四个 additive 围护字段建模该通道：

```yaml
envelope:
  erv_enabled: true        # 开关（默认 false = 无该通道，逐位一致）
  erv_flow_m3h: 500        # 机械新风量（m3/h；启用时必须 > 0）
  erv_sensible_eff: 0.7    # 显热效率 [0, 0.95]；认证芯体 0.5-0.85
  erv_latent_eff: 0.65     # 潜热效率；0 = 纯显热 HRV，>0 = 全热 ERV
```

- 固定效率模型（ASHRAE Handbook HVAC Systems and Equipment 第 26 章 Air-to-Air Energy Recovery Equipment）：质量流 `m_v = flow × rho/3600`，进入平衡的净新风负荷为未回收份额——显热 `(1 - eps_s) × m_v × cp × (T_ext - T_z)`，潜热 `(1 - eps_l) × m_v × (W_ext - W_z) × h_fg` 及对应质流；回收份额在芯体内部交换，不进入房间
- `eps_s > 0` 冬季回收热量、夏季对称回收"冷量"（双向都缩小负荷）；`erv_latent_eff: 0` 为板式 HRV（全湿差通过），> 0（全热芯体典型 0.45-0.75）同时衰减含湿量差
- 与 `ach` 独立：渗风通道照常运行，两股质量流叠加。选型挂钩：`hvac.auto_size` 将未回收新风折算为等效 ach，`deh.auto_size` 将其未回收水分计入设计湿负荷
- `erv` summary 块（仅启用时出现）报告风量、两个效率与回收能量 `annual_recovered_sensible_kwh` / `annual_recovered_latent_kwh`（绝对 kWh，逐子步计量）；`vfed evaluate` 激活时打印一行自证
- 加载即 fail-fast：启用而 `flow <= 0`、`flow > 0` 而开关未开（防静默无效）、效率越界 [0, 0.95]、非布尔/非数值
- ERV/HRV 风机功率经 `erv_fan_power_w` 计量（见下）；0 W（默认）保持仅热力学效果的既有行为
- 609 preset 不启用 ERV（奉贤为 `ach 0.001` 密闭房）；所有 609 基线在字段缺省时逐位一致
- 干球 economizer 免费制冷（`economizer_enabled` + `economizer_flow_m3h` + `economizer_delta_t_k`）：HVAC 处于制冷模式且 `T_ext <= T_z - delta` 时旁通回收芯体，`economizer_flow_m3h` 全量新风无回收进入平衡（与渗风同形的质量流物理）；典型风量 2-4 房间体积每小时，默认 1 K 死区防风阀频繁启闭；与 `erv_enabled` 独立（ERV 关 + economizer 开 = 独立夜间洗风阀）
- `erv_fan_power_w`（W，默认 0 = 不建模）为参考流量（ERV 运行取 `erv_flow_m3h`，否则 `economizer_flow_m3h`）下的送+排风机总功率；随运行流量线性缩放（EC 电机一阶），计入建筑电费（电量分解的 misc 桶）并全部作为热量散入房间（保守：供/排风机均在围护内）
- 特性开启时 `erv` summary 块追加 `economizer_flow_m3h` / `economizer_delta_t_k` / `economizer_hours` / `annual_free_cooling_kwh` 与 `fan_power_w` / `annual_fan_kwh` 键，`vfed evaluate` 打印免费制冷与风机行

```yaml
envelope:
  economizer_enabled: true      # 制冷模式免费制冷
  economizer_flow_m3h: 800.0    # 2-4 房间体积每小时
  economizer_delta_t_k: 1.0     # 干球死区
  erv_fan_power_w: 150.0        # 参考流量下风机功率
```

## 架构

```
┌─────────────┐     ┌──────────────────────────────────────────────┐
│   天气数据   │────▶│              设计引擎                       │
│  (Open-Meteo)│     │  (vfed/design/engine.py — ODE 积分)         │
└─────────────┘     │                                              │
                    │  ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
                    │  │  物理模型 │ │  设备模型 │ │   植物模型    │ │
                    │  │ 湿空气,  │ │ 空调,    │ │ 蒸腾,        │ │
                    │  │ 围护,    │ │ 除湿,    │ │ Van Henten   │ │
                    │  │ ODE, SHR │ │ LED,     │ │              │ │
                    │  │          │ │ 压缩机    │ │              │ │
                    │  └──────────┘ └──────────┘ └──────────────┘ │
                    └──────────────────┬───────────────────────────┘
                                       │ 逐时负荷曲线
                    ┌──────────────────▼───────────────────────────┐
                    │         PVBES 扫描与优化                     │
                    │  (vfed/design/sweep.py + vfed/pvbes/)         │
                    │  PVSystem → BatterySystem → Tariff → LCOE   │
                    └──────────────────┬───────────────────────────┘
                                       │
                               LCOE 最优设计
```

## 仓库结构

```
vertical-farm-energy-designer/
├── vfed/                    # 核心模拟器代码
│   ├── physics/            # 湿空气热力学、围护传热、ODE 求解器、SHR（显热比）
│   ├── devices/            # 空调、除湿机、LED、压缩机、热滞后
│   ├── pvbes/              # 光伏（单二极管）、电池（Zhao 2024）、电网（分时）、能源系统
│   ├── design/             # 项目配置（YAML）、引擎、预设、扫描
│   ├── weather/            # Open-Meteo 接口、Erbs GHI 分解、POA、地理编码
│   ├── plants/             # 蒸腾（5 种方法）、Van Henten 生长模型
│   ├── agent/              # 评估器（保留 agent-cli 错误码契约）
│   └── cli.py              # CLI 入口：vfed
├── research/               # 论文归档代码与数据（见下）
├── docs/references/       # 参考文献（pvbes-validation 锚点、van-henten 源码）
├── data/weather/           # 预下载城市天气 CSV（51 城 × 2025）
├── tools/                  # 维护工具（download_weather_db.py 刷新 data/weather/）
├── benchmarks/             # 验证基准（BESTEST/ASHRAE 140、生长模型）
├── tests/                  # Pytest 测试套件（含 test_project.yaml 最小夹具）
├── weather_cache/          # 缓存的天气 CSV（自动生成）
├── pyproject.toml          # 项目元数据与依赖
└── README.md
```

## 论文与数据

`research/xiong-pvbes-photoperiod-2026/` 目录包含该论文的归档代码和实验数据。此代码为可复现性而保留，但已不再是活跃代码库 — 当前模拟器位于 `vfed/`。

| 子目录 | 描述 |
|--------|------|
| `research/xiong-pvbes-photoperiod-2026/` | 原始 PV-BES 优化器（基于 EnergyPlus 的负荷生成）。包含论文所用 CLI、优化器、电池模型、天气处理器和验证数据。 |

`research/` 下每个子目录都有自己的 `README.md` 提供详细文档。

## CLI 命令参考

| 命令 | 描述 |
|------|------|
| `vfed design new <name>` | 从预设创建项目 YAML（默认输出 `<name>.yaml`；可选 `--preset 609`、`--city`、`--lat`、`--lon`、`--year`、`--tariff`、`--out`） |
| `vfed design presets` | 列出可用预设 |
| `vfed design cities` | 列出内置城市（预下载 2025 年天气） |
| `vfed design tariffs` | 列出内置电价区域 |
| `vfed design fx` | 显示内置汇率参考快照（每 1 USD 兑项目货币 units；含 CNY/USD/EUR 等，标注快照日期） |
| `vfed validate <project.yaml>` | 校验项目 YAML（不运行仿真） |
| `vfed evaluate <project.yaml> [--cache dir] [--export dir] [--tariff region]` | 对单一配置运行建筑仿真；`--export` 将 `summary.csv` / `timeseries.csv` / `monthly.csv` 写入 `dir` |
| `vfed sweep <project.yaml> [--cache dir] [--out results.csv] [--tariff region]` | 枚举 `space.parameter_ranges`（如光伏面积 × 电池容量）并输出 CSV；未声明 range 时评估单一固定配置 |
| `vfed optimize <project.yaml> [--cache dir] [--grid KEY=SPEC ...] [--pv a1,a2] [--battery b1,b2] [--objective name] [--workers N] [--policy-json JSON] [--out results.csv]` | 平铺建筑参数协同优化 + 嵌套 PV × 电池再调度：每个 `--grid` 组合跑一次仿真，再对 `--pv`/`--battery` 列表做快速内层选型（`SPEC` 形式：`min:max:step`、`v1,v2,...`、`v`）；`--policy-json` 挂载已注册控制策略；zones 与逐分区策略仅限 Python API |

## 配置

所有设计参数都位于 `vfed design new` 生成的单个 YAML 文件中。主要部分：

- **site** — 纬度、经度、年份、时区
- **envelope** — 传热系数、面积、太阳吸收率、透湿率
  - 新增（R28）：**2R2C 墙体热质量网络**，叠加式设计，**默认关闭**：
    `wall_rc_nodes: 0`（默认）保持传统单节点围护结构逐位不变；`wall_rc_nodes: 2`
    增加集总质量节点 `T_m`，经 `g_im`（W/K）与空气节点耦合、经 `g_em`（W/K）与室外耦合，
    热量储存于 `C_mass`（Wh/K）——白天蓄热、夜间放热的回热缓冲，削平空气节点日内摆幅。
    估算：`C_mass = Σ A_i·d_i·ρ_i·c_i / 3600`（Wh/K，计入纯内部蓄热体，如保温层上的
    楼板，其 `g_em` 计 0）；`g_im = Σ A_i/(R_si + d_i/(2k_i))`，`g_em = Σ A_i/R_i,ext`
    （R_si ≈ 0.125 m²K/W）。开启 RC 后，`U_wall_A` 表示**直通通道**（窗户 + 绕过质量节点的
    轻质表面）；HVAC 自动容量按稳态口径 `UA_dc = U_wall_A + g_em·g_im/(g_em+g_im)` 收敛。
    若步长违反前向欧拉稳定域（闭式 λmax 守卫，0.8× 裕量），引擎在构建时即报错并给出
    建议值——稳定域不足时快速失败。
    **何时使用**：日内温度摆幅需要阻尼的重内蓄热房间（混凝土板、砌体墙），或对照
    ASHRAE-140 类自由浮点数据做标定时；轻型预制房间可跳过。逐时 `T_m` 加入 timeseries，
    `summary.wall_rc` 报告年末质量节点温度。
- **hvac** — 额定制冷量、COP 模式（carnot / constant / linear / table）、设定点
- **deh** — 除湿机额定容量、相对湿度设定点、效率模型
- **led** — PPFD、光效、光周期计划
- **transpiration** — 方法（van_henten / daily / per_plant / daily_per_period / per_plant_per_period）。
  直接设定法共用一个参考场景：成熟生菜 ≈ **1.5 L/m²/天 @ 25 株/m²**（文献区间 0.75-2.0 L/m²/天），即默认 45 m² 冠层 **67.5 L/天** 或 **60 mL/株/天**；阶梯默认值采用苗期→成苗 0.5/1.0/2.0 L/m²/天。按你的冠层换算：`daily_water_L = 速率 × led.covered_area`。
  新增：`transpiration.plants_per_m2`（种植密度，株/m²，0-200）——per-plant 方法下当 `plant_count` 为 0 时自动推导 `plant_count = round(plants_per_m2 × led.covered_area)`（25 株/m² × 45 m² = 1125 株），可以直接用密度思考而不用逐株计数。
- **growth** — Van Henten 生长模型参数（`c_rad_phot` 已按生菜标定至商业 PFAL 产量带 30-60 kg 鲜重/m²/年；见"输出结果解读"的产量标定说明）。
  全部系数均为 SI 单位，馈入 `vfed/plants/van_henten.py` 的单状态碳平衡：`c_alpha_beta`（同化物→干物质转化，-）、`c_resp_d`（暗呼吸，1/s，Q10 = 2）、`c_pl_d`（光消光系数，m²/kg）、`c_co2_1/2/3` + `c_Gamma`（光合温度响应与 CO₂ 补偿点，kg/m³）、`initial_dry_weight`（移栽起始生物量，kg/m²——每次收割时 `X_d` 重置到此值）。除非对照自己的收获记录做标定，请保留默认值。
- **pv** — 面板效率、NOCT、倾角、方位角
- **battery** — 容量、C-rate、往返效率、SOC 限制
- **tariff** — 电价：
  - 新格式（推荐）：`hourly_prices`（24 个值，下标=小时 0-23）+ `export_price`。
  - legacy 格式（兼容）：`peak_price` / `normal_price` / `valley_price` + `peak_hours` / `valley_hours`，加载时展开为 24 值。
  - 参考电价：`vfed design tariffs` 列出区域；`vfed design new ... --tariff <region>` 直接载入。
- **space** — 可选扫描参数范围与目标（`lcoe` / `kwh_per_kg_fresh` / `cost_per_kg_fresh`）
- **control** — 建筑策略接线（默认关闭 = legacy 固定日程循环，逐位一致）。YAML 字段仅有 `period_s`：控制周期（`timestep_s` 的整数倍，60–3600 s；默认无 = 每个物理步长）。策略在 Python 侧接入 —— 规格字典 `{"type", "params"}` 加载已注册的 `BuildingPolicy`（内置：`setpoint_offset`；由协同优化 API 消费）；未知类型快速失败。完整 `ZoneAction` / `Observation` / `PolicyContext` 契约见 `vfed/design/control.py` 文档字符串。
- **zones** — 多分区覆盖增量（默认空 = 单房间 legacy 行为）。映射：分区 id → `{section: {field: value}}`，深合并到全局配置之上；section 限于可覆盖子集，每个增量在加载时校验。声明分区后每个分区在自己的合并视图上跑全年仿真；报告新增设施总量、OR 合并标志、分区前缀逐时列与 `summary["zones"]`。分区在 v1 不可扫描。
- **opex / equipment_capital / envelope_capital / pump_capital** — 资本与运营成本输入（capital 模式：`per_watt` × 额定 W，光伏 `per_kwp` × kWp，电池 `per_kwh` × kWh；见 DIY 指南第 4 节）
- **currency / exchange_rate** — 货币设置；见下方[货币模型](#货币模型round-26)

### 货币模型（round 26）

一条规则，无例外：

- **你显式写出的价格 = 项目货币字面值，绝不换算。**
- **未指定（键缺省或写 `null`）= 选用内置 USD 基准默认单价，并按 `exchange_rate` 自动换算成项目货币。**

`exchange_rate` = 每 1 USD 兑多少项目货币单位（如 CNY 填 `7.2`）。由你在 YAML 中手填，保证可复现、离线可用；`vfed design fx` 打印内置参考快照（标注快照日期，仅供参考）。非 USD 货币 + `exchange_rate: 1.0` 表示 1:1 记账（加载时有软警告提醒）。

| 未指定（USD 基准，自动换算） | 显式写出（字面直通，绝不换算） |
|------------------------------|--------------------------------|
| `tariff.hourly_prices` → 平价 0.10/kWh | 你自己的 24 个逐时电价 |
| `tariff.export_price` → 0.05/kWh | 你的上网电价 |
| `opex.labor_cost_per_year` → 30000/年 | 你的人工成本 |
| `opex.misc_opex_per_year` → 5000/年 | 你的杂项成本 |
| `opex.water_cost_per_m3` → 2.0/m³ | 你的水价 |
| `pv.C_pv`（无 `pv.capital` 块）→ 500/kWp | 你的 legacy 单价 |
| `battery.c_energy`（无 `battery.capital` 块）→ 220/kWh | 你的 legacy 单价 |
| `*.capital.rate_per_watt`（per_watt 模式）→ 1.0/W | 你的单价 |

`maintenance_pct` 是资本比例（无量纲），永不换算。示例：`currency: CNY` + `exchange_rate: 7.2` 且省略 `opex` 与 `tariff` 的项目，按 人工 30000 × 7.2 = 216000 元/年、平价电 0.10 × 7.2 = 0.72 元/kWh 运行；若你显式写 `labor_cost_per_year: 216000` 与 `hourly_prices: [...]`，则无论货币标签如何都按这些字面值运行。所有货币输出（LCOE、资本、电网成本）均以项目货币报告；`exchange_rate ≠ 1` 时 `vfed evaluate` 会为 headline LCOE 追加一行 `USD equivalent` 对照。

## 模型适用范围与已知局限

在底层证据薄弱之处，VFED 的物理与作物模型刻意保持简洁。以下边界均附量化数字，便于以恰当的置信度解读结果；另见"输出结果解读"中的产量模型标定说明（生菜标定的 `growth.c_rad_phot`，30-60 kg 鲜重/m²/年 合理性区间）与 Output Glossary（输出术语与警告解释）。

### 作物与生长模型

Van Henten 生物量只响应光照与温度 — 没有水分胁迫耦合：灌溉量变化 2.7 倍，年产量仅移动约 ±0.5%。direct-set 蒸腾方法同样不向生长模型反馈胁迫项。光强响应呈轻微超线性，且没有长光周期惩罚 — 而真实作物在光照超过 17-18 h 后边际递减并出现烧尖（tipburn）。年产量随 `crop_cycle_days` 单调下降，且对生长速率校准敏感 — 引用绝对数值前，请先用自己的收获记录重新标定 `growth.c_rad_phot`（见"输出结果解读"的 30-60 kg 鲜重/m²/年 合理性区间警示与生菜标定说明）。

### 水量参数

`daily_water_L` / `ml_per_plant_day`（及 `_per_period` 变体）代表的是**光期**水量，而非 24 小时总量：模型在夜间仍持续蒸腾，会在名义日水量之上再叠加约 7.5%。请把参数值理解为光期口径，并预期仿真得到的 24 小时总量比它高出这一幅度。

### 天气与光伏（单年）

仿真只用单一年份的天气（默认 2025）— 没有年际波动。光伏出力同样取寿命中值年份：不含组件衰减，也不含逐年差异。

### 天气数据（ERA5）已知偏差

天气来自 Open-Meteo archive API，其 ERA5 再分析在**华东地表辐照上系统性偏高约 +15~25%**（Atmosphere 2026：相对 CMA 160 站日尺度 PBIAS 57.4%、ME +124 W/m²；云与气溶胶消光未被充分表征）。上海 2025 随库数据 GHI ≈ 1570 kWh/m²/yr，对照 NASA POWER 1367、CMA 地面观测带 1250-1300。光伏发电量与比产按同比例继承该偏差（隐含 PR 仍正常，0.78-0.87），因此基于 ERA5 的绝对光伏/电费节省数字应视为偏乐观。两类修正均已内置：`--provider nasa-power` / `site.weather_provider` 换源，`--ghi-scale` / `site.ghi_scale` 施加订正（见「天气数据」节）；当带光伏的运行依赖未订正 ERA5 GHI 得出结论时，`evaluate`/`sweep` 控制台会打印年度 GHI（含来源与订正系数）及本条提示。可通过 `summary.annual_ghi_kwh_m2` 自查年辐照。

### HVAC COP 冬季上限

制热 COP 被 4.5 的硬顶封顶 — 这是工程上限而非物理规律，冬季不加顶的 Carnot 值可超过 17。参数对 (η_II = 0.35, ΔT_cond = 15 K) 不可唯一辨识：多组参数对给出相同的 COP，请把这个顶当作工程包络，而非标定出来的物理结果。

### 热湿数值处理

温度 ODE 携带一项焓流项，按标准负荷计算的口径处理；在真实换气速率下其影响可忽略。湿度积分器以湿空气质量近似（标准做法为干空气质量），影响约 1-2%。

这些边界在此如实声明，并非当作定论接受 — 后续版本可能收紧。

## 输出结果解读

`vfed evaluate` 与 `vfed sweep` 输出同一套经济/能耗 KPI。所有货币值均以项目配置的 `currency` 报告；自 round 26 起，内置 USD 基准**默认**单价按 `exchange_rate` 自动换算成该货币（显式值绝不换算——见[货币模型](#货币模型round-26)），且 `exchange_rate ≠ 1` 时 `vfed evaluate` 会为 headline LCOE 打印 `USD equivalent` 对照行。

> **产量模型标定说明 — 引用绝对 KPI 前必读**：Van Henten 生长系数 `c_rad_phot` 已按 PFAL 生菜标定（P0-3R）：默认 `3.5e-9 kg/J` 将 609 preset 锚定到商业 PFAL 生菜产量带 **30-60 kg 鲜重/m²/年** 的中值附近（约 45 kg/m²/年；30 天茬期、400 µmol/m²/s、800 ppm CO₂），替换此前偏乐观 2-4 倍的文献默认值。推导与交叉校验（量子产额上限、单茬鲜重、整茬光能利用效率）见 `vfed/plants/van_henten.py`。残余不确定性：这是**单参数标定**——与外部设施数据对比 `kwh_per_kg_fresh` / `cost_per_kg_fresh` 前，请先用贵方设施收获记录校验（调整 `growth.c_rad_phot`）；这些 KPI 在 VFED 设计变体之间横向比较仍然有效。

> **默认 OPEX 与货币量级（P1-7）**：若项目 yaml 省略 `opex` 节（或三个价格字段任一未指定），USD 基准默认值将**静默生效**——人工 `30000`/年 + 杂项 `5000`/年 + 水 `2.0`/m³，并按 `exchange_rate` 自动换算（在自带 preset 上约占 LCOE 分子的 72-96%）。因此 summary 始终报告 `opex_labor_per_year` / `opex_misc_per_year` / `annual_om_pct_of_cost`（= `annual_om` ÷（年化资本 + `annual_om` + 净购电成本）），`vfed evaluate` 控制台会打印 OPEX 占比行；当**任一缺省价生效**且 OPEX 占年成本总额超过 50% 时触发一条 WARNING（每次运行至多一条）。请保持量级一致：`opex` 金额、`tariff.hourly_prices` 与所有资本单价都应与 `currency` 声明**同币种**（或者省略它们，直接使用换算后的 USD 基准缺省值）。

### evaluate 输出（核心 KPI）

> **天气来源自证（P2-2）**：`Project:` 下方第一行标明本次评估实际使用的气象数据：`Weather source  : pre-downloaded city file (Shanghai_2025.csv)`、`cache hit (weather_<lat>_<lon>_<year>_...csv)` 或 `live fetch (api.open-meteo.com)`。P1-3b 之后预下载城市文件与 lat/lon 缓存是两种不同口径——对比结果前先看这一行。该行仅打印在控制台（纯 ASCII）：sweep 输出不会重复（百行扫描不刷屏），导出的 CSV / JSON 保持不变。

| KPI | JSON summary 键 / CLI 标签 | 单位 | 定义 |
|---|---|---|---|
| 年总负荷 | `annual_energy_kwh` / Annual load | kWh/年 | 全年建筑耗电量（LED+HVAC+DEH+杂项） |
| 年产量（干重） | `annual_harvest_kg` / Biomass (dry) | kg 干重/年 | Van Henten 模型全年干物质收获量 |
| 年产量（鲜重） | `annual_harvest_fw_kg` | kg 鲜重/年 | 干重 ÷ `dry_matter_fraction` |
| 单位能耗强度 | `specific_energy_kwh_per_kg` / kWh/kg (fresh) | kWh/kg 鲜重 | 每 kg 鲜重作物的耗电量；CLI 另打印 `kwh_per_kg`（干重口径） |
| 干物质占比 | `dry_matter_fraction` | 无量纲 | 干重→鲜重换算系数（默认 0.05） |
| 年耗水量 | `annual_water_m3` | m³/年 | 全年蒸腾耗水 |
| 平准化成本 | `lcoe` | currency/kWh | （年化资本 + 年运营 + 净购电成本）÷ 年负荷。**注意：是"设施全成本每 kWh 负荷"而非经典发电 LCOE**，列名保留兼容 |
| 单位鲜重成本 | `specific_cost_per_kg` / Cost/kg (fresh) | currency/kg 鲜重 | 全成本 ÷ 鲜重产量 |
| 总资本 | `capital_total` | currency | 全系统装机资本（LED+HVAC+DEH+光伏+电池+设备+围护） |
| 年化资本 | `annual_capital` | currency/年 | 按各组件折旧年限 CRF 年化 |
| 年运营成本 | `annual_om` | currency/年 | 维护费（资本×比例）+ 水费 + 人工 + 杂项 |
| 净购电成本 | `annual_grid_cost_net` | currency/年 | 购电费 − 售电收入 |
| 光伏年发电量 | `pv_generation_kwh` | kWh/年 | 年化 PV 发电（按寿命中期年份计，配合 CRF 年化口径） |
| 电网购电量 | `grid_import_kwh` | kWh/年 | 年电网购入 |
| 电网售电量 | `grid_export_kwh` | kWh/年 | 年电网卖出 |
| 电池循环 | `battery_cycles` | 等效满循环/年 | 储能侧吞吐 ÷（2×电池容量）：(`battery_charge_kwh`×η_ch + `battery_discharge_kwh`÷η_dis) ÷ (2×`battery_kwh`)。若按端侧吞吐 (充+放)÷(2×容量) 复算会偏高 1 − 2η/(1+η²) ≈ 0.44%（η=0.91，见下方电池簿记） |
| 光伏自用量 | `pv_self_consumed_kwh` | kWh/年 | PV 直接供给负荷的部分 |
| 光伏自用率 | `pv_self_consumption_rate` | 0–1 | 自用 ÷ 总发电 |
| 电池放电量 | `battery_discharge_kwh` | kWh/年 | 年电池放电 |
| 电池充电量 | `battery_charge_kwh` | kWh/年 | 年电池充电（端侧口径，**已含**年末对账补电 `battery_recon_grid_kwh`） |
| 电池对账电量 | `battery_recon_grid_kwh` | kWh/年 | 年末 SOC 对账跨电网接口的电量（带符号：+ 电网补电计入 `grid_import_kwh`，− 泵出计入 `grid_export_kwh`；见下方电池簿记） |
| 年总辐照 | `annual_ghi_kwh_m2` | kWh/m²/年 | 年累计水平面总辐照（对齐窗口内逐时 `GHI` 求和 ÷ 1000；与 `climate.annual_ghi_kwh_m2` 同值） |
| 电网充电电量 | `grid_charged_kwh` | kWh/年 | 电网侧电池充电（`battery.allow_grid_charging` 的 TOU 套利 + P4-18 年末正补电） |
| PV 自供给 | `pv_self_supply_kwh` | kWh/年 | PV 自用 + 电池放电中来自 PV 充电的份额（比例归因：pv_share = PV 充入电量 ÷ 总充电量；由 `free_energy_kwh` 改名——旧口径把电网充电的放电也计入了 PV 自供给） |
| 电网独立率 | `grid_independence_pct` | % | （1 − 电网购入 ÷ 负荷）× 100；**电网依赖率 = 100 − 该值** |

其余附带输出：`energy_breakdown`（`hvac_pct`/`led_pct`/`deh_pct`/`misc_pct`，分数形式如 0.30=30%）、`monthly`（12 个月聚合）、`timeseries`（逐时列：`load_kw`/`T_z`/`RH_z`/`E_*_Wh` 等）、`typical_daily`（12×24 典型日负荷）、`sizing`（自动选型铭牌值）。仅当项目配置了 `pv`/`battery` 时 `evaluate` 才打印光伏/电网行。若能源系统禁用（`pv_area_m2=0` 且 `battery_kwh=0`），`grid_import_kwh=年负荷`，电费仍按 `grid_import_kwh × tariff` 计价——计入 `annual_grid_cost_net`、`total_electricity_cost`、`lcoe` 与 `specific_cost_per_kg`，与 sweep 路径的 `(0, 0)` 行口径一致——而光伏/电池相关列（`pv_generation_kwh`、`grid_export_kwh`、`battery_*`、`grid_independence_pct` 等）为 0。三个导出 CSV 的逐列语义见下方 **CSV 列字典**。

### sweep 输出（results.csv 列清单）

`vfed sweep --out results.csv` 按目标升序排列（首行即最优）；单点（`parameter_ranges` 为空）输出单行 CSV。列集取决于是否配置/扫描 PV-电池：未配置 PV/BES 时省略末尾 4 列。

| 列名 | 单位 | 含义 |
|---|---|---|
| （扫描参数列） | 视参数而定 | 被扫描的建筑参数轴：`ppfd_target`/`efficacy`/`photoperiod_hours`/`light_start_hour`/`T_light`/`T_dark`/`RH`/`co2_ppm`/`crop_cycle_days` |
| `currency` | — | 所有货币列使用的货币代码（如 USD、CNY） |
| `pv_area` | m² | 光伏面积（扫描轴或项目固定值） |
| `battery_kwh` | kWh | 电池容量（扫描轴或项目固定值） |
| `lcoe` | currency/kWh | 目标 1（默认） |
| `cost_per_kg_fresh` | currency/kg 鲜重 | 目标 2 |
| `kwh_per_kg_fresh` | kWh/kg 鲜重 | 目标 3 |
| `capital_total` / `capital_led` / `capital_hvac` / `capital_deh` / `capital_pv` / `capital_battery` / `capital_equipment` / `capital_envelope` | currency | 全系统资本分解（泵资本计入总额但未单列） |
| `annual_capital` | currency/年 | CRF 年化资本 |
| `annual_om` | currency/年 | 年运营成本 |
| `annual_grid_cost` | currency/年 | 净购电成本 |
| `annual_load_kwh` | kWh/年 | 年负荷 |
| `biomass_kg` | kg 干重/年 | 年干重产量 |
| `annual_pv_generation` | kWh/年 | 光伏年发电 |
| `annual_grid_import` | kWh/年 | 年购电 |
| `annual_grid_export` | kWh/年 | 年售电 |
| `battery_cycles` | 等效满循环/年 | 电池循环 |

所有 `cost*` / `capital*` / `annual_*` 货币列均以项目的 `currency` 计价（见 `currency / exchange_rate`）。

### CSV 列字典

`vfed evaluate --export <dir>` 导出 `summary.csv`、`timeseries.csv`、`monthly.csv` 三个文件。**质量口径：所有产量（harvest）列均为干重（kg DM），仅 `_fw` 后缀列为鲜重换算。** summary 中的 dict 值单元格均为 Python 字面量字典（可用 `ast.literal_eval` 解析），不会出现 numpy repr。removal-limited events / RH clamp / X_d / LCOE 等特殊键的白话解释见下方「输出术语与警告解释（Output Glossary）」。

**RH 合规 / 病害风险（P1-4）：** summary 报告 RH 设定值的实际守持情况。`rh_setpoint_pct` 为目标值（`setpoints.RH`）；`rh_exceed_hours` / `rh_exceed_pct` 统计室内 RH **高于**设定值的小时数（严格 `>`；`rh_exceed_pct` 为占全年 0-1 分数）；`rh_p95_pct` / `rh_max_pct` 给出分布尾部；`rh_disease_risk_hours` 统计室内 RH **达到或超过** `setpoints.rh_disease_risk_threshold` 的小时数（默认 85 % RH — 灰霉病风险带下沿，可在项目 yaml 中配置）。全部指标与 timeseries.csv 导出的逐时 `RH_z` 序列同源，可从 CSV 独立复算；风险小时数 > 0 时发出纯 ASCII `WARNING`。

summary.csv（单行 — 标量 KPI）：

| 列名 | 单位 | 含义 / 口径 |
|---|---|---|
| `annual_energy_kwh` | kWh/年 | 全年建筑耗电（LED+HVAC+DEH+杂项） |
| `annual_led_kwh` / `annual_hvac_kwh` | kWh/年 | LED / HVAC 全年电量（与逐时 `E_led_Wh` / `E_hvac_Wh` 求和一致） |
| `hvac_pct` / `deh_pct` / `led_pct` / `misc_pct` | 分数（0-1） | 各设备占年电量比（`energy_breakdown` 扁平化；0.30 = 30%） |
| `annual_harvest_kg` | kg 干重/年 | 全年干物质收获 — **含**年末在田生物量 |
| `annual_harvest_fw_kg` | kg 鲜重/年 | `annual_harvest_kg` ÷ `dry_matter_fraction` |
| `harvest_final_standing_kg` | kg 干重 | 年末在田生物量（最后一茬未完成部分）。计入 `annual_harvest_kg` 但**不并入任何月份** — `monthly.harvest_kg` 合计 = `annual_harvest_kg` − 该值 |
| `harvest_per_month_avg_kg` | kg 干重 | 月均收割事件产量（仅事件，不含在田） |
| `specific_energy_kwh_per_kg` | kWh/kg **鲜重** | `annual_energy_kwh` ÷ `annual_harvest_fw_kg` — 鲜重口径，列名无 `_fw` 后缀（兼容保留） |
| `specific_cost_per_kg` | currency/kg 鲜重 | （年化资本 + 运营 + 净购电）÷ 鲜重产量 |
| `dry_matter_fraction` | — | 干→鲜换算系数（默认 0.05） |
| `annual_water_m3` | m³/年 | 全年蒸腾耗水 |
| `lcoe` | currency/kWh | （年化资本 + 运营 + 净购电）÷ 年负荷 — 设施全成本口径，非发电 LCOE |
| `capital_total` / `annual_capital` / `annual_om` | currency、currency/年、currency/年 | 总资本 / 按各组件折旧年限 CRF 年化的资本（即折入 `lcoe` 的那个值）/ 年运营 |
| `total_electricity_cost` = `annual_grid_cost_net` | currency/年 | 净电费：Σ(`grid_import` × 逐时电价) − Σ(`grid_export` × `export_price`)。始终计价 — 没有"禁用电价"模式；yaml 无 `tariff` 节时用默认值（平价 0.10/kWh、上网 0.05） |
| `grid_import_kwh` / `grid_export_kwh` / `pv_generation_kwh` | kWh/年 | 年购电 / 售电 / 光伏发电（纯电网运行为 0，此时购电 = 负荷） |
| `battery_cycles` / `battery_discharge_kwh` / `battery_charge_kwh` / `battery_recon_grid_kwh` / `grid_charged_kwh` / `pv_self_consumed_kwh` / `pv_self_consumption_rate` / `pv_self_supply_kwh` / `grid_independence_pct` | 混合 | 电池吞吐与簿记 KPI（见下方**电池簿记**）、光伏自用与自供给、电网独立率（见上方 KPI 表） |
| `annual_ghi_kwh_m2` | kWh/m²/年 | 仿真窗口的年 GHI 总辐照（round 21）：对齐本地自然年内 `Σ GHI ÷ 1000` — 使太阳能资源可直接从 summary.csv 审计 |
| `moisture_clamp_stats` / `temperature_clamp_stats` | dict | 湿度积分器削顶事件（饱和上限 / 零下限）与温度削顶事件 |
| `dehumidifier_performance` | dict | 名义 vs 实际（受室内湿存水限制）除湿量；`removal_limited_*` |
| `deh_smer` | dict | 有效/送达/额定 SMER（kg/kWh，压缩机输入口径，不含风机）；`smer_curve` / `smer_map` 标志标明生效的空气侧修正；`deh_comp_energy_kwh` 不含风机，`deh_total_energy_kwh` 含风机 |
| `hvac_upgrades` | dict | R34 HVAC 升级开关与计量：`cop_soft_cap` / `defrost` 模式、`defrost_events`、`defrost_energy_kwh`、`crankcase_energy_kwh`（默认全关路径计量恒为 0） |
| `full_load_diagnostics` | dict | 各设备满载运行的小时数/占比/最长连续时长 + 告警阈值 |
| `rh_setpoint_pct` / `rh_exceed_hours` / `rh_exceed_pct` | % / h / 分数（0-1） | RH 目标与控制偏差：室内 RH **高于**设定值（严格 `>`）的小时数及其占全年比例（见上方 RH 合规说明） |
| `rh_p95_pct` / `rh_max_pct` / `rh_disease_risk_hours` | % / % / h | 室内 RH 第 95 百分位与最大值；**达到或超过** `setpoints.rh_disease_risk_threshold` 的小时数（灰霉病风险带，默认 85 % RH，yaml 可配置） |

timeseries.csv（8760 行逐时数据）：

**时间轴口径（P1-3b）：** 仿真窗口为**本地自然年** — 第 0 小时 = 本地 1/1 00:00，月度桶为自然月（2025 年 1 月 = 744 h）。`timestamp` 列为 ISO8601 **本地墙钟**时间（naive，不带 UTC 偏移）。摄取守卫对每个预下载城市文件做对齐检查（首行 = `{year}-01-01 00:00`、8760/8784 行、严格单调）；不满足的文件在打一条可 grep 的 ASCII `WARNING`（含文件名与实际首行时间戳）后**原样沿用 — 绝不插值造数**。旧旋转窗文件（首行为本地 1/1 08:00、尾部回卷到次年 1/1）的值本就是本地墙钟，`+00:00` 后缀是误导性遗留标签：读取时会剥掉该标签，旋转窗由守卫告警（文件里物理上不存在本地 1/1 00:00-07:00 这 8 小时，1 月桶混入次年 1/1 的 8 h，约合年电量的 +0.6%）。此类文件应从 Open-Meteo 重新生成对齐窗。

| 列名 | 单位 | 含义 |
|---|---|---|
| `hour_of_year` | 0-8759 | 仿真步序号 |
| `timestamp` | ISO8601（本地墙钟） | 每小时一条 `YYYY-MM-DDTHH:MM:SS`，8760 个严格单调、无重复的时间戳，从 `{year}-01-01T00:00:00` 起 |
| `price` | currency/kWh | 该小时适用的电价（`tariff.hourly_prices[hour_of_day]`）— 使 CSV 中每个 `electricity_cost` 格子都可独立复算 |
| `month` / `day` / `hour_of_day` | — | 标签取自天气文件（对齐的本地自然年，见上方时间轴说明） |
| `T_z` / `RH_z` | °C / % | 室内温度 / 相对湿度 |
| `T_ext` / `RH_ext` | °C / % | 室外温度 / 相对湿度 |
| `GHI` | W/m² | 水平面总辐照 |
| `load_kw` | kW | 建筑电功率（1 小时步长：kW = kWh/h） |
| `E_hvac_Wh` / `E_deh_Wh` / `E_led_Wh` / `E_misc_Wh` | Wh | 各设备逐时电量（misc = `equipment_power_w`） |
| `X_d` | kg 干重/m² | 在田干物质密度：**锯齿态状态变量，每次收割重置为 `growth.initial_dry_weight`，非累积量** |

monthly.csv（12 行，`month` 为 1-12 不含年份 — 每个桶即天气年的一个自然月，见上方时间轴说明）：

| 列名 | 单位 | 含义 / 口径 |
|---|---|---|
| `energy_kwh__total` / `__hvac` / `__deh` / `__led` / `__misc` | kWh | 各设备月度电量（12 月合计 = 年值） |
| `avg_T_z` / `avg_RH_z` | °C / % | 月均室内状态 |
| `harvest_kg` | kg 干重 | **仅收割事件**（干重）。合计 = `annual_harvest_kg` − `harvest_final_standing_kg` |
| `harvest_fw_kg` | kg 鲜重 | 鲜重换算：`harvest_kg` ÷ `dry_matter_fraction` |
| `water_m3` | m³ | 月度蒸腾耗水（合计 = `annual_water_m3`） |
| `rh_exceed_hours` | h | 月度室内 RH 高于设定值的小时数（12 月合计 = `summary.rh_exceed_hours`） |
| `grid_import_kwh` | kWh | 月度购电（纯电网运行 = `energy_kwh__total`） |
| `electricity_cost` | currency | 月度净电费：Σ(`grid_import` × 逐时电价) − Σ(`grid_export` × `export_price`)；12 个月合计与 `annual_grid_cost_net` 闭合（差 < 0.01）。始终计价（见上方电价说明） |
| `pv_generation_kwh` / `grid_export_kwh` / `battery_net_kwh` | kWh | 仅 PV/电池启用时输出：月度光伏发电 / 售电 / 电池净电量（放电 − 充电） |

### 电池簿记：年末 SOC 对账与吞吐恒等式

电池调度从 `soc0`（默认 0.5）起步，但年末不保证回到该值，年能量平衡因此需要一笔对账分录才能精确闭合。以下三条规则使所有电池导出量都可以只凭 `summary.csv` 审计：

1. **年末 SOC 对账（P4-18）。** 最后一个时步把 SOC 恢复到周期边界（`soc0` 并夹到 [soc_min, soc_max]）。若年末低于目标（如电池被抽到 `soc_min`），差额 `容量 × (soc0 − soc_end)` 由**电网补足**：端侧电量 `容量 × (soc0 − soc_end) ÷ η_ch` 同时计入最后一小时的 `grid_import` 与 `battery_charge` — **进 import、不进 load**。若年末高于目标，多余电量泵出并计入 `grid_export` / `battery_discharge`。该带符号电量导出为 `battery_recon_grid_kwh`（+ = 购电补电，− = 泵出售电）。
   - 年平衡因此在**含充电项**时精确闭合：`光伏发电 + 电网购入 + 电池放电 = 负荷 + 电池充电 + 电网售出`（精确）。
   - 部分审计使用的免充电项检验 `电网购入 + 电池放电 + 光伏自用 − 负荷` 残差恰为 `battery_recon_grid_kwh` — 那就是对账补电，不是能量凭空消失。
2. **`battery_cycles` 按储能侧吞吐计。** 公式 `(充电 × η_ch + 放电 ÷ η_dis) ÷ (2 × 容量)` — 两段都折算成进出电芯的电量。若按端侧吞吐 `(充电 + 放电) ÷ (2 × 容量)` 复算，结果会偏高 `1 − 2η/(1+η²)` ≈ **0.443%**（默认 η_ch = η_dis = 0.91）— 这是定义口径差，不是误差。
3. **实测往返效率恒等式。** `battery_discharge_kwh ÷ battery_charge_kwh = η_ch × η_dis`（默认 0.8281）精确成立，因为 `battery_charge_kwh` 已含对账补电。若只用光伏列推充电分母（`pv_generation − pv_self_consumed − grid_export`），必须再加上 `battery_recon_grid_kwh` 才是完整分母 — 漏掉它正是"实测 RTE 0.8303 而非 0.8281"的成因。

纯电网运行（或 `battery_kwh = 0`）时三个电池簿记键均为 0。

### 输出术语与警告解释（Output Glossary）

summary 中最常被问到的输出/警告键的白话解释：

- **removal-limited events** — `dehumidifier_performance.removal_limited_events` / `removal_limited_water_kg`。DEH / HVAC 盘管被要求冷凝的湿分超过房间实际水汽存量的子步。引擎每个子步把名义除湿量钳制到当前室内水汽库存，事件数即被钳制的子步数，`removal_limited_water_kg` 为未能移除的水量（名义 − 实际）。计数大说明除湿配置超出房间可供给的水汽 — 请检查 DEH 选型 / RH 设定值，不要按铭牌容量外推。

- **RH clamp** — `moisture_clamp_stats`。湿度积分器每个子步把室内绝对湿度钳制到物理边界 [0, W_sat(T)]：
  - `sat_clip_events` / `sat_clip_water_kg` — 在饱和上限处被冷凝的水汽（否则 RH 会超过 100 %）；该水的潜热已加回房间热平衡。
  - `floor_clip_events` / `floor_clip_water_kg` — 被"除湿"到零下限以下的水（设备试图把房间干燥到 0 kg/kg — 幻影冷凝）；对应的幻影冷凝热已从热平衡中扣除。
  
  偶发事件属正常数值簿记；水量很大说明湿平衡被强行推出物理边界（DEH 选型不足、设定值不当）。

- **X_d** — timeseries.csv 的 `X_d` 列：在田干物质密度（kg 干重/m²）。它是**锯齿形状态变量**：随茬期增长，每次收割重置为 `growth.initial_dry_weight` — 不是累积产量计数器。年产量看 `annual_harvest_kg`。

- **LCOE** — `lcoe` 是设施全成本每 kWh 负荷：`(annual_capital + annual_om + annual_grid_cost_net) ÷ annual_load_kwh`。玩具算例（货币任意）：`capital_total` 12,000 按 10 年、6 % 折现 → CRF ≈ 0.136 → `annual_capital` ≈ 1,630；`annual_om` = 600；`annual_grid_cost_net` = 1,770 → 年全成本 4,000；年负荷 10,000 kWh → **lcoe = 0.40 currency/kWh**。

## 故障排除

第一道防线是 `vfed validate <project.yaml>`：不跑仿真即可校验 YAML、`timestep_s`、`space.objective` 与扫描参数范围。同一套配置检查——包括下文硬限表——在**所有三个入口**（`validate` / `evaluate` / `sweep`）的配置加载阶段统一生效，越界值会在任何仿真开始前以 `[ERROR E001]` 快速失败。

### 错误码速查

| 错误码 | 含义 | 常见触发 | 解决办法 |
|---|---|---|---|
| **E001** | 配置错误 | 文件缺失、YAML 损坏/未知字段/越界；标量字段超出 `HARD_LIMITS`；`--tariff` 地区币种与项目不一致；`parameter_ranges` 非法（未知参数名、非 `[min,max,step]` 三元组、步数非整数、超出硬限）——由 `validate` 报出，`sweep` 入口的范围违规报 **E101** | `vfed design new <name> --preset 609` 重新生成，`vfed validate <yaml>` 定位 |
| **E003** | 天气获取失败 | 无网络、无缓存、缺 `requests` 包 | 见下文"天气离线"三种解法 |
| **E101** | 仿真失败 | 引擎/能系统异常（timestep 非法、天气数据含 NaN、能系统评估抛错）；经 `sweep` 入口触发的 `parameter_ranges` 违规（`validate` 对同一违规报 E001） | 读完整 stderr 报错；`vfed validate`；检查 `timestep_s`；核对天气数据完整性 |
| **E103** | 零负荷 | 年负荷 ≤ 0 | 检查 LED 功率（`auto_deduce` 下 = `ppfd_target`×`covered_area`÷`efficacy`）、`equipment_power_w`、`setpoints` |

### 常见问题与解决

1. **`timestep_s` 必须整除 3600**。校验规则：`sub=max(1,round(3600/dt))` 且 `|sub·dt−3600|≤1`。合法值如 600、900、1200、1800、3600。`vfed validate` 与 `vfed evaluate` 都会报错（"does not evenly divide 3600s"）。

2. **配置值超出 `HARD_LIMITS`（配置加载即报 E001）**。硬限表已迁移至 `vfed/design/project.py`，在**三个入口**（`validate` / `evaluate` / `sweep`）统一生效：下表每个标量配置字段在 YAML 加载时即被检查；扫描范围 `[min,max,step]` 额外要求整体落在带内且 `(max−min)/step` 为整数。越界报错包含字段路径、实际值与合法区间——例如 `led.ppfd_target: 9999` 会在仿真前被拒绝，而不是跑出一个无意义的结果：

   | 参数 | 硬限 | 参数 | 硬限 |
   |---|---|---|---|
   | `ppfd_target` | 50–500 µmol/m²/s | `T_dark` | 10–28 °C |
   | `efficacy` | 1.5–4.0 µmol/J | `RH` | 40–90 % |
   | `photoperiod_hours` | 0–24 h/天 | `co2_ppm` | 300–2000 ppm |
   | `light_start_hour` | 0–23 h | `crop_cycle_days` | 15–60 天 |
   | `T_light` | 15–30 °C | `pv_area`（`pv_area_m2`） | 0–1000 m² |
   | | | `battery`（`battery_kwh`） | 0–500 kWh |

   表中键名为 `space.parameter_ranges` 的参数名；对应的标量 YAML 字段为 `led.*` / `setpoints.*` 以及顶层 `pv_area_m2` / `battery_kwh`。

3. **天气离线（E003）的三种解法**：
   - **联网重试**：联网环境重跑即可，成功后会写入 `weather_cache/` 供后续离线复用；
   - **缓存/预取**：联网环境先执行一次 `vfed evaluate <yaml> --cache weather_cache` 填充缓存；旧格式缓存会自动回退复用（见第 7 条的一行通知）；
   - **离线 CSV**：手动放置缓存 CSV 到 `weather_cache/`（文件名含 lat/lon/year，tilt-aware 键含 tilt/azimuth/tz）。浏览器版则在联网构建时通过 `bundle.py` 内嵌。

4. **E103 零负荷**：多为 LED 功率推导为 0（`auto_deduce` 且 `ppfd_target`/`covered_area`/`efficacy` 配置缺失）或 `equipment_power_w=0`。用 `vfed validate` + 检查上述字段。

5. **LCOE 口径**：`lcoe` 列是设施全成本/每 kWh 负荷，跨项目比较时注意各项目 `currency` 可能不同。

6. **电价币种不一致（E001）**。tariff 库每个地区都带币种标注（`vfed design tariffs` 可查）。`vfed evaluate/sweep --tariff <地区>` 在地区币种与项目 `currency` 不一致时快速失败——例如把 RMB 计价的 `Beijing` 灌进 `currency: USD` 的项目，旧版会产出标签失真约 7 倍的 LCOE。两条出路自行选择：改项目 YAML 的 `currency:`（随后自行核对 `opex`/capital 价格与 `exchange_rate` 是否同币——VFED 绝不换算或改写**显式值**；只有未指定的价格才会取用按汇率换算后的 USD 基准缺省值，见[货币模型](#货币模型round-26)），或换用与项目同币种的地区。用户自带的 `--tariff` YAML 文件一律视为项目自身币种，不做检查。`vfed design new --tariff <地区>` 是新建场景：新项目 `currency` 自动设为该地区币种（创建回显中明示）。

7. **旧格式天气缓存通知（每次运行至多一条）**。早于 tilt-aware 缓存键的缓存 CSV（`weather_<lat>_<lon>_<year>.csv`，文件名不含 tilt/azimuth/时区）不携带面板几何信息，读取时会从 GHI 重算 `poa_radiation`，并打印一条 ASCII 通知（含缓存文件名）。这是预期行为而非错误：仿真始终按项目请求的几何计算。要永久消除：删除该文件（如 `weather_cache/weather_31.230_121.470_2025.csv`）后联网重跑一次，即可重新取回带几何键的新缓存。sweep 全程只打印一条，不会逐行刷屏。

## 贡献

1. Fork 仓库
2. 创建分支：`git checkout -b feature/my-feature`
3. 进行修改并添加测试
4. 运行测试：`pytest`
5. 提交 Pull Request

## 许可证

本项目基于 MIT 许可证 — 详见 [LICENSE](LICENSE)。

## 引用

如果您在研究中使用了 VFED，请引用：

**论文：**
```bibtex
@article{xiong2026photovoltaic,
  title={Photovoltaic-battery integration strategy in plant factories with artificial lighting},
  author={Xiong, Tianzheng and Cai, Wenyi and Hu, Yue and Song, Mingxuan and Qian, Tao and Bao, Hua},
  journal={Energy and Buildings},
  volume={361},
  pages={117462},
  year={2026},
  publisher={Elsevier},
  doi={10.1016/j.enbuild.2026.117462}
}
```

**软件：**
```bibtex
@software{vertical-farm-energy-designer,
  title = {Vertical Farm Energy Designer (VFED)},
  author = {Thomas XIONG},
  url = {https://github.com/ThomasXIONG151215/vertical-farm-energy-designer},
  year = {2026}
}
```

## 支持

- **Issues**: https://github.com/ThomasXIONG151215/vertical-farm-energy-designer/issues
- **Discussions**: https://github.com/ThomasXIONG151215/vertical-farm-energy-designer/discussions
