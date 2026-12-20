"""Unified preprocessing for local measured HVAC, DEH, and heat-pump datasets.

Reads downloaded datasets under ``user-gym/benchmarks/data_downloads/`` (git-ignored)
and returns cleaned SI-unit pandas DataFrames with state labels and derived
psychrometrics.  Raises ``FileNotFoundError`` loudly when a requested local file
is absent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

from vfed.physics.psychrometrics import (
    enthalpy,
    latent_heat_vaporization,
    moist_air_density,
    saturation_vapor_pressure,
    temp_rh_to_ah,
)

CFM_TO_M3S = 0.00047194745
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "user-gym" / "benchmarks" / "data_downloads"


def _f_to_c(series: pd.Series) -> pd.Series:
    return (series - 32.0) * (5.0 / 9.0)


def _looks_like_fahrenheit(series: pd.Series, name: str) -> bool:
    """Detect whether an air-temperature column is actually stored in Fahrenheit.

    NIST NZERTF 2014/2015 metadata mislabels return/supply dry-bulb and dewpoint
    channels as ``degrees C`` even though the recorded values sit around 45-78 F.
    """
    valid = pd.to_numeric(series, errors="coerce")
    valid = valid[(valid > -100.0) & (valid < 200.0)]
    if valid.empty:
        return False
    med = float(valid.median())
    if name == "outdoor":
        # Gaithersburg MD annual median outdoor temp is ~12-14 C (~54-57 F).
        return med > 35.0
    # Indoor return/supply/dewpoint median in F is ~46-72 F vs 8-22 C.
    return med > 35.0


def _safe_temp_clean(series: pd.Series, lo_c: float = -40.0, hi_c: float = 80.0) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    return s.where((s >= lo_c) & (s <= hi_c), np.nan)


def _safe_power_clean(series: pd.Series, min_w: float = -5.0, max_w: float = 30000.0) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    return s.where((s >= min_w) & (s <= max_w), np.nan)


def _safe_flow_clean(series: pd.Series, min_cfm: float = 0.0, max_cfm: float = 2000.0) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    return s.where((s >= min_cfm) & (s <= max_cfm), np.nan)


def _safe_rh_clean(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    # NIST IndEnv RH is stored on [0, 1] scale; detect and convert to %.
    valid = s[(s > 0.0) & (s <= 100.0)]
    if not valid.empty and float(valid.quantile(0.95)) <= 1.2:
        s = s * 100.0
    return s.where((s > 0.0) & (s <= 100.0), np.nan)


def _parse_nist_timestamp(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", utc=True)


def _compute_psychro_vec(
    t_db_c: np.ndarray,
    t_dp_c: np.ndarray,
    pressure_kpa: float = 101.325,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vector-friendly wrapper returning (RH_pct, W_kg_kg, h_kj_kg)."""
    n = len(t_db_c)
    rh = np.full(n, np.nan, dtype=float)
    w = np.full(n, np.nan, dtype=float)
    h = np.full(n, np.nan, dtype=float)
    for i in range(n):
        t = t_db_c[i]
        tdp = t_dp_c[i]
        if not (np.isfinite(t) and np.isfinite(tdp)):
            continue
        if not (-90.0 <= t <= 90.0 and -90.0 <= tdp <= 90.0):
            continue
        p_ws = saturation_vapor_pressure(float(t))
        p_w = saturation_vapor_pressure(float(tdp))
        if p_ws <= 0.0 or pressure_kpa - p_w <= 0.0:
            continue
        rh_i = float(np.clip(100.0 * p_w / p_ws, 0.0, 100.0))
        w_i = temp_rh_to_ah(float(t), rh_i, pressure_kpa=pressure_kpa)
        h_i = enthalpy(float(t), w_i)
        rh[i] = rh_i
        w[i] = w_i
        h[i] = h_i
    return rh, w, h


