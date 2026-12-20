"""
HVAC (air conditioner) device model.

A fixed-speed AC maintains the room temperature setpoint via a hysteresis
thermostat. Cooling capacity is ``P_rated * COP(T_ext)``; the DynamicSHR model
splits capacity into sensible (heat removal) and latent (moisture removal) parts
so the air conditioner also acts as a latent sink coupled to the room mass balance.

The device exposes a step interface returning:
    Q_HVAC_W : net heat flux into the room (W, <0 cooling, >0 heating)
    M_hvac_kgs : moisture removal rate (kg/s)
    P_elec_W  : electrical power draw (W)
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, Optional

from ..physics.psychrometrics import (
    latent_heat_vaporization,
    moist_air_density,
    saturation_humidity,
    temp_rh_to_ah,
    temp_rh_to_wetbulb,
)
from ..physics.shr import DynamicSHR
from .compressor import CompressorState
from .lag import FirstOrderLag

__all__ = ["HVACDevice", "COPModel", "size_hvac"]


# P2-1 (MAJOR): real-unit bounds for the Carnot cooling COP (ASHRAE Handbook —
# HVAC Systems and Equipment; air-cooled DX cooling COP ~3-6).  The old
# 0.1 K denominator floor + flat 50 cap returned COP up to 17.5 when the
# refrigerant lift collapsed (T_ext <= T_z), ~3.5x the real 4-5 of a
# mild-weather unit.
_COP_MIN_LIFT_C = 5.0  # minimum physical compressor lift (K)
_COP_COOL_MAX = 4.5  # final cooling COP ceiling

# R34/H1a: COP soft ceiling (cop_soft_cap=True) -- replaces the flat 4.5
# ceiling, which pinned ~25% of the 609 cooling hours at the cap (B3
# conservative at mild lift, B7 optimistic on the annual weighted COP: the
# two-sided "constant-cap" distortion).  Calibration anchors:
#   * GB 21455-2019 IPLV(C) four-point weights 0.023/0.415/0.461/0.101 at
#     100/75/50/25% load (low lift = mild-weather part load, so the
#     low-lift ceiling is the IPLV 25-50% region of the curve).
#   * Knee at lift = 21 K = the A25/A27 (EN 14511-3 mild, 25 C outdoor /
#     27 C indoor) lift with the default coil approaches (8 + 15 K, T_z -
#     T_ext = 2 K).  Below the knee the ceiling is FLAT at 5.25: mid of the
#     real-fleet 5-6 mild-weather EER band (B-layer B3 evidence) and inside
#     the 5.0-5.5 acceptance band.  The DELIVERED COP at A25/A27 is the
#     un-pinned Carnot 4.87 (the B-layer already judges that in-band); the
#     5.25 ceiling itself holds the 5.0-5.5 band for lower-approach presets
#     (e.g. delta_T_cond = 12 -> Carnot 5.68 -> capped 5.25).
#   * Slope 0.16/K above the knee converges the ceiling to 3.65 at the
#     A35/A27 lift (31 K), the 3.5-4 hot-lift convergence band; at A35/A27
#     the Carnot term (3.30, B1 PASS) still binds, so the rating EER holds.
#   * Weighted check with the defaults + VFD part-load boost: the GB-weight
#     IPLV of the curve is 4.18 (tests/test_27, report in
#     user-gym/benchmarks/hvac_upgrades_report.md); the flat region is the
#     only lever that touches deep-mild hours, and its level is set so the
#     609 annual weighted COP stays inside the 3.0-4.0 band.
_COP_SOFTCAP_KNEE_K = 21.0  # lift (K) where the ceiling starts to slope
_COP_SOFTCAP_FLAT = 5.25  # mild-lift (<= knee) ceiling
_COP_SOFTCAP_SLOPE = 0.16  # 1/K; (5.25 - 3.65) / (31 - 21)


def _soft_cap_cool(lift_c: float) -> float:
    """R34/H1a lift-dependent cooling-COP ceiling (see module constants)."""
    return _COP_SOFTCAP_FLAT - _COP_SOFTCAP_SLOPE * max(lift_c - _COP_SOFTCAP_KNEE_K, 0.0)


# R34/H3: defrost constants -- DOE-2.1E / EnergyPlus Engineering Reference
# ("Frost Adjustment Factors / Defrost Operation"), the public lineage the
# model is built on.  Air-to-air heat-pump heating only.
_DEFROST_MODES = ("off", "timed", "on_demand")
_DEFROST_COIL_A = 0.82  # T_coil [C] = 0.82*T_db_o - 8.589 (outdoor coil
_DEFROST_COIL_B = 8.589  # frost-point correlation, DOE-2.1E)
_DEFROST_DW_MIN = 1e-6  # kg/kg floor of the frost-potential difference
_DEFROST_OD_K = 0.01446  # on-demand t_frac = 1/(1 + K/d_omega)
_DEFROST_OD_CAP = 0.875  # on-demand capacity  multiplier = CAP*(1 - t_frac)
_DEFROST_OD_POW = 0.954  # on-demand power     multiplier = POW*(1 - t_frac)
_DEFROST_LOAD_A = 0.01  # reverse-cycle load coefficient
_DEFROST_LOAD_TREF_C = 7.222  # C, load vanishes above this outdoor temp
_DEFROST_LOAD_QREF = 1.01667  # rated-capacity normalisation divisor

# P4-1 (BLOCKING): humidity-protection guard + physical coil condensation bound.
#   (a) Below the guard RH the coil stops condensing (SHR->1.0) — temperature-only
#       control, matching real plant-factory 'humidity blind zone' HVAC; keeps a
#       humidity-blind AC from over-dehumidifying the room below the DEH band.
#   (b) Condensate rate is capped by the coil's airflow-limited capacity
#       (~1.5 g/s per 3 kW rated electrical, real DX condensate 1-2 g/s), so a
#       capacity/SHR split can never drain the room vapour inventory in one step.
_SHR_RH_GUARD = 55.0  # % RH; below this the AC stops latent removal
_SHR_RH_GUARD_BAND = 3.0  # % RH blend width over which the guard engages
_COIL_CONDENSE_K = 5.0e-7  # kg/s condensate per W rated electrical
# (5e-7 * 3000 W = 1.5 g/s, matching the ~1.5 g/s
# per 3 kW spec above; P4-1b fix: was 5e-4 -> 1.5 kg/s)

# P2-3 (MINOR): air-source heat pump heating COP bounds and rating condition.
# Air-to-air A7/A20 rating point (7 degC outdoor / 20 degC indoor, GB 21455
# Table A.1 / ISO 5151) is the condition at which ``cop_heat`` is defined.
_HEAT_REF_OUTDOOR_C = 7.0
_HEAT_REF_INDOOR_C = 20.0
_HEAT_COP_MIN = 1.5
_HEAT_COP_MAX = 5.0

# EnergyPlus v23.1 SingleFamilyHouse_HP_Slab_Dehumidification.idf reference
# Coil:Cooling:DX:SingleSpeed biquadratic curves (x = entering indoor wet-bulb
# degC, y = outdoor dry-bulb degC), normalized at (19.44 C, 35.0 C).
_EP_CAP_FT_COOL = (
    0.766956,
    0.0107756,
    -0.0000414703,
    0.00134961,
    -0.000261144,
    0.000457488,
)
_EP_EIR_FT_COOL = (
    0.297145,
    0.0430933,
    -0.000748766,
    0.00597727,
    0.000482112,
    -0.000956448,
)
_COOL_FT_X_MIN, _COOL_FT_X_MAX = 12.77778, 23.88889
_COOL_FT_Y_MIN, _COOL_FT_Y_MAX = 21.11111, 46.11111
_COOL_FT_X_REF, _COOL_FT_Y_REF = 19.44, 35.0
_COOL_FT_MIN, _COOL_FT_MAX = 0.2, 1.5


def _eval_biquad(
    coef,
    x: float,
    y: float,
    x_ref: float = _COOL_FT_X_REF,
    y_ref: float = _COOL_FT_Y_REF,
    x_min: float = _COOL_FT_X_MIN,
    x_max: float = _COOL_FT_X_MAX,
    y_min: float = _COOL_FT_Y_MIN,
    y_max: float = _COOL_FT_Y_MAX,
) -> float:
    """Evaluate a domain-clamped DOE-2/EnergyPlus biquadratic normalized at (x_ref, y_ref)."""
    a, b, c, d, e, f = coef
    xc = min(max(x, x_min), x_max)
    yc = min(max(y, y_min), y_max)
    raw = a + b * xc + c * xc * xc + d * yc + e * yc * yc + f * xc * yc
    ref = a + b * x_ref + c * x_ref * x_ref + d * y_ref + e * y_ref * y_ref + f * x_ref * y_ref
    if ref <= 0.0:
        raise ValueError(f"biquadratic curve evaluates to <= 0 at rating point ({x_ref}, {y_ref}): {ref}")
    return max(_COOL_FT_MIN, min(_COOL_FT_MAX, raw / ref))

# Variable-speed (inverter) compressor part-load curves (second-round
# research; see scratchpad section 2.7).  COP RISES as speed drops (50% load
# -> ~1.33x, 30% -> ~1.54x) because the reduced refrigerant lift dominates
# over drive losses down to ~20% speed.  Sources: Effsys2/KTH Madani,
# Szreder & Miara 2020 (Sustainability 12:10521), Fahlen 2012 (REHVA J.).
# m = modulation coefficient (speed ratio) in [0.2, 1]; both curves are
# normalised to 1.0 at m = 1.0.
_CAP_SPEED_A, _CAP_SPEED_B, _CAP_SPEED_C = 0.167, 0.991, -0.158
_EIR_SPEED_A, _EIR_SPEED_B, _EIR_SPEED_C = 0.488, 0.553, -0.041
# Conservative flat alternative (Maxa i-290 air-to-water same-T measurements):
# part-load efficiency ~flat, slight dip at deep part load.
_EIR_FLAT_A, _EIR_FLAT_B, _EIR_FLAT_C = 1.1332, -0.410, 0.280
_SPEED_M_MIN = 0.2  # lowest continuous speed (turndown, oil-return bound)


@dataclass
class COPModel:
    """Outdoor-temperature-dependent cooling COP.

    mode:
        "carnot"   -> eta_II * COP_carnot (second-law efficiency)
        "constant" -> always ``value``
        "linear"   -> value * (1 - k*(T_ext - T_ref))
        "table"    -> piecewise-linear over ``table`` {edge_c: cop}
    """

    mode: str = "carnot"
    value: float = 4.0
    k: float = 0.02
    T_ref: float = 25.0
    table: Dict[float, float] = field(default_factory=dict)
    eta_II: float = 0.35
    delta_T_evap: float = 8.0
    delta_T_cond: float = 15.0
    cop_soft_cap: bool = False
    #   R34/H1a: true = replace the flat 4.5 cooling-COP ceiling with the
    #   lift-dependent soft ceiling ``_soft_cap_cool`` (GB 21455-2019
    #   IPLV-calibrated, see module constants).  Carnot mode only; False
    #   (default) keeps the legacy flat cap bit-for-bit.

    def __call__(self, T_ext: float, T_indoor: float = None) -> float:
        if self.mode == "carnot":
            Ti = T_indoor if T_indoor is not None else 22.0
            T_evap = Ti - self.delta_T_evap + 273.15
            T_cond = T_ext + self.delta_T_cond + 273.15
            # P2-1 (MAJOR): the old 0.1 K denominator floor + flat 50 cap on
            # cop_carnot returned up to 17.5 when T_ext <= T_z (refrigerant
            # lift collapses) — ~3.5x the real 4-5 of a mild-weather unit.
            # A physical minimum compressor lift (~5 K, real split systems
            # never run below it) replaces the denominator hack, and the 50
            # cap is dropped in favour of a ceiling on the *final* COP, which
            # keeps the model inside real-unit bounds (air-cooled DX cooling
            # COP ~3-6, ASHRAE Handbook HVAC Systems & Equipment).
            lift = max(T_cond - T_evap, _COP_MIN_LIFT_C)
            if self.cop_soft_cap:
                # R34/H1a: lift-dependent ceiling (5.25 flat below lift 21 K,
                # -0.16/K beyond) replaces the flat 4.5 pin.  The A35/A27
                # Carnot (3.30) still binds at the rating point.
                return max(0.5, min(self.eta_II * T_evap / lift, _soft_cap_cool(lift)))
            return max(0.5, min(self.eta_II * T_evap / lift, _COP_COOL_MAX))
        if self.mode == "linear":
            return max(1.0, min(10.0, self.value * (1.0 - self.k * (T_ext - self.T_ref))))
        if self.mode == "table":
            edges = sorted(self.table.keys())
            if not edges:
                return max(0.5, self.value)
            if T_ext <= edges[0]:
                return max(0.5, self.table[edges[0]])
            if T_ext >= edges[-1]:
                return max(0.5, self.table[edges[-1]])
            for i in range(len(edges) - 1):
                lo, hi = edges[i], edges[i + 1]
                if lo <= T_ext <= hi:
                    c0, c1 = self.table[lo], self.table[hi]
                    t = (T_ext - lo) / (hi - lo)
                    return max(0.5, c0 + t * (c1 - c0))
        # unknown mode / constant: floor the COP so a bad value can never flip
        # the cooling cycle into a heater (see config-side guards in project.py)
        return max(0.5, self.value)


class HVACDevice:
    """Fixed-speed AC with hysteresis thermostat + SHR-based latent removal."""

    def __init__(
        self,
        P_rated_w: float = 3000.0,
        cop: Optional[COPModel] = None,
        cop_heat: float = 3.0,
        heat_mode: str = "heat_pump",  # "heat_pump" | "resistive"
        P_rated_heat_w: Optional[float] = None,
        deadband_c: float = 1.0,
        min_on_s: float = 180.0,
        min_off_s: float = 180.0,
        fan_power_w: float = 70.0,
        shr: Optional[DynamicSHR] = None,
        tau_q: float = 90.0,
        tau_m: float = 60.0,
        shr_rh_guard: float = _SHR_RH_GUARD,
        rh_guard_band: float = _SHR_RH_GUARD_BAND,
        coil_condense_max_kgs: float = 0.0,  # 0 -> auto from P_rated (P4-1b)
        mod_band_c: float = 2.0,  # VFD proportional band (degC)
        speed_curve: str = "default",  # "default" | "flat" (conservative)
        crankcase_heat_w: float = 0.0,
        #   R34/H2: crankcase-heater power (W, typical 30-80).  Runs ONLY
        #   while the compressor is OFF (winter off-cycle protection): a
        #   constant parasitic draw counted in HVAC electricity AND as a
        #   room heat gain.  0.0 (default) = no heater, bit-identical.
        defrost: str = "off",
        #   R34/H3: heat-pump defrost model.  "off" (default) = no frost
        #   derating, bit-identical.  Active only for heat_mode="heat_pump"
        #   in heating mode with T_ext < defrost_threshold_c:
        #     "timed"     - discrete reverse-cycle events: every
        #                  defrost_interval_min of frost-condition heating,
        #                  a defrost_duration_min event stops the heat
        #                  delivery (COP x 0), draws the DOE-2.1E
        #                  reverse-cycle load from the room and burns the
        #                  rated electrical draw.  Annualised multiplier =
        #                  duration/interval.
        #     "on_demand" - DOE-2.1E continuous frost-adjustment factors
        #                  (T_coil = 0.82*T_ext - 8.589; d_omega vs the
        #                  coil frost point; capacity x 0.875*(1-t_frac),
        #                  power x 0.954*(1-t_frac), reverse-cycle load
        #                  averaged over the heating operation).
        defrost_threshold_c: float = 4.0,
        #   Outdoor temperature below which frost conditions are assumed
        #   (DOE-2.1E timed threshold; typical 4-7 C).
        defrost_interval_min: float = 90.0,  # timed cycle interval (min)
        defrost_duration_min: float = 5.0,  # timed defrost duration (min)
        flow_m3h: Optional[float] = None,  # F1: design airflow (m3/h); None = legacy constant-fan branch
        fan_power_law: str = "linear",  # F1: "linear" (EC, P ~ f), "cube" (P ~ f^3) or "poly" (user curve)
        # A1: part-load power-fraction polynomial (c0 + c1*f + c2*f^2 + ...);
        # required when fan_power_law="poly"; must evaluate to ~1.0 at f = 1.
        fan_power_poly: Optional[tuple] = None,
        # B2 evaporator-film re-evaporation (off by default; "constant" mode
        # requires both film parameters, fail-fast at construction).
        evaporation: str = "off",
        evap_rate_kgs: float = 0.0,
        evap_film_fraction: float = 0.0,
        # Wave 2 promoted defaults.
        shr_mode: str = "auto",  # "auto" | "fallback" | "enthalpy"
        power_model: str = "capacity_anchored",  # "legacy" | "capacity_anchored"
        Q_rated_cool_w: Optional[float] = None,
        cap_ft_cool: Optional[tuple] = None,
        eir_ft_cool: Optional[tuple] = None,
        cap_speed_poly: Optional[tuple] = None,
        eir_speed_poly: Optional[tuple] = None,
        standby_w: float = 0.0,
        plf_cd: float = 0.0,
        aux_heat_w: float = 0.0,
    ):
        if defrost not in _DEFROST_MODES:
            raise ValueError(f"defrost must be one of {'|'.join(_DEFROST_MODES)}, got {defrost!r}")
        if defrost != "off":
            if heat_mode != "heat_pump":
                raise ValueError(
                    f"defrost='{defrost}' models heat-pump coil frost but "
                    f"heat_mode={heat_mode!r}; set heat_mode='heat_pump' or "
                    f"defrost='off'."
                )
            if defrost_interval_min <= 0.0 or defrost_duration_min <= 0.0:
                raise ValueError(
                    f"defrost_interval_min ({defrost_interval_min}) and "
                    f"defrost_duration_min ({defrost_duration_min}) must be > 0 min."
                )
            if defrost_duration_min >= defrost_interval_min:
                raise ValueError(
                    f"defrost_duration_min ({defrost_duration_min}) must be < "
                    f"defrost_interval_min ({defrost_interval_min}) or the unit "
                    f"never leaves defrost."
                )
        self.P_rated = P_rated_w
        self.cop = cop or COPModel()
        self.cop_heat = max(0.5, cop_heat)
        self.heat_mode = heat_mode
        self.P_rated_heat = P_rated_heat_w or P_rated_w
        self.shr = shr or DynamicSHR()
        self.shr_rh_guard = shr_rh_guard
        self.rh_guard_band = max(rh_guard_band, 1e-6)
        self.m_coil_max_kgs = (
            coil_condense_max_kgs
            if coil_condense_max_kgs > 0.0
            else _COIL_CONDENSE_K * self.P_rated
        )
        # F2: remember whether the condensate cap is the auto heuristic
        # (P_rated-proportional) so the transport-limited cap can replace it
        # only when a design airflow is configured.
        self._coil_cap_auto = coil_condense_max_kgs <= 0.0
        self.mod_band_c = mod_band_c
        self.speed_curve = speed_curve
        self.crankcase_heat_w = max(0.0, crankcase_heat_w)
        self.defrost = defrost
        self.defrost_threshold_c = defrost_threshold_c
        self._defrost_interval_s = defrost_interval_min * 60.0
        self._defrost_duration_s = defrost_duration_min * 60.0
        # F1 fan-airflow (decoupled): a None design flow keeps the legacy
        # constant-fan branch (bit-identical); validation is fail-fast.
        if fan_power_law not in ("linear", "cube", "poly"):
            raise ValueError(
                f"fan_power_law must be 'linear', 'cube' or 'poly', got {fan_power_law!r}"
            )
        if flow_m3h is not None and flow_m3h <= 0.0:
            raise ValueError(f"flow_m3h must be > 0 (m3/h) when set, got {flow_m3h}")
        # A1: E+ Fan:VariableVolume-style user power curve — validate and
        # normalise to a tuple (defensive against list input).
        if fan_power_poly is not None and fan_power_law != "poly":
            raise ValueError(
                "fan_power_poly is only consumed when fan_power_law='poly'"
            )
        if fan_power_law == "poly":
            _poly = tuple(fan_power_poly or ())
            if not _poly:
                raise ValueError(
                    "fan_power_law='poly' requires fan_power_poly coefficients"
                )
            _sum = sum(_poly)  # poly(1.0)
            if not (0.95 <= _sum <= 1.05):
                raise ValueError(
                    f"fan_power_poly must evaluate to ~1.0 at full flow (got {_sum:.4f}); "
                    "fan_power_w is the design power at the design airflow"
                )
            fan_power_poly = _poly
        self.flow_design_m3h = flow_m3h
        self.fan_power_law = fan_power_law
        self.fan_power_poly = fan_power_poly
        # B2 evaporation gate (defrost-style: validate at the device layer too,
        # programmatic construction must not bypass the config contract).
        if evaporation not in ("off", "constant"):
            raise ValueError(
                f"evaporation must be 'off' or 'constant', got {evaporation!r}"
            )
        if evaporation == "constant":
            if evap_rate_kgs <= 0.0:
                raise ValueError("evaporation='constant' requires evap_rate_kgs > 0 (kg/s)")
            if not (0.0 < evap_film_fraction <= 1.0):
                raise ValueError(
                    "evap_film_fraction must be in (0, 1] when evaporation='constant'"
                )
        self.evaporation = evaporation
        self.evap_rate_kgs = evap_rate_kgs
        self.evap_film_fraction = evap_film_fraction
        self._film_kg = 0.0
        # Wave 2 mode validation & state.
        if shr_mode not in ("auto", "fallback", "enthalpy"):
            raise ValueError(
                f"shr_mode must be 'auto', 'fallback' or 'enthalpy', got {shr_mode!r}"
            )
        if shr_mode == "enthalpy" and flow_m3h is None:
            raise ValueError("shr_mode='enthalpy' requires flow_m3h (hvac.hvac_flow_m3h)")
        self._effective_shr_mode = (
            "enthalpy"
            if (shr_mode == "enthalpy" or (shr_mode == "auto" and flow_m3h is not None))
            else "fallback"
        )
        if power_model not in ("legacy", "capacity_anchored"):
            raise ValueError(
                f"power_model must be 'legacy' or 'capacity_anchored', got {power_model!r}"
            )
        if Q_rated_cool_w is not None and Q_rated_cool_w <= 0.0:
            raise ValueError(f"Q_rated_cool_w must be > 0 when set, got {Q_rated_cool_w}")
        for _cname, _cval in (("cap_ft_cool", cap_ft_cool), ("eir_ft_cool", eir_ft_cool)):
            if _cval is not None:
                _ct = tuple(_cval)
                if len(_ct) != 6:
                    raise ValueError(f"{_cname} must be a 6-tuple of biquadratic coeffs, got {len(_ct)}")
                if _cname == "cap_ft_cool":
                    cap_ft_cool = _ct
                else:
                    eir_ft_cool = _ct
        for _pname, _pval in (
            ("cap_speed_poly", cap_speed_poly),
            ("eir_speed_poly", eir_speed_poly),
        ):
            if _pval is not None:
                _pt = tuple(_pval)
                if len(_pt) != 3:
                    raise ValueError(f"{_pname} must be a 3-tuple (a, b, c), got {len(_pt)}")
                if not (0.95 <= sum(_pt) <= 1.05):
                    raise ValueError(f"{_pname} must sum to ~1.0 at m=1.0, got {sum(_pt):.4f}")
                if _pname == "cap_speed_poly":
                    cap_speed_poly = _pt
                else:
                    eir_speed_poly = _pt
        if standby_w < 0.0:
            raise ValueError(f"standby_w must be >= 0, got {standby_w}")
        if not (0.0 <= plf_cd <= 0.5):
            raise ValueError(f"plf_cd must be in [0.0, 0.5], got {plf_cd}")
        if aux_heat_w < 0.0:
            raise ValueError(f"aux_heat_w must be >= 0, got {aux_heat_w}")
        self.shr_mode = shr_mode
        self.power_model = power_model
        self.cap_ft_cool = cap_ft_cool
        self.eir_ft_cool = eir_ft_cool
        self.cap_speed_poly = cap_speed_poly
        self.eir_speed_poly = eir_speed_poly
        self.standby_w = float(standby_w)
        self.plf_cd = float(plf_cd)
        self.aux_heat_w = float(aux_heat_w)
        self._cop_rated_cool = max(0.5, self.cop(_COOL_FT_Y_REF, 27.0))
        self._q_rated_cool = (
            float(Q_rated_cool_w)
            if Q_rated_cool_w is not None
            else self.P_rated * self._cop_rated_cool
        )
        self.Q_rated_cool_w = Q_rated_cool_w
        # R34/H3 defrost state (timed event scheduler + energy metering).
        self._t_frost_run_s = 0.0  # heating seconds under the threshold
        self._defrost_remaining_s = 0.0  # >0 while inside a timed event
        self.defrost_events = 0
        self.energy_defrost_j = 0.0  # J attributed to defrost operation
        self.energy_crankcase_j = 0.0  # J of crankcase-heater draw
        self.comp = CompressorState(
            deadband=deadband_c,
            min_on_s=min_on_s,
            min_off_s=min_off_s,
            fan_power_w=fan_power_w,
            proportional_band=mod_band_c,
            m_min=_SPEED_M_MIN,
        )
        self.lag_q = FirstOrderLag(tau_rise=tau_q, tau_fall=tau_q)
        self.lag_m = FirstOrderLag(tau_rise=tau_m, tau_fall=tau_m)
        self._last_mode: str = "idle"

    def _cap_speed_mod(self, m: float) -> float:
        """Capacity modifier vs speed ratio (variable-speed compressor)."""
        m = min(max(m, _SPEED_M_MIN), 1.0)
        if self.cap_speed_poly is not None:
            a, b, c = self.cap_speed_poly
            return max(0.05, a + b * m + c * m * m)
        return _CAP_SPEED_A + _CAP_SPEED_B * m + _CAP_SPEED_C * m * m

    def _eir_speed_mod(self, m: float) -> float:
        """EIR modifier vs speed ratio.  EIR = 1/COP, so a value < 1 means
        part-load COP is BETTER than full-load (inverter units)."""
        m = min(max(m, _SPEED_M_MIN), 1.0)
        if self.eir_speed_poly is not None:
            a, b, c = self.eir_speed_poly
            return max(0.05, a + b * m + c * m * m)
        if self.speed_curve == "flat":
            return _EIR_FLAT_A + _EIR_FLAT_B * m + _EIR_FLAT_C * m * m
        return _EIR_SPEED_A + _EIR_SPEED_B * m + _EIR_SPEED_C * m * m

    def _calc_fan_power(self, f_flow: float) -> float:
        if self.fan_power_law == "cube":
            return self.comp.fan_power_w * f_flow * f_flow * f_flow
        if self.fan_power_law == "poly":
            frac = 0.0
            for _c in reversed(self.fan_power_poly):
                frac = frac * f_flow + _c
            return self.comp.fan_power_w * max(frac, 0.0)
        return self.comp.fan_power_w * f_flow

    def _eval_cooling_terms(
        self,
        T_z: float,
        RH_z: float,
        T_ext: float,
        mod: float,
        f_flow: Optional[float],
        fan_w: float,
        T_setpoint: float,
    ):
        """Pure cooling-coil evaluation shared by ``step`` and ``eval_steady``."""
        cop = self.cop(T_ext, T_z)
        cap = self._cap_speed_mod(mod)
        eir = self._eir_speed_mod(mod)
        if self.power_model == "capacity_anchored":
            t_wb_in = temp_rh_to_wetbulb(T_z, RH_z, pressure_kpa=self.shr.P_atm)
            cap_t = _eval_biquad(self.cap_ft_cool or _EP_CAP_FT_COOL, t_wb_in, T_ext)
            Q_full = self._q_rated_cool * cap_t
            Q_total = Q_full * cap
            if self.eir_ft_cool is not None:
                eir_t = _eval_biquad(self.eir_ft_cool, t_wb_in, T_ext)
                P_comp = (self._q_rated_cool / self._cop_rated_cool) * cap_t * eir_t * cap * eir
            else:
                P_comp = (Q_full / cop) * cap * eir
            cop = Q_total / max(P_comp, 1e-9)
        else:
            Q_total = self.P_rated * cop * cap
            P_comp = self.P_rated * cap * eir
        P_elec = P_comp + fan_w
        if f_flow is not None and mod > 0.0:
            f_proc = max(f_flow, _SPEED_M_MIN)
            bf_eff = self.shr.BF if f_proc >= 1.0 else self.shr.BF ** (1.0 / f_proc)
        else:
            f_proc = 1.0
            bf_eff = None
        if self._effective_shr_mode == "enthalpy":
            W_ret = temp_rh_to_ah(T_z, RH_z, pressure_kpa=self.shr.P_atm)
            rho = moist_air_density(T_z, W_ret, self.shr.P_atm)
            m_da = rho / (1.0 + W_ret) * (self.flow_design_m3h * f_proc / 3600.0)
            shr, t_adp = self.shr.calc_shr_enthalpy(T_z, RH_z, Q_total, m_da, bf=bf_eff)
            shr = self._apply_rh_guard(shr, RH_z)
            Q_lat = (1.0 - shr) * Q_total
            Q_target = -(shr * Q_total - fan_w)
            bf_use = self.shr.BF if bf_eff is None else bf_eff
            if self._coil_cap_auto:
                coil_cap = m_da * max(
                    0.0, (1.0 - bf_use) * (W_ret - saturation_humidity(t_adp, self.shr.P_atm))
                )
            else:
                coil_cap = self.m_coil_max_kgs
            M_target = min(
                Q_lat / (latent_heat_vaporization(t_adp) * 1000.0), coil_cap
            )
        else:
            shr = self.shr.calc_shr_fallback(
                T_return=T_z, RH_return=RH_z, T_setpoint=T_setpoint, bf=bf_eff
            )
            shr = self._apply_rh_guard(shr, RH_z)
            Q_lat = (1.0 - shr) * Q_total
            Q_target = -(shr * Q_total - fan_w)
            T_supply = T_setpoint - self.shr.t_coil_drop
            coil_cap = self.m_coil_max_kgs
            if f_flow is not None and self._coil_cap_auto:
                dW_tr, W_ret = self.shr.condensate_transport(T_z, RH_z, T_supply, bf=bf_eff)
                rho = moist_air_density(T_z, W_ret, self.shr.P_atm)
                m_da = rho / (1.0 + W_ret) * (self.flow_design_m3h * f_proc / 3600.0)
                coil_cap = m_da * dW_tr
            M_target = min(
                Q_lat / (latent_heat_vaporization(T_supply) * 1000.0), coil_cap
            )
        return Q_target, Q_total, M_target, P_comp, P_elec, shr, cop

    def eval_steady(
        self,
        T_z: float,
        RH_z: float,
        T_ext: float,
        mod: float = 1.0,
        mode: str = "cool",
        flow_fraction: Optional[float] = None,
        T_setpoint: Optional[float] = None,
        W_ext: Optional[float] = None,
    ) -> Dict[str, float]:
        """Stateless steady-state evaluation (never mutates device state)."""
        if mode not in ("cool", "heat", "idle"):
            raise ValueError(f"mode must be 'cool', 'heat' or 'idle', got {mode!r}")
        if flow_fraction is not None and self.flow_design_m3h is None:
            raise ValueError(
                "flow_fraction requires a configured design airflow (hvac.hvac_flow_m3h)"
            )
        mod_c = min(max(float(mod), 0.0), 1.0)
        if self.flow_design_m3h is None:
            f_flow = None
            fan_w = self.comp.fan_power_w
        else:
            f_flow = (
                min(max(float(flow_fraction), 0.0), 1.0)
                if flow_fraction is not None
                else (mod_c if (mod_c > 0.0 and mode != "idle") else 0.0)
            )
            fan_w = self._calc_fan_power(f_flow)
        t_sp = T_z if T_setpoint is None else T_setpoint
        fan_only = f_flow is not None and f_flow > 0.0 and (mod_c <= 0.0 or mode == "idle")
        if mod_c <= 0.0 or mode == "idle":
            q_off = self.crankcase_heat_w
            p_off = self.standby_w + self.crankcase_heat_w
            return {
                "Q_HVAC_W": (fan_w + q_off) if fan_only else q_off,
                "Q_total_W": 0.0,
                "M_hvac_kgs": 0.0,
                "P_comp_W": 0.0,
                "fan_w": fan_w if fan_only else 0.0,
                "P_elec_W": (fan_w + p_off) if fan_only else p_off,
                "SHR": 1.0,
                "COP": self.cop(T_ext, T_z),
                "mod": 0.0,
                "flow_fraction": f_flow,
                "aux_heat_w": 0.0,
                "mode": mode,
            }
        if mode == "cool":
            Q_target, Q_total, M_target, P_comp, P_elec, shr, cop = self._eval_cooling_terms(
                T_z, RH_z, T_ext, mod_c, f_flow, fan_w, t_sp
            )
            return {
                "Q_HVAC_W": Q_target,
                "Q_total_W": Q_total,
                "M_hvac_kgs": M_target,
                "P_comp_W": P_comp,
                "fan_w": fan_w,
                "P_elec_W": P_elec,
                "SHR": shr,
                "COP": cop,
                "mod": mod_c,
                "flow_fraction": f_flow,
                "aux_heat_w": 0.0,
                "mode": "cool",
            }
        # Heating mode (stateless; supports on_demand defrost factors without metering).
        if self.heat_mode == "heat_pump":
            cap = self._cap_speed_mod(mod_c)
            eir = self._eir_speed_mod(mod_c)
            Q_machine = self.P_rated_heat * self._cop_heat_at(T_ext, T_z) * cap
            P_comp = self.P_rated_heat * cap * eir
            if self.defrost == "on_demand" and T_ext < self.defrost_threshold_c and W_ext is not None:
                T_coil = _DEFROST_COIL_A * T_ext - _DEFROST_COIL_B
                w_sat_coil = saturation_humidity(T_coil)
                if W_ext > w_sat_coil:
                    d_omega = max(_DEFROST_DW_MIN, W_ext - w_sat_coil)
                    t_frac = 1.0 / (1.0 + _DEFROST_OD_K / d_omega)
                    cap_mult = max(0.0, _DEFROST_OD_CAP * (1.0 - t_frac))
                    pow_mult = max(0.0, _DEFROST_OD_POW * (1.0 - t_frac))
                    Q_machine = Q_machine * cap_mult - self._reverse_cycle_load_w(T_ext, t_frac)
                    P_comp = P_comp * pow_mult
            Q_target = Q_machine + fan_w
            P_elec = P_comp + fan_w
        else:
            P_comp = self.P_rated_heat * mod_c
            Q_machine = P_comp
            Q_target = P_comp + fan_w
            P_elec = P_comp + fan_w
        return {
            "Q_HVAC_W": Q_target,
            "Q_total_W": Q_machine,
            "M_hvac_kgs": 0.0,
            "P_comp_W": P_comp,
            "fan_w": fan_w,
            "P_elec_W": P_elec,
            "SHR": 1.0,
            "COP": Q_machine / max(P_comp, 1e-9),
            "mod": mod_c,
            "flow_fraction": f_flow,
            "aux_heat_w": 0.0,
            "mode": "heat",
        }

    def eval_for_load(
        self,
        Q_req_w: float,
        T_z: float,
        RH_z: float,
        T_ext: float,
        mode: str = "cool",
        flow_fraction: Optional[float] = None,
        T_setpoint: Optional[float] = None,
        W_ext: Optional[float] = None,
    ) -> Dict[str, float]:
        """Stateless load-driven evaluation matching required total capacity ``Q_req_w``."""
        if mode not in ("cool", "heat"):
            raise ValueError(f"mode must be 'cool' or 'heat', got {mode!r}")
        if Q_req_w <= 0.0:
            return {
                "Q_HVAC_W": self.crankcase_heat_w,
                "Q_total_W": 0.0,
                "M_hvac_kgs": 0.0,
                "P_comp_W": 0.0,
                "fan_w": 0.0,
                "P_elec_W": self.standby_w + self.crankcase_heat_w,
                "SHR": 1.0,
                "COP": self.cop(T_ext, T_z) if mode == "cool" else self._cop_heat_at(T_ext, T_z),
                "mod": 0.0,
                "plr": 0.0,
                "duty": 0.0,
                "flow_fraction": flow_fraction,
                "aux_heat_w": 0.0,
                "mode": mode,
            }
        full = self.eval_steady(
            T_z, RH_z, T_ext, mod=1.0, mode=mode,
            flow_fraction=flow_fraction, T_setpoint=T_setpoint, W_ext=W_ext,
        )
        q_full = full["Q_total_W"]
        if q_full <= 0.0:
            return self.eval_for_load(0.0, T_z, RH_z, T_ext, mode=mode, flow_fraction=flow_fraction)
        if Q_req_w >= q_full:
            out = dict(full)
            out["plr"] = 1.0
            out["duty"] = 1.0
            if mode == "heat" and self.aux_heat_w > 0.0:
                aux_w = min(self.aux_heat_w, Q_req_w - q_full)
                out["aux_heat_w"] = aux_w
                out["Q_HVAC_W"] += aux_w
                out["Q_total_W"] += aux_w
                out["P_elec_W"] += aux_w
            return out
        low = self.eval_steady(
            T_z, RH_z, T_ext, mod=_SPEED_M_MIN, mode=mode,
            flow_fraction=flow_fraction, T_setpoint=T_setpoint, W_ext=W_ext,
        )
        q_min = low["Q_total_W"]
        if Q_req_w >= q_min:
            lo, hi = _SPEED_M_MIN, 1.0
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                cand = self.eval_steady(
                    T_z, RH_z, T_ext, mod=mid, mode=mode,
                    flow_fraction=flow_fraction, T_setpoint=T_setpoint, W_ext=W_ext,
                )
                if cand["Q_total_W"] < Q_req_w:
                    lo = mid
                else:
                    hi = mid
                if hi - lo < 1e-5:
                    break
            out = self.eval_steady(
                T_z, RH_z, T_ext, mod=0.5 * (lo + hi), mode=mode,
                flow_fraction=flow_fraction, T_setpoint=T_setpoint, W_ext=W_ext,
            )
            out["plr"] = Q_req_w / q_full
            out["duty"] = 1.0
            return out
        # Below compressor turndown: duty-cycle at minimum speed with PLF degradation.
        duty = min(1.0, max(0.0, Q_req_w / max(q_min, 1e-9)))
        plf = max(0.7, 1.0 - self.plf_cd * (1.0 - duty))
        p_comp = low["P_comp_W"] * (duty / plf)
        fan_eff = low["fan_w"] if flow_fraction is not None else low["fan_w"] * duty
        p_off = (1.0 - duty) * (self.standby_w + self.crankcase_heat_w)
        q_off = (1.0 - duty) * self.crankcase_heat_w
        q_fan_extra = fan_eff - low["fan_w"] * duty
        return {
            "Q_HVAC_W": low["Q_HVAC_W"] * duty + q_off + q_fan_extra,
            "Q_total_W": Q_req_w,
            "M_hvac_kgs": low["M_hvac_kgs"] * duty,
            "P_comp_W": p_comp,
            "fan_w": fan_eff,
            "P_elec_W": p_comp + fan_eff + p_off,
            "SHR": low["SHR"],
            "COP": Q_req_w / max(p_comp, 1e-9),
            "mod": _SPEED_M_MIN * duty,
            "plr": Q_req_w / q_full,
            "duty": duty,
            "flow_fraction": low["flow_fraction"],
            "aux_heat_w": 0.0,
            "mode": mode,
        }

    def reset(self) -> None:
        self.comp.reset(False)
        self.lag_q.reset(0.0)
        self.lag_m.reset(0.0)
        # R34/H3: defrost scheduler + meters restart clean (device-level
        # semantics only; the engine builds a fresh device per run).
        self._t_frost_run_s = 0.0
        self._defrost_remaining_s = 0.0
        self.defrost_events = 0
        self.energy_defrost_j = 0.0
        self.energy_crankcase_j = 0.0

    def _reverse_cycle_load_w(self, T_ext: float, t_frac: float) -> float:
        """DOE-2.1E reverse-cycle defrost load (W, heat drawn FROM the room).

        Q_defrost = 0.01 * t_frac * (7.222 - T_db,o) * (Q_rated / 1.01667)
        with Q_rated the rated HEATING delivery (P_rated_heat * cop_heat at
        the A7/A20 rating point, W).  During a timed defrost event the
        instantaneous rate applies (t_frac = 1); on_demand uses the
        time-averaged t_frac over the heating operation.
        """
        Q_rated_heat = self.P_rated_heat * max(self.cop_heat, 0.5)
        return max(
            0.0,
            _DEFROST_LOAD_A
            * t_frac
            * (_DEFROST_LOAD_TREF_C - T_ext)
            * (Q_rated_heat / _DEFROST_LOAD_QREF),
        )

    def _defrost_heat_step(
        self,
        T_ext: float,
        W_ext: Optional[float],
        dt: float,
        Q_machine: float,
        P_machine: float,
        fan_w: float,
    ):
        """R34/H3: one heat-pump heating substep under frost conditions.

        Called only when ``defrost != "off"``, the mode is "heat" and
        ``T_ext < defrost_threshold_c``.  Returns the final
        ``(Q_target, P_elec, defrost_frac)``; the fan terms are added here
        because a timed event stops the indoor fan with the delivery.
        """
        fan = fan_w  # F1: resolved fan power (identical to fan_power_w on the legacy path)
        if self.defrost == "timed":
            if self._defrost_remaining_s > 0.0:
                # Inside an event: heating COP x 0 over the event share of
                # the substep (the reversed indoor coil DRAWS heat from the
                # room at the DOE-2.1E instantaneous rate) while the
                # compressor burns its rated draw; the fan is off with the
                # delivery.  A duration shorter than dt (5 min event vs a
                # 10-min substep) is blended by time fraction so the event
                # ENERGY stays exact at coarse timesteps.
                duty_df = min(self._defrost_remaining_s, dt) / dt
                self._defrost_remaining_s -= dt
                self.energy_defrost_j += duty_df * self.P_rated_heat * dt
                if self._defrost_remaining_s <= 0.0:
                    self._defrost_remaining_s = 0.0
                    self._t_frost_run_s = 0.0
                return (
                    (1.0 - duty_df) * (Q_machine + fan)
                    - duty_df * self._reverse_cycle_load_w(T_ext, 1.0),
                    (1.0 - duty_df) * (P_machine + fan) + duty_df * self.P_rated_heat,
                    duty_df,
                )
            self._t_frost_run_s += dt
            if self._t_frost_run_s >= self._defrost_interval_s:
                self._defrost_remaining_s = self._defrost_duration_s
                self.defrost_events += 1
            return (Q_machine + fan, P_machine + fan, 0.0)
        # on_demand: DOE-2.1E continuous frost-adjustment factors.  No frost
        # potential (outdoor air drier than the coil frost point) leaves the
        # step untouched -- demand defrost never fires on dry coils.
        if W_ext is None:
            raise ValueError(
                "defrost='on_demand' needs the outdoor humidity ratio W_ext "
                "(kg/kg) each step (frost severity is humidity-driven); the "
                "engine passes it -- direct device callers must too."
            )
        T_coil = _DEFROST_COIL_A * T_ext - _DEFROST_COIL_B
        w_sat_coil = saturation_humidity(T_coil)
        if W_ext <= w_sat_coil:
            return (Q_machine + fan, P_machine + fan, 0.0)
        d_omega = max(_DEFROST_DW_MIN, W_ext - w_sat_coil)
        t_frac = 1.0 / (1.0 + _DEFROST_OD_K / d_omega)
        cap_mult = max(0.0, _DEFROST_OD_CAP * (1.0 - t_frac))
        pow_mult = max(0.0, _DEFROST_OD_POW * (1.0 - t_frac))
        # Defrost-attributable share of the draw: the multiplier's cut of
        # the machine power (reporting only; the balance uses P_elec).
        if pow_mult < 1.0:
            self.energy_defrost_j += P_machine * (1.0 - pow_mult) * dt
        return (
            Q_machine * cap_mult + fan - self._reverse_cycle_load_w(T_ext, t_frac),
            P_machine * pow_mult + fan,
            t_frac,
        )

    def _cop_heat_at(self, T_ext: float, T_z: float) -> float:
        """Outdoor-temperature-dependent heating COP (heat_pump mode only).

        P2-3 (MINOR): the old flat ``cop_heat`` ignored T_ext; real air-source
        heat pumps degrade sharply in the cold (COP ~1.8-2.0 at T_ext=-10 C,
        ~3-3.5 at 5 C, ~4-5 at 15 C).  The rating-point ``cop_heat`` (defined
        at the A7/A20 air-to-air condition, 7 C outdoor / 20 C indoor) is scaled
        by the ratio of the Carnot heating COP at the current vs rating
        condition.  Coil-approach terms reuse the cooling model's
        delta_T_evap (indoor coil, heating condenser) / delta_T_cond (outdoor
        coil, heating evaporator) so no new configuration is introduced.
        """
        dT_evap = self.cop.delta_T_evap
        dT_cond = self.cop.delta_T_cond
        T_cond = T_z + dT_evap + 273.15  # indoor coil (condenser)
        T_evap = T_ext - dT_cond + 273.15  # outdoor coil (evaporator)
        lift = max(T_cond - T_evap, _COP_MIN_LIFT_C)
        cop_carnot = T_cond / lift
        T_cond_ref = _HEAT_REF_INDOOR_C + dT_evap + 273.15
        T_evap_ref = _HEAT_REF_OUTDOOR_C - dT_cond + 273.15
        lift_ref = max(T_cond_ref - T_evap_ref, _COP_MIN_LIFT_C)
        cop_carnot_ref = T_cond_ref / lift_ref
        return max(_HEAT_COP_MIN, min(self.cop_heat * cop_carnot / cop_carnot_ref, _HEAT_COP_MAX))

    def _apply_rh_guard(self, shr: float, RH_z: float) -> float:
        """Humidity-protection guard (P4-1a): below ``shr_rh_guard`` % RH the
        coil stops condensing (SHR -> 1.0), blended over ``rh_guard_band``.

        A control action, not a coil-physics change — a temperature-only AC
        must not actively dry the room in the DEH 'humidity blind zone'.  When
        the guard lifts SHR to 1.0 all capacity shifts to sensible cooling,
        identical to the existing T_adp >= T_dp self-limiting behaviour in
        DynamicSHR (both mean "stop latent removal, keep sensible removal").
        """
        g = self.shr_rh_guard
        if RH_z >= g + self.rh_guard_band:
            return shr
        if RH_z <= g:
            return 1.0
        w = (RH_z - g) / self.rh_guard_band
        return 1.0 + (shr - 1.0) * w

    def step(
        self,
        T_z: float,
        RH_z: float,
        T_ext: float,
        dt: float = 60.0,
        T_setpoint: float = 22.0,
        T_heat_setpoint: float = 18.0,
        is_heating_needed: bool = True,
        W_ext: Optional[float] = None,
        #   R34/H3: outdoor humidity ratio (kg/kg); consumed by the
        #   on_demand defrost factors only (ignored on the default path).
        flow_fraction_override: Optional[float] = None,  # F1: decoupled fan flow fraction [0,1]; None = bound default (f = m)
        m_override: Optional[float] = None,
        #   C2 runtime modulation override (wired into the hourly loop by
        #   C2b): None = legacy path; a non-None value is clamped to [0, 1]
        #   and REPLACES the CompressorState output m.  The hysteresis /
        #   min_on / min_off state machine above still runs first, so the
        #   override never bypasses compressor protection.  Mode selection
        #   stays temperature-driven: an override passed while the thermal
        #   logic sits in "idle" reports its mod but produces no thermal
        #   action (the loop layer decides when overrides are passed).
    ) -> Dict[str, float]:
        """Advance one timestep.

        Returns dict with Q_HVAC_W, M_hvac_kgs, P_elec_W, mode, is_on, SHR,
        COP plus the R34 additive keys defrosting / defrost_frac.
        """
        # Decide mode via two hysteresis bands.  The compressor returns a
        # modulation coefficient m in [0,1] (VFD): 0 = OFF, m_min..1 = speed
        # ratio.  m=1 only when the deviation reaches the proportional band.
        if T_z > T_setpoint:
            # Cooling demand: too warm -> demand positive.
            mod = self.comp.update(
                T_z - T_setpoint, dt, on_threshold=0.0, off_threshold=-self.comp.deadband
            )
            mode = "cool"
            self._last_mode = "cool"
        elif is_heating_needed and T_z < T_heat_setpoint:
            mod = self.comp.update(
                T_heat_setpoint - T_z, dt, on_threshold=0.0, off_threshold=-self.comp.deadband
            )
            mode = "heat"
            self._last_mode = "heat"
        else:
            # Within deadband: force compressor off (respects min_on).
            mod = self.comp.update(-1e6, dt)
            mode = "idle"
            if self.comp.is_on and self._last_mode != "idle":
                mode = self._last_mode

        # C2: apply the runtime modulation override AFTER the state machine
        # so hysteresis / min_on / min_off protection always runs first.
        if m_override is not None:
            mod = min(max(m_override, 0.0), 1.0)

        # F1 fan-airflow (decoupled): resolve the effective flow fraction and
        # fan electric power.  Three paths: legacy (no design flow -> the fan
        # stays the constant fan_power_w and an override is rejected),
        # bound default (f follows the compressor modulation), and decoupled
        # override (f clamped to [0, 1], independent of the compressor).
        if flow_fraction_override is not None and self.flow_design_m3h is None:
            raise ValueError(
                "flow_fraction_override requires a configured design airflow "
                "(hvac.hvac_flow_m3h)"
            )
        if self.flow_design_m3h is None:
            f_flow = None
            fan_w = self.comp.fan_power_w
        else:
            if flow_fraction_override is not None:
                f_flow = min(max(flow_fraction_override, 0.0), 1.0)
            else:
                f_flow = mod if mod > 0.0 else 0.0
            if self.fan_power_law == "cube":
                fan_w = self.comp.fan_power_w * f_flow * f_flow * f_flow
            elif self.fan_power_law == "poly":
                # A1: E+ Fan:VariableVolume-style user power-fraction curve,
                # P = fan_power_w * poly(f) (Horner); negative fits clamp to 0 W.
                frac = 0.0
                for _c in reversed(self.fan_power_poly):
                    frac = frac * f_flow + _c
                fan_w = self.comp.fan_power_w * max(frac, 0.0)
            else:
                fan_w = self.comp.fan_power_w * f_flow
        fan_only = f_flow is not None and f_flow > 0.0 and mod <= 0.0

        Q_target, Q_total, M_target, P_elec = 0.0, 0.0, 0.0, 0.0
        cop = self.cop(T_ext, T_z)
        shr = 1.0
        defrost_frac = 0.0  # R34/H3 reporting state (0.0 on every legacy path)
        if mod > 0.0 and mode == "cool":
            if self.power_model == "legacy" and self._effective_shr_mode == "fallback":
                # Exact legacy code path (bitwise zero drift).
                cap = self._cap_speed_mod(mod)
                eir = self._eir_speed_mod(mod)
                Q_total = self.P_rated * cop * cap
                P_elec = self.P_rated * cap * eir + fan_w
                if f_flow is not None and mod > 0.0:
                    f_proc = max(f_flow, _SPEED_M_MIN)
                    bf_eff = self.shr.BF if f_proc >= 1.0 else self.shr.BF ** (1.0 / f_proc)
                else:
                    bf_eff = None
                shr = self.shr.calc_shr_fallback(
                    T_return=T_z, RH_return=RH_z, T_setpoint=T_setpoint, bf=bf_eff
                )
                shr = self._apply_rh_guard(shr, RH_z)
                Q_lat = (1.0 - shr) * Q_total
                Q_target = -(shr * Q_total - fan_w)
                T_supply = T_setpoint - self.shr.t_coil_drop
                coil_cap = self.m_coil_max_kgs
                if f_flow is not None and self._coil_cap_auto:
                    dW_tr, W_ret = self.shr.condensate_transport(T_z, RH_z, T_supply, bf=bf_eff)
                    rho = moist_air_density(T_z, W_ret, self.shr.P_atm)
                    m_da = rho / (1.0 + W_ret) * (self.flow_design_m3h * f_proc / 3600.0)
                    coil_cap = m_da * dW_tr
                M_target = min(
                    Q_lat / (latent_heat_vaporization(T_supply) * 1000.0), coil_cap
                )
            else:
                Q_target, Q_total, M_target, _pc, P_elec, shr, cop = self._eval_cooling_terms(
                    T_z, RH_z, T_ext, mod, f_flow, fan_w, T_setpoint
                )
        elif mod > 0.0 and mode == "heat":
            if self.heat_mode == "heat_pump":
                cap = self._cap_speed_mod(mod)
                eir = self._eir_speed_mod(mod)
                # Machine terms are split from the fan so the defrost branch
                # can scale/replace them; with defrost off (or above the
                # frost threshold) the re-assembly below evaluates the SAME
                # float operations as the legacy single expression
                # (bit-for-bit zero drift).
                Q_machine = self.P_rated_heat * self._cop_heat_at(T_ext, T_z) * cap
                P_machine = self.P_rated_heat * cap * eir
                # P2-3: heating COP degrades with outdoor temperature instead
                # of the old flat cop_heat (see _cop_heat_at).  R34/H3: frost
                # derating engages only for heat-pump heating below the
                # threshold and only when the switch is on.
                if self.defrost == "off" or T_ext >= self.defrost_threshold_c:
                    Q_target = Q_machine + fan_w
                    P_elec = P_machine + fan_w
                else:
                    Q_target, P_elec, defrost_frac = self._defrost_heat_step(
                        T_ext, W_ext, dt, Q_machine, P_machine, fan_w
                    )
                if (
                    self.aux_heat_w > 0.0
                    and mod >= 0.999
                    and T_z < T_heat_setpoint - self.comp.deadband
                ):
                    Q_target += self.aux_heat_w
                    P_elec += self.aux_heat_w
            else:
                # Resistive: no compressor COP curve — power follows the VFD
                # modulation m linearly, COP = 1.
                P_elec = self.P_rated_heat * mod + fan_w
                Q_target = P_elec
            M_target = 0.0
        elif fan_only:
            # F1 fan-only circulation: the compressor is idle and the policy
            # commanded airflow.  All fan power becomes room sensible heat;
            # there is no latent action and no compressor draw.
            Q_target = fan_w
            P_elec = fan_w

        # R34/H2: crankcase heater runs while the compressor is OFF — a
        # constant parasitic draw counted in HVAC electricity AND as a room
        # heat gain (resistive heat, no coil lag).  Guarded so the default
        # 0 W path never perturbs a float (bitwise zero drift).
        q_crank = 0.0
        if self.crankcase_heat_w > 0.0 and mod <= 0.0:
            q_crank = self.crankcase_heat_w
            self.energy_crankcase_j += q_crank * dt

        Q_act = self.lag_q.step(Q_target, dt)
        M_act = self.lag_m.step(M_target, dt)
        # B2 evaporator-film re-evaporation (Modelica Buildings DXSystems
        # Evaporation-style phantom latent load; docs/planning/future-upgrades/
        # 04-evaporation-model.md).  While running, a user-set fraction of the
        # lagged condensate stays on the coil as a film; while stopped, that
        # film evaporates at a constant user-supplied rate (no public
        # coefficient -> explicit config) and the latent heat is drawn from
        # the room air.  The film itself is the inertia, so the evaporated
        # moisture bypasses the tau_m lag.  v1 ignores airflow ("coupled" tier
        # is future work).  Default "off" never enters this block (zero drift).
        m_evap = 0.0
        if self.evaporation == "constant":
            if mod > 0.0:
                self._film_kg += self.evap_film_fraction * M_act * dt
            elif self._film_kg > 0.0:
                m_evap = min(self.evap_rate_kgs * dt, self._film_kg) / dt
                self._film_kg -= m_evap * dt
                M_act -= m_evap
                Q_act -= m_evap * latent_heat_vaporization(T_z) * 1000.0
        if q_crank != 0.0:
            Q_act = Q_act + q_crank
        P_out = P_elec if (mod > 0.0 or fan_only) else 0.0
        if q_crank != 0.0:
            P_out = P_out + q_crank
        if self.standby_w > 0.0 and mod <= 0.0:
            P_out = P_out + self.standby_w
        return {
            "Q_HVAC_W": Q_act,
            "Q_total_W": Q_total,
            "M_hvac_kgs": M_act,
            "P_elec_W": P_out,
            "mode": mode,
            "is_on": bool(mod > 0.0),
            "mod": mod,
            "SHR": shr,
            "COP": cop,
            # R34/H3 additive reporting keys: live defrost state (1.0 inside
            # a timed event, the DOE-2.1E t_frac under on_demand, else 0.0).
            "defrosting": defrost_frac > 0.0,
            "defrost_frac": defrost_frac,
            # F1 fan-airflow reporting: effective flow fraction (None on the
            # legacy constant-fan path) and the resolved fan electric power.
            "flow_fraction": f_flow,
            "fan_w": fan_w,
            # B2 evaporation reporting: current evaporation rate and the
            # retained coil-film mass (both 0.0 on the default off path).
            "evap_kgs": m_evap,
            "film_kg": self._film_kg,
        }


def size_hvac(
    U_wall_A: float,
    A_window: float,
    eta_solar: float,
    ach: float,
    V_room: float,
    rho_air: float,
    cp_air: float,
    led_heat_w: float,
    equipment_power_w: float,
    cop: float,
    T_setpoint: float,
    T_design_ext: float = 35.0,
    GHI_design: float = 800.0,
    shr_design: float = 0.80,
    safety_factor: float = 1.2,
    deh_net_heat_w: float = 0.0,
    deh_latent_residual_w: float = 0.0,
) -> float:
    """Calculate required HVAC P_rated (W) from design cooling load.

    Uses a steady-state heat balance at design outdoor conditions (hottest
    expected temperature + peak solar irradiance) with all internal loads
    running.  The result is the electrical input power needed to maintain
    ``T_setpoint``, not the cooling capacity (which is ``P_rated * COP``).

    The sensible load is divided by the design Sensible Heat Ratio (SHR) so
    that total cooling capacity accounts for both sensible and latent heat
    removal.  In a plant factory with high transpiration SHR can be as low
    as 0.6–0.8; the default of 0.80 provides a reasonable safety margin.

    ``deh_net_heat_w`` is the dehumidifier's net sensible heat rejection at
    the design point (P_comp + fan only).

    ``deh_latent_residual_w`` is the DEH condenser latent heat that does NOT
    cancel against transpiration (P2-2, MAJOR).  The DEH is sized for
    m_transp + m_inf + m_perm (infiltration + envelope permeance + safety
    factor); only the transpiration portion E_trans*L_v cancels against the
    evaporative sink already omitted from this balance.  The residual
    (M_deh_design - E_trans_design)*L_v is a genuine net sensible load the
    HVAC must reject — its magnitude varies per project (transpiration
    calibration + sizing mode), so the engine computes and passes it.  Must
    be supplied by the caller (engine); defaults to 0 for backward
    compatibility.
    """
    q_env = U_wall_A * (T_design_ext - T_setpoint)
    q_solar = eta_solar * A_window * GHI_design
    m_dot = ach * V_room * rho_air / 3600.0
    q_inf = m_dot * cp_air * (T_design_ext - T_setpoint)
    q_sens_raw = (
        q_env
        + q_solar
        + q_inf
        + led_heat_w
        + equipment_power_w
        + deh_net_heat_w
        + deh_latent_residual_w
    )
    if q_sens_raw < 0:
        logging.warning(
            "Net sensible load is negative (%.1f W) -- clamping to 0 for HVAC sizing. "
            "Check design conditions: T_ext=%.1f, T_setpoint=%.1f, "
            "q_env=%.1f, q_solar=%.1f, q_inf=%.1f, led=%.1f, equip=%.1f, "
            "deh=%.1f, deh_lat=%.1f",
            q_sens_raw,
            T_design_ext,
            T_setpoint,
            q_env,
            q_solar,
            q_inf,
            led_heat_w,
            equipment_power_w,
            deh_net_heat_w,
            deh_latent_residual_w,
        )
    q_sens = max(0.0, q_sens_raw)
    q_total = q_sens / max(shr_design, 0.1)
    return q_total / max(cop, 0.5) * safety_factor
