# -*- coding: utf-8 -*-
"""Convert every LaTeX snippet in the outline to OMML and measure its rendered size.

Usage: python measure_math.py

Outputs (next to this script):
  omml_math_cache.json   LaTeX -> serialized <m:oMath> (display and inline separate)
  math_metrics.json      LaTeX -> [width_px, height_px] at 12 pt (display and inline)
  math_probe.pptx        temporary probe deck rendered and measured by PowerPoint COM
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_deck as bd  # noqa: E402
import omml  # noqa: E402
from lxml import etree  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402

ALPHA = "http://schemas.openxmlformats.org/drawingml/2006/main"
A14 = "http://schemas.microsoft.com/office/drawing/2010/main"
CACHE = HERE / "omml_math_cache.json"
METRICS = HERE / "math_metrics.json"
PROBE = HERE / "math_probe.pptx"
PROBE_JSON = HERE / "math_probe.json"
MEASURE_PS1 = HERE / "measure_probe.ps1"


def collect():
    return bd.collect_math_snippets(bd.TEXTS)


def math_el(cache, kind, latex):
    v = cache[kind + "|" + latex]
    v = re.sub(r'\s+xmlns:(?!m=)[a-zA-Z0-9]+="[^"]*"', "", v)
    return etree.fromstring(v)


def probe_pptx(display, inline, cache):
    prs = Presentation()
    prs.slide_width = Emu(1280 * 9525)
    prs.slide_height = Emu(720 * 9525)
    index = {}
    for kind, items in (("d", display), ("i", inline)):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        for n, latex in enumerate(items):
            name = f"{kind}_{n:03d}"
            index[name] = latex
            tb = s.shapes.add_textbox(Emu(40 * 9525), Emu(40 * 9525), Emu(1200 * 9525), Emu(150 * 9525))
            tb.name = name
            tf = tb.text_frame
            tf.word_wrap = False
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            p = tf.paragraphs[0]
            pPr = p._p.get_or_add_pPr()
            dr = etree.SubElement(pPr, "{%s}defRPr" % ALPHA)
            dr.set("sz", "1200")
            sf = etree.SubElement(dr, "{%s}solidFill" % ALPHA)
            c = etree.SubElement(sf, "{%s}srgbClr" % ALPHA)
            c.set("val", "124B36")
            a14 = etree.SubElement(p._p, "{%s}m" % A14, nsmap={"a14": A14})
            a14.append(math_el(cache, "D" if kind == "d" else "I", latex))
    prs.save(PROBE)
    PROBE_JSON.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")


def run_powershell():
    cmd = [
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(MEASURE_PS1), "-Pptx", str(PROBE), "-Out", str(HERE / "math_probe_out.json"),
    ]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout.decode("utf-8", "replace") + "\n" + r.stderr.decode("utf-8", "replace") + "\n")
        raise SystemExit("PowerPoint measurement failed")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    display, inline = collect()
    print(f"display={len(display)} inline={len(inline)}")
    cache = omml.convert([(x, True) for x in display] + [(x, False) for x in inline], CACHE)
    probe_pptx(display, inline, cache)
    run_powershell()
    raw = json.loads((HERE / "math_probe_out.json").read_text(encoding="utf-8-sig"))
    index = json.loads(PROBE_JSON.read_text(encoding="utf-8"))
    metrics = {"D": {}, "I": {}}
    for name, pair in raw.items():
        latex = index[name]
        kind = "D" if name.startswith("d_") else "I"
        metrics[kind][latex] = [round(pair[0] * 96 / 72, 2), round(pair[1] * 96 / 72, 2)]
    METRICS.write_text(json.dumps(metrics, ensure_ascii=False), encoding="utf-8")
    print(f"metrics: display={len(metrics['D'])} inline={len(metrics['I'])} -> {METRICS.name}")


if __name__ == "__main__":
    main()
