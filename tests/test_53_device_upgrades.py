"""Wave 2 verification tests for opt-in HVAC, DEH, ECO, and stateless device APIs."""

from __future__ import annotations

import math

import pytest

from vfed.design.engine import DesignEngine
from vfed.design.presets import preset_609
from vfed.design.project import DesignProject
from vfed.devices.dehumidifier import DEHDevice, total_to_compressor_smer
from vfed.devices.hvac import HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import temp_rh_to_ah
from vfed.physics.shr import DynamicSHR


def test_total_to_compressor_smer_and_failfast():
    assert total_to_compressor_smer(2.0, 1000.0, 100.0) == pytest.approx(2.0 * 1000.0 / 900.0)
    assert total_to_compressor_smer(2.0, 1000.0, 0.0) == pytest.approx(2.0)
    with pytest.raises(ValueError, match="smer_total"):
        total_to_compressor_smer(0.0, 1000.0, 100.0)
    with pytest.raises(ValueError, match="p_fan_w"):
        total_to_compressor_smer(2.0, 1000.0, -5.0)
    with pytest.raises(ValueError, match="p_total_w"):
        total_to_compressor_smer(2.0, 100.0, 100.0)


def test_hvac_stateless_methods_do_not_mutate_state():
    hv = HVACDevice(
        P_rated_w=3000.0,
        flow_m3h=1200.0,
        shr_mode="enthalpy",
        power_model="capacity_anchored",
        standby_w=12.0,
        plf_cd=0.15,
        aux_heat_w=2000.0,
    )
    hv.lag_q.reset(123.0)
    hv.lag_m.reset(0.001)
    hv.comp.reset(True)
    hv._last_mode = "cool"
    hv._film_kg = 0.05
    hv.energy_defrost_j = 42.0

    r_idle = hv.eval_for_load(0.0, 24.0, 60.0, 32.0, mode="cool")
    r_part = hv.eval_for_load(500.0, 24.0, 60.0, 32.0, mode="cool")
    r_mid = hv.eval_for_load(5000.0, 24.0, 60.0, 32.0, mode="cool")
    r_heat = hv.eval_for_load(20000.0, 18.0, 50.0, 2.0, mode="heat")

    assert r_idle["P_elec_W"] == pytest.approx(12.0)
    assert r_part["duty"] < 1.0
    assert r_mid["duty"] == pytest.approx(1.0)
    assert r_mid["Q_total_W"] == pytest.approx(5000.0, rel=1e-3)
    assert r_heat["aux_heat_w"] > 0.0

    assert hv.lag_q.current == pytest.approx(123.0)
    assert hv.lag_m.current == pytest.approx(0.001)
    assert hv.comp.is_on is True
    assert hv._last_mode == "cool"
    assert hv._film_kg == pytest.approx(0.05)
    assert hv.energy_defrost_j == pytest.approx(42.0)


def test_hvac_capacity_anchored_monotonic_with_t_ext():
    hv = HVACDevice(
        P_rated_w=3000.0,
        Q_rated_cool_w=10000.0,
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )
    t_exts = [24.0, 30.0, 35.0, 40.0, 44.0]
    q_vals = []
    p_vals = []
    for te in t_exts:
        r = hv.eval_steady(26.7, 50.0, te, mod=1.0, mode="cool")
        q_vals.append(r["Q_total_W"])
        p_vals.append(r["P_comp_W"])
    assert all(q_vals[i] > q_vals[i + 1] for i in range(len(q_vals) - 1))
    assert all(p_vals[i] < p_vals[i + 1] for i in range(len(p_vals) - 1))


