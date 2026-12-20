"""Wave 2 M4 verification tests for HVAC/DEH calibration helpers and AST isolation."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest

from vfed.calibration import (
    evaluate_timeseries_fit,
    fit_deh_wr_ef_map,
    fit_hvac_cap_eir_ft,
    fit_hvac_carnot_cop,
    fit_hvac_eir_speed,
    fit_plf_standby,
    temporal_block_split,
)


def test_calibration_package_imports_no_physics_or_devices():
    cal_dir = Path(__file__).resolve().parents[1] / "vfed" / "calibration"
    for py_file in sorted(cal_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("vfed.physics"), f"{py_file}: {alias.name}"
                    assert not alias.name.startswith("vfed.devices"), f"{py_file}: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level == 0:
                    assert not mod.startswith("vfed.physics"), f"{py_file}: {mod}"
                    assert not mod.startswith("vfed.devices"), f"{py_file}: {mod}"
                elif node.level >= 2:
                    assert mod not in ("physics", "devices"), f"{py_file}: ..{mod}"
                    assert not mod.startswith("physics."), f"{py_file}: ..{mod}"
                    assert not mod.startswith("devices."), f"{py_file}: ..{mod}"


def test_fit_hvac_carnot_cop_roundtrip():
    rng = np.random.default_rng(1)
    t_evap = rng.uniform(5.0, 15.0, 80)
    t_cond = rng.uniform(25.0, 50.0, 80)
    eta_true = 0.38
    cop = eta_true * (t_evap + 273.15) / (t_cond - t_evap)
    res = fit_hvac_carnot_cop(t_evap, t_cond, cop, mode="cool")
    assert res.extras["eta_II"] == pytest.approx(eta_true, abs=1e-6)
    assert res.rmse < 1e-8

    cop_h = eta_true * (t_cond + 273.15) / (t_cond - t_evap)
    res_h = fit_hvac_carnot_cop(t_evap, t_cond, cop_h, mode="heat")
    assert res_h.extras["eta_II"] == pytest.approx(eta_true, abs=1e-6)


def test_fit_hvac_cap_eir_ft_and_speed_and_deh_map():
    rng = np.random.default_rng(2)
    twb = rng.uniform(13.0, 23.0, 150)
    te = rng.uniform(22.0, 44.0, 150)
    cap_true = np.array([0.8, 0.01, -0.0001, 0.001, -0.0002, 0.0004])
    X = np.column_stack([np.ones_like(twb), twb, twb**2, te, te**2, twb * te])
    x_ref = np.array([1.0, 19.44, 19.44**2, 35.0, 35.0**2, 19.44 * 35.0])
    cap_true[0] += 1.0 - float(x_ref @ cap_true)
    qn = X @ cap_true
    res = fit_hvac_cap_eir_ft(twb, te, q_norm=qn, ridge_lambda=0.0)
    assert res.rmse < 1e-8
    assert float(x_ref @ np.array(res.apply["hvac"]["cap_ft_cool"])) == pytest.approx(1.0, abs=1e-9)

    m = np.linspace(0.25, 1.0, 30)
    eir_true = (0.488, 0.553, -0.041)
    y_eir = eir_true[0] + eir_true[1] * m + eir_true[2] * m * m
    res_sp = fit_hvac_eir_speed(m, y_eir, ridge_lambda=0.0)
    assert sum(res_sp.apply["hvac"]["eir_speed_poly"]) == pytest.approx(1.0, abs=1e-12)
    assert res_sp.rmse < 1e-8

    t = rng.uniform(21.0, 32.0, 150)
    rh = rng.uniform(40.0, 80.0, 150)
    wr_true = np.array([-2.0, 0.08, -0.001, 0.04, -0.0002, -0.0003])
    Xd = np.column_stack([np.ones_like(t), t, t**2, rh, rh**2, t * rh])
    xd_ref = np.array([1.0, 26.7, 26.7**2, 60.0, 60.0**2, 26.7 * 60.0])
    wr_true[0] += 1.0 - float(xd_ref @ wr_true)
    res_deh = fit_deh_wr_ef_map(t, rh, wr_norm=Xd @ wr_true, ridge_lambda=0.0)
    assert res_deh.rmse < 1e-8
    assert float(xd_ref @ np.array(res_deh.apply["deh"]["wr_map_coef"])) == pytest.approx(1.0, abs=1e-9)


def test_fit_plf_standby_and_eval_and_split():
    plr = np.concatenate([np.zeros(20), np.linspace(0.1, 0.95, 60)])
    cd_true, stby_true, p_full = 0.15, 8.0, 1000.0
    plf = np.maximum(0.7, 1.0 - cd_true * (1.0 - plr))
    p = np.where(plr <= 0.01, stby_true, p_full * (plr / plf) + (1.0 - plr) * stby_true)
    res = fit_plf_standby(plr, p, p_full)
    assert res.extras["standby_w"] == pytest.approx(stby_true, abs=1e-6)
    assert res.extras["plf_cd"] == pytest.approx(cd_true, abs=0.01)

    ev = evaluate_timeseries_fit(p, p + 10.0, features={"plr": plr})
    assert ev["mbe"] == pytest.approx(10.0)
    assert ev["rmse"] == pytest.approx(10.0)
    assert ev["cv_rmse_pct"] < 30.0

    tr, te = temporal_block_split(100, 0.7)
    assert len(tr) == 70 and len(te) == 30
    assert int(tr[-1]) + 1 == int(te[0])
