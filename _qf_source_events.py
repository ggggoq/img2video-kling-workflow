#!/usr/bin/env python3
"""QF95451061 源片事件表 + 窗口区分度预判（$0，出片之前做）。

为什么要先算：§6.9.1 的四个特征（行走分布 / 转身次数与时点 / 抬手时点与左右手 /
结尾是否静止）在**选窗口**阶段就能算。等出片后才发现两组结构撞了，就是两组各
白花 $0.373334 重出。这里先把候选窗口的事件序列打出来，按 C(4,2) 比一遍再定窗口。

口径（严格按 §6.9.1）：
  shw    = |x11 - x12| / |hip_y - sh_y|     肩宽 / 躯干
         >0.9 正 / 0.5–0.9 3/4 侧 / 0.25–0.5 侧 / <0.25 背
  facing = x11 > x12 → 正面（人物左肩在图像右侧）
  行走    = 髋中心 x 相邻档位移 > 0.10
  转身    = facing 翻转（仅在前/背都够正、shw>0.4 的档之间计）
  抬手    = 腕高于肩 0.15 躯干，且连续 ≥2 档（≥0.5 s）、起点 ≥1.0 s
  近头    = 腕到鼻尖 < 0.9 躯干，分左右

用法：
  /f/jp_tmp_frames/venv_pose/Scripts/python.exe _qf_source_events.py
  /f/jp_tmp_frames/venv_pose/Scripts/python.exe _qf_source_events.py --scan 1 0 1.5 3
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMP = Path("F:/jp_tmp_frames/qf_ev")          # mediapipe C 层不支持中文路径
SKU = "QF95451061"
STEP = 0.5

WINDOWS = {1: 0.0, 2: 1.5, 3: 5.0, 4: 4.5}


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def feats(lm) -> dict:
    px = lambda i: lm[i].x
    py = lambda i: lm[i].y
    sh_y = (py(11) + py(12)) / 2
    hip_y = (py(23) + py(24)) / 2
    torso = max(abs(hip_y - sh_y), 1e-3)
    shw = abs(px(11) - px(12)) / torso
    lw_h = (sh_y - py(15)) / torso
    rw_h = (sh_y - py(16)) / torso
    nose = (px(0), py(0))
    return {
        "hip_x": (px(23) + px(24)) / 2, "shw": shw, "torso": torso,
        "front": px(11) > px(12),
        "lw_h": lw_h, "rw_h": rw_h,
        "lw_near": ((px(15) - nose[0]) ** 2 + (py(15) - nose[1]) ** 2) ** 0.5 < 0.9 * torso,
        "rw_near": ((px(16) - nose[0]) ** 2 + (py(16) - nose[1]) ** 2) ** 0.5 < 0.9 * torso,
        "lw_out": abs(px(15) - (px(23) + px(24)) / 2) / torso,   # 手腕离髋中心水平距离
        "rw_out": abs(px(16) - (px(23) + px(24)) / 2) / torso,
    }


def tier(shw: float) -> str:
    if shw > 0.9:
        return "正"
    if shw > 0.5:
        return "3/4"
    if shw > 0.25:
        return "侧"
    return "背"


def analyse(landmarker, video: Path, start: float) -> dict:
    rows = []
    for i in range(21):
        t = round(i * STEP, 3)
        f = TMP / f"g{video.parent.name}_s{start:.1f}_{i:02d}.jpg"
        grab(video, min(start + t, 14.95), f)
        res = landmarker.detect(mp.Image.create_from_file(str(f)))
        f.unlink(missing_ok=True)
        if not res.pose_landmarks:
            rows.append({"t": t, "pose": False})
            continue
        d = feats(res.pose_landmarks[0])
        d["t"] = t
        d["pose"] = True
        rows.append(d)
    valid = [r for r in rows if r["pose"]]

    walk, turn = [], []
    for a, b in zip(valid, valid[1:]):
        if abs(b["hip_x"] - a["hip_x"]) > 0.10:
            walk.append(round(a["t"], 1))
        if a["shw"] > 0.40 and b["shw"] > 0.40 and a["front"] != b["front"]:
            turn.append(round(b["t"], 1))

    # 抬手：连续 ≥2 档腕高于肩 0.15，起点 ≥1.0 s
    hands = []
    for side, key in (("L", "lw_h"), ("R", "rw_h")):
        flag = [r[key] > 0.15 for r in valid]
        i = 0
        while i < len(flag):
            if flag[i]:
                j = i
                while j + 1 < len(flag) and flag[j + 1]:
                    j += 1
                if j - i + 1 >= 2 and valid[i]["t"] >= 1.0:
                    peak = max(valid[k][key] for k in range(i, j + 1))
                    hands.append({"side": side, "start": round(valid[i]["t"], 1),
                                  "end": round(valid[j]["t"], 1),
                                  "peak": round(peak, 2),
                                  "tier": "overhead" if peak > 0.6 else "shoulder"})
                i = j + 1
            else:
                i += 1

    last = valid[-2:]
    end_motion = 0.0
    if len(last) == 2:
        end_motion = round(max(abs(last[1]["hip_x"] - last[0]["hip_x"]),
                               abs(last[1]["lw_h"] - last[0]["lw_h"]),
                               abs(last[1]["rw_h"] - last[0]["rw_h"])), 3)
    return {
        "window": start, "coverage": f"{len(valid)}/21",
        "walk_segments": walk, "turn_points": turn, "hand_raises": hands,
        "max_hand_h": round(max((max(r["lw_h"], r["rw_h"]) for r in valid), default=0.0), 2),
        "end_motion": end_motion, "end_static": bool(end_motion < 0.05),
        "frames": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}
                   for r in rows],
    }


def compare(a: dict, b: dict) -> list[str]:
    hit = []
    if bool(a["walk_segments"]) and bool(b["walk_segments"]):
        hit.append("行走分布")
    if len(a["turn_points"]) == len(b["turn_points"]):
        if not a["turn_points"] or any(abs(x - y) < 1.5 for x in a["turn_points"] for y in b["turn_points"]):
            hit.append("转身次数与时点")
    ra = a["hand_raises"][0] if a["hand_raises"] else None
    rb = b["hand_raises"][0] if b["hand_raises"] else None
    if (ra and rb and ra["side"] == rb["side"] and abs(ra["start"] - rb["start"]) < 1.5
            and ra["tier"] == rb["tier"]):
        hit.append("抬手时点与左右手")
    if a["end_static"] == b["end_static"] and a["end_static"]:
        hit.append("结尾是否静止")
    return hit


def show(g: int, r: dict) -> None:
    print(f"v{g:03d} @{r['window']:.1f}  覆盖 {r['coverage']}  走={r['walk_segments']}  "
          f"转={r['turn_points']}  抬手={[(x['side'], x['start'], x['end'], x['tier']) for x in r['hand_raises']]}  "
          f"最高手={r['max_hand_h']}  尾静={r['end_static']}({r['end_motion']})")
    cells = []
    for f in r["frames"]:
        if not f["pose"]:
            cells.append(f"{f['t']:.1f}:--")
            continue
        cells.append(f"{f['t']:.1f}:{tier(f['shw'])}{'F' if f['front'] else 'B'}"
                     f" L{f['lw_h']:+.2f}{'n' if f['lw_near'] else ''}"
                     f" R{f['rw_h']:+.2f}{'n' if f['rw_near'] else ''}")
    for i in range(0, len(cells), 4):
        print("   " + " | ".join(cells[i:i + 4]))


def main() -> int:
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.25)
    landmarker = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)

    argv = sys.argv[1:]
    if "--scan" in argv:
        i = argv.index("--scan")
        g = int(argv[i + 1])
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
        for s in [float(x) for x in argv[i + 2:]]:
            show(g, analyse(landmarker, video, s))
        return 0

    report = {}
    for g, s in WINDOWS.items():
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
        report[f"v{g:03d}"] = analyse(landmarker, video, s)
        show(g, report[f"v{g:03d}"])
        print()
    keys = sorted(report)
    pairs = []
    print("=== C(4,2) 预判 ===")
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            hit = compare(report[keys[i]], report[keys[j]])
            pairs.append({"pair": f"{keys[i]}-{keys[j]}", "hits": hit, "count": len(hit)})
            print(f"{keys[i]}-{keys[j]}: {len(hit)} 项 {hit}")
    out = ROOT / "_check" / "qf" / "source_events.json"
    out.write_text(json.dumps({"groups": report, "pairs": pairs}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print("->", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
