"""Inventory-cap sensitivity of the dehumidifier electricity (validation W2).

Question: ``_limit_removal_by_inventory`` (``vfed/design/engine.py``) caps
the NOMINAL moisture removal of the dehumidifier (DEH) and of the HVAC coil
at the vapour the room air can actually yield, but the compressor power
stays at the value the device step computed for the uncapped demand.  How
much dehumidifier electricity would be re-booked if the compressor power
followed the cap?

Method: ONE full-year run on the default behaviour.  The hourly ledger
(``result.moisture_timeseries``) carries the sub-step products
``P_deh_comp_W`` (compressor power while ON) and ``P_deh_comp_scaled_W``
(compressor power x ``removal_scale``), so the counterfactual is exact
post-processing on the baseline trajectory:

    E_now = E_fan + sum(P_deh_comp_W)          [kWh, fan unchanged]
    E_cf  = E_fan + sum(P_deh_comp_scaled_W)

The counterfactual does NOT re-simulate the room: temperature, humidity,
utilization and the HVAC load stay those of the baseline run.  A re-run
with scaled power would also change the room state (less condenser heat),
which is the phase-2e model change and out of scope here.  No engine switch
exists for it and none is added.  Default behaviour is not modified.

Usage (from the repo root):

    python benchmarks/moisture_balance/run_inventory_cap_sensitivity.py
    python benchmarks/moisture_balance/run_inventory_cap_sensitivity.py --preset 609 --cache weather_cache

Outputs (``out/`` under the script directory):

    cap_sensitivity.csv       difference table (one row per metric)
    cap_sensitivity.json      all numbers of the run
    cap_sensitivity.md        report (Chinese)
    moisture_timeseries.csv   hourly ledger of the run + legacy context columns

Every ledger-vs-summary cross-check below raises on mismatch; no value is
substituted.
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from vfed.design.engine import DesignEngine  # noqa: E402
from vfed.design.engine_loop import MOISTURE_COLUMNS  # noqa: E402
from vfed.design.presets import PRESETS  # noqa: E402

OUT_DIR = os.path.join(HERE, "out")
DEFAULT_PRESET = "609"
DEFAULT_CACHE = "weather_cache"
LEGACY_CONTEXT_COLUMNS = ("T_z", "RH_z", "load_kw", "E_deh_Wh", "E_hvac_Wh")
# summary scalars are rounded; the ledger sums must land inside the rounding
# interval (kWh: 2 dp, kg: 1 dp / 3 dp, ratio: 4 dp)
TOL_KWH = 0.0051
TOL_KG_1DP = 0.051
TOL_KG_3DP = 0.00051
TOL_RATIO = 0.000051


def _resolve_cache(cache: str) -> str:
    return cache if os.path.isabs(cache) else os.path.join(REPO, cache)


def run_baseline(preset: str, cache: str):
    project = PRESETS[preset]["factory"]()
    result = DesignEngine(cache_dir=cache).run(project)
    led = result.moisture_timeseries
    missing = [c for c in MOISTURE_COLUMNS if c not in led]
    if missing:
        raise RuntimeError(f"result.moisture_timeseries lacks ledger columns {missing}")
    return project, result


def _check(name: str, got: float, want: float, tol: float) -> None:
    if abs(got - want) > tol:
        raise RuntimeError(f"ledger/summary mismatch for {name}: {got!r} vs {want!r} (tol {tol})")


def evaluate(project, result) -> dict:
    led = {c: np.asarray(result.moisture_timeseries[c], dtype=float) for c in MOISTURE_COLUMNS}
    ts = result.timeseries
    summary = summary_of(result)
    e_deh_wh = np.asarray(ts["E_deh_Wh"], dtype=float)
    # ledger power columns are hourly means in W, so W x 1 h = Wh
    comp_wh = led["P_deh_comp_W"]
    scaled_wh = led["P_deh_comp_scaled_W"]
    fan_wh = e_deh_wh - comp_wh
    if (fan_wh < -1e-9).any():
        raise RuntimeError("DEH fan power is negative in some hour (E_deh_Wh < P_deh_comp_W)")

    e_now = float(e_deh_wh.sum()) / 1000.0
    e_comp = float(comp_wh.sum()) / 1000.0
    e_scaled = float(scaled_wh.sum()) / 1000.0
    e_fan = float(fan_wh.sum()) / 1000.0
    e_cf = e_fan + e_scaled

    deh_act = float(led["M_deh_kg"].sum())
    deh_nom = float(led["M_deh_nom_kg"].sum())
    coil_act = float(led["M_coil_kg"].sum())
    coil_nom = float(led["M_coil_nom_kg"].sum())
    deh_capped = deh_nom - deh_act
    coil_capped = coil_nom - coil_act

    # ── ledger vs summary cross-checks (fail fast) ──────────────────────
    perf = summary["dehumidifier_performance"]
    _check(
        "deh_comp_energy_kwh", e_comp, float(summary["deh_smer"]["deh_comp_energy_kwh"]), TOL_KWH
    )
    _check(
        "deh_total_energy_kwh", e_now, float(summary["deh_smer"]["deh_total_energy_kwh"]), TOL_KWH
    )
    _check("deh_actual_dehum_kg", deh_act, float(perf["deh_actual_dehum_kg"]), TOL_KG_1DP)
    _check("deh_nominal_dehum_kg", deh_nom, float(perf["deh_nominal_dehum_kg"]), TOL_KG_1DP)
    _check("hvac_actual_dehum_kg", coil_act, float(perf["hvac_actual_dehum_kg"]), TOL_KG_1DP)
    _check("hvac_nominal_dehum_kg", coil_nom, float(perf["hvac_nominal_dehum_kg"]), TOL_KG_1DP)
    _check(
        "removal_limited_water_kg",
        deh_capped + coil_capped,
        float(perf["removal_limited_water_kg"]),
        TOL_KG_3DP,
    )
    _check("deh_utilization", deh_act / deh_nom, float(perf["deh_utilization"]), TOL_RATIO)

    # ── cap statistics from the HOURLY columns ──────────────────────────
    scale = led["removal_scale"]
    capped = scale < 1.0  # an hour with any capped sub-step has mean < 1
    n = len(scale)
    rh = np.asarray(ts["RH_z"], dtype=float)
    annual_kwh = float(summary["annual_energy_kwh"])
    annual_cf = annual_kwh - e_now + e_cf
    rated_smer = float(project.deh.smer)

    rows = [
        ("deh_comp_energy", "除湿机压缩机电量", "kWh", e_comp, e_scaled, True),
        ("deh_fan_energy", "除湿机风机电量", "kWh", e_fan, e_fan, False),
        ("deh_total_energy", "除湿机年电量（压缩机 + 风机）", "kWh", e_now, e_cf, True),
        (
            "deh_share",
            "除湿机占全楼用电比例",
            "%",
            100.0 * e_now / annual_kwh,
            100.0 * e_cf / annual_cf,
            True,
        ),
        ("building_energy", "全楼年用电", "kWh", annual_kwh, annual_cf, True),
        ("deh_utilization", "除湿机利用率（实际 ÷ 名义除湿量）", "-", deh_act / deh_nom, deh_act / deh_nom, False),
        (
            "coil_utilization",
            "盘管利用率（实际 ÷ 名义凝水）",
            "-",
            coil_act / coil_nom,
            coil_act / coil_nom,
            False,
        ),
        (
            "delivered_smer",
            "交付 SMER（实际除湿量 ÷ 压缩机电量）",
            "kg/kWh",
            deh_act / e_comp,
            deh_act / e_scaled,
            True,
        ),
        (
            "effective_smer",
            "有效 SMER（名义除湿量 ÷ 压缩机电量）",
            "kg/kWh",
            deh_nom / e_comp,
            deh_nom / e_scaled,
            True,
        ),
        ("rated_smer", "额定 SMER（配置值）", "kg/kWh", rated_smer, rated_smer, False),
        ("rh_max", "室内相对湿度最大值", "%", float(rh.max()), float(rh.max()), False),
        (
            "rh_p95",
            "室内相对湿度 95 分位",
            "%",
            float(np.percentile(rh, 95)),
            float(np.percentile(rh, 95)),
            False,
        ),
        ("rh_mean", "室内相对湿度平均值", "%", float(rh.mean()), float(rh.mean()), False),
        (
            "rh_exceed_hours",
            "室内相对湿度超设定的小时数",
            "h",
            float(summary["rh_exceed_hours"]),
            float(summary["rh_exceed_hours"]),
            False,
        ),
        (
            "rh_disease_risk_hours",
            "室内相对湿度达病害风险带的小时数",
            "h",
            float(summary["rh_disease_risk_hours"]),
            float(summary["rh_disease_risk_hours"]),
            False,
        ),
    ]
    table = []
    for key, label, unit, base, cf, rebooked in rows:
        delta = cf - base
        table.append(
            {
                "metric": key,
                "label": label,
                "unit": unit,
                "baseline": base,
                "counterfactual": cf,
                "delta": delta,
                "delta_pct": (100.0 * delta / base) if base else float("nan"),
                # True: the metric is re-booked by the counterfactual.
                # False: identical by construction (post-processing does not
                # re-simulate the room state).
                "rebooked": rebooked,
            }
        )

    return {
        "n_hours": int(n),
        "table": table,
        "cap": {
            "capped_hours": int(capped.sum()),
            "capped_hours_pct": 100.0 * float(capped.sum()) / n,
            "capped_hours_deh_running": int((capped & (comp_wh > 0.0)).sum()),
            "deh_running_hours": int((comp_wh > 0.0).sum()),
            "hourly_scale_min": float(scale.min()),
            "hourly_scale_median_capped": float(np.median(scale[capped]))
            if capped.any()
            else float("nan"),
            "scale_energy_weighted": e_scaled / e_comp if e_comp > 0.0 else float("nan"),
            "deh_capped_water_kg": deh_capped,
            "deh_capped_share_pct": 100.0 * deh_capped / deh_nom if deh_nom > 0.0 else float("nan"),
            "coil_capped_water_kg": coil_capped,
            "coil_capped_share_pct": 100.0 * coil_capped / coil_nom
            if coil_nom > 0.0
            else float("nan"),
            "removal_limited_events_substeps": int(perf["removal_limited_events"]),
            "comp_energy_naive_hourly_product_kwh": float((comp_wh * scale).sum()) / 1000.0,
            "comp_energy_naive_overstatement_kwh": float((comp_wh * scale - scaled_wh).sum())
            / 1000.0,
        },
        "energy": {
            "deh_total_now_kwh": e_now,
            "deh_total_cf_kwh": e_cf,
            "deh_comp_now_kwh": e_comp,
            "deh_comp_cf_kwh": e_scaled,
            "deh_fan_kwh": e_fan,
            "building_now_kwh": annual_kwh,
            "building_cf_kwh": annual_cf,
        },
        "water": {
            "transp_kg": float(led["M_transp_kg"].sum()),
            "inf_kg": float(led["M_inf_kg"].sum()),
            "deh_act_kg": deh_act,
            "deh_nom_kg": deh_nom,
            "coil_act_kg": coil_act,
            "coil_nom_kg": coil_nom,
            "store_kg": float(led["M_store_kg"].sum()),
            "clip_kg": float(led["clip_water_kg"].sum()),
        },
    }


def summary_of(result) -> dict:
    return {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in result.summary.items()}


def _fmt(value: float, digits: int) -> str:
    return f"{value:.{digits}f}"


def _num(value: float, digits: int = 17) -> str:
    """CSV cell for a float ('' when not finite)."""
    value = float(value)
    return format(value, f".{digits}g") if math.isfinite(value) else ""


def write_csv_table(path: str, table: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "metric",
                "label",
                "unit",
                "baseline",
                "counterfactual",
                "delta",
                "delta_pct",
                "rebooked",
            ]
        )
        for row in table:
            w.writerow(
                [
                    row["metric"],
                    row["label"],
                    row["unit"],
                    _num(row["baseline"]),
                    _num(row["counterfactual"]),
                    _num(row["delta"]),
                    _num(row["delta_pct"]),
                    int(row["rebooked"]),
                ]
            )


# significant digits of the hourly CSV (inspection artifact; the bit-exact
# values live in result.moisture_timeseries)
HOURLY_CSV_DIGITS = 7


def write_timeseries_csv(path: str, result) -> list:
    led = result.moisture_timeseries
    ts = result.timeseries
    axes = ["hour_of_year", "month", "day", "hour_of_day"]
    cols = axes + list(LEGACY_CONTEXT_COLUMNS) + list(MOISTURE_COLUMNS)
    n = len(ts["T_z"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for i in range(n):
            row = []
            for col in cols:
                v = (ts if col in LEGACY_CONTEXT_COLUMNS else led)[col][i]
                row.append(int(v) if col in axes else _num(v, HOURLY_CSV_DIGITS))
            w.writerow(row)
    return cols


def write_report(path: str, preset: str, project, result, evals: dict, cache: str) -> None:
    t = {row["metric"]: row for row in evals["table"]}
    cap = evals["cap"]
    en = evals["energy"]
    wa = evals["water"]
    site = project.site
    attrs = getattr(result, "weather_attrs", {}) or {}
    now = _dt.date.today().isoformat()

    def row(key: str, digits: int) -> str:
        r = t[key]
        pct = _fmt(r["delta_pct"], 2) + " %" if r["rebooked"] else "0（不重算）"
        return (
            f"| {r['label']} | {r['unit']} | {_fmt(r['baseline'], digits)} | "
            f"{_fmt(r['counterfactual'], digits)} | {_fmt(r['delta'], digits)} | {pct} |"
        )

    comp = t["deh_comp_energy"]
    total = t["deh_total_energy"]
    naive = cap["comp_energy_naive_hourly_product_kwh"]
    over = cap["comp_energy_naive_overstatement_kwh"]
    src = wa["transp_kg"] + wa["inf_kg"]
    sink = wa["deh_act_kg"] + wa["coil_act_kg"]
    lines = [
        "# 库存封顶对比计算：除湿机压缩机功率按 scale 同比缩放",
        "",
        f"生成日期：{now}。本文件由 `run_inventory_cap_sensitivity.py` 生成。",
        f"预设：preset_{preset}（仓库默认行为，没有改任何默认值）。",
        f"站点：{site.city}（纬度 {site.lat:.2f}，经度 {site.lon:.2f}），年份 {site.year}。"
        f"天气来源：{attrs.get('weather_source', 'unknown')}。天气缓存目录：`{cache}`。",
        f"时长：{evals['n_hours']} 小时。",
        "",
        "## 1. 做了什么",
        "",
        "子步是引擎的物理时间步。默认每小时有 6 个子步。",
        "库存封顶是引擎的一步。室内水汽不够时，引擎按比例下调除湿机和空调盘管的名义除湿量。",
        "下调比例记为 scale，取值范围是 0 到 1。scale 等于 1 表示没有封顶。",
        "现状只缩除湿量，压缩机功率不缩。",
        "反事实是一个假设情景。在该情景里，压缩机功率跟随 scale 同比缩放，风机功率不变。",
        "本次只跑一次全年。反事实电量由逐时列后处理得到，没有第二次仿真。",
        "逐时列 `P_deh_comp_scaled_W` 是子步乘积（压缩机功率 × scale）的小时平均值。",
        "引擎默认行为没有改动。没有新增配置字段，也没有新增引擎开关。",
        "",
        "## 2. 结果",
        "",
        "利用率的定义是实际除湿量除以名义除湿量。",
        "SMER 的定义是每 kWh 压缩机电量对应的除湿量，单位是 kg/kWh。",
        "“不重算”表示该指标来自室内状态。后处理不重算室内状态，所以两列相同。",
        "",
        "| 指标 | 单位 | 现状 | 反事实 | 差值 | 差值 % |",
        "|---|---|---|---|---|---|",
        row("deh_comp_energy", 2),
        row("deh_fan_energy", 2),
        row("deh_total_energy", 2),
        row("deh_share", 2),
        row("building_energy", 2),
        row("deh_utilization", 4),
        row("coil_utilization", 4),
        row("delivered_smer", 3),
        row("effective_smer", 3),
        row("rated_smer", 2),
        row("rh_max", 2),
        row("rh_p95", 2),
        row("rh_mean", 2),
        row("rh_exceed_hours", 0),
        row("rh_disease_risk_hours", 0),
        "",
        f"除湿机年电量从 {total['baseline']:.2f} kWh 变为 {total['counterfactual']:.2f} kWh。"
        f"差值是 {total['delta']:.2f} kWh，即 {_fmt(total['delta_pct'], 2)} %。",
        f"其中压缩机电量从 {comp['baseline']:.2f} kWh 变为 {comp['counterfactual']:.2f} kWh，"
        f"即 {_fmt(comp['delta_pct'], 2)} %。",
        "",
        "## 3. 封顶统计",
        "",
        "封顶小时数来自逐时列 `removal_scale`。一个小时内只要有一个子步被封顶，该小时的平均值就小于 1。",
        "",
        f"- 封顶小时数：{cap['capped_hours']} h，占全年 {_fmt(cap['capped_hours_pct'], 1)} %。",
        f"- 压缩机运行小时数：{cap['deh_running_hours']} h。其中封顶的小时数：{cap['capped_hours_deh_running']} h。",
        f"- 逐时 scale 最小值：{_fmt(cap['hourly_scale_min'], 3)}。封顶小时的 scale 中位数：{_fmt(cap['hourly_scale_median_capped'], 3)}。",
        f"- 按压缩机电量加权的平均 scale：{_fmt(cap['scale_energy_weighted'], 4)}。",
        f"- 除湿机被封顶的水量：{wa['deh_nom_kg'] - wa['deh_act_kg']:.1f} kg，占名义除湿量 {_fmt(cap['deh_capped_share_pct'], 1)} %。",
        f"- 盘管被封顶的水量：{wa['coil_nom_kg'] - wa['coil_act_kg']:.1f} kg，占名义凝水 {_fmt(cap['coil_capped_share_pct'], 1)} %。",
        f"- 摘要里的 `removal_limited_events` 是子步计数：{cap['removal_limited_events_substeps']}。"
        "它可能包含名义除湿量为 0 的子步，所以不是小时数。",
        "",
        "## 4. 年水账（同一年的逐时列求和）",
        "",
        f"- 蒸腾水量：{wa['transp_kg']:.2f} kg。渗风净带入：{wa['inf_kg']:.2f} kg。",
        f"- 除湿机实际除湿：{wa['deh_act_kg']:.2f} kg。盘管实际凝水：{wa['coil_act_kg']:.2f} kg。",
        f"- 源减去向：{src - sink:.4f} kg。室内空气水汽存量变化：{wa['store_kg']:.4f} kg。钳位修正：{wa['clip_kg']:.4f} kg。",
        "",
        "## 5. 口径与限制",
        "",
        "- 反事实是记账口径。它只回答一个问题：除湿量被封顶时，压缩机功率如果同比缩放，电量是多少。",
        "- 反事实没有重算室内状态。压缩机电功率会变成排入室内的热量。功率缩小后，空调负荷也会变。这部分反馈不在本表里。",
        "- 不能用逐时均值相乘来估算。逐时列是小时内的平均值。两个平均值相乘会丢掉小时内 scale 与功率的相关性。"
        f"按逐时均值相乘得到压缩机电量 {naive:.2f} kWh。它比子步乘积求和 {en['deh_comp_cf_kwh']:.2f} kWh 高 {over:.2f} kWh"
        f"（{_fmt(100.0 * over / en['deh_comp_cf_kwh'], 2)} %）。",
        "- 全部累计量来自同一次运行的逐时列。脚本把逐时列求和与摘要汇总值核对，超出舍入区间就报错。",
        "",
        "## 6. 产出文件",
        "",
        "- `cap_sensitivity.csv`：差异表。",
        "- `cap_sensitivity.json`：全部数值。",
        f"- `moisture_timeseries.csv`：本次运行的逐时湿平衡列和 {len(LEGACY_CONTEXT_COLUMNS)} 列上下文。数值保留 {HOURLY_CSV_DIGITS} 位有效数字。",
        "",
    ]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preset", default=DEFAULT_PRESET, choices=sorted(PRESETS))
    ap.add_argument(
        "--cache", default=DEFAULT_CACHE, help="weather cache dir (relative to the repo root)"
    )
    args = ap.parse_args(argv)
    cache = _resolve_cache(args.cache)
    os.makedirs(OUT_DIR, exist_ok=True)

    project, result = run_baseline(args.preset, cache)
    evals = evaluate(project, result)
    meta = {
        "preset": args.preset,
        "generated": _dt.datetime.now().isoformat(timespec="seconds"),
        "site": {
            "city": project.site.city,
            "lat": project.site.lat,
            "lon": project.site.lon,
            "year": project.site.year,
        },
        "weather_source": (getattr(result, "weather_attrs", {}) or {}).get("weather_source"),
        "cache_dir": cache,
        "summary_reference": {
            "annual_energy_kwh": float(result.summary["annual_energy_kwh"]),
            "deh_comp_energy_kwh": float(result.summary["deh_smer"]["deh_comp_energy_kwh"]),
            "deh_total_energy_kwh": float(result.summary["deh_smer"]["deh_total_energy_kwh"]),
            "deh_utilization": float(result.summary["dehumidifier_performance"]["deh_utilization"]),
            "removal_limited_events": int(
                result.summary["dehumidifier_performance"]["removal_limited_events"]
            ),
            "removal_limited_water_kg": float(
                result.summary["dehumidifier_performance"]["removal_limited_water_kg"]
            ),
        },
    }
    write_csv_table(os.path.join(OUT_DIR, "cap_sensitivity.csv"), evals["table"])
    with open(
        os.path.join(OUT_DIR, "cap_sensitivity.json"), "w", encoding="utf-8", newline="\n"
    ) as f:
        json.dump({"meta": meta, **evals}, f, indent=1, ensure_ascii=False)
    write_timeseries_csv(os.path.join(OUT_DIR, "moisture_timeseries.csv"), result)
    write_report(
        os.path.join(OUT_DIR, "cap_sensitivity.md"), args.preset, project, result, evals, args.cache
    )

    en = evals["energy"]
    print(f"preset={args.preset} n_hours={evals['n_hours']}")
    print(
        f"DEH total energy  now {en['deh_total_now_kwh']:.2f} kWh   counterfactual {en['deh_total_cf_kwh']:.2f} kWh"
    )
    print(
        "DEH compressor    now {:.2f} kWh   counterfactual {:.2f} kWh   ({:.2f} %)".format(
            en["deh_comp_now_kwh"],
            en["deh_comp_cf_kwh"],
            100.0 * (en["deh_comp_cf_kwh"] / en["deh_comp_now_kwh"] - 1.0),
        )
    )
    print(
        "DEH total change {:+.2f} kWh ({:.2f} %)".format(
            en["deh_total_cf_kwh"] - en["deh_total_now_kwh"],
            100.0 * (en["deh_total_cf_kwh"] / en["deh_total_now_kwh"] - 1.0),
        )
    )
    print(f"capped hours {evals['cap']['capped_hours']} of {evals['n_hours']}")
    print(f"outputs written to {os.path.relpath(OUT_DIR, REPO)}{os.sep}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
