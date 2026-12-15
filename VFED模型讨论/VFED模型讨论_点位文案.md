# VFED模型讨论 · 点位文案

本文件是 `VFED模型讨论_v3.pptx` 的全部文字来源。改文字只改这里，版式、公式渲染与位置都由生成脚本按点位重新排版。

## 改法

1. `## P数字 标题` 是页面，标题文字就是该页大标题，改动后封面目录与过渡页列表会同步更新。
2. `### 点位号` 是点位，例如 `P13.TAKE`。点位号不要改，只改它下面紧跟着的内容。
3. 普通段落一段写一行（长段落不用手动折行；空行分隔两个段落）。
4. 含公式的点位里，行内符号写成 `$...$`，独立公式写在 `### P13.F1` 下面并保留 `$$` 包裹。
5. 表格点位保留 Markdown 管道表，第一行是表头，分隔行 `|---|---|` 不要删。
6. 改完保存，运行 `py build/build_deck.py`（或双击 `生成演示文稿.cmd`）重新生成 pptx。

点位后缀含义：`TAKE` 一句话结论 · `TABLE` 中部表格 · `STATEMENT` 核心陈述 · `F1…Fn` 第 n 条显示公式 · `PARAMS` 参数含义表 · `RANGES` 参数取值范围 · `LOGIC` 公式逻辑与来源。

---

## COVER

### COVER.EYEBROW
Vertical Farm Energy Designer（VFED）

### COVER.TITLE
VFED 物理模型与协同仿真

### COVER.SUBTITLE
植物工厂 作物 环境 能源 耦合模型讨论

### COVER.DATE
讨论稿 v3  2026 年 12 月

## S1 第一部分

### S1.NAME
系统组成与物理边界

### S1.DESC
植物工厂单区模型拆分为建筑围护结构、环境调控设备、作物生理与光伏储能电网四个子系统。五项输出指标把全年仿真结果归一化为可比较的物理量与经济量。

## P1 系统组成与物理边界

### P1.TAKE
VFED 把单区植物工厂拆分为建筑围护结构、环境调控设备、作物生理与光伏储能电网四个子系统，各子系统通过栽培室温度与含湿量耦合。

### P1.TABLE
| 子系统 | 物理对象 | 核心状态或输出变量 | 边界简化说明 |
|---|---|---|---|
| 建筑与环境热湿 | 栽培室空气、建筑围护结构、室内蓄热体 | 栽培室温度 $T_z$、含湿量 $W_z$、围护结构传热量 $Q_{\text{wall}}$ | 单区均匀混合假设，忽略气流分层 |
| 环境调控设备 | LED 照明、暖通空调（HVAC）、除湿机、能量回收通风装置（ERV） | LED 照明电耗与发热、制冷除湿出力、总用电负荷 | 忽略除霜与水侧管网输配损耗 |
| 作物生理 | 多层栽培架叶菜冠层 | 作物蒸腾速率 $E_{\text{trans}}$、单位面积干重 $X_d$、年收获鲜重 $Y_{\text{fresh}}$ | 叶片温度近似等于栽培室空气温度 |
| 光伏储能电网 | 光伏阵列、电池储能、外部电网 | 光伏交流发电功率、电池荷电状态（SOC）、净购电量 | 逐时功率平衡，忽略秒级电能质量暂态 |

### P1.STATEMENT
植物工厂（PFAL）单区模型将栽培室视作均匀混合的控制体，同时求解栽培室温度与含湿量。模型将建筑围护结构与栽培室空气、环境调控设备、作物生理与光伏储能电网四个子系统耦合为闭环。栽培室默认采用无窗密闭设计。太阳辐射透射得热在默认模型中取零，栽培室二氧化碳浓度按设定值保持恒定。

## P2 核心评价指标与仿真输出

### P2.TAKE
仿真输出归结为年收获鲜重、峰值用电功率、单位产量能耗、单位用电成本与单位产量成本五项指标。

### P2.TABLE
| 评价维度 | 指标名称 | 符号与单位 | 物理与经济含义 |
|---|---|---|---|
| 作物产出 | 年收获鲜重 | $Y_{\text{fresh}}$ ($\text{kg/yr}$) | 栽培室全年按生长周期累计收获的鲜重 |
| 电力需求 | 峰值用电功率 | $P_{\text{peak,load}}$ ($\text{kW}$) | 全年逐时总用电负荷的最大值，决定配电容量与需量电费 |
| 能源效率 | 单位产量能耗 | $\text{SEC}$ ($\text{kWh/kg}$) | 生产单位鲜重消耗的植物工厂总电能，其倒数对应能量利用效率（EUE） |
| 供能成本 | 单位用电成本 | $c_{\text{elec}}$ ($\text{USD/kWh}$) | 年化总成本除以全年总用电量 |
| 综合经济 | 单位产量成本 | $c_{\text{yield}}$ ($\text{USD/kg}$) | 年化总成本除以年收获鲜重 |

### P2.STATEMENT
植物工厂协同仿真同步评估作物产出、环境调控能耗与供能经济性。模型在全年仿真中输出逐时用电负荷与年收获鲜重，再结合光伏阵列、电池储能与分时电价核算年化总成本。评价指标包括年收获鲜重、峰值用电功率、单位产量能耗、单位用电成本与单位产量成本五项。

## S2 第二部分

### S2.NAME
系统输入参数

### S2.DESC
外部气象与分时电价、建筑围护结构、环境调控设备、作物生理与供能配置构成全部输入。每个参数在物理公式中对应唯一符号并给出工程取值范围。

## P3 气象与建筑输入参数

### P3.TAKE
外部输入由逐时气象、分时电价与建筑围护结构参数三组构成，逐时气象与分时电价在单小时内保持恒定并传入物理步长。

### P3.TABLE
| 参数组 | 物理参数 | 符号 | 单位 | 典型工程范围 |
|---|---|---|---|---|
| 外部气象 | 室外干球温度、相对湿度 | $T_{\text{ext}},\;\text{RH}_{\text{ext}}$ | $^\circ\text{C},\;\%$ | 依项目所在地全年逐时气象数据 |
| 外部气象 | 水平面总太阳辐射、大气压 | $G,\;P_{\text{atm}}$ | $\text{W/m}^2,\;\text{kPa}$ | $0$ 至 $1200\;\text{W/m}^2$，$95$ 至 $103\;\text{kPa}$ |
| 外部电价 | 分时电价、上网电价、需量电价 | $p_h,\;p_{\text{exp}},\;c_{\text{dem}}$ | $\text{USD/kWh},\;\text{USD/(kW}\cdot\text{月)}$ | 依当地工商业三段分时电价结构 |
| 栽培室几何 | 栽培室容积、冠层面积 | $V,\;A_{\text{canopy}}$ | $\text{m}^3,\;\text{m}^2$ | $100$ 至 $5000\;\text{m}^3$，多层冠层面积约为占地 3 至 8 倍 |
| 建筑围护结构 | 综合传热系数、多层墙体物性、换气次数 | $UA,\;(d_i,k_i,\rho_i,c_i),\;\text{ACH}$ | $\text{W/K},\;\text{h}^{-1}$ | 植物工厂换气次数取 $0.01$ 至 $0.10\;\text{h}^{-1}$ |
| 室内蓄热 | 栽培室等效热容、附加室内蓄热体热容 | $C_z,\;C_m$ | $\text{J/K}$ | 空气热容的 2 至 4 倍（含栽培架与营养液） |

### P3.STATEMENT
模型输入参数共四组，外部边界与建筑围护结构构成前两组。逐时气象序列驱动建筑围护结构传热、渗风湿负荷、HVAC 室外冷凝温度与光伏阵列发电。栽培室容积、建筑围护结构热工参数与等效热容共同决定栽培室温度与含湿量的响应速度。

## P4 设备配置与作物设定输入参数

### P4.TAKE
环境调控设备配置、栽培室设定点、作物生理参数与供能系统配置构成其余输入，HVAC 与除湿机容量可在仿真前自动定容。

### P4.TABLE
| 参数组 | 物理参数 | 符号 | 单位 | 典型工程范围 |
|---|---|---|---|---|
| LED 照明 | 光合光子通量密度（PPFD）、光子效能、光周期 | $\text{PPFD},\;\eta_{\text{photon}},\;t_{\text{photo}}$ | $\mu\text{mol/(m}^2\cdot\text{s)},\;\mu\text{mol/J},\;\text{h}$ | $150$ 至 $350$，$2.0$ 至 $3.8$，$12$ 至 $18\;\text{h}$ |
| 环境设定点 | 栽培室温度设定点、相对湿度设定点 | $T_{\text{set}},\;\text{RH}_{\text{set}}$ | $^\circ\text{C},\;\%$ | 光期 $18$ 至 $24\;^\circ\text{C}$，暗期 $16$ 至 $20\;^\circ\text{C}$，$60\%$ 至 $80\%$ |
| HVAC 与除湿机 | HVAC 第二定律效率、除湿机额定单位能耗除湿量（SMER） | $\eta_{\mathrm{II}},\;\text{SMER}_{\text{ref}}$ | 无量纲、$\text{kg/kWh}$ | $\eta_{\mathrm{II}}$ 取 $0.25$ 至 $0.45$，$\text{SMER}_{\text{ref}}$ 取 $1.5$ 至 $3.5$ |
| 作物生理 | 初始干重、生长周期、比蒸腾系数、干物质率 | $X_{d,0},\;D_{\text{cyc}},\;k_E,\;f_{\text{DM}}$ | $\text{kg/m}^2,\;\text{d},\;(\text{s}\cdot\text{kPa})^{-1}$ | 叶菜周期 $21$ 至 $35\;\text{d}$，干物质率 $4\%$ 至 $6\%$ |
| 光伏与电池储能 | 光伏阵列面积、电池额定容量、充放电效率 | $A_{\text{PV}},\;E_{\text{bat}},\;\eta_{\text{ch}},\;\eta_{\text{dis}}$ | $\text{m}^2,\;\text{kWh}$ | 充放电效率 $0.92$ 至 $0.96$，放电深度 $80\%$ 至 $90\%$ |

### P4.STATEMENT
环境调控设备参数、作物生理参数与光伏阵列及电池储能配置构成其余两组输入。HVAC 与除湿机容量既可由设计者直接指定，也可由模型按设计日最大冷负荷与最大湿负荷自动定容。光照制度、栽培室温湿度设定点、光伏阵列面积与电池储能容量是后续设计优化的核心自变量。

## S3 第三部分

### S3.NAME
作物、环境与能源的时序交互

### S3.DESC
全年仿真按小时外部边界、600 s 物理步长与小时能量调度三层组织。每个物理步长内的七个计算环节按固定顺序推进栽培室状态与作物干重。

## P5 三层时间分辨率结构

### P5.TAKE
全年仿真按小时外部边界、600 s 物理步长与小时能量调度三层时间尺度组织，层间只传递状态与功率。

### P5.TABLE
| 时间层级 | 步长 | 全年步数 | 执行模块 | 跨层接口方式 |
|---|---|---|---|---|
| 外部边界层 | $3600\;\text{s}$ ($1\;\text{h}$) | $8760$ | 室外温湿度、太阳辐射、分时电价 | 在单小时内保持恒定，向下传入物理步长 |
| 物理与作物积分层 | $600\;\text{s}$ ($10\;\text{min}$) | $52560$ | 温度与含湿量微分方程、多层墙体、HVAC、除湿机、作物蒸腾与干重 | 步内耦合求解，汇总每 6 步平均电功率 |
| 能源调度与经济层 | $3600\;\text{s}$ ($1\;\text{h}$) | $8760$ | 光伏阵列发电、电池储能充放电、电网购售电、年化总成本 | 接收逐时总用电负荷与光伏出力，完成全年能量平衡 |

