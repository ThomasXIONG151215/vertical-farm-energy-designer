"""Wave 1 tests: W9 DEH inventory-power coupling + ECO sensible-heat & RC guard fixes."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from vfed.design.engine import DesignEngine
from vfed.design.presets import preset_609
from vfed.design.project import DesignProject
from vfed.devices.dehumidifier import DEHDevice
from vfed.physics.psychrometrics import temp_rh_to_ah


def _const_weather(t_c: float = 25.0, rh_pct: float = 60.0) -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=8760, freq="h")
    return pd.DataFrame(
        {
            "temperature_2m": t_c,
            "relative_humidity_2m": rh_pct,
            "shortwave_radiation": 0.0,
            "direct_radiation": 0.0,
            "diffuse_radiation": 0.0,
            "surface_pressure": 1013.25,
        },
        index=idx,
    )


def test_deh_inventory_power_coupling_strict_bool():
    d = {"deh": {"inventory_power_coupling": "true"}}
    with pytest.raises(ValueError, match="inventory_power_coupling"):
        DesignProject.from_dict(d)


def test_deh_direct_m_max_kgs_zero_and_duty():
    deh = DEHDevice(P_ref_w=2000.0, smer=3.0, fan_power_w=40.0, control="vfd")
    out0 = deh.step(22.0, 75.0, temp_rh_to_ah(22.0, 75.0), dt=600.0, deh_setpoint=65.0, m_max_kgs=0.0)
    assert out0["P_elec_W"] == 0.0
    assert out0["fan_w"] == 0.0
    assert not out0["is_on"]
    assert out0["M_deh_kgs"] == pytest.approx(0.0)

    # Low cap triggers turndown duty cycling below _DEH_SPEED_M_MIN (0.2)
    deh_lo = DEHDevice(P_ref_w=2000.0, smer=3.0, fan_power_w=40.0, control="vfd", tau_q=1e-9, tau_m=1e-9)
    m_cap = 0.0001  # kg/s (below 0.2 * M_full)
    out_lo = deh_lo.step(22.0, 75.0, temp_rh_to_ah(22.0, 75.0), dt=600.0, deh_setpoint=65.0, m_max_kgs=m_cap)
    assert out_lo["is_on"]
    assert out_lo["M_deh_kgs"] == pytest.approx(m_cap, rel=1e-4)
    assert out_lo["fan_w"] < 40.0
    assert out_lo["P_elec_W"] > out_lo["fan_w"]


def test_w9_preset_609_vfd_power_follows_moisture():
    p_leg = preset_609()
    p_leg.deh.inventory_power_coupling = False
    r_leg = DesignEngine(cache_dir="weather_cache").run(p_leg)

    p_new = preset_609()
    assert p_new.deh.inventory_power_coupling is True
    r_new = DesignEngine(cache_dir="weather_cache").run(p_new)

    leg_deh = r_leg.summary["deh_smer"]["deh_total_energy_kwh"]
    new_deh = r_new.summary["deh_smer"]["deh_total_energy_kwh"]
    assert new_deh < leg_deh * 0.75  # significant drop vs uncapped power (~9275 kWh)
    assert r_new.summary["deh_smer"]["deh_comp_energy_kwh"] > 0.0

    mt = r_new.moisture_timeseries
    assert float(np.mean(mt["removal_scale"])) > 0.95
    perf = r_new.summary["dehumidifier_performance"]
    assert perf["deh_actual_dehum_kg"] / perf["deh_nominal_dehum_kg"] > 0.95

    sm = r_new.summary["deh_smer"]
    assert sm["delivered_smer_kg_per_kwh"] == pytest.approx(
        sm["effective_smer_kg_per_kwh"], rel=0.05
    )


def test_w9_on_off_duty_cycled_smer_matches_rated():
    p = preset_609()
    p.deh.control = "on_off"
    p.deh.smer_map = False
    p.deh.power_basis = "legacy_poly"
    r = DesignEngine(cache_dir="weather_cache").run(p)
    sm = r.summary["deh_smer"]
    assert sm["control_mode"] == "on_off"
    assert sm["deh_comp_energy_kwh"] > 0.0
    assert sm["effective_smer_kg_per_kwh"] == pytest.approx(sm["rated_smer_kg_per_kwh"], rel=0.03)
    assert sm["delivered_smer_kg_per_kwh"] == pytest.approx(sm["rated_smer_kg_per_kwh"], rel=0.05)
    assert float(np.mean(r.moisture_timeseries["removal_scale"])) > 0.95


def test_eco_cool_humid_air_lowers_zone_temperature():
    """Blowing 18 C, 90% RH outdoor air into a warmer 22 C, 60% RH room must cool T_z,
    not falsely heat it via Q_lat_erv double-counting."""
    p_off = preset_609()
    p_off.envelope.erv_enabled = False
    p_off.envelope.economizer_enabled = False
    p_off.envelope.ach = 0.0
    p_off.transpiration.method = "daily"
    p_off.transpiration.daily_water_L = 10.0
    p_off.hvac.P_rated_w = 500.0  # match p_on so only economizer differs

    p_on = preset_609()
    p_on.envelope.erv_enabled = False
    p_on.envelope.economizer_enabled = True
    p_on.envelope.economizer_flow_m3h = 600.0
    p_on.envelope.economizer_delta_t_k = 1.0
    p_on.envelope.ach = 0.0
    p_on.transpiration.method = "daily"
    p_on.transpiration.daily_water_L = 10.0
    p_on.hvac.P_rated_w = 500.0  # undersized so cooling demand stays active

    # Outdoor 18 C / 90% RH has HIGHER humidity ratio (0.0116) than 22 C / 60% RH (0.0099)
    # but LOWER dry-bulb temperature (18 C < 22 C).
    w = _const_weather(t_c=18.0, rh_pct=90.0)
    r_off = DesignEngine().run(p_off, weather=w)
    r_on = DesignEngine().run(p_on, weather=w)

    # First active day: cool outdoor air must reduce mean zone temperature (not warm it).
    t_off = float(np.mean(r_off.timeseries["T_z"][:240]))
    t_on = float(np.mean(r_on.timeseries["T_z"][:240]))
    assert t_on < t_off


def test_eco_rc_stability_guard_catches_high_economizer_flow():
    """2R2C and 2R3C stability guards must include unrecovered economizer flow."""
    p2 = preset_609()
    p2.space.timestep_s = 600
    p2.envelope.C_z = 200.0  # realistic light air node (Wh/K)
    p2.envelope.wall_rc_nodes = 2
    p2.envelope.C_mass = 5000.0
    p2.envelope.g_im = 50.0
    p2.envelope.g_em = 20.0
    p2.envelope.economizer_enabled = True
    p2.envelope.economizer_flow_m3h = 6000.0
    with pytest.raises(RuntimeError, match="2R2C wall mass network unstable"):
        DesignEngine().run(p2, weather=_const_weather())

    p3 = preset_609()
    p3.space.timestep_s = 600
    p3.envelope.C_z = 200.0
    p3.envelope.wall_rc_nodes = 3
    p3.envelope.C_surface = 3000.0
    p3.envelope.C_mass = 5000.0
    p3.envelope.g_sa = 50.0
    p3.envelope.g_sm = 50.0
    p3.envelope.g_em = 20.0
    p3.envelope.economizer_enabled = True
    p3.envelope.economizer_flow_m3h = 6000.0
    with pytest.raises(RuntimeError, match="2R3C wall network unstable"):
        DesignEngine().run(p3, weather=_const_weather())
