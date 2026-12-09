#!/usr/bin/env python3
"""Stage B 提交包装器：不改 tools/submit_url_mode.py（改它会让别人已生成的审批失效），
只在内存里给 MiniMaxClient.post_video 套一层，把 HTTP 状态与**原始响应体**落盘。

用途：工具原生只记 http_status，响应体一律落盘（本次 17:10 轮改投 apis.aimaxhug.com）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path.home() / ".workbuddy/skills/aimaxhug-generation/scripts"))

import submit_url_mode as S  # noqa: E402
from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402

OUT_DIR = ROOT / ".minimax_bridge/uploads/YF95452332/v001_r3d"
RAW = OUT_DIR / "post_raw.json"
PREVIEW = ".minimax_bridge/uploads/YF95452332/v001_r3d/upload_preview.json"
APPROVAL = "06_处理日志/2026-11-11_第1组r3重排/stage_b_approval_r3d.json"

_orig = MiniMaxClient.post_video
_calls = {"n": 0}


def _dump(rec: dict) -> None:
    RAW.write_text(json.dumps(rec, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")


def patched(self, body):
    _calls["n"] += 1
    rec = {"call": _calls["n"], "at": S._now(), "request_body_sha256":
           __import__("hashlib").sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                                    separators=(",", ":")).encode()).hexdigest()}
    try:
        status, payload = _orig(self, body)
    except Exception as exc:
        rec.update({"state": "exception", "error_type": type(exc).__name__, "repr": repr(exc)[:2000]})
        _dump(rec)
        raise
    rec.update({"state": "returned", "http_status": status,
                "payload_type": type(payload).__name__, "payload": payload})
    _dump(rec)
    return status, payload


MiniMaxClient.post_video = patched

client = MiniMaxClient(api_key_provider=SeedanceCredentialStore().read)
try:
    result = S.stage_b_submit_once(project_root=ROOT, upload_preview_path=PREVIEW,
                                   approval_path=APPROVAL, client=client)
except S.UrlSubmissionError as exc:
    print(json.dumps({"state": "blocked", "error": str(exc)}, ensure_ascii=False))
    print("原始响应已落盘:", RAW if RAW.exists() else "（未产生，失败在客户端之前）")
    raise SystemExit(1)

print(json.dumps(result, ensure_ascii=False, indent=2))
print("原始响应:", RAW)
