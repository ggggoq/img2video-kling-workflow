#!/usr/bin/env python3
"""KF96467710 四组素材打包：四图 + 4.9 秒参考切片 + manifest。

款：粉色木耳边半高领针织打底（领口/袖口荷叶边，修身短款）+ 黑色阔腿卫裤
（松紧腰、两个斜插袋、背面两个后贴袋、左大腿白色线描小兔刺绣、右裤脚内侧
两枚白色小图案）+ 裸粉色平底乐福鞋。

四组配饰不同：
  G1 双麻花辫 + 酒红花纹小提包（左手提）
  G2 黑色连帽短款羽绒服套在打底外 + 头顶墨镜 + 齐刘海长发 + 黑色厚底鞋
  G3 细框圆眼镜 + 一只手提酒红花纹小包
  G4 披肩长发 + 手扶耳侧

★ 反面图的坑：供应商给的四张「场景参考_反面」MD5 完全相同，拍的却是另一件
「粉白细横条纹」的同款上衣（领口/袖口是纯色包边，衣身全是细条纹）。正面四组
都是纯粉色，喂条纹背面会让模型在转身时把条纹画出来（与 KF92463330 的门同一类
事故：视觉记忆压过文字否定）。所以 reverse_worn 只裁裤子背面（腰以下），
上衣背面用文字声明「与正面同色同面料、无条纹」。

视频：G1 720x1280 30fps 14.87s；G2 720x960 30fps 15.00s；G3 720x964 30fps 15.00s；
      G4 720x1280 29.93fps 15.00s。

窗口（_kf9677_activity.py + 逐 0.5 s / 0.25 s 人工核读）：
  G1 4.00（正面站立 → 转身背对 → 转回正面 → 中间站立 → 双手抬到耳侧 → 双臂张开）
  G2 2.00（全程正面站立，只有手势：手抬脸侧 → 手放下 → 双手向两侧张开）
  G3 0.00（正面比手势 → 手放下 → 转身背对往右走 → 转回正面）
  G4 4.50（背对走 → 转身正面 → 站立拿玩偶 → 手抬脸侧）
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
SKU = "KF96467710"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261116"

PLAN = {
    1: (4.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 8.2, 9.0]),
    2: (2.00, [4.9, 5.4, 6.0, 6.6, 7.2, 7.8, 8.5, 9.2]),
    3: (0.00, [4.9, 5.4, 6.0, 6.6, 7.3, 7.8, 8.6, 9.4]),
    4: (4.50, [4.9, 5.3, 5.7, 6.2, 6.8, 7.4, 8.0, 8.6]),
}
REF_LEN = 4.9
# 反面图的裤子区（去掉条纹上衣与袖口）：左 0.24 / 上 0.626 / 右 0.92 / 下 1.0
BACK_CROP = (0.24, 0.626, 0.92, 1.0)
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


def photo_crop(src: Path, dst: Path, box, width: int, quality: int = 92) -> None:
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        x0, y0, x1, y1 = box
        im = im.crop((int(w * x0), int(h * y0), int(w * x1), int(h * y1)))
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
        photo_crop(back_src, pack / "reverse_worn.jpg", BACK_CROP, 1024)
        photo(flat_src, pack / "front_flat.jpg", 1024)
        if not (pack / "storyboard.jpg").exists():
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}")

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
            "back_crop": BACK_CROP,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        size = (pack / ref_name).stat().st_size
        print(f"[G{g}] {pack.name} window={start} ref={size/1024:.0f}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
