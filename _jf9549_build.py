#!/usr/bin/env python3
"""JF95496790 前两组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

本款素材命名与 QF 系列不同，需显式指定：
  G1 场景正面 = generated_req-1791337024747-...jpg（木栅栏 + 山景）
  G1 背面穿着 = generated_req-1794541359825-...jpeg（绿拖车场景，只取服装背面）
  G2 场景正面 = generated_req-1791336981838-...jpg（黄白集装箱街区）
  G2 背面穿着 = generated_req-1794541749862-...jpeg（同一街区背面）
  两组平铺   = 16.jpg（奶油色绗缝连帽棉服）
  G2 另有 1791337035 / 1791337263 两张咖啡店版本，无对应背面图，本批不用。

窗口（实测视频流 452/450 帧 = 15.07/15.00 s）：
  G1 5.0（走向镜头 → 挥手 → 双手摸脸）/ G2 1.0（转身背对 → 走开）
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "JF95496790"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261114"

SCENE = {
    1: "generated_req-1791337024747-52ehul9tr_1791337052978.jpg",
    2: "generated_req-1791336981838-nkv3kjtkn_1791337004755.jpg",
}
BACK = {
    1: "generated_req-1794541359825-309fdd9d7_e8f13aa60d8a4674a9aaa3eaa84c47e1.jpeg",
    2: "generated_req-1794541749862-4c7814e32_6882769048994372adb8c1bd9ce42658.jpeg",
}
FLAT = "16.jpg"

PLAN = {
    1: (5.00, [4.9, 5.2, 5.7, 6.2, 6.9, 7.7, 8.6, 9.4]),
    2: (1.00, [4.9, 5.4, 5.9, 6.4, 7.4, 8.4, 9.4, 9.9]),
}
REF_LEN = 4.9


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def photo(src: Path, dst: Path, width: int, quality: int = 92) -> None:
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(dst, "JPEG", quality=quality, optimize=True)


def cut(src: Path, dst: Path, start: float, length: float) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-y", str(dst)], check=True)


def main() -> int:
    only = os.environ.get("JF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = next(src_dir.glob("*.mp4"))
        scene = src_dir / SCENE[g]
        back = src_dir / BACK[g]
        flat = src_dir / FLAT

        photo(scene, pack / "scene_front.jpg", 1200)
        photo(back, pack / "reverse_worn.jpg", 1200)
        photo(flat, pack / "front_flat.jpg", 1100)
        sb = pack / "storyboard.jpg"
        if not sb.is_file():
            print(f"[G{g}] 缺 storyboard.jpg，先跑 _jf9549_skeleton.py")
            return 2
        ref = pack / f"reference_video_{start:.2f}-{start + REF_LEN:.2f}s.mp4"
        if not ref.is_file():
            cut(video, ref, start, REF_LEN)

        manifest = {
            "schema_version": 1, "sku": SKU, "version": ver, "group_number": g,
            "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
            "images": {
                "model_image": str((pack / "scene_front.jpg").relative_to(ROOT)).replace("\\", "/"),
                "reverse_worn": str((pack / "reverse_worn.jpg").relative_to(ROOT)).replace("\\", "/"),
                "front_flat": str((pack / "front_flat.jpg").relative_to(ROOT)).replace("\\", "/"),
                "action_storyboard": str(sb.relative_to(ROOT)).replace("\\", "/"),
            },
            "action_source": {
                "path": str(video.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(video),
                "source_start_seconds": start,
                "source_end_seconds": round(start + 10.0, 3),
            },
            "reference_video": {
                "path": str(ref.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(ref),
            },
        }
        mpath = ROOT / ".minimax_bridge" / "manifests" / SKU / f"{ver}.json"
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[G{g}] pack={pack.name} W={start} ref={manifest['reference_video']['sha256'][:8]} "
              f"scene={scene.name[:28]} back={back.name[:28]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
