"""
Design sweeper — enumerates user-defined parameter ranges (building + PVBES)
via a generic Cartesian product and returns the full enumeration table ranked
by LCOE ($/kWh total system cost).

Includes full-system capital costs (LED, HVAC, DEH, PV, battery, equipment,
envelope) with per-component depreciation.  Objective: min(LCOE).
"""

import calendar
import itertools
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ..pvbes.pv import PVSystem
from ..pvbes.battery import BatterySystem
from ..pvbes.grid import Tariff
from ..pvbes.energy_system import EnergySystem
from .project import (
    CAPITAL_MODES_BY_COMPONENT,
    CapitalCostConfig,
    DesignProject,
    HARD_LIMITS,
    PARAM_PATH_MAP,
    validate_capital_config,
)
from .fx import USD_C_ENERGY, USD_C_PV, USD_RATE_PER_WATT, resolve_unit_price, usd_base_to_project
from .engine import DesignEngine

__all__ = ["sweep_design"]

# ---------------------------------------------------------------------------
# Hard limits and the parameter -> config-path map now live in project.py
# (single source of truth): from_dict enforces the same bands on scalar
# config fields at every entry point.  Imported above -- sweep keeps only
# its own sweep-specific registries below.
# ---------------------------------------------------------------------------

# params handled by EnergySystem (not project overrides)
_PVBES_PARAMS = {"pv_area", "battery"}

# F7: accept the top-level config field names (pv_area_m2 / battery_kwh) as
# aliases for the sweep parameter names (pv_area / battery), so users can use
# one consistent vocabulary in space.parameter_ranges.
_RANGE_ALIASES = {
    "pv_area_m2": "pv_area",
    "battery_kwh": "battery",
}

# valid values for DesignSpace.objective
_VALID_OBJECTIVES = {"lcoe", "kwh_per_kg_fresh", "cost_per_kg_fresh"}

# valid values for CapitalCostConfig.mode, per component (P0-1 / P5-11).
# The mode name carries the pricing basis: per_watt = rated W (LED/HVAC/DEH),
# per_kwp = rated kWp (PV), per_kwh = rated kWh (battery).  The pre-P0-1
# 'per_watt' silently multiplied kWp for PV and kWh for battery (1000x /
# unit-class off the field name) -- those spellings now fail fast.
_VALID_CAPITAL_MODES = set().union(*CAPITAL_MODES_BY_COMPONENT.values())


# ---------------------------------------------------------------------------
# Capital cost resolution
# ---------------------------------------------------------------------------
def _derived_led_power(project: DesignProject) -> float:
    """LED electrical power (W) as actually run (auto-deduced or direct)."""
    if project.led.auto_deduce:
        return project.led.ppfd_target * project.led.covered_area / max(project.led.efficacy, 0.1)
    return project.led.power_w


def _resolve_capital(
    cfg: CapitalCostConfig,
    rated_value: float,
    legacy_fallback: float = 0.0,
    component: str = "equipment",
    currency: str = "USD",
    exchange_rate: float = 1.0,
) -> float:
    """Resolve a single component's capital cost.

    Args:
        cfg: CapitalCostConfig from the project.
        rated_value: rated value in the component's pricing basis
            (W for LED/HVAC/DEH; kWp for PV; kWh for battery).
        legacy_fallback: cost from the old config field (C_pv, c_energy) when
            the capital block — or its ``cost`` key — is absent
            (``cost is None``, the F2 round-21 "unspecified" sentinel).
            Callers pass it already converted to the project currency
            (``usd_base_to_project``).
        component: component key (led/hvac/deh/pv/battery/equipment/envelope/
            pump).  The mode must match the component's pricing basis
            (``CAPITAL_MODES_BY_COMPONENT``, P0-1) -- 'per_watt' on pv/battery
            is rejected with a migration message instead of being silently
            multiplied by kWp / kWh as before.
        currency / exchange_rate: project currency settings, used ONLY to
            materialize an unspecified ``rate_per_watt`` (R26 sentinel ->
            USD baseline 1.0/W x exchange_rate).  from_dict already
            materializes it; this is defense in depth for programmatically
            constructed CapitalCostConfig objects.

    Returns:
        capital cost in project currency.
    """
    # P0-1: defense in depth -- from_dict validates at load time; this catches
    # programmatically constructed DesignProjects with a stale spelling.
    validate_capital_config(cfg, component)
    if cfg.mode == "per_watt":
        rate = cfg.rate_per_watt
        if rate is None:  # R26 sentinel: USD-baseline default, fx-converted
            rate = usd_base_to_project(USD_RATE_PER_WATT, currency, exchange_rate)
        return rate * rated_value
    if cfg.mode == "per_kwp":
        return cfg.rate_per_kwp * rated_value
    if cfg.mode == "per_kwh":
        return cfg.rate_per_kwh * rated_value
    # mode == "direct" -- F2 (round 21): the None sentinel separates
    # "unspecified" (block or cost key absent -> legacy fallback pricing,
    # README: "no capital: block -> legacy fallback") from an explicit zero
    # (cost: 0.0 = literal zero-cost component, never falls back).
    if cfg.cost is None:
        return legacy_fallback
    return cfg.cost


def _reject_unbased_per_watt(component: str) -> float:
    """P1-2: fail loud on per_watt mode for components without a rated-W base.

    Envelope and pump have no rated power to price against, so per_watt mode
    always silently priced 0.  Direct that config to "direct" mode instead.
    """
    raise ValueError(
        f"capital config for '{component}' uses mode 'per_watt' but this "
        "component has no rated-power basis (always priced 0 W). Use "
        "mode 'direct' with an absolute 'cost' instead."
    )


