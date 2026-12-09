#!/usr/bin/env python3
"""KF96467782 换 BGM：成片音轨 = 参考动作视频同一 10 秒窗口的原声。

为什么不用 `-c:a copy`：aac 只能按包边界切，两进程 copy 会在开头留残帧、mp4 mux
再写 edit list，实测部分 0.5 s 段落的相关性掉到 0.75–0.80，整体还偏 −15~−23 ms。
改为单进程「参考视频解码 → aac 320k 44.1k 重编码」，起点逐样本可控。

起点补偿 +23.2 ms：mp4 muxer 对 aac 会跳过 priming（1024 samples @44.1k = 23.2 ms），
音轨落地后整体延后 23.2 ms；因此从窗口起点再往后 0.0232 s 起切，落地后 lag ≈ 0。

用法： ./.venv/Scripts/python.exe _kf_finalize.py 1 5.00
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "KF96467782"
DATE = "20261112"
OUTDIR = ROOT / "02_待审核" / "MiniMax" / SKU / DATE
RAWDIR = OUTDIR / "_记录" / "供应商原片"
AUD_OFFSET = 0.0232      # aac priming 补偿
AUD_BITRATE = "320k"


def probe(p: Path) -> str:
    out = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    return " | ".join(l.strip() for l in out.splitlines() if "Duration" in l or "Stream" in l)


def main() -> int:
    g, start = int(sys.argv[1]), float(sys.argv[2])
    ver = f"v{g:03d}"
    raw = RAWDIR / f"{ver}_raw.mp4"
    if not raw.exists():
        raise SystemExit(f"缺少 {raw}")
    src = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}_动作参考_01.mp4"
    dst = OUTDIR / f"{ver}.mp4"
    astart = start + AUD_OFFSET
    dst.unlink(missing_ok=True)
    subprocess.run(
        [FF, "-v", "error", "-y",
         "-i", str(raw),
         "-ss", f"{astart:.4f}", "-t", "10.2", "-i", str(src),
         "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-vf", "fps=24,setpts=PTS-STARTPTS",
         "-af", "asetpts=PTS-STARTPTS",
         "-c:a", "aac", "-b:a", AUD_BITRATE, "-ar", "44100",
         "-t", "10.000", "-avoid_negative_ts", "make_zero",
         "-movflags", "+faststart", str(dst)], check=True)
    print(f"{ver}: {dst.relative_to(ROOT)}  BGM 窗口 {astart:.4f}–{astart + 10:.4f}s"
          f"（视频窗口 {start:.2f} 起，+{AUD_OFFSET * 1000:.1f} ms priming 补偿）")
    print("  " + probe(dst))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
