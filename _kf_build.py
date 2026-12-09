#!/usr/bin/env python3
"""KF96467782 四组素材打包：四图 + 4.9 秒参考切片 + 分镜锚点图 + manifest。

四图角色 = model_image / reverse_worn / front_flat / action_storyboard
  - model_image      = <SKU>_场景参考_01.*        （目标场景 + 人物正面）
  - reverse_worn     = <SKU>_场景参考_反面.*      （同场景人物背面视角，保证转身背面不穿帮）
  - front_flat       = _<SKU>服装细节_正面.jpg     （深棕阔腿裤平铺：兔子刺绣/裤脚双扣）
  - action_storyboard= 8 格分镜（按动作起点/顶点/终点取帧，非均匀等分）

参考段一律 R=0（切片起点 = 10 秒窗口起点），切片 4.9 秒。
不上传、不提交，只落盘素材、切片、分镜与 manifest。
"""
from __future__ import annotations

import os

import hashlib
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "KF96467782"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261112"

# 组号 → (10 秒窗口起点, 分镜锚点（成片相对秒，按动作节点取帧）)
# G3 实测视频流 14.79 s、G4 14.62 s（标称 15.04 是容器时长），5.0+10 越界，窗口起点下调
PLAN = {
    1: (5.00, [0.0, 1.0, 2.0, 3.0, 4.5, 6.5, 8.0, 9.5]),
    2: (0.00, [0.0, 1.5, 3.0, 3.5, 4.5, 6.0, 7.5, 9.0]),
    3: (4.70, [0.30, 1.30, 1.80, 3.80, 5.30, 6.80, 8.30, 9.80]),
    4: (4.50, [0.0, 0.5, 1.5, 2.5, 3.5, 4.5, 6.0, 7.5]),
}
REF_LEN = 4.9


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


def cut(src: Path, dst: Path, start: float, length: float) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-y", str(dst)], check=True)


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def storyboard(src: Path, start: float, anchors: list[float], dst: Path) -> list[dict]:
    cells = []
    for a in anchors:
        cell = dst.with_name(f"_a_{a:.1f}.jpg")
        grab(src, start + a, cell)
        cells.append({"film_t": a, "source_t": round(start + a, 2), "file": cell})
    with Image.open(cells[0]["file"]) as probe:
        w = 620
        h = round(probe.height * w / probe.width)
    cols = 4 if len(cells) % 4 == 0 else 3
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * (h + 26)), "white")
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT, 17)
    for i, c in enumerate(cells):
        with Image.open(c["file"]) as im:
            x, y = (i % cols) * w, (i // cols) * (h + 26)
            sheet.paste(im.convert("RGB").resize((w - 3, h), Image.LANCZOS), (x, y))
        d.text((x + 4, y + h + 3), f"F{c['film_t']:.1f} = {c['source_t']:.1f}s", fill="black", font=font)
    sheet.save(dst, "JPEG", quality=90, optimize=True)
    for c in cells:
        Path(c["file"]).unlink(missing_ok=True)
        c.pop("file")
    return cells


def main() -> int:
    only = os.environ.get('KF_ONLY')
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = src_dir / f"{SKU}_动作参考_01.mp4"
        scene = next(src_dir.glob(f"{SKU}_场景参考_01.*"))
        back = next(src_dir.glob(f"{SKU}_场景参考_反面.*"))
        flat = next(src_dir.glob(f"_*服装细节_正面.jpg"))

        photo(scene, pack / "scene_front.jpg", 1200)
        photo(back, pack / "reverse_worn.jpg", 1200)
        photo(flat, pack / "front_flat.jpg", 1100)
        sb = pack / "storyboard.jpg"
        cells = storyboard(video, start, anchors, sb)
        ref = pack / f"reference_video_{start:.1f}-{start + REF_LEN:.1f}s.mp4"
        cut(video, ref, start, REF_LEN)

        manifest = {
            "schema_version": 1, "sku": SKU, "version": ver, "group_number": g,
            "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
            "images": {
                "model_image": str((pack / "scene_front.jpg").relative_to(ROOT)).replace("\\", "/"),
                "reverse_worn": str((pack / "reverse_worn.jpg").relative_to(ROOT)).replace("\\", "/"),
                "front_flat": str((pack / "front_flat.jpg").relative_to(ROOT)).replace("\\", "/"),
                "action_storyboard": str(sb.relative_to(ROOT)).replace("\\", "/"),
            },
            "action_source": {
                "path": str(video.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(video),
                "source_start_seconds": start,
                "source_end_seconds": round(start + 10.0, 3),
            },
            "reference_video": {
                "path": str(ref.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(ref),
            },
        }
        mpath = ROOT / ".minimax_bridge" / "manifests" / SKU / f"{ver}.json"
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[G{g}] pack={pack.name} W={start} ref_sha={manifest['reference_video']['sha256'][:8]} "
              f"anchors={[c['source_t'] for c in cells]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