def _total_capital(project: DesignProject, pv_area: float, battery_kwh: float) -> Dict[str, float]:
    """Compute per-component capital breakdown, including legacy fallbacks.

    P0-1: PV is priced per kWp (``pv.capital`` mode ``per_kwp`` or the legacy
    ``C_pv`` fallback), battery per kWh (mode ``per_kwh`` or ``c_energy``
    fallback), electrical equipment per rated W (mode ``per_watt``).
    R26: the legacy ``C_pv`` / ``c_energy`` fallback unit prices are already
    in the project currency -- from_dict materializes the USD-baseline
    defaults (500/kWp, 220/kWh) with ``exchange_rate`` and passes explicit
    values through literally.
    """
    led_w = _derived_led_power(project)
    # PV peak kWp = pv_area (m²) / area_to_power (m²/kWp)
    pv_kwp = pv_area / project.pv.area_to_power
    _cur = getattr(project, "currency", "USD")
    _fx = getattr(project, "exchange_rate", 1.0)

    breakdown = {
        "LED": _resolve_capital(
            project.led.capital, led_w, component="led", currency=_cur, exchange_rate=_fx
        ),
        "HVAC": _resolve_capital(
            project.hvac.capital,
            project.hvac.P_rated_w,
            component="hvac",
            currency=_cur,
            exchange_rate=_fx,
        ),
        "DEH": _resolve_capital(
            project.deh.capital,
            project.deh.P_ref_w,
            component="deh",
            currency=_cur,
            exchange_rate=_fx,
        ),
        "PV": _resolve_capital(
            project.pv.capital,
            pv_kwp,
            legacy_fallback=resolve_unit_price(project.pv.C_pv, USD_C_PV, _cur, _fx) * pv_kwp,
            component="pv",
            currency=_cur,
            exchange_rate=_fx,
        ),
        "Battery": _resolve_capital(
            project.battery.capital,
            battery_kwh,
            legacy_fallback=resolve_unit_price(project.battery.c_energy, USD_C_ENERGY, _cur, _fx)
            * battery_kwh,
            component="battery",
            currency=_cur,
            exchange_rate=_fx,
        ),
        # P1-2: equipment has an explicit rated-W base (equipment_power_w);
        # price it in per_watt mode instead of silently rating 0 W.
        "Equipment": _resolve_capital(
            project.equipment_capital,
            project.equipment_power_w,
            component="equipment",
            currency=_cur,
            exchange_rate=_fx,
        ),
        # P1-2: envelope/pump have no rated-W sizing base, so per_watt mode
        # would always price 0 -- reject the combination instead of silently
        # returning 0 (use "direct" mode for absolute costs).
        "Envelope": (
            _resolve_capital(
                project.envelope_capital, 0, component="envelope", currency=_cur, exchange_rate=_fx
            )
            if project.envelope_capital.mode != "per_watt"
            else _reject_unbased_per_watt("envelope")
        ),
        "Pump": (
            _resolve_capital(
                project.pump_capital,
                0,
                component="pump",
                currency=_cur,
                exchange_rate=_fx,
            )
            if project.pump_capital.mode != "per_watt"
            else _reject_unbased_per_watt("pump")
        ),  # P5-1: pump capital was never counted
    }
    breakdown["total"] = sum(breakdown.values())
    return breakdown


def _crf(i: float, n: float) -> float:
    """Capital Recovery Factor.  Handles i=0 (division-safe)."""
    n = max(n, 1.0)
    if abs(i) < 1e-12:
        return 1.0 / n
    return i * (1 + i) ** n / ((1 + i) ** n - 1)


def _annualized_capital(
    project: DesignProject,
    capital_breakdown: Dict[str, float],
    battery_life_years: Optional[float] = None,
) -> float:
    """CRF-weighted annualised capital using per-component depreciation years.

    P6-4 (group-C coordination): ``battery_life_years`` (from
    ``EnergySystem.calculate_metrics``, P4-15) caps the battery depreciation
    horizon at the cycle-life-derived wear-out when it is shorter than the
    configured depreciation years.  ``None`` (callers that have not measured a
    life yet — e.g. engine.py) falls back to the configured depreciation
    years, so this is backward compatible and numerically identical for
    presets whose battery life exceeds the depreciation horizon.
    """
    battery_dep = project.battery.capital.depreciation_years
    if battery_life_years is not None:
        battery_dep = min(battery_dep, battery_life_years)
    dep_map = {
        "LED": project.led.capital.depreciation_years,
        "HVAC": project.hvac.capital.depreciation_years,
        "DEH": project.deh.capital.depreciation_years,
        "PV": project.pv.capital.depreciation_years,
        "Battery": battery_dep,
        "Equipment": project.equipment_capital.depreciation_years,
        "Envelope": project.envelope_capital.depreciation_years,
        "Pump": project.pump_capital.depreciation_years,  # P5-1: same CRF / own depreciation
    }
    i = project.interest_rate
    total = 0.0
    for comp, dep in dep_map.items():
        total += _crf(i, dep) * capital_breakdown[comp]
    return total


def _compute_lcoe(
    annual_capital: float, annual_om: float, net_grid_cost: float, annual_energy: float
) -> float:
    """Levelised facility cost per kWh of building load.

    (annualised capital + OPEX + net grid purchase) / annual building load,
    with per-component CRF depreciation (not EnergySystem's single-lifetime
    CRF).  It is a *facility full cost per kWh*, not a classical generation
    LCOE; the ``lcoe`` column name is kept so existing CSV consumers are not
    broken (P6-3).
    """
    if annual_energy <= 0:
        return float("inf")
    return (annual_capital + annual_om + net_grid_cost) / annual_energy


