#!/usr/bin/env python3
"""KF96409880 四组素材打包：四图 + 4.9 秒参考切片 + manifest。

款：儿童秋冬黄毛衣套装 —— 浅黄毛绒感针织毛衣（圆领、落肩长袖、下摆与袖口罗纹、
胸前散布淡黄缎带小蝴蝶结）+ 米白加绒直筒长裤（侧缝竖向明线）+ 驼色麂皮雪地靴。
四组配饰不同：G1 黄贝雷帽+黑框眼镜+小熊包；G2 头顶墨镜+白包；G3 黑发夹+花束包；G4 头顶墨镜+长辫。

视频分辨率两组不同：G1/G2 = 720x960(3:4) 30 fps，G3/G4 = 720x1280(9:16) 24 fps，均约 15 s。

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
SKU = "KF96409880"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261116"

PLAN = {
    1: (0.00, [4.9, 5.3, 5.7, 6.1, 6.8, 7.4, 8.0, 8.6]),
    2: (0.50, [5.1, 6.0, 7.0, 7.9, 8.7, 9.3, 9.7, 9.9]),
    3: (4.70, [4.9, 5.4, 6.0, 6.6, 7.2, 7.9, 8.6, 9.3]),
    4: (4.50, [4.9, 5.4, 6.0, 6.6, 7.2, 7.9, 8.6, 9.4]),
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
    only = os.environ.get("KF_ONLY")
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
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _kf964_storyboard_fixed.py")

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
