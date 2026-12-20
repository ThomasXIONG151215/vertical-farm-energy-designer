"""Wave 3 V2b: Controllable-parameter mechanism sensitivity suite.

Evaluates four decoupled sensitivity experiments:
  1. Setpoint & photoperiod elasticities (T_sp, RH_sp, photoperiod) in VFED
     (legacy vs upgraded) cross-checked against perturbed Tampa EnergyPlus runs.
  2. Decoupled (hvac_m, hvac_flow_m3h) 2D grid: fallback vs enthalpy SHR.
  3. DEH airflow & low-temp (14..26.7 C, RH 50..85%) sweep: clamp vs dewpoint,
     plus P1/P2 DCHE upper-bound discipline check (SMER_conv < 4.19 / 1.6).
  4. Economizer modes (off / dry_bulb / enthalpy / enthalpy+max_w) in Denver,
     Shanghai, and Tampa.

Writes:
  - benchmarks/sensitivity/out/control_sensitivity_report.json
  - benchmarks/sensitivity/out/control_sensitivity_report.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from benchmarks.bestest.bestest_lib import load_epw
from benchmarks.bestest.energyplus.run_wet_benchmark import (
    DENVER_EPW,
    TAMPA_EPW,
    _build_vfed_project,
    _col,
    run_eplus_case,
)
from vfed.design.engine import DesignEngine
from vfed.design.project import DesignProject
from vfed.devices.dehumidifier import DEHDevice
from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import temp_rh_to_ah

ROOT = Path(__file__).resolve().parents[2]
SHANGHAI_CSV = ROOT / "data" / "weather" / "Shanghai_2025.csv"
OUT_DIR = Path(__file__).resolve().parent / "out"


def _sweep_setpoints_and_ep() -> Dict:
    wx_tampa = load_epw(str(TAMPA_EPW))
    eng = DesignEngine()

    def _run_vfed(upgraded: bool, t_sp: float = 22.0, rh_sp: float = 60.0, pp: int = 16) -> Dict:
        p = _build_vfed_project(upgraded=upgraded)
        d = p.to_dict()
        d["setpoints"]["T_light"] = t_sp
        d["setpoints"]["T_dark"] = t_sp
        d["setpoints"]["RH"] = rh_sp
        d["setpoints"]["RH_dark"] = rh_sp
        d["led"]["photoperiod_hours"] = pp
        res = eng.run(DesignProject.from_dict(d), weather=wx_tampa)
        ts = res.timeseries
        return {
            "hvac_kwh": float(np.sum(ts["E_hvac_Wh"]) / 1000.0),
            "deh_kwh": float(np.sum(ts["E_deh_Wh"]) / 1000.0),
            "total_kwh": float(np.sum(ts["E_hvac_Wh"] + ts["E_deh_Wh"] + ts["E_led_Wh"]) / 1000.0),
        }

    t_grid = [18.0, 20.0, 22.0, 24.0, 26.0]
    rh_grid = [50.0, 55.0, 60.0, 68.0, 75.0]
    pp_grid = [12, 16, 20]

    vfed_t = [{"T_sp": t, "legacy": _run_vfed(False, t_sp=t), "upgraded": _run_vfed(True, t_sp=t)} for t in t_grid]
    vfed_rh = [{"RH_sp": r, "legacy": _run_vfed(False, rh_sp=r), "upgraded": _run_vfed(True, rh_sp=r)} for r in rh_grid]
    vfed_pp = [{"photoperiod_h": pp, "legacy": _run_vfed(False, pp=pp), "upgraded": _run_vfed(True, pp=pp)} for pp in pp_grid]

    # Compact EnergyPlus directional elasticity cross-check (Tampa).
    ep_cases = {}
    for label, kw in (
        ("sens_t20", {"t_cool_c": 20.0, "rh_sp_pct": 60.0}),
        ("sens_t24", {"t_cool_c": 24.0, "rh_sp_pct": 60.0}),
        ("sens_rh55", {"t_cool_c": 22.0, "rh_sp_pct": 55.0}),
        ("sens_rh70", {"t_cool_c": 22.0, "rh_sp_pct": 70.0}),
    ):
        df_ep = run_eplus_case(label, TAMPA_EPW, **kw)
        ep_cases[label] = {
            "hvac_kwh": float(np.sum(_col(df_ep, "Cooling Coil Electricity Rate") + _col(df_ep, "Fan Electricity Rate")) / 1000.0),
            "deh_kwh": float(np.sum(_col(df_ep, "Zone Dehumidifier Electricity Rate")) / 1000.0),
        }
    return {"vfed_t_sp": vfed_t, "vfed_rh_sp": vfed_rh, "vfed_photoperiod": vfed_pp, "ep_tampa_checks": ep_cases}


def _sweep_decoupled_mf() -> List[Dict]:
    hv_fb = HVACDevice(
        P_rated_w=3000.0,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=True),
        flow_m3h=1800.0,
        shr_mode="fallback",
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )
    hv_en = HVACDevice(
        P_rated_w=3000.0,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=True),
        flow_m3h=1800.0,
        shr_mode="enthalpy",
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )
    rows = []
    for m in (0.3, 0.5, 0.7, 1.0):
        for f in (0.4, 0.6, 0.8, 1.0):
            rf = hv_fb.eval_steady(22.0, 68.0, 30.0, mod=m, mode="cool", flow_fraction=f, T_setpoint=22.0)
            re_ = hv_en.eval_steady(22.0, 68.0, 30.0, mod=m, mode="cool", flow_fraction=f, T_setpoint=22.0)
            rows.append(
                {
                    "m": m,
                    "f": f,
                    "shr_fallback": round(rf["SHR"], 4),
                    "shr_enthalpy": round(re_["SHR"], 4),
                    "latent_w_fallback": round((1.0 - rf["SHR"]) * rf["Q_total_W"], 1),
                    "latent_w_enthalpy": round((1.0 - re_["SHR"]) * re_["Q_total_W"], 1),
                }
            )
    return rows


def _sweep_deh_low_temp_and_flow() -> Dict:
    dh_cl = DEHDevice(
        P_ref_w=1000.0, smer=2.2, smer_map=True, power_basis="rated_map",
        low_temp_mode="clamp", flow_m3h=432.0, fan_power_w=40.0,
    )
    dh_dp = DEHDevice(
        P_ref_w=1000.0, smer=2.2, smer_map=True, power_basis="rated_map",
        low_temp_mode="dewpoint", flow_m3h=432.0, fan_power_w=40.0,
    )
    temp_rows = []
    max_smer_seen = 0.0
    for t in (14.0, 16.0, 18.0, 20.0, 21.0, 24.0, 26.7):
        w = temp_rh_to_ah(t, 65.0)
        rc = dh_cl.eval_steady(t, 65.0, w, mod=1.0, flow_fraction=1.0)
        rd = dh_dp.eval_steady(t, 65.0, w, mod=1.0, flow_fraction=1.0)
        max_smer_seen = max(max_smer_seen, rd["smer_eff"])
        temp_rows.append(
            {
                "T_c": t,
                "wr_clamp": round(rc["wr_map_mod"], 4),
                "wr_dewpoint": round(rd["wr_map_mod"], 4),
                "smer_clamp": round(rc["smer_eff"], 4),
                "smer_dewpoint": round(rd["smer_eff"], 4),
            }
        )
    flow_rows = []
    w22 = temp_rh_to_ah(22.0, 65.0)
    for f in (0.4, 0.6, 0.8, 1.0):
        rd = dh_dp.eval_steady(22.0, 65.0, w22, mod=1.0, flow_fraction=f)
        flow_rows.append({"f": f, "m_deh_kgs": rd["M_deh_kgs"], "smer_eff": rd["smer_eff"]})
    return {
        "temp_sweep_rh65": temp_rows,
        "airflow_sweep_t22_rh65": flow_rows,
        "dche_upper_bound_check": {
            "max_conv_smer_seen": round(max_smer_seen, 3),
            "dche_p1_min_smer": 4.19,
            "required_max_conv_smer_at_1p6x": round(4.19 / 1.6, 3),
            "pass": bool(max_smer_seen < 4.19 / 1.6),
        },
    }


def _sweep_economizer() -> List[Dict]:
    wx_sh = pd.read_csv(SHANGHAI_CSV, parse_dates=[0], index_col=0).iloc[:8760]
    climates = [
        ("denver", load_epw(str(DENVER_EPW))),
        ("shanghai", wx_sh),
        ("tampa", load_epw(str(TAMPA_EPW))),
    ]
    eng = DesignEngine()
    rows = []
    for cname, wx in climates:
        for mode_label, env_patch in (
            ("off", {"economizer_enabled": False}),
            ("dry_bulb", {"economizer_enabled": True, "economizer_flow_m3h": 600.0, "economizer_delta_t_k": 1.0, "economizer_mode": "dry_bulb", "erv_fan_power_w": 120.0}),
            ("enthalpy", {"economizer_enabled": True, "economizer_flow_m3h": 600.0, "economizer_delta_t_k": 1.0, "economizer_mode": "enthalpy", "economizer_delta_h_kj_kg": 1.0, "erv_fan_power_w": 120.0}),
            ("enthalpy_max_w_0p010", {"economizer_enabled": True, "economizer_flow_m3h": 600.0, "economizer_delta_t_k": 1.0, "economizer_mode": "enthalpy", "economizer_delta_h_kj_kg": 1.0, "economizer_max_w_kg_kg": 0.010, "erv_fan_power_w": 120.0}),
        ):
            p = _build_vfed_project(upgraded=True)
            d = p.to_dict()
            d["envelope"].update(env_patch)
            res = eng.run(DesignProject.from_dict(d), weather=wx)
            ts = res.timeseries
            erv = res.summary.get("erv", {})
            hvac_kwh = float(np.sum(ts["E_hvac_Wh"]) / 1000.0)
            deh_kwh = float(np.sum(ts["E_deh_Wh"]) / 1000.0)
            fan_kwh = float(erv.get("annual_fan_kwh", 0.0))
            rows.append(
                {
                    "climate": cname,
                    "mode": mode_label,
                    "econ_hours": float(erv.get("economizer_hours", 0.0)),
                    "hvac_kwh": round(hvac_kwh, 1),
                    "deh_kwh": round(deh_kwh, 1),
                    "fan_kwh": round(fan_kwh, 1),
                    "cond_total_kwh": round(hvac_kwh + deh_kwh + fan_kwh, 1),
                }
            )
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    res = {
        "setpoint_and_photoperiod": _sweep_setpoints_and_ep(),
        "decoupled_hvac_m_f": _sweep_decoupled_mf(),
        "deh_low_temp_and_flow": _sweep_deh_low_temp_and_flow(),
        "economizer_modes": _sweep_economizer(),
    }
    (OUT_DIR / "control_sensitivity_report.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

    sp = res["setpoint_and_photoperiod"]
    epc = sp["ep_tampa_checks"]
    dche = res["deh_low_temp_and_flow"]["dche_upper_bound_check"]
    lines = [
        "# Controllable-Parameter Mechanism Sensitivity Report (V2b)",
        "",
        "## 1. Setpoint & Photoperiod Elasticities (Tampa)",
        "",
        f"- EnergyPlus check `T_sp`: 20 C HVAC `{epc['sens_t20']['hvac_kwh']:.1f} kWh` vs 24 C `{epc['sens_t24']['hvac_kwh']:.1f} kWh`",
        f"- EnergyPlus check `RH_sp`: 55% DEH `{epc['sens_rh55']['deh_kwh']:.1f} kWh` vs 70% `{epc['sens_rh70']['deh_kwh']:.1f} kWh`",
        "",
        "| T_sp (C) | Legacy HVAC (kWh) | Upgraded HVAC (kWh) | Upgraded DEH (kWh) |",
        "|---:|---:|---:|---:|",
    ]
    for r in sp["vfed_t_sp"]:
        lines.append(f"| {r['T_sp']:.0f} | {r['legacy']['hvac_kwh']:.1f} | {r['upgraded']['hvac_kwh']:.1f} | {r['upgraded']['deh_kwh']:.1f} |")
    lines += [
        "",
        "| RH_sp (%) | Legacy DEH (kWh) | Upgraded DEH (kWh) | Upgraded HVAC (kWh) |",
        "|---:|---:|---:|---:|",
    ]
    for r in sp["vfed_rh_sp"]:
        lines.append(f"| {r['RH_sp']:.0f} | {r['legacy']['deh_kwh']:.1f} | {r['upgraded']['deh_kwh']:.1f} | {r['upgraded']['hvac_kwh']:.1f} |")
    lines += [
        "",
        "## 2. Decoupled HVAC `(m, f)` Grid (`22 C / 68% RH / 30 C ext`)",
        "",
        "| m | f | SHR fallback | SHR enthalpy | Q_lat fallback (W) | Q_lat enthalpy (W) |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res["decoupled_hvac_m_f"]:
        lines.append(f"| {r['m']:.1f} | {r['f']:.1f} | {r['shr_fallback']:.3f} | {r['shr_enthalpy']:.3f} | {r['latent_w_fallback']:.0f} | {r['latent_w_enthalpy']:.0f} |")
    lines += [
        "",
        "## 3. DEH Low-Temp (`14..26.7 C`) & DCHE Upper-Bound Check",
        "",
        f"- Max conventional SMER across sweep: `{dche['max_conv_smer_seen']:.3f} kg/kWh` vs required `< {dche['required_max_conv_smer_at_1p6x']:.3f}` (P1 DCHE 4.19 / 1.6) -> **PASS={dche['pass']}**",
        "",
        "| T_z (C) | WR clamp | WR dewpoint | SMER clamp | SMER dewpoint |",
        "|---:|---:|---:|---:|---:|",
    ]
    for r in res["deh_low_temp_and_flow"]["temp_sweep_rh65"]:
        lines.append(f"| {r['T_c']:.1f} | {r['wr_clamp']:.3f} | {r['wr_dewpoint']:.3f} | {r['smer_clamp']:.3f} | {r['smer_dewpoint']:.3f} |")
    lines += [
        "",
        "## 4. Economizer Mode Comparison (Denver / Shanghai / Tampa)",
        "",
        "| Climate | Mode | Econ Hours | HVAC (kWh) | DEH (kWh) | Fan (kWh) | Total (kWh) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in res["economizer_modes"]:
        lines.append(f"| {r['climate']} | {r['mode']} | {r['econ_hours']:.1f} | {r['hvac_kwh']:.1f} | {r['deh_kwh']:.1f} | {r['fan_kwh']:.1f} | {r['cond_total_kwh']:.1f} |")
    lines.append("")
    (OUT_DIR / "control_sensitivity_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT_DIR / "control_sensitivity_report.md")


if __name__ == "__main__":
    main()
