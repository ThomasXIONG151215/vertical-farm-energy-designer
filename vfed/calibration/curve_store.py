"""Device-curve calibration: fitted-curve library (C1).

``vfed calibrate`` writes each fit here as a self-describing YAML
file, auto-named ``<curve>_<yyyymmdd>_<hash8>.yaml``:

  curve:    deh_poly_e                     # canonical curve name
  device:   deh
  created:  2026-11-12T10:30:00
  source:   data/myfarm/deh_power.csv      # input dataset (provenance)
  n_points: 120
  rmse: 14.3                               # fit residual (W or s_dh)
  command: vfed calibrate ...              # reproducible invocation
  apply:                                   # project-shaped fragment
    deh:
      poly_e: [1.0, 0.0131, ...]

The hash is over (curve name, source path, apply block) -- refitting
identical data to the same target rewrites the same file (idempotent),
while any change in coefficients or source produces a new file.  The
library is read by ``vfed calibrate --list`` and referenced -- never
merged -- by projects (``curves: [...]``) and CLI runs (``--curves``);
see ``DesignProject.from_dict`` overlay handling in project.py.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from .curve_fit import CurveFitResult

DEFAULT_CURVES_DIR = "fitted_curves"


def curve_filename(fit: CurveFitResult, source: str) -> str:
    """Deterministic ``<curve>_<yyyymmdd>_<hash8>.yaml`` name."""
    day = datetime.now().strftime("%Y%m%d")
    payload = f"{fit.name}|{source}|{repr(fit.apply)}"
    hash8 = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]
    return f"{fit.name}_{day}_{hash8}.yaml"


def save_fitted_curve(
    out_dir: str,
    fit: CurveFitResult,
    source: str,
    command: str = "",
) -> Path:
    """Write one fitted-curve YAML; returns its path."""
    doc = {
        "curve": fit.name,
        "device": fit.device,
        "created": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "n_points": fit.n_points,
        "rmse": round(fit.rmse, 6),
        "command": command,
        "apply": fit.apply,
    }
    path = Path(out_dir)
    path.mkdir(parents=True, exist_ok=True)
    target = path / curve_filename(fit, source)
    with open(target, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)
    return target


def load_curve_file(path: str | Path) -> Dict:
    """Load and shape-check one curve file (must carry curve+apply)."""
    with open(path, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict):
        raise ValueError(f"curve file {path} is not a mapping")
    for key in ("curve", "apply"):
        if key not in doc:
            raise ValueError(f"curve file {path} lacks the '{key}' key")
    if not isinstance(doc["apply"], dict):
        raise ValueError(f"curve file {path}: 'apply' must be a mapping")
    return doc


def list_fitted_curves(curves_dir: str | Path = DEFAULT_CURVES_DIR) -> List[Dict]:
    """Summarise the library, newest first; non-curve YAMLs are skipped."""
    root = Path(curves_dir)
    if not root.is_dir():
        return []
    out: List[Dict] = []
    for p in sorted(root.glob("*.yaml")):
        try:
            doc = load_curve_file(p)
        except ValueError:
            continue  # not a fitted-curve file
        out.append(
            {
                "file": p.name,
                "curve": doc.get("curve"),
                "device": doc.get("device"),
                "created": doc.get("created", ""),
                "source": doc.get("source", ""),
                "n_points": doc.get("n_points"),
                "rmse": doc.get("rmse"),
            }
        )
    out.sort(key=lambda r: str(r.get("created", "")), reverse=True)
    return out


def overlay_dict(doc: Dict) -> Dict:
    """The project-shaped fragment of a loaded curve file."""
    return doc["apply"]
