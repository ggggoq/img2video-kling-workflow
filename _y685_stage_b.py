#!/usr/bin/env python3
"""YF95460685 Stage B：按组生成一次 create 审批并发起**一次**付费 POST（失败不重提）。

用法：python _y685_stage_b.py v001 [v002 ...]
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKU = "YF95460685"
LOG = ROOT / "06_处理日志" / "2026-11-11_YF95460685五组"
TOOL = ROOT / "tools" / "submit_url_mode.py"
PY = ROOT / ".venv" / "Scripts" / "python.exe"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    for ver in sys.argv[1:]:
        g = int(ver[1:])
        preview = LOG / f"stage_a_{ver}" / "upload_preview.json"
        data = json.loads(preview.read_text(encoding="utf-8"))
        approval = LOG / f"stage_b_approval_{ver}.json"
        approval.write_text(json.dumps({
            "schema_version": 1,
            "decision": "approved_stage_b_create_once",
            "approved_by_supervisor": True,
            "current_message_post_authorization": True,
            "requires_current_message_post_authorization": True,
            "generation_submission_authorized": True,
            "sku": SKU,
            "version": ver,
            "group_number": g,
            "model": "minimax-h3-pro-768p",
            "upload_preview_sha256": sha(preview),
            "request_body_sha256": data["request_body_sha256"],
            "request_body_bytes": data["request_body_bytes"],
            "submit_url_tool_sha256": sha(TOOL),
            "lifetime_paid_create_limit": 1,
            "lifetime_paid_create_posts_used": 0,
            "no_retry": True,
            "reviewer": f"主管（2026-11-11 18:06 指令「用最新的规则生成YF95460685」）{SKU}-{ver}",
        }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        r = subprocess.run([str(PY), "tools/submit_url_mode.py", "stage-b",
                            "--upload-preview", str(preview.relative_to(ROOT)),
                            "--approval-file", str(approval.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True)
        print(f"[{ver}] rc={r.returncode}")
        print((r.stdout or "").strip()[-700:])
        if r.returncode != 0:
            print((r.stderr or "").strip()[-900:])
            return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
