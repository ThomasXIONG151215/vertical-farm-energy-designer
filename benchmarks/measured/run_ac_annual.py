"""Wave 3 V1d: Annual AC energy & multivariate slopes vs read-only BW_data.csv.

Reads ``research/xiong-pvbes-photoperiod-2026/BW_data.csv`` strictly read-only
and compares annual AC kWh, AC/LED ratio, and OLS slopes (dP_AC/dT_ext,
dP_AC/dP_LED) against ``preset_609`` (legacy vs Wave-2 upgraded).

Writes:
  - benchmarks/measured/out/ac_annual_validation.json
  - benchmarks/measured/out/ac_annual_validation.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

from vfed.design.engine import DesignEngine
from vfed.design.presets import preset_609
from vfed.design.project import DesignProject
from vfed.devices.hvac import _EP_CAP_FT_COOL, _EP_EIR_FT_COOL

ROOT = Path(__file__).resolve().parents[2]
BW_PATH = ROOT / "research" / "xiong-pvbes-photoperiod-2026" / "BW_data.csv"
WEATHER_PATH = ROOT / "data" / "weather" / "Shanghai_2025.csv"
OUT_DIR = Path(__file__).resolve().parent / "out"


def _ols_slopes(p_ac_kw: np.ndarray, t_ext_c: np.ndarray, p_led_kw: np.ndarray) -> Dict[str, float]:
    mask = np.isfinite(p_ac_kw) & np.isfinite(t_ext_c) & np.isfinite(p_led_kw)
    X = np.column_stack([np.ones(int(mask.sum())), t_ext_c[mask], p_led_kw[mask]])
    y = p_ac_kw[mask]
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ beta
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    return {
        "intercept_kw": float(beta[0]),
        "slope_t_ext_kw_per_k": float(beta[1]),
        "slope_p_led_kw_per_kw": float(beta[2]),
        "r2": float(1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else 0.0,
    }


def _load_shanghai_weather() -> pd.DataFrame:
    df = pd.read_csv(WEATHER_PATH, parse_dates=[0], index_col=0)
    return df.iloc[:8760].copy()


def main() -> None:
    bw = pd.read_csv(BW_PATH)
    bw["LED_total"] = bw["LED1"] + bw["LED2"] + bw["LED3"]
    # Drop Feb 29 (2024 leap day) so 8760 hourly rows align to Shanghai_2025.csv.
    bw_8760 = bw.loc[~bw["Date"].astype(str).str.endswith("-02-29")].iloc[:8760].reset_index(drop=True)
    wx = _load_shanghai_weather()

    meas_ac_kwh = float(bw["AC"].sum())
    meas_led_kwh = float(bw["LED_total"].sum())
    meas_ratio = meas_ac_kwh / max(meas_led_kwh, 1e-9)
    meas_slopes = _ols_slopes(
        bw_8760["AC"].to_numpy(dtype=float),
        wx["temperature_2m"].to_numpy(dtype=float),
        bw_8760["LED_total"].to_numpy(dtype=float),
    )

    eng = DesignEngine()
    p_leg = preset_609()
    r_leg = eng.run(p_leg, weather=wx)

    d_upg = preset_609().to_dict()
    d_upg["hvac"].update(
        {
            "cop_soft_cap": True,
            "power_model": "capacity_anchored",
            "cap_ft_cool": list(_EP_CAP_FT_COOL),
            "eir_ft_cool": list(_EP_EIR_FT_COOL),
            "hvac_flow_m3h": 1200.0,
            "shr_mode": "enthalpy",
        }
    )
    d_upg["deh"].update(
        {
            "smer_map": True,
            "power_basis": "rated_map",
            "low_temp_mode": "dewpoint",
        }
    )
    p_upg = DesignProject.from_dict(d_upg)
    r_upg = eng.run(p_upg, weather=wx)

    def _sim_stats(res) -> Dict:
        ts = res.timeseries
        p_ac_kw = np.asarray(ts["E_hvac_Wh"], dtype=float) / 1000.0
        p_led_kw = np.asarray(ts["E_led_Wh"], dtype=float) / 1000.0
        t_ext = wx["temperature_2m"].to_numpy(dtype=float)
        ac_kwh = float(np.sum(p_ac_kw))
        led_kwh = float(np.sum(p_led_kw))
        return {
            "annual_ac_kwh": ac_kwh,
            "annual_led_kwh": led_kwh,
            "ac_over_led_ratio": ac_kwh / max(led_kwh, 1e-9),
            "annual_deh_kwh": float(np.sum(np.asarray(ts["E_deh_Wh"], dtype=float)) / 1000.0),
            "slopes": _ols_slopes(p_ac_kw, t_ext, p_led_kw),
        }

    out = {
        "caveat": "BW_data.csv is 2024 leap-year measured data from a smaller Shanghai PFAL chamber (4,232 kWh LED vs preset_609 42,048 kWh LED); Feb 29 is dropped solely for 8760-h weather alignment with Shanghai_2025.csv. Note also that preset_609 uses T_light=22 C / T_dark=21 C, which produces a negative OLS dP_AC/dP_LED slope when colinear with photoperiod setpoint shifts.",
        "measured_bw_data": {
            "annual_ac_kwh_full_year": meas_ac_kwh,
            "annual_led_kwh_full_year": meas_led_kwh,
            "ac_over_led_ratio": meas_ratio,
            "slopes": meas_slopes,
        },
        "preset_609_legacy": _sim_stats(r_leg),
        "preset_609_upgraded": _sim_stats(r_upg),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "ac_annual_validation.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    mb = out["measured_bw_data"]
    sl = out["preset_609_legacy"]
    su = out["preset_609_upgraded"]
    lines = [
        "# Shanghai BW_data.csv Annual AC & Slope Validation (V1d)",
        "",
        f"Caveat: {out['caveat']}",
        "",
        "| Metric | Measured BW_data | preset_609 Legacy | preset_609 Upgraded |",
        "|---|---:|---:|---:|",
        f"| Annual AC (kWh) | {mb['annual_ac_kwh_full_year']:.1f} | {sl['annual_ac_kwh']:.1f} | {su['annual_ac_kwh']:.1f} |",
        f"| Annual LED (kWh) | {mb['annual_led_kwh_full_year']:.1f} | {sl['annual_led_kwh']:.1f} | {su['annual_led_kwh']:.1f} |",
        f"| AC / LED ratio | {mb['ac_over_led_ratio']:.3f} | {sl['ac_over_led_ratio']:.3f} | {su['ac_over_led_ratio']:.3f} |",
        f"| dP_AC / dT_ext (kW/K) | {mb['slopes']['slope_t_ext_kw_per_k']:.4f} | {sl['slopes']['slope_t_ext_kw_per_k']:.4f} | {su['slopes']['slope_t_ext_kw_per_k']:.4f} |",
        f"| dP_AC / dP_LED (kW/kW) | {mb['slopes']['slope_p_led_kw_per_kw']:.4f} | {sl['slopes']['slope_p_led_kw_per_kw']:.4f} | {su['slopes']['slope_p_led_kw_per_kw']:.4f} |",
        f"| OLS R2 | {mb['slopes']['r2']:.3f} | {sl['slopes']['r2']:.3f} | {su['slopes']['r2']:.3f} |",
        "",
    ]
    (OUT_DIR / "ac_annual_validation.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
