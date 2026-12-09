#!/usr/bin/env python3
"""原片后段（参考切片之外）逐 0.1 s 画像：朝向（正/侧/背）+ 髋位 + 步频 + 手臂高度。

用法：python _r4_tail_profile.py <视频> [时长] [起点]
指标：
  face  = 鼻 x 相对肩中点 x 的偏移 / 肩宽   —— 越小越侧身
  nv    = 鼻尖 visibility                   —— 背向时骤降
  turn  = |肩线水平分量| / 肩长             —— 1 正对镜头，0 完全侧身
  hip   = 髋中点 (x, y)，躯干归一
  ank   = 两踝垂直差 / 躯干                 —— 交替过零即迈步
  wr    = 两腕中点高度相对肩线（正=手在肩以上）
"""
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
NOSE = 0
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


def profile(path, dur=None):
    opts = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    arr = frames(path, dur)
    rows = []
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        for i, img in enumerate(arr):
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=img),
                                      int(i * 1000 / FPS))
            if not res.pose_landmarks:
                rows.append([np.nan] * 9)
                continue
            p = res.pose_landmarks[0]
            xs = np.array([p[k].x for k in range(33)])
            ys = np.array([p[k].y for k in range(33)])
            vis = np.array([p[k].visibility for k in range(33)])
            torso = float(np.hypot(xs[L_SHO] - xs[L_HIP], ys[L_SHO] - ys[L_HIP])) or 1e-6
            sh_len = float(np.hypot(xs[R_SHO] - xs[L_SHO], ys[R_SHO] - ys[L_SHO])) or 1e-6
            sh_mid = ((xs[L_SHO] + xs[R_SHO]) / 2, (ys[L_SHO] + ys[R_SHO]) / 2)
            face = (xs[NOSE] - sh_mid[0]) / sh_len
            turn = abs(xs[R_SHO] - xs[L_SHO]) / sh_len
            hx = (xs[L_HIP] + xs[R_HIP]) / 2
            hy = (ys[L_HIP] + ys[R_HIP]) / 2
            ank = (ys[L_ANK] - ys[R_ANK]) / torso
            wr = (sh_mid[1] - (ys[L_WR] + ys[R_WR]) / 2) / torso
            body_h = float((ys[L_ANK] + ys[R_ANK]) / 2 - ys[NOSE]) or 1e-6
            rows.append([face, vis[NOSE], turn, hx, hy, torso, ank, wr, body_h])
    return np.array(rows)


def main():
    path = Path(sys.argv[1])
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 10.2
    a = profile(path, dur)
    print(f"帧数 {len(a)} / {FPS}fps / 时长 {len(a)/FPS:.1f}s")
    print("  t    face    nv   turn   hip_x  hip_y  torso   ank    wr")
    for k in range(len(a)):
        r = a[k]
        print(f"{k/10:5.1f} {r[0]:+.2f} {r[1]:.2f} {r[2]:+.2f} {r[3]:.4f} {r[4]:.4f} {r[5]:.4f} {r[6]:+.3f} {r[7]:+.2f}")


if __name__ == "__main__":
    main()