def _compute_cost_per_kg_fresh(
    annual_capital: float,
    annual_om: float,
    net_grid_cost: float,
    biomass_kg: float,
    dry_matter_fraction: float = 0.05,
) -> float:
    """$/kg fresh-mass cost."""
    fresh_kg = biomass_kg / dry_matter_fraction
    if fresh_kg <= 0:
        return float("inf")
    return (annual_capital + annual_om + net_grid_cost) / fresh_kg


# ---------------------------------------------------------------------------
# P1-2: incremental investment economics (vs the no-PV / no-battery baseline)
#
# Scope & assumptions (also printed by the CLI next to the best row):
#   * Baseline  : the identical building served entirely from the grid
#                 (pv_area=0, battery=0), priced at the project tariff.
#   * ΔCapital  : PV + battery capital of the config (all other components
#                 are identical to the baseline, so they cancel).
#   * ΔSavings  : baseline grid bill - (config net grid bill + O&M on the
#                 delta capital).  NOTE: the legacy ``annual_savings``
#                 exported from ``EnergySystem.calculate_metrics`` ignores
#                 O&M; the incremental metrics below subtract
#                 ``opex.maintenance_pct x ΔCapital`` — that is the
#                 corrected, auditable口径.
#   * Horizon   : 25 years (= EnergySystem.lifetime).
#   * Prices    : constant tariff, constant PV output (the simulation's
#                 mid-life degradation year — the same year the LCOE pairs
#                 with), constant savings each year.
#   * Battery   : replaced at its cycle-life year
#                 (life = cycle_life / annual cycles) for the battery
#                 capital, discounted — n_extra = ceil(25/life) - 1 units,
#                 the same replacement count as EnergySystem's P4-15 logic.
#   * Discount  : project.interest_rate.
#   * IRR       : hand-rolled bisection on NPV(r) = 0 — no new dependency
#                 (numpy_financial is banned).  NaN (not 0) when no root
#                 exists: ΔSavings <= 0, ΔCapital <= 0, or the bracket
#                 fails (fail-fast, no silent zero).
# ---------------------------------------------------------------------------
def _annuity_factor(r: float, years: float) -> float:
    """Present value of 1 currency/yr over *years* years at rate *r* (r > -1)."""
    if abs(r) < 1e-12:
        return float(years)
    return (1.0 - (1.0 + r) ** (-years)) / r


def _battery_replacement_pv(
    battery_capital: float, battery_life_years: Optional[float], years: float, r: float
) -> float:
    """PV of the battery replacements due within the analysis horizon.

    Replacement count matches ``EnergySystem.calculate_metrics`` (P4-15):
    ``n_extra = ceil(years / life_years) - 1`` units bought at years
    ``k * life_years`` (k = 1..n_extra), each discounted at (1+r)^(-k*life).
    Zero when the battery outlives the horizon, never cycles, or is absent.
    """
    if battery_capital <= 0.0 or battery_life_years is None:
        return 0.0
    life = float(battery_life_years)
    if not np.isfinite(life) or life <= 0.0 or life >= years:
        return 0.0
    n_extra = int(np.ceil(years / life)) - 1
    if n_extra <= 0:
        return 0.0
    return battery_capital * sum((1.0 + r) ** (-(k * life)) for k in range(1, n_extra + 1))


def _incremental_npv(
    delta_capital: float,
    delta_savings: float,
    interest_rate: float,
    years: float,
    replacement_pv: float,
) -> float:
    """Closed-form NPV of the incremental cash flows.

    NPV = -ΔCapital + Σ_{t=1..years} ΔSavings/(1+i)^t - replacements.
    NaN when the discount rate is degenerate (i <= -1) or savings are
    non-finite — NaN means "undefined", never a silent 0.
    """
    if not np.isfinite(delta_savings) or interest_rate <= -1.0:
        return float("nan")
    return -delta_capital + delta_savings * _annuity_factor(interest_rate, years) - replacement_pv


