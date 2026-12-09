#!/usr/bin/env python3
"""BGM 自审：成片音轨与同款同组完整动作源片准确连续窗口做 PCM 来源比对（§13.4）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "QF96353950"
DATE = "20261114"
OUT = ROOT / "02_待审核" / "MiniMax" / SKU / DATE / "00_直接看成片"  # 成片入口
ALIAS = {"v001": "1", "v003": "3", "v004": "4"}   # 主管 14:06-14:10 改名
START = {"v001": 2.0, "v002": 0.5, "v003": 0.0, "v004": 1.0}
SR = 16000          # 逐秒电平面板用
NATIVE = {"v001": 44100, "v002": 48000, "v003": 44100, "v004": 44100}


def pcm(path: Path, *, ss: float | None = None, t: float | None = None, sr: int = SR) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(path)]
    if ss is not None:
        cmd += ["-ss", f"{ss:.3f}"]
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0


def corr_at(a: np.ndarray, b: np.ndarray, lag: int) -> float:
    if lag >= 0:
        x, y = a[lag:], b[: len(a) - lag]
    else:
        x, y = a[: len(a) + lag], b[-lag:]
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    if n < SR // 2 or x.std() < 1e-9 or y.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def main() -> int:
    report = {}
    only = [a for a in sys.argv[1:] if a.startswith("v")]
    for ver, st in START.items():
        if only and ver not in only:
            continue
        final = OUT / f"{ALIAS.get(ver, ver)}.mp4"
        g = int(ver[1:])
        src = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
        nat = NATIVE[ver]
        a_nat = pcm(final, sr=nat)
        b_nat = pcm(src, ss=st, t=10.0, sr=nat)
        best_nat, lag_nat = -1.0, 0
        for lag in range(-nat // 20, nat // 20 + 1, 1):
            c = corr_at(a_nat, b_nat, lag)
            if c > best_nat:
                best_nat, lag_nat = c, lag
        a = pcm(final)
        b = pcm(src, ss=st, t=10.0)
        n = min(len(a), len(b))
        zero = corr_at(a[:n], b[:n], 0)
        best, best_lag = -1.0, 0
        span = int(0.06 * SR)
        for lag in range(-span, span + 1, 2):
            c = corr_at(a, b, lag)
            if c > best:
                best, best_lag = c, lag
        # 逐秒电平
        secs = []
        for i in range(0, min(len(a), SR * 10) // SR):
            seg = a[i * SR:(i + 1) * SR]
            rms = 20 * np.log10(max(np.sqrt((seg ** 2).mean()), 1e-9))
            secs.append(round(float(rms), 1))
        report[ver] = {
            "final": str(final.relative_to(ROOT)),
            "source": str(src.relative_to(ROOT)),
            "window": [st, round(st + 10, 2)],
            "audio_seconds": round(len(a) / SR, 2),
            "source_window_seconds": round(len(b) / SR, 2),
            "corr_zero_lag": round(zero, 4),
            "native_sr": nat,
            "corr_native_best": round(best_nat, 4),
            "native_lag_samples": lag_nat,
            "native_lag_ms": round(lag_nat / nat * 1000, 2),
            "corr_best": round(best, 4),
            "best_lag_samples": best_lag,
            "best_lag_ms": round(best_lag / SR * 1000, 1),
            "per_second_db": secs,
            "min_second_db": min(secs),
        }
        print(f"{ver} corr0={zero:.4f} best={best:.4f} lag={best_lag}({best_lag/SR*1000:.1f}ms) "
              f"audio={len(a)/SR:.2f}s src_win={len(b)/SR:.2f}s min_sec={min(secs):.1f}dB")
        print("   逐秒:", " ".join(f"{v}" for v in secs))
    out = ROOT / "06_处理日志" / "2026-11-14_QF96353950四组" / "audio_selfaudit.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("->", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
