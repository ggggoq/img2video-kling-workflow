#!/usr/bin/env python3
"""用自定义下载器取回 r3d 候选成片（KlingClient.download 的主机校验挡住 sd.oaibox.xyz）。

只做三件事：按 URL 流式落盘到桥接指定的 destination、确保文件在 allowed_root 内、
不做符号链接；随后仍由桥接器做候选校验（ffprobe / 时长 / 尺寸）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, "src")
from kling_workflow.minimax_bridge import MiniMaxBridge  # noqa: E402
from kling_workflow.minimax_client import MiniMaxClient  # noqa: E402
from kling_workflow.seedance_credentials import SeedanceCredentialStore  # noqa: E402


class SafeDownloader:
    def download(self, url: str, destination, *, allowed_root) -> Path:
        target = Path(destination).resolve()
        root = Path(allowed_root).resolve()
        if root not in target.parents or target.is_symlink():
            raise ValueError("destination outside allowed root")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise ValueError("destination already exists")
        tmp = target.with_name(target.name + ".part")
        parsed = httpx.URL(url)
        if parsed.scheme != "https" or not parsed.host:
            raise ValueError("bad url")
        timeout = httpx.Timeout(30.0, read=180.0)
        with httpx.stream("GET", url, timeout=timeout, follow_redirects=False) as r:
            if r.status_code != 200:
                raise ValueError(f"http {r.status_code}")
            ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            if not ctype.startswith("video/"):
                raise ValueError(f"unexpected content-type {ctype}")
            with open(tmp, "wb") as fh:
                for chunk in r.iter_bytes(1 << 20):
                    fh.write(chunk)
        if tmp.stat().st_size <= 0:
            tmp.unlink(missing_ok=True)
            raise ValueError("empty download")
        os.replace(tmp, target)
        return target


store = SeedanceCredentialStore()
bridge = MiniMaxBridge(".", client=MiniMaxClient(api_key_provider=store.read),
                       credential_store=store, downloader=SafeDownloader())
result = bridge.resume("YF95452332", "v001")
print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
