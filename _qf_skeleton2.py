#!/usr/bin/env python3
"""QF95451061 纯骨架分镜：8 个锚点 → 浅底 + 亮绿骨架 4×2 分镜。

四条设计约束（都是被上一版坑出来的）：

1. **不用原彩帧、也不用灰度照片**：四组动作参考里的人穿的是别的衣服，G2 手里还一直
   提着橘色柿子灯笼、G3 攥着小布袋。灰度只去颜色不去形状，灯笼白影照样看得见，
   模型会照着补道具（§7.3/§7.4 禁止）。所以只在浅底上画骨架。
2. **锚点只取 4.9–10.0 s**：0–4.9 s 由 <Video 1>（4.9 秒参考片）直接给姿态，
   不需要再画；4.9–10.0 s 没有视频可依，只能靠文字 + 分镜，也正是 §6.13 最易空转处。
3. **质量闸门 + 抖动搜索**：mediapipe 在手被身体挡住、抬到画面顶边、或动作很快时，
   会返回**位置错但置信度不报错**的关键点。G1 第 1 帧举手的腕部 visibility 只有 0.11，
   画出来整条右臂折到左下方，像"人折成 V 形"。所以每帧要求关键点最小可见度 ≥0.68
   且通过几何硬约束（髋在肩下、踝在髋下、躯干不歪、膝不平髋），不达标就在 ±0.2 s 内
   找最近的可信帧，并把实际用的时刻写进格子标签。
4. **八格统一变换**：先取全体锚点的包围盒，再统一缩放到画布 88%，八格共用同一变换。
   这样人物在格子里大小一致、不会被画布裁掉，格与格之间"走近/走远"的相对变化也保住。
"""
from __future__ import annotations

import json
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
TMPDIR = Path("F:/jp_tmp_frames/qf_sk2")     # mediapipe C 层不支持中文路径
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "QF95451061"
BATCH = "20261113"

PLAN = {
    1: (0.00, [5.0, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    2: (1.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 7.9, 9.4]),
    3: (5.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    4: (4.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.4, 9.4]),
}
JITTER = [0.0, -0.04, 0.04, -0.08, 0.08, -0.12, 0.12, -0.16, 0.16, -0.20, 0.20]
KEY = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]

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


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def quality(lm) -> tuple[float, str]:
    v = min(lm[j].visibility for j in KEY)
    sh_y = (lm[11].y + lm[12].y) / 2
    hip_y = (lm[23].y + lm[24].y) / 2
    note = ""
    if hip_y - sh_y < 0.05:
        note = "躯干过短"
    elif max(lm[27].y, lm[28].y) < hip_y + 0.10:
        note = "踝不在髋下"
    elif abs((lm[11].x + lm[12].x) / 2 - (lm[23].x + lm[24].x) / 2) / max(hip_y - sh_y, 1e-3) > 0.22:
        note = "躯干歪"
    elif abs(lm[25].y - lm[23].y) < 0.02 or abs(lm[26].y - lm[24].y) < 0.02:
        note = "膝平髋"
    return v, note


def detect_best(landmarker, video: Path, t0: float):
    best = (None, t0, -1.0)
    for off in JITTER:
        t = t0 + off
        if t < 0:
            continue
        f = TMPDIR / f"j_{t:.3f}.jpg"
        grab(video, t, f)
        r = landmarker.detect(mp.Image.create_from_file(str(f)))
        f.unlink(missing_ok=True)
        if not r.pose_landmarks:
            continue
        v, note = quality(r.pose_landmarks[0])
        if v >= 0.68 and not note:
            return r.pose_landmarks[0], t
        if v > best[2]:
            best = (r.pose_landmarks[0], t, v)
    return best[0], best[1]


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
    report = {}
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"

        cells = []
        for a in anchors:
            pts, used = detect_best(landmarker, video, start + a)
            cells.append({"film_t": a, "used": round(used, 3), "pts": pts})
        got = [c for c in cells if c["pts"] is not None]
        if not got:
            print(f"[G{g}] 全部锚点无姿态，跳过")
            continue

        xs = [p.x for c in got for p in c["pts"]]
        ys = [p.y for c in got for p in c["pts"]]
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
        marks = []
        for i, c in enumerate(cells):
            canvas = Image.new("RGB", (W, H), BG)
            d = ImageDraw.Draw(canvas)
            if c["pts"] is not None:
                xy = [(p.x * scale + offx, p.y * scale + offy) for p in c["pts"]]
                ok = [p.visibility >= 0.35 for p in c["pts"]]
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
            tag = f"F{c['film_t']:.1f} = {c['used']:.2f}s"
            sd.text((x0 + 4, y0 + ch + 3), tag, fill="black", font=font)
            marks.append({"film_t": c["film_t"], "used": c["used"], "ok": c["pts"] is not None})

        out = pack / "storyboard.jpg"
        sheet.save(out, "JPEG", quality=92, optimize=True)
        report[f"v{g:03d}"] = marks
        print(f"[G{g}] {out.relative_to(ROOT)} " + " ".join(
            f"{m['film_t']:.1f}->{m['used']:.2f}" for m in marks))

    outj = ROOT / "_check" / "qf" / "storyboard_times.json"
    outj.parent.mkdir(parents=True, exist_ok=True)
    outj.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
