import json, sys
sys.path.insert(0, "src")
from kling_workflow.minimax_client import MiniMaxClient
from kling_workflow.seedance_credentials import SeedanceCredentialStore

MODEL = "minimax-h3-pro-768p"
c = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
for v in ("v001", "v002"):
    d = json.load(open(f".minimax_bridge/tasks/YF95452332/{v}.json", encoding="utf-8"))
    tid = d["task_id"]
    try:
        code, payload = c.get_task(MODEL, tid)
    except Exception as e:
        print(v, "query error", repr(e)); continue
    print("=" * 8, v, tid, "http", code)
    print(json.dumps(payload, ensure_ascii=False)[:800])
