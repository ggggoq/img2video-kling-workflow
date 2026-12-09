#!/usr/bin/env python3
"""YF95460685 收口（两步法，避免负起点/时长错位）：
1) 从同组动作源片同起点切连续 10 秒音轨（-c:a copy，零增益）到临时 m4a；
2) 与平台原片合流：视频 240 帧 / 10.000 s，CRF16，-shortest 收口。
用法：python _y685_finalize.py v002 2.6
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "YF95460685"
DATE = "20261111"
OUTDIR = ROOT / "02_待审核" / "MiniMax" / SKU / DATE


def probe(p: Path) -> str:
    out = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    return " | ".join(l.strip() for l in out.splitlines() if "Duration" in l or "Stream" in l)


def main() -> int:
    ver, start = sys.argv[1], float(sys.argv[2])
    g = int(ver[1:])
    raw = OUTDIR / f"{ver}_raw.mp4"
    src = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}_动作参考_01.mp4"
    if not raw.exists():
        raise SystemExit(f"缺少 {raw.name}")
    dst = OUTDIR / f"{ver}.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        aud = Path(tmp) / "aud.m4a"
        subprocess.run([FF, "-v", "error", "-y", "-i", str(src), "-ss", f"{start:.3f}",
                        "-t", "10", "-vn", "-c:a", "copy", str(aud)], check=True)
        subprocess.run([FF, "-v", "error", "-y", "-i", str(raw), "-i", str(aud),
                        "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
                        "-vf", "fps=24", "-t", "10",
                        "-c:a", "copy", "-movflags", "+faststart", str(dst)], check=True)
    print(f"{ver}: {dst.relative_to(ROOT)}")
    print("  " + probe(dst))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
