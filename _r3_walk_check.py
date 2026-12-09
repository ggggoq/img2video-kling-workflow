#!/usr/bin/env python3
"""走动量核算：参考片窗口 vs 成片，逐 0.5 s 取髋中点位移 / 步幅 / 踝高差。

用法：python _r3_walk_check.py <成片> <参考片> [成片时长]
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
MODEL = Path.home() / "AppData/Local/Temp/mpmodels/pose_lite.task"
W, H, FPS = 384, 683, 10
L_SHO, R_SHO, L_WR, R_WR, L_HIP, R_HIP = 11, 12, 15, 16, 23, 24
L_ANK, R_ANK = 27, 28


def frames(path, dur=None):
    cmd = [str(FF), "-v", "error", "-i", str(path)]
    if dur:
        cmd = [str(FF), "-v", "error", "-t", f"{dur:.3f}", "-i", str(path)]
    cmd += ["-vf", f"fps={FPS},scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[:n * W * H * 3], dtype=np.uint8).reshape(n, H, W, 3)


def series(path, dur=None):
    opts = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    rows = []
    arr = frames(path, dur)
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        for i, img in enumerate(arr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=img),
                                      int(i * 1000 / FPS))
            if not res.pose_landmarks:
                rows.append([np.nan] * 8)
                continue
            p = res.pose_landmarks[0]
            xs = np.array([p[k].x for k in range(33)])
            ys = np.array([p[k].y for k in range(33)])
            vis = np.array([p[k].visibility for k in range(33)])
            torso = float(np.hypot(xs[L_SHO] - xs[L_HIP], ys[L_SHO] - ys[L_HIP])) or 1e-6
            hx = (xs[L_HIP] + xs[R_HIP]) / 2
            hy = (ys[L_HIP] + ys[R_HIP]) / 2
            stride = abs(xs[L_ANK] - xs[R_ANK]) / torso
            ank_y = abs(ys[L_ANK] - ys[R_ANK]) / torso
            ankle_mid_y = (ys[L_ANK] + ys[R_ANK]) / 2
            leg = (ys[L_HIP] + ys[R_HIP]) / 2 - ankle_mid_y
            rows.append([hx, hy, torso, stride, ank_y, leg, vis[L_ANK], vis[R_ANK]])
    return np.array(rows), arr.shape[0]


def report(tag, s, n):
    print(f"===== {tag}  ({n} 帧 / {n / FPS:.2f} s) =====")
    hx, hy, torso = s[:, 0], s[:, 1], s[:, 2]
    dx, dy = np.diff(hx), np.diff(hy)
    step = np.hypot(dx, dy) / np.where(torso[1:] > 0, torso[1:], 1)
    path = float(np.nansum(step))
    net = float(np.hypot(hx[-1] - hx[0], hy[-1] - hy[0]) / np.nanmean(torso))
    stride = s[:, 3]
    leg = s[:, 5]
    print(f"髋路径总长 {path:.3f} 躯干 | 首末净位移 {net:.3f} 躯干 | 最大单帧步长 {np.nanmax(step):.3f}")
    print(f"步幅 max {np.nanmax(stride):.2f} 躯干, p90 {np.nanpercentile(stride, 90):.2f} | "
          f"腿长(髋-踝) 均值 {np.nanmean(leg):.3f} 躯干 (越小=越远/越蹲)")
    print(" t    hip_x  hip_y  Δ腿长  步幅  踝高差  累计路径")
    acc = 0.0
    for k in range(0, n // (FPS // 2)):
        i = k * (FPS // 2)
        seg = step[max(0, i - FPS // 2):i]
        acc += float(np.nansum(seg))
        print(f"{i / FPS:4.1f}  {hx[i]:.3f}  {hy[i]:.3f}  {leg[i] - np.nanmean(leg):+.3f}  "
              f"{stride[i]:.2f}   {s[i, 4]:.2f}    {acc:.3f}")


gen = Path(sys.argv[1])
ref = Path(sys.argv[2])
dur = float(sys.argv[3]) if len(sys.argv) > 3 else None
gs, gn = series(gen, dur)
report("成片 " + gen.name, gs, gn)
rs, rn = series(ref, 4.9)
report("参考 " + ref.name, rs, rn)
