"""Wave 3 V1c: Validate VFED heating Carnot COP, defrost & part-load curves on 8 HPM systems.

Writes:
  - benchmarks/measured/out/hpm_validation.json
  - benchmarks/measured/out/hpm_validation.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import numpy as np

from benchmarks.measured._preprocess import load_hpm_system
from vfed.calibration import evaluate_timeseries_fit, fit_hvac_carnot_cop, temporal_block_split
from vfed.devices.hvac import _EIR_FLAT_A, _EIR_FLAT_B, _EIR_FLAT_C, _EIR_SPEED_A, _EIR_SPEED_B, _EIR_SPEED_C

SYSTEM_IDS = (575, 804, 911, 918, 1134, 1207, 1259, 1407)
OUT_DIR = Path(__file__).resolve().parent / "out"


def _eir_curve(m: np.ndarray, mode: str) -> np.ndarray:
    if mode == "flat":
        return _EIR_FLAT_A + _EIR_FLAT_B * m + _EIR_FLAT_C * m * m
    return _EIR_SPEED_A + _EIR_SPEED_B * m + _EIR_SPEED_C * m * m


def main() -> None:
    per_sys: List[Dict] = []
    etas = []
    cv_rmses = []
    defrost_ratios = []
    pl_errs_def = []
    pl_errs_flat = []

    for sid in SYSTEM_IDS:
        df = load_hpm_system(system_id=sid)
        st = df.loc[
            df["is_steady"]
            & df["cop_meas"].notna()
            & df["heatpump_flow_t_c"].notna()
            & df["heatpump_outside_t_c"].notna()
            & (df["lift_k"] >= 5.0)
        ].copy()
        if len(st) < 50:
            continue
        tr_idx, te_idx = temporal_block_split(len(st), train_frac=0.7)
        tr = st.iloc[tr_idx]
        te = st.iloc[te_idx]

        # True hydronic lift: T_cond = flowT, T_evap = outsideT (not roomT).
        fit = fit_hvac_carnot_cop(
            tr["heatpump_outside_t_c"].to_numpy(),
            tr["heatpump_flow_t_c"].to_numpy(),
            tr["cop_meas"].to_numpy(),
            mode="heat",
            min_lift_k=5.0,
        )
        eta = float(fit.extras["eta_II"])
        lift_te = np.maximum(te["lift_k"].to_numpy(), 5.0)
        cop_pred = eta * (te["heatpump_flow_t_c"].to_numpy() + 273.15) / lift_te
        ev = evaluate_timeseries_fit(
            te["cop_meas"].to_numpy(),
            cop_pred,
            {"lift_k": lift_te, "T_ext": te["heatpump_outside_t_c"].to_numpy()},
        )
        etas.append(eta)
        cv_rmses.append(ev["cv_rmse_pct"])

        # Defrost check at matched lift (25..32 K): cold (<4 C) vs mild (>=4 C).
        matched = st.loc[(st["lift_k"] >= 25.0) & (st["lift_k"] <= 32.0)]
        cold = matched.loc[matched["heatpump_outside_t_c"] < 4.0, "cop_meas"]
        mild = matched.loc[matched["heatpump_outside_t_c"] >= 4.0, "cop_meas"]
        d_ratio = float(cold.median() / mild.median()) if (len(cold) >= 10 and len(mild) >= 10) else None
        if d_ratio is not None:
            defrost_ratios.append(d_ratio)

        # Fixed-lift (25..28 K) part-load EIR(m) audit vs default & flat speed curves.
        fl = st.loc[(st["lift_k"] >= 25.0) & (st["lift_k"] <= 28.0)].copy()
        pl_info = None
        if len(fl) >= 30:
            p_max = float(np.quantile(fl["heatpump_elec_w"], 0.95))
            m_arr = np.clip(fl["heatpump_elec_w"].to_numpy() / max(p_max, 1.0), 0.2, 1.0)
            cop_ref = float(np.median(fl.loc[m_arr >= 0.85, "cop_meas"])) if (m_arr >= 0.85).sum() >= 5 else float(fl["cop_meas"].median())
            eir_meas = cop_ref / fl["cop_meas"].to_numpy()
            rmse_def = float(np.sqrt(np.mean((eir_meas - _eir_curve(m_arr, "default")) ** 2)))
            rmse_flat = float(np.sqrt(np.mean((eir_meas - _eir_curve(m_arr, "flat")) ** 2)))
            pl_errs_def.append(rmse_def)
            pl_errs_flat.append(rmse_flat)
            pl_info = {
                "n": int(len(fl)),
                "rmse_default_curve": rmse_def,
                "rmse_flat_curve": rmse_flat,
                "closer_curve": "flat" if rmse_flat < rmse_def else "default",
            }

        per_sys.append(
            {
                "system_id": sid,
                "n_steady": int(len(st)),
                "eta_II_heat": eta,
                "holdout_cop_rmse": ev["rmse"],
                "holdout_cv_rmse_pct": ev["cv_rmse_pct"],
                "holdout_nmbe_pct": ev["nmbe_pct"],
                "holdout_r2": ev["r2"],
                "cold_vs_mild_cop_ratio_matched_lift": d_ratio,
                "part_load_audit_25_28K": pl_info,
            }
        )

    res = {
        "n_systems": len(per_sys),
        "eta_II_median": float(np.median(etas)),
        "eta_II_min": float(np.min(etas)),
        "eta_II_max": float(np.max(etas)),
        "holdout_cv_rmse_median_pct": float(np.median(cv_rmses)),
        "defrost_cold_vs_mild_ratio_median": float(np.median(defrost_ratios)) if defrost_ratios else None,
        "part_load_rmse_default_median": float(np.median(pl_errs_def)) if pl_errs_def else None,
        "part_load_rmse_flat_median": float(np.median(pl_errs_flat)) if pl_errs_flat else None,
        "systems": per_sys,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "hpm_validation.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

    lines = [
        "# heatpumpmonitor.org 8-System Heating COP Validation (V1c)",
        "",
        "All systems exclude domestic hot water (`flowT >= 48 C`) and transient intervals.",
        f"Fleet summary (`n={res['n_systems']}`): median `eta_II = {res['eta_II_median']:.3f}` (range `{res['eta_II_min']:.3f}..{res['eta_II_max']:.3f}`), median holdout `CV(RMSE) = {res['holdout_cv_rmse_median_pct']:.1f}%`.",
        "",
        "| System | Steady n | eta_II | Holdout CV(RMSE) % | Holdout NMBE % | R2 | Cold/Mild @25-32K | Closer EIR Curve |",
        "|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in per_sys:
        dr = f"{s['cold_vs_mild_cop_ratio_matched_lift']:.3f}" if s["cold_vs_mild_cop_ratio_matched_lift"] is not None else "n/a"
        cc = s["part_load_audit_25_28K"]["closer_curve"] if s["part_load_audit_25_28K"] else "n/a"
        lines.append(
            f"| {s['system_id']} | {s['n_steady']} | {s['eta_II_heat']:.3f} | {s['holdout_cv_rmse_pct']:.1f} | {s['holdout_nmbe_pct']:+.1f} | {s['holdout_r2']:.3f} | {dr} | {cc} |"
        )
    lines.append("")
    if res["defrost_cold_vs_mild_ratio_median"] is not None:
        lines.append(f"- Fleet median cold (`<4 C`) / mild (`>=4 C`) COP ratio at matched lift 25-32 K: `{res['defrost_cold_vs_mild_ratio_median']:.3f}`.")
    if res["part_load_rmse_default_median"] is not None:
        lines.append(
            f"- Fixed-lift (25-28 K) EIR curve RMSE median: `default = {res['part_load_rmse_default_median']:.3f}` vs `flat = {res['part_load_rmse_flat_median']:.3f}`."
        )
    (OUT_DIR / "hpm_validation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "systems"}, indent=2))


if __name__ == "__main__":
    main()
