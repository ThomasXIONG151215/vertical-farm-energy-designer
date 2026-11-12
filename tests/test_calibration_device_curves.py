"""C1: device-curve calibration -- adapter, signature, fits, curve
library, and the project-side ``curves`` overlay path.

Two-hammer pattern of the growth-side calibration tests: synthetic
round-trips (known coefficients in -> fitted coefficients recovered)
plus fail-fast negatives (missing columns, degenerate grids, invalid
overlay files).  The overlay tests prove fitted fragments walk the
SAME validation path as hand-written YAML (from_dict -> __post_init__).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import yaml

from vfed.calibration import (
    DeviceCurveData,
    analyze_device_signature,
    fit_deh_poly_e,
    fit_fan_power_poly,
    fit_setpoint_lookup,
    list_fitted_curves,
    load_curve_file,
    load_device_csv,
    save_fitted_curve,
    signature_from_data,
)
from vfed.calibration.contracts import AssessmentStatus
from vfed.calibration.curve_store import curve_filename
from vfed.design.project import DesignProject
from vfed.design.presets import preset_609
from vfed.physics.psychrometrics import temp_rh_to_ah

FAN_COEF = (0.05, 0.55, 0.35, 0.05)  # sums to 1.0
DEH_COEF = (1.0, 0.013103, 0.002662, 0.002768, 0.002078, -0.002861)


def _fan_data(frac_lo=0.3, frac_hi=1.0, n=14) -> DeviceCurveData:
    f = np.linspace(frac_lo, frac_hi, n)
    p = 100.0 * sum(c * f**k for k, c in enumerate(FAN_COEF))
    return DeviceCurveData(
        frame=pd.DataFrame({"flow": f, "power": p}), source="<synthetic>"
    )


def _deh_data(n=240, seed=7) -> DeviceCurveData:
    rng = np.random.default_rng(seed)
    t = rng.uniform(18, 28, n)
    rh = rng.uniform(45, 85, n)
    w = np.array([temp_rh_to_ah(a, b) for a, b in zip(t, rh)])
    tn, wn = (t - 22.0) / 5.0, (w - 0.012) / 0.003
    p = 2233.0 * (
        DEH_COEF[0]
        + DEH_COEF[1] * tn
        + DEH_COEF[2] * tn**2
        + DEH_COEF[3] * wn
        + DEH_COEF[4] * wn**2
        + DEH_COEF[5] * tn * wn
    )
    return DeviceCurveData(
        frame=pd.DataFrame({"t": t, "rh": rh, "w": w, "power": p}),
        source="<synthetic>",
    )


def _setpoint_data() -> DeviceCurveData:
    rows = []
    for sp, s in ((55, 0.30), (60, 0.45), (65, 0.65)):
        for _ in range(6):
            rows.append((float(sp), s))
    return DeviceCurveData(
        frame=pd.DataFrame(rows, columns=["setpoint", "s_dh"]), source="<synthetic>"
    )


# ---- fan power poly ------------------------------------------------------


def test_fan_power_poly_roundtrip():
    fit = fit_fan_power_poly(_fan_data(), device="hvac", degree=3)
    got = fit.apply["hvac"]["fan_power_poly"]
    assert fit.apply["hvac"]["fan_power_law"] == "poly"
    assert got == pytest.approx(list(FAN_COEF), abs=1e-8)
    assert fit.rmse < 1e-6
    assert fit.extras["p_ref_w"] == pytest.approx(100.0)


def test_fan_power_poly_design_flow_normalisation():
    data = _fan_data()
    m3h = data.frame.assign(flow=data.frame["flow"] * 800.0)
    a = fit_fan_power_poly(_fan_data(), device="deh", degree=3)
    b = fit_fan_power_poly(
        DeviceCurveData(frame=m3h, source="<s>"), device="deh", degree=3,
        design_flow=800.0,
    )
    assert b.apply["deh"]["fan_power_poly"] == pytest.approx(
        a.apply["deh"]["fan_power_poly"], abs=1e-8
    )


def test_fan_power_poly_flow_range_failfast():
    data = _fan_data(frac_hi=1.0)
    frame = data.frame.assign(flow=data.frame["flow"] * 1000.0)  # m3/h, no design flow
    with pytest.raises(ValueError, match="design-flow"):
        fit_fan_power_poly(DeviceCurveData(frame=frame, source="<s>"), degree=3)


def test_fan_poly_signature_degenerate_without_rated_point():
    sig = signature_from_data(_fan_data(frac_hi=0.6))
    report = analyze_device_signature(sig)
    assert report.find("hvac_fan_power_poly").status is AssessmentStatus.DEGENERATE


# ---- DEH poly_e surface ---------------------------------------------------


def test_deh_poly_e_roundtrip():
    fit = fit_deh_poly_e(_deh_data(), p_ref_w=2233.0)
    got = fit.apply["deh"]["poly_e"]
    assert got == pytest.approx(list(DEH_COEF), rel=1e-8, abs=1e-10)
    assert fit.apply["deh"]["P_ref_w"] == 2233.0
    assert fit.apply["deh"]["T_mean"] == 22.0
    assert fit.rmse < 1e-4


def test_deh_poly_e_requires_w_column():
    # Boundary rule: the calibration package must not import physics,
    # so the (t, rh) -> w derivation lives in the CLI composition root
    # (covered end-to-end by test_cli_calibrate_end_to_end); the fit
    # itself fails fast without a 'w' column.
    no_w = _deh_data()
    no_w.frame = no_w.frame.drop(columns=["w"])
    with pytest.raises(ValueError, match="'w' column"):
        fit_deh_poly_e(no_w, p_ref_w=2233.0)


def test_deh_poly_e_signature_degenerate_flat_t():
    data = _deh_data()
    data.frame = data.frame.assign(t=22.0)
    sig = signature_from_data(data)
    assert sig.n_distinct_t < 3
    report = analyze_device_signature(sig)
    assert report.find("deh_poly_e").status is AssessmentStatus.DEGENERATE


# ---- setpoint lookup ------------------------------------------------------


def test_setpoint_lookup_roundtrip():
    fit = fit_setpoint_lookup(_setpoint_data())
    table = fit.apply["deh"]["setpoint_modulation"]["lookup"]
    assert table == {55.0: 0.30, 60.0: 0.45, 65.0: 0.65}
    assert fit.rmse < 1e-12


def test_setpoint_lookup_requires_two_setpoints():
    frame = pd.DataFrame(
        [(55.0, 0.3)] * 6, columns=["setpoint", "s_dh"]
    )
    with pytest.raises(ValueError, match="2 distinct setpoints"):
        fit_setpoint_lookup(DeviceCurveData(frame=frame, source="<s>"))


# ---- CSV adapter -----------------------------------------------------------


def test_csv_adapter_mapping_rename_and_failfast(tmp_path):
    csv = tmp_path / "m.csv"
    pd.DataFrame(
        {"TempC": [22.0, 23.0], "Pw": [100.0, 120.0]}
    ).to_csv(csv, index=False)
    data = load_device_csv(str(csv), mapping={"t": "TempC", "power": "Pw"})
    assert list(data.frame.columns) == ["t", "power"]
    with pytest.raises(ValueError, match="not found"):
        load_device_csv(str(csv), mapping={"t": "missing_col"})
    with pytest.raises(ValueError, match="unknown mapping keys"):
        load_device_csv(str(csv), mapping={"bogus": "TempC"})
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"t": ["a", "b"]}).to_csv(bad, index=False)
    with pytest.raises(ValueError, match="non-numeric"):
        load_device_csv(str(bad))


def test_csv_adapter_resample_requires_time(tmp_path):
    csv = tmp_path / "m.csv"
    pd.DataFrame({"t": [22.0], "power": [100.0]}).to_csv(csv, index=False)
    with pytest.raises(ValueError, match="time column"):
        load_device_csv(str(csv), resample_min=5)


def test_csv_adapter_resample_block_mean(tmp_path):
    csv = tmp_path / "m.csv"
    ts = pd.date_range("2026-01-01", periods=12, freq="min")
    pd.DataFrame(
        {"time": ts.astype(str), "power": [100.0] * 6 + [200.0] * 6}
    ).to_csv(csv, index=False)
    data = load_device_csv(str(csv), resample_min=6)
    assert len(data.frame) == 2
    assert data.frame["power"].tolist() == [100.0, 200.0]


# ---- curve library ---------------------------------------------------------


def test_curve_store_save_list_and_idempotency(tmp_path):
    fit = fit_fan_power_poly(_fan_data(), device="hvac", degree=3)
    p1 = save_fitted_curve(str(tmp_path), fit, source="a.csv", command="cmd")
    p2 = save_fitted_curve(str(tmp_path), fit, source="a.csv", command="cmd")
    assert p1 == p2  # identical content -> identical auto name
    rows = list_fitted_curves(tmp_path)
    assert len(rows) == 1
    assert rows[0]["curve"] == "hvac_fan_power_poly"
    assert rows[0]["rmse"] == pytest.approx(fit.rmse, abs=1e-5)
    doc = load_curve_file(p1)
    assert doc["apply"]["hvac"]["fan_power_law"] == "poly"
    # different source -> different hash -> second file
    p3 = save_fitted_curve(str(tmp_path), fit, source="b.csv", command="cmd")
    assert p3 != p1
    assert len(list_fitted_curves(tmp_path)) == 2


def test_curve_filename_format():
    fit = fit_fan_power_poly(_fan_data(), device="hvac", degree=3)
    name = curve_filename(fit, source="a.csv")
    assert name.startswith("hvac_fan_power_poly_2")
    parts = name.removesuffix(".yaml").split("_")
    assert len(parts[-1]) == 8  # hash8


# ---- project-side overlay ---------------------------------------------------


def _write_fan_curve_file(tmp_path):
    fit = fit_fan_power_poly(_fan_data(), device="hvac", degree=3)
    return save_fitted_curve(str(tmp_path), fit, source="a.csv")


def test_curves_overlay_applies_and_validates(tmp_path):
    curve_file = _write_fan_curve_file(tmp_path)
    d = preset_609().to_dict()
    d["curves"] = [str(curve_file)]
    project = DesignProject.from_dict(d)
    assert project.hvac.fan_power_law == "poly"
    assert project.hvac.fan_power_poly == pytest.approx(list(FAN_COEF), abs=1e-8)
    assert project.curves == (str(curve_file),)


def test_curves_kwarg_equals_inline(tmp_path):
    curve_file = _write_fan_curve_file(tmp_path)
    base = preset_609().to_dict()
    a = DesignProject.from_dict({**base, "curves": [str(curve_file)]})
    b = DesignProject.from_dict(dict(base), curves=[str(curve_file)])
    assert a.hvac.fan_power_poly == b.hvac.fan_power_poly
    assert b.curves == (str(curve_file),)


def test_curves_overlay_rejects_non_curve_file(tmp_path):
    junk = tmp_path / "junk.yaml"
    junk.write_text("foo: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="apply"):
        DesignProject.from_dict({**preset_609().to_dict(), "curves": [str(junk)]})


def test_curves_overlay_runs_config_validation(tmp_path):
    # A curve file whose apply block violates the config contract
    # (fan_power_law=poly without coefficients) must be rejected by the
    # SAME __post_init__ that guards hand-written YAML.
    bad = tmp_path / "bad_curve.yaml"
    bad.write_text(
        yaml.safe_dump({"curve": "hvac_fan_power_poly", "apply": {
            "hvac": {"fan_power_law": "poly"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="fan_power_poly"):
        DesignProject.from_dict({**preset_609().to_dict(), "curves": [str(bad)]})


def test_curves_key_roundtrip_and_default_absent(tmp_path):
    assert "curves" not in preset_609().to_dict()  # zero-drift default
    curve_file = _write_fan_curve_file(tmp_path)
    project = DesignProject.from_dict(
        {**preset_609().to_dict(), "curves": [str(curve_file)]}
    )
    again = DesignProject.from_dict(project.to_dict())
    assert again.curves == (str(curve_file),)
    assert again.hvac.fan_power_law == "poly"


def test_curves_inline_validation():
    with pytest.raises(ValueError, match="curves"):
        DesignProject.from_dict({**preset_609().to_dict(), "curves": "not-a-list"})


# ---- CLI end-to-end ---------------------------------------------------------


def test_cli_calibrate_end_to_end(tmp_path, capsys):
    from vfed.cli import main

    data = _deh_data().frame.rename(
        columns={"t": "TempC", "rh": "Hum", "power": "Pnet"}
    )
    csv = tmp_path / "deh.csv"
    data.to_csv(csv, index=False)
    curves_dir = tmp_path / "lib"
    rc = main(
        [
            "calibrate",
            str(csv),
            "--curve",
            "deh_poly_e",
            "--t-col",
            "TempC",
            "--rh-col",
            "Hum",
            "--power-col",
            "Pnet",
            "--p-ref",
            "2233",
            "--curves-dir",
            str(curves_dir),
        ]
    )
    assert rc == 0
    saved = list(curves_dir.glob("deh_poly_e_*.yaml"))
    assert len(saved) == 1
    # --list sees it
    rc = main(["calibrate", "--list", "--curves-dir", str(curves_dir)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "deh_poly_e" in out
    # ...and it overlays onto a preset through from_dict
    project = DesignProject.from_dict(
        {**preset_609().to_dict(), "curves": [str(saved[0])]}
    )
    assert project.deh.poly_e == pytest.approx(list(DEH_COEF), rel=1e-6)


def test_cli_calibrate_rejects_unidentifiable(tmp_path, capsys):
    from vfed.cli import main

    csv = tmp_path / "thin.csv"
    _fan_data(frac_hi=0.5).frame.to_csv(csv, index=False)
    rc = main(
        [
            "calibrate",
            str(csv),
            "--curve",
            "hvac_fan_power_poly",
            "--curves-dir",
            str(tmp_path / "lib"),
        ]
    )
    assert rc == 1
    assert "cannot identify" in capsys.readouterr().err
