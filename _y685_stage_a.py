#!/usr/bin/env python3
"""YF95460685 五组 Stage A：写审批文件 → 上传冻结（不发起 create POST）。

Stage B（付费）不在本脚本内，须主管当前消息授权后单独执行。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKU = "YF95460685"
MODEL = "minimax-h3-pro-768p"
ROLES = ["model_image", "reverse_worn", "front_flat", "action_storyboard"]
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
    only = sys.argv[1:] or [f"v{i:03d}" for i in range(1, 6)]
    for ver in only:
        g = int(ver[1:])
        manifest = ROOT / ".minimax_bridge" / "manifests" / SKU / f"{ver}.json"
        approval = LOG / f"stage_a_approval_{ver}.json"
        outdir = LOG / f"stage_a_{ver}"
        # 不可覆盖保护（2026-11-11 19:06 加）：已出片的组禁止重跑；输出目录已存在也不静默跳过，
        # 否则"以为跑了 Stage A、其实 skip 了"会直接导致拿旧 URL 去提交付费 POST。
        receipt = ROOT / ".minimax_bridge" / "receipts" / SKU / f"{ver}.json"
        if receipt.exists():
            raise SystemExit(f"[{ver}] 已有成功回执 {receipt.relative_to(ROOT)}，禁止重跑 Stage A 覆盖历史记录")
        if outdir.exists():
            raise SystemExit(
                f"[{ver}] Stage A 输出目录已存在：{outdir.relative_to(ROOT)}\n"
                f"       旧记录不可覆盖，也不静默跳过。先归档到 04_历史版本/{SKU}/交付归档/<批次>/ 再重跑。"
            )
        data = {
            "schema_version": 1,
            "decision": "approved_stage_a_upload_only",
            "approved_by_supervisor": True,
            "stage_a_upload_authorized": True,
            "generation_submission_authorized": False,
            "sku": SKU,
            "version": ver,
            "group_number": g,
            "model": MODEL,
            "manifest_sha256": sha(manifest),
            "roles": ROLES,
            "compress_media": False,
            "submit_url_tool_sha256": sha(TOOL),
            "lifetime_paid_create_limit": 1,
            "lifetime_paid_create_posts_used": 0,
            "no_retry": True,
            "reviewer": f"主管（2026-11-11 18:05 指令「用最新的规则生成YF95460685」）{SKU}-{ver}",
            "note": "Stage A 仅上传素材并冻结请求字节，不发起 create POST。",
        }
        approval.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[{ver}] approval written, manifest_sha={data['manifest_sha256'][:12]}")
        r = subprocess.run([str(PY), "tools/submit_url_mode.py", "stage-a",
                            "--manifest", str(manifest.relative_to(ROOT)),
                            "--approval-file", str(approval.relative_to(ROOT)),
                            "--output-dir", str(outdir.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True)
        print(f"[{ver}] rc={r.returncode}")
        print((r.stdout or "").strip()[-800:])
        if r.returncode != 0:
            print((r.stderr or "").strip()[-1200:])
            return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