### P5.STATEMENT
栽培室内部的热湿变化快于室外气象变化，电力调度与电费结算按 1 h 执行，模型因此采用三层嵌套时间分辨率。外部气象与分时电价按 1 h 输入，在单小时内保持恒定。栽培室热湿微分方程、设备启停控制与作物生长在 600 s 物理步长下耦合推进。模型每小时完成 6 次物理积分，并将 6 步平均电功率送入光伏阵列与电池储能调度。

## P6 单时间步内物理耦合顺序

### P6.TAKE
单个 600 s 物理步长内按光照、设备出力、作物蒸腾、干重积分、围护结构传热与状态推进的固定顺序计算，各环节只读取步初状态。

### P6.TABLE
| 顺序 | 计算环节 | 依赖状态 | 输出物理量 |
|---|---|---|---|
| 1 | 外部气象与光周期判定 | 当前小时 $h$ | $T_{\text{ext}},\;W_{\text{ext}},\;G$、光期开关、LED 功率 $P_{\text{LED}}$ 与发热 $Q_{\text{LED}}$ |
| 2 | 环境调控设备状态更新 | 步初 $T_z,\;W_z,\;T_{\text{ext}}$ | HVAC 显冷量 $Q_{\text{HVAC,sens}}$ 与凝结水 $M_{\text{HVAC}}$、除湿机除湿量 $M_{\text{DH}}$ 与排热 $Q_{\text{DH}}$ |
| 3 | 作物蒸腾计算 | 步初 $X_d$、饱和水汽压差（VPD）、光合有效辐射（PAR） | 作物蒸腾速率 $E_{\text{trans}}$ 与蒸腾潜热 $-E_{\text{trans}}L_v$ |
| 4 | 作物生长积分 | 步初 $X_d,\;T_z,\;I_{\text{PAR}},\;\rho_{\text{CO}_2}$ | 步末干重 $X_d^{t+\Delta t}$，到达收获日统计鲜重并复位干重 |
| 5 | 建筑围护结构与通风传热传湿 | 步初 $T_z,\;W_z,\;T_{\text{ext}},\;W_{\text{ext}}$ | 围护结构传热 $Q_{\text{wall}}$、渗风与 ERV 显热和潜热负荷 |
| 6 | 水汽库存封顶校验 | $W_z,\;E_{\text{trans}},\;M_{\text{DH}},\;M_{\text{HVAC}}$ | 实际有效除湿速率与多余冷凝潜热扣减项 $q_{\text{corr,rem}}$ |
| 7 | 热湿微分方程更新与饱和回灌 | 总热量 $Q_{\text{total}}$、净水汽流 | 步末温度 $T_z^{t+\Delta t}$ 与含湿量 $W_z^{t+\Delta t}$ |

### P6.STATEMENT
在每个 600 s 物理步长内，模型按固定的因果顺序推进栽培室环境、环境调控设备与作物状态。设备出力、作物蒸腾速率与建筑围护结构传热均按步初的栽培室温度与含湿量计算，随后进入热湿平衡方程更新至步末状态。水汽移除量超过栽培室空气库存或步末含湿量触及饱和上限时，模型扣减多余冷凝潜热，或将过饱和凝结潜热回灌热平衡并重算温度。

## P7 跨模块双向反馈与设备选型传递

### P7.TAKE
作物、栽培室环境与供能系统通过作物蒸腾湿负荷、设备定容与逐时负荷三条路径耦合，其中作物干重与热湿环境构成双向反馈。

### P7.TABLE
| 耦合路径 | 耦合方向 | 物理机制 | 对系统设计的影响 |
|---|---|---|---|
| 作物与热湿环境 | 双向闭环（步内与跨日） | 温度与光照驱动干重增长，干重扩大拉高作物蒸腾速率，蒸腾吸热增湿并触发除湿机排热 | 收获前期出现全年最大湿负荷与最高显热叠加 |
| 除湿机与 HVAC 耦合 | 双向闭环（步内与定容） | 除湿机排放冷凝潜热与电耗增加冷负荷，HVAC 降温同时改变相对湿度与冷却盘管凝结水 | 除湿机选型偏大或效率偏低会放大 HVAC 装机容量 |
| 栽培室负荷与供能系统 | 单向传递（逐时聚合） | 栽培室汇总 LED 照明、HVAC、除湿机与风机电耗，作为逐时用电负荷输入光伏阵列与电池储能 | 调整光周期时段直接改变用电负荷与光伏发电曲线的重合度 |

### P7.STATEMENT
植物工厂内部存在三条决定能耗与装机容量的耦合路径：作物与热湿环境反馈、除湿机与 HVAC 耦合、栽培室负荷向光伏阵列与电池储能的单向传递。作物干重逐日增加，冠层叶面积扩大，作物蒸腾速率随之上升。除湿机提高出力，向栽培室排放更多冷凝潜热与压缩机电耗，HVAC 显热冷负荷同步升高。除湿机与 HVAC 容量通过单周期最大湿负荷预演自动确定。逐时总用电负荷单向传递给光伏阵列与电池储能。

## S4 第四部分

### S4.NAME
各核心物理模型

### S4.DESC
每页给出一个核心模型的公式、参数含义、取值范围与公式逻辑。非核心的经验分支与默认关闭的模块不在本部分展开。

## P8 湿空气温湿度核心关系

### P8.TAKE
湿空气的全部热力学关系只依赖温度、含湿量与大气压三个状态量，是栽培室环境模型与设备模型的共同基础。

### P8.F1
$$
e_{\text{sat}}(T) = \begin{cases} 0.61078 \exp\!\left(\dfrac{17.27\,T}{T + 237.3}\right), & T \ge 0\;^\circ\text{C} \\ 0.61121 \exp\!\left(\dfrac{22.587\,T}{T + 273.86}\right), & T < 0\;^\circ\text{C} \end{cases}
$$

### P8.F2
$$
W = 0.622\,\frac{p_v}{P_{\text{atm}} - p_v}, \qquad p_v = \frac{\text{RH}}{100}\,e_{\text{sat}}(T)
$$

### P8.F3
$$
L_v(T) = (2501 - 2.36\,T)\times 10^3, \qquad \text{VPD} = e_{\text{sat}}(T)\left(1 - \frac{\text{RH}}{100}\right)
$$

### P8.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $e_{\text{sat}}(T)$ | 温度 $T$ 对应的饱和水汽压 | $\text{kPa}$ |
| $p_v$ | 湿空气中实际水汽分压 | $\text{kPa}$ |
| $W$ | 湿空气含湿量（水汽与干空气质量比） | $\text{kg/kg}$ |
| $P_{\text{atm}}$ | 当地大气压力 | $\text{kPa}$ |
| $L_v(T)$ | 温度 $T$ 下的水汽化潜热 | $\text{J/kg}$ |
| $\text{VPD}$ | 饱和水汽压差 | $\text{kPa}$ |

### P8.RANGES
- 栽培室温度 $T$ 通常位于 $15$ 至 $28\;^\circ\text{C}$，标准大气压 $P_{\text{atm}}$ 为 $101.325\;\text{kPa}$。当 $T = 20\;^\circ\text{C}$ 且 $\text{RH} = 70\%$ 时，饱和水汽压 $e_{\text{sat}}$ 为 $2.34\;\text{kPa}$，含湿量 $W$ 约为 $0.0102\;\text{kg/kg}$，汽化潜热 $L_v$ 约为 $2.454\times 10^6\;\text{J/kg}$，VPD 为 $0.70\;\text{kPa}$。

### P8.LOGIC
湿空气状态方程连接栽培室潜热平衡、冷却盘管凝结与作物蒸腾速率，公式取自 ASHRAE Handbook Fundamentals 第一章。饱和水汽压采用 Magnus 经验公式，按 $0\;^\circ\text{C}$ 区分水面与冰面分支。在建筑与冷链常规温区内，Magnus 经验公式的误差低于 $0.1\%$。VPD 量化空气的干燥驱动力，决定叶片气孔向外扩散水汽的速率。

## P9 栽培室温度与含湿量平衡方程

### P9.TAKE
栽培室温度与含湿量按各项显热与水汽源汇之和积分推进，作物蒸腾同时充当潜热汇与水汽源。

### P9.F1
$$
C_z \frac{dT_z}{dt} = Q_{\text{total}}
$$

### P9.F2
$$
\begin{aligned}Q_{\text{total}} &= Q_{\text{HVAC,sens}} + Q_{\text{DH}} + Q_{\text{LED}} + Q_{\text{wall}} + Q_{\text{inf,s}} + Q_{\text{inf,l}} \\ &\quad + Q_{\text{ERV,s}} + Q_{\text{ERV,l}} + P_{\text{ERV,fan}} - E_{\text{trans}} L_v(T_z) + q_{\text{corr,rem}}\end{aligned}
$$

### P9.F3
$$
V \rho_a \frac{dW_z}{dt} = E_{\text{trans}} - M_{\text{DH,act}} - M_{\text{HVAC,act}} + M_{\text{inf}} + M_{\text{ERV}}
$$

### P9.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $C_z$ | 栽培室等效热容（$1\;\text{Wh/K} = 3600\;\text{J/K}$） | $\text{J/K}$ |
| $Q_{\text{HVAC,sens}},\;Q_{\text{DH}}$ | HVAC 净显热输出（制冷为负）、除湿机排入栽培室的全热（恒为正） | $\text{W}$ |
| $Q_{\text{LED}},\;Q_{\text{wall}}$ | LED 照明发热量、建筑围护结构净传热量 | $\text{W}$ |
| $Q_{\text{inf,s}},\;Q_{\text{inf,l}}$ | 室外渗风带入的显热与潜热负荷 | $\text{W}$ |
| $Q_{\text{ERV,s}},\;Q_{\text{ERV,l}},\;P_{\text{ERV,fan}}$ | ERV 净显热负荷、净潜热负荷与风机发热量 | $\text{W}$ |
| $E_{\text{trans}},\;M_{\text{DH,act}},\;M_{\text{HVAC,act}}$ | 作物蒸腾速率、除湿机与 HVAC 冷却盘管实际除湿速率 | $\text{kg/s}$ |
| $V,\;\rho_a$ | 栽培室净容积与干空气密度 | $\text{m}^3,\;\text{kg/m}^3$ |

### P9.RANGES
- 干空气密度 $\rho_a$ 在常压室温下取 $1.20\;\text{kg/m}^3$。纯空气单位容积热容约为 $1.21\times 10^3\;\text{J/(m}^3\cdot\text{K)}$。计入多层金属栽培架、营养液水体与地面蓄热后，容积为 $100$ 至 $500\;\text{m}^3$ 的栽培室等效热容 $C_z$ 通常取 $5\times 10^6$ 至 $7\times 10^8\;\text{J/K}$（约 $1.4$ 至 $200\;\text{kWh/K}$）。启用多层有限体积墙体时，墙体蓄热由墙体节点单独求解，$C_z$ 只保留空气与栽培架等室内设施的热容。

### P9.LOGIC
栽培室能量方程与水汽质量守恒方程按单区均匀混合控制体推导，描述栽培室干球温度与含湿量的瞬态变化。能量方程只计入 HVAC 显热项。HVAC 冷却盘管凝结释放的潜热随冷凝水排出栽培室，作物蒸腾消耗的潜热以负项 $-E_{\text{trans}}L_v$ 进入方程并降低空气温度。除湿机冷凝水同样排出室外。除湿机把凝结潜热与全部电耗以显热形式排回栽培室，$Q_{\text{DH}}$ 恒为正值。

## P10 栽培室水汽上限与潜热回灌修正

### P10.TAKE
除湿量受栽培室可用水汽库存封顶，栽培室空气触及饱和上限时析出的凝结潜热回灌热平衡并重算温度。

