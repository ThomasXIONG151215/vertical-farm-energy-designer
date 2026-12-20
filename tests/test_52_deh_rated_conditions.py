"""Wave 3 V1a (W5/W7): DEH rated conditions, vendor databases & DCHE upper-bound discipline.

All anchors are loaded dynamically from YAML files under
``docs/references/hvac-deh-validation/anchors/``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from vfed.devices.dehumidifier import DEHDevice, total_to_compressor_smer
from vfed.physics.psychrometrics import temp_rh_to_ah

ANCHOR_DIR = Path(__file__).resolve().parents[1] / "docs" / "references" / "hvac-deh-validation" / "anchors"


def _load(name: str) -> dict:
    with open(ANCHOR_DIR / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_deh_doe_and_gbt19411_rated_points_and_vendor_band():
    std = _load("standards_deh_hvac.yaml")
    ep = _load("energyplus_objects.yaml")
    vendor = _load("vendor_rated_points.yaml")

    assert vendor["energystar_summary"]["total_models"] == 559
    assert vendor["doe_ccms_summary"]["total_models"] == 1169

    # GB/T 19411 Table 3 minimum EF values are consistent with rated portable/whole-home SMER.
    t_nom = float(std["gbt19411_2024"]["table_2_test_conditions"]["nominal_reference_values"]["t0_C"])
    rh_nom = float(std["gbt19411_2024"]["table_2_test_conditions"]["nominal_reference_values"]["phi0_pct"])
    t_hi = float(std["gbt19411_2024"]["table_2_test_conditions"]["high_temperature_reference_values"]["t0_C"])
    rh_hi = float(std["gbt19411_2024"]["table_2_test_conditions"]["high_temperature_reference_values"]["phi0_pct"])

    dh = DEHDevice(
        P_ref_w=1000.0,
        smer=2.2,
        smer_map=True,
        power_basis="rated_map",
        low_temp_mode="dewpoint",
        control="on_off",
        plf_cd=0.05,
        standby_w=3.0,
    )
    r_doe = dh.eval_steady(26.7, 60.0, temp_rh_to_ah(26.7, 60.0), mod=1.0)
    r_gb_nom = dh.eval_steady(t_nom, rh_nom, temp_rh_to_ah(t_nom, rh_nom), mod=1.0)
    r_gb_hi = dh.eval_steady(t_hi, rh_hi, temp_rh_to_ah(t_hi, rh_hi), mod=1.0)

    # Exact unity at DOE rating point (26.7 C / 60% RH).
    assert r_doe["wr_map_mod"] == pytest.approx(1.0, abs=1e-9)
    assert r_doe["ef_map_mod"] == pytest.approx(1.0, abs=1e-9)
    # High-temperature humid condition (30 C / 80% RH) extracts substantially more moisture.
    assert r_gb_hi["M_deh_kgs"] > r_gb_nom["M_deh_kgs"] * 1.15
    # Verify total-to-compressor SMER conversion raises compressor-basis SMER.
    smer_comp = total_to_compressor_smer(2.0, 1000.0, 40.0)
    assert smer_comp > 2.0

    # Verify E+ PLF example alignment (PLF = 0.95 + 0.05*PLR -> plf_cd = 0.05).
    plf_formula = ep["entries"]["dehumidifier_dx_plf_example"]["values"]["typical_formula"]
    assert "0.95" in plf_formula and "0.05" in plf_formula


def test_deh_low_temp_dewpoint_vs_clamp_and_appendix_x1_portable():
    std = _load("standards_deh_hvac.yaml")
    t_port_c = float(std["computed_crosscheck"]["fahrenheit_to_celsius"]["65"])
    rh_port = float(std["us_appendix_x1"]["current_version"]["test_conditions_table_1"]["rows"][0]["rh"])

    dh_cl = DEHDevice(P_ref_w=1000.0, smer=2.0, smer_map=True, power_basis="rated_map", low_temp_mode="clamp")
    dh_dp = DEHDevice(P_ref_w=1000.0, smer=2.0, smer_map=True, power_basis="rated_map", low_temp_mode="dewpoint")

    r_cl = dh_cl.eval_steady(t_port_c, rh_port, temp_rh_to_ah(t_port_c, rh_port), mod=1.0)
    r_dp = dh_dp.eval_steady(t_port_c, rh_port, temp_rh_to_ah(t_port_c, rh_port), mod=1.0)
    r_rat = dh_dp.eval_steady(26.7, 60.0, temp_rh_to_ah(26.7, 60.0), mod=1.0)

    # At 18.33 C (65 F) < 21 C, dewpoint mode strictly derates below clamp & rating point.
    assert r_dp["wr_map_mod"] < r_cl["wr_map_mod"]
    assert r_dp["ef_map_mod"] < r_cl["ef_map_mod"]
    assert r_dp["smer_eff"] < r_rat["smer_eff"]


def test_deh_conventional_smer_respects_dche_upper_bound():
    """Per benchmarks/papers/README.md, conventional SMER must stay 1.6-2.9x below DCHE SMER."""
    vendor = _load("vendor_rated_points.yaml")
    dche = vendor["standards_crossref"]["dche_reference_band"]
    dche_min = float(dche["smer_min_kg_kwh"])
    gap_min = float(dche["conv_gap_factor_min"])

    es_med = float(vendor["energystar_summary"]["by_type"]["Portable Dehumidifier"]["ief_l_per_kwh"]["p50"])
    dh = DEHDevice(P_ref_w=1000.0, smer=es_med, smer_map=True, power_basis="rated_map", low_temp_mode="dewpoint")
    r_pfal = dh.eval_steady(22.0, 65.0, temp_rh_to_ah(22.0, 65.0), mod=1.0)

    assert r_pfal["smer_eff"] < dche_min / gap_min
    assert dche_min / r_pfal["smer_eff"] >= gap_min
