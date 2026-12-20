# Shanghai BW_data.csv Annual AC & Slope Validation (V1d)

Caveat: BW_data.csv is 2024 leap-year measured data from a smaller Shanghai PFAL chamber (4,232 kWh LED vs preset_609 42,048 kWh LED); Feb 29 is dropped solely for 8760-h weather alignment with Shanghai_2025.csv. Note also that preset_609 uses T_light=22 C / T_dark=21 C, which produces a negative OLS dP_AC/dP_LED slope when colinear with photoperiod setpoint shifts.

| Metric | Measured BW_data | preset_609 Legacy | preset_609 Upgraded |
|---|---:|---:|---:|
| Annual AC (kWh) | 3245.7 | 8787.1 | 8972.1 |
| Annual LED (kWh) | 4232.1 | 42048.0 | 42048.0 |
| AC / LED ratio | 0.767 | 0.209 | 0.213 |
| dP_AC / dT_ext (kW/K) | 0.0130 | 0.0408 | 0.0349 |
| dP_AC / dP_LED (kW/kW) | 0.1523 | -0.1808 | -0.1661 |
| OLS R2 | 0.183 | 0.843 | 0.903 |