def test_hvac_enthalpy_shr_decoupled_m_f_dry_coil_transition():
    shr_calc = DynamicSHR(BF=0.15)
    # High capacity & low airflow -> wet coil (SHR < 1).
    shr_wet, tadp_wet = shr_calc.calc_shr_enthalpy(24.0, 65.0, 9000.0, 0.25, bf=0.10)
    # Low capacity & high airflow -> dry coil (T_adp >= T_dp -> SHR == 1.0).
    shr_dry, tadp_dry = shr_calc.calc_shr_enthalpy(24.0, 65.0, 1200.0, 0.80, bf=0.15)
    assert shr_wet < 0.85
    assert shr_dry == pytest.approx(1.0)
    assert tadp_dry > tadp_wet

    hv = HVACDevice(
        P_rated_w=3000.0,
        flow_m3h=1800.0,
        shr_mode="enthalpy",
        power_model="capacity_anchored",
    )
    lo_m_hi_f = hv.eval_steady(24.0, 70.0, 30.0, mod=0.25, mode="cool", flow_fraction=1.0)
    hi_m_lo_f = hv.eval_steady(24.0, 70.0, 30.0, mod=1.0, mode="cool", flow_fraction=0.4)
    assert lo_m_hi_f["SHR"] > hi_m_lo_f["SHR"]


def test_deh_stateless_rated_map_and_low_temp_dewpoint_monotonic():
    dh_clamp = DEHDevice(
        P_ref_w=1000.0,
        smer=2.0,
        smer_map=True,
        power_basis="rated_map",
        low_temp_mode="clamp",
        control="on_off",
        plf_cd=0.05,
        standby_w=4.5,
    )
    dh_dp = DEHDevice(
        P_ref_w=1000.0,
        smer=2.0,
        smer_map=True,
        power_basis="rated_map",
        low_temp_mode="dewpoint",
        control="on_off",
        plf_cd=0.05,
        standby_w=4.5,
    )
    # Clamp mode stays flat below 21 C; dewpoint mode decays monotonically across 14..21 C.
    temps = [14.0, 16.0, 18.0, 20.0, 21.0]
    w_dp = [dh_dp.eval_steady(t, 60.0, temp_rh_to_ah(t, 60.0), mod=1.0)["wr_map_mod"] for t in temps]
    e_dp = [dh_dp.eval_steady(t, 60.0, temp_rh_to_ah(t, 60.0), mod=1.0)["ef_map_mod"] for t in temps]
    w_cl = [dh_clamp.eval_steady(t, 60.0, temp_rh_to_ah(t, 60.0), mod=1.0)["wr_map_mod"] for t in temps]
    assert all(math.isclose(v, w_cl[0], rel_tol=1e-12) for v in w_cl)
    assert all(w_dp[i] < w_dp[i + 1] for i in range(len(w_dp) - 1))
    assert all(e_dp[i] < e_dp[i + 1] for i in range(len(e_dp) - 1))

    # High RH > 80% responds monotonically in dewpoint mode.
    w80 = dh_dp.eval_steady(22.0, 80.0, temp_rh_to_ah(22.0, 80.0), mod=1.0)["wr_map_mod"]
    w88 = dh_dp.eval_steady(22.0, 88.0, temp_rh_to_ah(22.0, 88.0), mod=1.0)["wr_map_mod"]
    assert w88 > w80

    # Rating point (26.7 C / 60 % RH) is exact unity in rated_map mode.
    w_rat = temp_rh_to_ah(26.7, 60.0)
    rat = dh_dp.eval_steady(26.7, 60.0, w_rat, mod=1.0)
    assert rat["wr_map_mod"] == pytest.approx(1.0)
    assert rat["ef_map_mod"] == pytest.approx(1.0)
    assert rat["P_comp_W"] == pytest.approx(1000.0)

    # Stateless eval_for_load does not mutate lag/comp state.
    dh_dp.lag_q.reset(77.0)
    dh_dp.lag_m.reset(0.0002)
    off = dh_dp.eval_for_load(0.0, 22.0, 60.0, temp_rh_to_ah(22.0, 60.0))
    half = dh_dp.eval_for_load(0.5 * rat["M_deh_kgs"], 26.7, 60.0, w_rat)
    assert off["P_elec_W"] == pytest.approx(4.5)
    assert half["P_comp_W"] > 500.0  # PLF degradation raises part-load draw
    assert dh_dp.lag_q.current == pytest.approx(77.0)
    assert dh_dp.lag_m.current == pytest.approx(0.0002)


