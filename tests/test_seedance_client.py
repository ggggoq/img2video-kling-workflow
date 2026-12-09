"""Offline adapter contract tests; result fixtures are NOT verified vendor schemas."""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import socket
import traceback

import httpx
import pytest

from kling_workflow.client import KlingClient, KlingError, NetworkUnknownOutcome, RemoteTask, RemoteVideo


MODEL = "seedance2-0-pro-2"
STANDARD_MODEL = "Seedance-2.0-pro"
KEY = "fake-seedance-secret"
URL = "https://cdn.example.org/video.mp4?sig=fake-private"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Real network or DNS is forbidden")
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


def adapter():
    assert importlib.util.find_spec("kling_workflow.seedance_client") is not None, "Seedance adapter is not implemented"
    return importlib.import_module("kling_workflow.seedance_client")


def payload(**changes):
    return {"model": MODEL, "prompt": "假提示词，仅本地测试", "duration": 8,
            "aspect_ratio": "9:16", "resolution": "720p", **changes}


def standard_payload(**changes):
    return {
        "model": STANDARD_MODEL,
        "prompt": "@image1 的人物参考 @video1 的动作展示服装",
        "duration": 8,
        "aspect_ratio": "9:16",
        "resolution": "720p",
        "image_url": "data:image/png;base64,YWJj",
        "reference_image_urls": ["https://media.example.org/scene.jpg"],
        "reference_videos": ["https://media.example.org/action.mp4"],
        **changes,
    }


@pytest.fixture
def make_client():
    clients = []
    def make(response=None, handler=None, **options):
        requests = []
        def record(request):
            requests.append(request)
            if handler:
                return handler(request)
            return httpx.Response(200, json=response if response is not None else {"task_id": "task-1"})
        options.setdefault("api_key_provider", lambda: KEY)
        options.setdefault("model", MODEL)
        options.setdefault("download_transport", httpx.MockTransport(lambda r: pytest.fail("Unexpected download")))
        options.setdefault("host_resolver", lambda host: ["93.184.216.34"])
        client = adapter().SeedanceClient(api_transport=httpx.MockTransport(record), **options)
        clients.append(client)
        return client, requests
    yield make
    for client in clients:
        client.close()


@pytest.mark.parametrize("model", [MODEL, "seedance-fast-2"])
@pytest.mark.parametrize("id_field", ["task_id", "id"])
def test_create_uses_new_fixed_route_bearer_json_and_submitted(make_client, model, id_field):
    client, requests = make_client({id_field: "task-1", "message": KEY}, model=model)
    body = payload(model=model, images=["https://media.example.org/a.jpg", "data:image/png;base64,YWJj"],
                   referenceVideos=["http://media.example.org/a.mp4"], referenceAudios=["https://media.example.org/a.mp3"])
    result = client.create_video(body)
    assert isinstance(result, RemoteTask)
    assert (result.task_id, result.status, result.external_task_id, result.message) == ("task-1", "submitted", None, "")
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://apis.aimaxhug.cloud/v1/videos"
    assert request.headers["authorization"] == "Bearer " + KEY
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == body
    assert request.extensions["timeout"] == {
        "connect": 30.,
        "read": 180.,
        "write": 30.,
        "pool": 30.,
    }
    assert KEY not in repr(result)


def test_standard_seedance_payload_uses_documented_snake_case_media_fields(
    make_client,
):
    body = standard_payload()
    client, requests = make_client(
        {"task_id": "task-standard", "status": "queued"},
        model=STANDARD_MODEL,
    )

    adapter().validate_payload(body)
    result = client.create_video(body)

    assert (result.task_id, result.status) == ("task-standard", "submitted")
    assert json.loads(requests[0].content) == body


@pytest.mark.parametrize(
    "status,expected",
    [("queued", "submitted"), ("SUCCESS", "succeed")],
)
def test_standard_seedance_query_normalizes_documented_statuses(
    make_client, status, expected
):
    client, requests = make_client({"status": status}, model=STANDARD_MODEL)

    result = client.query_video(task_id="task-standard")

    assert (result.task_id, result.status) == ("task-standard", expected)
    assert requests[0].extensions["timeout"] == {
        "connect": 30.,
        "read": 30.,
        "write": 30.,
        "pool": 30.,
    }
    assert str(requests[0].url).endswith(
        "/v1/videos/Seedance-2.0-pro/task-standard"
    )


