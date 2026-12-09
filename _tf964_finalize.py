#!/usr/bin/env python3
"""TF96450992 收口：供应商原片裁 240 帧 + 音轨换回参考动作视频同一 10 秒窗口原声。

两件事：
1. 供应商回的是 10.13 s / 243 帧，内部校验写死 ==10.000 s 判 technical_validation_failed。
   这不是生成失败、也没重复扣费（同 KF96467782 那次），本地裁到 240 帧 / 10.000 s 交付。
2. 平台自带音轨是随机配的（本批 32 kHz），按主管 2026-11-13 定稿换成"该组参考动作视频
   同一个 10 秒窗口的原声"：单进程解码 → aac 320k/44.1k 重编码，起点 +23.2 ms 抵消
   mp4 muxer 的 aac priming。

用法： ./.venv/Scripts/python.exe _tf964_finalize.py 1 0.00 v001_raw.mp4 v001
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "TF96450992"
DATE = "20261116"
DATEROOT = ROOT / "02_待审核" / "MiniMax" / SKU / DATE
OUTDIR = DATEROOT / "00_直接看成片"   # 成片入口，与其它款号一致
RAWDIR = DATEROOT / "_记录" / "供应商原片"
AUD_OFFSET = 0.0232
AUD_BITRATE = "320k"


def probe(p: Path) -> str:
    out = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    return " | ".join(l.strip() for l in out.splitlines() if "Duration" in l or "Stream #0:0" in l)


def main() -> int:
    g, start = int(sys.argv[1]), float(sys.argv[2])
    ver = sys.argv[4] if len(sys.argv) > 4 else f"v{g:03d}"   # 重出版本号必须显式给，否则会写成 v001
    raw_name = sys.argv[3] if len(sys.argv) > 3 else f"{ver}_raw.mp4"
    raw = RAWDIR / raw_name
    if not raw.exists():
        raise SystemExit(f"缺少 {raw}")
    src = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))
    dst = OUTDIR / f"{ver}.mp4"
    astart = start + AUD_OFFSET
    dst.unlink(missing_ok=True)
    subprocess.run(
        [FF, "-v", "error", "-y",
         "-i", str(raw),
         "-ss", f"{astart:.4f}", "-t", "10.2", "-i", str(src),
         "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
         "-vf", "fps=24,setpts=PTS-STARTPTS",
         "-af", "asetpts=PTS-STARTPTS,apad",
         "-c:a", "aac", "-b:a", AUD_BITRATE, "-ar", "44100",
         "-t", "10.000", "-avoid_negative_ts", "make_zero",
         "-movflags", "+faststart", str(dst)], check=True)
    print(f"{ver}: {dst.relative_to(ROOT)}  BGM 窗口 {astart:.4f}–{astart + 10:.4f}s"
          f"（视频窗口 {start:.2f} 起，+{AUD_OFFSET * 1000:.1f} ms priming 补偿）")
    print("  " + probe(dst))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
