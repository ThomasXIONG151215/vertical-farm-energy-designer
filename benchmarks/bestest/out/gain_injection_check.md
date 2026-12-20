# Radiant-gain injection check (120 W share)

Measured rise = annual-mean zone air temperature with the radiant share on minus with it off (free-float cases, year 2).
Predicted rise = 120 W x DC transfer impedance from the deposit node to the zone air node (nodal analysis of the engine-built wall network).

| Wall mode | Case | T on (degC) | T off (degC) | Rise (K) | Predicted (K) | Residual (K) |
|---|---|---|---|---|---|---|
| Lumped single-node | 600FF | 27.1557 | 25.8226 | 1.3330 | 1.3330 | +0.000000 |
| Lumped single-node | 900FF | 27.7415 | 26.4085 | 1.3330 | 1.3330 | +0.000000 |
| 2R2C | 600FF | 26.8420 | 25.7404 | 1.1016 | 1.1016 | +0.000000 |
| 2R2C | 900FF | 27.4905 | 26.2534 | 1.2371 | 1.2371 | +0.000000 |
| 2R3C | 600FF | 25.8541 | 24.5701 | 1.2839 | 1.2839 | +0.000000 |
| 2R3C | 900FF | 24.7252 | 23.5525 | 1.1727 | 1.1727 | +0.000000 |
| 1-D FD | 600FF | 25.2856 | 24.2377 | 1.0479 | 1.0479 | +0.000000 |
| 1-D FD | 900FF | 25.2365 | 24.1326 | 1.1039 | 1.1039 | +0.000000 |

Largest absolute residual: 0.000000 K (tolerance 0.001 K).
