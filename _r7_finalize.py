#!/usr/bin/env python3
"""r3d 成片收口：平台 10.13 s -> 240 帧 / 10.000 s；音轨从动作源片同起点连取 10 秒、零增益、-c:a copy。

输出按组号 + 按提交日分目录：02_待审核/MiniMax/YF95452332/20261111/v001.mp4
旧批次留在 20261110，不搬不合并。
用法：python _r7_finalize.py v001 0.0
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
SKU = "YF95452332"
DATE = "20261111"
OUTDIR = ROOT / "02_待审核" / "MiniMax" / SKU / DATE
GROUP = {"v001": 1, "v002": 2, "v003": 3, "v004": 4, "v005": 5}


def main() -> None:
    ver, start = sys.argv[1], float(sys.argv[2])
    g = GROUP[ver]
    cand = sorted((ROOT / ".minimax_bridge" / "candidates" / SKU).glob(f"{ver}-task_*.mp4"),
                  key=lambda p: p.stat().st_mtime)
    if not cand:
        raise SystemExit(f"找不到 {ver} 候选文件")
    src_cand = cand[-1]
    src_audio = ROOT / "01_素材库" / SKU / str(g) / f"_{SKU}动作参考_01.mp4"
    OUTDIR.mkdir(parents=True, exist_ok=True)
    dst = OUTDIR / f"{ver}.mp4"
    subprocess.run([
        str(FF), "-v", "error", "-y",
        "-i", str(src_cand),
        "-ss", f"{start:.3f}", "-t", "10", "-i", str(src_audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-r", "24",
        "-frames:v", "240",
        "-c:a", "copy",
        "-shortest", "-movflags", "+faststart",
        str(dst),
    ], check=True)
    out = subprocess.run([str(FF), "-hide_banner", "-i", str(dst)], capture_output=True, text=True).stderr
    for line in out.splitlines():
        if "Duration" in line or "Stream" in line:
            print("  " + line.strip())
    print("候选源:", src_cand.name)
    print("音频源:", src_audio.name, f"起点 {start}s")
    print(f"-> {dst}")


if __name__ == "__main__":
    main()
