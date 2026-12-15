# -*- coding: utf-8 -*-
"""Convert LaTeX math snippets to OMML (Office Math Markup) via pandoc.

One pandoc run converts a whole batch. The returned dict maps
(kind, latex) -> serialized <m:oMath> element string.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
CACHE = HERE / "omml_cache.json"
PANDOC = r"C:/Program Files/Pandoc/pandoc.exe"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
NS = {"w": W, "m": M}


def _run_pandoc(snippets):
    """snippets: list of (latex, display). Returns list of oMath XML strings or None."""
    parts = []
    for latex, display in snippets:
        parts.append(("$$" + latex + "$$") if display else ("$" + latex + "$"))
        parts.append("")
    md = "\n".join(parts)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src = tmp / "in.md"
        out = tmp / "out.docx"
        src.write_text(md, encoding="utf-8")
        cmd = [PANDOC, "-f", "markdown", "-t", "docx", str(src), "-o", str(out)]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError("pandoc failed: " + r.stderr.decode("utf-8", "replace"))
        with zipfile.ZipFile(out) as z:
            xml = z.read("word/document.xml")
    root = etree.fromstring(xml)
    body = root.find("{%s}body" % W)
    out = []
    for p in body.findall("{%s}p" % W):
        oms = p.findall(".//{%s}oMath" % M)
        if len(oms) == 1:
            out.append(etree.tostring(oms[0], encoding="unicode"))
        else:
            out.append(None)
    return out


def convert(snippets, cache_path: Path = CACHE, verbose=True):
    """snippets: iterable of (latex, display). Returns dict (latex, display) -> omml str."""
    cache = {}
    if cache_path is not None and cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    todo = []
    seen = set()
    for latex, display in snippets:
        key = ("D|" if display else "I|") + latex
        if key in cache or key in seen:
            continue
        seen.add(key)
        todo.append((key, latex, display))
    if todo:
        res = _run_pandoc([(latex, display) for _, latex, display in todo])
        bad = []
        for (key, latex, display), val in zip(todo, res):
            if val is None:
                bad.append((latex, display))
            else:
                cache[key] = val
        if bad:
            # fall back one-by-one to isolate offenders
            still = []
            for latex, display in bad:
                one = _run_pandoc([(latex, display)])
                key = ("D|" if display else "I|") + latex
                if one and one[0]:
                    cache[key] = one[0]
                else:
                    still.append(latex)
            if still:
                raise RuntimeError("OMML 转换失败: " + " || ".join(still[:5]))
        if cache_path is not None:
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        if verbose:
            print(f"omml: converted {len(todo)} snippets (cache {len(cache)})")
    return cache
