# HVAC Standards Comparison Report (V1a)

This report compares the legacy VFED HVAC model and the Wave-2 upgraded HVAC model against GB 21455-2019 and EnergyPlus 27.1 template anchors.

## GB 21455-2019 Table A.3 (Cooling 29 C vs 35 C outdoor, 27 C / 47% RH indoor)

| Metric | Standard Anchor | Legacy | Upgraded | Upgraded Err |
|---|---:|---:|---:|---:|
| Capacity ratio Q(29)/Q(35) | 1.077 | 1.240 | 1.041 | -0.036 |
| Power ratio P(29)/P(35) | 0.914 | 1.000 | 0.925 | +0.011 |
| COP ratio COP(29)/COP(35) | 1.178 | 1.240 | 1.125 | -0.053 |

## GB 21455-2019 Table A.4 (Heating -7 C vs 7 C outdoor, 20 C indoor)

| Metric | Standard Anchor | Legacy | Upgraded (on_demand) |
|---|---:|---:|---:|
| Capacity ratio Q(-7)/Q(7) | 0.640 | 0.720 | 0.600 |
| Power ratio P(-7)/P(7) | 0.820 | 1.000 | 0.917 |
| COP ratio COP(-7)/COP(7) | 0.780 | 0.720 | 0.654 |
| COP ratio COP(2)/COP(7) | — | 0.878 | 0.799 |

## Defrost on_demand Check (2 C outdoor)

- Dry coil capacity: 9219.5 W
- Moist coil (90% RH) capacity: 7099.3 W
- Moist / dry ratio: 0.770

## EnergyPlus Two-Speed DX Template Check (33% capacity)

- Target capacity ratio: 0.33
- VFED low-speed COP / rated COP: 1.675
- EnergyPlus template assumption: 1.50
