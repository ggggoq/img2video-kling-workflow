#!/usr/bin/env python3
"""QF96353950 四组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

四图角色 = model_image / reverse_worn / front_flat / action_storyboard
  - model_image       = QF95451061-场景参考-0N.jpg （目标场景 + 本组人物正面）
  - reverse_worn      = QF95451061-场景参考-反面.jpg（裙子背面穿着形态，只取服装背面）
  - front_flat        = QF95451061-服装细节-正面.jpg（平铺：提花育克/毛边/流苏/金扣）
  - action_storyboard = 8 格骨架分镜（由 _qf_skeleton.py 生成，灰度+骨架，去服装串味）

窗口（实测视频流 437/335/316/450 帧 = 14.57/11.17/10.53/15.00 s）：
  G1 2.0 / G2 0.5 / G3 0.0 / G4 1.0 —— 先跑 _qf963_activity.py 的 0.5 s 帧差扫描，
  再逐 0.25 s 人工核读（G4 帧差全段均匀，扫描无法区分，按"旋转簇必须落在后半段"
  手定为 1.0；G3 全长仅 10.53 s，只有 0.0 一个窗口可选）。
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
SKU = "QF96353950"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261114"

# 组号 → (10 秒窗口起点, 骨架分镜锚点（成片相对秒，按动作起点/顶点/终点取）)
PLAN = {
    1: (2.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.9, 9.4]),
    2: (0.50, [4.9, 5.4, 5.9, 6.4, 7.4, 8.4, 8.9, 9.9]),
    3: (0.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    4: (1.00, [4.9, 5.9, 6.4, 6.9, 7.4, 7.9, 8.4, 9.4]),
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
    only = os.environ.get("QF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = src_dir / f"{SKU}-动作参考.mp4"
        scene = next(src_dir.glob(f"{SKU}-场景参考-0*.jpg"))
        back = next(src_dir.glob(f"{SKU}-场景参考-反面.*"))
        flat = next(src_dir.glob(f"{SKU}-服装细节-正面.*"))

        photo(scene, pack / "scene_front.jpg", 1200)
        photo(back, pack / "reverse_worn.jpg", 1200)
        photo(flat, pack / "front_flat.jpg", 1100)
        sb = pack / "storyboard.jpg"
        if not sb.is_file():
            print(f"[G{g}] 缺 storyboard.jpg，先跑 _qf_skeleton.py")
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
              f"anchors={[round(start + a, 2) for a in anchors]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
