# PFAL HVAC / DEH / ECO Field Active-ID Protocol (V3)

This document defines a 1-to-2-day field step-test protocol for Plant Factory with Artificial Lighting (PFAL) facilities. Passive operational logs rarely excite temperature, humidity, compressor speed, airflow, and economizer damper independently. Active step excitation decouples those parameters so `vfed calibrate` and the Wave-2 fitters can identify each device curve cleanly.

## 1. Prerequisites and Safety Limits

- Keep indoor dry-bulb temperature (`T_z`) inside `[16, 28] °C` at all times to protect crop quality.
- Keep indoor relative humidity (`RH_z`) inside `[45, 80] %` to prevent tipburn or condensation disease.
- Abort any step if evaporator frost protection triggers or compressor discharge alarms activate.
- Perform the tests during an empty-room commissioning window whenever possible; during cropped operation, narrow the `T_sp` and `RH_sp` steps by half.

## 2. Minimum Instrumentation and Sampling Cadence

| Channel | Sensor / Meter | Required Accuracy | Sampling Cadence |
|---|---|---|---|
| HVAC compressor + outdoor power | True-RMS power meter | `<= 1.0 %` | `10 s` (log 1-min mean) |
| HVAC indoor fan power | Dedicated sub-meter or VFD readout | `<= 2.0 %` | `10 s` |
| DEH total & fan power | Separate sub-meter (or measure fan once) | `<= 1.0 %` / `<= 0.1 W` standby | `10 s` |
| Return / supply air `T` & `RH` | Matched calibrated probes (`T_ret, RH_ret, T_sup, RH_sup`) | `±0.2 °C`, `±2 % RH` | `10 s` |
| Coil / room airflow (`f` or `m³/h`) | Airflow hood, differential pressure, or VFD feedback | `<= 5 %` | `1 min` |
| Outdoor `T_ext` & `RH_ext` | Shaded aspirated weather station | `±0.3 °C`, `±3 % RH` | `1 min` |
| DEH condensate flow | Tipping bucket or weighing load cell | `<= 2 %` | `5 min` |
| Control signals (`m`, `f`, damper, `T_sp`, `RH_sp`) | BMS / PLC export | exact commanded value | `1 min` |

## 3. Orthogonal 36-Hour Step-Test Schedule

### Block A — Fan Power Laws (Hours 0–3, Compressor OFF)

1. Run the HVAC indoor fan at `f = [1.0, 0.8, 0.6, 0.4, 1.0]` for 15 min per step.
2. Repeat for the DEH fan (if variable-speed) at `f = [1.0, 0.75, 0.5, 1.0]`.
3. Record steady 5-min block means after 10 min settling at each step.
4. Target curves: `hvac_fan_power_poly`, `deh_fan_power_poly`.

### Block B — HVAC Capacity, SHR, and Speed Curve (Hours 3–18)

1. Fix `RH_sp` and keep DEH OFF during steady cooling checks (only while `RH_z < 78 %`).
2. Step compressor speed / load ratio across `m = [1.0, 0.75, 0.5, 0.3]` at nominal airflow `f = 1.0` (45 min per step; discard first 15 min transient).
3. At fixed `m = 0.7`, step airflow `f = [1.0, 0.7, 0.45]` (45 min per step) to identify the dry-coil bypass transition (`T_adp` and `SHR`).
4. Include one 2-hour idle / standby segment to measure `standby_w` (and crankcase heater draw when `T_ext < 10 °C`).
5. Target curves: `hvac_carnot_cop`, `hvac_cap_eir_ft`, `hvac_eir_speed`, `plf_standby`.

### Block C — DEH Capacity, SMER, and Cycling Penalty (Hours 18–32)

1. Hold `T_z` near `22 °C`, step `RH_sp` across `[75, 65, 55, 65, 75] %` (2 h per step) with condensate weighing active.
2. Repeat one `RH_sp = 60 %` step at cooler `T_z = 18 °C` (if cropped safety permits) to constrain `low_temp_mode="dewpoint"` decay below `21 °C`.
3. For `on_off` units, record at least 3 complete cycling periods to fit `plf_cd` and 60 min of compressor-off time to measure `standby_w` (GB/T 19411 §6.17).
4. Target curves: `deh_wr_ef_map`, `deh_poly_e`, `deh_setpoint_lookup`, `plf_standby`.

### Block D — Economizer and ERV Exchange (Hours 32–36)

1. Select a cool period where `T_ext <= T_z - 2 K`.
2. Toggle economizer damper `OFF -> 50 % -> 100 % -> OFF` (45 min per step).
3. Record `ERV` supply/exhaust temperatures, `RH`, and fan power to verify `erv_sensible_eff`, `erv_latent_eff`, and `erv_fan_power_law`.

## 4. `vfed calibrate` CSV Column Mapping Templates

### HVAC Fan Power (`fan_hvac_mapping.yaml`)

```yaml
time: timestamp_utc
flow: hvac_flow_m3h
power: hvac_fan_w
```

Command:

```bash
python -m vfed.cli calibrate hvac_fan_steps.csv \
  --curve hvac_fan_power_poly \
  --mapping fan_hvac_mapping.yaml \
  --design-flow 1800 \
  --resample-min 5
```

### DEH Power Surface (`deh_poly_mapping.yaml`)

```yaml
time: timestamp_utc
t: deh_inlet_t_c
rh: deh_inlet_rh_pct
power: deh_comp_w
```

Command:

```bash
python -m vfed.cli calibrate deh_steps.csv \
  --curve deh_poly_e \
  --mapping deh_poly_mapping.yaml \
  --resample-min 5
```

### DEH Setpoint Lookup (`deh_setpoint_mapping.yaml`)

```yaml
time: timestamp_utc
setpoint: deh_rh_sp_pct
s_dh: deh_modulation_ratio
```

Command:

```bash
python -m vfed.cli calibrate deh_setpoint_steps.csv \
  --curve deh_setpoint_lookup \
  --mapping deh_setpoint_mapping.yaml \
  --resample-min 5
```

## 5. Offline Wave-2 Python API Workflow

Use the calibration helpers in `vfed.calibration` after splitting chronologically via `temporal_block_split(n, 0.7)`:

- `fit_hvac_carnot_cop(t_evap_c, t_cond_c, cop_meas, mode="cool"|"heat")`
- `fit_hvac_cap_eir_ft(t_wb_in, t_ext, q_norm=..., eir_norm=...)`
- `fit_hvac_eir_speed(m_ratio, eir_norm)`
- `fit_deh_wr_ef_map(t_c, rh_pct, wr_norm=..., ef_norm=...)`
- `fit_plf_standby(plr, power_w, p_full_w)`
- `evaluate_timeseries_fit(y_meas, y_pred, features=...)`
