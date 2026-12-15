# -*- coding: utf-8 -*-
"""Compose exported slide PNGs into contact sheets for quick visual QA."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

qa = Path(__file__).resolve().parent.parent / "qa"
files = sorted(qa.glob("slide-*.png"))
if not files:
    sys.exit("no slides in qa/")
cols, rows = 3, 2
tw, th = 960, 540
per = cols * rows
for si in range(0, len(files), per):
    chunk = files[si:si + per]
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * 10, rows * th + (rows + 1) * 10), (200, 200, 200))
    for k, f in enumerate(chunk):
        im = Image.open(f).convert("RGB").resize((tw, th), Image.LANCZOS)
        x = 10 + (k % cols) * (tw + 10)
        y = 10 + (k // cols) * (th + 10)
        sheet.paste(im, (x, y))
        ImageDraw.Draw(sheet).text((x + 6, y + 4), f.stem, fill=(220, 40, 40))
    out = qa / f"sheet-{si // per + 1}.png"
    sheet.save(out)
    print(out.name, len(chunk))
