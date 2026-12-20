"""W1: Psychrometrics table validation against PsychroLib 2.5.0 (ASHRAE Ch. 1).

All expected reference values are loaded dynamically from
``docs/references/hvac-deh-validation/anchors/psychrometrics_ashrae.yaml``
(zero hardcoded reference numbers in test code).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from vfed.physics.psychrometrics import (
    ah_to_temp_rh,
    compute_vpd,
    enthalpy,
    moist_air_density,
    saturation_humidity,
    saturation_vapor_pressure,
    temp_rh_to_ah,
    temp_rh_to_dewpoint,
    temp_rh_to_wetbulb,
)

ANCHOR_PATH = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "references"
    / "hvac-deh-validation"
    / "anchors"
    / "psychrometrics_ashrae.yaml"
)


def _load_anchor() -> dict:
    with open(ANCHOR_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_saturation_table_against_psychrolib():
    data = _load_anchor()
    p_kpa = data["saturation_table"]["pressure_pa"] / 1000.0
    for row in data["saturation_table"]["rows"]:
        t_c = float(row["temp_c"])
        pws_ref = float(row["pws_pa"])
        ws_ref = float(row["ws_kg_per_kg"])
        assert saturation_vapor_pressure(t_c) * 1000.0 == pytest.approx(pws_ref, rel=0.002)
        assert saturation_humidity(t_c, p_kpa) == pytest.approx(ws_ref, rel=0.002)


def test_state_table_against_psychrolib():
    data = _load_anchor()
    p_kpa = data["state_table"]["pressure_pa"] / 1000.0
    for row in data["state_table"]["rows"]:
        t_c = float(row["temp_c"])
        rh = float(row["rh_pct"])
        w_ref = float(row["w_kg_per_kg"])
        tdp_ref = float(row["dew_point_c"])
        twb_ref = float(row["wet_bulb_c"])
        h_ref = float(row["enthalpy_j_per_kg"])
        rho_ref = float(row["moist_air_density_kg_per_m3"])
        vpd_ref = float(row["vpd_pa"])

        w_vfed = temp_rh_to_ah(t_c, rh, p_kpa)
        assert w_vfed == pytest.approx(w_ref, rel=0.002)
        assert ah_to_temp_rh(t_c, w_ref, p_kpa) == pytest.approx(rh, rel=0.002)
        assert enthalpy(t_c, w_vfed) * 1000.0 == pytest.approx(h_ref, rel=0.002)
        assert enthalpy(t_c, w_ref) * 1000.0 == pytest.approx(h_ref, rel=0.002)
        assert moist_air_density(t_c, w_vfed, p_kpa) == pytest.approx(rho_ref, rel=0.002)
        assert compute_vpd(t_c, rh) * 1000.0 == pytest.approx(vpd_ref, rel=0.002)

        # Temperature quantities use absolute K tolerances (W1 spec: dp 0.02 K, wb 0.10 K).
        assert temp_rh_to_dewpoint(t_c, rh) == pytest.approx(tdp_ref, abs=0.02)
        assert temp_rh_to_wetbulb(t_c, rh, p_kpa) == pytest.approx(twb_ref, abs=0.10)


def test_psychrolib_named_anchors():
    data = _load_anchor()
    entries = {e["id"]: e for e in data["psychrolib_test_anchors"]["entries"]}

    # pws(25 C)
    e = entries["sat_vap_pres_25c"]
    assert saturation_vapor_pressure(e["inputs"]["TDryBulb_c"]) * 1000.0 == pytest.approx(
        e["psychrolib"]["value"], rel=0.002
    )

    # Ws(25 C, 101325 Pa) -- compare against PsychroLib computed value per anchor caveat
    e = entries["sat_hum_ratio_25c"]
    assert saturation_humidity(
        e["inputs"]["TDryBulb_c"], e["inputs"]["Pressure_pa"] / 1000.0
    ) == pytest.approx(e["psychrolib"]["value"], rel=0.002)

    # h(30 C, W=0.02)
    e = entries["moist_air_enthalpy_30c_w002"]
    assert enthalpy(e["inputs"]["TDryBulb_c"], e["inputs"]["HumRatio_kg_per_kg"]) * 1000.0 == pytest.approx(
        e["psychrolib"]["value"], rel=0.002
    )

    # Twb(7 C, 61%, 100000 Pa) -- verifies W1 pressure_kpa bug fix!
    e = entries["wet_bulb_7c_rh061_p100000"]
    twb = temp_rh_to_wetbulb(
        e["inputs"]["TDryBulb_c"],
        e["inputs"]["RelHum"] * 100.0,
        e["inputs"]["Pressure_pa"] / 1000.0,
    )
    assert twb == pytest.approx(e["psychrolib"]["value"], abs=0.02)

    # ASHRAE Ch. 1 Example 1 (40 C db, 20 C wb, 101325 Pa)
    e = entries["ashrae_ch1_example_1"]
    t_db = float(e["inputs"]["TDryBulb_c"])
    p_kpa = float(e["inputs"]["Pressure_pa"]) / 1000.0
    rh_ref_pct = float(e["psychrolib"]["rel_hum_fraction"]) * 100.0
    w_ex1 = temp_rh_to_ah(t_db, rh_ref_pct, p_kpa)
    assert w_ex1 == pytest.approx(float(e["psychrolib"]["w_kg_per_kg"]), rel=0.005)
    assert temp_rh_to_dewpoint(t_db, rh_ref_pct) == pytest.approx(
        float(e["psychrolib"]["dew_point_c"]), abs=0.2
    )
    assert enthalpy(t_db, w_ex1) * 1000.0 == pytest.approx(
        float(e["psychrolib"]["enthalpy_j_per_kg"]), rel=0.005
    )
    assert temp_rh_to_wetbulb(t_db, rh_ref_pct, p_kpa) == pytest.approx(
        float(e["inputs"]["TWetBulb_c"]), abs=0.10
    )


def test_wetbulb_respects_non_default_pressure():
    """Verify temp_rh_to_wetbulb passes pressure_kpa into temp_rh_to_ah."""
    t_c, rh_pct = 25.0, 50.0
    p_low = 85.0
    p_std = 101.325
    twb_low = temp_rh_to_wetbulb(t_c, rh_pct, pressure_kpa=p_low)
    twb_std = temp_rh_to_wetbulb(t_c, rh_pct, pressure_kpa=p_std)
    # At lower atmospheric pressure (higher altitude), wet-bulb is lower for fixed (T, RH).
    assert twb_low < twb_std
    # Check psychrometric equation residual directly at p_low.
    ah_low = temp_rh_to_ah(t_c, rh_pct, pressure_kpa=p_low)
    ah_sat_wb = saturation_humidity(twb_low, pressure_kpa=p_low)
    h_fg = 2501.0 - 2.36 * twb_low
    resid = ah_sat_wb - (1.006 / h_fg) * (t_c - twb_low) - ah_low
    assert abs(resid) < 1e-6


def test_enthalpy_and_wetbulb_basic_invariants():
    # Wet-bulb is bounded by dewpoint <= Twb <= Tdb for unsaturated air.
    t_c, rh_pct = 22.0, 65.0
    tdp = temp_rh_to_dewpoint(t_c, rh_pct)
    twb = temp_rh_to_wetbulb(t_c, rh_pct)
    assert tdp < twb < t_c
    # At 100% RH, Twb == Tdb.
    assert temp_rh_to_wetbulb(20.0, 100.0) == pytest.approx(20.0, abs=1e-4)
    # Enthalpy rises monotonically with temperature and humidity ratio.
    assert enthalpy(25.0, 0.010) > enthalpy(20.0, 0.010)
    assert enthalpy(25.0, 0.015) > enthalpy(25.0, 0.010)
