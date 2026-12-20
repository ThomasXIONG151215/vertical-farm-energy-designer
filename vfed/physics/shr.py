"""
Dynamic Sensible Heat Ratio (SHR) model — Bypass-Factor / Apparatus-Dewpoint method.

Used by the HVAC device to split cooling capacity into sensible (Q_sens) and
latent (Q_lat) parts so that moisture removal can be coupled to the room mass
balance. See ``digital_twin.models.shr_model`` for the original derivation.

Physics: air passes through a DX cooling coil at apparatus dewpoint T_adp.
    W_out = BF * W_in + (1-BF) * W_sat(T_adp)
    SHR = q_sens / (q_sens + q_lat),  q_lat = L_v(T_adp) * max(0, W_in - W_out)
"""

from dataclasses import dataclass
from typing import Optional, Tuple

from .psychrometrics import (
    enthalpy,
    latent_heat_vaporization,
    saturation_humidity,
    temp_rh_to_ah,
    temp_rh_to_dewpoint,
)

__all__ = ["DynamicSHR"]


@dataclass
class DynamicSHR:
    """Dynamic SHR calculator (BF-ADP coil model)."""

    BF: float = 0.15  # Bypass factor (0.10-0.20 for a 4-row DX coil)
    cp_air: float = 1005.0  # J/(kg.K)
    # q_lat uses the temperature-correlated latent heat
    # latent_heat_vaporization(T_adp)*1000 J/kg — no fixed h_fg field.
    # shr_min: real ACs rarely put more than ~55% of capacity into latent
    # removal (SHR floor ~0.45); a lower floor over-dehumidifies.
    shr_min: float = 0.45
    shr_max: float = 1.00
    # Transition band (degC) over which SHR blends 1.0 -> physical BF-ADP
    # value as T_adp approaches T_dp from below.  Numerical smoothing ONLY
    # (not a physics change) to remove the dewpoint knife-edge flip; see
    # calc_shr.  Larger values give a softer, more damped duty ramp.
    shr_transition_band: float = 0.5
    P_atm: float = 101.325  # kPa
    t_coil_drop: float = 9.0  # default supply-air depression (T_supply = T_setpoint - t_coil_drop)

    def calc_shr(
        self,
        T_return: float,
        RH_return: float,
        T_supply: float,
        bf: Optional[float] = None,
    ) -> float:
        """SHR split; ``bf`` overrides the rated bypass factor when given

        (F2 flow coupling: a lower airflow means longer coil contact, so the
        caller passes the flow-corrected BF_nom**(1/f)).  ``bf=None`` uses
        ``self.BF`` — bit-identical to the pre-F2 call.  An explicit ``bf``
        must lie in [0, 1): BF=1 divides by zero and BF>1 yields a
        non-physical apparatus dewpoint.
        """
        if bf is not None and not (0.0 <= bf < 1.0):
            raise ValueError(
                f"bf must be in [0, 1), got {bf!r} (bypass factor is the "
                "fraction of air bypassing the coil; bf=1.0 divides by zero)"
            )
        if T_supply >= T_return:
            return 1.0
        BF = self.BF if bf is None else bf
        W_return = temp_rh_to_ah(T_return, RH_return)
        T_dp = temp_rh_to_dewpoint(T_return, max(0.01, RH_return))
        T_adp = (T_supply - BF * T_return) / (1.0 - BF)
        if T_adp < 0.0:
            T_adp = 0.0
        # Humidity self-limit (physical, NOT a setpoint control): when the coil
        # surface temperature reaches/exceeds the air dewpoint no condensation
        # occurs -> SHR=1.0, dehumidification stops. This is what keeps a
        # humidity-blind AC from drying the room below the dewpoint equilibrium.
        if T_adp >= T_dp:
            return 1.0
        W_adp_sat = saturation_humidity(T_adp, self.P_atm)
        W_out = BF * W_return + (1.0 - BF) * W_adp_sat
        dW = max(0.0, W_return - W_out)
        if dW <= 0.0:
            return 1.0
        q_sens = self.cp_air * (T_return - T_supply)
        # MINOR-7 (D): latent heat evaluated at the coil (T_adp) temperature so
        # the SHR split shares one L_v source with the room enthalpy balance.
        q_lat = latent_heat_vaporization(T_adp) * 1000.0 * dW
        if q_sens + q_lat <= 0.0:
            return self.shr_min
        shr = q_sens / (q_sens + q_lat)
        shr = max(self.shr_min, min(self.shr_max, shr))
        # Numerical smoothing (NOT a physics change): the BF-ADP value is
        # already continuous at T_dp (dW->0 -> SHR->1.0), but blending over
        # shr_transition_band removes the 1-dt knife-edge flip and damps
        # compressor duty chatter near the crossing.  w=1 at the band edge
        # (pure physical SHR), w=0 at T_dp (SHR=1.0, no condensation).
        band = max(self.shr_transition_band, 1e-6)
        if T_dp - band < T_adp < T_dp:
            w = (T_dp - T_adp) / band
            shr = w * shr + (1.0 - w) * 1.0
            shr = max(self.shr_min, min(self.shr_max, shr))
        return shr

    def calc_shr_fallback(
        self,
        T_return: float,
        RH_return: float,
        T_setpoint: float,
        T_coil_drop: Optional[float] = None,
        bf: Optional[float] = None,
    ) -> float:
        """Estimate SHR without measured supply temperature.

        T_coil_drop approximates the supply-air temperature depression
        (T_supply = T_setpoint - T_coil_drop).  Real split/unit ACs run
        supply-air drops of ~8-12 degC depending on fan speed; 9 degC is a
        mid-range value (a too-cold coil removes too much moisture).
        Falls back to ``self.t_coil_drop`` when not passed explicitly.
        ``bf`` passes through to ``calc_shr`` (None = rated BF).
        """
        if T_coil_drop is None:
            T_coil_drop = self.t_coil_drop
        return self.calc_shr(T_return, RH_return, T_setpoint - T_coil_drop, bf=bf)

    def condensate_transport(
        self,
        T_return: float,
        RH_return: float,
        T_supply: float,
        bf: Optional[float] = None,
    ) -> Tuple[float, float]:
        """Air-side condensate transport bound (kg water / kg dry air).

        Returns ``(dW, W_return)`` from the SAME BF-ADP chain ``calc_shr``
        uses: the moisture the coil airflow can physically carry away is
        ``m_da * dW`` (F2 transport-limited condensate cap).  Kept a separate
        method so the ``calc_shr`` float path stays bit-identical.
        """
        if T_supply >= T_return:
            return 0.0, temp_rh_to_ah(T_return, RH_return)
        BF = self.BF if bf is None else bf
        W_return = temp_rh_to_ah(T_return, RH_return)
        T_dp = temp_rh_to_dewpoint(T_return, max(0.01, RH_return))
        T_adp = (T_supply - BF * T_return) / (1.0 - BF)
        if T_adp < 0.0:
            T_adp = 0.0
        if T_adp >= T_dp:
            return 0.0, W_return
        W_adp_sat = saturation_humidity(T_adp, self.P_atm)
        W_out = BF * W_return + (1.0 - BF) * W_adp_sat
        dW = max(0.0, W_return - W_out)
        return dW, W_return

    def _invert_sat_enthalpy(self, h_target_kj: float, t_hi: float) -> float:
        """Invert h_sat(T_adp) = h_target_kj via 1D bisection over [-20, t_hi]."""
        t_lo = -20.0
        h_lo = enthalpy(t_lo, saturation_humidity(t_lo, self.P_atm))
        if h_target_kj <= h_lo:
            return t_lo
        t_hi = max(t_lo + 0.1, t_hi)
        h_hi = enthalpy(t_hi, saturation_humidity(t_hi, self.P_atm))
        if h_target_kj >= h_hi:
            return t_hi
        lo, hi = t_lo, t_hi
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            h_mid = enthalpy(mid, saturation_humidity(mid, self.P_atm))
            if h_mid < h_target_kj:
                lo = mid
            else:
                hi = mid
            if hi - lo < 1e-4:
                break
        return 0.5 * (lo + hi)

    def calc_shr_enthalpy(
        self,
        T_return: float,
        RH_return: float,
        Q_total_w: float,
        m_air_kgs: float,
        bf: Optional[float] = None,
    ) -> Tuple[float, float]:
        """EnergyPlus Eq. 15.145-15.146 enthalpy-balance SHR model.

        Couples compressor capacity ``Q_total_w`` AND coil air mass flow
        ``m_air_kgs`` directly to the apparatus dewpoint ``T_adp`` so
        decoupled (m, f) control yields physically correct dry-coil
        transitions (low m / high f -> T_adp >= T_dp -> SHR = 1.0).

        Returns ``(shr, T_adp_c)``.
        """
        if bf is not None and not (0.0 <= bf < 1.0):
            raise ValueError(
                f"bf must be in [0, 1), got {bf!r} (bypass factor must be < 1)"
            )
        BF = self.BF if bf is None else bf
        if Q_total_w <= 0.0 or m_air_kgs <= 0.0:
            return 1.0, T_return
        W_in = temp_rh_to_ah(T_return, RH_return, pressure_kpa=self.P_atm)
        T_dp = temp_rh_to_dewpoint(T_return, max(0.01, RH_return))
        h_in = enthalpy(T_return, W_in)  # kJ/kg
        h_adp = h_in - (Q_total_w / 1000.0) / (m_air_kgs * (1.0 - BF))
        T_adp = self._invert_sat_enthalpy(h_adp, T_return)
        if T_adp < 0.0:
            T_adp = 0.0
            h_adp = enthalpy(0.0, saturation_humidity(0.0, self.P_atm))
        W_adp = saturation_humidity(T_adp, self.P_atm)
        if W_in <= W_adp or T_adp >= T_dp:
            return 1.0, T_adp
        h_tin_wadp = enthalpy(T_return, W_adp)
        denom = h_in - h_adp
        if denom <= 1e-6:
            return 1.0, T_adp
        shr = (h_tin_wadp - h_adp) / denom
        shr = max(self.shr_min, min(self.shr_max, shr))
        band = max(self.shr_transition_band, 1e-6)
        if T_dp - band < T_adp < T_dp:
            w = (T_dp - T_adp) / band
            shr = w * shr + (1.0 - w) * 1.0
            shr = max(self.shr_min, min(self.shr_max, shr))
        return shr, T_adp
