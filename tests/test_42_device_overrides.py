"""C2 device-plane runtime overrides: contract tests (zero-drift proof).

Four devices gained optional runtime override inputs (all default None, the
legacy bit-for-bit path):

* ``LEDDevice.step(hour, dim=None)`` — dimming fraction, clamped to [0, 1].
* ``HVACDevice.step(..., m_override=None)`` — replaces the CompressorState
  modulation output m (clamped to [0, 1]); the hysteresis / min_on / min_off
  state machine still runs first.
* ``DEHDevice.step(..., m_override=None)`` — same semantics on the stock
  (vfd / on_off) paths where ``S_DH = m``.
* ``Envelope.mechanical_ventilation(..., flow_override_m3h=None)`` — fresh-air
  flow, clamped to [0, design flow]; a disabled ERV still returns zeros.

Plus two lazy SetpointConfig contract fields (``T_heat`` / ``RH_dark``),
whose engine_loop wiring lands in C2b.  Every override is asserted three
ways: effective value, clamping, and None == legacy call (exact equality).
"""

import pytest

from vfed.design.project import HARD_LIMITS, PARAM_PATH_MAP, DEHConfig, DesignProject, HVACConfig
from vfed.devices.dehumidifier import DEHDevice
from vfed.devices.hvac import HVACDevice
from vfed.devices.led import LEDDevice
from vfed.physics.envelope import Envelope
from vfed.physics.psychrometrics import latent_heat_vaporization


# ── LED dimming override ──────────────────────────────────────────────


def led() -> LEDDevice:
    return LEDDevice(power_w=480.0, auto_deduce=False, heat_fraction=0.8)


def test_led_dim_override_scales_outputs():
    dev = led()
    q, p = dev.step(10, dim=0.5)  # hour 10 sits inside the 6-22 photoperiod
    assert q == pytest.approx(0.8 * 480.0 * 0.5)
    assert p == pytest.approx(480.0 * 0.5)


def test_led_dim_override_clamped():
    dev = led()
    assert dev.step(10, dim=1.7) == dev.step(10, dim=1.0)
    assert dev.step(10, dim=-0.3) == (0.0, 0.0)
    assert dev.step(10, dim=0.0) == (0.0, 0.0)


def test_led_dim_none_equals_legacy_call():
    legacy, with_none = led(), led()
    assert with_none.step(10, dim=None) == legacy.step(10)


def test_led_dark_hour_override_stays_zero():
    dev = led()
    assert dev.step(3, dim=1.0) == (0.0, 0.0)  # hour 3 is outside 6-22


# ── HVAC modulation override ──────────────────────────────────────────


def hvac() -> HVACDevice:
    return HVACDevice()


def test_hvac_m_override_replaces_mod():
    base_dev, half_dev = hvac(), hvac()
    for d in (base_dev, half_dev):
        # Warm the state machine ON: at dt=60 s two lead-in steps clear the
        # min_off timer before the modulation output goes positive.
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    base = base_dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    assert base["mode"] == "cool" and base["mod"] > 0.0  # baseline sanity
    half = half_dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.5)
    assert half["mod"] == 0.5
    assert half["is_on"] is True
    assert half["P_elec_W"] < base["P_elec_W"]  # part load draws less power


def test_hvac_m_override_clamped():
    hi = hvac().step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.9)
    assert hi["mod"] == 1.0
    lo = hvac().step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=-0.4)
    assert lo["mod"] == 0.0
    assert lo["is_on"] is False
    assert lo["P_elec_W"] == 0.0


def test_hvac_m_override_none_equals_legacy_call():
    legacy = hvac().step(30.0, 65.0, 35.0, T_setpoint=22.0)
    with_none = hvac().step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=None)
    assert with_none == legacy


# ── DEH modulation override (stock path) ──────────────────────────────


def deh() -> DEHDevice:
    return DEHDevice(control="on_off", P_ref_w=2000.0, smer=2.0)


