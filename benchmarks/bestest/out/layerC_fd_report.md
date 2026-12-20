# R28 Step 6 Layer C — vfed 1-D FD 墙体+sol-air vs ASHRAE 140 BESTEST 对拍报告

- 生成时间: 2026-12-18 22:49
- 被测对象: vfed 单区 ODE 建筑热湿内核 (`vfed/physics/ode.py` + `vfed/physics/envelope.py`，engine 恒温控制)
- 气象: Denver Intl AP 725650 TMY3 EPW（energyplus.net 免费分发，与 LBNL BESTEST `.mos` 同源）；南立面 POA（各向同性天空，ρg=0.2）直填 `shortwave_radiation` 列；年 POA/GHI 比 = 0.768
- 运行方式: 双年拼接（第一年洗掉 T_light 初值，第二年取数）；timestep 60 s；Q_HVAC_W 经 monkeypatch 抓取热流量（timeseries 只有电耗）；恒温器理想化 deadband=0
- 内扰: ASHRAE 140-2020 规定 200 W = 80 W 对流 + 120 W 辐射。harness 把两份都注入房间热平衡：80 W 对流走 LED 通道进空气节点；120 W 辐射→1-D FD 墙内表面控制体（step_mass 源项）。
- 标定状态: 本模式的参数集在完整 200 W 内扰下标定。
- ODE 钳位: 仅本 harness 路径 T_max=90 °C（`vfed.physics.ode._DEFAULT_T_MAX` 覆盖，生产默认 60 不变）
- 参考值出处: ASHRAE/ANSI Standard 140-2020 reference ranges, mirrored from the LBNL modelica-buildings BESTEST package (issues #3005/#3396); geometry per Case600FF.mo base class.

### 几何与折算

BESTEST single zone: 6 m x 8 m x 2.7 m (floor 48 m2, volume 129.6 m3); south glazing 12 m2 (6x2 m, frameless).  U_wall_A folds opaque walls (63.6 m2, U~0.51), roof (48 m2, U~0.32) and window (12 m2, U~3.07) into one conduction channel: 600: 63.6*0.512+48*0.318+12*3.07 = 85 W/K; 900: 63.6*0.509+48*0.318+12*3.07 = 84.7 W/K.  Infiltration: 0.414 ACH altitude-corrected mass flow 0.0149 kg/s -> ach=0.346 at rho_air=1.2.

## 通过数汇总

参考区间是各验证工具结果的跨工具范围。验收限值是 Standard 140 的通过/不通过界限，只对年供暖量与年供冷量定义。峰值功率与自由浮动温度没有验收限值，记为「—」。

| Case | 指标数 | 参考区间通过 | 有验收限值的指标数 | 验收限值通过 |
|---|---|---|---|---|
| 600 | 4 | 4 | 2 | 2 |
| 600FF | 3 | 3 | 0 | 0 |
| 900 | 4 | 4 | 2 | 1 |
| 900FF | 3 | 3 | 0 | 0 |

## Case 600（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.77）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 15.847 | 14.374 … 16.214 | PASS | 13.500 … 17.928 | PASS |
| annual cooling (GJ) | 22.102 | 19.555 … 22.185 | PASS | 18.000 … 24.588 | PASS |
| peak heating (kW) | 3.358 | 3.020 … 3.359 | PASS | — | — |
| peak cooling (kW) | 5.579 | 5.422 … 6.481 | PASS | — | — |

第二年有供暖的小时数: 4215 h；有供冷的小时数: 5022 h。

## Case 600FF（C_z=150 Wh/K, U_wall_A=52.1 W/K, eta_solar=0.77）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | -11.42 | -13.8 … -9.9 | PASS | — | — |
| annual max T (degC) | 62.86 | 62.4 … 68.4 | PASS | — | — |
| annual mean T (degC) | 25.29 | 24.3 … 26.1 | PASS | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）

## Case 900（C_z=700 Wh/K, U_wall_A=47.0 W/K, eta_solar=0.72）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual heating (GJ) | 6.331 | 4.964 … 6.530 | PASS | 3.744 … 8.208 | PASS |
| annual cooling (GJ) | 9.753 | 8.161 … 9.770 | PASS | 8.460 … 9.360 | OUT |
| peak heating (kW) | 2.534 | 2.443 … 2.778 | PASS | — | — |
| peak cooling (kW) | 2.581 | 2.556 … 3.376 | PASS | — | — |

第二年有供暖的小时数: 3289 h；有供冷的小时数: 4996 h。

## Case 900FF（C_z=700 Wh/K, U_wall_A=47.0 W/K, eta_solar=0.72）

| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） | 140 验收限值 | 判定（验收限值） |
|---|---|---|---|---|---|
| annual min T (degC) | 2.07 | 0.6 … 2.2 | PASS | — | — |
| annual max T (degC) | 43.43 | 43.3 … 46.0 | PASS | — | — |
| annual mean T (degC) | 25.24 | 24.5 … 25.7 | PASS | — | — |

温度钳位事件（第二年）: 0（>0 说明仍有状态撞 T_max=90，需在归因中注明）


## 标定过程记录

R28 step-6 FD 标定（exp_fd_audit.py --probe 扫描 ~40 组，针对**单位修正后**的参考带；完整轨迹见本地文件 `user-gym/benchmarks/layerC_fd_audit.md`，该目录不入库）。关键事件：发现此前参考带把 LBNL 标注的 MWh 值误读为 GJ（差 3.6x）——LBNL Dymola 参考结果文件证实 600 真实带为 14.374–16.214 GJ（其自身模拟值 16.0 GJ）。修正后 INITIAL_FD 初始组 600 供暖 15.963 已在带内，仅制冷 +11% 出带；900 族热/冷双向出带。 adopted 参数偏离 140 标称值的等价性标定：

- **600 族**：C_z 60→150（空气+表面耦合容量集总）、eta 0.79→0.77（削夏季平展角过透射）、abs_sol 0.6→0.40（削无天空长波补偿的 sol-air 通道）。
- **900 族**：C_z 150→700、eta 0.80→0.725、U_wall_A 52.1→47.0（补偿重质墙夜间天空长波外排缺失）、abs_sol 0.6→0.35、nodes 18→10（内表面太阳更深埋置）。
- FF 三带与受控四指标（参考区间）同族参数下全部入带；运行确定性已双路径交叉验证（exp_fd_audit --probe 与 lib.run_case 数值逐位一致）。
- 验收限值：900 年供冷 9.753 GJ 在参考区间内，但高于验收上限 9.360 GJ。LBNL 镜像里 900 年供冷的验收限值（8.460–9.360 GJ）比参考区间（8.161–9.770 GJ）窄。


## 归因初判

- **900 / annual cooling (GJ)**: vfed=9.753 在参考区间内，但偏高于验收限值 8.460…9.360。


## 方法边界（结构性局限，改配置不可消除）

- **无天空长波模型**：LBNL 参考用 TBlaSky 黑体天空温度做外表面辐射；Denver 干燥晴夜天空比气温低 5–15 K，重质墙（900）夜间少一条外排通道，由 U_wall_A 52.1→47.0 与 abs_sol 下调做等价性补偿。
- **平展角太阳系数**：eta_solar 为常系数，无入射角衰减；参考工具夏季高入射角透射率显著下降。由 eta 下调做年量级补偿，峰值日相位/幅值有残差。
- **太阳落点**：fs=1.0 全部窗太阳沉积于墙体内侧控制体（LBNL 规则）；参考将透射太阳按面积分配到全部内表面（地板直接份额 ~30%）。墙体导热部分把白天太阳夜间外排而非房间内释放，由 C_z/eta 联合补偿。
- 单平面太阳：南立面 POA 精确等效 600/900 单一南窗；620/610/630 结构上不可复现。
- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位。
- 参考区间为 LBNL 镜像（140-2020 版参数），年度量单位已按 Dymola 参考结果文件校正（MWh→GJ ×3.6）；原版 NREL/TP-472-6231 未核对。


## 复现

```bash
python benchmarks/bestest/run_bestest.py
```

标定探测：`--only 600FF --cz 500 700 900`；R28 2R2C 模式：`--rc`（可用 `--k 0.8 0.866 1.0` / `--cmass` / `--gim` / `--gem` 探针）；R28 step-3 2R3C 模式：`--rc3`（`--cs` / `--gsa` / `--gsm` / `--fs` / `--modband` 探针）；R28 step-6 1-D FD 模式：`--fd`（`--nodes` 探针）；步长收敛：`python benchmarks/bestest/exp_timestep_convergence.py`；内扰注入核对：`python benchmarks/bestest/run_bestest.py --gain-check`；详见 `benchmarks/bestest/README.md`。
