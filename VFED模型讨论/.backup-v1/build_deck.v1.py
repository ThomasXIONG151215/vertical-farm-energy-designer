# -*- coding: utf-8 -*-
"""Build VFED模型讨论.pptx from the discussion outline markdown.

Usage: python build/build_deck.py
"""
from __future__ import annotations

import hashlib
import logging
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image, ImageFont  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from pptx.util import Emu, Pt  # noqa: E402
from lxml import etree  # noqa: E402

logging.getLogger("matplotlib").setLevel(logging.ERROR)
plt.rcParams["mathtext.fontset"] = "stixsans"
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["Arial"]

HERE = Path(__file__).resolve().parent
DECK = HERE.parent
REPO = DECK.parent
OUTLINE = REPO / "docs" / "planning" / "2026-12-14_vfed-model-discussion-outline.md"
FORMULA_DIR = HERE / "formulas"
OUT_PPTX = DECK / "VFED模型讨论.pptx"

COLORS = dict(
    primary="1F6E4E", dark="124B36", mid="4C9C7A", soft="F0F7F3", card="F7FAF8",
    head="E9F3EE", text="1A2420", sub="4A5A54", faint="8B9C96", line="D6E0DB",
    hair="E5EBE8", white="FFFFFF",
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


def tokenize(runs):
    toks = []
    for text, level in runs:
        if level != 0:
            if text:
                toks.append([text, level])
            continue
        buf = ""
        for ch in text:
            if is_cjk(ch):
                if buf:
                    toks.append([buf, 0])
                    buf = ""
                if ch in NO_START and toks and toks[-1][1] == 0 and not toks[-1][0].endswith(" "):
                    toks[-1][0] += ch
                else:
                    toks.append([ch, 0])
            elif ch == " ":
                buf += ch
                if buf.strip():
                    toks.append([buf, 0])
                    buf = ""
                elif toks:
                    toks[-1][0] += ch
            else:
                buf += ch
        if buf:
            toks.append([buf, 0])
    return [(t, l) for t, l in toks if t != ""]


def tok_width(text: str, level: int, pt: float, bold: bool) -> float:
    return text_width(text, pt if level == 0 else pt * 0.7, bold)


def wrap_runs(runs, max_w: float, pt: float, bold: bool = False, safety: float = 0.97):
    """Greedy wrap of rich runs into lines. Returns list of lines (list of (text, level))."""
    limit = max_w * safety
    lines, cur, cur_w = [], [], 0.0
    for text, level in tokenize(runs):
        w = tok_width(text, level, pt, bold)
        if cur and cur_w + w > limit and text.strip():
            lines.append(cur)
            cur, cur_w = [], 0.0
            if text.startswith(" "):
                text = text.lstrip(" ")
                w = tok_width(text, level, pt, bold)
        if not cur and not text.strip():
            continue
        cur.append((text, level))
        cur_w += w
    if cur:
        lines.append(cur)
    return lines


def line_h(pt: float, factor: float = 1.34) -> float:
    return pt * PX_PER_PT * factor


# ------------------------------------------------------------- pptx primitives
def set_run(run, text: str, pt: float, color: str, bold: bool = False, level: int = 0) -> None:
    run.text = text
    f = run.font
    f.size = Pt(pt * (1.0 if level == 0 else 0.7))
    f.bold = bold
    f.name = LATIN_FONT
    f.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    ea = etree.SubElement(rPr, qn("a:ea"))
    ea.set("typeface", EA_FONT)
    if level == -1:
        rPr.set("baseline", "-25000")
    elif level == 1:
        rPr.set("baseline", "30000")


def _norm_groups(groups):
    """Accept [[(text, level)]] (one line, one run), [[[(t, l)], [(t, l)]]] (lines) etc."""
    out = []
    for g in groups:
        if isinstance(g, tuple):
            out.append([[g]])
            continue
        lines = []
        for ln in g:
            lines.append([ln] if isinstance(ln, tuple) else ln)
        out.append(lines)
    return out


def fill_text_frame(tf, line_groups, pt: float, color: str, bold: bool = False,
                    align=PP_ALIGN.LEFT, factor: float = 1.34, para_space: float = 0) -> None:
    line_groups = _norm_groups(line_groups)
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    first = True
    for gi, lines in enumerate(line_groups):
        for li, line in enumerate(lines):
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.alignment = align
            p.line_spacing = Pt(pt * factor)
            p.space_before = Pt(para_space if (li == 0 and gi > 0) else 0)
            p.space_after = Pt(0)
            for text, level in line:
                if text:
                    set_run(p.add_run(), text, pt, color, bold, level)


def add_textbox(slide, x, y, w, h, line_groups, pt, color, bold=False, align=PP_ALIGN.LEFT,
                factor=1.34, anchor=MSO_ANCHOR.TOP, para_space=0):
    tb = slide.shapes.add_textbox(E(x), E(y), E(w), E(h))
    tf = tb.text_frame
    tf.vertical_anchor = anchor
    fill_text_frame(tf, line_groups, pt, color, bold, align, factor, para_space)
    return tb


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


# ---------------------------------------------------------- LaTeX (inline) runs
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "epsilon": "ε",
         "varepsilon": "ε", "eta": "η", "Gamma": "Γ", "theta": "θ", "lambda": "λ", "mu": "μ", "nu": "ν",
         "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ", "Phi": "Φ",
         "psi": "ψ", "omega": "ω", "Omega": "Ω", "zeta": "ζ", "kappa": "κ"}
