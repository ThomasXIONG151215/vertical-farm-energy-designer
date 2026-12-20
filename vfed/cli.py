"""
VFED design simulator CLI (``vfed``).

Commands:
    vfed design new <name> [--preset 609] [--tariff region] [--out path]
    vfed design presets
    vfed design cities
    vfed design tariffs
    vfed design fx
    vfed validate <project.yaml>
    vfed evaluate <project.yaml> [--cache weather_cache] [--tariff NAME|PATH]
                  [--provider {open-meteo,nasa-power}] [--ghi-scale FLOAT]
    vfed sweep <project.yaml> [--cache weather_cache] [--out results.csv] [--tariff NAME|PATH]
               [--provider {open-meteo,nasa-power}] [--ghi-scale FLOAT]
    vfed optimize <project.yaml> [--grid KEY=SPEC ...] [--pv a1,a2] [--battery b1,b2]
                  [--objective {lcoe,kwh_per_kg_fresh,cost_per_kg_fresh}]
                  [--workers N] [--policy-json JSON] [--cache weather_cache] [--out results.csv]

The CLI is intentionally dependency-light (argparse) and wraps the parametric
ODE building model + optional PVBES energy system.
"""

import argparse
import sys
from pathlib import Path

from . import __version__
from .design.project import (
    DEHConfig,
    DesignProject,
    HARDWARE_ALIASES,
    HVACConfig,
    TariffConfig,
    validate_ghi_scale,
    validate_weather_provider,
)
from .design.presets import preset_default, preset_609
from .design.engine import DesignEngine, full_load_warnings
from .agent.evaluator import agent_evaluate
from .weather.city_db import lookup_city, city_coords, list_cities
from .pvbes.tariff_db import list_regions, lookup_tariff
from .weather.weather_bridge import WeatherFetchError


def _write_results_csv(df, path: str) -> int:
    """Write *df* to *path*; return 0 on success, 1 on write failure."""
    try:
        df.to_csv(path, index=False)
    except OSError as e:  # FileNotFoundError/IsADirectoryError/PermissionError
        print(
            f"[ERROR] cannot write '{path}': {e}. "
            f"Create the parent directory first (e.g. mkdir -p).",
            file=sys.stderr,
        )
        return 1
    print(f"  Enumeration table -> {path}")
    return 0


def _print_unit_price(
    indent: str,
    label: str,
    capital: float,
    rating: float,
    rating_unit: str,
    currency: str,
    extra: str = "",
) -> None:
    """P0-1 self-check line: 'unit cost = capital / rating' so the pricing
    basis can be verified by hand.  Before the P0-1 fix a PV ``rate_per_watt``
    of 3.5 silently meant 3.5/kWp - a 46.5 kWp array priced at 162 instead
    of 162,000; this line makes such a mismatch visible at a glance.
    Skipped silently when the component has no capital or no rating."""
    if capital > 0 and rating > 0:
        print(
            f"{indent}{label:<16s} = {capital:.0f} {currency} / {rating:.1f} {rating_unit}"
            f" = {capital / rating:.2f} {currency}/{rating_unit}{extra}"
        )


def _print_capital_unit_check(project, currency: str) -> None:
    """P0-1: unit-price self-check for every capitalised component
    (evaluate path - *project* has been through ``engine.run``, so the
    auto-sized HVAC/DEH nameplates are current)."""
    from .design.sweep import _derived_led_power, _total_capital

    cap = _total_capital(project, float(project.pv_area_m2), float(project.battery_kwh))
    pv_kwp = float(project.pv_area_m2) / project.pv.area_to_power
    _pv_extra = f" ({cap['PV'] / pv_kwp / 1000:.2f} {currency}/Wp)" if pv_kwp > 0 else ""
    _print_unit_price("  ", "PV unit cost", cap["PV"], pv_kwp, "kWp", currency, extra=_pv_extra)
    _print_unit_price(
        "  ", "Battery unit", cap["Battery"], float(project.battery_kwh), "kWh", currency
    )
    _print_unit_price("  ", "LED unit cost", cap["LED"], _derived_led_power(project), "W", currency)
    _print_unit_price("  ", "HVAC unit cost", cap["HVAC"], project.hvac.P_rated_w, "W", currency)
    _print_unit_price("  ", "DEH unit cost", cap["DEH"], project.deh.P_ref_w, "W", currency)


# P0-5: shared capital = 0 warning — the evaluate path printed it, the sweep
# path did not, so sweep-only users never learned their "LCOE" is OPEX-only.
# Kept word-for-word identical between the two paths; pure ASCII (no em-dash)
# so it survives GBK consoles.
_CAPITAL_ZERO_WARNING = (
    "[WARNING] all capital costs are zero - the LCOE above covers "
    "OPEX only, not the full facility cost. Set capital costs per "
    "component (mode per_watt x rated W for LED/HVAC/DEH, per_kwp x "
    "kWp for PV, per_kwh x kWh for battery) for a meaningful LCOE."
)

# P0-5: best-row keys that are never swept parameters (metrics + currency);
# used by _print_boundary_hints to pick out the swept axes of a sweep row.
# P1-2: + the investment-metric columns (evaluate-parity + incremental).
_SWEEP_METRIC_KEYS = frozenset(
    {
        "currency",
        "lcoe",
        "cost_per_kg_fresh",
        "kwh_per_kg_fresh",
        "annual_load_kwh",
        "biomass_kg",
        "annual_pv_generation",
        "annual_grid_import",
        "annual_grid_export",
        "battery_cycles",
        "peak_power_kwp",
        "capital_total",
        "annual_capital",
        "annual_om",
        "annual_grid_cost",
        "capital_led",
        "capital_hvac",
        "capital_deh",
        "capital_pv",
        "capital_battery",
        "capital_equipment",
        "capital_envelope",
        # P1-2 investment metrics
        "grid_independence_pct",
        "pv_self_consumption_rate",
        "annual_savings",
        "payback_period",
        "delta_capital",
        "delta_annual_savings",
        "npv_25yr",
        "irr_pct",
    }
)


def _near_endpoint(a: float, b: float) -> bool:
    """Float-tolerant endpoint comparison (np.arange scan grids can carry
    ~1e-12 noise on the last step, so best == range max needs a tolerance)."""
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


def _print_boundary_hints(best, results, indent: str) -> None:
    """P0-5: flag a best design whose swept value sits on a scan-range edge.

    When the optimum equals a range endpoint, the true optimum may lie outside
    the scanned grid (e.g. example_lcoe_full's battery = 40 kWh caps its own
    [0, 40] range).  Report-only hint — the LCOE numbers themselves are never
    altered: example_sweep's pv = 200 m2 edge is a genuine economic optimum
    under market pricing, so the text says "consider widening", not "wrong".
    Range endpoints are read from the enumeration table itself (the Cartesian
    product covers every grid value, so each axis column spans the full
    [min, max] of the scanned range).
    """
    if results is None or getattr(results, "empty", True):
        return
    for key, val in best.items():
        if key in _SWEEP_METRIC_KEYS or key not in results.columns:
            continue
        try:
            bval = float(val)
        except (TypeError, ValueError):
            continue
        col = results[key].astype(float)
        lo, hi = float(col.min()), float(col.max())
        if _near_endpoint(bval, lo):
            endpoint, eval_val = "min", lo
        elif _near_endpoint(bval, hi):
            endpoint, eval_val = "max", hi
        else:
            continue
        if key == "pv_area":
            name, shown = "pv_area", f"{bval:.1f} m2"
        elif key == "battery_kwh":
            # user12 P2-6: same battery_kwh vocabulary as the CSV column.
            name, shown = "battery_kwh", f"{bval:.1f} kWh"
        else:
            name, shown = key, f"{bval:g}"
        print(
            f"{indent}[NOTE] optimum at grid boundary - {name} = {shown} is at "
            f"the scan range {endpoint} ({eval_val:g}); "
            f"consider widening the scan range"
        )


# F3: per-section annotations for the generated project YAML.  The data itself
# is always the canonical ``DesignProject.to_dict()`` (schema cannot drift);
# these comments only annotate sections with units / guidance for prosumers.
_YAML_HEADER = (
    "# ============================================================\n"
    "# VFED project configuration\n"
    "# Generated by 'vfed design new'.  All parameters are optional;\n"
    "# edit freely — validation fails fast with clear messages.\n"
    "# Units are annotated per section.  See README.md for the full guide.\n"
    "# ============================================================\n"
)

