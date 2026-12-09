#!/usr/bin/env python3
"""KF92463330 四组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

款：灰色花灰束脚卫裤（marl grey joggers）—— 松紧腰、两侧白色细 piping、左胯一枚
小蝴蝶结刺绣、裤脚米白罗纹收口；上装配套为奶油白荷叶边高领毛衣，白色厚底运动鞋。

素材命名与 TF95461860 同套路（下划线分隔、款号前缀）：
  场景参考 `KF92463330_场景参考_01.jpeg`（四组内容不同，3584×4800）
  反面穿着 `KF92463330_场景参考_反面.jpeg`（四组同一张）
  平铺     `KF92463330_服装细节_正面.jpg`（四组同一张，800×800）

四组视频分辨率不一致：G1/G3 = 720×960(3:4)，G2/G4 = 720×1280(9:16)。
实测视频流 450/448/450/450 帧（15.02/14.93/15.00/15.00 s）。
G3 参考片有明显镜头移动（帧差 80–90，是其余组的两倍），提示词里必须写死不跟随机位。

窗口（由 _kf9246_activity.py ＋ 逐 1 s / 0.25 s 核读确定）：
  G1 3.00（正面站定 → 转身背对 → 转回正面 → 转身抬手够门上的红挂饰）
  G2 4.40（举手过头 → 手臂放下 → 原地小步 → 转身背对 → 转回正面）
  G3 1.00（双臂张开 → 转身背对 → 侧身转回 → 双手收到胸前 → 再转身背对）
  G4 1.00（手扶头发 → 转身甩发背对 → 转回正面 → 手抬到脸侧 → 原地小步）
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
SKU = "KF92463330"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261116"

PLAN = {
    1: (3.00, [4.9, 5.4, 6.0, 6.6, 7.2, 7.9, 8.6, 9.4]),
    2: (4.40, [4.9, 5.4, 6.0, 6.6, 7.9, 8.4, 9.1, 9.8]),
    3: (1.00, [4.9, 5.4, 6.3, 7.55, 7.75, 8.2, 8.7, 9.5]),
    4: (1.00, [4.9, 5.4, 6.2, 6.9, 7.4, 8.0, 8.6, 9.5]),
}
REF_LEN = 4.9

# 组号 → 版本号覆盖。G1 首版 v001 尾段场景跳变（白墙→木门红箱），用 v005 重出。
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
    only = os.environ.get("KF_ONLY")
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
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _kf9246_skeleton.py")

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
