# 02 — DEH 光/暗双面功率面

## 动机

609 项目数字孪生标定出的 DEH 功率面是光/暗双面：P_ref_light = 2328 W、P_ref_dark = 1655 W（暗期低约 29%），配套两套 poly_e 系数。vfed 移植时只取了单面（P_ref_w = 2233，poly 单套）。若用 vfed 评估光/暗负荷差异大的运营策略（如暗期强化除湿），单面功率会系统性偏差。

## 通用性约束（用户裁决 2026-11-10）

用户裁决明确："609 是非常特殊独立的一个案例，vfed 首先得有通用性。" 因此本方向不直接排期、不硬编 609 数值。正确的承载方式是标定机制（B1）产出多面功率对象：数据集能区分光/暗工况时，拟合管线输出两套系数并写入 YAML；数据集不能区分时，退回单面。609 双面是该机制的第一个应用案例，不是 vfed 的内置参数。

## 文献锚

- 609 数字孪生 `digital_twin/models/deh_controller.py`（dual surface + P_comp_cap 2000W 域外钳位）。
- 609 生产配置 `deh_modulation.json`（dual_lookup_with_feedback）。
- vfed 移植历史：`vfed/devices/dehumidifier.py` poly_e 单面 + `setpoint_modulation` 标定模式。

## 前置条件

1. B1 标定机制落地（数据源适配器需支持"工况分组列"，如 is_light）。
2. DEHConfig 契约扩展：可选 `poly_e_dark` + `P_ref_w_dark`（None = 单面，零漂移）。
3. 设备侧按 `step(is_light=...)` 选面（接口已存在，接线即可）。

## 与现有代码的关系

`DEHDevice.step` 已接收 `is_light` 参数（当前仅 setpoint_modulation 的 lookup_dark 表使用）。双面功率只需在 `_poly_power` 求值前按 is_light 选系数集，改动面小。

登记日期：2026-11-10