_YAML_SECTION_COMMENTS = {
    "site": (
        "# ------------------------------------------------------------------\n"
        "# site: location & weather\n"
        "#   lat/lon    - degrees (default = Shanghai 31.23, 121.47,\n"
        "#                the city_db values the presets ship with)\n"
        "#   city       - pre-downloaded weather name ('vfed design cities');\n"
        "#                offline data exists only for 2025 (year is locked)\n"
        "#   tz_hours   - UTC offset (h)\n"
        "#   tilt, azimuth - PV panel mounting (degrees)\n"
        "#   weather_provider - open-meteo (ERA5, default) | nasa-power\n"
        "#                (POWER hourly; its cache/city files get a _power\n"
        "#                suffix so the two sources never mix)\n"
        "#   ghi_scale  - GHI bias multiplier (0.5, 1.5]; 1.0 = no scaling.\n"
        "#                Scales GHI and the POA field together (POA/PV/\n"
        "#                annual GHI shift by the same factor)\n"
        "# ------------------------------------------------------------------\n"
    ),
    "envelope": (
        "# ------------------------------------------------------------------\n"
        "# envelope: grow room\n"
        "#   V_room      - room volume (m3)\n"
        "#   U_wall_A    - envelope conductance UA (W/K); estimate as sum(U_i*A_i):\n"
        "#                 PU/PIR panel 0.2-0.45, insulated brick 0.5-1.0, plain\n"
        "#                 brick/concrete 1.5-2.5, single glazing ~5-6 (W/m2K)\n"
        "#   ach         - infiltration air changes per hour (sealed room 0.01-0.02)\n"
        "#   C_z         - thermal mass (Wh/K); air alone ~ V_room*1.2*1005/3600,\n"
        "#                 add racks/slab/water (water ~1.16 kWh/K per m3);\n"
        "#                 practical PFAL band 30-200 kWh/K\n"
        "#   Optional 2R2C wall mass network (default off = single node):\n"
        "#   wall_rc_nodes: 2   # 0 = legacy single node; 2 = air node + mass node\n"
        "#   C_mass / g_im / g_em  # mass capacity (Wh/K), mass->air and\n"
        "#                         # mass->outdoor conductances (W/K)\n"
        "#   wall_rc_nodes: 3   # 2R3C: adds surface node (C_surface Wh/K,\n"
        "#                      # g_sa surface->air, g_sm surface->mass, W/K)\n"
        "#   solar_mass_fraction  # [0,1] window solar fed into the RC network\n"
        "#                        # (1.0 = LBNL rule: solar lands on surfaces)\n"
        "#   ERV/HRV mechanical fresh air (default off):\n"
        "#   erv_enabled: true + erv_flow_m3h (m3/h) + erv_sensible_eff\n"
        "#                 # [0,0.95] (default 0.7) + erv_latent_eff\n"
        "#                 # (0 = sensible-only HRV; >0 = enthalpy ERV);\n"
        "#                 # un-recovered share of the fresh air enters the\n"
        "#                 # heat/moisture balance on top of ach leakage\n"
        "#   economizer (P3-9, default off): economizer_enabled: true +\n"
        "#                 # economizer_flow_m3h (m3/h) + economizer_delta_t_k\n"
        "#                 # (default 1.0) = dry-bulb free cooling: bypasses\n"
        "#                 # the core when cooling is demanded and T_out <=\n"
        "#                 # T_zone - delta; erv_fan_power_w (W at reference\n"
        "#                 # flow, default 0 = not modelled) meters + heats\n"
        "# ------------------------------------------------------------------\n"
    ),
    "hvac": (
        "# ------------------------------------------------------------------\n"
        "# hvac: air conditioning (cooling + dehumidification by coil)\n"
        "#   P_rated_w   - rated electrical power (W); capacity = P_rated_w x COP\n"
        "#   auto_size   - true = size capacity from the design-day load\n"
        "#                 (design_T_ext, shr_design 0.6-0.8, safety_factor ~1.2)\n"
        "#   cop_mode    - carnot | constant | linear | table\n"
        "#   eta_II / delta_T_evap / delta_T_cond - Carnot model parameters\n"
        "#   shr_BF      - coil bypass factor [0,1); 0.10-0.20 for a 4-row DX coil;\n"
        "#                 higher = less latent removed by the coil\n"
        "#   cop_soft_cap - true = lift-dependent COP ceiling\n"
        "#                 min(carnot, 5.25-0.16*max(lift-21,0)) replaces the flat\n"
        "#                 4.5 cap (GB 21455-2019 IPLV-calibrated; carnot mode)\n"
        "#   defrost     - off (default) | timed (reverse-cycle events every\n"
        "#                 defrost_interval_min for defrost_duration_min) |\n"
        "#                 on_demand (DOE-2.1E continuous frost factors);\n"
        "#                 heat_pump heating below defrost_threshold_c only\n"
        "#   crankcase_heat_w - compressor-off heater (W, typical 30-80);\n"
        "#                 counted in HVAC electricity and as room heat gain\n"
        "#   datasheet aliases: cooling_capacity_kw (-> Q_cool_nom),\n"
        "#                      cop (-> cop_value), power_w (-> P_rated_w)\n"
        "#   Placeholder canonical keys at their class defaults (e.g.\n"
        "#   Q_cool_nom: 0.0, cop_value: 4.0) are OMITTED from this template:\n"
        "#   add a datasheet alias (or the canonical key) and it applies\n"
        "#   directly -- no placeholder line to delete, no ambiguous double\n"
        "#   spec.  Setting both spellings to the SAME value is also fine.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "deh": (
        "# ------------------------------------------------------------------\n"
        "# deh: dehumidifier (removes moisture from transpiration)\n"
        "#   P_ref_w     - compressor rated electrical power (W); fan metered\n"
        "#                 separately\n"
        "#   smer        - specific moisture extraction (kg water / kWh COMPRESSOR\n"
        "#                 input, fan excluded); realistic 1.5-3.0\n"
        "#   smer_curve  - true: DOE rating-point W_z SMER correction (R33,\n"
        "#                 power law; default false)\n"
        "#   smer_map    - true (default): EnergyPlus Dehumidifier:DX (T,RH)\n"
        "#                 biquadratic capacity+SMER maps (exclusive with\n"
        "#                 smer_curve; auto-disabled if smer_curve=true)\n"
        "#   control     - vfd (variable speed, part-load SMER penalty)\n"
        "#                 | on_off (full-speed cycling, rated SMER)\n"
        "#   auto_size   - true = size capacity from design moisture load\n"
        "#   M_deh_nom   - alternative spec: nominal removal (L/day)\n"
        "#   datasheet aliases: capacity_l_per_day (-> M_deh_nom),\n"
        "#                      power_w (-> P_ref_w)\n"
        "#   Placeholder canonical keys at their class defaults (e.g.\n"
        "#   M_deh_nom: 0.0, P_ref_w: 2233.0) are OMITTED from this template:\n"
        "#   add a datasheet alias (or the canonical key) and it applies\n"
        "#   directly -- no placeholder line to delete, no ambiguous double\n"
        "#   spec.  Setting both spellings to the SAME value is also fine.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "co2": (
        "# ------------------------------------------------------------------\n"
        "# co2: CO2 enrichment device + indoor concentration balance (M1)\n"
        "#   enabled   - true turns ON the CO2 mass-balance state and the\n"
        "#               injector (default false = legacy path, bit-identical)\n"
        "#   setpoint_ppm - enrichment setpoint (ppm); null (default)\n"
        "#               inherits setpoints.co2_ppm (single source of truth)\n"
        "#   band_ppm  - deadband half-width: ON below setpoint-band,\n"
        "#               OFF above setpoint+band (ppm)\n"
        "#   control   - on_off (M1; vfd proportional mode is planned)\n"
        "#   capacity_g_per_h - max injection rate (g/h); ~45 g/h covers a\n"
        "#               mature lettuce canopy at 800 ppm\n"
        "#   inject_in_dark - false (default): no injection in the dark\n"
        "#               period (no photosynthesis = no benefit)\n"
        "#   power_w / tau_s - vaporiser valve power (W) / injection-rate\n"
        "#               first-order lag (s)\n"
        "#   min_on_s / min_off_s - anti-short-cycle times (s)\n"
        "#   co2_initial_ppm - initial indoor ppm (null -> setpoint)\n"
        "#   Outdoor CO2 for the infiltration exchange: envelope.\n"
        "#   outdoor_co2_ppm (default 420). CO2 electricity is metered in\n"
        "#   the load and the E_co2_Wh column; in the 4-key energy\n"
        "#   breakdown it is folded into the misc bucket.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "led": (
        "# ------------------------------------------------------------------\n"
        "# led: lighting\n"
        "#   auto_deduce - true: power_w = ppfd_target * covered_area / efficacy\n"
        "#   ppfd_target - light intensity (umol/m2/s)\n"
        "#   efficacy    - LED efficiency (umol/J)\n"
        "#   covered_area- lit canopy area (m2) — set to YOUR grow area!\n"
        "#   photoperiod_hours / light_start_hour - light schedule\n"
        "# ------------------------------------------------------------------\n"
    ),
    "transpiration": (
        "# ------------------------------------------------------------------\n"
        "# transpiration: crop water-loss model\n"
        "#   method - van_henten (model-coupled, default) | daily (L/day\n"
        "#            whole canopy) | per_plant (count x mL/plant/day) |\n"
        "#            daily_per_period | per_plant_per_period (staged)\n"
        "#   Reference scenario for the direct-set defaults: mature lettuce\n"
        "#     ~1.5 L/m2/day @ 25 plants/m2 (band 0.75-2.0) -> 67.5 L/day on\n"
        "#     a 45 m2 canopy, or 60 mL/plant/day at 25 plants/m2; the staged\n"
        "#     defaults use a 0.5/1.0/2.0 L/m2/day seedling->mature ladder.\n"
        "#   plants_per_m2 - optional density (plants/m2): for per_plant\n"
        "#     methods it derives plant_count = round(plants_per_m2 x\n"
        "#     covered_area) when plant_count is 0 (valid 0-200).\n"
        "#   period_days must sum to setpoints.crop_cycle_days (validated).\n"
        "# ------------------------------------------------------------------\n"
    ),
    "setpoints": (
        "# ------------------------------------------------------------------\n"
        "# setpoints: indoor climate targets\n"
        "#   T_light / T_dark - temperature during light/dark (deg C)\n"
        "#   RH      - relative humidity (%)\n"
        "#   rh_disease_risk_threshold - disease-risk band lower edge (% RH);\n"
        "#             hours at/above it are counted in rh_disease_risk_hours\n"
        "#   co2_ppm - CO2 concentration (ppm); dual semantics: with\n"
        "#             co2.enabled=false (default) it is the fixed growth-\n"
        "#             model ambient; with co2.enabled=true it doubles as\n"
        "#             the enrichment setpoint (co2.setpoint_ppm=null\n"
        "#             inherits this value)\n"
        "#   crop_cycle_days - days from seeding to harvest\n"
        "# ------------------------------------------------------------------\n"
    ),
    "growth": (
        "# ------------------------------------------------------------------\n"
        "# growth: Van Henten crop-growth parameters (SI units; keep defaults)\n"
        "#   c_alpha_beta (-) assimilate->dry-matter conversion (0-1)\n"
        "#   c_resp_d (1/s) dark respiration @25C, Q10=2 response\n"
        "#   c_pl_d (m2/kg) light extinction per unit dry weight\n"
        "#   c_rad_phot (kg/J) radiation-use efficiency\n"
        "#   c_co2_1/2/3 + c_Gamma — photosynthesis T-response / CO2\n"
        "#     compensation point (kg/m3); initial_dry_weight (kg/m2)\n"
        "#     transplant seedling start biomass\n"
        "# c_rad_phot is LETTUCE-CALIBRATED (P0-3R): the default 3.5e-9 kg/J\n"
        "#   anchors modelled yield to the commercial PFAL lettuce band\n"
        "#   30-60 kg fresh/m2/yr (mid-band ~45 at 30 d cycles / 400 umol/m2/s\n"
        "#   / 800 ppm CO2). Basis and cross-checks: vfed/plants/van_henten.py.\n"
        "# Residual uncertainty: single-parameter calibration -- validate\n"
        "#   against YOUR facility's harvest records (adjust growth.c_rad_phot)\n"
        "#   before quoting absolute kwh_per_kg_fresh / cost_per_kg_fresh\n"
        "#   against external data. KPIs stay valid for comparing VFED design\n"
        "#   variants against each other.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "pv": (
        "# ------------------------------------------------------------------\n"
        "# pv: solar array\n"
        "#   area_to_power - m2 per kWp (typical 4.3)\n"
        "#   eta_pv / degradation - panel efficiency / annual loss (fraction)\n"
        "#   C_pv - legacy fallback unit price (default USD-baseline 500/kWp,\n"
        "#          auto-converted by exchange_rate; an explicit value is a\n"
        "#          literal in YOUR currency); used when no pv.capital block\n"
        "#          is given\n"
        "#   capital - use mode 'per_kwp' with rate_per_kwp (currency/kWp):\n"
        "#     e.g. rate_per_kwp: 3500 (RMB) = 3.5 RMB/W (China C&I 2025)\n"
        "# ------------------------------------------------------------------\n"
    ),
    "battery": (
        "# ------------------------------------------------------------------\n"
        "# battery: storage\n"
        "#   c_energy - legacy unit price (default USD-baseline 220/kWh,\n"
        "#              auto-converted by exchange_rate; an explicit value is\n"
        "#              a literal in YOUR currency)\n"
        "#   capital - use mode 'per_kwh' with rate_per_kwh (currency/kWh)\n"
        "#   c_rate, eta_ch/eta_dis, soc_min/soc_max, cycle_life\n"
        "#   allow_grid_charging - true: buy grid power in valley-price hours\n"
        "#       to charge the battery for peak-hour discharge (TOU arbitrage;\n"
        "#       only when peak > valley/(eta_ch*eta_dis)). Default false =\n"
        "#       PV-charging only (legacy dispatch).\n"
        "# ------------------------------------------------------------------\n"
    ),
    "tariff": (
        "# ------------------------------------------------------------------\n"
        "# tariff: grid prices (24 hourly values, project currency/kWh)\n"
        "#   export_price - feed-in / buy-back rate\n"
        "#   R26: omitting hourly_prices/export_price selects the built-in\n"
        "#   USD-baseline defaults (0.10/kWh, export 0.05/kWh) auto-converted\n"
        "#   by exchange_rate; explicit values are literals in YOUR currency.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "space": (
        "# ------------------------------------------------------------------\n"
        "# space: design sweep\n"
        "#   parameter_ranges - {name: [min, max, step]}; empty = single-point\n"
        "#     building: ppfd_target, efficacy, photoperiod_hours, T_light, ...\n"
        "#     energy  : pv_area (or pv_area_m2), battery (or battery_kwh)\n"
        "#   objective - lcoe | kwh_per_kg_fresh | cost_per_kg_fresh\n"
        "# ------------------------------------------------------------------\n"
    ),
    "equipment_power_w": (
        "# ------------------------------------------------------------------\n"
        "# equipment_power_w: constant facility base load (W)\n"
        "# ------------------------------------------------------------------\n"
    ),
    "equipment_capital": (
        "# ------------------------------------------------------------------\n"
        "# capital costs.  mode: direct = total cost;\n"
        "#   per_watt = rate_per_watt x rated W (LED/HVAC/DEH);\n"
        "#   per_kwp  = rate_per_kwp  x rated kWp (PV only);\n"
        "#   per_kwh  = rate_per_kwh  x rated kWh (battery only);\n"
        "# plus cost / depreciation_years as applicable.\n"
        "# NOTE: if ALL capital costs are 0, LCOE covers OPEX only.\n"
        "# ------------------------------------------------------------------\n"
    ),
    "envelope_capital": None,  # same comment already emitted by equipment_capital
    "pump_capital": None,
    "opex": (
        "# ------------------------------------------------------------------\n"
        "# opex: annual operating costs (project currency/yr)\n"
        "#   WARNING: defaults apply silently if this section is omitted --\n"
        "#   labor 30000 + misc 5000 per year (built-in USD-baseline values,\n"
        "#   auto-converted by exchange_rate), typically 72-96% of LCOE's\n"
        "#   numerator. Keep these amounts in the SAME currency as\n"
        "#   tariff/capital/currency below.\n"
        "#   labor_cost_per_year / misc_opex_per_year (currency/yr)\n"
        "#   water_cost_per_m3 (currency/m3), maintenance_pct (fraction of capital)\n"
        "# ------------------------------------------------------------------\n"
    ),
    "interest_rate": ("# interest_rate: discount rate (fraction, e.g. 0.06 = 6%)\n"),
    "currency": (
        "# currency / exchange_rate: monetary unit + project-currency units\n"
        "# per 1 USD (e.g. 7.2 for CNY).  Built-in USD-baseline default prices\n"
        "# (tariff 0.10/kWh, export 0.05/kWh, PV 500/kWp, battery 220/kWh,\n"
        "# opex labor 30000/yr, misc 5000/yr, water 2.0/m3, rate_per_watt\n"
        "# 1.0/W) are converted to YOUR currency with this rate.  Any value\n"
        "# you write explicitly is treated as already being in YOUR currency\n"
        "# and is NEVER converted.  'vfed design fx' shows the built-in\n"
        "# reference rates (set exchange_rate yourself for reproducibility).\n"
    ),
    "exchange_rate": None,
    "pv_area_m2": (
        "# ------------------------------------------------------------------\n"
        "# energy-system sizing (0 = skip PV/battery)\n"
        "#   pv_area_m2  - PV array area (m2)\n"
        "#   battery_kwh - battery capacity (kWh)\n"
        "# ------------------------------------------------------------------\n"
    ),
    "battery_kwh": None,
}