@pytest.mark.parametrize("changes", [
    {"model": "kling-v3"}, {"model": []}, {"prompt": " "}, {"prompt": 3},
    {"duration": True}, {"duration": "8"}, {"duration": 8.0}, {"duration": 3}, {"duration": 16},
    {"aspect_ratio": "auto"}, {"ratio": "16:9"}, {"resolution": True}, {"resolution": 721},
    {"resolution": 480}, {"resolution": 720}, {"resolution": 1080},
    {"resolution": "480"}, {"resolution": "720"}, {"resolution": "1080"}, {"resolution": "720P"},
    {"seconds": 7}, {"seconds": "8"}, {"seconds": True},
    {"images": ["https://example.org/a"] * 10}, {"images": "https://example.org/a"},
    {"images": ["data:image/png;base64,!!!"]}, {"images": ["data:text/plain;base64,YWJj"]},
    {"images": ["file:///private.jpg"]}, {"images": ["https://user:password@example.org/a"]},
    {"referenceVideos": ["https://example.org/a"] * 4}, {"referenceAudios": ["https://example.org/a"] * 4},
    {"referenceVideos": ["data:video/mp4;base64,YWJj"]}, {"referenceAudios": ["http://127.0.0.1/a"]},
    {"referenceVideos": ["http://[::1]/a"]}, {"referenceVideos": ["http://localhost/a"]},
    {"referenceVideos": ["http://192.168.1.2/a"]}, {"referenceVideos": ["http://2130706433/a"]},
    {"referenceVideos": ["http://media.local/a"]}, {"referenceVideos": ["https://example.org\\@127.0.0.1/a"]},
    {"external_task_id": "run-1"}, {"callback_url": "https://example.org"},
])
def test_invalid_payload_rejected_locally_before_key_or_post(make_client, changes):
    client, requests = make_client(api_key_provider=lambda: pytest.fail("Must validate before credentials"))
    with pytest.raises(KlingError):
        adapter().validate_payload(payload(**changes))
    with pytest.raises(KlingError):
        client.create_video(payload(**changes))
    assert requests == []


@pytest.mark.parametrize("missing", ["model", "prompt", "duration", "aspect_ratio", "resolution"])
def test_required_fields(missing):
    body = payload()
    del body[missing]
    with pytest.raises(KlingError):
        adapter().validate_payload(body)


@pytest.mark.parametrize("duration", [4, 15])
@pytest.mark.parametrize("ratio", ["16:9", "9:16", "1:1"])
@pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
def test_local_validator_accepts_boundaries_alias_and_media_limits(duration, ratio, resolution):
    body = payload(duration=duration, resolution=resolution, ratio=ratio,
                   images=["data:image/jpeg;base64,YWJj"] * 9,
                   referenceVideos=["https://media.example.org/v"] * 3,
                   referenceAudios=["http://media.example.org/a"] * 3)
    del body["aspect_ratio"]
    before = json.dumps(body)
    adapter().validate_payload(body)
    assert json.dumps(body) == before


@pytest.mark.parametrize("keep_duration", [False, True])
def test_seconds_alias_is_validated_and_normalized_without_mutating_payload(make_client, keep_duration):
    body = payload(seconds=8)
    if not keep_duration:
        del body["duration"]
    before = json.dumps(body)
    adapter().validate_payload(body)
    client, requests = make_client()
    client.create_video(body)
    sent = json.loads(requests[0].content)
    assert sent["duration"] == 8
    assert "seconds" not in sent
    assert json.dumps(body) == before


@pytest.mark.parametrize("seconds", [3, 16, 8.0, "8", True])
def test_seconds_alias_obeys_integer_duration_limits(seconds):
    body = payload(seconds=seconds)
    del body["duration"]
    with pytest.raises(KlingError):
        adapter().validate_payload(body)


def test_model_mismatch_and_invalid_constructor_are_local(make_client):
    client, requests = make_client(api_key_provider=lambda: pytest.fail("No credential access"))
    with pytest.raises(KlingError):
        client.create_video(payload(model="seedance-fast-2"))
    with pytest.raises(KlingError):
        make_client(model="other")
    assert requests == []