### P10.F1
$$
M_{\text{avail}} = \frac{V \rho_a W_z}{\Delta t} + E_{\text{trans}} + M_{\text{inf}} + M_{\text{ERV}}
$$

### P10.F2
$$
\alpha = \min\!\left(1,\;\frac{\max(M_{\text{avail}},\;0)}{M_{\text{DH,nom}} + M_{\text{HVAC,nom}}}\right), \qquad q_{\text{corr,rem}} = -(1 - \alpha)\,M_{\text{DH,nom}} L_v(T_z)
$$

### P10.F3
$$
Q_{\text{sat}} = \frac{V \rho_a \max\!\left(0,\; W_{z,\text{raw}} - W_{\text{sat}}(T_{z,\text{new}})\right)\,L_v(T_{z,\text{new}})}{\Delta t}
$$

### P10.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $M_{\text{avail}}$ | 本物理步长内栽培室空气可供移除的最大水汽速率 | $\text{kg/s}$ |
| $M_{\text{DH,nom}},\;M_{\text{HVAC,nom}}$ | 除湿机与 HVAC 冷却盘管的名义除湿速率 | $\text{kg/s}$ |
| $\alpha$ | 水汽移除量受库存约束时的等比例缩放系数 | 无量纲 |
| $q_{\text{corr,rem}}$ | 除湿机因水汽不足未发生的冷凝潜热扣减项 | $\text{W}$ |
| $W_{z,\text{raw}},\;W_{\text{sat}}(T_{z,\text{new}})$ | 步末未限幅含湿量与新温度下的饱和含湿量上限 | $\text{kg/kg}$ |
| $Q_{\text{sat}}$ | 空气过饱和析出凝结水时回灌热平衡的潜热功率 | $\text{W}$ |

### P10.RANGES
- 物理步长 $\Delta t$ 推荐取 $300$ 至 $600\;\text{s}$。前向欧拉稳定性要求设备等效阻尼时间常数大于 $\Delta t / 2$，常规栽培室热容与 $600\;\text{s}$ 物理步长满足这一稳定性条件。缩放系数 $\alpha$ 位于 $[0, 1]$，常规高湿运行区间内等于 $1$。

### P10.LOGIC
600 s 物理步长采用显式前向欧拉积分时，低湿工况下的单步除湿量可能超过栽培室水汽库存，降温后的含湿量也可能超过饱和上限。第一组修正按可用水汽库存等比例缩减实际除湿速率，同步扣减除湿机多计入栽培室的冷凝潜热，保持质量与能量守恒。步末含湿量触及饱和上限时，模型把析出凝结水释放的潜热功率 $Q_{\text{sat}}$ 加回能量方程，并从步初状态重算步末温度，使栽培室空气状态满足热力学饱和约束。

## P11 建筑围护结构集总传热与渗风

### P11.TAKE
建筑围护结构用综合传热系数描述稳态导热，渗风按换气次数带入显热与水汽，两者都只依赖室内外温湿度差。

### P11.F1
$$
Q_{\text{wall}} = UA\,(T_{\text{ext}} - T_z)
$$

### P11.F2
$$
\dot{m}_{\text{inf}} = \frac{\text{ACH} \cdot V \rho_a}{3600}
$$

### P11.F3
$$
Q_{\text{inf,s}} = \dot{m}_{\text{inf}}\,c_p\,(T_{\text{ext}} - T_z), \qquad M_{\text{inf}} = \dot{m}_{\text{inf}}\,(W_{\text{ext}} - W_z), \qquad Q_{\text{inf,l}} = M_{\text{inf}}\,L_v(T_z)
$$

### P11.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $UA$ | 建筑围护结构综合传热系数与表面积乘积 | $\text{W/K}$ |
| $\text{ACH}$ | 栽培室非受控空气换气次数 | $\text{h}^{-1}$ |
| $\dot{m}_{\text{inf}}$ | 室外渗透空气质量流量 | $\text{kg/s}$ |
| $c_p$ | 干空气定压比热容 | $\text{J/(kg}\cdot\text{K)}$ |
| $Q_{\text{inf,s}},\;Q_{\text{inf,l}}$ | 渗风引入的显热与潜热负荷 | $\text{W}$ |
| $M_{\text{inf}}$ | 渗风引入的水汽质量流量 | $\text{kg/s}$ |

### P11.RANGES
- 干空气定压比热容 $c_p$ 取 $1006\;\text{J/(kg}\cdot\text{K)}$。彩钢聚氨酯保温板植物工厂的平均传热系数 $U$ 位于 $0.18$ 至 $0.45\;\text{W/(m}^2\cdot\text{K)}$。植物工厂的实测空气换气次数（ACH）依据 Kozai（2013）与瓦赫宁根大学报告（WPR-1315）位于 $0.01$ 至 $0.02\;\text{h}^{-1}$，工程保守设计常取 $0.05$ 至 $0.10\;\text{h}^{-1}$。

### P11.LOGIC
建筑围护结构集总传热模型用单一综合热导 $UA$ 描述墙体、屋顶与地面的稳态导热，适用于保温层较厚、墙体热惯性次要的快速评估。渗风模型假设室外空气以恒定换气次数渗入栽培室，同时带入显热负荷与潜热负荷。渗风计算式遵循 ASHRAE Handbook Fundamentals 的渗风负荷定义。无窗密闭植物工厂的建筑围护结构导热与渗风显热远小于 LED 照明发热量，夏季高温高湿室外空气则通过渗风引入外部湿负荷。

## P12 ERV 热湿交换

### P12.TAKE
ERV 按显热效率与潜热效率回收排风能量，新风净负荷缩减为无能量回收时的 $(1-\varepsilon_s)$ 与 $(1-\varepsilon_l)$ 倍。

### P12.F1
$$
\dot{m}_v = \frac{\dot{V}_{\text{ERV}}\,\rho_a}{3600}
$$

### P12.F2
$$
Q_{\text{ERV,s}} = \dot{m}_v\,c_p\,(1 - \varepsilon_s)\,(T_{\text{ext}} - T_z)
$$

### P12.F3
$$
M_{\text{ERV}} = \dot{m}_v\,(1 - \varepsilon_l)\,(W_{\text{ext}} - W_z), \qquad Q_{\text{ERV,l}} = M_{\text{ERV}}\,L_v(T_z)
$$

### P12.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $\dot{V}_{\text{ERV}}$ | ERV 设计新风体积流量 | $\text{m}^3/\text{h}$ |
| $\dot{m}_v$ | 新风质量流量 | $\text{kg/s}$ |
| $\varepsilon_s$ | 显热交换效率 | 无量纲 |
| $\varepsilon_l$ | 潜热（湿度）交换效率 | 无量纲 |
| $Q_{\text{ERV,s}},\;Q_{\text{ERV,l}}$ | 经 ERV 交换后进入栽培室的净显热与净潜热负荷 | $\text{W}$ |
| $M_{\text{ERV}}$ | 经 ERV 交换后进入栽培室的净水汽流量 | $\text{kg/s}$ |

### P12.RANGES
- 依据 AHRI 1060 与 EN 13141 测试范围，板式或转轮式 ERV 的显热效率 $\varepsilon_s$ 位于 $0.50$ 至 $0.85$，潜热效率 $\varepsilon_l$ 位于 $0.45$ 至 $0.75$。ERV 只配备显热回收芯时，潜热效率 $\varepsilon_l$ 设为 $0$。无主动新风的栽培室中，新风体积流量 $\dot{V}_{\text{ERV}}$ 与风机电耗均为 $0$。

### P12.LOGIC
植物工厂按人员作业卫生或局部正压需要引入受控新风时，ERV 通过全热交换芯让室外新风与栽培室排风逆流换热换湿。新风显热与潜热负荷按 $(1-\varepsilon_s)$ 与 $(1-\varepsilon_l)$ 折减。ERV 换算公式依据 ASHRAE Handbook HVAC Systems and Equipment 第 26 章与 AHRI 1060 标准建立。送排风机消耗的电能 $P_{\text{ERV,fan}}$ 全部转化为气流温升，计入栽培室显热平衡。

## P13 一维有限体积多层墙体离散结构

### P13.TAKE
一维有限体积法把多层墙体沿厚度离散为按热阻热容乘积平方根分配的节点，每个节点持有热容并与相邻节点以热导相连。

### P13.F1
$$
n_i \propto \sqrt{R_i C_i}, \qquad R_i = \frac{d_i}{k_i}, \qquad C_i = \rho_i c_i d_i
$$

### P13.F2
$$
C_k = \rho_i c_i \frac{d_i}{n_i} A_{\text{wall}}, \qquad r_k = \frac{d_i}{k_i n_i A_{\text{wall}}}
$$

### P13.F3
$$
G_{k,k+1} = \frac{1}{0.5\,r_k + 0.5\,r_{k+1}}
$$

### P13.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $d_i,\;k_i,\;\rho_i,\;c_i$ | 第 $i$ 层墙体材料的厚度、导热系数、密度与比热容 | $\text{m},\;\text{W/(m}\cdot\text{K)},\;\text{kg/m}^3,\;\text{J/(kg}\cdot\text{K)}$ |
| $n_i$ | 分配给第 $i$ 材料层的有限体积控制体节点数 | 无量纲 |
| $A_{\text{wall}}$ | 多层墙体总传热面积 | $\text{m}^2$ |
| $C_k,\;r_k$ | 第 $k$ 个有限体积单元的热容与导热热阻 | $\text{J/K},\;\text{K/W}$ |
| $G_{k,k+1}$ | 相邻单元 $k$ 与 $k+1$ 中心之间的调和导热热导 | $\text{W/K}$ |

### P13.RANGES
- 单面复合墙体的总网格节点数通常设置在 $10$ 至 $100$ 之间，取 $15$ 至 $30$ 个节点即可在 $600\;\text{s}$ 物理步长下收敛。典型材料导热系数范围为聚氨酯或挤塑聚苯板 $0.022$ 至 $0.035\;\text{W/(m}\cdot\text{K)}$、石膏板 $0.16$ 至 $0.25\;\text{W/(m}\cdot\text{K)}$、混凝土 $1.4$ 至 $1.8\;\text{W/(m}\cdot\text{K)}$。

### P13.LOGIC
重质混凝土或砖砌墙体会对室外温度波动产生相移延迟与幅值衰减，模型用一维有限体积多层墙体模块进行瞬态求解。节点分配遵循劳伦斯伯克利国家实验室多层墙体有限差分准则，按各层热扩散特征量 $\sqrt{R_i C_i}$ 的比例划分网格，每层至少包含 $1$ 个节点。高导热高热容层与低导热保温层之间的数值精度由此保持均衡。相邻单元界面采用串联半单元热阻的调和平均热导，异质材料交界面处的热流保持连续。

## P14 一维有限体积多层墙体隐式求解

### P14.TAKE
墙体节点温度用后向欧拉全隐式格式推进，任意步长下无条件稳定，并可与室内蓄热体节点直接耦合。

### P14.F1
$$
T_{\text{os}} = T_{\text{ext}} + \frac{\alpha_{\text{sol}}\,I_{\text{ext}}}{h_{\text{ext}}}
$$

### P14.F2
$$
G_{\text{ext}} = \frac{1}{\dfrac{1}{h_{\text{ext}} A_{\text{wall}}} + 0.5\,r_0}, \qquad g_c = \frac{1}{\dfrac{1}{h_{\text{int},c} A_{\text{wall}}} + 0.5\,r_{N-1}}
$$

### P14.F3
$$
\mathbf{A}(\Delta t)\,\mathbf{T}^{t+\Delta t} = \mathbf{b}\!\left(\mathbf{T}^t,\; T_{\text{os}},\; T_z\right)
$$

