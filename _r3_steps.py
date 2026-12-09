#!/usr/bin/env python3
"""步频/位移核算：逐 0.1 s 输出，统计迈步次数与背向段位移。"""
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
L_SHO, R_SHO, L_HIP, R_HIP, L_ANK, R_ANK = 11, 12, 23, 24, 27, 28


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
    arr = frames(path, dur)
    out = []
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        for i, img in enumerate(arr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=img),
                                      int(i * 1000 / FPS))
            if not res.pose_landmarks:
                out.append([np.nan] * 6)
                continue
            p = res.pose_landmarks[0]
            xs = np.array([p[k].x for k in range(33)])
            ys = np.array([p[k].y for k in range(33)])
            torso = float(np.hypot(xs[L_SHO] - xs[L_HIP], ys[L_SHO] - ys[L_HIP])) or 1e-6
            out.append([(xs[L_HIP] + xs[R_HIP]) / 2, (ys[L_HIP] + ys[R_HIP]) / 2, torso,
                        (xs[L_ANK] + xs[R_ANK]) / 2, ys[L_ANK] - ys[R_ANK], torso])
    return np.array(out)


def steps(a, lo=0, hi=10):
    """迈步次数：两侧踝垂直差跨零且在 lo-hi 秒内、幅度 > 0.05 躯干的交替。"""
    d = a[:, 4]
    t = np.arange(len(d)) / FPS
    m = (t >= lo) & (t <= hi)
    dd = d[m]
    if len(dd) < 4:
        return 0, 0.0
    sign = np.sign(dd)
    flips = 0
    amp = 0.0
    cur = 0.0
    for i in range(1, len(dd)):
        if np.isnan(dd[i]):
            continue
        if np.isnan(dd[i - 1]):
            continue
        cur = max(cur, abs(dd[i]))
        if sign[i] != 0 and sign[i - 1] != 0 and sign[i] != sign[i - 1] and abs(dd[i]) > 0.03:
            flips += 1
            amp = max(amp, cur)
            cur = 0.0
    return flips, amp


def drift(a, lo, hi):
    t = np.arange(len(a)) / FPS
    m = (t >= lo) & (t <= hi)
    hx, hy, torso = a[m, 0], a[m, 1], a[m, 2]
    ok = ~np.isnan(hx)
    if ok.sum() < 2:
        return 0.0, 0.0
    # 按帧间位移累加（含来回），再算首末净位移
    dx = np.diff(hx[ok]) / torso[ok][1:]
    dy = np.diff(hy[ok]) / torso[ok][1:]
    path = float(np.nansum(np.hypot(dx, dy)))
    net = float(np.hypot(hx[ok][-1] - hx[ok][0], hy[ok][-1] - hy[ok][0]) / np.nanmean(torso[ok]))
    return path, net


gen, ref = Path(sys.argv[1]), Path(sys.argv[2])
g = series(gen, 10.0)
r = series(ref, 4.9)
for tag, a, win in (("REF", r, (1.5, 4.2)), ("GEN", g, (1.5, 4.2)), ("GEN后段", g, (4.9, 9.9))):
    f, amp = steps(a, *win)
    p, n = drift(a, *win)
    print(f"{tag} {win[0]}-{win[1]}s: 踝交替 {f} 次, 最大踝高差 {amp:.2f} 躯干 | 髋路径 {p:.2f} 躯干, 净位移 {n:.2f} 躯干")
print()
np.set_printoptions(precision=2, suppress=True, linewidth=200)
print("t     REF stride(踝高差)   GEN stride")
tr = np.arange(len(r)) / FPS
tg = np.arange(len(g)) / FPS
for k in range(0, 50):
    i = k
    print(f"{k/10:.1f}   {r[i,4]:+.2f}   {g[i,4]:+.2f}   (hip_x ref {r[i,0]:.3f} gen {g[i,0]:.3f})")
