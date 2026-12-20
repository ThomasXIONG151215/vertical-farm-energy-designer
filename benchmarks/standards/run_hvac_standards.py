"""Wave 3 V1a: Evaluate VFED HVAC against GB 21455-2019 & EnergyPlus 2-speed DX anchors.

Loads reference ratios dynamically from:
  - docs/references/hvac-deh-validation/anchors/standards_deh_hvac.yaml
  - docs/references/hvac-deh-validation/anchors/energyplus_objects.yaml
Writes:
  - benchmarks/standards/out/hvac_standards_report.json
  - benchmarks/standards/out/hvac_standards_report.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import yaml

from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import temp_rh_to_ah

ROOT = Path(__file__).resolve().parents[2]
ANCHOR_DIR = ROOT / "docs" / "references" / "hvac-deh-validation" / "anchors"
OUT_DIR = Path(__file__).resolve().parent / "out"


def _load_yaml(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def evaluate() -> Dict:
    std = _load_yaml(ANCHOR_DIR / "standards_deh_hvac.yaml")
    ep = _load_yaml(ANCHOR_DIR / "energyplus_objects.yaml")

    t_a3 = std["gb21455_2019"]["cooling_part_load_points_table_A3"]
    t_a4 = std["gb21455_2019"]["heating_part_load_points_table_A4"]
    q_comp = std["computed_crosscheck"]["gb21455_ratio_quotients"]
    ep_2sp = ep["entries"]["hvac_template_two_speed_low_speed_cop"]["values"]

    # Build legacy vs Wave-2 upgraded HVAC devices (3 kW electrical rated ~10 kW cooling).
    cop_leg = COPModel(mode="carnot", eta_II=0.35, delta_T_evap=8.0, delta_T_cond=15.0, cop_soft_cap=False)
    cop_upg = COPModel(mode="carnot", eta_II=0.35, delta_T_evap=8.0, delta_T_cond=15.0, cop_soft_cap=True)
    hv_leg = HVACDevice(P_rated_w=3000.0, cop=cop_leg, cop_heat=3.5, defrost="off", power_model="legacy")
    hv_upg = HVACDevice(
        P_rated_w=3000.0,
        cop=cop_upg,
        cop_heat=3.5,
        defrost="on_demand",
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
    )

    # GB 21455 Table A.3: 29 C / 35 C outdoor at 27 C / 19 C wb (~47% RH indoor).
    def _cool_ratios(hv: HVACDevice) -> Dict[str, float]:
        r35 = hv.eval_steady(27.0, 47.0, 35.0, mod=1.0, mode="cool")
        r29 = hv.eval_steady(27.0, 47.0, 29.0, mod=1.0, mode="cool")
        return {
            "cop_35": r35["COP"],
            "cop_29": r29["COP"],
            "cap_ratio_29_35": r29["Q_total_W"] / r35["Q_total_W"],
            "pow_ratio_29_35": r29["P_comp_W"] / r35["P_comp_W"],
            "cop_ratio_29_35": r29["COP"] / r35["COP"],
        }

    # GB 21455 Table A.4: 7 C -> -7 C heating, and 2 C frost check (RH ~85%).
    def _heat_ratios(hv: HVACDevice) -> Dict[str, float]:
        w_m7 = temp_rh_to_ah(-7.0, 80.0)
        w_2 = temp_rh_to_ah(2.0, 85.0)
        w_7 = temp_rh_to_ah(7.0, 85.0)
        r7 = hv.eval_steady(20.0, 50.0, 7.0, mod=1.0, mode="heat", W_ext=w_7)
        r2 = hv.eval_steady(20.0, 50.0, 2.0, mod=1.0, mode="heat", W_ext=w_2)
        rm7 = hv.eval_steady(20.0, 50.0, -7.0, mod=1.0, mode="heat", W_ext=w_m7)
        return {
            "cop_7": r7["COP"],
            "cop_2": r2["COP"],
            "cop_m7": rm7["COP"],
            "cap_ratio_m7_7": rm7["Q_total_W"] / r7["Q_total_W"],
            "pow_ratio_m7_7": rm7["P_comp_W"] / r7["P_comp_W"],
            "cop_ratio_m7_7": rm7["COP"] / r7["COP"],
            "cop_ratio_2_7": r2["COP"] / r7["COP"],
        }

    # EnergyPlus 2-speed DX template assumption: low speed cap ~0.33 -> COP ~1.5x rated.
    def _part_load_check(hv: HVACDevice) -> Dict[str, float]:
        r_hi = hv.eval_steady(27.0, 47.0, 35.0, mod=1.0, mode="cool")
        r_lo = hv.eval_for_load(
            ep_2sp["two_speed_low_speed_capacity_ratio"] * r_hi["Q_total_W"],
            27.0,
            47.0,
            35.0,
            mode="cool",
        )
        return {
            "cap_ratio_target": float(ep_2sp["two_speed_low_speed_capacity_ratio"]),
            "cop_ratio_actual": r_lo["COP"] / r_hi["COP"],
            "cop_ratio_ep_template": float(ep_2sp["two_speed_low_speed_cop_ratio"]),
            "mod_at_low": r_lo["mod"],
        }

    cool_leg = _cool_ratios(hv_leg)
    cool_upg = _cool_ratios(hv_upg)
    heat_leg = _heat_ratios(hv_leg)
    heat_upg = _heat_ratios(hv_upg)
    pl_leg = _part_load_check(hv_leg)
    pl_upg = _part_load_check(hv_upg)

    # Cooling-coil defrost threshold sanity (on_demand active at 2 C moist, inactive dry).
    r2_dry = hv_upg.eval_steady(20.0, 50.0, 2.0, mod=1.0, mode="heat", W_ext=0.0001)
    r2_wet = hv_upg.eval_steady(20.0, 50.0, 2.0, mod=1.0, mode="heat", W_ext=temp_rh_to_ah(2.0, 90.0))

    return {
        "anchors": {
            "gb21455_cool_cap_29_35": float(t_a3["capacity_ratio_29_over_35"]),
            "gb21455_cool_pow_29_35": float(t_a3["power_ratio_29_over_35"]),
            "gb21455_cool_cop_29_35": float(q_comp["cooling_29_over_35_cop_ratio"]),
            "gb21455_heat_cap_m7_7": float(t_a4["super_low_temp_from_high_temp"]["capacity_ratio"]),
            "gb21455_heat_pow_m7_7": float(t_a4["super_low_temp_from_high_temp"]["power_ratio"]),
            "gb21455_heat_cop_m7_7": float(q_comp["heating_super_low_vs_high_cop_ratio"]),
            "gb21455_heat_frost_cop_ratio": float(q_comp["heating_low_temp_max_vs_frost_cop_ratio"]),
            "ep_two_speed_low_cap_ratio": float(ep_2sp["two_speed_low_speed_capacity_ratio"]),
            "ep_two_speed_low_cop_ratio": float(ep_2sp["two_speed_low_speed_cop_ratio"]),
        },
        "cooling_table_A3": {"legacy": cool_leg, "upgraded": cool_upg},
        "heating_table_A4": {"legacy": heat_leg, "upgraded": heat_upg},
        "defrost_on_demand_2C": {
            "dry_q_w": r2_dry["Q_total_W"],
            "wet_q_w": r2_wet["Q_total_W"],
            "wet_over_dry_cap": r2_wet["Q_total_W"] / r2_dry["Q_total_W"],
        },
        "part_load_ep_2speed": {"legacy": pl_leg, "upgraded": pl_upg},
    }


def write_report(res: Dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "hvac_standards_report.json").write_text(
        json.dumps(res, indent=2), encoding="utf-8"
    )
    a = res["anchors"]
    cl, cu = res["cooling_table_A3"]["legacy"], res["cooling_table_A3"]["upgraded"]
    hl, hu = res["heating_table_A4"]["legacy"], res["heating_table_A4"]["upgraded"]
    pl = res["part_load_ep_2speed"]["upgraded"]
    lines = [
        "# HVAC Standards Comparison Report (V1a)",
        "",
        "This report compares the legacy VFED HVAC model and the Wave-2 upgraded HVAC model against GB 21455-2019 and EnergyPlus 27.1 template anchors.",
        "",
        "## GB 21455-2019 Table A.3 (Cooling 29 C vs 35 C outdoor, 27 C / 47% RH indoor)",
        "",
        "| Metric | Standard Anchor | Legacy | Upgraded | Upgraded Err |",
        "|---|---:|---:|---:|---:|",
        f"| Capacity ratio Q(29)/Q(35) | {a['gb21455_cool_cap_29_35']:.3f} | {cl['cap_ratio_29_35']:.3f} | {cu['cap_ratio_29_35']:.3f} | {cu['cap_ratio_29_35'] - a['gb21455_cool_cap_29_35']:+.3f} |",
        f"| Power ratio P(29)/P(35) | {a['gb21455_cool_pow_29_35']:.3f} | {cl['pow_ratio_29_35']:.3f} | {cu['pow_ratio_29_35']:.3f} | {cu['pow_ratio_29_35'] - a['gb21455_cool_pow_29_35']:+.3f} |",
        f"| COP ratio COP(29)/COP(35) | {a['gb21455_cool_cop_29_35']:.3f} | {cl['cop_ratio_29_35']:.3f} | {cu['cop_ratio_29_35']:.3f} | {cu['cop_ratio_29_35'] - a['gb21455_cool_cop_29_35']:+.3f} |",
        "",
        "## GB 21455-2019 Table A.4 (Heating -7 C vs 7 C outdoor, 20 C indoor)",
        "",
        "| Metric | Standard Anchor | Legacy | Upgraded (on_demand) |",
        "|---|---:|---:|---:|",
        f"| Capacity ratio Q(-7)/Q(7) | {a['gb21455_heat_cap_m7_7']:.3f} | {hl['cap_ratio_m7_7']:.3f} | {hu['cap_ratio_m7_7']:.3f} |",
        f"| Power ratio P(-7)/P(7) | {a['gb21455_heat_pow_m7_7']:.3f} | {hl['pow_ratio_m7_7']:.3f} | {hu['pow_ratio_m7_7']:.3f} |",
        f"| COP ratio COP(-7)/COP(7) | {a['gb21455_heat_cop_m7_7']:.3f} | {hl['cop_ratio_m7_7']:.3f} | {hu['cop_ratio_m7_7']:.3f} |",
        f"| COP ratio COP(2)/COP(7) | — | {hl['cop_ratio_2_7']:.3f} | {hu['cop_ratio_2_7']:.3f} |",
        "",
        "## Defrost on_demand Check (2 C outdoor)",
        "",
        f"- Dry coil capacity: {res['defrost_on_demand_2C']['dry_q_w']:.1f} W",
        f"- Moist coil (90% RH) capacity: {res['defrost_on_demand_2C']['wet_q_w']:.1f} W",
        f"- Moist / dry ratio: {res['defrost_on_demand_2C']['wet_over_dry_cap']:.3f}",
        "",
        "## EnergyPlus Two-Speed DX Template Check (33% capacity)",
        "",
        f"- Target capacity ratio: {pl['cap_ratio_target']:.2f}",
        f"- VFED low-speed COP / rated COP: {pl['cop_ratio_actual']:.3f}",
        f"- EnergyPlus template assumption: {pl['cop_ratio_ep_template']:.2f}",
        "",
    ]
    (OUT_DIR / "hvac_standards_report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    result = evaluate()
    write_report(result)
    print(json.dumps(result, indent=2))
