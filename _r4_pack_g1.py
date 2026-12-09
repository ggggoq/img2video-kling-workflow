#!/usr/bin/env python3
"""YF95452332 第 1 组 r3 交付包（2026-11-11 全片复刻口径，方案 A 只重出第 1 组）。

按 tools/submit_url_mode.py 两阶段流程准备：
- 新包 04_历史版本/YF95452332/minimax-G1-v001-20261111r3/
- 四图用 CURRENT_FOUR_IMAGE_ROLES = model_image / reverse_worn / front_flat / action_storyboard
- manifest 字段严格等于桥接器白名单（多一个键就 prepare 失败）
- action_source 窗口 start=0 end=10（桥接器要求 end-start 恰为 10.0）
- 参考切片 4.9 s（0.0–4.9，模式 A）
- 写 manifest 与 stage-a 审批文件，不写 previews/approvals（由工具生成）
"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = str(Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe")
BRIDGE = ROOT / ".minimax_bridge"
SKU = "YF95452332"
MODEL = "minimax-h3-pro-768p"
V = "v001"
G = 1
START, END = 0.0, 4.9
SRC = ROOT / "01_素材库" / SKU / str(G) / "_YF95452332动作参考_01.mp4"
OLD_PACK = ROOT / "04_历史版本" / SKU / "minimax-G1-v001-20261110r2"
NEW_PACK = ROOT / "04_历史版本" / SKU / "minimax-G1-v001-20261111r3"
ANCHOR = ROOT / "06_处理日志/2026-11-11_第1组r3重排/g1_anchor.jpg"
ARC = ROOT / "04_历史版本" / SKU / "交付归档" / "20261111_r3_v001_superseded"
PROMPT = f".minimax_bridge/prompts/{SKU}_r3/{V}.txt"
STAGE_A_APPROVAL = ROOT / "06_处理日志/2026-11-11_第1组r3重排/stage_a_approval.json"
ROLES = ("model_image", "reverse_worn", "front_flat", "action_storyboard")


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


def duration(p: Path) -> float:
    out = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    dur = [l for l in out.splitlines() if "Duration:" in l][0].split("Duration:")[1].split(",")[0].strip()
    h, m, s = dur.split(":")
    return round(int(h) * 3600 + int(m) * 60 + float(s), 3)


def cut(src: Path, dst: Path, start: float, length: float) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src),
                    "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
                    "-y", str(dst)], check=True)


def main() -> None:
    # 1) 归档旧记录（含 previews 的 prompt.txt）+ 旧成片
    ARC.mkdir(parents=True, exist_ok=True)
    for kind, name in (("manifests", f"{V}.json"), ("approvals", f"{V}.json"),
                       ("previews", f"{V}.json"), ("previews", f"{V}.prompt.txt"),
                       ("tasks", f"{V}.json")):
        (ARC / kind).mkdir(parents=True, exist_ok=True)
        src = BRIDGE / kind / SKU / name
        if src.exists():
            shutil.copy2(src, ARC / kind / name)
    for cand in (ROOT / "02_待审核/MiniMax" / SKU / "20261110" / f"{V}.mp4",
                 ROOT / "02_待审核/MiniMax" / SKU / "20261111" / f"{V}.mp4"):
        if cand.exists():
            shutil.copy2(cand, ARC / f"{V}_{cand.parent.name}r2.mp4")
    print("归档 ->", ARC)

    # 2) 新包
    NEW_PACK.mkdir(parents=True, exist_ok=True)
    mapping = (
        ("model_image", OLD_PACK / "scene_front.jpg", "scene_front.jpg"),
        ("reverse_worn", OLD_PACK / "scene_back.jpg", "scene_back.jpg"),
        ("front_flat", OLD_PACK / "front_flat.jpg", "front_flat.jpg"),
        ("action_storyboard", ANCHOR, "anchor_03.jpg"),
    )
    imgs = {}
    for role, src_name, dst_name in mapping:
        dst = NEW_PACK / dst_name
        shutil.copy2(src_name, dst)
        imgs[role] = f"04_历史版本/{SKU}/{NEW_PACK.name}/{dst_name}"

    # 3) 参考切片
    ref = NEW_PACK / f"reference_video_{START:.1f}-{END:.1f}s.mp4"
    cut(SRC, ref, START, round(END - START, 3))
    rd = duration(ref)
    assert 2.0 <= rd <= 5.0, f"切片 {rd} s 超出 2–5 s"

    # 4) manifest（字段严格白名单，多一个键 prepare 会失败）
    per = {
        "schema_version": 1, "sku": SKU, "version": V, "group_number": G, "model": MODEL,
        "duration": 10, "ratio": "9:16",
        "prompt_file": PROMPT,
        "images": imgs,
        "action_source": {
            "path": f"01_素材库/{SKU}/{G}/_YF95452332动作参考_01.mp4",
            "sha256": sha(SRC),
            "source_start_seconds": START,
            "source_end_seconds": 10.0,
        },
        "reference_video": {
            "path": f"04_历史版本/{SKU}/{NEW_PACK.name}/{ref.name}",
            "sha256": sha(ref),
        },
    }
    mpath = BRIDGE / "manifests" / SKU / f"{V}.json"
    mpath.write_text(json.dumps(per, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("manifest:", mpath)

    # 5) stage-a 审批（只授权上传，不授权 create POST）
    tool_sha = sha(ROOT / "tools/submit_url_mode.py")
    sa = {
        "schema_version": 1,
        "decision": "approved_stage_a_upload_only",
        "approved_by_supervisor": True,
        "stage_a_upload_authorized": True,
        "generation_submission_authorized": False,
        "sku": SKU, "version": V, "group_number": G, "model": MODEL,
        "manifest_sha256": sha(mpath),
        "roles": list(ROLES),
        "compress_media": False,
        "submit_url_tool_sha256": tool_sha,
        "lifetime_paid_create_limit": 1,
        "lifetime_paid_create_posts_used": 0,
        "no_retry": True,
        "reviewer": "主管（2026-11-11 15:56 选择方案 A：只重出第 1 组）",
        "note": "Stage A 仅上传素材并冻结请求字节，不发起 create POST。",
    }
    STAGE_A_APPROVAL.write_text(json.dumps(sa, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("stage-a 审批:", STAGE_A_APPROVAL)

    print(f"\n组{G} {V} r3 | 窗口 {START}–{END} | 切片 {rd} s / {ref.stat().st_size/1024:.0f} KB")
    print("prompt_sha256:", sha(ROOT / PROMPT))
    print("roles:", list(ROLES))


if __name__ == "__main__":
    main()
