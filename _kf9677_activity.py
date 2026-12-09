#!/usr/bin/env python3
"""KF96467710 源片活动度扫描（按实际分辨率算帧高）。

_kf9246_activity.py 里把帧高写死成 w*16//9，只对 9:16 素材成立；
本款 G1/G2 是 720x960（3:4），沿用会把帧切错、帧差虚高到 76-80。
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "KF96467710"
SR = 10


def dims(video: Path) -> tuple[int, int]:
    out = subprocess.run([FF, "-hide_banner", "-i", str(video)],
                         capture_output=True, text=True).stderr
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", out)
    if not m:
        raise SystemExit(f"读不到分辨率：{video}")
    return int(m.group(1)), int(m.group(2))


def gray(video: Path, w: int = 96) -> np.ndarray:
    W, H = dims(video)
    h = round(w * H / W)
    cmd = [FF, "-v", "error", "-i", str(video), "-vf", f"fps={SR},scale={w}:{h},format=gray",
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, h, w).astype(np.float32)


def main() -> int:
    for g in (1, 2, 3, 4):
        v = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
        W, H = dims(v)
        f = gray(v)
        d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
        bins = [d[i * 5:(i + 1) * 5].mean() for i in range(len(d) // 5)]
        print(f"== G{g} {W}x{H} 帧数={len(f)} 时长={len(f)/SR:.2f}s ==")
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
