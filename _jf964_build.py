#!/usr/bin/env python3
"""JF96400590 四组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

本款素材命名与 QF 系列不同，需显式指定：
  G1 场景正面 = generated_req-1792567345852-... (1).jpg（水杉林木栈道，格纹贝雷帽 + 抱泰迪熊）
  ※ 无后缀那张是「无帽、双手比心、无玩偶」，与 v001 提示词（贝雷帽 + 左手泰迪熊）不符，故用 (1)。
  G1 背面穿着 = generated_req-1794546762811-...jpeg（同一木栈道，只取服装背面）
  G2 场景正面 = generated_req-1792571246798-...jpg（熊雕塑前，正面站定无道具）
  G2 背面穿着 = generated_req-1794546763650-...jpeg（同一熊雕塑前背面）
  G3 场景正面 = O1CN01AroofmE4QZD4yAaG_...jpg（公园地砖，秋天落叶）
  G3 背面穿着 = generated_req-1794547474912-...jpeg（同一地砖背面）
  G4 场景正面 = O1CN01GUgQRlSRyUK3daWO_...jpg（室内居家，藤编柜前）
  G4 背面穿着 = generated_req-1794546765717-...jpeg（同一室内背面）
  四组平铺   = 15.jpg（黄色拉链连帽卫衣）
  G2 另有 1792567417 / 1792567496 / 1792571227 / 1792571590 四张同场景变体，
  其中 1792571227 带泰迪熊玩偶（串味源），一律不用。

窗口（实测视频流 450/451/450/451 帧 = 15.00/15.03 s）：
  G1 1.00（挥手 → 晃包 → 手伸向镜头 → 转身背对 → 转回）
  G2 4.00（抬手摸脸 → 转身背对 → 转回 → 转体）
  G3 4.90（手势 → 转身背对 → 转回 → 双手比划）
  G4 4.50（比心 → 抬腿 → 转身背对 → 侧身）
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
SKU = "JF96400590"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261114"

SCENE = {
    1: "generated_req-1792567345852-3t4djvcg0_1792567479059 (1).jpg",
    2: "generated_req-1792571246798-ihg5uzled_1792571319024.jpg",
    3: "O1CN01AroofmE4QZD4yAaG_!!4611686018427385935-0-rate.jpg_960x960.jpg",
    4: "O1CN01GUgQRlSRyUK3daWO_!!4611686018427387857-0-rate.jpg_960x960.jpg",
}
BACK = {
    1: "generated_req-1794546762811-d195476ee_f55511d0c95944129cc70d2799abfbd0.jpeg",
    2: "generated_req-1794546763650-e0a8bc7e1_5a653feda6ad4b7983ae81679e6849be.jpeg",
    3: "generated_req-1794547474912-138bbbb25_8b72c62fba3f4ecb9ec8e6af82dba15c.jpeg",
    4: "generated_req-1794546765717-6bddb32bf_aa0651e437844eafb37e1b79dc99b308.jpeg",
}
FLAT = "15.jpg"

PLAN = {
    1: (1.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.9, 9.4]),
    2: (4.00, [4.9, 5.4, 6.4, 7.4, 8.4, 8.9, 9.4, 9.9]),
    3: (4.90, [4.9, 5.4, 6.4, 7.4, 8.4, 8.7, 9.4, 9.7]),
    4: (4.50, [4.9, 5.4, 5.9, 6.4, 7.4, 8.4, 9.4, 9.9]),
}
REF_LEN = 4.9

# 组号 → 版本号覆盖。G1 首版 v001 因参考图选错（无帽版 vs 提示词写贝雷帽）重出，
# 工具禁止覆盖同名 canonical 版本，故第二版记为 v005。
VER = {1: "v005"}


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


def main() -> int:
    only = os.environ.get("JF_ONLY")
    for g, (start, anchors) in PLAN.items():
        if only and str(g) != only:
            continue
        ver = VER.get(g) or f"v{g:03d}"
        src_dir = ROOT / "01_素材库" / SKU / str(g)
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-{ver}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = next(src_dir.glob("*.mp4"))

        scene_src = src_dir / SCENE[g]
        back_src = src_dir / BACK[g]
        flat_src = src_dir / FLAT
        if not flat_src.exists():
            flat_src = ROOT / "01_素材库" / SKU / "1" / FLAT

        photo(scene_src, pack / "scene_front.jpg", 1024)
        photo(back_src, pack / "reverse_worn.jpg", 1024)
        photo(flat_src, pack / "front_flat.jpg", 1024)
        if not (pack / "storyboard.jpg").exists():
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _jf964_skeleton.py")
        ref_name = f"reference_video_{start:.2f}-{start + REF_LEN:.2f}s.mp4"
        cut(video, pack / ref_name, start, REF_LEN)

        assets = {
            "model_image": "scene_front.jpg",
            "reverse_worn": "reverse_worn.jpg",
            "front_flat": "front_flat.jpg",
            "action_storyboard": "storyboard.jpg",
        }
        base = f"04_历史版本/{SKU}/minimax-G{g}-{ver}-{BATCH}"
        manifest = {
            "schema_version": 1,
            "sku": SKU, "version": ver, "group_number": g,
            "model": MODEL, "duration": 10, "ratio": "9:16",
            "prompt_file": f".minimax_bridge/prompts/{SKU}/{ver}.txt",
            "images": {k: f"{base}/{v}" for k, v in assets.items()},
            "action_source": {
                "path": str(video.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha(video),
                "source_start_seconds": start,
                "source_end_seconds": start + 10.0,
            },
            "reference_video": {
                "path": f"{base}/{ref_name}",
                "sha256": sha(pack / ref_name),
            },
        }
        mdir = ROOT / ".minimax_bridge" / "manifests" / SKU
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / f"{ver}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        (pack / "pack_info.json").write_text(json.dumps({
            "sku": SKU, "group": g, "version": ver, "window_start": start,
            "ref_len": REF_LEN, "anchors": anchors,
            "sources": {"scene": scene_src.name, "back": back_src.name, "flat": flat_src.name},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[G{g}] {pack.name} window={start} manifest={mdir / (ver + '.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
