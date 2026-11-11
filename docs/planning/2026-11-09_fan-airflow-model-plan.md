# 风机风量解绑改造（HVAC / DEH 空气侧流量自由度）——实施定稿

日期：2026-11-09（定稿）／2026-11-10（实施完成）
状态：**已实施完成**（F1/F2/F3 全部落地，全量 1337 passed，零漂移 oracle 不变）
前置：自定义运营 Wave 6（owns 机制，commit 97d962c/2b00e89）、econ_flow_m3h 链路（2026-11-09 落地）

## 1. 背景与动机

自定义运营第二阶段评审发现：HVAC 与 DEH 的风机功率是常量加法，风量不是模型变量。
策略无法表达"风机调速"这类运营动作，也无法看到调速的传热后果（显热比、凝结、水去除）。
本改造为 HVAC/DEH 增加空气侧流量自由度，风机与压缩机**解绑**（风量是独立控制维度）。

## 2. 三仿真器对照（定稿依据）

| 证据 | 来源 | 对本计划的意义 |
|---|---|---|
| 风机是被动组件："accepts the mass flow on its inlet node... passes it to the outlet node"；流量由空气系统/父对象决定 | EnergyPlus engineering-reference, air-system-fans.tex (Fan:SystemModel) | 解绑架构 = E+ 架构 |
| DX 线圈模型不含风机；风机用独立 Movers 组件、控制信号可为流量指令（FlowControlled_m_flow） | Modelica Buildings Library, Fluid/DXSystems + Fluid/Movers UsersGuide | 风机=独立组件+独立控制信号 |
| 功率修正曲线 f_power(f_flow)（连续控制必填）；多速风机定律 PowerRatio=f(N)^n，C3 通常=3 | E+ air-system-fans.tex | linear（EC 电机）与 cube（风机定律）双选项均有锚 |
| "the bypass factor is a function of the current mass flow rate only"（BF=exp(−NTU)，NTU=UA/(ṁcp)） | Modelica Buildings, DXSystems/Cooling/UsersGuide | F2 主耦合 BF(f)=BF_nom^(1/f) 的文献锚 |
| 变速模型最低转速比 minSpeRat（低于即停机）+ 迟滞 | Modelica Buildings DXSystems | f≥0.2 安全联锁的文献锚 |
| ZoneHVAC:Dehumidifier:DX 固定风量，WR/EF 双二次自变量仅 (T,RH) | EnergyPlus v9.5.0（本仓库移植来源） | DEH 水去除 E+ 曲线不动的口径依据（D4） |

TRNSYS 一手文档付费墙未获得；其组件式架构（Type 间以信号线传递空气质量流量）与上述两者一致，未作具体断言。

## 3. 设计决策（全部已裁决）

| 决策点 | 裁决 |
|---|---|
| D1 风机与压缩机 | **解绑**：flow_fraction 为设备接口独立输入；策略经 ZoneAction 独立命令风量 |
| D2 功率律 | linear 默认（EC 电机，P3-9 先例）；cube 可选（AMCA 203 / ASHRAE Fan Laws） |
| D3/D5-A HVAC SHR 耦合 | **BF(f) = BF_nom^(1/f)**（Modelica UACp 法：NTU∝1/ṁ → BF=exp(−NTU) → BF(f)=BF_nom^(1/f)）；t_coil_drop 维持常数；防冻结钳位降级为纯安全约束 |
| D4 DEH 水去除基础模型 | E+ 固定风量口径不动（smer/smer_curve/smer_map 保持额定标定权威） |
| DEH-B 流量耦合 | 统一旁通因子框架：wr(f) = f·(1−BF^(1/f))/(1−BF)，BF_RATED=0.15（4 排 DX 盘管锚，同 DynamicSHR.BF 默认；设备层常数，C2b 裁决③）；setpoint_modulation 标定模式不参与 |
| 安全联锁 | 压缩机运行时 f_proc = max(f, 0.2)（镜像 _SPEED_M_MIN 与真实 DX 低风量保护） |
| ZoneAction 字段 | hvac_flow_m3h / deh_flow_m3h（m³/h，None=绑定默认 f=m）；CONTROL_FIELDS tier-0，voids=()（设计风量在运行时仍是钳位上界，配置权威不失效，跟随 erv_flow_m3h 先例） |
| 绑定默认 | 设计风量已设且策略不干预时 f = m（运行时），idle → f = 0（延续 P2-7 语义） |
| 风机独立运转 | 启用：压缩机关 + f>0 → P_elec = fan_w，得热入房，无潜热（AHU/VAV 真实工作区） |
| 零漂移 | 设计风量 None（默认）= legacy 常量风机分支，逐位等于改造前 |