def test_deh_m_override_replaces_mod():
    half_dev, full_dev = deh(), deh()
    for d in (half_dev, full_dev):
        # Two lead-in steps clear the min_off timer (same as the HVAC test).
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    half = half_dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=0.5)
    assert half["mod"] == 0.5
    assert half["S_DH"] == 0.5  # stock path: S_DH follows the override
    full = full_dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    assert full["mod"] == 1.0  # on_off control: saturated baseline
    assert half["P_elec_W"] < full["P_elec_W"]


def test_deh_m_override_clamped():
    hi = deh().step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=2.5)
    assert hi["mod"] == 1.0
    lo = deh().step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=-1.0)
    assert lo["mod"] == 0.0
    assert lo["is_on"] is False
    assert lo["P_elec_W"] == 0.0


def test_deh_m_override_none_equals_legacy_call():
    legacy = deh().step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    with_none = deh().step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=None)
    assert with_none == legacy


# ── Envelope ERV flow override ────────────────────────────────────────


def erv_env() -> Envelope:
    return Envelope(
        erv_enabled=True,
        erv_flow_m3h=500.0,
        erv_sensible_eff=0.7,
        erv_latent_eff=0.0,
    )


def test_erv_flow_override_scales_terms():
    env = erv_env()
    base = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010)
    half = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010, flow_override_m3h=250.0)
    for b, h in zip(base, half):
        assert h == pytest.approx(b * 0.5)


def test_erv_flow_override_clamped():
    env = erv_env()
    design = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010)
    above = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010, flow_override_m3h=9999.0)
    assert above == design  # cannot exceed the design flow
    closed = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010, flow_override_m3h=-5.0)
    assert closed == (0.0, 0.0, 0.0, 0.0, 0.0)  # dampers fully closed


def test_erv_flow_override_none_equals_legacy_call():
    env = erv_env()
    legacy = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010)
    with_none = env.mechanical_ventilation(-7.0, 22.0, 0.002, 0.010, flow_override_m3h=None)
    assert with_none == legacy


def test_erv_disabled_stays_zero_despite_override():
    off = Envelope()  # default: ERV hardware disabled
    r = off.mechanical_ventilation(35.0, 22.0, 0.02, 0.012, flow_override_m3h=300.0)
    assert r == (0.0, 0.0, 0.0, 0.0, 0.0)


# ── SetpointConfig lazy contract fields (T_heat / RH_dark) ────────────


def test_T_heat_RH_dark_roundtrip_emitted_when_set():
    p = DesignProject.from_dict({"setpoints": {"T_heat": 18.0, "RH_dark": 60.0}})
    assert p.setpoints.T_heat == 18.0
    assert p.setpoints.RH_dark == 60.0
    d = p.to_dict()
    assert d["setpoints"]["T_heat"] == 18.0
    assert d["setpoints"]["RH_dark"] == 60.0
    p2 = DesignProject.from_dict(d)
    assert p2.setpoints.T_heat == 18.0
    assert p2.setpoints.RH_dark == 60.0


def test_T_heat_RH_dark_default_none_and_omitted():
    p = DesignProject.from_dict({})
    assert p.setpoints.T_heat is None
    assert p.setpoints.RH_dark is None
    d = p.to_dict()
    assert "T_heat" not in d["setpoints"]
    assert "RH_dark" not in d["setpoints"]
    p2 = DesignProject.from_dict(d)  # lossless without the sentinels
    assert p2.setpoints.T_heat is None
    assert p2.setpoints.RH_dark is None


def test_T_heat_RH_dark_null_sentinel_means_inherit():
    p = DesignProject.from_dict({"setpoints": {"T_heat": None, "RH_dark": None}})
    assert p.setpoints.T_heat is None
    assert p.setpoints.RH_dark is None


@pytest.mark.parametrize("field,bad", [("T_heat", 35.0), ("T_heat", 5.0), ("RH_dark", 95.0), ("RH_dark", 20.0)])
def test_T_heat_RH_dark_hard_limits_reject_out_of_band(field, bad):
    with pytest.raises(ValueError) as ei:
        DesignProject.from_dict({"setpoints": {field: bad}})
    assert f"setpoints.{field}" in str(ei.value)
    assert "hard limit" in str(ei.value)


