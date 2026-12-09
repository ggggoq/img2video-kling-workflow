# -*- coding: utf-8 -*-
"""生成 YF95452332 五组清单（manifests），供 preview 生成预检与审批文件。"""
import hashlib
import json
import os

ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
SKU = "YF95452332"
DATE = "20260911"
DATE = "20261109"
MAN = os.path.join(ROOT, ".minimax_bridge", "manifests", SKU)
os.makedirs(MAN, exist_ok=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# 组 -> (切片起点, 切片文件名)
PLAN = {
    1: (1.4, "reference_video_1.4-6.2s.mp4", "storyboard_08.jpg"),
    2: (3.4, "reference_video_3.4-8.2s.mp4", "storyboard_08.jpg"),
    3: (2.7, "reference_video_2.7-7.5s.mp4", "storyboard_09.jpg"),
    4: (0.5, "reference_video_0.5-5.3s.mp4", "storyboard_08.jpg"),
    5: (1.6, "reference_video_1.6-6.4s.mp4", "storyboard_08.jpg"),
}

for g, (start, clip, board) in PLAN.items():
    ver = f"v{g:03d}"
    d = f"04_历史版本/{SKU}/minimax-G{g}-{ver}-{DATE}"
    src = f"01_素材库/{SKU}/{g}/_{SKU}动作参考_01.mp4"
    manifest = {
        "schema_version": 1,
        "sku": SKU,
        "version": ver,
        "group_number": g,
        "model": "minimax-h3-pro-768p",
        "duration": 10,
        "ratio": "9:16",
        "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
        "images": {
            "model_image": f"{d}/scene_front.jpg",
            "reverse_flat": f"{d}/front_flat.jpg",
            "action_storyboard": f"{d}/{board}",
            "reverse_worn": f"{d}/scene_back.jpg",
        },
        "action_source": {
            "path": src,
            "sha256": sha256(os.path.join(ROOT, src)),
            "source_start_seconds": round(start, 2),
            "source_end_seconds": round(start + 10.0, 2),
        },
        "reference_video": {
            "path": f"{d}/{clip}",
            "sha256": sha256(os.path.join(ROOT, d, clip)),
        },
    }
    p = os.path.join(MAN, f"{ver}.json")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{ver} manifest ok  model={manifest['model']}  窗口={start}-{start+10:.1f}s  {board}")
