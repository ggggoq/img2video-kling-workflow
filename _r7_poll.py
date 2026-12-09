#!/usr/bin/env python3
"""轮询 r3d 任务状态（只读 GET，不产生费用）。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "src")
from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402

TASK = "task_tjVwfw1MN0cIOVJ27vdQY05HxHuQiEPk"
MODEL = "minimax-h3-pro-768p"
LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 540.0

c = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
t0 = time.time()
last = None
while time.time() - t0 < LIMIT:
    try:
        status, payload = c.get_task(MODEL, TASK)
    except Exception as exc:  # pragma: no cover
        print(f"[{time.strftime('%H:%M:%S')}] 查询异常 {type(exc).__name__}")
        time.sleep(15)
        continue
    if not isinstance(payload, dict):
        payload = {}
    st = payload.get("status") or payload.get("task_status") or "?"
    pr = payload.get("progress")
    if (st, pr) != last:
        print(f"[{time.strftime('%H:%M:%S')}] HTTP {status} status={st} progress={pr}", flush=True)
        last = (st, pr)
    if str(st).lower() in {"succeeded", "success", "completed", "failed", "error", "cancelled"}:
        out = Path(".minimax_bridge/uploads/YF95452332/v001_r3d/task_query_final.json")
        out.write_text(json.dumps({"http_status": status, "payload": payload},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("终态:", st, "-> 落盘", out)
        print(json.dumps(payload, ensure_ascii=False)[:1200])
        break
    time.sleep(12)
else:
    print("超时未终态，最后状态:", last)
