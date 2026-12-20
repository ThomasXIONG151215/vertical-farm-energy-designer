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
from typing import Dict, Optional, Tuple

import numpy as np

from .csv_adapter import DeviceCurveData
from .device_signature import (
    CURVE_DEH_POLY_E,
    CURVE_DEH_SETPOINT,
    CURVE_DEH_WR_EF_MAP,
    CURVE_FAN_DEH,
    CURVE_FAN_HVAC,
    CURVE_HVAC_CAP_EIR_FT,
    CURVE_HVAC_CARNOT_COP,
    CURVE_HVAC_EIR_SPEED,
    CURVE_PLF_STANDBY,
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


# ── Wave 2 M4: HVAC / DEH / cycling / evaluation calibration helpers ───────
# Pure numpy leaf functions (zero imports from vfed.physics or vfed.devices).


def _ridge_solve_normalized(
    X: np.ndarray,
    y: np.ndarray,
    x_ref_row: np.ndarray,
    ridge_lambda: float = 1e-4,
) -> np.ndarray:
    """Solve ridge-regularized least squares with exact rating-point constraint f(x_ref)=1."""
    # Reparameterize: y - 1 = (X - x_ref_row) @ theta, then intercept shifts to satisfy x_ref_row @ theta = 1.
    X_diff = X - x_ref_row[None, :]
    y_diff = y - 1.0
    # Regularize non-intercept terms (columns 1..).
    reg = np.zeros((X.shape[1] - 1, X.shape[1] - 1), dtype=float)
    np.fill_diagonal(reg, max(0.0, float(ridge_lambda)))
    Xd = X_diff[:, 1:]
    lhs = Xd.T @ Xd + reg
    rhs = Xd.T @ y_diff
    theta_rest = np.linalg.solve(lhs, rhs)
    theta0 = 1.0 - float(x_ref_row[1:] @ theta_rest)
    return np.concatenate(([theta0], theta_rest))


def _biquad_design(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones_like(x), x, x * x, y, y * y, x * y])


def fit_hvac_carnot_cop(
    t_evap_c: np.ndarray,
    t_cond_c: np.ndarray,
    cop_meas: np.ndarray,
    mode: str = "cool",
    min_lift_k: float = 5.0,
) -> CurveFitResult:
    """Fit second-law Carnot efficiency ``eta_II`` from measured COP and coil temps."""
    if mode not in ("cool", "heat"):
        raise ValueError(f"mode must be 'cool' or 'heat', got {mode!r}")
    te = np.asarray(t_evap_c, dtype=float)
    tc = np.asarray(t_cond_c, dtype=float)
    cop = np.asarray(cop_meas, dtype=float)
    mask = np.isfinite(te) & np.isfinite(tc) & np.isfinite(cop) & (cop > 0.0)
    te, tc, cop = te[mask], tc[mask], cop[mask]
    if te.size < 3:
        raise ValueError(f"fit_hvac_carnot_cop needs >= 3 valid points, got {te.size}")
    lift = np.maximum(tc - te, float(min_lift_k))
    if mode == "cool":
        cop_carnot = (te + 273.15) / lift
    else:
        cop_carnot = (tc + 273.15) / lift
    eta_ii = float(np.dot(cop_carnot, cop) / max(np.dot(cop_carnot, cop_carnot), 1e-12))
    eta_ii = float(np.clip(eta_ii, 0.05, 0.90))
    pred = eta_ii * cop_carnot
    rmse = float(np.sqrt(np.mean((cop - pred) ** 2)))
    return CurveFitResult(
        name=CURVE_HVAC_CARNOT_COP,
        device="hvac",
        rmse=rmse,
        rmse_unit="COP",
        n_points=int(te.size),
        coverage=f"lift in [{lift.min():.1f}, {lift.max():.1f}] K ({mode})",
        apply={"hvac": {"eta_II": eta_ii}} if mode == "cool" else {},
        extras={"eta_II": eta_ii, "mode": mode, "median_cop_meas": float(np.median(cop))},
    )