SYMBOLS = {"times": "×", "cdot": "·", "pm": "±", "mp": "∓", "ge": "≥", "geq": "≥", "le": "≤", "leq": "≤",
           "ne": "≠", "neq": "≠", "propto": "∝", "circ": "°", "degree": "°", "in": "∈", "infty": "∞",
           "approx": "≈", "equiv": "≡", "quad": " ", "qquad": "  ", ",": " ", ";": " ", "!": "",
           "%": "%", "{": "{", "}": "}", "_": "_", "^": "^", "&": "&", "#": "#"}
FUNCS = dict(ln="ln", exp="exp", max="max", min="min", log="log", sum="Σ", prod="Π")
TEXT_CMDS = ("text", "mathrm", "operatorname", "mathbf", "mathit", "mathsf")


def cmd_text(tok: str) -> str:
    name = tok[1:]
    if name in GREEK:
        return GREEK[name]
    if name in SYMBOLS:
        return SYMBOLS[name]
    if name in FUNCS:
        return FUNCS[name]
    raise ValueError(f"未知 LaTeX 命令 {tok}")


def match_brace(s: str, i: int) -> int:
    """i points at '{'. Return index of matching '}'."""
    depth = 0
    k = i
    while k < len(s):
        ch = s[k]
        if ch == "\\" and k + 1 < len(s) and s[k + 1] in "{}":
            k += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return k
        k += 1
    raise ValueError(f"花括号不匹配: {s[i:i+40]}")


def read_group(s: str, i: int):
    if i < len(s) and s[i] == "{":
        j = match_brace(s, i)
        return s[i + 1:j], j + 1
    if i < len(s) and s[i] == "\\":
        m = re.match(r"\\[A-Za-z]+", s[i:])
        tok = m.group(0)
        return tok, i + len(tok)
    return (s[i] if i < len(s) else ""), i + 1


def plain(runs) -> str:
    return "".join(t for t, _ in runs)


def inline_runs(math: str) -> list:
    out: list = []

    def emit(text, level):
        if text:
            out.append((text, level))

    def walk(s, level):
        i = 0
        while i < len(s):
            ch = s[i]
            if ch in "_^":
                lv = -1 if ch == "_" else 1
                i += 1
                g, i = read_group(s, i)
                walk(g, lv)
                continue
            if ch == "{":
                j = match_brace(s, i)
                walk(s[i + 1:j], level)
                i = j + 1
                continue
            if ch == "\\":
                m = re.match(r"\\([A-Za-z]+)", s[i:])
                if m:
                    name = m.group(1)
                    i += len(name) + 1
                    if name in TEXT_CMDS:
                        j = match_brace(s, i)
                        emit(s[i + 1:j], level)
                        i = j + 1
                        continue
                    if name == "frac":
                        a, i = read_group(s, i)
                        b, i = read_group(s, i)
                        num, den = plain(inline_runs(a)), plain(inline_runs(b))
                        if re.search(r"[+\-−]", num) or "×" in num:
                            num = f"({num})"
                        if re.search(r"[+\-−]", den) or "×" in den:
                            den = f"({den})"
                        emit(f"{num}/{den}", level)
                        continue
                    if name == "sqrt":
                        g, i = read_group(s, i)
                        emit("√(" + plain(inline_runs(g)) + ")", level)
                        continue
                    if name == "dot":
                        g, i = read_group(s, i)
                        inner = plain(inline_runs(g))
                        emit({"m": "ṁ", "M": "Ṁ"}.get(inner, inner), level)
                        continue
                    if name in ("left", "right"):
                        if i < len(s) and s[i] in "()[]|.":
                            emit(s[i], level)
                            i += 1
                        continue
                    if name == "qquad":
                        emit("  ", level)
                        continue
                    emit(cmd_text("\\" + name), level)
                    continue
                nxt = s[i + 1] if i + 1 < len(s) else ""
                if nxt in SYMBOLS:
                    emit(SYMBOLS[nxt], level)
                    i += 2
                    continue
                if nxt == "\\":
                    i += 2
                    continue
                i += 1
                continue
            if ch == "-":
                emit("−", level)
                i += 1
                continue
            emit(ch, level)
            i += 1

    walk(math, 0)
    return out


def rich_runs(s: str) -> list:
    parts = s.split("$")
    if len(parts) % 2 == 0:
        raise ValueError(f"美元符号不配对: {s[:60]}")
    runs = []
    for k, part in enumerate(parts):
        if k % 2 == 0:
            if part:
                runs.append((part, 0))
        elif part.strip():
            runs.extend(inline_runs(part))
    return runs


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


# ---------------------------------------------------------- display formulas
def replace_cmd_braced(s: str, cmd: str, fn) -> str:
    out, i, tok = [], 0, "\\" + cmd + "{"
    while True:
        j = s.find(tok, i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j])
        k = j + len(tok)
        depth, m = 1, k
        while depth:
            if s[m] == "{" and s[m - 1] != "\\":
                depth += 1
            elif s[m] == "}" and s[m - 1] != "\\":
                depth -= 1
            m += 1
        out.append(fn(s[k:m - 1]))
        i = m
    return "".join(out)