def test_T_heat_RH_dark_band_edges_accepted():
    lo_t, hi_t = HARD_LIMITS["T_heat"]
    lo_r, hi_r = HARD_LIMITS["RH_dark"]
    for v in (lo_t, hi_t):
        assert DesignProject.from_dict({"setpoints": {"T_heat": v}}).setpoints.T_heat == v
    for v in (lo_r, hi_r):
        assert DesignProject.from_dict({"setpoints": {"RH_dark": v}}).setpoints.RH_dark == v


def test_T_heat_RH_dark_registered_in_tables():
    # Sweep coverage requires both the band and the YAML path mapping.
    assert PARAM_PATH_MAP["T_heat"] == ("setpoints", "T_heat")
    assert PARAM_PATH_MAP["RH_dark"] == ("setpoints", "RH_dark")
    assert set(PARAM_PATH_MAP) | {"pv_area", "battery"} >= {"T_heat", "RH_dark"}
    assert set(HARD_LIMITS) >= {"T_heat", "RH_dark"}


# ── F1 fan-airflow (decoupled flow_fraction_override) ─────────────────
#
# HVACDevice/DEHDevice gained ``flow_fraction_override`` plus the
# ``flow_m3h`` / ``fan_power_law`` constructor contract.  Three regimes:
# legacy (design flow None -> constant fan, override rejected), bound
# default (f = m while the compressor runs), and decoupled override
# (f clamped [0, 1], independent of the compressor — including the
# fan-only circulation mode).


def hvac_fan(flow: float = 800.0, law: str = "linear", fan_w: float = 100.0, poly=None) -> HVACDevice:
    return HVACDevice(fan_power_w=fan_w, flow_m3h=flow, fan_power_law=law, fan_power_poly=poly)


def test_hvac_flow_override_requires_design_flow():
    with pytest.raises(ValueError, match="hvac_flow_m3h"):
        hvac().step(30.0, 65.0, 35.0, T_setpoint=22.0, flow_fraction_override=0.5)


def test_hvac_flow_law_linear_and_cube():
    lin = hvac_fan(law="linear")
    cub = hvac_fan(law="cube")
    for d in (lin, cub):
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)  # lead-in clears min_off
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    rl = lin.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.5)
    rc = cub.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.5)
    # decoupled: compressor pinned at m = 1, fan at half flow
    assert rl["mod"] == 1.0 and rc["mod"] == 1.0
    assert rl["flow_fraction"] == 0.5 and rc["flow_fraction"] == 0.5
    assert rl["fan_w"] == pytest.approx(100.0 * 0.5)
    assert rc["fan_w"] == pytest.approx(100.0 * 0.125)


def test_hvac_flow_bound_default_follows_compressor():
    dev = hvac_fan()
    dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    r = dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.5)
    assert r["flow_fraction"] == 0.5
    assert r["fan_w"] == pytest.approx(100.0 * 0.5)


def test_hvac_flow_override_clamped():
    dev = hvac_fan()
    dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    hi = dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=1.9)
    assert hi["flow_fraction"] == 1.0
    lo = dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=-0.3)
    assert lo["flow_fraction"] == 0.0
    assert lo["fan_w"] == 0.0


def test_hvac_fan_only_mode():
    dev = hvac_fan()
    # Cool room, no heating demand: compressor idles from a fresh state.
    r = dev.step(20.0, 60.0, 10.0, T_setpoint=22.0, flow_fraction_override=0.6)
    assert r["is_on"] is False
    assert r["flow_fraction"] == 0.6
    assert r["fan_w"] == pytest.approx(100.0 * 0.6)
    assert r["P_elec_W"] == pytest.approx(100.0 * 0.6)  # fan power is metered directly
    assert r["M_hvac_kgs"] == 0.0  # no latent action


def test_hvac_fan_contract_fail_fast():
    with pytest.raises(ValueError, match="fan_power_law"):
        HVACDevice(fan_power_law="quadratic")
    with pytest.raises(ValueError, match="flow_m3h"):
        HVACDevice(flow_m3h=-5.0)


def deh_fan(flow: float = 400.0, law: str = "linear", fan_w: float = 50.0, poly=None) -> DEHDevice:
    return DEHDevice(
        control="on_off", P_ref_w=2000.0, smer=2.0, fan_power_w=fan_w,
        flow_m3h=flow, fan_power_law=law, fan_power_poly=poly,
    )


