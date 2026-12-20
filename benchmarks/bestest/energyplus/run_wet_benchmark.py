"""Wave 3 V2a (W6b/W6c): EnergyPlus 23.1 wet-case PFAL parity benchmark.

Builds a clean windowless 200 m^3 insulated PFAL room with:
  - LED sensible load (3200 W, 16 h/day photoperiod)
  - Latent transpiration gain (300 W during photoperiod -> ~7.06 L/day)
  - ZoneHVAC:WindowAirConditioner (Coil:Cooling:DX:SingleSpeed with verified
    E+ 23.1 HPACCoolCapFT / HPACCOOLEIRFT / PLF curves)
  - ZoneHVAC:Dehumidifier:DX (verified E+ 23.1 ZoneDehumidWaterRemoval /
    ZoneDehumidEnergyFactor / ZoneDehumidPLFFPLR curves)
  - ZoneHVAC:Baseboard:Convective:Electric backup heater (Denver winter)

Runs EnergyPlus 23.1 on dry (Denver) and humid (Tampa) TMY3 EPWs, then evaluates:
  1. Open-loop device replay (feed E+ hourly states & loads into VFED
     ``eval_for_load``; legacy vs Wave-2 upgraded).
  2. Closed-loop full-year parity (full VFED annual run on identical EPW weather;
     legacy vs Wave-2 upgraded).

Writes:
  - benchmarks/bestest/energyplus/out_wet_v2/wet_benchmark_report.json
  - benchmarks/bestest/energyplus/out_wet_v2/wet_benchmark_report.md
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

from benchmarks.bestest.bestest_lib import load_epw
from vfed.calibration import evaluate_timeseries_fit
from vfed.design.engine import DesignEngine
from vfed.design.project import DesignProject
from vfed.devices.dehumidifier import DEHDevice
from vfed.devices.hvac import COPModel, HVACDevice, _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import latent_heat_vaporization, temp_rh_to_ah

ROOT = Path(__file__).resolve().parents[3]
EPLUS_EXE = Path(r"C:\EnergyPlusV23-1-0\energyplus.exe")
DENVER_EPW = ROOT / "benchmarks" / "bestest" / "USA_CO_Denver.Intl.AP.725650_TMY3.epw"
TAMPA_EPW = Path(r"C:\EnergyPlusV23-1-0\WeatherData\USA_FL_Tampa.Intl.AP.722110_TMY3.epw")
OUT_DIR = Path(__file__).resolve().parent / "out_wet_v2"

# Shared physical room & equipment constants (SI).
L_X, L_Y, H_Z = 10.0, 8.0, 2.5  # 200 m^3, 80 m^2 floor, 250 m^2 envelope
LED_W = 3200.0
Q_LAT_W = 300.0  # latent-only during photoperiod
PHOTOPERIOD_H = 16
LIGHT_START_H = 6
ACH = 0.02
Q_COOL_RATED_W = 10000.0
COP_COOL_RATED = 3.3
HVAC_FLOW_M3S = 0.50  # 1800 m^3/h
HVAC_FAN_W = (HVAC_FLOW_M3S * 75.0) / (0.5 * 0.9)  # 83.33 W (matches Fan:OnOff)
DEH_L_DAY = 30.0
DEH_EF = 2.0  # L/kWh == kg/kWh
DEH_P_REF_W = DEH_L_DAY * 1000.0 / (24.0 * DEH_EF)  # 625.0 W
DEH_FLOW_M3S = 0.12  # 432 m^3/h


def _surface(name: str, stype: str, constr: str, verts) -> str:
    vs = ",\n".join(f"    {x:.3f}, {y:.3f}, {z:.3f}" for x, y, z in verts)
    return (
        "  BuildingSurface:Detailed,\n"
        f"    {name}, {stype}, {constr}, ZONE1, , Outdoors, , NoSun, WindExposed, , {len(verts)},\n"
        f"{vs};\n"
    )


def render_wet_idf(
    t_cool_c: float = 22.0,
    t_heat_c: float = 18.0,
    rh_sp_pct: float = 60.0,
    photoperiod_h: int = PHOTOPERIOD_H,
) -> str:
    light_end_h = LIGHT_START_H + photoperiod_h
    if light_end_h <= 24:
        photo_sch = (
            f"  Schedule:Compact, PHOTO-SCH, Fraction, Through: 12/31, For: AllDays,\n"
            f"    Until: {LIGHT_START_H:02d}:00, 0.0, Until: {light_end_h:02d}:00, 1.0, Until: 24:00, 0.0;\n"
        )
    else:
        wrap_h = light_end_h - 24
        photo_sch = (
            f"  Schedule:Compact, PHOTO-SCH, Fraction, Through: 12/31, For: AllDays,\n"
            f"    Until: {wrap_h:02d}:00, 1.0, Until: {LIGHT_START_H:02d}:00, 0.0, Until: 24:00, 1.0;\n"
        )

    surfaces = "".join([
        _surface("FLOOR", "Floor", "PU-WALL", [(0, 0, 0), (0, L_Y, 0), (L_X, L_Y, 0), (L_X, 0, 0)]),
        _surface("ROOF", "Roof", "PU-WALL", [(0, 0, H_Z), (L_X, 0, H_Z), (L_X, L_Y, H_Z), (0, L_Y, H_Z)]),
        _surface("SOUTH", "Wall", "PU-WALL", [(0, 0, 0), (L_X, 0, 0), (L_X, 0, H_Z), (0, 0, H_Z)]),
        _surface("NORTH", "Wall", "PU-WALL", [(L_X, L_Y, 0), (0, L_Y, 0), (0, L_Y, H_Z), (L_X, L_Y, H_Z)]),
        _surface("EAST", "Wall", "PU-WALL", [(L_X, 0, 0), (L_X, L_Y, 0), (L_X, L_Y, H_Z), (L_X, 0, H_Z)]),
        _surface("WEST", "Wall", "PU-WALL", [(0, L_Y, 0), (0, 0, 0), (0, 0, H_Z), (0, L_Y, H_Z)]),
    ])

    return f"""!- VFED Wave 3 V2a wet PFAL benchmark (EnergyPlus 23.1)
  Version,23.1;
  Timestep,6;
  GlobalGeometryRules, LowerLeftCorner, Counterclockwise, Relative, Relative;
  Building, PFAL-WET, 0, Suburbs, , , FullExterior, 25, 6;
  SimulationControl, No, No, No, No, Yes;
  RunPeriod, RP, 1, 1, , 12, 31, , Sunday, Yes, Yes, Yes;

  Material, PU-FOAM, Rough, 0.10, 0.025, 40.0, 1400.0, 0.9, 0.6, 0.6;
  Construction, PU-WALL, PU-FOAM;

  Zone, ZONE1, 0, 0, 0, 0, , 1, , , {L_X * L_Y:.1f}, , , Yes;
{surfaces}

  ScheduleTypeLimits, Fraction, 0.0, 1.0, Continuous;
  ScheduleTypeLimits, Temperature, -50.0, 100.0, Continuous;
  ScheduleTypeLimits, Number;
  ScheduleTypeLimits, Humidity, 0.0, 100.0, Continuous;

  Schedule:Compact, ALWAYS, Fraction, Through: 12/31, For: AllDays, Until: 24:00, 1.0;
  Schedule:Compact, ZERO-SCH, Fraction, Through: 12/31, For: AllDays, Until: 24:00, 0.0;
{photo_sch}
  Schedule:Compact, HEAT-SP, Temperature, Through: 12/31, For: AllDays, Until: 24:00, {t_heat_c:.1f};
  Schedule:Compact, COOL-SP, Temperature, Through: 12/31, For: AllDays, Until: 24:00, {t_cool_c:.1f};
  Schedule:Compact, TSTAT-TYPE, Number, Through: 12/31, For: AllDays, Until: 24:00, 4;
  Schedule:Compact, HUM-SP, Humidity, Through: 12/31, For: AllDays, Until: 24:00, 0.0;
  Schedule:Compact, DEH-SP, Humidity, Through: 12/31, For: AllDays, Until: 24:00, {rh_sp_pct:.1f};

  OtherEquipment, LED-GAIN, None, ZONE1, PHOTO-SCH, EquipmentLevel, {LED_W - Q_LAT_W:.1f}, , , 0.0, 0.0, 0.0;
  OtherEquipment, TRANSP-GAIN, None, ZONE1, PHOTO-SCH, EquipmentLevel, {Q_LAT_W:.1f}, , , 1.0, 0.0, 0.0;
  ZoneInfiltration:DesignFlowRate, INFIL, ZONE1, ALWAYS, AirChanges/Hour, , , , {ACH:.4f}, 1;

  ThermostatSetpoint:DualSetpoint, DUAL-SP, HEAT-SP, COOL-SP;
  ZoneControl:Thermostat, ZONE-TSTAT, ZONE1, TSTAT-TYPE, ThermostatSetpoint:DualSetpoint, DUAL-SP;
  ZoneControl:Humidistat, ZONE-HSTAT, ZONE1, HUM-SP, DEH-SP;

  Curve:Biquadratic,
    HPACCoolCapFT,
    0.766956, 0.0107756, -0.0000414703, 0.00134961, -0.000261144, 0.000457488,
    12.77778, 23.88889, 21.11111, 46.11111;
  Curve:Biquadratic,
    HPACCOOLEIRFT,
    0.297145, 0.0430933, -0.000748766, 0.00597727, 0.000482112, -0.000956448,
    12.77778, 23.88889, 21.11111, 46.11111;
  Curve:Quadratic, HPACCoolCapFFF, 0.8, 0.2, 0.0, 0.5, 1.5;
  Curve:Quadratic, HPACCOOLEIRFFF, 1.156, -0.1816, 0.0256, 0.5, 1.5;
  Curve:Quadratic, HPACCOOLPLFFPLR, 0.85, 0.15, 0.0, 0.0, 1.0;

  Curve:Biquadratic,
    ZoneDehumidWaterRemoval,
    -2.724878664080, 0.100711983591, -0.000990538285,
    0.050053043874, -0.000203629282, -0.000341750531,
    21.0, 32.22, 40.0, 80.0;
  Curve:Biquadratic,
    ZoneDehumidEnergyFactor,
    -2.388319068955, 0.093047739452, -0.001369700327,
    0.066533716758, -0.000343198063, -0.000562490295,
    21.0, 32.22, 40.0, 80.0;
  Curve:Quadratic, ZoneDehumidPLFFPLR, 0.95, 0.05, 0.0, 0.0, 1.0;

  OutdoorAir:Mixer,
    AC-OAMIXER, AC-MIXED-NODE, AC-OA-NODE, AC-RELIEF-NODE, AC-INLET-NODE;
  OutdoorAir:Node, AC-OA-NODE;
  Fan:OnOff,
    AC-FAN, ALWAYS, 0.5, 75.0, {HVAC_FLOW_M3S:.3f}, 0.9, 1.0, AC-MIXED-NODE, AC-FAN-OUT;
  Coil:Cooling:DX:SingleSpeed,
    AC-DXCOIL, ALWAYS, {Q_COOL_RATED_W:.1f}, 0.78, {COP_COOL_RATED:.2f}, {HVAC_FLOW_M3S:.3f}, , 934.4,
    AC-FAN-OUT, AC-OUTLET-NODE,
    HPACCoolCapFT, HPACCoolCapFFF, HPACCOOLEIRFT, HPACCOOLEIRFFF, HPACCOOLPLFFPLR;
  ZoneHVAC:WindowAirConditioner,
    ZONE-AC, ALWAYS, {HVAC_FLOW_M3S:.3f}, 0.0, AC-INLET-NODE, AC-OUTLET-NODE,
    OutdoorAir:Mixer, AC-OAMIXER, Fan:OnOff, AC-FAN, Coil:Cooling:DX:SingleSpeed, AC-DXCOIL,
    ZERO-SCH, BlowThrough, 0.001;

  ZoneHVAC:Dehumidifier:DX,
    ZONE-DEH, ALWAYS, DEH-IN-NODE, DEH-OUT-NODE,
    {DEH_L_DAY:.2f}, {DEH_EF:.2f}, {DEH_FLOW_M3S:.4f},
    ZoneDehumidWaterRemoval, ZoneDehumidEnergyFactor, ZoneDehumidPLFFPLR,
    10.0, 35.0, 0.0;

  ZoneHVAC:Baseboard:Convective:Electric,
    ZONE-HTR, ALWAYS, HeatingDesignCapacity, 6000.0, , , 1.0;

  ZoneHVAC:EquipmentList,
    ZONE-EQ, SequentialLoad,
    ZoneHVAC:WindowAirConditioner, ZONE-AC, 1, 2, ALWAYS, ALWAYS,
    ZoneHVAC:Baseboard:Convective:Electric, ZONE-HTR, 2, 1, ALWAYS, ALWAYS,
    ZoneHVAC:Dehumidifier:DX, ZONE-DEH, 3, 3, ALWAYS, ALWAYS;

  NodeList, ZONE1-INLETS, AC-OUTLET-NODE, DEH-OUT-NODE;
  NodeList, ZONE1-EXHAUSTS, AC-INLET-NODE, DEH-IN-NODE;
  ZoneHVAC:EquipmentConnections,
    ZONE1, ZONE-EQ, ZONE1-INLETS, ZONE1-EXHAUSTS, ZONE1-AIR-NODE, ZONE1-RETURN-NODE;

  Output:Variable, *, Zone Mean Air Temperature, Hourly;
  Output:Variable, *, Zone Air Relative Humidity, Hourly;
  Output:Variable, *, Zone Air Humidity Ratio, Hourly;
  Output:Variable, *, Cooling Coil Total Cooling Rate, Hourly;
  Output:Variable, *, Cooling Coil Sensible Cooling Rate, Hourly;
  Output:Variable, *, Cooling Coil Electricity Rate, Hourly;
  Output:Variable, *, Fan Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Removed Water Mass, Hourly;
  Output:Variable, *, Baseboard Electricity Rate, Hourly;
  Output:Variable, *, Site Outdoor Air Drybulb Temperature, Hourly;
