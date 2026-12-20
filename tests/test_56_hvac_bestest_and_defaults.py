"""Wave-2 promoted defaults, 4 moisture/coil bug fixes, and ASHRAE 140 invariants.

Fast, zero EnergyPlus runtime dependency. Cross-checks stored benchmark JSONs
produced by `benchmarks/hvac_bestest/run_hvac_bestest.py` and
`benchmarks/bestest/energyplus/run_zone_parity.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from vfed.design.engine import DesignEngine, _limit_removal_by_inventory
from vfed.design.presets import preset_609, preset_609_identified
from vfed.design.project import DEHConfig, DesignProject, EnvelopeConfig, HVACConfig
from vfed.devices.dehumidifier import DEHDevice
from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.shr import DynamicSHR

ROOT = Path(__file__).resolve().parents[1]


def test_promoted_wave2_defaults():
    env = EnvelopeConfig()
    hv = HVACConfig()
    dh = DEHConfig()
    assert env.economizer_mode == "enthalpy"
    assert hv.power_model == "capacity_anchored"
    assert hv.shr_mode == "auto"
    assert dh.smer_map is True
    assert dh.smer_curve is False
    assert dh.power_basis == "rated_map"
    assert dh.low_temp_mode == "dewpoint"

    hv_dev = HVACDevice()
    dh_dev = DEHDevice()
    assert hv_dev.power_model == "capacity_anchored"
    assert hv_dev._effective_shr_mode == "fallback"
    assert dh_dev.smer_map is True
    assert dh_dev.power_basis == "rated_map"
    assert dh_dev.low_temp_mode == "dewpoint"

    p609 = preset_609()
    assert p609.hvac.power_model == "capacity_anchored"
    assert p609.deh.smer_map is True
    assert p609.deh.power_basis == "rated_map"
    assert p609.deh.low_temp_mode == "dewpoint"
    assert p609.envelope.economizer_mode == "enthalpy"

    # Twin-identified preset stays on legacy_poly + smer_map=False.
    p_id = preset_609_identified()
    assert p_id.deh.smer_map is False
    assert p_id.deh.power_basis == "legacy_poly"


def test_shr_mode_auto_resolution_and_failfast():
    hv_no_flow = HVACDevice(P_rated_w=3000.0)
    assert hv_no_flow._effective_shr_mode == "fallback"

    hv_with_flow = HVACDevice(P_rated_w=3000.0, flow_m3h=1200.0)
    assert hv_with_flow._effective_shr_mode == "enthalpy"

    with pytest.raises(ValueError, match="flow_m3h"):
        HVACDevice(P_rated_w=3000.0, shr_mode="enthalpy", flow_m3h=None)


def test_deh_smer_map_and_smer_curve_ergonomics():
    # Default enables smer_map.
    d_def = DEHConfig()
    assert d_def.smer_map is True and d_def.smer_curve is False

    # Passing smer_curve=True alone auto-disables smer_map (no false conflict).
    d_curve = DEHConfig(smer_curve=True)
    assert d_curve.smer_curve is True and d_curve.smer_map is False
    p_curve = DesignProject.from_dict({"name": "c", "deh": {"smer_curve": True}})
    assert p_curve.deh.smer_curve is True and p_curve.deh.smer_map is False
    dev_curve = DEHDevice(smer_curve=True)
    assert dev_curve.smer_curve is True and dev_curve.smer_map is False

    # Explicitly enabling both still fails fast.
    with pytest.raises(ValueError, match="mutually exclusive"):
        DEHConfig(smer_curve=True, smer_map=True)
    with pytest.raises(ValueError, match="mutually exclusive"):
        DEHDevice(smer_curve=True, smer_map=True)


def test_fix_hvac_step_returns_q_total_w():
    hv = HVACDevice(
        P_rated_w=3000.0,
        Q_rated_cool_w=10000.0,
        flow_m3h=1800.0,
        cop=COPModel(mode="constant", value=3.3),
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )
    out = hv.step(T_z=24.0, RH_z=60.0, T_ext=35.0, dt=600.0, T_setpoint=22.0, m_override=1.0)
    assert "Q_total_W" in out
    assert out["Q_total_W"] > 8000.0
    assert out["P_elec_W"] > 0.0


def test_fix_limit_removal_decouples_hvac_coil_from_deh_setpoint():
    # Room air is BELOW W_setpoint_kgs (0.008 < 0.010).
    # DEH must be clamped to 0, while temperature-driven HVAC coil may still condense.
    m_deh, m_hvac, scale = _limit_removal_by_inventory(
        M_deh_kgs=0.001,
        M_hvac_kgs=0.0005,
        W_z=0.008,
        air_mass=200.0,
        dt=120.0,
        E_trans_kgs=0.0,
        W_setpoint_kgs=0.010,
    )
    assert m_deh == pytest.approx(0.0)
    assert m_hvac == pytest.approx(0.0005)
    assert scale == pytest.approx(0.0005 / 0.0015)

    # Without W_setpoint_kgs, legacy proportional cap applies.
    m_deh2, m_hvac2, scale2 = _limit_removal_by_inventory(
        M_deh_kgs=0.002,
        M_hvac_kgs=0.001,
        W_z=0.0001,
        air_mass=200.0,
        dt=600.0,
    )
    assert scale2 < 1.0
    assert m_deh2 / m_hvac2 == pytest.approx(2.0)


def test_hvac_bestest_ce_invariants_and_report_json():
    rpt_path = ROOT / "benchmarks" / "hvac_bestest" / "out" / "hvac_bestest_report.json"
    assert rpt_path.exists()
    data = json.loads(rpt_path.read_text(encoding="utf-8"))
    ce = data["ce100_ce200"]

    # Dry-coil cases have SHR == 1.000 in both E+ and VFED Tier-2.
    for cid in ("CE100", "CE110", "CE120", "CE130", "CE140"):
        assert ce[cid]["eplus"]["shr_mean"] == pytest.approx(1.0, abs=1e-3)
        assert ce[cid]["vfed_tier2_iso"]["shr_mean"] == pytest.approx(1.0, abs=1e-3)

    # High/mid-load cases stay within 7% of EnergyPlus 23.1.
    for cid in ("CE100", "CE110", "CE120", "CE150", "CE160", "CE165", "CE170", "CE180", "CE185", "CE200"):
        assert abs(ce[cid]["p_total_err_tier2_pct"]) < 7.0, f"{cid}: {ce[cid]['p_total_err_tier2_pct']}"

    # Physical ordering invariants.
    assert ce["CE110"]["vfed_tier2_iso"]["p_total_kwh"] < ce["CE100"]["vfed_tier2_iso"]["p_total_kwh"]
    assert ce["CE150"]["vfed_tier2_iso"]["shr_mean"] > ce["CE180"]["vfed_tier2_iso"]["shr_mean"]
    assert ce["CE180"]["vfed_tier2_iso"]["q_lat_kwh"] > ce["CE150"]["vfed_tier2_iso"]["q_lat_kwh"]
    assert abs(data["ce300_dynamic"]["CE300_base_tampa"]["hvac_err_pct"]) < 6.0
    assert abs(data["ce300_dynamic"]["CE310_infil_latent_tampa"]["hvac_err_pct"]) < 6.0


def test_zone_parity_report_json_pillars():
    zp_path = ROOT / "benchmarks" / "bestest" / "energyplus" / "zone_parity_report.json"
    assert zp_path.exists()
    zp = json.loads(zp_path.read_text(encoding="utf-8"))

    # Z1 Denver sensible + heating + cooling
    z1 = zp["Z1_denver"]["iso_1speed"]
    assert abs(z1["hvac_rel_err_pct"]) < 5.0
    assert abs(z1["vfed_water_ledger"]["residual_pct"]) < 0.5

    # Z2 Tampa heavy latent + active DEH
    z2 = zp["Z2_tampa_heavy_latent"]["iso_1speed"]
    assert z2["ep_deh_kwh"] > 1000.0
    assert abs(z2["hvac_rel_err_pct"]) < 5.0
    assert abs(z2["deh_rel_err_pct"]) < 5.0
    assert abs(z2["vfed_water_ledger"]["residual_pct"]) < 0.5

    # Z3 Tampa enthalpy economizer avoids dry-bulb DEH penalty in both engines.
    tpa = zp["Z3_economizer"]["tampa"]
    assert tpa["enthalpy"]["ep_total_kwh"] < tpa["dry_bulb"]["ep_total_kwh"]
    assert tpa["enthalpy"]["vfed_total_kwh"] < tpa["dry_bulb"]["vfed_total_kwh"]
    assert tpa["enthalpy"]["vfed_deh_kwh"] < tpa["dry_bulb"]["vfed_deh_kwh"]

    # Z4 E+ moisture residual shrinks sharply from dt=600 s to dt=60 s.
    z4 = zp["Z4_eplus_dt_water_closure"]
    assert abs(z4["dt_60s"]["residual_pct"]) < abs(z4["dt_600s"]["residual_pct"])
