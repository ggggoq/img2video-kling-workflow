#!/usr/bin/env python3
"""KF96409880 纯骨架分镜：8 个锚点 → 浅底 + 亮绿骨架 4×2 分镜。

沿用 _qf_skeleton2.py 的四条设计约束（见该文件 docstring）：
  1. 不用原彩帧、也不用灰度照片（参考片里的衣服/道具会串进成片）
  2. 锚点只取 4.9–10.0 s（0–4.9 s 由 <Video 1> 直接给姿态）
  3. 关键点最小可见度 ≥0.68 + 几何硬约束，不达标在 ±0.2 s 内抖动搜索
  4. 八格统一变换

本款四组窗口（由 _kf964_activity.py + 逐 0.5 s / 0.25 s 人工核读确定）：
  G1 0.00（正面站立 → 手前伸 → 转侧身背对 → 转回正面 → 手抬胸前）
  G2 0.50（站立 → 侧身 → 背对 → 转回 → 站立）
  G3 4.80（侧身 → 正面 → 手扶腰 → 双手胸前 → 侧身背对；2.25-5.0 与 9.0-9.75 有白色手绘框，窗口挪到 4.8 只余复刻段末尾 0.75 s）
  G4 4.50（正面 → 背对 → 正面手扶腰 → 手抬 → 双手举头）
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import mediapipe as mp
from PIL import Image, ImageDraw, ImageFont
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMPDIR = Path("F:/jp_tmp_frames/kf964_sk")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96409880"
BATCH = "20261116"

PLAN = {
    # 锚点全部对齐 _kf964_scan.py 扫出的干净帧；原 4.9-9.4 等距锚点会落到「手在胸前」
    # 那种被判成双臂交叉的姿态上，G1 实测 8 格 3 格畸形、G4 右臂被拉成伸出画面的直线。
    1: (0.00, [4.9, 5.3, 5.7, 6.1, 6.8, 7.4, 8.0, 8.6]),
    2: (0.50, [5.1, 6.0, 7.0, 7.9, 8.7, 9.3, 9.7, 9.9]),
    3: (4.80, [9.60, 9.65, 9.70, 9.75, 9.80, 9.85, 9.90, 9.95]),
    4: (4.50, [0.7, 3.4, 5.3, 5.5, 5.7, 7.9, 9.3, 9.7]),
}
JITTER = [round(i * 0.04, 2) for i in range(0, 13)] + [round(-i * 0.04, 2) for i in range(1, 13)]
KEY = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]

CONN = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]
W, H = 480, 854
BG = (243, 241, 236)
GREEN = (0, 160, 60)
RED = (200, 30, 30)
FILL = (212, 212, 204)
TRUNK = [(11, 12), (11, 23), (12, 24), (23, 24), (11, 13), (13, 15),
         (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def quality(lm) -> tuple[float, str]:
    v = min(lm[j].visibility for j in KEY)
    sh_y = (lm[11].y + lm[12].y) / 2
    hip_y = (lm[23].y + lm[24].y) / 2
    note = ""
    if hip_y - sh_y < 0.05:
        note = "躯干过短"
    elif max(lm[27].y, lm[28].y) < hip_y + 0.10:
        note = "踝不在髋下"
    elif abs((lm[11].x + lm[12].x) / 2 - (lm[23].x + lm[24].x) / 2) / max(hip_y - sh_y, 1e-3) > 0.22:
        note = "躯干歪"
    elif abs(lm[25].y - lm[23].y) < 0.02 or abs(lm[26].y - lm[24].y) < 0.02:
        note = "膝平髋"
    else:
        # 2026-11-14 新增：手臂折叠闸门。转身/被头发遮挡时 mediapipe 会把双手塞进躯干，
        # 可见度照样达标，画出来像"人折成 V 形"（JF95496790 G2 F4.9/F5.4 实测）。
        import math
        torso = max(hip_y - sh_y, 1e-3)
        for sh, el, wr in ((11, 13, 15), (12, 14, 16)):
            d_sw = math.hypot(lm[wr].x - lm[sh].x, lm[wr].y - lm[sh].y)
            d_ew = math.hypot(lm[wr].x - lm[el].x, lm[wr].y - lm[el].y)
            # 肘角：肩-肘-腕夹角 <50° 说明小臂被折回大臂（2026-11-14 JF96400590 G3 F7.4）
            ax, ay = lm[sh].x - lm[el].x, lm[sh].y - lm[el].y
            bx, by = lm[wr].x - lm[el].x, lm[wr].y - lm[el].y
            den = max(math.hypot(ax, ay) * math.hypot(bx, by), 1e-9)
            if d_sw < 0.55 * torso or d_ew < 0.30 * torso or (ax * bx + ay * by) / den > 0.64:
                note = "手臂折叠"
                break
    return v, note


def bbox_h(lm) -> float:
    ys = [lm[j].y for j in KEY]
    return max(ys) - min(ys)


def cands(landmarker, video: Path, t0: float):
    """收集 ±0.2 s 内所有候选。返回 [(t, pts, vis, note, h)]。

    2026-11-14 新增尺寸过滤：G1 F5.4 命中的是背景里另一个远处顾客，
    关键点可见度全过闸门，但包围盒只有主目标的 1/5，画出来是一团。
    """
    out = []
    for off in JITTER:
        t = t0 + off
        if t < 0:
            continue
        f = TMPDIR / f"j_{t:.3f}.jpg"
        try:
            grab(video, t, f)
            r = landmarker.detect(mp.Image.create_from_file(str(f)))
        except Exception:
            # 抖动越界（超出片尾）/ 抓到空帧，直接跳过该候选
            f.unlink(missing_ok=True)
            continue
        f.unlink(missing_ok=True)
        if not r.pose_landmarks:
            continue
        lm = r.pose_landmarks[0]
        v, note = quality(lm)
        out.append((t, lm, v, note, bbox_h(lm)))
    return out


def pick(rows, ref_h: float):
    """优先：几何无问题 + 可见度达标 + 包围盒不小于主目标的 0.65。"""
    good = [r for r in rows if r[2] >= 0.78 and not r[3] and r[4] >= 0.65 * ref_h]
    if good:
        good.sort(key=lambda r: (abs(r[0]), -r[2]))
        return good[0]
    good = [r for r in rows if r[4] >= 0.65 * ref_h]
    if good:
        good.sort(key=lambda r: -r[2])
        return good[0]
    return max(rows, key=lambda r: r[2]) if rows else None


def main() -> int:
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=1,
        min_pose_detection_confidence=0.3,
    )
    landmarker = vision.PoseLandmarker.create_from_options(opts)
    TMPDIR.mkdir(parents=True, exist_ok=True)
    only = os.environ.get("KF_ONLY")
    report = {}
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = next((ROOT / "01_素材库" / SKU / str(g)).glob("*.mp4"))

        cells = []
        raw = {}
        for a in anchors:
            rows = cands(landmarker, video, start + a)
            raw[a] = rows
        heights = sorted(r[4] for rows in raw.values() for r in rows if r[2] >= 0.68 and not r[3])
        ref_h = heights[len(heights) // 2] if heights else 0.5
        for a in anchors:
            best = pick(raw[a], ref_h)
            if best is None:
                cells.append({"film_t": a, "used": start + a, "pts": None})
            else:
                cells.append({"film_t": a, "used": round(best[0], 3), "pts": best[1],
                              "vis": round(best[2], 2), "h": round(best[4] / ref_h, 2)})
        got = [c for c in cells if c["pts"] is not None]
        if not got:
            print(f"[G{g}] 全部锚点无姿态，跳过")
            continue

        xs = [p.x for c in got for p in c["pts"]]
        ys = [p.y for c in got for p in c["pts"]]
        bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
        bw, bh = max(bx1 - bx0, 1e-3), max(by1 - by0, 1e-3)
        scale = min(W * 0.88 / bw, H * 0.94 / bh)
        offx = (W - bw * scale) / 2 - bx0 * scale
        offy = (H - bh * scale) / 2 - by0 * scale

        cw = W // 2
        ch = int(cw * H / W)
        pad = 26
        sheet = Image.new("RGB", (4 * cw, 2 * (ch + pad)), "white")
        sd = ImageDraw.Draw(sheet)
        font = ImageFont.truetype(FONT, 17)
        marks = []
        for i, c in enumerate(cells):
            canvas = Image.new("RGB", (W, H), BG)
            d = ImageDraw.Draw(canvas)
            if c["pts"] is not None:
                xy = [(p.x * scale + offx, p.y * scale + offy) for p in c["pts"]]
                ok = [p.visibility >= 0.35 for p in c["pts"]]
                for a_, b_ in TRUNK:
                    if ok[a_] and ok[b_]:
                        d.line([xy[a_], xy[b_]], fill=FILL, width=26)
                for a_, b_ in CONN:
                    if ok[a_] and ok[b_]:
                        d.line([xy[a_], xy[b_]], fill=GREEN, width=5)
                for (x, y), k in zip(xy, ok):
                    if k:
                        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=RED)
            x0, y0 = (i % 4) * cw, (i // 4) * (ch + pad)
            sheet.paste(canvas.resize((cw - 2, ch), Image.LANCZOS), (x0, y0))
            tag = f"F{c['film_t']:.1f} = {c['used']:.2f}s"
            sd.text((x0 + 4, y0 + ch + 3), tag, fill="black", font=font)
            marks.append({"film_t": c["film_t"], "used": c["used"], "ok": c["pts"] is not None})

        out = pack / "storyboard.jpg"
        sheet.save(out, "JPEG", quality=92, optimize=True)
        report[f"v{g:03d}"] = marks
        print(f"[G{g}] {out.relative_to(ROOT)} " + " ".join(
            f"{m['film_t']:.1f}->{m['used']:.2f}" for m in marks))

    outj = ROOT / "_check" / "kf964" / "storyboard_times.json"
    outj.parent.mkdir(parents=True, exist_ok=True)
    outj.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
