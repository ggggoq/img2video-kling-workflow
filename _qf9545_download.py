#!/usr/bin/env python3
"""下载 QF95451061 G1 重出版（v006）（只校验 https + video/* + 落在目标目录，不放宽 client.py 白名单）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
SKU = "QF95451061"
OUT = ROOT / "02_待审核" / "MiniMax" / SKU / "20261114" / "_记录" / "供应商原片"
LOG = ROOT / "06_处理日志" / "2026-11-14_QF95451061四组"

OUT.mkdir(parents=True, exist_ok=True)
ONLY = {"v006"}
for f in sorted(LOG.glob("task_query_final_v*.json")):
    ver = f.stem.rsplit("_", 1)[-1]
    if ver not in ONLY:
        continue
    payload = json.loads(f.read_text(encoding="utf-8"))["payload"]
    url = payload.get("video_url") or payload.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise SystemExit(f"{ver}: 非 https 地址，拒绝下载")
    dst = OUT / f"{ver}_raw.mp4"
    with httpx.stream("GET", url, timeout=180.0, follow_redirects=True) as r:
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if not ctype.startswith("video/"):
            raise SystemExit(f"{ver}: content-type={ctype} 不是视频，拒绝落盘")
        size = 0
        with dst.open("wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)
                size += len(chunk)
    print(f"{ver} -> {dst.relative_to(ROOT)} {size} bytes {ctype} task={payload.get('task_id')}")