### P14.F4
$$
Q_{\text{wall}} = UA_{\text{dir}}\,(T_{\text{ext}} - T_z) + g_c\,(T_{N-1}^{t+\Delta t} - T_z)
$$

### P14.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $T_{\text{os}}$ | 外墙表面太阳空气综合温度 | $^\circ\text{C}$ |
| $\alpha_{\text{sol}},\;I_{\text{ext}}$ | 外墙表面太阳辐射吸收率与外表面入射太阳辐射 | 无量纲、$\text{W/m}^2$ |
| $h_{\text{ext}},\;h_{\text{int},c}$ | 外表面综合换热系数与内表面对流换热系数 | $\text{W/(m}^2\cdot\text{K)}$ |
| $G_{\text{ext}},\;g_c$ | 墙体最外层与最内层单元中心到室外、栽培室空气的总热导 | $\text{W/K}$ |
| $\mathbf{T}^{t+\Delta t}$ | 包含 $N$ 个墙体节点与室内蓄热体节点 $T_m$ 的步末温度向量 | $^\circ\text{C}$ |
| $UA_{\text{dir}}$ | 其余非离散围护通道（如地面冷桥或门缝）的直连热导 | $\text{W/K}$ |

### P14.RANGES
- 外表面综合换热系数 $h_{\text{ext}}$ 典型取 $18$ 至 $29\;\text{W/(m}^2\cdot\text{K)}$（ASHRAE 冬季取 $29.3$、夏季取 $22.7$）。内表面对流换热系数 $h_{\text{int},c}$ 典型取 $2.5$ 至 $4.0\;\text{W/(m}^2\cdot\text{K)}$，内表面辐射换热系数约为 $4.5$ 至 $5.5\;\text{W/(m}^2\cdot\text{K)}$。外墙表面太阳辐射吸收率 $\alpha_{\text{sol}}$ 依涂层颜色位于 $0.3$（浅色反射面）至 $0.8$（深色面）之间。

### P14.LOGIC
外表面边界采用太阳空气综合温度 $T_{\text{os}}$，将室外空气对流换热与墙面吸收的太阳辐射归并为等效外温，方法与 ASHRAE 标准建筑负荷计算一致。墙体内部节点与室内蓄热体节点通过内表面辐射热导联立为后向欧拉全隐式线性方程组。后向欧拉全隐式格式对任意物理步长无条件稳定，适用于含薄金属面板的复合墙体。墙体热物性与固定物理步长 $\Delta t$ 全年不变，系数矩阵 $\mathbf{A}(\Delta t)$ 在仿真初始化时分解或求逆一次。全年 $52560$ 步只需一次矩阵向量乘法即可更新墙体温度场，并输出对栽培室的对流放热量 $Q_{\text{wall}}$。

## P15 HVAC 冷却盘管显热比与凝结判断

### P15.TAKE
HVAC 冷却盘管显热比由送风温差、旁通系数与装置露点决定，盘管表面温度高于回风露点时不发生凝结。

### P15.F1
$$
T_{\text{ADP}} = \max\!\left(0,\;\frac{T_{\text{sup}} - \text{BF}\cdot T_{\text{ret}}}{1 - \text{BF}}\right)
$$

### P15.F2
$$
W_{\text{out}} = \begin{cases} W_{\text{ret}}, & T_{\text{ADP}} \ge T_{\text{dp}}(T_{\text{ret}}, W_{\text{ret}}) \\ \text{BF}\cdot W_{\text{ret}} + (1 - \text{BF})\,W_{\text{sat}}(T_{\text{ADP}}), & T_{\text{ADP}} < T_{\text{dp}}(T_{\text{ret}}, W_{\text{ret}}) \end{cases}
$$

### P15.F3
$$
q_s = c_p\,(T_{\text{ret}} - T_{\text{sup}}), \qquad q_l = L_v(T_{\text{ADP}})\max(0,\; W_{\text{ret}} - W_{\text{out}}), \qquad \text{SHR} = \operatorname{clamp}\!\left(\frac{q_s}{q_s + q_l},\;0.45,\;1.0\right)
$$

### P15.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $T_{\text{ADP}}$ | HVAC 冷却盘管装置露点温度（ADP） | $^\circ\text{C}$ |
| $T_{\text{ret}},\;T_{\text{sup}}$ | 冷却盘管回风温度（等于 $T_z$）与送风温度 | $^\circ\text{C}$ |
| $\text{BF}$ | 冷却盘管旁通系数（未与翅片接触的气流比例） | 无量纲 |
| $T_{\text{dp}}$ | 回风湿空气的露点温度 | $^\circ\text{C}$ |
| $q_s,\;q_l$ | 单位质量干空气流经冷却盘管的显冷量与潜冷量 | $\text{J/kg}$ |
| $\text{SHR}$ | HVAC 冷却盘管显热比（SHR） | 无量纲 |

### P15.RANGES
- 常规四排直膨冷却盘管的设计旁通系数 $\text{BF}$ 位于 $0.10$ 至 $0.20$，典型取值 $0.15$。冷却盘管送回风设计温差 $T_{\text{ret}} - T_{\text{sup}}$ 位于 $8$ 至 $12\;^\circ\text{C}$。植物工厂高湿工况下，HVAC 冷却盘管实际显热比位于 $0.60$ 至 $0.90$。模型设置下限 $0.45$ 以限制极端低风速高湿工况下的非物理取值。

### P15.LOGIC
HVAC 冷却盘管在降温时是否伴随除湿，取决于盘管装置露点温度 $T_{\text{ADP}}$ 是否低于栽培室回风露点温度。冷却盘管显热比模型基于 ASHRAE 旁通系数法建立。一部分气流按比例 $\text{BF}$ 直接旁通，与其余冷却至饱和态 $W_{\text{sat}}(T_{\text{ADP}})$ 的气流混合，由此得到出风含湿量与 SHR。变风量运行使风量比降为 $f$ 时，有效旁通系数按 $\text{BF}_{\text{eff}} = \text{BF}^{1/f}$ 减小。空气在盘管内停留时间延长，潜热除湿比例随之升高。

## P16 LED 照明电热与光谱转换

### P16.TAKE
LED 照明电功率由光合光子通量密度、冠层面积与光子效能决定，除光合固碳的 2% 至 5% 外全部转化为栽培室显热。

### P16.F1
$$
P_{\text{LED}} = \frac{\text{PPFD} \cdot A_{\text{canopy}}}{\eta_{\text{photon}}}, \qquad Q_{\text{LED}} = f_{\text{heat}}\,P_{\text{LED}}
$$

### P16.F2
$$
I_{\text{PAR}} = \frac{\text{PPFD}}{k_{\text{PAR}}}
$$

### P16.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $P_{\text{LED}}$ | 光期 LED 照明总电功率 | $\text{W}$ |
| $\text{PPFD}$ | 冠层表面光合光子通量密度 | $\mu\text{mol/(m}^2\cdot\text{s)}$ |
| $A_{\text{canopy}}$ | 栽培室多层栽培架冠层面积 | $\text{m}^2$ |
| $\eta_{\text{photon}}$ | LED 照明光子效能（含驱动电源损耗） | $\mu\text{mol/J}$ |
| $f_{\text{heat}}$ | LED 电功率转化为栽培室显热负荷的比例 | 无量纲 |
| $I_{\text{PAR}}$ | 冠层接收的 PAR 能量通量 | $\text{W/m}^2$ |
| $k_{\text{PAR}}$ | 不同光谱对应的光子数与辐射能量换算系数 | $\mu\text{mol/J}$ |

### P16.RANGES
- 叶菜生产中 PPFD 通常设定在 $150$ 至 $350\;\mu\text{mol/(m}^2\cdot\text{s)}$（研究范围 $50$ 至 $500$），每日光周期为 $12$ 至 $20\;\text{h}$。植物工厂 LED 照明的光子效能 $\eta_{\text{photon}}$ 位于 $2.0$ 至 $3.8\;\mu\text{mol/J}$（白光及红蓝光典型值为 $2.5$ 至 $3.5\;\mu\text{mol/J}$）。光谱换算系数 $k_{\text{PAR}}$ 随光谱配比变化，白光取 $4.57\;\mu\text{mol/J}$，红蓝光 $4:1$、$3:1$ 与 $2:1$ 配比分别取 $2.35$、$2.45$ 与 $2.60\;\mu\text{mol/J}$。

### P16.LOGIC
LED 照明是植物工厂驱动作物光合作用的唯一光能来源，也是栽培室最大的室内显热源。作物光合作用固定的化学能占入射电功率的 $2\%$ 至 $5\%$，其余电能以辐射吸收和对流形式转化为栽培室显热负荷。工程热平衡取电热转化比例 $f_{\text{heat}} = 1.0$。冠层 PPFD 向能量单位 PAR 的换算依据 McCree（1972）的光谱量子能量关系建立。

## P17 HVAC 制冷与制热物理能效比

### P17.TAKE
HVAC 能效比按逆卡诺循环乘第二定律效率计算，同时反映蒸发温度与冷凝温度随室内外温度的变化。

### P17.F1
$$
T_{\text{evap}} = (T_z - \Delta T_{\text{evap}}) + 273.15, \qquad T_{\text{cond}} = (T_{\text{ext}} + \Delta T_{\text{cond}}) + 273.15
$$

### P17.F2
$$
\text{COP}_{\text{cool}} = \operatorname{clamp}\!\left(\eta_{\mathrm{II}}\,\frac{T_{\text{evap}}}{\max(T_{\text{cond}} - T_{\text{evap}},\; 5)},\; 0.5,\; \text{COP}_{\text{cap}}(\Delta T_{\text{lift}})\right)
$$

### P17.F3
$$
\text{COP}_{\text{heat}} = \operatorname{clamp}\!\left(\text{COP}_{\text{heat,ref}}\,\frac{\text{COP}_{\text{Carnot,h}}(T_{\text{ext}}, T_z)}{\text{COP}_{\text{Carnot,h}}(7\;^\circ\text{C},\; 35\;^\circ\text{C})},\; 1.5,\; 5.0\right)
$$

### P17.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $T_{\text{evap}},\;T_{\text{cond}}$ | 制冷剂蒸发温度与冷凝温度（热力学绝对温度） | $\text{K}$ |
| $\Delta T_{\text{evap}},\;\Delta T_{\text{cond}}$ | 室内蒸发器传热端差与室外冷凝器传热端差 | $\text{K}$ |
| $\eta_{\mathrm{II}}$ | 制冷循环热力学第二定律效率（卡诺效率比） | 无量纲 |
| $\text{COP}_{\text{cap}}$ | 制冷能效比上限（定值或随温升 $\Delta T_{\text{lift}}$ 衰减的物理上限） | 无量纲 |
| $\text{COP}_{\text{heat,ref}}$ | EN 14511 额定工况（室外 $7\;^\circ\text{C}$、供水或出风 $35\;^\circ\text{C}$）下的制热能效比 | 无量纲 |

### P17.RANGES
- 风冷直膨式 HVAC 的蒸发端差 $\Delta T_{\text{evap}}$ 位于 $5$ 至 $10\;\text{K}$（典型值 $8\;\text{K}$），冷凝端差 $\Delta T_{\text{cond}}$ 位于 $10$ 至 $20\;\text{K}$（典型值 $15\;\text{K}$）。商用 HVAC 的第二定律效率 $\eta_{\mathrm{II}}$ 位于 $0.20$ 至 $0.50$（典型值 $0.35$），常规制冷定值上限取 $4.5$，制热额定能效比 $\text{COP}_{\text{heat,ref}}$ 位于 $3.0$ 至 $4.2$。

