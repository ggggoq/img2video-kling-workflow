from __future__ import annotations

import httpx
import pytest

from kling_workflow.feishu_client import (
    FeishuClient,
    FeishuPermissionError,
    FeishuRateLimitError,
    FeishuUnknownOutcome,
)


def _token_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={"code": 0, "tenant_access_token": "tenant-secret-token", "expire": 7200},
    )


def test_list_records_follows_pages_with_tenant_token_and_never_logs_credentials(caplog):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/tenant_access_token/internal"):
            return _token_response()
        if request.url.path.endswith("/records") and request.url.params.get("page_token") is None:
            return httpx.Response(
                200,
                json={"code": 0, "data": {"items": [{"record_id": "r1", "fields": {"任务编号": "T-1"}}], "has_more": True, "page_token": "next"}},
            )
        if request.url.path.endswith("/records"):
            return httpx.Response(
                200,
                json={"code": 0, "data": {"items": [{"record_id": "r2", "fields": {"任务编号": "T-2"}}], "has_more": False}},
            )
        raise AssertionError(f"Unexpected fake request path: {request.url.path}")

    client = FeishuClient("app-id-private", "app-secret-private", transport=httpx.MockTransport(handler))
    records = client.list_records("app-token", "table-id")

    assert [record["record_id"] for record in records] == ["r1", "r2"]
    assert len([request for request in requests if request.url.path.endswith("/records")]) == 2
    assert requests[0].read().decode("utf-8").find("app-secret-private") >= 0
    assert requests[1].headers["Authorization"] == "Bearer tenant-secret-token"
    assert "app-secret-private" not in caplog.text
    assert "tenant-secret-token" not in caplog.text
    client.close()


def test_create_record_unknown_outcome_is_not_retried():
    write_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal write_attempts
        if request.url.path.endswith("/tenant_access_token/internal"):
            return _token_response()
        if request.method == "POST" and request.url.path.endswith("/records"):
            write_attempts += 1
            raise httpx.ReadTimeout("connection dropped after request")
        raise AssertionError(f"Unexpected fake request: {request.method} {request.url.path}")

    client = FeishuClient("app", "secret", transport=httpx.MockTransport(handler))
    with pytest.raises(FeishuUnknownOutcome):
        client.create_record("app-token", "table-id", {"任务编号": "T-1"})

    assert write_attempts == 1
    client.close()


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [(403, FeishuPermissionError), (429, FeishuRateLimitError)],
)
def test_write_permission_and_rate_limit_responses_are_not_retried(status_code, error_type):
    writes = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal writes
        if request.url.path.endswith("/tenant_access_token/internal"):
            return _token_response()
        if request.method == "POST" and request.url.path.endswith("/records"):
            writes += 1
            return httpx.Response(status_code, json={"code": status_code, "msg": "do not expose response body"})
        raise AssertionError(f"Unexpected fake request: {request.method} {request.url.path}")

    client = FeishuClient("app", "secret", transport=httpx.MockTransport(handler))
    with pytest.raises(error_type) as captured:
        client.create_record("app-token", "table-id", {"任务编号": "T-1"})

    assert writes == 1
    assert "do not expose response body" not in str(captured.value)
    client.close()


def test_attachment_upload_and_download_use_open_api_media_routes(tmp_path):
    media = tmp_path / "sample.bin"
    media.write_bytes(b"offline-media-bytes")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/tenant_access_token/internal"):
            return _token_response()
        if request.method == "POST" and request.url.path.endswith("/medias/upload_all"):
            assert b"offline-media-bytes" in request.read()
            return httpx.Response(200, json={"code": 0, "data": {"file_token": "file-token-1"}})
        if request.method == "GET" and request.url.path.endswith("/medias/file-token-1/download"):
            return httpx.Response(200, content=b"downloaded-media")
        raise AssertionError(f"Unexpected fake request: {request.method} {request.url.path}")

    client = FeishuClient("app", "secret", transport=httpx.MockTransport(handler))
    token = client.upload_attachment(media, "app-token")
    downloaded = client.download_attachment(token)

    assert token == "file-token-1"
    assert downloaded == b"downloaded-media"
    assert len(requests) == 3
    client.close()
