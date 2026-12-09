#!/usr/bin/env python3
"""TF96450992 源片活动度扫描：逐 0.5 s 统计 96x96 灰度帧差，用来挑 10 秒窗口。

本款只有 2 组素材（G1 11.20 s / G2 13.57 s，均 720x1280 30 fps）。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "TF96450992"
SR = 10  # 10 fps


def gray(video: Path, w: int = 96) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(video), "-vf", f"fps={SR},scale={w}:-1,format=gray",
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    h = w * 16 // 9
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, h, w).astype(np.float32)


def main() -> int:
    for g in (1, 2):
        v = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
        f = gray(v)
        d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))  # 0.1 s 步长帧差
        bins = [d[i * 5:(i + 1) * 5].mean() for i in range(len(d) // 5)]
        print(f"== G{g} 帧数={len(f)} 时长={len(f)/SR:.2f}s ==")
        print("  " + " ".join(f"{i*0.5:.1f}:{b:.1f}" for i, b in enumerate(bins)))
        best = None
        for s in np.arange(0, len(bins) / 2 - 10 + 0.01, 0.5):
            i0 = int(round(s * 2))
            win = bins[i0:i0 + 20]
            if len(win) < 20:
                continue
            worst4 = min(min(win[j:j + 4]) for j in range(0, 17))
            if best is None or worst4 > best[1]:
                best = (s, worst4, float(np.mean(win)))
        print(f"  推荐窗口起点 {best[0]:.1f}s（最差 2 秒档均值 {best[1]:.2f}，窗口均值 {best[2]:.2f}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
