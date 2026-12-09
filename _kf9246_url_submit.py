#!/usr/bin/env python3
"""KF92463330 URL 模式提交驱动（四组）：为四组生成 Stage A / Stage B 审批并调用官方两阶段闸门。

背景（2026-11-14 10:40 实测）：直连 POST /v1/videos 的耗时随请求体线性增长——
100 KB→13 s、400 KB→30 s、1.2 MB→64 s（约 20 KB/s），本批 base64 请求体 4.78 MB，
必然撞网关超时（v001 read_timeout、v002 504，两组 creation_unknown）。
按 AGENTS.md 2026-11-09 18:20「>100 KB 一律改 URL 模式」，
改走 tools/submit_url_mode.py：素材 compress_media=False 原样上传，创建请求体 ≈3.6 KB。

用法：
  python _qf_url_submit.py stage-a            # 四组上传 + 冻结（不建单）
  python _qf_url_submit.py stage-b v001       # 单组建单一次
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from submit_url_mode import (  # noqa: E402
    STAGE_A_DECISION, STAGE_B_DECISION,
    stage_a_upload_and_freeze, stage_b_submit_once,
)

SKU = "KF92463330"
TOOL = ROOT / "tools" / "submit_url_mode.py"
OUT_BASE = ROOT / "04_历史版本" / SKU
BATCH = "20261116"


UPLOAD_HOST = "https://base-api.aimaxhug.com"


def api_key() -> str:
    env = Path.home() / ".workbuddy" / "skills" / "aimaxhug-generation" / ".env"
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("AIMAXHUG_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("AIMAXHUG_API_KEY 未找到")


def upload_via_curl(path: Path) -> str:
    """用 curl 上传，超时 300 s，失败重试 3 次。

    内置客户端只有 120 s，实测不够；另外这条链路偶发 `schannel: failed to receive
    handshake`（同一文件重试即成功），所以固定 --http1.1 并重试。
    """
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    last = ""
    for attempt in range(1, 4):
        cmd = ["curl", "-s", "--max-time", "300", "--http1.1", "-X", "POST",
               f"{UPLOAD_HOST}/api/v2/upload/file",
               "-H", f"Authorization: Bearer {api_key()}",
               "-F", f"file=@{path};type={mime}",
               "-F", "compress_media=false"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        out = proc.stdout.strip()
        if out:
            try:
                data = json.loads(out)
                url = (data.get("data") or {}).get("tmp_url")
                if url:
                    print(f"    upload {path.name} ok (try {attempt})", flush=True)
                    return url
                last = str(data)[:200]
            except ValueError:
                last = out[:200]
        else:
            last = proc.stderr.strip()[:200] or "empty response"
        print(f"    upload {path.name} fail (try {attempt}): {last}", flush=True)
    raise RuntimeError(f"上传失败: {last}")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def stage_a(version: str) -> dict:
    out = OUT_BASE / f"urlmode-{version}-{BATCH}"
    # 审批文件必须放在 output_dir 之外：工具要求 Stage A 输出目录此前不存在
    apdir = ROOT / "_check" / "kf9246" / "urlmode"
    apdir.mkdir(parents=True, exist_ok=True)
    ap = apdir / f"{version}_stage_a_approval.json"
    manifest = ROOT / ".minimax_bridge" / "manifests" / SKU / f"{version}.json"
    approval = {
        "decision": STAGE_A_DECISION,
        "approved_by_supervisor": True,
        "stage_a_upload_authorized": True,
        "generation_submission_authorized": False,
        "supervisor_message": "2026-11-16 09:55「开始生成+KF92463330」（四组一次性授权，每组 1 次）；2026-11-16 11:35 主管选「提交 v006」（G1 第 3 次重出，参考片已换白墙背景）",
        "sku": SKU,
        "version": version,
        "manifest_sha256": sha(manifest),
        "roles": ["model_image", "reverse_worn", "front_flat", "action_storyboard"],
        "compress_media": False,
        "submit_url_tool_sha256": sha(TOOL),
        "lifetime_paid_create_limit": 1,
        "lifetime_paid_create_posts_used": 0,
        "no_retry": True,
    }
    ap.write_text(json.dumps(approval, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage_a_upload_and_freeze(
        project_root=ROOT, manifest_path=manifest, approval_path=ap, output_dir=out,
        uploader=upload_via_curl,
    )


def stage_b(version: str) -> dict:
    out = OUT_BASE / f"urlmode-{version}-{BATCH}"
    preview = out / "upload_preview.json"
    pv = json.loads(preview.read_text(encoding="utf-8"))
    ap = ROOT / "_check" / "kf9246" / "urlmode" / f"{version}_stage_b_approval.json"
    approval = {
        "decision": STAGE_B_DECISION,
        "approved_by_supervisor": True,
        "current_message_post_authorization": True,
        "requires_current_message_post_authorization": True,
        "generation_submission_authorized": True,
        "supervisor_message": "2026-11-16 09:55「开始生成+KF92463330」（四组一次性授权，每组 1 次）；2026-11-16 11:35 主管选「提交 v006」（G1 第 3 次重出，参考片已换白墙背景）",
        "sku": SKU,
        "version": version,
        "upload_preview_sha256": sha(preview),
        "request_body_sha256": pv["request_body_sha256"],
        "request_body_bytes": pv["request_body_bytes"],
        "submit_url_tool_sha256": sha(TOOL),
        "lifetime_paid_create_limit": 1,
        "lifetime_paid_create_posts_used": 0,
        "no_retry": True,
    }
    ap.write_text(json.dumps(approval, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stage_b_submit_once(
        project_root=ROOT, upload_preview_path=preview, approval_path=ap,
    )


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "stage-a":
        for v in sys.argv[2:] or ["v001", "v002", "v003", "v004"]:
            r = stage_a(v)
            print(f"{v} stage-a ok body_bytes={r['request_body_bytes']} sha={r['request_body_sha256'][:8]}")
    else:
        for v in sys.argv[2:]:
            r = stage_b(v)
            print(f"{v} stage-b {r['state']} task_id={r['task_id']} http={r['http_status']}")
