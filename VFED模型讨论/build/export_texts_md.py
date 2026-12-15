# -*- coding: utf-8 -*-
"""One-off migration: export the current outline + fixed strings into the
single point-by-point copy file `VFED模型讨论/VFED模型讨论_点位文案.md`.

Usage: python build/export_texts_md.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_deck as bd  # noqa: E402

HERE = Path(__file__).resolve().parent
DECK = HERE.parent
OUT = DECK / "VFED模型讨论_点位文案.md"

SECTION_RANGES = [(1, 2), (3, 4), (5, 7), (8, 30)]
SECTION_NAMES = ["系统组成与物理边界", "系统输入参数", "作物、环境与能源的时序交互", "各核心物理模型"]
SECTION_DESC = {
    1: "植物工厂单区模型拆分为建筑围护结构、环境调控设备、作物生理与光伏储能电网四个子系统。五项输出指标把全年仿真结果归一化为可比较的物理量与经济量。",
    2: "外部气象与分时电价、建筑围护结构、环境调控设备、作物生理与供能配置构成全部输入。每个参数在物理公式中对应唯一符号并给出工程取值范围。",
    3: "全年仿真按小时外部边界、600 s 物理步长与小时能量调度三层组织。每个物理步长内的七个计算环节按固定顺序推进栽培室状态与作物干重。",
    4: "每页给出一个核心模型的公式、参数含义、取值范围与公式逻辑。非核心的经验分支与默认关闭的模块不在本部分展开。",
}

OVERVIEW_TABLE_KEYS = {
    1: "四大子系统与物理边界",
    2: "输出指标体系",
    3: "气象、电价与建筑输入参数表",
    4: "设备、作物与供能输入参数表",
    5: "三层时间步结构对比",
    6: "单时间步七步计算流水线",
    7: "三条核心耦合路径",
}

COVER = dict(
    eyebrow="Vertical Farm Energy Designer（VFED）",
    title="VFED 物理模型与协同仿真",
    subtitle="植物工厂 作物 环境 能源 耦合模型讨论",
    date="讨论稿 v3  2026 年 12 月",
)

CLOSING = dict(
    eyebrow="全文总结",
    title="模型链与建模边界",
    take="栽培室温度与含湿量是环境模型的核心状态量，单位面积干重是耦合作物与环境的状态量。三个状态量在 600 s 物理步长内按固定顺序推进。",
    summary=[
        ["核心模块", "物理耦合机制"],
        ["作物生理", "作物蒸腾速率由单位面积干重、饱和水汽压差与光暗响应决定，干重由光合固定量与呼吸消耗量之差积分得到。"],
        ["栽培室环境", "栽培室热湿平衡将 LED 照明发热、HVAC 与除湿机出力、建筑围护结构传热、渗风与作物蒸腾潜热汇总为温度与含湿量的变化率。"],
        ["供能系统", "光伏阵列、电池储能与外部电网在逐时尺度上平衡植物工厂用电，并核算单位产量能耗、单位用电成本与单位产量成本。"],
    ],
    boundary_label="已知简化与建模边界",
    boundary=[
        ["序号", "简化假设与适用边界"],
        ["01", "栽培室按单区均匀混合控制体建模，无窗密闭设计下太阳辐射透射得热取零。"],
        ["02", "栽培室二氧化碳浓度按设定值保持恒定，不做动态质量平衡。"],
        ["03", "叶片温度近似等于栽培室空气温度，光期计算蒸腾速率因此偏低几个百分点。"],
        ["04", "作物生长采用单状态干重模型，冠层光利用效率按植物工厂实测产量带标定。"],
        ["05", "电池日历老化的温度关系在标定区间以外按边界值钳位。"],
    ],
)

LABELS = [
    ("TAG_TAKE", "总述"),
    ("TAG_SUMMARY", "总结"),
    ("FORMULA", "核心公式"),
    ("PARAMS", "参数含义"),
    ("RANGE", "取值范围"),
    ("LOGIC", "公式逻辑与来源"),
    ("STATEMENT", "核心陈述"),
    ("FOOTER", "VFED 物理模型与协同仿真"),
]

HEADER = """# VFED模型讨论 · 点位文案

本文件是 `VFED模型讨论_v3.pptx` 的全部文字来源。改文字只改这里，版式、公式渲染与位置都由生成脚本按点位重新排版。

## 改法

