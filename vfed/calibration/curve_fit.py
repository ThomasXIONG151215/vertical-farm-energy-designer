"""Device-curve calibration: linear least-squares fitters (C1).

Three v1 curves, all linear-in-coefficients so ``numpy.linalg.lstsq``
suffices (the package keeps its numpy-only discipline; no scipy):

  fan_power_poly   P(f) = P_ref * poly(f), poly normalised poly(1.0)
                   ~= 1.0.  P_ref anchors on the measured mean power at
                   f >= 0.98 (rated-flow rows); the A1 config validation
                   then sees sum(coeffs) inside [0.95, 1.05].  E+
                   Fan:VariableVolume part-load polynomial precedent.
  deh_poly_e       P/P_ref = e0 + e1*tn + e2*tn^2 + e3*wn + e4*wn^2
                   + e5*tn*wn with tn=(T-T_mean)/T_std,
                   wn=(W-W_mean)/W_std -- exactly the DEHDevice._poly_power
                   basis, so fitted coefficients drop straight into
                   ``deh.poly_e`` with the same normalisation constants.
  deh_setpoint_lookup  group-mean s_dh per setpoint -> the
                   ``setpoint_modulation.lookup`` table (609 L1 chain).

Every fitter returns a ``CurveFitResult`` whose ``apply`` dict is a
project-shaped fragment ({section: {field: value}}) -- the curve store
serialises it verbatim and ``DesignProject.from_dict`` overlays it, so
the fitted values pass through the SAME validation path
(from_dict -> __post_init__ -> device __init__) as hand-written YAML.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

import numpy as np

from .csv_adapter import DeviceCurveData
from .device_signature import (
    CURVE_DEH_POLY_E,
    CURVE_DEH_SETPOINT,
    CURVE_FAN_DEH,
    CURVE_FAN_HVAC,
)


@dataclass
class CurveFitResult:
    """One fitted curve + the project-shaped fragment it produces."""

    name: str
    device: str  # "hvac" | "deh"
    rmse: float  # residual in the fitted observable's unit
    rmse_unit: str  # "W" for power curves, "s_dh" for the lookup
    n_points: int
    coverage: str  # human-readable span of the fit domain
    apply: Dict  # project-shaped fragment for overlay
    extras: Dict = field(default_factory=dict)  # fit-specific provenance


def _required(data: DeviceCurveData, *cols: str) -> np.ndarray:
    """Stack required columns; fail fast with the first missing name."""
    missing = [c for c in cols if not data.has(c)]
    if missing:
        raise ValueError(
            f"curve fit needs column(s) {missing}; map them with "
            f"--mapping or --<col>-col (available: "
            f"{list(data.frame.columns)})"
        )
    sub = data.frame[list(cols)].dropna()
    return sub.to_numpy(dtype=float, copy=False)


def fit_fan_power_poly(
    data: DeviceCurveData,
    device: str = "hvac",
    degree: int = 4,
    design_flow: Optional[float] = None,
) -> CurveFitResult:
    """Fit P(f) = P_ref * (a0 + a1 f + ... + ad f^d), poly(1)~=1."""
    if device not in ("hvac", "deh"):
        raise ValueError(f"device must be 'hvac' or 'deh', got {device!r}")
    if not 1 <= degree <= 4:
        raise ValueError(f"degree must be 1..4, got {degree}")
    if design_flow is not None and design_flow <= 0.0:
        raise ValueError(f"design_flow must be positive, got {design_flow}")
    arr = _required(data, "flow", "power")
    flow, power = arr[:, 0], arr[:, 1]
    frac = flow / design_flow if design_flow is not None else flow
    if frac.min() < -1e-9 or frac.max() > 1.05:
        raise ValueError(
            f"flow column out of range after normalisation "
            f"([{frac.min():.3f}, {frac.max():.3f}]); if the column is "
            f"in m3/h, pass --design-flow"
        )
    frac = np.clip(frac, 0.0, 1.0)
    rated = power[frac >= 0.98]
    if rated.size == 0:
        raise ValueError(
            "no rated-flow rows (f >= 0.98) to anchor P_ref; include "
            "full-flow measurements or pass --design-flow"
        )
    p_ref = float(rated.mean())
    if p_ref <= 0.0:
        raise ValueError(f"P_ref anchor must be positive, got {p_ref}")
    y = power / p_ref
    basis = np.vstack([frac ** k for k in range(degree + 1)]).T
    coeffs, *_ = np.linalg.lstsq(basis, y, rcond=None)
    coeffs_sum = float(coeffs.sum())
    if not 0.95 <= coeffs_sum <= 1.05:
        raise ValueError(
            f"fitted poly(1.0) = {coeffs_sum:.3f} outside [0.95, 1.05]; "
            f"the config contract (A1) would reject it -- check the "
            f"rated-flow rows or lower --poly-degree"
        )
    resid_w = power - basis @ coeffs * p_ref
    rmse = float(np.sqrt(np.mean(resid_w**2)))
    curve = CURVE_FAN_HVAC if device == "hvac" else CURVE_FAN_DEH
    return CurveFitResult(
        name=curve,
        device=device,
        rmse=rmse,
        rmse_unit="W",
        n_points=int(arr.shape[0]),
        coverage=f"f in [{frac.min():.2f}, {frac.max():.2f}], degree {degree}",
        apply={
            device: {
                "fan_power_law": "poly",
                "fan_power_poly": [float(c) for c in coeffs],
            }
        },
        extras={"p_ref_w": p_ref, "degree": degree, "poly_1_0": coeffs_sum},
    )


def fit_deh_poly_e(
    data: DeviceCurveData,
    p_ref_w: Optional[float] = None,
    t_mean: float = 22.0,
    t_std: float = 5.0,
    w_mean: float = 0.012,
    w_std: float = 0.003,
) -> CurveFitResult:
    """Fit the 6-coefficient DEH power surface on (T, W) -> P."""
    if t_std <= 0.0 or w_std <= 0.0:
        raise ValueError("t_std / w_std must be positive")
    if data.has("w"):
        arr = _required(data, "t", "w", "power")
        t_arr, w_arr, power = arr[:, 0], arr[:, 1], arr[:, 2]
        w_source = "w column"
    else:
        # Boundary rule (tests/test_architecture.py): calibration is a
        # leaf that imports plants only -- psychrometrics lives in
        # physics, so the (t, rh) -> w derivation happens in the CLI
        # composition root before the fit is called.
        raise ValueError(
            "deh_poly_e needs a 'w' column (kg/kg); map it with --w-col, "
            "or provide (t, rh) columns -- the CLI derives w from them"
        )
    p_ref = float(p_ref_w) if p_ref_w is not None else float(power.mean())
    if p_ref <= 0.0:
        raise ValueError(f"P_ref must be positive, got {p_ref}")
    tn = (t_arr - t_mean) / t_std
    wn = (w_arr - w_mean) / w_std
    y = power / p_ref
    basis = np.vstack(
        [np.ones_like(tn), tn, tn**2, wn, wn**2, tn * wn]
    ).T
    coeffs, *_ = np.linalg.lstsq(basis, y, rcond=None)
    resid_w = power - basis @ coeffs * p_ref
    rmse = float(np.sqrt(np.mean(resid_w**2)))
    return CurveFitResult(
        name=CURVE_DEH_POLY_E,
        device="deh",
        rmse=rmse,
        rmse_unit="W",
        n_points=int(arr.shape[0]),
        coverage=(
            f"T in [{t_arr.min():.1f}, {t_arr.max():.1f}] degC, "
            f"W in [{w_arr.min():.4f}, {w_arr.max():.4f}] kg/kg ({w_source})"
        ),
        apply={
            "deh": {
                "poly_e": [float(c) for c in coeffs],
                "P_ref_w": p_ref,
                "T_mean": float(t_mean),
                "T_std": float(t_std),
                "W_mean": float(w_mean),
                "W_std": float(w_std),
            }
        },
        extras={"p_ref_w": p_ref, "w_source": w_source},
    )


def fit_setpoint_lookup(data: DeviceCurveData) -> CurveFitResult:
    """Group-mean s_dh per setpoint -> setpoint_modulation.lookup."""
    arr = _required(data, "setpoint", "s_dh")
    sp = np.round(arr[:, 0], 1)
    s_dh = arr[:, 1]
    if s_dh.min() < -1e-9 or s_dh.max() > 1.0 + 1e-9:
        raise ValueError(
            f"s_dh column out of [0, 1] (got [{s_dh.min():.3f}, "
            f"{s_dh.max():.3f}]); it is the controller modulation"
        )
    lookup: Dict[float, float] = {}
    for key in np.unique(sp):
        mask = sp == key
        lookup[float(key)] = float(np.clip(s_dh[mask].mean(), 0.0, 1.0))
    if len(lookup) < 2:
        raise ValueError(
            f"lookup needs >= 2 distinct setpoints, got {len(lookup)}"
        )
    pred = np.array([lookup[float(k)] for k in sp])
    rmse = float(np.sqrt(np.mean((s_dh - pred) ** 2)))
    table = {float(k): v for k, v in sorted(lookup.items())}
    return CurveFitResult(
        name=CURVE_DEH_SETPOINT,
        device="deh",
        rmse=rmse,
        rmse_unit="s_dh",
        n_points=int(arr.shape[0]),
        coverage=f"{len(table)} setpoints in "
        f"[{min(table):.1f}, {max(table):.1f}] %%RH",
        apply={"deh": {"setpoint_modulation": {"lookup": table}}},
        extras={"lookup": table},
    )
