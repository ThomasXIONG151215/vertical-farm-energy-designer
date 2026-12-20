"""Wave 3 V1b: Validate VFED HVAC and DEH models against NIST NZERTF 2014 & 2015 data.

Zero data leakage:
  - Test 1 (SHR): Fit on 2014 cooling hours, evaluate out-of-sample on 2015.
  - Test 2 (HP Power): Fit on 2014, freeze parameters, evaluate out-of-sample on 2015.
  - Test 3 (2015 DEH): Air-side steady balance + 70%/30% chronological block holdout.

Writes:
  - benchmarks/measured/out/nist_validation.json
  - benchmarks/measured/out/nist_validation.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

from benchmarks.measured._preprocess import load_nist_hvac
from vfed.calibration import (
    evaluate_timeseries_fit,
    fit_hvac_carnot_cop,
    fit_plf_standby,
    temporal_block_split,
)
from vfed.devices.dehumidifier import DEHDevice
from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import temp_rh_to_ah
from vfed.physics.shr import DynamicSHR

OUT_DIR = Path(__file__).resolve().parent / "out"


def _daily_sum_metrics(df_ts: pd.DataFrame, meas_col: str, pred_col: str) -> Dict:
    d = df_ts.copy()
    d["date"] = pd.to_datetime(d["timestamp"]).dt.floor("D")
    daily = d.groupby("date")[[meas_col, pred_col]].sum()
    return evaluate_timeseries_fit(daily[meas_col].to_numpy(), daily[pred_col].to_numpy())


def run_test1_shr(d14: pd.DataFrame, d15: pd.DataFrame) -> Dict:
    def _filter(df: pd.DataFrame) -> pd.DataFrame:
        sub = df.loc[
            (df["hp_mode"] == "cool")
            & df["T_ret_c"].notna()
            & df["RH_ret_pct"].notna()
            & df["h_ret_kj"].notna()
            & df["h_sup_kj"].notna()
            & df["SHR_meas"].notna()
            & ((df["h_ret_kj"] - df["h_sup_kj"]) > 1.0)
        ].copy()
        return sub

    s14, s15 = _filter(d14), _filter(d15)

    def _pred_fallback(df: pd.DataFrame, t_drop: float) -> np.ndarray:
        calc = DynamicSHR(BF=0.15, t_coil_drop=t_drop)
        return np.array(
            [
                calc.calc_shr_fallback(float(t), float(rh), float(t))
                for t, rh in zip(df["T_ret_c"], df["RH_ret_pct"])
            ]
        )

    def _pred_enthalpy(df: pd.DataFrame, bf: float) -> np.ndarray:
        calc = DynamicSHR(BF=bf)
        # Airflow-independent: Q_total / m_air == (h_ret - h_sup) * 1000 J/kg.
        out = []
        for t, rh, dh in zip(df["T_ret_c"], df["RH_ret_pct"], df["h_ret_kj"] - df["h_sup_kj"]):
            shr, _ = calc.calc_shr_enthalpy(float(t), float(rh), float(dh) * 1000.0, 1.0, bf=bf)
            out.append(shr)
        return np.array(out)

    # Fit t_coil_drop and BF strictly on 2014.
    y14 = s14["SHR_meas"].to_numpy()
    y15 = s15["SHR_meas"].to_numpy()
    t_drops = np.linspace(4.0, 16.0, 25)
    best_td = float(min(t_drops, key=lambda td: np.mean((_pred_fallback(s14, td) - y14) ** 2)))

    bfs = np.linspace(0.02, 0.50, 25)
    best_bf = float(min(bfs, key=lambda b: np.mean((_pred_enthalpy(s14, b) - y14) ** 2)))

    p_fb9 = _pred_fallback(s15, 9.0)
    p_fb_cal = _pred_fallback(s15, best_td)
    p_enth = _pred_enthalpy(s15, best_bf)

    return {
        "n_train_2014": int(len(s14)),
        "n_test_2015": int(len(s15)),
        "meas_2015_median": float(np.median(y15)),
        "fit_t_coil_drop_c": best_td,
        "fit_bf": best_bf,
        "test_2015_fallback_9k": evaluate_timeseries_fit(y15, p_fb9, {"T_ext": s15["T_ext_c"].to_numpy()}),
        "test_2015_fallback_cal": evaluate_timeseries_fit(y15, p_fb_cal, {"T_ext": s15["T_ext_c"].to_numpy()}),
        "test_2015_enthalpy_cal": evaluate_timeseries_fit(y15, p_enth, {"T_ext": s15["T_ext_c"].to_numpy()}),
    }


def run_test2_hp_power(d14: pd.DataFrame, d15: pd.DataFrame) -> Dict:
    def _clean_hp(df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[
            df["P_hp_total_w"].notna()
            & df["T_ret_c"].notna()
            & df["RH_ret_pct"].notna()
            & df["T_ext_c"].notna()
            & df["hp_mode"].isin(["cool", "heat_hp", "heat_aux", "standby"])
        ].copy()

    h14, h15 = _clean_hp(d14), _clean_hp(d15)

    # Estimate nominal supply air mass flow from 2014 steady cooling hours (unclipped median logged).
    c14 = h14.loc[(h14["hp_mode"] == "cool") & ((h14["h_ret_kj"] - h14["h_sup_kj"]) > 2.0)].copy()
    dh_c14 = (c14["h_ret_kj"] - c14["h_sup_kj"]).to_numpy() * 1000.0
    p_c14 = c14["P_hp_total_w"].to_numpy()
    m_dot_raw = float(np.median((3.5 * np.maximum(p_c14 - 250.0, 100.0)) / np.maximum(dh_c14, 1000.0)))
    m_dot_nom = float(np.clip(m_dot_raw, 0.08, 0.90))

    # Calibrate standby, rated powers, eta_II, cop_heat, aux_heat_w strictly on 2014.
    standby_w = float(np.median(h14.loc[h14["hp_mode"] == "standby", "P_hp_total_w"]))
    p_cool_rated = float(np.quantile(p_c14, 0.95))
    q_cool_est14 = m_dot_nom * dh_c14
    cop_cool_est14 = np.clip(q_cool_est14 / np.maximum(p_c14 - 300.0, 200.0), 1.5, 6.0)
    fit_eta = fit_hvac_carnot_cop(
        c14["T_ret_c"].to_numpy() - 8.0,
        c14["T_ext_c"].to_numpy() + 15.0,
        cop_cool_est14,
        mode="cool",
    )
    eta_ii_cal = float(fit_eta.extras["eta_II"])

    ht14 = h14.loc[(h14["hp_mode"] == "heat_hp") & ((h14["h_sup_kj"] - h14["h_ret_kj"]) > 2.0)].copy()
    p_heat_rated = float(np.quantile(ht14["P_hp_total_w"], 0.95))
    q_heat_est14 = m_dot_nom * (ht14["h_sup_kj"] - ht14["h_ret_kj"]).to_numpy() * 1000.0
    cop_heat_est14 = np.clip(q_heat_est14 / np.maximum(ht14["P_hp_total_w"].to_numpy(), 200.0), 1.5, 5.0)
    # Anchor cop_heat at A7/A20 via Carnot fit.
    fit_h_eta = fit_hvac_carnot_cop(
        ht14["T_ext_c"].to_numpy() - 15.0,
        ht14["T_ret_c"].to_numpy() + 8.0,
        cop_heat_est14,
        mode="heat",
    )
    eta_h = float(fit_h_eta.extras["eta_II"])
    cop_heat_a7 = float(np.clip(eta_h * (20.0 + 8.0 + 273.15) / ((20.0 + 8.0) - (7.0 - 15.0)), 1.5, 5.0))

    aux14 = h14.loc[h14["hp_mode"] == "heat_aux"]
    aux_heat_w = float(max(0.0, np.median(aux14["P_hp_indoor_w"]) - 350.0)) if len(aux14) else 0.0

    # Fit cycling degradation on 2014 cooling rows.
    # For NIST hourly averages, p_c14 includes continuous fan draw (~250 W); fit PLF only
    # after removing standby and fan so compressor PLR is apples-to-apples.
    plr_c14 = np.clip((p_c14 - 250.0) / max(p_cool_rated - 250.0, 1.0), 0.0, 1.0)
    fit_plf = fit_plf_standby(plr_c14, np.maximum(0.0, p_c14 - 250.0), max(p_cool_rated - 250.0, 1.0))
    plf_cd_cal = float(fit_plf.extras["plf_cd"])

    hv_leg = HVACDevice(
        P_rated_w=p_cool_rated,
        P_rated_heat_w=p_heat_rated,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=False),
        cop_heat=3.0,
        fan_power_w=250.0,
        power_model="legacy",
        standby_w=0.0,
        aux_heat_w=0.0,
        plf_cd=0.0,
    )
    hv_upg = HVACDevice(
        P_rated_w=max(p_cool_rated - 250.0, 500.0),
        P_rated_heat_w=max(p_heat_rated - 250.0, 500.0),
        Q_rated_cool_w=max(p_cool_rated - 250.0, 500.0) * hv_leg.cop(35.0, 26.7),
        cop=COPModel(mode="carnot", eta_II=eta_ii_cal, cop_soft_cap=True),
        cop_heat=cop_heat_a7,
        fan_power_w=250.0,
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
        standby_w=standby_w,
        aux_heat_w=aux_heat_w,
        plf_cd=plf_cd_cal,
    )

    def _eval_year(df: pd.DataFrame, hv: HVACDevice) -> tuple[np.ndarray, pd.DataFrame]:
        preds = np.zeros(len(df), dtype=float)
        for idx, row in enumerate(df.itertuples(index=False)):
            mode = row.hp_mode
            if mode == "standby":
                r = hv.eval_for_load(0.0, float(row.T_ret_c), float(row.RH_ret_pct), float(row.T_ext_c), mode="cool")
            elif mode == "cool":
                dh = max(0.0, float(row.h_ret_kj) - float(row.h_sup_kj)) * 1000.0
                q_req = m_dot_nom * dh if np.isfinite(dh) else 0.0
                r = hv.eval_for_load(q_req, float(row.T_ret_c), float(row.RH_ret_pct), float(row.T_ext_c), mode="cool")
            else:
                dh = max(0.0, float(row.h_sup_kj) - float(row.h_ret_kj)) * 1000.0
                q_req = m_dot_nom * dh if np.isfinite(dh) else 0.0
                r = hv.eval_for_load(q_req, float(row.T_ret_c), float(row.RH_ret_pct), float(row.T_ext_c), mode="heat")
            preds[idx] = r["P_elec_W"]
        out = df[["timestamp", "hp_mode", "P_hp_total_w", "T_ext_c"]].copy()
        out["P_pred_w"] = preds
        return preds, out

    _, df_leg15 = _eval_year(h15, hv_leg)
    _, df_upg15 = _eval_year(h15, hv_upg)

    def _subset_metrics(df_eval: pd.DataFrame, label: str) -> Dict:
        res = {
            "hourly_all": evaluate_timeseries_fit(
                df_eval["P_hp_total_w"].to_numpy(),
                df_eval["P_pred_w"].to_numpy(),
                {"T_ext": df_eval["T_ext_c"].to_numpy()},
            ),
            "daily_all": _daily_sum_metrics(df_eval, "P_hp_total_w", "P_pred_w"),
        }
        for mode in ("cool", "heat_hp"):
            sub = df_eval.loc[df_eval["hp_mode"] == mode]
            if len(sub) > 10:
                res[f"hourly_{mode}"] = evaluate_timeseries_fit(
                    sub["P_hp_total_w"].to_numpy(),
                    sub["P_pred_w"].to_numpy(),
                    {"T_ext": sub["T_ext_c"].to_numpy()},
                )
        return res

    return {
        "calibrated_on_2014": {
            "m_dot_nom_kgs": m_dot_nom,
            "p_cool_rated_w": p_cool_rated,
            "p_heat_rated_w": p_heat_rated,
            "eta_II_cool": eta_ii_cal,
            "cop_heat_a7": cop_heat_a7,
            "standby_w": standby_w,
            "aux_heat_w": aux_heat_w,
            "plf_cd": plf_cd_cal,
        },
        "n_train_2014": int(len(h14)),
        "n_test_2015": int(len(h15)),
        "test_2015_legacy": _subset_metrics(df_leg15, "legacy"),
        "test_2015_upgraded": _subset_metrics(df_upg15, "upgraded"),
    }


def run_test3_deh_2015(d15: pd.DataFrame) -> Dict:
    valid = d15.loc[
        d15["deh_mode"].isin(["standby", "part_load", "full_steady"]) & d15["deh_flow_cfm"].notna()
    ].copy()
    stby = valid.loc[valid["deh_mode"] == "standby"]
    full = valid.loc[valid["deh_mode"] == "full_steady"]

    p_stby_med = float(full["P_deh_w"].median()) if len(stby) == 0 else float(stby["P_deh_w"].median())
    p_full_med = float(full["P_deh_w"].median())
    q_sens_med = float(full["deh_q_sens_w"].median())
    q_lat_med = float(full["deh_q_lat_est_w"].median())
    smer_med = float(full["deh_smer_est"].median())
    dt_med = float((full["T_deh_out_c"] - full["T_deh_in_c"]).median())

    # 70%/30% chronological block holdout on 2015 DEH power.
    tr_idx, te_idx = temporal_block_split(len(valid), train_frac=0.7)
    tr = valid.iloc[tr_idx]
    te = valid.iloc[te_idx]

    tr_full = tr.loc[tr["deh_mode"] == "full_steady"]
    p_ref_tr = float(tr_full["P_deh_w"].median()) if len(tr_full) else p_full_med
    flow_full_tr = float(tr_full["deh_flow_cfm"].median()) if len(tr_full) else float(full["deh_flow_cfm"].median())
    smer_tr = float(np.clip(tr_full["deh_smer_est"].median(), 0.3, 3.0)) if len(tr_full) else float(np.clip(smer_med, 0.3, 3.0))
    stby_tr = float(tr.loc[tr["deh_mode"] == "standby", "P_deh_w"].median()) if (tr["deh_mode"] == "standby").any() else 0.0

    # Duty proxy from independent airflow sensor (HVAC_DehumidifierAirflow / flow_full_tr),
    # completely independent of P_deh_w so holdout has zero target leakage.
    plr_tr = np.clip(tr["deh_flow_cfm"].to_numpy() / max(flow_full_tr, 1.0), 0.0, 1.0)
    fit_plf = fit_plf_standby(plr_tr, tr["P_deh_w"].to_numpy(), p_ref_tr)
    plf_cd_tr = float(fit_plf.extras["plf_cd"])

    # Anchor DOE (26.7 C / 60% RH) rated power from the training steady operating point
    # so wr_map/ef_map do NOT double-derate a power measured at ~22 C / 45% RH.
    t_tr_med = float(tr_full["T_deh_in_c"].median()) if len(tr_full) else 22.0
    rh_tr_med = float(tr_full["RH_living_pct"].median()) if (len(tr_full) and tr_full["RH_living_pct"].notna().any()) else 45.0
    _probe = DEHDevice(
        P_ref_w=p_ref_tr, smer=smer_tr, fan_power_w=0.0,
        control="on_off", smer_map=True, power_basis="rated_map", low_temp_mode="dewpoint",
    )
    _wr_tr = _probe._wr_map_mod(t_tr_med, rh_tr_med)
    _ef_tr = _probe._ef_map_mod(t_tr_med, rh_tr_med)
    p_ref_doe = float(p_ref_tr * _ef_tr / max(_wr_tr, 0.1))

    dh_leg = DEHDevice(
        P_ref_w=p_ref_tr,
        smer=smer_tr,
        fan_power_w=0.0,
        control="vfd",
        smer_map=False,
        power_basis="legacy_poly",
        plf_cd=0.0,
        standby_w=0.0,
    )
    dh_upg = DEHDevice(
        P_ref_w=p_ref_doe,
        smer=smer_tr,
        fan_power_w=0.0,
        control="on_off",
        smer_map=True,
        power_basis="rated_map",
        low_temp_mode="dewpoint",
        plf_cd=plf_cd_tr,
        standby_w=stby_tr,
    )

    def _eval_deh(df: pd.DataFrame, dh: DEHDevice) -> np.ndarray:
        preds = np.zeros(len(df), dtype=float)
        rh_fb = float(df["RH_living_pct"].median()) if df["RH_living_pct"].notna().any() else 45.0
        for idx, row in enumerate(df.itertuples(index=False)):
            t_in = float(row.T_deh_in_c) if np.isfinite(row.T_deh_in_c) else 22.0
            rh_in = float(row.RH_living_pct) if np.isfinite(row.RH_living_pct) else rh_fb
            w_in = temp_rh_to_ah(t_in, rh_in)
            duty_obs = float(np.clip(row.deh_flow_cfm / max(flow_full_tr, 1.0), 0.0, 1.0))
            if duty_obs <= 0.05:
                preds[idx] = dh.eval_for_load(0.0, t_in, rh_in, w_in)["P_elec_W"]
            else:
                full_r = dh.eval_steady(t_in, rh_in, w_in, mod=1.0)
                preds[idx] = dh.eval_for_load(duty_obs * full_r["M_deh_kgs"], t_in, rh_in, w_in)["P_elec_W"]
        return preds

    p_leg = _eval_deh(te, dh_leg)
    p_upg = _eval_deh(te, dh_upg)
    y_te = te["P_deh_w"].to_numpy()
    te_leg = te[["timestamp", "P_deh_w"]].assign(P_pred_w=p_leg)
    te_upg = te[["timestamp", "P_deh_w"]].assign(P_pred_w=p_upg)

    return {
        "n_valid_2015": int(len(valid)),
        "n_standby": int(len(stby)),
        "n_full_steady": int(len(full)),
        "steady_balance": {
            "standby_median_w": p_stby_med,
            "full_power_median_w": p_full_med,
            "delta_t_median_c": dt_med,
            "q_sens_median_w": q_sens_med,
            "q_lat_est_median_w": q_lat_med,
            "smer_est_median_kg_kwh": smer_med,
        },
        "train_params": {
            "p_ref_w": p_ref_tr,
            "p_ref_doe_anchored_w": p_ref_doe,
            "flow_full_cfm": flow_full_tr,
            "train_t_med_c": t_tr_med,
            "train_rh_med_pct": rh_tr_med,
            "smer_est": smer_tr,
            "standby_w": stby_tr,
            "plf_cd": plf_cd_tr,
        },
        "holdout_note": "NIST 2015 lacks a condensate mass scale; holdout compares VFD legacy_poly vs on_off rated_map+dewpoint+PLF+standby using independent airflow-derived duty fraction (HVAC_DehumidifierAirflow / flow_full_tr, zero P_deh_w leakage) on the 30% contiguous block.",
        "holdout_legacy_hourly": evaluate_timeseries_fit(y_te, p_leg),
        "holdout_upgraded_hourly": evaluate_timeseries_fit(y_te, p_upg),
        "holdout_legacy_daily": _daily_sum_metrics(te_leg, "P_deh_w", "P_pred_w"),
        "holdout_upgraded_daily": _daily_sum_metrics(te_upg, "P_deh_w", "P_pred_w"),
    }


def main() -> None:
    d14 = load_nist_hvac(year=2014)
    d15 = load_nist_hvac(year=2015)
    res = {
        "test1_cooling_shr": run_test1_shr(d14, d15),
        "test2_hp_power_cross_year": run_test2_hp_power(d14, d15),
        "test3_deh_2015": run_test3_deh_2015(d15),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "nist_validation.json").write_text(json.dumps(res, indent=2), encoding="utf-8")

    t1, t2, t3 = res["test1_cooling_shr"], res["test2_hp_power_cross_year"], res["test3_deh_2015"]
    lines = [
        "# NIST NZERTF 2014/2015 Validation Report (V1b)",
        "",
        "## Test 1 — Airflow-Independent Cooling SHR (Calibrate 2014, Test 2015)",
        "",
        f"- 2014 train hours: {t1['n_train_2014']}, 2015 test hours: {t1['n_test_2015']}, measured 2015 median SHR: {t1['meas_2015_median']:.3f}",
        f"- Fitted `t_coil_drop` (2014): {t1['fit_t_coil_drop_c']:.2f} C; fitted `BF` (2014): {t1['fit_bf']:.3f}",
        "",
        "| Model | RMSE | MAE | MBE | R2 |",
        "|---|---:|---:|---:|---:|",
        f"| fallback (9 K) | {t1['test_2015_fallback_9k']['rmse']:.3f} | {t1['test_2015_fallback_9k']['mae']:.3f} | {t1['test_2015_fallback_9k']['mbe']:+.3f} | {t1['test_2015_fallback_9k']['r2']:.3f} |",
        f"| fallback (calibrated) | {t1['test_2015_fallback_cal']['rmse']:.3f} | {t1['test_2015_fallback_cal']['mae']:.3f} | {t1['test_2015_fallback_cal']['mbe']:+.3f} | {t1['test_2015_fallback_cal']['r2']:.3f} |",
        f"| enthalpy (h_ADP, BF fit) | {t1['test_2015_enthalpy_cal']['rmse']:.3f} | {t1['test_2015_enthalpy_cal']['mae']:.3f} | {t1['test_2015_enthalpy_cal']['mbe']:+.3f} | {t1['test_2015_enthalpy_cal']['r2']:.3f} |",
        "",
        "## Test 2 — Cross-Year Heat Pump Power (Calibrate 2014, Freeze & Test 2015)",
        "",
        f"- Calibrated on 2014: `m_dot_nom={t2['calibrated_on_2014']['m_dot_nom_kgs']:.3f} kg/s`, `eta_II={t2['calibrated_on_2014']['eta_II_cool']:.3f}`, `cop_heat_a7={t2['calibrated_on_2014']['cop_heat_a7']:.2f}`, `standby_w={t2['calibrated_on_2014']['standby_w']:.1f} W`, `aux_heat_w={t2['calibrated_on_2014']['aux_heat_w']:.1f} W`, `plf_cd={t2['calibrated_on_2014']['plf_cd']:.3f}`",
        "",
        "| Case | Period | RMSE (W) | CV(RMSE) % | NMBE % | R2 | ASHRAE 14 |",
        "|---|---|---:|---:|---:|---:|---|",
        f"| Legacy | Hourly all | {t2['test_2015_legacy']['hourly_all']['rmse']:.1f} | {t2['test_2015_legacy']['hourly_all']['cv_rmse_pct']:.1f} | {t2['test_2015_legacy']['hourly_all']['nmbe_pct']:+.1f} | {t2['test_2015_legacy']['hourly_all']['r2']:.3f} | {t2['test_2015_legacy']['hourly_all']['ashrae14_hourly_pass']} |",
        f"| Upgraded | Hourly all | {t2['test_2015_upgraded']['hourly_all']['rmse']:.1f} | {t2['test_2015_upgraded']['hourly_all']['cv_rmse_pct']:.1f} | {t2['test_2015_upgraded']['hourly_all']['nmbe_pct']:+.1f} | {t2['test_2015_upgraded']['hourly_all']['r2']:.3f} | {t2['test_2015_upgraded']['hourly_all']['ashrae14_hourly_pass']} |",
        f"| Legacy | Daily all | {t2['test_2015_legacy']['daily_all']['rmse']:.1f} | {t2['test_2015_legacy']['daily_all']['cv_rmse_pct']:.1f} | {t2['test_2015_legacy']['daily_all']['nmbe_pct']:+.1f} | {t2['test_2015_legacy']['daily_all']['r2']:.3f} | {t2['test_2015_legacy']['daily_all']['ashrae14_daily_pass']} |",
        f"| Upgraded | Daily all | {t2['test_2015_upgraded']['daily_all']['rmse']:.1f} | {t2['test_2015_upgraded']['daily_all']['cv_rmse_pct']:.1f} | {t2['test_2015_upgraded']['daily_all']['nmbe_pct']:+.1f} | {t2['test_2015_upgraded']['daily_all']['r2']:.3f} | {t2['test_2015_upgraded']['daily_all']['ashrae14_daily_pass']} |",
        "",
        "## Test 3 — 2015 Dedicated Dehumidifier",
        "",
        f"- Steady full-load (`n={t3['n_full_steady']}`): median `P={t3['steady_balance']['full_power_median_w']:.1f} W`, `dT={t3['steady_balance']['delta_t_median_c']:.2f} C`, `Q_sens={t3['steady_balance']['q_sens_median_w']:.1f} W`, implied `Q_lat={t3['steady_balance']['q_lat_est_median_w']:.1f} W`, implied `SMER={t3['steady_balance']['smer_est_median_kg_kwh']:.3f} kg/kWh`",
        f"- Standby (`n={t3['n_standby']}`): median `P={t3['steady_balance']['standby_median_w']:.2f} W`",
        f"- Note: {t3['holdout_note']}",
        "",
        "| Case | Period | RMSE (W) | CV(RMSE) % | NMBE % | R2 |",
        "|---|---|---:|---:|---:|---:|",
        f"| Legacy (VFD poly) | Hourly holdout | {t3['holdout_legacy_hourly']['rmse']:.1f} | {t3['holdout_legacy_hourly']['cv_rmse_pct']:.1f} | {t3['holdout_legacy_hourly']['nmbe_pct']:+.1f} | {t3['holdout_legacy_hourly']['r2']:.3f} |",
        f"| Upgraded (on_off+map+PLF+stby) | Hourly holdout | {t3['holdout_upgraded_hourly']['rmse']:.1f} | {t3['holdout_upgraded_hourly']['cv_rmse_pct']:.1f} | {t3['holdout_upgraded_hourly']['nmbe_pct']:+.1f} | {t3['holdout_upgraded_hourly']['r2']:.3f} |",
        f"| Legacy (VFD poly) | Daily holdout | {t3['holdout_legacy_daily']['rmse']:.1f} | {t3['holdout_legacy_daily']['cv_rmse_pct']:.1f} | {t3['holdout_legacy_daily']['nmbe_pct']:+.1f} | {t3['holdout_legacy_daily']['r2']:.3f} |",
        f"| Upgraded (on_off+map+PLF+stby) | Daily holdout | {t3['holdout_upgraded_daily']['rmse']:.1f} | {t3['holdout_upgraded_daily']['cv_rmse_pct']:.1f} | {t3['holdout_upgraded_daily']['nmbe_pct']:+.1f} | {t3['holdout_upgraded_daily']['r2']:.3f} |",
        "",
    ]
    (OUT_DIR / "nist_validation.md").write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT_DIR / "nist_validation.md")
    print(json.dumps({"t1_rmse": {k: round(t1[k]["rmse"], 3) for k in ("test_2015_fallback_9k", "test_2015_fallback_cal", "test_2015_enthalpy_cal")}, "t2_cv": {"leg_h": round(t2["test_2015_legacy"]["hourly_all"]["cv_rmse_pct"], 2), "upg_h": round(t2["test_2015_upgraded"]["hourly_all"]["cv_rmse_pct"], 2)}, "t3_cv": {"leg_h": round(t3["holdout_legacy_hourly"]["cv_rmse_pct"], 2), "upg_h": round(t3["holdout_upgraded_hourly"]["cv_rmse_pct"], 2)}}, indent=2))


if __name__ == "__main__":
    main()
