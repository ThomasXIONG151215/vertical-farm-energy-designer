# DESIGN.md · VFED 组会过稿（单区主线）

场景：学术风（学术深绿板）· 组会过稿 / 科学讨论 · 受众为课题组同行（熟悉热湿传递与能源系统，关注公式形式、参数取值与实现口径）。
基调：可信、证据驱动、公式与符号规范一致；不做营销版式，不堆装饰。
页数：封面 1 页 + 正文 32 页（与大纲 P1–P6 逐一对应）。

## ① 画布与安全区

- 画布 1280×720；padding 上下左右 60 → 内容区 1160×600（y 60–660）
- 纵向分区：页眉 y 60–82 / 主标题 y 88–126 / 母题细线 y 134 / 内容区 y 148–624 / 页脚 y 640–660
- 内容区高 476（满足 ≥476）；内容块底边到 y=670 的空白 ≤ 46

## ② 配色（学术深绿）

| 角色 | 值 | 用途 |
|---|---|---|
| 主色 | `#1F6E4E` | 页眉章节标签、编号块、结论条、焦点强调 |
| 深色 | `#124B36` | 公式色、深色结论条底、关键卡底 |
| 中色 | `#4C9C7A` | 第二系列、描边、箭头、进度 |
| 浅色 | `#F0F7F3` / `#E9F3EE` | 卡片底、表头浅底 |
| 警示 | `#D9534F` | 口径冲突 / 已知简化 / 风险，单页 ≤1 处 |
| 数据黄 | `#FFC107` | 关键数字高亮，单页 ≤1 处 |
| 文本 | `#1A2420` / `#4A5A54` / `#8B9C96` | 主 / 副 / 辅助 |
| 线框 | `#D6E0DB` / `#E5EBE8` | 描边、表格线 |
| 背景 | `#FFFFFF` / `#F7FAF8` | 页面底 / 次级底 |

金色 0；不用渐变底、不用深色满版卡（结论条允许 1 处深色实底）。

## ③ 字体系统

- 中文：`方正雅意黑 GB18030L2 R`（需要粗体时 fontWeight 700 自动取 B）
- 西文：`Arial`
- 公式：Math 组件（LaTeX → SVG），颜色 `#124B36`，关键式用 `#1F6E4E`
- 阶梯：封面主标 66 / 页面主标 32 / 章节大数字 96 / 巨型数字 88 / 卡内标题 24 / 正文 22 / 表格 18–20 / 注解·页脚 15–16
- 页内文字样式组合 ≤4 种

## ④ 视觉母题

- 主标题下 1 条贯通 1px 细线（`#D6E0DB`），只落主标题一处
- 页眉左侧恒定字号 15 的运行头「VFED 组会过稿 · 单区主线」，右侧为章节标签「P3 · 设备模型 devices/」
- 页脚左侧代码锚点（15px 辅助灰），右侧页码「13 / 32」；全篇位置固定

## ⑤ 公式与符号纪律

- 所有展示式一律用 Math（LaTeX），符号按大纲口径：`T`/`W`/`p`/`Q`/`M`/`E`/`X_d`/`φ`/`η` 等，下标 `_z` `_ext` `_sp` `_stc`；单位跟公式右端或注解行
- 每个公式块固定三件套：编号（F1/G1/H1…）+ 中文名 + 公式 + 单位/行号；与大纲编号逐字一致
- 出处只写大纲已核实的署名（ASHRAE、Van Henten 2003、Keil 2016、McCree 1972、DOE/E+ 等），未署名经验式标「未署名」
- 代码锚点行号以大纲 2026-12-14 复核值为准

## ⑥ 版式分配（避免相邻页同版式）

- 架构/流程：Box 卡片 + 箭头串（S1/F1）
- 公式密集页：公式行列表（2 列或单列）+ 右侧解读卡
- 参数页：表格（D10）+ 结论条（C2）
- 对照页：左右同维对读（S3）
- 关键机理页：主图/主链 ≥50% + 洞察注释（D2/C7）

## ⑦ 页面清单

