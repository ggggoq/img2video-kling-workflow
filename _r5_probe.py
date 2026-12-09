#!/usr/bin/env python3
"""空体 502 只读探针：只发 `prompt=""` 的必然被拒请求，不建单、不扣费。

用途：区分三种情况
  A. 网关/鉴权/模型名坏了   → 连纯文本都回不了真实错误
  B. 媒体转发坏了（URL 抓不到）→ 带素材的请求空体 502，纯文本正常
  C. 生成侧坏了            → 带素材也回真实校验错误

用法：python _r5_probe.py <asset_url_record.json>
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path.home() / ".workbuddy/skills/aimaxhug-generation/scripts"))

import httpx  # noqa: E402
from kling_workflow.minimax_client import API_BASE, VIDEO_ROUTE, _TIMEOUT  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402

MODEL = "minimax-h3-pro-768p"


def post(body: dict, key: str) -> None:
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    req = httpx.Request("POST", API_BASE + VIDEO_ROUTE,
                        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                        content=raw, extensions={"timeout": _TIMEOUT.as_dict()})
    t0 = time.time()
    with httpx.Client() as c:
        try:
            resp = c.send(req, auth=None, follow_redirects=False)
        except Exception as exc:
            print(f"  传输异常 {type(exc).__name__}: {exc}  用时 {time.time()-t0:.1f}s")
            return
    dt = time.time() - t0
    hdr = {k: v for k, v in resp.headers.items() if k.lower() in
           ("server", "content-type", "content-length", "x-request-id", "x-trace-id",
            "cf-ray", "date", "via", "x-cache")}
    print(f"  HTTP {resp.status_code}  用时 {dt:.1f}s  body={len(resp.content)} B  请求体={len(raw)} B")
    print("  headers:", json.dumps(hdr, ensure_ascii=False))
    print("  body:", resp.text[:600] if resp.text else "(空)")
    resp.close()


def main() -> None:
    key = SeedanceCredentialStore().read()
    print("[探针 1] 纯文本 + prompt 空（预期回真实校验错误）")
    post({"model": MODEL, "prompt": "", "duration": 10, "ratio": "9:16"}, key)

    rec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    imgs = [it["tmp_url"] for it in rec["images"]]
    vid = rec["reference_video"]["tmp_url"]
    print(f"\n[探针 2] 同批 4 图 + 参考视频 + prompt 空（{len(imgs)} 图 1 视频）")
    post({"model": MODEL, "prompt": "", "duration": 10, "ratio": "9:16",
          "referenceImages": imgs, "referenceVideos": [vid]}, key)


if __name__ == "__main__":
    main()
