import json
import os
from pathlib import Path
import subprocess
import sys

import httpx
import pytest

from kling_workflow.client import KlingClient, KlingError
from kling_workflow.minimax_client import API_BASE, MiniMaxClient, MiniMaxClientError


def test_post_and_query_use_only_fixed_aimaxhug_routes_and_canonical_body():
    seen = []

    def handler(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, headers={"set-cookie": "session=private"},
                                  json={"task_id": "task_1", "status": "queued"})
        return httpx.Response(404, json={"error": "not found"})

    client = MiniMaxClient(api_key_provider=lambda: "in-memory-test-key",
                           transport=httpx.MockTransport(handler))
    body = {"model": "minimax-h3-2k", "prompt": "完整提示词", "duration": 10,
            "ratio": "9:16", "referenceImages": ("data:image/png;base64,YQ==",)}

    status, result = client.post_video(body)
    query_status, _ = client.get_task("minimax-h3-2k", "task_1")

    assert (status, result["task_id"]) == (200, "task_1")
    assert query_status == 404
    assert [request.url for request in seen] == [
        httpx.URL("https://apis.aimaxhug.cloud/v1/videos"),
        httpx.URL("https://apis.aimaxhug.cloud/v1/videos/minimax-h3-2k/task_1"),
    ]
    assert json.loads(seen[0].content) == {**body, "referenceImages": ["data:image/png;base64,YQ=="]}
    assert all(request.headers["authorization"] == "Bearer in-memory-test-key" for request in seen)
    assert all(request.headers.get("cookie") is None for request in seen)
    client.close()


def test_legacy_environment_override_cannot_restore_com_video_host():
    environment = os.environ.copy()
    environment["AIMAXHUG_API_BASE"] = "https://apis.aimaxhug.com"
    project_root = Path(__file__).resolve().parents[1]

    result = subprocess.run(
        [sys.executable, "-c", "from kling_workflow.minimax_client import API_BASE; print(API_BASE)"],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == "https://apis.aimaxhug.cloud"


def test_query_model_and_task_id_are_validated_before_network():
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client = MiniMaxClient(api_key_provider=lambda: "in-memory-test-key",
                           transport=httpx.MockTransport(handler))
    with pytest.raises(MiniMaxClientError):
        client.get_task("muse-video-pro", "task_1")
    with pytest.raises(MiniMaxClientError):
        client.get_task("minimax-h3-2k", "../task_1")
    assert not called
    client.close()


def test_candidate_download_reuses_public_ip_pinned_https_downloader(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "video/mp4", "content-length": "7"},
                              content=b"mp4data")

    safe_downloader = KlingClient(
        api_key_provider=lambda: "unused-for-public-download",
        download_transport=httpx.MockTransport(handler),
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    client = MiniMaxClient(api_key_provider=lambda: "unused",
                           transport=httpx.MockTransport(lambda _request: httpx.Response(200)),
                           downloader=safe_downloader)
    target = tmp_path / ".minimax_bridge" / "candidates" / "JF96463785" / "v001-task.mp4"
    target.parent.mkdir(parents=True)
    returned = client.download_candidate("https://media.example.net/video.mp4", target,
                                         allowed_root=tmp_path / ".minimax_bridge")
    assert returned == target
    assert target.read_bytes() == b"mp4data"
    assert seen[0].url.host == "93.184.216.34"
    assert seen[0].headers["host"] == "media.example.net"

    with pytest.raises(MiniMaxClientError):
        client.download_candidate("http://127.0.0.1/evil.mp4", target.with_name("bad.mp4"),
                                  allowed_root=tmp_path / ".minimax_bridge")
    safe_downloader.close()
    client.close()


@pytest.mark.parametrize(
    ("error_type", "category"),
    [
        (httpx.ConnectTimeout, "connect_timeout"),
        (httpx.ConnectError, "connect_error"),
        (httpx.ReadTimeout, "read_timeout"),
        (httpx.WriteTimeout, "write_timeout"),
        (httpx.RemoteProtocolError, "protocol_error"),
        (RuntimeError, "other_transport_error"),
    ],
)
def test_post_reports_safe_transport_category_and_does_not_retry(error_type, category):
    requests = []
    sensitive_error = (
        "Authorization: Bearer private-test-secret "
        "https://private.example/path?signature=private-query"
    )

    def handler(request):
        requests.append(request)
        raise error_type(sensitive_error)

    client = MiniMaxClient(
        api_key_provider=lambda: "private-client-key",
        transport=httpx.MockTransport(handler),
    )
    body = {"model": "minimax-h3-2k", "prompt": "p", "duration": 10,
            "ratio": "9:16", "referenceImages": ()}

    with pytest.raises(MiniMaxClientError) as caught:
        client.post_video(body)

    assert caught.value.kind == category
    assert caught.value.stage == "send"
    assert len(requests) == 1
    assert "private-test-secret" not in str(caught.value)
    assert "private-client-key" not in str(caught.value)
    assert "private-query" not in str(caught.value)
    client.close()