| # | 标题 | type | role | layout | 核心内容 |
|---|---|---|---|---|---|
| 01 | VFED：植物工厂光—热—湿—能耦合设计器 | cover | hero | 论文式封面 | 主标 / 英文长 title / 汇报人 / 2026-12-14 |
| 02 | 三层架构：域层永不反向依赖设计层 | content | supporting | 分层架构（左侧三层块 + 右侧规则） | Layer3/2/1 + calibration/research + test_architecture 强制 |
| 03 | 数据流主线：一次 YAML 到一张 LCOE 表 | content | supporting | 横向流程链 5 节点 | project.yaml → DesignProject → run 8760 → SimulationResult → sweep×PVBES → LCOE |
| 04 | 模型关联：一个房间状态闭环 | content | hero | 三栏耦合环 + 两条反馈链 | 天气/LED/HVAC/DEH/蒸腾→RoomODE(dT,dW) + 生长反馈 + 选型依赖链 |
| 05 | 参数全景：15 个模型 + 4 个全局设定点 | content | supporting | 左表格 15 行 + 右设定点卡 | 模型/文件/核心参数/详页 + T_light/RH/co2/crop_cycle |
| 06 | 参数机制：HARD_LIMITS 是唯一真源 | content | supporting | 左 3 条机制 + 右预设对照表 | 硬限校验 / None 哨兵 / 27 白名单 / 三预设 |
| 07 | 符号与单位约定：先立规矩再逐模型 | content | supporting | 左符号表 + 右约定条 | 符号/单位/下标/3600/3.6e6/V_m 摩尔体积 |
| 08 | 湿空气：10 条公式构成热平衡口径 | content | supporting | 2×5 公式行 + 底部守卫 | F1–F10 + 冰相/Newton/署名 |
| 09 | 围护：集总 UA、渗风、ERV 与 FD 加层 | content | supporting | 左公式列 + 右三卡 | G1–G6/G11 + U_wall_A 20/125.3 + ε 带 |
| 10 | 房间 ODE：前向 Euler + 饱和帽 | content | supporting | 左 3 式 + 右钳位机制卡 | H1–H4 + 顺序欧拉误差 + 钳位不静默 |
| 11 | 显热比 SHR：BF-ADP 与自凝结截止 | content | supporting | 左盘管示意 + 右 5 式 | I1–I5 + BF 0.15 + 0.5°C 平滑 |
| 12 | HVAC COP：四种模式与物理上限 | content | supporting | 四模式对照表 + 底部推论 | carnot/constant/linear/table + lift 5K + 软顶棚 |
| 13 | HVAC 控制：滞环状态机 + 选型闭环 | content | supporting | 左滞环示意 + 右控制/选型 | deadband 1.0 / min_on 180s / size_hvac 1.2 |
| 14 | 除湿机：五式运行时链与能量自洽 | content | hero | 纵向五步链（主图）+ 右解读 | P_full→m_DH→SMER_eff→P_comp→Q_DH + SMER_speed |
| 15 | LED：电功率→PAR→显热 | content | supporting | 左功率链 + 右光谱系数表 | Q_LED=heat_fraction·P + ppfd 推算 + 4 光谱 |
| 16 | 压缩机状态机与一阶滞后精确解 | content | supporting | 左状态机 + 右指数解 | m=clamp(...) + exp(-dt/τ) + 三设备 τ 表 |
| 17 | CO₂ 补施：迟滞+滞后链（默认关闭） | content | supporting | 三步链 + 摩尔体积式 | band 50ppm / cap 200 g/h / τ 30s / 1.465 |
| 18 | 蒸腾：五方法、峰值选型与暗期保留 | content | supporting | 上模型式 + 下 4 分支条 | E=k·X_d·VPD·A·light·stage + 峰值/均值 2× |
| 19 | 一状态生长：φ 双限制与重标定 | content | hero | 左 4 式 + 右标定证据 | φ_phot/f(T)/resp/dX_d + 3.5e-9→45.3 kg/m²/yr |
| 20 | 三状态生长：X_d、C_buf、LAI 与 ε₀ 迁移 | content | supporting | 左 3 式 + 右警示卡 | BJAAF + ε_0 17e-9→7.3e-9（+88%） |
| 21 | 光伏：单二极管 MPP 简化链 | content | supporting | 左 5 式 + 右系数说明 | NOCT / I_mp / k_v / p_temp / P_AC + gamma_pmp |
| 22 | 电池：SOC、C-rate 与 Keil 老化 | content | supporting | 左 4 式 + 右策略卡 | SOC 充放 / p_crate_cap / SOH + TOU 判据 |
| 23 | 电价与组件库：TOU 与五条技术线 | content | supporting | 左三段式电费 + 右组件表 | 24 元 TOU / export / 5 modules |
| 24 | 调度与权威 LCOE：口径声明先行 | content | hero | 上调度五步 + 下 LCOE 式 | CRF + 分式 + 非经典发电 LCOE |
| 25 | 启动流程：run() 的四个关键决定 | content | supporting | 纵向流程 + 右侧要点 | 分流 / 天气双视图 / dt 网格 / lazy import |
| 26 | 构建顺序 = 依赖注入方向 | content | supporting | 横向 7 节点链 + 两个细节 | Envelope→LED→COP→蒸腾→DEH→HVAC→ODE→CO2 |
| 27 | 单小时步进：12 个子步的固定顺序 | content | hero | 3×4 步骤矩阵 | 天气→tick→LED→HVAC→DEH→蒸腾→CO₂→围护→封顶→ODE→功率→汇总 |
| 28 | timestep 与数值稳定性：fail-fast | content | supporting | 左稳定性判据式 + 右三档处置 | Euler / dt≤2/|λ| / Cardano / FD 隐式 / tick 整除 |
| 29 | 守恒检查点：10 条闭合关系 | content | hero | 10 行检查表 + 结论条 | 幻影凝结热 / 钳位重积分 / 渗风潜热 / 顺序一致性 |
| 30 | 报告层：聚合顺序与口径同构 | content | supporting | 左聚合四步 + 右 quick-eval | build_report / 四键闭合 / import sweep 三函数 |
| 31 | SimulationResult：一次仿真的自包含数据包 | content | supporting | 包结构矩阵 + 兼容层说明 | summary/timeseries/sizing/_raw + v1.0 schema |
| 32 | sweep 两阶段：外层重建、内层复算 | content | supporting | 双层流程 + 每格产出 | product 组合 + PV×BES 网格 + NPV/IRR 二分 |
| 33 | optimize：候选评估与稳定排序 | content | supporting | 纵向候选链 + 错误码表 | evaluate_candidate / 网格 / kind=stable / E00x |

（页序：封面为 01，正文 02–33 对应大纲页 1–32。）
