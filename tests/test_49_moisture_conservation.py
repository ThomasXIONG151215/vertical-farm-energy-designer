"""W2 (validation phase 1): wet-path conservation on the default preset.

The validation audit found the annual water closure hand-calculated only
(transpiration 10760 kg = DEH 9190.2 kg + coil 1566.0 kg).  These tests lock
it.  Every term is summed from the hourly moisture ledger of ONE
``DesignEngine.run`` (``result.moisture_timeseries``, columns defined in
``vfed/design/engine_loop.py``); the pre-existing summary scalars are
cross-checked against those sums and never mixed into them.

Contract under test (preset_609, one full year):

  (a) annual water closure: transpiration + net infiltration moisture =
      DEH actual removal + HVAC-coil actual condensate, +- the clamp
      correction, within 0.5 %; the remainder is the vapour storage change
      of the room air, and the full ledger closes to float round-off;
  (b) coil latent heat = nominal coil condensate x latent heat of
      vaporisation at the coil supply temperature, within 1 %;
  (c) heat the DEH adds to the room = compressor power + fan power +
      actual removal x latent heat (EnergyPlus eq. 19.289 convention),
      within 1 %;
  the same ledger identity holds on the other engine paths (ERV /
  economizer, CO2, RC and FD walls, finer timestep, multi-zone).
"""
import numpy as np
import pandas as pd
import pytest

from vfed.design.engine import DesignEngine, _build_devices
from vfed.design.engine_loop import (
    MOISTURE_ADDITIVE_COLUMNS,
    MOISTURE_COLUMNS,
    MOISTURE_STATE_COLUMNS,
)
from vfed.design.presets import preset_609
from vfed.design.project import DesignProject
from vfed.physics.psychrometrics import latent_heat_vaporization, temp_rh_to_ah

# (a) headline tolerance from the handoff (W2); the 0.5 % leaves room for
# the storage term, which is not part of the headline identity.
WATER_CLOSURE_REL = 0.005
# Full-ledger identity: sources - sinks - storage change - clamp correction.
# Every term is a float64 sum over 52 560 sub-steps; the storage change is a
# difference of two ~1e-2 kg/kg states times the 240 kg room air mass, so
# the round-off floor is below 1e-9 kg (observed 5e-13 kg).  1e-6 kg is
# 1e-10 of the annual flow and still 1e3 x the floor.
LEDGER_ABS_KG = 1e-6
# (b) and (c) from the handoff / user correction 1.
LATENT_REL = 0.01
DEH_HEAT_REL = 0.01


def _ledger(sim, prefix=""):
    led = sim.moisture_timeseries
    return {col: np.asarray(led[prefix + col], dtype=float) for col in MOISTURE_COLUMNS}


def _water_terms(a):
    """Annual ledger terms in kg: (residual, sources, sinks)."""
    sources = float(a["M_transp_kg"].sum() + a["M_inf_kg"].sum())
    sinks = float(a["M_deh_kg"].sum() + a["M_coil_kg"].sum())
    residual = sources - sinks - float(a["M_store_kg"].sum()) - float(a["clip_water_kg"].sum())
    return residual, sources, sinks


@pytest.fixture(scope="module")
def dev_609():
    """Devices of a fresh preset_609 (LED clock and coil SHR model)."""
    return _build_devices(preset_609())


class TestAnnualWaterClosure:
    def test_sources_equal_sinks_within_half_percent(self, sim_609):
        _, sources, sinks = _water_terms(_ledger(sim_609))
        assert sources > 0.0
        assert abs(sources - sinks) <= WATER_CLOSURE_REL * sources

    def test_residual_is_storage_change_plus_clamps(self, sim_609):
        a = _ledger(sim_609)
        residual, sources, sinks = _water_terms(a)
        assert abs(residual) <= LEDGER_ABS_KG
        # the headline gap is fully explained by the two small terms
        gap = sources - sinks
        assert abs(gap - float(a["M_store_kg"].sum() + a["clip_water_kg"].sum())) <= LEDGER_ABS_KG

    def test_hourly_columns_reproduce_summary_accumulators(self, sim_609):
        a = _ledger(sim_609)
        perf = sim_609.summary["dehumidifier_performance"]
        assert float(a["M_deh_kg"].sum()) == pytest.approx(perf["deh_actual_dehum_kg"], abs=0.051)
        assert float(a["M_deh_nom_kg"].sum()) == pytest.approx(
            perf["deh_nominal_dehum_kg"], abs=0.051
        )
        assert float(a["M_coil_kg"].sum()) == pytest.approx(perf["hvac_actual_dehum_kg"], abs=0.051)
        assert float(a["M_coil_nom_kg"].sum()) == pytest.approx(
            perf["hvac_nominal_dehum_kg"], abs=0.051
        )
        # water the inventory cap withheld, DEH and coil together
        limited = float(
            (a["M_deh_nom_kg"] - a["M_deh_kg"]).sum() + (a["M_coil_nom_kg"] - a["M_coil_kg"]).sum()
        )
        assert limited == pytest.approx(perf["removal_limited_water_kg"], abs=0.0051)
        # transpiration closes against the pre-existing monthly water column
        monthly_kg = float(np.sum(sim_609.monthly["water_m3"])) * 1000.0
        assert float(a["M_transp_kg"].sum()) == pytest.approx(monthly_kg, abs=LEDGER_ABS_KG)


