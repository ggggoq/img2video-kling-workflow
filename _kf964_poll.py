#!/usr/bin/env python3
"""KF96409880 四组轮询（只读 GET，不产生费用），终态落盘 final payload。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402

SKU = "KF96409880"
MODEL = "minimax-h3-pro-768p"
LOG = ROOT / "06_处理日志" / "2026-11-16_KF96409880四组"
LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 600.0
LOG.mkdir(parents=True, exist_ok=True)

tasks = {}
for f in sorted((ROOT / ".minimax_bridge/tasks" / SKU).glob("v*.json")):
    d = json.loads(f.read_text(encoding="utf-8"))
    if d.get("task_id"):
        tasks[f.stem] = d["task_id"]

c = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
done: dict[str, dict] = {}
t0 = time.time()
while time.time() - t0 < LIMIT and len(done) < len(tasks):
    for ver, task in tasks.items():
        if ver in done:
            continue
        try:
            status, payload = c.get_task(MODEL, task)
        except Exception as exc:
            print(f"[{time.strftime('%H:%M:%S')}] {ver} 查询异常 {type(exc).__name__}", flush=True)
            continue
        payload = payload if isinstance(payload, dict) else {}
        st = str(payload.get("status") or payload.get("task_status") or "?")
        print(f"[{time.strftime('%H:%M:%S')}] {ver} HTTP {status} status={st} "
              f"progress={payload.get('progress')}", flush=True)
        if st.lower() in {"succeeded", "success", "completed", "failed", "error", "cancelled"}:
            out = LOG / f"task_query_final_{ver}.json"
            out.write_text(json.dumps({"http_status": status, "payload": payload},
                                      ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            done[ver] = payload
    if len(done) < len(tasks):
        time.sleep(12)

for ver in tasks:
    print(ver, "OK" if ver in done else "PENDING", tasks[ver])
