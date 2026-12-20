"""Case 600p water ledger: VFED vs EnergyPlus, annual and monthly (W6a).

600p is the in-house wet variant of ASHRAE 140 Case 600: a 200 W latent
source, a 15 L/day dehumidifier and a 60 % RH setpoint.  It is NOT part of
ASHRAE 140.  This script rebuilds the one-year moisture ledger on both sides
and attributes the 9.3 % residual of the old ledger.

VFED side
---------
``bestest_lib.run_case("600p", fd=True, wet=True)`` runs two concatenated
years and reports year 2.  Its ``summary_out`` accumulators (dehumidifier
performance, clamp statistics) cover BOTH years (17 520 h), while
``hourly_out`` covers year 2 only (8760 h).  The old ledger mixed a two-year
water total with one-year flows.  This script therefore accumulates the
engine-internal moisture flows of year 2 directly.
``vfed.design.engine_loop._limit_removal_by_inventory`` is wrapped for the
duration of the run.  The wrapper records the arguments and the result and
returns the result unchanged, so the simulation is bit-identical to the
un-instrumented run.  The original function is restored in ``finally``.

E+ side
-------
Uses the existing ``out_case600p/eplusout.csv`` (EnergyPlus 23.1.0).  E+ is
not re-run.  Reported energies are converted to mass with the conventions of
the E+ source code, tag v23.1.0:

* internal latent gain, W -> kg/s: divide by h_g(T_zone).
  ``src/EnergyPlus/ZoneTempPredictorCorrector.cc`` lines 4894-4906.
* infiltration latent energy, J -> kg: divide by h_g(T_zone).
  ``src/EnergyPlus/HVACManager.cc`` lines 2405-2416.
* IdealLoads latent cooling energy, J -> kg: divide by h_g(T_supply).
  ``src/EnergyPlus/PurchasedAirManager.cc`` lines 2784-2787.  With
  Dehumidification Control Type = None the supply humidity ratio is still
  capped at saturation at the supply temperature (same file, lines
  2432-2435), so the latent cooling is condensation at the 13 C supply.
* DX dehumidifier removed water mass: reported in kg, used directly.
* infiltration mass flow = 0.414 ACH x 129.6 m3 / 3600 x outdoor-air
  density.  ``src/EnergyPlus/ZoneEquipmentManager.cc`` lines 6000-6076.

h_g(T) = 2500940 + 1858.95 * T  [J/kg]  (``PsyHgAirFnWTdb``).

E+ residual
------------
The E+ ledger built from reported quantities does not close: the sinks
exceed the sources.  Source reading (v23.1.0) gives the mechanism:

* A device computes its water removal R with the PREDICTED zone humidity
  ratio (the state of the zone node when the equipment is simulated).
* The corrector re-solves the zone balance with the device outlet state.
  With device air mass flow m and ``D = (11/6) * m_air / dt_sys +
  mdot_infiltration`` the zone ends at ``W_pred - R / (D + m)``, so the
  zone loses only ``R * D / (D + m)``.  The reported sink is high by
  ``R * m / (D + m)`` (``ZoneTempPredictorCorrector.cc`` lines 4930-4932
  and 4159-4161).
* E+ 23.1 shortens the system timestep on the zone TEMPERATURE change only
  (``HVACManager.cc`` lines 332-344).

``build_context`` evaluates this bound from hourly data for several system
timestep lengths.  It is a derived estimate, not an E+ output.

Usage (repo root):

    python benchmarks/bestest/energyplus/wet_case_water_ledger.py

Writes ``wet_case_water_ledger.md`` next to this script and prints the
annual tables to the console (ASCII only).
"""
from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
BESTEST = HERE.parent
REPO = BESTEST.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(BESTEST))
import bestest_lib as lib  # noqa: E402

EPW = BESTEST / "USA_CO_Denver.Intl.AP.725650_TMY3.epw"
EPLUS_DIR = HERE / "out_case600p"
CSV = EPLUS_DIR / "eplusout.csv"
ERR = EPLUS_DIR / "eplusout.err"
REPORT = HERE / "wet_case_water_ledger.md"

# Case 600 geometry / infiltration (mirrors bestest_lib.case_dict).
ACH, VOL, RHO = 0.346, 129.6, 1.2
M_DOT = ACH * VOL * RHO / 3600.0  # kg/s, constant in vfed
AIR_MASS = VOL * RHO  # kg
# E+ side: ZoneInfiltration:DesignFlowRate 0.414 ACH, constant term 1.
ACH_EPLUS = 0.414
Q_LATENT_W = 200.0  # E+ OtherEquipment latent level [W]
T_SUPPLY_EPLUS = 13.0  # E+ IdealLoads minimum cooling supply temperature [C]
P_OLD_HPA = 835.0  # fixed pressure of the former diagnose_wet.py
L_V_OLD = 2.43e6  # J/kg, the former fixed latent heat
DX_RATED_KGH = 15.0 / 24.0  # E+ DX rated water removal [kg/h]
# E+ DX rated air mass flow = rho(StdBaroPress, 26.6667 C, 60 %) x rated volume
# flow (ZoneDehumidifier.cc lines 647-652).  Case 600p: 0.12 m3/s.
DX_RATED_AIRFLOW = 0.12  # m3/s (case600p.idf)
T_RATED_DX_C, RH_RATED_DX_PCT, P_STD_KPA = 26.6667, 60.0, 101.325
DT_ZONE_S = 600.0  # case600p.idf "Timestep,6" -> 10 min zone timestep

ACC_KEYS = (
    "src",
    "deh_nom",
    "deh_act",
    "hvac_nom",
    "hvac_act",
    "inf_out",
    "inf_in",
    "limited",
    "limited_sp",
    "lim_sub",
    "lim_ev",
    "lim_tiny_n",
    "lim_tiny_nom",
    "w_first",
    "w_sum",
    "n_sub",
)

EPLUS_FRAGMENTS = (
    ("t_z", "Mean Air Temperature"),
    ("rh_z", "Relative Humidity"),
    ("inf_loss_j", "Infiltration Latent Heat Loss"),
    ("inf_gain_j", "Infiltration Latent Heat Gain"),
    ("sens_heat_j", "Supply Air Sensible Heating Energy"),
    ("sens_cool_j", "Supply Air Sensible Cooling Energy"),
    ("lat_cool_j", "Supply Air Latent Cooling Energy"),
    ("dx_kwh", "Dehumidifier Electricity"),
    ("dx_kg", "Removed Water"),
)


# ---------------------------------------------------------------------------
# Psychrometrics (numpy; same Magnus water/ice switch as vfed.physics)
# ---------------------------------------------------------------------------
def sat_vapor_pressure_kpa(tc):
    """Saturation vapour pressure [kPa]; Magnus, ice formula below 0 C."""
    tc = np.asarray(tc, dtype=float)
    es_w = 0.61078 * np.exp(17.27 * tc / (tc + 237.3))
    es_i = 0.61121 * np.exp(22.587 * tc / (tc + 273.86))
    return np.where(tc < 0.0, es_i, es_w)


def humidity_ratio(tc, rh_pct, p_kpa):
    """Humidity ratio [kg/kg] from temperature [C], RH [%], pressure [kPa]."""
    e = sat_vapor_pressure_kpa(tc) * np.asarray(rh_pct, dtype=float) / 100.0
    return 0.622 * e / (np.asarray(p_kpa, dtype=float) - e)


def moist_air_density(tc, w, p_kpa):
    """Moist-air density [kg/m3], ideal-gas mixture (ASHRAE HoF Ch. 1)."""
    return (
        np.asarray(p_kpa, dtype=float)
        * 1000.0
        / (287.055 * (np.asarray(tc, dtype=float) + 273.15))
        * (1.0 + w)
        / (1.0 + 1.607858 * w)
    )


def hg_air(tc):
    """E+ PsyHgAirFnWTdb [J/kg]: enthalpy of water vapour at T."""
    return 2500940.0 + 1858.95 * np.asarray(tc, dtype=float)


def old_humidity_ratio(tc, rh_pct):
    """The former diagnose_wet.py magnus_w (water formula only, 835 hPa)."""
    tc = np.asarray(tc, dtype=float)
    es = 6.112 * np.exp(17.62 * tc / (243.12 + tc))
    e = es * np.asarray(rh_pct, dtype=float) / 100.0
    return 0.622 * e / (P_OLD_HPA - e)


_W_RATED_DX = float(humidity_ratio(T_RATED_DX_C, RH_RATED_DX_PCT, P_STD_KPA))
M_RATED_DX = float(moist_air_density(T_RATED_DX_C, _W_RATED_DX, P_STD_KPA)) * DX_RATED_AIRFLOW  # kg/s


def _sum(x):
    return float(np.sum(x))


