# R27 Layer C — vfed 单节点集总围护 vs ASHRAE 140 BESTEST 对拍报告

- 生成时间: 2026-12-18 22:47
- 被测对象: vfed 单区 ODE 建筑热湿内核 (`vfed/physics/ode.py` + `vfed/physics/envelope.py`，engine 恒温控制)
- 气象: Denver Intl AP 725650 TMY3 EPW（energyplus.net 免费分发，与 LBNL BESTEST `.mos` 同源）；南立面 POA（各向同性天空，ρg=0.2）直填 `shortwave_radiation` 列；年 POA/GHI 比 = 0.768
- 运行方式: 双年拼接（第一年洗掉 T_light 初值，第二年取数）；timestep 600 s；Q_HVAC_W 经 monkeypatch 抓取热流量（timeseries 只有电耗）；恒温器理想化 deadband=0
- 内扰: ASHRAE 140-2020 规定 200 W = 80 W 对流 + 120 W 辐射。harness 把两份都注入房间热平衡：80 W 对流走 LED 通道进空气节点；120 W 辐射→空气节点（单节点围护没有其他节点，借道 LED 热通道）。
- 标定状态: 本模式的参数集在 80 W 内扰（只有对流份额）下标定。harness 从 2026-12-18 起注入完整 200 W。参数集没有重新标定，下表的 OUT 不能直接读作模型能力。
- ODE 钳位: 仅本 harness 路径 T_max=90 °C（`vfed.physics.ode._DEFAULT_T_MAX` 覆盖，生产默认 60 不变）
- 参考值出处: ASHRAE/ANSI Standard 140-2020 reference ranges, mirrored from the LBNL modelica-buildings BESTEST package (issues #3005/#3396); geometry per Case600FF.mo base class.

### 几何与折算

BESTEST single zone: 6 m x 8 m x 2.7 m (floor 48 m2, volume 129.6 m3); south glazing 12 m2 (6x2 m, frameless).  U_wall_A folds opaque walls (63.6 m2, U~0.51), roof (48 m2, U~0.32) and window (12 m2, U~3.07) into one conduction channel: 600: 63.6*0.512+48*0.318+12*3.07 = 85 W/K; 900: 63.6*0.509+48*0.318+12*3.07 = 84.7 W/K.  Infiltration: 0.414 ACH altitude-corrected mass flow 0.0149 kg/s -> ach=0.346 at rho_air=1.2.

## 通过数汇总

参考区间是各验证工具结果的跨工具范围。验收限值是 Standard 140 的通过/不通过界限，只对年供暖量与年供冷量定义。峰值功率与自由浮动温度没有验收限值，记为「—」。

| Case | 指标数 | 参考区间通过 | 有验收限值的指标数 | 验收限值通过 |
|---|---|---|---|---|
| 600 | 4 | 0 | 2 | 1 |
| 600FF | 3 | 2 | 0 | 0 |
| 900 | 4 | 1 | 2 | 1 |
| 900FF | 3 | 0 | 0 | 0 |

## Case 600（C_z=600 Wh/K, U_wall_A=75.0 W/K, eta_solar=0.72）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 16.654 | 14.374 … 16.214 | OUT | 13.500 … 17.928 | PASS |
| annual cooling (GJ) | 29.183 | 19.555 … 22.185 | OUT | 18.000 … 24.588 | OUT |
| peak heating (kW) | 3.397 | 3.020 … 3.359 | OUT | — | — |
| peak cooling (kW) | 9.786 | 5.422 … 6.481 | OUT | — | — |

第二年有供暖的小时数: 4220 h；有供冷的小时数: 4971 h。

## Case 600FF（C_z=600 Wh/K, U_wall_A=75.0 W/K, eta_solar=0.72）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | -10.93 | -13.8 … -9.9 | PASS | — | — |
| annual max T (degC) | 66.18 | 62.4 … 68.4 | PASS | — | — |
| annual mean T (degC) | 27.16 | 24.3 … 26.1 | OUT | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）

## Case 900（C_z=4200 Wh/K, U_wall_A=75.0 W/K, eta_solar=0.75）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 6.266 | 4.964 … 6.530 | PASS | 3.744 … 8.208 | PASS |
| annual cooling (GJ) | 16.154 | 8.161 … 9.770 | OUT | 8.460 … 9.360 | OUT |
| peak heating (kW) | 3.266 | 2.443 … 2.778 | OUT | — | — |
| peak cooling (kW) | 7.600 | 2.556 … 3.376 | OUT | — | — |

第二年有供暖的小时数: 2178 h；有供冷的小时数: 5592 h。

## Case 900FF（C_z=4200 Wh/K, U_wall_A=75.0 W/K, eta_solar=0.75）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | 4.15 | 0.6 … 2.2 | OUT | — | — |
| annual max T (degC) | 46.07 | 43.3 … 46.0 | OUT | — | — |
| annual mean T (degC) | 27.74 | 24.5 … 25.7 | OUT | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）


## 标定过程记录

R27 单节点标定在 80 W 内扰（只有对流份额）下完成，参考带为单位修正前的读数：

| 轮 | 参数（600 族） | 600FF min/max/mean | 判定 |
|---|---|---|---|
| 侦察初值 | C_z=700, UA=85, eta=0.75 | −13.0 / 60.6 / 24.06 | maxT、meanT OUT（低） |
| 扫 C_z | 450–650, eta=0.75 | maxT 62.0–71.1 | 无法同时进带 |
| 扫 eta | eta=0.78, C_z 560–640 | 全部进带 | meanT 由能量平衡决定，与 C_z 无关 |
| UA 修正 | UA=75（去除渗风与围护的重复计入，总 UA≈90 W/K） | 见下 | eta 回调 0.72 居中 |
| 大质量证伪 | C_z=1500–2200, eta=0.90–0.95 | maxT 50–56, minT −5 | 三带全破，简并无解 |

900 族同法：C_z 4400/eta 0.72 → maxT 42.8（低 0.5 K）；C_z 4200/eta 0.75 → min 1.93 / max 43.85 / mean 25.52 全过。


## 归因初判

- **600 / annual heating (GJ)**: vfed=16.654（偏高，参考区间 14.374…16.214）。
- **600 / annual cooling (GJ)**: vfed=29.183（偏高，参考区间 19.555…22.185）；验收限值 18.000…24.588 也不通过。
- **600 / peak heating (kW)**: vfed=3.397（偏高，参考区间 3.020…3.359）。
- **600 / peak cooling (kW)**: vfed=9.786（偏高，参考区间 5.422…6.481）。
- **600FF / annual mean T (degC)**: vfed=27.156（偏高，参考区间 24.3…26.1）。
- **900 / annual cooling (GJ)**: vfed=16.154（偏高，参考区间 8.161…9.770）；验收限值 8.460…9.360 也不通过。
- **900 / peak heating (kW)**: vfed=3.266（偏高，参考区间 2.443…2.778）。
- **900 / peak cooling (kW)**: vfed=7.600（偏高，参考区间 2.556…3.376）。
- **900FF / annual min T (degC)**: vfed=4.149（偏高，参考区间 0.6…2.2）。
- **900FF / annual max T (degC)**: vfed=46.070（偏高，参考区间 43.3…46.0）。
- **900FF / annual mean T (degC)**: vfed=27.742（偏高，参考区间 24.5…25.7）。

### 单节点模式在 200 W 内扰下的读数（本轮实测）

- 600 峰值供暖 3.397 kW（参考区间 3.020…3.359），峰值制冷 9.786 kW（参考区间 5.422…6.481）。
- 600 年供暖 16.654 GJ（参考区间 14.374…16.214），年供冷 29.183 GJ（参考区间 19.555…22.185）。
- 600 第二年有供暖的小时数 4220 h，有供冷的小时数 4971 h。
- 结构归因（沿用 R27 结论，本轮没有重新测量）：单节点集总围护把太阳得热与内得热瞬时打进空气节点，没有墙表面节点与空气节点之分，导热只有稳态 UA×ΔT。受控负荷由墙体质量分布主导，单一 C_z 无法同时满足自由浮动三元组与受控年负荷。
- 本模式的参数集标定于 80 W 内扰（只有对流份额）。本轮注入 200 W，参数集没有重新标定。


## 方法边界（结构性局限，改配置不可消除）

- 单节点集热容：无墙表面/空气节点之分，太阳与内得热瞬时全进一个节点（S1）；free float 峰值相位/幅值靠 C_z 标定抓。
- 导热稳态 UA×ΔT，无动态传函；墙体滞后/衰减由 C_z 兼任（S2）。
- 单平面太阳：南立面 POA 精确等效 600/900 的单一南窗；620（东西窗）/610/630（悬窗遮阳）结构上不可复现（S3）。
- HVAC 非理想（容量+滞回+比例带+一阶滞后）vs BESTEST 理想设备；参数已按容量过冲+小死区压制，残差来自控制瞬态（S5）。
- 无天空长波模型，外表面只换热到 T_ext；冬季供暖略低估、600FF minT 略偏高，可并入 U_wall_A 标定（S7）。
- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位（S8）。
- 参考区间为 LBNL 镜像单源（140-2020 版参数），原版 NREL/TP-472-6231 未核对（S10）。


## 复现

```bash
python benchmarks/bestest/run_bestest.py
```

标定探测：`--only 600FF --cz 500 700 900`；R28 2R2C 模式：`--rc`（可用 `--k 0.8 0.866 1.0` / `--cmass` / `--gim` / `--gem` 探针）；R28 step-3 2R3C 模式：`--rc3`（`--cs` / `--gsa` / `--gsm` / `--fs` / `--modband` 探针）；R28 step-6 1-D FD 模式：`--fd`（`--nodes` 探针）；步长收敛：`python benchmarks/bestest/exp_timestep_convergence.py`；内扰注入核对：`python benchmarks/bestest/run_bestest.py --gain-check`；详见 `benchmarks/bestest/README.md`。