def test_deh_flow_override_requires_design_flow():
    with pytest.raises(ValueError, match="deh_flow_m3h"):
        deh().step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=0.5)


def test_deh_fan_law_bound_default_and_override():
    dev = deh_fan()
    dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)  # lead-in clears min_off
    dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    r = dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    assert r["mod"] == 1.0  # on_off control saturates
    assert r["flow_fraction"] == 1.0  # bound default: f follows the compressor
    assert r["fan_w"] == pytest.approx(50.0)
    r2 = dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=0.4)
    assert r2["fan_w"] == pytest.approx(50.0 * 0.4)  # decoupled fan, compressor untouched
    assert r2["S_DH"] == 1.0


def test_deh_fan_only_mode():
    dev = deh_fan()
    # RH below setpoint: compressor off; the commanded fan still circulates.
    r = dev.step(25.0, 50.0, 0.008, deh_setpoint=60.0, flow_fraction_override=0.6)
    assert r["is_on"] is False
    assert r["S_DH"] == 0.0
    assert r["P_elec_W"] == pytest.approx(50.0 * 0.6)
    assert r["M_deh_kgs"] == 0.0


def test_deh_fan_contract_fail_fast():
    with pytest.raises(ValueError, match="fan_power_law"):
        DEHDevice(fan_power_law="sqrt")
    with pytest.raises(ValueError, match="flow_m3h"):
        DEHDevice(flow_m3h=0.0)


def test_fan_airflow_config_roundtrip_and_defaults():
    p = DesignProject.from_dict(
        {"hvac": {"hvac_flow_m3h": 800.0, "fan_power_law": "cube"},
         "deh": {"deh_flow_m3h": 400.0}}
    )
    assert p.hvac.hvac_flow_m3h == 800.0
    assert p.hvac.fan_power_law == "cube"
    assert p.deh.deh_flow_m3h == 400.0
    assert p.deh.fan_power_law == "linear"  # law default
    bare = DesignProject.from_dict({})
    assert bare.hvac.hvac_flow_m3h is None  # legacy constant-fan default
    assert bare.deh.deh_flow_m3h is None


@pytest.mark.parametrize("section,field,bad", [
    ("hvac", "hvac_flow_m3h", 0.0),
    ("hvac", "hvac_flow_m3h", -5.0),
    ("hvac", "fan_power_law", "quadratic"),
    ("deh", "deh_flow_m3h", 0.0),
    ("deh", "fan_power_law", "sqrt"),
])
def test_fan_airflow_config_fail_fast(section, field, bad):
    with pytest.raises(ValueError):
        DesignProject.from_dict({section: {field: bad}})


# ── F2: flow-coupled SHR / condensate transport / DEH wr factor ───────

from vfed.devices.hvac import COPModel  # noqa: E402
from vfed.physics.psychrometrics import (  # noqa: E402
    latent_heat_vaporization,
    moist_air_density,
    temp_rh_to_ah,
)
from vfed.physics.shr import DynamicSHR  # noqa: E402


def test_moist_air_density_value():
    # ASHRAE Fundamentals Ch.1 moist-air EOS at 25 degC, W = 0.01 kg/kg.
    assert moist_air_density(25.0, 0.01) == pytest.approx(1.1768, rel=1e-3)


def test_shr_bf_parameter_identity_and_direction():
    shr = DynamicSHR()
    plain = shr.calc_shr(26.0, 70.0, 13.0)
    assert shr.calc_shr(26.0, 70.0, 13.0, bf=None) == plain  # bf=None bit-identical
    low_bf = shr.calc_shr(26.0, 70.0, 13.0, bf=0.15 ** 2)  # BF(f=0.5) = BF^(1/f)
    assert low_bf >= plain  # less bypass -> warmer ADP -> dW falls -> SHR drifts up


