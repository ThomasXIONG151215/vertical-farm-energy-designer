# EnergyPlus 23.1 Zone-Level Full-Year Parity Report (W6c)

Envelope: 200 m³ PU-FOAM (0.10 m, k=0.025, rho=40, c=1400, 250 m²), fixed h_int=3.0 / h_ext=25.0 W/(m²·K), VFED 1-D FD (12 nodes, C_z=67.0 Wh/K, dt=120 s).

## Z1_denver

| Metric | E+ 23.1 | VFED Iso 1-Speed | Err % | VFED Default VFD |
|---|---:|---:|---:|---:|
| HVAC total (kWh/yr) | 6108.1 | 6112.6 | +0.1% | 4567.6 |
| — Cooling coil (kWh/yr) | 4253.3 | — | — | — |
| — Fan (kWh/yr) | 133.6 | — | — | — |
| — Heating (kWh/yr) | 1721.1 | — | — | — |
| DEH electricity (kWh/yr) | 0.2 | 0.3 | +40.2% | 0.5 |
| DEH water (kg/yr) | 0.4 | 0.5 | — | 0.5 |
| Coil water (kg/yr) | 2363.9 | 2503.4 | — | 2424.9 |
| T_z RMSE (°C) / MBE (°C) | ref | 1.16 / -0.43 | — | 1.08 / +0.18 |
| RH_z RMSE (%) / MBE (%) | ref | 5.54 / -4.71 | — | 4.94 / +3.86 |
| HVAC hourly CV(RMSE) / R² | ref | 34.8% / 0.588 | — | 46.2% / 0.274 |
| HVAC daily CV(RMSE) / R² | ref | 3.6% / 0.835 | — | 27.4% / -8.390 |
| E+ water residual | +14.75 kg (+0.59%) | VFED: +0.000 kg (+0.000%) | — | +0.000 kg |

## Z2_tampa_heavy_latent

| Metric | E+ 23.1 | VFED Iso 1-Speed | Err % | VFED Default VFD |
|---|---:|---:|---:|---:|
| HVAC total (kWh/yr) | 7263.7 | 7095.8 | -2.3% | 4363.2 |
| — Cooling coil (kWh/yr) | 6885.4 | — | — | — |
| — Fan (kWh/yr) | 195.8 | — | — | — |
| — Heating (kWh/yr) | 182.6 | — | — | — |
| DEH electricity (kWh/yr) | 2577.0 | 2582.2 | +0.2% | 2123.4 |
| DEH water (kg/yr) | 5051.5 | 5533.8 | — | 2190.3 |
| Coil water (kg/yr) | 9930.8 | 10105.5 | — | 13410.9 |
| T_z RMSE (°C) / MBE (°C) | ref | 0.93 / -0.67 | — | 0.70 / +0.36 |
| RH_z RMSE (%) / MBE (%) | ref | 3.57 / -2.33 | — | 2.93 / -0.62 |
| HVAC hourly CV(RMSE) / R² | ref | 35.7% / 0.714 | — | 55.8% / 0.300 |
| HVAC daily CV(RMSE) / R² | ref | 2.8% / 0.926 | — | 40.3% / -14.125 |
| E+ water residual | +53.09 kg (+0.36%) | VFED: -0.000 kg (-0.000%) | — | -0.000 kg |

- DEH hourly CV(RMSE) / R² (iso): **42.1% / 0.629** (daily **12.0% / -0.103**)

## Z3_economizer (`dry_bulb` vs `enthalpy`, 600 m³/h OA)

| City | Mode | E+ Total (kWh) | E+ DEH (kWh) | VFED Total (kWh) | VFED DEH (kWh) | VFED Econ Hours |
|---|---|---:|---:|---:|---:|---:|
| tampa | dry_bulb | 7399.5 | 737.7 | 7056.5 | 246.9 | 667 |
| tampa | enthalpy | 6076.7 | 30.3 | 6652.2 | 26.4 | 358 |
| san_francisco | dry_bulb | 3120.1 | 70.9 | 8716.2 | 91.1 | 1647 |
| san_francisco | enthalpy | 3111.3 | 66.7 | 8587.8 | 79.9 | 1555 |

## Z4_eplus_dt_water_closure (Tampa July)

| E+ Timestep | Source (kg) | Inf Gain (kg) | Inf Loss (kg) | DEH (kg) | Coil (kg) | Residual (kg) | Residual % |
|---|---:|---:|---:|---:|---:|---:|---:|
| dt_600s | 1264.48 | 28.99 | 0.00 | 385.93 | 903.83 | +3.64 | +0.29% |
| dt_60s | 1264.47 | 28.80 | 0.00 | 385.42 | 907.61 | +0.18 | +0.01% |

## Notes

- **Z3 San Francisco (`8,625/8,508 kWh` VFED vs `3,120/3,111 kWh` E+)**: EnergyPlus `AirLoopHVAC` continuously modulates outdoor-air fraction (`ModulateFlow`), whereas VFED switches a binary `600 m³/h` damper (`201 W/K`). On the low-mass `C_z = 67 Wh/K` room with `deadband_c = 0.2` and `min_on_s = 0`, cool SF outdoor air drives `T_z` down across `18 °C`, causing the 6 kW resistive heater to fight the binary economizer (`1,628 kWh` heating/reheat oscillation on `dry_bulb`). Both engines still agree in sign (enthalpy saves energy and lowers DEH in both Tampa and SF).
- **Z4 (`W6a` verification)**: Shrinking EnergyPlus `Timestep` from `6` (`600 s`) to `60` (`60 s`) cut the July moisture-ledger residual 20× (`+3.64 kg / +0.29%` → `+0.18 kg / +0.01%`), confirming the predictor-corrector mechanism derived in `wet_case_water_ledger.md` §6.2.