### P17.LOGIC
HVAC 能效比（COP）模型基于逆卡诺热力学循环与第二定律效率建立，反映栽培室设定温度与全年室外气温波动对压缩机压比的影响。制冷能效比上限可设为额定常量，也可按 GB 21455-2019 与 EN 14511-3 的变频测试包络取随冷热源温升衰减的上限 $\text{COP}_{\text{cap}} = 5.25 - 0.16\max(\Delta T_{\text{lift}} - 21,\; 0)$，抑制冬季低温室外工况下 COP 偏高。制热工况以 EN 14511 标准额定点为基准，按理论制热卡诺比缩放，冷暖两季采用同一热力学口径。

## P18 HVAC 变频部分负荷与风冷输出

### P18.TAKE
变频 HVAC 的制冷量与输入功率随转速比按二次曲线变化，低转速下能效比高于满载，室内风机电耗从显冷量中扣除。

### P18.F1
$$
f_{\text{cap}}(m) = 0.167 + 0.991\,m - 0.158\,m^2, \qquad f_{\text{EIR}}(m) = 0.488 + 0.553\,m - 0.041\,m^2
$$

### P18.F2
$$
Q_{\text{tot}} = P_{\text{HVAC,rated}}\,\text{COP}_{\text{cool}}\,f_{\text{cap}}(m), \qquad P_{\text{HVAC}} = P_{\text{HVAC,rated}}\,f_{\text{cap}}(m)\,f_{\text{EIR}}(m) + P_{\text{HVAC,fan}}
$$

### P18.F3
$$
Q_{\text{HVAC,sens}} = -\left(\text{SHR}\cdot Q_{\text{tot}} - P_{\text{HVAC,fan}}\right), \qquad M_{\text{HVAC}} = \min\!\left(\frac{(1 - \text{SHR})\,Q_{\text{tot}}}{L_v(T_{\text{sup}})},\; M_{\text{coil,max}}\right)
$$

### P18.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $m$ | HVAC 变频压缩机相对转速比（负载指令） | 无量纲 |
| $f_{\text{cap}}(m),\;f_{\text{EIR}}(m)$ | 制冷量调制系数与能耗比修正系数 | 无量纲 |
| $P_{\text{HVAC,rated}}$ | 额定满载工况下的 HVAC 压缩机输入电功率 | $\text{W}$ |
| $Q_{\text{tot}},\;P_{\text{HVAC}}$ | 冷却盘管总制冷功率与 HVAC 总输入电功率（含室内风机） | $\text{W}$ |
| $Q_{\text{HVAC,sens}},\;M_{\text{HVAC}}$ | 进入栽培室热平衡的净显冷功率与冷却盘管凝结水速率 | $\text{W},\;\text{kg/s}$ |
| $M_{\text{coil,max}}$ | 按送风饱和态与风量计算的冷却盘管物理最大除湿速率 | $\text{kg/s}$ |

### P18.RANGES
- 受压缩机润滑回油约束，变频 HVAC 最低稳定运行转速比 $m_{\min}$ 取 $0.20$，运行区间为 $[0.20,\; 1.00]$。在额定满载点 $m = 1.0$ 处，$f_{\text{cap}}(1) = 1.0$ 且 $f_{\text{EIR}}(1) = 1.0$。分析定频 HVAC 时，转速比只在 $0$ 与 $1$ 之间切换，按额定满载效率运行。

### P18.LOGIC
变频 HVAC 在部分负荷下降低压缩机转速，换热器面积相对充裕使蒸发与冷凝温差缩小，部分负荷下的运行 COP 高于满载工况。冷量系数 $f_{\text{cap}}(m)$ 与能耗比系数 $f_{\text{EIR}}(m)$ 依据瑞典皇家理工学院 Effsys2 报告、Fahlen（2012）以及 Szreder 和 Miara（2020）的变频实验曲线回归得到。转速比 $m = 0.5$ 时运行 COP 约为满载的 $1.33$ 倍，$m = 0.3$ 时约为 $1.54$ 倍。室内风机电耗 $P_{\text{HVAC,fan}}$ 在风道内转化为热量，从有效显冷量中扣除。冷却盘管凝结水速率受风量与出风露点饱和容量共同限制。

## P19 HVAC 启停控制与一阶滞后响应

### P19.TAKE
启停上下阈值、最短启停锁定与比例调制带共同决定压缩机转速指令，设备出力经一阶滞后逼近目标值。

### P19.F1
$$
m_{\text{cmd}} = \begin{cases} 0, & \text{停机状态} \\ \operatorname{clamp}\!\left(\dfrac{T_z - T_{\text{on}}}{B_{\text{prop}}},\; m_{\min},\; 1.0\right), & \text{运行状态} \end{cases}
$$

### P19.F2
$$
Y^{t+\Delta t} = Y_{\text{target}} + \left(Y^t - Y_{\text{target}}\right)\exp\!\left(-\frac{\Delta t}{\tau}\right)
$$

### P19.F3
$$
\text{SHR}_{\text{eff}} = \text{SHR} + (1 - \text{SHR})\,\operatorname{clamp}\!\left(\frac{\text{RH}_{\text{prot}} - \text{RH}_z}{\Delta \text{RH}_{\text{band}}},\; 0,\; 1\right)
$$

### P19.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $T_{\text{on}},\;B_{\text{prop}}$ | 制冷开机触发温度阈值与变频比例调制带宽 | $^\circ\text{C},\;\text{K}$ |
| $m_{\text{cmd}}$ | 经启停上下阈值与最短启停锁定后输出的压缩机转速指令 | 无量纲 |
| $Y^t,\;Y_{\text{target}},\;Y^{t+\Delta t}$ | 步初实际出力、当前指令目标出力与步末实际出力 | $\text{W}$ 或 $\text{kg/s}$ |
| $\tau$ | 设备显热或潜热响应的一阶热惯性时间常数 | $\text{s}$ |
| $\text{RH}_{\text{prot}},\;\Delta \text{RH}_{\text{band}}$ | 相对湿度下限保护触发点与平滑过渡带宽 | $\%$ |

### P19.RANGES
- HVAC 温度启停上下阈值的阈值半宽通常取 $0.5$ 至 $1.5\;^\circ\text{C}$，除湿机相对湿度启停上下阈值的阈值半宽典型取 $2\%$ 至 $5\%$ RH。压缩机最短开机与最短停机锁定时间取 $120$ 至 $300\;\text{s}$。显热响应时间常数 $\tau_Q$ 位于 $30$ 至 $120\;\text{s}$，潜热凝结排水响应时间常数 $\tau_M$ 因盘管润湿与接水盘延迟略长，位于 $60$ 至 $180\;\text{s}$。低湿保护阈值 $\text{RH}_{\text{prot}}$ 通常设为 $50\%$ 至 $55\%$。

### P19.LOGIC
实际压缩机在设定点附近存在高频启停限制，转速提升也存在响应延迟。设备模型在热力学关系之外叠加启停上下阈值控制、最短启停时间锁定与一阶热惯性滞后。一阶滞后方程采用常系数线性微分方程的指数离散解析解，在 $600\;\text{s}$ 物理步长下无条件稳定且无超调。栽培室相对湿度低于保护阈值时，冷却盘管显热比按线性过渡带平滑抬升至 $1.0$，抑制制冷运行继续降低偏干空气的湿度。

## P20 除湿机工况修正与变频除湿链路

### P20.TAKE
变频除湿机的除湿速率随转速比线性缩放，低转速下有效单位能耗除湿量按二次曲线衰减，部分负荷电耗高于线性缩放值。

### P20.F1
$$
P_{\text{full}} = P_{\text{DH,ref}}\,f_{\text{E,air}}(T_z, W_z)
$$

### P20.F2
$$
f_{\text{speed}}(m) = 0.30 + 1.0467\,m - 0.3467\,m^2
$$

### P20.F3
$$
M_{\text{DH,nom}} = \frac{\text{SMER}_{\text{ref}}\,P_{\text{full}}\,m\,f_{\text{WR}}(T_z, \text{RH}_z)}{3.6\times 10^6}
$$

### P20.F4
$$
P_{\text{DH,comp}} = \frac{M_{\text{DH,nom}}\cdot 3.6\times 10^6}{\text{SMER}_{\text{ref}}\,f_{\text{speed}}(m)\,f_{\text{EF}}(T_z, \text{RH}_z)}
$$

### P20.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $P_{\text{DH,ref}}$ | 额定工况（$26.7\;^\circ\text{C}$、$60\%$ RH）下的除湿机压缩机参考功率 | $\text{W}$ |
| $\text{SMER}_{\text{ref}}$ | 额定工况下按压缩机电耗定义的单位能耗除湿量（SMER） | $\text{kg/kWh}$ |
| $f_{\text{WR}},\;f_{\text{EF}},\;f_{\text{E,air}}$ | 进风温湿度对除湿量、能效比与满载电耗的双二次修正曲线 | 无量纲 |
| $f_{\text{speed}}(m)$ | 变频除湿机在转速比 $m$ 下的有效 SMER 衰减系数 | 无量纲 |
| $M_{\text{DH,nom}},\;P_{\text{DH,comp}}$ | 除湿机名义除湿速率与实际压缩机输入电功率 | $\text{kg/s},\;\text{W}$ |

### P20.RANGES
- 双二次进风修正曲线的有效物理域为温度 $21$ 至 $32.2\;^\circ\text{C}$ 与相对湿度 $40\%$ 至 $80\%$。进风温湿度超出区间时，模型按边界值钳位以抑制多项式发散。除湿机额定 $\text{SMER}_{\text{ref}}$ 位于 $1.5$ 至 $3.5\;\text{kg/kWh}$。额定 $\text{SMER}_{\text{ref}}$ 只计压缩机电耗，风机功耗单列，约占额定功率的 $2\%$ 至 $5\%$。

### P20.LOGIC
除湿机模型采用与 EnergyPlus 除湿机模块相同的双二次工况修正结构。进风温湿度修正曲线基于美国能源部测试标准（DOE 10 CFR 430 Appendix X1，参考工况 $26.7\;^\circ\text{C}$、$60\%$ RH）回归得到。变频除湿机降频运行时，蒸发盘管温度抬升并逼近空气露点，有效潜热比例下降。有效 SMER 依据美国能源部实验规则（DOE 87 FR 35286，2022）随转速比按二次曲线衰减，最低转速 $m = 0.2$ 时仅为额定值的约 $47\%$。模型先将除湿速率随转速比线性缩放，再除以衰减后的有效 SMER 得到压缩机电耗，反映部分负荷下单位除湿能耗上升的特征。

## P21 除湿机室内全热守恒与设备自动定容

### P21.TAKE
除湿机把凝结潜热与全部电耗以显热排入栽培室，自动定容按先除湿机、后 HVAC 的顺序确定装机容量。

### P21.F1
$$
Q_{\text{DH,act}} = M_{\text{DH,act}}\,L_v(T_z) + Q_{\text{DH,sens,act}}, \qquad Q_{\text{DH,sens,target}} = P_{\text{DH,comp}} + P_{\text{DH,fan}}
$$

### P21.F2
$$
P_{\text{DH,ref}} = S_f\,\frac{M_{\text{peak}}\cdot 3.6\times 10^6}{\text{SMER}_{\text{ref}}}
$$

### P21.F3
$$
\begin{aligned}P_{\text{HVAC,rated}} &= \frac{S_f}{\text{SHR}_{\text{des}}\,\text{COP}_{\text{des}}}\Big(Q_{\text{env,des}} + Q_{\text{inf,des}} + Q_{\text{LED}} + Q_{\text{equip}} \\ &\quad + Q_{\text{DH,sens,des}} + (M_{\text{DH,des}} - E_{\text{trans,des}})\,L_v\Big)\end{aligned}
$$

