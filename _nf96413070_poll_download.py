#!/usr/bin/env python3
"""NF96413070 G2/v007 轮询 + 下载（只读 GET + 落盘，不产生费用）。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402

MODEL = "minimax-h3-pro-768p"
SKU = "NF96413070"
VER = "v007"
TASK = "task_KzdPTz1mRmu9Ya2rzOg8Q7eOMxi7PXSt"
LOG = ROOT / "06_处理日志" / "2026-11-17_NF96413070_G2出片"
CAND = ROOT / ".minimax_bridge" / "candidates" / SKU
LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 1500.0

LOG.mkdir(parents=True, exist_ok=True)
CAND.mkdir(parents=True, exist_ok=True)

client = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
t0 = time.time()
payload = {}
status = "?"
code = None
while time.time() - t0 < LIMIT:
    try:
        code, raw = client.get_task(MODEL, TASK)
    except Exception as exc:  # noqa: BLE001
        print(f"[{time.strftime('%H:%M:%S')}] 查询异常 {type(exc).__name__}: {exc}", flush=True)
        time.sleep(15)
        continue
    payload = raw if isinstance(raw, dict) else {}
    status = str(payload.get("status") or payload.get("task_status") or "?")
    print(f"[{time.strftime('%H:%M:%S')}] HTTP {code} status={status} "
          f"progress={payload.get('progress')}", flush=True)
    if status.lower() in {"succeeded", "success", "completed", "failed", "error", "cancelled"}:
        break
    time.sleep(12)

final = LOG / f"task_query_final_{SKU}_{VER}.json"
final.write_text(json.dumps({"sku": SKU, "version": VER, "task_id": TASK,
                             "http_status": code, "payload": payload},
                            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("终态:", status, "->", final.relative_to(ROOT), flush=True)

if status.lower() in {"succeeded", "success", "completed"}:
    url = payload.get("video_url") or payload.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise SystemExit(f"非 https 地址，拒绝下载: {url}")
    dst = CAND / f"{VER}-{TASK}-provider.mp4"
    with httpx.stream("GET", url, timeout=300.0, follow_redirects=True) as r:
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if not ctype.startswith("video/"):
            raise SystemExit(f"content-type={ctype} 不是视频，拒绝落盘")
        size = 0
        with dst.open("wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)
                size += len(chunk)
    print(f"下载完成 {dst.relative_to(ROOT)} {size} bytes {ctype}", flush=True)
else:
    print("任务未成功，未下载", flush=True)
