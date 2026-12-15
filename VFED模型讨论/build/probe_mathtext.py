# -*- coding: utf-8 -*-
"""Probe matplotlib mathtext coverage for every formula in the discussion outline.

The probe parses the outline, splits display formulas into single equations,
applies the compatibility mapping used by build_deck.py, and tries to render
each equation with MathTextParser. Output is a compact failure report.
"""
import os
import re
import sys
from collections import Counter

import matplotlib

matplotlib.use("Agg")
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.mathtext import MathTextParser  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUTLINE = os.path.join(ROOT, "docs", "planning", "2026-12-14_vfed-model-discussion-outline.md")
CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
INLINE = re.compile(r"(?<!\$)\$([^$\n]+?)\$(?!\$)")


def read_pages(text):
    pages, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^## 第 (\d+) 页", line)
        if m:
            cur = int(m.group(1))
            pages[cur] = []
            continue
        if cur is not None:
            pages[cur].append(line)
    return pages


def replace_cmd_braced(s, cmd, repl):
    """Replace every balanced \\cmd{...} with repl{...}."""
    out, i, key = [], 0, "\\" + cmd + "{"
    while i < len(s):
        j = s.find(key, i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j])
        k, depth = j + len(key), 1
        while k < len(s) and depth:
            if s[k] == "{":
                depth += 1
            elif s[k] == "}":
                depth -= 1
            k += 1
        out.append(repl + "{" + s[j + len(key):k - 1] + "}")
        i = k
    return "".join(out)


def normalize(s):
    s = s.replace("\\dfrac", "\\frac").replace("\\!", "")
    s = replace_cmd_braced(s, "operatorname", "\\mathrm")
    s = replace_cmd_braced(s, "text", "\\mathrm")
    return s.strip()


def split_top(s, sep):
    parts, depth, last, i = [], 0, 0, 0
    while i < len(s):
        c = s[i]
        if c in "{([":
            depth += 1
        elif c in "})]":
            depth -= 1
        elif depth == 0 and s.startswith(sep, i):
            parts.append(s[last:i])
            i += len(sep)
            last = i
            continue
        i += 1
    parts.append(s[last:])
    return [p.strip() for p in parts if p.strip()]


def display_segments(formula):
    """Return (equations, case_rows). case_rows = (expr, condition) pairs."""
    m = re.search(r"\\begin\{cases\}(.+?)\\end\{cases\}", formula, re.S)
    if not m:
        return split_top(formula, r"\qquad"), []
    rows = []
    for row in m.group(1).split(r"\\"):
        if "&" in row:
            expr, cond = row.rsplit("&", 1)
        else:
            expr, cond = row, ""
        rows.append((expr.strip().rstrip(","), cond.strip()))
    return [], rows


def try_parse(parser, s, size=20):
    try:
        parser.parse(s, dpi=72, prop=FontProperties(size=size))
        return None
    except Exception as e:  # noqa: BLE001
        msg = str(e).replace("\n", " | ")
        return msg[:160]


def main():
    print("deck dirs:", [ascii(p) for p in os.listdir(ROOT) if "VFED" in p])
    text = open(OUTLINE, encoding="utf-8").read()
    pages = read_pages(text)
    parser = MathTextParser("path")
    n_disp = n_eq = n_cases = n_fail = 0
    fails, cjk_hits, cmds = [], [], Counter()
    for pno, lines in pages.items():
        for raw in lines:
            if not raw.startswith("$$"):
                continue
            n_disp += 1
            formula = raw.strip().strip("$").strip()
            eqs, rows = display_segments(formula)
            n_cases += len(rows)
            segments = [("eq", e) for e in eqs] + [("case", r[0]) for r in rows]
            for kind, seg in segments:
                n_eq += 1
                norm = normalize(seg)
                cmds.update(re.findall(r"\\[A-Za-z]+", norm))
                if CJK.search(seg):
                    cjk_hits.append((pno, kind, ascii(seg)[:90]))
                err = try_parse(parser, "$" + norm + "$")
                if err:
                    n_fail += 1
                    fails.append((pno, kind, ascii(norm)[:110], err))
            for expr, cond in rows:
                if cond and not CJK.search(cond):
                    err = try_parse(parser, "$" + normalize(cond) + "$")
                    if err:
                        n_fail += 1
                        fails.append((pno, "cond", ascii(normalize(cond))[:110], err))
    print(f"pages={len(pages)} display_lines={n_disp} equations={n_eq} case_rows={n_cases} failures={n_fail}")
    print("commands:", " ".join(f"{k}:{v}" for k, v in sorted(cmds.items())))
    print(f"cjk_in_display={len(cjk_hits)}")
    for h in cjk_hits:
        print("  CJK", h)
    for f in fails[:40]:
        print("  FAIL", f)

    n_in = n_in_cjk = n_in_fail = 0
    in_fails = []
    for pno, lines in pages.items():
        for raw in lines:
            if raw.startswith("$$"):
                continue
            for m in INLINE.finditer(raw):
                n_in += 1
                seg = m.group(1)
                if CJK.search(seg):
                    n_in_cjk += 1
                err = try_parse(parser, "$" + normalize(seg) + "$", size=12)
                if err:
                    n_in_fail += 1
                    in_fails.append((pno, ascii(normalize(seg))[:80], err))
    print(f"inline={n_in} inline_cjk={n_in_cjk} inline_failures={n_in_fail}")
    for f in in_fails[:20]:
        print("  IFAIL", f)


if __name__ == "__main__":
    main()
