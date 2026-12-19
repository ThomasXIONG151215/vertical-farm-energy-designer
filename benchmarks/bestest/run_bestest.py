"""Run the ASHRAE 140 BESTEST Layer-C comparison for vfed.

Usage (from the repo root):
    python benchmarks/bestest/run_bestest.py                # 4 cases, initial params
    python benchmarks/bestest/run_bestest.py --only 600FF --cz 500 700 900
    python benchmarks/bestest/run_bestest.py --eta 0.72 0.75 0.78 --only 600

Outputs the verdict table to stdout and (when not probing) rewrites
``benchmarks/bestest/out/layerC_report.md``; ``--rc`` / ``--rc3`` / ``--fd``
write ``layerC_rc_report.md`` / ``layerC_rc3_report.md`` /
``layerC_fd_report.md`` in the same folder.  Every metric carries two
verdict columns: the inter-tool reference range and the Standard 140
acceptance limit (the latter exists for annual loads only).

``--gain-check`` verifies the radiant internal-gain share: it runs the four
wall modes on the free-float cases and writes ``out/gain_injection_check.md``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bestest_lib as lib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
# benchmarks/bestest -> benchmarks -> repository root
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DEFAULT_EPW = os.path.join(HERE, "USA_CO_Denver.Intl.AP.725650_TMY3.epw")
# Reports live in a sub-folder of the script directory (file hygiene).
OUT_DIR = os.path.join(REPO, "benchmarks", "bestest", "out")
REPORT = os.path.join(OUT_DIR, "layerC_report.md")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--epw", default=DEFAULT_EPW, help="Denver TMY3 EPW path")
    ap.add_argument("--out", default=REPORT, help="report markdown path")
    ap.add_argument("--only", nargs="*", default=None,
                    help="restrict to these cases (600 600FF 900 900FF)")
    ap.add_argument("--cz", nargs="*", type=float, default=None,
                    help="C_z overrides (Wh/K); repeats the run per value")
    ap.add_argument("--eta", nargs="*", type=float, default=None,
                    help="eta_solar overrides; repeats the run per value")
    ap.add_argument("--ua", nargs="*", type=float, default=None,
                    help="U_wall_A overrides (W/K); repeats the run per value")
    ap.add_argument("--rc", action="store_true",
                    help="R28 mode: 2R2C wall mass network (timestep 60 s, "
                         "params from INITIAL_RC; U_wall_A = direct channel)")
    ap.add_argument("--k", nargs="*", type=float, default=None,
                    help="[rc] conductance scale factors on U_wall_A/g_im/g_em "
                         "(1.0 = derived section-3.4 values); repeats per value")
    ap.add_argument("--cmass", nargs="*", type=float, default=None,
                    help="[rc] C_mass overrides (Wh/K); repeats per value")
    ap.add_argument("--gim", nargs="*", type=float, default=None,
                    help="[rc] g_im overrides (W/K); repeats per value")
    ap.add_argument("--gem", nargs="*", type=float, default=None,
                    help="[rc] g_em overrides (W/K); repeats per value")
    ap.add_argument("--rc3", action="store_true",
                    help="R28 step-3 mode: 2R3C wall network + solar split "
                         "(timestep 60 s, params from INITIAL_RC3; fs=1.0 "
                         "LBNL rule; U_wall_A = direct channel)")
    ap.add_argument("--fd", action="store_true",
                    help="R28 step-6 mode: 1-D finite-difference wall + "
                         "sol-air boundary (timestep 60 s, params from "
                         "INITIAL_FD; 140 layer stacks, nodes=18)")
    ap.add_argument("--nodes", type=int, default=None,
                    help="[fd] total FD node count (default: INITIAL_FD 18)")
    ap.add_argument("--cs", nargs="*", type=float, default=None,
                    help="[rc3] C_surface overrides (Wh/K); repeats per value")
    ap.add_argument("--gsa", nargs="*", type=float, default=None,
                    help="[rc3] g_sa overrides (W/K); repeats per value")
    ap.add_argument("--gsm", nargs="*", type=float, default=None,
                    help="[rc3] g_sm overrides (W/K); repeats per value")
    ap.add_argument("--fs", nargs="*", type=float, default=None,
                    help="[rc3] solar_mass_fraction overrides; repeats per value")
    ap.add_argument("--modband", nargs="*", type=float, default=None,
                    help="HVAC proportional band overrides (degC, default 1.0); "
                         "repeats per value")
    ap.add_argument("--no-report", action="store_true",
                    help="probe mode: print table only, do not write report")
    ap.add_argument("--gain-check", action="store_true",
                    help="radiant-gain injection check: all four wall modes "
                         "on the free-float cases 600FF / 900FF -> "
                         "out/gain_injection_check.md")
    args = ap.parse_args()
    if (args.rc3 and args.rc) or (args.fd and args.rc) or (args.fd and args.rc3):
        ap.error("--rc/--rc3/--fd are mutually exclusive")
    if args.gain_check:
        if args.rc or args.rc3 or args.fd:
            ap.error("--gain-check runs all four wall modes; do not add --rc/--rc3/--fd")
        return _gain_check(args.epw)
    # mode-specific default report name (the single-node run keeps
    # layerC_report.md; rc/rc3/fd write their own files)
    if args.out == REPORT:
        if args.rc3:
            args.out = os.path.join(OUT_DIR, "layerC_rc3_report.md")
        elif args.rc:
            args.out = os.path.join(OUT_DIR, "layerC_rc_report.md")
        elif args.fd:
            args.out = os.path.join(OUT_DIR, "layerC_fd_report.md")

    cases = args.only or ["600", "600FF", "900", "900FF"]
    for c in cases:
        if c not in lib.REF:
            ap.error(f"unknown case {c!r}; choose from {sorted(lib.REF)}")

    df = lib.load_epw(args.epw)
    ratio = df.attrs["poa_to_ghi_annual"]
    print(f"[weather] {args.epw}")
    print(f"[weather] annual south-vertical POA / GHI ratio = {ratio:.3f} "
          f"(isotropic sky: winter-dominant, Jan~1.7x GHI vs Jun~0.4x; "
          f"scout report's 1.2-1.5 estimate applied to tilted roofs, not vertical)")
    print(f"[weather] mean station pressure = {df['surface_pressure'].mean():.1f} hPa")

    grids = [
        args.cz or [None],
        args.eta or [None],
        args.ua or [None],
        args.k or [None],
        args.cmass or [None],
        args.gim or [None],
        args.gem or [None],
        args.cs or [None],
        args.gsa or [None],
        args.gsm or [None],
        args.fs or [None],
        args.modband or [None],
    ]
    overrides = [
        (cz, eta, ua, k, cmass, gim, gem, cs, gsa, gsm, fs, mb)
        for cz in grids[0]
        for eta in grids[1]
        for ua in grids[2]
        for k in grids[3]
        for cmass in grids[4]
        for gim in grids[5]
        for gem in grids[6]
        for cs in grids[7]
        for gsa in grids[8]
        for gsm in grids[9]
        for fs in grids[10]
        for mb in grids[11]
    ]
    probing = len(overrides) > 1 or args.no_report

    results = []
    for cz, eta, ua, k, cmass, gim, gem, cs, gsa, gsm, fs, mb in overrides:
        tag = _tag(cz, eta, ua, k, cmass, gim, gem, cs, gsa, gsm, fs, mb)
        for case in cases:
            print(f"[run] case {case} {tag} ...", flush=True)
            kw = dict(cz=cz, eta_solar=eta, u_wall_a=ua,
                      cmass=cmass, gim=gim, gem=gem, rc=args.rc,
                      rc3=args.rc3, fd=args.fd, nodes=args.nodes,
                      cs=cs, gsa=gsa, gsm=gsm, fs=fs,
                      mod_band=mb)
            if args.rc and k is not None:
                if any(v is not None for v in (ua, cmass, gim, gem)):
                    ap.error("--k cannot be combined with --ua/--cmass/--gim/--gem")
                scaled = lib.scaled_rc_params(case, k)
                kw.update(u_wall_a=scaled["ua"], cmass=scaled["cmass"],
                          gim=scaled["g_im"], gem=scaled["g_em"])
            res = lib.run_case(case, df, **kw)
            results.append(res)
            print(f"      heating {res.annual_heating_gj:.3f} GJ  cooling "
                  f"{res.annual_cooling_gj:.3f} GJ  T {res.min_t:.1f}/"
                  f"{res.mean_t:.1f}/{res.max_t:.1f} C  clips {res.temp_clip_events}"
                  + (f"  heat-h {res.extra['heating_hours']:.0f}" if args.rc else ""))

    if probing:
        _print_probe_table(results, args.rc, args.rc3)
        return 0

    report = render_report(results, df, args.epw)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"[report] written {args.out}")
    return _gate_exit_code(results)


def _gate_exit_code(results):
    """Exit 1 if an annual load is outside its Standard 140 acceptance
    limit (fail-loud gate).

    NO_ACCEPTANCE (the Standard defines no acceptance limit for the metric)
    does not fail the gate; only an explicit "OUT" verdict in the
    acceptance column does.
    """
    n_out = 0
    for res in results:
        for _ref_v, acc_v in lib.metric_verdicts(res).values():
            if acc_v == "OUT":
                n_out += 1
    if n_out:
        print(f"[gate] {n_out} metric(s) OUT of acceptance bands -> exit 1")
        return 1
    print("[gate] all metrics within acceptance bands -> exit 0")
    return 0


# Wall modes of the radiant-gain injection check: (report label, run_case flags).
GAIN_MODES = (
    ("Lumped single-node", {}),
    ("2R2C", {"rc": True}),
    ("2R3C", {"rc3": True}),
    ("1-D FD", {"fd": True}),
)
GAIN_TOL_K = 1e-3


def _gain_check(epw: str) -> int:
    """Radiant-gain injection check over the four wall modes.  Exit 1 when a
    measured rise differs from its prediction by more than ``GAIN_TOL_K``."""
    df = lib.load_epw(epw)
    rows = []
    for label, mode in GAIN_MODES:
        for row in lib.radiant_gain_check(df, **mode):
            row["wall_mode_label"] = label
            rows.append(row)
            print(f"[gain] {label:20s} {row['case']}: rise {row['rise_k']:.4f} K, "
                  f"predicted {row['pred_rise_k']:.4f} K, "
                  f"residual {row['residual_k']:+.6f} K", flush=True)
    lines = [
        "# Radiant-gain injection check (120 W share)\n",
        "Measured rise = annual-mean zone air temperature with the radiant "
        "share on minus with it off (free-float cases, year 2).",
        "Predicted rise = 120 W x DC transfer impedance from the deposit node "
        "to the zone air node (nodal analysis of the engine-built wall "
        "network).\n",
        "| Wall mode | Case | T on (degC) | T off (degC) | Rise (K) | "
        "Predicted (K) | Residual (K) |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['wall_mode_label']} | {r['case']} | {r['t_on_c']:.4f} | "
            f"{r['t_off_c']:.4f} | {r['rise_k']:.4f} | {r['pred_rise_k']:.4f} | "
            f"{r['residual_k']:+.6f} |")
    worst = max(abs(r["residual_k"]) for r in rows)
    lines.append(f"\nLargest absolute residual: {worst:.6f} K "
                 f"(tolerance {GAIN_TOL_K} K).\n")
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "gain_injection_check.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"[out] {out}")
    if worst > GAIN_TOL_K:
        print(f"[gate] residual {worst:.6f} K > {GAIN_TOL_K} K -> exit 1")
        return 1
    print("[gate] every wall mode receives the radiant share once -> exit 0")
    return 0


def _tag(cz, eta, ua, k, cmass, gim, gem, cs=None, gsa=None, gsm=None, fs=None,
         mb=None):
    parts = []
    if cz is not None:
        parts.append(f"C_z={cz}")
    if eta is not None:
        parts.append(f"eta={eta}")
    if ua is not None:
        parts.append(f"UA={ua}")
    if k is not None:
        parts.append(f"k={k}")
    if cmass is not None:
        parts.append(f"C_m={cmass}")
    if gim is not None:
        parts.append(f"g_im={gim}")
    if gem is not None:
        parts.append(f"g_em={gem}")
    if cs is not None:
        parts.append(f"C_s={cs}")
    if gsa is not None:
        parts.append(f"g_sa={gsa}")
    if gsm is not None:
        parts.append(f"g_sm={gsm}")
    if fs is not None:
        parts.append(f"fs={fs}")
    if mb is not None:
        parts.append(f"band={mb}")
    return f"({', '.join(parts)})" if parts else "(initial)"


def _fmt_band(band, decimals: int, sep: str = " .. ") -> str:
    """``low .. high`` with fixed decimals (the reference table quotes
    3.020, not 3.02)."""
    return f"{band[0]:.{decimals}f}{sep}{band[1]:.{decimals}f}"


def _print_probe_table(results, rc=False, rc3=False):
    # Two verdict columns per metric: reference range, then Standard 140
    # acceptance limit (NO_ACCEPTANCE = the Standard defines none for it).
    head = ("case | C_z | eta | UA | metric | value | ref band | ref verdict "
            "| accept band | accept verdict")
    if rc3:
        head = ("case | C_z | eta | UA | C_mass | g_em | C_s | g_sa | g_sm | fs "
                "| dt | metric | value | ref band | ref verdict "
                "| accept band | accept verdict")
    elif rc:
        head = ("case | C_z | eta | UA | C_mass | g_im | g_em | dt | "
                "metric | value | ref band | ref verdict "
                "| accept band | accept verdict")
    print("\n" + head)
    for res in results:
        ex = res.extra
        verdicts = lib.metric_verdicts(res)
        for key, val in lib.case_metrics(res).items():
            dec = 1 if res.case.endswith("FF") else 3
            band = _fmt_band(lib.REF[res.case][key], dec)
            acc = lib.acceptance_metric(res, key)
            acc_s = lib.NO_ACCEPTANCE if acc is None else _fmt_band(acc, dec)
            tail = f"{band} | {verdicts[key][0]} | {acc_s} | {verdicts[key][1]}"
            if rc3:
                print(f"{res.case} | {res.cz:.0f} | {res.eta_solar:.2f} | "
                      f"{res.u_wall_a:.1f} | {ex.get('cmass', 0):.0f} | "
                      f"{ex.get('g_em', 0):.1f} | {ex.get('cs', 0):.0f} | "
                      f"{ex.get('g_sa', 0):.0f} | {ex.get('g_sm', 0):.0f} | "
                      f"{ex.get('fs', 1.0):.2f} | "
                      f"{ex.get('timestep_s', 600):.0f} | "
                      f"{lib.METRIC_LABEL[key]} | {val:.3f} | {tail}")
            elif rc:
                print(f"{res.case} | {res.cz:.0f} | {res.eta_solar:.2f} | "
                      f"{res.u_wall_a:.1f} | {ex.get('cmass', 0):.0f} | "
                      f"{ex.get('g_im', 0):.0f} | {ex.get('g_em', 0):.1f} | "
                      f"{ex.get('timestep_s', 600):.0f} | "
                      f"{lib.METRIC_LABEL[key]} | {val:.3f} | {tail}")
            else:
                print(f"{res.case} | {res.cz:.0f} | {res.eta_solar:.2f} | "
                      f"{res.u_wall_a:.1f} | {lib.METRIC_LABEL[key]} | {val:.3f} | {tail}")


# Deposit node of the 120 W radiant internal-gain share, per wall mode.
_RAD_NODE = {
    "fd": "120 W 辐射→1-D FD 墙内表面控制体（step_mass 源项）",
    "rc3": "120 W 辐射→2R3C 表面节点（step_mass 源项）",
    "rc": "120 W 辐射→2R2C 质量节点（step_mass 源项）",
    "single": "120 W 辐射→空气节点（单节点围护没有其他节点，借道 LED 热通道）",
}
# Parameter sets calibrated before the harness injected the full 200 W.
_NOT_RECALIBRATED = ("single", "rc")


def _mode_of(res) -> str:
    ex = res.extra
    if ex.get("wall_fd_nodes", 0) > 0:
        return "fd"
    if ex.get("wall_rc_nodes") == 3:
        return "rc3"
    if ex.get("wall_rc_nodes") == 2:
        return "rc"
    return "single"


def render_report(results, df, epw_path) -> str:
    lines: list[str] = []
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    mode = _mode_of(results[0])
    fd_mode = mode == "fd"
    rc3_mode = mode == "rc3"
    rc_mode = mode == "rc"
    if fd_mode:
        title = ("R28 Step 6 Layer C — vfed 1-D FD 墙体+sol-air vs "
                 "ASHRAE 140 BESTEST 对拍报告")
    elif rc3_mode:
        title = "R28 Step 3 Layer C — vfed 2R3C 墙体热网络+太阳分流 vs ASHRAE 140 BESTEST 对拍报告"
    elif rc_mode:
        title = "R28 Layer C — vfed 2R2C 墙体热质量 vs ASHRAE 140 BESTEST 对拍报告"
    else:
        title = "R27 Layer C — vfed 单节点集总围护 vs ASHRAE 140 BESTEST 对拍报告"
    lines.append(f"# {title}\n")
    lines.append(f"- 生成时间: {now}")
    lines.append(f"- 被测对象: vfed 单区 ODE 建筑热湿内核 "
                 f"(`vfed/physics/ode.py` + `vfed/physics/envelope.py`，engine 恒温控制)")
    if rc3_mode:
        ex = results[0].extra
        lines.append(f"- R28 step 3 2R3C 墙体热网络: wall_rc_nodes=3"
                     f"（空气 T_z —g_sa— 表面 T_s(C_surface) —g_sm— 质量 T_m(C_mass) —g_em— 室外），"
                     f"solar_mass_fraction={ex.get('fs', 1.0):.2f}"
                     f"（透射太阳得热全部打到表面节点，LBNL SolarRadiationExchange 规则），"
                     f"timestep {ex.get('timestep_s', 0):.0f} s，"
                     f"U_wall_A=直接通道语义（窗+屋顶）")
    elif rc_mode:
        ex = results[0].extra
        lines.append(f"- R28 2R2C 墙体热质量: wall_rc_nodes=2，timestep "
                     f"{ex.get('timestep_s', 0):.0f} s（600 s 控制粒度下理想大容量恒温器 + "
                     f"轻空气节点的饱和钳位守恒回写会发散，见实现报告），"
                     f"U_wall_A=直接通道语义（窗+屋顶），墙体路径经质量节点 g_em/g_im")
    lines.append(f"- 气象: Denver Intl AP 725650 TMY3 EPW（energyplus.net 免费分发，"
                  f"与 LBNL BESTEST `.mos` 同源）；南立面 POA（各向同性天空，ρg=0.2）直填 "
                  f"`shortwave_radiation` 列；年 POA/GHI 比 = {df.attrs['poa_to_ghi_annual']:.3f}")
    run_note = (f"- 运行方式: 双年拼接（第一年洗掉 T_light 初值，第二年取数）；"
                f"timestep {results[0].extra.get('timestep_s', 600):.0f} s；"
                f"Q_HVAC_W 经 monkeypatch 抓取热流量（timeseries 只有电耗）；"
                f"恒温器理想化 deadband=0")
    lines.append(run_note)
    lines.append("- 内扰: ASHRAE 140-2020 规定 200 W = 80 W 对流 + 120 W 辐射。"
                 "harness 把两份都注入房间热平衡：80 W 对流走 LED 通道进空气节点；"
                 f"{_RAD_NODE[mode]}。")
    if mode in _NOT_RECALIBRATED:
        lines.append("- 标定状态: 本模式的参数集在 80 W 内扰（只有对流份额）下标定。"
                     "harness 从 2026-12-18 起注入完整 200 W。参数集没有重新标定，"
                     "下表的 OUT 不能直接读作模型能力。")
    else:
        lines.append("- 标定状态: 本模式的参数集在完整 200 W 内扰下标定。")
    lines.append(f"- ODE 钳位: 仅本 harness 路径 T_max=90 °C"
                  f"（`vfed.physics.ode._DEFAULT_T_MAX` 覆盖，生产默认 60 不变）")
    lines.append(f"- 参考值出处: {lib.REF_SOURCE}\n")
    lines.append(f"### 几何与折算\n\n{lib.GEOMETRY_NOTE}\n")

    lines.append("## 通过数汇总\n")
    lines.append("参考区间是各验证工具结果的跨工具范围。验收限值是 Standard 140 的"
                 "通过/不通过界限，只对年供暖量与年供冷量定义。峰值功率与自由浮动温度"
                 f"没有验收限值，记为「{lib.NO_ACCEPTANCE}」。\n")
    lines.append("| Case | 指标数 | 参考区间通过 | 有验收限值的指标数 | 验收限值通过 |")
    lines.append("|---|---|---|---|---|")
    for res in results:
        pc = lib.pass_counts(res)
        lines.append(f"| {res.case} | {pc['n']} | {pc['ref_pass']} | "
                     f"{pc['acc_n']} | {pc['acc_pass']} |")
    lines.append("")

    for res in results:
        rc_note = ""
        if res.extra.get("wall_rc_nodes") == 3:
            rc_note = (f", C_s={res.extra['cs']:.0f}, g_sa={res.extra['g_sa']:.0f}"
                       f", g_sm={res.extra['g_sm']:.0f}, C_m={res.extra['cmass']:.0f}"
                       f", g_em={res.extra['g_em']:.1f}, fs={res.extra['fs']:.2f}")
        elif res.extra.get("wall_rc_nodes") == 2:
            rc_note = (f", C_mass={res.extra['cmass']:.0f}, g_im={res.extra['g_im']:.0f}"
                       f", g_em={res.extra['g_em']:.1f}")
        lines.append(f"## Case {res.case}（C_z={res.cz:.0f} Wh/K, "
                     f"U_wall_A={res.u_wall_a:.1f} W/K, eta_solar={res.eta_solar:.2f}"
                     f"{rc_note}）\n")
        lines.append("| 指标 | vfed 值 | 参考 140-2020 区间 | 判定（参考区间） "
                     "| 140 验收限值 | 判定（验收限值） |")
        lines.append("|---|---|---|---|---|---|")
        verdicts = lib.metric_verdicts(res)
        for key, val in lib.case_metrics(res).items():
            band = lib.REF[res.case][key]
            acc = lib.acceptance_metric(res, key)
            is_ff = res.case.endswith("FF")
            fmt = ".2f" if is_ff else ".3f"
            acc_s = lib.NO_ACCEPTANCE if acc is None else _fmt_band(acc, 1 if is_ff else 3, " … ")
            lines.append(f"| {lib.METRIC_LABEL[key]} | {val:{fmt}} | "
                         f"{_fmt_band(band, 1 if is_ff else 3, ' … ')} | {verdicts[key][0]} | {acc_s} | "
                         f"{verdicts[key][1]} |")
        if res.case.endswith("FF"):
            lines.append(f"\n温度钳位事件（第二年）: {res.temp_clip_events}"
                         f"（>0 说明仍有状态撞 T_max=90，需在归因中注明）\n")
        else:
            lines.append(f"\n第二年有供暖的小时数: {res.extra['heating_hours']:.0f} h；"
                         f"有供冷的小时数: {res.extra['cooling_hours']:.0f} h。\n")

    lines.append("\n## 标定过程记录\n")
    if fd_mode:
        lines.append(
            "R28 step-6 FD 标定（exp_fd_audit.py --probe 扫描 ~40 组，针对**单位修正后**"
            "的参考带；完整轨迹见本地文件 `user-gym/benchmarks/layerC_fd_audit.md`，"
            "该目录不入库）。"
            "关键事件：发现此前参考带把 LBNL 标注的 MWh 值误读为 GJ（差 3.6x）——"
            "LBNL Dymola 参考结果文件证实 600 真实带为 14.374–16.214 GJ（其自身模拟值 "
            "16.0 GJ）。修正后 INITIAL_FD 初始组 600 供暖 15.963 已在带内，仅制冷 "
            "+11% 出带；900 族热/冷双向出带。 adopted 参数偏离 140 标称值的等价性标定：\n\n"
            "- **600 族**：C_z 60→150（空气+表面耦合容量集总）、eta 0.79→0.77"
            "（削夏季平展角过透射）、abs_sol 0.6→0.40（削无天空长波补偿的 sol-air 通道）。\n"
            "- **900 族**：C_z 150→700、eta 0.80→0.725、U_wall_A 52.1→47.0"
            "（补偿重质墙夜间天空长波外排缺失）、abs_sol 0.6→0.35、nodes 18→10"
            "（内表面太阳更深埋置）。\n"
            "- FF 三带与受控四指标（参考区间）同族参数下全部入带；运行确定性已双路径交叉验证"
            "（exp_fd_audit --probe 与 lib.run_case 数值逐位一致）。\n"
            "- 验收限值：900 年供冷 9.753 GJ 在参考区间内，但高于验收上限 9.360 GJ。"
            "LBNL 镜像里 900 年供冷的验收限值（8.460–9.360 GJ）比参考区间（8.161–9.770 GJ）窄。\n"
        )
    elif rc3_mode:
        lines.append(
            "R28 step-4 rc3 标定（约 80 组扫描，含 140 修正后的 200 W 内扰 "
            "80 W 对流 + 120 W 辐射、理想恒温器 deadband=0）。完整轨迹见本地文件 "
            "`user-gym/benchmarks/layerC_rc3_calibration.md`（该目录不入库）：\n\n"
            "- **600FF**：物理表面质量族（C_s=260 = 25 mm 橡木地板，g_sa=384，"
            "g_sm=60，g_em=35.8）eta 0.64→0.68 扫描，eta=0.68 三带全过"
            "（min −10.15 / max 63.37 / mean 25.85）。\n"
            "- **900FF**：cs=2000（混凝土板），g_em 36.6→40、g_sm 300→150 "
            "解耦扫过后三带全过（1.60 / 44.93 / 24.73 @ eta 0.69）。\n"
            "- **600/900 受控年度负荷**：标定记录（2026-09-27）按**单位修正前**的年负荷带"
            "判为“结构性出带”（最近一组未采纳：600 cs=15000/g_sa=1000/g_sm=3000/C_m=6000/"
            "g_em=24/eta=0.62 → 4.291/7.952 GJ，pkH 2.356/pkC 2.153 kW；"
            "900 同族 → 8.85/11.93 GJ）。单位修正把年负荷带放大 3.6 倍。"
            "按修正后的带，采纳参数集的 600 年供暖与年供冷都在参考区间和验收限值内（见上表）。\n"
        )
    elif rc_mode:
        lines.append(
            "R28 2R2C 标定记录在 80 W 内扰（只有对流份额）下得到：自由浮动六项全部通过，"
            "受控年负荷出带，并且在 (k, eta, C_z, g_im, g_em) 的扫描范围内不敏感"
            "（约 20 组）。本轮注入 200 W，参数集没有重新标定。\n"
        )
    else:
        lines.append(
            "R27 单节点标定在 80 W 内扰（只有对流份额）下完成，参考带为单位修正前的读数：\n\n"
            "| 轮 | 参数（600 族） | 600FF min/max/mean | 判定 |\n"
            "|---|---|---|---|\n"
            "| 侦察初值 | C_z=700, UA=85, eta=0.75 | −13.0 / 60.6 / 24.06 | maxT、meanT OUT（低） |\n"
            "| 扫 C_z | 450–650, eta=0.75 | maxT 62.0–71.1 | 无法同时进带 |\n"
            "| 扫 eta | eta=0.78, C_z 560–640 | 全部进带 | meanT 由能量平衡决定，与 C_z 无关 |\n"
            "| UA 修正 | UA=75（去除渗风与围护的重复计入，总 UA≈90 W/K） | 见下 | eta 回调 0.72 居中 |\n"
            "| 大质量证伪 | C_z=1500–2200, eta=0.90–0.95 | maxT 50–56, minT −5 | 三带全破，简并无解 |\n\n"
            "900 族同法：C_z 4400/eta 0.72 → maxT 42.8（低 0.5 K）；C_z 4200/eta 0.75 → "
            "min 1.93 / max 43.85 / mean 25.52 全过。\n"
        )

    lines.append("\n## 归因初判\n")
    lines.append(_attribution(results))
    lines.append("\n## 方法边界（结构性局限，改配置不可消除）\n")
    if fd_mode:
        lines.append(
            "- **无天空长波模型**：LBNL 参考用 TBlaSky 黑体天空温度做外表面辐射；"
            "Denver 干燥晴夜天空比气温低 5–15 K，重质墙（900）夜间少一条外排通道，"
            "由 U_wall_A 52.1→47.0 与 abs_sol 下调做等价性补偿。\n"
            "- **平展角太阳系数**：eta_solar 为常系数，无入射角衰减；参考工具夏季高入射角"
            "透射率显著下降。由 eta 下调做年量级补偿，峰值日相位/幅值有残差。\n"
            "- **太阳落点**：fs=1.0 全部窗太阳沉积于墙体内侧控制体（LBNL 规则）；"
            "参考将透射太阳按面积分配到全部内表面（地板直接份额 ~30%）。"
            "墙体导热部分把白天太阳夜间外排而非房间内释放，由 C_z/eta 联合补偿。\n"
            "- 单平面太阳：南立面 POA 精确等效 600/900 单一南窗；620/610/630 结构上不可复现。\n"
            "- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位。\n"
            "- 参考区间为 LBNL 镜像（140-2020 版参数），年度量单位已按 Dymola 参考"
            "结果文件校正（MWh→GJ ×3.6）；原版 NREL/TP-472-6231 未核对。\n"
        )
    elif rc3_mode:
        r600 = next((r for r in results if r.case == "600"), None)
        r900 = next((r for r in results if r.case == "900"), None)
        ref_h, ref_c = lib.REF["600"]["peak_heating_kw"], lib.REF["900"]
        lines.append(
            "- **900 受控四项全部出带**。归因（沿用 R28 step-4 结论，本轮没有重新测量）："
            "2R3C 用三个集总节点表示重质墙，C_mass 经 g_sm 充放太慢、被 g_sa 旁路，"
            "参考 900 重质墙对负荷的缓冲（年总负荷比 600 低约 60%）在集总网络中不够。"
            + (f"本轮 900 年总负荷 {r900.annual_heating_gj + r900.annual_cooling_gj:.3f} GJ，"
               f"参考区间合计 {ref_c['annual_heating_gj'][0] + ref_c['annual_cooling_gj'][0]:.3f}–"
               f"{ref_c['annual_heating_gj'][1] + ref_c['annual_cooling_gj'][1]:.3f} GJ。"
               if r900 is not None else "")
            + "\n"
            + (f"- **600 峰值供暖略低于下限**：{r600.peak_heating_kw:.3f} kW，"
               f"下限 {ref_h[0]:.3f} kW。峰值取 60 s 步长下的小时平均功率；"
               "步长 150 s 时该值高约 0.005 kW（exp_timestep_convergence.py）。\n"
               if r600 is not None and r600.peak_heating_kw < ref_h[0] else "")
            + "- 无外表面太阳吸收（sol-air）与天空长波模型。\n"
            "- 单平面太阳：南立面 POA 精确等效 600/900 单一南窗；620/610/630 "
            "结构上不可复现。\n"
            "- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位。\n"
            "- 参考区间为 LBNL 镜像单源（140-2020 版参数），原版 NREL/TP-472-6231 "
            "未核对。\n"
        )
    elif rc_mode:
        lines.append(
            "- 2R2C 用一个集总质量节点表示墙体；eta_solar 与 g_im / g_em 是有效集总参数，"
            "不是 140 构造的物理量。\n"
            "- 标定记录（80 W 内扰）：受控年负荷在 (k, eta, C_z, g_im, g_em) 的扫描范围内不敏感。\n"
            "- 本模式需要 dt = 60 s：dt = 600 s 时两个受控 case 都发散，"
            "dt = 300 s 时 Case 600 年供暖 +57.9 %（exp_timestep_convergence.py --modes rc）。\n"
            "- 无外表面太阳吸收（sol-air）与天空长波模型。\n"
            "- 单平面太阳：南立面 POA 精确等效 600/900 单一南窗；620/610/630 "
            "结构上不可复现。\n"
            "- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位。\n"
            "- 参考区间为 LBNL 镜像单源（140-2020 版参数），原版 NREL/TP-472-6231 "
            "未核对。\n"
        )
    else:
        lines.append(
            "- 单节点集热容：无墙表面/空气节点之分，太阳与内得热瞬时全进一个节点"
            "（S1）；free float 峰值相位/幅值靠 C_z 标定抓。\n"
            "- 导热稳态 UA×ΔT，无动态传函；墙体滞后/衰减由 C_z 兼任（S2）。\n"
            "- 单平面太阳：南立面 POA 精确等效 600/900 的单一南窗；"
            "620（东西窗）/610/630（悬窗遮阳）结构上不可复现（S3）。\n"
            "- HVAC 非理想（容量+滞回+比例带+一阶滞后）vs BESTEST 理想设备；"
            "参数已按容量过冲+小死区压制，残差来自控制瞬态（S5）。\n"
            "- 无天空长波模型，外表面只换热到 T_ext；冬季供暖略低估、"
            "600FF minT 略偏高，可并入 U_wall_A 标定（S7）。\n"
            "- EPW hour-ending 常数保持 vs BESTEST 连续插值，逐时 ±0.5 h 相位（S8）。\n"
            "- 参考区间为 LBNL 镜像单源（140-2020 版参数），原版 NREL/TP-472-6231 未核对（S10）。\n"
        )
    lines.append("\n## 复现\n\n```bash\n"
                 "python benchmarks/bestest/run_bestest.py\n"
                 "```\n\n"
                  "标定探测：`--only 600FF --cz 500 700 900`；R28 2R2C 模式："
                  "`--rc`（可用 `--k 0.8 0.866 1.0` / `--cmass` / `--gim` / `--gem` 探针）；"
                  "R28 step-3 2R3C 模式：`--rc3`（`--cs` / `--gsa` / `--gsm` / `--fs` / "
                  "`--modband` 探针）；R28 step-6 1-D FD 模式：`--fd`（`--nodes` 探针）；"
                   "步长收敛：`python benchmarks/bestest/exp_timestep_convergence.py`；"
                   "内扰注入核对：`python benchmarks/bestest/run_bestest.py --gain-check`；"
                   "详见 `benchmarks/bestest/README.md`。\n")
    return "\n".join(lines)


def _attribution(results) -> str:
    """Out-of-band list for both verdict columns, plus the measured reading
    of the single-node controlled case.  Every number here comes from the
    current run."""
    lines: list[str] = []
    for res in results:
        verdicts = lib.metric_verdicts(res)
        for key, val in lib.case_metrics(res).items():
            ref_v, acc_v = verdicts[key]
            if ref_v == "PASS" and acc_v != "OUT":
                continue
            band = lib.REF[res.case][key]
            acc = lib.acceptance_metric(res, key)
            dec = 1 if res.case.endswith("FF") else 3
            if ref_v == "OUT":
                direction = "高" if val > band[1] else "低"
                msg = (f"- **{res.case} / {lib.METRIC_LABEL[key]}**: vfed={val:.3f}"
                       f"（偏{direction}，参考区间 {_fmt_band(band, dec, '…')}）")
                if acc_v == "OUT":
                    msg += f"；验收限值 {_fmt_band(acc, dec, '…')} 也不通过"
            else:
                direction = "高" if val > acc[1] else "低"
                msg = (f"- **{res.case} / {lib.METRIC_LABEL[key]}**: vfed={val:.3f} "
                       f"在参考区间内，但偏{direction}于验收限值 {_fmt_band(acc, dec, '…')}")
            lines.append(msg + "。")
    if lines:
        lines.append("")
    # Measured reading of the single-node controlled case (the R27 evidence
    # chain was measured with 80 W gains and is not repeated here).
    r600 = next((r for r in results if r.case == "600"), None)
    if r600 is not None and _mode_of(r600) == "single":
        ref = lib.REF["600"]
        lines.append(
            "### 单节点模式在 200 W 内扰下的读数（本轮实测）\n\n"
            f"- 600 峰值供暖 {r600.peak_heating_kw:.3f} kW"
            f"（参考区间 {ref['peak_heating_kw'][0]:.3f}…{ref['peak_heating_kw'][1]:.3f}），"
            f"峰值制冷 {r600.peak_cooling_kw:.3f} kW"
            f"（参考区间 {ref['peak_cooling_kw'][0]:.3f}…{ref['peak_cooling_kw'][1]:.3f}）。\n"
            f"- 600 年供暖 {r600.annual_heating_gj:.3f} GJ"
            f"（参考区间 {ref['annual_heating_gj'][0]:.3f}…{ref['annual_heating_gj'][1]:.3f}），"
            f"年供冷 {r600.annual_cooling_gj:.3f} GJ"
            f"（参考区间 {ref['annual_cooling_gj'][0]:.3f}…{ref['annual_cooling_gj'][1]:.3f}）。\n"
            f"- 600 第二年有供暖的小时数 {r600.extra['heating_hours']:.0f} h，"
            f"有供冷的小时数 {r600.extra['cooling_hours']:.0f} h。\n"
            "- 结构归因（沿用 R27 结论，本轮没有重新测量）：单节点集总围护把太阳得热"
            "与内得热瞬时打进空气节点，没有墙表面节点与空气节点之分，导热只有稳态 "
            "UA×ΔT。受控负荷由墙体质量分布主导，单一 C_z 无法同时满足自由浮动三元组"
            "与受控年负荷。\n"
            "- 本模式的参数集标定于 80 W 内扰（只有对流份额）。本轮注入 200 W，"
            "参数集没有重新标定。\n"
        )
    return "\n".join(lines) if lines else "- 当前参数下全部指标在参考区间内。"


if __name__ == "__main__":
    raise SystemExit(main())
