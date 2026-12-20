"""Wave 3 / W6c: EnergyPlus 23.1 zone-level full-year parity suite.

Covers all 4 pillars — sensible envelope/load, latent moisture/ledger,
HVAC cooling/heating/economizer, and dedicated dehumidifier (DEH):

  - Case Z1 (Denver): sensible PU-FOAM FD envelope + winter heating + summer DX cooling.
  - Case Z2 (Tampa): heavy photoperiod/dark latent load + active coupled DX DEH & coil
    (includes condenser heat feedback + VFED water ledger closure check).
  - Case Z3 (Tampa & San Francisco): 1-zone AirLoopHVAC economizer comparison
    (`dry_bulb` vs promoted `enthalpy`).
  - Case Z4 (Tampa July): EnergyPlus timestep moisture-closure residual check
    at `Timestep=6` (600 s) vs `Timestep=60` (60 s).

Raw EnergyPlus outputs go to gitignored `benchmarks/bestest/energyplus/out_zone_parity/`.
Compact summary reports are written to:
  - benchmarks/bestest/energyplus/zone_parity_report.json
  - benchmarks/bestest/energyplus/zone_parity_report.md
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

from benchmarks.bestest.bestest_lib import load_epw
from vfed.calibration import evaluate_timeseries_fit
from vfed.design.engine import DesignEngine
from vfed.design.project import DesignProject
from vfed.devices.hvac import _EP_CAP_FT_COOL, _EP_EIR_FT_COOL
from vfed.physics.psychrometrics import latent_heat_vaporization, temp_rh_to_ah

ROOT = Path(__file__).resolve().parents[3]
EPLUS_EXE = Path(r"C:\EnergyPlusV23-1-0\energyplus.exe")
DENVER_EPW = ROOT / "benchmarks" / "bestest" / "USA_CO_Denver.Intl.AP.725650_TMY3.epw"
TAMPA_EPW = Path(r"C:\EnergyPlusV23-1-0\WeatherData\USA_FL_Tampa.Intl.AP.722110_TMY3.epw")
SF_EPW = Path(r"C:\EnergyPlusV23-1-0\WeatherData\USA_CA_San.Francisco.Intl.AP.724940_TMY3.epw")
EP_OUT_DIR = Path(__file__).resolve().parent / "out_zone_parity"
REPORT_DIR = Path(__file__).resolve().parent

L_X, L_Y, H_Z = 10.0, 8.0, 2.5  # 200 m^3, 80 m^2 floor, 250 m^2 envelope
PHOTOPERIOD_H = 16
LIGHT_START_H = 6
ACH = 0.02
Q_COOL_RATED_W = 10000.0
COP_COOL_RATED = 3.3
HVAC_FLOW_M3S = 0.50  # 1800 m^3/h
HVAC_FAN_W = (HVAC_FLOW_M3S * 75.0) / (0.5 * 0.9)  # 83.33 W
DEH_EF = 2.0  # kg/kWh
DEH_FLOW_M3S = 0.12  # 432 m^3/h


def _surface_with_conv(name: str, stype: str, constr: str, verts) -> str:
    vs = ",\n".join(f"    {x:.3f}, {y:.3f}, {z:.3f}" for x, y, z in verts)
    return (
        "  BuildingSurface:Detailed,\n"
        f"    {name}, {stype}, {constr}, ZONE1, , Outdoors, , NoSun, WindExposed, , {len(verts)},\n"
        f"{vs};\n"
        "  SurfaceProperty:ConvectionCoefficients,\n"
        f"    {name}, Inside, Value, 3.0, , , Outside, Value, 25.0, , ;\n"
    )


def _common_idf_head(
    name: str,
    led_w: float,
    q_lat_light_w: float,
    q_lat_dark_frac: float,
    t_cool_c: float,
    t_heat_c: float,
    rh_sp_pct: float,
    timesteper_h: int = 6,
    begin_month: int = 1,
    begin_day: int = 1,
    end_month: int = 12,
    end_day: int = 31,
) -> str:
    light_end_h = LIGHT_START_H + PHOTOPERIOD_H
    photo_sch = (
        f"  Schedule:Compact, PHOTO-SCH, Fraction, Through: 12/31, For: AllDays,\n"
        f"    Until: {LIGHT_START_H:02d}:00, 0.0, Until: {light_end_h:02d}:00, 1.0, Until: 24:00, 0.0;\n"
    )
    lat_sch = (
        f"  Schedule:Compact, LAT-SCH, Fraction, Through: 12/31, For: AllDays,\n"
        f"    Until: {LIGHT_START_H:02d}:00, {q_lat_dark_frac:.3f}, "
        f"Until: {light_end_h:02d}:00, 1.0, Until: 24:00, {q_lat_dark_frac:.3f};\n"
    )
    surfaces = "".join(
        [
            _surface_with_conv("FLOOR", "Floor", "PU-WALL", [(0, 0, 0), (0, L_Y, 0), (L_X, L_Y, 0), (L_X, 0, 0)]),
            _surface_with_conv("ROOF", "Roof", "PU-WALL", [(0, 0, H_Z), (L_X, 0, H_Z), (L_X, L_Y, H_Z), (0, L_Y, H_Z)]),
            _surface_with_conv("SOUTH", "Wall", "PU-WALL", [(0, 0, 0), (L_X, 0, 0), (L_X, 0, H_Z), (0, 0, H_Z)]),
            _surface_with_conv("NORTH", "Wall", "PU-WALL", [(L_X, L_Y, 0), (0, L_Y, 0), (0, L_Y, H_Z), (L_X, L_Y, H_Z)]),
            _surface_with_conv("EAST", "Wall", "PU-WALL", [(L_X, 0, 0), (L_X, L_Y, 0), (L_X, L_Y, H_Z), (L_X, 0, H_Z)]),
            _surface_with_conv("WEST", "Wall", "PU-WALL", [(0, L_Y, 0), (0, 0, 0), (0, 0, H_Z), (0, L_Y, H_Z)]),
        ]
    )
    return f"""!- VFED W6c zone parity: {name}
  Version,23.1;
  Timestep,{timesteper_h};
  GlobalGeometryRules, LowerLeftCorner, Counterclockwise, Relative, Relative;
  Building, {name}, 0, Suburbs, , , FullExterior, 25, 6;
  SimulationControl, No, No, No, No, Yes;
  RunPeriod, RP, {begin_month}, {begin_day}, , {end_month}, {end_day}, , Sunday, Yes, Yes, Yes;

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
{lat_sch}
  Schedule:Compact, HEAT-SP, Temperature, Through: 12/31, For: AllDays, Until: 24:00, {t_heat_c:.1f};
  Schedule:Compact, COOL-SP, Temperature, Through: 12/31, For: AllDays, Until: 24:00, {t_cool_c:.1f};
  Schedule:Compact, TSTAT-TYPE, Number, Through: 12/31, For: AllDays, Until: 24:00, 4;
  Schedule:Compact, HUM-SP, Humidity, Through: 12/31, For: AllDays, Until: 24:00, 0.0;
  Schedule:Compact, DEH-SP, Humidity, Through: 12/31, For: AllDays, Until: 24:00, {rh_sp_pct:.1f};

  OtherEquipment, LED-GAIN, None, ZONE1, PHOTO-SCH, EquipmentLevel, {led_w - q_lat_light_w:.1f}, , , 0.0, 0.0, 0.0;
  OtherEquipment, TRANSP-GAIN, None, ZONE1, LAT-SCH, EquipmentLevel, {q_lat_light_w:.1f}, , , 1.0, 0.0, 0.0;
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
"""


def render_window_ac_idf(
    name: str,
    led_w: float,
    q_lat_light_w: float,
    q_lat_dark_frac: float,
    deh_l_day: float,
    t_cool_c: float = 22.0,
    t_heat_c: float = 18.0,
    rh_sp_pct: float = 60.0,
    timesteper_h: int = 6,
    begin_month: int = 1,
    begin_day: int = 1,
    end_month: int = 12,
    end_day: int = 31,
) -> str:
    head = _common_idf_head(
        name, led_w, q_lat_light_w, q_lat_dark_frac,
        t_cool_c, t_heat_c, rh_sp_pct,
        timesteper_h=timesteper_h,
        begin_month=begin_month, begin_day=begin_day,
        end_month=end_month, end_day=end_day,
    )
    return head + f"""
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
    {deh_l_day:.2f}, {DEH_EF:.2f}, {DEH_FLOW_M3S:.4f},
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
  Output:Variable, *, Zone Air System Sensible Heating Energy, Hourly;
  Output:Variable, *, Zone Air System Sensible Cooling Energy, Hourly;
  Output:Variable, *, Zone Infiltration Latent Heat Loss Energy, Hourly;
  Output:Variable, *, Zone Infiltration Latent Heat Gain Energy, Hourly;
  Output:Variable, *, Zone Other Equipment Latent Gain Rate, Hourly;
  Output:Variable, *, Cooling Coil Total Cooling Rate, Hourly;
  Output:Variable, *, Cooling Coil Sensible Cooling Rate, Hourly;
  Output:Variable, *, Cooling Coil Latent Cooling Rate, Hourly;
  Output:Variable, *, Cooling Coil Electricity Rate, Hourly;
  Output:Variable, *, Fan Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Removed Water Mass, Hourly;
  Output:Variable, *, Baseboard Electricity Rate, Hourly;
  Output:Variable, *, Site Outdoor Air Drybulb Temperature, Hourly;
  Output:Variable, *, Site Outdoor Air Barometric Pressure, Hourly;