## 4. 实施记录（as-built）

### F1 风机能耗层

**配置契约**（project.py）：
- HVACConfig 新增 `hvac_flow_m3h: Optional[float] = None` + `fan_power_law: str = "linear"`；
- DEHConfig 新增 `deh_flow_m3h` + `fan_power_law`；
- 两类 `__post_init__` fail-fast 校验：law ∈ {linear, cube}；flow 为 None 或 > 0；
- presets.py 经 delta-dict + 默认继承自动流通（无需改动）；PARAM_PATH_MAP 未加（F1 不 sweepable）。

**设备接口**（hvac.py / dehumidifier.py）：
- `__init__` 新增 `flow_m3h` / `fan_power_law`（校验同 config；存 `self.flow_design_m3h` / `self.fan_power_law`）；
- `step()` 新增 `flow_fraction_override: Optional[float] = None`；
- 流量解析三路径：
  1. legacy（设计风量 None）：fan_w = fan_power_w 常量（逐位等于旧代码）；override 传入则 ValueError；
  2. 绑定默认（设计已设 + override None）：f = mod if mod>0 else 0；
  3. 解绑（override 给定）：f = clamp(ov, 0, 1)，与压缩机状态无关；
- fan_w = fan_power_w × f（linear）或 × f³（cube）；制冷/制热/电阻/除霜全分支的 fan 项改用 fan_w；
- 风机独立运转分支：`fan_only = f>0 and mod<=0` → Q_target = P_elec = fan_w，无潜热（DEH 侧滞后链照常步进）；
- 返回 dict 新增 `flow_fraction` / `fan_w` 键；`P_elec_W` 计电条件改为 `(mod > 0.0 or fan_only)`。

**接线**（engine.py）：设备构造注入 flow_m3h/fan_power_law；满负荷审计阈值验证后不改（f≤1 保证 fan_w≤fan_power_w，上界仍有效）。

### F2 流量-过程耦合层

**psychrometrics.py**：新函数 `moist_air_density(temp_c, ah, pressure_kpa)`（ASHRAE Fundamentals Ch.1 湿空气密度）。

**shr.py**：
- `calc_shr` / `calc_shr_fallback` 新增 `bf: Optional[float] = None` 参数（None → 用 self.BF，逐位不变）；
- 新方法 `condensate_transport(T_return, RH_return, T_supply, bf=None) -> (dW, W_return)`：独立复现 BF-ADP 凝结链。

**hvac.py（制冷路径）**：
- BF 耦合：`f_proc = max(f_flow, 0.2)`；`bf_eff = BF if f_proc>=1 else BF**(1/f_proc)`；传入 shr 调用；
- 凝结上限改质量运输口径（仅设计风量已设且 cap=auto 时）：`coil_cap = ṁ_da × dW_transport`，其中 `ṁ_da = ρ_moist/(1+W_ret) × design_flow × f_proc/3600`；legacy 路径保留 5e-7×P_rated 口径逐位不变；
- 语义注意：设计风量已设时 f=1 的 cap 与 legacy **不同**（运输口径是物理升级，非 bug）；大流量下需求绑定，M 与 legacy 精确相等。

