# 01 — 风机压力网络（Fan:ComponentModel 级）

## 动机

当前风机模型（F1）是"功率律 + 流量份额"的集总参数：用户给定设计风量与功率律（linear/cube/poly），风机功率 = fan_power_w × law(f)。该模型回答不了"同一风机接不同风道时工作点如何漂移"这类问题。EnergyPlus 的 Fan:ComponentModel 对象用风道压力网络求解风机工作点，是深度保真端。

## 文献锚

- Sherman & Wray 2010 四系数风道压力模型（fan static pressure vs flow 的参数化）。
- 欧拉数效率关联（E+ Engineering Reference eq. 16.209-16.218；Modelica Fu et al. 2022 同源）。
- AMCA 203 皮带传动效率数据。
- Stein & Hydeman 2004 VFD + 电机部分负荷模型。
- 来源文件：E+ 源码 `doc/engineering-reference/src/simulation-models-encyclopedic-reference-002/air-system-fans.tex`（Fan:ComponentModel 节）。

## 前置条件（为何缓行）

vfed 的建筑模型是单区集总热质平衡（`vfed/physics/ode.py`），没有风道拓扑与支路阻抗的表达。压力网络求解需要：①风道段/部件阻抗参数集；②工作点迭代求解器（风机曲线 ∩ 系统曲线）；③配置契约的拓扑段。这三者都超出当前"房间 + 设备"的架构层级。引入前提是 vfed 出现多区气流网络需求（参见 `2026-10-11_energycea-three-zone-model-notes.md` 的区间气流交换 ṁ·(h_diff, W_diff) 路线）。

## 与现有代码的关系

- F1 的 `fan_power_law="poly"` 已提供 E+ Fan:VariableVolume 级的曲线注入能力，是本方向的低配前身。
- 若未来实现，Fan:ComponentModel 的输出（工作点流量与功率）将替换 `_fan_power(f)` 的求值层，`flow_fraction` 接口语义不变。

登记日期：2026-11-10