def _incremental_irr(
    delta_capital: float,
    delta_savings: float,
    years: float,
    battery_capital: float,
    battery_life_years: Optional[float],
) -> float:
    """Internal rate of return of the incremental cash flows.

    Positive-root-first (P1-1).  With a mid-life battery replacement the
    stream is non-conventional and can have multiple roots; the legacy
    leftmost-root bracket could return a deeply negative IRR for rows
    whose NPV at the hurdle rate is clearly positive (layerE benchmark
    E2b).  This version scans NPV(r) on a log grid over [0, 1e9] and
    bisects the first sign change, so a positive root is preferred when
    one exists.  When no positive root exists it falls back to the
    legacy bracket over (-0.99, 0.1], so loss-making rows still report a
    negative IRR.  Returns NaN when ΔSavings <= 0 (the stream never pays
    back), ΔCapital <= 0, or no root can be bracketed.  Hand-rolled: no
    numpy_financial.
    """
    if delta_capital <= 0.0 or not np.isfinite(delta_savings) or delta_savings <= 0.0:
        return float("nan")

    def npv_at(r: float) -> float:
        return (
            -delta_capital
            + delta_savings * _annuity_factor(r, years)
            - _battery_replacement_pv(battery_capital, battery_life_years, years, r)
        )

    def _bisect(lo: float, hi: float, f_lo: float) -> float:
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if (npv_at(mid) > 0.0) == (f_lo > 0.0):
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    # Positive roots first: sign changes on a quarter-decade grid 1e-4..1e9.
    grid = [0.0] + [10.0 ** (j / 4.0) for j in range(-16, 37)]
    values = [npv_at(r) for r in grid]
    for k in range(len(grid) - 1):
        if (values[k] > 0.0) != (values[k + 1] > 0.0):
            root = _bisect(grid[k], grid[k + 1], values[k])
            if root <= 1e-9:
                return 0.0  # NPV(0) = 0 boundary
            return root

    # No positive root: legacy bracket, preserves negative-IRR semantics.
    lo, hi = -0.99, 0.1
    if npv_at(lo) <= 0.0:
        return float("nan")
    while npv_at(hi) > 0.0:
        hi *= 10.0
        if hi > 1e9:
            return float("nan")  # unbracketable (NPV -> -ΔCapital < 0 eventually)
    return _bisect(lo, hi, npv_at(lo))


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def _build_energy_system(project: DesignProject) -> EnergySystem:
    """Re-use project PV / battery / tariff defaults for EnergySystem.

    R26: the legacy unit prices are resolved through ``resolve_unit_price``
    (project-currency values; from_dict already materialized them, this
    covers raw programmatic constructions)."""
    pv = PVSystem(
        module=project.pv.module,  # G3 (Wave 1): library preset
        eta_pv=project.pv.eta_pv,
        area_to_power=project.pv.area_to_power,
        N_s=project.pv.N_s,
        I_sc_stc=project.pv.I_sc_stc,
        V_oc_stc=project.pv.V_oc_stc,
        I_mp_stc=project.pv.I_mp_stc,
        V_mp_stc=project.pv.V_mp_stc,
        alpha_sc=project.pv.alpha_sc,
        beta_voc=project.pv.beta_voc,
        gamma_pmp=project.pv.gamma_pmp,  # P2-5
        NOCT=project.pv.NOCT,
        eta_inv=project.pv.eta_inv,
        C_pv=resolve_unit_price(project.pv.C_pv, USD_C_PV, project.currency, project.exchange_rate),
        degradation=project.pv.degradation,
        eta_system=project.pv.eta_system,  # P6-7
    )
    battery = BatterySystem(
        c_energy=resolve_unit_price(
            project.battery.c_energy, USD_C_ENERGY, project.currency, project.exchange_rate
        ),
        c_rate=project.battery.c_rate,
        eta_ch=project.battery.eta_ch,
        eta_dis=project.battery.eta_dis,
        soc_min=project.battery.soc_min,
        soc_max=project.battery.soc_max,
        cycle_life=project.battery.cycle_life,
        soh_eol=project.battery.soh_eol,  # P2-4 capacity fade
        allow_grid_charging=project.battery.allow_grid_charging,  # P1-2
        power_kw=project.battery.power_kw,  # G10 (Wave 1): independent PCS cap
        chemistry=project.battery.chemistry,  # G11 (Wave 1): fade model
        temperature_c=project.battery.temperature_c,  # P1-5: calendar-aging anchor
    )
    tariff = Tariff(
        hourly_prices=list(project.tariff.hourly_prices),
        export_price=project.tariff.export_price,
        export_limit_kw=project.tariff.export_limit_kw,  # G12
        demand_charge_per_kw=project.tariff.demand_charge_per_kw,  # G12
    )
    return EnergySystem(pv=pv, battery=battery, tariff=tariff)


def _validate_ranges(ranges: dict) -> None:
    """Raise ValueError if any range is ill-formed or exceeds HARD_LIMITS.

    P5-10: shape checks (dict, [min,max,step] triples, integer step count)
    run FIRST so a malformed range fails here with the parameter name, not
    later as an opaque unpack error.
    """
    if not isinstance(ranges, dict):
        raise ValueError(
            f"parameter_ranges must be a dict of {{name: [min, max, step]}}, "
            f"got {type(ranges).__name__}"
        )
    for name, rng in ranges.items():
        if not isinstance(rng, (list, tuple)) or len(rng) != 3:
            raise ValueError(
                f"parameter_ranges['{name}'] must be a [min, max, step] " f"triple, got {rng!r}"
            )
        lo, hi, step = rng
        if name not in HARD_LIMITS:
            raise ValueError(
                f"Unknown parameter '{name}' in parameter_ranges. "
                f"Known: {sorted(HARD_LIMITS.keys())}"
            )
        hard_lo, hard_hi = HARD_LIMITS[name]
        if lo < hard_lo or hi > hard_hi:
            raise ValueError(
                f"'{name}' range [{lo}, {hi}] exceeds hard limits " f"[{hard_lo}, {hard_hi}]"
            )
        if step <= 0 or hi <= lo:
            raise ValueError(f"Invalid range for '{name}': [{lo}, {hi}, {step}]")
        n_steps = (hi - lo) / step
        if not np.isclose(n_steps, round(n_steps), rtol=1e-9, atol=1e-9):
            raise ValueError(
                f"'{name}' range [{lo}, {hi}, {step}] has a non-integer "
                f"step count: (max-min)/step = {n_steps:.6g}"
            )