def _strip_placeholder_alias_keys(d: dict) -> dict:
    """user12 T4: drop 'placeholder' canonical sizing keys from the generated
    template.

    In sections that define datasheet aliases (``HARDWARE_ALIASES``: hvac,
    deh), a canonical key left at its dataclass default (``M_deh_nom: 0.0``,
    ``cop_value: 4.0``, ``Q_cool_nom: 0.0``, ``P_rated_w: 3000.0``,
    ``P_ref_w: 2233.0``) is a placeholder, not a spec.  If the user then adds
    the matching datasheet key from the README tutorial (e.g.
    ``capacity_l_per_day: 30``), the two spellings carry DIFFERENT values and
    from_dict rejects the config as Ambiguous -- a trap every cold-start user
    hit.  Omitting the default-equal canonical keys makes the template
    add-key-and-go: any key the user adds is then the ONLY source for that
    quantity.  Real (non-default) values are kept as worked examples.
    """
    import dataclasses

    section_classes = {"hvac": HVACConfig, "deh": DEHConfig}
    for section, cfg_cls in section_classes.items():
        sec = d.get(section)
        if not isinstance(sec, dict):
            continue
        defaults = {
            f.name: f.default
            for f in dataclasses.fields(cfg_cls)
            if f.default is not dataclasses.MISSING
        }
        for canon in set(HARDWARE_ALIASES.get(section, {}).values()):
            if canon in sec and defaults.get(canon, object()) == sec[canon]:
                del sec[canon]
    return d


def _commented_project_yaml(project) -> str:
    """Render *project* as commented YAML for prosumer-friendly editing.

    The YAML data is the canonical ``project.to_dict()`` (schema always in
    sync); comments are inserted only at top-level section boundaries.
    """
    import io
    import yaml
    from dataclasses import asdict

    buf = io.StringIO()
    # P1-7: the editable template must spell the opex section out explicitly
    # (defaults become visible/editable), so build the dict from asdict()
    # minus the internal flags -- NOT from to_dict(), which drops a defaulted
    # opex section so that from_dict re-derives opex_was_defaulted.
    # R26: 'opex_explicit_keys' is internal provenance in the same way.
    d = asdict(project)
    d.pop("opex_was_defaulted", None)
    d.pop("opex_explicit_keys", None)
    # user12 T4: omit placeholder canonical sizing keys (value == dataclass
    # default) in aliased sections so adding a datasheet key cannot collide.
    d = _strip_placeholder_alias_keys(d)
    yaml.safe_dump(d, buf, sort_keys=False, allow_unicode=True)
    lines = buf.getvalue().splitlines()
    out = [_YAML_HEADER.rstrip("\n")]
    emitted = set()
    for line in lines:
        key = line.split(":", 1)[0] if line and line[0] != " " and ":" in line else None
        if key in _YAML_SECTION_COMMENTS and key not in emitted:
            cmt = _YAML_SECTION_COMMENTS[key]
            if cmt is not None:
                out.append(cmt.rstrip("\n"))
            emitted.add(key)
        out.append(line)
    return "\n".join(out) + "\n"


def _cmd_design_new(args):
    preset = preset_609() if args.preset == "609" else preset_default()
    preset.name = args.name
    preset.site.year = args.year if args.year is not None else 2025
    if args.city is not None:
        canonical = lookup_city(args.city)
        if canonical is None:
            print(f"City '{args.city}' not found. Available cities:", file=sys.stderr)
            for c in list_cities():
                print(f"  {c['name']}", file=sys.stderr)
            sys.exit(1)
        preset.site.city = canonical
        coords = city_coords(canonical)
        if coords is not None:
            preset.site.lat, preset.site.lon, preset.site.tz_hours = coords
            print(
                f"Set '{canonical}' -> lat={preset.site.lat:.3f}, "
                f"lon={preset.site.lon:.3f}, tz={preset.site.tz_hours:+.1f} h"
            )
        else:
            print(
                f"[WARN] no pre-downloaded coordinates for '{canonical}'; "
                f"lat/lon may need manual override.",
                file=sys.stderr,
            )
    latlon_given = args.lat is not None or args.lon is not None
    if latlon_given:
        # CRITICAL-1 fix: preset_default/preset_609 hard-code site.city
        # ("Shanghai") so the bundled offline weather file is used on first
        # run.  fetch_weather() gives the city file priority over lat/lon, so
        # leaving city in place silently simulates the preset's city for ANY
        # user-supplied coordinates.  An explicit --lat/--lon must therefore
        # clear city (and conflict with --city).
        if args.city is not None:
            print(
                "[ERROR] --city cannot be combined with --lat/--lon; "
                "use a single location source.",
                file=sys.stderr,
            )
            sys.exit(1)
        if preset.site.city is not None:
            # user12 T3: the warning now explains WHY the city is cleared
            # (explicit coordinates take priority; the lat/lon cache key and
            # the pre-downloaded city file describe different sites, so
            # keeping the city would silently simulate the wrong climate)
            # and HOW the coordinates will be used (cache key + live fetch).
            print(
                f"[WARN] clearing preset city='{preset.site.city}': explicit "
                "--lat/--lon coordinates take priority, and the lat/lon cache "
                "key + Open-Meteo fetch describe a different site than the "
                "pre-downloaded city file, so keeping the city would silently "
                "simulate the city's climate instead of the given coordinates. "
                "The coordinates will be used as the weather cache key "
                "(weather_<lat>_<lon>_<year>_*.csv) and for the live Open-Meteo "
                "fetch on first run. Note tz_hours still uses the preset value "
                f"({preset.site.tz_hours:+.1f} h) unless edited in the YAML.",
                file=sys.stderr,
            )
            preset.site.city = None
    if args.lat is not None:
        preset.site.lat = args.lat
    if args.lon is not None:
        preset.site.lon = args.lon
    if args.year is not None:
        preset.site.year = args.year
    if args.tariff is not None:
        rec = lookup_tariff(args.tariff)
        if rec is None:
            print(f"Tariff region '{args.tariff}' not found. Available:", file=sys.stderr)
            for r in list_regions():
                print(
                    f"  {r['id']:15s}  {str(r.get('currency', '?')):4s}  {r['label']}",
                    file=sys.stderr,
                )
            sys.exit(1)
        preset.tariff = TariffConfig(
            hourly_prices=rec["hourly_prices"], export_price=rec["export_price"]
        )
        print(f"Set tariff '{args.tariff}' ({rec['label']})")
        # user12 T2: a brand-new project has no existing numbers to pollute,
        # so the currency can safely follow the tariff region (unlike the
        # evaluate/sweep override, which must fail fast instead of silently
        # rewriting an existing project's currency).  exchange_rate is left
        # untouched on purpose: no automatic FX lookup is performed (the
        # user sets it for reproducibility), and from_dict's P8-14 soft
        # guard still reminds the user to set it (e.g. 7.2 for RMB).
        # R26: with a rate set, the built-in USD-baseline default prices
        # auto-convert; explicit values in the template stay as written.
        region_cur = rec.get("currency")
        if region_cur:
            preset.currency = region_cur
            print(
                f"Currency set to {region_cur} to match tariff region "
                f"'{args.tariff}' (built-in USD-baseline default prices "
                f"auto-convert once you set exchange_rate; review explicit "
                f"values)."
            )
    out = Path(args.out) if args.out else Path(args.name + ".yaml")
    if out.exists():
        print(f"  (overwriting existing file: {out})", file=sys.stderr)
    with open(out, "w", encoding="utf-8") as f:
        f.write(_commented_project_yaml(preset))
    print(f"Created project '{preset.name}' -> {out}")
    return 0


def _cmd_design_presets(args):
    print("Available presets: default, 609 (Fengxian lettuce PFAL)")


def _cmd_cities(args):
    # user12 P2-4: the list now carries each city's coordinates and UTC
    # offset (the same authoritative values `--city` writes into a new
    # project), so offline site selection is possible without guessing.
    print("Pre-downloaded city weather (2025) with coordinates:")
    print(f"  {'name':15s}  {'lat':>7s}  {'lon':>8s}  tz")
    for c in list_cities():
        coords = city_coords(c["name"])
        if coords is None:
            print(f"  {c['name']:15s}  (no coordinates on file)")
            continue
        lat, lon, tz = coords
        print(f"  {c['name']:15s}  {lat:7.2f}  {lon:8.2f}  UTC{tz:+g}")


def _cmd_tariffs(args):
    print("Available electricity tariff regions (prices in the listed currency):")
    for r in list_regions():
        print(f"  {r['id']:15s}  {str(r.get('currency', '?')):4s}  {r['label']}")


def _cmd_design_fx(args):
    """R26: print the built-in FX reference snapshot (project-currency units
    per 1 USD).  Purely informational -- exchange_rate is always user-set in
    the YAML so runs stay reproducible and offline.  Pure ASCII (GBK safe)."""
    from .design.fx import FX_SNAPSHOT, FX_SNAPSHOT_DATE, FX_SOURCE_NOTE

    print(f"Built-in FX reference snapshot ({FX_SNAPSHOT_DATE})")
    print(f"  {FX_SOURCE_NOTE}")
    print("Set currency + exchange_rate in your project YAML to use one;")
    print("built-in USD-baseline default prices are converted with it")
    print("(values you write explicitly are never converted).")
    print()
    print(f"  {'currency':10s}{'per 1 USD':>12s}")
    for cur in sorted(FX_SNAPSHOT):
        print(f"  {cur:10s}{FX_SNAPSHOT[cur]:>12g}")
    return 0


