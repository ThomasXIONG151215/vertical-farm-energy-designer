"""Device-curve calibration: CSV input adapter (C1).

Loads a user CSV into a canonical-column DataFrame for device curve
fitting.  Column mapping is resolved from (highest priority first):

  1. explicit mapping entries (CLI ``--t-col`` style kwargs or a
     ``--mapping`` YAML file, merged by the caller)
  2. auto-detection -- a CSV column already named with a canonical
     name is used as-is

Canonical columns (all optional at load; each fit declares the ones it
requires and fails fast on the first missing):

  time       timestamp (used only by --resample-min block means)
  t          zone air temperature (deg C)
  rh         zone relative humidity (%%)
  w          zone humidity ratio (kg/kg); derived from (t, rh) by the
             fit when absent
  power      device electrical power (W) -- compressor-only for the
             DEH poly_e fit (net of the shared-circuit parasitic;
             see dehumidifier.py P2-5 metering note)
  moisture   condensed water rate (kg/s) -- reserved for SMER curves
  flow       airflow; m3/h when --design-flow is given, otherwise a
             0-1 flow fraction
  light      0/1 photoperiod flag
  setpoint   RH setpoint (%%) the controller commanded
  s_dh       observed controller modulation S_DH in [0, 1]

``resample_min`` block-means the numeric columns on the time index
(same discipline as user-gym layerA_regression: 60-68 s raw cadence
smoothed to 5-min blocks before regression).

Fail-fast only on conditions this layer owns: unreadable file, a
mapped source column missing from the CSV, non-numeric mapped cells,
or a requested resample without a time column.  ``curve_fit`` owns the
"required column for THIS curve" errors.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

import pandas as pd

# Canonical column names (mapping target namespace).
CANONICAL_COLUMNS = (
    "time",
    "t",
    "rh",
    "w",
    "power",
    "moisture",
    "flow",
    "light",
    "setpoint",
    "s_dh",
    # Wave 2 M4 additive HVAC / heat-pump / DEH columns.
    "t_ext",
    "t_wb_in",
    "t_flow",
    "q_thermal",
    "cop",
    "plr",
    "mode",
)

_NUMERIC_COLUMNS = tuple(c for c in CANONICAL_COLUMNS if c != "time")


@dataclass
class DeviceCurveData:
    """Canonical-column frame plus provenance for the fit layers."""

    frame: pd.DataFrame
    source: str  # CSV path or "<synthetic>" label
    mapping: Dict[str, str] = field(default_factory=dict)
    resampled: bool = False

    def has(self, col: str) -> bool:
        return col in self.frame.columns and self.frame[col].notna().any()


def load_device_csv(
    path: str,
    mapping: Optional[Dict[str, str]] = None,
    resample_min: Optional[int] = None,
) -> DeviceCurveData:
    """Load ``path`` and rename source columns to canonical names.

    ``mapping`` keys must be canonical names; values are CSV column
    names.  Unknown canonical keys are rejected here so a typo in a
    mapping YAML fails at the door, not inside a fit.
    """
    bad_keys = set((mapping or {}).keys()) - set(CANONICAL_COLUMNS)
    if bad_keys:
        raise ValueError(
            f"unknown mapping keys {sorted(bad_keys)}; valid canonical "
            f"columns: {list(CANONICAL_COLUMNS)}"
        )
    df = pd.read_csv(path)
    if df.empty:
        raise ValueError(f"calibration CSV is empty: {path}")
    rename: Dict[str, str] = {}
    for canon in CANONICAL_COLUMNS:
        if canon in df.columns:
            rename[canon] = canon  # auto-detected
    for canon, src in (mapping or {}).items():
        if src not in df.columns:
            raise ValueError(
                f"mapping column '{canon}': '{src}' not found in {path} "
                f"(CSV columns: {list(df.columns)})"
            )
        rename[canon] = src
    # Collapse to canonical names: explicit mapping wins over an
    # auto-detected same-named column by overwriting the entry.
    out = df.rename(columns={v: k for k, v in rename.items()}).copy()
    # A rename collision (two canonical columns mapped from one source)
    # would silently drop a column -- catch it explicitly.
    for canon in rename:
        if canon not in out.columns:
            raise ValueError(
                f"column rename collision left '{canon}' missing; check "
                f"the mapping for duplicate source columns"
            )
    for col in _NUMERIC_COLUMNS:
        if col in out.columns:
            coerced = pd.to_numeric(out[col], errors="coerce")
            n_bad = int(coerced.isna().sum() - out[col].isna().sum())
            if n_bad:
                raise ValueError(
                    f"column '{col}' has {n_bad} non-numeric cells in {path}"
                )
            out[col] = coerced
    resampled = False
    if resample_min is not None:
        if resample_min <= 0:
            raise ValueError(f"resample_min must be positive, got {resample_min}")
        if "time" not in out.columns:
            raise ValueError(
                "--resample-min requires a time column (map it with "
                "'time: <csv column>')"
            )
        tindex = pd.to_datetime(out["time"], errors="coerce")
        if tindex.isna().any():
            raise ValueError("time column has unparseable timestamps")
        out = out.assign(__ts=tindex).set_index("__ts")
        # The raw string 'time' column must not be averaged -- the
        # timestamp lives in the index and is restored below.
        out = out.drop(columns=["time"])
        out = out.resample(f"{resample_min}min").mean()
        out = out.reset_index().rename(columns={"__ts": "time"})
        resampled = True
    return DeviceCurveData(
        frame=out, source=str(path), mapping=dict(mapping or {}), resampled=resampled
    )