### P21.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $M_{\text{DH,act}},\;Q_{\text{DH,sens,act}}$ | 经一阶滞后后的实际除湿速率与实际电耗显热释放功率 | $\text{kg/s},\;\text{W}$ |
| $Q_{\text{DH,act}}$ | 除湿机排入栽培室的总热量 | $\text{W}$ |
| $S_f$ | 设备选型设计安全系数 | 无量纲 |
| $M_{\text{peak}}$ | 设计工况最大湿负荷（单周期收获前最大蒸腾与夏季渗风湿负荷之和） | $\text{kg/s}$ |
| $Q_{\text{env,des}},\;Q_{\text{inf,des}},\;Q_{\text{equip}}$ | 设计高温日围护结构传热、渗风显热与其他室内设备发热 | $\text{W}$ |
| $\text{SHR}_{\text{des}},\;\text{COP}_{\text{des}}$ | 设计工况下的 HVAC 冷却盘管显热比与制冷能效比 | 无量纲 |

### P21.RANGES
- 设计安全系数 $S_f$ 通常取 $1.10$ 至 $1.30$，常用值 $1.20$。自动定容的设计显热比 $\text{SHR}_{\text{des}}$ 位于 $0.60$ 至 $0.80$，默认 $0.80$。高种植密度植物工厂中，除湿机引入的显热占设计冷负荷的 $15\%$ 至 $30\%$，忽略除湿机全热回排会使 HVAC 装机容量偏小。

### P21.LOGIC
除湿机的蒸发器与冷凝器均位于栽培室内。水汽在蒸发器凝结释放的汽化潜热，连同压缩机与风机的全部电耗，最终以显热形式排入栽培室空气。瞬态积分需要能量闭合。模型先对除湿速率与电耗显热通道分别施加一阶滞后，再用步末实际凝结水量乘以汽化潜热，加上实际电耗显热，合成 $Q_{\text{DH,act}}$。自动定容按先除湿机、后 HVAC 的顺序求解。除湿机按单周期收获前最大作物蒸腾速率叠加设计日渗风湿负荷定容；HVAC 将设计日除湿机排入的显热与潜热差项纳入显冷平衡，按设计显热比与能效比反算额定压缩机功率。

## P22 作物蒸腾速率与光暗响应

### P22.TAKE
作物蒸腾速率与单位面积干重、饱和水汽压差、光照及生育阶段成正比，栽培室湿负荷随生长周期逐步上升。

### P22.F1
$$
E_{\text{trans}} = k_E\,\max(X_d,\; 0)\,\max(\text{VPD},\; 0)\,A_{\text{canopy}}\,f_{\text{light}}\,f_{\text{stage}}
$$

### P22.F2
$$
f_{\text{light}} = \begin{cases} \min\!\left(1.0,\;\dfrac{I_{\text{PAR}}}{I_{\text{PAR,ref}}}\right), & I_{\text{PAR}} > 0 \\ f_{\text{dark}}, & I_{\text{PAR}} = 0 \end{cases}
$$

### P22.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $E_{\text{trans}}$ | 栽培室冠层作物蒸腾速率 | $\text{kg/s}$ |
| $k_E$ | 单位干重、单位饱和水汽压差下的比蒸腾系数 | $(\text{s}\cdot\text{kPa})^{-1}$ |
| $X_d$ | 单位冠层面积干重 | $\text{kg/m}^2$ |
| $f_{\text{light}},\;f_{\text{dark}}$ | 光暗气孔导度调节系数与暗期气孔导度保留比例 | 无量纲 |
| $I_{\text{PAR,ref}}$ | 气孔导度达到饱和时的参考光合有效辐射 | $\text{W/m}^2$ |
| $f_{\text{stage}}$ | 生长阶段修正系数（单阶段叶菜模型取 $1.0$） | 无量纲 |

### P22.RANGES
- 叶菜比蒸腾系数 $k_E$ 的物理范围为 $0.5\times 10^{-4}$ 至 $5.0\times 10^{-4}\;(\text{s}\cdot\text{kPa})^{-1}$。常规生菜取 $1.0\times 10^{-4}\;(\text{s}\cdot\text{kPa})^{-1}$，收获前蒸腾潜热处于冠层表面能量平衡范围内。暗期气孔导度保留比例 $f_{\text{dark}}$ 位于 $0.10$ 至 $0.15$，参考光合有效辐射 $I_{\text{PAR,ref}}$ 取 $50\;\text{W/m}^2$。模型以栽培室空气温度近似叶片温度，光期冠层温升 $0.5$ 至 $2\;^\circ\text{C}$ 会使计算蒸腾速率偏低几个百分点。

### P22.LOGIC
耦合蒸腾模型将作物蒸腾速率表示为单位面积干重、VPD 与光暗气孔响应的乘积，作物生长与栽培室湿负荷由此联动。单位面积干重 $X_d$ 随生长周期逐日积累，栽培室湿负荷从移栽初期低谷上升至收获前最大值。固定日耗水量假设忽略了湿负荷的周期波动。暗期叶片气孔保持部分张开，角质层蒸腾与残留气孔导度维持暗期水汽排放。模型引入暗期保留比例 $f_{\text{dark}}$，依据 Caird 等（2007）与 Kim 等（2004）对植物工厂生菜暗期蒸腾的实测研究设定。

## P23 作物单状态光合作用模型

### P23.TAKE
冠层光合速率用矩形双曲线描述光照与二氧化碳的协同限制，指数项刻画冠层闭合程度。

### P23.F1
$$
\phi = \left(1 - e^{-c_{pl} X_d}\right)\frac{c_{\text{rad}}\,I_{\text{PAR}}\,f(T_z)\,(\rho_{\text{CO}_2} - \Gamma)}{c_{\text{rad}}\,I_{\text{PAR}} + f(T_z)\,(\rho_{\text{CO}_2} - \Gamma)}
$$

### P23.F2
$$
f(T_z) = \max\!\left(0,\; -c_1 T_z^2 + c_2 T_z - c_3\right)
$$

### P23.F3
$$
\rho_{\text{CO}_2} = \text{CO}_{2,\text{ppm}}\times 10^{-6}\,\frac{M_{\text{CO}_2}}{V_m(T_z, P_{\text{atm}})}, \qquad V_m = 22.414\,\frac{T_z + 273.15}{273.15}\,\frac{101.325}{P_{\text{atm}}}
$$

### P23.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $\phi$ | 单位冠层面积总光合速率（以二氧化碳质量计） | $\text{kg}/(\text{m}^2\cdot\text{s})$ |
| $c_{pl}$ | 冠层比叶面积与消光系数的乘积（光截获系数） | $\text{m}^2/\text{kg}$ |
| $c_{\text{rad}}$ | 冠层光利用效率（弱光初始斜率） | $\text{kg/J}$ |
| $f(T_z)$ | 冠层羧化与气孔导度温度响应函数 | $\text{m/s}$ |
| $\rho_{\text{CO}_2},\;\Gamma$ | 栽培室二氧化碳质量浓度与二氧化碳补偿点 | $\text{kg/m}^3$ |
| $M_{\text{CO}_2},\;V_m$ | 二氧化碳摩尔质量（$44.01\;\text{g/mol}$）与温压修正气体摩尔体积 | $\text{g/mol},\;\text{L/mol}$ |

### P23.RANGES
- Van Henten（2003）生菜生理参数为 $c_{pl} = 53.0\;\text{m}^2/\text{kg}$、$\Gamma = 5.2\times 10^{-5}\;\text{kg/m}^3$、$c_1 = 5.11\times 10^{-6}\;\text{m/(s}\cdot^\circ\text{C}^2)$、$c_2 = 2.30\times 10^{-4}\;\text{m/(s}\cdot^\circ\text{C})$、$c_3 = 6.29\times 10^{-4}\;\text{m/s}$。植物工厂二氧化碳设定浓度通常维持在 $800$ 至 $1200\;\text{ppm}$，冠层光利用效率 $c_{\text{rad}}$ 的标定区间见下一页。

### P23.LOGIC
单状态干重生长模型源自 Van Henten（2003）生菜动力学模型。干重指数项 $1 - e^{-c_{pl} X_d}$ 刻画冠层闭合，矩形双曲线整合光照与二氧化碳的协同限制。栽培室光照较弱时，总光合速率由入射光能 $c_{\text{rad}} I_{\text{PAR}}$ 主导；光照充足时，总光合速率受温度响应 $f(T_z)$ 与二氧化碳有效浓度 $\rho_{\text{CO}_2} - \Gamma$ 共同约束。温度响应二次多项式在约 $22.5\;^\circ\text{C}$ 达到峰值，在 $42\;^\circ\text{C}$ 以上归零。二氧化碳体积分数通过理想气体状态方程转换为质量浓度，保持量纲一致。

## P24 作物呼吸作用与干重鲜重积分

### P24.TAKE
单位面积干重按光合固定量减去呼吸消耗量逐步积分，呼吸速率随温度按 Q10 等于 2 的指数规律变化，收获时按干物质率换算鲜重。

### P24.F1
$$
R_d = c_{\text{resp}}\,\max(X_d,\; 0)\cdot 2^{(T_z - 25)/10}
$$

### P24.F2
$$
\frac{dX_d}{dt} = c_{\alpha\beta}\,\phi - R_d
$$

### P24.F3
$$
Y_{\text{fresh,cycle}} = \frac{X_{d,\text{harvest}}\,A_{\text{canopy}}}{f_{\text{DM}}}
$$

### P24.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $R_d$ | 单位冠层面积维持呼吸消耗速率 | $\text{kg}/(\text{m}^2\cdot\text{s})$ |
| $c_{\text{resp}}$ | 参考温度 $25\;^\circ\text{C}$ 下的比维持呼吸系数 | $\text{s}^{-1}$ |
| $c_{\alpha\beta}$ | 二氧化碳同化量转化为干重的质量折算系数 | 无量纲 |
| $X_{d,\text{harvest}}$ | 生长周期结束收获时的单位面积干重 | $\text{kg/m}^2$ |
| $f_{\text{DM}}$ | 收获期干物质率（干重占鲜重之比） | 无量纲 |
| $Y_{\text{fresh,cycle}}$ | 单生长周期收获的鲜重 | $\text{kg}$ |

### P24.RANGES
- 干重折算系数 $c_{\alpha\beta} = 0.544$，参考呼吸系数 $c_{\text{resp}} = 2.65\times 10^{-7}\;\text{s}^{-1}$，移栽初始干重 $X_{d,0}$ 约为 $0.002$ 至 $0.005\;\text{kg/m}^2$。叶菜干物质率 $f_{\text{DM}}$ 位于 $0.04$ 至 $0.06$（典型值 $0.05$）。依据 Kozai 等（2016）植物工厂生菜年产量带（$30$ 至 $60\;\text{kg}$ 鲜重$/(\text{m}^2\cdot\text{年})$），人工光栽培下的冠层光利用效率 $c_{\text{rad}}$ 典型标定值为 $3.0\times 10^{-9}$ 至 $4.5\times 10^{-9}\;\text{kg/J}$（基准值 $3.5\times 10^{-9}\;\text{kg/J}$，对应全周期光能利用效率约 $1.22\;\text{g}$ 干重$/\text{MJ}$ 入射 PAR）。

### P24.LOGIC
维持呼吸速率遵循 van't Hoff $Q_{10} = 2$ 温度响应定律（Thornley 和 Johnson，2000）。栽培室温度每升高 $10\;^\circ\text{C}$，呼吸消耗翻倍；暗期无光合输入时，干重出现小幅净回落。净干重增长率等于光合干重转化项与呼吸消耗项之差，在 $600\;\text{s}$ 物理步长内积分推进。每个生长周期结束时，模型按干物质率换算收获鲜重，并将干重重置为移栽初始干重。温室原始参数 $c_{\text{rad}} = 1.0\times 10^{-8}\;\text{kg/J}$ 对应的初始量子产额为 $0.0497\;\text{mol/mol}$，接近 Bjorkman 和 Demmig（1987）给出的 C3 植物叶片理论极限（$0.052$ 至 $0.057\;\text{mol/mol}$）。直接将温室原始参数 $c_{\text{rad}}$ 用于植物工厂会高估产量，需按植物工厂实测产量带重新标定 $c_{\text{rad}}$。