def _cmd_validate(args):
    """Validate a project YAML without running the simulation."""
    if not Path(args.project).is_file():
        print(
            f"[ERROR E001] project file not found: '{args.project}'. "
            f"Create one with 'vfed design new <name> [--preset 609]'.",
            file=sys.stderr,
        )
        return 1
    try:
        project = DesignProject.load(args.project)
        from .design.sweep import _validate_ranges

        _validate_ranges(project.space.parameter_ranges)
    except Exception as e:
        print(f"[ERROR E001] invalid project config: {e}", file=sys.stderr)
        return 1
    print(
        f"OK: '{args.project}' is a valid VFED project "
        f"({project.name}, timestep {project.space.timestep_s}s, "
        f"objective {project.space.objective})."
    )
    return 0


# P2-2: display labels for the weather provenance carried on the weather
# DataFrame's ``attrs`` (set by weather_bridge.fetch_weather, relayed by
# DesignEngine into SimulationResult.weather_attrs).  "cache" reads better
# as "cache hit" on the console; the other sources pass through verbatim.
_WEATHER_SOURCE_LABELS = {"cache": "cache hit"}


def _print_weather_source(result) -> None:
    """P2-2: one self-evidence line telling the user which weather dataset
    the run actually used -- reproducibility depends on it, and after P1-3b
    the pre-downloaded city file and the lat/lon cache are two different
    provenances that can silently diverge.

    * ``pre-downloaded city file (Shanghai_2025.csv)``
    * ``cache hit (weather_31.230_121.470_2025_t20.000_a180.000_z8.000.csv)``
    * ``live fetch (api.open-meteo.com)``

    Silently skipped when the attrs are absent (caller-supplied weather or
    an older engine) -- no warning, provenance is additive information.
    Pure ASCII normal print style (not a WARNING; nothing is wrong).
    """
    attrs = getattr(result, "weather_attrs", None) or {}
    source = attrs.get("weather_source")
    if not source:
        return
    detail = attrs.get("weather_source_detail", "")
    label = _WEATHER_SOURCE_LABELS.get(source, source)
    if detail:
        print(f"  Weather source  : {label} ({detail})")
    else:
        print(f"  Weather source  : {label}")


def _print_ghi_caveat(provider: str, ghi_scale: float, indent: str = "  ") -> None:
    """P1-2 (backlog #2 / layerD D8): one ``[NOTE]`` line flagging that
    absolute-energy conclusions (PV yield / savings / payback) ride on
    unscaled ERA5 GHI, which runs +15-25% high in eastern China.

    Printed only when BOTH gates hold:

    * *provider* == "open-meteo" (the ERA5 archive -- the biased source);
    * *ghi_scale* == 1.0 (no bias correction applied).

    A NASA POWER run or any non-1.0 scale means the user already took the
    remedy, so nothing prints.  Callers gate on PV presence themselves --
    without PV the results barely depend on GHI and the line would be noise.
    Same style precedent as the sweep's incremental-economics [NOTE]
    (report-only, never alters results).  Wording is shared by evaluate and
    sweep; keep the two call sites in sync like _CAPITAL_ZERO_WARNING.
    """
    if provider != "open-meteo" or abs(float(ghi_scale) - 1.0) > 1e-12:
        return
    print(
        f"{indent}[NOTE] unscaled ERA5 GHI runs +15-25% high in E-China "
        "(README 'Weather data'): absolute PV yield/savings/payback may be "
        "optimistic; re-run with --ghi-scale 0.80-0.87 or --provider "
        "nasa-power for absolute claims (relative sweep rankings unaffected)."
    )


def _resolve_tariff_arg(value, project_currency=None):
    """T7 (P2-3): resolve ``--tariff {NAME|PATH}`` to a TariffConfig.

    * ``NAME``  - a tariff-db region id (as listed by ``vfed design tariffs``);
      resolved through ``pvbes.tariff_db.lookup_tariff``.
    * ``PATH``  - an existing YAML file with a top-level ``tariff:`` section;
      parsed through ``DesignProject.from_dict`` so the validation (24 hourly
      values, legacy peak/normal/valley form) is exactly the project schema's.
      A user-supplied file is assumed to be priced in the project's own
      currency (no currency check -- user12 T2).
    * anything else -> fail fast (SystemExit 1, pure ASCII E001 message).

    Currency consistency (user12 T2): when *value* is a tariff-db region and
    *project_currency* is given, a region priced in a different currency is
    rejected with E001 (exit 1) instead of silently producing a mislabelled
    LCOE (e.g. RMB prices under a ``currency: USD`` project).  Two fixes are
    offered in the message: change the project currency or pick a matching
    region.  No automatic conversion, no automatic currency rewrite -- the
    built-in opex/capital defaults are USD-scale and must not be silently
    polluted either.

    Returns ``None`` when *value* is None (default: no override, zero
    behaviour change).
    """
    if value is None:
        return None
    rec = lookup_tariff(value)
    if rec is not None:
        region_cur = rec.get("currency")
        if project_currency and region_cur and region_cur != project_currency:
            print(
                f"[ERROR E001] --tariff '{value}' is priced in {region_cur} but "
                f"the project currency is {project_currency}. Fix one of the two: "
                f"edit the project YAML 'currency:' (then re-check opex/capital "
                f"prices and exchange_rate yourself), or pick a "
                f"{project_currency}-priced region "
                f"(run 'vfed design tariffs' to list each region's currency).",
                file=sys.stderr,
            )
            sys.exit(1)
        return TariffConfig(
            hourly_prices=list(rec["hourly_prices"]), export_price=float(rec["export_price"])
        )
    path = Path(value)
    if path.is_file():
        import yaml

        try:
            with open(path, "r", encoding="utf-8") as f:
                doc = yaml.safe_load(f)
        except Exception as e:  # noqa: BLE001
            print(
                f"[ERROR E001] --tariff file '{value}' is not readable YAML: {e}",
                file=sys.stderr,
            )
            sys.exit(1)
        section = doc.get("tariff") if isinstance(doc, dict) else None
        if not isinstance(section, dict):
            print(
                f"[ERROR E001] --tariff file '{value}' has no top-level "
                f"'tariff:' section (expected a mapping).",
                file=sys.stderr,
            )
            sys.exit(1)
        try:
            # Route the section through the project schema so --tariff file
            # validation is identical to a project YAML's tariff: block.
            # The intentional partial dict ("tariff" only) trips from_dict's
            # soft missing-name/site warnings, which are meaningless here --
            # suppress just those for this extraction.
            import warnings

            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=UserWarning)
                return DesignProject.from_dict({"tariff": section}).tariff
        except Exception as e:  # noqa: BLE001
            print(
                f"[ERROR E001] invalid tariff section in '{value}': {e}",
                file=sys.stderr,
            )
            sys.exit(1)
    print(
        f"[ERROR E001] --tariff '{value}' is neither a tariff-db region name "
        f"(run 'vfed design tariffs' to list) nor an existing YAML file.",
        file=sys.stderr,
    )
    sys.exit(1)


def _resolve_weather_overrides(args):
    """Round 22: resolve ``--provider`` / ``--ghi-scale`` into VALIDATED
    override values (None = flag not given = the YAML value wins, same
    semantics as ``--tariff``).  Exits with ``[ERROR E001]`` on an invalid
    value; returns ``(provider, ghi_scale)`` otherwise."""
    provider = getattr(args, "provider", None)
    ghi_scale = getattr(args, "ghi_scale", None)
    try:
        if provider is not None:
            provider = validate_weather_provider(provider, where="--provider")
        if ghi_scale is not None:
            ghi_scale = validate_ghi_scale(ghi_scale, where="--ghi-scale")
    except ValueError as e:
        print(f"[ERROR E001] {e}", file=sys.stderr)
        sys.exit(1)
    return provider, ghi_scale