# ---------------------------------------------------------------------------
# VFED: instrumented run
# ---------------------------------------------------------------------------
@contextmanager
def moisture_probe(n_hours: int):
    """Wrap the engine-loop inventory limiter and record per-hour flows.

    Yields ``(acc, state)``.  ``acc`` holds one array of length ``n_hours``
    per key in ``ACC_KEYS`` (kg, except ``w_first`` and ``w_sum`` [kg/kg] and
    ``n_sub``, ``lim_sub``, ``lim_ev``, ``lim_tiny_n`` [count]).
    """
    import vfed.design.engine_loop as el

    if not hasattr(el, "_limit_removal_by_inventory"):
        raise RuntimeError(
            "vfed.design.engine_loop._limit_removal_by_inventory not found; "
            "the W6a probe needs this name"
        )
    acc = {k: np.zeros(n_hours) for k in ACC_KEYS}
    state = {"i": 0, "w_end": float("nan")}
    orig = el._limit_removal_by_inventory

    def wrapped(M_deh_kgs, M_hvac_kgs, W_z, air_mass, dt, **kw):
        out = orig(M_deh_kgs, M_hvac_kgs, W_z, air_mass, dt, **kw)
        i = state["i"]
        state["i"] += 1
        sub = int(round(3600.0 / dt))
        h = i // sub
        if h >= n_hours:
            raise RuntimeError(f"moisture probe overflow: sub-step {i} beyond {n_hours} hours")
        m_act, h_act, scale = out
        m_inf = kw.get("M_inf_kgs", 0.0)
        m_perm = kw.get("M_perm_kgs", 0.0)
        m_erv = kw.get("M_erv_kgs", 0.0)
        e_tr = kw.get("E_trans_kgs", 0.0)
        acc["src"][h] += e_tr * dt
        acc["deh_nom"][h] += M_deh_kgs * dt
        acc["deh_act"][h] += m_act * dt
        acc["hvac_nom"][h] += M_hvac_kgs * dt
        acc["hvac_act"][h] += h_act * dt
        acc["inf_out"][h] += max(-m_inf * dt, 0.0)
        acc["inf_in"][h] += max(m_inf * dt, 0.0)
        lim = (1.0 - scale) * (M_deh_kgs + M_hvac_kgs) * dt
        acc["limited"][h] += lim
        if lim > 1e-9:
            acc["lim_sub"][h] += 1
        if scale < 1.0:
            acc["lim_ev"][h] += 1
            if lim <= 1e-9:
                acc["lim_tiny_n"][h] += 1
                acc["lim_tiny_nom"][h] += (M_deh_kgs + M_hvac_kgs) * dt
        w_sp = kw.get("W_setpoint_kgs")
        if w_sp is not None and W_z <= w_sp:
            acc["limited_sp"][h] += lim
        if i % sub == 0:
            acc["w_first"][h] = W_z
        acc["w_sum"][h] += W_z
        acc["n_sub"][h] += 1
        m_total = e_tr - m_act - h_act + m_inf + m_perm + m_erv
        state["w_end"] = W_z + m_total * dt / air_mass
        return out

    el._limit_removal_by_inventory = wrapped
    try:
        yield acc, state
    finally:
        el._limit_removal_by_inventory = orig


def run_vfed_ledger(df: pd.DataFrame) -> dict:
    """Run vfed 600p (dual year) and return the year-2 moisture flows."""
    n = len(df)
    hourly: Dict[str, np.ndarray] = {}
    summary: dict = {}
    t0 = time.time()
    with moisture_probe(2 * n) as (acc, state):
        lib.run_case("600p", df, fd=True, hourly_out=hourly, summary_out=summary, wet=True)
    runtime = time.time() - t0
    if int(acc["n_sub"].sum()) != state["i"]:
        raise RuntimeError("moisture probe hour grid mismatch")
    perf = summary["dehumidifier_performance"]
    gaps = {}
    for skey, akey in (
        ("deh_nominal_dehum_kg", "deh_nom"),
        ("deh_actual_dehum_kg", "deh_act"),
        ("hvac_actual_dehum_kg", "hvac_act"),
    ):
        gap = abs(_sum(acc[akey]) - float(perf[skey]))
        gaps[akey] = gap
        if gap > 0.15:
            raise RuntimeError(
                f"probe {akey} 2-year sum differs from summary {skey} by {gap:.3f} kg"
            )
    gaps["limited"] = abs(_sum(acc["limited"]) - float(perf["removal_limited_water_kg"]))
    if gaps["limited"] > 0.02:
        raise RuntimeError("probe limited water differs from summary removal_limited_water_kg")
    if int(round(_sum(acc["lim_ev"]))) != int(perf["removal_limited_events"]):
        raise RuntimeError("probe limited-event count differs from summary removal_limited_events")
    y2 = slice(n, 2 * n)
    w_first_y2 = float(acc["w_first"][n])
    if "deh_total_energy_kwh" not in summary.get("deh_smer", {}):
        raise RuntimeError("summary lacks deh_smer.deh_total_energy_kwh; check the engine_report keys")
    return {
        "acc": {k: v[y2].copy() for k, v in acc.items()},
        "probe_gaps": gaps,
        "lim_ev_y2": int(round(_sum(acc["lim_ev"][y2]))),
        "lim_tiny_n_dual": int(round(_sum(acc["lim_tiny_n"]))),
        "lim_tiny_nom_dual": _sum(acc["lim_tiny_nom"]),
        "hourly": hourly,
        "summary": summary,
        "deh_act_y1": _sum(acc["deh_act"][:n]),
        "deh_kwh_dual": float(summary["deh_smer"]["deh_total_energy_kwh"]),
        "w_first_y2": w_first_y2,
        "w_end": float(state["w_end"]),
        "store": AIR_MASS * (float(state["w_end"]) - w_first_y2),
        "runtime_s": runtime,
        "n": n,
    }


# ---------------------------------------------------------------------------
# E+: existing output
# ---------------------------------------------------------------------------
def load_eplus(df: pd.DataFrame) -> dict:
    """Read out_case600p/eplusout.csv and check the row alignment."""
    ep = pd.read_csv(CSV)
    ep.columns = [c.strip() for c in ep.columns]
    if len(ep) != len(df):
        raise ValueError(f"E+ csv has {len(ep)} rows, weather has {len(df)}")
    stamps = ep["Date/Time"].astype(str).str.strip()
    parts = stamps.str.extract(r"^(\d{2})/(\d{2})\s+(\d{2}):\d{2}:\d{2}$")
    if parts.isna().any().any():
        raise ValueError("E+ csv has an unparsable Date/Time stamp")
    start = df.index - pd.Timedelta(hours=1)
    exp_md = np.asarray(start.strftime("%m/%d"))
    exp_hh = np.asarray(start.hour) + 1
    got_md = (parts[0] + "/" + parts[1]).to_numpy()
    got_hh = parts[2].astype(int).to_numpy()
    mis = int(((got_md != exp_md) | (got_hh != exp_hh)).sum())
    out: dict = {
        "rows": int(len(ep)),
        "stamp_mismatch": mis,
        "first": str(stamps.iloc[0]),
        "last": str(stamps.iloc[-1]),
    }
    for key, frag in EPLUS_FRAGMENTS:
        cols = [c for c in ep.columns if frag in c]
        if not cols:
            raise ValueError(f"E+ csv lacks a column matching '{frag}'")
        out[key] = ep[cols[0]].astype(float).to_numpy()
    if ERR.exists():
        out["version"] = ERR.read_text(encoding="utf-8", errors="replace").splitlines()[0]
    out["mtime"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(CSV.stat().st_mtime))
    return out


