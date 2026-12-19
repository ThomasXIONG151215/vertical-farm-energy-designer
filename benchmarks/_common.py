"""Shared benchmark helpers (metrics only, by design).

Second consumer triggered extraction per the benchmarks contract
(rule-of-three: 1st inline -> 2nd extract -> 3rd YAML spec + runner).
Keep this file dependency-free (numpy only) so any benchmark can import.
"""
import numpy as np


def metrics(sim: np.ndarray, obs: np.ndarray) -> dict:
    """Hourly-series comparison stats. sim/obs same length, aligned.

    Returns N, rmse, mbe (sim - obs, signed), p95abs (95th percentile of
    |error|). All in the units of the input arrays. Fails loud on empty,
    non-1-D, or length-mismatched inputs.
    """
    sim_a = np.asarray(sim, dtype=float)
    obs_a = np.asarray(obs, dtype=float)
    if sim_a.ndim != 1 or obs_a.ndim != 1:
        raise ValueError(
            f"metrics() expects 1-D arrays, got sim.ndim={sim_a.ndim} "
            f"obs.ndim={obs_a.ndim}"
        )
    if len(sim_a) != len(obs_a):
        raise ValueError(
            f"metrics() length mismatch: sim={len(sim_a)} obs={len(obs_a)}"
        )
    if len(sim_a) == 0:
        raise ValueError("metrics() got empty inputs")
    e = sim_a - obs_a
    n = int(len(e))
    return {
        "N": n,
        "rmse": float(np.sqrt(np.mean(e * e))),
        "mbe": float(np.mean(e)),
        "p95abs": float(np.percentile(np.abs(e), 95)),
    }
