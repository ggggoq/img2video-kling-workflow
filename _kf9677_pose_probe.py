#!/usr/bin/env python3
"""KF96467710 姿态候选探针：给定组号与时间点，画一排小骨架供人工挑干净帧。

用法： python _kf9677_pose_probe.py 1 1.0 2.0 3.0
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import mediapipe as mp
from PIL import Image, ImageDraw, ImageFont
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96467710"
TMP = Path("F:/jp_tmp_frames/kf9677_probe")

CONN = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]
W, H = 360, 640
BG = (243, 241, 236)
GREEN = (0, 160, 60)
RED = (200, 30, 30)
FILL = (212, 212, 204)
TRUNK = [(11, 12), (11, 23), (12, 24), (23, 24), (11, 13), (13, 15),
         (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]


def one(pts) -> Image.Image:
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
    bw, bh = max(bx1 - bx0, 1e-3), max(by1 - by0, 1e-3)
    scale = min(W * 0.86 / bw, H * 0.92 / bh)
    offx = (W - bw * scale) / 2 - bx0 * scale
    offy = (H - bh * scale) / 2 - by0 * scale
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    xy = [(p.x * scale + offx, p.y * scale + offy) for p in pts]
    ok = [p.visibility >= 0.35 for p in pts]
    for a_, b_ in TRUNK:
        if ok[a_] and ok[b_]:
            d.line([xy[a_], xy[b_]], fill=FILL, width=22)
    for a_, b_ in CONN:
        if ok[a_] and ok[b_]:
            d.line([xy[a_], xy[b_]], fill=GREEN, width=4)
    for (x, y), k in zip(xy, ok):
        if k:
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=RED)
    return canvas


def main() -> int:
    g = int(sys.argv[1])
    times = [float(a) for a in sys.argv[2:]]
    video = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3)
    det = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    cells = []
    for t in times:
        f = TMP / f"g{g}_{t:.2f}.jpg"
        subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(video),
                        "-frames:v", "1", "-q:v", "2", "-y", str(f)], check=True)
        r = det.detect(mp.Image.create_from_file(str(f)))
        f.unlink(missing_ok=True)
        if not r.pose_landmarks:
            print(f"{t:.2f}s 无姿态")
            continue
        cells.append((t, one(r.pose_landmarks[0])))
    if not cells:
        return 1
    cw, ch = W // 2, H // 2
    pad = 24
    sheet = Image.new("RGB", (cw * len(cells), ch + pad), "white")
    sd = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT, 15)
    for i, (t, im) in enumerate(cells):
        sheet.paste(im.resize((cw - 2, ch), Image.LANCZOS), (i * cw, 0))
        sd.text((i * cw + 3, ch + 3), f"{t:.2f}s", fill="black", font=font)
    out = ROOT / "_kf9677_probe" / f"pose_g{g}.jpg"
    sheet.save(out, "JPEG", quality=92)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
