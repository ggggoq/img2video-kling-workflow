#!/usr/bin/env python3
"""张臂保持度核算：把「提前收手」与「延后收手」分开判。

判据（2026-11-10 21:20 修订，替代单看腕距相关）：
  A 峰值达成率 = 成片最大腕距 / 参考最大腕距，需 ≥ 0.90
  B 前段保持率 = 窗口前 60% 时段内，成片腕距均值 / 参考同段均值，需 ≥ 0.85
  C 提前收手   = 成片在参考片收手之前就掉到参考前段均值的 60% 以下，且持续 ≥ 1 s → 不合格
腕距相关不再作为唯一判据：成片"多张一会儿"会让相关变负，属延后而非提前收手。
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
MODEL = Path.home() / "AppData/Local/Temp/mpmodels/pose_lite.task"
SRC = Path(r"\\192.168.2.19\团队文件-商品-2026\00-AI买家秀\2-种草视频\素材\YF95452332")
W, H, FPS = 384, 683, 10
L_SHO, R_SHO, L_WR, R_WR, L_HIP = 11, 12, 15, 16, 23
TASKS = {"v001": (1, 0.0), "v002": (2, 0.2)}


def frames(path, start=0.0, dur=None):
    cmd = [str(FF), "-v", "error", "-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", str(path), "-vf", f"fps={FPS},scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[: n * W * H * 3], dtype=np.uint8).reshape(n, H, W, 3)


def spread_series(path, start=0.0, dur=None):
    opts = vision.PoseLandmarkerOptions(base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
                                        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    out = []
    arr = frames(path, start, dur)
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        for i, img in enumerate(arr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=img), int(i * 1000 / FPS))
            if not res.pose_landmarks:
                out.append(np.nan)
                continue
            p = res.pose_landmarks[0]
            xs = np.array([p[k].x for k in range(33)])
            ys = np.array([p[k].y for k in range(33)])
            torso = float(np.hypot(xs[L_SHO] - xs[L_HIP], ys[L_SHO] - ys[L_HIP])) or 1e-6
            out.append(float(np.hypot(xs[L_WR] - xs[R_WR], ys[L_WR] - ys[R_WR])) / torso)
    return np.array(out)


def per_half_sec(a):
    step = FPS // 2
    return np.array([np.nanmean(a[k * step:(k + 1) * step]) for k in range(len(a) // step)])


for ver in (sys.argv[1:] or list(TASKS)):
    g, start = TASKS[ver]
    film = ROOT / "02_待审核/MiniMax/YF95452332/20261110" / f"{ver}.mp4"
    ref = SRC / str(g) / "_YF95452332动作参考_01.mp4"
    o = per_half_sec(spread_series(film, 0.0, 5.0))
    r = per_half_sec(spread_series(ref, start, 5.0))
    n = min(len(o), len(r))
    o, r = o[:n], r[:n]

    peak_o, peak_r = np.nanmax(o), np.nanmax(r)
    a = peak_o / peak_r
    cut = max(1, int(n * 0.6))
    b = np.nanmean(o[:cut]) / np.nanmean(r[:cut])
    thr = 0.6 * np.nanmean(r[:cut])
    low = o < thr
    run = best = 0
    for v in low:
        run = run + 1 if v else 0
        best = max(best, run)
    early = best >= 2  # 连续 ≥1 s 低于阈值

    print(f"\n=== {ver}（组{g}）  窗口 {start:.1f}–{start+5:.1f}s")
    print("  时间   " + " ".join(f"{k*0.5:4.1f}s" for k in range(n)))
    print("  成片   " + " ".join(f"{v:5.2f}" for v in o))
    print("  参考   " + " ".join(f"{v:5.2f}" for v in r))
    print(f"  A 峰值达成率 {a*100:.0f}%  ({peak_o:.2f}/{peak_r:.2f})        {'PASS' if a >= 0.90 else 'FAIL'}")
    print(f"  B 前段保持率 {b*100:.0f}%  (前 {cut*0.5:.1f}s: {np.nanmean(o[:cut]):.2f}/{np.nanmean(r[:cut]):.2f})  {'PASS' if b >= 0.85 else 'FAIL'}")
    print(f"  C 提前收手   {'是（连续 {best*0.5:.1f}s 低于 {thr:.2f}）' if early else '否'}   {'FAIL' if early else 'PASS'}")
    ok = a >= 0.90 and b >= 0.85 and not early
    print(f"  结论：{'合格' if ok else '不合格'}")