def fit_hvac_cap_eir_ft(
    t_wb_in: np.ndarray,
    t_ext: np.ndarray,
    q_norm: Optional[np.ndarray] = None,
    eir_norm: Optional[np.ndarray] = None,
    t_wb_ref: float = 19.44,
    t_ext_ref: float = 35.0,
    ridge_lambda: float = 1e-4,
) -> CurveFitResult:
    """Fit normalized biquadratic ``cap_ft_cool`` and/or ``eir_ft_cool`` curves."""
    if q_norm is None and eir_norm is None:
        raise ValueError("Provide at least one of q_norm or eir_norm")
    twb = np.asarray(t_wb_in, dtype=float)
    te = np.asarray(t_ext, dtype=float)
    x_ref = np.array([1.0, t_wb_ref, t_wb_ref**2, t_ext_ref, t_ext_ref**2, t_wb_ref * t_ext_ref])
    apply_hvac: Dict = {}
    extras: Dict = {}
    rmses = []
    n_pts = 0
    if q_norm is not None:
        qn = np.asarray(q_norm, dtype=float)
        m = np.isfinite(twb) & np.isfinite(te) & np.isfinite(qn)
        if m.sum() < 6:
            raise ValueError(f"cap_ft_cool needs >= 6 valid points, got {int(m.sum())}")
        X = _biquad_design(twb[m], te[m])
        c_cap = _ridge_solve_normalized(X, qn[m], x_ref, ridge_lambda=ridge_lambda)
        rmses.append(float(np.sqrt(np.mean((qn[m] - X @ c_cap) ** 2))))
        apply_hvac["cap_ft_cool"] = tuple(float(v) for v in c_cap)
        extras["cap_ft_cool"] = apply_hvac["cap_ft_cool"]
        n_pts = max(n_pts, int(m.sum()))
    if eir_norm is not None:
        en = np.asarray(eir_norm, dtype=float)
        m = np.isfinite(twb) & np.isfinite(te) & np.isfinite(en)
        if m.sum() < 6:
            raise ValueError(f"eir_ft_cool needs >= 6 valid points, got {int(m.sum())}")
        X = _biquad_design(twb[m], te[m])
        c_eir = _ridge_solve_normalized(X, en[m], x_ref, ridge_lambda=ridge_lambda)
        rmses.append(float(np.sqrt(np.mean((en[m] - X @ c_eir) ** 2))))
        apply_hvac["eir_ft_cool"] = tuple(float(v) for v in c_eir)
        extras["eir_ft_cool"] = apply_hvac["eir_ft_cool"]
        n_pts = max(n_pts, int(m.sum()))
    return CurveFitResult(
        name=CURVE_HVAC_CAP_EIR_FT,
        device="hvac",
        rmse=float(max(rmses)),
        rmse_unit="ratio",
        n_points=n_pts,
        coverage=f"T_wb in [{np.nanmin(twb):.1f}, {np.nanmax(twb):.1f}] C, T_ext in [{np.nanmin(te):.1f}, {np.nanmax(te):.1f}] C",
        apply={"hvac": apply_hvac},
        extras=extras,
    )


def fit_hvac_eir_speed(
    m_ratio: np.ndarray,
    eir_norm: np.ndarray,
    ridge_lambda: float = 1e-4,
) -> CurveFitResult:
    """Fit quadratic ``eir_speed_poly = (a, b, c)`` with exact constraint ``a + b + c == 1``."""
    m = np.asarray(m_ratio, dtype=float)
    y = np.asarray(eir_norm, dtype=float)
    mask = np.isfinite(m) & np.isfinite(y) & (m >= 0.05) & (m <= 1.05)
    m, y = m[mask], y[mask]
    if m.size < 3:
        raise ValueError(f"fit_hvac_eir_speed needs >= 3 valid points, got {m.size}")
    # Constraint a = 1 - b - c -> y - 1 = b*(m - 1) + c*(m^2 - 1).
    Xd = np.column_stack([m - 1.0, m * m - 1.0])
    yd = y - 1.0
    reg = float(max(0.0, ridge_lambda)) * np.eye(2)
    bc = np.linalg.solve(Xd.T @ Xd + reg, Xd.T @ yd)
    b, c = float(bc[0]), float(bc[1])
    a = 1.0 - b - c
    pred = a + b * m + c * m * m
    rmse = float(np.sqrt(np.mean((y - pred) ** 2)))
    poly = (a, b, c)
    return CurveFitResult(
        name=CURVE_HVAC_EIR_SPEED,
        device="hvac",
        rmse=rmse,
        rmse_unit="ratio",
        n_points=int(m.size),
        coverage=f"m in [{m.min():.2f}, {m.max():.2f}]",
        apply={"hvac": {"eir_speed_poly": poly}},
        extras={"eir_speed_poly": poly, "poly_sum": a + b + c},
    )


