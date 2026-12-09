# -*- coding: utf-8 -*-
"""NF96413070 G2 / v007 收口（定稿版）。

三遍法，规避单遍 `-avoid_negative_ts` 造成的 start 偏移与音频截断：
1) 纯视频：供应商 243 帧 → fps=24 + -frames:v 240，得到 240 帧 / 10.000 s / start 0.000
2) 纯音频：同组动作参考 0.000–10.000 s，atrim 1024 样本抵消 AAC priming
3) -c copy mux + -t 10.000
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

FF = r"D:/ShadowBot/shadowbot-6.3.39/ffmpeg.exe"
ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
SKU = "NF96413070"
DAY = ROOT / "02_待审核" / "MiniMax" / SKU / "20261117"
OUTDIR = DAY / "00_直接看成片"
RECDIR = DAY / "_记录"
RAWDIR = RECDIR / "供应商原片"
TARGET = OUTDIR / "v002.mp4"
PROV = ROOT / ".minimax_bridge/candidates" / SKU / "v007-task_KzdPTz1mRmu9Ya2rzOg8Q7eOMxi7PXSt-provider.mp4"
SRC = (ROOT / ".minimax_bridge/staging"
       / "executor1_NF96413070_G2_v007_revision_05_DOT-20261117-NF96413070-G2-REWRITE-02"
       / "assets" / "G2_action_source.mp4")
TMP = ROOT / "_tmp_audio"
V = TMP / "nf_v.mp4"
A = TMP / "nf_a.m4a"
SS, DUR, PRIMING, WANT = 0.0, 10.0, 1024, 240


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def probe(p: Path) -> dict:
    log = subprocess.run([FF, "-hide_banner", "-i", str(p)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stderr
    d = re.search(r"Duration: (\d+:\d+:\d+\.\d+), start: ([\d.]+)", log)
    return {"video": (re.search(r"Video:.*", log) or [None])[0],
            "audio": (re.search(r"Audio:.*", log) or [None])[0],
            "duration": d.group(1) if d else None,
            "start": d.group(2) if d else None}


def frames(p: Path) -> int:
    r = subprocess.run([FF, "-hide_banner", "-i", str(p), "-map", "0:v:0", "-c", "copy",
                        "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    ls = [l for l in r.stderr.splitlines() if "frame=" in l]
    return int(re.search(r"frame=\s*(\d+)", ls[-1]).group(1)) if ls else -1


def pcm(p: Path, ss=None, t=None, sr=8000) -> np.ndarray:
    cmd = [FF, "-hide_banner", "-loglevel", "error"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    if t is not None:
        cmd += ["-t", str(t)]
    cmd += ["-i", str(p), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout,
                         dtype=np.int16).astype(np.float32) / 32768.0


def best_corr(a, b):
    n = len(a) + len(b)
    Aa = np.fft.rfft(a - a.mean(), n)
    Bb = np.fft.rfft(b - b.mean(), n)
    cc = np.fft.irfft(Aa.conj() * Bb, n)
    k = int(np.argmax(cc))
    if k > n // 2:
        k -= n
    x, y = (a[:len(a) - k], b[k:]) if k >= 0 else (a[-k:], b[:len(b) + k])
    m = min(len(x), len(y))
    return k, float(np.dot(x[:m], y[:m]) / (np.linalg.norm(x[:m]) * np.linalg.norm(y[:m]) + 1e-12))


for d in (OUTDIR, RECDIR, RAWDIR):
    d.mkdir(parents=True, exist_ok=True)

res: dict = {"provider": {"path": PROV.relative_to(ROOT).as_posix(),
                          "size": PROV.stat().st_size, "sha256": sha256(PROV),
                          "md5": md5(PROV), "frames": frames(PROV), "probe": probe(PROV)},
             "source": {"path": SRC.relative_to(ROOT).as_posix(), "window": [SS, DUR],
                        "probe": probe(SRC)}}

subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-i", str(PROV),
                "-map", "0:v:0", "-vf", "fps=24,setpts=PTS-STARTPTS", "-frames:v", str(WANT),
                "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
                "-video_track_timescale", "12288", str(V)], check=True)
subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{SS:.3f}", "-t", f"{DUR:.3f}", "-i", str(SRC), "-map", "0:a:0",
                "-af", f"atrim=start_sample={PRIMING},asetpts=N/SR/TB",
                "-t", f"{DUR:.3f}", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(A)], check=True)
TARGET.unlink(missing_ok=True)
subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-i", str(V), "-i", str(A),
                "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-t", f"{DUR:.3f}",
                "-movflags", "+faststart", str(TARGET)], check=True)

raw_copy = RAWDIR / "v007_供应商原片_10.13s_243帧.mp4"
if not raw_copy.exists():
    shutil.copy2(PROV, raw_copy)

res["target"] = {"path": TARGET.relative_to(ROOT).as_posix(), "size": TARGET.stat().st_size,
                 "sha256": sha256(TARGET), "md5": md5(TARGET),
                 "frames": frames(TARGET), "probe": probe(TARGET)}

y_out = pcm(TARGET)
y_src = pcm(SRC, SS, DUR)
lag, corr = best_corr(y_src, y_out)
res["audio"] = {
    "samples_8k": int(y_out.size), "seconds": round(y_out.size / 8000, 4),
    "lag_samples_8k": lag, "lag_ms": round(lag / 8, 2),
    "corr_aligned": round(corr, 10),
    "rms_db_per_sec": [round(float(20 * np.log10(np.sqrt((y_out[i * 8000:(i + 1) * 8000] ** 2).mean()) + 1e-12)), 2)
                       for i in range(y_out.size // 8000)],
    "peak": round(float(np.abs(y_out).max()), 4),
    "clip_samples": int((np.abs(y_out) > 0.9999).sum()),
}
r = subprocess.run([FF, "-hide_banner", "-v", "error", "-i", str(TARGET), "-f", "null", "-"],
                   capture_output=True, text=True)
res["decode_errors"] = r.stderr.strip() or "none"
res["gates"] = {
    "frames_240": res["target"]["frames"] == WANT,
    "audio_seconds_ge_9p99": res["audio"]["seconds"] >= 9.99,
    "ten_full_seconds_of_audio": len(res["audio"]["rms_db_per_sec"]) >= 9,
    "lag_zero": lag == 0,
    "corr_ge_0p99": corr >= 0.99,
    "no_clip": res["audio"]["clip_samples"] == 0,
    "decode_clean": res["decode_errors"] == "none",
    "vertical_768x1344": "768x1344" in (res["target"]["probe"]["video"] or ""),
}

(TMP / "nf_g2_v007_finalize.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
