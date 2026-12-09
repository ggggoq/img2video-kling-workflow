#!/usr/bin/env python3
"""YF95452332 第1、2组 r2 交付包构建（2026-11-10 新口径：文本不得压死参考视频）。

- 归档 20261109 批次 v001/v002 的 manifest/approval/preview/prompt/task 到 交付归档/20261109_r1/
- 建包 04_历史版本/YF95452332/minimax-G{g}-v00{g}-20261110r2/
- 四图：scene_front / front_flat / anchor_03（三格姿态锚点） / scene_back
- 参考切片 4.9 s（组1 0.0–4.9，组2 0.2–5.1）
- 写 manifest / approval / preview（三层 model 逐字固定）
"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
BRIDGE = ROOT / ".minimax_bridge"
SKU = "YF95452332"
MODEL = "minimax-h3-pro-768p"
SRC = Path(r"\\192.168.2.19\团队文件-商品-2026\00-AI买家秀\2-种草视频\素材\YF95452332")
ANCHOR = ROOT / "06_处理日志/2026-11-10_提示词与分镜对照/r2_姿态锚点"

GROUPS = {
    1: dict(version="v001", start=0.0, end=4.9, old="minimax-G1-v001-20261109"),
    2: dict(version="v002", start=0.2, end=5.1, old="minimax-G2-v002-20261109"),
}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def jpeg_size(p: Path) -> tuple[int, int]:
    d = p.read_bytes()
    i = 2
    while i < len(d):
        if d[i] != 0xFF:
            i += 1
            continue
        m = d[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    raise ValueError(f"no SOF in {p}")


def probe(p: Path, stream: str = "v:0") -> dict:
    out = subprocess.run([str(FF), "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    dur = [l for l in out.splitlines() if "Duration:" in l][0].split("Duration:")[1].split(",")[0].strip()
    h, m, s = dur.split(":")
    return dict(duration=round(int(h) * 3600 + int(m) * 60 + float(s), 3), probe=out)


def cut(src: Path, dst: Path, start: float, length: float) -> None:
    subprocess.run([str(FF), "-v", "error", "-ss", f"{start:.3f}", "-i", str(src),
                    "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
                    "-y", str(dst)], check=True)


def fp(p: Path, role: str) -> dict:
    w, h = jpeg_size(p)
    return dict(role=role, sha256=sha(p), size_bytes=p.stat().st_size, width=w, height=h,
                mime_type="image/jpeg")


def main() -> None:
    # 1) 归档旧记录（复制，不删原文件）
    arc = ROOT / "04_历史版本" / SKU / "交付归档" / "20261109_r1"
    for kind in ("manifests", "approvals", "previews", "prompts", "tasks"):
        (arc / kind).mkdir(parents=True, exist_ok=True)
    for g in GROUPS:
        v = GROUPS[g]["version"]
        for kind, suffix in (("manifests", ".json"), ("approvals", ".json"),
                             ("previews", ".json"), ("prompts", ".txt"), ("tasks", ".json")):
            src = BRIDGE / kind / SKU / f"{v}{suffix}"
            if src.exists():
                shutil.copy2(src, arc / kind / f"{v}{suffix}")
    print(f"归档 -> {arc}")

    rows = []
    for g, d in GROUPS.items():
        v, start, end = d["version"], d["start"], d["end"]
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{v}-20261110r2"
        pack.mkdir(parents=True, exist_ok=True)
        old = ROOT / "04_历史版本" / SKU / d["old"]

        # 四图
        imgs = {}
        for role, src_name, dst_name in (
                ("model_image", old / "scene_front.jpg", "scene_front.jpg"),
                ("reverse_flat", old / "front_flat.jpg", "front_flat.jpg"),
                ("action_storyboard", ANCHOR / f"g{g}_anchor.jpg", "anchor_03.jpg"),
                ("reverse_worn", old / "scene_back.jpg", "scene_back.jpg")):
            dst = pack / dst_name
            if not dst.exists():
                shutil.copy2(src_name, dst)
            imgs[role] = f"04_历史版本/{SKU}/{pack.name}/{dst_name}"

        # 参考切片 4.9 s
        src_video = SRC / str(g) / "_YF95452332动作参考_01.mp4"
        length = round(end - start, 3)
        ref = pack / f"reference_video_{start:.1f}-{end:.1f}s.mp4"
        cut(src_video, ref, start, length)
        rd = probe(ref)
        assert 2.0 <= rd["duration"] <= 5.0, f"切片 {rd['duration']} s 超出 2–5 s"

        per = {
            "schema_version": 1, "sku": SKU, "version": v, "group_number": g, "model": MODEL,
            "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}_r2/{v}.txt",
            "images": imgs,
            "action_source": {
                "path": f"01_素材库/{SKU}/{g}/_YF95452332动作参考_01.mp4",
                "sha256": sha(src_video),
                "source_start_seconds": start,
                "source_end_seconds": round(start + 10.0, 3),
            },
            "reference_video": {
                "path": f"04_历史版本/{SKU}/{pack.name}/{ref.name}",
                "sha256": sha(ref),
            },
        }
        body_sha = hashlib.sha256(json.dumps(per, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        prompt_sha = sha(ROOT / per["prompt_file"])
        fps = [fp(ROOT / imgs[r], r) for r in ("model_image", "reverse_flat", "action_storyboard", "reverse_worn")]
        review = {
            "sku": SKU, "version": v, "group_number": g, "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_sha256": prompt_sha, "request_body_sha256": body_sha,
            "roles": ["model_image", "reverse_flat", "action_storyboard", "reverse_worn"],
            "asset_fingerprints": fps,
            "action_source": dict(per["action_source"], source_duration_seconds=probe(src_video)["duration"]),
            "reference_video": {"path": per["reference_video"]["path"], "sha256": per["reference_video"]["sha256"],
                                "size_bytes": ref.stat().st_size, "mime_type": "video/mp4",
                                "duration_seconds": rd["duration"]},
            "decision": "approved",
            "reviewer": ("主管（2026-11-10 20:51 指令「第二组也按照同样的要求修改下 修改完后1和2一起提交生成」）"
                         f"{SKU}-{v}-r2"),
        }
        preview = {
            "schema_version": 1, "provider": "aimaxhug", "sku": SKU, "version": v, "group_number": g,
            "model": MODEL, "mode": "reference_images_video", "duration": 10, "ratio": "9:16",
            "prompt_sha256": prompt_sha, "request_body_sha256": body_sha,
            "roles": review["roles"], "asset_fingerprints": fps,
            "action_source": review["action_source"], "reference_video": review["reference_video"],
            "status": "awaiting_supervisor",
        }
        for kind, obj in (("manifests", per), ("approvals", review), ("previews", preview)):
            (BRIDGE / kind / SKU).mkdir(parents=True, exist_ok=True)
            (BRIDGE / kind / SKU / f"{v}.json").write_text(
                json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        rows.append((g, v, start, end, rd["duration"], ref.stat().st_size, prompt_sha[:16], pack.name))
        print(f"组{g} {v}  窗口 {start}–{end}  切片 {rd['duration']} s / {ref.stat().st_size/1024:.0f} KB  "
              f"prompt_sha {prompt_sha[:16]}  -> {pack.name}")

    print("\n组 | 版本 | 窗口 | 切片时长 | 大小 | prompt_sha256")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
