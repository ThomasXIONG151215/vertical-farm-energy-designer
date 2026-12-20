# HVAC, DEH, and ECO Modeling and Validation Summary

This report summarizes the completed Wave 0 through Wave 4 changes, the promotion of Wave-2 defaults, the 4 code and physics fixes uncovered during promotion, and the EnergyPlus 23.1 zone-level parity (`W6c`) and ASHRAE 140 HVAC BESTEST (`W11c`) validation suites for the Vertical Farm Energy Designer (VFED).

## 1. What Was Done

- **Wave 0 (Data & Preprocessing)**: Completed `user-gym/benchmarks/data_downloads/MANIFEST.md` (34 entries, 358.8 MB < 500 MB cap), including 8 five-channel 15-min `heatpumpmonitor.org` systems (`575, 804, 911, 918, 1134, 1207, 1259, 1407`), full-year hourly NIST NZERTF 2014 and 2015 datasets, 559 ENERGY STAR dehumidifier records, and 1,169 DOE CCMS dehumidifier records.
- **Wave 1 (Baseline Physics Fixes)**:
  - Fixed `temp_rh_to_wetbulb` in `vfed/physics/psychrometrics.py` so `pressure_kpa` propagates correctly (`tests/test_50_psychrometrics_table.py`).
  - Implemented pre-step DEH inventory-power coupling (`DEHConfig.inventory_power_coupling = True`), cutting `preset_609` Shanghai 2025 DEH energy from `9,275.03 kWh` to `4,477.26 kWh` (−51.73%).
  - Removed latent heat double-counting (`Q_lat_inf`, `Q_lat_erv`) from the sensible temperature balance in `vfed/design/engine_loop.py` and added economizer airflow to the RC stability guards in `vfed/design/engine.py`.
- **Wave 2 Promotion to Defaults (2026-12-20)**:
  - Promoted `EnvelopeConfig.economizer_mode = "enthalpy"`.
  - Promoted `HVACConfig.power_model = "capacity_anchored"` and `HVACConfig.shr_mode = "auto"` (resolves to `"enthalpy"` when `hvac_flow_m3h` is set, else `"fallback"`; explicit `"enthalpy"` without flow still fails fast).
  - Promoted `DEHConfig.smer_map = None` (resolves to `not smer_curve`, so default is `True` while `smer_curve=True` alone cleanly disables `smer_map`; explicit both `True` still fails fast), `DEHConfig.power_basis = "rated_map"`, and `DEHConfig.low_temp_mode = "dewpoint"`.
  - Kept `preset_609_identified()` explicitly pinned to `smer_map=False, power_basis="legacy_poly"`.
  - Updated `engine.py` design-point `deh_net_heat_w` to use `P_ref` under `rated_map`.
  - Re-pinned `tests/golden/pvbes_golden.json` and 13 `ZERO_DRIFT_SHA256` constants to `eba1cc853bf8262512e2b297782084ef17d11e74870514f29b7021174f8fa3cb`.
  - Impact on `preset_609` (Shanghai 2025): `annual_energy_kwh` moved from `55,312.39` to `54,977.06 kWh` (−0.61%), `annual_hvac_kwh` `8,787.12 -> 8,954.53 kWh`, `annual_harvest_kg` `100.86 -> 100.48 kg`, `rh_exceed_hours` `5,353 -> 5,292`.
- **Four Real Code & Physics Fixes Uncovered During Promotion**:
  1. `vfed/devices/hvac.py`: `HVACDevice.step()` now initializes, captures, and returns `"Q_total_W"` from `_eval_cooling_terms()` under `capacity_anchored`.
  2. `vfed/design/engine.py`: `_limit_removal_by_inventory()` now decouples temperature-driven HVAC DX coil condensation from the DEH humidistat setpoint `W_setpoint_kgs` (coil is bounded only by physical air vapour inventory `>= 0`; DEH stays clamped at `W_setpoint_kgs`).
  3. `vfed/design/engine_loop.py`: fixed `q_corr` unit conversion bug (`* L_v / dt` instead of `* L_v`), used `M_deh_nom - M_deh_act` in `q_removal_corr`, used `hv["Q_total_W"]` for `Q_coil_lat_Wh` in the W2 ledger, and detected full-load cooling via `(hv["mod"] >= 0.999 or hv["P_elec_W"] >= hvac_cool_full_w)`.
  4. `vfed/design/engine_loop.py`: `comp_scaled_wh` uses DEH-specific `deh_scale = M_deh_act / M_deh_nom`.