@pytest.mark.parametrize("response", [
    {}, [], {"task_id": ""}, {"id": True}, {"id": "../bad"}, {"id": KEY},
    {"task_id": "task-1", "id": "different"}, {"task_id": "task-1", "data": {"id": "different"}},
])
def test_ambiguous_creation_response_is_unknown_without_retry(make_client, response):
    client, requests = make_client(response)
    with pytest.raises(NetworkUnknownOutcome) as caught:
        client.create_video(payload())
    assert len(requests) == 1
    assert "Aimaxhug" in str(caught.value)
    assert "external_task_id" not in str(caught.value)
    assert "可灵" not in str(caught.value)
    assert KEY not in str(caught.value)


@pytest.mark.parametrize("mode", ["timeout", "connect", "bad-json", 408, 500, 503])
def test_post_unknown_outcome_is_safe_and_never_retried(make_client, mode, caplog):
    def handler(request):
        if mode in {"timeout", "connect"}:
            error = httpx.ReadTimeout if mode == "timeout" else httpx.ConnectError
            raise error(KEY + URL + "假提示词，仅本地测试", request=request)
        return httpx.Response(200 if mode == "bad-json" else mode, text=KEY + URL)
    caplog.set_level(logging.DEBUG)
    client, requests = make_client(handler=handler)
    with pytest.raises(NetworkUnknownOutcome) as caught:
        client.create_video(payload())
    assert len(requests) == 1
    text = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert all(secret not in text for secret in [KEY, URL, payload()["prompt"]])


@pytest.mark.parametrize("code,kind", [(301, "http"), (307, "http"), (401, "auth"), (403, "auth"), (404, "endpoint"), (429, "http")])
def test_http_errors_do_not_redirect_or_leak_response(make_client, code, kind):
    client, requests = make_client(handler=lambda r: httpx.Response(code, text=KEY, headers={"Location": "https://api-beijing.klingai.com/steal"}))
    with pytest.raises(KlingError) as caught:
        client.create_video(payload())
    assert caught.value.kind == kind
    assert KEY not in str(caught.value)
    assert len(requests) == 1


@pytest.mark.parametrize("model", [MODEL, "seedance-fast-2"])
@pytest.mark.parametrize("status,expected", [("submitted", "submitted"), ("processing", "processing"), ("completed", "succeed"), ("failed", "failed")])
def test_query_normalizes_status_without_inventing_result(make_client, status, expected, model):
    client, requests = make_client({"status": status, "message": KEY, "prompt": "private"}, model=model)
    assert client.model == model
    result = client.query_video(task_id="task-1")
    assert isinstance(result, RemoteVideo)
    assert (result.task_id, result.status, result.download_url, result.watermark_enabled) == ("task-1", expected, None, None)
    assert result.message == ""
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == f"https://apis.aimaxhug.cloud/v1/videos/{model}/task-1"


@pytest.mark.parametrize("where", ["top", "result", "data", "data-result"])
@pytest.mark.parametrize("fields", [
    {"urlWithoutWatermark": URL}, {"url_without_watermark": URL},
    {"video_url": URL, "watermark_enabled": False}, {"url": URL, "watermark_info": {"enabled": False}},
])
def test_provisional_result_shapes_require_unambiguous_no_watermark(make_client, where, fields):
    # These are defensive compatibility fixtures, not evidence of the vendor contract.
    response = {"status": "completed"}
    if where == "top":
        response.update(fields)
    elif where == "data-result":
        response["data"] = {"result": fields}
    else:
        response[where] = fields
    client, requests = make_client(response)
    result = client.query_video("task-1")
    assert (result.download_url, result.watermark_enabled) == (URL, False)
    assert URL not in repr(result)
    assert len(requests) == 1  # No /content or automatic download.


@pytest.mark.parametrize("fields,expected", [({"url": URL}, None), ({"url": URL, "watermark_enabled": True}, True)])
def test_generic_result_does_not_imply_watermark_free(make_client, fields, expected):
    client, _ = make_client({"status": "completed", **fields})
    result = client.query_video("task-1")
    assert result.download_url is None
    assert result.watermark_enabled is expected