## P25 光伏组件工作温度与最大功率点

### P25.TAKE
光伏组件最大功率点电流随太阳辐射线性变化，电压随太阳辐射对数下降并随组件温度衰减，组件温度按标称工作电池温度估算。

### P25.F1
$$
T_{\text{cell}} = T_{\text{ext}} + \frac{\text{NOCT} - 20}{800}\,G
$$

### P25.F2
$$
I_{\text{mp}} = I_{\text{mp,STC}}\,\frac{G}{1000}, \qquad k_v = \operatorname{clamp}\!\left(\frac{V_{\text{mp,STC}}}{V_{\text{oc,STC}}}\left[1 + 0.03\ln\!\left(\frac{\max(G,\; 1)}{1000}\right)\right],\; 0.50,\; 0.95\right)
$$

### P25.F3
$$
P_{\text{mod,MPP}} = I_{\text{mp}}\,\left(V_{\text{oc,STC}}\,k_v\right)\,\max\!\left(0,\; 1 + \gamma_{P_{\text{mp}}}(T_{\text{cell}} - 25)\right)
$$

### P25.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $T_{\text{cell}}$ | 光伏电池片工作温度 | $^\circ\text{C}$ |
| $\text{NOCT}$ | 标称工作电池温度（$800\;\text{W/m}^2$、$20\;^\circ\text{C}$ 下的稳态板温） | $^\circ\text{C}$ |
| $G$ | 光伏组件平面入射太阳辐射 | $\text{W/m}^2$ |
| $I_{\text{mp,STC}},\;V_{\text{mp,STC}},\;V_{\text{oc,STC}}$ | 标准测试条件（STC：$1000\;\text{W/m}^2$、$25\;^\circ\text{C}$）下的最大功率点电流、电压与开路电压 | $\text{A},\;\text{V}$ |
| $k_v$ | 计及低太阳辐射对数压降后的最大功率点电压比 | 无量纲 |
| $\gamma_{P_{\text{mp}}}$ | 光伏组件铭牌最大功率温度系数 | $\text{K}^{-1}$ |
| $P_{\text{mod,MPP}}$ | 单块光伏组件在当前气象条件下的直流最大功率点输出 | $\text{W}$ |

### P25.RANGES
- 主流单晶硅光伏组件的 NOCT 位于 $42$ 至 $46\;^\circ\text{C}$。最大功率温度系数 $\gamma_{P_{\text{mp}}}$ 位于 $-0.0025$ 至 $-0.0040\;\text{K}^{-1}$，TOPCon 与异质结（HJT）组件接近 $-0.0026$ 至 $-0.0030\;\text{K}^{-1}$，PERC 组件接近 $-0.0035\;\text{K}^{-1}$。在标准测试条件 $G = 1000\;\text{W/m}^2$、$T_{\text{cell}} = 25\;^\circ\text{C}$ 下，单组件输出等于铭牌功率 $V_{\text{mp,STC}} I_{\text{mp,STC}}$。

### P25.LOGIC
光伏组件发电模型基于简化单二极管等效电路推导，描述太阳辐射对光生电流与对数电压的影响，以及电池升温引起的功率衰减。电池片工作温度按 IEC 61215 标称工作电池温度（NOCT）稳态热平衡关系计算。温度衰减采用组件铭牌给出的单一最大功率温度系数 $\gamma_{P_{\text{mp}}}$。最大功率温度系数已包含开路电压、短路电流与填充因子的综合温度效应，避免分别叠加电流与电压温度系数时漏计填充因子温降。

## P26 光伏阵列直流到交流输出链

### P26.TAKE
光伏阵列交流功率由组件数量、单组件最大功率、低太阳辐射修正、逆变器效率、系统平衡系数与年均衰减率连乘得到。

### P26.F1
$$
P_{\text{peak}} = \frac{A_{\text{PV}}}{a_{\text{PV}}}, \qquad N_{\text{mod}} = \frac{1000\,P_{\text{peak}}}{V_{\text{mp,STC}}\,I_{\text{mp,STC}}}
$$

### P26.F2
$$
P_{\text{PV,AC}}(h) = \frac{N_{\text{mod}}\,P_{\text{mod,MPP}}(h)}{1000}\,\eta_{\text{rel}}(G)\,\eta_{\text{inv}}\,\eta_{\text{sys}}\,(1 - d_{\text{PV}})^y
$$

### P26.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $A_{\text{PV}},\;a_{\text{PV}}$ | 光伏阵列面积与每千瓦峰值装机占地面积 | $\text{m}^2,\;\text{m}^2/\text{kWp}$ |
| $P_{\text{peak}},\;N_{\text{mod}}$ | 光伏阵列装机峰值功率与等效组件数量 | $\text{kWp}$、块 |
| $\eta_{\text{rel}}(G)$ | 逆变器与组件在低太阳辐射下的相对效率修正系数 | 无量纲 |
| $\eta_{\text{inv}},\;\eta_{\text{sys}}$ | 逆变器额定转换效率与直流侧系统平衡系数 | 无量纲 |
| $d_{\text{PV}},\;y$ | 光伏组件年均功率衰减率与运行年份序号 | $\text{yr}^{-1}$、年 |
| $P_{\text{PV,AC}}(h)$ | 第 $h$ 小时并入交流母线的光伏阵列净发电功率 | $\text{kW}$ |

### P26.RANGES
- 主流晶体硅光伏组件每千瓦峰值占地面积 $a_{\text{PV}}$ 约为 $4.2$ 至 $5.5\;\text{m}^2/\text{kWp}$（对应组件转换效率 $18\%$ 至 $24\%$）。商用组串式逆变器额定效率 $\eta_{\text{inv}}$ 位于 $0.95$ 至 $0.98$，系统平衡系数 $\eta_{\text{sys}}$ 位于 $0.86$ 至 $0.95$。光伏组件年均衰减率 $d_{\text{PV}}$ 位于 $0.4\%$ 至 $0.8\%/\text{年}$（N 型组件靠近下限），设计年限通常取 $20$ 至 $25\;\text{年}$。

### P26.LOGIC
光伏阵列先按光伏阵列面积与单位千瓦占地面积折算装机峰值功率和组件数量，再将单组件直流输出依次经低太阳辐射修正、逆变器转换、系统平衡损耗与年均功率衰减，折算为交流侧发电功率。低太阳辐射相对效率曲线 $\eta_{\text{rel}}(G)$ 在标准太阳辐射 $1000\;\text{W/m}^2$ 处锚定为 $1.0$，在 $200\;\text{W/m}^2$ 以下的阴天与晨昏时段体现并联漏电与逆变器低载效率下降。系统平衡系数 $\eta_{\text{sys}}$ 综合表征组件表面积灰、直流线缆压降与组串失配损失，口径与国际能源署光伏系统评估规范一致。

## P27 电池储能充放电守恒与功率约束

### P27.TAKE
电池荷电状态按充放电功率与充放电效率逐步更新，可充与可放功率受变流器额定功率、充放电倍率与荷电状态窗口共同限制。

### P27.F1
$$
\text{SOC}' = \text{SOC}^t\,(1 - \sigma\,\Delta t_h), \qquad P_{\text{cap}} = \min\!\left(C_{\text{rate}}\,E_{\text{now}},\; P_{\text{PCS}}\right)
$$

### P27.F2
$$
P_{\text{ch,max}} = \min\!\left(P_{\text{cap}},\;\frac{(\text{SOC}_{\max} - \text{SOC}')\,E_{\text{now}}}{\eta_{\text{ch}}\,\Delta t_h}\right), \qquad P_{\text{dis,max}} = \min\!\left(P_{\text{cap}},\;\frac{(\text{SOC}' - \text{SOC}_{\min})\,E_{\text{now}}}{\Delta t_h}\right)\eta_{\text{dis}}
$$

### P27.F3
$$
\text{SOC}^{t+1} = \text{SOC}' + \frac{P_{\text{ch}}\,\eta_{\text{ch}}\,\Delta t_h}{E_{\text{now}}} - \frac{P_{\text{dis}}\,\Delta t_h}{\eta_{\text{dis}}\,E_{\text{now}}}
$$

### P27.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $\text{SOC}^t,\;\text{SOC}_{\min},\;\text{SOC}_{\max}$ | 电池当前荷电状态（SOC）及允许运行上下限 | 无量纲 |
| $\sigma,\;\Delta t_h$ | 电池小时自放电率与调度时间步长（$1\;\text{h}$） | $\text{h}^{-1},\;\text{h}$ |
| $E_{\text{now}}$ | 计及当前健康状态后的电池可用容量（$E_{\text{bat}}\cdot\text{SOH}$） | $\text{kWh}$ |
| $C_{\text{rate}},\;P_{\text{PCS}}$ | 电池额定充放电倍率与变流器（PCS）额定功率上限 | $\text{h}^{-1},\;\text{kW}$ |
| $P_{\text{ch}},\;P_{\text{dis}}$ | 本小时从交流母线吸收的充电功率与向母线输出的放电功率 | $\text{kW}$ |
| $\eta_{\text{ch}},\;\eta_{\text{dis}}$ | 含变流器与内阻的单向充电效率与放电效率 | 无量纲 |

### P27.RANGES
- 磷酸铁锂（LFP）电池储能的单向充放电效率 $\eta_{\text{ch}}$ 与 $\eta_{\text{dis}}$ 通常位于 $0.92$ 至 $0.96$（对应往返效率 $85\%$ 至 $92\%$）。荷电状态工作区间通常设为 $\text{SOC}_{\min} = 0.10$ 至 $0.20$、$\text{SOC}_{\max} = 0.90$ 至 $0.95$。额定充放电倍率 $C_{\text{rate}}$ 常见取 $0.5\;\text{C}$ 至 $1.0\;\text{C}$，月自放电率约 $1\%$ 至 $3\%$（对应小时自放电率 $\sigma \approx 1.4\times 10^{-5}$ 至 $4.2\times 10^{-5}\;\text{h}^{-1}$）。

### P27.LOGIC
电池储能能量模型在每 $1\;\text{h}$ 调度步内先计入静置自放电，再按当前可用容量、倍率约束、变流器（PCS）额定功率与荷电状态窗口确定最大可充与可放功率。充电时交流侧功率乘以 $\eta_{\text{ch}}$ 存入电池，放电时电池按 $1/\eta_{\text{dis}}$ 释放能量向交流侧供电，往返效率 $\eta_{\text{rt}} = \eta_{\text{ch}}\eta_{\text{dis}}$ 由此闭合。模型限定同一小时内只允许充电或放电，电力流向符合变流器的运行约束。

## P28 电池储能双机制老化与寿命折算

### P28.TAKE
电池健康状态按循环老化与日历老化线性叠加，日历老化随服役时间平方根增长并随温度按阿伦尼乌斯关系加速。

### P28.F1
$$
\Delta N_{\text{eq}} = \frac{(P_{\text{ch}}\,\eta_{\text{ch}} + P_{\text{dis}}/\eta_{\text{dis}})\,\Delta t_h}{2\,E_{\text{bat}}}
$$

### P28.F2
$$
\text{SOH} = \max\!\left(1 - k_{\text{cyc}}\,N_{\text{eq}} - k_{\text{cal}}(T_{\text{bat}})\,\sqrt{t_m},\; 10^{-3}\right)
$$

