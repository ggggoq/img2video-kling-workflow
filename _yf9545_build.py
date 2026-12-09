#!/usr/bin/env python3
"""YF95458155 四组素材打包：四图 + 4.9 秒参考切片 + 骨架分镜 + manifest。

款：粉色幻彩（珠光）中长款连帽羽绒服 —— 白色毛领、横向绗缝每格中心一颗圆珠扣、
前襟一排浅金按扣、两个大贴袋、罗纹袖口。

本款素材命名与 QF/JF 系列不同，且**四组正反面顺序不一致**，必须逐张核过：
  G1 场景正面 = generated_req-1794548419816（店铺石墙前，正面敬礼姿势）
  G1 背面穿着 = generated_req-1794548420783
  G2 场景正面 = generated_req-1794548442803（人造雪地 + 圣诞树，双手比心）
  G2 背面穿着 = generated_req-1794549077958
  G3 场景正面 = generated_req-1794549465800（咖啡馆）← 注意是 **第二张**
  G3 背面穿着 = generated_req-1794548424749（咖啡馆背面，蓝牛仔）← 第一张
  G4 场景正面 = generated_req-1794548426718（灰墙楼梯前，双手插兜）
  G4 背面穿着 = generated_req-1794549165991
  四组平铺   = 30.png / 30.png / 30 (1).png / 30 (2).png（MD5 全同）

窗口（实测视频流 451/443/449/450 帧 = 15.03/14.77/15.00/15.00 s）：
  G1 0.00（正面站定摆姿 → 转身背对 → 转回）—— 该条参考片手臂被羽绒服袖口吞掉，
          姿态可见度全片 0.02–0.76，8.4–9.2 s 甚至检不到人，骨架只能覆盖 4.9–7.9 s
  G2 4.50（摸脸 → 手扶柜子转身 → 转回站立）
  G3 0.00（正面 → 转身背对 → 转回比 V → 侧身抬腿 → 双手张开）
  G4 4.50（侧身 → 转回正面 → 挥手 → 双手张开）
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
SKU = "YF95458155"
MODEL = "minimax-h3-pro-768p"
BATCH = "20261114"

SCENE = {
    1: "generated_req-1794548419816-d4438ee63_1f3682d5fa9b4f8b81e2831c3920068b.jpeg",
    2: "generated_req-1794548442803-9c8ec7af5_df91507f0f2e4af998275f6f92ae11db.jpeg",
    3: "generated_req-1794549465800-d7af9d428_97c7dd377a4543c298ae9154ccdb104d.jpeg",
    4: "generated_req-1794548426718-333e48e9c_b6b01d922865452b82087fb667721015.jpeg",
}
BACK = {
    1: "generated_req-1794548420783-8bda58b8b_13e5a043e98940deae7f9c7f6c30b6d8.jpeg",
    2: "generated_req-1794549077958-f54982471_971ce5feba634e3b8c14404f26ee4c51.jpeg",
    3: "generated_req-1794548424749-2ebe49d63_d56faddb81384385ba54a3203784e17a.jpeg",
    4: "generated_req-1794549165991-0b6a1d412_662bb68842b8497788913a4cbb8334c3.jpeg",
}
FLAT = {1: "30.png", 2: "30.png", 3: "30 (1).png", 4: "30 (2).png"}

PLAN = {
    1: (0.00, [4.9, 5.2, 5.6, 6.0, 6.4, 6.9, 7.4, 7.9]),
    2: (4.50, [4.9, 5.4, 6.4, 7.4, 8.4, 8.9, 9.4, 9.9]),
    3: (0.00, [4.9, 5.4, 6.4, 7.4, 8.4, 8.7, 9.4, 9.7]),
    4: (4.50, [4.9, 5.4, 5.9, 6.4, 7.4, 8.4, 9.4, 9.9]),
}
REF_LEN = 4.9

# 组号 → 版本号覆盖。G2 首版 v002 创建 POST 失败（MiniMaxClientError，7 s 断开，
# 工具 no_retry 且 lifetime 槽位已耗），改用 v005 重提。
VER = {2: "v005"}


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
    """参考切片只用来读动作，压到 ~700 KB。

    2026-11-14 实测：上传网关吞吐掉到约 25 KB/s，>1.8 MB 的视频传到一半就被断开
    （curl http=000 / empty response），四张图仍然正常。所以这里固定
    crf 26 + maxrate 1200k + 单声道 64k，把 4.9 s 切片压到 700 KB 上下。
    """
    subprocess.run([FF, "-v", "error", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{length:.3f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "26",
                    "-maxrate", "1200k", "-bufsize", "2400k",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1",
                    "-movflags", "+faststart", "-y", str(dst)], check=True)


def main() -> int:
    only = os.environ.get("YF_ONLY")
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
        flat_src = src_dir / FLAT[g]

        photo(scene_src, pack / "scene_front.jpg", 1024)
        photo(back_src, pack / "reverse_worn.jpg", 1024)
        photo(flat_src, pack / "front_flat.jpg", 1024)
        if not (pack / "storyboard.jpg").exists():
            raise SystemExit(f"缺骨架分镜：{pack / 'storyboard.jpg'}，先跑 _yf9545_skeleton.py")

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
        print(f"[G{g}] {pack.name} window={start}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
