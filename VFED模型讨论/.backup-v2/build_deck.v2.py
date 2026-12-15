# -*- coding: utf-8 -*-
"""Build VFED模型讨论.pptx (v2, OMML edition) from the discussion outline markdown.

Pipeline
1. `python measure_math.py` converts every LaTeX snippet in the outline to OMML
   via pandoc and measures its rendered size through PowerPoint COM.
2. `python build_deck.py` lays the deck out from the outline + caches.

Usage: python build/build_deck.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt
from lxml import etree

HERE = Path(__file__).resolve().parent
DECK = HERE.parent
REPO = DECK.parent
OUTLINE = REPO / "docs" / "planning" / "2026-12-14_vfed-model-discussion-outline.md"
OUT_PPTX = DECK / "VFED模型讨论_v2.pptx"
OMML_CACHE_PATH = HERE / "omml_math_cache.json"
METRICS_PATH = HERE / "math_metrics.json"

COLORS = dict(
    primary="1F6E4E", dark="124B36", mid="4C9C7A", soft="F0F7F3", card="F7FAF8",
    head="E9F3EE", text="1A2420", sub="4A5A54", faint="66786F", line="D6E0DB",
    hair="E5EBE8", white="FFFFFF", zebra="FAFCFB",
)
FONT_FILES = {
    (False, False): r"C:\Windows\Fonts\arial.ttf",
    (True, False): r"C:\Windows\Fonts\arialbd.ttf",
    (False, True): r"C:\Windows\Fonts\msyh.ttc",
    (True, True): r"C:\Windows\Fonts\msyhbd.ttc",
}
EA_FONT = "Microsoft YaHei"
LATIN_FONT = "Arial"
PX_PER_PT = 96 / 72
MARGIN = 60
CONTENT_W = 1160
BOTTOM_Y = 664

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
A14_NS = "http://schemas.microsoft.com/office/drawing/2010/main"

OMML_CACHE = json.loads(OMML_CACHE_PATH.read_text(encoding="utf-8"))
METRICS = json.loads(METRICS_PATH.read_text(encoding="utf-8"))


def rgb(key: str) -> RGBColor:
    return RGBColor.from_string(COLORS.get(key, key))


def E(v: float) -> Emu:
    return Emu(int(round(v * 9525)))


# ---------------------------------------------------------------- text metrics
_font_cache: dict = {}


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) or (0xFF00 <= o <= 0xFFEF) or (0x3000 <= o <= 0x303F)


def pil_font(bold: bool, cjk: bool, px: float) -> ImageFont.FreeTypeFont:
    key = (bold, cjk, int(round(px * 4)))
    f = _font_cache.get(key)
    if f is None:
        f = ImageFont.truetype(FONT_FILES[(bold, cjk)], int(round(px * 4)), index=0)
        _font_cache[key] = f
    return f


def text_width(text: str, pt: float, bold: bool = False) -> float:
    px = pt * PX_PER_PT
    return sum(pil_font(bold, is_cjk(ch), px).getlength(ch) / 4 for ch in text)


NO_START = set("，。、；：）》」』！？%,.;:)?]")

# PowerPoint renders a paragraph's line pitch as 1.2 * size * spacing_pct, and a
# paragraph holding inline OMML runs about 8% taller (probe_lines.py).  We divide
# the requested pitch back out in `_style_para`, so `factor` is the real em pitch
# used by the geometry below.
LINE_BASE = 1.2
MATH_LH = 1.08


def line_h(pt: float, factor: float = 1.34, math: bool = False) -> float:
    return pt * PX_PER_PT * factor


def atoms_math(atoms) -> bool:
    return any(k == "m" for k, _ in atoms)


def wrapped_height(lines, pt: float, factor: float) -> float:
    """Height of one wrapped paragraph (list of atom-lines)."""
    return sum(line_h(pt, factor) for _ in lines)


# ------------------------------------------------------------ math (OMML) layer
def math_el(kind: str, latex: str):
    key = kind + "|" + latex
    xml = OMML_CACHE.get(key)
    if xml is None:
        raise KeyError(f"OMML 缓存缺少 {kind} 公式，请先运行 measure_math.py：{latex[:60]}")
    xml = re.sub(r'\s+xmlns:(?!m=)[a-zA-Z0-9]+="[^"]*"', "", xml)
    return etree.fromstring(xml)


def math_size(kind: str, latex: str, pt: float):
    pair = METRICS[kind].get(latex)
    if pair is None:
        return len(latex) * 6.2 * pt / 12.0, 17.0 * pt / 12.0
    return pair[0] * pt / 12.0, pair[1] * pt / 12.0


def split_math_segments(latex: str):
    """Split inline symbol lists at top-level ',\\;' so lines can break between symbols."""
    segs, depth, cur, i = [], 0, "", 0
    while i < len(latex):
        ch = latex[i]
        if ch == "\\" and i + 1 < len(latex) and latex[i + 1] in "{}":
            cur += latex[i:i + 2]
            i += 2
            continue
        if ch == "\\" and latex.startswith("\\;", i) and depth == 0 and cur.rstrip().endswith(","):
            seg = cur.rstrip()[:-1].rstrip()
            segs.append(seg)
            cur = ""
            i += 2
            continue
        if ch in "{([":
            depth += 1
        elif ch in "})]":
            depth -= 1
        cur += ch
        i += 1
    if cur.strip():
        segs.append(cur.strip())
    return segs if len(segs) > 1 else [latex]


def rich_tokens(s: str):
    """Parse '$...$' inline math into [('t', text) | ('m', latex)] tokens."""
    parts = s.split("$")
    if len(parts) % 2 == 0:
        raise ValueError(f"美元符号不配对: {s[:60]}")
    tokens = []
    for k, part in enumerate(parts):
        if k % 2 == 0:
            if part:
                tokens.append(("t", part))
        else:
            segs = split_math_segments(part)
            for j, seg in enumerate(segs):
                if j:
                    tokens.append(("t", " "))
                tokens.append(("m", seg + ("," if j < len(segs) - 1 else "")))
    return tokens


def atoms_of(tokens):
    out = []
    for kind, val in tokens:
        if kind == "m":
            out.append(("m", val))
            continue
        buf = ""
        for ch in val:
            if is_cjk(ch):
                if buf:
                    out.append(("t", buf))
                    buf = ""
                if ch in NO_START and out and out[-1][0] == "t":
                    out[-1] = ("t", out[-1][1] + ch)
                else:
                    out.append(("t", ch))
            elif ch == " ":
                buf += " "
                if buf.strip():
                    out.append(("t", buf))
                    buf = ""
                elif out and out[-1][0] == "t":
                    out[-1] = ("t", out[-1][1] + " ")
                elif out:
                    out.append(("t", " "))
            else:
                buf += ch
        if buf:
            out.append(("t", buf))
    return out


def atom_w(atom, pt: float, bold: bool) -> float:
    if atom[0] == "m":
        return math_size("I", atom[1], pt)[0]
    return text_width(atom[1], pt, bold)


def wrap_tokens(tokens, max_w: float, pt: float, bold: bool = False, safety: float = 0.97):
    limit = max_w * safety
    lines, cur, curw = [], [], 0.0
    for atom in atoms_of(tokens):
        w = atom_w(atom, pt, bold)
        if cur and curw + w > limit and (atom[0] == "m" or atom[1].strip()):
            lines.append(cur)
            cur, curw = [], 0.0
            if atom[0] == "t":
                atom = ("t", atom[1].lstrip(" "))
                w = atom_w(atom, pt, bold)
        if not cur and atom[0] == "t" and not atom[1].strip():
            continue
        cur.append(atom)
        curw += w
    if cur:
        lines.append(cur)
    return lines


def wrap_text(s: str, max_w: float, pt: float, bold: bool = False, safety: float = 0.97):
    return wrap_tokens(rich_tokens(s), max_w, pt, bold, safety)


# --------------------------------------------------------------- pptx drawing
def set_run(run, text: str, pt: float, color: str, bold: bool = False) -> None:
    run.text = text
    f = run.font
    f.size = Pt(pt)
    f.bold = bold
    f.name = LATIN_FONT
    f.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    ea = etree.SubElement(rPr, qn("a:ea"))
    ea.set("typeface", EA_FONT)


def _style_para(p, pt, color, align, factor, space_before_pt, math=False):
    p.alignment = align
    p.line_spacing = factor / (LINE_BASE * (MATH_LH if math else 1.0))
    p.space_before = Pt(space_before_pt)
    p.space_after = Pt(0)
    pPr = p._p.get_or_add_pPr()
    dr = etree.SubElement(pPr, "{%s}defRPr" % A_NS)
    dr.set("sz", str(int(round(pt * 100))))
    sf = etree.SubElement(dr, "{%s}solidFill" % A_NS)
    c = etree.SubElement(sf, "{%s}srgbClr" % A_NS)
    c.set("val", COLORS.get(color, color))
    ea = etree.SubElement(dr, "{%s}ea" % A_NS)
    ea.set("typeface", EA_FONT)


def draw_lines(slide, x, y, w, h, paras, pt, color, bold=False, align=PP_ALIGN.LEFT,
               factor=1.34, anchor=MSO_ANCHOR.TOP, para_space=0.0, safety=0.97):
    tb = slide.shapes.add_textbox(E(x), E(y), E(w), E(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    first = True
    for s in paras:
        lines = wrap_text(s, w, pt, bold, safety)
        for li, atoms in enumerate(lines):
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            _style_para(p, pt, color, align, factor, para_space if (li == 0 and not first) else 0,
                        math=atoms_math(atoms))
            for kind, val in atoms:
                if kind == "t":
                    set_run(p.add_run(), val, pt, color, bold)
                else:
                    a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
                    a14.append(math_el("I", val))
            first = False
    return tb


def paras_height(paras, w, pt, factor=1.34, para_space=0.0, bold=False, safety=0.97):
    total = sum(wrapped_height(wrap_text(s, w, pt, bold, safety), pt, factor) for s in paras)
    return total + max(0, len(paras) - 1) * para_space * PX_PER_PT


def add_shape(slide, kind, x, y, w, h, fill=None, line=None, line_w=1.0, radius=None):
    shp = slide.shapes.add_shape(kind, E(x), E(y), E(w), E(h))
    shp.shadow.inherit = False
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(line_w)
    else:
        shp.line.fill.background()
    if radius is not None:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    return shp


def add_arrow(slide, x1, y1, x2, y2, color, width=1.25, both=False):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, E(x1), E(y1), E(x2), E(y2))
    conn.line.color.rgb = rgb(color)
    conn.line.width = Pt(width)
    ln = conn.line._get_or_add_ln()
    if both:
        he = etree.SubElement(ln, qn("a:headEnd"))
        he.set("type", "triangle"), he.set("w", "med"), he.set("len", "med")
    te = etree.SubElement(ln, qn("a:tailEnd"))
    te.set("type", "triangle"), te.set("w", "med"), te.set("len", "med")
    return conn


def add_rule(slide, x, y, w, color="hair", h=1.0):
    return add_shape(slide, MSO_SHAPE.RECTANGLE, x, y, w, h, fill=color)


# ------------------------------------------------------------- outline parsing
def parse_outline(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    pages: dict = {}
    cur = None
    for ln in text.split("\n"):
        m = re.match(r"^## 第 (\d+) 页 (.+)$", ln)
        if m:
            cur = int(m.group(1))
            pages[cur] = {"title": m.group(2).strip(), "lines": []}
            continue
        if ln.startswith("#"):
            cur = None
            continue
        if cur is not None:
            pages[cur]["lines"].append(ln)
    for p in pages.values():
        blocks: dict = {}
        order = []
        label, buf = None, []
        for ln in p["lines"]:
            mb = re.match(r"^\*\*(.+?)\*\*\s*$", ln)
            if mb or ln.strip() == "---":
                if label is not None:
                    blocks[label] = buf
                    order.append(label)
                label, buf = (mb.group(1) if mb else None), []
            elif label is not None:
                buf.append(ln)
        if label is not None:
            blocks[label] = buf
            order.append(label)
        p["blocks"] = blocks
        p["order"] = order
    return pages


def paragraphs(lines) -> list:
    return [l.strip() for l in lines if l.strip()]


def split_cells(row: str) -> list:
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells, cur, in_math = [], "", False
    for ch in s:
        if ch == "$":
            in_math = not in_math
        if ch == "|" and not in_math:
            cells.append(cur)
            cur = ""
        else:
            cur += ch
    cells.append(cur)
    return [c.strip() for c in cells]


def parse_table(lines) -> list:
    rows = []
    for ln in lines:
        if not ln.strip().startswith("|"):
            continue
        cells = split_cells(ln)
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue
        rows.append(cells)
    return rows


def slide_title(title: str) -> str:
    return re.sub(r"^第[一二三四]部分\s+", "", title).strip()


def parse_display(f: str) -> list:
    f = f.strip()
    if "\\begin{aligned}" in f:
        return [("eq", f)]
    if "\\begin{cases}" in f:
        lhs, rest = f.split("\\begin{cases}", 1)
        body, tail = (rest.split("\\end{cases}", 1) + [""])[:2]
        rows = []
        for r in split_top(body, "\\\\"):
            parts = split_top(r, "&")
            rows.append((parts[0].strip().rstrip(","), parts[1].strip() if len(parts) > 1 else ""))
        return [("cases", lhs.strip(), rows, tail.strip())]
    return [("eq", e.strip().rstrip(",").strip()) for e in split_top(f, "\\qquad") if e.strip()]


def split_top(s: str, sep: str) -> list:
    parts, depth, cur, i = [], 0, "", 0
    while i < len(s):
        if depth == 0 and s.startswith(sep, i):
            parts.append(cur)
            cur = ""
            i += len(sep)
            continue
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] in "{}":
            cur += s[i:i + 2]
            i += 2
            continue
        if ch in "{(":
            depth += 1
        elif ch in "})":
            depth -= 1
        cur += ch
        i += 1
    parts.append(cur)
    return [p.strip() for p in parts]


# --------------------------------------------------------------- token drawing
def draw_atom_lines(slide, x, y, w, h, lines, pt, color, bold=False, align=PP_ALIGN.LEFT,
                    factor=1.34, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(E(x), E(y), E(w), E(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    first = True
    for atoms in lines:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        _style_para(p, pt, color, align, factor, 0, math=atoms_math(atoms))
        for kind, val in atoms:
            if kind == "t":
                set_run(p.add_run(), val, pt, color, bold)
            else:
                a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
                a14.append(math_el("I", val))
        first = False
    return tb


# ---------------------------------------------------------------------- table
class Table:
    def __init__(self, col_w, header, rows, size=11, header_size=None, bold_first=False,
                 circle_first=False, sub_cols=(), sym_col=False, pad_y=8, lf=1.30):
        self.col_w = list(col_w)
        self.size = size
        self.header_size = header_size or size
        self.bold_first = bold_first
        self.circle_first = circle_first
        self.sub_cols = set(sub_cols)
        self.sym_col = sym_col
        self.pad_y = pad_y
        self.lf = lf
        self.header = header
        self.rows = rows

    def layout(self):
        hs, sz = self.header_size, self.size
        self.hdr_lines = [wrap_text(c, w - 16, hs, True, 0.98) for c, w in zip(self.header, self.col_w)]
        self.hdr_h = max(wrapped_height(l, hs, 1.25) for l in self.hdr_lines) + 2 * self.pad_y - 2
        self.row_lines = [[wrap_text(c, w - 16, sz, self.bold_first and ci == 0) for ci, (c, w) in enumerate(zip(r, self.col_w))]
                          for r in self.rows]
        self.row_h = [max(wrapped_height(l, sz, self.lf) for l in rl) + 2 * self.pad_y - 2 for rl in self.row_lines]
        self.h = self.hdr_h + sum(self.row_h)
        return self

    def height(self) -> float:
        return self.layout().h

    def draw(self, slide, x, y):
        self.layout()
        total_w = sum(self.col_w)
        add_shape(slide, MSO_SHAPE.RECTANGLE, x, y, total_w, self.hdr_h, fill="head")
        cx = x
        for lines, w in zip(self.hdr_lines, self.col_w):
            draw_atom_lines(slide, cx + 8, y + self.pad_y - 1, w - 16, self.hdr_h - 2 * self.pad_y,
                            lines, self.header_size, "dark", True, factor=1.25)
            cx += w
        yy = y + self.hdr_h
        for ri, (rl, rh) in enumerate(zip(self.row_lines, self.row_h)):
            if ri % 2 == 1:
                add_shape(slide, MSO_SHAPE.RECTANGLE, x, yy, total_w, rh, fill="zebra")
            cx = x
            for ci, (lines, w) in enumerate(zip(rl, self.col_w)):
                if self.circle_first and ci == 0:
                    txt = "".join(t for k, t in rich_tokens(self.rows[ri][ci]) if k == "t").strip()
                    d = 26
                    ov = add_shape(slide, MSO_SHAPE.OVAL, cx + 10, yy + (rh - d) / 2, d, d, fill="primary")
                    tf = ov.text_frame
                    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                    p = tf.paragraphs[0]
                    p.alignment = PP_ALIGN.CENTER
                    set_run(p.add_run(), txt, 10.5, "white", True)
                else:
                    color = "sub" if ci in self.sub_cols else ("dark" if (self.sym_col and ci == 0) else "text")
                    draw_atom_lines(slide, cx + 8, yy + self.pad_y - 1, w - 16, rh - 2 * self.pad_y,
                                    lines, self.size, color, self.bold_first and ci == 0, factor=self.lf)
                cx += w
            yy += rh
            if ri < len(self.row_h) - 1:
                add_rule(slide, x, yy - 0.5, total_w, "hair")
        return self.h


# ---------------------------------------------------------------------- deck
SECTIONS = [
    (1, 2, "第一部分", "系统组成与物理边界"),
    (3, 4, "第二部分", "系统输入参数"),
    (5, 7, "第三部分", "作物、环境与能源的时序交互"),
    (8, 30, "第四部分", "各核心物理模型"),
]


def section_for(p: int):
    for idx, (a, b, zh, name) in enumerate(SECTIONS, 1):
        if a <= p <= b:
            return idx, zh, name
    return 0, "", ""


class Deck:
    LEFT_W = 560
    GAP = 20
    RIGHT_W = 580
    MATH_GAP_PX = 9.0

    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = E(1280)
        self.prs.slide_height = E(720)
        self.report: list = []
        self.no_footer = set()
        self.pages = parse_outline(OUTLINE)

    def blank(self):
        return self.prs.slides.add_slide(self.prs.slide_layouts[6])

    def log(self, kind, page, note=""):
        self.report.append(f"{len(self.prs.slides):02d} {kind:<8} p{page:<2} {note}")

    def eyebrow(self, p):
        idx, zh, name = section_for(p)
        return f"{zh} {name}"

    # ---------------------------------------------------------------- header
    def header_layout(self, take):
        tw = CONTENT_W - 84
        lines = wrap_text(take, tw, 13, False, 0.985)
        band_h = wrapped_height(lines, 13, 1.34) + 14
        rule_y = 88 + band_h + 10
        return band_h, rule_y

    def header_height_for(self, take):
        band_h, rule_y = self.header_layout(take)
        return rule_y + 12

    def header(self, slide, eyebrow, title, take, tag="总述"):
        draw_lines(slide, MARGIN, 26, CONTENT_W, 18, [eyebrow], 10.5, "faint", factor=1.2)
        draw_lines(slide, MARGIN, 44, CONTENT_W, 34, [title], 22, "dark", True, factor=1.2)
        band_h, rule_y = self.header_layout(take)
        add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 88, CONTENT_W, band_h, fill="soft")
        add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 88, 4, band_h, fill="primary")
        draw_lines(slide, MARGIN + 16, 88 + (band_h - line_h(10.5, 1.2)) / 2 - 1, 46, 18, [tag], 10.5, "mid", True, factor=1.2)
        add_rule(slide, MARGIN + 54, 88 + 9, 1, "line", band_h - 18)
        tw = CONTENT_W - 84
        lines = wrap_text(take, tw, 13, False, 0.985)
        draw_lines(slide, MARGIN + 66, 88 + (band_h - wrapped_height(lines, 13, 1.34)) / 2, tw, band_h,
                   [take], 13, "primary", factor=1.34, safety=0.985)
        add_rule(slide, MARGIN, rule_y, CONTENT_W, "line")
        return rule_y + 12

    def label(self, slide, x, y, text, color="mid"):
        draw_lines(slide, x, y - 2, 400, 19, [text], 10.5, color, True, factor=1.2)

    # ----------------------------------------------------------------- cover
    def cover(self):
        s = self.blank()
        add_shape(s, MSO_SHAPE.RECTANGLE, 0, 0, 26, 720, fill="primary")
        draw_lines(s, 86, 116, 620, 20, ["Vertical Farm Energy Designer（VFED）"], 12, "mid", True, factor=1.2)
        draw_lines(s, 86, 206, 640, 84, ["VFED 物理模型与协同仿真"], 38, "dark", True, factor=1.16)
        add_rule(s, 88, 300, 120, "primary", 3)
        draw_lines(s, 86, 324, 620, 40, ["人工光植物工厂 作物 环境 能源 耦合模型讨论"], 18, "sub", factor=1.3)
        draw_lines(s, 86, 610, 400, 20, ["讨论稿 2026 年 12 月"], 12, "faint", factor=1.2)
        cx, cy, cw, ch = 768, 132, 452, 456
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, cx, cy, cw, ch, fill="card", line="line", radius=0.05)
        draw_lines(s, cx + 26, cy + 24, 200, 18, ["内容结构"], 11, "primary", True, factor=1.2)
        add_rule(s, cx + 26, cy + 48, cw - 52, "line")
        y = cy + 68
        for idx, (a, b, zh, name) in enumerate(SECTIONS, 1):
            draw_lines(s, cx + 26, y + 2, 40, 34, [f"0{idx}"], 22, "mid", True, factor=1.0)
            draw_lines(s, cx + 76, y, cw - 100, 24, [name], 14, "dark", True, factor=1.25)
            span = f"P{a}" if a == b else f"P{a}–P{b}"
            draw_lines(s, cx + 76, y + 26, cw - 100, 18, [f"{zh} · {span} · {b - a + 1} 页"], 10.5, "faint", factor=1.2)
            y += 80
            if idx < 4:
                add_rule(s, cx + 26, y - 10, cw - 52, "hair")
        self.no_footer.add(len(self.prs.slides) - 1)
        self.log("cover", 0)

    # --------------------------------------------------------------- divider
    def divider(self, idx, zh, name, page_list, a, b):
        s = self.blank()
        draw_lines(s, MARGIN, 92, 300, 20, [zh], 12, "mid", True, factor=1.2)
        draw_lines(s, MARGIN, 114, 400, 100, [f"0{idx}"], 72, "primary", True, factor=1.0)
        draw_lines(s, MARGIN, 226, 420, 116, [name], 34, "dark", True, factor=1.2)
        add_rule(s, MARGIN + 2, 348, 84, "mid", 2)
        desc = {
            1: "单区栽培室被拆分为建筑围护、环境调控设备、作物生理与光伏储能电网四个子系统。五项输出指标把仿真结果归一化为可比较的物理量与经济量。",
            2: "气象与电价、栽培室围护与几何、环境调控设备、作物生理四组参数构成全部输入。每个参数在物理公式中对应一个符号，并给出典型工程取值范围。",
            3: "全年仿真按小时边界、600 秒物理子步与小时能量结算三层组织。每个子步内的七个计算环节按固定因果顺序推进栽培室状态与作物干重。",
            4: "每页给出一个核心模型的核心公式、参数含义、参数取值范围与公式逻辑。非核心的经验分支与默认关闭的模块不在本部分展开。",
        }[idx]
        draw_lines(s, MARGIN, 366, 400, 180, [desc], 13, "sub", factor=1.45)
        draw_lines(s, MARGIN, 606, 300, 20, [f"P{a} – P{b} 共 {b - a + 1} 页"], 10.5, "faint", factor=1.2)
        cx, cy, cw, ch = 512, 96, 708, 536
        n = len(page_list)
        ncols = 1 if n <= 6 else (2 if n <= 11 else 3)
        rows = (n + ncols - 1) // ncols
        gut = 12
        col_w = (cw - 48 - (ncols - 1) * gut) / ncols
        row_h = (76 if rows <= 3 else 68 if rows <= 5 else 60 if rows <= 6 else 56)
        card_h = 52 + rows * row_h + 20
        cy = cy + max(0.0, (ch - card_h) / 2)
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, cx, cy, cw, card_h, fill="card", line="line", radius=0.03)
        draw_lines(s, cx + 24, cy + 20, 200, 18, ["本部分页面"], 10.5, "mid", True, factor=1.2)
        top = cy + 52
        for i, (p, title) in enumerate(page_list):
            ci, ri = i // rows, i % rows
            x = cx + 24 + ci * (col_w + gut)
            y = top + ri * row_h
            draw_lines(s, x, y + 2, 36, 16, [f"P{p}"], 10, "mid", True, factor=1.2)
            tl = wrap_text(title, col_w - 42, 11.5, False, 0.98)
            needed = wrapped_height(tl, 11.5, 1.26)
            ty = y + 2 + max(0.0, (16 - needed) / 2)
            draw_lines(s, x + 42, ty, col_w - 42, row_h - 6, [title], 11.5, "text", factor=1.26)
        self.log("divider", 0, f"part {idx} items={n}")

    # --------------------------------------------------------------- closing
    def closing(self):
        s = self.blank()
        y0 = self.header(s, "全文总结", "模型链与建模边界",
                         "栽培室温度与含湿量是环境模型的核心状态量，作物干重是耦合作物与环境的状态量。三个状态量在 600 秒的物理步长内按固定顺序推进。",
                         tag="总结")
        items = [
            ("作物", "蒸腾速率由干重、饱和水汽压差与光暗响应决定，干重由光合与呼吸的差值积分得到。"),
            ("环境", "栽培室热湿平衡把 LED 发热、HVAC 与除湿机出力、围护与渗风、作物蒸腾潜热汇总为温度与含湿量的变化率。"),
            ("能源", "光伏阵列、电池储能与电网在逐时尺度上平衡设施用电，并归一化为单位产量能耗与单位产量成本。"),
        ]
        y = y0 + 4
        w = (CONTENT_W - 2 * 16) / 3
        txs = [wrap_text(t, w - 40, 12.5, False, 0.985) for _, t in items]
        ths = [wrapped_height(tl, 12.5, 1.46) for tl in txs]
        card_h = 62 + max(ths) + 24
        for i, (tag, text) in enumerate(items):
            x = MARGIN + i * (w + 16)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, card_h, fill="card", line="line", radius=0.05)
            add_shape(s, MSO_SHAPE.RECTANGLE, x, y + 12, 4, card_h - 24, fill="primary")
            draw_lines(s, x + 20, y + 18, 120, 22, [tag], 15, "primary", True, factor=1.2)
            add_rule(s, x + 20, y + 50, w - 40, "hair")
            draw_lines(s, x + 20, y + 62, w - 40, card_h - 74, [text], 12.5, "text", factor=1.46)
        y += card_h + 34
        self.label(s, MARGIN, y, "已知简化与边界")
        y += 24
        bullets = [
            "栽培室按单区均匀混合控制体建模，无窗设计下太阳辐射得热取零。",
            "CO2 浓度按设定值恒定，不做动态质量平衡。",
            "叶片温度近似等于栽培室空气温度，蒸腾速率因此偏低几个百分点。",
            "作物生长采用单状态干重模型，光合参数按商业 PFAL 产量带标定。",
            "电池日历老化的温度关系在标定区间外按边界值钳位，不外推。",
        ]
        col_w = (CONTENT_W - 28) / 2
        per_col = 3
        for i, b in enumerate(bullets):
            ci, ri = i // per_col, i % per_col
            x = MARGIN + ci * (col_w + 28)
            yy = y + ri * 72
            add_shape(s, MSO_SHAPE.OVAL, x, yy + 2, 20, 20, fill="head")
            draw_lines(s, x, yy + 3, 20, 18, [str(i + 1)], 9.5, "primary", True, align=PP_ALIGN.CENTER, factor=1.2)
            draw_lines(s, x + 30, yy, col_w - 30, 60, [b], 12, "sub", factor=1.42)
        self.log("closing", 0, f"end_y={y + 2 * 72}")

    # ------------------------------------------------------------- overview
    def overview(self, p, page):
        blocks = page["blocks"]
        take = paragraphs(blocks["一句话结论"])[0]
        title = slide_title(page["title"])
        stmt_paras = paragraphs(blocks["核心陈述"])
        stmt_pt = 12.5
        stmt_h = paras_height(stmt_paras, CONTENT_W, stmt_pt, 1.38, 4, safety=0.985)
        bot_h = 26 + stmt_h + 8
        rule_y = BOTTOM_Y - bot_h
        y0 = self.header_height_for(take)
        mid_avail = (rule_y - 12) - (y0 + 2)
        s = self.blank()
        self.header(s, self.eyebrow(p), title, take)
        if p == 1:
            used = self._p1_grid(s, parse_table(blocks["四大子系统与物理边界"]), y0, mid_avail)
        elif p == 2:
            used = self._p2_cards(s, parse_table(blocks["输出指标体系"]), y0, mid_avail)
        elif p in (3, 4):
            label = "气象、电价与建筑输入参数表" if p == 3 else "设备、作物与供能输入参数表"
            used = self._table_middle(s, parse_table(blocks[label]), y0, mid_avail, [112, 232, 186, 150, 480])
        elif p == 5:
            used = self._p5_layers(s, parse_table(blocks["三层时间步结构对比"]), y0, mid_avail)
        elif p == 6:
            used = self._table_middle(s, parse_table(blocks["单时间步七步计算流水线"]), y0, mid_avail,
                                      [58, 224, 372, 506], circle_first=True)
        else:
            used = self._table_middle(s, parse_table(blocks["三条核心耦合路径"]), y0, mid_avail,
                                      [176, 178, 390, 416])
        add_rule(s, MARGIN, rule_y, CONTENT_W, "line")
        self.label(s, MARGIN, rule_y + 8, "核心陈述")
        draw_lines(s, MARGIN, rule_y + 26, CONTENT_W, bot_h - 26, stmt_paras, stmt_pt, "text",
                   factor=1.38, para_space=4, safety=0.985)
        self.log("overview", p, f"mid={mid_avail:.0f} used={used:.0f} bot={bot_h:.0f}")

    def _table_middle(self, s, rows, y0, mid_avail, col_w, circle_first=False):
        t = None
        for cand in (14.5, 14, 13.5, 13, 12.5, 12, 11.5, 11):
            t = Table(col_w, rows[0], rows[1:], size=cand, header_size=cand, circle_first=circle_first,
                      sym_col=True, pad_y=round(9 + max(0.0, cand - 13) * 1.4), lf=1.32)
            if t.height() <= mid_avail:
                break
        h = t.height()
        y = y0 + max(0.0, (mid_avail - h) / 2)
        t.draw(s, MARGIN, y)
        return h

    def _p1_grid(self, s, rows, y0, mid_avail):
        gap = 14
        cw = (CONTENT_W - gap) / 2
        flds = [("物理对象", 1, "sub", 11), ("核心状态", 2, "primary", 11.5), ("边界简化", 3, "sub", 11)]
        cards = []
        for r in rows[1:]:
            fields = []
            need = 48.0
            for label, k, color, pt in flds:
                lines = wrap_text(r[k], cw - 90, pt, False, 0.98)
                fh = wrapped_height(lines, pt, 1.32)
                fields.append((label, color, pt, r[k], fh))
                need += max(fh + 5, 20)
            cards.append((r[0], fields, need + 14))
        row_h = [max(cards[i][2], cards[i + 1][2]) for i in range(0, len(cards), 2)]
        avail_h = min(mid_avail, sum(row_h) + gap * (len(row_h) - 1))
        scale = avail_h / (sum(row_h) + gap * (len(row_h) - 1)) if row_h else 1.0
        hs = [x * scale for x in row_h]
        ytop = y0 + max(0.0, (mid_avail - avail_h) / 2)
        yy0 = ytop
        for ri in range(len(row_h)):
            for ci in range(2):
                i = ri * 2 + ci
                if i >= len(cards):
                    continue
                name, fields, _need = cards[i]
                x = MARGIN + ci * (cw + gap)
                y = yy0
                ch = hs[ri]
                add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, cw, ch, fill="card", line="line", radius=0.05)
                add_shape(s, MSO_SHAPE.RECTANGLE, x, y + 12, 4, ch - 24, fill="primary")
                draw_lines(s, x + 18, y + 15, 26, 22, [f"0{i + 1}"], 13, "mid", True, factor=1.1)
                draw_lines(s, x + 46, y + 12, cw - 64, 26, [name], 16, "dark", True, factor=1.2)
                yy = y + 48
                for label, color, pt, val, fh in fields:
                    draw_lines(s, x + 18, yy + 1, 54, 16, [label], 9.5, "faint", True, factor=1.2)
                    draw_lines(s, x + 74, yy, cw - 92, fh, [val], pt, color, factor=1.32)
                    yy += max(fh + 5, 20)
            yy0 += hs[ri] + gap
        return avail_h

    def _p2_cards(self, s, rows, y0, mid_avail):
        gap = 14
        w = (CONTENT_W - gap * 4) / 5
        req = 0
        for r in rows[1:]:
            sym_lines = wrap_text(r[2], w - 28, 12, False, 0.98)
            mean_lines = wrap_text(r[3], w - 28, 11, False, 0.97)
            need = 98 + wrapped_height(sym_lines, 12, 1.32) + 8 + 9 + wrapped_height(mean_lines, 11, 1.42) + 16
            req = max(req, need)
        h = min(mid_avail - 2, req)
        y = y0 + max(0.0, (mid_avail - h) / 2)
        for i, r in enumerate(rows[1:]):
            dim, name, sym, mean = r[0], r[1], r[2], r[3]
            x = MARGIN + i * (w + gap)
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill="card", line="line", radius=0.05)
            add_shape(s, MSO_SHAPE.RECTANGLE, x, y, w, 4, fill="primary")
            draw_lines(s, x + 14, y + 16, w - 28, 18, [dim], 10, "faint", True, factor=1.2)
            draw_lines(s, x + 14, y + 38, w - 28, 44, [name], 15, "dark", True, factor=1.22)
            add_rule(s, x + 14, y + 88, w - 28, "hair")
            lines = wrap_text(sym, w - 28, 12, False, 0.98)
            sh = wrapped_height(lines, 12, 1.32)
            draw_lines(s, x + 14, y + 98, w - 28, sh, [sym], 12, "dark", factor=1.32)
            yy = y + 98 + sh + 8
            add_rule(s, x + 14, yy, w - 28, "hair")
            draw_lines(s, x + 14, yy + 9, w - 28, h - (yy - y) - 14, [mean], 11, "sub", factor=1.42)
        return h

    def _p5_layers(self, s, rows, y0, mid_avail):
        hdr = rows[0][1:]
        xs = [205, 150, 138, 315, 352]
        cards = []
        for r in rows[1:]:
            fields = []
            for k, (cap, val) in enumerate(zip(hdr, r[1:])):
                lines = wrap_text(val, xs[k + 1] - 18, 11.5, False, 0.98)
                fields.append((cap, lines))
            h = 28 + max(wrapped_height(l, 11.5, 1.36) for _, l in fields) + 20
            cards.append((r[0], fields, h))
        gap = 20
        total = sum(c[2] for c in cards) + gap * (len(cards) - 1)
        scale = min(1.0, mid_avail / total) if total else 1.0
        use_h = total * scale
        y = y0 + max(0.0, (mid_avail - use_h) / 2)
        for i, (name, fields, h) in enumerate(cards):
            hh = h * scale
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, y, CONTENT_W, hh, fill="card", line="line", radius=0.05)
            add_shape(s, MSO_SHAPE.RECTANGLE, MARGIN, y + 10, 4, hh - 20, fill="primary")
            draw_lines(s, MARGIN + 20, y + (hh - 22) / 2, 180, 26, [name], 15, "dark", True, factor=1.2)
            x = MARGIN + xs[0]
            for k, (cap, lines) in enumerate(fields):
                w = xs[k + 1]
                draw_lines(s, x, y + 13, w - 16, 14, [cap], 9.5, "faint", True, factor=1.2)
                draw_atom_lines(s, x, y + 31, w - 18, hh - 38, lines, 11.5, "text", factor=1.36)
                x += w
            if i < len(cards) - 1:
                add_arrow(s, 640, y + hh + 1, 640, y + hh + gap - 1, "mid", 1.5)
            y += hh + gap
        return use_h

    # --------------------------------------------------------------- formula
    def _left_height(self, items, fp):
        tot = sum(math_size("D", x, fp)[1] for x in items) + self.MATH_GAP_PX * (len(items) - 1)
        return 46 + tot + 12

    def _right_layout(self, rows, ranges, ts, ss):
        rw = self.RIGHT_W
        col_w = [rw * 0.26, rw * 0.49, rw * 0.25]
        t = Table(col_w, rows[0], rows[1:], size=ts, header_size=ts, sub_cols=(2,), sym_col=True, pad_y=5, lf=1.22)
        th = t.height()
        rl = [wrap_text(x, rw - 30, ss, False, 0.985) for x in ranges]
        box_h = 16 + sum(wrapped_height(l, ss, 1.3) for l in rl) + max(0, len(rl) - 1) * 4 * PX_PER_PT
        return dict(table=t, th=th, box_h=box_h, h=18 + th + 6 + 18 + box_h)

    def formula(self, p, page):
        blocks = page["blocks"]
        take = paragraphs(blocks["一句话结论"])[0]
        title = slide_title(page["title"])
        eqs = [ln.strip()[2:-2] for ln in blocks["核心公式"] if ln.strip().startswith("$$")]
        items = []
        for e in eqs:
            for it in parse_display(e):
                items.append(it[1] if it[0] == "eq" else e)
        rows = parse_table(blocks["参数含义"])
        logic = paragraphs(blocks["公式逻辑与来源"])
        ranges = paragraphs(blocks["参数取值范围"])

        y0 = self.header_height_for(take)
        logic_pt, logic_f = 12, 1.38
        logic_h = paras_height(logic, CONTENT_W, logic_pt, logic_f, 4, safety=0.985)
        bot_h = 26 + logic_h + 8
        rule_y = BOTTOM_Y - bot_h
        mid_avail = (rule_y - 12) - (y0 + 2)

        right_cands = [(11.5, 11), (11, 10.5), (10.5, 10.5), (10.5, 10), (10, 9.5), (9.5, 9.5), (9.5, 9), (9, 8.5)]
        fp_cands = [13.5, 13, 12.5, 12, 11.5, 11, 10.5]
        inner_w = self.LEFT_W - 36
        fp = None
        for cand in fp_cands:
            max_w = max(math_size("D", x, cand)[0] for x in items)
            if self._left_height(items, cand) <= mid_avail and max_w <= inner_w:
                fp = cand
                break
        if fp is None:
            max_w12 = max(math_size("D", x, 12)[0] for x in items)
            fp = min(12.0, max(10.0, 12.0 * inner_w / max_w12))
        lh = self._left_height(items, fp)
        rd = None
        ts = ss = None
        for cand_ts, cand_ss in right_cands:
            cand_rd = self._right_layout(rows, ranges, cand_ts, cand_ss)
            if cand_rd["h"] <= mid_avail:
                rd, ts, ss = cand_rd, cand_ts, cand_ss
                break
        if rd is None:
            ts, ss = right_cands[-1]
            rd = self._right_layout(rows, ranges, ts, ss)
        row_h = max(lh, rd["h"])
        slack = mid_avail - row_h
        ym = y0 + max(0.0, slack / 2)

        s = self.blank()
        self.header(s, self.eyebrow(p), title, take)
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, ym, self.LEFT_W, row_h, fill="card", line="line", radius=0.04)
        self.label(s, MARGIN + 16, ym + 13, "核心公式")
        self._draw_math_box(s, MARGIN + 14, ym + 36, self.LEFT_W - 28, row_h - 44, items, fp)

        rx = MARGIN + self.LEFT_W + self.GAP
        self.label(s, rx, ym, "参数含义")
        rd["table"].draw(s, rx, ym + 18)
        ry = ym + 18 + rd["th"] + 6
        self.label(s, rx, ry, "取值范围")
        box_y = ry + 18
        box_h = ym + row_h - box_y
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, rx, box_y, self.RIGHT_W, box_h, fill="soft", line=None, radius=0.04)
        add_shape(s, MSO_SHAPE.RECTANGLE, rx, box_y + 8, 3, box_h - 16, fill="mid")
        self._draw_range_box(s, rx + 16, box_y + 8, self.RIGHT_W - 30, box_h - 12, ranges, ss)

        add_rule(s, MARGIN, rule_y, CONTENT_W, "line")
        self.label(s, MARGIN, rule_y + 8, "公式逻辑与来源")
        draw_lines(s, MARGIN, rule_y + 26, CONTENT_W, bot_h - 26, logic, logic_pt, "text",
                   factor=logic_f, para_space=4, safety=0.985)
        self.log("formula", p, f"fp={fp} ts={ts} ss={ss} n={len(items)} left={lh:.0f} right={rd['h']:.0f} "
                               f"row={row_h:.0f} slack={slack:.0f}")

    def _draw_math_box(self, s, x, y, w, h, items, fp):
        tb = s.shapes.add_textbox(E(x), E(y), E(w), E(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        for i, latex in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            p.line_spacing = 1.0
            p.space_before = Pt(self.MATH_GAP_PX * 0.75 if i else 0)
            p.space_after = Pt(0)
            pPr = p._p.get_or_add_pPr()
            dr = etree.SubElement(pPr, "{%s}defRPr" % A_NS)
            dr.set("sz", str(int(round(fp * 100))))
            sf = etree.SubElement(dr, "{%s}solidFill" % A_NS)
            c = etree.SubElement(sf, "{%s}srgbClr" % A_NS)
            c.set("val", COLORS["dark"])
            ea = etree.SubElement(dr, "{%s}ea" % A_NS)
            ea.set("typeface", EA_FONT)
            a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
            a14.append(math_el("D", latex))
        return tb

    def _draw_range_box(self, s, x, y, w, h, paras, ss):
        tb = s.shapes.add_textbox(E(x), E(y), E(w), E(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        first = True
        for pi, para in enumerate(paras):
            lines = wrap_text(para, w, ss, False, 0.985)
            for li, atoms in enumerate(lines):
                p = tf.paragraphs[0] if first else tf.add_paragraph()
                _style_para(p, ss, "text", PP_ALIGN.LEFT, 1.3, 4 if (li == 0 and pi > 0) else 0,
                            math=atoms_math(atoms))
                for kind, val in atoms:
                    if kind == "t":
                        set_run(p.add_run(), val, ss, "text")
                    else:
                        a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
                        a14.append(math_el("I", val))
                first = False

    # ---------------------------------------------------------------- finish
    def finish(self):
        total = len(self.prs.slides)
        for i, slide in enumerate(self.prs.slides, 1):
            if i - 1 in self.no_footer:
                continue
            add_footer_text(slide, MARGIN, 688, 500, 16, "VFED 物理模型与协同仿真", PP_ALIGN.LEFT)
            add_footer_text(slide, 760, 688, 460, 16, f"{i} / {total}", PP_ALIGN.RIGHT)
        self.prs.save(OUT_PPTX)
        print("\n".join(self.report))
        print(f"SAVED {OUT_PPTX.name} slides={total}")


def add_footer_text(slide, x, y, w, h, text, align):
    tb = slide.shapes.add_textbox(E(x), E(y), E(w), E(h))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    set_run(run, text, 10, "faint")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pages = parse_outline(OUTLINE)
    deck = Deck()
    deck.cover()
    for idx, (a, b, zh, name) in enumerate(SECTIONS, 1):
        deck.divider(idx, zh, name, [(p, slide_title(pages[p]["title"])) for p in range(a, b + 1)], a, b)
        for p in range(a, b + 1):
            if p <= 7:
                deck.overview(p, pages[p])
            else:
                deck.formula(p, pages[p])
    deck.closing()
    deck.finish()


if __name__ == "__main__":
    main()
