#!/usr/bin/env python3
"""KF96409880 四组骨架分镜（场景图固定姿态版）。

本批 4 组参考片里，mediapipe 对「手在胸前 / 手扶腰 / 手举过头 / 抬腿」这几类姿态
系统性判错：左右臂混淆、手臂被拉成伸出画面的直线、双腿交叉成 X、手举头顶折成锐角。
_kf964_scan.py 全片扫描挑出的「几何干净帧」也照样有 80° 折翼，靠检测这条路走不通。

改用场景参考图上的真实站姿（Picture 1 的模特，正面、全身、无遮挡）画满 8 格。
骨架只承担「人体尺度 + 站姿」的先验，动作交给 <Video 1> 与文字节拍——
TF96450992 G2 用同一手法出片验证过，动作幅度不受限。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import mediapipe as mp
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96409880"
BATCH = "20261116"
TMP = Path("F:/jp_tmp_frames/kf964_fix")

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


def draw(pts, out: Path, label: str) -> None:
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
    sheet.save(out, "JPEG", quality=92, optimize=True)


def main() -> int:
    groups = [int(a) for a in sys.argv[1:]] or [1, 2, 3, 4]
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3)
    det = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    for g in groups:
        src = next((ROOT / "01_素材库" / SKU / str(g)).glob("*场景参考_01*"))
        im = Image.open(src).convert("RGB")
        im.thumbnail((1024, 1024), Image.LANCZOS)
        tmp = TMP / f"scene_{g}.jpg"
        im.save(tmp, quality=95)
        r = det.detect(mp.Image.create_from_file(str(tmp)))
        tmp.unlink(missing_ok=True)
        if not r.pose_landmarks:
            print(f"[G{g}] 场景图未检到姿态")
            continue
        ver = f"v{g:03d}"
        out = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}" / "storyboard.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        draw(r.pose_landmarks[0], out, f"G{g}")
        print(f"[G{g}] -> {out.relative_to(ROOT)}  (固定姿态 ×8, 取自 {src.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
