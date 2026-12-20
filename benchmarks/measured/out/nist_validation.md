# NIST NZERTF 2014/2015 Validation Report (V1b)

## Test 1 — Airflow-Independent Cooling SHR (Calibrate 2014, Test 2015)

- 2014 train hours: 2457, 2015 test hours: 2603, measured 2015 median SHR: 0.674
- Fitted `t_coil_drop` (2014): 13.00 C; fitted `BF` (2014): 0.500

| Model | RMSE | MAE | MBE | R2 |
|---|---:|---:|---:|---:|
| fallback (9 K) | 0.144 | 0.134 | +0.133 | -1.353 |
| fallback (calibrated) | 0.060 | 0.051 | -0.021 | 0.593 |
| enthalpy (h_ADP, BF fit) | 0.083 | 0.075 | -0.049 | 0.219 |

## Test 2 — Cross-Year Heat Pump Power (Calibrate 2014, Freeze & Test 2015)

- Calibrated on 2014: `m_dot_nom=0.148 kg/s`, `eta_II=0.318`, `cop_heat_a7=1.90`, `standby_w=49.3 W`, `aux_heat_w=2716.4 W`, `plf_cd=0.000`

| Case | Period | RMSE (W) | CV(RMSE) % | NMBE % | R2 | ASHRAE 14 |
|---|---|---:|---:|---:|---:|---|
| Legacy | Hourly all | 396.5 | 69.6 | -33.8 | 0.490 | False |
| Upgraded | Hourly all | 327.6 | 57.5 | -5.8 | 0.652 | False |
| Legacy | Daily all | 7607.6 | 63.8 | -33.8 | 0.507 | False |
| Upgraded | Daily all | 5505.1 | 46.2 | -5.8 | 0.742 | False |

## Test 3 — 2015 Dedicated Dehumidifier

- Steady full-load (`n=313`): median `P=546.1 W`, `dT=12.59 C`, `Q_sens=787.1 W`, implied `Q_lat=240.1 W`, implied `SMER=0.646 kg/kWh`
- Standby (`n=7330`): median `P=4.47 W`
- Note: NIST 2015 lacks a condensate mass scale; holdout compares VFD legacy_poly vs on_off rated_map+dewpoint+PLF+standby using independent airflow-derived duty fraction (HVAC_DehumidifierAirflow / flow_full_tr, zero P_deh_w leakage) on the 30% contiguous block.

| Case | Period | RMSE (W) | CV(RMSE) % | NMBE % | R2 |
|---|---|---:|---:|---:|---:|
| Legacy (VFD poly) | Hourly holdout | 11.1 | 30.1 | -15.3 | 0.992 |
| Upgraded (on_off+map+PLF+stby) | Hourly holdout | 3.9 | 10.5 | -0.3 | 0.999 |
| Legacy (VFD poly) | Daily holdout | 171.3 | 19.9 | -15.3 | 0.994 |
| Upgraded (on_off+map+PLF+stby) | Daily holdout | 34.5 | 4.0 | -0.3 | 1.000 |