def test_condensate_transport_chain():
    shr = DynamicSHR()
    dW, W_ret = shr.condensate_transport(26.0, 70.0, 13.0)
    assert W_ret == pytest.approx(temp_rh_to_ah(26.0, 70.0))
    assert dW > 0.0
    # Supply warmer than return: no transport at all.
    assert shr.condensate_transport(20.0, 50.0, 25.0)[0] == 0.0
    # Dry return air: ADP sits above the dew point, nothing condenses.
    assert shr.condensate_transport(26.0, 10.0, 13.0)[0] == 0.0


def _hvac_f2(**kw) -> HVACDevice:
    kw.setdefault("shr_mode", "fallback")
    return HVACDevice(cop=COPModel(mode="constant", value=4.0), **kw)


def test_hvac_f1_identity_when_demand_bound():
    # Generous explicit condensate cap: both sides are demand-bound, so the
    # only flow-dependent pieces left (bf_eff at f=1, fan law at f=1) are
    # exact identity branches.
    kw = dict(coil_condense_max_kgs=0.05)
    legacy, full = _hvac_f2(**kw), _hvac_f2(**kw, flow_m3h=3000.0)
    args = (26.0, 70.0, 35.0)
    for d in (legacy, full):
        d.step(*args, T_setpoint=22.0, m_override=1.0)
        d.step(*args, T_setpoint=22.0, m_override=1.0)
    a = legacy.step(*args, T_setpoint=22.0, m_override=1.0)
    b = full.step(*args, T_setpoint=22.0, m_override=1.0, flow_fraction_override=1.0)
    assert b["SHR"] == a["SHR"]  # bf_eff branch is skipped at f = 1
    assert b["Q_HVAC_W"] == a["Q_HVAC_W"]
    assert b["P_elec_W"] == a["P_elec_W"]  # linear fan law at f = 1: 70 * 1.0
    assert b["M_hvac_kgs"] == a["M_hvac_kgs"]


def test_hvac_transport_bound_at_low_flow():
    hi, lo = _hvac_f2(flow_m3h=800.0), _hvac_f2(flow_m3h=800.0)
    args = (26.0, 70.0, 35.0)
    for d in (hi, lo):
        d.step(*args, T_setpoint=22.0, m_override=1.0)
        d.step(*args, T_setpoint=22.0, m_override=1.0)
    r_hi = hi.step(*args, T_setpoint=22.0, m_override=1.0, flow_fraction_override=1.0)
    r_lo = lo.step(*args, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.25)
    # Quarter flow: the transport cap collapses far below the energy demand.
    assert r_lo["M_hvac_kgs"] < r_hi["M_hvac_kgs"]


def test_hvac_half_flow_expected_min_formula():
    # Zero lags: Q_HVAC_W / M_hvac_kgs are the instantaneous targets, so the
    # returned floats reconstruct the exact min(demand, transport) chain.
    dev = _hvac_f2(flow_m3h=800.0, tau_q=0.0, tau_m=0.0)
    args = (26.0, 70.0, 35.0)
    dev.step(*args, T_setpoint=22.0, m_override=1.0)
    dev.step(*args, T_setpoint=22.0, m_override=1.0)
    r = dev.step(*args, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.5)
    shr = DynamicSHR()
    bf_eff = shr.BF ** 2.0  # f_proc = 0.5 -> BF^(1/f)
    T_supply = 22.0 - shr.t_coil_drop
    # Reconstruct the energy demand from returned floats (exact same chain).
    Q_total = (-r["Q_HVAC_W"] + r["fan_w"]) / r["SHR"]
    demand = (1.0 - r["SHR"]) * Q_total / (latent_heat_vaporization(T_supply) * 1000.0)
    # Transport cap via the public physics APIs.
    dW, W_ret = shr.condensate_transport(26.0, 70.0, T_supply, bf=bf_eff)
    rho = moist_air_density(26.0, W_ret, shr.P_atm)
    m_da = rho / (1.0 + W_ret) * (800.0 * 0.5 / 3600.0)
    cap = m_da * dW
    assert r["M_hvac_kgs"] > 0.0
    assert r["M_hvac_kgs"] == pytest.approx(min(demand, cap), rel=1e-9, abs=1e-15)