def _cmd_evaluate(args):
    """Evaluate a single design — building simulation only (no sweep)."""
    import numpy as np

    if not Path(args.project).is_file():
        print(
            f"[ERROR E001] project file not found: '{args.project}'. "
            f"Create one with 'vfed design new <name> [--preset 609]'.",
            file=sys.stderr,
        )
        return 1
    try:
        project = DesignProject.load(args.project, curves=getattr(args, "curves", None))
    except Exception as e:
        print(f"[ERROR E001] invalid project config: {e}", file=sys.stderr)
        return 1
    # T7 (P2-3): optional --tariff override (db region name or YAML file).
    # Resolved AFTER the project load so config errors keep priority; the
    # override is additive -- None (default) leaves project.tariff untouched.
    # user12 T2: the project currency is passed so a db region priced in a
    # different currency fails fast here (E001) instead of mislabelling LCOE.
    tariff_override = _resolve_tariff_arg(args.tariff, project_currency=project.currency)
    if tariff_override is not None:
        project.tariff = tariff_override
    # Round 22: --provider / --ghi-scale one-off overrides (CLI wins over
    # the YAML when given, additive no-op otherwise).
    provider_override, ghi_scale_override = _resolve_weather_overrides(args)
    if provider_override is not None:
        project.site.weather_provider = provider_override
    if ghi_scale_override is not None:
        project.site.ghi_scale = ghi_scale_override
    engine = DesignEngine(cache_dir=args.cache)
    # user12 P2-1: "Resolving" is accurate for every outcome -- the engine
    # may hit the pre-downloaded city file or the weather cache (no network)
    # or fall through to a live Open-Meteo fetch; "Fetching" suggested the
    # network is always touched.
    print(
        f"Resolving weather for ({project.site.lat:.1f}, {project.site.lon:.1f}) "
        f"year {project.site.year} (cache: '{args.cache}')...",
        file=sys.stderr,
    )
    try:
        result = engine.run(project)
    except WeatherFetchError as e:
        print(f"[ERROR E003] {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[ERROR E101] building simulation failed: {e}", file=sys.stderr)
        return 1
    summary = result.summary
    annual_load = result.get("load", np.zeros(1)).sum()
    if annual_load <= 0:
        print(
            "[ERROR E103] load profile is empty or zero "
            "(check LED power / equipment_power_w / setpoints)",
            file=sys.stderr,
        )
        return 1
    # T2 (P2-3): unified Project line = YAML file basename + internal name.
    # The internal name alone confused multi-variant comparisons (every file
    # generated from the same preset shares it); the filename is what the
    # user typed.  evaluate and sweep now print the identical format.
    print(f"Project: {Path(args.project).name} (name: {project.name})")
    # P2-2: which weather dataset fed this run (city file / cache / live).
    _print_weather_source(result)
    print(f"  Annual load      = {annual_load:.0f} kWh/yr")
    print(f"  Biomass (dry)    = {result.get('biomass_kg', 0):.1f} kg")
    print(f"  kWh/kg (dry)     = {result.get('kwh_per_kg', 0):.1f}")
    print(f"  kWh/kg (fresh)   = {result.get('kwh_per_kg_fresh', 0):.1f}")
    # Humidity / moisture-control summary — RH control and water use are
    # first-order concerns for prosumers growing leafy greens.
    water_m3 = summary.get("annual_water_m3")
    if water_m3 is not None:
        print(f"  Annual water     = {water_m3:.2f} m3/yr")
    # user12 T6: RH compliance as a first-class console KPI (it used to live
    # only in summary.csv).  Normal print style, not a warning -- it is a
    # design metric like the annual load.  Silently skipped when the engine
    # did not report the keys (stub results / caller-supplied weather).
    rh_exceed_h = summary.get("rh_exceed_hours")
    if summary.get("rh_setpoint_pct") is not None and rh_exceed_h is not None:
        print(
            f"  RH compliance    = {(1.0 - summary.get('rh_exceed_pct', 0.0)) * 100:.1f}% "
            f"hours within setpoint (exceed {int(rh_exceed_h)} h, "
            f"p95 {summary.get('rh_p95_pct', 0.0):.2f}%, "
            f"max {summary.get('rh_max_pct', 0.0):.2f}%, "
            f"setpoint {summary.get('rh_setpoint_pct', 0.0):g}%)"
        )
    mc = summary.get("moisture_clamp_stats")
    if mc:
        print(
            f"  RH clamp events  = {mc.get('sat_clip_events', 0)} saturation / "
            f"{mc.get('floor_clip_events', 0)} floor "
            f"({mc.get('sat_clip_water_kg', 0):.1f}/{mc.get('floor_clip_water_kg', 0):.1f} kg water)"
        )
    dh = summary.get("dehumidifier_performance")
    if dh:
        print(
            f"  DEH utilization  = {dh.get('deh_utilization', 1.0) * 100:.0f}% "
            f"(removal-limited {dh.get('removal_limited_events', 0)} events, "
            f"{dh.get('removal_limited_water_kg', 0):.1f} kg water)"
        )
        print(
            f"  Dehumidified     = {dh.get('deh_actual_dehum_kg', 0):.1f} kg (DEH) + "
            f"{dh.get('hvac_actual_dehum_kg', 0):.1f} kg (HVAC coil) per yr"
        )
    # P1-1: effective-SMER self-evidence — how much of the rated kg/kWh the
    # chosen control strategy actually delivers (VFD part-load penalty vs
    # full-speed cycling).  Skipped when the DEH never ran.
    sm = summary.get("deh_smer")
    if sm and sm.get("effective_smer_kg_per_kwh") is not None:
        # R34/W2-C: name the active air-side correction, if any (all-off
        # default keeps the console line byte-identical to pre-R34).
        _sm_tag = ""
        if sm.get("smer_map"):
            _sm_tag = ", E+ (T,RH) map"
        elif sm.get("smer_curve"):
            _sm_tag = ", W_z power law"
        print(
            f"  DEH eff. SMER    = {sm['effective_smer_kg_per_kwh']:.2f} kg/kWh "
            f"(rated {sm.get('rated_smer_kg_per_kwh', 0.0):.2f}, "
            f"mode {sm.get('control_mode', 'vfd')}{_sm_tag})"
        )
    # R34: HVAC additive upgrades self-evidence -- one line, only when an
    # upgrade is actually active (all-off defaults print nothing, so the
    # default console output is unchanged).
    hu = summary.get("hvac_upgrades")
    if hu:
        _hu_parts = []
        if hu.get("cop_soft_cap"):
            _hu_parts.append("COP soft cap on")
        if hu.get("defrost") not in (None, "off"):
            _hu_parts.append(
                f"defrost {hu['defrost']} "
                f"({int(hu.get('defrost_events', 0))} events, "
                f"{hu.get('defrost_energy_kwh', 0.0):.2f} kWh)"
            )
        if (hu.get("crankcase_energy_kwh") or 0.0) > 0.0:
            _hu_parts.append(f"crankcase {hu['crankcase_energy_kwh']:.2f} kWh")
        if _hu_parts:
            print("  HVAC upgrades    = " + "; ".join(_hu_parts))
    # R34/W3-E: ERV heat-recovery self-evidence -- one line, only when the
    # mechanical fresh air is actually enabled (default off prints nothing,
    # so the default console output is unchanged).
    _erv = summary.get("erv")
    if _erv:
        # P3-9: recovery keys only exist on the ERV/HRV path; a standalone
        # economizer dict carries only the free-cooling keys.
        if "annual_recovered_sensible_kwh" in _erv:
            _erv_kind = "ERV" if _erv.get("latent_eff", 0.0) > 0.0 else "HRV"
            print(
                f"  {_erv_kind} recovery    = "
                f"{_erv.get('annual_recovered_sensible_kwh', 0.0):.1f} kWh sens + "
                f"{_erv.get('annual_recovered_latent_kwh', 0.0):.1f} kWh latent "
                f"(flow {_erv.get('flow_m3h', 0.0):.0f} m3/h, eps_s "
                f"{_erv.get('sensible_eff', 0.0):.2f}, eps_l "
                f"{_erv.get('latent_eff', 0.0):.2f})"
            )
        if "annual_free_cooling_kwh" in _erv:
            print(
                f"  Economizer        = "
                f"{_erv.get('annual_free_cooling_kwh', 0.0):.1f} kWh free cooling "
                f"({_erv.get('economizer_hours', 0.0):.0f} h, flow "
                f"{_erv.get('economizer_flow_m3h', 0.0):.0f} m3/h, dT "
                f"{_erv.get('economizer_delta_t_k', 0.0):.1f} K)"
            )
        if _erv.get("annual_fan_kwh", 0.0) > 0.0:
            print(
                f"  Vent fan          = "
                f"{_erv.get('annual_fan_kwh', 0.0):.1f} kWh "
                f"({_erv.get('fan_power_w', 0.0):.0f} W at reference flow)"
            )
    # P0-4: full-load diagnostics — a device pinned at rated output hour
    # after hour usually means a setpoint the room cannot physically reach
    # (same reporting style as the capital = 0 warning below).
    for _warn in full_load_warnings(summary):
        print(f"  [WARNING] {_warn}")
    if summary.get("lcoe") is not None:
        print(
            f"  LCOE             = {summary['lcoe']:.4f} {getattr(project, 'currency', 'USD')}/kWh"
        )
        # R26: when the project currency is not 1:1 USD, show the USD
        # equivalent of the headline LCOE so cross-site comparisons stay
        # honest (defaults were converted, so the LCOE is in the project
        # currency).  Pure ASCII; skipped for USD / rate 1.0 (zero drift).
        _fx = getattr(project, "exchange_rate", 1.0)
        if abs(_fx - 1.0) > 1e-12:
            print(
                f"  USD equivalent   = LCOE {summary['lcoe'] / _fx:.4f} USD/kWh "
                f"(at 1 USD = {_fx:g} {getattr(project, 'currency', 'USD')})"
            )
    capital_total = summary.get("capital_total")
    if capital_total is not None:
        print(f"  Capital total    = {capital_total:.0f} {getattr(project, 'currency', 'USD')}")
        if capital_total <= 0:
            # P0-5: text lives in _CAPITAL_ZERO_WARNING so sweep prints the
            # identical caveat (word-for-word parity between the two paths).
            print(f"  {_CAPITAL_ZERO_WARNING}")
        else:
            # P0-1: unit-price self-check lines (capital / rating per component)
            _print_capital_unit_check(project, getattr(project, "currency", "USD"))
    # P1-7: OPEX transparency -- show the annual OPEX share next to LCOE /
    # capital (the default presets are 72-96% OPEX-dominated).  Additive
    # line only: existing evaluate output lines are pinned by tests (P0-5).
    if summary.get("annual_om_pct_of_cost") is not None:
        _cur = getattr(project, "currency", "USD")
        print(
            f"  OPEX share       = {summary['annual_om_pct_of_cost'] * 100:.1f}% of annual "
            f"cost (annual_om = {summary.get('annual_om', 0):.0f} {_cur}/yr: "
            f"labor {summary.get('opex_labor_per_year', 0):.0f} + misc "
            f"{summary.get('opex_misc_per_year', 0):.0f} + water/maintenance)"
        )
    if project.pv_area_m2 <= 0 and project.battery_kwh <= 0:
        print("  Energy system    = disabled (pv_area_m2=0, battery_kwh=0)")
        # P0-2: self-evidence that electricity IS priced when the energy
        # system is disabled (full load = grid import, cost = load x tariff).
        grid_cost = summary.get("annual_grid_cost_net")
        if grid_cost is not None:
            currency = getattr(project, "currency", "USD")
            print(
                f"  Grid cost (no PV/battery) = {grid_cost:.2f} {currency}/yr "
                f"@ tariff (grid_import_kwh x hourly_prices)"
            )
    pv_gen = summary.get("pv_generation_kwh", 0)
    if pv_gen > 0:
        print(f"  PV generation    = {pv_gen:.0f} kWh/yr")
        print(f"  Grid import      = {summary.get('grid_import_kwh', 0):.0f} kWh/yr")
        print(f"  Grid export      = {summary.get('grid_export_kwh', 0):.0f} kWh/yr")
        # P1-2 (backlog #2 / layerD D8): annual GHI is the absolute-scale
        # anchor behind the PV numbers above -- print it with the effective
        # provider/scale (CLI overrides already folded into project.site at
        # this point), then the bias caveat when both gates hold.  Report-
        # only; no behaviour change.
        _ghi = summary.get("annual_ghi_kwh_m2")
        if _ghi is not None:
            print(
                f"  Annual GHI        = {_ghi:.1f} kWh/m2/yr "
                f"(provider {project.site.weather_provider}, "
                f"ghi_scale {project.site.ghi_scale:g})"
            )
            _print_ghi_caveat(project.site.weather_provider, project.site.ghi_scale, "  ")
    if args.export:
        export_dir = Path(args.export)
        export_dir.mkdir(parents=True, exist_ok=True)
        result.save_summary_csv(str(export_dir / "summary.csv"))
        result.save_timeseries_csv(str(export_dir / "timeseries.csv"))
        result.save_monthly_csv(str(export_dir / "monthly.csv"))
        print(f"  Exported        -> {export_dir}/ (summary.csv, timeseries.csv, monthly.csv)")
    return 0


