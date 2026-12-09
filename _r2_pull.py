import json, sys
sys.path.insert(0, "src")
from kling_workflow.minimax_bridge import MiniMaxBridge
from kling_workflow.minimax_client import MiniMaxClient
from kling_workflow.seedance_credentials import SeedanceCredentialStore

store = SeedanceCredentialStore()
b = MiniMaxBridge(".", client=MiniMaxClient(api_key_provider=store.read), credential_store=store)
for v in sys.argv[1:]:
    try:
        print(v, json.dumps(b.resume("YF95452332", v), ensure_ascii=False, default=str))
    except Exception as e:
        print(v, "ERR", type(e).__name__, e)
