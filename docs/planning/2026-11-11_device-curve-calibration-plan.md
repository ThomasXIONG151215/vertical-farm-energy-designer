# 设备曲线标定机制设计（B1）

状态：**已确认（2026-11-12 用户三裁决），进入 C1 实施**。
裁决依据：用户 2026-11-10 裁决⑤——"标定机制这块最重要，因为以后可能会有很多数据来源或者用户要用自己的数据"。
调研输入：`vfed/calibration/` 现状摸底（2026-11-11 A3）、`user-gym/benchmarks/` 设备侧标定先例、R34 曲线工程语义。
2026-11-12 裁决记录：①v1 就做三条曲线；②写回采用曲线库+引用（自动命名，CLI 可列出可选择），不做手动合并；③列映射双入口（YAML 映射文件 + CLI 关键字）都要。

## 1. 目标

让用户把自己的数据（CSV 点集或时序）变成 vfed 设备曲线系数，并写出可直接合并进项目 YAML 的片段。机制必须满足三条：多数据源可接（609 实测、厂商 datasheet 点集、用户自有 CSV）；产出带溯源标签（禁止无出处的裸系数）；默认路径零漂移（机制是新增命令，不改任何仿真行为）。

## 2. 现状边界（A3 结论）

`vfed/calibration/` 是植物专用骨架：四层架构（适配器→可辨识性→拟合→带标签结果）完整，但参数域只有 3 个植物参数，拟合只有一维黄金分割，无 CLI。设备侧曲线求值器已齐（poly_e、双二次、幂律、查表、域钳位、互斥校验），缺的是"点集→系数"的拟合与序列化环节。结论：复用骨架与标签体系，新建设备曲线域，不动植物域。

## 3. 设计（五层）

### 3.1 数据层：通用 CSV 适配器

新增 `vfed/calibration/csv_adapter.py`。用户数据长什么样由列映射声明，适配器负责载入、单位换算、重采样、缺列 fail-fast。列映射用一个小 YAML 或 CLI 关键字声明：

```yaml
# mapping.yaml 示例
time: timestamp          # 可选；有时序才做块均值
columns:
  T: zone_temp_c         # °C
  RH: zone_rh_pct        # %
  W: zone_ah_kgkg        # kg/kg；缺省可由 T/RH 推
  power: deh_power_net_W # W
  moisture: condensate_g # 可选
  flow: fan_flow_m3h     # 可选（风机曲线必需）
  light: is_light        # 可选（工况分组）
resample_min: 5          # 可选块均值（609 先例：60-68s 原始→5min 块）
```

适配器输出统一的 pandas DataFrame + 一份数据摘要（点数、各列覆盖域、工况区间）。缺必需列直接报错并指出缺什么。

### 3.2 可辨识性层：设备版签名

新增 `vfed/calibration/device_signature.py`，镜像植物版 `DataSignature` 的布尔能力位模式。v1 规则：

| 目标曲线 | 需要的列 | 规则要点 |
|---|---|---|
| `hvac.fan_power_poly` | flow + power | ≥3 个不同流量点才可拟合；≤2 点降级为定标（只验证额定点） |
| `deh.poly_e` | T + W（或 RH）+ power | T 与 W 各自至少 3 个不同值；单工况点集状态为 DEGENERATE（只能标定 P_ref 标量） |
| `deh.setpoint_modulation` lookup | setpoint 代理列或（RH, S 代理）| ≥2 个设定值工况；产出的表强制 ∈[0,1] |

每条曲线输出 `ParameterAssessment`（状态 + 说明），沿用 IDENTIFIABLE / CONDITIONAL / DEGENERATE 三态。DEGENERATE 时拒绝拟合并说明缺什么维度的数据（这是"禁止无出处参数"守门层的设备版）。

### 3.3 拟合层：numpy-only 多参数线性最小二乘

新增 `vfed/calibration/curve_fit.py`。poly_e 六系数、fan_power_poly、双二次六系数全部是线性于参数的问题，用 `np.linalg.lstsq`（零 scipy 约束沿用）。拟合后强制归一化：在额定点把曲线值归一到 1.0（R34 语义②），并检查残差 RMSE 与覆盖域。黄金分割保留给未来单参数指数（如幂律指数 0.7）的拟合。

### 3.4 结果层：复用 CalibrationResult