- **Wave 3 & Standards/PDF Hygiene**:
  - Completed V1a–V1d, V2a (fixed `C_z = 67.0 Wh/K` 1-D FD envelope + canopy split), `W6c` zone-level full-year parity (`Z1–Z4`), and `W11c` ASHRAE 140 HVAC BESTEST (`CE100–CE200` + `CE300/CE310/CE320`).
  - Relocated the 3 copyrighted GB standard PDFs into gitignored `docs/references/hvac-deh-validation/raw/standards/` and updated references in `README.md` and `anchors/standards_deh_hvac.yaml`.

## 2. Quantitative Results

### 2.1 Standards & Vendor Databases (V1a)

| Benchmark | Anchor | Legacy | Upgraded | Outcome |
|---|---:|---:|---:|---|
| GB 21455 Table A.3 `Q(29)/Q(35)` | `1.077` | `1.240` | `1.041` | Upgraded error `-0.036` |
| GB 21455 Table A.3 `P(29)/P(35)` | `0.914` | `1.000` | `0.925` | Upgraded error `+0.011` |
| GB 21455 Table A.3 `COP(29)/COP(35)` | `1.178` | `1.240` | `1.125` | Upgraded error `-0.053` |
| GB 21455 Table A.4 `Q(-7)/Q(7)` | `0.640` | `0.720` | `0.600` | On-demand defrost active |
| GB 21455 Table A.4 `P(-7)/P(7)` | `0.820` | `1.000` | `0.917` | Drops power at cold lift |
| E+ 2-speed DX `COP(33%)/COP(100%)` | `1.500` | `1.675` | `1.675` | Within `0.25` band |
| DCHE P1 upper-bound check | `< 2.619` | — | `2.411` max | PASS (`>= 1.6x` below DCHE) |

### 2.2 Real Measured Data (V1b, V1c, V1d)

| Dataset / Metric | Legacy | Upgraded | Notes |
|---|---:|---:|---|
| NIST 2014→2015 Cooling SHR RMSE | `0.144` (9 K) | `0.060` (cal) / `0.083` (`h_ADP`) | `-42%` to `-58%` out-of-sample RMSE |
| NIST 2014→2015 HP Power Hourly `CV(RMSE)` | `69.6%` (`NMBE -33.8%`) | `57.5%` (`NMBE -5.8%`) | Daily `63.8%` → `46.2%`; lacks supply airflow meter |
| NIST 2015 DEH Holdout Hourly `CV(RMSE)` | `30.1%` (`R² 0.992`) | `10.5%` (`NMBE -0.3%`, `R² 0.999`) | Daily `19.9%` → `4.0%`; airflow-derived duty (zero `P_deh_w` leakage) |
| HPM 8-System Heating COP `CV(RMSE)` | — | `10.5%` median | Fleet `eta_II = 0.370` (`0.351..0.419`); 7/8 pass ASHRAE 14 hourly |
| HPM Fixed-Lift EIR(m) RMSE (25–28 K) | `0.177` (`default`) | `0.097` (`flat`) | All 7 evaluable systems match `flat` better |
| BW_data vs `preset_609` OLS `R²` | `0.843` | `0.903` | `dP_AC/dT_ext`: `0.041` → `0.035` kW/K (measured `0.013`) |

### 2.3 EnergyPlus 23.1 Wet-Case Parity (`run_wet_benchmark.py`, Fixed `C_z=67 Wh/K` 1-D FD)

| Case / Metric | EnergyPlus 23.1 | VFED Legacy | VFED Upgraded (VFD) | VFED Iso 1-Speed |
|---|---:|---:|---:|---:|
| Denver HVAC total (kWh/yr) | `6,124.8` | `4,798.7` | `4,567.6` | **`6,114.5` (`-0.17%`)** |
| Denver DEH electricity (kWh/yr) | `0.1` | `1,444.6` | `0.4` | **`0.3`** |
| Denver `RH_z` RMSE (% pts) | ref | `18.42` | **`4.77`** | `5.67` |
| Denver open-loop coil power `CV(RMSE)` | ref | `50.65%` | `46.53%` | **`0.61%` (`R² 1.000`)** |
| Tampa HVAC total (kWh/yr) | `6,010.5` | `4,390.7` | `3,754.8` | **`6,045.3` (`+0.58%`)** |
| Tampa DEH electricity (kWh/yr) | `1.4` | `42.8` | `0.2` | **`0.1`** |
| Tampa `RH_z` RMSE (% pts) | ref | `7.33` | **`4.43`** | `5.13` |
| Tampa open-loop coil / DEH power `CV(RMSE)` | ref | `48.74%` / `109.60%` | `47.69%` / **`2.05%`** | **`0.52%`** (`R² 1.000`) / — |

### 2.4 EnergyPlus 23.1 Zone-Level Full-Year Parity (`W6c`, `zone_parity_report.md`)

