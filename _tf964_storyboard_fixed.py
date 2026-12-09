#!/usr/bin/env python3
"""TF96450992 G2 骨架分镜（固定姿态版）。

G2 全片 68 帧里只有 7 帧能过几何闸门（0.0/0.2/0.4/11.6/11.8/12.0/13.0），
其余一半是「手臂折叠」——她抓辫子时手在耳边，mediapipe 把肘腕接到躯干里，
画出来是三角畸形。与其用坏骨架毁掉动作，不如锁一个干净姿态画满 8 格，
只提供「人体尺度 + 正面站姿」的先验，动作交给 <Video 1> 与文字节拍。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import mediapipe as mp
from PIL import Image, ImageDraw, ImageFont
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMP = Path("F:/jp_tmp_frames/tf964_fix")
FONT = r"C:/Windows/Fonts/msyh.ttc"
FIX_T = 11.60

CONN = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]
TRUNK = [(11, 12), (11, 23), (12, 24), (23, 24), (11, 13), (13, 15),
         (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]
W, H = 480, 854
BG = (243, 241, 236)
GREEN = (0, 160, 60)
RED = (200, 30, 30)
FILL = (212, 212, 204)


def main() -> int:
    video = ROOT / "01_素材库" / "TF96450992" / "2" / "TF96450992-动作参考-01.mp4"
    pack = ROOT / "04_历史版本" / "TF96450992" / "minimax-G2-v002-20261116"
    pack.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    f = TMP / "fix.jpg"
    subprocess.run([FF, "-v", "error", "-ss", f"{FIX_T:.2f}", "-i", str(video),
                    "-frames:v", "1", "-q:v", "2", "-y", str(f)], check=True)
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3)
    lm = vision.PoseLandmarker.create_from_options(opts)
    r = lm.detect(mp.Image.create_from_file(str(f)))
    f.unlink(missing_ok=True)
    if not r.pose_landmarks:
        raise SystemExit("固定帧无姿态")
    pts = r.pose_landmarks[0]

    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
    bw, bh = max(bx1 - bx0, 1e-3), max(by1 - by0, 1e-3)
    scale = min(W * 0.88 / bw, H * 0.94 / bh)
    offx = (W - bw * scale) / 2 - bx0 * scale
    offy = (H - bh * scale) / 2 - by0 * scale

    cw = W // 2
    ch = int(cw * H / W)
    pad = 26
    sheet = Image.new("RGB", (4 * cw, 2 * (ch + pad)), "white")
    sd = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT, 17)
    for i in range(8):
        canvas = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(canvas)
        xy = [(p.x * scale + offx, p.y * scale + offy) for p in pts]
        ok = [p.visibility >= 0.35 for p in pts]
        for a_, b_ in TRUNK:
            if ok[a_] and ok[b_]:
                d.line([xy[a_], xy[b_]], fill=FILL, width=26)
        for a_, b_ in CONN:
            if ok[a_] and ok[b_]:
                d.line([xy[a_], xy[b_]], fill=GREEN, width=5)
        for (x, y), k in zip(xy, ok):
            if k:
                d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=RED)
        x0, y0 = (i % 4) * cw, (i // 4) * (ch + pad)
        sheet.paste(canvas.resize((cw - 2, ch), Image.LANCZOS), (x0, y0))
        sd.text((x0 + 4, y0 + ch + 3), f"P{i + 1}", fill="black", font=font)

    out = pack / "storyboard.jpg"
    sheet.save(out, "JPEG", quality=92, optimize=True)
    print("->", out.relative_to(ROOT), f"（固定姿态 {FIX_T:.2f}s ×8）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