@pytest.mark.parametrize("fields", [
    {"urlWithoutWatermark": URL, "watermark_enabled": True},
    {"urlWithoutWatermark": URL, "data": {"watermark_info": {"enabled": True}}},
    {"url": URL, "watermark_enabled": False, "result": {"watermark_enabled": True}},
    {"urlWithoutWatermark": URL, "result": {"url": "https://cdn.example.org/other.mp4"}},
    {"url": URL, "watermark_enabled": "false"},
    {"urlWithoutWatermark": "http://127.0.0.1/private"},
    {"urlWithoutWatermark": "https://user:password@example.org/a"},
    {"data": {"status": "failed"}}, {"task_id": "different"},
])
def test_conflicting_or_invalid_results_fail_closed(make_client, fields):
    client, _ = make_client({"status": "completed", **fields})
    with pytest.raises(KlingError) as caught:
        client.query_video("task-1")
    assert caught.value.kind == "invalid_response"
    assert URL not in str(caught.value)


@pytest.mark.parametrize("arguments", [{}, {"task_id": ".."}, {"task_id": "a/b"}, {"task_id": "http://bad"}, {"external_task_id": "run-1"}, {"task_id": "task-1", "external_task_id": "run-1"}])
def test_query_accepts_only_safe_task_id_locally(make_client, arguments):
    client, requests = make_client(api_key_provider=lambda: pytest.fail("No key access"))
    with pytest.raises(KlingError):
        client.query_video(**arguments)
    assert requests == []


@pytest.mark.parametrize("operation", [
    lambda c: c.check_connection(), lambda c: c.create_element(None, "sku", "run"),
    lambda c: c.query_element("task"), lambda c: c.query_video_by_external_id("run"),
    lambda c: c._request("GET", "/v1/general/advanced-custom-elements"),
    lambda c: c._request("POST", "https://api-beijing.klingai.com/v1/videos"),
    lambda c: c._request("GET", "/v1/videos/seedance2-0-pro-2/task/content"),
])
def test_unsupported_operations_never_touch_credentials_or_transport(make_client, operation):
    client, requests = make_client(api_key_provider=lambda: pytest.fail("No key access"))
    with pytest.raises(KlingError):
        operation(client)
    assert requests == []


def test_api_ignores_env_proxy_and_mutated_base_url_and_discards_cookie(make_client, monkeypatch, caplog):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("SSL_CERT_FILE", "missing-offline-ca.pem")
    def handler(request):
        logging.getLogger("httpcore.http11").debug("headers=%s body=%s", dict(request.headers), request.content)
        return httpx.Response(200, json={"task_id": "task-1"}, headers={"set-cookie": "private_cookie=poison"})
    caplog.set_level(logging.DEBUG)
    client, requests = make_client(handler=handler)
    client.base_url = "https://api-beijing.klingai.com"
    client.create_video(payload(images=["data:image/png;base64,YWJj"]))
    client.create_video(payload())
    assert all(str(r.url) == "https://apis.aimaxhug.cloud/v1/videos" for r in requests)
    assert all("cookie" not in r.headers for r in requests)
    assert all(value not in caplog.text for value in [KEY, "apis.aimaxhug.cloud", "YWJj", "authorization", "假提示词"])


def test_download_reuses_secure_implementation_without_api_authorization(make_client, tmp_path):
    downloads = []
    def handler(request):
        downloads.append(request)
        return httpx.Response(200, content=b"fake-video", headers={"content-type": "video/mp4"})
    client, requests = make_client(download_transport=httpx.MockTransport(handler), api_key_provider=lambda: pytest.fail("Download must not read key"))
    assert type(client).download is KlingClient.download
    target = tmp_path / "seedance.mp4"
    client.download(URL, target, allowed_root=tmp_path)
    assert target.read_bytes() == b"fake-video"
    assert requests == []
    assert len(downloads) == 1
    assert not ({"authorization", "cookie", "proxy-authorization"} & set(downloads[0].headers))
    assert downloads[0].url.host == "93.184.216.34"
    assert downloads[0].headers["host"] == "cdn.example.org"
    with pytest.raises(KlingError):
        client.download(URL, target, allowed_root=tmp_path)
    with pytest.raises(KlingError):
        client.download("https://127.0.0.1/a", tmp_path / "bad.mp4", allowed_root=tmp_path)
    assert len(downloads) == 1


