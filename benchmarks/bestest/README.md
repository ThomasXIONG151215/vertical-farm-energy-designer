# ASHRAE 140 BESTEST Harness (Layer C)

Engineering asset for the external validation of the vfed single-zone ODE
building core against ASHRAE Standard 140-2020 test cases 600 / 600FF / 900 /
900FF (Denver Intl AP TMY3 725650).  One harness runs four wall models: the
lumped single-node envelope (`U_wall_A`), the 2R2C wall network (`--rc`), the
2R3C wall network (`--rc3`) and the 1-D finite-difference (FD) wall (`--fd`).

Reports are written to `out/` under this directory, one file per wall mode.
The tables below are the results of 2026-12-18.  Regenerate them with the
commands in "Usage".

## Files

| File | Purpose |
|------|---------|
| `bestest_lib.py` | EPW→vfed weather conversion (incl. south-vertical POA synthesis), dual-year concatenation, case configs, reference table (ASHRAE 140-2020 via LBNL modelica-buildings mirror), instrumented run, two-column verdicts |
| `run_bestest.py` | CLI entry: run cases, calibration probes, report generation, radiant-gain check (`--gain-check`) |
| `exp_timestep_convergence.py` | Timestep-convergence study: FD and 2R3C at dt 600 / 300 / 150 s against the 60 s reference |
| `exp_fd_audit.py`, `exp_fd_diag.py`, `exp_3r4c*.py`, `solar_split_*.py` | Diagnostic experiments of the R28 calibration rounds |
| `USA_CO_Denver.Intl.AP.725650_TMY3.epw` | Denver TMY3 weather (energyplus.net free distribution; same source data as the LBNL BESTEST `.mos`) |
| `out/` | Generated reports `layerC*_report.md`, `timestep_convergence*.{json,md}` and `gain_injection_check.md` (untracked) |

## Usage (from the repo root)

```bash
# one report per wall mode (4 cases each) -> out/layerC*_report.md
python benchmarks/bestest/run_bestest.py            # lumped single-node envelope, dt 600 s
python benchmarks/bestest/run_bestest.py --rc       # 2R2C wall network, dt 60 s
python benchmarks/bestest/run_bestest.py --rc3      # 2R3C wall network, dt 60 s
python benchmarks/bestest/run_bestest.py --fd       # 1-D FD wall, dt 60 s

# calibration probes: table on stdout, no report
python benchmarks/bestest/run_bestest.py --only 600FF --cz 500 600 700 --no-report
python benchmarks/bestest/run_bestest.py --only 600 --eta 0.72 0.75 0.78 --no-report
python benchmarks/bestest/run_bestest.py --only 900 --ua 70 75 80 --no-report

# timestep convergence study -> out/timestep_convergence.{json,md} (--with-ff adds 600FF / 900FF)
python benchmarks/bestest/exp_timestep_convergence.py --with-ff
python benchmarks/bestest/exp_timestep_convergence.py --modes rc --with-ff   # 2R2C -> out/timestep_convergence_rc.*

# radiant-gain injection check, four wall modes -> out/gain_injection_check.md
python benchmarks/bestest/run_bestest.py --gain-check
```

Each run simulates two concatenated years (17,520 h) and reports year 2.
One case takes about 5 s at dt = 600 s and 25–30 s at dt = 60 s (Windows,
Python 3.12).  After a report is written the script exits with status 1 when
at least one annual load is outside its acceptance limit.
`exp_timestep_convergence.py` exits with status 1 when at least one run
diverges; the diverging run stays in the table as an ERROR row.

In `--rc`, `--rc3` and `--fd` modes `U_wall_A` is the direct channel only
(roof + window); the wall path runs through the wall model.  Probe flags:
`--k` / `--cmass` / `--gim` / `--gem` (2R2C), `--cs` / `--gsa` / `--gsm` /
`--fs` / `--modband` (2R3C), `--nodes` (FD).

## Two verdict columns

Every metric has two verdicts.