### P28.F3
$$
k_{\text{cal}}(T_{\text{bat}}) = A_{\text{cal}}\exp\!\left(-\frac{E_a}{R\,(T_{\text{bat}} + 273.15)}\right), \qquad n_{\text{bat,eff}} = \min\!\left(n_{\text{bat}},\;\frac{N_{\text{life}}}{N_{\text{eq,yr}}}\right)
$$

### P28.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $\Delta N_{\text{eq}},\;N_{\text{eq}}$ | 单步与累计等效全循环次数 | 次 |
| $E_{\text{bat}}$ | 电池额定初始容量 | $\text{kWh}$ |
| $\text{SOH}$ | 电池当前健康状态（剩余容量占初始容量之比） | 无量纲 |
| $k_{\text{cyc}},\;k_{\text{cal}}(T_{\text{bat}})$ | 循环容量衰减系数与温度相关的日历老化系数 | $\text{次}^{-1},\;\text{月}^{-0.5}$ |
| $t_m,\;T_{\text{bat}}$ | 电池累计服役月数与电池舱运行温度 | 月、$^\circ\text{C}$ |
| $E_a,\;R$ | 日历老化阿伦尼乌斯表观活化能与通用气体常数（$8.314$） | $\text{J/mol},\;\text{J/(mol}\cdot\text{K)}$ |
| $n_{\text{bat,eff}},\;N_{\text{life}}$ | 经济折旧采用的有效电池寿命与循环寿命额定值 | 年、次 |

### P28.RANGES
- 磷酸铁锂电池达到寿命终点（$\text{SOH} = 0.80$）的额定循环寿命 $N_{\text{life}}$ 位于 $4000$ 至 $6000\;\text{次}$（对应 $k_{\text{cyc}} \approx 3.3\times 10^{-5}$ 至 $5.0\times 10^{-5}\;\text{次}^{-1}$）。依据 Keil 等（2016）$25\;^\circ\text{C}$ 与 $50\;^\circ\text{C}$ 锚点反算的日历老化表观活化能 $E_a$ 约为 $29\;\text{kJ/mol}$，电池舱运行温度 $T_{\text{bat}}$ 通常维持在 $20$ 至 $30\;^\circ\text{C}$，设计日历年限 $n_{\text{bat}}$ 为 $10$ 至 $15\;\text{年}$。

### P28.LOGIC
电池容量衰减由充放电吞吐引起的循环老化与电极界面副反应引起的日历老化线性叠加构成。日历老化随服役时间的平方根 $\sqrt{t_m}$ 演化。温度依赖系数 $k_{\text{cal}}(T_{\text{bat}})$ 依据 Keil 等（2016）对磷酸铁锂电芯在 $25\;^\circ\text{C}$ 与 $50\;^\circ\text{C}$ 下 9 个月加速老化的实测锚点构建阿伦尼乌斯关系，实验温度区间以外按边界值钳位。年化总成本核算中，电池有效折旧年限取设计日历年限与“额定循环寿命除以年等效循环次数”二者之小值，使频繁充放电场景下的电池更换成本按实际循环强度如实计入。

## P29 光伏阵列、电池储能与电网逐时调度规则

### P29.TAKE
光伏阵列发电优先供给栽培室负荷，多余电力为电池储能充电或上网，谷电时段只在峰谷电价比高于往返效率倒数时充电。

### P29.F1
$$
P_{\text{load}}(h) + P_{\text{ch}}(h) + P_{\text{exp}}(h) = P_{\text{PV,AC}}(h) + P_{\text{dis}}(h) + P_{\text{imp}}(h)
$$

### P29.F2
$$
p_{\text{peak}} > \frac{p_{\text{valley}}}{\eta_{\text{ch}}\,\eta_{\text{dis}}}
$$

### P29.F3
$$
E_{\text{SOC,diff}} = \left(\text{SOC}_{\text{end}} - \text{SOC}_{\text{init}}\right)E_{\text{now,end}}
$$

### P29.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $P_{\text{load}}(h)$ | 第 $h$ 小时栽培室所有用电设备聚合总负荷 | $\text{kW}$ |
| $P_{\text{imp}}(h),\;P_{\text{exp}}(h)$ | 第 $h$ 小时向外部电网购电功率与余电上网功率 | $\text{kW}$ |
| $p_{\text{peak}},\;p_{\text{valley}}$ | 分时电价中的峰时段电价与谷时段电价 | $\text{USD/kWh}$ |
| $\text{SOC}_{\text{init}},\;\text{SOC}_{\text{end}}$ | 全年仿真起始时刻与结束时刻的电池荷电状态 | 无量纲 |
| $E_{\text{SOC,diff}}$ | 全年仿真首尾电池储能量差值（用于年电量守恒对账） | $\text{kWh}$ |

### P29.RANGES
- 当电池往返效率 $\eta_{\text{ch}}\eta_{\text{dis}}$ 为 $0.85$ 至 $0.90$ 时，峰谷电价之比需高于 $1.11$ 至 $1.18$ 才具备低谷充电、高峰放电的经济收益。全年仿真初始荷电状态 $\text{SOC}_{\text{init}}$ 通常取 $0.50$，并网策略可按地区规定切换为允许余电上网或零上网。

### P29.LOGIC
光伏阵列、电池储能与外部电网的逐时调度以自发自用优先、低谷充电与高峰放电辅助、外部电网兜底平衡为原则，每小时满足交流母线功率守恒。光伏阵列发电优先供给栽培室负荷，多余电力依次为电池储能充电或余电上网；禁止上网时，多余电力被弃用。光伏出力不足时，系统在谷电时段用低价网电为电池充电。当峰谷价差高于电池往返损耗门槛 $p_{\text{peak}} > p_{\text{valley}}/(\eta_{\text{ch}}\eta_{\text{dis}})$ 时，系统执行低谷充电、高峰放电，在峰电与平电时段调用电池放电削减网购电功率。全年仿真结束时，模型对起止荷电状态差额 $E_{\text{SOC,diff}}$ 执行边界对账，消除净消耗初始储电引起的成本偏差。

## P30 年化总成本与单位产量经济指标

### P30.TAKE
年化总成本由光伏阵列与电池储能投资的年化值、固定运维费用与全年净电费构成，再除以全年用电量与年收获鲜重得到单位成本指标。

### P30.F1
$$
\text{CRF}(i, n) = \frac{i\,(1 + i)^n}{(1 + i)^n - 1}
$$

### P30.F2
$$
\begin{aligned}C_{\text{grid,net}} &= \sum_{h=1}^{8760} P_{\text{imp}}(h)\,p_h\,\Delta t_h - \sum_{h=1}^{8760} P_{\text{exp}}(h)\,p_{\text{exp}}\,\Delta t_h \\ &\quad + \sum_{m=1}^{12} P_{\text{imp,max},m}\,c_{\text{dem}}\end{aligned}
$$

### P30.F3
$$
C_{\text{yr}} = \text{CRF}(i, n_{\text{PV}}) I_{\text{PV}} + \text{CRF}(i, n_{\text{bat,eff}}) I_{\text{bat}} + C_{\text{OM}} + C_{\text{grid,net}}
$$

### P30.F4
$$
c_{\text{elec}} = \frac{C_{\text{yr}}}{E_{\text{load,yr}}}, \qquad \text{SEC} = \frac{E_{\text{load,yr}}}{Y_{\text{fresh}}}, \qquad c_{\text{yield}} = \frac{C_{\text{yr}}}{Y_{\text{fresh}}}
$$

### P30.PARAMS
| 符号 | 物理含义 | 单位 |
|---|---|---|
| $\text{CRF}(i, n)$ | 折现率 $i$、寿命 $n$ 年对应的资本回收系数 | $\text{yr}^{-1}$ |
| $I_{\text{PV}},\;I_{\text{bat}}$ | 光伏阵列与电池储能的初始总投资 | $\text{USD}$ |
| $C_{\text{OM}},\;C_{\text{grid,net}}$ | 光伏阵列与电池储能年均固定运维费用、全年净电费（含月度需量电费） | $\text{USD/yr}$ |
| $P_{\text{imp,max},m},\;c_{\text{dem}}$ | 第 $m$ 个月最大网购电功率与月度需量电价 | $\text{kW},\;\text{USD/(kW}\cdot\text{月)}$ |
| $E_{\text{load,yr}}$ | 植物工厂全年总用电量 | $\text{kWh/yr}$ |
| $c_{\text{elec}},\;\text{SEC},\;c_{\text{yield}}$ | 单位用电成本、单位产量能耗与单位产量成本 | $\text{USD/kWh},\;\text{kWh/kg},\;\text{USD/kg}$ |

### P30.RANGES
- 工程经济评估常用实际折现率 $i$ 位于 $4\%$ 至 $8\%$，光伏阵列设计年限 $n_{\text{PV}}$ 取 $20$ 至 $25\;\text{年}$，年固定运维费率约占初始投资的 $1\%$ 至 $2\%$。无光伏阵列与电池储能的生菜植物工厂单位产量能耗 $\text{SEC}$ 通常位于 $7$ 至 $15\;\text{kWh/kg}$ 鲜重，能量利用效率（EUE）与单位产量能耗互为倒数关系。

### P30.LOGIC
年化总成本核算采用等年值资本回收系数（CRF），把光伏阵列与电池储能的初始投资按各自寿命折算为年化成本，与年固定运维费用和全年净电费合并为年化总成本 $C_{\text{yr}}$。电费项包含逐时电量电费、余电上网收益与月度最大需量电费，电池储能削峰对需量电费的节约在账目中单独体现。年化总成本分别除以全年总用电量与年收获鲜重，得到单位用电成本与单位产量成本，并与单位产量能耗一起用于横向比较不同光周期、建筑围护结构与光伏阵列及电池储能配置方案。

## CLOSING 模型链与建模边界

### CLOSING.EYEBROW
全文总结

### CLOSING.TAKE
栽培室温度与含湿量是环境模型的核心状态量，单位面积干重是耦合作物与环境的状态量。三个状态量在 600 s 物理步长内按固定顺序推进。

### CLOSING.SUMMARY
| 核心模块 | 物理耦合机制 |
|---|---|
| 作物生理 | 作物蒸腾速率由单位面积干重、饱和水汽压差与光暗响应决定，干重由光合固定量与呼吸消耗量之差积分得到。 |
| 栽培室环境 | 栽培室热湿平衡将 LED 照明发热、HVAC 与除湿机出力、建筑围护结构传热、渗风与作物蒸腾潜热汇总为温度与含湿量的变化率。 |
| 供能系统 | 光伏阵列、电池储能与外部电网在逐时尺度上平衡植物工厂用电，并核算单位产量能耗、单位用电成本与单位产量成本。 |

### CLOSING.BOUNDARY_LABEL
已知简化与建模边界

### CLOSING.BOUNDARY
| 序号 | 简化假设与适用边界 |
|---|---|
| 01 | 栽培室按单区均匀混合控制体建模，无窗密闭设计下太阳辐射透射得热取零。 |
| 02 | 栽培室二氧化碳浓度按设定值保持恒定，不做动态质量平衡。 |
| 03 | 叶片温度近似等于栽培室空气温度，光期计算蒸腾速率因此偏低几个百分点。 |
| 04 | 作物生长采用单状态干重模型，冠层光利用效率按植物工厂实测产量带标定。 |
| 05 | 电池日历老化的温度关系在标定区间以外按边界值钳位。 |

## LABELS

### LABELS.TAG_TAKE
总述

### LABELS.TAG_SUMMARY
总结

### LABELS.FORMULA
核心公式

### LABELS.PARAMS
参数含义

### LABELS.RANGE
取值范围

### LABELS.LOGIC
公式逻辑与来源

### LABELS.STATEMENT
核心陈述

### LABELS.FOOTER
VFED 物理模型与协同仿真
