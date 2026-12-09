#!/usr/bin/env python3
"""KF96467782 BGM 证据图：成片音轨 vs 参考动作视频同窗口原声。

上图：两条 20 ms RMS 包络叠画（灰=参考视频，红=成片）；
下图：两者差值占比（用来抓"某一段其实不是同一段音频"）。

用法： ./.venv/Scripts/python.exe _kf_bgm_proof.py [outdir]
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SR = 16000
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96467782"
OUT = ROOT / "02_待审核" / "MiniMax" / SKU / "20261112"
WIN = {1: 5.0, 2: 0.0, 3: 4.7, 4: 4.5}

W, H = 1400, 760
PAD_L, PAD_T = 70, 50
PLOT_W, PLOT_H = W - PAD_L - 30, 300


def pcm(path: Path, ss: float | None = None, t: float | None = None) -> np.ndarray:
    cmd = [FF, "-v", "error", "-i", str(path)]
    if ss is not None:
        cmd += ["-ss", f"{ss:.4f}"]
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0


def envelope(x: np.ndarray, hop_ms: int = 20) -> np.ndarray:
    hop = int(SR * hop_ms / 1000)
    n = len(x) // hop
    return np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1))


def corr(a: np.ndarray, b: np.ndarray, lag: int = 0) -> float:
    if lag >= 0:
        x, y = a[lag:], b[: len(a) - lag]
    else:
        x, y = a[: len(a) + lag], b[-lag:]
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    if x.std() < 1e-9 or y.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def draw(g: int, outdir: Path) -> dict:
    final = OUT / f"v{g:03d}.mp4"
    src = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}_动作参考_01.mp4"
    w = WIN[g]
    a = pcm(final)
    b = pcm(src, ss=w, t=10.0)
    ea, eb = envelope(a), envelope(b)
    n = min(len(ea), len(eb))
    ea, eb = ea[:n], eb[:n]
    peak = max(ea.max(), eb.max(), 1e-6)

    # 全局最佳 lag（样本）
    best, best_lag = -1.0, 0
    for lag in range(-480, 481, 2):
        c = corr(a, b, lag)
        if c > best:
            best, best_lag = c, lag

    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f1 = ImageFont.truetype(FONT, 22)
    f2 = ImageFont.truetype(FONT, 17)
    d.text((PAD_L, 12), f"KF96467782 v{g:03d}  BGM 证据：成片音轨 vs 参考动作视频 {w:.3f}–{w + 10:.3f}s 原声",
           fill="black", font=f1)

    def y(v):
        return PAD_T + PLOT_H - int(v / peak * (PLOT_H - 8))

    # 网格与坐标
    for sec in range(0, 11):
        x = PAD_L + int(PLOT_W * sec / 10)
        d.line([x, PAD_T, x, PAD_T + PLOT_H], fill="#e8e8e8")
        d.text((x - 8, PAD_T + PLOT_H + 6), f"{sec}s", fill="#666", font=f2)
    d.rectangle([PAD_L, PAD_T, PAD_L + PLOT_W, PAD_T + PLOT_H], outline="#bbb")

    def poly(env, color, width):
        pts = [(PAD_L + int(PLOT_W * i / max(len(env) - 1, 1)), y(v)) for i, v in enumerate(env)]
        d.line(pts, fill=color, width=width)

    poly(eb, "#555555", 6)   # 参考原声画粗，露在红线两侧
    poly(ea, "#e00000", 2)

    # 差值条
    dy = PAD_T + PLOT_H + 46
    d.text((PAD_L, dy - 26), "逐 0.5 s 局部相关（红条越满越接近 1.0，灰虚线=0.95 阈值）", fill="black", font=f2)
    seg_h, seg_w = 90, PLOT_W // 20
    d.line([PAD_L, dy + seg_h - int(seg_h * 0.95), PAD_L + PLOT_W, dy + seg_h - int(seg_h * 0.95)],
           fill="#888", width=2)
    segs = []
    for i in range(20):
        s = int(i * 0.5 * SR)
        e = min(int((i + 0.5) * 0.5 * SR), min(len(a), len(b)))
        if e <= s:
            break
        aa, bb = a[s:e], b[s:e]
        loc = max(corr(aa, bb, l) for l in range(-480, 481, 4))
        segs.append(round(loc, 3))
        h = int(seg_h * max(loc, 0))
        x0 = PAD_L + i * seg_w
        d.rectangle([x0 + 2, dy + seg_h - h, x0 + seg_w - 4, dy + seg_h],
                    fill="#c62828" if loc >= 0.95 else "#f9a825")
    d.text((PAD_L, dy + seg_h + 8),
           f"全局 best corr={best:.4f} @lag={best_lag}（{best_lag / SR * 1000:+.1f} ms）　"
           f"逐段中位={np.median(segs):.3f}　最低={min(segs):.3f}",
           fill="black", font=f2)
    d.text((PAD_L, dy + seg_h + 34),
           "灰线=参考动作视频同窗口原声　红线=成片音轨　（两条重合即同一段音频）",
           fill="#444", font=f2)

    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"bgm_proof_v{g:03d}.jpg"
    img.save(path, "JPEG", quality=92, optimize=True)
    return {"group": g, "window": [w, round(w + 10, 3)], "corr_best": round(best, 4),
            "lag_ms": round(best_lag / SR * 1000, 1), "seg_median": round(float(np.median(segs)), 3),
            "seg_min": round(float(min(segs)), 3), "file": str(path.relative_to(ROOT))}


def main() -> int:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_check" / "kf_bgm"
    if not outdir.is_absolute():
        outdir = ROOT / outdir
    rows = [draw(g, outdir) for g in (1, 2, 3, 4)]
    for r in rows:
        print(f"v{r['group']:03d} 窗口{r['window']} corr={r['corr_best']} lag={r['lag_ms']:+.1f}ms "
              f"逐段中位={r['seg_median']} 最低={r['seg_min']} -> {r['file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