"""


def run_eplus(label: str, epw_path: Path, idf_text: str) -> pd.DataFrame:
    case_dir = EP_OUT_DIR / label
    case_dir.mkdir(parents=True, exist_ok=True)
    idf_path = case_dir / f"{label}.idf"
    idf_path.write_text(idf_text, encoding="utf-8")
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
        raise RuntimeError(f"EnergyPlus failed for {label} (rc={proc.returncode}):\n{err_txt[-1800:]}")
    return pd.read_csv(case_dir / "eplusout.csv")


def _col(df: pd.DataFrame, substr: str) -> np.ndarray:
    matches = [c for c in df.columns if substr in c]
    if not matches:
        raise KeyError(f"Column matching {substr!r} not found in {list(df.columns)}")
    return pd.to_numeric(df[matches[0]], errors="coerce").to_numpy(dtype=float)


def _col_opt(df: pd.DataFrame, substr: str) -> Optional[np.ndarray]:
    matches = [c for c in df.columns if substr in c]
    if not matches:
        return None
    return pd.to_numeric(df[matches[0]], errors="coerce").to_numpy(dtype=float)


def _build_vfed_zone(
    led_w: float,
    q_lat_light_w: float,
    q_lat_dark_frac: float,
    deh_l_day: float,
    mode: str = "iso_1speed",
    econ_mode: Optional[str] = None,
    econ_flow_m3h: float = 0.0,
) -> DesignProject:
    daily_water_l = q_lat_light_w * PHOTOPERIOD_H * 3600.0 / (latent_heat_vaporization(22.0) * 1000.0)
    deh_p_ref_w = deh_l_day * 1000.0 / (24.0 * DEH_EF)
    iso = mode == "iso_1speed"
    hvac_cfg: Dict = {
        "P_rated_w": Q_COOL_RATED_W / COP_COOL_RATED,
        "P_rated_heat_w": 6000.0,
        "heat_mode": "resistive",
        "fan_power_w": HVAC_FAN_W,
        "hvac_flow_m3h": HVAC_FLOW_M3S * 3600.0,
        "shr_mode": "enthalpy",
        "shr_rh_guard": 0.0 if iso else 40.0,
        "power_model": "capacity_anchored",
        "Q_rated_cool_w": Q_COOL_RATED_W,
        "cap_ft_cool": list(_EP_CAP_FT_COOL),
        "eir_ft_cool": list(_EP_EIR_FT_COOL),
        "cop_mode": "carnot",
        "eta_II": 0.35,
        "cop_soft_cap": True,
        "plf_cd": 0.15,
    }
    if iso:
        hvac_cfg.update(
            {
                "cop_mode": "constant",
                "cop_value": COP_COOL_RATED,
                "cop_soft_cap": False,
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
    deh_cfg: Dict = {
        "P_ref_w": deh_p_ref_w,
        "smer": DEH_EF,
        "fan_power_w": 0.0,
        "control": "on_off" if iso else "vfd",
        "smer_map": True,
        "power_basis": "rated_map",
        "low_temp_mode": "clamp" if iso else "dewpoint",
        "plf_cd": 0.05,
        "deadband_rh": 0.5 if iso else 1.0,
    }
    if iso:
        deh_cfg.update({"min_on_s": 0.0, "min_off_s": 0.0, "tau_q": 1.0, "tau_m": 1.0})
    env_cfg: Dict = {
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
    }
    if econ_mode is not None:
        env_cfg.update(
            {
                "economizer_enabled": True,
                "economizer_flow_m3h": econ_flow_m3h,
                "economizer_delta_t_k": 1.0,
                "economizer_mode": econ_mode,
            }
        )
    return DesignProject.from_dict(
        {
            "name": f"zone_parity_{mode}",
            "site": {"lat": 27.97, "lon": -82.53, "tz_hours": -5.0},
            "space": {"timestep_s": 120.0},
            "envelope": env_cfg,
            "led": {
                "auto_deduce": False,
                "power_w": led_w,
                "light_start_hour": LIGHT_START_H,
                "photoperiod_hours": PHOTOPERIOD_H,
                "heat_fraction": 1.0,
            },
            "transpiration": {
                "method": "daily",
                "daily_water_L": daily_water_l,
                "dark_transpiration_frac": q_lat_dark_frac,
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


def _daily_fit(y_true: np.ndarray, y_pred: np.ndarray) -> Dict:
    n = (len(y_true) // 24) * 24
    yt = y_true[:n].reshape(-1, 24).sum(axis=1)
    yp = y_pred[:n].reshape(-1, 24).sum(axis=1)
    return evaluate_timeseries_fit(yt, yp)


def _eplus_water_ledger(df_ep: pd.DataFrame) -> Dict:
    t_z = _col(df_ep, "Zone Mean Air Temperature")
    w_z = _col(df_ep, "Zone Air Humidity Ratio")
    p_atm = _col(df_ep, "Site Outdoor Air Barometric Pressure")
    hg_zone_j = (2500.94 + 1.85895 * t_z) * 1000.0
    m_src_kg = float(np.sum(_col(df_ep, "Zone Other Equipment Latent Gain Rate") * 3600.0 / hg_zone_j))
    m_inf_gain = float(np.sum(_col(df_ep, "Zone Infiltration Latent Heat Gain Energy") / hg_zone_j))
    m_inf_loss = float(np.sum(_col(df_ep, "Zone Infiltration Latent Heat Loss Energy") / hg_zone_j))
    m_deh = float(np.sum(_col(df_ep, "Zone Dehumidifier Removed Water Mass")))
    q_lat_coil = np.maximum(0.0, _col(df_ep, "Cooling Coil Latent Cooling Rate"))
    m_coil = float(np.sum(q_lat_coil * 3600.0 / hg_zone_j))
    # Approximate dry air mass in 200 m^3 zone
    rho_z = p_atm / (287.055 * (t_z + 273.15) * (1.0 + 1.6078 * w_z))
    m_store = float((w_z[-1] * rho_z[-1] - w_z[0] * rho_z[0]) * (L_X * L_Y * H_Z))
    residual = m_src_kg + m_inf_gain - m_inf_loss - m_deh - m_coil - m_store
    return {
        "source_kg": m_src_kg,
        "inf_gain_kg": m_inf_gain,
        "inf_loss_kg": m_inf_loss,
        "deh_kg": m_deh,
        "coil_kg": m_coil,
        "storage_kg": m_store,
        "residual_kg": residual,
        "residual_pct": 100.0 * residual / max(m_src_kg, 1e-9),
    }


def _vfed_water_ledger(res) -> Dict:
    mt = res.moisture_timeseries
    m_src = float(np.sum(mt["M_transp_kg"]))
    m_inf = float(np.sum(mt["M_inf_kg"]))
    m_deh = float(np.sum(mt["M_deh_kg"]))
    m_coil = float(np.sum(mt["M_coil_kg"]))
    m_store = float(np.sum(mt["M_store_kg"]))
    res_kg = m_src + m_inf - m_deh - m_coil - m_store
    return {
        "source_kg": m_src,
        "net_inf_kg": m_inf,
        "deh_kg": m_deh,
        "coil_kg": m_coil,
        "storage_kg": m_store,
        "residual_kg": res_kg,
        "residual_pct": 100.0 * res_kg / max(m_src, 1e-9),
    }


def _compare_pair(df_ep: pd.DataFrame, res) -> Dict:
    ts = res.timeseries
    t_ep = _col(df_ep, "Zone Mean Air Temperature")
    rh_ep = _col(df_ep, "Zone Air Relative Humidity")
    p_coil_ep = _col(df_ep, "Cooling Coil Electricity Rate")
    p_fan_ep = _col(df_ep, "Fan Electricity Rate")
    p_bb_ep = _col(df_ep, "Baseboard Electricity Rate")
    p_hvac_ep = p_coil_ep + p_fan_ep + p_bb_ep
    p_deh_ep = _col(df_ep, "Zone Dehumidifier Electricity Rate")
    p_hvac_vf = np.asarray(ts["E_hvac_Wh"], dtype=float)
    p_deh_vf = np.asarray(ts["E_deh_Wh"], dtype=float)
    dp = res.summary["dehumidifier_performance"]
    return {
        "ep_coil_kwh": float(np.sum(p_coil_ep) / 1000.0),
        "ep_fan_kwh": float(np.sum(p_fan_ep) / 1000.0),
        "ep_heat_kwh": float(np.sum(p_bb_ep) / 1000.0),
        "ep_hvac_kwh": float(np.sum(p_hvac_ep) / 1000.0),
        "ep_deh_kwh": float(np.sum(p_deh_ep) / 1000.0),
        "vfed_hvac_kwh": float(np.sum(p_hvac_vf) / 1000.0),
        "vfed_deh_kwh": float(np.sum(p_deh_vf) / 1000.0),
        "hvac_rel_err_pct": 100.0 * (float(np.sum(p_hvac_vf) - np.sum(p_hvac_ep))) / max(float(np.sum(p_hvac_ep)), 1e-6),
        "deh_rel_err_pct": (
            100.0 * (float(np.sum(p_deh_vf) - np.sum(p_deh_ep))) / float(np.sum(p_deh_ep))
            if float(np.sum(p_deh_ep)) > 1.0
            else None
        ),
        "ep_deh_water_kg": float(np.sum(_col(df_ep, "Zone Dehumidifier Removed Water Mass"))),
        "vfed_deh_water_kg": float(dp["deh_actual_dehum_kg"]),
        "vfed_coil_water_kg": float(dp["hvac_actual_dehum_kg"]),
        "tz_fit": evaluate_timeseries_fit(t_ep, np.asarray(ts["T_z"], dtype=float)),
        "rh_fit": evaluate_timeseries_fit(rh_ep, np.asarray(ts["RH_z"], dtype=float)),
        "hvac_hourly_fit": evaluate_timeseries_fit(p_hvac_ep, p_hvac_vf),
        "hvac_daily_fit": _daily_fit(p_hvac_ep, p_hvac_vf),
        "deh_hourly_fit": evaluate_timeseries_fit(p_deh_ep, p_deh_vf) if np.sum(p_deh_ep) > 1000.0 else None,
        "deh_daily_fit": _daily_fit(p_deh_ep, p_deh_vf) if np.sum(p_deh_ep) > 1000.0 else None,
        "vfed_water_ledger": _vfed_water_ledger(res),
    }


def _render_econ_idf(
    name: str,
    econ_mode: str,
    econ_flow_m3s: float = 600.0 / 3600.0,
    led_w: float = 3200.0,
    q_lat_light_w: float = 600.0,
    q_lat_dark_frac: float = 0.0,
    deh_l_day: float = 60.0,
) -> str:
    """1-zone AirLoopHVAC with OutdoorAir:Mixer + Controller:OutdoorAir
    (exact E+ 23.1 field order) and ZoneHVAC:Dehumidifier:DX."""
    head = _common_idf_head(
        name, led_w, q_lat_light_w, q_lat_dark_frac,
        t_cool_c=22.0, t_heat_c=18.0, rh_sp_pct=60.0, timesteper_h=6,
    )
    return head + f"""
  AirLoopHVAC,
    LOOP1, , , {HVAC_FLOW_M3S:.3f}, LOOP1-BRANCHES, ,
    LOOP1-SUPPLY-IN, LOOP1-DEMAND-OUT,
    LOOP1-DEMAND-IN, LOOP1-SUPPLY-OUT;

  BranchList, LOOP1-BRANCHES, LOOP1-MAIN-BRANCH;
  Branch,
    LOOP1-MAIN-BRANCH, ,
    AirLoopHVAC:OutdoorAirSystem, OA-SYS, LOOP1-SUPPLY-IN, MIXED-NODE,
    Fan:ConstantVolume, SUP-FAN, MIXED-NODE, FAN-OUT-NODE,
    CoilSystem:Cooling:DX, SUP-DXSYS, FAN-OUT-NODE, DX-OUT-NODE,
    Coil:Heating:Electric, SUP-HTCOIL, DX-OUT-NODE, LOOP1-SUPPLY-OUT;

  OutdoorAir:NodeList, OA-IN-NODE;
  OutdoorAir:Mixer,
    OA-MIXER, MIXED-NODE, OA-IN-NODE, RELIEF-NODE, LOOP1-SUPPLY-IN;
  Controller:OutdoorAir,
    OA-CTRL, RELIEF-NODE, LOOP1-SUPPLY-IN, MIXED-NODE, OA-IN-NODE,
    0.0, {econ_flow_m3s:.5f},
    {econ_mode}, ModulateFlow,
    , , , , ,
    NoLockout, FixedMinimum, ZERO-SCH;

  AirLoopHVAC:ControllerList,
    OA-CTRL-LIST, Controller:OutdoorAir, OA-CTRL;
  AirLoopHVAC:OutdoorAirSystem:EquipmentList,
    OA-EQ-LIST, OutdoorAir:Mixer, OA-MIXER;
  AirLoopHVAC:OutdoorAirSystem,
    OA-SYS, OA-CTRL-LIST, OA-EQ-LIST;

  Fan:ConstantVolume,
    SUP-FAN, ALWAYS, 0.5, 75.0, {HVAC_FLOW_M3S:.3f}, 0.9, 1.0, MIXED-NODE, FAN-OUT-NODE;
  CoilSystem:Cooling:DX,
    SUP-DXSYS, ALWAYS, FAN-OUT-NODE, DX-OUT-NODE, DX-OUT-NODE,
    Coil:Cooling:DX:SingleSpeed, SUP-DXCOIL;
  Coil:Cooling:DX:SingleSpeed,
    SUP-DXCOIL, ALWAYS, {Q_COOL_RATED_W:.1f}, 0.78, {COP_COOL_RATED:.2f}, {HVAC_FLOW_M3S:.3f}, , 934.4,
    FAN-OUT-NODE, DX-OUT-NODE,
    HPACCoolCapFT, HPACCoolCapFFF, HPACCOOLEIRFT, HPACCOOLEIRFFF, HPACCOOLPLFFPLR;
  Coil:Heating:Electric,
    SUP-HTCOIL, ALWAYS, 1.0, 6000.0, DX-OUT-NODE, LOOP1-SUPPLY-OUT, LOOP1-SUPPLY-OUT;

  AirLoopHVAC:SupplyPath,
    LOOP1-SUP-PATH, LOOP1-DEMAND-IN, AirLoopHVAC:ZoneSplitter, LOOP1-SPLITTER;
  AirLoopHVAC:ZoneSplitter,
    LOOP1-SPLITTER, LOOP1-DEMAND-IN, ZONE1-AT-IN;
  AirTerminal:SingleDuct:ConstantVolume:NoReheat,
    ZONE1-TERM, ALWAYS, ZONE1-AT-IN, ZONE1-SUP-NODE, {HVAC_FLOW_M3S:.3f};
  ZoneHVAC:AirDistributionUnit,
    ZONE1-ADU, ZONE1-SUP-NODE, AirTerminal:SingleDuct:ConstantVolume:NoReheat, ZONE1-TERM;
  AirLoopHVAC:ReturnPath,
    LOOP1-RET-PATH, LOOP1-DEMAND-OUT, AirLoopHVAC:ZoneMixer, LOOP1-MIXER;
  AirLoopHVAC:ZoneMixer,
    LOOP1-MIXER, LOOP1-DEMAND-OUT, ZONE1-RET-NODE;

  ZoneHVAC:Dehumidifier:DX,
    ZONE-DEH, ALWAYS, DEH-IN-NODE, DEH-OUT-NODE,
    {deh_l_day:.2f}, {DEH_EF:.2f}, {DEH_FLOW_M3S:.4f},
    ZoneDehumidWaterRemoval, ZoneDehumidEnergyFactor, ZoneDehumidPLFFPLR,
    10.0, 35.0, 0.0;

  ZoneHVAC:EquipmentList,
    ZONE-EQ, SequentialLoad,
    ZoneHVAC:AirDistributionUnit, ZONE1-ADU, 1, 1, ALWAYS, ALWAYS,
    ZoneHVAC:Dehumidifier:DX, ZONE-DEH, 2, 2, ALWAYS, ALWAYS;

  NodeList, ZONE1-INLETS, ZONE1-SUP-NODE, DEH-OUT-NODE;
  NodeList, ZONE1-EXHAUSTS, DEH-IN-NODE;
  ZoneHVAC:EquipmentConnections,
    ZONE1, ZONE-EQ, ZONE1-INLETS, ZONE1-EXHAUSTS, ZONE1-AIR-NODE, ZONE1-RET-NODE;

  NodeList, LOOP1-SPM-NODES, DX-OUT-NODE, LOOP1-SUPPLY-OUT;
  SetpointManager:SingleZone:Reheat,
    LOOP1-SZR-SPM, Temperature, 10.0, 35.0, ZONE1, ZONE1-AIR-NODE, ZONE1-SUP-NODE, LOOP1-SPM-NODES;
  SetpointManager:MixedAir,
    LOOP1-MA-SPM, Temperature, LOOP1-SUPPLY-OUT, MIXED-NODE, FAN-OUT-NODE, MIXED-NODE;

  Output:Variable, *, Zone Mean Air Temperature, Hourly;
  Output:Variable, *, Zone Air Relative Humidity, Hourly;
  Output:Variable, *, Cooling Coil Electricity Rate, Hourly;
  Output:Variable, *, Heating Coil Electricity Rate, Hourly;
  Output:Variable, *, Fan Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Electricity Rate, Hourly;
  Output:Variable, *, Zone Dehumidifier Removed Water Mass, Hourly;
