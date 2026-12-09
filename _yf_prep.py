"""为 YF95402255 五组准备四图与参考切片。"""
import os
import subprocess
from PIL import Image

ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
FF = r"C:\Users\user063\.workbuddy\binaries\python\versions\3.13.12\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
SRC = os.path.join(ROOT, "01_素材库", "YF95402255")
HIST = os.path.join(ROOT, "04_历史版本", "YF95402255")

# 组 -> (参考切片起, 参考切片时长)
WINDOWS = {1: (0.9, 4.86), 2: (4.5, 4.86), 3: (0.7, 4.86), 4: (7.5, 3.46), 5: (0.1, 4.86)}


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


for g, (start, dur) in WINDOWS.items():
    d = os.path.join(HIST, f"minimax-G{g}-v00{g}-20261109")
    os.makedirs(d, exist_ok=True)
    gdir = os.path.join(SRC, str(g))
    scenefront = os.path.join(gdir, "YF95402255_场景参考_01.jpg")
    if not os.path.exists(scenefront):
        scenefront = os.path.join(gdir, "YF95402255_场景参考_01.png")
    print(f"组{g} -> {os.path.basename(d)}")
    fit(scenefront, os.path.join(d, "scene_front.jpg"), 1200)
    fit(os.path.join(gdir, "YF95402255_场景参考_反面.jpg"), os.path.join(d, "scene_back.jpg"), 1200)
    square(os.path.join(gdir, "YF95402255_服装细节_正面.jpg"), os.path.join(d, "front_flat.jpg"))
    out = os.path.join(d, f"reference_video_{start:.1f}-{start+dur:.1f}s.mp4")
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{start:.3f}",
                    "-i", os.path.join(gdir, "YF95402255_动作参考_01.mp4"),
                    "-t", f"{dur:.3f}", "-vf", "scale=720:-2",
                    "-c:v", "libx264", "-crf", "24", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out], check=True)
    print(f"  {os.path.basename(out)} {os.path.getsize(out)/1048576:.2f}MB 时长={probe_duration(out):.3f}s")