@pytest.mark.parametrize("status", ["queued", "running", "succeed", "success", "error", "COMPLETED", None, [], True])
def test_remote_status_set_is_strict(make_client, status):
    client, requests = make_client({"status": status})
    with pytest.raises(KlingError) as caught:
        client.query_video("task-1")
    assert caught.value.kind == "invalid_response"
    assert len(requests) == 1


@pytest.mark.parametrize("method", ["POST", "GET"])
@pytest.mark.parametrize("error_type", [RuntimeError, OSError])
def test_unexpected_transport_exception_does_not_expose_secrets(make_client, method, error_type, caplog):
    def broken(request):
        raise error_type(KEY + URL + payload()["prompt"])
    client, requests = make_client(handler=broken)
    with pytest.raises(KlingError) as caught:
        if method == "POST":
            client.create_video(payload())
        else:
            client.query_video("task-1")
    if method == "POST":
        assert isinstance(caught.value, NetworkUnknownOutcome)
    else:
        assert not isinstance(caught.value, NetworkUnknownOutcome)
        assert caught.value.kind == "network"
    text = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert all(value not in text for value in (KEY, URL, payload()["prompt"]))
    assert len(requests) == 1


@pytest.mark.parametrize("method,body", [
    ("POST", '{"task_id":"one","task_id":"two"}'),
    ("GET", '{"status":"failed","status":"completed"}'),
    ("GET", '{"status":"completed","url":"https://cdn.example.org/v.mp4","watermark_enabled":true,"watermark_enabled":false}'),
])
def test_duplicate_json_fields_cannot_hide_conflicts(make_client, method, body):
    client, requests = make_client(handler=lambda r: httpx.Response(200, text=body))
    with pytest.raises(KlingError) as caught:
        if method == "POST":
            client.create_video(payload())
        else:
            client.query_video("task-1")
    assert isinstance(caught.value, NetworkUnknownOutcome) if method == "POST" else caught.value.kind == "invalid_response"
    assert len(requests) == 1


@pytest.mark.parametrize("host", ["media.invalid", "media.test", "media.example", "media.onion"])
def test_reference_hosts_must_not_be_reserved(host):
    with pytest.raises(KlingError):
        adapter().validate_payload(payload(referenceVideos=[f"https://{host}/a.mp4"]))


@pytest.mark.parametrize("response,kind", [("bad-json", "invalid_response"), ("timeout", "network"), ("server", "http")])
def test_query_errors_do_not_become_unknown_creation(make_client, response, kind):
    def handler(request):
        if response == "timeout":
            raise httpx.ReadTimeout(KEY, request=request)
        return httpx.Response(503 if response == "server" else 200, text=KEY)
    client, requests = make_client(handler=handler)
    with pytest.raises(KlingError) as caught:
        client.query_video("task-1")
    assert not isinstance(caught.value, NetworkUnknownOutcome)
    assert caught.value.kind == kind
    assert KEY not in str(caught.value)
    assert len(requests) == 1


@pytest.mark.parametrize("where", ["top", "data"])
@pytest.mark.parametrize("status,expected", [("submitted", "submitted"), ("processing", "processing"), ("completed", "succeed"), ("failed", "failed")])
def test_create_preserves_legal_state_and_id_for_coordinator_to_persist(make_client, where, status, expected):
    fields = {"id": "task-1", "status": status}
    response = fields if where == "top" else {"data": fields}
    client, requests = make_client(response)
    result = client.create_video(payload())
    assert (result.task_id, result.status) == ("task-1", expected)
    assert len(requests) == 1 and requests[0].method == "POST"
    # Coordinator must persist this ID before a separate GET; no implicit GET here.


@pytest.mark.parametrize("status", ["submitted", "processing", "failed"])
def test_create_rejects_conflicting_completed_state_across_envelopes(make_client, status):
    client, requests = make_client({"status": status, "data": {"id": "task-1", "status": "completed"}})
    with pytest.raises(NetworkUnknownOutcome):
        client.create_video(payload())
    assert len(requests) == 1