def test_deh_wr_flow_factor():
    # Zero lags: M_deh_kgs is the instantaneous wr-scaled removal, so the
    # half-flow run is exactly wr times the full-flow run.
    def deh_fan_fast() -> DEHDevice:
        return DEHDevice(
            control="on_off", P_ref_w=2000.0, smer=2.0, fan_power_w=50.0,
            flow_m3h=400.0, tau_q=1e-9, tau_m=1e-9,  # exp(-dt/tau) underflows: instant
        )

    a, b = deh_fan_fast(), deh_fan_fast()
    for d in (a, b):
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    ra = a.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=0.5)
    rb = b.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=1.0)
    wr = 0.5 * (1.0 - 0.15 ** 2) / (1.0 - 0.15)  # f*(1-BF^(1/f))/(1-BF) at f=0.5
    assert ra["M_deh_kgs"] == pytest.approx(rb["M_deh_kgs"] * wr, rel=1e-12)
    assert ra["P_elec_W"] == pytest.approx(rb["P_elec_W"] - 50.0 * 0.5)


def test_deh_f1_identity_flow_vs_bound_default():
    a, b = deh_fan(), deh_fan()
    for d in (a, b):
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    ra = a.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=1.0)
    rb = b.step(25.0, 80.0, 0.012, deh_setpoint=60.0)  # bound default f = mod = 1
    assert ra["M_deh_kgs"] == rb["M_deh_kgs"]  # wr factor is exactly 1 at f = 1
    assert ra["P_elec_W"] == rb["P_elec_W"]  # fan law at f = 1: 50 * 1.0


def test_deh_legacy_m_identity_with_f1_flow():
    leg, fan_dev = deh(), deh_fan()  # no design flow vs design flow at f = 1
    for d in (leg, fan_dev):
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        d.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    rl = leg.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    rf = fan_dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=1.0)
    assert rf["M_deh_kgs"] == rl["M_deh_kgs"]  # moisture chain independent of fan_w


# ── A1: fan_power_law="poly" (E+ Fan:VariableVolume-style user curve) ──

_E_PLUS_STYLE = (0.05, 0.55, 0.35, 0.05)  # sums to 1.0; poly(0.5) = 0.41875


def test_hvac_fan_poly_identity_and_eplus_curve():
    ident = hvac_fan(law="poly", poly=(0.0, 1.0))  # identity == linear
    eplus = hvac_fan(law="poly", poly=_E_PLUS_STYLE)
    for d in (ident, eplus):
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)  # lead-in clears min_off
        d.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    ri = ident.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.5)
    re_ = eplus.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0, flow_fraction_override=0.5)
    assert ri["mod"] == 1.0 and ri["flow_fraction"] == 0.5
    assert ri["fan_w"] == pytest.approx(100.0 * 0.5)  # identity curve == linear law
    assert re_["fan_w"] == pytest.approx(100.0 * 0.41875)


def test_hvac_fan_poly_negative_fit_clamped_to_zero():
    # sum = 1.0 but the curve dips negative at very low flow; clamp to 0 W.
    dev = hvac_fan(law="poly", poly=(-0.1, 1.1))
    r = dev.step(20.0, 60.0, 10.0, T_setpoint=22.0, flow_fraction_override=0.05)
    assert r["fan_w"] == 0.0
    assert r["flow_fraction"] == 0.05


def test_hvac_fan_poly_contract_fail_fast():
    with pytest.raises(ValueError, match="fan_power_poly"):
        HVACDevice(flow_m3h=800.0, fan_power_law="poly")  # curve required
    with pytest.raises(ValueError, match="only consumed"):
        HVACDevice(flow_m3h=800.0, fan_power_poly=(0.0, 1.0))  # law stays linear
    with pytest.raises(ValueError, match="full flow"):
        HVACDevice(flow_m3h=800.0, fan_power_law="poly", fan_power_poly=(0.5,))  # poly(1) = 0.5


def test_deh_fan_poly_law():
    dev = deh_fan(law="poly", poly=_E_PLUS_STYLE)
    dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)  # lead-in clears min_off
    dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
    r = dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0, flow_fraction_override=0.5)
    assert r["fan_w"] == pytest.approx(50.0 * 0.41875)


