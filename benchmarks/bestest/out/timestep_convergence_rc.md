## Timestep convergence: controlled cases

Reference = dt 60 s (the harness default).  Each cell is `value (delta, pct)`; delta = value at this dt minus the reference value.

| Wall mode | Case | dt (s) | Annual heating (GJ) | Annual cooling (GJ) | Peak heating (kW) | Peak cooling (kW) | Runtime (s) |
|---|---|---|---|---|---|---|---|
| rc | 600 | 600 | ERROR: RuntimeError: Temperature diverged to 572.2 C -- check model inputs (Q_total=489837W, T_current=28.0 C) | | | | | |
| rc | 600 | 300 | 28.741 (+10.544, +57.9%) | 42.592 (+12.674, +42.4%) | 3.811 (+0.163, +4.5%) | 11.470 (+3.505, +44.0%) | 5 |
| rc | 600 | 150 | 18.455 (+0.259, +1.4%) | 31.087 (+1.169, +3.9%) | 3.650 (+0.002, +0.1%) | 8.085 (+0.119, +1.5%) | 8 |
| rc | 600 | 60 | 18.196 | 29.918 | 3.648 | 7.965 | 21 |
| rc | 900 | 600 | ERROR: RuntimeError: Temperature diverged to 153.6 C -- check model inputs (Q_total=110038W, T_current=31.4 C) | | | | | |
| rc | 900 | 300 | ERROR: RuntimeError: Temperature diverged to 108.2 C -- check model inputs (Q_total=144127W, T_current=28.1 C) | | | | | |
| rc | 900 | 150 | 8.279 (+0.455, +5.8%) | 19.828 (+1.390, +7.5%) | 3.097 (+0.000, +0.0%) | 6.663 (+0.294, +4.6%) | 8 |
| rc | 900 | 60 | 7.824 | 18.438 | 3.097 | 6.368 | 20 |

Largest absolute change against the reference (GJ / kW):

| Wall mode | Case | Metric | Max abs change | Max abs change (%) | At dt (s) |
|---|---|---|---|---|---|
| rc | 600 | annual_heating_gj | 10.544 | 57.95 | 300 |
| rc | 600 | annual_cooling_gj | 12.674 | 42.36 | 300 |
| rc | 600 | peak_heating_kw | 0.163 | 4.47 | 300 |
| rc | 600 | peak_cooling_kw | 3.505 | 44.01 | 300 |
| rc | 900 | annual_heating_gj | 0.455 | 5.81 | 150 |
| rc | 900 | annual_cooling_gj | 1.390 | 7.54 | 150 |
| rc | 900 | peak_heating_kw | 0.000 | 0.01 | 150 |
| rc | 900 | peak_cooling_kw | 0.294 | 4.62 | 150 |

## Timestep convergence: free-float cases (no thermostat)

Each cell is `value (delta)` in degC against the reference run.

| Wall mode | Case | dt (s) | Annual min T (degC) | Annual max T (degC) | Annual mean T (degC) | Runtime (s) |
|---|---|---|---|---|---|---|
| rc | 600FF | 600 | -11.609 (-0.403) | 69.048 (+2.957) | 26.842 (+0.000) | 2 |
| rc | 600FF | 300 | -11.367 (-0.161) | 67.365 (+1.274) | 26.842 (+0.000) | 5 |
| rc | 600FF | 150 | -11.261 (-0.055) | 66.561 (+0.471) | 26.842 (+0.000) | 9 |
| rc | 600FF | 60 | -11.206 | 66.091 | 26.842 | 22 |
| rc | 900FF | 600 | 2.315 (-0.386) | 48.250 (+0.254) | 27.491 (+0.000) | 2 |
| rc | 900FF | 300 | 2.531 (-0.170) | 48.081 (+0.085) | 27.491 (+0.000) | 5 |
| rc | 900FF | 150 | 2.638 (-0.063) | 48.022 (+0.026) | 27.491 (+0.000) | 9 |
| rc | 900FF | 60 | 2.701 | 47.996 | 27.491 | 22 |

Largest absolute change against the reference (degC):

| Wall mode | Case | Metric | Max abs change | Max abs change (%) | At dt (s) |
|---|---|---|---|---|---|
| rc | 600FF | min_t | 0.403 | — | 600 |
| rc | 600FF | max_t | 2.957 | — | 600 |
| rc | 600FF | mean_t | 0.000 | — | 600 |
| rc | 900FF | min_t | 0.386 | — | 600 |
| rc | 900FF | max_t | 0.254 | — | 600 |
| rc | 900FF | mean_t | 0.000 | — | 600 |