def test_config_failfast_guards():
    base = preset_609().to_dict()

    with pytest.raises(ValueError, match="hvac_flow_m3h"):
        d = {**base, "hvac": {**base["hvac"], "shr_mode": "enthalpy"}}
        DesignProject.from_dict(d)
    with pytest.raises(ValueError, match="power_model"):
        DesignProject.from_dict({**base, "hvac": {**base["hvac"], "power_model": "bad"}})
    with pytest.raises(ValueError, match="cap_ft_cool"):
        DesignProject.from_dict({**base, "hvac": {**base["hvac"], "cap_ft_cool": [1, 2, 3]}})
    with pytest.raises(ValueError, match="eir_speed_poly"):
        DesignProject.from_dict({**base, "hvac": {**base["hvac"], "eir_speed_poly": [0.2, 0.2, 0.2]}})
    with pytest.raises(ValueError, match="plf_cd"):
        DesignProject.from_dict({**base, "hvac": {**base["hvac"], "plf_cd": 0.9}})
    with pytest.raises(ValueError, match="power_basis"):
        DesignProject.from_dict({**base, "deh": {**base["deh"], "power_basis": "bad"}})
    with pytest.raises(ValueError, match="low_temp_mode"):
        DesignProject.from_dict({**base, "deh": {**base["deh"], "low_temp_mode": "bad"}})
    with pytest.raises(ValueError, match="economizer_mode"):
        DesignProject.from_dict({**base, "envelope": {**base["envelope"], "economizer_mode": "bad"}})
    with pytest.raises(ValueError, match="economizer_max_w_kg_kg"):
        DesignProject.from_dict({**base, "envelope": {**base["envelope"], "economizer_max_w_kg_kg": -0.01}})
    with pytest.raises(ValueError, match="erv_fan_power_law"):
        DesignProject.from_dict({**base, "envelope": {**base["envelope"], "erv_fan_power_law": "quad"}})


def test_eco_enthalpy_and_humidity_lockout_and_cube_fan():
    import pandas as pd

    idx = pd.date_range("2025-07-01 00:00", periods=48, freq="h")
    # Warm indoor ~22 C, outdoor 19 C cool but very humid (95% RH -> high h and W).
    wx = pd.DataFrame(
        {
            "temperature_2m": [19.0] * len(idx),
            "relative_humidity_2m": [95.0] * len(idx),
            "shortwave_radiation": [0.0] * len(idx),
            "direct_radiation": [0.0] * len(idx),
            "diffuse_radiation": [0.0] * len(idx),
            "surface_pressure": [1013.25] * len(idx),
        },
        index=idx,
    )
    def _make(mode: str, max_w=None, fan_law="linear"):
        d = preset_609().to_dict()
        d["envelope"].update(
            {
                "erv_enabled": False,
                "economizer_enabled": True,
                "economizer_flow_m3h": 600.0,
                "economizer_delta_t_k": 1.0,
                "economizer_mode": mode,
                "economizer_max_w_kg_kg": max_w,
                "erv_fan_power_w": 100.0,
                "erv_fan_power_law": fan_law,
            }
        )
        return DesignProject.from_dict(d)

    from vfed.design.control import ControlAction, ZoneAction

    class _HalfFlowEcon:
        owns = frozenset({"econ_override", "econ_flow_m3h"})

        def reset(self, ctx):
            self._zone_id = ctx.zone_id

        def plan_daily(self, obs):
            return None

        def step(self, obs):
            return ControlAction(
                zones={
                    self._zone_id: ZoneAction(econ_override=True, econ_flow_m3h=300.0)
                }
            )

    r_db = DesignEngine().run(_make("dry_bulb"), weather=wx)
    r_enth = DesignEngine().run(_make("enthalpy"), weather=wx)
    r_lock = DesignEngine().run(_make("dry_bulb", max_w=0.010), weather=wx)
    r_lin = DesignEngine().run(_make("dry_bulb", fan_law="linear"), weather=wx, policy=_HalfFlowEcon())
    r_cub = DesignEngine().run(_make("dry_bulb", fan_law="cube"), weather=wx, policy=_HalfFlowEcon())

    assert r_db.summary["erv"]["economizer_hours"] > 0.0
    assert r_enth.summary["erv"]["economizer_hours"] < r_db.summary["erv"]["economizer_hours"]
    assert r_lock.summary["erv"]["economizer_hours"] == pytest.approx(0.0)
    assert r_cub.summary["erv"]["annual_fan_kwh"] < r_lin.summary["erv"]["annual_fan_kwh"] * 0.3
