# -*- coding: utf-8 -*-
"""Insert a one-sentence takeaway (一句话结论) under every page heading of the
discussion outline, so that the outline stays the single source of truth for
the 总分总 slide template. Idempotent: pages that already carry the block are
skipped. Also fixes the known typo in page 29.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTLINE = ROOT / "docs" / "planning" / "2026-12-14_vfed-model-discussion-outline.md"

TAKEAWAYS = {
    1: "VFED 把单区人工光植物工厂拆分为建筑围护结构、环境调控设备、作物生理与光伏储能电网四个子系统，各子系统通过栽培室温度与含湿量耦合。",
    2: "仿真输出归结为年收获鲜重、峰值功率、单位产量能耗、单位产量成本与设施单位用电成本五项指标。",
    3: "外部输入由逐时气象、分时电价与建筑围护结构热工参数三组构成，前两组按小时零阶保持进入物理步。",
    4: "设备配置、环境设定点与作物生理参数构成调控侧与负荷侧的全部输入，设备容量可在仿真前自动定容。",
    5: "全年仿真按小时气象边界、600 秒物理积分步与小时能量结算三层时间尺度组织，层间只传递状态与功率。",
    6: "单个物理步内按光照、设备出力、作物蒸腾、干重积分、围护传热与状态推进的固定顺序计算，每个环节只读取上一时刻的状态。",
    7: "作物、环境与能源通过作物蒸腾湿负荷、设备定容与逐时功率三条路径耦合，其中只有作物干重与蒸腾构成双向反馈。",
    8: "湿空气的全部热力学关系只依赖温度、含湿量与气压三个状态量，是环境模型与设备模型的共同基础。",
    9: "栽培室温度与含湿量按各项显热与水汽源汇之和积分推进，作物蒸腾同时充当潜热汇与水汽源。",
    10: "除湿量受栽培室可用水汽库存封顶，空气触及饱和上限时析出的凝结潜热回灌到热平衡并重算温度。",
    11: "建筑围护结构用集总传热系数描述，渗风按换气次数带入显热与水汽，两者都只依赖室内外状态差。",
    12: "能量回收通风装置按显热效率与潜热效率回收排风能量，新风净负荷缩减为无回收时的 $(1-\\varepsilon_s)$ 与 $(1-\\varepsilon_l)$ 倍。",
    13: "一维有限体积法把多层墙体沿厚度离散为按热阻热容平方根之比分配的节点，每个节点持有热容并与相邻节点以热导相连。",
    14: "墙体节点温度用后向欧拉全隐式格式推进，任意步长下无条件稳定，并可与栽培室蓄热体节点直接耦合。",
    15: "冷却盘管显热比由送风温差、旁通系数与机器露点决定，盘管表面温度高于露点时不发生凝结。",
    16: "LED 功率由光合光子通量密度、栽培面积与光子效能决定，除光合固碳的百分之二至五外全部转化为栽培室显热。",
    17: "暖通空调能效比按逆卡诺循环乘第二定律效率计算，同时反映蒸发温度与冷凝温度随室内外温度的变化。",
    18: "变频机组的容量与输入功率随转速比按二次曲线变化，低转速下能效比高于满载，风机电耗从显冷量中扣除。",
    19: "启停上下阈值、最短启停锁定与比例调制带共同决定压缩机转速指令，设备出力经一阶滞后逼近目标值。",
    20: "除湿量随转速比线性缩放，低转速下有效单位能耗除湿量按二次曲线衰减，部分负荷电耗因此高于线性缩放值。",
    21: "除湿机把凝结潜热与全部电耗以显热排入栽培室，自动定容先确定除湿机容量再确定暖通空调容量。",
    22: "作物蒸腾速率与冠层干重、饱和水汽压差、光照与生育阶段成正比，湿负荷随生长周期逐步上升。",
    23: "冠层光合速率用矩形双曲线描述光照与 CO2 的协同限制，指数项刻画冠层闭合程度。",
    24: "干重按光合固定量减去呼吸消耗量逐步积分，呼吸速率随温度按 Q10 等于 2 的指数规律变化，收获时按干物质率换算鲜重。",
    25: "光伏组件最大功率点电流随辐照线性变化，电压随辐照对数下降并随组件温度衰减，组件温度按正常工作温度模型估算。",
    26: "光伏阵列交流功率由组件数、单组件最大功率、逆变器效率、系统平衡效率与逐年衰减率连乘得到。",
    27: "电池荷电状态按充放电功率与充放电效率逐步更新，可充与可放功率受变流器功率、倍率与荷电状态窗口共同限制。",
    28: "电池健康状态按循环老化与日历老化线性叠加，日历老化随时间的平方根增长并随温度按阿伦尼乌斯关系加速。",
    29: "光伏电力优先供给负荷，多余电力为电池充电或上网，谷电时段仅在峰谷电价比高于往返效率倒数时充电。",
    30: "年度总支出由光伏与电池投资的年化值、运维费用与净电费构成，再除以全年耗电量与年收获鲜重得到单位成本指标。",
}

LABEL = "**一句话结论**"
HEADING = re.compile(r"^## 第 (\d+) 页 ")
TYPO_FIXES = {"全年轻量仿真": "全年仿真"}


def main() -> int:
    text = OUTLINE.read_text(encoding="utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(eol)
    for bad, good in TYPO_FIXES.items():
        lines = [ln.replace(bad, good) for ln in lines]

    inserted, skipped = [], []
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        out.append(ln)
        m = HEADING.match(ln)
        if m:
            page = int(m.group(1))
            # Look ahead past blank lines to the first content line.
            j = i + 1
            while j < len(lines) and lines[j].strip() == "":
                j += 1
            already = j < len(lines) and lines[j].strip() == LABEL
            if already:
                skipped.append(page)
            elif page in TAKEAWAYS:
                out.append("")
                out.append(LABEL)
                out.append("")
                out.append(TAKEAWAYS[page])
                inserted.append(page)
        i += 1

    OUTLINE.write_text(eol.join(out), encoding="utf-8", newline="")
    print(f"pages={len(TAKEAWAYS)} inserted={len(inserted)} skipped={len(skipped)} eol={'CRLF' if eol == chr(13) + chr(10) else 'LF'}")
    missing = sorted(set(TAKEAWAYS) - set(inserted) - set(skipped))
    if missing:
        print(f"MISSING={missing}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
