#!/usr/bin/env python3
"""v006 成片音轨来源核对：成片 vs 原素材窗口 vs 上传用的参考切片。"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "KF92463330"
DATE = "20261116"
FINAL = ROOT / "02_待审核" / "MiniMax" / SKU / DATE / "00_直接看成片" / "v006.mp4"
RAW = ROOT / "02_待审核" / "MiniMax" / SKU / DATE / "_记录" / "供应商原片" / "v006_raw.mp4"
SRC = ROOT / "01_素材库" / SKU / "1" / "KF92463330_动作参考_01.mp4"
REF = ROOT / "04_历史版本" / SKU / "minimax-G1-v006-20261116" / "reference_video_clean_3.00-7.90s.mp4"
SR = 44100


def pcm(path: Path, ss: float | None = None, t: float | None = None, sr: int = SR) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(path)]
    if ss is not None:
        cmd += ["-ss", f"{ss:.4f}"]
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0


def corr(a: np.ndarray, b: np.ndarray, lag: int = 0) -> float:
    if lag >= 0:
        x, y = a[lag:], b[: len(a) - lag]
    else:
        x, y = a[: len(a) + lag], b[-lag:]
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    if n < SR // 2 or x.std() < 1e-9 or y.std() < 1e-9:
        return -1.0
    return float(np.corrcoef(x, y)[0, 1])


def best_lag(a: np.ndarray, b: np.ndarray, span_ms: float = 120.0) -> tuple[float, float]:
    span = int(span_ms / 1000 * SR)
    best, bl = -1.0, 0
    for lag in range(-span, span + 1, 4):
        c = corr(a, b, lag)
        if c > best:
            best, bl = c, lag
    return best, bl / SR * 1000


def centroid(x: np.ndarray) -> float:
    spec = np.abs(np.fft.rfft(x[: SR * 4] * np.hanning(SR * 4)))
    freqs = np.fft.rfftfreq(SR * 4, 1 / SR)
    s = spec.sum()
    return float((spec * freqs).sum() / s) if s > 0 else 0.0


def onsets(x: np.ndarray, sr: int = SR) -> int:
    hop = int(0.01 * sr)
    env = np.array([np.abs(x[i:i + hop]).mean() for i in range(0, len(x) - hop, hop)])
    d = np.diff(env)
    thr = d.std() * 1.6
    return int((d > thr).sum())


def main() -> int:
    final = pcm(FINAL)
    src_win = pcm(SRC, ss=3.0, t=10.0)
    ref = pcm(REF)
    raw = pcm(RAW)

    print(f"final       {len(final)/SR:6.2f}s  质心 {centroid(final):7.1f}Hz  起音 {onsets(final):3d}")
    print(f"src 3-13s   {len(src_win)/SR:6.2f}s  质心 {centroid(src_win):7.1f}Hz  起音 {onsets(src_win):3d}")
    print(f"ref clean   {len(ref)/SR:6.2f}s  质心 {centroid(ref):7.1f}Hz  起音 {onsets(ref):3d}")
    print(f"v006_raw    {len(raw)/SR:6.2f}s  质心 {centroid(raw):7.1f}Hz  起音 {onsets(raw):3d}")
    print()

    c, lag = best_lag(final, src_win)
    print(f"final  vs 原素材 3-13s : corr {c:.4f}  lag {lag:+.1f} ms")
    c2, lag2 = best_lag(final[: int(len(ref))], ref)
    print(f"final[:4.9] vs 参考切片 : corr {c2:.4f}  lag {lag2:+.1f} ms")
    c3, lag3 = best_lag(final, raw)
    print(f"final  vs v006 供应商原片: corr {c3:.4f}  lag {lag3:+.1f} ms")
    c4, lag4 = best_lag(final, src_win[: int(len(final))])
    print()
    for name, x in [("final", final), ("src_win", src_win), ("ref", ref)]:
        print(f"{name} 逐秒dB:", " ".join(
            f"{20*np.log10(max(np.sqrt((x[i*SR:(i+1)*SR]**2).mean()),1e-9)):.0f}"
            for i in range(min(10, len(x)//SR))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
