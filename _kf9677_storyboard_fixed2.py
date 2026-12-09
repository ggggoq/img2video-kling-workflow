#!/usr/bin/env python3
"""KF96467710 骨架分镜（指定干净帧 ×8）。

检测版在 G1/G3/G4 上会画出下肢折叠、双腿交叉 X、手臂折回躯干——那几帧的
mediapipe 关键点本身是错的，几何闸门拦不住。改成从动作参考里挑一帧人工确认
干净的站姿，画满 8 格：骨架只承担「人体尺度 + 站姿」先验，动作交给 <Video 1> 与文字。

用法： python _kf9677_storyboard_fixed2.py 1:0.5 3:0.5 4:11.0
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
BATCH = "20261116"
TMP = Path("F:/jp_tmp_frames/kf9677_fix2")

CONN = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]
W, H = 480, 854
BG = (243, 241, 236)
GREEN = (0, 160, 60)
RED = (200, 30, 30)
FILL = (212, 212, 204)
TRUNK = [(11, 12), (11, 23), (12, 24), (23, 24), (11, 13), (13, 15),
         (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]


def draw(pts, out: Path) -> None:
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
    pairs = []
    for a in sys.argv[1:]:
        g, t = a.split(":")
        pairs.append((int(g), float(t)))
    if not pairs:
        raise SystemExit("用法： python _kf9677_storyboard_fixed2.py 1:0.5 3:0.5 4:11.0")
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3)
    det = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    for g, t in pairs:
        video = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
        f = TMP / f"g{g}_{t:.2f}.jpg"
        subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(video),
                        "-frames:v", "1", "-q:v", "2", "-y", str(f)], check=True)
        r = det.detect(mp.Image.create_from_file(str(f)))
        f.unlink(missing_ok=True)
        if not r.pose_landmarks:
            print(f"[G{g}] {t:.2f}s 无姿态")
            continue
        out = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}" / "storyboard.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        draw(r.pose_landmarks[0], out)
        print(f"[G{g}] {out.relative_to(ROOT)}  (固定姿态 x8, 取自动作参考 {t:.2f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
