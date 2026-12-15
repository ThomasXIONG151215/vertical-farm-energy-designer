# -*- coding: utf-8 -*-
"""Calibrate PowerPoint line pitch for our paragraph recipes (measured via COM)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_deck as bd
from pptx import Presentation

HERE = Path(__file__).resolve().parent
OUT = HERE / "line_probe.pptx"

SYM = "$T_z$、$W_z$、$Q_{\\text{wall}}$、$E_{\\text{trans}}$、$X_d$、$Y_{\\text{fresh}}$、$\\text{kg/yr}$"
CASES = []
C = CASES.append
for fs, f in [(12, 1.38), (12, 1.0), (11.5, 1.22), (11, 1.22), (10.5, 1.2), (13, 1.34)]:
    C((f"cjk_{fs}_{f}", "t", "人工光植物工厂栽培室温度与含湿量由热湿平衡方程逐时推进", 260, fs, f))
    C((f"cjkF_{fs}_{f}", "t", "人工光植物工厂栽培室温度与含湿量由热湿平衡方程逐时推进，环境调控设备按显热与潜热分量分别结算，并计入围护结构与渗风负荷。" * 3, 870, fs, f))
    C((f"lat_{fs}_{f}", "t", "The quick brown fox jumps over the lazy dog again and again", 260, fs, f))
    C((f"mix1_{fs}_{f}", "t", "栽培室温度 $T_z$ 与含湿量 $W_z$ 由热湿平衡方程逐时推进", 260, fs, f))
    C((f"mix1F_{fs}_{f}", "t", "栽培室温度 $T_z$ 与含湿量 $W_z$ 由热湿平衡方程逐时推进，环境调控设备按显热与潜热分量分别结算，并计入围护结构与渗风负荷。" * 3, 870, fs, f))
    C((f"sym_{fs}_{f}", "t", SYM, 101, fs, f))
    C((f"mixF_{fs}_{f}", "t", "盘管实际除湿速率 $P_{\\text{DH,comp}}$ 与排热 $Q_{\\text{wall}}$ 进入栽培室热平衡，环境调控设备按显热与潜热分量分别结算，并计入围护结构、渗风负荷与其他室内设备发热，其余项按名义容量等比例缩放，并计入围护结构。" * 2, 580, fs, f))

prs = Presentation()
prs.slide_width = bd.E(1280)
prs.slide_height = bd.E(720)
s = prs.slides.add_slide(prs.slide_layouts[6])
for i, (name, kind, text, w, fs, factor) in enumerate(CASES):
    col = i % 7
    row = i // 7
    x = 30 + col * 175
    y = 30 + row * 108
    ww = w if w <= 120 else min(w, 580)
    bd.draw_lines(s, x, y, ww, 100, [text], fs, "text", factor=factor)
prs.save(OUT)
print("wrote", OUT, len(CASES))
