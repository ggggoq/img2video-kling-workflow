#!/usr/bin/env python3
"""成片 vs 参考片：窗口内逐 0.5 s 对照图 + 关节点曲线相关。"""
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
SRC = Path(r"\\192.168.2.19\团队文件-商品-2026\00-AI买家秀\2-种草视频\素材\YF95452332")
OUT = ROOT / "06_处理日志/2026-11-10_提示词与分镜对照/r2_成片比对"
OUT.mkdir(parents=True, exist_ok=True)

WIN = {"v001": (1, 0.0), "v002": (2, 0.2)}


def sheet(g, start, tag):
    ref = SRC / str(g) / f"_YF95452332动作参考_01.mp4"
    out = ROOT / "02_待审核/MiniMax/YF95452332/20261110" / f"v00{g}.mp4"
    dst = OUT / f"g{g}_{tag}.jpg"
    fc = (
        f"[0:v]trim=start=0:end=5.0,setpts=PTS-STARTPTS,fps=2,scale=210:368,"
        f"drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=10x1[a];"
        f"[1:v]trim=start={start}:end={start+5.0},setpts=PTS-STARTPTS,fps=2,scale=210:368,"
        f"drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=10x1[b];"
        f"[a][b]vstack=inputs=2"
    )
    r = subprocess.run([str(FF), "-v", "error", "-i", str(out), "-i", str(ref),
                        "-filter_complex", fc, "-frames:v", "1", "-q:v", "2", "-y", str(dst)],
                       capture_output=True, text=True)
    print(dst.name, r.returncode, r.stderr[:150])


def energy(path, start, dur, fps=10, w=64, h=112):
    raw = subprocess.run([str(FF), "-v", "error", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(path),
                          "-vf", f"fps={fps},scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (w * h)
    a = np.frombuffer(raw[:n * w * h], dtype=np.uint8).reshape(n, h, w).astype(np.float32)
    d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))
    return np.array([d[k * fps:(k + 1) * fps].mean() for k in range(len(d) // fps)])


for ver, (g, start) in WIN.items():
    sheet(g, start, "cmp")
    out = ROOT / "02_待审核/MiniMax/YF95452332/20261110" / f"{ver}.mp4"
    ref = SRC / str(g) / f"_YF95452332动作参考_01.mp4"
    eo, er = energy(out, 0.0, 5.0), energy(ref, start, 5.0)
    n = min(len(eo), len(er))
    r = np.corrcoef(eo[:n], er[:n])[0, 1]
    print(f"{ver}  成片运动能量 " + " ".join(f"{v:4.1f}" for v in eo))
    print(f"{ver}  参考运动能量 " + " ".join(f"{v:4.1f}" for v in er[:n]))
    print(f"{ver}  窗口内相关系数 r = {r:+.2f}   （旧版同款五组为 −0.94 ~ +0.19）")
