#!/usr/bin/env python3
"""YF95460685 五组素材打包：四图 + 4.9 秒参考切片 + 分镜锚点图 + manifest。

- 参考段一律模式 A（对准成片 00:00.000），切片 4.9 秒。
- 四图集合 = CURRENT_FOUR_IMAGE_ROLES（model_image / reverse_worn / front_flat / action_storyboard）。
  本款号没有真人背拍，reverse_worn 槽位放「服装细节_反面」平铺背面，提示词按实际内容说明职责。
- 不上传、不提交，只落盘素材、切片、分镜与 manifest。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "YF95460685"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261111"
ROLES = ("model_image", "reverse_worn", "front_flat", "action_storyboard")

# 组号 → (映射窗口起点, 锚点时刻（成片相对秒）)
PLAN = {
    1: (4.5, [0.0, 1.5, 3.0, 4.0, 5.6, 8.8]),
    2: (2.6, [0.0, 0.7, 1.5, 2.6, 5.4, 7.4]),
    3: (3.1, [0.0, 0.5, 1.6, 3.0, 4.6, 7.0]),
    4: (2.3, [0.0, 0.6, 1.6, 3.6, 5.2, 7.6]),
    5: (4.6, [0.0, 0.6, 1.6, 2.6, 4.2, 6.6]),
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
        w = 640
        h = round(probe.height * w / probe.width)
    cols, rows = 3, 2
    sheet = Image.new("RGB", (cols * w, rows * h), "white")
    d = ImageDraw.Draw(sheet)
    for i, c in enumerate(cells):
        with Image.open(c["file"]) as im:
            sheet.paste(im.convert("RGB").resize((w, h), Image.LANCZOS),
                        ((i % cols) * w, (i // cols) * h))
        x, y = (i % cols) * w, (i // cols) * h
        d.rectangle([x, y, x + 128, y + 22], fill="black")
        d.text((x + 4, y + 5), f"{c['source_t']:.1f}s src", fill="yellow")
    sheet.save(dst, "JPEG", quality=90, optimize=True)
    for c in cells:
        c.pop("file")
    return cells


def main() -> int:
    for g, (start, anchors) in PLAN.items():
        ver = f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = src_dir / f"{SKU}_动作参考_01.mp4"
        scene = next(src_dir.glob(f"{SKU}_场景参考_01.*"))

        photo(scene, pack / "scene_front.jpg", 1200)
        photo(src_dir / f"{SKU}_服装细节_反面.jpg", pack / "back_flat.jpg", 1200)
        photo(src_dir / f"{SKU}_服装细节_正面.jpg", pack / "front_flat.jpg", 1100)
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
                "reverse_worn": str((pack / "back_flat.jpg").relative_to(ROOT)).replace("\\", "/"),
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
        for f in pack.glob("_a_*.jpg"):
            f.unlink()
        print(f"[G{g}] pack={pack.name} src={start} ref_sha={manifest['reference_video']['sha256'][:8]} "
              f"anchors={[c['source_t'] for c in cells]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