def _cmd_sweep(args):
    """Run design sweep (single-point if parameter_ranges is empty)."""
    if not Path(args.project).is_file():
        print(
            f"[ERROR E001] project file not found: '{args.project}'. "
            f"Create one with 'vfed design new <name> [--preset 609]'.",
            file=sys.stderr,
        )
        return 1
    # C1: --curves overlays. agent_evaluate re-loads the project from
    # its PATH internally, so the merged view is materialised once as a
    # temp YAML and substituted for args.project (the merged dict walks
    # the identical from_dict validation path; in-YAML 'curves' refs
    # apply first, CLI --curves entries win on conflict, same order
    # rule as from_dict).  The temp file is unlinked at exit.
    if getattr(args, "curves", None):
        import atexit as _atexit
        import os as _os
        import tempfile as _tempfile

        import yaml as _yaml

        try:
            with open(args.project, "r", encoding="utf-8") as _f:
                _raw = _yaml.safe_load(_f)
            _inline = _raw.get("curves") or []
            _merged = DesignProject._apply_curve_overlays(
                _raw, list(_inline) + list(args.curves)
            )
            _merged.pop("curves", None)
            _fd, _tmp = _tempfile.mkstemp(suffix=".yaml", prefix="vfed_sweep_")
            _os.close(_fd)
            with open(_tmp, "w", encoding="utf-8") as _f:
                _yaml.safe_dump(_merged, _f, allow_unicode=True)
        except Exception as e:
            print(f"[ERROR E001] curve overlay failed: {e}", file=sys.stderr)
            return 1
        _atexit.register(lambda _p=_tmp: Path(_p).unlink(missing_ok=True))
        args.project = _tmp
    # T7 (P2-3): optional --tariff override, fail fast BEFORE any simulation
    # work.  The kwarg is passed only when set -- agent_evaluate's default
    # (tariff=None) keeps the sweep numerical behaviour bitwise unchanged.
    # user12 T2: the currency check needs the project's currency, which
    # agent_evaluate loads internally -- so when --tariff is given, load the
    # config here first (same E001 path agent_evaluate would take on a bad
    # config; a valid load costs milliseconds and no simulation).
    project_currency = None
    if args.tariff is not None:
        try:
            project_currency = DesignProject.load(args.project).currency
        except Exception as e:
            print(f"[ERROR E001] invalid project config: {e}", file=sys.stderr)
            return 1
    tariff_override = _resolve_tariff_arg(args.tariff, project_currency=project_currency)
    # Round 22: --provider / --ghi-scale one-off overrides (validated before
    # any simulation work; passed as kwargs only when set — agent_evaluate's
    # None defaults keep the sweep behaviour bitwise unchanged).
    provider_override, ghi_scale_override = _resolve_weather_overrides(args)
    print(
        f"Loading '{args.project}', fetching weather if needed " f"(cache: '{args.cache}')...",
        file=sys.stderr,
    )
    override_kwargs = {}
    if tariff_override is not None:
        override_kwargs["tariff"] = tariff_override
    if provider_override is not None:
        override_kwargs["provider"] = provider_override
    if ghi_scale_override is not None:
        override_kwargs["ghi_scale"] = ghi_scale_override
    res = agent_evaluate(args.project, cache_dir=args.cache, **override_kwargs)
    if not res["success"]:
        print(f"[ERROR {res.get('error_code', '?')}] {res['message']}", file=sys.stderr)
        return 1

    project = res.get("project", "unnamed")
    currency = res.get("currency", "USD")
    exchange_rate = res.get("exchange_rate", 1.0)
    cur_label = currency
    if currency != "USD" and abs(exchange_rate - 1.0) > 1e-6:
        cur_label = f"{currency} (1 USD = {exchange_rate:.1f} {currency})"

    # T2 (P2-3): same unified Project line as evaluate (file basename + the
    # internal name that agent_evaluate reports in res["project"]).
    print(f"Project: {Path(args.project).name} (name: {project})  |  Currency: {cur_label}")

    best = res["best"]
    if best is None:
        print("  No results produced.")
        return 1

    results = res["results"]
    if results is None:
        # single-point evaluation (no parameter_ranges in project)
        dm = res.get("dry_matter_fraction", 0.05)
        print(f"  kWh/kg (fresh, {dm * 100:.0f}% DM) = {best.get('kwh_per_kg_fresh', 0):.1f}")
        print(f"  Annual load             = {best.get('annual_load_kwh', 0):.0f} kWh/yr")
        print(f"  Biomass (dry)           = {best.get('biomass_kg', 0):.1f} kg")
        # P0-5: surface the economics that used to be CSV-only on this path —
        # LCOE, annual OPEX and the capital = 0 caveat (same wording as the
        # evaluate branch).  Single-point users previously got none of them.
        lcoe = best.get("lcoe")
        if lcoe is not None:
            print(f"  LCOE                    = {lcoe:.4f} {currency}/kWh")
        annual_om = best.get("annual_om")
        if annual_om is not None:
            print(f"  annual_om               = {annual_om:.0f} {currency}/yr")
        capital_total = best.get("capital_total")
        if capital_total is not None:
            print(f"  Capital total           = {capital_total:.0f} {currency}")
            if capital_total <= 0:
                print(f"  {_CAPITAL_ZERO_WARNING}")
        # P0-1: PV / battery unit-price self-check.  PV area and battery kWh
        # are config-fixed (not swept here), so a re-loaded project gives the
        # same ratings the sweep priced against.
        _sp = DesignProject.load(args.project)
        from .design.sweep import _total_capital as _tc

        _sp_cap = _tc(_sp, float(_sp.pv_area_m2), float(_sp.battery_kwh))
        _sp_kwp = float(_sp.pv_area_m2) / _sp.pv.area_to_power
        _sp_extra = f" ({_sp_cap['PV'] / _sp_kwp / 1000:.2f} {currency}/Wp)" if _sp_kwp > 0 else ""
        _print_unit_price(
            "  ", "PV unit cost", _sp_cap["PV"], _sp_kwp, "kWp", currency, extra=_sp_extra
        )
        _print_unit_price(
            "  ", "Battery unit", _sp_cap["Battery"], float(_sp.battery_kwh), "kWh", currency
        )
        # P1-2: same GHI absolute-scale caveat as the evaluate path -- a
        # single-point run with PV enabled sells the same absolute-energy
        # conclusions a full sweep's best row does.
        if float(_sp.pv_area_m2) > 0:
            _sp_prov = provider_override or _sp.site.weather_provider
            _sp_scale = ghi_scale_override if ghi_scale_override is not None else _sp.site.ghi_scale
            _print_ghi_caveat(_sp_prov, _sp_scale, "  ")
        if args.out:
            import pandas as pd

            return _write_results_csv(pd.DataFrame([best]), args.out)
        return 0

    # full sweep — user-defined objective
    objective = res.get("objective", "lcoe")
    obj_labels = {
        "lcoe": "LCOE",
        "kwh_per_kg_fresh": "kWh/kg (fresh)",
        "cost_per_kg_fresh": "Cost/kg (fresh)",
    }
    obj_label = obj_labels.get(objective, objective)
    n_configs = len(results)
    print(f"  Configs enumerated = {n_configs}")
    print(f"\n  Best design (min {obj_label}):")

    lcoe = best.get("lcoe", float("inf"))
    cpk = best.get("cost_per_kg_fresh", float("inf"))
    print(f"    LCOE                    = {lcoe:.4f} {currency}/kWh")
    print(f"    Cost/kg (fresh)        = {cpk:.4f} {currency}/kg")
    print(f"    kWh/kg (fresh)          = {best.get('kwh_per_kg_fresh', 0):.1f}")

    # capital breakdown
    ct = best.get("capital_total", 0)
    if ct > 0:
        print(f"    Total capital           = {ct:.0f} {currency}")
        # P0-1: PV / battery unit-price self-check for the best design.  The
        # row carries capital_pv / pv_area / capital_battery / battery_kwh;
        # area_to_power comes from the project config (not a sweepable param).
        _bp = DesignProject.load(args.project)
        _bp_kwp = float(best.get("pv_area", 0.0)) / _bp.pv.area_to_power
        _bp_cap_pv = float(best.get("capital_pv", 0.0))
        _bp_extra = f" ({_bp_cap_pv / _bp_kwp / 1000:.2f} {currency}/Wp)" if _bp_kwp > 0 else ""
        _print_unit_price(
            "    ", "PV unit cost", _bp_cap_pv, _bp_kwp, "kWp", currency, extra=_bp_extra
        )
        _print_unit_price(
            "    ",
            "Battery unit",
            float(best.get("capital_battery", 0.0)),
            float(best.get("battery_kwh", 0.0)),
            "kWh",
            currency,
        )
    else:
        # P0-5: the same capital = 0 caveat the evaluate path prints — a
        # sweep-only user previously never saw it and could mistake an
        # OPEX-only "LCOE" for a full facility cost.
        print(f"    {_CAPITAL_ZERO_WARNING}")

    # swept parameter values
    for key, val in best.items():
        if key in (
            "lcoe",
            "cost_per_kg_fresh",
            "kwh_per_kg_fresh",
            "annual_load_kwh",
            "biomass_kg",
            "annual_pv_generation",
            "annual_grid_import",
            "annual_grid_export",
            "battery_cycles",
            "peak_power_kwp",
            "capital_total",
            "annual_capital",
            "annual_om",
            "annual_grid_cost",
            "capital_led",
            "capital_hvac",
            "capital_deh",
            "capital_pv",
            "capital_battery",
            "capital_equipment",
            "capital_envelope",
            # P1-2 investment metrics (printed in the block above)
            "grid_independence_pct",
            "pv_self_consumption_rate",
            "annual_savings",
            "payback_period",
            "delta_capital",
            "delta_annual_savings",
            "npv_25yr",
            "irr_pct",
        ):
            continue
        elif key == "pv_area":
            print(f"    pv_area                 = {val:.1f} m2")
        elif key == "battery_kwh":
            # user12 P2-6: print the CSV column name (battery_kwh), not the
            # prose "battery", so console and results.csv use one vocabulary.
            print(f"    battery_kwh             = {val:.1f} kWh")
        else:
            print(f"    {key:24s} = {val}")

    # P1-2 / F1 (round 21): investment metrics on the best row.
    # * annual_savings -- bill savings vs the all-grid baseline (excl. O&M).
    # * payback_period -- F1: (PV+battery capital vs the no-PV/no-battery
    #   baseline) / annual_savings (project capital config, not the legacy
    #   hidden C_pv / c_energy unit prices).
    # * delta_* / npv_25yr / irr_pct -- incremental (corrected) economics vs
    #   the no-PV/no-battery baseline; assumptions printed below.
    import math

    _sav = best.get("annual_savings")
    _pb = best.get("payback_period")
    if _sav is not None:
        print(
            f"    annual_savings          = {_sav:.0f} {currency}/yr "
            "(bill savings vs all-grid baseline, excl O&M)"
        )
    if _pb is not None:
        _pb_s = "inf" if math.isinf(_pb) else f"{_pb:.1f}"
        print(f"    payback_period          = {_pb_s} yr (delta capital / annual_savings)")
    _dc = best.get("delta_capital")
    _ds = best.get("delta_annual_savings")
    _npv = best.get("npv_25yr")
    _irr = best.get("irr_pct")
    if _dc is not None:
        print(
            "    [NOTE] npv/irr vs no-PV/battery baseline: 25-yr horizon, "
            "constant tariff, mid-life PV output, battery replaced at its "
            "cycle-life year, discount = interest_rate"
        )
        print(f"    delta_capital           = {_dc:.0f} {currency} (PV + battery capital)")
        print(
            f"    delta_annual_savings    = {_ds:.0f} {currency}/yr "
            "(baseline grid bill - net grid bill - O&M on delta capital)"
        )
        if _ds is not None and _ds > 0:
            print(f"    payback (net of O&M)    = {_dc / _ds:.1f} yr")
        else:
            print("    payback (net of O&M)    = inf (delta_annual_savings <= 0)")
        if _npv is not None and _npv == _npv:  # NaN-safe (NaN != NaN)
            print(f"    npv_25yr                = {_npv:.0f} {currency}")
        else:
            print("    npv_25yr                = n/a (undefined incremental cash flow)")
        if _irr is not None and _irr == _irr:
            print(f"    irr_pct                 = {_irr:.1f} %")
        else:
            print(
                "    irr_pct                 = n/a (no IRR: incremental cash flow never pays back)"
            )

    # P0-5: a best design pinned at a scan-range edge usually means the true
    # optimum lies outside the scanned grid (example_lcoe_full: battery = 40
    # kWh caps its own [0, 40] range).  Report-only; never alters results.
    _print_boundary_hints(best, results, "    ")

    print(f"    annual_load_kwh         = {best.get('annual_load_kwh', 0):.0f} kWh/yr")
    print(f"    biomass_kg (dry)        = {best.get('biomass_kg', 0):.1f} kg")
    print(f"    annual_capital          = {best.get('annual_capital', 0):.0f} {currency}/yr")
    # P0-5: annual OPEX is 72-96% of LCOE's numerator — print it next to the
    # annualised capital so the best row is self-evidencing (was CSV-only).
    print(f"    annual_om               = {best.get('annual_om', 0):.0f} {currency}/yr")
    print(f"    annual_grid_cost        = {best.get('annual_grid_cost', 0):.0f} {currency}/yr")
    if "annual_pv_generation" in best:
        print(f"    annual_pv_generation    = {best.get('annual_pv_generation', 0):.0f} kWh/yr")
    if "annual_grid_import" in best:
        print(f"    annual_grid_import      = {best.get('annual_grid_import', 0):.0f} kWh/yr")
    # P1-2 (backlog #2 / layerD D8): when the best design actually carries
    # PV, its absolute yield/savings/payback ride on the GHI scale -- flag
    # unscaled ERA5 with the same [NOTE] the evaluate path prints (wording
    # shared via _print_ghi_caveat).  The CLI --provider/--ghi-scale
    # overrides were consumed by agent_evaluate as kwargs, so they are
    # re-applied on top of the YAML here for the gate check.
    if float(best.get("pv_area", 0.0)) > 0:
        _gp = DesignProject.load(args.project)
        _gp_prov = provider_override or _gp.site.weather_provider
        _gp_scale = ghi_scale_override if ghi_scale_override is not None else _gp.site.ghi_scale
        _print_ghi_caveat(_gp_prov, _gp_scale, "    ")

    if args.out:
        return _write_results_csv(results, args.out)
    return 0