def clean_nist_frames(
    hvac_df: pd.DataFrame,
    out_df: Optional[pd.DataFrame] = None,
    ind_df: Optional[pd.DataFrame] = None,
    pressure_kpa: float = 101.325,
) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Clean and unit-normalize NIST NZERTF HVAC + OutEnv + IndEnv frames.

    Exposed directly so unit tests can run on synthetic DataFrames without
    requiring ``user-gym/`` data files.
    """
    detected_units: Dict[str, str] = {}
    df = pd.DataFrame()
    df["timestamp"] = _parse_nist_timestamp(hvac_df["Timestamp"])

    temp_map = [
        ("HVAC_HVACTempReturnAir", "T_ret_c", "indoor"),
        ("HVAC_HVACDewpointReturnAir", "T_dp_ret_c", "indoor"),
        ("HVAC_HVACTempSupplyAir", "T_sup_c", "indoor"),
        ("HVAC_HVACDewpointSupplyAir", "T_dp_sup_c", "indoor"),
        ("HVAC_DehumidifierInletAirTemp", "T_deh_in_c", "indoor"),
        ("HVAC_DehumidifierExitAirTemp", "T_deh_out_c", "indoor"),
    ]
    for src, dst, kind in temp_map:
        if src not in hvac_df.columns:
            df[dst] = np.nan
            continue
        raw = pd.to_numeric(hvac_df[src], errors="coerce")
        # Mask huge sentinel numbers before unit detection (e.g., -2.1e8).
        raw_plausible = raw.where((raw > -100.0) & (raw < 200.0), np.nan)
        is_f = _looks_like_fahrenheit(raw_plausible, kind)
        detected_units[src] = "F->C" if is_f else "C"
        vals_c = _f_to_c(raw_plausible) if is_f else raw_plausible
        df[dst] = _safe_temp_clean(vals_c)

    p_in = _safe_power_clean(hvac_df.get("HVAC_HeatPumpIndoorUnitPower", np.nan))
    p_out = _safe_power_clean(hvac_df.get("HVAC_HeatPumpOutdoorUnitPower", np.nan))
    p_deh = _safe_power_clean(hvac_df.get("HVAC_DehumidifierPower", np.nan))
    cfm = _safe_flow_clean(hvac_df.get("HVAC_DehumidifierAirflow", np.nan))

    df["P_hp_indoor_w"] = p_in
    df["P_hp_outdoor_w"] = p_out
    df["P_hp_total_w"] = p_in + p_out
    df["P_deh_w"] = p_deh
    df["deh_flow_cfm"] = cfm
    df["deh_flow_m3s"] = cfm * CFM_TO_M3S
    df["deh_flow_m3h"] = df["deh_flow_m3s"] * 3600.0

    # Align OutEnv & IndEnv if provided.
    df = df.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    if out_df is not None and "OutEnv_OutdoorAmbTemp" in out_df.columns:
        o = pd.DataFrame()
        o["timestamp"] = _parse_nist_timestamp(out_df["Timestamp"])
        raw_o = pd.to_numeric(out_df["OutEnv_OutdoorAmbTemp"], errors="coerce")
        raw_o = raw_o.where((raw_o > -100.0) & (raw_o < 200.0), np.nan)
        is_f = _looks_like_fahrenheit(raw_o, "outdoor")
        detected_units["OutEnv_OutdoorAmbTemp"] = "F->C" if is_f else "C"
        o["T_ext_c"] = _safe_temp_clean(_f_to_c(raw_o) if is_f else raw_o, lo_c=-45.0, hi_c=60.0)
        o = o.dropna(subset=["timestamp"]).sort_values("timestamp")
        df = pd.merge_asof(
            df, o, on="timestamp", direction="nearest", tolerance=pd.Timedelta("1h")
        )
    else:
        df["T_ext_c"] = np.nan

    if ind_df is not None:
        ind = pd.DataFrame()
        ind["timestamp"] = _parse_nist_timestamp(ind_df["Timestamp"])
        for src, dst in (
            ("IndEnv_LivingRmRH", "RH_living_pct"),
            ("IndEnv_KitchenRH", "RH_kitchen_pct"),
            ("IndEnv_BasementRH", "RH_basement_pct"),
        ):
            if src in ind_df.columns:
                ind[dst] = _safe_rh_clean(ind_df[src])
        ind = ind.dropna(subset=["timestamp"]).sort_values("timestamp")
        df = pd.merge_asof(
            df, ind, on="timestamp", direction="nearest", tolerance=pd.Timedelta("1h")
        )
    else:
        df["RH_living_pct"] = np.nan
        df["RH_kitchen_pct"] = np.nan
        df["RH_basement_pct"] = np.nan

    # Derived psychrometrics for return and supply air.
    rh_ret, w_ret, h_ret = _compute_psychro_vec(
        df["T_ret_c"].to_numpy(dtype=float),
        df["T_dp_ret_c"].to_numpy(dtype=float),
        pressure_kpa=pressure_kpa,
    )
    rh_sup, w_sup, h_sup = _compute_psychro_vec(
        df["T_sup_c"].to_numpy(dtype=float),
        df["T_dp_sup_c"].to_numpy(dtype=float),
        pressure_kpa=pressure_kpa,
    )
    df["RH_ret_pct"] = rh_ret
    df["W_ret"] = w_ret
    df["h_ret_kj"] = h_ret
    df["RH_sup_pct"] = rh_sup
    df["W_sup"] = w_sup
    df["h_sup_kj"] = h_sup

    # Heat pump mode labels.
    hp_mode = np.full(len(df), "other", dtype=object)
    valid_hp = df["P_hp_outdoor_w"].notna() & df["P_hp_indoor_w"].notna()
    standby = valid_hp & (df["P_hp_outdoor_w"] < 50.0) & (df["P_hp_indoor_w"] < 100.0)
    cool = (
        valid_hp
        & (df["P_hp_outdoor_w"] > 300.0)
        & (df["T_sup_c"] < df["T_ret_c"] - 1.0)
    )
    heat_aux = (
        valid_hp
        & (df["P_hp_indoor_w"] > 1500.0)
        & (df["T_sup_c"] > df["T_ret_c"] + 1.0)
    )
    heat_hp = (
        valid_hp
        & (df["P_hp_outdoor_w"] > 300.0)
        & (df["P_hp_indoor_w"] <= 1500.0)
        & (df["T_sup_c"] > df["T_ret_c"] + 1.0)
    )
    hp_mode[standby.to_numpy()] = "standby"
    hp_mode[cool.to_numpy()] = "cool"
    hp_mode[heat_hp.to_numpy()] = "heat_hp"
    hp_mode[heat_aux.to_numpy()] = "heat_aux"
    df["hp_mode"] = hp_mode

    # Measured cooling SHR from return/supply states (no airflow required).
    dh = df["h_ret_kj"] - df["h_sup_kj"]
    dt_cool = df["T_ret_c"] - df["T_sup_c"]
    shr_raw = np.where((df["hp_mode"] == "cool") & (dh > 0.5), 1.006 * dt_cool / dh, np.nan)
    df["SHR_meas_raw"] = shr_raw
    df["SHR_meas"] = np.clip(shr_raw, 0.0, 1.0)

    # Dedicated dehumidifier mode labels and air-side energy balance.
    deh_mode = np.full(len(df), "invalid", dtype=object)
    valid_deh = df["P_deh_w"].notna()
    deh_standby = valid_deh & (df["P_deh_w"] < 50.0)
    deh_full = valid_deh & (df["P_deh_w"] > 450.0) & (df["deh_flow_cfm"] > 90.0)
    deh_part = valid_deh & (df["P_deh_w"] >= 50.0) & (~deh_full)
    deh_mode[deh_standby.to_numpy()] = "standby"
    deh_mode[deh_part.to_numpy()] = "part_load"
    deh_mode[deh_full.to_numpy()] = "full_steady"
    df["deh_mode"] = deh_mode

    # Compute sensible heat output and implied latent heat / SMER for active DEH rows.
    n = len(df)
    q_sens = np.full(n, np.nan, dtype=float)
    q_lat = np.full(n, np.nan, dtype=float)
    smer_est = np.full(n, np.nan, dtype=float)
    t_in_arr = df["T_deh_in_c"].to_numpy(dtype=float)
    t_out_arr = df["T_deh_out_c"].to_numpy(dtype=float)
    v_dot_arr = df["deh_flow_m3s"].to_numpy(dtype=float)
    p_deh_arr = df["P_deh_w"].to_numpy(dtype=float)
    w_ret_arr = df["W_ret"].to_numpy(dtype=float)
    for i in range(n):
        t_in = t_in_arr[i]
        t_out = t_out_arr[i]
        v_dot = v_dot_arr[i]
        p_w = p_deh_arr[i]
        if not (np.isfinite(t_in) and np.isfinite(t_out) and np.isfinite(v_dot) and np.isfinite(p_w)):
            continue
        if v_dot <= 0.0 or p_w <= 50.0:
            continue
        w_in = float(w_ret_arr[i]) if np.isfinite(w_ret_arr[i]) else 0.009
        rho_in = moist_air_density(float(t_in), w_in, pressure_kpa)
        qs = v_dot * rho_in * 1005.0 * (float(t_out) - float(t_in))
        ql = qs - float(p_w)
        lv_j = latent_heat_vaporization(float(t_in)) * 1000.0
        q_sens[i] = qs
        q_lat[i] = ql
        smer_est[i] = (ql / float(p_w)) * (3.6e6 / lv_j)
    df["deh_q_sens_w"] = q_sens
    df["deh_q_lat_est_w"] = q_lat
    df["deh_smer_est"] = smer_est

    df.attrs["detected_units"] = detected_units
    return df, detected_units


def load_nist_hvac(
    data_dir: Optional[Path] = None,
    year: int = 2015,
    resolution: str = "hour",
    pressure_kpa: float = 101.325,
) -> pd.DataFrame:
    """Load, clean, and normalize NIST NZERTF HVAC data from local disk."""
    if year not in (2014, 2015):
        raise ValueError(f"year must be 2014 or 2015, got {year!r}")
    if resolution not in ("hour", "minute"):
        raise ValueError(f"resolution must be 'hour' or 'minute', got {resolution!r}")
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    ndir = base / "nist_nzertf"
    hvac_path = ndir / f"{year}-data-files_HVAC-{resolution}.csv"
    out_path = ndir / f"{year}-data-files_OutEnv-hour.csv"
    ind_path = ndir / f"{year}-data-files_IndEnv-hour.csv"
    if not hvac_path.exists():
        raise FileNotFoundError(
            f"NIST HVAC file not found: {hvac_path}. Download local data first."
        )
    hvac_df = pd.read_csv(hvac_path, low_memory=False)
    out_df = pd.read_csv(out_path, low_memory=False) if out_path.exists() else None
    ind_df = pd.read_csv(ind_path, low_memory=False) if ind_path.exists() else None
    df, _ = clean_nist_frames(hvac_df, out_df=out_df, ind_df=ind_df, pressure_kpa=pressure_kpa)
    return df


def clean_hpm_frame(raw_df: pd.DataFrame, dhw_flow_t_c: float = 48.0) -> pd.DataFrame:
    """Clean a 5-channel heatpumpmonitor.org 15-min DataFrame and label steady heating."""
    req = (
        "timestamp_utc",
        "heatpump_elec_w",
        "heatpump_heat_w",
        "heatpump_flow_t_c",
        "heatpump_return_t_c",
        "heatpump_outside_t_c",
    )
    missing = [c for c in req if c not in raw_df.columns]
    if missing:
        raise ValueError(f"HPM frame missing required column(s): {missing}")
    df = pd.DataFrame()
    df["timestamp_utc"] = pd.to_datetime(raw_df["timestamp_utc"], errors="coerce", utc=True)
    for col in req[1:]:
        df[col] = pd.to_numeric(raw_df[col], errors="coerce")
    df = df.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc").reset_index(drop=True)

    # Mask non-physical values.
    df["heatpump_elec_w"] = df["heatpump_elec_w"].where(
        (df["heatpump_elec_w"] >= 0.0) & (df["heatpump_elec_w"] <= 30000.0), np.nan
    )
    df["heatpump_heat_w"] = df["heatpump_heat_w"].where(
        (df["heatpump_heat_w"] >= -5000.0) & (df["heatpump_heat_w"] <= 80000.0), np.nan
    )
    for tcol in ("heatpump_flow_t_c", "heatpump_return_t_c", "heatpump_outside_t_c"):
        df[tcol] = df[tcol].where((df[tcol] >= -30.0) & (df[tcol] <= 80.0), np.nan)

    active = (df["heatpump_elec_w"] > 100.0) & (df["heatpump_heat_w"] > 0.0)
    df["is_active"] = active
    df["cop_meas"] = np.where(active, df["heatpump_heat_w"] / df["heatpump_elec_w"], np.nan)
    df["cop_meas"] = df["cop_meas"].where((df["cop_meas"] >= 0.5) & (df["cop_meas"] <= 10.0), np.nan)
    df["lift_k"] = df["heatpump_flow_t_c"] - df["heatpump_outside_t_c"]
    df["is_dhw"] = df["heatpump_flow_t_c"] >= float(dhw_flow_t_c)

    # Steady-state window: 3 consecutive active non-DHW intervals with stable flowT and elec.
    d_flow = df["heatpump_flow_t_c"].diff().abs()
    d_elec_rel = df["heatpump_elec_w"].diff().abs() / df["heatpump_elec_w"].clip(lower=1.0)
    step_ok = active & (~df["is_dhw"]) & df["cop_meas"].notna() & (d_flow < 1.5) & (d_elec_rel < 0.15)
    df["is_steady"] = (
        step_ok
        & active.shift(1, fill_value=False)
        & (~df["is_dhw"].shift(1, fill_value=True))
        & active.shift(2, fill_value=False)
        & (~df["is_dhw"].shift(2, fill_value=True))
        & (d_flow.shift(1).fillna(99.0) < 1.5)
        & (d_elec_rel.shift(1).fillna(99.0) < 0.15)
    )
    return df


def load_hpm_system(
    data_dir: Optional[Path] = None,
    system_id: int = 0,
    dhw_flow_t_c: float = 48.0,
) -> pd.DataFrame:
    """Load and clean one 5-channel heatpumpmonitor.org 15-min CSV."""
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    csv_path = base / "heatpumpmonitor" / f"system_{system_id}" / "interval_15min_heat.csv"
    if not csv_path.exists():
        raise FileNotFoundError(
            f"HPM 5-channel file not found: {csv_path}. Run s3_heat_channels.py first."
        )
    raw = pd.read_csv(csv_path)
    return clean_hpm_frame(raw, dhw_flow_t_c=dhw_flow_t_c)