def normalize(s: str) -> str:
    s = s.replace("\\dfrac", "\\frac").replace("\\!", "")
    s = replace_cmd_braced(s, "operatorname", lambda t: "\\mathrm{" + t + "}")
    s = replace_cmd_braced(s, "text", lambda t: "\\mathrm{" + t + "}")
    s = re.sub(r"\\ge(?![a-zA-Z])", lambda m: "\\geq", s)
    s = re.sub(r"\\le(?![a-zA-Z])", lambda m: "\\leq", s)
    return s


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
    if "\\begin{cases}" in f:
        lhs, rest = f.split("\\begin{cases}", 1)
        body, tail = (rest.split("\\end{cases}", 1) + [""])[:2]
        rows = []
        for r in split_top(body, "\\\\"):
            parts = split_top(r, "&")
            expr = parts[0].strip().rstrip(",")
            cond = parts[1].strip() if len(parts) > 1 else ""
            rows.append((expr, cond))
        return [("cases", lhs.strip(), rows, tail.strip())]
    return [("eq", e.strip().rstrip(",").strip()) for e in split_top(f, "\\qquad") if e.strip()]


def render_formula(latex: str, fontsize: float = 22, color: str = "#1A2420"):
    key = hashlib.md5(f"{fontsize}|{color}|{latex}".encode("utf-8")).hexdigest()[:16]
    path = FORMULA_DIR / f"{key}.png"
    if not path.exists():
        fig = plt.figure(figsize=(1, 1))
        fig.text(0, 0, f"${latex}$", fontsize=fontsize, color=color)
        fig.savefig(path, dpi=300, transparent=True, bbox_inches="tight", pad_inches=0.02)
        plt.close(fig)
    with Image.open(path) as im:
        w, h = im.size
    return path, w * 96 / 300, h * 96 / 300


class Block:
    """A display-formula block with natural (unscaled) sizes in px."""

    def __init__(self, kind, png=None, lhs=None, rows=None):
        self.kind, self.png, self.lhs, self.rows = kind, png, lhs, rows or []
        if kind == "eq":
            self.w, self.h = png[1], png[2]
        else:
            expr_w = max(r[0][1] for r in rows)
            expr_h = sum(max(r[0][2], r[3]) for r in rows) + 10 * (len(rows) - 1)
            cond_w = max((r[2] for r in rows), default=0)
            self.w = (lhs[1] if lhs else 0) + 18 + expr_w + (14 + cond_w if cond_w else 0)
            self.h = expr_h


def make_block(item, page: int) -> Block:
    if item[0] == "eq":
        return Block("eq", png=render_formula(normalize(item[1])))
    _, lhs, rows, tail = item
    lhs_png = render_formula(normalize(lhs), 22) if lhs else None
    built = []
    for expr, cond in rows:
        expr_png = render_formula(normalize(expr), 22)
        if any(is_cjk(ch) for ch in cond):
            txt = re.sub(r"\\text\{([^{}]*)\}", r"\1", cond)
            built.append((expr_png, ("text", txt), text_width(txt, 11) + 6, line_h(11)))
        elif cond:
            cpng = render_formula(normalize(cond), 14, "#4A5A54")
            built.append((expr_png, ("png", cpng), cpng[1], cpng[2]))
        else:
            built.append((expr_png, None, 0, 0))
    if tail:
        raise ValueError(f"第 {page} 页 cases 后存在未处理内容: {tail}")
    return Block("cases", lhs=lhs_png, rows=built)


# -------------------------------------------------------------------- table
class Table:
    def __init__(self, col_w, header, rows, size=12, header_size=11, bold_first=False,
                 circle_first=False, sub_cols=()):
        self.col_w, self.size, self.header_size = col_w, size, header_size
        self.header = [rich_runs(h) for h in header]
        self.rows = [[rich_runs(c) for c in r] for r in rows]
        self.bold_first, self.circle_first, self.sub_cols = bold_first, circle_first, set(sub_cols)

    def layout(self):
        self.hdr_lines = [wrap_runs(h, w - 14, self.header_size, True) for h, w in zip(self.header, self.col_w)]
        self.row_lines = [[wrap_runs(c, w - 14, self.size) for c, w in zip(r, self.col_w)] for r in self.rows]
        self.lh_h = line_h(self.header_size, 1.25)
        self.lh = line_h(self.size, 1.3)
        self.hdr_h = max(len(l) for l in self.hdr_lines) * self.lh_h + 12
        self.row_h = [max(len(l) for l in rl) * self.lh + 11 for rl in self.row_lines]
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
            add_textbox(slide, cx + 7, y + 6, w - 14, self.hdr_h - 6, [lines], self.header_size, "dark", True,
                        factor=1.25)
            cx += w
        yy = y + self.hdr_h
        for ri, (rl, rh) in enumerate(zip(self.row_lines, self.row_h)):
            cx = x
            for ci, (lines, w) in enumerate(zip(rl, self.col_w)):
                if self.circle_first and ci == 0:
                    d = 28
                    ov = add_shape(slide, MSO_SHAPE.OVAL, cx + 7, yy + (rh - d) / 2, d, d, fill="primary")
                    tf = ov.text_frame
                    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                    fill_text_frame(tf, [[[(lines and plain(lines[0]) or "", 0)]]], 11, "white", True,
                                    PP_ALIGN.CENTER, 1.0)
                    tf.margin_left = tf.margin_right = 0
                else:
                    color = "sub" if ci in self.sub_cols else "text"
                    bold = self.bold_first and ci == 0
                    add_textbox(slide, cx + 7, yy + 5.5, w - 14, rh - 6, [lines], self.size, color, bold, factor=1.3)
                cx += w
            yy += rh
            if ri < len(self.row_h) - 1:
                add_rule(slide, x, yy - 0.5, total_w)
        return self.h