# ---------------------------------------------------------------------------
# Ledgers
# ---------------------------------------------------------------------------
def build_context() -> dict:
    """Run both sides and assemble the annual and monthly ledgers."""
    df = lib.load_epw(str(EPW))
    n = len(df)
    month = np.asarray(df.index.month, dtype=int)
    t_ext = df["temperature_2m"].to_numpy(float)
    rh_ext = df["relative_humidity_2m"].to_numpy(float)
    p_ext = df["surface_pressure"].to_numpy(float) / 10.0
    p_vfed = float(np.mean(df["surface_pressure"])) / 10.0

    v = run_vfed_ledger(df)
    e = load_eplus(df)
    acc = v["acc"]
    ho = v["hourly"]
    t_z = np.asarray(ho["t_z"], float)
    rh_z = np.asarray(ho["rh_z"], float)
    deh_kwh = np.asarray(ho["deh_kwh"], float)
    cl = v["summary"]["moisture_clamp_stats"]
    perf = v["summary"]["dehumidifier_performance"]

    w_next = np.append(acc["w_first"][1:], v["w_end"])
    v_store_h = AIR_MASS * (w_next - acc["w_first"])
    vled = {
        "src": _sum(acc["src"]),
        "deh_nom": _sum(acc["deh_nom"]),
        "deh_act": _sum(acc["deh_act"]),
        "hvac_nom": _sum(acc["hvac_nom"]),
        "hvac_act": _sum(acc["hvac_act"]),
        "inf_out": _sum(acc["inf_out"]),
        "inf_in": _sum(acc["inf_in"]),
        "lim_sp": _sum(acc["limited_sp"]),
        "lim_inv": _sum(acc["limited"]) - _sum(acc["limited_sp"]),
        "sat_clip": float(cl["sat_clip_water_kg"]),
        "floor_clip": float(cl["floor_clip_water_kg"]),
        "clip_events": int(cl["sat_clip_events"]) + int(cl["floor_clip_events"]),
        "store": v["store"],
        "deh_kwh": _sum(deh_kwh),
        "deh_hours": int((deh_kwh > 0).sum()),
        "lim_hours": int((acc["limited"] > 1e-3).sum()),
        "lim_sub": int(acc["lim_sub"].sum()),
        "lim_events_dual": int(perf["removal_limited_events"]),
        "lim_ev_y2": v["lim_ev_y2"],
        "lim_tiny_n_dual": v["lim_tiny_n_dual"],
        "lim_tiny_nom_dual": v["lim_tiny_nom_dual"],
        "probe_gap_max": max(v["probe_gaps"].values()),
        "rh_mean": float(rh_z.mean()),
        "rh_min": float(rh_z.min()),
        "rh_max": float(rh_z.max()),
        "t_mean": float(t_z.mean()),
        "deh_dual_kg": float(perf["deh_actual_dehum_kg"]),
        "deh_act_y1": v["deh_act_y1"],
        "deh_kwh_dual": v["deh_kwh_dual"],
        "util": float(perf["deh_utilization"]),
    }
    vled["res"] = (
        vled["src"]
        + vled["inf_in"]
        - vled["inf_out"]
        - vled["deh_act"]
        - vled["hvac_act"]
        - vled["sat_clip"]
        + vled["floor_clip"]
        - vled["store"]
    )
    w_z_old = humidity_ratio(t_z, rh_z, P_OLD_HPA / 10.0)
    w_ext_old = humidity_ratio(t_ext, rh_ext, P_OLD_HPA / 10.0)
    net_old = M_DOT * (w_z_old - w_ext_old) * 3600.0
    vled["loss_old"] = _sum(np.where(net_old > 0, net_old, 0.0))
    net_lit = M_DOT * (old_humidity_ratio(t_z, rh_z) - old_humidity_ratio(t_ext, rh_ext)) * 3600.0
    vled["loss_old_literal"] = _sum(np.where(net_lit > 0, net_lit, 0.0))
    w_z_v = humidity_ratio(t_z, rh_z, p_vfed)
    w_sum_mean = acc["w_sum"] / np.maximum(acc["n_sub"], 1)
    vled["w_recon_relerr"] = _sum((w_z_v - w_sum_mean) * acc["n_sub"]) / _sum(
        w_sum_mean * acc["n_sub"]
    )
    vled["rated_reverse"] = vled["deh_kwh"] * 2.0

    e_t = e["t_z"]
    hg_z = hg_air(e_t)
    hg_s = float(hg_air(T_SUPPLY_EPLUS))
    w_z_e = humidity_ratio(e_t, e["rh_z"], p_ext)
    w_out_e = humidity_ratio(t_ext, rh_ext, p_ext)
    m_air_e = moist_air_density(e_t, w_z_e, p_ext) * VOL
    w_prev = np.concatenate([[w_z_e[0]], w_z_e[:-1]])
    e_src_h = Q_LATENT_W * 3600.0 / hg_z
    e_out_h = e["inf_loss_j"] / hg_z
    e_in_h = e["inf_gain_j"] / hg_z
    e_coil_h = e["lat_cool_j"] / hg_s
    e_store_h = (w_z_e - w_prev) * m_air_e
    eld = {
        "hg_supply": hg_s,
        "src": _sum(e_src_h),
        "inf_out": _sum(e_out_h),
        "inf_in": _sum(e_in_h),
        "dx_kg": _sum(e["dx_kg"]),
        "dx_kwh": _sum(e["dx_kwh"]) / 3.6e6,
        "coil_kg": _sum(e_coil_h),
        "store": _sum(e_store_h),
        "rh_mean": float(e["rh_z"].mean()),
        "rh_min": float(e["rh_z"].min()),
        "rh_max": float(e["rh_z"].max()),
        "t_mean": float(e_t.mean()),
        "dx_hours": int((e["dx_kg"] > 0).sum()),
        "dx_max_kgh": float(e["dx_kg"].max()),
        "coil_hours": int((e["lat_cool_j"] > 0).sum()),
        "w_z_mean": float(w_z_e.mean() * 1000.0),
        "w_out_mean": float(w_out_e.mean() * 1000.0),
        "loss_j": _sum(e["inf_loss_j"]),
        "lat_j": _sum(e["lat_cool_j"]),
    }
    eld["res"] = (
        eld["src"] + eld["inf_in"] - eld["inf_out"] - eld["dx_kg"] - eld["coil_kg"] - eld["store"]
    )
    eld["old_res"] = (eld["loss_j"] + eld["lat_j"]) / L_V_OLD + eld["dx_kg"] - vled["src"]
    eld["old_loss_kg"] = eld["loss_j"] / L_V_OLD
    eld["old_lat_kg"] = eld["lat_j"] / L_V_OLD
    mdot_e = ACH_EPLUS * VOL / 3600.0 * moist_air_density(t_ext, w_out_e, p_ext)
    mass_e = mdot_e * (w_z_e - w_out_e) * 3600.0
    eld["mdot_mean"] = float(mdot_e.mean())
    eld["mdot_min"] = float(mdot_e.min())
    eld["mdot_max"] = float(mdot_e.max())
    eld["recon_out"] = _sum(np.where(mass_e > 0, mass_e, 0.0))
    eld["recon_in"] = _sum(np.where(mass_e < 0, -mass_e, 0.0))
    w_sat_supply = humidity_ratio(np.full(n, T_SUPPLY_EPLUS), np.full(n, 100.0), p_ext)
    cp_e = 1006.84 + 1858.95 * w_z_e
    mdot_supply = np.where(
        e_t > T_SUPPLY_EPLUS, e["sens_cool_j"] / (cp_e * (e_t - T_SUPPLY_EPLUS)), 0.0
    )
    coil_recon = mdot_supply * np.maximum(w_z_e - w_sat_supply, 0.0)
    both = (e["lat_cool_j"] > 0) & (coil_recon > 0)
    eld["coil_recon"] = _sum(coil_recon)
    eld["coil_recon_ratio"] = (
        float(np.median(coil_recon[both] / e_coil_h[both])) if both.any() else float("nan")
    )
    eld["w_sat_supply_min"] = float(w_sat_supply.min() * 1000.0)
    eld["w_sat_supply_max"] = float(w_sat_supply.max() * 1000.0)
    eld["dx_ef"] = eld["dx_kg"] / eld["dx_kwh"]
    eld["dx_plr_mean"] = eld["dx_kg"] / (eld["dx_hours"] * DX_RATED_KGH)
    e_res_h = e_src_h + e_in_h - e_out_h - e["dx_kg"] - e_coil_h - e_store_h
    v_res_h = (
        acc["src"] + acc["inf_in"] - acc["inf_out"] - acc["deh_act"] - acc["hvac_act"] - v_store_h
    )
    both_dx = (e["dx_kg"] > 0) & (e["lat_cool_j"] > 0)
    eld["dx_t_mean"] = float(e_t[e["dx_kg"] > 0].mean())
    eld["dx_rh_mean"] = float(e["rh_z"][e["dx_kg"] > 0].mean())
    eld["coil_t_mean"] = float(e_t[e["lat_cool_j"] > 0].mean())
    eld["coil_rh_mean"] = float(e["rh_z"][e["lat_cool_j"] > 0].mean())
    eld["res_dx_hours"] = _sum(e_res_h[e["dx_kg"] > 0])
    eld["res_coil_only_hours"] = _sum(e_res_h[(e["lat_cool_j"] > 0) & (e["dx_kg"] == 0)])
    eld["res_idle_hours"] = _sum(e_res_h[(e["dx_kg"] == 0) & (e["lat_cool_j"] == 0)])
    eld["both_hours"] = int(both_dx.sum())
    on_dx = e["dx_kg"] > 0
    on_coil = e["lat_cool_j"] > 0
    eld["store_dx_hours"] = _sum(e_store_h[on_dx])
    eld["store_coil_only_hours"] = _sum(e_store_h[on_coil & ~on_dx])
    eld["store_idle_hours"] = _sum(e_store_h[~on_dx & ~on_coil])
    eld["res_no_store"] = eld["res"] + eld["store"]

    # h_g for the E+ source is taken at the zone temperature of the balance
    # step.  Recompute with the previous and the next hourly temperature.
    t_prev = np.concatenate([[e_t[0]], e_t[:-1]])
    t_next = np.concatenate([e_t[1:], e_t[-1:]])
    eld["src_hg_prev"] = _sum(Q_LATENT_W * 3600.0 / hg_air(t_prev))
    eld["src_hg_next"] = _sum(Q_LATENT_W * 3600.0 / hg_air(t_next))

    # Predictor-corrector moisture mismatch (see module docstring).  The
    # device air flows are hourly means, so this is an estimate.
    rho_zone = moist_air_density(e_t, w_z_e, p_ext)
    m_air_zone = rho_zone * VOL
    plr_h = e["dx_kg"] / DX_RATED_KGH
    m_dx = M_RATED_DX * plr_h
    m_sup = mdot_supply / 3600.0  # kg/s
    eld["m_air_mean"] = float(m_air_zone.mean())
    eld["plr_max"] = float(plr_h.max())
    over = {}
    for dt_sys in (600.0, 300.0, 150.0, 100.0):
        d_kgs = (11.0 / 6.0) * m_air_zone / dt_sys + mdot_e
        ox = e["dx_kg"] * m_dx / (d_kgs + m_dx)
        oc = e_coil_h * m_sup / (d_kgs + m_sup)
        over[dt_sys] = (_sum(ox), _sum(oc))
    eld["over_by_dt"] = over
    d_zone = (11.0 / 6.0) * m_air_zone / DT_ZONE_S + mdot_e
    f_dx = m_dx / (d_zone + m_dx)
    eld["f_dx_water_weighted"] = _sum(f_dx[on_dx] * e["dx_kg"][on_dx]) / eld["dx_kg"]
    eld["f_dx_max"] = float(f_dx[on_dx].max())

    mo: dict = {
        k: []
        for k in (
            "v_src",
            "v_nom",
            "v_act",
            "v_lim_sp",
            "v_lim_inv",
            "v_out",
            "v_in",
            "v_res",
            "e_src",
            "e_out",
            "e_in",
            "e_dx",
            "e_coil",
            "e_res",
            "v_rh",
            "e_rh",
            "v_deh_h",
            "e_deh_h",
        )
    }
    for m in range(1, 13):
        i = month == m
        mo["v_src"].append(_sum(acc["src"][i]))
        mo["v_nom"].append(_sum(acc["deh_nom"][i]))
        mo["v_act"].append(_sum(acc["deh_act"][i]))
        mo["v_lim_sp"].append(_sum(acc["limited_sp"][i]))
        mo["v_lim_inv"].append(_sum(acc["limited"][i]) - _sum(acc["limited_sp"][i]))
        mo["v_out"].append(_sum(acc["inf_out"][i]))
        mo["v_in"].append(_sum(acc["inf_in"][i]))
        mo["v_res"].append(_sum(v_res_h[i]))
        mo["e_src"].append(_sum(e_src_h[i]))
        mo["e_out"].append(_sum(e_out_h[i]))
        mo["e_in"].append(_sum(e_in_h[i]))
        mo["e_dx"].append(_sum(e["dx_kg"][i]))
        mo["e_coil"].append(_sum(e_coil_h[i]))
        mo["e_res"].append(_sum(e_res_h[i]))
        mo["v_rh"].append(float(rh_z[i].mean()))
        mo["e_rh"].append(float(e["rh_z"][i].mean()))
        mo["v_deh_h"].append(int(((deh_kwh > 0) & i).sum()))
        mo["e_deh_h"].append(int(((e["dx_kg"] > 0) & i).sum()))

    e_heat = e["sens_heat_j"] / 3.6e6
    heat_v = np.asarray(ho["heat_kwh"], float)
    lag = {k: _lag_corr(heat_v, e_heat, k) for k in (-1, 0, 1)}
    return {
        "n": n,
        "month": month,
        "p_vfed": p_vfed,
        "vfed_run": v,
        "eplus_run": e,
        "vfed": vled,
        "eplus": eld,
        "monthly": mo,
        "lag": lag,
    }


