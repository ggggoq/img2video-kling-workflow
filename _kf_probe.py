#!/usr/bin/env python3
"""KF96467782 四组素材侦察：时长/fps/尺寸/音轨 + 剪辑点检测 + 帧差曲线。

用法： ./.venv/Scripts/python.exe _kf_probe.py
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "KF96467782"
TMP = ROOT / "_check" / "kf_probe"


def info(video: Path) -> dict:
    out = subprocess.run([FF, "-hide_banner", "-i", str(video)],
                         capture_output=True, text=True).stderr
    duration = fps = None
    size = None
    has_audio = "Audio:" in out
    for line in out.splitlines():
        if "Duration:" in line:
            duration = line.split("Duration:")[1].split(",")[0].strip()
        if "Video:" in line and "fps" in line:
            parts = line.split(",")
            for p in parts:
                p = p.strip()
                if p.endswith("fps") and " tbr" not in p:
                    try:
                        fps = float(p.split(" ")[0])
                    except ValueError:
                        pass
            for p in parts:
                p = p.strip()
                if "x" in p and p.split("x")[0].isdigit():
                    size = p
                    break
    return {"duration_str": duration, "fps": fps, "size": size, "audio": has_audio}


def frames(video: Path, fps: int = 10, width: int = 192) -> list[Path]:
    d = TMP / video.parent.name
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.jpg"):
        f.unlink()
    subprocess.run([FF, "-v", "error", "-y", "-i", str(video),
                    "-vf", f"fps={fps},scale={width}:-2", "-q:v", "2", str(d / "%04d.jpg")],
                   check=True)
    return sorted(d.glob("*.jpg"))


def gray(p: Path) -> np.ndarray:
    with Image.open(p) as im:
        return np.asarray(im.convert("L").resize((96, 96)), dtype=np.float32)


def main() -> int:
    TMP.mkdir(parents=True, exist_ok=True)
    for g in (1, 2, 3, 4):
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}_动作参考_01.mp4"
        meta = info(video)
        files = frames(video)
        prev = None
        diffs = []
        for f in files:
            cur = gray(f)
            if prev is not None:
                diffs.append(float(np.abs(cur - prev).mean()))
            prev = cur
        cuts = [(i + 1) / 10 for i, d in enumerate(diffs) if d > 20]
        # 最长连续无切点段
        marks = [0.0] + cuts + [len(files) / 10]
        longest = max(b - a for a, b in zip(marks, marks[1:]))
        print(f"== G{g} ==  {meta}")
        print(f"   frames@10fps={len(files)}  cuts={[round(c,1) for c in cuts]}")
        print(f"   mean_diff={np.mean(diffs):.2f}  max={np.max(diffs):.2f}  longest_segment={longest:.1f}s")
        # 每 0.5s 平均帧差（找静止段）
        half = [round(float(np.mean(diffs[i:i+5])), 2) for i in range(0, len(diffs), 5)]
        print(f"   per0.5s={half}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
