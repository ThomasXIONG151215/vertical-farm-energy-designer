# R28 Layer C — vfed 2R2C 墙体热质量 vs ASHRAE 140 BESTEST 对拍报告

- 生成时间: 2026-12-18 22:48
- 被测对象: vfed 单区 ODE 建筑热湿内核 (`vfed/physics/ode.py` + `vfed/physics/envelope.py`，engine 恒温控制)
- R28 2R2C 墙体热质量: wall_rc_nodes=2，timestep 60 s（600 s 控制粒度下理想大容量恒温器 + 轻空气节点的饱和钳位守恒回写会发散，见实现报告），U_wall_A=直接通道语义（窗+屋顶），墙体路径经质量节点 g_em/g_im
- 气象: Denver Intl AP 725650 TMY3 EPW（energyplus.net 免费分发，与 LBNL BESTEST `.mos` 同源）；南立面 POA（各向同性天空，ρg=0.2）直填 `shortwave_radiation` 列；年 POA/GHI 比 = 0.768
- 运行方式: 双年拼接（第一年洗掉 T_light 初值，第二年取数）；timestep 60 s；Q_HVAC_W 经 monkeypatch 抓取热流量（timeseries 只有电耗）；恒温器理想化 deadband=0
- 内扰: ASHRAE 140-2020 规定 200 W = 80 W 对流 + 120 W 辐射。harness 把两份都注入房间热平衡：80 W 对流走 LED 通道进空气节点；120 W 辐射→2R2C 质量节点（step_mass 源项）。
- 标定状态: 本模式的参数集在 80 W 内扰（只有对流份额）下标定。harness 从 2026-12-18 起注入完整 200 W。参数集没有重新标定，下表的 OUT 不能直接读作模型能力。
- ODE 钳位: 仅本 harness 路径 T_max=90 °C（`vfed.physics.ode._DEFAULT_T_MAX` 覆盖，生产默认 60 不变）
- 参考值出处: ASHRAE/ANSI Standard 140-2020 reference ranges, mirrored from the LBNL modelica-buildings BESTEST package (issues #3005/#3396); geometry per Case600FF.mo base class.

### 几何与折算

BESTEST single zone: 6 m x 8 m x 2.7 m (floor 48 m2, volume 129.6 m3); south glazing 12 m2 (6x2 m, frameless).  U_wall_A folds opaque walls (63.6 m2, U~0.51), roof (48 m2, U~0.32) and window (12 m2, U~3.07) into one conduction channel: 600: 63.6*0.512+48*0.318+12*3.07 = 85 W/K; 900: 63.6*0.509+48*0.318+12*3.07 = 84.7 W/K.  Infiltration: 0.414 ACH altitude-corrected mass flow 0.0149 kg/s -> ach=0.346 at rho_air=1.2.

## 通过数汇总

参考区间是各验证工具结果的跨工具范围。验收限值是 Standard 140 的通过/不通过界限，只对年供暖量与年供冷量定义。峰值功率与自由浮动温度没有验收限值，记为「—」。

| Case | 指标数 | 参考区间通过 | 有验收限值的指标数 | 验收限值通过 |
|---|---|---|---|---|
| 600 | 4 | 0 | 2 | 0 |
| 600FF | 3 | 2 | 0 | 0 |
| 900 | 4 | 0 | 2 | 1 |
| 900FF | 3 | 0 | 0 | 0 |

## Case 600（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.80, C_mass=535, g_im=400, g_em=35.8）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 18.196 | 14.374 … 16.214 | OUT | 13.500 … 17.928 | OUT |
| annual cooling (GJ) | 29.918 | 19.555 … 22.185 | OUT | 18.000 … 24.588 | OUT |
| peak heating (kW) | 3.648 | 3.020 … 3.359 | OUT | — | — |
| peak cooling (kW) | 7.965 | 5.422 … 6.481 | OUT | — | — |

第二年有供暖的小时数: 4263 h；有供冷的小时数: 5002 h。

## Case 600FF（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.80, C_mass=535, g_im=400, g_em=35.8）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | -11.21 | -13.8 … -9.9 | PASS | — | — |
| annual max T (degC) | 66.09 | 62.4 … 68.4 | PASS | — | — |
| annual mean T (degC) | 26.84 | 24.3 … 26.1 | OUT | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）

## Case 900（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.78, C_mass=3966, g_im=1000, g_em=28.0）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 7.824 | 4.964 … 6.530 | OUT | 3.744 … 8.208 | PASS |
| annual cooling (GJ) | 18.438 | 8.161 … 9.770 | OUT | 8.460 … 9.360 | OUT |
| peak heating (kW) | 3.097 | 2.443 … 2.778 | OUT | — | — |
| peak cooling (kW) | 6.368 | 2.556 … 3.376 | OUT | — | — |

第二年有供暖的小时数: 2602 h；有供冷的小时数: 6211 h。

## Case 900FF（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.78, C_mass=3966, g_im=1000, g_em=28.0）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | 2.70 | 0.6 … 2.2 | OUT | — | — |
| annual max T (degC) | 48.00 | 43.3 … 46.0 | OUT | — | — |
| annual mean T (degC) | 27.49 | 24.5 … 25.7 | OUT | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）


## 标定过程记录

R28 2R2C 标定记录在 80 W 内扰（只有对流份额）下得到：自由浮动六项全部通过，受控年负荷出带，并且在 (k, eta, C_z, g_im, g_em) 的扫描范围内不敏感（约 20 组）。本轮注入 200 W，参数集没有重新标定。


## 归因初判

- **600 / annual heating (GJ)**: vfed=18.196（偏高，参考区间 14.374…16.214）；验收限值 13.500…17.928 也不通过。
- **600 / annual cooling (GJ)**: vfed=29.918（偏高，参考区间 19.555…22.185）；验收限值 18.000…24.588 也不通过。
- **600 / peak heating (kW)**: vfed=3.648（偏高，参考区间 3.020…3.359）。
- **600 / peak cooling (kW)**: vfed=7.965（偏高，参考区间 5.422…6.481）。
- **600FF / annual mean T (degC)**: vfed=26.842（偏高，参考区间 24.3…26.1）。
- **900 / annual heating (GJ)**: vfed=7.824（偏高，参考区间 4.964…6.530）。
- **900 / annual cooling (GJ)**: vfed=18.438（偏高，参考区间 8.161…9.770）；验收限值 8.460…9.360 也不通过。
- **900 / peak heating (kW)**: vfed=3.097（偏高，参考区间 2.443…2.778）。
- **900 / peak cooling (kW)**: vfed=6.368（偏高，参考区间 2.556…3.376）。
- **900FF / annual min T (degC)**: vfed=2.701（偏高，参考区间 0.6…2.2）。
- **900FF / annual max T (degC)**: vfed=47.996（偏高，参考区间 43.3…46.0）。
- **900FF / annual mean T (degC)**: vfed=27.491（偏高，参考区间 24.5…25.7）。


## 方法边界（结构性局限，改配置不可消除）

- 2R2C 用一个集总质量节点表示墙体；eta_solar 与 g_im / g_em 是有效集总参数，不是 140 构造的物理量。
- 标定记录（80 W 内扰）：受控年负荷在 (k, eta, C_z, g_im, g_em) 的扫描范围内不敏感。
- 本模式需要 dt = 60 s：dt = 600 s 时两个受控 case 都发散，dt = 300 s 时 Case 600 年供暖 +57.9 %（exp_timestep_convergence.py --modes rc）。
- 无外表面太阳吸收（sol-air）与天空长波模型。
- 单平面太阳：南立面 POA 精确等效 600/900 单一南窗；620/610/630 结构上不可复现。
- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位。
- 参考区间为 LBNL 镜像单源（140-2020 版参数），原版 NREL/TP-472-6231 未核对。


## 复现

```bash
python benchmarks/bestest/run_bestest.py
```

标定探测：`--only 600FF --cz 500 700 900`；R28 2R2C 模式：`--rc`（可用 `--k 0.8 0.866 1.0` / `--cmass` / `--gim` / `--gem` 探针）；R28 step-3 2R3C 模式：`--rc3`（`--cs` / `--gsa` / `--gsm` / `--fs` / `--modband` 探针）；R28 step-6 1-D FD 模式：`--fd`（`--nodes` 探针）；步长收敛：`python benchmarks/bestest/exp_timestep_convergence.py`；内扰注入核对：`python benchmarks/bestest/run_bestest.py --gain-check`；详见 `benchmarks/bestest/README.md`。
