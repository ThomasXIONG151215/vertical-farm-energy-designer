# 03 — 曲线本地化数据源清单（标定机制素材）

## 动机

vfed 设备曲线当前全部来自文献锚（Effsys2/KTH 转速曲线、DOE 87 FR 35286 SMER 转速曲线、E+ v9.5.0 WR/EF 双二次）。这些是"参考机组"曲线，与本机实测可能存在系统偏差。标定机制（B1）落地后，需要一份"哪些数据可以喂给标定管线"的清单。

## 数据源清单

| 数据源 | 位置 | 可标定的曲线 | 形态 |
|---|---|---|---|
| 609 TableStore 运行数据（约 60-68 s 原始节奏） | 阿里云 OTS（609 项目） | DEH poly_e / 有效 SMER / HVAC cap-eir | (T, RH, W, power) 时序；`layerA_regression.py` 已验证 5-min 块均值 + OLS 回归提取 M_deh 与 P_comp 的管线 |
| VFD 升级标定报告 | `user-gym/benchmarks/hvac_upgrades_report.md`（git-ignored） | _CAP/_EIR_SPEED 转速曲线系数 | 已有分析，未回流代码 |
| 厂商 datasheet（GB 21455-2019 / EN 14511 / ENERGY STAR） | `docs/references/` | COP 表 / IPLV 权重 / SMER 额定点 | 点集，非时序 |
| E+ 官方参考曲线 | E+ v9.5.0 Dataset（Dehumidifier:DX） | WR/EF 双二次 | 已移植（R34），作为先验锚 |
| 层C 2R3C 网格扫描 | `user-gym/benchmarks/layerC_rc3_calibration*` | 墙体参数（非设备，方法先例） | 扫描式多参数 + 方法边界记录 |

## 前置条件

1. B1 标定机制落地（数据源适配器 → 拟合 → YAML 写回）。
2. 数据访问凭证：609 TableStore 读取走 609 项目现有 fc-proxy，不在 vfed 内建。

## 工程语义（R34 移植时定下的三条，用户曲线对象必须继承）

1. 定义域钳位不外推（曲线只在标定数据覆盖的工况区间内求值）。
2. 额定点归一：曲线在额定点必须回到 1.0（fan_power_poly 已强制 sum≈1.0 ±5%）。
3. anchor 非 cap：标定产出的系数是锚定值，不是物理上限。

登记日期：2026-11-10
