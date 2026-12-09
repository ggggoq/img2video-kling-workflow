#!/usr/bin/env python3
"""同一时间栅格拼图：上排成片 / 下排参考，每 step 秒一格，覆盖 0-dur。"""
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"


def grab(path, t, w=300, h=534):
    cmd = [str(FF), "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
           "-vf", f"scale={w}:{h}", "-f", "image2pipe", "-vcodec", "png", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    import io
    return Image.open(io.BytesIO(raw)).convert("RGB")


def strip(path, ts, w=300, h=534, label=""):
    cells = []
    for t in ts:
        im = grab(path, t, w, h)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 66, 16], fill=(0, 0, 0))
        d.text((2, 2), f"{t:.2f}", fill=(0, 255, 0))
        cells.append(im)
    out = Image.new("RGB", (w * len(cells), h + 18), (255, 255, 255))
    for i, im in enumerate(cells):
        out.paste(im, (i * w, 18))
    d = ImageDraw.Draw(out)
    d.text((2, 2), label, fill=(200, 0, 0))
    return out


gen, ref = Path(sys.argv[1]), Path(sys.argv[2])
dur = float(sys.argv[3]) if len(sys.argv) > 3 else 4.9
step = float(sys.argv[4]) if len(sys.argv) > 4 else 0.25
outp = Path(sys.argv[5]) if len(sys.argv) > 5 else Path("_r3_strip.jpg")
ts = [round(step * i, 2) for i in range(int(dur / step) + 1)]
a = strip(gen, ts, label="GEN")
b = strip(ref, ts, label="REF")
canvas = Image.new("RGB", (a.width, a.height + b.height), (255, 255, 255))
canvas.paste(a, (0, 0))
canvas.paste(b, (0, a.height))
canvas.save(outp, quality=88)
print("saved", outp, canvas.size)
