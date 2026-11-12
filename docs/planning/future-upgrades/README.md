# Future Upgrades — 设备物理升级方向登记

本文件夹登记已识别但尚未排期的设备物理升级方向。每条记录包含：动机、文献锚、前置条件、与现有代码的关系。一条方向只有在前置条件满足并经用户确认后才进入实施波次。

登记原则：

1. 通用性优先。vfed 是通用植物工厂设计仿真器，任何来自单一项目（如 609）的经验参数必须先重构为通用机制才能进入 vfed。
2. 不硬编科学。新增物理常数必须有文献锚或数据集锚；无锚的参数留给标定机制（见 B1 设计）产出。
3. 零漂移。任何升级默认关闭，默认配置与既有基线逐位一致。

## 当前条目

| 文件 | 方向 | 状态 |
|---|---|---|
| `01-fan-pressure-network.md` | Fan:ComponentModel 级风机压力网络 | 缓（风道拓扑缺失） |
| `02-deh-dual-surface-power.md` | DEH 光/暗双面功率面 | 挂标定机制讨论 |
| `03-local-curve-calibration-sources.md` | 曲线本地化数据源清单 | 待标定机制（B1） |
| `04-evaporation-model.md` | 停机水膜再蒸发（系数标定需求） | 选项实施为 B2；系数标定待数据 |

## 关联文档

- 风机解绑改造 as-built 记录：`docs/planning/2026-11-09_fan-airflow-model-plan.md`
- 长期定位（P2 设备保真度路线）：`docs/planning/2026-10-11_vfed-long-term-plan-and-positioning.md`
- 标定机制设计（B1，完成后链接）：`docs/planning/`（占位）