def test_fan_poly_config_contract_roundtrip():
    # Legal poly config constructs and normalises list input to a tuple.
    cfg = HVACConfig(hvac_flow_m3h=800.0, fan_power_law="poly", fan_power_poly=[0.05, 0.55, 0.35, 0.05])
    assert cfg.fan_power_poly == (0.05, 0.55, 0.35, 0.05)
    dcfg = DEHConfig(deh_flow_m3h=400.0, fan_power_law="poly", fan_power_poly=[0.0, 1.0])
    assert dcfg.fan_power_poly == (0.0, 1.0)
    # YAML roundtrip: from_dict flows the keys into the dataclasses.
    proj = DesignProject.from_dict(
        {"hvac": {"hvac_flow_m3h": 800.0, "fan_power_law": "poly",
                  "fan_power_poly": [0.05, 0.55, 0.35, 0.05]}}
    )
    assert proj.hvac.fan_power_law == "poly"
    assert proj.hvac.fan_power_poly == (0.05, 0.55, 0.35, 0.05)


def test_fan_poly_config_contract_fail_fast():
    with pytest.raises(ValueError, match="fan_power_poly"):
        HVACConfig(hvac_flow_m3h=800.0, fan_power_law="poly")
    with pytest.raises(ValueError, match="only consumed"):
        HVACConfig(hvac_flow_m3h=800.0, fan_power_poly=(0.0, 1.0))
    with pytest.raises(ValueError, match="full flow"):
        HVACConfig(hvac_flow_m3h=800.0, fan_power_law="poly", fan_power_poly=(0.4, 0.4))
    with pytest.raises(ValueError, match="fan_power_poly"):
        DEHConfig(deh_flow_m3h=400.0, fan_power_law="poly")


# ── B2 evaporator-film re-evaporation (off by default; zero drift) ────


def _hvac_evap_steps(dev, n, m=1.0):
    # Warm the state machine ON, then run n deterministic modulation steps.
    dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
    r = None
    for _ in range(n):
        r = dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=m)
    return r


def test_evap_off_is_zero_drift_twin():
    # Default device vs explicit "off": identical outputs, zero evaporation.
    plain = HVACDevice()
    off = HVACDevice(evaporation="off", evap_rate_kgs=1e-4, evap_film_fraction=0.5)
    for _ in range(2):
        a = plain.step(30.0, 65.0, 35.0, T_setpoint=22.0)
        b = off.step(30.0, 65.0, 35.0, T_setpoint=22.0)
        assert a["Q_HVAC_W"] == b["Q_HVAC_W"]
        assert a["M_hvac_kgs"] == b["M_hvac_kgs"]
    assert b["evap_kgs"] == 0.0 and b["film_kg"] == 0.0


def test_evap_hvac_constant_accumulate_then_evaporate():
    # Twin differential: the off-twin runs in lockstep; after shutdown the
    # evaporation twin must differ by exactly the evaporated moisture and its
    # latent heat drawn from the room air.
    on = HVACDevice(evaporation="constant", evap_rate_kgs=1e-4, evap_film_fraction=0.5)
    off = HVACDevice()
    for dev in (on, off):
        dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
        dev.step(30.0, 65.0, 35.0, T_setpoint=22.0)
        for _ in range(3):  # accumulate film (rate-bound afterwards)
            dev.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=1.0)
    assert on._film_kg > 0.0
    r_on = on.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.0)
    r_off = off.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.0)
    assert r_on["evap_kgs"] == pytest.approx(1e-4)  # rate-bound (film is large)
    assert r_on["M_hvac_kgs"] == pytest.approx(r_off["M_hvac_kgs"] - r_on["evap_kgs"])
    lv = latent_heat_vaporization(30.0) * 1000.0
    assert r_on["Q_HVAC_W"] == pytest.approx(r_off["Q_HVAC_W"] - r_on["evap_kgs"] * lv)


