#!/usr/bin/env python3
"""QF95451061 灰度实帧分镜（G1/G3/G4 用）：8 个锚点 → 降饱和 + 亮度归一的 4×2 分镜。

为什么不再叠骨架：mediapipe 在这几条参考片上的关键点不可靠——手被身体挡住、抬到画面
顶边、动作快或光线暗时，它返回**位置错但不报置信度**的点。G3 因此出现"两套腿、两个头"
的重影，G1 第一帧举手的右臂被画到左下方。错误的骨架比没有骨架更坏：模型会照着画。
灰度实帧本身就能表达姿态，去饱和解决的是"参考片服装与目标款不同、原彩帧会串服装"。

亮度归一：G1 第 6.4 s 那一格人物走进阴影，原帧几乎全黑，直接放进分镜会把成片也拉暗。
逐格把平均亮度拉到目标区间（只改亮度，不裁不补）。

用法： ./.venv/Scripts/python.exe _qf_story_gray.py 1 3 4
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageStat

ROOT = Path(__file__).resolve().parent
FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
TMP = Path("F:/jp_tmp_frames/qf_gray")
FONT = r"C:/Windows/Fonts/msyh.ttc"
SKU = "QF95451061"
BATCH = "20261113"

PLAN = {
    1: (0.00, [5.0, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    2: (1.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 7.9, 9.4]),
    3: (5.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.4, 8.4, 9.4]),
    4: (4.50, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.4, 9.4]),
}
TARGET_LUMA = 138.0


def grab(src: Path, t: float, dst: Path) -> None:
    subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                    "-q:v", "2", "-y", str(dst)], check=True)


def normalize(im: Image.Image) -> Image.Image:
    g = im.convert("L")
    mean = ImageStat.Stat(g).mean[0]
    if mean < 1:
        return g.convert("RGB")
    factor = min(2.2, max(0.75, TARGET_LUMA / mean))
    g = ImageEnhance.Brightness(g).enhance(factor)
    return Image.blend(g.convert("RGB"), Image.new("RGB", g.size, "white"), 0.12)


def main() -> int:
    groups = [int(a) for a in sys.argv[1:]] or [1, 3, 4]
    TMP.mkdir(parents=True, exist_ok=True)
    for g in groups:
        start, anchors = PLAN[g]
        pack = ROOT / "04_历史版本" / SKU / f"minimax-G{g}-v{g:03d}-{BATCH}"
        pack.mkdir(parents=True, exist_ok=True)
        video = ROOT / "01_素材库" / SKU / str(g) / f"{SKU}-动作参考.mp4"
        cells = []
        for a in anchors:
            f = TMP / f"g{g}_{a:.1f}.jpg"
            grab(video, start + a, f)
            cells.append({"film_t": a, "source_t": round(start + a, 2), "file": f})
        with Image.open(cells[0]["file"]) as probe:
            w = 620
            h = round(probe.height * w / probe.width)
        cols, rows, pad = 4, 2, 26
        sheet = Image.new("RGB", (cols * w, rows * (h + pad)), "white")
        d = ImageDraw.Draw(sheet)
        font = ImageFont.truetype(FONT, 17)
        for i, c in enumerate(cells):
            with Image.open(c["file"]) as im:
                cell = normalize(im).resize((w - 3, h), Image.LANCZOS)
            x, y = (i % cols) * w, (i // cols) * (h + pad)
            sheet.paste(cell, (x, y))
            d.text((x + 4, y + h + 3), f"F{c['film_t']:.1f} = {c['source_t']:.2f}s",
                   fill="black", font=font)
        out = pack / ("storyboard_gray_candidate.jpg" if g == 2 else "storyboard.jpg")
        sheet.save(out, "JPEG", quality=90, optimize=True)
        for c in cells:
            Path(c["file"]).unlink(missing_ok=True)
        print(f"[G{g}] {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