class TestCoilLatentHeat:
    def test_shr_split_latent_equals_nominal_condensate_times_latent_heat(self, sim_609, dev_609):
        _, hvac, _, led, _, _, _ = dev_609
        hod = np.asarray(sim_609.timeseries["hour_of_day"], dtype=float)
        p = preset_609()
        t_supply = np.array(
            [
                (p.setpoints.T_light if led.is_light(h) else p.setpoints.T_dark)
                - hvac.shr.t_coil_drop
                for h in hod
            ]
        )
        h_fg = np.array([latent_heat_vaporization(t) * 1000.0 for t in t_supply])
        a = _ledger(sim_609)
        latent_j = float(a["Q_coil_lat_Wh"].sum()) * 3600.0
        condensate_j = float((a["M_coil_nom_kg"] * h_fg).sum())
        assert latent_j > 0.0
        assert condensate_j == pytest.approx(latent_j, rel=LATENT_REL)

    def test_actual_condensate_is_the_inventory_capped_share(self, sim_609):
        a = _ledger(sim_609)
        assert (a["M_coil_kg"] <= a["M_coil_nom_kg"] + LEDGER_ABS_KG).all()
        util = float(a["M_coil_kg"].sum() / a["M_coil_nom_kg"].sum())
        assert 0.0 < util <= 1.0


class TestDehHeatToRoom:
    def test_heat_equals_compressor_plus_fan_plus_latent(self, sim_609):
        ts = sim_609.timeseries
        a = _ledger(sim_609)
        # E_deh_Wh is the DEH electricity of the hour (mean W x 1 h)
        fan_w = np.asarray(ts["E_deh_Wh"], dtype=float) - a["P_deh_comp_W"]
        assert (fan_w >= -1e-9).all()
        h_fg = np.array([latent_heat_vaporization(t) * 1000.0 for t in ts["T_z"]])
        heat_j = float(a["Q_deh_W"].sum()) * 3600.0
        rhs_j = float(((a["P_deh_comp_W"] + fan_w) * 3600.0).sum() + (a["M_deh_kg"] * h_fg).sum())
        assert heat_j == pytest.approx(rhs_j, rel=DEH_HEAT_REL)

    def test_compressor_column_reproduces_summary_energy(self, sim_609):
        a = _ledger(sim_609)
        assert float(a["P_deh_comp_W"].sum()) / 1000.0 == pytest.approx(
            sim_609.summary["deh_smer"]["deh_comp_energy_kwh"], abs=0.0051
        )


class TestLedgerSanity:
    def test_value_ranges(self, sim_609):
        a = _ledger(sim_609)
        n = len(a["W_z"])
        for col in MOISTURE_COLUMNS:
            assert len(a[col]) == n
        assert (a["W_z"] > 0.0).all()
        assert ((a["SHR"] >= 0.0) & (a["SHR"] <= 1.0)).all()
        assert ((a["removal_scale"] > 0.0) & (a["removal_scale"] <= 1.0)).all()
        for col in (
            "M_transp_kg",
            "M_deh_kg",
            "M_deh_nom_kg",
            "M_coil_kg",
            "M_coil_nom_kg",
            "Q_coil_lat_Wh",
        ):
            assert (a[col] >= 0.0).all(), col
        assert (a["P_deh_comp_scaled_W"] <= a["P_deh_comp_W"] * (1.0 + 1e-12) + 1e-9).all()

    def test_W_z_consistent_with_T_z_and_RH_z(self, sim_609):
        """W_z is the humidity ratio of the reported T_z / RH_z states.

        Tolerance 0.1 %: both sides are hourly means of the same sub-step
        states (non-linearity of W(T, RH) inside the hour) and the check
        uses the standard pressure instead of the site's mean pressure.
        """
        ts = sim_609.timeseries
        w_check = np.array([temp_rh_to_ah(t, rh) for t, rh in zip(ts["T_z"], ts["RH_z"])])
        assert float(np.max(np.abs(_ledger(sim_609)["W_z"] / w_check - 1.0))) <= 1e-3


