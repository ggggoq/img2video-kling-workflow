#!/usr/bin/env python3
"""TF96450992 两组素材打包：四图 + 4.9 秒参考切片 + manifest。

款：新中式儿童新年套装 —— 粉色草莓樱桃碎花棉马甲（对襟红绳盘扣、下摆与袖口白色绒毛边）
+ 米白罗纹高领长袖打底 + 橘红色百褶长裙 + 橘红针织袜 + 橘红绒面玛丽珍鞋。

两组素材（命名用连字符，注意 pick 模式）：
  场景参考 `TF96450992-场景参考-01.jpg`（组一 1.87 MB / 组二 7.99 MB，内容不同）
  反面穿着 `TF96450992-场景参考-反面.jpeg`（两组同一张）
  平铺     `TF96450992_服装细节_正面.jpg`（两组同一张）
  动作参考 `TF96450992-动作参考-01.mp4`（G1 11.20 s / G2 13.57 s，均 720x1280 30 fps）

窗口（由 _tf964_activity.py + 逐 0.5 s 人工核读确定）：
  G1 0.00（原地挥手 → 侧身小步 → 转回正面 → 摸头发 → 站立；7.5 s 后走远，切片只取 0-4.9 原地段）
  G2 3.50（侧身 → 正面抓辫子 → 侧身 → 背对举手 → 转回正面 → 站立 → 双手摊开）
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
SKU = "TF96450992"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261116"

PLAN = {
    1: (0.00, [0.0, 0.6, 1.2, 1.8, 2.4, 3.0, 4.0, 4.5]),
    2: (3.50, [6.6, 7.0, 7.4, 7.8, 8.2, 8.6, 9.0, 9.4]),
}
REF_LEN = 4.9
VER = {}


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
    """参考切片压到 ~700 KB。上传网关吞吐 20-25 KB/s，>1.8 MB 传不完。"""
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "26",
                    "-maxrate", "1200k", "-bufsize", "2400k",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1",
                    "-movflags", "+faststart", "-y", str(dst)], check=True)


def pick(src_dir: Path, *pats: str) -> Path:
    for pat in pats:
        hits = sorted(src_dir.glob(pat))
        if hits:
            return hits[0]
    raise SystemExit(f"{src_dir} 找不到 {' / '.join(pats)}")


def main() -> int:
    only = os.environ.get("TF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = VER.get(g) or f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = pick(src_dir, "*.mp4")
        scene_src = pick(src_dir, "*场景参考*01*")
        back_src = pick(src_dir, "*场景参考*反面*", "*反面*")
        flat_src = pick(src_dir, "*服装细节*")

        photo(scene_src, pack / "scene_front.jpg", 1024)
        photo(back_src, pack / "reverse_worn.jpg", 1024)
        photo(flat_src, pack / "front_flat.jpg", 1024)
        if not (pack / "storyboard.jpg").exists():
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _tf964_skeleton.py")

        ref_name = f"reference_video_{start:.2f}-{start + REF_LEN:.2f}s.mp4"
        cut(video, pack / ref_name, start, REF_LEN)

        base = f"04_历史版本/{SKU}/minimax-G{g}-{ver}-{BATCH}"
        manifest = {
            "schema_version": 1,
            "sku": SKU, "version": ver, "group_number": g,
            "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
            "images": {
                "model_image": f"{base}/scene_front.jpg",
                "reverse_worn": f"{base}/reverse_worn.jpg",
                "front_flat": f"{base}/front_flat.jpg",
                "action_storyboard": f"{base}/storyboard.jpg",
            },
            "action_source": {
                "path": str(video.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(video),
                "source_start_seconds": start,
                "source_end_seconds": start + 10.0,
            },
            "reference_video": {"path": f"{base}/{ref_name}", "sha256": sha(pack / ref_name)},
        }
        mdir = ROOT / ".minimax_bridge" / "manifests" / SKU
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / f"{ver}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        (pack / "pack_info.json").write_text(json.dumps({
            "sku": SKU, "group": g, "version": ver, "window_start": start,
            "ref_len": REF_LEN, "anchors": anchors,
            "sources": {"scene": scene_src.name, "back": back_src.name, "flat": flat_src.name},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        size = (pack / ref_name).stat().st_size
        print(f"[G{g}] {pack.name} window={start} ref={size/1024:.0f}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
