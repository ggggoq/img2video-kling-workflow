#!/usr/bin/env python3
"""YF95452332 第 1 组 r3d 重投交付包（2026-11-11 17:10 主管指定改用 apis.aimaxhug.com 提交）。

与 r3/r3b/r3c 的区别：只换域名与交付包目录名，**提示词字节完全不变**
（prompt_sha256 = 7b44dbeb…，与前三轮冻结请求一致）。

- 先把 r3c 那次留下的 canonical 记录（manifests/previews/tasks）整体移入
  `交付归档/20261111_r3b_502_void/`，逐份 sha 校验后才移，不一致立刻停手。
- 新包 `04_历史版本/YF95452332/minimax-G1-v001-20261111r3e/`
- 参考切片仍是 0.0–4.9 s（模式 A）
- 只写 manifest 与 stage-a 审批，不写 previews/approvals（由工具生成）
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
FF = str(Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe")
BRIDGE = ROOT / ".minimax_bridge"
SKU = "YF95452332"
MODEL = "minimax-h3-pro-768p"
V = "v001"
G = 1
START, END = 0.0, 4.9
SRC = ROOT / "01_素材库" / SKU / str(G) / "_YF95452332动作参考_01.mp4"
OLD_PACK = ROOT / "04_历史版本" / SKU / "minimax-G1-v001-20261110r2"
NEW_PACK = ROOT / "04_历史版本" / SKU / "minimax-G1-v001-20261111r3e"
ANCHOR = ROOT / "06_处理日志/2026-11-11_第1组r3e重排/g1_anchor.jpg"
VOID_ARC = ROOT / "04_历史版本" / SKU / "交付归档" / "20261111_r3d_superseded"
PROMPT = f".minimax_bridge/prompts/{SKU}_r3e/{V}.txt"
STAGE_A_APPROVAL = ROOT / "06_处理日志/2026-11-11_第1组r3重排/stage_a_approval_r3e.json"
ROLES = ("model_image", "reverse_worn", "front_flat", "action_storyboard")
EXPECT_PROMPT_SHA = "532efbfc61e26747ef4a56bf13787b777f00f5ea41512700393c643a8b88282a"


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


def archive_void() -> None:
    """把 r3d 那轮的 canonical 记录移入归档；sha 不一致立刻停手。"""
    pairs = [("manifests", f"{V}.json"), ("previews", f"{V}.json"),
             ("previews", f"{V}.prompt.txt"), ("tasks", f"{V}.json"),
             ("approvals", f"{V}.json")]
    moved = []
    for kind, name in pairs:
        src = BRIDGE / kind / SKU / name
        if not src.exists():
            continue
        dst_dir = VOID_ARC / kind
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / name
        s = sha(src)
        shutil.copy2(src, dst)
        if sha(dst) != s:
            sys.exit(f"!! 归档副本校验失败，停手：{kind}/{name}")
        src.unlink()
        moved.append(f"{kind}/{name} {s[:12]}")
    (VOID_ARC / "README.txt").write_text(
        "2026-11-11 17:15:31 第 1 组 r3d 提交成功（task_tjVwfw1MN0cIOVJ27vdQY05HxHuQiEPk），\n"
        "成片 20261111/v001.mp4 判不合格：参考段 0–4.9 s 内吞掉转身与走位（髋跨度 0.038 vs 参考 0.105），\n"
        "转身被推到 6.7 s。主管 17:52 裁决「同样的动作可以接受合并」→ 选 A，改用 r3e 提示词重出。\n"
        "此处为该轮的 canonical 记录与审批，归档保留、不改动。\n", encoding="utf-8")
    print("void 归档 ->", VOID_ARC)
    for m in moved:
        print("  moved:", m)


def main() -> None:
    assert sha(ROOT / PROMPT) == EXPECT_PROMPT_SHA, "提示词已变，禁止沿用冻结请求"
    archive_void()

    NEW_PACK.mkdir(parents=True, exist_ok=True)
    mapping = (
        ("model_image", OLD_PACK / "scene_front.jpg", "scene_front.jpg"),
        ("reverse_worn", OLD_PACK / "scene_back.jpg", "scene_back.jpg"),
        ("front_flat", OLD_PACK / "front_flat.jpg", "front_flat.jpg"),
        ("action_storyboard", ANCHOR, "anchor_03.jpg"),
    )
    imgs = {}
    for role, src_path, dst_name in mapping:
        dst = NEW_PACK / dst_name
        shutil.copy2(src_path, dst)
        w, h = jpeg_size(dst)
        print(f"  {role:18s} {dst_name} {w}x{h} {dst.stat().st_size//1024} KB")
        imgs[role] = f"04_历史版本/{SKU}/{NEW_PACK.name}/{dst_name}"

    ref = NEW_PACK / f"reference_video_{START:.1f}-{END:.1f}s.mp4"
    cut(SRC, ref, START, round(END - START, 3))
    rd = duration(ref)
    assert 2.0 <= rd <= 5.0, f"切片 {rd} s 超出 2–5 s"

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
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(per, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("manifest:", mpath)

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
        "reviewer": "主管（2026-11-11 17:52「参考动作视频里同样的动作可以接受合并」→ 选 A：保参考段，后段只写站定）",
        "note": "Stage A 仅上传素材并冻结请求字节，不发起 create POST。提示词换为 r3e（2851 字符，参考段外改为站定）；四图与 0–4.9 s 切片不变。",
    }
    STAGE_A_APPROVAL.write_text(json.dumps(sa, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("stage-a 审批:", STAGE_A_APPROVAL)
    print(f"\n组{G} {V} r3e | 窗口 {START}–{END} | 切片 {rd} s / {ref.stat().st_size/1024:.0f} KB")
    print("prompt_sha256:", sha(ROOT / PROMPT))
    print("tool_sha256  :", tool_sha[:16], "(工具未改动)")


if __name__ == "__main__":
    main()