def _parse_grid_value(key: str, spec: str) -> list:
    """Parse one ``--grid`` SPEC into a list of floats.

    Accepted forms (same semantics as sweep parameter_ranges):
      ``min:max:step`` -- inclusive arithmetic scan (``0:6:2`` -> [0, 2, 4, 6]);
      ``v1,v2,...``    -- explicit list (``100,200`` -> [100.0, 200.0]);
      ``v``            -- single value (``250`` -> [250.0]).
    """
    spec = spec.strip()
    if ":" in spec:
        parts = spec.split(":")
        if len(parts) != 3:
            raise ValueError(f"grid['{key}']: range spec '{spec}' must be 'min:max:step'")
        try:
            lo, hi, step = (float(p) for p in parts)
        except ValueError:
            raise ValueError(f"grid['{key}']: range spec '{spec}' must be 'min:max:step'")
        if step <= 0:
            raise ValueError(f"grid['{key}']: step must be > 0 (got {step})")
        if hi < lo:
            raise ValueError(f"grid['{key}']: max must be >= min (got {lo} > {hi})")
        vals = []
        v = lo
        eps = step * 1e-9
        while v <= hi + eps:
            vals.append(round(v, 10))
            v += step
        return vals
    if "," in spec:
        try:
            return [float(p) for p in spec.split(",")]
        except ValueError:
            raise ValueError(f"grid['{key}']: list spec '{spec}' must be comma-separated numbers")
    try:
        return [float(spec)]
    except ValueError:
        raise ValueError(f"grid['{key}']: cannot parse '{spec}' as a number")


def _cmd_optimize(args):
    """Co-optimize building parameters and PV/battery sizing (Python API: vfed.design.optimize)."""
    if not Path(args.project).is_file():
        print(
            f"[ERROR E001] project file not found: '{args.project}'. "
            f"Create one with 'vfed design new <name> [--preset 609]'.",
            file=sys.stderr,
        )
        return 1
    try:
        project = DesignProject.load(args.project, curves=getattr(args, "curves", None))
    except Exception as e:
        print(f"[ERROR E001] invalid project config: {e}", file=sys.stderr)
        return 1

    from .design.project import PARAM_PATH_MAP, PARAM_TOPLEVEL_MAP
    from .design.optimize import optimize as _optimize

    flat_keys = set(PARAM_PATH_MAP) | set(PARAM_TOPLEVEL_MAP)
    reserved = {"schema", "zones", "policies", "policy"}

    grid = {}
    for item in args.grid or []:
        key, eq, spec = item.partition("=")
        key = key.strip()
        if not eq or not key:
            print(f"[ERROR E001] --grid expects KEY=SPEC (got '{item}').", file=sys.stderr)
            return 1
        if key in reserved:
            print(
                f"[ERROR E001] --grid key '{key}' is a structural dimension; "
                f"use the Python API vfed.design.optimize for zones/policies.",
                file=sys.stderr,
            )
            return 1
        if key not in flat_keys:
            print(
                f"[ERROR E001] --grid key '{key}' is not a sweepable flat parameter "
                f"(same keys as YAML parameter_ranges).",
                file=sys.stderr,
            )
            return 1
        if key in grid:
            print(f"[ERROR E001] duplicate --grid key '{key}'.", file=sys.stderr)
            return 1
        try:
            grid[key] = _parse_grid_value(key, spec)
        except ValueError as e:
            print(f"[ERROR E001] {e}", file=sys.stderr)
            return 1

    if args.policy_json is not None:
        import json

        try:
            policy_spec = json.loads(args.policy_json)
        except ValueError as e:
            print(f"[ERROR E001] --policy-json is not valid JSON: {e}", file=sys.stderr)
            return 1
        if not isinstance(policy_spec, dict):
            print(
                "[ERROR E001] --policy-json must be a JSON object "
                "{'type': ..., 'params': {...}}.",
                file=sys.stderr,
            )
            return 1
        grid = {"policy": [policy_spec], **grid}

    pv_vals = None
    if args.pv is not None:
        try:
            pv_vals = [float(p) for p in args.pv.split(",")]
        except ValueError:
            print(
                f"[ERROR E001] --pv expects comma-separated numbers (got '{args.pv}').",
                file=sys.stderr,
            )
            return 1
    bat_vals = None
    if args.battery is not None:
        try:
            bat_vals = [float(p) for p in args.battery.split(",")]
        except ValueError:
            print(
                f"[ERROR E001] --battery expects comma-separated numbers (got '{args.battery}').",
                file=sys.stderr,
            )
            return 1

    if args.workers < 1:
        print("[ERROR E001] --workers must be >= 1.", file=sys.stderr)
        return 1

    print(
        f"Optimizing '{args.project}' (cache: '{args.cache}', workers={args.workers})...",
        file=sys.stderr,
    )
    try:
        res = _optimize(
            project,
            grid,
            cache_dir=args.cache,
            objective=args.objective,
            pv_grid=pv_vals,
            battery_grid=bat_vals,
            n_workers=args.workers,
        )
    except ValueError as e:
        print(f"[ERROR E001] {e}", file=sys.stderr)
        return 1
    except WeatherFetchError as e:
        print(f"[ERROR E003] {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[ERROR E101] optimization failed: {e}", file=sys.stderr)
        return 1

    results = res["results"]
    best = res["best"]
    if best is None:
        print("  No results produced.")
        return 1

    objective = res.get("objective", "lcoe")
    obj_labels = {
        "lcoe": "LCOE",
        "kwh_per_kg_fresh": "kWh/kg (fresh)",
        "cost_per_kg_fresh": "Cost/kg (fresh)",
    }
    obj_label = obj_labels.get(objective, objective)
    currency = best.get("currency", project.currency)

    print(f"Project: {Path(args.project).name} (name: {project.name})  |  Currency: {currency}")
    n_configs = len(results)
    print(f"  Configs enumerated = {n_configs}")
    print(f"\n  Best design (min {obj_label}):")

    lcoe = best.get("lcoe", float("inf"))
    cpk = best.get("cost_per_kg_fresh", float("inf"))
    print(f"    LCOE                    = {lcoe:.4f} {currency}/kWh")
    print(f"    Cost/kg (fresh)        = {cpk:.4f} {currency}/kg")
    print(f"    kWh/kg (fresh)          = {best.get('kwh_per_kg_fresh', 0):.1f}")

    ct = best.get("capital_total", 0)
    if ct > 0:
        print(f"    Total capital           = {ct:.0f} {currency}")
        _bp_kwp = float(best.get("pv_area", 0.0)) / project.pv.area_to_power
        _bp_cap_pv = float(best.get("capital_pv", 0.0))
        _bp_extra = f" ({_bp_cap_pv / _bp_kwp / 1000:.2f} {currency}/Wp)" if _bp_kwp > 0 else ""
        _print_unit_price(
            "    ", "PV unit cost", _bp_cap_pv, _bp_kwp, "kWp", currency, extra=_bp_extra
        )
        _print_unit_price(
            "    ",
            "Battery unit",
            float(best.get("capital_battery", 0.0)),
            float(best.get("battery_kwh", 0.0)),
            "kWh",
            currency,
        )
    else:
        print(f"    {_CAPITAL_ZERO_WARNING}")

    for key, val in best.items():
        if key in _SWEEP_METRIC_KEYS or key in reserved:
            continue
        if key == "pv_area":
            print(f"    pv_area                 = {val:.1f} m2")
        elif key == "battery_kwh":
            print(f"    battery_kwh             = {val:.1f} kWh")
        else:
            print(f"    {key:24s} = {val}")
    if isinstance(best.get("policy"), dict):
        print(
            f"    policy                  = {best['policy'].get('type', '?')} (from --policy-json)"
        )

    _print_boundary_hints(best, results, "    ")

    print(f"    annual_load_kwh         = {best.get('annual_load_kwh', 0):.0f} kWh/yr")
    print(f"    biomass_kg (dry)        = {best.get('biomass_kg', 0):.1f} kg")
    print(f"    annual_capital          = {best.get('annual_capital', 0):.0f} {currency}/yr")
    print(f"    annual_om               = {best.get('annual_om', 0):.0f} {currency}/yr")
    print(f"    annual_grid_cost        = {best.get('annual_grid_cost', 0):.0f} {currency}/yr")
    if "annual_pv_generation" in best:
        print(f"    annual_pv_generation    = {best.get('annual_pv_generation', 0):.0f} kWh/yr")
    if "annual_grid_import" in best:
        print(f"    annual_grid_import      = {best.get('annual_grid_import', 0):.0f} kWh/yr")
    if float(best.get("pv_area", 0.0)) > 0:
        _print_ghi_caveat(project.site.weather_provider, project.site.ghi_scale, "    ")

    if args.out:
        return _write_results_csv(results, args.out)
    return 0


