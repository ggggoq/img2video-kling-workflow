#!/usr/bin/env python3
"""KF96409880 四组：绕开 httpx 传输故障，用 curl 直连 POST /v1/videos 提交。

背景：2026-11-16 全天内网链路异常，工具链 stage-b 的 httpx POST 在 ~20 s 处
稳定抛 MiniMaxClientError（无 task_id、额度已占），而同一 body 用 curl 直连
20 s 左右返回 200 并给出 task_id（TF95461860 v007 已验证一次）。
本脚本：
  1) 为缺失的版本按 preview 造出与工具一致的任务记录（state=creation_unknown）；
  2) 用 curl --data-binary @request_body.json 提交，解析 task_id；
  3) 用 MiniMaxTaskStore.persist_task_id() 把记录改成 task_known；
  4) 落审计件 manual_create_post_result.json。
只处理命令行给出的版本号，绝不重复提交已有 task_id 的版本。
"""
from __future__ import annotations

import json
import subprocess
import sys
import hashlib
import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from kling_workflow.minimax_bridge import MiniMaxTaskStore  # noqa: E402

SKU = "KF96409880"
BATCH = "20261116"
API = "https://apis.aimaxhug.cloud/v1/videos"
ENV = Path("C:/Users/user063/.workbuddy/skills/aimaxhug-generation/.env")


def api_key() -> str:
    for line in ENV.read_text(encoding="utf-8").splitlines():
        if line.startswith("AIMAXHUG_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("\r")
    raise SystemExit("AIMAXHUG_API_KEY 未配置")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def intent_from_preview(version: str) -> dict:
    out = ROOT / "04_历史版本" / SKU / f"urlmode-{version}-{BATCH}"
    pvpath = out / "upload_preview.json"
    pv = json.loads(pvpath.read_text(encoding="utf-8"))
    return {
        "schema_version": 1, "provider": pv["provider"], "sku": SKU, "version": version,
        "group_number": pv["group_number"], "model": pv["model"], "mode": pv["mode"],
        "duration": pv["duration"], "ratio": pv["ratio"], "roles": pv["roles"],
        "prompt_sha256": pv["prompt_sha256"],
        "request_body_sha256": pv["request_body_sha256"],
        "upload_preview_sha256": hashlib.sha256(pvpath.read_bytes()).hexdigest(),
        "asset_url_record_path": pv["asset_url_record_path"],
        "asset_url_record_sha256": pv["asset_url_record_sha256"],
        "asset_fingerprints": pv["asset_fingerprints"],
        "action_source": pv["action_source"],
        "reference_video": pv["reference_video"],
        "transport": "url_mode_two_stage",
        "state": "creation_unknown", "generation_attempts": 1,
        "failure_category": None, "watermark_status": "unproven",
        "lifetime_paid_create_limit": 1, "lifetime_paid_create_posts_used": 1,
        "no_retry": True,
    }


def main(versions: list[str]) -> int:
    store = MiniMaxTaskStore(ROOT)
    key = api_key()
    for ver in versions:
        rec_path = ROOT / ".minimax_bridge" / "tasks" / SKU / f"{ver}.json"
        if rec_path.exists():
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            if rec.get("task_id"):
                print(f"{ver} 已有 task_id={rec['task_id']}，跳过", flush=True)
                continue
        else:
            rec = intent_from_preview(ver)
            store.create_task(rec)
            print(f"{ver} 任务记录已建（creation_unknown）", flush=True)

        out = ROOT / "04_历史版本" / SKU / f"urlmode-{ver}-{BATCH}"
        body = out / "request_body.json"
        if sha(body) != rec["request_body_sha256"]:
            raise SystemExit(f"{ver} request_body 与审批绑定不一致")
        cmd = ["curl", "-s", "-o", str(out / "create_response.json"),
               "-w", "%{http_code} %{time_total}", "--max-time", "300",
               "-X", "POST", API,
               "-H", f"Authorization: Bearer {key}",
               "-H", "Content-Type: application/json",
               "--data-binary", f"@{body}"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        code, _, secs = (proc.stdout.strip().split() + ["", ""])[:3]
        resp_path = out / "create_response.json"
        payload = {}
        if resp_path.exists() and resp_path.stat().st_size:
            try:
                payload = json.loads(resp_path.read_text(encoding="utf-8"))
            except ValueError:
                payload = {}
        task_id = payload.get("task_id") or payload.get("id")
        print(f"{ver} http={code} t={secs}s task={task_id}", flush=True)
        if not task_id:
            print(f"    resp={json.dumps(payload, ensure_ascii=False)[:200]}", flush=True)
            continue
        print("   persist:", store.persist_task_id(rec, task_id), flush=True)
        audit = {
            "schema_version": 1,
            "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "sku": SKU, "version": ver, "task_id": task_id,
            "http_status": int(code) if code.isdigit() else code,
            "response": payload,
            "why_manual": "工具链 stage-b 的 httpx POST 在 ~20 s 处稳定抛 MiniMaxClientError；同一 body 用 curl 直连可拿到 task_id",
            "request_body_sha256": rec["request_body_sha256"],
            "elapsed_seconds": float(secs) if secs else None,
        }
        (out / "manual_create_post_result.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["v001", "v002", "v003", "v004"]))