"""


def run_eplus_case(label: str, epw_path: Path, **idf_kwargs) -> pd.DataFrame:
    case_dir = OUT_DIR / label
    case_dir.mkdir(parents=True, exist_ok=True)
    idf_path = case_dir / f"{label}.idf"
    idf_path.write_text(render_wet_idf(**idf_kwargs), encoding="utf-8")
    proc = subprocess.run(
        [str(EPLUS_EXE), "-w", str(epw_path), "-d", str(case_dir), "-r", str(idf_path)],
        cwd=str(case_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    err_path = case_dir / "eplusout.err"
    err_txt = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
    if proc.returncode != 0 or "**  Fatal  **" in err_txt:
        raise RuntimeError(
            f"EnergyPlus failed for {label} (rc={proc.returncode}):\n{err_txt[-1500:]}"
        )
    csv_path = case_dir / "eplusout.csv"
    return pd.read_csv(csv_path)


def _col(df: pd.DataFrame, substr: str) -> np.ndarray:
    matches = [c for c in df.columns if substr in c]
    if not matches:
        raise KeyError(f"Column matching {substr!r} not found in {list(df.columns)}")
    return pd.to_numeric(df[matches[0]], errors="coerce").to_numpy(dtype=float)


def _open_loop_replay(df_ep: pd.DataFrame) -> Dict:
    t_z = _col(df_ep, "Zone Mean Air Temperature")
    rh_z = _col(df_ep, "Zone Air Relative Humidity")
    w_z = _col(df_ep, "Zone Air Humidity Ratio")
    t_ext = _col(df_ep, "Site Outdoor Air Drybulb Temperature")
    q_cool = _col(df_ep, "Cooling Coil Total Cooling Rate")
    q_sens = _col(df_ep, "Cooling Coil Sensible Cooling Rate")
    p_coil = _col(df_ep, "Cooling Coil Electricity Rate")
    p_deh = _col(df_ep, "Zone Dehumidifier Electricity Rate")
    m_deh = _col(df_ep, "Zone Dehumidifier Removed Water Mass") / 3600.0  # kg/h -> kg/s

    p_rated_el = Q_COOL_RATED_W / COP_COOL_RATED
    hv_leg = HVACDevice(
        P_rated_w=p_rated_el,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=False),
        fan_power_w=0.0,
        power_model="legacy",
        shr_mode="fallback",
    )
    hv_upg = HVACDevice(
        P_rated_w=p_rated_el,
        Q_rated_cool_w=Q_COOL_RATED_W,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=True),
        fan_power_w=0.0,
        flow_m3h=HVAC_FLOW_M3S * 3600.0,
        shr_mode="enthalpy",
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
        plf_cd=0.15,
    )
    dh_leg = DEHDevice(
        P_ref_w=DEH_P_REF_W,
        smer=DEH_EF,
        fan_power_w=0.0,
        control="vfd",
        smer_map=False,
        power_basis="legacy_poly",
        low_temp_mode="clamp",
    )
    dh_upg = DEHDevice(
        P_ref_w=DEH_P_REF_W,
        smer=DEH_EF,
        fan_power_w=0.0,
        control="on_off",
        smer_map=True,
        power_basis="rated_map",
        low_temp_mode="clamp",
        plf_cd=0.05,
    )

    n = len(t_z)
    pc_leg = np.zeros(n)
    pc_upg = np.zeros(n)
    shr_leg = np.zeros(n)
    shr_upg = np.zeros(n)
    pd_leg = np.zeros(n)
    pd_upg = np.zeros(n)
    for i in range(n):
        rl = hv_leg.eval_for_load(max(0.0, q_cool[i]), t_z[i], rh_z[i], t_ext[i], mode="cool", T_setpoint=22.0)
        ru = hv_upg.eval_for_load(max(0.0, q_cool[i]), t_z[i], rh_z[i], t_ext[i], mode="cool", T_setpoint=22.0)
        pc_leg[i], pc_upg[i] = rl["P_comp_W"], ru["P_comp_W"]
        shr_leg[i], shr_upg[i] = rl["SHR"], ru["SHR"]
        pd_leg[i] = dh_leg.eval_for_load(max(0.0, m_deh[i]), t_z[i], rh_z[i], w_z[i])["P_elec_W"]
        pd_upg[i] = dh_upg.eval_for_load(max(0.0, m_deh[i]), t_z[i], rh_z[i], w_z[i])["P_elec_W"]

    # Isomorphic single-speed cycling coil replay (matches E+ Coil:Cooling:DX:SingleSpeed
    # architecture: no inverter boost, no shr_rh_guard).
    hv_iso = HVACDevice(
        P_rated_w=p_rated_el,
        Q_rated_cool_w=Q_COOL_RATED_W,
        cop=COPModel(mode="carnot", eta_II=0.35, cop_soft_cap=True),
        fan_power_w=0.0,
        flow_m3h=HVAC_FLOW_M3S * 3600.0,
        shr_mode="enthalpy",
        shr_rh_guard=0.0,
        power_model="capacity_anchored",
        cap_ft_cool=_EP_CAP_FT_COOL,
        eir_ft_cool=_EP_EIR_FT_COOL,
        cap_speed_poly=(0.0, 1.0, 0.0),
        eir_speed_poly=(1.0, 0.0, 0.0),
        plf_cd=0.15,
    )
    pc_iso = np.zeros(n)
    shr_iso = np.zeros(n)
    for i in range(n):
        if q_cool[i] <= 50.0:
            continue
        r1 = hv_iso.eval_steady(t_z[i], rh_z[i], t_ext[i], mod=1.0, mode="cool", T_setpoint=22.0)
        plr = min(1.0, max(0.0, q_cool[i] / max(r1["Q_total_W"], 1e-6)))
        plf = max(0.7, 1.0 - 0.15 * (1.0 - plr))
        pc_iso[i] = r1["P_comp_W"] * (plr / plf)
        shr_iso[i] = r1["SHR"]

    cool_mask = q_cool > 50.0
    shr_meas = np.where(cool_mask, np.clip(q_sens / np.maximum(q_cool, 1e-6), 0.0, 1.0), np.nan)
    deh_mask = m_deh > 1e-6
    return {
        "cooling_power_legacy": evaluate_timeseries_fit(p_coil[cool_mask], pc_leg[cool_mask]),
        "cooling_power_upgraded": evaluate_timeseries_fit(p_coil[cool_mask], pc_upg[cool_mask]),
        "cooling_power_iso_1speed": evaluate_timeseries_fit(p_coil[cool_mask], pc_iso[cool_mask]),
        "cooling_shr_legacy": evaluate_timeseries_fit(shr_meas[cool_mask], shr_leg[cool_mask]),
        "cooling_shr_upgraded": evaluate_timeseries_fit(shr_meas[cool_mask], shr_upg[cool_mask]),
        "cooling_shr_iso_1speed": evaluate_timeseries_fit(shr_meas[cool_mask], shr_iso[cool_mask]),
        "deh_power_legacy": evaluate_timeseries_fit(p_deh[deh_mask], pd_leg[deh_mask]) if deh_mask.any() else None,
        "deh_power_upgraded": evaluate_timeseries_fit(p_deh[deh_mask], pd_upg[deh_mask]) if deh_mask.any() else None,
        "ep_annual_coil_kwh": float(np.sum(p_coil) / 1000.0),
        "ep_annual_fan_kwh": float(np.sum(_col(df_ep, "Fan Electricity Rate")) / 1000.0),
        "ep_annual_deh_kwh": float(np.sum(p_deh) / 1000.0),
        "ep_annual_deh_water_kg": float(np.sum(_col(df_ep, "Zone Dehumidifier Removed Water Mass"))),
        "ep_annual_baseboard_kwh": float(np.sum(_col(df_ep, "Baseboard Electricity Rate")) / 1000.0),
    }


def _build_vfed_project(mode: str = "upgraded") -> DesignProject:
    # Exact 1-D FD PU-foam envelope (0.10 m, k=0.025, rho=40, c=1400, 250 m^2)
    # and air-node heat capacity C_z = V*rho*cp/3600 = 67.0 Wh/K.
    daily_water_l = Q_LAT_W * PHOTOPERIOD_H * 3600.0 / (latent_heat_vaporization(22.0) * 1000.0)
    upgraded = mode in ("upgraded", "iso_1speed")
    iso = mode == "iso_1speed"
    hvac_cfg = {
        "P_rated_w": Q_COOL_RATED_W / COP_COOL_RATED,
        "P_rated_heat_w": 6000.0,
        "heat_mode": "resistive",
        "fan_power_w": HVAC_FAN_W,
        "shr_rh_guard": 0.0 if iso else 40.0,
        "cop_mode": "carnot",
        "eta_II": 0.35,
    }
    if not upgraded:
        hvac_cfg.update({"power_model": "legacy", "shr_mode": "fallback", "cop_soft_cap": False})
    else:
        hvac_cfg.update(
            {
                "cop_soft_cap": True,
                "power_model": "capacity_anchored",
                "Q_rated_cool_w": Q_COOL_RATED_W,
                "cap_ft_cool": list(_EP_CAP_FT_COOL),
                "eir_ft_cool": list(_EP_EIR_FT_COOL),
                "hvac_flow_m3h": HVAC_FLOW_M3S * 3600.0,
                "shr_mode": "enthalpy",
                "plf_cd": 0.15,
            }
        )
    if iso:
        hvac_cfg.update(
            {
                "cap_speed_poly": (0.0, 1.0, 0.0),
                "eir_speed_poly": (1.0, 0.0, 0.0),
                "deadband_c": 0.2,
                "comp_mod_band_c": 0.01,
                "min_on_s": 0.0,
                "min_off_s": 0.0,
                "tau_q": 1.0,
                "tau_m": 1.0,
            }
        )
    deh_cfg = {
        "P_ref_w": DEH_P_REF_W,
        "smer": DEH_EF,
        "fan_power_w": 0.0,
        "control": "on_off" if upgraded else "vfd",
        "smer_map": upgraded,
        "power_basis": "rated_map" if upgraded else "legacy_poly",
        "low_temp_mode": "clamp",
        "plf_cd": 0.05 if upgraded else 0.0,
        "deadband_rh": 0.5 if iso else 1.0,
    }
    if iso:
        deh_cfg.update({"min_on_s": 0.0, "min_off_s": 0.0, "tau_q": 1.0, "tau_m": 1.0})
    return DesignProject.from_dict(
        {
            "name": f"eplus_wet_parity_{mode}",
            "site": {"lat": 39.8, "lon": -104.7, "tz_hours": -7.0},
            "space": {"timestep_s": 120.0},
            "envelope": {
                "U_wall_A": 0.0,
                "A_window": 0.0,
                "ach": ACH,
                "V_room": L_X * L_Y * H_Z,
                "C_z": 67.0,
                "wall_fd_nodes": 12,
                "wall_layers": [(0.10, 0.025, 40.0, 1400.0)],
                "wall_area_m2": 250.0,
                "h_ext_wm2": 25.0,
                "h_int_c_wm2": 3.0,
                "C_mass": 1.0,
                "g_sm": 1e-3,
            },
            "led": {
                "auto_deduce": False,
                "power_w": LED_W,
                "light_start_hour": LIGHT_START_H,
                "photoperiod_hours": PHOTOPERIOD_H,
                "heat_fraction": 1.0,
            },
            "transpiration": {
                "method": "daily",
                "daily_water_L": daily_water_l,
                "dark_transpiration_frac": 0.0,
            },
            "setpoints": {
                "T_light": 22.0,
                "T_dark": 22.0,
                "T_heat": 18.0,
                "RH": 60.0,
                "RH_dark": 60.0,
            },
            "hvac": hvac_cfg,
            "deh": deh_cfg,
            "opex": {"labor_cost_per_year": 0.0, "misc_opex_per_year": 0.0, "water_cost_per_m3": 0.0},
        }
    )


def _closed_loop(df_ep: pd.DataFrame, epw_path: Path, mode: str) -> Dict:
    wx = load_epw(str(epw_path))
    p = _build_vfed_project(mode=mode)
    res = DesignEngine().run(p, weather=wx)
    ts = res.timeseries
    t_ep = _col(df_ep, "Zone Mean Air Temperature")
    rh_ep = _col(df_ep, "Zone Air Relative Humidity")
    return {
        "vfed_annual_hvac_kwh": float(np.sum(ts["E_hvac_Wh"]) / 1000.0),
        "vfed_annual_deh_kwh": float(np.sum(ts["E_deh_Wh"]) / 1000.0),
        "vfed_deh_water_kg": float(res.summary["dehumidifier_performance"]["deh_actual_dehum_kg"]),
        "vfed_hvac_water_kg": float(res.summary["dehumidifier_performance"]["hvac_actual_dehum_kg"]),
        "tz_fit": evaluate_timeseries_fit(t_ep, np.asarray(ts["T_z"], dtype=float)),
        "rh_fit": evaluate_timeseries_fit(rh_ep, np.asarray(ts["RH_z"], dtype=float)),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: Dict = {}
    for city, epw in (("denver_dry", DENVER_EPW), ("tampa_humid", TAMPA_EPW)):
        df_ep = run_eplus_case(city, epw)
        ol = _open_loop_replay(df_ep)
        cl_leg = _closed_loop(df_ep, epw, mode="legacy")
        cl_upg = _closed_loop(df_ep, epw, mode="upgraded")
        cl_iso = _closed_loop(df_ep, epw, mode="iso_1speed")
        results[city] = {
            "open_loop_replay": ol,
            "closed_loop_legacy": cl_leg,
            "closed_loop_upgraded": cl_upg,
            "closed_loop_iso_1speed": cl_iso,
        }

    (OUT_DIR / "wet_benchmark_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    lines = [
        "# EnergyPlus 23.1 Wet-Case Parity Report (V2a)",
        "",
        "Room: 200 m^3 insulated windowless PFAL (1-D FD PU-foam, C_z=67 Wh/K, dt=120 s), 3200 W LED (16 h/d), 300 W latent transpiration (16 h/d), 10 kW DX coil (COP 3.3, 1800 m^3/h), 30 L/day DX dehumidifier (EF 2.0, RH_sp 60%).",
        "",
    ]
    for city, block in results.items():
        ol = block["open_loop_replay"]
        cll = block["closed_loop_legacy"]
        clu = block["closed_loop_upgraded"]
        cli = block["closed_loop_iso_1speed"]
        ep_hvac_tot = ol["ep_annual_coil_kwh"] + ol["ep_annual_fan_kwh"] + ol["ep_annual_baseboard_kwh"]
        lines += [
            f"## {city}",
            "",
            "### Open-Loop Device Replay (E+ hourly inputs -> VFED `eval_for_load`)",
            "",
            "| Channel | Legacy CV(RMSE) % | Upgraded CV(RMSE) % | Legacy NMBE % | Upgraded NMBE % | Upgraded R2 |",
            "|---|---:|---:|---:|---:|---:|",
            f"| Cooling coil power (VFD vs E+ 1-speed) | {ol['cooling_power_legacy']['cv_rmse_pct']:.2f} | {ol['cooling_power_upgraded']['cv_rmse_pct']:.2f} | {ol['cooling_power_legacy']['nmbe_pct']:+.2f} | {ol['cooling_power_upgraded']['nmbe_pct']:+.2f} | {ol['cooling_power_upgraded']['r2']:.3f} |",
            f"| Cooling coil power (iso 1-speed, no guard) | — | {ol['cooling_power_iso_1speed']['cv_rmse_pct']:.2f} | — | {ol['cooling_power_iso_1speed']['nmbe_pct']:+.2f} | {ol['cooling_power_iso_1speed']['r2']:.3f} |",
            f"| Cooling SHR (with 55% guard) | {ol['cooling_shr_legacy']['cv_rmse_pct']:.2f} | {ol['cooling_shr_upgraded']['cv_rmse_pct']:.2f} | {ol['cooling_shr_legacy']['nmbe_pct']:+.2f} | {ol['cooling_shr_upgraded']['nmbe_pct']:+.2f} | {ol['cooling_shr_upgraded']['r2']:.3f} |",
            f"| Cooling SHR (iso 1-speed, no guard) | — | {ol['cooling_shr_iso_1speed']['cv_rmse_pct']:.2f} | — | {ol['cooling_shr_iso_1speed']['nmbe_pct']:+.2f} | {ol['cooling_shr_iso_1speed']['r2']:.3f} |",
        ]
        if ol["deh_power_upgraded"] is not None:
            lines.append(
                f"| DEH power | {ol['deh_power_legacy']['cv_rmse_pct']:.2f} | {ol['deh_power_upgraded']['cv_rmse_pct']:.2f} | {ol['deh_power_legacy']['nmbe_pct']:+.2f} | {ol['deh_power_upgraded']['nmbe_pct']:+.2f} | {ol['deh_power_upgraded']['r2']:.3f} |"
            )
        lines += [
            "",
            "### Closed-Loop Full-Year Parity",
            "",
            "| Metric | EnergyPlus 23.1 | VFED Legacy | VFED Upgraded (VFD) | VFED Iso 1-Speed |",
            "|---|---:|---:|---:|---:|",
            f"| HVAC total (kWh/yr) | {ep_hvac_tot:.1f} | {cll['vfed_annual_hvac_kwh']:.1f} | {clu['vfed_annual_hvac_kwh']:.1f} | {cli['vfed_annual_hvac_kwh']:.1f} |",
            f"| DEH electricity (kWh/yr) | {ol['ep_annual_deh_kwh']:.1f} | {cll['vfed_annual_deh_kwh']:.1f} | {clu['vfed_annual_deh_kwh']:.1f} | {cli['vfed_annual_deh_kwh']:.1f} |",
            f"| DEH water removed (kg/yr) | {ol['ep_annual_deh_water_kg']:.1f} | {cll['vfed_deh_water_kg']:.1f} | {clu['vfed_deh_water_kg']:.1f} | {cli['vfed_deh_water_kg']:.1f} |",
            f"| HVAC coil water (kg/yr) | — | {cll['vfed_hvac_water_kg']:.1f} | {clu['vfed_hvac_water_kg']:.1f} | {cli['vfed_hvac_water_kg']:.1f} |",
            f"| T_z RMSE (C) | ref | {cll['tz_fit']['rmse']:.2f} | {clu['tz_fit']['rmse']:.2f} | {cli['tz_fit']['rmse']:.2f} |",
            f"| RH_z RMSE (% pts) | ref | {cll['rh_fit']['rmse']:.2f} | {clu['rh_fit']['rmse']:.2f} | {cli['rh_fit']['rmse']:.2f} |",
            "",
        ]
    (OUT_DIR / "wet_benchmark_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", OUT_DIR / "wet_benchmark_report.md")
    print(json.dumps({c: {"cool_cv_leg": round(b["open_loop_replay"]["cooling_power_legacy"]["cv_rmse_pct"], 2), "cool_cv_upg": round(b["open_loop_replay"]["cooling_power_upgraded"]["cv_rmse_pct"], 2), "shr_cv_leg": round(b["open_loop_replay"]["cooling_shr_legacy"]["cv_rmse_pct"], 2), "shr_cv_upg": round(b["open_loop_replay"]["cooling_shr_upgraded"]["cv_rmse_pct"], 2), "deh_cv_upg": round(b["open_loop_replay"]["deh_power_upgraded"]["cv_rmse_pct"], 2) if b["open_loop_replay"]["deh_power_upgraded"] else None} for c, b in results.items()}, indent=2))


if __name__ == "__main__":
    main()