def _override_project(project: DesignProject, overrides: dict) -> DesignProject:
    """Clone *project*, apply overrides (key→value), and re-construct.

    Re-construction via ``DesignProject.from_dict`` triggers ``LEDDevice.__post_init__``
    so that ``ppfd_target`` / ``efficacy`` / ``covered_area`` changes auto-recalculate
    the LED electrical power.
    """
    d = project.to_dict()
    for key, value in overrides.items():
        section, field = PARAM_PATH_MAP[key]
        d[section][field] = value
    return DesignProject.from_dict(d)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _precheck_legacy_cache_notice(project: DesignProject, cache_dir) -> None:
    """user12 T5: announce a legacy-format weather cache ONCE, up front.

    A sweep of N configurations used to re-warn inside every fetch_weather
    call.  This precheck mirrors the fetch-time condition cheaply (header
    carries a poa_radiation column + aligned local-year window + exact row
    count) and, when it matches, fires the shared once-per-process notice
    BEFORE the loop -- the in-fetch call then stays silent, so a 100-row
    sweep shows exactly one notice.  The cache-path helper creates the cache
    directory, which the first real fetch would do anyway.

    City-backed projects never consult the lat/lon cache, so they skip the
    precheck entirely (same priority as fetch_weather).

    Round 22: non-default weather providers also skip — the legacy name is
    an Open-Meteo-era artefact and their cache key carries a ``_power``
    suffix, so there is no legacy file this precheck could speak about.
    """
    if getattr(project.site, "weather_provider", "open-meteo") != "open-meteo":
        return
    if getattr(project.site, "city", None):
        return
    from ..weather.weather_bridge import (
        _cache_path,
        _legacy_cache_path,
        _notify_legacy_cache_once,
    )

    cdir = Path(cache_dir) if cache_dir else Path("weather_cache")
    cp = _cache_path(
        cdir,
        project.site.lat,
        project.site.lon,
        project.site.year,
        project.site.tilt,
        project.site.azimuth,
        project.site.tz_hours,
    )
    lp = _legacy_cache_path(cdir, project.site.lat, project.site.lon, project.site.year)
    if cp.exists() or not lp.exists():
        return
    expected_n = (365 + int(calendar.isleap(int(project.site.year)))) * 24
    try:
        with open(lp, "r", encoding="utf-8", errors="replace") as f:
            header = f.readline()
            first_data = f.readline()
            n_rows = 1 + sum(1 for _ in f)
    except OSError:
        return
    # No poa column -> fetch silently recomputes it, no notice fires there.
    if "poa_radiation" not in header:
        return
    # Misaligned window -> fetch reports "stale cache" separately instead.
    if not first_data.startswith(f"{int(project.site.year)}-01-01 00:00:00"):
        return
    if n_rows != expected_n:
        return
    _notify_legacy_cache_once(lp, project.site.tilt, project.site.azimuth, project.site.tz_hours)