**dehumidifier.py（stock 路径，setpoint_modulation 除外）**：
- 模块常数 `_BF_RATED = 0.15`；
- 水去除流量因子：`f_proc = max(f, 0.2)`；`wr_flow = f_proc×(1−BF^(1/f_proc))/(1−BF)`，钳 [0,1]（f=1 精确 1.0 跳过 pow）；`m_dh *= wr_flow`；
- 效果锚：f=0.5 → wr=0.575（实测 effective_smer 比值 0.580）。

### F3 控制面

**control.py**：ZoneAction 新增 `hvac_flow_m3h` / `deh_flow_m3h`（13 个 tier-0 字段）；CONTROL_FIELDS 注册 tier-0 voids=()；docstring 更新（hvac_m/deh_m 语义=纯压缩机转速指令）。

**engine_loop.py**（hvac/deh 调用点）：策略流量 → `fraction = clamp(zone_flow, 0, design)/design` → `flow_fraction_override`；策略给流量但配置无设计风量 → RuntimeError（fail-fast，消息指明配置键）；owns 强制与 merge 语义由 Wave 6 泛型机制自动覆盖。

## 5. 测试证据

| 层 | 测试 | 结果 |
|---|---|---|
| test_42 设备层 | F1 17 个（三路径/功率律/钳位/fan-only/config 契约）+ F2 9 个（密度/bf 恒等/运输链/需求绑定逐位/运输绑定/expected-min 公式/DEH wr 因子/绑定默认恒等/legacy 恒等） | 48 passed |
| test_43 接线层 | F3 6 个：hvac/deh 缺设计风量 fail-fast；钳位逐位恒等（hash 相等）×2；fan-only 精确电量（1.68 kWh）；DEH 半流量 effective_smer ≈ 0.575× | 33 passed |
| test_47 | docstring 11→13 字段；oracle 不变 | 通过 |
| 全量 | `pytest -q --no-cov` | **1337 passed, 0 failed** |

零漂移：oracle（WIN 1764f7e6…/LINUX ede65ba0…）全程不变；默认配置（设计风量 None）走 legacy 分支逐位一致。

## 6. 文献锚

- EnergyPlus engineering-reference, air-system-fans.tex（Fan:SystemModel 被动组件语义、f_power 曲线、多速风机定律）
- Modelica Buildings Library: Fluid/Movers/UsersGuide（FlowControlled_m_flow、功率曲线族）；Fluid/DXSystems/Cooling/UsersGuide（BF=exp(−NTU) 流量函数、minSpeRat、蒸发器水膜再蒸发）
- AMCA 203 / ASHRAE Fan Laws（P ∝ N³）
- ASHRAE Fundamentals Ch.1（湿空气密度）
- EC 电机线性缩放：本仓库 P3-9（ERV/econ 风机口径）
- 609 项目 DEHController（poly_e 功率面 / setpoint_modulation 查表 / tau 升降滞后 的移植来源）

## 7. 与 609 生产模型的关系（定位）

609 的 DEH 模型是"对一台真实设备（ADL200）的标定孪生"（RF 残差、域外钳位、OOD 追踪）；
vfed 是"带控制维度的通用物理模型"。609 的 S_DH 是设定值→经验调制（模仿控制器行为）；
vfed 解绑后转速与风量是独立可命令的物理量。vfed 保留 setpoint_modulation 作为"标定回放"通道
（f=1 时水链逐位保真），新物理只在 flow 维度激活。

## 8. 已知边界与未来项

- 设计风量已设时 f=1 的凝结 cap 与 legacy 不同（运输口径替代常数口径）——物理升级，文档化接受；
- DEH 风机功率缩放是超出 E+ 的自有扩展（E+ 将风机能耗折叠进 EF 曲线），已在注释标注假设；
- DEH setpoint_modulation 模式：流量只作用风机功率与得热，查表过程不动（D4 延伸）；
- 未来项：停机水膜再蒸发（Modelica Evaporation）、E+ 式 4 阶多项式功率曲线、Fan:ComponentModel 级压力网络、DEH 光/暗双面功率（609 dual surface）；
- VFD 标定素材：git-ignored `user-gym/benchmarks/hvac_upgrades_report.md`。