# ---------------------------------------------------------------------- deck
SECTIONS = [
    (1, 2, "第一部分", "系统组成与物理边界",
     ["VFED 把人工光植物工厂抽象为四个相互耦合的物理子系统。",
      "五项输出指标把仿真结果归一化为可比较的物理量与经济量。"]),
    (3, 4, "第二部分", "系统输入参数",
     ["全部输入参数分为气象与电价、栽培室围护与空间、环境调控设备、作物生理四组。",
      "每个参数在物理公式中对应一个符号，并给出典型工程取值范围。"]),
    (5, 7, "第三部分", "作物、环境与能源的时序交互",
     ["三个时间层级组织全年的计算顺序。",
      "每个时间步内的七个计算环节按固定顺序推进栽培室状态与作物干重。"]),
    (8, 30, "第四部分", "各核心物理模型",
     ["每页给出一个核心模型的公式、参数含义、公式逻辑与来源以及参数取值范围。",
      "非核心的经验分支与默认关闭的模块不在本部分展开。"]),
]
SUBGROUPS = [(8, 14, "环境热湿与围护"), (15, 21, "环境调控设备"), (22, 24, "作物生理"), (25, 30, "光伏储能与经济性")]


def eyebrow_for(p: int) -> str:
    for a, b, zh, name, _ in SECTIONS:
        if a <= p <= b:
            if p >= 8:
                for sa, sb, sub in SUBGROUPS:
                    if sa <= p <= sb:
                        return f"{zh} {name} · {sub}"
            return f"{zh} {name}"
    return ""


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = E(1280)
        self.prs.slide_height = E(720)
        self.report: list = []
        self.no_footer = set()

    def blank(self):
        return self.prs.slides.add_slide(self.prs.slide_layouts[6])

    def log(self, kind, page, note=""):
        self.report.append(f"{len(self.prs.slides):02d} {kind:<8} p{page:<2} {note}")

    # ---------------------------------------------------------------- common
    def header(self, slide, eyebrow, title, takeaway_runs):
        add_textbox(slide, MARGIN, 26, CONTENT_W, 18, [[[(eyebrow, 0)]]], 10.5, "faint")
        add_textbox(slide, MARGIN, 46, CONTENT_W, 36, [[[(title, 0)]]], 22, "dark", True, factor=1.2)
        lines = wrap_runs(takeaway_runs, 1120, 13)
        band_h = len(lines) * line_h(13) + 16
        add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 92, CONTENT_W, band_h, fill="soft")
        add_shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 92, 4, band_h, fill="primary")
        add_textbox(slide, MARGIN + 16, 100, 1124, band_h - 16, [lines], 13, "primary")
        y = 92 + band_h + 12
        add_rule(slide, MARGIN, y, CONTENT_W, "line")
        return y + 12

    def label(self, slide, x, y, text):
        add_textbox(slide, x, y, 300, 18, [[[(text, 0)]]], 11, "mid", True)

    # ----------------------------------------------------------------- cover
    def cover(self):
        s = self.blank()
        add_shape(s, MSO_SHAPE.RECTANGLE, 0, 0, 28, 720, fill="primary")
        add_textbox(s, 90, 200, 1000, 20, [[("Vertical Farm Energy Designer（VFED）", 0)]], 13, "mid", True)
        add_textbox(s, 90, 232, 1000, 60, [[("VFED 物理模型与协同仿真", 0)]], 40, "dark", True, factor=1.15)
        add_rule(s, 92, 312, 120, "primary", 3)
        add_textbox(s, 90, 336, 1000, 30, [[("人工光植物工厂 作物 环境 能源 耦合模型讨论", 0)]], 18, "sub")
        add_textbox(s, 90, 620, 1000, 20, [[("讨论稿 2026 年 12 月", 0)]], 12, "faint")
        self.no_footer.add(len(self.prs.slides) - 1)
        self.log("cover", 0)

    # --------------------------------------------------------------- divider
    def divider(self, idx, zh, name, lead, page_list):
        s = self.blank()
        add_textbox(s, MARGIN, 150, 600, 70, [[(f"0{idx}", 0)]], 54, "mid", True, factor=1.0)
        add_textbox(s, MARGIN, 230, 1100, 54, [[(name, 0)]], 30, "dark", True, factor=1.2)
        add_textbox(s, MARGIN, 292, 1000, 60, [[[(t, 0)] for t in lead]], 14, "sub", para_space=4)
        items = [f"P{p} {t}" for p, t in page_list]
        half = (len(items) + 1) // 2 if len(items) > 10 else len(items)
        cols = [items[:half], items[half:]] if len(items) > 10 else [items]
        y = 400
        for ci, col in enumerate(cols):
            add_textbox(s, MARGIN + ci * 580, y, 560, 20, [[[(zh, 0)]]], 11, "mid", True)
            add_textbox(s, MARGIN + ci * 580, y + 24, 560, len(col) * line_h(12, 1.5) + 6,
                        [[[(t, 0)]] for t in col], 12, "sub", factor=1.5)
        self.log("divider", 0, name)

    # --------------------------------------------------------------- closing
    def closing(self):
        s = self.blank()
        y0 = self.header(s, "全文总结", "模型链与建模边界",
                         rich_runs("栽培室温度与含湿量是环境模型的核心状态量，作物干重是耦合作物与环境的状态量。"
                                   "三个状态量在 600 s 的物理步长内按固定顺序推进。"))
        items = [
            ("作物", "蒸腾速率由干重、饱和水汽压差与光暗响应决定，干重由光合与呼吸的差值积分得到。"),
            ("环境", "栽培室热湿平衡把 LED 发热、HVAC 与除湿机出力、围护与渗风、作物蒸腾潜热汇总为温度与含湿量的变化率。"),
            ("能源", "光伏阵列、电池储能与电网在逐时尺度上平衡设施用电，并归一化为单位产量能耗与单位产量成本。"),
        ]
        y = y0 + 4
        for tag, text in items:
            lines = wrap_runs(rich_runs(text), 1040, 13)
            h = len(lines) * line_h(13, 1.38) + 16
            add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, y, CONTENT_W, h, fill="card", line="line", radius=0.06)
            add_textbox(s, MARGIN + 14, y + 8, 80, h - 16, [[[(tag, 0)]]], 12.5, "primary", True)
            add_textbox(s, MARGIN + 100, y + 8, 1040, h - 16, [lines], 13, "text", factor=1.38)
            y += h + 10
        y += 8
        self.label(s, MARGIN, y, "已知简化与边界")
        y += 24
        bullets = [
            "栽培室按单区均匀混合控制体建模，无窗设计下太阳辐射得热取零。",
            "CO2 浓度按设定值恒定，不做动态质量平衡。",
            "叶片温度近似等于栽培室空气温度，蒸腾速率因此偏低几个百分点。",
            "作物生长采用单状态干重模型，光合参数按商业 PFAL 产量带标定。",
            "电池日历老化的温度关系在标定区间外按边界值钳位，不外推。",
        ]
        for i, b in enumerate(bullets, 1):
            lines = wrap_runs(rich_runs(b), 1100, 12.5)
            h = len(lines) * line_h(12.5, 1.38)
            add_textbox(s, MARGIN, y, 24, 20, [[(f"{i}", 0)]], 11, "mid", True)
            add_textbox(s, MARGIN + 24, y, 1100, h, [lines], 12.5, "sub", factor=1.38)
            y += h + 6
        self.log("closing", 0, f"end_y={y:.0f}")

    # ------------------------------------------------------------- overview
    def overview(self, p, page):
        blocks = page["blocks"]
        takeaway = rich_runs(paragraphs(blocks["一句话结论"])[0])
        title = slide_title(page["title"])
        s = self.blank()
        y0 = self.header(s, eyebrow_for(p), title, takeaway)
        avail = BOTTOM_Y - y0
        stmt = [rich_runs(t) for t in paragraphs(blocks["核心陈述"])]
        table_label = next((l for l in page["order"] if l not in ("一句话结论", "核心陈述", "页面布局建议")
                            and any(ln.strip().startswith("|") for ln in blocks[l])), None)
        rows = parse_table(blocks[table_label]) if table_label else []
        ok = False
        for psize, tsize in ((13, 12), (12.5, 11.5), (12, 11)):
            stmt_lines = [wrap_runs(r, CONTENT_W, psize, safety=0.99) for r in stmt]
            bot_h = 20 + sum(len(l) for l in stmt_lines) * line_h(psize, 1.38) + 6
            mid_h = avail - 18 - bot_h
            need = self._overview_middle(s, p, rows, y0, mid_h, tsize, dry=True)
            if need <= mid_h + 0.5:
                ok = True
                break
        used = self._overview_middle(s, p, rows, y0, mid_h, tsize, dry=False)
        yb = y0 + mid_h + 9
        add_rule(s, MARGIN, yb, CONTENT_W)
        self.label(s, MARGIN, yb + 9, "核心陈述")
        add_textbox(s, MARGIN, yb + 29, CONTENT_W, bot_h - 20, stmt_lines, psize, "text", factor=1.38, para_space=4)
        self.log("overview", p, f"need={used:.0f} mid={mid_h:.0f} bot={bot_h:.0f} {'OK' if ok else 'OVERFLOW'}")

    def _overview_middle(self, s, p, rows, y0, mid_h, tsize, dry):
        if p == 1:
            return self._p1_grid(s, rows, y0, mid_h, tsize, dry)
        if p == 2:
            return self._p2_cards(s, rows, y0, mid_h, tsize, dry)
        if p in (3, 4):
            return self._table_middle(s, rows, y0, mid_h, tsize, [110, 230, 170, 150, 500], dry, bold_first=True)
        if p == 5:
            return self._p5_layers(s, rows, y0, mid_h, tsize, dry)
        if p == 6:
            return self._table_middle(s, rows, y0, mid_h, tsize, [60, 230, 380, 490], dry, circle_first=True)
        return self._table_middle(s, rows, y0, mid_h, tsize, [180, 180, 400, 400], dry)

    def _table_middle(self, s, rows, y0, mid_h, tsize, col_w, dry, bold_first=False, circle_first=False):
        t = Table(col_w, rows[0], rows[1:], size=tsize, bold_first=bold_first, circle_first=circle_first)
        h = t.height()
        y = y0 + max(0, (mid_h - h) / 2)
        if not dry:
            t.draw(s, MARGIN, y)
        return h

    def _card(self, s, x, y, w, h, lines_by_style, dry, fill="card"):
        if dry:
            return
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill=fill, line="line", radius=0.06)
        yy = y + 12
        for lines, pt, color, bold, factor in lines_by_style:
            add_textbox(s, x + 14, yy, w - 28, len(lines) * line_h(pt, factor) + 2, [lines], pt, color, bold, factor=factor)
            yy += len(lines) * line_h(pt, factor) + 6

    def _p1_grid(self, s, rows, y0, mid_h, tsize, dry):
        iface = [
            ("输出 → 设备与作物：$T_z$、$W_z$、VPD", "← 输入：设备出力 $Q$ 与 $M$，作物蒸腾潜热，围护传热 $Q_{\\text{wall}}$"),
            ("输出 → 栽培室：制冷量、除湿量、照明发热", "← 输入：$T_z$、$W_z$ 与电功率"),
            ("输出 → 栽培室：蒸腾速率 $E_{\\text{trans}}$ 与潜热", "← 输入：$T_z$、VPD 与 PAR"),
            ("输出 → 设备：电功率", "← 输入：设备用电负荷与光伏发电"),
        ]
        specs = []
        for (name, obj, state, simp), (o1, o2) in zip(rows[1:], iface):
            specs.append([
                (wrap_runs(rich_runs(name), 532, 14, True), 14, "dark", True, 1.2),
                (wrap_runs(rich_runs(obj), 532, 10.5), 10.5, "faint", False, 1.3),
                (wrap_runs(rich_runs(state), 532, 11.5), 11.5, "primary", False, 1.3),
                (wrap_runs(rich_runs(o1), 532, 10.5), 10.5, "sub", False, 1.3),
                (wrap_runs(rich_runs(o2), 532, 10.5), 10.5, "sub", False, 1.3),
                (wrap_runs(rich_runs("简化：" + simp), 532, 10), 10, "faint", False, 1.3),
            ])
        hts = [12 + sum(len(l) * line_h(pt, f) + 6 for l, pt, _, _, f in sp) + 6 for sp in specs]
        h1 = max(hts[0], hts[1])
        h2 = max(hts[2], hts[3])
        gap = 36
        total = h1 + gap + h2
        y = y0 + max(0, (mid_h - total) / 2)
        if not dry:
            w = 560
            self._card(s, MARGIN, y, w, h1, specs[0], dry)
            self._card(s, MARGIN + w + 40, y, w, h1, specs[1], dry)
            self._card(s, MARGIN, y + h1 + gap, w, h2, specs[2], dry)
            self._card(s, MARGIN + w + 40, y + h1 + gap, w, h2, specs[3], dry)
            add_arrow(s, MARGIN + w + 4, y + h1 / 2, MARGIN + w + 36, y + h1 / 2, "mid", 1.5, both=True)
            add_arrow(s, MARGIN + w / 2, y + h1 + 4, MARGIN + w / 2, y + h1 + gap - 4, "mid", 1.5, both=True)
            add_arrow(s, MARGIN + w + 40 + w / 2, y + h1 + 4, MARGIN + w + 40 + w / 2, y + h1 + gap - 4, "mid", 1.5, both=True)
        return total

    def _p2_cards(self, s, rows, y0, mid_h, tsize, dry):
        n = len(rows) - 1
        gap = 16
        w = (CONTENT_W - gap * (n - 1)) / n
        specs = []
        for dim, name, sym, mean in rows[1:]:
            specs.append([
                (wrap_runs(rich_runs(dim), w - 28, 10), 10, "faint", False, 1.3),
                (wrap_runs(rich_runs(name), w - 28, 14, True), 14, "dark", True, 1.25),
                (wrap_runs(rich_runs(sym), w - 28, 12), 12, "primary", False, 1.3),
                (wrap_runs(rich_runs(mean), w - 28, 11), 11, "sub", False, 1.38),
            ])
        h = max(12 + sum(len(l) * line_h(pt, f) + 6 for l, pt, _, _, f in sp) + 6 for sp in specs)
        y = y0 + max(0, (mid_h - h) / 2)
        if not dry:
            for i, sp in enumerate(specs):
                self._card(s, MARGIN + i * (w + gap), y, w, h, sp, dry)
        return h

    def _p5_layers(self, s, rows, y0, mid_h, tsize, dry):
        hdr = rows[0][1:]
        cards = []
        for r in rows[1:]:
            fields = []
            for cap, val in zip(hdr, r[1:]):
                lines = wrap_runs(rich_runs(val), 296, 11.5)
                fields.append((cap, lines))
            h = 14 + 13 + 4 + max(len(l) for _, l in fields) * line_h(11.5, 1.3) + 12
            cards.append((wrap_runs(rich_runs(r[0]), 180, 13.5, True), fields, h))
        gap = 26
        total = sum(c[2] for c in cards) + gap * (len(cards) - 1)
        y = y0 + max(0, (mid_h - total) / 2)
        if not dry:
            xs = [200, 150, 150, 320, 340]
            for i, (title_lines, fields, h) in enumerate(cards):
                add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN, y, CONTENT_W, h, fill="card", line="line", radius=0.06)
                add_shape(s, MSO_SHAPE.RECTANGLE, MARGIN, y + 10, 4, h - 20, fill="primary")
                add_textbox(s, MARGIN + 16, y + h / 2 - len(title_lines) * line_h(13.5, 1.2) / 2, 180,
                            len(title_lines) * line_h(13.5, 1.2), [title_lines], 13.5, "dark", True, factor=1.2)
                x = MARGIN + xs[0]
                for (cap, lines), w in zip(fields, xs[1:]):
                    add_textbox(s, x, y + 12, w, 14, [[[(cap, 0)]]], 9.5, "faint")
                    add_textbox(s, x, y + 27, w, len(lines) * line_h(11.5, 1.3), [lines], 11.5, "text", factor=1.3)
                    x += w
                if i < len(cards) - 1:
                    add_arrow(s, 640, y + h + 2, 640, y + h + gap - 2, "mid", 1.5)
                y += h + gap
        return total

    # --------------------------------------------------------------- formula
    def header_height(self, takeaway_runs) -> float:
        lines = wrap_runs(takeaway_runs, 1120, 13)
        return 92 + len(lines) * line_h(13) + 16 + 24

    def formula(self, p, page):
        blocks = page["blocks"]
        takeaway = rich_runs(paragraphs(blocks["一句话结论"])[0])
        title = slide_title(page["title"])
        eqs = [ln.strip()[2:-2] for ln in blocks["核心公式"] if ln.strip().startswith("$$")]
        try:
            items = [it for e in eqs for it in parse_display(e)]
            blk = [make_block(it, p) for it in items]
        except Exception as exc:
            raise RuntimeError(f"第 {p} 页公式解析失败: {exc}") from exc
        rows = parse_table(blocks["参数含义"])
        logic = [rich_runs(t) for t in paragraphs(blocks["公式逻辑与来源"])]
        ranges = [rich_runs(t) for t in paragraphs(blocks["参数取值范围"])]
        avail = BOTTOM_Y - self.header_height(takeaway)
        fit = self._fit_formula(blk, rows, logic, ranges, avail)
        if fit is None:
            self._formula_split(p, title, takeaway, blk, rows, logic, ranges)
            return
        s = self.blank()
        y0 = self.header(s, eyebrow_for(p), title, takeaway)
        self._draw_formula(s, p, y0, fit)
        self.log("formula", p, f"blocks={len(blk)} s={fit['s']:.2f} card_w={fit['card_w']:.0f} "
                              f"mid={fit['mid_h']:.0f} bot={fit['bot_h']:.0f} OK")

    def _fit_formula(self, blk, rows, logic, ranges, avail):
        max_w = max(b.w for b in blk)
        sum_h = sum(b.h for b in blk)
        n = len(blk)
        left_w = 620
        right_w = CONTENT_W - left_w - 24
        cap = max(480, min(660, max_w + 48))
        widths = sorted({480, 540, 600, 660, int(cap)} , reverse=True)
        widths = [w for w in widths if 480 <= w <= cap]
        for tsize, psize, floor in ((12, 12.5, 0.72), (11.5, 12, 0.72), (11, 11.5, 0.72)):
            lh = line_h(psize, 1.38)
            ll = [wrap_runs(r, left_w, psize, safety=0.98) for r in logic]
            rl = [wrap_runs(r, right_w, psize, safety=0.98) for r in ranges]
            bot_h = max(20 + sum(len(l) for l in ll) * lh, 20 + sum(len(l) for l in rl) * lh) + 6
            for card_w in widths:
                table_w = CONTENT_W - card_w - 24
                table = Table([table_w * 0.30, table_w * 0.48, table_w * 0.22], rows[0], rows[1:],
                              size=tsize, sub_cols=(2,))
                tbl_h = table.height()
                s = min(1.0, (card_w - 28) / max_w)
                if s < floor:
                    continue
                card_h = 48 + sum_h * s + 12 * (n - 1)
                mid_h = max(card_h, tbl_h + 20)
                total = mid_h + 18 + bot_h
                if total > avail:
                    s = max(floor, s - (total - avail) / sum_h)
                    card_h = 48 + sum_h * s + 12 * (n - 1)
                    mid_h = max(card_h, tbl_h + 20)
                    total = mid_h + 18 + bot_h
                if total <= avail:
                    return dict(card_w=card_w, table=table, s=s, card_h=card_h, mid_h=mid_h, bot_h=bot_h,
                                left_w=left_w, right_w=right_w, ll=ll, rl=rl, psize=psize, blk=blk, total=total)
        return None

    def _draw_card(self, s, x, y, w, h, blk, sc, y_off=0.0):
        add_shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill="card", line="line", radius=0.05)
        self.label(s, x + 14, y + 12, "核心公式")
        inner_w = w - 28
        yy = y + 48 + y_off
        for b in blk:
            if b.kind == "eq":
                pw, ph = b.w * sc, b.h * sc
                s.shapes.add_picture(str(b.png[0]), E(x + 14 + (inner_w - pw) / 2), E(yy), E(pw), E(ph))
            else:
                cx = x + 14 + (inner_w - b.w * sc) / 2
                top = yy
                if b.lhs:
                    pw, ph = b.lhs[1] * sc, b.lhs[2] * sc
                    s.shapes.add_picture(str(b.lhs[0]), E(cx), E(top + (b.h * sc - ph) / 2), E(pw), E(ph))
                    cx += pw
                br = add_shape(s, MSO_SHAPE.LEFT_BRACE, cx + 2, top + 2, 16, b.h * sc - 4, line="text", line_w=1.25)
                cx += 20
                expr_w = max(r[0][1] for r in b.rows) * sc
                ry = top
                for expr_png, cond, cond_w, cond_h in b.rows:
                    pw, ph = expr_png[1] * sc, expr_png[2] * sc
                    s.shapes.add_picture(str(expr_png[0]), E(cx), E(ry), E(pw), E(ph))
                    row_h = max(ph, cond_h)
                    if cond and cond[0] == "png":
                        cw, ch = cond[1][1], cond[1][2]
                        s.shapes.add_picture(str(cond[1][0]), E(cx + expr_w + 14), E(ry + (row_h - ch) / 2), E(cw), E(ch))
                    elif cond:
                        add_textbox(s, cx + expr_w + 14, ry + (row_h - cond_h) / 2, cond_w, cond_h,
                                    [[[(cond[1], 0)]]], 11, "sub", anchor=MSO_ANCHOR.MIDDLE)
                    ry += row_h + 10
                br.height = E(ry - 10 - top - 4)
            yy += b.h * sc + 12
        return yy - 12

    def _draw_formula(self, s, p, y0, fit):
        blk, sc = fit["blk"], fit["s"]
        card_w, mid_h = fit["card_w"], fit["mid_h"]
        self._draw_card(s, MARGIN, y0, card_w, mid_h, blk, sc, y_off=max(0.0, (mid_h - fit["card_h"]) / 2))
        tx = MARGIN + card_w + 24
        self.label(s, tx, y0, "参数含义")
        fit["table"].draw(s, tx, y0 + 20)
        yb = y0 + mid_h + 9
        add_rule(s, MARGIN, yb, CONTENT_W)
        self.label(s, MARGIN, yb + 9, "公式逻辑与来源")
        add_textbox(s, MARGIN, yb + 29, fit["left_w"], fit["bot_h"] - 20, fit["ll"], fit["psize"], "text",
                    factor=1.38, para_space=4)
        rx = MARGIN + fit["left_w"] + 24
        self.label(s, rx, yb + 9, "参数取值范围")
        add_textbox(s, rx, yb + 29, fit["right_w"], fit["bot_h"] - 20, fit["rl"], fit["psize"], "text",
                    factor=1.38, para_space=4)

    def _formula_split(self, p, title, takeaway, blk, rows, logic, ranges):
        """Slide A: full-width formula card + logic. Slide B: parameter table + value ranges."""
        n = len(blk)
        max_w = max(b.w for b in blk)
        sum_h = sum(b.h for b in blk)
        avail = BOTTOM_Y - self.header_height(takeaway)
        ll = [wrap_runs(r, CONTENT_W, 12.5, safety=0.99) for r in logic]
        bot_h = 20 + sum(len(l) for l in ll) * line_h(12.5, 1.38) + 6
        sc = max(0.6, min(1.0, 1132 / max_w, (avail - 18 - bot_h - 48 - 12 * (n - 1)) / sum_h))
        card_h = 48 + sum_h * sc + 12 * (n - 1)
        s = self.blank()
        y0 = self.header(s, eyebrow_for(p), title, takeaway)
        self._draw_card(s, MARGIN, y0, CONTENT_W, card_h, blk, sc)
        yb = y0 + card_h + 9
        add_rule(s, MARGIN, yb, CONTENT_W)
        self.label(s, MARGIN, yb + 9, "公式逻辑与来源")
        add_textbox(s, MARGIN, yb + 29, CONTENT_W, bot_h - 20, ll, 12.5, "text", factor=1.38, para_space=4)
        self.log("formulaA", p, f"blocks={n} s={sc:.2f} card_h={card_h:.0f} end={yb + bot_h:.0f} SPLIT")
        s2 = self.blank()
        y0 = self.header(s2, eyebrow_for(p), title + "（续）", takeaway)
        tw = 640
        table = Table([190, 330, 120], rows[0], rows[1:], size=12, sub_cols=(2,))
        th = table.height()
        rx = MARGIN + tw + 24
        rw = CONTENT_W - tw - 24
        rl = [wrap_runs(r, rw, 12.5, safety=0.98) for r in ranges]
        rlh = sum(len(l) for l in rl) * line_h(12.5, 1.38) + 8
        content_h = 20 + max(th, rlh)
        yc = y0 + max(0.0, (BOTTOM_Y - y0 - content_h) / 2)
        self.label(s2, MARGIN, yc, "参数含义")
        table.draw(s2, MARGIN, yc + 20)
        self.label(s2, rx, yc, "参数取值范围")
        add_textbox(s2, rx, yc + 20, rw, rlh, rl, 12.5, "text", factor=1.38, para_space=4)
        self.log("formulaB", p, f"table_h={th:.0f} text_h={rlh:.0f} content_h={content_h:.0f} SPLIT")

    # --------------------------------------------------------------- finish
    def finish(self):
        total = len(self.prs.slides)
        for i, slide in enumerate(self.prs.slides, 1):
            if i - 1 in self.no_footer:
                continue
            add_textbox(slide, MARGIN, 686, 500, 16, [[("VFED 物理模型与协同仿真", 0)]], 10, "faint")
            add_textbox(slide, 760, 686, 460, 16, [[(f"{i} / {total}", 0)]], 10, "faint", align=PP_ALIGN.RIGHT)
        self.prs.save(OUT_PPTX)
        print("\n".join(self.report))
        print(f"SAVED {OUT_PPTX.name} slides={total}")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    FORMULA_DIR.mkdir(parents=True, exist_ok=True)
    pages = parse_outline(OUTLINE)
    deck = Deck()
    deck.cover()
    for idx, (a, b, zh, name, lead) in enumerate(SECTIONS, 1):
        deck.divider(idx, zh, name, lead, [(p, slide_title(pages[p]["title"])) for p in range(a, b + 1)])
        for p in range(a, b + 1):
            if p <= 7:
                deck.overview(p, pages[p])
            else:
                deck.formula(p, pages[p])
    deck.closing()
    deck.finish()


if __name__ == "__main__":
    main()
