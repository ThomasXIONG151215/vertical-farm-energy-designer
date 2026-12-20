"""Wave 3 V1a (W4): HVAC standards verification against GB 21455-2019 & EnergyPlus anchors.

All reference values are loaded dynamically from YAML anchor files under
``docs/references/hvac-deh-validation/anchors/``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import temp_rh_to_ah

ANCHOR_DIR = Path(__file__).resolve().parents[1] / "docs" / "references" / "hvac-deh-validation" / "anchors"


def _load(name: str) -> dict:
    with open(ANCHOR_DIR / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_gb21455_cooling_table_a3_ratios_direction_and_band():
    std = _load("standards_deh_hvac.yaml")
    t_a3 = std["gb21455_2019"]["cooling_part_load_points_table_A3"]
    cap_anchor = float(t_a3["capacity_ratio_29_over_35"])
    pow_anchor = float(t_a3["power_ratio_29_over_35"])
    cop_anchor = float(std["computed_crosscheck"]["gb21455_ratio_quotients"]["cooling_29_over_35_cop_ratio"])

    cop = COPModel(mode="carnot", eta_II=0.35, delta_T_evap=8.0, delta_T_cond=15.0, cop_soft_cap=True)
    hv = HVACDevice(
        P_rated_w=3000.0,
        cop=cop,
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )
    r35 = hv.eval_steady(27.0, 47.0, 35.0, mod=1.0, mode="cool")
    r29 = hv.eval_steady(27.0, 47.0, 29.0, mod=1.0, mode="cool")

    cap_ratio = r29["Q_total_W"] / r35["Q_total_W"]
    pow_ratio = r29["P_comp_W"] / r35["P_comp_W"]
    cop_ratio = r29["COP"] / r35["COP"]

    assert cap_ratio > 1.0
    assert pow_ratio < 1.0
    assert cop_ratio > 1.0
    assert abs(cap_ratio - cap_anchor) < 0.08
    assert abs(pow_ratio - pow_anchor) < 0.08
    assert abs(cop_ratio - cop_anchor) < 0.12


def test_gb21455_heating_table_a4_and_on_demand_defrost():
    std = _load("standards_deh_hvac.yaml")
    t_a4 = std["gb21455_2019"]["heating_part_load_points_table_A4"]
    cap_m7_anchor = float(t_a4["super_low_temp_from_high_temp"]["capacity_ratio"])
    cop_m7_anchor = float(std["computed_crosscheck"]["gb21455_ratio_quotients"]["heating_super_low_vs_high_cop_ratio"])

    hv = HVACDevice(P_rated_w=3000.0, cop_heat=3.5, defrost="on_demand")
    r7 = hv.eval_steady(20.0, 50.0, 7.0, mod=1.0, mode="heat", W_ext=temp_rh_to_ah(7.0, 85.0))
    rm7 = hv.eval_steady(20.0, 50.0, -7.0, mod=1.0, mode="heat", W_ext=temp_rh_to_ah(-7.0, 80.0))

    assert rm7["Q_total_W"] < r7["Q_total_W"]
    assert rm7["COP"] < r7["COP"]
    assert abs(rm7["COP"] / r7["COP"] - cop_m7_anchor) < 0.25
    assert abs(rm7["Q_total_W"] / r7["Q_total_W"] - cap_m7_anchor) < 0.25

    # On-demand defrost engages only when outdoor air exceeds coil frost-point humidity.
    r2_dry = hv.eval_steady(20.0, 50.0, 2.0, mod=1.0, mode="heat", W_ext=0.0001)
    r2_wet = hv.eval_steady(20.0, 50.0, 2.0, mod=1.0, mode="heat", W_ext=temp_rh_to_ah(2.0, 90.0))
    assert r2_wet["Q_total_W"] < r2_dry["Q_total_W"]


def test_energyplus_two_speed_dx_template_low_speed_cop_ratio():
    ep = _load("energyplus_objects.yaml")
    v = ep["entries"]["hvac_template_two_speed_low_speed_cop"]["values"]
    cap_lo = float(v["two_speed_low_speed_capacity_ratio"])
    cop_lo_anchor = float(v["two_speed_low_speed_cop_ratio"])

    hv = HVACDevice(
        P_rated_w=3000.0,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=True),
        power_model="capacity_anchored",
    )
    r_hi = hv.eval_steady(27.0, 47.0, 35.0, mod=1.0, mode="cool")
    r_lo = hv.eval_for_load(cap_lo * r_hi["Q_total_W"], 27.0, 47.0, 35.0, mode="cool")
    cop_ratio = r_lo["COP"] / r_hi["COP"]
    assert cop_ratio > 1.2
    assert abs(cop_ratio - cop_lo_anchor) < 0.25