每个系数以 `ParameterLabel` 记标签：数据拟合的记 FITTED；数据不足但文献先验补的记 ANCHORED 并注明出处。`to_markdown()` 报告含：数据摘要、签名结论、系数表、RMSE、覆盖域、复现命令。R34 三条语义（域钳位不外推、额定点归一、anchor 非 cap）写进报告头部。

### 3.5 写回层：曲线库 + 引用（零手动合并，裁决②）

拟合产物自动落盘到项目根的曲线库目录 `fitted_curves/`，文件名自动生成、防碰撞：

```
fitted_curves/deh_poly_e_20261112_a3f10c22.yaml
```

文件内容 = 系数 + 溯头（数据文件名、点数、RMSE、拟合日期、复现命令）。溯源信息由 3.4 的 CalibrationResult 生成，禁止无出处系数。

**引用方式有两种，工具永不编辑用户工程文件：**

1. CLI 叠加：`vfed evaluate project.yaml --curves fitted_curves/deh_poly_e_20261112_a3f10c22.yaml`（可多次给）。工程文件零改动，单次仿真生效。
2. 工程声明：project.yaml 加一行 `curves: [fitted_curves/deh_poly_e_20261112_a3f10c22.yaml]`，evaluate/sweep/optimize 自动携带。

叠加加载必须走与手写配置完全相同的校验路径（from_dict / __post_init__ / 设备 __init__ 三层），保证"曲线库里的系数"与"手抄进 YAML 的系数"待遇一致；不合法即在加载期报错。叠加语义为深合并、后者覆盖前者（列表与标量整值替换）。

### 3.6 CLI 入口

```
# 拟合并入库（列映射双入口：YAML 文件适合复用，CLI 关键字适合一次性，裁决③）
vfed calibrate data.csv --mapping mapping.yaml --curve deh_poly_e
vfed calibrate data.csv --curve fan_power --flow-col fan_flow_m3h --power-col power_W

# 查看曲线库（名字/类型/误差/日期/数据源，裁决②"cli层面可以看到然后选择"）
vfed calibrate --list

# 引用（叠加，不改工程文件）
vfed evaluate project.yaml --curves fitted_curves/fan_power_20261112_xx.yaml
```

CLI 装配在 `vfed/cli.py` 现有子命令结构上（design/validate/evaluate/sweep/optimize 之后第 6 个）。

## 4. v1 范围与不做

v1 做：fan_power_poly、deh.poly_e、deh.setpoint_modulation lookup 三条曲线（裁决①）；CSV 适配器（双入口列映射）；签名规则；LSQ 拟合；曲线库落盘 + `--list` + 两种引用方式；CLI `calibrate` 子命令与 evaluate/sweep/optimize 的 `--curves` 叠加。

v1 不做（登记进 future-upgrades 或 v2）：cap-eir 转速曲线拟合（需要受控部分负荷扫描数据，数据形态罕见）；SMER 双二次拟合（需要 (T,RH,功率,凝水) 四列联合数据）；光/暗双面分组（机制的应用案例，见 future-upgrades/02）；自动改写用户工程文件；时序仿真残差目标（沿用逐点残差，与 r34 报告口径一致）。

## 5. 落点与测试

- 新文件：`vfed/calibration/csv_adapter.py`、`device_signature.py`、`curve_fit.py`；扩展 `__init__.py` 导出；CLI 加 `calibrate`；project.py 加顶层 `curves: [path...]` 字段（引用声明）；evaluate/sweep/optimize 入口加 `--curves` 叠加与加载期深合并。
- 测试 `tests/test_calibration_device_curves.py`：合成数据 round-trip（造已知系数的曲线点集→拟合→恢复系数 ±1%）+ 签名规则负例（缺列/单工况 DEGENERATE 报错）+ 曲线库写盘/列表/叠加加载（含非法曲线在加载期报错）+ 真数据 gate（609 数据存在时 skipif 复现）。
- 零漂移：纯新增命令与模块，仿真路径零改动（不引用 curves 时不触碰任何既有路径），全量 pytest 基线不变。

## 6. 裁决记录（2026-11-12，已全部落定）

1. v1 曲线范围：三条曲线全做（用户原话"就三条曲线"）。
2. 写回方式：曲线库 + 引用，自动命名 + `--list` 可见可选（用户原话"能不能是自动命名，然后cli层面可以看到然后选择"；追问"为什么会需要我手动合并啥"后定案零手动合并）。
3. 列映射：YAML 映射文件与 CLI 关键字双入口都要。
