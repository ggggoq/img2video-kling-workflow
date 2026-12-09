#!/usr/bin/env python3
"""交接 6 组轮询（只读 GET，不产生费用）。终态写入 06_处理日志/2026-11-16_交接12组/。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402
from _kf_handoff_submit import GROUPS  # noqa: E402

MODEL = "minimax-h3-pro-768p"
LOG = ROOT / "06_处理日志" / "2026-11-16_交接12组"
LOG.mkdir(parents=True, exist_ok=True)
LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 900.0

tasks: dict[str, tuple[str, str]] = {}
for key, (sku, version, _m, _g) in GROUPS.items():
    p = ROOT / ".minimax_bridge" / "tasks" / sku / f"{version}.json"
    if not p.is_file():
        continue
    d = json.loads(p.read_text(encoding="utf-8"))
    if d.get("task_id"):
        tasks[key] = (d["task_id"], sku)

print(f"待轮询 {len(tasks)} 组：{', '.join(tasks)}", flush=True)
client = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
done: dict[str, dict] = {}
t0 = time.time()
while time.time() - t0 < LIMIT and len(done) < len(tasks):
    for key, (task, sku) in tasks.items():
        if key in done:
            continue
        try:
            status, payload = client.get_task(MODEL, task)
        except Exception as exc:  # noqa: BLE001
            print(f"[{time.strftime('%H:%M:%S')}] {key} 查询异常 {type(exc).__name__}", flush=True)
            continue
        payload = payload if isinstance(payload, dict) else {}
        st = str(payload.get("status") or payload.get("task_status") or "?")
        print(f"[{time.strftime('%H:%M:%S')}] {key:<18} HTTP {status} status={st} "
              f"progress={payload.get('progress')}", flush=True)
        if st.lower() in {"succeeded", "success", "completed", "failed", "error", "cancelled"}:
            out = LOG / f"task_query_final_{sku}_{key.split('_')[-1]}.json"
            out.write_text(json.dumps({"key": key, "sku": sku, "task_id": task,
                                       "http_status": status, "payload": payload},
                                      ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            done[key] = payload
    if len(done) < len(tasks):
        time.sleep(12)

for key in tasks:
    print(key, "OK" if key in done else "PENDING", tasks[key][0])