def sweep_design(project: DesignProject, cache_dir: str = "weather_cache") -> Dict:
    """Enumerate parameter_ranges → build sim per building combo → PVBES eval.

    Returns
    -------
    dict with keys ``results`` (DataFrame, None when no ranges) and ``best``
    (dict or sim result for single-point).  Objective is taken from
    ``project.space.objective`` (default ``"lcoe"``).
    """
    # G1 (Wave 2): multi-array sizing is evaluate-only for now -- the scan
    # grid (G7) does not yet know per-array decision variables.  Fail fast
    # instead of silently sweeping the pv_area scalar the arrays replaced.
    if getattr(project, "pv_arrays", ()):
        raise NotImplementedError(
            "pv_arrays is evaluate-only until G7 adds per-array sweep "
            "dimensions; use vfed evaluate for multi-array projects."
        )
    # user12 T5: one up-front legacy-cache notice instead of one per row.
    _precheck_legacy_cache_notice(project, cache_dir)
    ranges = dict(project.space.parameter_ranges)
    # F7: normalize top-level config name aliases (pv_area_m2 / battery_kwh)
    # to the sweep parameter names (pv_area / battery) before validation.
    for alias, canonical in _RANGE_ALIASES.items():
        if alias in ranges:
            if canonical in ranges:
                raise ValueError(
                    f"parameter_ranges contains both '{alias}' and "
                    f"'{canonical}' -- specify only one."
                )
            ranges[canonical] = ranges.pop(alias)
    objective = getattr(project.space, "objective", "lcoe")
    if objective not in _VALID_OBJECTIVES:
        raise ValueError(f"Unknown objective '{objective}'. " f"Valid: {sorted(_VALID_OBJECTIVES)}")

    # ── single-point evaluation ──────────────────────────────────────────
    if not ranges:
        engine = DesignEngine(cache_dir=cache_dir)
        sim = engine.run(project)
        s = sim.summary
        # P6-9: pass through the engine-computed economics so the single-point
        # best dict carries the same keys as a multi-point sweep row (LCOE /
        # capital / grid / PV indicators).  Column names match the sweep rows.
        best = {
            "currency": project.currency,
            "kwh_per_kg_fresh": sim["kwh_per_kg_fresh"],
            "annual_load_kwh": sim["annual_load_kwh"],
            "biomass_kg": sim["biomass_kg"],
            "lcoe": s.get("lcoe"),
            "cost_per_kg_fresh": s.get("specific_cost_per_kg"),
            "capital_total": s.get("capital_total"),
            "annual_om": s.get("annual_om"),
            "annual_grid_cost": s.get("annual_grid_cost_net", 0.0),
            "annual_pv_generation": s.get("pv_generation_kwh", 0.0),
            "annual_grid_import": s.get("grid_import_kwh", 0.0),
            "annual_grid_export": s.get("grid_export_kwh", 0.0),
            "battery_cycles": s.get("battery_cycles", 0.0),
        }
        # P1-2: evaluate-parity + investment columns on the single-point row
        # (user7 audit: sweep CSV and evaluate summary.csv must not diverge).
        best["grid_independence_pct"] = s.get("grid_independence_pct", 0.0)
        best["pv_self_consumption_rate"] = s.get("pv_self_consumption_rate", 0.0)
        _load = np.asarray(sim["load"], dtype=float)
        _hours = np.asarray(sim["weather"]["hour"], dtype=int)
        _es = _build_energy_system(project)
        # annual_savings: bill savings vs the all-grid baseline (excludes O&M).
        # NOTE: engine's summary annual_grid_cost_net is rounded to 2 dp, so
        # for an enabled system the savings carry that (±0.005) rounding;
        # when the config IS the baseline (pv=0 & battery=0) the savings are
        # exactly zero by construction.
        # P0-1 (D3): baseline via the shared Tariff.baseline_annual_cost --
        # includes the demand charge on load peaks, matching the annual_cost
        # side.  Charge off -> pure energy term, bit-identical to before.
        _baseline = _es.tariff.baseline_annual_cost(
            _load, _hours, months=sim["weather"].get("month")
        )
        _grid_only = float(project.pv_area_m2) <= 0.0 and float(project.battery_kwh) <= 0.0
        _sav = 0.0 if _grid_only else _baseline - s.get("annual_grid_cost_net", 0.0)
        # P1-2 incremental economics vs the no-PV/no-battery baseline (see
        # the assumptions block above _annuity_factor).
        _cap0 = _total_capital(project, float(project.pv_area_m2), float(project.battery_kwh))
        _dcap = _cap0["PV"] + _cap0["Battery"]
        # F1 (round 21): payback = incremental capital vs the no-PV/no-battery
        # baseline / bill savings — computed from the project capital config,
        # replacing the legacy hidden-unit-price capital (C_pv/c_energy) that
        # user13 could not reconcile with any CSV column (6.49 yr vs 32.2 yr).
        # The baseline PV+battery capital at zero size is 0 for all
        # size-proportional modes; a fixed direct cost cancels against itself.
        _cap_base = _total_capital(project, 0.0, 0.0)
        _dcap_base = _cap_base["PV"] + _cap_base["Battery"]
        best["annual_savings"] = _sav
        best["payback_period"] = (_dcap - _dcap_base) / _sav if _sav > 0 else float("inf")
        _dsav = (
            0.0
            if _grid_only
            else _baseline
            - (s.get("annual_grid_cost_net", 0.0) + project.opex.maintenance_pct * _dcap)
        )
        _cycles = s.get("battery_cycles", 0.0)
        _life = (
            project.battery.cycle_life / _cycles if _cycles > 0.0 else None
        )  # None -> no replacement (matches EnergySystem's no-cycling case)
        _repl = _battery_replacement_pv(
            _cap0["Battery"], _life, float(_es.lifetime), project.interest_rate
        )
        best["delta_capital"] = _dcap
        best["delta_annual_savings"] = _dsav
        best["npv_25yr"] = _incremental_npv(
            _dcap, _dsav, project.interest_rate, float(_es.lifetime), _repl
        )
        best["irr_pct"] = (
            _incremental_irr(_dcap, _dsav, float(_es.lifetime), _cap0["Battery"], _life) * 100.0
        )
        return {"results": None, "best": best}

    _validate_ranges(ranges)

    # ── split building vs PVBES params ────────────────────────────────────
    building_names = [k for k in ranges if k not in _PVBES_PARAMS]
    pvb_names = [k for k in ranges if k in _PVBES_PARAMS]

    # ── PV / battery grids ────────────────────────────────────────────────
    pv_areas = [0.0]
    bats = [0.0]
    if "pv_area" in ranges:
        r = ranges["pv_area"]
        pv_areas = list(np.arange(r[0], r[1] + 1e-9, r[2]))
    if "battery" in ranges:
        r = ranges["battery"]
        bats = list(np.arange(r[0], r[1] + 1e-9, r[2]))

    # ── building combos ───────────────────────────────────────────────────
    if building_names:
        building_arrays = [
            np.arange(ranges[n][0], ranges[n][1] + 1e-9, ranges[n][2]) for n in building_names
        ]
        building_combos = list(itertools.product(*building_arrays))
    else:
        building_combos = [()]

    # ── setup ─────────────────────────────────────────────────────────────
    engine = DesignEngine(cache_dir=cache_dir)
    es = _build_energy_system(project) if pvb_names else None

    rows: List[dict] = []
    best: Optional[dict] = None

    for b_combo in building_combos:
        overrides = dict(zip(building_names, b_combo)) if building_names else {}
        p = _override_project(project, overrides) if overrides else project

        sim = engine.run(p)
        kwh_fresh = sim["kwh_per_kg_fresh"]
        annual_load = sim["annual_load_kwh"]
        biomass_kg = sim["biomass_kg"]
        base = dict(zip(building_names, b_combo)) if building_names else {}

        # P1-2: baseline grid bill for the incremental investment metrics —
        # the same building served entirely from the grid (pv=0, battery=0),
        # priced at the project tariff.  Constant per building combo (the
        # sweep only overrides building/PVBES sizing, never the tariff).
        _load_arr = np.asarray(sim["load"], dtype=float)
        _hours_arr = np.asarray(sim["weather"]["hour"], dtype=int)
        # G12: month labels drive the demand charge.  The real engine always
        # provides weather["month"]; stub/legacy sim dicts may not — pass
        # None then and let Tariff fail fast ONLY if a demand charge is
        # actually configured (months=None + active rate raises inside
        # annual_cost, preserving the fail-fast gate at the point of use).
        _months_arr = sim["weather"].get("month")
        _tariff = Tariff(
            hourly_prices=list(project.tariff.hourly_prices),
            export_price=project.tariff.export_price,
            export_limit_kw=project.tariff.export_limit_kw,  # G12
            demand_charge_per_kw=project.tariff.demand_charge_per_kw,  # G12
        )
        baseline_grid_cost = _tariff.baseline_annual_cost(
            _load_arr,
            _hours_arr,
            months=(np.asarray(_months_arr, dtype=int) if _months_arr is not None else None),
            dt=1.0,  # T2 (B8-2): hourly arrays, cadence stated at the call
        )
        # F1 (round 21): payback baseline capital for this building combo —
        # the same config priced at pv=0 / battery=0.  Pure config arithmetic
        # (no simulation), so it works whether or not the scan grid contains
        # a (0, 0) row.  With size-proportional pricing (per_kwp / per_kwh /
        # legacy fallback) this is exactly 0; a fixed direct-mode cost cancels
        # against itself in the delta.
        _cap_base = _total_capital(p, 0.0, 0.0)
        _dcap_base = _cap_base["PV"] + _cap_base["Battery"]

        if pvb_names:
            for A_pv in pv_areas:
                for E_bat in bats:
                    m = es.calculate_metrics(
                        [A_pv, E_bat],
                        sim["weather"],
                        sim["load"],
                        dt=1.0,  # T2 (B8-2): hourly arrays, cadence stated at the call
                        # Mid-life degradation year: LCOE uses CRF over the
                        # lifetime, so pair it with the average (mid-life)
                        # PV output rather than pristine first-year output.
                        year=es.lifetime // 2,
                    )
                    cap = _total_capital(p, A_pv, E_bat)
                    annual_cap = _annualized_capital(p, cap, m.get("battery_life_years"))
                    annual_water_m3 = float(sim.summary.get("annual_water_m3", 0.0))
                    annual_om = (
                        p.opex.maintenance_pct * cap["total"]
                        + p.opex.water_cost_per_m3 * annual_water_m3
                        + p.opex.labor_cost_per_year
                        + p.opex.misc_opex_per_year
                    )
                    net_grid = m["annual_grid_cost"]
                    lcoe = _compute_lcoe(annual_cap, annual_om, net_grid, annual_load)
                    cost_kg = _compute_cost_per_kg_fresh(
                        annual_cap, annual_om, net_grid, biomass_kg, p.growth.dry_matter_fraction
                    )

                    # P1-2 ②: incremental economics vs the no-PV/no-battery
                    # baseline (assumptions: see the block above
                    # _annuity_factor — 25-yr horizon, constant tariff and
                    # mid-life PV output, battery replaced at its cycle-life
                    # year, discount = interest_rate, O&M on delta capital).
                    delta_capital = cap["PV"] + cap["Battery"]
                    delta_savings = baseline_grid_cost - (
                        net_grid + p.opex.maintenance_pct * delta_capital
                    )
                    _life = m.get("battery_life_years")
                    _repl = _battery_replacement_pv(
                        cap["Battery"], _life, float(es.lifetime), p.interest_rate
                    )

                    row = {
                        **base,
                        "currency": p.currency,
                        "pv_area": A_pv,
                        "battery_kwh": E_bat,
                        "lcoe": lcoe,
                        "cost_per_kg_fresh": cost_kg,
                        "kwh_per_kg_fresh": kwh_fresh,
                        "capital_total": cap["total"],
                        "capital_led": cap["LED"],
                        "capital_hvac": cap["HVAC"],
                        "capital_deh": cap["DEH"],
                        "capital_pv": cap["PV"],
                        "capital_battery": cap["Battery"],
                        "capital_equipment": cap["Equipment"],
                        "capital_envelope": cap["Envelope"],
                        "annual_capital": annual_cap,
                        "annual_om": annual_om,
                        "annual_grid_cost": net_grid,
                        "annual_load_kwh": annual_load,
                        "biomass_kg": biomass_kg,
                        "annual_pv_generation": m["annual_pv_generation"],
                        "annual_grid_import": m["annual_grid_import"],
                        "annual_grid_export": m["annual_grid_export"],
                        "battery_cycles": m["battery_cycles"],
                        # P1-2 ①: evaluate-parity columns (same names /
                        # rounding as engine.py's summary.csv so user scripts
                        # stop hitting KeyError across the two tables).
                        "grid_independence_pct": round(
                            (1.0 - m["annual_grid_import"] / max(annual_load, 1e-6)) * 100.0, 1
                        ),
                        "pv_self_consumption_rate": round(float(m["pv_self_consumption_rate"]), 4),
                        # annual_savings: bill savings vs the all-grid
                        # baseline (excludes O&M; legacy EnergySystem scope).
                        # F1 (round 21): payback_period is now the INCREMENTAL
                        # definition (PV+battery capital vs the same at
                        # pv=0/battery=0) / annual_savings — replacing the
                        # legacy passthrough that priced the numerator with
                        # the hidden unit prices C_pv / c_energy.
                        "annual_savings": m["annual_savings"],
                        "payback_period": (
                            (delta_capital - _dcap_base) / m["annual_savings"]
                            if m["annual_savings"] > 0
                            else float("inf")
                        ),
                        # P1-2 ②: incremental (corrected) investment metrics.
                        "delta_capital": delta_capital,
                        "delta_annual_savings": delta_savings,
                        "npv_25yr": _incremental_npv(
                            delta_capital,
                            delta_savings,
                            p.interest_rate,
                            float(es.lifetime),
                            _repl,
                        ),
                        "irr_pct": _incremental_irr(
                            delta_capital, delta_savings, float(es.lifetime), cap["Battery"], _life
                        )
                        * 100.0,
                    }
                    rows.append(row)
                    if best is None or row[objective] < best[objective]:
                        best = row
        else:
            # P6-2: building-only sweep — evaluate the project's FIXED
            # pv_area_m2 / battery_kwh instead of silently assuming grid-only
            # (was _total_capital(p, 0, 0) + net_grid=0.0).  Aligns the
            # multi-point row with the single-point engine path (which runs
            # the energy system at the fixed sizes).  P0-2: when no PV/battery
            # is configured, the full load is still grid import and is priced
            # at the project tariff — identical to the pvb-path's [0, 0] row
            # and to engine's grid-only economics.
            A_pv = float(p.pv_area_m2)
            E_bat = float(p.battery_kwh)
            if A_pv > 0.0 or E_bat > 0.0:
                if es is None:
                    es = _build_energy_system(project)
                m = es.calculate_metrics(
                    [A_pv, E_bat],
                    sim["weather"],
                    sim["load"],
                    dt=1.0,  # T2 (B8-2): hourly arrays, cadence stated at the call
                    year=es.lifetime // 2,
                )
                net_grid = m["annual_grid_cost"]
            else:
                m = None
                tariff = Tariff(
                    hourly_prices=list(project.tariff.hourly_prices),
                    export_price=project.tariff.export_price,
                    export_limit_kw=project.tariff.export_limit_kw,  # G12
                    demand_charge_per_kw=project.tariff.demand_charge_per_kw,  # G12
                )
                net_grid = tariff.annual_cost(
                    sim["load"],
                    np.zeros_like(sim["load"]),
                    np.asarray(sim["weather"]["hour"], dtype=int),
                    months=(
                        np.asarray(sim["weather"]["month"], dtype=int)
                        if "month" in sim["weather"]
                        else None
                    ),
                    dt=1.0,  # T2 (B8-2): hourly arrays, cadence stated at the call
                )["net_grid_cost"]
            cap = _total_capital(p, A_pv, E_bat)
            annual_cap = _annualized_capital(p, cap, (m or {}).get("battery_life_years"))
            annual_water_m3 = float(sim.summary.get("annual_water_m3", 0.0))
            annual_om = (
                p.opex.maintenance_pct * cap["total"]
                + p.opex.water_cost_per_m3 * annual_water_m3
                + p.opex.labor_cost_per_year
                + p.opex.misc_opex_per_year
            )
            lcoe = _compute_lcoe(annual_cap, annual_om, net_grid, annual_load)
            cost_kg = _compute_cost_per_kg_fresh(
                annual_cap, annual_om, net_grid, biomass_kg, p.growth.dry_matter_fraction
            )

            # P1-2 ②: incremental economics.  When m is None the config IS
            # the baseline (pv=0 & battery=0): zero delta -> NPV 0.0, IRR
            # NaN (undefined), exactly the grid-only semantics of engine.py.
            _life = (m or {}).get("battery_life_years")
            _years = float(es.lifetime) if es is not None else 25.0
            delta_capital = cap["PV"] + cap["Battery"]
            delta_savings = baseline_grid_cost - (net_grid + p.opex.maintenance_pct * delta_capital)
            _repl = _battery_replacement_pv(cap["Battery"], _life, _years, p.interest_rate)
            # F1 (round 21): incremental payback (see the pvb branch above);
            # _dcap_base was computed per building combo next to
            # baseline_grid_cost.
            _row_sav = m["annual_savings"] if m is not None else 0.0

            row = {
                **base,
                "currency": p.currency,
                "lcoe": lcoe,
                "cost_per_kg_fresh": cost_kg,
                "kwh_per_kg_fresh": kwh_fresh,
                "capital_total": cap["total"],
                "capital_led": cap["LED"],
                "capital_hvac": cap["HVAC"],
                "capital_deh": cap["DEH"],
                "capital_pv": cap["PV"],
                "capital_battery": cap["Battery"],
                "capital_equipment": cap["Equipment"],
                "capital_envelope": cap["Envelope"],
                "annual_capital": annual_cap,
                "annual_om": annual_om,
                "annual_grid_cost": net_grid,
                "annual_load_kwh": annual_load,
                "biomass_kg": biomass_kg,
                # P1-2 ①: evaluate-parity columns (0/inf when the config is
                # the grid-only baseline, matching engine.py's summary).
                "grid_independence_pct": (
                    round((1.0 - m["annual_grid_import"] / max(annual_load, 1e-6)) * 100.0, 1)
                    if m is not None
                    else 0.0
                ),
                "pv_self_consumption_rate": (
                    round(float(m["pv_self_consumption_rate"]), 4) if m is not None else 0.0
                ),
                "annual_savings": m["annual_savings"] if m is not None else 0.0,
                # F1 (round 21): incremental payback = (PV+battery capital vs
                # the same at pv=0/battery=0) / annual_savings.
                "payback_period": (
                    (delta_capital - _dcap_base) / _row_sav if _row_sav > 0 else float("inf")
                ),
                "delta_capital": delta_capital,
                "delta_annual_savings": delta_savings,
                "npv_25yr": _incremental_npv(
                    delta_capital, delta_savings, p.interest_rate, _years, _repl
                ),
                "irr_pct": _incremental_irr(
                    delta_capital, delta_savings, _years, cap["Battery"], _life
                )
                * 100.0,
            }
            if m is not None:
                row.update(
                    {
                        "annual_pv_generation": m["annual_pv_generation"],
                        "annual_grid_import": m["annual_grid_import"],
                        "annual_grid_export": m["annual_grid_export"],
                        "battery_cycles": m["battery_cycles"],
                    }
                )
            rows.append(row)
            if best is None or row[objective] < best[objective]:
                best = row

    results = pd.DataFrame(rows) if rows else pd.DataFrame()
    if not results.empty and objective in results.columns:
        # stable kind: equal-objective rows keep scan order, so two
        # identical sweep_design() calls return an identical row order
        # (same convention as optimize.py).
        results = results.sort_values(objective, kind="stable")
    return {"results": results, "best": best, "objective": objective}