1. `## P数字 标题` 是页面，标题文字就是该页大标题，改动后封面目录与过渡页列表会同步更新。
2. `### 点位号` 是点位，例如 `P13.TAKE`。点位号不要改，只改它下面紧跟着的内容。
3. 普通段落一段写一行（长段落不用手动折行；空行分隔两个段落）。
4. 含公式的点位里，行内符号写成 `$...$`，独立公式写在 `### P13.F1` 下面并保留 `$$` 包裹。
5. 表格点位保留 Markdown 管道表，第一行是表头，分隔行 `|---|---|` 不要删。
6. 改完保存，运行 `py build/build_deck.py`（或双击 `生成演示文稿.cmd`）重新生成 pptx。

点位后缀含义：`TAKE` 一句话结论 · `TABLE` 中部表格 · `STATEMENT` 核心陈述 · `F1…Fn` 第 n 条显示公式 · `PARAMS` 参数含义表 · `RANGES` 参数取值范围 · `LOGIC` 公式逻辑与来源。

---
"""


def md_table(rows) -> str:
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "|".join(["---"] * len(rows[0])) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


def block(pid: str, body: str) -> str:
    return f"### {pid}\n{body.strip()}\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pages = bd.parse_outline(bd.OUTLINE)
    parts = [HEADER]

    parts.append("## COVER\n")
    parts.append("### COVER.EYEBROW\n" + COVER["eyebrow"] + "\n")
    parts.append("### COVER.TITLE\n" + COVER["title"] + "\n")
    parts.append("### COVER.SUBTITLE\n" + COVER["subtitle"] + "\n")
    parts.append("### COVER.DATE\n" + COVER["date"] + "\n")

    for idx, (a, b) in enumerate(SECTION_RANGES, 1):
        parts.append(f"## S{idx} 第{'一二三四'[idx - 1]}部分\n")
        parts.append(f"### S{idx}.NAME\n{SECTION_NAMES[idx - 1]}\n")
        parts.append(f"### S{idx}.DESC\n{SECTION_DESC[idx]}\n")
        for p in range(a, b + 1):
            page = pages[p]
            title = bd.slide_title(page["title"])
            parts.append(f"## P{p} {title}\n")
            blocks = page["blocks"]
            take = bd.paragraphs(blocks["一句话结论"])[0]
            parts.append(f"### P{p}.TAKE\n{take}\n")
            if p <= 7:
                rows = bd.parse_table(blocks[OVERVIEW_TABLE_KEYS[p]])
                parts.append(f"### P{p}.TABLE\n{md_table(rows)}\n")
                stmt = "\n".join(bd.paragraphs(blocks["核心陈述"]))
                parts.append(f"### P{p}.STATEMENT\n{stmt}\n")
            else:
                eqs = [ln.strip()[2:-2] for ln in blocks["核心公式"] if ln.strip().startswith("$$")]
                for k, e in enumerate(eqs, 1):
                    parts.append(f"### P{p}.F{k}\n$$\n{e}\n$$\n")
                parts.append(f"### P{p}.PARAMS\n{md_table(bd.parse_table(blocks['参数含义']))}\n")
                rng = "\n".join("- " + x for x in bd.paragraphs(blocks["参数取值范围"]))
                parts.append(f"### P{p}.RANGES\n{rng}\n")
                logic = "\n".join(bd.paragraphs(blocks["公式逻辑与来源"]))
                parts.append(f"### P{p}.LOGIC\n{logic}\n")

    parts.append(f"## CLOSING {CLOSING['title']}\n")
    parts.append("### CLOSING.EYEBROW\n" + CLOSING["eyebrow"] + "\n")
    parts.append("### CLOSING.TAKE\n" + CLOSING["take"] + "\n")
    parts.append("### CLOSING.SUMMARY\n" + md_table(CLOSING["summary"]) + "\n")
    parts.append("### CLOSING.BOUNDARY_LABEL\n" + CLOSING["boundary_label"] + "\n")
    parts.append("### CLOSING.BOUNDARY\n" + md_table(CLOSING["boundary"]) + "\n")

    parts.append("## LABELS\n")
    for key, val in LABELS:
        parts.append(f"### LABELS.{key}\n{val}\n")

    text = "\n".join(parts).rstrip() + "\n"
    OUT.write_text(text, encoding="utf-8")
    npoints = text.count("\n### ")
    print(f"WROTE {OUT} points={npoints} chars={len(text)}")


if __name__ == "__main__":
    main()