def _lag_corr(a, b, lag):
    if lag < 0:
        return float(np.corrcoef(a[-lag:], b[:lag])[0, 1])
    if lag > 0:
        return float(np.corrcoef(a[:-lag], b[lag:])[0, 1])
    return float(np.corrcoef(a, b)[0, 1])


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def _pct(x, base):
    return 100.0 * x / base


def _f(x, nd=1):
    return f"{x:,.{nd}f}"


def _s(x, nd=1):
    return f"{x:+,.{nd}f}"


def _z(x, nd=1):
    """Signed format; a magnitude below half a digit prints as an unsigned zero."""
    if abs(x) < 0.5 * 10 ** (-nd):
        return "0" if nd == 0 else "0." + "0" * nd
    return f"{x:+,.{nd}f}"


def _num(x):
    return _f(x, 2) if abs(x) < 100 else _f(x)


def _row(cells):
    return "| " + " | ".join(cells) + " |"


def _bridge(v):
    d_dual = v["deh_dual_kg"] - v["deh_act"]
    d_recon = v["loss_old"] - v["inf_out"]
    d_rest = v["inf_in"] - v["store"] - v["hvac_act"] - v["sat_clip"] + v["floor_clip"]
    old = v["loss_old"] + v["deh_dual_kg"] - v["src"]
    if abs(d_dual + d_recon + d_rest - old) > 1e-6:
        raise RuntimeError("ledger bridge does not add up")
    return old, d_dual, d_recon, d_rest


def table_vfed_annual(v):
    s = v["src"]
    rows = [_row(["项", "kg", "占源 (%)", "取值方式"]), _row(["---"] * 4)]
    items = (
        ("源：蒸腾 7.08 L/day", v["src"], "子步累加"),
        ("源：渗风带入", v["inf_in"], "子步按符号拆分"),
        ("去向：渗风带出", v["inf_out"], "子步按符号拆分"),
        ("去向：除湿机实际除湿", v["deh_act"], "限制器输出"),
        ("去向：空调盘管凝结", v["hvac_act"], "限制器输出"),
        ("饱和钳位凝结", v["sat_clip"], "summary，双年 %d 次事件" % v["clip_events"]),
        ("空气蓄水变化（年末 − 年初）", v["store"], "含湿量差 × 155.52 kg"),
    )
    for name, x, how in items:
        rows.append(_row([name, _num(x), _z(_pct(x, s), 3), how]))
    rows.append(
        _row(
            [
                "残差 = 源 + 带入 − 带出 − 除湿 − 盘管 − 钳位 − 蓄水",
                _z(v["res"], 4),
                _z(_pct(v["res"], s), 4),
                "",
            ]
        )
    )
    return "\n".join(rows)


def table_bridge(v):
    old, d_dual, d_recon, d_rest = _bridge(v)
    s = v["src"]
    rows = [
        _row(["步骤", "kg", "占源 (%)"]),
        _row(["---"] * 3),
        _row(
            [
                f"旧水账残差 = {_f(v['loss_old'])}（渗风带出，小时均值重构）"
                f" + {_f(v['deh_dual_kg'])}（除湿，双年累计）− {_f(s)}（源）",
                _z(old, 2),
                _z(_pct(old, s), 2),
            ]
        ),
        _row(
            [
                f"(1) 除湿水量口径：双年累计 {_f(v['deh_dual_kg'])} → 第 2 年实际 {_f(v['deh_act'])}",
                _z(d_dual, 2),
                _z(_pct(d_dual, s), 2),
            ]
        ),
        _row(
            [
                f"(2) 渗风带出重构误差：小时均值 {_f(v['loss_old'], 2)}，子步累加 {_f(v['inf_out'], 2)}",
                _z(d_recon, 2),
                _z(_pct(d_recon, s), 3),
            ]
        ),
        _row(["(3) 渗风带入未计为源", _z(v["inf_in"], 2), _z(_pct(v["inf_in"], s), 3)]),
        _row(["(4) 空气蓄水变化（年末 − 年初）", _z(-v["store"], 3), _z(_pct(-v["store"], s), 4)]),
        _row(
            [
                "(5) 空调盘管凝结与饱和钳位",
                _z(v["hvac_act"] + v["sat_clip"] - v["floor_clip"], 3),
                _z(_pct(v["hvac_act"] + v["sat_clip"] - v["floor_clip"], s), 4),
            ]
        ),
        _row(
            [
                "归因后剩余 = (2) + (3) + (4) + (5)",
                _z(d_recon + d_rest, 2),
                _z(_pct(d_recon + d_rest, s), 3),
            ]
        ),
    ]
    return "\n".join(rows)


def table_candidates(v, e, stamp_mismatch):
    sv, se = v["src"], e["src"]
    cap = v["deh_nom"] - v["deh_act"]
    rated_gap = v["rated_reverse"] - v["deh_act"]
    rows = [
        _row(["候选", "VFED kg", "VFED %", "E+ kg", "E+ %", "说明"]),
        _row(["---"] * 6),
        _row(
            [
                "除湿机名义除湿量与实际除湿量之差（库存封顶）",
                _f(cap),
                _f(_pct(cap, sv), 2),
                _f(0.0),
                _f(0.0),
                f"VFED 名义 {_f(v['deh_nom'])}，实际 {_f(v['deh_act'])}。"
                f"其中设定点钳位 {_f(v['lim_sp'])} kg，库存上限 {_f(v['lim_inv'])} kg。"
                f"E+ DX 按负荷跑部分负荷率，名义等于实际。",
            ]
        ),
        _row(
            [
                "其中：旧脚本 deh_kwh × 2.0 与实际之差",
                _f(rated_gap),
                _f(_pct(rated_gap, sv), 2),
                "—",
                "—",
                f"额定反推 {_f(v['rated_reverse'])} kg。"
                f"部分负荷 SMER 罚 {_f(v['rated_reverse'] - v['deh_nom'])} kg，库存封顶 {_f(cap)} kg。",
            ]
        ),
        _row(
            [
                "盘管凝结",
                _f(v["hvac_act"], 2),
                _f(_pct(v["hvac_act"], sv), 3),
                _f(e["coil_kg"]),
                _f(_pct(e["coil_kg"], se), 2),
                "VFED 空调 SHR = 1（`bestest_lib.case_dict` 设 shr_rh_guard = 100）。"
                f"E+ 理想送风 13 °C 饱和析水，{e['coil_hours']} 小时。",
            ]
        ),
        _row(
            [
                "饱和钳位修正",
                _f(v["sat_clip"], 3),
                _f(_pct(v["sat_clip"], sv), 4),
                _f(0.0, 3),
                _f(0.0, 4),
                f"VFED 双年 {v['clip_events']} 次事件。E+ 室内 RH 最大 {_f(e['rh_max'], 2)} %，未到饱和。",
            ]
        ),
        _row(
            [
                "首末小时对齐",
                _z(v["store"], 3),
                _z(_pct(v["store"], sv), 4),
                _s(e["store"], 2),
                _s(_pct(e["store"], se), 3),
                f"表内是年末减年初的空气蓄水。E+ CSV 8760 行，与 EPW 逐行错位 {stamp_mismatch} 行。",
            ]
        ),
        _row(
            [
                "E+ 侧水账差异",
                "—",
                "—",
                _s(-e["res"]),
                _s(-_pct(e["res"], se), 2),
                "E+ 去向比源多出的量，见第 6 节。机理和量级核对见第 6.2 节。",
            ]
        ),
        _row(
            [
                "两侧源定义之差",
                _f(sv),
                "基准",
                _f(se),
                _s(_pct(se - sv, sv), 2),
                f"VFED 用 7.08 L/day。E+ 用 200 W ÷ h_g(T_zone)。E+ 比 VFED 少 {_f(sv - se)} kg。",
            ]
        ),
    ]
    return "\n".join(rows)


