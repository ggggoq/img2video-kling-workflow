#!/usr/bin/env python3
"""QF95451061 骨架分镜：8 个锚点帧 → 「灰度 + 亮绿骨架」4×2 分镜。

为什么不用原彩帧：四组动作参考里的人物穿的都是**另一套衣服**——
G1 是满身印花的旗袍裙、G3 是紫色粗花呢外套 + 黑裤、G4 是白色纱裙，
而目标款是淡紫羊毛呢提花育克连衣裙 + 粉色长袖内搭。原彩分镜会把错误
服装喂给模型（§7.1 禁止迁入参考片服装），故统一降饱和到灰度 45% 再叠
骨架，只表达姿态与构图。

用法： /f/jp_tmp_frames/venv_pose/Scripts/python.exe _qf_skeleton.py
"""
from __future__ import annotations

import os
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
# mediapipe 的 C 层走窄字符路径，项目目录含中文与空格会 FileNotFound，中转目录必须纯 ASCII
TMPDIR = Path("F:/jp_tmp_frames/qf_sk")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "QF95451061"
BATCH = "20261113"

# 锚点只取 4.9–10.0 s：0–4.9 s 由 <Video 1> 直接给姿态，4.9–10.0 s 只能靠文字 + 分镜
PLAN = {
    1: (0.00, [5.0, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    2: (1.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 7.9, 9.4]),
    3: (5.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    4: (4.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.4, 9.4]),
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
    res = landmarker.detect(mp.Image.create_from_file(str(frame)))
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
    only = os.environ.get("QF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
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
    sys.exit(main())
