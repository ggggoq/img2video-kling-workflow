#!/usr/bin/env python3
"""成片关节点复核：腕距（躯干归一）、手高、朝向，与参考片窗口逐 0.5 s 对比。"""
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
L_SHO, R_SHO, L_WR, R_WR, L_HIP, R_HIP = 11, 12, 15, 16, 23, 24


def frames(path, start=0.0, dur=None):
    cmd = [str(FF), "-v", "error", "-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", str(path), "-vf", f"fps={FPS},scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[:n * W * H * 3], dtype=np.uint8).reshape(n, H, W, 3)


def series(path, start=0.0, dur=None):
    opts = vision.PoseLandmarkerOptions(base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
                                        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    rows = []
    arr = frames(path, start, dur)
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        for i, img in enumerate(arr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=img), int(i * 1000 / FPS))
            if not res.pose_landmarks:
                rows.append((np.nan, np.nan, np.nan))
                continue
            p = res.pose_landmarks[0]
            xs = np.array([p[k].x for k in range(33)])
            ys = np.array([p[k].y for k in range(33)])
            torso = float(np.hypot(xs[L_SHO] - xs[L_HIP], ys[L_SHO] - ys[L_HIP]))
            sw = float(np.hypot(xs[L_SHO] - xs[R_SHO], ys[L_SHO] - ys[R_SHO])) or 1e-6
            spread = float(np.hypot(xs[L_WR] - xs[R_WR], ys[L_WR] - ys[R_WR])) / max(torso, 1e-6)
            sh_y = (ys[L_SHO] + ys[R_SHO]) / 2
            hand = (sh_y - (ys[L_WR] + ys[R_WR]) / 2) / max(torso, 1e-6)
            face = (xs[R_SHO] - xs[L_SHO]) / sw
            rows.append((spread, hand, -face))
    return np.array(rows)


def per_sec(a):
    return np.array([np.nanmean(a[k * FPS:(k + 1) * FPS], axis=0) for k in range(len(a) // FPS)])


TASKS = {"v001": (1, 0.0), "v002": (2, 0.2)}
for ver in (sys.argv[1:] or list(TASKS)):
    g, start = TASKS[ver]
    out = ROOT / "02_待审核/MiniMax/YF95452332/20261110" / f"{ver}.mp4"
    ref = SRC / str(g) / f"_YF95452332动作参考_01.mp4"
    o = per_sec(series(out, 0.0, 5.0))
    r = per_sec(series(ref, start, 5.0))
    print(f"\n=== {ver}（组{g}）  窗口 {start}–{start+5:.1f}s")
    print("  秒   成片腕距 手高 朝向 | 参考腕距 手高 朝向")
    for k in range(min(len(o), len(r))):
        print(f"  {k:>2}s   {o[k][0]:5.2f} {o[k][1]:+5.2f} {o[k][2]:+5.2f} | "
              f"{r[k][0]:5.2f} {r[k][1]:+5.2f} {r[k][2]:+5.2f}")
    print(f"  最大腕距：成片 {np.nanmax(o[:,0]):.2f} / 参考 {np.nanmax(r[:,0]):.2f} 躯干  "
          f"（达成率 {np.nanmax(o[:,0])/np.nanmax(r[:,0])*100:.0f}%）")
    print(f"  腕距相关 r = {np.corrcoef(o[:,0], r[:len(o),0])[0,1]:+.2f}   "
          f"朝向相关 r = {np.corrcoef(o[:,2], r[:len(o),2])[0,1]:+.2f}")