def test_evap_hvac_film_depletes_to_zero():
    # Huge rate => film-bound evaporation drains the film in one step exactly,
    # after which the device returns to the pure lag tail (off-twin values).
    on = HVACDevice(evaporation="constant", evap_rate_kgs=1.0, evap_film_fraction=0.5)
    r = _hvac_evap_steps(on, n=1, m=1.0)
    film_before = r["film_kg"]
    assert film_before > 0.0
    r = on.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.0)
    assert r["evap_kgs"] == pytest.approx(film_before / 60.0)
    assert r["film_kg"] == 0.0  # exact drain: film -= (film/dt)*dt
    r = on.step(30.0, 65.0, 35.0, T_setpoint=22.0, m_override=0.0)
    assert r["evap_kgs"] == 0.0  # empty film: pure lag tail again


def test_evap_deh_constant_and_depletion():
    # Instant lags (tau=1e-9): rate-bound shutdown removes exactly evap_kgs
    # from M and evap_kgs*L_v from Q; a huge-rate twin drains in one step.
    def make(rate):
        return DEHDevice(
            control="on_off", P_ref_w=2000.0, smer=2.0, tau_q=1e-9, tau_m=1e-9,
            evaporation="constant", evap_rate_kgs=rate, evap_film_fraction=0.4,
        )

    def lead(dev, n=2):
        for _ in range(3):  # clear min_off
            dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0)
        for _ in range(n):
            dev.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=1.0)

    on = make(5e-5)
    off = DEHDevice(  # identical twin minus evaporation (instant lags too)
        control="on_off", P_ref_w=2000.0, smer=2.0, tau_q=1e-9, tau_m=1e-9
    )
    for dev in (on, off):
        lead(dev)
    assert on._film_kg > 0.0
    r_on = on.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=0.0)
    r_off = off.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=0.0)
    assert r_on["evap_kgs"] == pytest.approx(5e-5)
    assert r_on["M_deh_kgs"] == pytest.approx(r_off["M_deh_kgs"] - 5e-5)
    lv = latent_heat_vaporization(25.0) * 1000.0
    assert r_on["Q_DH_W"] == pytest.approx(r_off["Q_DH_W"] - 5e-5 * lv)

    drain = make(1.0)  # huge rate: film-bound single-step drain
    lead(drain, n=1)
    film_before = drain._film_kg
    r = drain.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=0.0)
    assert r["evap_kgs"] == pytest.approx(film_before / 60.0)
    assert r["film_kg"] == 0.0
    r = drain.step(25.0, 80.0, 0.012, deh_setpoint=60.0, m_override=0.0)
    assert r["evap_kgs"] == 0.0


def test_evap_contract_fail_fast():
    # Config layer (hvac + deh mirrors) and device layer agree.
    with pytest.raises(ValueError, match="hvac.evaporation"):
        HVACConfig(evaporation="weird")
    with pytest.raises(ValueError, match="evap_rate_kgs"):
        HVACConfig(evaporation="constant")
    with pytest.raises(ValueError, match="evap_film_fraction"):
        HVACConfig(evaporation="constant", evap_rate_kgs=1e-4)
    with pytest.raises(ValueError, match="evap_film_fraction"):
        HVACConfig(evaporation="constant", evap_rate_kgs=1e-4, evap_film_fraction=1.5)
    with pytest.raises(ValueError, match="deh.evaporation"):
        DEHConfig(evaporation="sometimes")
    with pytest.raises(ValueError, match="evap_rate_kgs"):
        DEHConfig(evaporation="constant")
    with pytest.raises(ValueError, match="evaporation"):
        HVACDevice(evaporation="constant")
    with pytest.raises(ValueError, match="evap_film_fraction"):
        DEHDevice(evaporation="constant", evap_rate_kgs=1e-4, evap_film_fraction=0.0)


def test_evap_config_roundtrip():
    proj = DesignProject.from_dict(
        {
            "hvac": {"evaporation": "constant", "evap_rate_kgs": 1e-4, "evap_film_fraction": 0.5},
            "deh": {"evaporation": "constant", "evap_rate_kgs": 5e-5, "evap_film_fraction": 0.4},
        }
    )
    assert proj.hvac.evaporation == "constant"
    assert proj.hvac.evap_rate_kgs == pytest.approx(1e-4)
    assert proj.hvac.evap_film_fraction == pytest.approx(0.5)
    assert proj.deh.evap_rate_kgs == pytest.approx(5e-5)
    assert proj.deh.evap_film_fraction == pytest.approx(0.4)