def _two_zone_project():
    d = preset_609().to_dict()
    d["zones"] = {
        "nursery": {"led": {"ppfd_target": 200}, "setpoints": {"T_light": 22}},
        "grow": {"setpoints": {"T_light": 25}},
    }
    return DesignProject.from_dict(d)


def _fd_envelope():
    return {
        "wall_fd_nodes": 18,
        "wall_layers": [(0.1, 0.5, 500.0, 1000.0)],
        "wall_area_m2": 63.6,
        "h_ext_wm2": 25.0,
        "wall_solar_abs": 0.3,
        "h_int_c_wm2": 3.0,
        "C_mass": 260.0,
        "g_sm": 246.0,
    }


def _config(name):
    p = preset_609()
    if name == "erv_econ":
        e = p.envelope
        e.erv_enabled, e.erv_flow_m3h, e.erv_latent_eff, e.erv_fan_power_w = True, 300.0, 0.5, 60.0
        e.economizer_enabled, e.economizer_flow_m3h, e.economizer_delta_t_k = True, 600.0, 2.0
        e.ach = 0.5
    elif name == "infiltration":
        p.envelope.ach, p.envelope.permeance = 0.5, 5e-4
    elif name == "co2":
        p.co2.enabled = True
    elif name == "rc2":
        p.envelope.wall_rc_nodes, p.envelope.C_mass = 2, 535.0
        p.envelope.g_im, p.envelope.g_em = 900.0, 35.8
    elif name == "fd":
        for k, v in _fd_envelope().items():
            setattr(p.envelope, k, v)
    elif name == "dt300":
        p.space.timestep_s = 300.0
    elif name == "deh_fan_flow":
        p.deh.deh_flow_m3h, p.deh.fan_power_law = 400.0, "cube"
    elif name != "default":
        raise ValueError(name)
    return p


def _weather(n=48):
    """Deterministic hourly weather frame (same recipe as test_23)."""
    idx = pd.date_range("2023-01-01 00:00", periods=n, freq="h")
    hour = np.arange(n)
    rh_ext = 70.0 + 10.0 * np.sin((hour - 3.0) / 24.0 * 2.0 * np.pi)
    ghi = np.clip(600.0 * np.sin((hour - 6.0) / 12.0 * np.pi), 0.0, None)
    return pd.DataFrame(
        {
            "temperature_2m": 10.0 + 8.0 * np.sin((hour - 9.0) / 24.0 * 2.0 * np.pi),
            "relative_humidity_2m": rh_ext,
            "shortwave_radiation": ghi,
            "wind_speed_10m": np.full(n, 2.0),
            "direct_radiation": 0.7 * ghi,
            "diffuse_radiation": 0.3 * ghi,
            "surface_pressure": np.full(n, 1013.25),
        },
        index=idx,
    )


@pytest.mark.parametrize(
    "name", ["default", "erv_econ", "infiltration", "co2", "rc2", "fd", "dt300", "deh_fan_flow"]
)
def test_ledger_closes_on_other_engine_paths(name):
    sim = DesignEngine(cache_dir=None).run(_config(name), weather=_weather())
    a = _ledger(sim)
    # no sign constraint: with strong infiltration the net outside-air
    # moisture can exceed transpiration over a short window
    residual, sources, sinks = _water_terms(a)
    assert abs(residual) <= LEDGER_ABS_KG
    # the DEH heat identity (c) holds on every path as well
    fan_w = np.asarray(sim.timeseries["E_deh_Wh"], dtype=float) - a["P_deh_comp_W"]
    h_fg = np.array([latent_heat_vaporization(t) * 1000.0 for t in sim.timeseries["T_z"]])
    heat_j = float(a["Q_deh_W"].sum()) * 3600.0
    rhs_j = float(((a["P_deh_comp_W"] + fan_w) * 3600.0).sum() + (a["M_deh_kg"] * h_fg).sum())
    assert heat_j == pytest.approx(rhs_j, rel=DEH_HEAT_REL)


class TestMultiZoneLedger:
    @pytest.fixture(scope="class")
    def zones2(self):
        return DesignEngine(cache_dir=None).run(_two_zone_project(), weather=_weather())

    def test_facility_columns_follow_zone_conventions(self, zones2):
        led = zones2.moisture_timeseries
        for col in MOISTURE_ADDITIVE_COLUMNS:
            np.testing.assert_array_equal(
                np.asarray(led[col]),
                np.asarray(led["nursery." + col]) + np.asarray(led["grow." + col]),
            )
        for col in MOISTURE_STATE_COLUMNS:
            assert led[col] == led["nursery." + col]

    def test_each_zone_ledger_closes(self, zones2):
        for zid in ("nursery", "grow"):
            residual, sources, sinks = _water_terms(_ledger(zones2, prefix=zid + "."))
            assert sources > 0.0
            assert abs(residual) <= LEDGER_ABS_KG
