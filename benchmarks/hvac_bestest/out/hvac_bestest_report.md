# ASHRAE 140 HVAC BESTEST Report (W11c: CE100–CE200 & CE300 Dynamic)

Equipment: 8,181 W DX coil, COP_rated=4.161, SHR_rated=0.778, airflow=0.425 m³/s (1530 m³/h), fan=230 W. Fitted `shr_BF=0.0603`, AHRI-anchored `eta_II=0.4463`. Tail evaluated: last 14 days (336 h) of February.

## Part A — CE100–CE200 Steady-State Matrix

| Case | Group | EP P (kWh) | T2 P (kWh) | T2 Err | T0 P (kWh) | T0 Err | EP SHR | T2 SHR | EP Q_lat (kWh) | T2 Q_lat (kWh) | EP W (g/kg) | T2 W (g/kg) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CE100 | dry | 716.5 | 714.1 | -0.3% | 733.6 | +2.4% | 1.000 | 1.000 | -0.0 | 0.0 | 7.78 | 7.49 |
| CE110 | dry | 505.0 | 487.3 | -3.5% | 477.9 | -5.4% | 1.000 | 1.000 | -0.0 | 0.0 | 5.08 | 6.18 |
| CE120 | dry | 495.8 | 470.5 | -5.1% | 470.4 | -5.1% | 1.000 | 1.000 | 0.0 | 0.0 | 5.08 | 7.62 |
| CE130 | dry | 44.0 | 41.4 | -6.0% | 29.3 | -33.4% | 1.000 | 1.000 | 0.0 | 0.0 | 7.80 | 7.48 |
| CE140 | dry | 28.2 | 25.7 | -8.8% | 15.3 | -45.7% | 1.000 | 1.000 | 0.0 | 0.0 | 5.08 | 6.16 |
| CE150 | wet_high_shr | 583.2 | 576.5 | -1.1% | 555.5 | -4.7% | 0.835 | 0.831 | 369.7 | 384.0 | 8.41 | 8.51 |
| CE160 | wet_high_shr | 562.2 | 552.3 | -1.8% | 540.7 | -3.8% | 0.835 | 0.829 | 369.7 | 386.9 | 10.48 | 10.40 |
| CE165 | wet_high_shr | 720.5 | 721.8 | +0.2% | 746.0 | +3.5% | 0.836 | 0.831 | 369.7 | 384.7 | 9.46 | 9.47 |
| CE170 | wet_low_shr | 300.6 | 280.2 | -6.8% | 273.1 | -9.1% | 0.665 | 0.659 | 369.7 | 383.8 | 10.78 | 10.58 |
| CE180 | wet_low_shr | 535.0 | 518.4 | -3.1% | 548.4 | +2.5% | 0.339 | 0.450 | 1478.9 | 1239.0 | 16.55 | 16.67 |
| CE185 | wet_low_shr | 734.5 | 720.2 | -1.9% | 845.4 | +15.1% | 0.343 | 0.450 | 1478.9 | 1248.4 | 16.47 | 16.87 |
| CE190 | wet_low_shr | 76.2 | 68.1 | -10.6% | 47.7 | -37.4% | 0.339 | 0.450 | 189.9 | 161.4 | 16.61 | 15.93 |
| CE195 | wet_low_shr | 109.2 | 97.8 | -10.4% | 75.2 | -31.2% | 0.358 | 0.450 | 189.9 | 167.3 | 16.25 | 16.09 |
| CE200 | ahri_full | 726.5 | 739.3 | +1.8% | 729.7 | +0.4% | 0.777 | 0.770 | 610.7 | 639.0 | 11.61 | 11.49 |

## Diagnostic Sensitivity Deltas (ΔP_total, kWh / 14 days)

| Delta | E+ 23.1 | VFED Tier-2 Iso | VFED Tier-0 Carnot |
|---|---:|---:|---:|
| CE110-CE100 (ODB drop 46.1->29.4) | -211.5 | -226.8 | -255.6 |
| CE120-CE110 (SP rise 22.2->26.7) | -9.2 | -16.8 | -7.6 |
| CE150-CE110 (add 1100W latent) | +78.2 | +89.2 | +77.5 |
| CE180-CE170 (latent 1100->4400W) | +234.4 | +238.2 | +275.3 |
| CE185-CE180 (ODB 29.4->46.1 low SHR) | +199.4 | +201.8 | +297.0 |

## Part B — CE300-Style Dynamic Annual Cases

| Case | E+ HVAC (kWh) | VFED HVAC (kWh) | Err % | EP Q_lat (kWh) | VFED Q_lat (kWh) | T_z RMSE (°C) | RH_z RMSE (%) | Daily CV(RMSE) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CE300_base_tampa | 10760.9 | 10252.9 | -4.7% | 7010.4 | 7280.1 | 0.32 | 1.06 | 4.7% |
| CE310_infil_latent_tampa | 11215.9 | 10739.2 | -4.3% | 9065.6 | 9418.7 | 0.40 | 1.17 | 4.3% |

### CE320 SF Economizer (VFED `dry_bulb` vs `enthalpy`, 600 m³/h)

- `dry_bulb`: HVAC `7605.9 kWh`, coil latent `5577.8 kWh`, econ hours `4057`
- `enthalpy`: HVAC `7604.6 kWh`, coil latent `5549.0 kWh`, econ hours `4008`

## Modeling Notes

- `CE180–CE195`: `DynamicSHR.shr_min = 0.45` is the intentional general-coil lower bound in `vfed/physics/shr.py`; EnergyPlus reaches `SHR = 0.339–0.358` under extreme low-SHR load.
- `Q_lat` convention: VFED evaluates `M_hvac = Q_lat / L_v(T_adp)` whereas EnergyPlus enthalpy-difference accounting uses vapor enthalpy `h_g(T_z)`, creating a ~3–4% offset in `Q_lat`.
- Low-PLR cases (`CE130, CE140, CE190, CE195`, 4–10% of rated capacity): closed-loop `step()` omits the `plf_cd = 0.15` cycling penalty (`PLF ~ 0.86`) applied by EnergyPlus and stateless `eval_for_load()`, explaining the -6% to -10.6% offset.
- Sensible/latent alignment: VFED transpiration subtracts `E_trans * L_v` from zone sensible heat, so `led.power_w = q_sens_w + q_lat_w` matches ASHRAE 140's independent vapor gain.