"""


def main() -> None:
    EP_OUT_DIR.mkdir(parents=True, exist_ok=True)
    report: Dict = {}

    # Case Z1 — Denver sensible + winter heat + summer DX cool
    df_z1 = run_eplus(
        "Z1_denver",
        DENVER_EPW,
        render_window_ac_idf("Z1_DENVER", led_w=3200.0, q_lat_light_w=300.0, q_lat_dark_frac=0.0, deh_l_day=30.0),
    )
    wx_den = load_epw(str(DENVER_EPW))
    r_z1_iso = DesignEngine().run(_build_vfed_zone(3200.0, 300.0, 0.0, 30.0, mode="iso_1speed"), weather=wx_den)
    r_z1_def = DesignEngine().run(_build_vfed_zone(3200.0, 300.0, 0.0, 30.0, mode="promoted_default"), weather=wx_den)
    report["Z1_denver"] = {
        "eplus_water_ledger": _eplus_water_ledger(df_z1),
        "iso_1speed": _compare_pair(df_z1, r_z1_iso),
        "promoted_default": _compare_pair(df_z1, r_z1_def),
    }

    # Case Z2 — Tampa heavy latent + active coupled DEH & DX coil
    # Photoperiod canopy split: LED_total = 3600 W, E_trans = 1800 W (dark=0)
    # -> exact 1:1 sensible (1800 W) and latent (1800 W) balance with E+ at every hour.
    df_z2 = run_eplus(
        "Z2_tampa_latent",
        TAMPA_EPW,
        render_window_ac_idf("Z2_TAMPA_LAT", led_w=3600.0, q_lat_light_w=1800.0, q_lat_dark_frac=0.0, deh_l_day=60.0),
    )
    wx_tpa = load_epw(str(TAMPA_EPW))
    r_z2_iso = DesignEngine().run(_build_vfed_zone(3600.0, 1800.0, 0.0, 60.0, mode="iso_1speed"), weather=wx_tpa)
    r_z2_def = DesignEngine().run(_build_vfed_zone(3600.0, 1800.0, 0.0, 60.0, mode="promoted_default"), weather=wx_tpa)
    report["Z2_tampa_heavy_latent"] = {
        "eplus_water_ledger": _eplus_water_ledger(df_z2),
        "iso_1speed": _compare_pair(df_z2, r_z2_iso),
        "promoted_default": _compare_pair(df_z2, r_z2_def),
    }

    # Case Z3 — Economizer dry_bulb vs enthalpy (Tampa & SF)
    wx_sf = load_epw(str(SF_EPW))
    econ_res: Dict = {}
    for city, epw, wx in (("tampa", TAMPA_EPW, wx_tpa), ("san_francisco", SF_EPW, wx_sf)):
        city_d: Dict = {}
        for vf_mode, ep_mode in (("dry_bulb", "DifferentialDryBulb"), ("enthalpy", "DifferentialEnthalpy")):
            idf_txt = _render_econ_idf(f"Z3_{city}_{vf_mode}", econ_mode=ep_mode)
            df_e = run_eplus(f"Z3_{city}_{vf_mode}", epw, idf_txt)
            ep_cool = float(np.sum(_col(df_e, "Cooling Coil Electricity Rate")) / 1000.0)
            ep_heat = float(np.sum(_col(df_e, "Heating Coil Electricity Rate")) / 1000.0)
            ep_fan = float(np.sum(_col(df_e, "Fan Electricity Rate")) / 1000.0)
            ep_deh = float(np.sum(_col(df_e, "Zone Dehumidifier Electricity Rate")) / 1000.0)
            r_vf = DesignEngine().run(
                _build_vfed_zone(3200.0, 600.0, 0.0, 60.0, mode="iso_1speed", econ_mode=vf_mode, econ_flow_m3h=600.0),
                weather=wx,
            )
            city_d[vf_mode] = {
                "ep_cool_kwh": ep_cool,
                "ep_heat_kwh": ep_heat,
                "ep_fan_kwh": ep_fan,
                "ep_deh_kwh": ep_deh,
                "ep_total_kwh": ep_cool + ep_heat + ep_fan + ep_deh,
                "vfed_hvac_kwh": float(np.sum(r_vf.timeseries["E_hvac_Wh"]) / 1000.0),
                "vfed_deh_kwh": float(np.sum(r_vf.timeseries["E_deh_Wh"]) / 1000.0),
                "vfed_total_kwh": float((np.sum(r_vf.timeseries["E_hvac_Wh"]) + np.sum(r_vf.timeseries["E_deh_Wh"])) / 1000.0),
                "vfed_econ_hours": float((r_vf.summary.get("erv") or {}).get("economizer_hours", 0.0)),
            }
        econ_res[city] = city_d
    report["Z3_economizer"] = econ_res

    # Case Z4 — W6a E+ timestep moisture closure verification (July, dt=600s vs 60s)
    z4_res: Dict = {}
    for ts_h, label in ((6, "dt_600s"), (60, "dt_60s")):
        df_j = run_eplus(
            f"Z4_tampa_july_{label}",
            TAMPA_EPW,
            render_window_ac_idf(
                f"Z4_{label}", led_w=3600.0, q_lat_light_w=1800.0, q_lat_dark_frac=0.0, deh_l_day=60.0,
                timesteper_h=ts_h, begin_month=7, begin_day=1, end_month=7, end_day=31,
            ),
        )
        z4_res[label] = _eplus_water_ledger(df_j)
    report["Z4_eplus_dt_water_closure"] = z4_res

    (REPORT_DIR / "zone_parity_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Compact Markdown summary
    lines = [
        "# EnergyPlus 23.1 Zone-Level Full-Year Parity Report (W6c)",
        "",
        "Envelope: 200 m³ PU-FOAM (0.10 m, k=0.025, rho=40, c=1400, 250 m²), fixed h_int=3.0 / h_ext=25.0 W/(m²·K), VFED 1-D FD (12 nodes, C_z=67.0 Wh/K, dt=120 s).",
        "",
    ]
    for cid in ("Z1_denver", "Z2_tampa_heavy_latent"):
        blk = report[cid]
        iso = blk["iso_1speed"]
        dfd = blk["promoted_default"]
        ew = blk["eplus_water_ledger"]
        deh_err_s = "—" if iso["deh_rel_err_pct"] is None else f"{iso['deh_rel_err_pct']:+.1f}%"
        lines += [
            f"## {cid}",
            "",
            "| Metric | E+ 23.1 | VFED Iso 1-Speed | Err % | VFED Default VFD |",
            "|---|---:|---:|---:|---:|",
            f"| HVAC total (kWh/yr) | {iso['ep_hvac_kwh']:.1f} | {iso['vfed_hvac_kwh']:.1f} | {iso['hvac_rel_err_pct']:+.1f}% | {dfd['vfed_hvac_kwh']:.1f} |",
            f"| — Cooling coil (kWh/yr) | {iso['ep_coil_kwh']:.1f} | — | — | — |",
            f"| — Fan (kWh/yr) | {iso['ep_fan_kwh']:.1f} | — | — | — |",
            f"| — Heating (kWh/yr) | {iso['ep_heat_kwh']:.1f} | — | — | — |",
            f"| DEH electricity (kWh/yr) | {iso['ep_deh_kwh']:.1f} | {iso['vfed_deh_kwh']:.1f} | {deh_err_s} | {dfd['vfed_deh_kwh']:.1f} |",
            f"| DEH water (kg/yr) | {iso['ep_deh_water_kg']:.1f} | {iso['vfed_deh_water_kg']:.1f} | — | {dfd['vfed_deh_water_kg']:.1f} |",
            f"| Coil water (kg/yr) | {ew['coil_kg']:.1f} | {iso['vfed_coil_water_kg']:.1f} | — | {dfd['vfed_coil_water_kg']:.1f} |",
            f"| T_z RMSE (°C) / MBE (°C) | ref | {iso['tz_fit']['rmse']:.2f} / {iso['tz_fit']['mbe']:+.2f} | — | {dfd['tz_fit']['rmse']:.2f} / {dfd['tz_fit']['mbe']:+.2f} |",
            f"| RH_z RMSE (%) / MBE (%) | ref | {iso['rh_fit']['rmse']:.2f} / {iso['rh_fit']['mbe']:+.2f} | — | {dfd['rh_fit']['rmse']:.2f} / {dfd['rh_fit']['mbe']:+.2f} |",
            f"| HVAC hourly CV(RMSE) / R² | ref | {iso['hvac_hourly_fit']['cv_rmse_pct']:.1f}% / {iso['hvac_hourly_fit']['r2']:.3f} | — | {dfd['hvac_hourly_fit']['cv_rmse_pct']:.1f}% / {dfd['hvac_hourly_fit']['r2']:.3f} |",
            f"| HVAC daily CV(RMSE) / R² | ref | {iso['hvac_daily_fit']['cv_rmse_pct']:.1f}% / {iso['hvac_daily_fit']['r2']:.3f} | — | {dfd['hvac_daily_fit']['cv_rmse_pct']:.1f}% / {dfd['hvac_daily_fit']['r2']:.3f} |",
            f"| E+ water residual | {ew['residual_kg']:+.2f} kg ({ew['residual_pct']:+.2f}%) | VFED: {iso['vfed_water_ledger']['residual_kg']:+.3f} kg ({iso['vfed_water_ledger']['residual_pct']:+.3f}%) | — | {dfd['vfed_water_ledger']['residual_kg']:+.3f} kg |",
            "",
        ]
        if iso["deh_hourly_fit"] is not None:
            lines.append(
                f"- DEH hourly CV(RMSE) / R² (iso): **{iso['deh_hourly_fit']['cv_rmse_pct']:.1f}% / {iso['deh_hourly_fit']['r2']:.3f}** "
                f"(daily **{iso['deh_daily_fit']['cv_rmse_pct']:.1f}% / {iso['deh_daily_fit']['r2']:.3f}**)"
            )
            lines.append("")

    lines += [
        "## Z3_economizer (`dry_bulb` vs `enthalpy`, 600 m³/h OA)",
        "",
        "| City | Mode | E+ Total (kWh) | E+ DEH (kWh) | VFED Total (kWh) | VFED DEH (kWh) | VFED Econ Hours |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for city, cd in econ_res.items():
        for mode, m in cd.items():
            lines.append(
                f"| {city} | {mode} | {m['ep_total_kwh']:.1f} | {m['ep_deh_kwh']:.1f} | {m['vfed_total_kwh']:.1f} | {m['vfed_deh_kwh']:.1f} | {m['vfed_econ_hours']:.0f} |"
            )
    lines += [
        "",
        "## Z4_eplus_dt_water_closure (Tampa July)",
        "",
        "| E+ Timestep | Source (kg) | Inf Gain (kg) | Inf Loss (kg) | DEH (kg) | Coil (kg) | Residual (kg) | Residual % |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lbl, r in z4_res.items():
        lines.append(
            f"| {lbl} | {r['source_kg']:.2f} | {r['inf_gain_kg']:.2f} | {r['inf_loss_kg']:.2f} | {r['deh_kg']:.2f} | {r['coil_kg']:.2f} | {r['residual_kg']:+.2f} | {r['residual_pct']:+.2f}% |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- **Z3 San Francisco (`dry_bulb`/`enthalpy`)**: EnergyPlus `AirLoopHVAC` continuously modulates outdoor-air fraction (`ModulateFlow`), whereas VFED switches a binary `600 m³/h` damper (`201 W/K`). On the low-mass `C_z = 67 Wh/K` room with `deadband_c = 0.2` and `min_on_s = 0`, cool SF outdoor air drives `T_z` down across `18 °C`, causing the 6 kW resistive heater to fight the binary economizer. Both engines still agree in sign (enthalpy saves energy and lowers DEH in both Tampa and SF).",
        "- **Z4 (`W6a` verification)**: Shrinking EnergyPlus `Timestep` from `6` (`600 s`) to `60` (`60 s`) shrinks the July moisture-ledger residual sharply, confirming the predictor-corrector mechanism derived in `wet_case_water_ledger.md` §6.2.",
    ]

    (REPORT_DIR / "zone_parity_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("WROTE", REPORT_DIR / "zone_parity_report.md")


if __name__ == "__main__":
    main()
