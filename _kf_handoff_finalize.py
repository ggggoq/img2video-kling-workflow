#!/usr/bin/env python3
"""交接 6 组收口：裁到 240 帧 / 10.000 s，音轨换回该组源片同一 10 秒窗口的原始音频。

供应商回件固定 10.13 s（243 帧），项目内部校验要求 ==10.000 s；平台自带音轨是
随机配的 32 kHz，按主管 2026-11-13 定稿换成「该组动作源同一 10 秒窗口原声」。

用法：
  python _kf_handoff_finalize.py                 # 六组全做
  python _kf_handoff_finalize.py QF92323954_v002
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
DATE = "20261116"
AUD_OFFSET = 0.0232
AUD_BITRATE = "320k"

M = {
    ("QF92323954", "v002"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G2_v002_R04/manifest.json",
    ("QF92323954", "v003"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G3_v003_R02/manifest.json",
    ("QF92323954", "v005"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G4_v005_R02/manifest.json",
    ("KF94413070", "v006"): ".minimax_bridge/staging/executor2_KF94413070_G3_v006_R02_20261114/manifest.json",
    ("KF96456882", "v001"): "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G1/manifest.json",
    ("KF96456882", "v004"): "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G4/manifest.json",
    # 第二批：两组重出 + G1 + 两组追加
    ("QF92323954", "v001"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/manifest.json",
    ("QF92323954", "v006"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G2_v002_R04/manifest_v006.json",
    ("KF94413070", "v007"): ".minimax_bridge/staging/executor2_KF94413070_G3_v006_R02_20261114/manifest_v007.json",
    ("KF95497470", "v006"): ".minimax_bridge/staging/executor1_KF95497470_G3_v006_dot_revision_02_DOT-20261114-KF95497470-G3-REWRITE-01/manifest.json",
    ("NF95412560", "v007"): ".minimax_bridge/staging/executor2_NF95412560_G3_v007_R01_20261114/manifest.json",
}


def probe(p: Path) -> str:
    out = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    return " | ".join(l.strip() for l in out.splitlines()
                      if "Duration" in l or "Stream #0:0" in l or "Stream #0:1" in l)


def rms(p: Path, ss: float, t: float = 10.0) -> float | None:
    """该窗口的音频 RMS（dBFS）；无声返回 None。"""
    out = subprocess.run([FF, "-hide_banner", "-ss", f"{ss:.6f}", "-t", f"{t:.3f}", "-i", str(p),
                          "-vn", "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    for line in out.splitlines():
        if "mean_volume" in line:
            val = line.split("mean_volume:")[1].strip().split()[0]
            if val.startswith("-inf"):
                return None
            return float(val)
    return None


def one(sku: str, ver: str) -> None:
    m = json.loads((ROOT / M[(sku, ver)]).read_text(encoding="utf-8"))
    a = m["action_source"]
    src = ROOT / a["path"]
    start = float(a["source_start_seconds"])
    dato = ROOT / "02_待审核" / "MiniMax" / sku / DATE
    raw = dato / "_记录" / "供应商原片" / f"{ver}_raw.mp4"
    dst = dato / "00_直接看成片" / f"{ver}.mp4"
    if not raw.is_file():
        print(f"!! {sku} {ver} 缺原片 {raw}")
        return
    level = rms(src, start + AUD_OFFSET)
    astart = start + AUD_OFFSET
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.unlink(missing_ok=True)
    args = [FF, "-v", "error", "-y",
            "-i", str(raw),
            "-ss", f"{astart:.6f}", "-t", "10.3", "-i", str(src),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
            "-vf", "fps=24,setpts=PTS-STARTPTS",
            "-af", "asetpts=PTS-STARTPTS,apad",
            "-c:a", "aac", "-b:a", AUD_BITRATE, "-ar", "44100",
            "-t", "10.000", "-avoid_negative_ts", "make_zero",
            "-movflags", "+faststart", str(dst)]
    subprocess.run(args, check=True)
    lv = "无声" if level is None else f"{level:.1f} dB"
    print(f"{sku} {ver}: {dst.relative_to(ROOT)}  源音窗 {astart:.4f}–{astart+10:.4f}s  源音电平 {lv}")


def main() -> int:
    keys = [tuple(k.split("_")) for k in sys.argv[1:]] or list(M)
    for sku, ver in keys:
        one(sku, ver)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
