"""Timestep-convergence study for the BESTEST cases.

Question: how much do the annual heating / cooling loads of the controlled
cases move when the physics timestep changes?  The harness adopts dt = 60 s
for every wall network; this script measures what coarsening the timestep
costs.

It runs the 1-D FD wall mode and the 2R3C mode on the controlled cases
(600 / 900) at dt = 600 / 300 / 150 s and, as the reference, at the adopted
60 s.  ``--with-ff`` adds the free-float cases (600FF / 900FF, no
thermostat): their temperature triple isolates the wall-physics share of the
timestep sensitivity from the controller share.  ``--modes rc`` runs the
2R2C mode instead; it is not part of the default pair because its 600 s
controller granularity diverges the latent conservation re-step on the light
air node (``bestest_lib.INITIAL_RC_DERIVED``).

Usage (from the repo root):
    python benchmarks/bestest/exp_timestep_convergence.py
    python benchmarks/bestest/exp_timestep_convergence.py --with-ff
    python benchmarks/bestest/exp_timestep_convergence.py --modes rc
    python benchmarks/bestest/exp_timestep_convergence.py --dts 600 300 150 --ref-dt 60

Outputs (``out/`` under the script directory):
    timestep_convergence.json   raw records + summary
    timestep_convergence.md     tables for ``README.md``
    (``_rc`` etc. suffix when ``--modes`` is not the default pair)

A run that raises is recorded as an ``error`` row, printed on stdout and
makes the script exit with status 1.  No value is substituted for it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bestest_lib as lib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_EPW = os.path.join(HERE, "USA_CO_Denver.Intl.AP.725650_TMY3.epw")
OUT_DIR = os.path.join(HERE, "out")
MODES = {"fd": {"fd": True}, "rc3": {"rc3": True}, "rc": {"rc": True}}
DEFAULT_MODES = ("fd", "rc3")
CONTROLLED = ("600", "900")
FREE_FLOAT = ("600FF", "900FF")
DEFAULT_DTS = (600.0, 300.0, 150.0)
DEFAULT_REF_DT = 60.0
DASH = "—"
# metric key, column label, is the delta a percentage?
METRICS = {
    "controlled": (
        ("annual_heating_gj", "Annual heating (GJ)", True),
        ("annual_cooling_gj", "Annual cooling (GJ)", True),
        ("peak_heating_kw", "Peak heating (kW)", True),
        ("peak_cooling_kw", "Peak cooling (kW)", True),
    ),
    "free_float": (
        ("min_t", "Annual min T (degC)", False),
        ("max_t", "Annual max T (degC)", False),
        ("mean_t", "Annual mean T (degC)", False),
    ),
}
# The "annual load change" headline covers the annual_heating_gj /
# annual_cooling_gj rows of the summary.


def kind_of(case: str) -> str:
    return "free_float" if case.endswith("FF") else "controlled"


def run_one(case: str, mode: str, dt: float, df) -> dict:
    t0 = time.perf_counter()
    res = lib.run_case(case, df, timestep_s=dt, **MODES[mode])
    return {
        "case": case,
        "kind": kind_of(case),
        "mode": mode,
        "dt_s": float(dt),
        "annual_heating_gj": res.annual_heating_gj,
        "annual_cooling_gj": res.annual_cooling_gj,
        "peak_heating_kw": res.peak_heating_kw,
        "peak_cooling_kw": res.peak_cooling_kw,
        "min_t": res.min_t,
        "max_t": res.max_t,
        "mean_t": res.mean_t,
        "heating_hours": res.extra["heating_hours"],
        "cooling_hours": res.extra["cooling_hours"],
        "temp_clip_events": res.temp_clip_events,
        "wall_s": time.perf_counter() - t0,
    }


def _ok(rec) -> bool:
    return rec is not None and "error" not in rec


def _reference(rows: List[dict], ref_dt: Optional[float]) -> Optional[dict]:
    """The ``ref_dt`` run when it exists and succeeded, else the finest
    successful run (smallest ``dt_s``), else None."""
    if ref_dt is not None:
        for r in rows:
            if r["dt_s"] == ref_dt and _ok(r):
                return r
    good = sorted((r for r in rows if _ok(r)), key=lambda r: r["dt_s"])
    return good[0] if good else None


def _cell(rec: dict, ref: Optional[dict], key: str, pct: bool) -> str:
    """``value (delta)`` or ``value (delta, pct)`` against ``ref``; the plain
    value on the reference row itself or when no reference exists."""
    if not _ok(rec):
        return DASH
    val = rec[key]
    if ref is None or rec is ref:
        return f"{val:.3f}"
    delta = val - ref[key]
    if abs(delta) < 5e-4:  # below the print resolution: report exact zero
        delta = 0.0
    txt = f"{val:.3f} ({delta:+.3f}"
    if pct:
        txt += f", {delta / ref[key] * 100.0:+.1f}%"
    return txt + ")"


def _groups(records: List[dict]) -> List[Tuple[str, str, List[dict]]]:
    out = []
    for mode in sorted({r["mode"] for r in records}):
        for case in sorted({r["case"] for r in records}):
            rows = [r for r in records if r["mode"] == mode and r["case"] == case]
            out.append((mode, case, sorted(rows, key=lambda r: -r["dt_s"])))
    return out


def summarize(records: List[dict], ref_dt: Optional[float]) -> List[dict]:
    """Largest absolute change against the reference per
    (mode, case, metric)."""
    out: List[dict] = []
    for mode, case, rows in _groups(records):
        ref = _reference(rows, ref_dt)
        if not _ok(ref):
            continue
        cands = [r for r in rows if _ok(r) and r is not ref]
        if not cands:
            continue
        for key, _label, pct in METRICS[kind_of(case)]:
            worst = max(cands, key=lambda r: abs(r[key] - ref[key]))
            change = abs(worst[key] - ref[key])
            entry = {"mode": mode, "case": case, "metric": key,
                     "ref_dt_s": ref["dt_s"], "max_abs_change": change,
                     "at_dt_s": worst["dt_s"]}
            if pct:
                entry["max_abs_change_pct"] = change / ref[key] * 100.0
            out.append(entry)
    return out


def _table(records: List[dict], kind: str, ref_dt: Optional[float]) -> List[str]:
    cols = METRICS[kind]
    lines = ["| Wall mode | Case | dt (s) | "
             + " | ".join(label for _k, label, _p in cols) + " | Runtime (s) |",
             "|---|---|---|" + "---|" * len(cols) + "---|"]
    for mode, case, rows in _groups(records):
        if kind_of(case) != kind:
            continue
        ref = _reference(rows, ref_dt)
        for rec in rows:
            if not _ok(rec):
                err = str(rec["error"]).replace("|", "/").replace("\n", " ")
                lines.append(f"| {mode} | {case} | {rec['dt_s']:.0f} | ERROR: {err} "
                             + "| " * len(cols) + "| |")
                continue
            cells = " | ".join(_cell(rec, ref, k, p) for k, _l, p in cols)
            lines.append(f"| {mode} | {case} | {rec['dt_s']:.0f} | {cells} "
                         f"| {rec['wall_s']:.0f} |")
    return lines


def _summary_table(summary: List[dict], kind: str, unit: str) -> List[str]:
    lines = [f"Largest absolute change against the reference ({unit}):\n",
             "| Wall mode | Case | Metric | Max abs change | Max abs change (%) | At dt (s) |",
             "|---|---|---|---|---|---|"]
    for s in summary:
        if kind_of(s["case"]) != kind:
            continue
        pct = (f"{s['max_abs_change_pct']:.2f}" if "max_abs_change_pct" in s
               else DASH)
        lines.append(f"| {s['mode']} | {s['case']} | {s['metric']} "
                     f"| {s['max_abs_change']:.3f} | {pct} | {s['at_dt_s']:.0f} |")
    return lines


def render_markdown(records: List[dict], summary: List[dict],
                    ref_dt: Optional[float]) -> str:
    lines: List[str] = []
    if any(kind_of(c) == "controlled" for c in {r["case"] for r in records}):
        lines.append("## Timestep convergence: controlled cases\n")
        if ref_dt is not None:
            lines.append(f"Reference = dt {ref_dt:.0f} s (the harness default).  "
                         "Each cell is `value (delta, pct)`; delta = value at this dt "
                         "minus the reference value.\n")
        lines += _table(records, "controlled", ref_dt)
        lines.append("")
        lines += _summary_table(summary, "controlled", "GJ / kW")
        lines.append("")
    if any(kind_of(c) == "free_float" for c in {r["case"] for r in records}):
        lines.append("## Timestep convergence: free-float cases (no thermostat)\n")
        lines.append("Each cell is `value (delta)` in degC against the reference "
                     "run.\n")
        lines += _table(records, "free_float", ref_dt)
        lines.append("")
        lines += _summary_table(summary, "free_float", "degC")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--epw", default=DEFAULT_EPW, help="Denver TMY3 EPW path")
    ap.add_argument("--dts", nargs="+", type=float, default=list(DEFAULT_DTS),
                    help="physics timesteps to compare (s)")
    ap.add_argument("--ref-dt", type=float, default=DEFAULT_REF_DT,
                    help="reference timestep (s); 0 = no reference run")
    ap.add_argument("--with-ff", action="store_true",
                    help="also run the free-float cases 600FF / 900FF")
    ap.add_argument("--modes", nargs="+", default=list(DEFAULT_MODES),
                    choices=sorted(MODES),
                    help="wall modes to run; the default pair writes "
                         "timestep_convergence.*, any other set adds a "
                         "mode suffix to the file name")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args()

    df = lib.load_epw(args.epw)
    ref_dt: Optional[float] = float(args.ref_dt) if args.ref_dt else None
    all_dts = sorted({float(d) for d in args.dts} | ({ref_dt} if ref_dt else set()),
                     reverse=True)
    cases = list(CONTROLLED) + (list(FREE_FLOAT) if args.with_ff else [])
    records: List[dict] = []
    errors = 0
    for mode in args.modes:
        for case in cases:
            for dt in all_dts:
                print(f"[run] {mode:4s} {case:6s} dt={dt:.0f} s ...", flush=True)
                try:
                    rec = run_one(case, mode, dt, df)
                except Exception as exc:  # recorded + reported; exit status != 0
                    errors += 1
                    rec = {"case": case, "kind": kind_of(case), "mode": mode,
                           "dt_s": dt, "error": f"{type(exc).__name__}: {exc}"}
                    print(f"  [error] {rec['error']}", flush=True)
                else:
                    print(f"  heat {rec['annual_heating_gj']:.3f} GJ  cool "
                          f"{rec['annual_cooling_gj']:.3f} GJ  T {rec['min_t']:.2f}/"
                          f"{rec['mean_t']:.2f}/{rec['max_t']:.2f} C "
                          f"({rec['wall_s']:.0f} s)", flush=True)
                records.append(rec)

    summary = summarize(records, ref_dt)
    md = render_markdown(records, summary, ref_dt)
    suffix = "" if tuple(sorted(args.modes)) == tuple(sorted(DEFAULT_MODES)) else (
        "_" + "-".join(sorted(args.modes)))
    os.makedirs(args.out_dir, exist_ok=True)
    out_json = os.path.join(args.out_dir, f"timestep_convergence{suffix}.json")
    out_md = os.path.join(args.out_dir, f"timestep_convergence{suffix}.md")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"epw": args.epw, "ref_dt_s": ref_dt, "dts_s": all_dts,
                   "records": records, "summary": summary}, f, indent=2)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(md)
    print("\n" + md)
    print(f"[out] {out_json}")
    if errors:
        print(f"[error] {errors} run(s) raised; see the ERROR rows above")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
