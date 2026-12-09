#!/usr/bin/env python3
"""QF95451061 源片活动度扫描：逐 0.5 s 统计 96x96 灰度帧差，用来挑 10 秒窗口。

目的：§6.13 禁连续 2 秒无动作。挑窗口之前先看源片本身哪段最"满"，
不能凭抽帧观感拍脑袋——观感会把「手举着微动」看成动，帧差不会。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = sys.argv[1] if len(sys.argv) > 1 else "TF95461860"
SR = 10  # 10 fps


def gray(video: Path, w: int = 96) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(video), "-vf", f"fps={SR},scale={w}:-1,format=gray",
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    h = w * 16 // 9
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, h, w).astype(np.float32)


def main() -> int:
    for g in (1, 2, 3, 4):
        v = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
        f = gray(v)
        d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))  # 0.1 s 步长帧差
        # 每 0.5 s 一档
        bins = [d[i * 5:(i + 1) * 5].mean() for i in range(len(d) // 5)]
        print(f"== G{g} 帧数={len(f)} 时长={len(f)/SR:.2f}s ==")
        line = " ".join(f"{i*0.5:.1f}:{b:.1f}" for i, b in enumerate(bins))
        print("  " + line)
        # 找 10 秒窗口：滑动 0.5 s，窗口内最差 4 档（2 秒）均值最高者
        best = None
        for s in np.arange(0, len(bins) / 2 - 10 + 0.01, 0.5):
            i0 = int(round(s * 2))
            win = bins[i0:i0 + 20]
            if len(win) < 20:
                continue
            worst = min(win[j] + win[j + 1] + win[j + 2] + win[j + 3] for j in range(0, 17))
            worst4 = min(win[j:j + 4] for j in range(0, 17))
            score = min(worst4)
            if best is None or score > best[1]:
                best = (s, score, float(np.mean(win)))
        print(f"  推荐窗口起点 {best[0]:.1f}s（最差 2 秒档均值 {best[1]:.2f}，窗口均值 {best[2]:.2f}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
