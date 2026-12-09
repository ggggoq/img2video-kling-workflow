#!/usr/bin/env python3
"""TF95461860 四组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

款：淡紫（薰衣草紫）毛绒两件套 —— 套头卫衣（胸前 "Delicious" 奶油色草写 + 两颗
蓝绿毛绒樱桃刺绣 + 奶油色毛边领口/袖口/下摆）+ 同色直筒长裤（前侧口袋、裤脚毛边）。

素材命名坑：四组文件名全部沿用旧款号前缀 `TF95390180_*`（场景盘那边没改名），
  场景参考 `TF95390180_场景参考_01.jpeg`（四组内容不同）
  反面穿着 `TF95390180_场景参考_反面.jpeg`（四组同一张，MD5 相同）
  平铺     `TF95390180_服装细节_正面.jpg`（四组同一张）
已核对：本批素材与项目内旧款 TF95390180 的对应文件 MD5 全部不同，不是同一批文件。

四组视频分辨率不一致：G1/G4 = 720×1280(9:16)，G2 = 720×960(3:4)，G3 = 720×964。
实测视频流 446/450/450/449 帧（14.87/15.00/15.02/14.97 s）。

窗口（由 _tf9546_activity.py ＋ 逐 1 s / 0.25 s 核读确定）：
  G1 2.00（正面走近 → 转身背对走开 → 侧身回 → 正面双手摸头发 → 再转身 → 转回）
  G2 1.30（侧前双手合掌 → 正面 → 双手举起 → 手到脸旁 → 双臂张开站定，全程不转身）
  G3 2.50（正面比 V → 手放下 → 转身背对走 → 侧身回 → 正面站定）
  G4 3.00（正面抬腿 → 背对走 → 转回正面走 → 手抬到脸旁 → 转身）
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
SKU = "TF95461860"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261114"

PLAN = {
    1: (2.00, [4.9, 5.4, 5.9, 6.4, 7.0, 7.6, 8.4, 9.1]),
    2: (1.30, [4.9, 5.4, 6.4, 7.1, 8.0, 8.6, 9.2, 9.7]),
    3: (2.50, [4.9, 5.3, 5.7, 7.6, 8.0, 8.6, 9.2, 9.7]),
    4: (3.00, [4.9, 5.4, 6.4, 7.0, 7.6, 8.4, 9.2, 9.8]),
}
REF_LEN = 4.9

# 组号 → 版本号覆盖。G2 首版 v002 创建 POST 抛 MiniMaxClientError（无 task_id、
# 额度已占、工具 no_retry），换 v005 重提；提示词与素材完全一致。
VER = {1: "v007", 2: "v005"}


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
    """参考切片压到 ~700 KB。

    上传网关这两天吞吐在 20–25 KB/s 量级，>1.8 MB 的视频传到一半就被断开
    （curl http=000 / empty response），四张图不受影响。
    """
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "26",
                    "-maxrate", "1200k", "-bufsize", "2400k",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1",
                    "-movflags", "+faststart", "-y", str(dst)], check=True)


def pick(src_dir: Path, *pats: str) -> Path:
    for pat in pats:
        hits = sorted(src_dir.glob(pat))
        if hits:
            return hits[0]
    raise SystemExit(f"{src_dir} 找不到 {' / '.join(pats)}")


def main() -> int:
    only = os.environ.get("TF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = VER.get(g) or f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = pick(src_dir, "*.mp4")
        scene_src = pick(src_dir, "*场景参考_01*")
        back_src = pick(src_dir, "*反面*")
        flat_src = pick(src_dir, "*服装细节*")

        photo(scene_src, pack / "scene_front.jpg", 1024)
        photo(back_src, pack / "reverse_worn.jpg", 1024)
        photo(flat_src, pack / "front_flat.jpg", 1024)
        if not (pack / "storyboard.jpg").exists():
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _tf9546_skeleton.py")

        ref_name = f"reference_video_{start:.2f}-{start + REF_LEN:.2f}s.mp4"
        cut(video, pack / ref_name, start, REF_LEN)

        base = f"04_历史版本/{SKU}/minimax-G{g}-{ver}-{BATCH}"
        manifest = {
            "schema_version": 1,
            "sku": SKU, "version": ver, "group_number": g,
            "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
            "images": {
                "model_image": f"{base}/scene_front.jpg",
                "reverse_worn": f"{base}/reverse_worn.jpg",
                "front_flat": f"{base}/front_flat.jpg",
                "action_storyboard": f"{base}/storyboard.jpg",
            },
            "action_source": {
                "path": str(video.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(video),
                "source_start_seconds": start,
                "source_end_seconds": start + 10.0,
            },
            "reference_video": {"path": f"{base}/{ref_name}", "sha256": sha(pack / ref_name)},
        }
        mdir = ROOT / ".minimax_bridge" / "manifests" / SKU
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / f"{ver}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        (pack / "pack_info.json").write_text(json.dumps({
            "sku": SKU, "group": g, "version": ver, "window_start": start,
            "ref_len": REF_LEN, "anchors": anchors,
            "sources": {"scene": scene_src.name, "back": back_src.name, "flat": flat_src.name},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        size = (pack / ref_name).stat().st_size
        print(f"[G{g}] {pack.name} window={start} ref={size/1024:.0f}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