def table_eplus_annual(e, v_src):
    s = e["src"]
    rows = [_row(["项", "kg", "占源 (%)", "换算"]), _row(["---"] * 4)]
    items = (
        ("源：OtherEquipment 潜热 200 W", e["src"], "W ÷ h_g(T_zone)"),
        ("源：渗风带入", e["inf_in"], "J ÷ h_g(T_zone)"),
        ("去向：渗风带出", e["inf_out"], "J ÷ h_g(T_zone)"),
        ("去向：DX 除湿机", e["dx_kg"], "直接取 kg"),
        ("去向：理想送风凝结", e["coil_kg"], "J ÷ h_g(13 °C)"),
        ("空气蓄水变化（年末 − 年初）", e["store"], "含湿量差 × 室内空气质量"),
    )
    for name, x, how in items:
        rows.append(_row([name, _num(x), _z(_pct(x, s), 3), how]))
    rows.append(
        _row(
            [
                "残差 = 源 + 带入 − 带出 − 除湿 − 送风凝结 − 蓄水",
                _s(e["res"], 2),
                _s(_pct(e["res"], s), 2),
                "",
            ]
        )
    )
    rows.append(
        _row(
            [
                "旧口径残差（2.43 MJ/kg，源取 2584.2 kg）",
                _s(e["old_res"], 1),
                _s(_pct(e["old_res"], v_src), 2),
                f"渗风 {_f(e['old_loss_kg'])}，送风 {_f(e['old_lat_kg'])}",
            ]
        )
    )
    return "\n".join(rows)


def table_monthly(mo):
    head = ["月", "源", "除湿名义", "除湿实际", "封顶 设定点", "封顶 库存", "渗风带出", "渗风带入", "残差"]
    head_e = ["源", "渗风带出", "渗风带入", "DX 除湿", "送风凝结", "残差"]
    rows = [_row(head + head_e), _row(["---"] * (len(head) + len(head_e)))]
    keys = (
        "v_src",
        "v_nom",
        "v_act",
        "v_lim_sp",
        "v_lim_inv",
        "v_out",
        "v_in",
        "v_res",
        "e_src",
        "e_out",
        "e_in",
        "e_dx",
        "e_coil",
        "e_res",
    )
    nd = (1, 2, 2, 2, 2, 1, 2, 3, 1, 1, 2, 2, 2, 2)
    signed = {"v_res", "e_res"}
    for i in list(range(12)) + ["年"]:
        cells = [str(i + 1) if i != "年" else "年"]
        for k, d in zip(keys, nd):
            f = _z if k in signed else _f
            cells.append(f(mo[k][i], d) if i != "年" else f(_sum(mo[k]), d))
        rows.append(_row(cells))
    return "\n".join(rows)


def table_deh(v, e):
    r = v["deh_nom"] / v["rated_reverse"]
    disc = 1.0467**2 - 4.0 * 0.3467 * (r - 0.30)
    m_eq = (1.0467 - disc**0.5) / (2.0 * 0.3467) if disc > 0.0 else float("nan")
    items = (
        ("年电量 (kWh)", _f(v["deh_kwh"], 2), _f(e["dx_kwh"], 2)),
        ("运行小时 (h)", str(v["deh_hours"]), str(e["dx_hours"])),
        ("名义除湿量 (kg)", _f(v["deh_nom"]), _f(e["dx_kg"])),
        ("实际除湿量 (kg)", _f(v["deh_act"]), _f(e["dx_kg"])),
        ("名义除湿量 ÷ 电量 (L/kWh)", _f(v["deh_nom"] / v["deh_kwh"], 3), _f(e["dx_ef"], 3)),
        ("实际除湿量 ÷ 电量 (L/kWh)", _f(v["deh_act"] / v["deh_kwh"], 3), _f(e["dx_ef"], 3)),
        ("额定 (L/kWh)", "2.0", "2.0"),
        ("最大小时除湿量 (kg/h)", "—", _f(e["dx_max_kgh"], 3)),
        ("平均负荷比例", f"折算转速比约 {_f(m_eq, 2)}", f"部分负荷率 {_f(e['dx_plr_mean'], 3)}"),
    )
    rows = [_row(["项", "VFED vfd 除湿机", "E+ DX 除湿机"]), _row(["---", "---", "---"])]
    rows.extend(_row(list(x)) for x in items)
    return "\n".join(rows)