1. **Reference range**: the min..max spread of the validated tools.  It
   exists for all seven metrics (4 per controlled case, 3 per free-float
   case).  Source: ASHRAE/ANSI Standard 140-2020, mirrored from the LBNL
   modelica-buildings BESTEST package (`Case600.mo`, `Case900.mo`); annual
   loads are converted with 1 MWh = 3.6 GJ.
2. **Acceptance limit**: the pass/fail limit of Standard 140.  It exists only
   for the annual heating load and the annual cooling load of Cases 600 and
   900.  Peaks and free-float temperatures show `—`.

| Case | Band | Annual heating (GJ) | Annual cooling (GJ) | Peak heating (kW) | Peak cooling (kW) |
|---|---|---|---|---|---|
| 600 | reference range | 14.374–16.214 | 19.555–22.185 | 3.020–3.359 | 5.422–6.481 |
| 600 | acceptance limit | 13.500–17.928 | 18.000–24.588 | — | — |
| 900 | reference range | 4.964–6.530 | 8.161–9.770 | 2.443–2.778 | 2.556–3.376 |
| 900 | acceptance limit | 3.744–8.208 | 8.460–9.360 | — | — |

| Case | Band | Annual min T (degC) | Annual max T (degC) | Annual mean T (degC) |
|---|---|---|---|---|
| 600FF | reference range | −13.8 … −9.9 | 62.4 … 68.4 | 24.3 … 26.1 |
| 900FF | reference range | 0.6 … 2.2 | 43.3 … 46.0 | 24.5 … 25.7 |

The LBNL mirror gives Case 900 a cooling acceptance limit (8.460–9.360 GJ)
that is narrower than its cooling reference range (8.161–9.770 GJ).  The
original Standard text was not checked.

## Results (2026-12-18, 200 W internal gains in every wall mode)

### Pass counts

| Wall mode | dt (s) | 600 reference (of 4) | 600 acceptance (of 2) | 900 reference (of 4) | 900 acceptance (of 2) | 600FF reference (of 3) | 900FF reference (of 3) |
|---|---|---|---|---|---|---|---|
| Lumped single-node | 600 | 0 | 1 | 1 | 1 | 2 | 0 |
| 2R2C | 60 | 0 | 0 | 0 | 1 | 2 | 0 |
| 2R3C | 60 | 3 | 2 | 0 | 0 | 3 | 3 |
| 1-D FD | 60 | 4 | 2 | 4 | 1 | 3 | 3 |

### Controlled cases 600 / 900

`*` = outside the reference range.  `†` = outside the acceptance limit.

| Wall mode | Case | Annual heating (GJ) | Annual cooling (GJ) | Peak heating (kW) | Peak cooling (kW) |
|---|---|---|---|---|---|
| Lumped single-node | 600 | 16.654 * | 29.183 * † | 3.397 * | 9.786 * |
| Lumped single-node | 900 | 6.266 | 16.154 * † | 3.266 * | 7.600 * |
| 2R2C | 600 | 18.196 * † | 29.918 * † | 3.648 * | 7.965 * |
| 2R2C | 900 | 7.824 * | 18.438 * † | 3.097 * | 6.368 * |
| 2R3C | 600 | 14.503 | 21.803 | 3.017 * | 5.672 |
| 2R3C | 900 | 8.846 * † | 11.927 * † | 2.861 * | 4.054 * |
| 1-D FD | 600 | 15.847 | 22.102 | 3.358 | 5.579 |
| 1-D FD | 900 | 6.331 | 9.753 † | 2.534 | 2.581 |

### Free-float cases 600FF / 900FF

| Wall mode | Case | Annual min T (degC) | Annual max T (degC) | Annual mean T (degC) |
|---|---|---|---|---|
| Lumped single-node | 600FF | −10.93 | 66.18 | 27.16 * |
| Lumped single-node | 900FF | 4.15 * | 46.07 * | 27.74 * |
| 2R2C | 600FF | −11.21 | 66.09 | 26.84 * |
| 2R2C | 900FF | 2.70 * | 48.00 * | 27.49 * |
| 2R3C | 600FF | −10.15 | 63.37 | 25.85 |
| 2R3C | 900FF | 1.60 | 44.93 | 24.73 |
| 1-D FD | 600FF | −11.42 | 62.86 | 25.29 |
| 1-D FD | 900FF | 2.07 | 43.43 | 25.24 |

