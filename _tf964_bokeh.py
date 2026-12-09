#!/usr/bin/env python3
"""TF96450992 G2 场景图做浅景深：人物清晰、背景整体柔焦。

v002 实测：左侧那只巨型圣诞老人玩偶被模型逐帧重画，第 3 格起压成一条扭曲红条。
道具太具体、占比太大，长镜头里保持不住。把整张背景做柔焦后，模型只需画一片
柔和的红绿色块，不会再去还原胡子、眼睛、靴子这些细节。
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageFilter

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = __import__("pathlib").Path(__file__).resolve().parent
SRC = ROOT / "01_素材库" / "TF96450992" / "2" / "TF96450992-场景参考-01.jpg"
OUT = ROOT / "04_历史版本" / "TF96450992" / "minimax-G3-v003-20261116"
MODEL = "F:/jp_tmp_frames/models/pose_landmarker_lite.task"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    im = Image.open(SRC).convert("RGB")
    w, h = im.size
    small = np.array(im.resize((1024, round(h * 1024 / w)), Image.LANCZOS))

    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=MODEL),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.3, output_segmentation_masks=True)
    det = vision.PoseLandmarker.create_from_options(opts)
    res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=small))
    if not res.segmentation_masks:
        raise SystemExit("未检到人体")
    seg = res.segmentation_masks[0].numpy_view()[:, :, 0]
    if seg.shape != small.shape[:2]:
        seg = cv2.resize(seg, (small.shape[1], small.shape[0]))

    mask = np.where(seg > 0.5, 255, 0).astype(np.uint8)
    # 膨胀不能大：一膨胀就把圣诞老人的红白块圈进前景，背景虚化里会留下人形残影
    mask = cv2.GaussianBlur(mask, (9, 9), 0)
    m3 = (mask.astype(np.float32) / 255.0)[:, :, None]

    sharp = small.astype(np.float32)
    soft = np.array(Image.fromarray(small).filter(ImageFilter.GaussianBlur(38)), dtype=np.float32)
    soft = soft * 0.86 + 255 * 0.14          # 提亮一点，模拟大光圈下的过曝背景
    comp = (sharp * m3 + soft * (1 - m3)).astype(np.uint8)

    out = Image.fromarray(comp)
    out = out.resize((1024, round(1024 * h / w)), Image.LANCZOS)
    p = OUT / "scene_front.jpg"
    out.save(p, "JPEG", quality=92, optimize=True)
    print("->", p.relative_to(ROOT), out.size, f"{p.stat().st_size/1024:.0f}KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