def fit_deh_wr_ef_map(
    t_c: np.ndarray,
    rh_pct: np.ndarray,
    wr_norm: Optional[np.ndarray] = None,
    ef_norm: Optional[np.ndarray] = None,
    t_ref: float = 26.7,
    rh_ref: float = 60.0,
    ridge_lambda: float = 1e-4,
) -> CurveFitResult:
    """Fit normalized biquadratic DEH ``wr_map_coef`` and/or ``ef_map_coef``."""
    if wr_norm is None and ef_norm is None:
        raise ValueError("Provide at least one of wr_norm or ef_norm")
    t = np.asarray(t_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    x_ref = np.array([1.0, t_ref, t_ref**2, rh_ref, rh_ref**2, t_ref * rh_ref])
    apply_deh: Dict = {}
    extras: Dict = {}
    rmses = []
    n_pts = 0
    if wr_norm is not None:
        wn = np.asarray(wr_norm, dtype=float)
        m = np.isfinite(t) & np.isfinite(rh) & np.isfinite(wn)
        if m.sum() < 6:
            raise ValueError(f"wr_map_coef needs >= 6 valid points, got {int(m.sum())}")
        X = _biquad_design(t[m], rh[m])
        c_wr = _ridge_solve_normalized(X, wn[m], x_ref, ridge_lambda=ridge_lambda)
        rmses.append(float(np.sqrt(np.mean((wn[m] - X @ c_wr) ** 2))))
        apply_deh["wr_map_coef"] = tuple(float(v) for v in c_wr)
        extras["wr_map_coef"] = apply_deh["wr_map_coef"]
        n_pts = max(n_pts, int(m.sum()))
    if ef_norm is not None:
        en = np.asarray(ef_norm, dtype=float)
        m = np.isfinite(t) & np.isfinite(rh) & np.isfinite(en)
        if m.sum() < 6:
            raise ValueError(f"ef_map_coef needs >= 6 valid points, got {int(m.sum())}")
        X = _biquad_design(t[m], rh[m])
        c_ef = _ridge_solve_normalized(X, en[m], x_ref, ridge_lambda=ridge_lambda)
        rmses.append(float(np.sqrt(np.mean((en[m] - X @ c_ef) ** 2))))
        apply_deh["ef_map_coef"] = tuple(float(v) for v in c_ef)
        extras["ef_map_coef"] = apply_deh["ef_map_coef"]
        n_pts = max(n_pts, int(m.sum()))
    return CurveFitResult(
        name=CURVE_DEH_WR_EF_MAP,
        device="deh",
        rmse=float(max(rmses)),
        rmse_unit="ratio",
        n_points=n_pts,
        coverage=f"T in [{np.nanmin(t):.1f}, {np.nanmax(t):.1f}] C, RH in [{np.nanmin(rh):.1f}, {np.nanmax(rh):.1f}] %",
        apply={"deh": apply_deh},
        extras=extras,
    )


def fit_plf_standby(
    plr: np.ndarray,
    power_w: np.ndarray,
    p_full_w: float,
) -> CurveFitResult:
    """Fit cycling degradation ``plf_cd`` in [0, 0.5] and ``standby_w >= 0``."""
    if p_full_w <= 0.0:
        raise ValueError(f"p_full_w must be > 0, got {p_full_w}")
    x = np.asarray(plr, dtype=float)
    p = np.asarray(power_w, dtype=float)
    mask = np.isfinite(x) & np.isfinite(p) & (x >= 0.0) & (x <= 1.05)
    x, p = x[mask], p[mask]
    if x.size < 3:
        raise ValueError(f"fit_plf_standby needs >= 3 valid points, got {x.size}")
    off_mask = x <= 0.01
    if off_mask.any():
        standby_w = float(max(0.0, np.median(p[off_mask])))
    else:
        standby_w = 0.0
    on_mask = (x > 0.05) & (x < 0.98)
    best_cd = 0.0
    if on_mask.sum() >= 2:
        xo = x[on_mask]
        po = p[on_mask]
        grid = np.linspace(0.0, 0.5, 101)
        best_err = float("inf")
        for cd in grid:
            plf = np.maximum(0.7, 1.0 - cd * (1.0 - xo))
            pred = p_full_w * (xo / plf) + (1.0 - xo) * standby_w
            err = float(np.mean((po - pred) ** 2))
            if err < best_err:
                best_err = err
                best_cd = float(cd)
    plf_all = np.maximum(0.7, 1.0 - best_cd * (1.0 - x))
    pred_all = np.where(
        x <= 0.01,
        standby_w,
        p_full_w * (x / plf_all) + np.maximum(0.0, 1.0 - x) * standby_w,
    )
    rmse = float(np.sqrt(np.mean((p - pred_all) ** 2)))
    return CurveFitResult(
        name=CURVE_PLF_STANDBY,
        device="hvac",
        rmse=rmse,
        rmse_unit="W",
        n_points=int(x.size),
        coverage=f"PLR in [{x.min():.2f}, {x.max():.2f}]",
        apply={},
        extras={"plf_cd": best_cd, "standby_w": standby_w},
    )


def evaluate_timeseries_fit(
    y_meas: np.ndarray,
    y_pred: np.ndarray,
    features: Optional[Dict[str, np.ndarray]] = None,
) -> Dict:
    """Compute ASHRAE Guideline 14 error metrics and optional residual correlations."""
    ym = np.asarray(y_meas, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    if ym.shape != yp.shape:
        raise ValueError(f"shape mismatch: y_meas {ym.shape} vs y_pred {yp.shape}")
    mask = np.isfinite(ym) & np.isfinite(yp)
    ym, yp = ym[mask], yp[mask]
    if ym.size == 0:
        raise ValueError("evaluate_timeseries_fit received zero finite pairs")
    err = yp - ym
    rmse = float(np.sqrt(np.mean(err**2)))
    mae = float(np.mean(np.abs(err)))
    mbe = float(np.mean(err))
    mean_y = float(np.mean(ym))
    denom = abs(mean_y) if abs(mean_y) > 1e-12 else 1e-12
    cv_rmse_pct = float(100.0 * rmse / denom)
    nmbe_pct = float(100.0 * mbe / denom)
    ss_res = float(np.sum(err**2))
    ss_tot = float(np.sum((ym - mean_y) ** 2))
    r2 = float(1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else 0.0
    corr_map: Dict[str, float] = {}
    if features:
        for fname, farr in features.items():
            fv = np.asarray(farr, dtype=float)[mask]
            ok = np.isfinite(fv)
            if ok.sum() >= 3 and np.std(fv[ok]) > 1e-12 and np.std(err[ok]) > 1e-12:
                corr_map[fname] = float(np.corrcoef(fv[ok], err[ok])[0, 1])
            else:
                corr_map[fname] = 0.0
    return {
        "n": int(ym.size),
        "rmse": rmse,
        "mae": mae,
        "mbe": mbe,
        "cv_rmse_pct": cv_rmse_pct,
        "nmbe_pct": nmbe_pct,
        "r2": r2,
        "ashrae14_hourly_pass": bool(cv_rmse_pct <= 30.0 and abs(nmbe_pct) <= 10.0),
        "ashrae14_daily_pass": bool(cv_rmse_pct <= 15.0 and abs(nmbe_pct) <= 5.0),
        "feature_resid_corr": corr_map,
    }


def temporal_block_split(n: int, train_frac: float = 0.7) -> Tuple[np.ndarray, np.ndarray]:
    """Chronological contiguous train/holdout index split (prevents leakage)."""
    if n < 2:
        raise ValueError(f"n must be >= 2, got {n}")
    if not (0.1 <= train_frac <= 0.9):
        raise ValueError(f"train_frac must be in [0.1, 0.9], got {train_frac}")
    cut = int(round(n * train_frac))
    cut = max(1, min(n - 1, cut))
    idx = np.arange(n, dtype=int)
    return idx[:cut], idx[cut:]