### How to read the tables

- **1-D FD wall**: Case 600 passes all four metrics, and both annual loads
  are inside the acceptance limits.  Case 900 passes the four reference
  ranges; its annual cooling load is inside the reference range but above
  the acceptance limit.  Both free-float triples pass.  The numbers equal
  the R28 step-6 record in `bestest_lib.INITIAL_FD`.
- **2R3C wall**: the Case 600 annual loads pass both columns.  Peak heating
  is 0.003 kW under the 3.020 kW floor.  Case 900 is outside on all four
  metrics.  Both free-float triples pass.  The 2026-09-27 calibration record
  judged the controlled cases against the pre-unit-correction bands; see the
  dated note at `INITIAL_RC3`.
- **Lumped single-node and 2R2C**: their parameter sets were calibrated with
  80 W internal gains (the convective share only) and were not calibrated
  again for the full 200 W.  Their OUT verdicts are readings of an
  uncalibrated set, not calibrated performance.

## Internal gains (ASHRAE 140-2020: 200 W = 80 W convective + 120 W radiant)

vfed routes `equipment_power_w` to the electrical ledger only; it never
enters the room heat balance.  The harness injects both shares itself, in
every wall mode (since 2026-12-18; before that date the single-node and 2R2C
modes received 80 W only).

| Wall mode | 80 W convective | 120 W radiant |
|---|---|---|
| Lumped single-node | air node, LED channel (`led.power_w=80`, photoperiod 24 h) | air node, `LEDDevice.step` wrapper (the envelope has no other node) |
| 2R2C | air node, LED channel | mass node, `Envelope.step_mass` wrapper (`Q_source_w`) |
| 2R3C | air node, LED channel | surface node, same wrapper |
| 1-D FD | air node, LED channel | inner-surface control volume, same wrapper |

All wrappers are restored after the run.  `run_case(..., equip_rad_w=0.0)`
switches the radiant share off.

Check of the injection (`python benchmarks/bestest/run_bestest.py --gain-check`,
table in `out/gain_injection_check.md`): the harness runs each free-float
case twice, with the radiant share on and with it off (`equip_rad_w=0`).
The annual-mean air temperature rises by 120 W × Z_dc.  Z_dc is the DC
transfer impedance from the deposit node to the zone air node.  The check
computes it by nodal analysis of the conductances of the wall network that
the engine builds.  A free-float case is linear in the heat sources, so the
measured and the predicted rise agree to below 0.000001 K in all eight
(mode, case) pairs:

| Wall mode | 600FF rise (K) | 900FF rise (K) | Z_dc 600FF (K/W) | Z_dc 900FF (K/W) |
|---|---|---|---|---|
| Lumped single-node | 1.3330 | 1.3330 | 0.011108 | 0.011108 |
| 2R2C | 1.1016 | 1.2371 | 0.009180 | 0.010309 |
| 2R3C | 1.2839 | 1.1727 | 0.010699 | 0.009773 |
| 1-D FD | 1.0479 | 1.1039 | 0.008733 | 0.009199 |

A rise of 0 K would mean that a mode received no radiant share.  A rise of
twice the prediction would mean that it received the share twice.  Each mode
therefore receives the radiant share exactly once.

## Timestep convergence (`exp_timestep_convergence.py`)

Reference = dt 60 s, the harness default for every wall network.  Cells are
the change of the annual load against the reference.

| Wall mode | Case | dt 150 s heating | dt 150 s cooling | dt 300 s heating | dt 300 s cooling | dt 600 s |
|---|---|---|---|---|---|---|
| 1-D FD | 600 | +0.8 % | +4.4 % | +44.8 % | +41.8 % | diverges (RuntimeError, 222 degC) |
| 1-D FD | 900 | +0.2 % | +1.8 % | +0.7 % | +4.7 % | +1.7 % / +10.0 % |
| 2R3C | 600 | +1.2 % | +4.0 % | +49.2 % | +40.8 % | diverges (480 degC) |
| 2R3C | 900 | +2.2 % | +7.1 % | +32.5 % | +36.1 % | diverges (118 degC) |
| 2R2C (`--modes rc`) | 600 | +1.4 % | +3.9 % | +57.9 % | +42.4 % | diverges (572 degC) |
| 2R2C (`--modes rc`) | 900 | +5.8 % | +7.5 % | diverges (108 degC) | diverges (108 degC) | diverges (154 degC) |

