# -*- coding: utf-8 -*-
"""Build VFED模型讨论_v2.1.pptx (OMML + native PowerPoint tables edition).

Pipeline
1. `python measure_math.py` converts every LaTeX snippet in the outline to OMML
   via pandoc and measures its rendered size through PowerPoint COM.
2. `python build_deck.py` lays the deck out from the outline + caches using
   native PowerPoint tables and reflowable paragraphs.

Usage: python build/build_deck.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt
from lxml import etree

HERE = Path(__file__).resolve().parent
DECK = HERE.parent
REPO = DECK.parent
OUTLINE = REPO / "docs" / "planning" / "2026-12-14_vfed-model-discussion-outline.md"
OUT_PPTX = DECK / "VFED模型讨论_v3.pptx"
TEXTS = DECK / "VFED模型讨论_点位文案.md"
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
BOTTOM_Y = 666

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
A14_NS = "http://schemas.microsoft.com/office/drawing/2010/main"
NO_STYLE_GUID = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"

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
LINE_BASE = 1.2
MATH_LH = 1.08


def line_h(pt: float, factor: float = 1.34) -> float:
    return pt * PX_PER_PT * factor


def tokens_have_math(tokens) -> bool:
    return any(k == "m" for k, _ in tokens)


def wrapped_height(lines, pt: float, factor: float) -> float:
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


def wrap_tokens(tokens, max_w: float, pt: float, bold: bool = False, safety: float = 0.94):
    limit = max(20.0, max_w * safety)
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
    return lines or [[]]


def wrap_text(s: str, max_w: float, pt: float, bold: bool = False, safety: float = 0.94):
    return wrap_tokens(rich_tokens(s), max_w, pt, bold, safety)


def paras_height(paras, w, pt, factor=1.34, para_space=0.0, bold=False, safety=0.95):
    total = sum(wrapped_height(wrap_text(s, w, pt, bold, safety), pt, factor) for s in paras)
    return total + max(0, len(paras) - 1) * para_space * PX_PER_PT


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


def _style_para(p, pt, color, align, factor, space_before_pt, math=False, tab_right_emu=None):
    p.alignment = align
    p.line_spacing = factor / (LINE_BASE * (MATH_LH if math else 1.0))
    p.space_before = Pt(space_before_pt)
    p.space_after = Pt(0)
    pPr = p._p.get_or_add_pPr()
    if tab_right_emu is not None:
        tl = etree.SubElement(pPr, "{%s}tabLst" % A_NS)
        tb = etree.SubElement(tl, "{%s}tab" % A_NS)
        tb.set("pos", str(int(round(tab_right_emu))))
        tb.set("algn", "r")
    dr = etree.SubElement(pPr, "{%s}defRPr" % A_NS)
    dr.set("sz", str(int(round(pt * 100))))
    sf = etree.SubElement(dr, "{%s}solidFill" % A_NS)
    c = etree.SubElement(sf, "{%s}srgbClr" % A_NS)
    c.set("val", COLORS.get(color, color))
    ea = etree.SubElement(dr, "{%s}ea" % A_NS)
    ea.set("typeface", EA_FONT)


def append_rich_para(tf, text: str, pt: float, color: str, bold: bool = False,
                     align=PP_ALIGN.LEFT, factor: float = 1.34,
                     space_before_pt: float = 0.0, first: bool = False):
    """Write one logical paragraph (with natural PowerPoint word-wrap & inline OMML)."""
    tokens = rich_tokens(text)
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    _style_para(p, pt, color, align, factor, space_before_pt, math=tokens_have_math(tokens))
    for kind, val in tokens:
        if kind == "t":
            set_run(p.add_run(), val, pt, color, bold)
        else:
            a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
            a14.append(math_el("I", val))
    return p


def new_text_shape(slide, x, y, w, h, name=None, anchor=MSO_ANCHOR.TOP,
                   margins=(0, 0, 0, 0), wrap=True):
    """Frameless rectangle shape used as a text carrier (not a separate text box)."""
    shp = add_shape(slide, MSO_SHAPE.RECTANGLE, x, y, w, h, fill=None, line=None)
    tf = shp.text_frame
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    ml, mr, mt, mb = margins
    tf.margin_left = E(ml)
    tf.margin_right = E(mr)
    tf.margin_top = E(mt)
    tf.margin_bottom = E(mb)
    tf.vertical_anchor = anchor
    if name:
        shp.name = name
    return shp, tf


def draw_lines(slide, x, y, w, h, paras, pt, color, bold=False, align=PP_ALIGN.LEFT,
               factor=1.34, anchor=MSO_ANCHOR.TOP, para_space=0.0):
    tb, tf = new_text_shape(slide, x, y, w, h, anchor=anchor)
    for i, s in enumerate(paras):
        append_rich_para(tf, s, pt, color, bold, align, factor,
                         para_space if i > 0 else 0.0, first=(i == 0))
    return tb


def append_math_para(tf, latex, fp, space_before_pt, first=False):
    """Append one centered display-OMML paragraph (same settings as the old math box)."""
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    p.line_spacing = 1.0
    p.space_before = Pt(space_before_pt)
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
    return p


def draw_labeled_box(slide, x, y, w, h, heading, paras, pt, color="text",
                     heading_pt=10.5, heading_color="mid", factor=1.36, para_space=4.0,
                     fill=None, line=None, radius=None, pad_x=0, pad_y=0, name=None):
    """One consolidated shape holding a bold heading paragraph + body paragraphs."""
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = add_shape(slide, kind, x, y, w, h, fill=fill, line=line, radius=radius)
    if name:
        shp.name = name
    tf = shp.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = E(pad_x)
    tf.margin_right = E(pad_x)
    tf.margin_top = E(pad_y)
    tf.margin_bottom = E(pad_y)
    tf.vertical_anchor = MSO_ANCHOR.TOP
    append_rich_para(tf, heading, heading_pt, heading_color, True, PP_ALIGN.LEFT, 1.2, 0.0, first=True)
    for i, s in enumerate(paras):
        append_rich_para(tf, s, pt, color, False, PP_ALIGN.LEFT, factor,
                         4.0 if i == 0 else para_space, first=False)
    return shp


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


def add_rule(slide, x, y, w, color="hair", h=1.0):
    return add_shape(slide, MSO_SHAPE.RECTANGLE, x, y, w, h, fill=color)


# ------------------------------------------------------ native PowerPoint table
def _set_cell_border(tcPr, tag: str, color: str | None, pt_w: float = 0.75):
    for old in tcPr.findall(f"{{{A_NS}}}{tag}"):
        tcPr.remove(old)
    ln = etree.SubElement(tcPr, f"{{{A_NS}}}{tag}")
    if color is None:
        etree.SubElement(ln, f"{{{A_NS}}}noFill")
    else:
        ln.set("w", str(int(round(pt_w * 12700))))
        ln.set("cap", "flat")
        ln.set("cmpd", "sng")
        ln.set("algn", "ctr")
        sf = etree.SubElement(ln, f"{{{A_NS}}}solidFill")
        sc = etree.SubElement(sf, f"{{{A_NS}}}srgbClr")
        sc.set("val", COLORS.get(color, color))


def _clear_table_style(tbl):
    tblPr = tbl._tbl.tblPr
    if tblPr is None:
        return
    for attr in ("bandRow", "bandCol", "firstRow", "lastRow", "firstCol", "lastCol"):
        tblPr.set(attr, "0")
    for old in tblPr.findall(f"{{{A_NS}}}tableStyleId"):
        tblPr.remove(old)
    sid = etree.SubElement(tblPr, f"{{{A_NS}}}tableStyleId")
    sid.text = NO_STYLE_GUID


def _style_cell(cell, fill_key: str | None, pad_x: float, pad_y: float,
                top_border=None, bot_border=None, top_w=0.75, bot_w=0.75,
                anchor=MSO_ANCHOR.MIDDLE):
    cell.vertical_anchor = anchor
    cell.margin_left = E(pad_x)
    cell.margin_right = E(pad_x)
    cell.margin_top = E(pad_y)
    cell.margin_bottom = E(pad_y)
    if fill_key:
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(fill_key)
    else:
        cell.fill.background()
    tcPr = cell._tc.get_or_add_tcPr()
    _set_cell_border(tcPr, "lnL", None)
    _set_cell_border(tcPr, "lnR", None)
    _set_cell_border(tcPr, "lnT", top_border, top_w)
    _set_cell_border(tcPr, "lnB", bot_border, bot_w)


class NativeTable:
    """Real editable PowerPoint table (slide.shapes.add_table) with inline OMML."""

    def __init__(self, col_w, header, rows, size=11.0, header_size=None,
                 bold_cols=(), primary_cols=(), sub_cols=(), center_cols=(),
                 pad_x=8.0, pad_y=6.0, lf=1.28, show_header=True,
                 header_fill="head", zebra=True, outer_border=True,
                 caption=None, caption_pt=10.5, caption_color="mid", caption_h=18.0,
                 name=None):
        self.col_w = list(col_w)
        self.caption = caption
        self.caption_pt = caption_pt
        self.caption_color = caption_color
        self.caption_h = caption_h
        self.name = name
        self.header = header
        self.rows = rows
        self.size = size
        self.header_size = header_size or size
        self.bold_cols = set(bold_cols)
        self.primary_cols = set(primary_cols)
        self.sub_cols = set(sub_cols)
        self.center_cols = set(center_cols)
        self.pad_x = pad_x
        self.pad_y = pad_y
        self.lf = lf
        self.show_header = show_header
        self.header_fill = header_fill
        self.zebra = zebra
        self.outer_border = outer_border

    def layout(self):
        hs, sz = self.header_size, self.size
        inner_pad = 2 * self.pad_x + 4
        if self.show_header and self.header:
            h_lines = [wrap_text(c, w - inner_pad, hs, True, 0.94) for c, w in zip(self.header, self.col_w)]
            self.hdr_h = max(wrapped_height(l, hs, 1.24) for l in h_lines) + 2 * self.pad_y + 2
        else:
            self.hdr_h = 0.0
        self.row_h = []
        for r in self.rows:
            hs_row = []
            for ci, (c, w) in enumerate(zip(r, self.col_w)):
                is_b = ci in self.bold_cols
                lines = wrap_text(c, w - inner_pad, sz, is_b, 0.93)
                hs_row.append(wrapped_height(lines, sz, self.lf))
            self.row_h.append(max(hs_row) + 2 * self.pad_y + 2)
        self.cap_h = self.caption_h if self.caption else 0.0
        self.h = self.cap_h + self.hdr_h + sum(self.row_h)
        return self

    def height(self) -> float:
        return self.layout().h

    def draw(self, slide, x, y):
        self.layout()
        n_extra = (1 if self.caption else 0) + (1 if (self.show_header and self.header) else 0)
        n_rows = len(self.rows) + n_extra
        n_cols = len(self.col_w)
        total_w = sum(self.col_w)
        gf = slide.shapes.add_table(n_rows, n_cols, E(x), E(y), E(total_w), E(self.h))
        if self.name:
            gf.name = self.name
        tbl = gf.table
        _clear_table_style(tbl)
        for ci, w in enumerate(self.col_w):
            tbl.columns[ci].width = E(w)

        row_offset = 0
        if self.caption:
            tbl.rows[0].height = E(self.cap_h)
            c0 = tbl.cell(0, 0)
            if n_cols > 1:
                c0.merge(tbl.cell(0, n_cols - 1))
                c0 = tbl.cell(0, 0)
            _style_cell(c0, None, 0.0, 0.0, top_border=None, bot_border=None)
            append_rich_para(c0.text_frame, self.caption, self.caption_pt, self.caption_color,
                             True, PP_ALIGN.LEFT, 1.2, 0.0, first=True)
            row_offset = 1
        if self.show_header and self.header:
            tbl.rows[row_offset].height = E(self.hdr_h)
            for ci, text in enumerate(self.header):
                cell = tbl.cell(row_offset, ci)
                _style_cell(
                    cell, self.header_fill, self.pad_x, self.pad_y,
                    top_border="primary" if self.outer_border else None,
                    bot_border="line", top_w=1.25, bot_w=1.0,
                    anchor=MSO_ANCHOR.MIDDLE,
                )
                align = PP_ALIGN.CENTER if ci in self.center_cols else PP_ALIGN.LEFT
                append_rich_para(cell.text_frame, text, self.header_size, "dark",
                                 True, align, 1.24, 0.0, first=True)
            row_offset += 1

        last_ri = len(self.rows) - 1
        for ri, (r, rh) in enumerate(zip(self.rows, self.row_h)):
            tr_idx = ri + row_offset
            tbl.rows[tr_idx].height = E(rh)
            fill_key = "zebra" if (self.zebra and ri % 2 == 1) else "white"
            bot_b = ("line" if self.outer_border else None) if ri == last_ri else "hair"
            bot_w = 1.0 if ri == last_ri else 0.75
            for ci, text in enumerate(r):
                cell = tbl.cell(tr_idx, ci)
                _style_cell(
                    cell, fill_key, self.pad_x, self.pad_y,
                    top_border=None, bot_border=bot_b, bot_w=bot_w,
                    anchor=MSO_ANCHOR.MIDDLE,
                )
                if ci in self.primary_cols:
                    color = "primary"
                elif ci in self.sub_cols:
                    color = "sub"
                else:
                    color = "text"
                is_b = ci in self.bold_cols
                align = PP_ALIGN.CENTER if ci in self.center_cols else PP_ALIGN.LEFT
                append_rich_para(cell.text_frame, text, self.size, color,
                                 is_b, align, self.lf, 0.0, first=True)
        return gf, self.h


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


# -------------------------------------------------------------- point copy file
SECTION_RANGES = [(1, 2), (3, 4), (5, 7), (8, 30)]
TABLE_SUFFIXES = {"TABLE", "PARAMS", "SUMMARY", "BOUNDARY"}
SECTION_RE = re.compile(r"^## ([A-Z][A-Z0-9_]*)(?:\s+(.*?))?\s*$")
POINT_RE = re.compile(r"^### ([A-Z][A-Z0-9_]*\.[A-Z0-9_]+)\s*$")


def parse_point_file(path: Path):
    """Parse `VFED模型讨论_点位文案.md` -> (raw point bodies, section titles)."""
    raw: dict = {}
    titles: dict = {}
    cur_point = None
    buf: list = []

    def flush():
        nonlocal cur_point, buf
        if cur_point is not None:
            if cur_point in raw:
                raise ValueError(f"点位号重复：{cur_point}")
            raw[cur_point] = "\n".join(buf).strip()
        buf = []

    for ln in path.read_text(encoding="utf-8").split("\n"):
        m = POINT_RE.match(ln)
        if m:
            flush()
            cur_point = m.group(1)
            continue
        m = SECTION_RE.match(ln)
        if m:
            flush()
            cur_point = None
            titles[m.group(1)] = (m.group(2) or "").strip()
            continue
        if ln.startswith("#"):
            flush()
            cur_point = None
            continue
        if cur_point is not None:
            buf.append(ln)
    flush()
    return raw, titles


def strip_display_formula(body: str) -> str:
    """Strip $$ fences / code fences around a display LaTeX point."""
    t = body.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```\s*$", "", t)
    t = t.strip()
    if t.startswith("$$") and t.endswith("$$") and len(t) >= 4:
        t = t[2:-2]
    return t.strip()


def join_wrapped(lines) -> str:
    s = ""
    for nxt in lines:
        if s and nxt and s[-1].isascii() and s[-1].isalnum() and nxt[0].isascii() and nxt[0].isalnum():
            s += " " + nxt
        else:
            s += nxt
    return s


def prose_paras(body: str) -> list:
    """Blank line separates paragraphs; single wrapped lines join back together."""
    out = []
    for chunk in re.split(r"\n\s*\n", body.strip()):
        lines = [l.strip() for l in chunk.split("\n") if l.strip()]
        if lines:
            out.append(join_wrapped(lines))
    return out


def list_items(body: str) -> list:
    out = []
    for ln in body.split("\n"):
        t = ln.strip()
        if not t:
            continue
        out.append(re.sub(r"^[-*+]\s+", "", t))
    return out


class PointBook:
    """Point-by-point copy lookup + validation."""

    def __init__(self, path: Path):
        self.path = path
        self.raw, self.titles = parse_point_file(path)
        self.used: set = set()

    def _body(self, pid: str) -> str:
        if pid not in self.raw:
            raise KeyError(f"点位文案缺少点位 {pid}（文件：{self.path.name}）")
        self.used.add(pid)
        return self.raw[pid]

    def one(self, pid: str) -> str:
        paras = prose_paras(self._body(pid))
        if not paras:
            raise ValueError(f"点位 {pid} 内容为空")
        return "".join(paras)

    def paras(self, pid: str) -> list:
        paras = prose_paras(self._body(pid))
        if not paras:
            raise ValueError(f"点位 {pid} 内容为空")
        return paras

    def items(self, pid: str) -> list:
        items = list_items(self._body(pid))
        if not items:
            raise ValueError(f"点位 {pid} 内容为空")
        return items

    def table(self, pid: str) -> list:
        rows = parse_table(self._body(pid).split("\n"))
        if len(rows) < 2:
            raise ValueError(f"点位 {pid} 需要一张至少两行的 Markdown 表格")
        return rows

    def formula(self, pid: str) -> str:
        latex = strip_display_formula(self._body(pid))
        if not latex:
            raise ValueError(f"点位 {pid} 公式为空")
        return latex

    def title(self, sid: str) -> str:
        return self.titles.get(sid, "")

    def formulas_of(self, p: int) -> list:
        """All F1..Fn points of page p, in numeric order."""
        ids = [k for k in self.raw if re.fullmatch(rf"P{p}\.F\d+", k)]
        if not ids:
            raise KeyError(f"点位文案缺少 P{p}.F1 等公式点位")
        ids.sort(key=lambda k: int(k.rsplit("F", 1)[1]))
        return [self.formula(k) for k in ids]


def collect_math_snippets(path: Path):
    """Display + inline LaTeX snippets found in the point copy file."""
    raw, _ = parse_point_file(path)
    display, inline = [], []
    for pid, body in raw.items():
        if re.search(r"\.F\d+$", pid):
            latex = strip_display_formula(body)
            for it in parse_display(latex):
                display.append(it[1] if it[0] == "eq" else latex)
            continue
        for ln in body.split("\n"):
            if "$$" in ln:
                continue
            for m in re.finditer(r"(?<!\$)\$([^$\n]+?)\$(?!\$)", ln):
                segs = split_math_segments(m.group(1))
                for j, seg in enumerate(segs):
                    inline.append(seg + ("," if j < len(segs) - 1 else ""))
    return list(dict.fromkeys(display)), list(dict.fromkeys(inline))


# ---------------------------------------------------------------------- deck


class Deck:
    LEFT_W = 556
    GAP = 20
    RIGHT_W = 584
    MATH_GAP_PX = 9.0

    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = E(1280)
        self.prs.slide_height = E(720)
        self.report: list = []
        self.no_footer = set()
        self.book = PointBook(TEXTS)
        self.sections = []
        for idx, (a, b) in enumerate(SECTION_RANGES, 1):
            zh = self.book.title(f"S{idx}")
            name = self.book.one(f"S{idx}.NAME")
            desc = self.book.one(f"S{idx}.DESC")
            self.sections.append((idx, a, b, zh, name, desc))
        self.page_titles = {}
        for p in range(1, 31):
            t = self.book.title(f"P{p}")
            if not t:
                raise KeyError(f"点位文案缺少页面标题 `## P{p} 标题`")
            self.page_titles[p] = t

    def blank(self):
        return self.prs.slides.add_slide(self.prs.slide_layouts[6])

    def log(self, kind, page, note=""):
        self.report.append(f"{len(self.prs.slides):02d} {kind:<8} p{page:<2} {note}")

    def eyebrow(self, p):
        for idx, a, b, zh, name, _ in self.sections:
            if a <= p <= b:
                return f"{zh} {name}"
        return ""

    # ---------------------------------------------------------------- header
    def header_layout(self, take, tag="总述"):
        tw = CONTENT_W - 36
        lines = wrap_text(f"{tag}｜{take}", tw, 13, False, 0.96)
        band_h = wrapped_height(lines, 13, 1.34) + 16
        rule_y = 88 + band_h + 10
        return band_h, rule_y

    def header_height_for(self, take, tag="总述"):
        _, rule_y = self.header_layout(take, tag)
        return rule_y + 12

    def header(self, slide, eyebrow, title, take, tag="总述"):
        # Eyebrow + title live in one frameless shape (two paragraphs).
        sp, tf = new_text_shape(slide, MARGIN, 24, CONTENT_W, 62, name="页眉-标题")
        p = tf.paragraphs[0]
        _style_para(p, 10.5, "faint", PP_ALIGN.LEFT, 1.2, 0.0)
        set_run(p.add_run(), eyebrow, 10.5, "faint", False)
        p2 = tf.add_paragraph()
        gap_pt = max(0.0, ((43 - 24) - line_h(10.5, 1.2)) * 0.75)
        _style_para(p2, 22, "dark", PP_ALIGN.LEFT, 1.2, gap_pt)
        set_run(p2.add_run(), title, 22, "dark", True)

        band_h, rule_y = self.header_layout(take, tag)
        band = add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 88, CONTENT_W, band_h, fill="soft")
        band.name = "总述带"
        add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 88, 4, band_h, fill="primary")
        tf = band.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = E(18)
        tf.margin_right = E(16)
        tf.margin_top = E(6)
        tf.margin_bottom = E(6)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tokens = rich_tokens(take)
        p = tf.paragraphs[0]
        _style_para(p, 13, "primary", PP_ALIGN.LEFT, 1.34, 0.0, math=tokens_have_math(tokens))
        set_run(p.add_run(), f"{tag}  ", 11.5, "mid", True)
        for kind, val in tokens:
            if kind == "t":
                set_run(p.add_run(), val, 13, "primary", False)
            else:
                a14 = etree.SubElement(p._p, "{%s}m" % A14_NS, nsmap={"a14": A14_NS})
                a14.append(math_el("I", val))
        add_rule(slide, MARGIN, rule_y, CONTENT_W, "line")
        return rule_y + 12

    # ----------------------------------------------------------------- cover
    def cover(self):
        s = self.blank()
        add_shape(s, MSO_SHAPE.RECTANGLE, 0, 0, 26, 720, fill="primary")
        draw_lines(s, 86, 116, 620, 22, [self.book.one("COVER.EYEBROW")], 12, "mid", True, factor=1.2)
        draw_lines(s, 86, 206, 640, 84, [self.book.one("COVER.TITLE")], 38, "dark", True, factor=1.16)
        add_rule(s, 88, 300, 120, "primary", 3)
        draw_lines(s, 86, 324, 620, 40, [self.book.one("COVER.SUBTITLE")], 18, "sub", factor=1.3)
        draw_lines(s, 86, 610, 400, 20, [self.book.one("COVER.DATE")], 12, "faint", factor=1.2)

        toc_rows = []
        for idx, (_, a, b, zh, name, _) in enumerate(self.sections, 1):
            span = f"P{a}" if a == b else f"P{a} 至 P{b}"
            toc_rows.append([f"0{idx}", name, f"{span}（{b - a + 1} 页）"])
        toc = NativeTable(
            [56, 286, 120],
            ["章节", "内容结构", "页码"],
            toc_rows,
            size=13, header_size=11.5,
            bold_cols=(0, 1), primary_cols=(0,), sub_cols=(2,), center_cols=(0,),
            pad_x=10, pad_y=16, lf=1.28,
            name="封面目录表",
        )
        th = toc.height()
        toc.draw(s, 756, (720 - th) / 2)
        self.no_footer.add(len(self.prs.slides) - 1)
        self.log("cover", 0, f"toc_h={th:.0f}")

    # --------------------------------------------------------------- divider
    def divider(self, idx, zh, name, page_list, a, b):
        s = self.blank()
        draw_lines(s, MARGIN, 92, 300, 22, [zh], 12, "mid", True, factor=1.2)
        draw_lines(s, MARGIN, 114, 400, 100, [f"0{idx}"], 72, "primary", True, factor=1.0)
        draw_lines(s, MARGIN, 226, 420, 116, [name], 34, "dark", True, factor=1.2)
        add_rule(s, MARGIN + 2, 348, 84, "mid", 2)
        desc = self.sections[idx - 1][5]
        draw_lines(s, MARGIN, 366, 400, 180, [desc], 13, "sub", factor=1.45)
        draw_lines(s, MARGIN, 606, 300, 20, [f"P{a} 至 P{b} 共 {b - a + 1} 页"], 10.5, "faint", factor=1.2)

        tx, tw = 508, 712
        n = len(page_list)
        if n <= 8:
            rows = [[f"P{p}", title] for p, title in page_list]
            tbl = NativeTable(
                [72, tw - 72],
                ["页码", "本部分页面"],
                rows,
                size=13, header_size=11.5,
                bold_cols=(0,), primary_cols=(0,), center_cols=(0,),
                pad_x=10, pad_y=12, lf=1.30,
            )
        else:
            # 2-column paired table (4 native columns: 页码 | 页面 | 页码 | 页面)
            half = (n + 1) // 2
            rows = []
            for r in range(half):
                p1, t1 = page_list[r]
                if r + half < n:
                    p2, t2 = page_list[r + half]
                    rows.append([f"P{p1}", t1, f"P{p2}", t2])
                else:
                    rows.append([f"P{p1}", t1, "", ""])
            tbl = NativeTable(
                [50, tw / 2 - 50, 50, tw / 2 - 50],
                ["页码", "页面名称", "页码", "页面名称"],
                rows,
                size=10.5, header_size=10.5,
                bold_cols=(0, 2), primary_cols=(0, 2), center_cols=(0, 2),
                pad_x=6, pad_y=6, lf=1.22,
            )
        th = tbl.height()
        ty = max(72.0, (660 - th) / 2)
        tbl.draw(s, tx, ty)
        self.log("divider", 0, f"part {idx} items={n} tbl_h={th:.0f}")

    # --------------------------------------------------------------- closing
    def closing(self):
        s = self.blank()
        bk = self.book
        title = bk.title("CLOSING")
        if not title:
            raise KeyError("点位文案缺少 `## CLOSING 标题`")
        y0 = self.header(s, bk.one("CLOSING.EYEBROW"), title, bk.one("CLOSING.TAKE"),
                         tag=bk.one("LABELS.TAG_SUMMARY"))
        # Native table 1: 3-module summary
        srows = bk.table("CLOSING.SUMMARY")
        sum_tbl = NativeTable(
            [140, CONTENT_W - 140],
            srows[0], srows[1:],
            size=12, header_size=11.5,
            bold_cols=(0,), primary_cols=(0,),
            pad_x=10, pad_y=8, lf=1.34,
            name="总结表",
        )
        _, h1 = sum_tbl.draw(s, MARGIN, y0 + 2)

        y2 = y0 + 2 + h1 + 22
        brows = bk.table("CLOSING.BOUNDARY")
        bnd_tbl = NativeTable(
            [56, CONTENT_W - 56],
            brows[0], brows[1:],
            size=11.5, header_size=11,
            bold_cols=(0,), primary_cols=(0,), center_cols=(0,),
            pad_x=10, pad_y=7, lf=1.30,
            caption=bk.one("CLOSING.BOUNDARY_LABEL"), caption_h=20.0,
            name="简化与边界表",
        )
        _, h2 = bnd_tbl.draw(s, MARGIN, y2)
        self.log("closing", 0, f"end_y={y2 + h2:.0f}")

    # ------------------------------------------------------------- overview
    def overview(self, p):
        bk = self.book
        take = bk.one(f"P{p}.TAKE")
        title = self.page_titles[p]
        stmt_paras = bk.paras(f"P{p}.STATEMENT")
        stmt_pt = 12.5
        stmt_h = paras_height(stmt_paras, CONTENT_W, stmt_pt, 1.38, 4, safety=0.95)
        bot_h = 24 + stmt_h + 10
        rule_y = BOTTOM_Y - bot_h
        y0 = self.header_height_for(take, bk.one("LABELS.TAG_TAKE"))
        mid_avail = (rule_y - 12) - (y0 + 2)

        s = self.blank()
        self.header(s, self.eyebrow(p), title, take, tag=bk.one("LABELS.TAG_TAKE"))

        specs = {
            1: ([168, 282, 360, 350], dict(bold_cols=(0,), primary_cols=(0,), sub_cols=(3,))),
            2: ([130, 180, 240, 610], dict(bold_cols=(1,), primary_cols=(0,))),
            3: ([122, 232, 186, 154, 466], dict(bold_cols=(0,), primary_cols=(0,))),
            4: ([132, 234, 186, 152, 456], dict(bold_cols=(0,), primary_cols=(0,))),
            5: ([176, 146, 108, 360, 370], dict(bold_cols=(0,), primary_cols=(0,), center_cols=(2,))),
            6: ([60, 224, 370, 506], dict(bold_cols=(0, 1), primary_cols=(0,), center_cols=(0,))),
            7: ([176, 178, 390, 416], dict(bold_cols=(0,), primary_cols=(0,))),
        }
        col_w, kwargs = specs[p]
        rows = bk.table(f"P{p}.TABLE")
        used, chosen_pt = self._table_middle(s, p, rows, y0, mid_avail, col_w, **kwargs)

        add_rule(s, MARGIN, rule_y, CONTENT_W, "line")
        draw_labeled_box(s, MARGIN, rule_y + 8, CONTENT_W, bot_h - 8,
                         bk.one("LABELS.STATEMENT"), stmt_paras, stmt_pt, factor=1.38, para_space=4.0,
                         name="核心陈述")
        self.log("overview", p, f"pt={chosen_pt} mid={mid_avail:.0f} used={used:.0f} bot={bot_h:.0f}")

    def _table_middle(self, s, p, rows, y0, mid_avail, col_w, **kwargs):
        t = None
        chosen = 11.0
        for cand in (13.5, 13.0, 12.5, 12.0, 11.5, 11.0, 10.5):
            pad_y = round(6 + max(0.0, cand - 11.0) * 1.4)
            t = NativeTable(col_w, rows[0], rows[1:], size=cand, header_size=cand,
                            pad_x=8.0, pad_y=pad_y, lf=1.30, name=f"P{p} 中部表", **kwargs)
            if t.height() <= mid_avail - 6:
                chosen = cand
                break
        h = t.height()
        y = y0 + max(0.0, (mid_avail - h) / 2)
        t.draw(s, MARGIN, y)
        return h, chosen

    # --------------------------------------------------------------- formula
    def _left_height(self, items, fp):
        tot = sum(math_size("D", x, fp)[1] for x in items) + self.MATH_GAP_PX * (len(items) - 1)
        return 46 + tot + 14

    def _right_layout(self, rows, ranges, ts, ss):
        rw = self.RIGHT_W
        col_w = [rw * 0.27, rw * 0.49, rw * 0.24]
        t = NativeTable(
            col_w, rows[0], rows[1:], size=ts, header_size=ts,
            primary_cols=(0,), sub_cols=(2,),
            pad_x=7.0, pad_y=4.5, lf=1.22,
            caption=self.book.one("LABELS.PARAMS"), caption_h=18.0,
            name="参数含义表",
        )
        th = t.height()
        box_h = 20 + 22 + paras_height(ranges, rw - 32, ss, 1.32, 4.0, safety=0.94)
        return dict(table=t, th=th, box_h=box_h, h=th + 10 + box_h)

    def formula(self, p):
        bk = self.book
        take = bk.one(f"P{p}.TAKE")
        title = self.page_titles[p]
        items = []
        for e in bk.formulas_of(p):
            for it in parse_display(e):
                items.append(it[1] if it[0] == "eq" else e)
        rows = bk.table(f"P{p}.PARAMS")
        logic = bk.paras(f"P{p}.LOGIC")
        ranges = bk.items(f"P{p}.RANGES")

        y0 = self.header_height_for(take, bk.one("LABELS.TAG_TAKE"))
        logic_pt, logic_f = 11.5, 1.36
        logic_h = paras_height(logic, CONTENT_W, logic_pt, logic_f, 4.0, safety=0.95)
        bot_h = 24 + logic_h + 10
        rule_y = BOTTOM_Y - bot_h
        mid_avail = (rule_y - 12) - (y0 + 2)

        right_cands = [(11.5, 11.0), (11.0, 10.5), (10.5, 10.5), (10.5, 10.0),
                       (10.0, 9.5), (9.5, 9.5), (9.5, 9.0), (9.0, 8.5)]
        fp_cands = [13.5, 13.0, 12.5, 12.0, 11.5, 11.0, 10.5]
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
            if cand_rd["h"] <= mid_avail - 4:
                rd, ts, ss = cand_rd, cand_ts, cand_ss
                break
        if rd is None:
            ts, ss = right_cands[-1]
            rd = self._right_layout(rows, ranges, ts, ss)

        row_h = max(lh, rd["h"])
        slack = mid_avail - row_h
        ym = y0 + max(0.0, slack / 2)

        s = self.blank()
        self.header(s, self.eyebrow(p), title, take, tag=bk.one("LABELS.TAG_TAKE"))

        # Left: formula card (heading + display OMML paragraphs live in the card shape)
        card = add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, ym, self.LEFT_W, row_h,
                         fill="card", line="line", radius=0.04)
        card.name = "公式卡"
        tf = card.text_frame
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = E(14)
        tf.margin_right = E(14)
        tf.margin_top = E(12)
        tf.margin_bottom = E(8)
        tf.vertical_anchor = MSO_ANCHOR.TOP
        p0 = tf.paragraphs[0]
        _style_para(p0, 10.5, "mid", PP_ALIGN.LEFT, 1.2, 0.0)
        set_run(p0.add_run(), bk.one("LABELS.FORMULA"), 10.5, "mid", True)
        math_h = sum(math_size("D", x, fp)[1] for x in items) + self.MATH_GAP_PX * (len(items) - 1)
        target_top = 36 + max(0.0, (row_h - 44 - math_h) / 2)
        head_bottom = 12 + line_h(10.5, 1.2)
        first_sb = max(0.0, (target_top - head_bottom) * 0.75)
        for i, latex in enumerate(items):
            sb = first_sb if i == 0 else self.MATH_GAP_PX * 0.75
            append_math_para(tf, latex, fp, sb, first=False)

        # Right top: native PowerPoint parameter table (caption row = 参数含义)
        rx = MARGIN + self.LEFT_W + self.GAP
        rd["table"].draw(s, rx, ym)

        # Right bottom: single consolidated range box
        box_y = ym + rd["th"] + 10
        box_h = max(rd["box_h"], ym + row_h - box_y)
        draw_labeled_box(
            s, rx, box_y, self.RIGHT_W, box_h,
            bk.one("LABELS.RANGE"), ranges, ss, color="text",
            heading_pt=10.0, heading_color="mid", factor=1.32, para_space=4.0,
            fill="soft", line=None, radius=0.04, pad_x=14, pad_y=8, name="取值范围框",
        )
        add_shape(s, MSO_SHAPE.RECTANGLE, rx, box_y + 8, 3, box_h - 16, fill="mid")

        # Bottom: single consolidated logic & source box
        add_rule(s, MARGIN, rule_y, CONTENT_W, "line")
        draw_labeled_box(
            s, MARGIN, rule_y + 8, CONTENT_W, bot_h - 8,
            bk.one("LABELS.LOGIC"), logic, logic_pt, color="text",
            heading_pt=10.5, heading_color="mid", factor=logic_f, para_space=4.0,
            name="公式逻辑与来源",
        )
        self.log("formula", p, f"fp={fp:.1f} ts={ts} ss={ss} n={len(items)} left={lh:.0f} "
                               f"right={rd['h']:.0f} row={row_h:.0f} slack={slack:.0f}")

    # ---------------------------------------------------------------- finish
    def finish(self):
        total = len(self.prs.slides)
        foot = self.book.one("LABELS.FOOTER")
        for i, slide in enumerate(self.prs.slides, 1):
            if i - 1 in self.no_footer:
                continue
            _, tf = new_text_shape(slide, MARGIN, 688, CONTENT_W + 8, 16, name="页脚", wrap=False)
            p = tf.paragraphs[0]
            _style_para(p, 10, "faint", PP_ALIGN.LEFT, 1.2, 0.0, tab_right_emu=E(CONTENT_W))
            set_run(p.add_run(), foot, 10, "faint", False)
            set_run(p.add_run(), "\t" + f"{i} / {total}", 10, "faint", False)
        self.prs.save(OUT_PPTX)
        print("\n".join(self.report))
        print(f"SAVED {OUT_PPTX.name} slides={total}")


def ensure_math_cache():
    """Refresh OMML + metrics caches when the point copy file has new LaTeX."""
    display, inline = collect_math_snippets(TEXTS)

    def missing():
        md = [x for x in display if ("D|" + x) not in OMML_CACHE or x not in METRICS.get("D", {})]
        mi = [x for x in inline if ("I|" + x) not in OMML_CACHE or x not in METRICS.get("I", {})]
        return md, mi

    md, mi = missing()
    if md or mi:
        print(f"math cache missing display={len(md)} inline={len(mi)} -> running measure_math.py")
        subprocess.run([sys.executable, str(HERE / "measure_math.py")], cwd=str(HERE), check=True)
        OMML_CACHE.clear()
        OMML_CACHE.update(json.loads(OMML_CACHE_PATH.read_text(encoding="utf-8")))
        METRICS.clear()
        METRICS.update(json.loads(METRICS_PATH.read_text(encoding="utf-8")))
        md, mi = missing()
        if md or mi:
            raise RuntimeError(f"公式转换后仍缺 {len(md)} 条显示公式、{len(mi)} 条内联公式")
    print(f"math cache ok: display={len(display)} inline={len(inline)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ensure_math_cache()
    deck = Deck()
    deck.cover()
    for idx, a, b, zh, name, _ in deck.sections:
        deck.divider(idx, zh, name, [(p, deck.page_titles[p]) for p in range(a, b + 1)], a, b)
        for p in range(a, b + 1):
            if p <= 7:
                deck.overview(p)
            else:
                deck.formula(p)
    deck.closing()
    deck.finish()


if __name__ == "__main__":
    main()