def _cmd_calibrate(args):
    """Fit a device curve from measured data into the curve library."""
    # C1: lazy import -- the five legacy subcommands keep their import
    # graph untouched (calibration stays a leaf, plants-only inbound).
    from .calibration import (
        load_device_csv,
        signature_from_data,
        analyze_device_signature,
        fit_fan_power_poly,
        fit_deh_poly_e,
        fit_setpoint_lookup,
        save_fitted_curve,
        list_fitted_curves,
    )
    from .calibration.contracts import AssessmentStatus
    from .calibration.device_signature import DEVICE_CURVES

    if args.list:
        rows = list_fitted_curves(args.curves_dir)
        if not rows:
            print(
                f"no fitted curves in '{args.curves_dir}' -- calibrate one "
                f"with 'vfed calibrate <data.csv> --curve <name>' "
                f"(choices: {sorted(DEVICE_CURVES)})"
            )
            return 0
        print(f"fitted curves in '{args.curves_dir}' (newest first):")
        for r in rows:
            print(f"  {r['file']}")
            print(
                f"    curve={r['curve']}  device={r['device']}  "
                f"rmse={r['rmse']}  n_points={r['n_points']}"
            )
            print(f"    created={r['created']}  source={r['source']}")
        print(
            "use: vfed evaluate project.yaml --curves "
            f"{args.curves_dir}/<file>   (or a 'curves:' list in the YAML)"
        )
        return 0

    if not args.data:
        print("[ERROR E001] calibrate needs a data CSV (or --list)", file=sys.stderr)
        return 1
    if not Path(args.data).is_file():
        print(f"[ERROR E001] data file not found: '{args.data}'", file=sys.stderr)
        return 1

    # Column mapping: --mapping YAML first, CLI column flags override.
    mapping = {}
    if args.mapping:
        if not Path(args.mapping).is_file():
            print(f"[ERROR E001] mapping file not found: '{args.mapping}'", file=sys.stderr)
            return 1
        import yaml as _yaml

        with open(args.mapping, "r", encoding="utf-8") as f:
            mapping = _yaml.safe_load(f) or {}
        if not isinstance(mapping, dict):
            print(
                "[ERROR E001] mapping file must be a {canonical: source} mapping",
                file=sys.stderr,
            )
            return 1
    for canon, flag in (
        ("time", args.time_col),
        ("t", args.t_col),
        ("rh", args.rh_col),
        ("w", args.w_col),
        ("power", args.power_col),
        ("moisture", args.moisture_col),
        ("flow", args.flow_col),
        ("light", args.light_col),
        ("setpoint", args.setpoint_col),
        ("s_dh", args.s_dh_col),
    ):
        if flag:
            mapping[canon] = flag
    try:
        data = load_device_csv(
            args.data, mapping=mapping or None, resample_min=args.resample_min
        )
    except ValueError as e:
        print(f"[ERROR E001] {e}", file=sys.stderr)
        return 1

    # Derive the humidity-ratio column from (t, rh) when only RH was
    # logged.  Lives here (composition root) because the calibration
    # package is a leaf that must not import physics.
    if not data.has("w") and data.has("t") and data.has("rh"):
        from .physics.psychrometrics import temp_rh_to_ah

        data.frame = data.frame.assign(
            w=[
                temp_rh_to_ah(float(t), float(r))
                for t, r in zip(data.frame["t"], data.frame["rh"])
            ]
        )

    # Identifiability gate BEFORE fitting.
    sig = signature_from_data(data, design_flow=args.design_flow)
    report = analyze_device_signature(sig)
    for line in report.lines():
        print(line)
    if args.curve is None:
        print(
            "[ERROR E001] pick a curve with --curve "
            f"(choices: {sorted(DEVICE_CURVES)})",
            file=sys.stderr,
        )
        return 1
    target = report.find(args.curve)
    if target.status is not AssessmentStatus.IDENTIFIABLE:
        print(
            f"[ERROR E001] this dataset cannot identify '{args.curve}': {target.note}",
            file=sys.stderr,
        )
        return 1

    try:
        if args.curve == "hvac_fan_power_poly":
            fit = fit_fan_power_poly(
                data, device="hvac", degree=args.poly_degree, design_flow=args.design_flow
            )
        elif args.curve == "deh_fan_power_poly":
            fit = fit_fan_power_poly(
                data, device="deh", degree=args.poly_degree, design_flow=args.design_flow
            )
        elif args.curve == "deh_poly_e":
            fit = fit_deh_poly_e(
                data,
                p_ref_w=args.p_ref,
                t_mean=args.t_mean,
                t_std=args.t_std,
                w_mean=args.w_mean,
                w_std=args.w_std,
            )
        else:
            fit = fit_setpoint_lookup(data)
    except ValueError as e:
        print(f"[ERROR E001] {e}", file=sys.stderr)
        return 1

    command = f"vfed calibrate {args.data} --curve {args.curve}"
    try:
        path = save_fitted_curve(args.curves_dir, fit, source=args.data, command=command)
    except OSError as e:
        print(f"[ERROR E001] writing curve file failed: {e}", file=sys.stderr)
        return 1
    print(f"curve    = {fit.name} (device {fit.device})")
    print(f"points   = {fit.n_points}   rmse = {fit.rmse:.4g} {fit.rmse_unit}")
    print(f"coverage = {fit.coverage}")
    print(f"saved    = {path}")
    print(f"apply    = vfed evaluate project.yaml --curves {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vfed", description="VFED design simulator")
    # T1 (P2-3): `vfed --version` -> "vfed <x.y.z>" (single source: vfed/__version__).
    p.add_argument("--version", action="version", version=f"vfed {__version__}")
    # Not required=True: a bare `vfed` prints help and exits 2 (P7-9) instead
    # of leaking the internal `arguments required: cmd` message.
    sub = p.add_subparsers(dest="cmd")

    d = sub.add_parser("design", help="project management")
    dsub = d.add_subparsers(dest="dcmd", required=True)
    dn = dsub.add_parser("new", help="create a new project YAML")
    dn.add_argument("name", help="project name (also the default output filename)")
    dn.add_argument(
        "--preset",
        choices=["default", "609"],
        default="default",
        help="starting preset template (default: default)",
    )
    dn.add_argument("--out", default=None, help="output YAML path (default: '<name>.yaml')")
    dn.add_argument(
        "--city", default=None, help="pre-downloaded city name (use 'design cities' to list)"
    )
    dn.add_argument(
        "--lat", type=float, default=None, help="latitude, overrides preset/city (e.g. --lat 31.23)"
    )
    dn.add_argument(
        "--lon",
        type=float,
        default=None,
        help="longitude, overrides preset/city (e.g. --lon 121.47)",
    )
    dn.add_argument("--year", type=int, default=None, help="weather year (default: 2025)")
    dn.add_argument(
        "--tariff",
        default=None,
        help="load a regional TOU tariff (use 'design tariffs' to list); "
        "the new project's currency is set to the region's currency",
    )
    dn.set_defaults(func=_cmd_design_new)
    dp = dsub.add_parser("presets", help="list available presets")
    dp.set_defaults(func=_cmd_design_presets)
    dc = dsub.add_parser("cities", help="list pre-downloaded city weather")
    dc.set_defaults(func=_cmd_cities)

    dc2 = dsub.add_parser("tariffs", help="list electricity tariff regions")
    dc2.set_defaults(func=_cmd_tariffs)

    dfx = dsub.add_parser(
        "fx",
        help="show the built-in FX reference snapshot (CNY/USD/EUR and more)",
    )
    dfx.set_defaults(func=_cmd_design_fx)

    v = sub.add_parser("validate", help="validate a project YAML without running it")
    v.add_argument("project", help="path to the project YAML file")
    v.set_defaults(func=_cmd_validate)

    e = sub.add_parser("evaluate", help="simulate a single design configuration")
    e.add_argument("project", help="path to the project YAML file")
    e.add_argument(
        "--cache", default="weather_cache", help="weather cache directory (default: weather_cache)"
    )
    e.add_argument(
        "--export",
        default=None,
        help="directory to write summary.csv / timeseries.csv / "
        "monthly.csv (created if missing)",
    )
    e.add_argument(
        "--tariff",
        default=None,
        help="tariff override: tariff-db region name (see 'vfed design tariffs') "
        "or path to a YAML file with a top-level 'tariff:' section; a db region "
        "priced in a different currency than the project is rejected (E001)",
    )
    e.add_argument(
        "--provider",
        choices=["open-meteo", "nasa-power"],
        default=None,
        help="weather source override for this run (default: the YAML's "
        "site.weather_provider, itself defaulting to open-meteo/ERA5); "
        "provider-specific caches carry a _power suffix",
    )
    e.add_argument(
        "--ghi-scale",
        type=float,
        default=None,
        help="GHI bias-correction multiplier for this run, band (0.5, 1.5] "
        "(default: the YAML's site.ghi_scale, itself 1.0 = no scaling)",
    )
    e.add_argument(
        "--curves",
        nargs="+",
        default=None,
        metavar="YAML",
        help="fitted-curve overlay file(s) from 'vfed calibrate' "
        "(applied on top of the YAML's own 'curves:' list; later wins)",
    )
    e.set_defaults(func=_cmd_evaluate)

    s = sub.add_parser("sweep", help="run a design sweep (single-point if no ranges)")
    s.add_argument("project", help="path to the project YAML file")
    s.add_argument(
        "--cache", default="weather_cache", help="weather cache directory (default: weather_cache)"
    )
    s.add_argument("--out", default=None, help="CSV output file for the enumeration table")
    s.add_argument(
        "--tariff",
        default=None,
        help="tariff override: tariff-db region name (see 'vfed design tariffs') "
        "or path to a YAML file with a top-level 'tariff:' section; a db region "
        "priced in a different currency than the project is rejected (E001)",
    )
    s.add_argument(
        "--provider",
        choices=["open-meteo", "nasa-power"],
        default=None,
        help="weather source override for this run (default: the YAML's "
        "site.weather_provider, itself defaulting to open-meteo/ERA5); "
        "provider-specific caches carry a _power suffix",
    )
    s.add_argument(
        "--ghi-scale",
        type=float,
        default=None,
        help="GHI bias-correction multiplier for this run, band (0.5, 1.5] "
        "(default: the YAML's site.ghi_scale, itself 1.0 = no scaling)",
    )
    s.add_argument(
        "--curves",
        nargs="+",
        default=None,
        metavar="YAML",
        help="fitted-curve overlay file(s) from 'vfed calibrate' "
        "(applied on top of the YAML's own 'curves:' list; later wins)",
    )
    s.set_defaults(func=_cmd_sweep)

    from .design.sweep import _VALID_OBJECTIVES as _objs

    o = sub.add_parser(
        "optimize",
        help="co-optimize building params and PV/battery sizing (nested re-dispatch)",
    )
    o.add_argument("project", help="path to the project YAML file")
    o.add_argument(
        "--cache", default="weather_cache", help="weather cache directory (default: weather_cache)"
    )
    o.add_argument("--out", default=None, help="CSV output file for the full enumeration table")
    o.add_argument(
        "--grid",
        action="append",
        default=None,
        metavar="KEY=SPEC",
        help="repeatable; grid axis over a sweepable flat parameter (same keys "
        "as YAML parameter_ranges). SPEC forms: 'min:max:step' (inclusive "
        "arithmetic scan), 'v1,v2,...' (explicit list), 'v' (single value). "
        "Structural dimensions (zones/policies) are Python-API only",
    )
    o.add_argument(
        "--pv",
        default=None,
        metavar="A1,A2,...",
        help="comma-separated PV areas in m2 for the inner sizing loop (default: 0)",
    )
    o.add_argument(
        "--battery",
        default=None,
        metavar="B1,B2,...",
        help="comma-separated battery capacities in kWh for the inner sizing loop (default: 0)",
    )
    o.add_argument(
        "--objective",
        choices=sorted(_objs),
        default="lcoe",
        help="objective minimized by the optimizer (default: lcoe)",
    )
    o.add_argument(
        "--workers",
        type=int,
        default=1,
        help="parallel worker processes for building combos (default: 1)",
    )
    o.add_argument(
        "--policy-json",
        default=None,
        metavar="JSON",
        help="control policy spec as a JSON object, e.g. "
        '\'{"type": "night_setback", "params": {...}}\'; invalid JSON exits E001',
    )
    o.add_argument(
        "--curves",
        nargs="+",
        default=None,
        metavar="YAML",
        help="fitted-curve overlay file(s) from 'vfed calibrate' "
        "(applied on top of the YAML's own 'curves:' list; later wins)",
    )
    o.set_defaults(func=_cmd_optimize)

    # C1: device-curve calibration (see docs/planning/
    # 2026-11-11_device-curve-calibration-plan.md).
    from .calibration.curve_store import DEFAULT_CURVES_DIR as _CURVES_DIR
    from .calibration.device_signature import DEVICE_CURVES as _DEVICE_CURVES

    cal = sub.add_parser(
        "calibrate",
        help="fit a device curve from measured data into the curve library "
        "(then reference it with --curves / a 'curves:' list)",
    )
    cal.add_argument(
        "data", nargs="?", default=None, help="measurement CSV file"
    )
    cal.add_argument(
        "--curve",
        default=None,
        choices=sorted(_DEVICE_CURVES),
        help="which device curve to fit",
    )
    cal.add_argument(
        "--mapping",
        default=None,
        metavar="YAML",
        help="column-mapping file: {canonical: csv_column} (canonical: "
        "time/t/rh/w/power/moisture/flow/light/setpoint/s_dh)",
    )
    cal.add_argument("--time-col", default=None, help="CSV column for 'time'")
    cal.add_argument("--t-col", default=None, help="CSV column for 't' (deg C)")
    cal.add_argument("--rh-col", default=None, help="CSV column for 'rh' (%%)")
    cal.add_argument("--w-col", default=None, help="CSV column for 'w' (kg/kg)")
    cal.add_argument("--power-col", default=None, help="CSV column for 'power' (W)")
    cal.add_argument("--moisture-col", default=None, help="CSV column for 'moisture' (kg/s)")
    cal.add_argument(
        "--flow-col", default=None, help="CSV column for 'flow' (fraction, or m3/h with --design-flow)"
    )
    cal.add_argument("--light-col", default=None, help="CSV column for 'light' (0/1)")
    cal.add_argument("--setpoint-col", default=None, help="CSV column for 'setpoint' (%%RH)")
    cal.add_argument("--s-dh-col", default=None, help="CSV column for 's_dh' ([0,1])")
    cal.add_argument(
        "--resample-min",
        type=int,
        default=None,
        help="block-mean the data on the time column to this cadence (min)",
    )
    cal.add_argument(
        "--design-flow",
        type=float,
        default=None,
        metavar="M3H",
        help="design airflow; divides the flow column (m3/h) into fractions",
    )
    cal.add_argument(
        "--poly-degree",
        type=int,
        default=4,
        choices=(1, 2, 3, 4),
        help="fan power polynomial degree (default 4, E+ style)",
    )
    cal.add_argument(
        "--p-ref",
        type=float,
        default=None,
        metavar="W",
        help="deh_poly_e: P_ref anchor (default: mean of the power column)",
    )
    cal.add_argument("--t-mean", type=float, default=22.0, help="deh_poly_e normalisation T_mean")
    cal.add_argument("--t-std", type=float, default=5.0, help="deh_poly_e normalisation T_std")
    cal.add_argument("--w-mean", type=float, default=0.012, help="deh_poly_e normalisation W_mean")
    cal.add_argument("--w-std", type=float, default=0.003, help="deh_poly_e normalisation W_std")
    cal.add_argument(
        "--curves-dir",
        default=_CURVES_DIR,
        help=f"curve library directory (default: {_CURVES_DIR})",
    )
    cal.add_argument(
        "--list",
        action="store_true",
        help="list the curve library and exit (no fitting)",
    )
    cal.set_defaults(func=_cmd_calibrate)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "cmd", None):
        # Bare `vfed` (or `vfed --help`) — no subcommand given.
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
