# heatpumpmonitor.org 8-System Heating COP Validation (V1c)

All systems exclude domestic hot water (`flowT >= 48 C`) and transient intervals.
Fleet summary (`n=8`): median `eta_II = 0.370` (range `0.351..0.419`), median holdout `CV(RMSE) = 10.5%`.

| System | Steady n | eta_II | Holdout CV(RMSE) % | Holdout NMBE % | R2 | Cold/Mild @25-32K | Closer EIR Curve |
|---:|---:|---:|---:|---:|---:|---:|---|
| 575 | 5336 | 0.360 | 36.6 | +13.6 | -5.818 | 0.921 | flat |
| 804 | 3930 | 0.409 | 5.7 | -1.9 | 0.758 | 0.903 | flat |
| 911 | 10776 | 0.361 | 10.9 | +3.7 | 0.541 | 0.956 | flat |
| 918 | 9954 | 0.354 | 10.0 | +0.6 | -0.202 | 0.917 | flat |
| 1134 | 952 | 0.406 | 10.3 | -3.1 | -0.306 | n/a | flat |
| 1207 | 2686 | 0.351 | 6.5 | -1.0 | 0.692 | n/a | flat |
| 1259 | 1307 | 0.419 | 14.9 | -0.2 | 0.611 | 0.979 | flat |
| 1407 | 633 | 0.380 | 10.7 | +2.6 | 0.210 | n/a | n/a |

- Fleet median cold (`<4 C`) / mild (`>=4 C`) COP ratio at matched lift 25-32 K: `0.921`.
- Fixed-lift (25-28 K) EIR curve RMSE median: `default = 0.177` vs `flat = 0.097`.
