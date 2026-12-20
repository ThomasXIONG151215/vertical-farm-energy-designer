"""Diagnose 600p moisture divergence: monthly infiltration-carryout ledger.

W_z is rebuilt from (T_z, RH_z) via Magnus on BOTH sides so the humidity
ratio derivation is identical (X_d in vfed timeseries is crop dry mass,
NOT humidity ratio -- learned the hard way).

vfed carry-out:  m_dot * (W_z - W_ext) * 3600,  m_dot = ach*V*rho/3600.
E+ carry-out:    hourly 'Infiltration Latent Heat Loss Energy' [J] / h_g(T_z).

Since 2026-12-18 (W6a) the latent conversions and the dehumidifier water
come from ``wet_case_water_ledger``:

  * E+ reports latent energy with h_g(T_zone) = 2500940 + 1858.95*T J/kg
    (EnergyPlus 23.1.0, HVACManager.cc lines 2405-2416), not the fixed
    2.43e6 J/kg used before.
  * E+ infiltration mass flow = 0.414 ACH x 129.6 m3 / 3600 x OUTDOOR-air
    density (ZoneEquipmentManager.cc lines 6000-6076).
  * The vfed dehumidifier water is the engine-internal ACTUAL removal of the
    reported year, accumulated by the read-only probe in
    ``wet_case_water_ledger.run_vfed_ledger``.  The former ``deh_kwh * 2.0``
    reverse calculation assumed rated SMER at every speed.  Under vfd
    control it overstated the removal by 10.8 % (part-load SMER penalty +
    inventory cap).  ``summary_out`` totals cover TWO years and must not be
    mixed with one-year flows (the old "480.1 kg" was a two-year total).

Reverse-engineering: assuming E+'s W_z == humidity_ratio(T_z, RH_z) from
its own csv, the implied mass flow m_eff = J / ((W_z - W_ext) * h_g(T_z) * 3600).
Under the E+ convention it tracks 0.414 ACH x outdoor-air density (mean
0.0152 kg/s at Denver), not the constant vfed value 0.0149 kg/s.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wet_case_water_ledger as wl  # noqa: E402

lib = wl.lib
EPW, CSV = wl.EPW, wl.CSV


def main() -> None:
    df = lib.load_epw(str(EPW))
    print(f"[weather] {len(df)} rows  m_dot(vfed) = {wl.M_DOT:.5f} kg/s")

    print("[run] vfed 600p ...", flush=True)
    v = wl.run_vfed_ledger(df)
    acc = v["acc"]
    ho = v["hourly"]
    t_z = np.asarray(ho["t_z"], float)
    rh_z = np.asarray(ho["rh_z"], float)
    deh_kwh = np.asarray(ho["deh_kwh"], float)
    t_ext = df["temperature_2m"].to_numpy(float)
    rh_ext = df["relative_humidity_2m"].to_numpy(float)
    p_ext = df["surface_pressure"].to_numpy(float) / 10.0
    p_vfed = float(np.mean(df["surface_pressure"])) / 10.0
    months = np.asarray(df.index.month)

    w_z_v = wl.humidity_ratio(t_z, rh_z, p_vfed)
    w_ext = wl.humidity_ratio(t_ext, rh_ext, p_vfed)
    print(
        f"[check] vfed W_z mean {w_z_v.mean()*1000:.2f} g/kg (RH {rh_z.mean():.1f}%), "
        f"W_ext mean {w_ext.mean()*1000:.2f} g/kg"
    )

    e = wl.load_eplus(df)
    e_t, e_rh = e["t_z"], e["rh_z"]
    w_z_e = wl.humidity_ratio(e_t, e_rh, p_ext)
    w_out_e = wl.humidity_ratio(t_ext, rh_ext, p_ext)
    hg = wl.hg_air(e_t)
    e_loss = e["inf_loss_j"] / hg
    e_gain = e["inf_gain_j"] / hg
    e_coil = e["lat_cool_j"] / float(wl.hg_air(wl.T_SUPPLY_EPLUS))

    # ---- reverse-engineer E+ implied mass flow on carry-out hours ----
    dw_e = w_z_e - w_out_e
    mask = e["inf_loss_j"] > 1e4
    m_eff = e["inf_loss_j"][mask] / (np.maximum(dw_e[mask], 1e-6) * hg[mask] * 3600.0)
    m_e = wl.ACH_EPLUS * wl.VOL / 3600.0 * wl.moist_air_density(t_ext, w_out_e, p_ext)
    p10, p90 = np.percentile(m_eff, 10), np.percentile(m_eff, 90)
    print(
        f"\n[reverse] E+ implied m_dot on {mask.sum()} carry-out h: "
        f"median {np.median(m_eff):.5f} p10 {p10:.5f} p90 {p90:.5f} kg/s  "
        f"(E+ 0.414 ACH x outdoor rho: mean {m_e.mean():.5f}; vfed {wl.M_DOT:.5f})"
    )

    src = float(acc["src"].sum())
    e_src = float((wl.Q_LATENT_W * 3600.0 / hg).sum())
    v_out, v_in = float(acc["inf_out"].sum()), float(acc["inf_in"].sum())
    v_act, v_nom = float(acc["deh_act"].sum()), float(acc["deh_nom"].sum())
    v_coil = float(acc["hvac_act"].sum())
    e_out, e_in = float(e_loss.sum()), float(e_gain.sum())
    e_dx, e_coil_s = float(e["dx_kg"].sum()), float(e_coil.sum())
    old_water = float(deh_kwh.sum()) * 2.0
    print("\n== annual ledger (kg, reported year) ==")
    print(f"source           : vfed {src:.1f} (7.08 L/day) | E+ {e_src:.1f} (200 W / h_g(T_zone))")
    print(f"infil carry-out  : vfed {v_out:7.1f} | E+ {e_out:7.1f}")
    print(f"infil carry-in   : vfed {v_in:7.2f} | E+ {e_in:7.2f}")
    print(f"DEH water actual : vfed {v_act:7.1f} (nominal {v_nom:.1f}) | E+ {e_dx:7.1f}")
    print(f"DEH water old    : vfed deh_kwh*2.0 = {old_water:.1f} (invalid under vfd)")
    print(f"coil condensate  : vfed {v_coil:7.2f} | E+ ideal loads {e_coil_s:7.1f}")
    print(
        f"balance vfed     : out {v_out + v_act + v_coil:.2f} vs in {src + v_in - v['store']:.2f}"
    )
    print(f"balance E+       : out {e_out + e_dx + e_coil_s:.2f} vs in {e_src + e_in:.2f}")

    print("\n== monthly carry-out kg / mean W_z g/kg ==")
    print("mon | v_loss | e_loss | ratio | Wz_v | Wz_e | dW_v | dW_e | v_deh | e_deh | e_coil")
    for m in range(1, 13):
        i = months == m
        vl, el = float(acc["inf_out"][i].sum()), float(e_loss[i].sum())
        wzv, wze = w_z_v[i].mean() * 1000, w_z_e[i].mean() * 1000
        dwv, dwe = (w_z_v[i] - w_ext[i]).mean() * 1000, (w_z_e[i] - w_out_e[i]).mean() * 1000
        vde, ede, eco = acc["deh_act"][i].sum(), e["dx_kg"][i].sum(), e_coil[i].sum()
        print(
            f" {m:2d} | {vl:6.1f} | {el:6.1f} | {vl / max(el, 1e-9):5.2f}x | "
            f"{wzv:5.2f} | {wze:5.2f} | {dwv:5.2f} | {dwe:5.2f} | "
            f"{vde:5.1f} | {ede:5.1f} | {eco:5.1f}"
        )


if __name__ == "__main__":
    main()