- **Z1 Denver (sensible FD envelope + heating + DX cooling)**: HVAC `6,108.1` (E+) vs **`6,112.6 kWh/yr` (`+0.1%`)** (VFED Iso 1-Speed), daily `CV(RMSE) = 3.6%` (`R² 0.835`), `T_z RMSE = 1.16 °C`, `RH_z RMSE = 5.54%`, VFED water residual **`+0.000 kg (+0.000%)`**.
- **Z2 Tampa (heavy latent `1,800 W` + active coupled DX DEH & coil)**: HVAC `7,263.7` vs **`7,095.8 kWh/yr` (`-2.3%`)**, DEH **`2,577.0` vs `2,582.2 kWh/yr` (`+0.2%`)**, coil water **`9,930.8` vs `10,105.5 kg/yr` (`+1.8%`)**, daily HVAC `CV(RMSE) = 2.8%` (`R² 0.926`), `T_z RMSE = 0.93 °C`, `RH_z RMSE = 3.57%`, VFED water residual **`-0.000 kg`**.
- **Z3 Economizer (`dry_bulb` vs `enthalpy`, 600 m³/h OA)**:
  - Tampa: E+ `7,399.5 -> 6,076.7 kWh` (DEH `737.7 -> 30.3 kWh`); VFED `7,056.5 -> 6,652.2 kWh` (DEH `246.9 -> 26.4 kWh`).
  - San Francisco: both engines agree on sign (enthalpy lowers total & DEH); VFED binary `600 m³/h` damper exhibits `1,628 kWh` heating/reheat fighting on the low-mass `C_z = 67 Wh/K` room vs E+ continuous `ModulateFlow`.
- **Z4 `W6a` Timestep Moisture Closure (Tampa July)**: E+ residual drops 20× from **`+3.64 kg (+0.29%)`** at `Timestep=6` (`600 s`) to **`+0.18 kg (+0.01%)`** at `Timestep=60` (`60 s`), confirming the predictor-corrector mechanism.

### 2.5 ASHRAE 140 HVAC BESTEST (`W11c`, `hvac_bestest_report.md`)

- **Part A (`CE100–CE200` 14-case steady-state matrix, 8,181 W DX coil, `COP_rated=4.161`, `SHR_rated=0.778`, `shr_BF=0.0603`)**:
  - Dry cases (`CE100–CE140`): all hit **`SHR = 1.000`**; `CE100` **`-0.3%`**, `CE110` **`-3.5%`**, `CE120` **`-5.1%`**.
  - High-SHR wet (`CE150–CE165`): `CE150` **`-1.1%`**, `CE160` **`-1.8%`**, `CE165` **`+0.2%`**, `SHR` within `0.004–0.006`.
  - Low-SHR wet (`CE170–CE195`): `CE170` **`-6.8%`**, `CE180` **`-3.1%`**, `CE185` **`-1.9%`** (`DynamicSHR.shr_min = 0.45` intentional floor vs E+ `0.339–0.358`); low-PLR (`4–10%`) `CE130/140/190/195` show `-6.0%` to `-10.6%` due to unmodeled closed-loop `plf_cd = 0.15` cycling penalty.
  - AHRI full load (`CE200`): **`+1.8%`** (Tier-2) and **`+0.4%`** (Tier-0 Carnot).
  - Diagnostic deltas match E+ sign & magnitude (`CE180−CE170`: `+234.4` E+ vs `+238.2` VFED; `CE185−CE180`: `+199.4` E+ vs `+201.8` VFED).
- **Part B (`CE300/CE310/CE320` dynamic annual)**:
  - `CE300_base_tampa`: **`-4.7%`** (`10,760.9` vs `10,252.9 kWh`), `T_z RMSE = 0.32 °C`, `RH_z RMSE = 1.06%`, daily `CV(RMSE) = 4.7%`.
  - `CE310_infil_latent_tampa` (`ACH=0.5`): **`-4.3%`** (`11,215.9` vs `10,739.2 kWh`), `T_z RMSE = 0.40 °C`, `RH_z RMSE = 1.17%`, daily `CV(RMSE) = 4.3%`.

## 3. Remaining Limitations and Next Steps

1. **Active Field Identification (`V3`)**: Public residential datasets (`NIST`, `HPM`) and `BW_data.csv` still lack independent supply-airflow metering, condensate weigh scales, and setpoint/speed step tests; execute `docs/references/hvac-deh-validation/active_id_protocol.md` on a cropped PFAL to validate Tier-2 controllable-parameter curves (`setpoint_modulation`) with real data.
2. **Modulating Economizer Dampers**: Add continuous flow-fraction modulation for VFED's economizer to eliminate binary damper vs heating oscillation on ultra-low-mass rooms (seen in `Z3` San Francisco).
3. **Additional Real Datasets (`W10b`/`W11a`)**: When ready, integrate Zenodo PFAL sub-metering (`10.5281/zenodo.23355477`), additional HPM systems, and Electrification of Heat (EoH) field records.