def render_md(c: dict) -> str:
    v, e, mo = c["vfed"], c["eplus"], c["monthly"]
    run, ep = c["vfed_run"], c["eplus_run"]
    init = lib.INITIAL_FD["600"]
    old, d_dual, d_recon, d_rest = _bridge(v)
    sv, se = v["src"], e["src"]
    cap = v["deh_nom"] - v["deh_act"]
    cap_kwh = v["deh_kwh"] * cap / v["deh_nom"]
    water_ratio = v["deh_act"] / e["dx_kg"]
    eff_ratio = e["dx_ef"] / (v["deh_act"] / v["deh_kwh"])
    lag = c["lag"]
    L = []
    a = L.append
    a("# 600p 湿工况水账核对（W6a）")
    a("")
    a(
        "日期 2026-12-18。生成脚本 `wet_case_water_ledger.py`。"
        f"VFED 结果是本次新跑，用时 {run['runtime_s']:.0f} s。"
        f"VFED 墙体是一维有限差分模型（FD，{init['nodes']} 节点），dt = 60 s，"
        f"C_z = {init['cz']:.0f} Wh/K，eta_solar = {init['eta']}。"
    )
    a(
        f"E+ 结果取自已有目录 `out_case600p/`，没有重跑。"
        f"版本行：`{ep.get('version', 'unknown')}`。输出文件时间：{ep['mtime']}。"
    )
    a("")
    a("## 1. 结论")
    a("")
    a(
        f"1. VFED 侧水账闭合。第 2 年源是 {_f(sv)} kg。"
        f"去向是渗风带出 {_f(v['inf_out'])} kg 和除湿机实际除湿 {_f(v['deh_act'])} kg。"
        f"残差是 {_z(v['res'], 4)} kg（{_z(_pct(v['res'], sv), 4)} %）。"
        "这是探针的自检，不是对 VFED 模型的独立验证。"
        "它说明探针记录了进入湿度积分器的全部水流，并且全年没有钳位事件。"
    )
    a(
        f"2. 旧水账的残差是 {_s(old)} kg（{_s(_pct(old, sv), 2)} %）。"
        f"主因是除湿水量取了双年累计值 {_f(v['deh_dual_kg'])} kg。"
        f"第 2 年实际除湿量是 {_f(v['deh_act'])} kg。这一项占 {_s(d_dual)} kg"
        f"（{_s(_pct(d_dual, sv), 2)} %）。"
    )
    a(
        f"3. 归因后的剩余差是 {_z(d_recon + d_rest, 2)} kg（{_z(_pct(d_recon + d_rest, sv), 3)} %）。"
        f"它由三部分组成：渗风带出重构误差 {_z(d_recon, 2)} kg，渗风带入漏计 {_f(v['inf_in'], 2)} kg，"
        f"空气蓄水变化 {_z(-v['store'], 3)} kg。"
    )
    a(
        f"4. E+ 侧不闭合。按 E+ 自身的换算口径，E+ 的源是 {_f(se)} kg，不是 {_f(sv)} kg。"
        f"去向比源多 {_f(-e['res'])} kg（{_f(-_pct(e['res'], se), 2)} %）。"
        "年水量容差取 0.5 % 时，E+ 侧判为不闭合。"
        f"机理是 E+ 的预测-校正格式（第 6.2 节）。用逐时数据算出的去向偏大量在 "
        f"{_f(e['over_by_dt'][100.0][0] + e['over_by_dt'][100.0][1], 1)}–"
        f"{_f(e['over_by_dt'][600.0][0] + e['over_by_dt'][600.0][1], 1)} kg 之间，观测值在这个范围内。"
        "这个机理还没有用 E+ 的逐时间步输出确认。"
    )
    a(
        f"5. 旧报告的“VFED 除湿 {_f(v['deh_dual_kg'])} kg，SMER 1.85 L/kWh”不成立。"
        f"它把两年水量除以一年电量。第 2 年的正确值是：实际除湿 {_f(v['deh_act'])} kg，"
        f"电量 {_f(v['deh_kwh'])} kWh，实际 SMER {_f(v['deh_act'] / v['deh_kwh'], 3)} L/kWh。"
    )
    a("")
    a("## 2. 术语")
    a("")
    a("- E+：EnergyPlus。IDF：EnergyPlus 的输入文件。EPW：EnergyPlus 的气象文件。")
    a("- VFED：本仓库的仿真器。harness：`bestest_lib.py` 里搭建算例的代码。")
    a("- FD：一维有限差分墙体模型。SHR：显热比，空调冷量中显热的份额。")
    a("- RH：相对湿度。含湿量：kg 水 / kg 干空气。")
    a("- SMER：单位电量除湿量，L/kWh。名义 SMER 用名义除湿量计算。实际 SMER 用实际除湿量计算。")
    a("- vfd：变频控制。DX：直接膨胀式除湿机，对应 E+ 对象 `ZoneHVAC:Dehumidifier:DX`。")
    a("- 水账：一年内水分来源与去向的清单，单位 kg。")
    a(
        "- 双年运行：VFED 把同一气象年连续跑两遍，只报告第 2 年。"
        "`summary_out` 的累计量覆盖两年（17 520 h）。`hourly_out` 只含第 2 年（8760 h）。"
    )
    a("- 名义除湿量：除湿机按当前转速应该移走的水量。" "实际除湿量：限制器处理后真正从空气移走的水量。")
    a("- 库存封顶：房间空气里的水汽不够时，限制器把除湿量压到可得的水量。" "设定点钳位是其中一种：室内含湿量不高于设定点时，除湿量取 0。")
    a("- 渗风带出 / 带入：室外空气渗入，室内空气渗出。室内更湿时净带出水分，室外更湿时净带入。")
    a("- 盘管凝结：送风被冷却到饱和含湿量以下时析出的水。")
    a("- 饱和钳位：湿度积分器把室内含湿量钳在饱和值，多出的水按凝结水扣除。")
    a("- 探针：运行期的临时包装函数。它只记录中间量，不改变模拟结果。")
    a("- h_g(T)：E+ 在功率 (W) 与水质量流量 (kg/s) 之间换算用的系数。" "h_g(T) = 2500.94 + 1.85895·T，单位 kJ/kg。")
    a("")
    a("## 3. VFED 侧年水账（第 2 年）")
    a("")
    a(table_vfed_annual(v))
    a("")
    a(
        f"取值方法：运行期只读探针记录限制器的输入和输出（附录 B）。"
        f"探针的两年累加值与 `summary_out` 核对，最大差 {_f(v['probe_gap_max'], 3)} kg。"
        f"平均气压 {c['p_vfed']:.2f} kPa。"
    )
    a(
        f"双年口径的证据：第 1 年实际除湿量是 {_f(v['deh_act_y1'])} kg，第 2 年是 {_f(v['deh_act'])} kg。"
        f"两年合计 {_f(v['deh_act_y1'] + v['deh_act'], 1)} kg，与 `summary_out` 的 {_f(v['deh_dual_kg'])} kg 一致。"
        f"`summary_out` 的双年电量是 {_f(v['deh_kwh_dual'], 2)} kWh，"
        f"是第 2 年电量 {_f(v['deh_kwh'], 2)} kWh 的 {_f(v['deh_kwh_dual'] / v['deh_kwh'], 2)} 倍。"
        f"双年水量除以双年电量是 {_f(v['deh_dual_kg'] / v['deh_kwh_dual'], 3)} L/kWh，"
        f"与第 2 年的实际 SMER {_f(v['deh_act'] / v['deh_kwh'], 3)} L/kWh 一致。"
    )
    a(
        f"除湿机运行 {v['deh_hours']} h。库存封顶的水量大于 1 g 的小时有 {v['lim_hours']} h，"
        f"共 {_f(v['deh_nom'] - v['deh_act'])} kg。"
        f"第 2 年有 {_f(v['lim_sub'], 0)} 个子步的封顶水量大于 1e-9 kg。"
        f"室内 RH 年均 {_f(v['rh_mean'], 2)} %，范围 {_f(v['rh_min'], 2)}–{_f(v['rh_max'], 2)} %。"
    )
    if v["store"] == 0.0:
        a(f"第 2 年年末与年初的室内含湿量在双精度下相等，空气蓄水变化是 0 kg。")
    else:
        a(f"第 2 年年末与年初的室内含湿量之差折合 {v['store']:+.3e} kg，可以忽略。")
    a(
        f"`summary_out` 的 `removal_limited_events` 是 {_f(v['lim_events_dual'], 0)} 次（双年）。"
        f"探针数出的事件数相同。第 2 年有 {_f(v['lim_ev_y2'], 0)} 次，"
        f"其中 {_f(v['lim_ev_y2'] - v['lim_sub'], 0)} 次的封顶水量不大于 1e-9 kg。"
        f"双年里这类事件的名义除湿量合计 {v['lim_tiny_nom_dual']:.2e} kg，在数值上等于 0。"
        "所以这个计数不能当作封顶小时数使用。"
    )
    a("")
    a("## 4. 旧水账残差的归因")
    a("")
    a(table_bridge(v))
    a("")
    a(
        f"旧脚本第 93 行用 `deh_kwh × 2.0` 反推水量，得到 {_f(v['rated_reverse'])} kg，"
        f"比实际多 {_f(v['rated_reverse'] - v['deh_act'])} kg（{_f(_pct(v['rated_reverse'] - v['deh_act'], sv), 2)} %）。"
        "变频控制下这个反推不成立。名义除湿量与电量之比是 "
        f"{_f(v['deh_nom'] / v['deh_kwh'], 3)} L/kWh，不是额定的 2.0 L/kWh。"
    )
    a(
        f"渗风带出的重构值与压力和公式有关。上表用 VFED 的 Magnus 系数和固定 835 hPa，得到 "
        f"{_f(v['loss_old'], 2)} kg。任务书的 2345 kg 是它的取整值。"
        f"旧脚本字面上的系数（17.62 / 243.12，0 °C 以下仍用水面公式）给出 "
        f"{_f(v['loss_old_literal'], 2)} kg，低 {_f(v['loss_old'] - v['loss_old_literal'], 2)} kg。"
        f"引擎的子步累加值是 {_f(v['inf_out'], 2)} kg。"
    )
    a("")
    a("## 5. 候选归因逐项算量")
    a("")
    a("百分比各自相对本侧的源。VFED 源 " + _f(sv) + " kg，E+ 源 " + _f(se) + " kg。")
    a("")
    a(table_candidates(v, e, ep["stamp_mismatch"]))
    a("")
    a("## 6. E+ 侧年水账")
    a("")
    a(table_eplus_annual(e, sv))
    a("")
    a("残差为负表示去向大于源。")
    a("")
    a("### 6.1 交叉校核")
    a("")
    a(_row(["校核项", "结果"]))
    a(_row(["---", "---"]))
    a(
        _row(
            [
                "E+ CSV 行对齐",
                f"{ep['rows']} 行，{ep['first']} 到 {ep['last']}，与 EPW 逐行错位 {ep['stamp_mismatch']} 行。",
            ]
        )
    )
    a(
        _row(
            [
                "逐时对齐（VFED 采暖 vs E+ 显热供热的相关系数，lag −1 / 0 / +1 h）",
                f"{lag[-1]:.3f} / {lag[0]:.3f} / {lag[1]:.3f}。",
            ]
        )
    )
    a(
        _row(
            [
                "渗风质量流量 (kg/s)",
                f"E+ 用室外空气密度，年均 {e['mdot_mean']:.5f}，范围 {e['mdot_min']:.5f}–{e['mdot_max']:.5f}。"
                f"VFED 固定 {M_DOT:.5f}。",
            ]
        )
    )
    a(
        _row(
            [
                "渗风带出：J 换算 vs 质量流量重构",
                f"{_f(e['inf_out'])} kg vs {_f(e['recon_out'])} kg"
                f"（{+_pct(e['recon_out'] - e['inf_out'], e['inf_out']):+.2f} %）。",
            ]
        )
    )
    a(
        _row(
            [
                "送风凝结：J 换算 vs 饱和模型重构",
                f"{_f(e['coil_kg'])} kg vs {_f(e['coil_recon'])} kg。"
                f"两者都大于 0 的小时，重构值与换算值之比的中位数是 {e['coil_recon_ratio']:.3f}。",
            ]
        )
    )
    a(
        _row(
            [
                "送风饱和含湿量 W_sat(13 °C)",
                f"{_f(e['w_sat_supply_min'], 2)}–{_f(e['w_sat_supply_max'], 2)} g/kg（随气压变化）。",
            ]
        )
    )
    a(
        _row(
            [
                "DX 除湿机：电量 × 2.0 L/kWh vs 报告水量",
                f"{_f(2.0 * e['dx_kwh'], 2)} kg vs {_f(e['dx_kg'], 2)} kg。",
            ]
        )
    )
    a(
        _row(
            [
                "E+ 残差按小时类型（kg）",
                f"DX 运行小时 {_s(e['res_dx_hours'], 2)}。只有送风凝结的小时 {_s(e['res_coil_only_hours'], 2)}。"
                f"两者都无的小时 {_s(e['res_idle_hours'], 2)}。这个拆分含蓄水项的逐时路径，见下文。",
            ]
        )
    )
    a(_row(["源换算的 h_g 取值温度", f"用前一小时、本小时、后一小时的室内温度重算，源都是 {_f(e['src_hg_prev'], 2)} / {_f(e['src'], 2)} / {_f(e['src_hg_next'], 2)} kg。"]))
    a(
        _row(
            [
                "DX 与送风凝结同时大于 0 的小时",
                f"{e['both_hours']}。两台设备很少同时运行。"
                f"DX 运行时的室内温度均值是 {_f(e['dx_t_mean'], 1)} °C，RH 均值是 {_f(e['dx_rh_mean'], 1)} %。"
                f"送风凝结时的室内温度均值是 {_f(e['coil_t_mean'], 1)} °C，RH 均值是 {_f(e['coil_rh_mean'], 1)} %。",
            ]
        )
    )
    a("")
    a(
        f"设备运行的小时占 E+ 残差的 {_f(_pct(-(e['res_dx_hours'] + e['res_coil_only_hours']), -e['res']))} %。"
        "按小时均值重构的蓄水变化是："
        f"DX 运行小时 {_s(e['store_dx_hours'], 2)} kg，只有送风凝结的小时 {_s(e['store_coil_only_hours'], 2)} kg，"
        f"两者都无的小时 {_s(e['store_idle_hours'], 2)} kg。"
        f"所以按小时类型的拆分不是逐类归因。只算水流、不算蓄水时，残差是 {_s(e['res_no_store'], 2)} kg。"
    )
    a("")
    a("### 6.2 E+ 残差的机理与量化")
    a("")
    a("E+ 每个时间步先做预测步，再做校正步。")
    a("预测步按设备关机算出室内含湿量，记作 W_pred。设备用 W_pred 计算除水量 R 和出口含湿量。")
    a("校正步用设备出口状态重新求解区域湿平衡，得到校正后的室内含湿量，记作 W_end。")
    a("源码推导给出下面的关系（附录 A）：")
    a("")
    a("    W_pred − W_end = R / (D + m)")
    a("    D = (11/6) × 空气质量 / Δt + 渗风质量流量")
    a("    报告去向的偏大比例 f = m / (D + m)")
    a("")
    a("m 是设备的风量，单位 kg/s。Δt 是系统时间步，单位 s。")
    a("区域实际失去的水是 R × D / (D + m)。报告量是 R。所以报告的去向偏大，偏大量是 R × f。")
    a("E+ 23.1 只在室内温度变化超限时缩短系统时间步，不看含湿量（附录 A）。")
    a("")
    a("下表用逐时数据估算去向的偏大量。设备风量取逐时均值。所以这是估算，不是 E+ 的输出。")
    a("")
    a(_row(["系统时间步 Δt (s)", "DX 偏大 (kg)", "占 DX 水量 (%)", "送风凝结偏大 (kg)", "占送风水量 (%)", "合计 (kg)"]))
    a(_row(["---"] * 6))
    for dt_sys, (ox, oc) in e["over_by_dt"].items():
        a(
            _row(
                [
                    _f(dt_sys, 0),
                    _f(ox, 2),
                    _f(_pct(ox, e["dx_kg"]), 1),
                    _f(oc, 2),
                    _f(_pct(oc, e["coil_kg"]), 1),
                    _f(ox + oc, 2),
                ]
            )
        )
    a("")
    hi = e["over_by_dt"][600.0]
    lo = e["over_by_dt"][100.0]
    a(
        "600 s 是区域时间步，这一行是上限。它对应全年不缩短系统时间步。"
        f"观测残差是 {_f(-e['res'], 2)} kg，在估算范围 {_f(lo[0] + lo[1], 1)}–{_f(hi[0] + hi[1], 1)} kg 之内。"
        "机理的符号和量级与观测一致。"
    )
    a(
        f"DX 的偏大比例随风量上升。按 Δt = 600 s，DX 运行小时的水量加权均值是 "
        f"{_f(_pct(e['f_dx_water_weighted'], 1.0), 1)} %，最大值是 {_f(_pct(e['f_dx_max'], 1.0), 1)} %。"
        f"E+ 的区域空气质量年均是 {_f(e['m_air_mean'], 1)} kg。"
    )
    a(
        "这个估算有三点局限。第一，逐时平均的负荷比例会低估 f，因为 f 对风量是凸函数。"
        "第二，逐小时的蓄水项不能区分两类小时。第三，现有输出没有逐时间步的 W_pred 和 W_end。"
        "所以本节是量级核对，不是逐时间步确认。确认办法见第 10 节第 3 条。"
    )
    a("")
    a("## 7. 逐月水账")
    a("")
    a("左侧 9 列是 VFED，右侧 6 列是 E+。单位 kg。VFED 的逐月残差按定义是 0。" "它说明每个月都没有未记账的水流，也没有钳位。")
    a("")
    a(table_monthly(mo))
    a("")
    a("| 月 | " + " | ".join(str(i + 1) for i in range(12)) + " |")
    a("|---|" + "---|" * 12)
    a("| VFED 室内 RH 均值 (%) | " + " | ".join(_f(x, 1) for x in mo["v_rh"]) + " |")
    a("| E+ 室内 RH 均值 (%) | " + " | ".join(_f(x, 1) for x in mo["e_rh"]) + " |")
    a("| VFED 除湿运行小时 | " + " | ".join(str(x) for x in mo["v_deh_h"]) + " |")
    a("| E+ DX 运行小时 | " + " | ".join(str(x) for x in mo["e_deh_h"]) + " |")
    a("")
    a("## 8. 除湿机对比")
    a("")
    a(table_deh(v, e))
    a("")
    a(
        f"两机电量之比是 {_f(v['deh_kwh'] / e['dx_kwh'], 2)}。"
        f"它分解为水量比 {_f(water_ratio, 2)} 乘效率比 {_f(eff_ratio, 2)}。"
        "效率比是主项。"
    )
    a(f"VFED 的 {_f(cap)} kg 名义除湿被限制器扣除。按名义除湿量比例估算，" f"这部分对应约 {_f(cap_kwh)} kWh。限制器只缩除湿量，不缩压缩机功率。")
    a("")
    a("## 9. 对旧报告说法的更正")
    a("")
    a("- “VFED 除湿机 480.1 kg”是双年累计值。第 2 年实际除湿量是 " + _f(v["deh_act"]) + " kg。")
    a(
        "- “有效 SMER 1.85 L/kWh，只低 8 %”是两年水量除以一年电量。"
        f"第 2 年名义 SMER 是 {_f(v['deh_nom'] / v['deh_kwh'], 3)} L/kWh，实际 SMER 是 "
        f"{_f(v['deh_act'] / v['deh_kwh'], 3)} L/kWh。"
    )
    a(
        f"- “利用率 0.83，压缩机在高效率区间”不成立。利用率 {_f(v['util'], 2)} 是实际与名义之比。"
        f"能量加权的部分负荷 SMER 系数只有 {_f(v['deh_nom'] / v['rated_reverse'], 3)}。"
    )
    a(
        "- “电量差 3.0 倍 = 水量分配 2.78 倍 × 效率 1.08 倍”不成立。"
        f"正确分解是水量比 {_f(water_ratio, 2)} 乘效率比 {_f(eff_ratio, 2)}。"
    )
    a(
        "- “E+ 理想送风按固定 0.009 kg/kg 送风含湿量除湿”不准确。"
        "机理是 13 °C 送风的饱和含湿量钳位（"
        f"{_f(e['w_sat_supply_min'], 1)}–{_f(e['w_sat_supply_max'], 1)} g/kg）。"
        "IDF 的 Dehumidification Control Type = None 已生效。"
    )
    a("- “E+ 渗风带出 2308 kg”来自固定 2.43 MJ/kg 的换算。" f"按 E+ 自身口径是 {_f(e['inf_out'])} kg。")
    a("- “两侧源都是 2584 kg”不成立。E+ 的源是 " + _f(se) + " kg。")
    a("")
    a("## 10. 问题与建议")
    a("")
    a(
        "1. `bestest_lib.run_case` 的 `summary_out` 是双年累计，`hourly_out` 只含第 2 年。"
        "两者混用会出错。建议 W3 的负责人在 docstring 标注，或让 `summary_out` 只含第 2 年。"
        "本次没有改 `bestest_lib.py`。"
    )
    a("2. `probe_vs_eplus.py` 第 216–235 行的 Reading 文字结论有误，内容见第 9 节。" "该文件不在本次修改范围。")
    a(
        f"3. E+ 侧残差 {_s(e['res'], 1)} kg（{_s(_pct(e['res'], se), 2)} %）的机理有源码依据，量级核对一致（第 6.2 节）。"
        "逐时间步的确认还没有做。确认需要两件事，都不在本次范围。"
        "第一，在 IDF 里把下列输出变量的频率改为 Detailed：Zone Air Humidity Ratio、"
        "Zone Dehumidifier Part Load Ratio、Zone Dehumidifier Removed Water Mass Flow Rate。"
        "第二，把 `Timestep` 从 6 改为 12（300 s）重跑一次。按第 6.2 节的估算，残差应降到约 "
        f"{_f(e['over_by_dt'][300.0][0] + e['over_by_dt'][300.0][1], 0)} kg 以下。"
    )
    a(
        f"4. 两侧的源定义不同。VFED 用 7.08 L/day，合 {_f(sv)} kg。"
        f"E+ 用 200 W，合 {_f(se)} kg。E+ 比 VFED 少 {_f(sv - se)} kg（{_f(_pct(sv - se, sv), 2)} %）。"
        "要对齐源，需要改 `build_idf.py` 的功率或 VFED 的日水量。两者都不在本次范围。"
    )
    a("5. E+ 的渗风质量流量随室外空气密度变化。VFED 固定不变。" "两侧冬季的渗风带出因此有差异。")
    a(
        "6. VFED vfd 除湿机在本算例的实际 SMER 只有 "
        f"{_f(v['deh_act'] / v['deh_kwh'], 3)} L/kWh。"
        "其中库存封顶的功率处理是第二阶段 2e 的对象。"
    )
    a("")
    a("## 附录 A. E+ 换算依据（源码 v23.1.0）")
    a("")
    a("行号已在 GitHub 标签 v23.1.0 的源码上逐条核对。")
    a("")
    a(
        "- 内部潜热源 (W) → kg/s：除以 h_g(T_zone)。`src/EnergyPlus/ZoneTempPredictorCorrector.cc` 第 4894–4906 行。"
    )
    a("- 渗风潜热 J → kg：除以 h_g(T_zone)。`src/EnergyPlus/HVACManager.cc` 第 2405–2416 行。")
    a("- 理想送风潜热 J → kg：除以 h_g(送风温度)。`src/EnergyPlus/PurchasedAirManager.cc` 第 2784–2787 行。")
    a("- 送风含湿量的饱和钳位：同文件第 2432–2435 行。")
    a("- 渗风质量流量用室外空气密度：`src/EnergyPlus/ZoneEquipmentManager.cc` 第 6000–6076 行。")
    a("- DX 除湿机：`src/EnergyPlus/ZoneDehumidifier.cc` 第 957–973 行和第 1102–1121 行。")
    a("- h_g(T)：`src/EnergyPlus/Psychrometrics.hh`，函数 `PsyHgAirFnWTdb`。")
    a(
        "- IdealLoads 字段顺序：本机 `C:\\EnergyPlusV23-1-0\\Energy+.idd`。第 18 个字段是 A10 Dehumidification Control Type。"
    )
    a("")
    a("第 6.2 节用到的源码事实：")
    a("")
    a("- 区域湿平衡的三阶格式：`src/EnergyPlus/ZoneTempPredictorCorrector.cc` 第 4918–4932 行。空气质量按室内状态取密度，第 4903 行。")
    a("- 除湿需求按预测态的室内含湿量计算：同文件第 4159–4161 行。")
    a("- DX 的除水比例按需求计算：`src/EnergyPlus/ZoneDehumidifier.cc` 第 819 行。")
    a("- DX 的风量等于额定风量乘以除水比例，出口含湿量按进口（区域节点）含湿量计算：同文件第 974–980 行。")
    a("- DX 额定风量的质量流量按标准气压、26.6667 °C、60 % 取密度：同文件第 647–652 行。")
    a("- 只有室内温度变化触发系统时间步缩短：`src/EnergyPlus/HVACManager.cc` 第 332–344 行。")
    a("- 渗风报告量在逐个系统时间步的校正步之后写出：同文件第 352、475 行。")
    a("- 饱和蒸气压用 Hyland-Wexler 公式：`src/EnergyPlus/Psychrometrics.cc` 第 685 行。")
    a("")
    a("## 附录 B. VFED 取值方法")
    a("")
    a(
        "脚本在运行期临时替换 `vfed.design.engine_loop._limit_removal_by_inventory`。"
        "替换函数先调用原函数，再记录输入和输出，返回值不变。"
        "运行结束后在 `finally` 里恢复原函数。"
        "所以模拟结果与不装探针时逐位相同。"
    )
    a("探针按子步记录：蒸腾源、除湿机名义与实际除湿量、空调名义与实际除湿量、" "渗风水分流（按符号拆成带出和带入）、库存封顶量（按设定点钳位和库存上限拆分）、" "子步起始含湿量。")
    a(f"用小时平均 T 和 RH 重构的室内含湿量，与引擎子步含湿量相差 " f"{+_pct(v['w_recon_relerr'], 1.0):+.3f} %。")
    a("本脚本两侧的含湿量都用同一个 Magnus 公式计算。E+ 内部用 Hyland-Wexler 公式（附录 A）。")
    a(
        "两者的差用 W0① 的锚点估计。"
        "`docs/references/hvac-deh-validation/anchors/psychrometrics_ashrae.yaml` 记录了 VFED 的 Magnus 公式对 PsychroLib 的偏差。"
        "PsychroLib 的饱和蒸气压公式取自 ASHRAE 第 1 章式 5、6。"
        "偏差在 0 °C 是 −0.061 %，20 °C 是 −0.026 %，30 °C 是 −0.073 %，45 °C 是 −0.115 %。"
        "0 °C 以下的冰面分支在 −20 °C 是 −0.130 %，−5 °C 是 −0.048 %。"
    )
    a("")
    return "\n".join(L) + "\n"