- The largest annual-load change among the runs that completed is +49.2 %
  for the default pair (2R3C, Case 600 heating, dt 300 s, +7.139 GJ) and
  +57.9 % with 2R2C included (Case 600 heating, dt 300 s, +10.544 GJ).
- At dt 150 s the largest annual-load change is +7.1 % (2R3C, Case 900
  cooling) and +7.5 % with 2R2C included (Case 900 cooling).
- Peak cooling moves more than the annual loads: +57.7 % (1-D FD, Case 900,
  dt 600 s), +89.4 % (2R3C, Case 900, dt 300 s), +44.0 % (2R2C, Case 600,
  dt 300 s).  Peak heating moves by at most 12.9 % (2R3C, Case 900, dt 300 s).
- Free-float cases (no thermostat), largest change of the temperature triple
  at dt 600 s: 1-D FD 0.08 K; 2R3C 2.04 K (600FF max T); 2R2C 2.96 K
  (600FF max T).  At dt 150 s: 1-D FD 0.01 K; 2R3C 0.35 K; 2R2C 0.47 K.  The
  annual-mean temperature does not change in any run.

The 1-D FD wall alone is insensitive to dt.  The load sensitivity appears
only with the thermostat on, and it is largest for the light air node
(C_z = 150 Wh/K in Case 600) with the oversized ideal HVAC.  This points to
the thermostat–air-node interaction, not the wall conduction, as the source.
Keep dt = 60 s.  A run that diverges is recorded as an ERROR row and makes
the script exit with status 1.

## How it works

1. **Weather** — the EPW is parsed to the vfed 7-column contract
   (`temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`,
   `shortwave_radiation`, `direct_radiation`, `diffuse_radiation`,
   `surface_pressure`).  The `shortwave_radiation` column carries
   **south-vertical plane-of-array** irradiance (NOAA solar position +
   isotropic sky, rho_g=0.2) so `Q_solar = eta_solar * A_window * POA`
   matches the BESTEST single south-glazing geometry.  Station pressure is
   included (Denver ~835 hPa) because the engine derives P_atm from it.
2. **Periodic steady state** — two identical years are concatenated; vfed
   always starts at `T_z = T_light`, so year 1 is wash-out and year 2 is
   reported.
3. **Thermal-load capture** — the timeseries only carries electrical energy,
   so `HVACDevice.step` is monkeypatched (and restored) to integrate
   `Q_HVAC_W` (sign: >0 heating, <0 cooling) into hourly buckets.
4. **ODE clamp** — Case 600FF free-float reference peaks (62.4–68.4 °C)
   exceed the production 60 °C clamp, so the harness raises the
   module-level `vfed.physics.ode._DEFAULT_T_MAX` to 90 for the run only.
   The production default and the engine are untouched.
5. **Thermostat** — BESTEST's 20/27 °C window controller is reproduced with
   `photoperiod_hours: 24` (always "light": cooling setpoint `T_light=27`
   year-round) + `T_dark=20` (heating setpoint), resistive heat mode,
   constant COP, zero fan power, `shr_rh_guard=100` (dry-air latent-free).
6. **Internal gains** — 200 W injected by the harness in every wall mode;
   see the section above.

## Calibration knobs

`C_z` (Wh/K) per case and `eta_solar` are calibrated against the free-float
min/max/mean bands.  The adopted sets are `INITIAL` (lumped), `INITIAL_RC`
(2R2C), `INITIAL_RC3` (2R3C) and `INITIAL_FD` (1-D FD) in `bestest_lib.py`;
the dated notes next to each set record the internal gains it was calibrated
with.  `--k` re-derives the section-3 2R2C conductance set scaled by k for
probe restarts (`INITIAL_RC_DERIVED`).
