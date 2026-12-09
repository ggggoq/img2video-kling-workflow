#!/usr/bin/env python3
"""KF96467782 骨架分镜：把 8 个锚点帧做成「灰度原图 + 亮绿骨架」的 4×2 分镜。

为什么不用原彩帧：本款四组动作参考视频里的人物穿的是**另一套衣服**（藏蓝运动套装 /
灰猫卫衣等），而目标服装来自场景图与服装细节图（粉白细条纹高领 + 深棕阔腿裤）。
原彩分镜会把错误服装喂给模型，故统一降饱和到灰度 45% 再叠骨架，只表达姿态与构图。

用法： /f/jp_tmp_frames/venv_pose/Scripts/python.exe _kf_skeleton.py
"""
from __future__ import annotations

import os

import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
# mediapipe 的 C 层走窄字符路径，项目目录含中文与空格会 FileNotFound，中转目录必须纯 ASCII
TMPDIR = Path("F:/jp_tmp_frames/kf_sk")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96467782"
BATCH = "20261112"

# G3 实测视频流 14.79 s、G4 14.62 s（标称 15.04 是容器时长），5.0+10 越界，窗口起点下调
PLAN = {
    1: (5.00, [0.0, 1.0, 2.0, 3.0, 4.5, 6.5, 8.0, 9.5]),
    2: (0.00, [0.0, 1.5, 3.0, 3.5, 4.5, 6.0, 7.5, 9.0]),
    3: (4.70, [0.30, 1.30, 1.80, 3.80, 5.30, 6.80, 8.30, 9.80]),
    4: (4.50, [0.0, 0.5, 1.5, 2.5, 3.5, 4.5, 6.0, 7.5]),
}

# mediapipe 1.2.x 已移除 legacy `mp.solutions`，这里直接用 BlazePose 33 点的标准连接表
CONN = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def overlay(landmarker, frame: Path, out: Path) -> bool:
    img = mp.Image.create_from_file(str(frame))
    res = landmarker.detect(img)
    with Image.open(frame) as im:
        base = im.convert("L").convert("RGB")
        base = Image.blend(base, Image.new("RGB", base.size, "white"), 0.45)
    d = ImageDraw.Draw(base)
    if not res.pose_landmarks:
        base.save(out, "JPEG", quality=90)
        return False
    pts = res.pose_landmarks[0]
    w, h = base.size
    xy = [(p.x * w, p.y * h) for p in pts]
    for a, b in CONN:
        d.line([xy[a], xy[b]], fill=(0, 230, 60), width=4)
    for x, y in xy:
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 40, 40))
    base.save(out, "JPEG", quality=90)
    return True


def main() -> int:
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1,
        min_pose_detection_confidence=0.3,
    )
    landmarker = vision.PoseLandmarker.create_from_options(opts)
    TMPDIR.mkdir(parents=True, exist_ok=True)
    only = os.environ.get('KF_ONLY')
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}"
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}_动作参考_01.mp4"
        cells = []
        for a in anchors:
            raw = TMPDIR / f"_raw_g{g}_{a:.1f}.jpg"
            ov = TMPDIR / f"_sk_g{g}_{a:.1f}.jpg"
            grab(video, start + a, raw)
            ok = overlay(landmarker, raw, ov)
            cells.append({"film_t": a, "source_t": round(start + a, 2), "file": ov, "pose": ok})
            raw.unlink(missing_ok=True)
        with Image.open(cells[0]["file"]) as probe:
            w = 620
            h = round(probe.height * w / probe.width)
        cols, rows = 4, 2
        sheet = Image.new("RGB", (cols * w, rows * (h + 26)), "white")
        d = ImageDraw.Draw(sheet)
        font = ImageFont.truetype(FONT, 17)
        for i, c in enumerate(cells):
            with Image.open(c["file"]) as im:
                x, y = (i % cols) * w, (i // cols) * (h + 26)
                sheet.paste(im.convert("RGB").resize((w - 3, h), Image.LANCZOS), (x, y))
            tag = f"F{c['film_t']:.1f} = {c['source_t']:.1f}s" + ("" if c["pose"] else "  no-pose")
            d.text((x + 4, y + h + 3), tag, fill="black", font=font)
        out = pack / "storyboard.jpg"
        sheet.save(out, "JPEG", quality=90, optimize=True)
        for c in cells:
            Path(c["file"]).unlink(missing_ok=True)
        print(f"[G{g}] {out.relative_to(ROOT)}  poses={[c['pose'] for c in cells]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