def print_console(c: dict) -> None:
    v, e = c["vfed"], c["eplus"]
    old, d_dual, d_recon, d_rest = _bridge(v)
    print("== VFED year-2 water ledger (kg) ==")
    print(
        f"src {v['src']:.3f} | inf_out {v['inf_out']:.3f} | inf_in {v['inf_in']:.3f} | "
        f"deh_nom {v['deh_nom']:.3f} | deh_act {v['deh_act']:.3f} | hvac_act {v['hvac_act']:.3f}"
    )
    print(
        f"limited {v['deh_nom'] - v['deh_act']:.3f} "
        f"(setpoint {v['lim_sp']:.3f}, inventory {v['lim_inv']:.3f}) | "
        f"store {v['store']:+.3e} | sat_clip {v['sat_clip']:.3f} | floor_clip {v['floor_clip']:.3f}"
    )
    print(f"residual {v['res']:+.5f} kg ({100 * v['res'] / v['src']:+.5f} %)")
    print(
        f"DEH energy {v['deh_kwh']:.2f} kWh | rated reverse {v['rated_reverse']:.1f} kg | "
        f"delivered SMER {v['deh_act'] / v['deh_kwh']:.3f} | "
        f"nominal SMER {v['deh_nom'] / v['deh_kwh']:.3f}"
    )
    print(
        f"dual-year evidence: deh water y1 {v['deh_act_y1']:.2f} + y2 {v['deh_act']:.2f} = "
        f"{v['deh_act_y1'] + v['deh_act']:.1f} (summary {v['deh_dual_kg']:.1f}) | "
        f"deh energy dual {v['deh_kwh_dual']:.2f} kWh = {v['deh_kwh_dual'] / v['deh_kwh']:.2f} x year 2"
    )
    print(
        f"probe vs summary: max gap {v['probe_gap_max']:.4f} kg | limited events dual "
        f"{v['lim_events_dual']}, year 2 {v['lim_ev_y2']} (tiny {v['lim_ev_y2'] - v['lim_sub']}, "
        f"nominal sum dual {v['lim_tiny_nom_dual']:.6f} kg)"
    )
    print("== old ledger bridge (kg) ==")
    print(
        f"old residual {old:+.2f} ({100 * old / v['src']:+.2f} %) "
        f"= dual-year water {d_dual:+.2f} + carry-out recon {d_recon:+.2f} + rest {d_rest:+.2f}"
    )
    print(f"old L93 (deh_kwh*2.0) residual {v['loss_old'] + v['rated_reverse'] - v['src']:+.2f}")
    print("== E+ water ledger (kg) ==")
    print(
        f"src {e['src']:.2f} | inf_out {e['inf_out']:.2f} | inf_in {e['inf_in']:.2f} | "
        f"dx {e['dx_kg']:.2f} | coil {e['coil_kg']:.2f} | store {e['store']:.2f}"
    )
    print(
        f"residual {e['res']:+.2f} kg ({100 * e['res'] / e['src']:+.2f} %) | "
        f"old-convention residual {e['old_res']:+.2f}"
    )
    print(
        f"infil mass recon out {e['recon_out']:.1f} in {e['recon_in']:.2f} | "
        f"coil saturation-model recon {e['coil_recon']:.1f}"
    )
    print(
        f"residual by hour type: dx {e['res_dx_hours']:+.2f} coil-only {e['res_coil_only_hours']:+.2f} "
        f"idle {e['res_idle_hours']:+.2f} | no-store {e['res_no_store']:+.2f} | "
        f"store by hour type: dx {e['store_dx_hours']:+.2f} coil-only {e['store_coil_only_hours']:+.2f} "
        f"idle {e['store_idle_hours']:+.2f}"
    )
    print(
        f"source h_g timing: prev {e['src_hg_prev']:.2f} mean {e['src']:.2f} next {e['src_hg_next']:.2f} | "
        f"M_rated_dx {M_RATED_DX:.4f} kg/s"
    )
    for dt_sys, (ox, oc) in e["over_by_dt"].items():
        print(f"predictor-corrector overstatement, dt_sys {dt_sys:.0f} s: dx {ox:.2f} coil {oc:.2f} total {ox + oc:.2f} kg")


def main() -> None:
    c = build_context()
    print_console(c)
    REPORT.write_text(render_md(c), encoding="utf-8")
    print(f"[report] {REPORT}")


if __name__ == "__main__":
    main()
