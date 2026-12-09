#!/usr/bin/env python3
"""KF92463330 G1：把参考切片的背景换成 <Picture 1> 的静态场景。

病根（v001 / v005 两次同位置翻车）：参考切片 4.9 s 从头到尾是那扇木框玻璃门，
最后一格正好是「她侧身站在门前、手垂在身侧」——即抬手够门把的前一帧。
模型续写这段动力学时只能把门放回来，提示词写了 5 处否定也压不住。
v001 与 v005 均在第 7.0 s 翻，说明这是画面证据强于文字，不是措辞问题。

做法：逐帧 mediapipe pose 取 33 点凸包 → 只留人物 → 贴到 scene_front.jpg 上。
清理后的切片 = 「她站在白墙前做同样的动作」，模型照抄它正好抄出目标场景，
门从输入里彻底消失，不再需要靠提示词去压制。

用法： ./.venv/Scripts/python.exe _mk_kf9246_refclean.py [--probe N]
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
POSE_MODEL = "F:/jp_tmp_frames/models/pose_landmarker_lite.task"
SKU = "KF92463330"
PACK = ROOT / "04_历史版本" / SKU / "minimax-G1-v006-20261116"
REF = ROOT / "04_历史版本" / SKU / "minimax-G1-v005-20261116" / "reference_video_3.00-7.90s.mp4"
WORK = ROOT / "_kf9246_clean"

# 每帧只喂这几类点；visibility 低于阈值直接丢弃
VIS = 0.35
PAD_TOP = 0.13   # 头顶（pose 没有头顶点，用双耳中点往上抬）
PAD_FOOT = 0.05  # 鞋底
ERODE = 7        # 收缩：seg 掩码比真实轮廓大 2-4 px，不收缩会带出一圈木色脏边
FEATHER = 3      # 羽化


def build_mask(h: int, w: int, seg) -> np.ndarray | None:
    """用 pose landmarker 的人体分割掩码，不用 33 点凸包。

    凸包是凸的，头顶-双手-双脚拉出来的大三角形会把身后的门整片包进来，
    第一版就是这样在人物右侧留了一块木色刀形残留。
    """
    if seg is None:
        return None
    s = np.asarray(seg, dtype=np.float32)
    if s.ndim == 3:
        s = s[:, :, 0]
    if s.shape != (h, w):
        s = cv2.resize(s, (w, h), interpolation=cv2.INTER_LINEAR)
    a = np.clip((s - 0.12) / 0.72, 0.0, 1.0)          # 软边
    mask = np.where(a > 0.55, 255, 0).astype(np.uint8)  # 先硬切
    mask = cv2.erode(mask, np.ones((ERODE, ERODE), np.uint8))
    mask = cv2.GaussianBlur(mask, (FEATHER * 2 + 1, FEATHER * 2 + 1), 0)
    if mask.max() < 40:
        return None
    return mask


def make_background(h: int, w: int, floor_src: np.ndarray) -> np.ndarray:
    """白墙 + 真地砖的程序化底板。

    不能直接拿 scene_front.jpg 当底板——那图里本来就站着模特，合成后会出现
    「人叠人」的重影。所以墙面用采样色重建（Picture 1 左下角墙 (202,199,205)），
    地面从 Picture 1 底部无人区域裁一块真地砖拉伸铺满。
    """
    wall = np.array([203.0, 200.0, 205.0], dtype=np.float32)
    grad = np.linspace(1.015, 0.955, h, dtype=np.float32)[:, None, None]
    bg = np.broadcast_to(wall[None, None, :] * grad, (h, w, 3)).copy()
    bg += np.random.normal(0.0, 1.8, (h, w, 3)).astype(np.float32)
    fy = int(0.82 * h)
    fp = cv2.resize(floor_src, (w, h - fy), interpolation=cv2.INTER_LINEAR)
    blur = int(0.012 * h) | 1
    bg[fy:] = cv2.GaussianBlur(fp, (blur, blur), 0).astype(np.float32)
    # 墙地交界抹一条软过渡，避免硬接缝被模型学成"台阶线"
    band = int(0.02 * h)
    for i in range(band):
        a = i / band
        bg[fy - band // 2 + i] = bg[fy - band // 2 + i] * (1 - a * 0.55) + bg[fy + 1] * (a * 0.55)
    return np.clip(bg, 0, 255).astype(np.uint8)


def add_ground_shadow(bg: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """脚下补一团软阴影，否则抠出来的人像浮在地砖上。"""
    h, w = mask.shape
    ys, xs = np.nonzero(mask > 128)
    if len(xs) == 0:
        return bg
    cx, cy = float(xs.mean()), float(ys.max())
    ax, ay = 0.16 * w, 0.022 * h
    sh = np.zeros((h, w), np.uint8)
    cv2.ellipse(sh, (int(cx), int(min(cy, h - 4))), (int(ax), int(ay)), 0, 0, 360, 255, -1)
    sh = cv2.GaussianBlur(sh, (0, 0), 0.02 * w)
    a = (sh.astype(np.float32) / 255.0 * 0.30)[:, :, None]
    dark = np.array([96.0, 94.0, 99.0], dtype=np.float32)
    return (bg.astype(np.float32) * (1 - a) + dark * a).astype(np.uint8)


def main() -> int:
    probe = None
    if "--probe" in sys.argv:
        probe = int(sys.argv[sys.argv.index("--probe") + 1])

    frames = sorted((WORK / "frames").glob("f_*.jpg"))
    if not frames:
        raise SystemExit("先拆帧到 _kf9246_clean/frames")
    scene = Image.open(PACK / "scene_front.jpg").convert("RGB")
    sw, sh = scene.size
    floor_src = np.array(scene.crop((int(0.02 * sw), int(0.88 * sh),
                                     int(0.30 * sw), int(0.99 * sh))))[:, :, ::-1].copy()
    bg_np = make_background(960, 720, floor_src)  # BGR

    base = mp_python.BaseOptions(model_asset_path=POSE_MODEL)
    opts = vision.PoseLandmarkerOptions(
        base_options=base, running_mode=vision.RunningMode.IMAGE,
        num_poses=1, min_pose_detection_confidence=0.25,
        min_pose_presence_confidence=0.25, min_tracking_confidence=0.25,
        output_segmentation_masks=True)
    det = vision.PoseLandmarker.create_from_options(opts)

    out_dir = WORK / ("probe" if probe else "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    last_mask = None
    kept = 0
    for i, fp in enumerate(frames):
        if probe and i >= probe:
            break
        bgr = np.array(Image.open(fp).convert("RGB"))[:, :, ::-1].copy()
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        mask = None
        if res.segmentation_masks:
            mask = build_mask(h, w, res.segmentation_masks[0].numpy_view())
        if mask is None:
            mask = last_mask if last_mask is not None else np.full((h, w), 255, np.uint8)
        else:
            kept += 1
        last_mask = mask
        m = (mask.astype(np.float32) / 255.0)[:, :, None]
        bg2 = add_ground_shadow(bg_np.copy(), mask)
        comp = (bgr.astype(np.float32) * m + bg2.astype(np.float32) * (1 - m)).astype(np.uint8)
        Image.fromarray(comp[:, :, ::-1]).save(out_dir / fp.name, quality=95)
    print(f"处理 {min(len(frames), probe or len(frames))} 帧，pose 命中 {kept} 帧 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
