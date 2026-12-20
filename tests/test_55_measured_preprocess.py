"""Synthetic unit tests for benchmarks/measured/_preprocess.py (Wave 0B).

Runs in CI with zero dependency on git-ignored ``user-gym/`` data files.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from benchmarks.measured._preprocess import (
    CFM_TO_M3S,
    clean_hpm_frame,
    clean_nist_frames,
    load_hpm_system,
    load_nist_hvac,
)
from vfed.physics.psychrometrics import enthalpy, latent_heat_vaporization, moist_air_density


def test_clean_nist_frames_converts_f_and_strips_sentinels():
    hvac = pd.DataFrame(
        {
            "Timestamp": [
                "2015-07-01 12:00:00",
                "2015-07-01 13:00:00",
                "2015-07-01 14:00:00",
                "2015-07-01 15:00:00",
            ],
            "HVAC_HVACTempReturnAir": [75.0, 75.0, 70.0, 70.0],
            "HVAC_HVACDewpointReturnAir": [60.0, 60.0, 45.0, 45.0],
            "HVAC_HVACTempSupplyAir": [57.0, 57.0, 95.0, 70.0],
            "HVAC_HVACDewpointSupplyAir": [54.0, 54.0, 45.0, 45.0],
            "HVAC_HeatPumpIndoorUnitPower": [300.0, -5058.0, 2200.0, 20.0],
            "HVAC_HeatPumpOutdoorUnitPower": [1200.0, 1200.0, 1100.0, 10.0],
            "HVAC_DehumidifierPower": [540.0, 200.0, -253.0, 4.0],
            "HVAC_DehumidifierInletAirTemp": [73.4, -2.1e8, 73.4, 73.4],
            "HVAC_DehumidifierExitAirTemp": [95.0, 95.0, -2.2e8, 73.4],
            "HVAC_DehumidifierAirflow": [112.0, 50.0, 0.0, 0.0],
        }
    )
    out = pd.DataFrame(
        {
            "Timestamp": ["2015-07-01 12:00:00", "2015-07-01 14:00:00"],
            "OutEnv_OutdoorAmbTemp": [86.0, 50.0],
        }
    )
    ind = pd.DataFrame(
        {
            "Timestamp": ["2015-07-01 12:00:00"],
            "IndEnv_LivingRmRH": [0.48],
            "IndEnv_BasementRH": [-0.51],
        }
    )
    df, units = clean_nist_frames(hvac, out_df=out, ind_df=ind)

    assert units["HVAC_HVACTempReturnAir"] == "F->C"
    assert units["OutEnv_OutdoorAmbTemp"] == "F->C"
    assert df.loc[0, "T_ret_c"] == pytest.approx((75.0 - 32.0) * 5.0 / 9.0, abs=1e-6)
    assert df.loc[0, "T_ext_c"] == pytest.approx(30.0, abs=1e-6)
    assert df.loc[0, "RH_living_pct"] == pytest.approx(48.0, abs=1e-6)
    assert np.isnan(df.loc[0, "RH_basement_pct"])

    # Sentinels stripped.
    assert np.isnan(df.loc[1, "P_hp_indoor_w"])
    assert np.isnan(df.loc[1, "T_deh_in_c"])
    assert np.isnan(df.loc[2, "P_deh_w"])
    assert np.isnan(df.loc[2, "T_deh_out_c"])

    # Mode classification.
    assert df.loc[0, "hp_mode"] == "cool"
    assert df.loc[2, "hp_mode"] == "heat_aux"
    assert df.loc[3, "hp_mode"] == "standby"
    assert df.loc[0, "deh_mode"] == "full_steady"
    assert df.loc[1, "deh_mode"] == "part_load"
    assert df.loc[3, "deh_mode"] == "standby"

    # SHR formula consistency.
    dh = df.loc[0, "h_ret_kj"] - df.loc[0, "h_sup_kj"]
    dt_c = df.loc[0, "T_ret_c"] - df.loc[0, "T_sup_c"]
    assert df.loc[0, "SHR_meas"] == pytest.approx(1.006 * dt_c / dh, rel=1e-6)

    # DEH sensible & latent energy balance consistency.
    t_in = (73.4 - 32.0) * 5.0 / 9.0
    t_out = (95.0 - 32.0) * 5.0 / 9.0
    rho_in = moist_air_density(t_in, float(df.loc[0, "W_ret"]), 101.325)
    expected_qs = 112.0 * CFM_TO_M3S * rho_in * 1005.0 * (t_out - t_in)
    expected_ql = expected_qs - 540.0
    expected_smer = (expected_ql / 540.0) * (3.6e6 / (latent_heat_vaporization(t_in) * 1000.0))
    assert df.loc[0, "deh_q_sens_w"] == pytest.approx(expected_qs, rel=1e-6)
    assert df.loc[0, "deh_q_lat_est_w"] == pytest.approx(expected_ql, rel=1e-6)
    assert df.loc[0, "deh_smer_est"] == pytest.approx(expected_smer, rel=1e-6)


def test_clean_hpm_frame_dhw_and_steady_filter():
    ts = pd.date_range("2026-01-01", periods=6, freq="15min", tz="UTC")
    raw = pd.DataFrame(
        {
            "timestamp_utc": ts.astype(str),
            "heatpump_elec_w": [1000.0, 1020.0, 1010.0, 1200.0, 1200.0, 1200.0],
            "heatpump_heat_w": [3500.0, 3550.0, 3520.0, 3000.0, 3000.0, 3000.0],
            "heatpump_flow_t_c": [35.0, 35.2, 35.1, 52.0, 52.0, 52.0],
            "heatpump_return_t_c": [30.0, 30.2, 30.1, 47.0, 47.0, 47.0],
            "heatpump_outside_t_c": [5.0, 5.0, 5.0, 5.0, 5.0, 5.0],
        }
    )
    df = clean_hpm_frame(raw, dhw_flow_t_c=48.0)
    assert df.loc[0, "cop_meas"] == pytest.approx(3.5)
    assert df.loc[0, "lift_k"] == pytest.approx(30.0)
    assert not bool(df.loc[0, "is_steady"])
    assert not bool(df.loc[1, "is_steady"])
    assert bool(df.loc[2, "is_steady"])  # 3rd consecutive steady heating interval
    assert bool(df.loc[3, "is_dhw"])
    assert not bool(df.loc[5, "is_steady"])  # DHW excluded


def test_loaders_fail_fast_when_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_nist_hvac(data_dir=tmp_path, year=2015, resolution="hour")
    with pytest.raises(FileNotFoundError):
        load_hpm_system(data_dir=tmp_path, system_id=999999)
