"""为 YF95452332 五组准备四图与参考切片（按 pick_ref_window 选出的窗口，不从 0 秒切）。"""
import os
import subprocess
from PIL import Image

ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
FF = r"C:\Users\user063\.workbuddy\binaries\python\versions\3.13.12\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
SKU = "YF95452332"
SRC = os.path.join(ROOT, "01_素材库", SKU)
HIST = os.path.join(ROOT, "04_历史版本", SKU)
DATE = "20261109"

# 组 -> (切片起, 切片时长, 选窗说明)
WINDOWS = {
    1: (1.4, 4.8, "最密窗 speed_sum=5.158"),
    2: (3.4, 4.8, "最密窗 speed_sum=6.598"),
    3: (2.7, 4.8, "次优窗 speed_sum=4.987；最密窗 0.3-5.1 含手按玻璃门，依赖场景外物体，弃用"),
    4: (0.5, 4.8, "最密窗 speed_sum=6.059"),
    5: (1.6, 4.8, "最密窗 speed_sum=6.829"),
}


def fit(src, dst, width, quality=90):
    im = Image.open(src).convert("RGB")
    w, h = im.size
    nh = int(round(width * h / w))
    im = im.resize((width, nh), Image.LANCZOS)
    im.save(dst, quality=quality, optimize=True)
    print(f"  {os.path.basename(dst)} {im.size} {os.path.getsize(dst)/1048576:.2f}MB")


def square(src, dst, side=1000):
    im = Image.open(src).convert("RGB")
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    im = im.resize((side, side), Image.LANCZOS)
    im.save(dst, quality=90, optimize=True)
    print(f"  {os.path.basename(dst)} {im.size} {os.path.getsize(dst)/1048576:.2f}MB")


def probe_duration(p):
    r = subprocess.run([FF, "-hide_banner", "-i", p], capture_output=True, text=True, errors="ignore")
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            t = line.split("Duration:")[1].split(",")[0].strip()
            hh, mm, ss = t.split(":")
            return int(hh) * 3600 + int(mm) * 60 + float(ss)
    return None


for g, (start, dur, why) in WINDOWS.items():
    d = os.path.join(HIST, f"minimax-G{g}-v00{g}-{DATE}")
    os.makedirs(d, exist_ok=True)
    gdir = os.path.join(SRC, str(g))
    scenefront = os.path.join(gdir, f"{SKU}_场景参考_01.jpg")
    if not os.path.exists(scenefront):
        scenefront = os.path.join(gdir, f"{SKU}_场景参考_01.png")
    print(f"组{g} -> {os.path.basename(d)}  [{why}]")
    fit(scenefront, os.path.join(d, "scene_front.jpg"), 1200)
    fit(os.path.join(gdir, f"{SKU}_场景参考_反面.jpg"), os.path.join(d, "scene_back.jpg"), 1200)
    square(os.path.join(gdir, f"{SKU}_服装细节_正面.jpg"), os.path.join(d, "front_flat.jpg"))
    out = os.path.join(d, f"reference_video_{start:.1f}-{start+dur:.1f}s.mp4")
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{start:.3f}",
                    "-i", os.path.join(gdir, f"_{SKU}动作参考_01.mp4"),
                    "-t", f"{dur:.3f}", "-vf", "scale=720:-2",
                    "-c:v", "libx264", "-crf", "24", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out], check=True)
    print(f"  {os.path.basename(out)} {os.path.getsize(out)/1048576:.2f}MB 时长={probe_duration(out):.3f}s")
