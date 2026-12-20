"""Device-curve calibration: identifiability rules (C1).

Mirrors the growth-side ``DataSignature`` boolean-capability pattern
(contracts.py) for device curves.  The signature answers, BEFORE any
fitting, which of the v1 device curves this dataset can constrain:

  hvac_fan_power_poly / deh_fan_power_poly
      needs (flow, power) with >= 3 effectively-distinct flow points
      AND at least one rated-flow point (f >= 0.9) to anchor
      ``P_ref`` (the fan power at full flow); without the rated point
      the normalisation poly(1.0) ~= 1.0 cannot be honoured
  deh_poly_e
      needs (power, t) plus (w or rh) with >= 3 effectively-distinct
      T values AND >= 3 effectively-distinct W values; the 6-coefficient
      surface is otherwise rank-deficient (flat in one direction)
  deh_setpoint_lookup
      needs (setpoint, s_dh) with >= 2 distinct setpoints; a single
      setpoint pins one row of the lookup table only

Statuses reuse the growth-side ``AssessmentStatus`` vocabulary so
reports stay one language.  Tolerances count "effectively distinct"
values: T to 0.1 deg C, W to 5e-4 kg/kg, flow to 0.01, setpoint to
0.5 %% RH (609 lookup tables are integer-RH).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pandas as pd

from .contracts import AssessmentStatus, ParameterAssessment
from .csv_adapter import DeviceCurveData

CURVE_FAN_HVAC = "hvac_fan_power_poly"
CURVE_FAN_DEH = "deh_fan_power_poly"
CURVE_DEH_POLY_E = "deh_poly_e"
CURVE_DEH_SETPOINT = "deh_setpoint_lookup"

# Wave 2 M4 additive curve constants (DEVICE_CURVES keeps the original 4).
CURVE_HVAC_CARNOT_COP = "hvac_carnot_cop"
CURVE_HVAC_CAP_EIR_FT = "hvac_cap_eir_ft"
CURVE_HVAC_EIR_SPEED = "hvac_eir_speed"
CURVE_DEH_WR_EF_MAP = "deh_wr_ef_map"
CURVE_PLF_STANDBY = "plf_standby"

DEVICE_CURVES = (CURVE_FAN_HVAC, CURVE_FAN_DEH, CURVE_DEH_POLY_E, CURVE_DEH_SETPOINT)

# "Effectively distinct" rounding grid per column.
_TOL = {"t": 0.1, "w": 5e-4, "rh": 0.5, "flow": 0.01, "setpoint": 0.5}


def _n_distinct(series: pd.Series, tol: float) -> int:
    vals = series.dropna().to_numpy(dtype=float)
    if vals.size == 0:
        return 0
    return int(pd.unique((vals / tol).round()).size)


@dataclass
class DeviceDataSignature:
    """Boolean/integer capability bits of one calibration dataset."""

    has_t: bool = False
    has_rh: bool = False
    has_w: bool = False
    has_power: bool = False
    has_moisture: bool = False
    has_flow: bool = False
    has_light: bool = False
    has_setpoint: bool = False
    has_s_dh: bool = False
    n_flow_points: int = 0
    n_distinct_t: int = 0
    n_distinct_w: int = 0
    n_distinct_setpoint: int = 0
    has_rated_flow_point: bool = False
    n_rows: int = 0


def signature_from_data(
    data: DeviceCurveData, design_flow: Optional[float] = None
) -> DeviceDataSignature:
    """Compute the signature of a loaded dataset.

    ``design_flow`` (m3/h) is the same normalisation the fan-power fit
    uses: when given, the ``flow`` column is m3/h and the fraction is
    flow/design_flow; when absent the column is already a fraction.
    """
    f = data.frame
    sig = DeviceDataSignature(n_rows=int(len(f)))
    for col, attr in (
        ("t", "has_t"),
        ("rh", "has_rh"),
        ("w", "has_w"),
        ("power", "has_power"),
        ("moisture", "has_moisture"),
        ("flow", "has_flow"),
        ("light", "has_light"),
        ("setpoint", "has_setpoint"),
        ("s_dh", "has_s_dh"),
    ):
        setattr(sig, attr, data.has(col))
    if sig.has_flow:
        flow = f["flow"].dropna().to_numpy(dtype=float)
        frac = flow / design_flow if design_flow else flow
        sig.n_flow_points = _n_distinct(f["flow"], _TOL["flow"])
        sig.has_rated_flow_point = bool((frac >= 0.9).any())
    if sig.has_t:
        sig.n_distinct_t = _n_distinct(f["t"], _TOL["t"])
    if sig.has_w:
        sig.n_distinct_w = _n_distinct(f["w"], _TOL["w"])
    if sig.has_rh:
        # RH diversity is a W proxy; only used when no w column exists.
        if not sig.has_w:
            sig.n_distinct_w = _n_distinct(f["rh"], _TOL["rh"])
    if sig.has_setpoint:
        sig.n_distinct_setpoint = _n_distinct(f["setpoint"], _TOL["setpoint"])
    return sig


@dataclass
class DeviceIdentifiabilityReport:
    """One ``ParameterAssessment`` per v1 device curve."""

    items: Tuple[ParameterAssessment, ...] = field(default_factory=tuple)

    def find(self, curve: str) -> ParameterAssessment:
        for it in self.items:
            if it.name == curve:
                return it
        raise KeyError(curve)

    def lines(self) -> List[str]:
        head = "设备曲线可辨识性分析"
        out = [head]
        for it in self.items:
            out.append(f"- {it.name}: {it.status.name} -- {it.note}")
        return out


def analyze_device_signature(sig: DeviceDataSignature) -> DeviceIdentifiabilityReport:
    """Rule engine: dataset signature -> per-curve assessment."""

    def assess_fan(curve: str) -> ParameterAssessment:
        if not (sig.has_flow and sig.has_power):
            return ParameterAssessment(
                curve,
                AssessmentStatus.NOT_IDENTIFIABLE,
                None,
                "需要 (flow, power) 两列数据",
            )
        if sig.n_flow_points < 3:
            return ParameterAssessment(
                curve,
                AssessmentStatus.DEGENERATE,
                None,
                f"仅 {sig.n_flow_points} 个有效流量点（<3），多项式自由度不足",
            )
        if not sig.has_rated_flow_point:
            return ParameterAssessment(
                curve,
                AssessmentStatus.DEGENERATE,
                None,
                "缺少额定流量点（f>=0.9），无法锚定 P_ref；请在满风量工况采集，"
                "或用 --design-flow 归一",
            )
        return ParameterAssessment(
            curve,
            AssessmentStatus.IDENTIFIABLE,
            None,
            f"{sig.n_rows} 行 / {sig.n_flow_points} 个流量点，含额定点",
        )

    def assess_poly_e() -> ParameterAssessment:
        if not sig.has_power or not sig.has_t or not (sig.has_w or sig.has_rh):
            missing = [
                c
                for c, ok in (
                    ("power", sig.has_power),
                    ("t", sig.has_t),
                    ("w/rh", sig.has_w or sig.has_rh),
                )
                if not ok
            ]
            return ParameterAssessment(
                CURVE_DEH_POLY_E,
                AssessmentStatus.NOT_IDENTIFIABLE,
                None,
                f"缺少必需列: {missing}（power 需为压缩机净功率）",
            )
        notes = []
        status = AssessmentStatus.IDENTIFIABLE
        if sig.n_distinct_t < 3:
            status = AssessmentStatus.DEGENERATE
            notes.append(f"T 仅 {sig.n_distinct_t} 个不同值(<3)，功率面沿温度方向退化")
        if sig.n_distinct_w < 3:
            status = AssessmentStatus.DEGENERATE
            notes.append(f"W 仅 {sig.n_distinct_w} 个不同值(<3)，功率面沿湿度方向退化")
        if status is AssessmentStatus.IDENTIFIABLE:
            notes.append(
                f"{sig.n_rows} 行，T×W 覆盖 {sig.n_distinct_t}×{sig.n_distinct_w} 网格"
            )
        return ParameterAssessment(
            CURVE_DEH_POLY_E, status, None, "；".join(notes)
        )

    def assess_setpoint() -> ParameterAssessment:
        if not (sig.has_setpoint and sig.has_s_dh):
            return ParameterAssessment(
                CURVE_DEH_SETPOINT,
                AssessmentStatus.NOT_IDENTIFIABLE,
                None,
                "需要 (setpoint, s_dh) 两列（s_dh 为控制器调制量日志）",
            )
        if sig.n_distinct_setpoint < 2:
            return ParameterAssessment(
                CURVE_DEH_SETPOINT,
                AssessmentStatus.DEGENERATE,
                None,
                f"仅 {sig.n_distinct_setpoint} 个设定值(<2)，查表只能定一行",
            )
        return ParameterAssessment(
            CURVE_DEH_SETPOINT,
            AssessmentStatus.IDENTIFIABLE,
            None,
            f"{sig.n_distinct_setpoint} 个设定值工况",
        )

    return DeviceIdentifiabilityReport(
        items=(
            assess_fan(CURVE_FAN_HVAC),
            assess_fan(CURVE_FAN_DEH),
            assess_poly_e(),
            assess_setpoint(),
        )
    )
