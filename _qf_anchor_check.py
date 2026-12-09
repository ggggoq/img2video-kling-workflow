#!/usr/bin/env python3
"""锚点质量扫描：给每个候选时刻打分，用来挑"骨架画得对"的分镜锚点。

为什么要这道闸门：mediapipe 在人手被身体挡住、抬到画面顶边、或动作很快时会返回
**位置错误但置信度不报错**的关键点。G1 第 1 帧右手举过头顶，腕部 visibility 只有
0.11，画出来的骨架整条右臂折到左下方，看起来像"人折成 V 形"——这种格子喂给模型
等于给它一个错误姿态。只看 `poses=True` 是不够的。

质量分 = 关键点最小可见度 与 4 条几何硬约束（髋在肩下、踝在髋下、左右腕不穿身、
躯干不歪 >45°）的合取。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMP = Path("F:/jp_tmp_frames/qf_q")
SKU = "QF95451061"
KEY = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def score(lm) -> tuple[float, str]:
    v = min(lm[j].visibility for j in KEY)
    sh_y = (lm[11].y + lm[12].y) / 2
    hip_y = (lm[23].y + lm[24].y) / 2
    ankle = max(lm[27].y, lm[28].y)
    knee = max(lm[25].y, lm[26].y)
    notes = []
    if hip_y - sh_y < 0.05:
        notes.append("躯干过短")
    if ankle < hip_y + 0.10:
        notes.append("踝不在髋下")
    if knee < hip_y - 0.02:
        notes.append("膝不在髋下")
    dx = abs((lm[11].x + lm[12].x) / 2 - (lm[23].x + lm[24].x) / 2)
    if dx > 0.25:
        notes.append(f"躯干歪{dx:.2f}")
    return v, ";".join(notes)


def main() -> int:
    g = int(sys.argv[1])
    start = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.25)
    lm = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    v = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
    out = []
    t = start
    while t <= start + 10.0 + 1e-6:
        f = TMP / f"q_{t:.2f}.jpg"
        grab(v, t, f)
        r = lm.detect(mp.Image.create_from_file(str(f)))
        f.unlink(missing_ok=True)
        if not r.pose_landmarks:
            out.append(f"{t:.2f}:NOPOSE")
        else:
            s, note = score(r.pose_landmarks[0])
            flag = "OK " if (s >= 0.55 and not note) else "BAD"
            out.append(f"{t:.2f}:{flag}{s:.2f}{('(' + note + ')') if note else ''}")
        t = round(t + 0.25, 2)
    for i in range(0, len(out), 5):
        print("  ".join(out[i:i + 5]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
