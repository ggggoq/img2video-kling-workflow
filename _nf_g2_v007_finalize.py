# -*- coding: utf-8 -*-
"""NF96413070 G2 / v007 收口：技术 10.000 s 副本 + 同组参考原音换轨 + 核验。

供应商回 10.13 s / 243 帧 @24fps（内部验收写死 ==10.000 s / 240 帧）。
- 画面优先 -c:v copy 截到 10.000 s；帧数不等于 240 才降级重编码。
- 音轨：同款同组动作参考 0.000–10.000 s 原音，AAC 192k/44.1k 立体声，
  atrim 1024 样本抵消编码器 priming。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

FFMPEG = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
SKU = "NF96413070"
DAY = ROOT / "02_待审核" / "MiniMax" / SKU / "20261117"
OUTDIR = DAY / "00_直接看成片"
RECDIR = DAY / "_记录"
RAWDIR = RECDIR / "供应商原片"
TARGET = OUTDIR / "v002.mp4"
PROV = ROOT / ".minimax_bridge" / "candidates" / SKU / "v007-task_KzdPTz1mRmu9Ya2rzOg8Q7eOMxi7PXSt-provider.mp4"
SRC = ROOT / ".minimax_bridge" / "staging" / "executor1_NF96413070_G2_v007_revision_05_DOT-20261117-NF96413070-G2-REWRITE-02" / "assets" / "G2_action_source.mp4"
TMP = ROOT / "_tmp_audio" / "nf_g2_v007_final.mp4"
SS, DUR = 0.0, 10.0
PRIMING = 1024
WANT_FRAMES = 240


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def vmd5(p: Path) -> str:
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(p),
                        "-map", "0:v:0", "-c", "copy", "-f", "md5", "-"],
                       capture_output=True, text=True)
    return r.stdout.strip().replace("MD5=", "")


def probe(p: Path) -> dict:
    log = subprocess.run([FFMPEG, "-hide_banner", "-i", str(p)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stderr
    dur = re.search(r"Duration: (\d+:\d+:\d+\.\d+)", log)
    return {"video": (re.search(r"Video:.*", log) or [None])[0],
            "audio": (re.search(r"Audio:.*", log) or [None])[0],
            "duration": dur.group(1) if dur else None,
            "start": (re.search(r"start: ([\d.]+)", log) or [None])[0]}


def count_frames(p: Path) -> int:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(p), "-map", "0:v:0", "-c", "copy",
                        "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    lines = [l for l in r.stderr.splitlines() if "frame=" in l]
    if not lines:
        return -1
    m = re.search(r"frame=\s*(\d+)", lines[-1])
    return int(m.group(1)) if m else -1


def pcm(p: Path, ss=None, t=None, sr=44100, ch=1) -> np.ndarray:
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    if t is not None:
        cmd += ["-t", str(t)]
    cmd += ["-i", str(p), "-vn", "-ac", str(ch), "-ar", str(sr), "-f", "s16le", "-"]
    d = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.int16)
    return d.astype(np.float32).reshape(-1, ch) / 32768.0


def best_corr(a: np.ndarray, b: np.ndarray):
    n = len(a) + len(b)
    A = np.fft.rfft(a - a.mean(), n)
    B = np.fft.rfft(b - b.mean(), n)
    cc = np.fft.irfft(A.conj() * B, n)
    k = int(np.argmax(cc))
    if k > n // 2:
        k -= n
    x, y = (a[:len(a) - k], b[k:]) if k >= 0 else (a[-k:], b[:len(b) + k])
    m = min(len(x), len(y))
    x, y = x[:m], y[:m]
    return k, float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-12))


def build(mode: str) -> None:
    TMP.unlink(missing_ok=True)
    base = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(PROV),
            "-ss", f"{SS:.3f}", "-t", f"{DUR:.3f}", "-i", str(SRC),
            "-map", "0:v:0", "-map", "1:a:0"]
    if mode == "copy":
        vopts = ["-c:v", "copy"]
    else:
        vopts = ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
                 "-vf", "fps=24,setpts=PTS-STARTPTS"]
    cmd = base + vopts + ["-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                          "-af", f"atrim=start_sample={PRIMING},asetpts=N/SR/TB,apad",
                          "-t", f"{DUR:.3f}", "-avoid_negative_ts", "make_zero",
                          "-movflags", "+faststart", str(TMP)]
    subprocess.run(cmd, check=True)


for d in (OUTDIR, RECDIR, RAWDIR):
    d.mkdir(parents=True, exist_ok=True)

res: dict = {"provider": {"path": str(PROV.relative_to(ROOT)), "size": PROV.stat().st_size,
                          "sha256": sha256(PROV), "md5": hashlib.md5(PROV.read_bytes()).hexdigest(),
                          "probe": probe(PROV), "frames": count_frames(PROV)},
             "source": {"path": str(SRC.relative_to(ROOT)), "window": [SS, DUR],
                        "probe": probe(SRC)}}

if res["provider"]["frames"] != WANT_FRAMES or "10.13" in str(res["provider"]["probe"]["duration"]):
    build("copy")
    frames = count_frames(TMP)
    mode = "copy"
    if frames != WANT_FRAMES:
        build("reencode")
        frames = count_frames(TMP)
        mode = "reencode"
    res["trim_mode"] = mode
    res["trim_frames"] = frames
    if frames != WANT_FRAMES:
        raise SystemExit(f"裁切后帧数 {frames} != {WANT_FRAMES}")

shutil.move(str(TMP), str(TARGET))
shutil.copy2(PROV, RAWDIR / "v007_供应商原片_10.13s_243帧.mp4")

res["target"] = {"path": str(TARGET.relative_to(ROOT)), "size": TARGET.stat().st_size,
                 "sha256": sha256(TARGET), "md5": hashlib.md5(TARGET.read_bytes()).hexdigest(),
                 "video_md5": vmd5(TARGET), "probe": probe(TARGET),
                 "frames": count_frames(TARGET)}
res["video_bitstream_identical_to_provider_head"] = vmd5(TARGET) == vmd5(PROV) if res.get("trim_mode") == "copy" else False

# 音频核验
y_out = pcm(TARGET, sr=8000)[:, 0]
y_src = pcm(SRC, SS, DUR, sr=8000)[:, 0]
lag, corr = best_corr(y_src, y_out)
m = min(len(y_out), len(y_src))
res["audio"] = {
    "lag_samples_8k": lag, "lag_ms": round(lag / 8, 2), "corr_aligned": round(corr, 10),
    "corr_zero_offset": round(float(np.dot(y_src[:m], y_out[:m]) /
                                    (np.linalg.norm(y_src[:m]) * np.linalg.norm(y_out[:m]) + 1e-12)), 10),
    "seconds": round(len(y_out) / 8000, 4),
    "rms_db_per_sec": [round(float(20 * np.log10(np.sqrt((y_out[i * 8000:(i + 1) * 8000] ** 2).mean()) + 1e-12)), 2)
                       for i in range(len(y_out) // 8000)],
    "peak": round(float(np.abs(y_out).max()), 4),
    "clip_samples": int((np.abs(y_out) > 0.9999).sum()),
}

r = subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-i", str(TARGET), "-f", "null", "-"],
                   capture_output=True, text=True)
res["decode_errors"] = r.stderr.strip() or "none"

(ROOT / "_tmp_audio" / "nf_g2_v007_finalize.json").write_text(
    json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
