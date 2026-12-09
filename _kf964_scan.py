#!/usr/bin/env python3
"""KF96409880 全片骨架质量扫描：每组到底有多少帧能画出干净骨架。

判据比 _kf9246_skeleton.py 的闸门更严：加了「头是否接在肩线上」，
因为本批 4 组大量「手在胸前 / 手扶腰」的姿态会被判成双臂交叉，
画出来是三角畸形（G1 实测 8 格里有 3 格）。
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMP = Path("F:/jp_tmp_frames/kf964_scan")
SKU = "KF96409880"
KEY = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]
DUR = {1: 15.0, 2: 15.0, 3: 14.8, 4: 14.6}


def quality(lm) -> tuple[float, str]:
    v = min(lm[j].visibility for j in KEY)
    sh_y = (lm[11].y + lm[12].y) / 2
    hip_y = (lm[23].y + lm[24].y) / 2
    if hip_y - sh_y < 0.05:
        return v, "躯干过短"
    if max(lm[27].y, lm[28].y) < hip_y + 0.10:
        return v, "踝不在髋下"
    if abs((lm[11].x + lm[12].x) / 2 - (lm[23].x + lm[24].x) / 2) / max(hip_y - sh_y, 1e-3) > 0.22:
        return v, "躯干歪"
    if abs(lm[25].y - lm[23].y) < 0.02 or abs(lm[26].y - lm[24].y) < 0.02:
        return v, "膝平髋"
    torso = max(hip_y - sh_y, 1e-3)
    for sh, el, wr in ((11, 13, 15), (12, 14, 16)):
        d_sw = math.hypot(lm[wr].x - lm[sh].x, lm[wr].y - lm[sh].y)
        d_ew = math.hypot(lm[wr].x - lm[el].x, lm[wr].y - lm[el].y)
        ax, ay = lm[sh].x - lm[el].x, lm[sh].y - lm[el].y
        bx, by = lm[wr].x - lm[el].x, lm[wr].y - lm[el].y
        den = max(math.hypot(ax, ay) * math.hypot(bx, by), 1e-9)
        if d_sw < 0.55 * torso or d_ew < 0.30 * torso or (ax * bx + ay * by) / den > 0.64:
            return v, "手臂折叠"
    nose = lm[0]
    if abs(nose.x - (lm[11].x + lm[12].x) / 2) > 0.30 or nose.y > sh_y:
        return v, "头肩错位"
    return v, "ok"


def main() -> int:
    groups = [int(a) for a in sys.argv[1:]] or [1, 2, 3, 4]
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3)
    lm = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    for g in groups:
        v = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
        rows = []
        t = 0.0
        while t <= DUR[g]:
            f = TMP / f"g{g}_{t:.2f}.jpg"
            subprocess.run([FF, "-v", "error", "-ss", f"{t:.2f}", "-i", str(v),
                            "-frames:v", "1", "-q:v", "2", "-y", str(f)], check=False)
            if f.exists():
                r = lm.detect(mp.Image.create_from_file(str(f)))
                f.unlink(missing_ok=True)
                if r.pose_landmarks:
                    q, note = quality(r.pose_landmarks[0])
                    rows.append((t, q, note))
            t += 0.2
        good = [r for r in rows if r[2] == "ok" and r[1] >= 0.75]
        bad: dict[str, int] = {}
        for r in rows:
            bad[r[2]] = bad.get(r[2], 0) + 1
        print(f"== G{g} 扫 {len(rows)} 帧，干净 {len(good)} 帧 ==")
        print("  干净:", " ".join(f"{r[0]:.1f}" for r in good))
        print("  问题:", bad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
