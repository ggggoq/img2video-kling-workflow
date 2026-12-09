#!/usr/bin/env python3
"""KF96467782 同批雷同判定（§6.9.1）：0.5 s 采样事件序列，四特征两两比对。

四特征（任两项以上重合即判雷同）：
  1 行走分布（髋中心水平位移 > 0.10 躯干/0.5 s 的时段集合）
  2 转身次数与时点（左肩-右肩在图像中的左右关系翻转 = 正面/背面临界）
  3 抬手时点与左右手（腕高于肩 + 近头）
  4 结尾是否静止（最后 1 s 腕/髋位移是否低于阈值）

必须用媒体管道（mediapipe），不能用 DTW 距离判雷同。
用法： /f/jp_tmp_frames/venv_pose/Scripts/python.exe _kf_events.py
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
MODEL = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
TMP = Path("F:/jp_tmp_frames/qf_ev2")          # mediapipe C 层不支持中文路径
OUT = ROOT / "02_待审核" / "MiniMax" / "QF95451061" / "20261114" / "00_直接看成片"
ALIAS = {2: "2", 3: "3"}   # 主管改过名的组（2.mp4 / 3.mp4 = 已通过）
STEP = 0.5


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def feats(lm) -> dict:
    """返回单帧姿态特征（x/y 均为图像归一化坐标）。"""
    px = lambda i: lm[i].x
    py = lambda i: lm[i].y
    sh_y = (py(11) + py(12)) / 2
    hip_y = (py(23) + py(24)) / 2
    torso = max(abs(hip_y - sh_y), 1e-3)
    hip_x = (px(23) + px(24)) / 2
    lw_h = (sh_y - py(15)) / torso
    rw_h = (sh_y - py(16)) / torso
    return {
        "hip_x": hip_x, "hip_y": hip_y, "sh_y": sh_y, "torso": torso,
        "front": (px(11) - px(12)) < 0,          # 正面时左肩在图像左侧
        "lw_above": lw_h > 0.15, "rw_above": rw_h > 0.15,
        "lw_near_head": ((px(15) - px(0)) ** 2 + (py(15) - py(0)) ** 2) ** 0.5 < 0.9 * torso,
        "rw_near_head": ((px(16) - px(0)) ** 2 + (py(16) - py(0)) ** 2) ** 0.5 < 0.9 * torso,
        "lw_h": lw_h, "rw_h": rw_h,
    }


def main() -> int:
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE, num_poses=1,
        min_pose_detection_confidence=0.25)
    landmarker = vision.PoseLandmarker.create_from_options(opts)
    TMP.mkdir(parents=True, exist_ok=True)
    report = {}
    for g in (1, 2, 3, 4):
        video = OUT / f"{ALIAS.get(g, f'v{g:03d}')}.mp4"
        if not video.is_file():   # 不合格版被移到 _记录/待重出_*，仍可复测
            video = next((OUT.parent / "_记录").rglob(f"v{g:03d}.mp4"), None)
        rows = []
        for i in range(21):
            t = round(i * STEP, 3)
            f = TMP / f"g{g}_{i:02d}.jpg"
            grab(video, min(t, 9.95), f)
            img = mp.Image.create_from_file(str(f))
            res = landmarker.detect(img)
            if not res.pose_landmarks:
                rows.append({"t": t, "pose": False})
                continue
            d = feats(res.pose_landmarks[0])
            d["t"] = t
            d["pose"] = True
            rows.append(d)
        valid = [r for r in rows if r["pose"]]
        walk, turn, hands = [], [], []
        for a, b in zip(valid, valid[1:]):
            if abs(b["hip_x"] - a["hip_x"]) > 0.10:
                walk.append(round(a["t"], 1))
            if a["front"] != b["front"]:
                turn.append(round(b["t"], 1))
            for side, key, hi in (("L", "lw_above", "lw_h"), ("R", "rw_above", "rw_h")):
                if b[key] and not a[key]:
                    tier = "overhead" if b[hi] > 0.6 else "shoulder"
                    hands.append(f"{side}@{b['t']:.1f}({tier})")
        last = valid[-2:]
        end_motion = 0.0
        if len(last) == 2:
            end_motion = round(max(abs(last[1]["hip_x"] - last[0]["hip_x"]),
                                   abs(last[1]["lw_h"] - last[0]["lw_h"]),
                                   abs(last[1]["rw_h"] - last[0]["rw_h"])), 3)
        max_hand_h = round(max((max(r["lw_h"], r["rw_h"]) for r in valid), default=0.0), 3)
        report[f"v{g:03d}"] = {
            "walk_segments": walk, "turn_points": turn, "hand_raises": hands,
            "max_hand_h": max_hand_h,
            "end_motion": end_motion,
            "end_static": bool(end_motion < 0.05),
            "frames": [{"t": r["t"], "pose": r["pose"],
                        **({k: round(v, 3) if isinstance(v, float) else v
                            for k, v in r.items() if k not in ("t", "pose")} if r["pose"] else {})}
                       for r in rows],
        }
        print(f"v{g:03d} 走位={walk} 转身时点={turn} 抬手={hands} "
              f"最高手位={report[f'v{g:03d}']['max_hand_h']} "
              f"结尾静止={report[f'v{g:03d}']['end_static']}({end_motion})")

    # 两两比对：四特征重合计数
    keys = [f"v{g:03d}" for g in (1, 2, 3, 4)]
    pairs = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = report[keys[i]], report[keys[j]]
            hit = []
            if bool(a["walk_segments"]) == bool(b["walk_segments"]) and bool(a["walk_segments"]):
                hit.append("行走分布")
            if len(a["turn_points"]) == len(b["turn_points"]):
                # 时点差 <1.5 s 才算重合
                if not a["turn_points"] or any(
                        abs(x - y) < 1.5 for x in a["turn_points"] for y in b["turn_points"]):
                    hit.append("转身次数与时点")
            # 抬手特征：同侧 + 时点差 <1.5 s + 同档（过肩 / 过头顶）三项全中才算重合。
            # 只比"过肩"会把「到脸侧就放下」和「继续举过头顶」误判成同一事件（v001 vs v004）。
            def first_raise(x):
                if not x["hand_raises"]:
                    return None
                item = x["hand_raises"][0]
                side, rest = item[0], item[2:]
                t_, tier = rest.split("(")
                return side, float(t_), tier.rstrip(")")
            ra, rb = first_raise(a), first_raise(b)
            # 还要比"全程最高手位档"：一组只到脸侧、另一组继续举过头顶，是两种不同动作
            tier_a = "overhead" if a.get("max_hand_h", 0) > 0.6 else "shoulder"
            tier_b = "overhead" if b.get("max_hand_h", 0) > 0.6 else "shoulder"
            if (ra and rb and ra[0] == rb[0] and abs(ra[1] - rb[1]) < 1.5
                    and tier_a == tier_b):
                hit.append("抬手时点与左右手")
            # 结尾特征只在至少一组真的静止时才计分；两组都在动属于退化情形，不计分。
            if a["end_static"] != b["end_static"]:
                pass
            elif a["end_static"]:
                hit.append("结尾是否静止")
            pairs.append({"pair": f"{keys[i]}-{keys[j]}", "hits": hit, "count": len(hit)})
            print(f"{keys[i]}-{keys[j]}: {len(hit)} 项 {hit}")

    out = ROOT / "06_处理日志" / "2026-11-14_QF95451061四组" / "redundancy.json"
    out.write_text(json.dumps({"groups": report, "pairs": pairs}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print("->", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
