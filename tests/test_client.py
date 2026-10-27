from __future__ import annotations

import base64
import ipaddress
import json
import logging
import os
import threading
from pathlib import Path

import httpx
import httpcore
import pytest

import kling_workflow.client as kling_client_module
from kling_workflow.assets import PreparedAssets, PreparedImage
from kling_workflow.client import (
    BASE_URL,
    DownloadTargetExists,
    KlingClient,
    KlingError,
    NetworkUnknownOutcome,
)


_MISSING = object()


def envelope(data, *, code=0, message="SUCCEED", request_id="req-safe"):
    return {
        "code": code,
        "message": message,
        "request_id": request_id,
        "data": data,
    }


def task_data(task_id="task-1", status="submitted", external_id="run-1"):
    return {
        "task_id": task_id,
        "task_status": status,
        "task_info": {"external_task_id": external_id},
    }


def client_for(handler, api_key_provider=lambda: "jwt-test"):
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    api_transport = httpx.MockTransport(record)
    download_transport = httpx.MockTransport(record)
    client = KlingClient(
        BASE_URL,
        api_key_provider=api_key_provider,
        api_transport=api_transport,
        download_transport=download_transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    return client, client, requests


class _MemoryStream(httpcore.NetworkStream):
    def __init__(self, response: bytes, owner):
        self._response = response
        self._owner = owner
        self._request_bytes = bytearray()

    def read(self, max_bytes: int, timeout=None) -> bytes:
        result = self._response[:max_bytes]
        self._response = self._response[max_bytes:]
        return result

    def write(self, buffer: bytes, timeout=None) -> None:
        self._request_bytes.extend(buffer)

    def close(self) -> None:
        pass

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self._owner.sni_hosts.append(server_hostname)
        return self


class _MemoryBackend(httpcore.NetworkBackend):
    def __init__(self, response: bytes | None, *, fail_connect: bool = False):
        self.response = response
        self.fail_connect = fail_connect
        self.connect_hosts: list[str] = []
        self.sni_hosts: list[str | None] = []
        self.streams: list[_MemoryStream] = []

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connect_hosts.append(host)
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise httpcore.ConnectError("private connect address")
        if self.fail_connect:
            raise httpcore.ConnectError("offline fake network failure")
        assert self.response is not None
        stream = _MemoryStream(self.response, self)
        self.streams.append(stream)
        return stream


def _transport_with_memory_backend(backend: _MemoryBackend) -> httpx.HTTPTransport:
    transport = httpx.HTTPTransport(
        trust_env=False, limits=httpx.Limits(max_keepalive_connections=0)
    )
    transport._pool.close()
    transport._pool = httpcore.ConnectionPool(
        network_backend=backend, max_keepalive_connections=0
    )
    return transport


def test_client_owns_separate_clients_and_only_accepts_low_level_transports(tmp_path):
    api_requests: list[httpx.Request] = []
    download_requests: list[httpx.Request] = []

    def api_handler(request):
        api_requests.append(request)
        return httpx.Response(200, json=envelope([]), request=request)

    def download_handler(request):
        download_requests.append(request)
        return httpx.Response(200, content=b"video", request=request)

    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "fresh-jwt",
        api_transport=httpx.MockTransport(api_handler),
        download_transport=httpx.MockTransport(download_handler),
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    output_root = tmp_path / "allowed"
    output_root.mkdir()
    destination = output_root / "fresh.mp4"
    try:
        client.check_connection()
        client.download(
            "https://cdn.example.org/file.mp4?sig=private",
            destination,
            allowed_root=output_root,
        )
    finally:
        client.close()

    assert len(api_requests) == 1
    assert api_requests[0].headers["Authorization"] == "Bearer fresh-jwt"
    assert len(download_requests) == 1
    assert not ({"authorization", "cookie", "proxy-authorization"} & set(download_requests[0].headers.keys()))


@pytest.mark.parametrize("dependency", ["api_transport", "download_transport"])
def test_configured_httpx_client_is_not_an_accepted_transport(dependency):
    configured = httpx.Client(
        auth=("fake-user", "fake-password"),
        headers={"Cookie": "session=fake-cookie"},
        event_hooks={"request": [lambda request: request.headers.__setitem__("Authorization", "Basic replaced")]},
        transport=httpx.MockTransport(lambda request: httpx.Response(200)),
    )
    try:
        with pytest.raises(KlingError, match="低层 HTTP transport"):
            KlingClient(
                BASE_URL,
                api_key_provider=lambda: "fresh-jwt",
                **{dependency: configured},
            )
    finally:
        configured.close()


@pytest.fixture
def prepared(tmp_path: Path) -> PreparedAssets:
    frontal = tmp_path / "front.jpg"
    side = tmp_path / "side.png"
    frontal_bytes = b"front-image-bytes"
    side_bytes = b"side-image-bytes"
    frontal.write_bytes(frontal_bytes)
    side.write_bytes(side_bytes)
    frontal_item = PreparedImage(
        source=frontal,
        api_path=frontal,
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    side_item = PreparedImage(
        source=side,
        api_path=side,
        role="side",
        source_sha256="c" * 64,
        derived_sha256="d" * 64,
    )
    return PreparedAssets(
        sku="KF1",
        frontal=frontal_item,
        references=(side_item,),
        first_frame=frontal,
    )


def test_connection_check_is_one_read_only_get_with_fixed_route_and_timeout():
    client, http, requests = client_for(
        lambda request: httpx.Response(200, json=envelope([]), request=request)
    )
    tokens = iter(("jwt-1",))
    client._api_key_provider = lambda: next(tokens)

    result = client.check_connection()

    assert result.request_id == "req-safe"
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET"
    assert str(request.url) == (
        "https://api-beijing.klingai.com/v1/general/advanced-custom-elements"
        "?pageNum=1&pageSize=1"
    )
    assert request.headers["Authorization"] == "Bearer jwt-1"
    timeout = request.extensions["timeout"]
    assert timeout == {"connect": 30.0, "read": 30.0, "write": 30.0, "pool": 30.0}
    assert not any(request.method == "POST" for request in requests)
    http.close()


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "auth"), (403, "auth"), (404, "endpoint"), (405, "endpoint"), (429, "http")],
)
def test_connection_check_classifies_http_failures_without_response_body(status, kind):
    client, http, _requests = client_for(
        lambda request: httpx.Response(
            status,
            text="POISON_SECRET https://signed.example",
            request=request,
        )
    )

    with pytest.raises(KlingError) as caught:
        client.check_connection()

    assert caught.value.kind == kind
    assert "POISON_SECRET" not in str(caught.value)
    assert "signed.example" not in str(caught.value)
    http.close()


def test_connection_check_classifies_transport_failure_as_network():
    def fail(request):
        raise httpx.ConnectError("POISON_SECRET", request=request)

    client, http, _requests = client_for(fail)

    with pytest.raises(KlingError) as caught:
        client.check_connection()

    assert caught.value.kind == "network"
    assert "POISON_SECRET" not in str(caught.value)
    http.close()


def test_connection_check_classifies_nonzero_api_code_as_rejected():
    client, http, _requests = client_for(
        lambda request: httpx.Response(
            200,
            json={"code": 1201, "message": "POISON_SECRET", "request_id": "req-safe"},
            request=request,
        )
    )

    with pytest.raises(KlingError) as caught:
        client.check_connection()

    assert caught.value.kind == "api_rejected"
    http.close()


def test_create_element_posts_all_ordered_images_and_legacy_schema(prepared):
    client, http, requests = client_for(
        lambda request: httpx.Response(
            200, json=envelope(task_data(external_id="element-run-1")), request=request
        )
    )

    result = client.create_element(prepared, "KF1", "element-run-1")
    body = json.loads(requests[0].content)

    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path == "/v1/general/advanced-custom-elements"
    assert body["reference_type"] == "image_refer"
    assert body["element_image_list"]["frontal_image"] == base64.b64encode(
        b"front-image-bytes"
    ).decode("ascii")
    assert body["element_image_list"]["refer_images"] == [
        {"image_url": base64.b64encode(b"side-image-bytes").decode("ascii")}
    ]
    assert body["tag_list"] == [{"tag_id": "o_105"}]
    assert body["external_task_id"] == "element-run-1"
    assert result.task_id == "task-1"
    assert result.status == "submitted"
    http.close()


def test_create_video_posts_payload_once_and_parses_safe_task_fields():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json=envelope(
                {
                    **task_data("video-1", "submitted", "video-run-1"),
                    "final_unit_deduction": "3",
                }
            ),
            request=request,
        )

    client, http, requests = client_for(handler)
    payload = {
        "model_name": "kling-v3", "external_task_id": "video-run-1",
        "local_generation_policy": {"speed": "standard"},
    }

    result = client.create_video(payload)

    assert calls == 1
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url == "https://api-beijing.klingai.com/v1/videos/image2video"
    assert json.loads(requests[0].content) == {
        "model_name": "kling-v3", "external_task_id": "video-run-1"
    }
    assert "speed" not in json.loads(requests[0].content)
    assert "fast" not in json.loads(requests[0].content).values()
    assert requests[0].headers["Authorization"] == "Bearer jwt-test"
    assert requests[0].extensions["timeout"] == {
        "connect": 30.0,
        "read": 30.0,
        "write": 30.0,
        "pool": 30.0,
    }
    assert result.task_id == "video-1"
    assert result.final_unit_deduction == "3"
    http.close()


@pytest.mark.parametrize(
    ("method", "path", "data", "wanted_type"),
    [
        (
            "query_element",
            "/v1/general/advanced-custom-elements/element-1",
            {
                **task_data("element-task", "succeed", "element-run"),
                "task_result": {"elements": [{"element_id": 105}]},
            },
            "element",
        ),
        (
            "query_video",
            "/v1/videos/image2video/video-task-1",
            {
                **task_data("video-task-1", "succeed", "video-run"),
                "task_result": {
                    "videos": [
                        {
                            "id": "video-output-1",
                            "url": "https://cdn.example/video.mp4?signature=private-query",
                            "duration": "10",
                            "watermark_info": {"enabled": False},
                        }
                    ]
                },
                "final_balance_deduction": {"quota": "2", "list_price": "4"},
            },
            "video",
        ),
    ],
)
def test_query_parses_legacy_schema_and_hides_signed_video_url_from_repr(
    method, path, data, wanted_type
):
    client, http, requests = client_for(
        lambda request: httpx.Response(200, json=envelope(data), request=request)
    )

    if method == "query_element":
        result = client.query_element(task_id="element-1")
        assert result.element_id == 105
    else:
        result = client.query_video(task_id="video-task-1")
        assert result.video_id == "video-output-1"
        assert result.download_url.endswith("signature=private-query")
        assert result.watermark_enabled is False
        assert "private-query" not in repr(result)
        assert result.final_balance_deduction == {"quota": "2", "list_price": "4"}

    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.path == path
    assert result.task_id
    assert result.status == "succeed"
    assert result.request_id == "req-safe"
    assert wanted_type in {"element", "video"}
    http.close()


def test_query_by_external_id_uses_single_task_route():
    client, http, requests = client_for(
        lambda request: httpx.Response(
            200, json=envelope(task_data("task-2", "processing", "external-2")), request=request
        )
    )

    result = client.query_video_by_external_id("external-2")

    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.path == "/v1/videos/image2video/external-2"
    assert result.external_task_id == "external-2"
    http.close()


def test_query_element_by_external_id_uses_encoded_single_task_path():
    client, http, requests = client_for(
        lambda request: httpx.Response(
            200,
            json=envelope(task_data("element-task", "processing", "external/element")),
            request=request,
        )
    )

    result = client.query_element(external_task_id="external/element")

    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.raw_path.endswith(b"/external%2Felement")
    assert result.external_task_id == "external/element"
    http.close()


@pytest.mark.parametrize(
    "arguments",
    [{}, {"task_id": "task-1", "external_task_id": "run-1"}],
)
def test_query_requires_exactly_one_identifier_without_network_request(arguments):
    client, http, requests = client_for(
        lambda request: httpx.Response(200, json=envelope(task_data()), request=request)
    )

    with pytest.raises(KlingError):
        client.query_video(**arguments)

    assert requests == []
    http.close()


def test_client_rejects_region_override():
    with pytest.raises(KlingError):
        KlingClient(
            "https://api-singapore.klingai.com",
            api_key_provider=lambda: "jwt-test",
            api_transport=httpx.MockTransport(lambda request: httpx.Response(200)),
            download_transport=httpx.MockTransport(lambda request: httpx.Response(200)),
        )


def test_failed_create_is_not_retried_and_error_redacts_token_image_and_download_url(prepared):
    token = "header.payload.signature-secret"
    body_image = base64.b64encode(b"sensitive-image-body").decode("ascii")
    download_url = "https://cdn.example/file.mp4?sig=download-secret"
    response_body = envelope(
        task_data(),
        code=1001,
        message=f"token={token} image={body_image} download={download_url}",
        request_id="req-safe-9",
    )
    client, http, requests = client_for(
        lambda request: httpx.Response(200, json=response_body, request=request),
        api_key_provider=lambda: token,
    )

    with pytest.raises(KlingError) as caught:
        client.create_video({"image": body_image, "external_task_id": "run-1"})

    assert len(requests) == 1
    rendered = str(caught.value) + repr(caught.value)
    assert "req-safe-9" in rendered
    assert token not in rendered
    assert body_image not in rendered
    assert "download-secret" not in rendered
    assert "https://cdn.example/file.mp4?sig=" not in rendered
    http.close()


def test_post_transport_timeout_is_reported_as_unknown_outcome_without_retry():
    calls: list[httpx.Request] = []

    def fail(request):
        calls.append(request)
        raise httpx.ReadTimeout("private-jwt-and-request-body", request=request)

    client, http, requests = client_for(fail, api_key_provider=lambda: "private-jwt")

    with pytest.raises(NetworkUnknownOutcome) as caught:
        client.create_video({"external_task_id": "run-once"})

    assert len(calls) == 1
    assert len(requests) == 1
    assert "private-jwt" not in str(caught.value)
    assert "request-body" not in str(caught.value)
    http.close()


def test_malformed_successful_post_response_is_unknown_outcome():
    client, http, requests = client_for(
        lambda request: httpx.Response(
            200, json=envelope({"task_status": "submitted"}), request=request
        )
    )

    with pytest.raises(NetworkUnknownOutcome):
        client.create_video({"external_task_id": "run-once"})

    assert len(requests) == 1
    http.close()


def test_download_streams_to_exclusive_destination_without_sending_authorization(tmp_path):
    destination = tmp_path / "result.mp4"
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            content=b"video-data",
            headers={"Content-Type": "video/mp4"},
            request=request,
        )

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "must-not-be-sent",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    saved = client.download(
        "https://cdn.example.org/file.mp4?signature=secret", destination, allowed_root=tmp_path
    )

    assert saved == destination
    assert destination.read_bytes() == b"video-data"
    assert requests[0].method == "GET"
    assert "Authorization" not in requests[0].headers
    assert requests[0].extensions["timeout"] == {
        "connect": 30.0,
        "read": 30.0,
        "write": 30.0,
        "pool": 30.0,
    }
    http.close()


def test_download_never_overwrites_existing_destination(tmp_path):
    destination = tmp_path / "existing.mp4"
    destination.write_bytes(b"keep-me")
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"new-video", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "jwt",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/file.mp4?signature=private", destination, allowed_root=tmp_path
        )

    assert destination.read_bytes() == b"keep-me"
    assert list(tmp_path.glob("*.download")) == []
    http.close()


def test_download_failure_does_not_include_signed_query_string(tmp_path):
    private_query = "signature=download-secret"
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(403, text="access denied", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "jwt",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError) as caught:
        client.download(
            f"https://cdn.example.org/file.mp4?{private_query}",
            tmp_path / "out.mp4",
            allowed_root=tmp_path,
        )

    assert private_query not in str(caught.value)
    assert "cdn.example" not in str(caught.value)
    assert not (tmp_path / "out.mp4").exists()
    http.close()


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_api_post_never_follows_redirect_even_when_injected_client_does(status):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            status,
            headers={"Location": "https://untrusted.example/receive"},
            request=request,
        )

    http = httpx.Client(
        transport=httpx.MockTransport(handler), follow_redirects=True
    )
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(KlingError):
        client.create_video({"external_task_id": "redirect-test", "image": "fake-image"})

    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.host == "api-beijing.klingai.com"
    http.close()


def test_api_get_never_follows_redirect_even_when_injected_client_does():
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            302,
            headers={"Location": "https://untrusted.example/receive"},
            request=request,
        )

    http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(KlingError):
        client.check_connection()

    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.host == "api-beijing.klingai.com"
    http.close()


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_download_never_follows_redirect_even_when_injected_client_does(tmp_path, status):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            status,
            headers={"Location": "https://untrusted.example/receive"},
            request=request,
        )

    http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download(
        "https://cdn.example.org/file.mp4?sig=redirect-secret",
            tmp_path / "out.mp4",
            allowed_root=tmp_path,
        )

    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34"
    assert requests[0].headers["Host"] == "cdn.example.org"
    http.close()


@pytest.mark.parametrize(
    "client_options",
    [
        {
            "headers": {
                "Authorization": "Bearer inherited-secret",
                "Cookie": "session=inherited-cookie",
            },
            "cookies": {"session": "cookie-jar-secret"},
        },
        {"auth": ("user-secret", "password-secret")},
    ],
)
def test_download_suppresses_client_default_auth_and_cookies(tmp_path, client_options):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=b"video", request=request)

    http = httpx.Client(transport=httpx.MockTransport(handler), **client_options)
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "must-not-be-used",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    client.download(
        "https://cdn.example.org/video.mp4?sig=secret",
        tmp_path / "video.mp4",
        allowed_root=tmp_path,
    )

    assert len(requests) == 1
    assert "Authorization" not in requests[0].headers
    assert "Cookie" not in requests[0].headers
    http.close()


def test_download_never_replays_set_cookie_between_same_host_requests(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            headers={"Set-Cookie": "session=private; Path=/; Secure; HttpOnly"},
            content=b"video",
            request=request,
        )

    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=httpx.MockTransport(handler),
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    try:
        client.download(
            "https://cdn-one.example.org/one.mp4",
            tmp_path / "one.mp4",
            allowed_root=tmp_path,
        )
        client.download(
            "https://cdn-one.example.org/two.mp4",
            tmp_path / "two.mp4",
            allowed_root=tmp_path,
        )
    finally:
        client.close()

    assert len(requests) == 2
    assert all("Cookie" not in request.headers for request in requests)
    assert all("Authorization" not in request.headers for request in requests)
    assert all("Proxy-Authorization" not in request.headers for request in requests)


def test_download_never_replays_cookie_across_hosts_pinned_to_same_ip(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            headers={"Set-Cookie": "session=private; Path=/; Secure; HttpOnly"},
            content=b"video",
            request=request,
        )

    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=httpx.MockTransport(handler),
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    try:
        client.download(
            "https://cdn-one.example.org/one.mp4",
            tmp_path / "one.mp4",
            allowed_root=tmp_path,
        )
        client.download(
            "https://cdn-two.example.org/two.mp4",
            tmp_path / "two.mp4",
            allowed_root=tmp_path,
        )
    finally:
        client.close()

    assert len(requests) == 2
    assert [request.headers["Host"] for request in requests] == [
        "cdn-one.example.org",
        "cdn-two.example.org",
    ]
    assert [request.url.host for request in requests] == [
        "93.184.216.34",
        "93.184.216.34",
    ]
    assert all("Cookie" not in request.headers for request in requests)
    assert all("Authorization" not in request.headers for request in requests)
    assert all("Proxy-Authorization" not in request.headers for request in requests)


@pytest.mark.parametrize("first_status", [302, 403])
def test_download_does_not_replay_set_cookie_from_redirect_or_error_response(
    tmp_path, first_status
):
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            headers = {"Set-Cookie": "session=private; Path=/; Secure; HttpOnly"}
            if first_status == 302:
                headers["Location"] = "https://other.example.org/redirected.mp4"
            return httpx.Response(
                first_status,
                headers=headers,
                content=b"",
                request=request,
            )
        return httpx.Response(200, content=b"video", request=request)

    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=httpx.MockTransport(handler),
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    try:
        with pytest.raises(KlingError):
            client.download(
                "https://cdn-one.example.org/first.mp4",
                tmp_path / "first.mp4",
                allowed_root=tmp_path,
            )
        client.download(
            "https://cdn-one.example.org/second.mp4",
            tmp_path / "second.mp4",
            allowed_root=tmp_path,
        )
    finally:
        client.close()

    assert len(requests) == 2
    assert all("Cookie" not in request.headers for request in requests)
    assert all("Authorization" not in request.headers for request in requests)
    assert all("Proxy-Authorization" not in request.headers for request in requests)


@pytest.mark.parametrize("outcome", ["success", "http-error", "network-error"])
def test_httpx_info_and_debug_logs_never_include_signed_download_url(tmp_path, caplog, outcome):
    signed_url = "https://cdn.example.org/secret-path.mp4?signature=log-private-value&expires=1"

    def handler(request):
        if outcome == "network-error":
            raise httpx.ReadTimeout("fake timeout", request=request)
        if outcome == "http-error":
            return httpx.Response(403, text="denied", request=request)
        return httpx.Response(200, content=b"video", request=request)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    caplog.set_level(logging.DEBUG, logger="httpx")

    if outcome == "success":
        client.download(signed_url, tmp_path / "out.mp4", allowed_root=tmp_path)
    else:
        with pytest.raises(KlingError):
            client.download(signed_url, tmp_path / "out.mp4", allowed_root=tmp_path)

    rendered_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert signed_url not in rendered_logs
    assert "log-private-value" not in rendered_logs
    http.close()


@pytest.mark.parametrize("code", [_MISSING, None, False, "0", 0.0, []])
def test_post_missing_or_illegal_code_is_unknown_outcome_and_not_retried(code):
    calls: list[httpx.Request] = []
    response = envelope(task_data("created-1", "submitted", "run-1"))
    if code is not _MISSING:
        response["code"] = code
    else:
        response.pop("code")

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=response, request=request)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(NetworkUnknownOutcome):
        client.create_video({"external_task_id": "run-1"})

    assert len(calls) == 1
    http.close()


def test_post_nonzero_integer_code_is_a_determinate_api_error():
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json=envelope({}, code=1001, message="rejected"), request=request
            )
        )
    )
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(KlingError) as caught:
        client.create_video({"external_task_id": "run-1"})

    assert not isinstance(caught.value, NetworkUnknownOutcome)
    assert "rejected" in str(caught.value)
    http.close()


def test_response_text_redacts_api_key_image_and_signed_urls_everywhere():
    api_key = "review-private-api-key"
    image = base64.b64encode(b"review-private-image-payload" * 8).decode("ascii")
    signed_url = "https://cdn.example.org/private.mp4?signature=review-private-signature"
    message = f"key={api_key} image={image} url={signed_url} Bearer {api_key}"
    data = task_data("safe-task", "submitted", "safe-external")
    data["task_status_msg"] = message
    body = envelope(data, message=message, request_id=f"request-{api_key}")
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=body, request=request)
        )
    )
    client = KlingClient(BASE_URL, api_key_provider=lambda: api_key, api_transport=http._transport, download_transport=http._transport)

    result = client.create_video({"external_task_id": "safe-external", "image": image})
    rendered = repr(result) + str(result) + result.message + (result.request_id or "")

    for secret in (api_key, image, "review-private-signature"):
        assert secret not in rendered
    assert "https://cdn.example.org/private.mp4?" not in rendered
    http.close()


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/private",
        "https://10.0.0.1/private",
        "https://169.254.1.1/private",
        "https://192.0.2.1/private",
        "https://[::1]/private",
        "https://[fc00::1]/private",
        "https://[fe80::1]/private",
        "https://cdn.example:notaport/file.mp4?sig=secret",
    ],
)
def test_download_rejects_private_reserved_and_malformed_urls_before_transport(tmp_path, url):
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["127.0.0.1"],
    )

    with pytest.raises(KlingError):
        client.download(url, tmp_path / "out.mp4", allowed_root=tmp_path)

    assert requests == []
    http.close()


def test_download_rejects_hostname_resolving_to_private_address(tmp_path):
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["10.2.3.4"],
    )

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/file.mp4", tmp_path / "out.mp4", allowed_root=tmp_path
        )

    assert requests == []
    http.close()


@pytest.mark.parametrize("identifier", [".", ".."])
def test_query_rejects_dot_segments_before_request(identifier):
    client, http, requests = client_for(
        lambda request: httpx.Response(200, json=envelope(task_data()), request=request)
    )

    with pytest.raises(KlingError):
        client.query_video(task_id=identifier)

    assert requests == []
    http.close()


@pytest.mark.parametrize("task_id", [True, 7])
def test_post_response_requires_string_task_identifiers(task_id):
    response = envelope(task_data(task_id=task_id))
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=response, request=request)
        )
    )
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(NetworkUnknownOutcome):
        client.create_video({"external_task_id": "run-1"})

    http.close()


@pytest.mark.parametrize("external_id", [True, 7, "", "   "])
def test_post_response_requires_string_external_task_identifier(external_id):
    response = envelope(task_data(external_id=external_id))
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=response, request=request)
        )
    )
    client = KlingClient(BASE_URL, api_key_provider=lambda: "fake-jwt", api_transport=http._transport, download_transport=http._transport)

    with pytest.raises(NetworkUnknownOutcome):
        client.create_video({"external_task_id": "run-1"})

    http.close()


def test_download_requires_explicit_allowed_root_and_rejects_outside_destination(tmp_path):
    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    outside = tmp_path / "outside.mp4"
    requests: list[httpx.Request] = []
    resolved_hosts: list[str] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda host: resolved_hosts.append(host) or ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download("https://cdn.example.org/video.mp4", outside, allowed_root=allowed_root)

    assert requests == []
    assert resolved_hosts == []
    http.close()


def test_download_preexisting_target_has_specific_safe_collision_type(tmp_path):
    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    target = allowed_root / "candidate.mp4"
    target.write_bytes(b"preserve me")
    requests: list[httpx.Request] = []
    resolved_hosts: list[str] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda host: resolved_hosts.append(host) or ["93.184.216.34"],
    )

    with pytest.raises(DownloadTargetExists):
        client.download("https://cdn.example.org/video.mp4", target, allowed_root=allowed_root)

    assert target.read_bytes() == b"preserve me"
    assert requests == []
    assert resolved_hosts == []
    http.close()


def test_download_publish_race_has_specific_collision_type(tmp_path, monkeypatch):
    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    target = allowed_root / "candidate.mp4"
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"downloaded", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    def race_at_publish(temporary_path, destination):
        destination.write_bytes(b"unowned collision evidence")
        raise FileExistsError("simulated exclusive publish collision")

    publish_operation = "rename" if os.name == "nt" else "link"
    monkeypatch.setattr(kling_client_module.os, publish_operation, race_at_publish)
    with pytest.raises(DownloadTargetExists):
        client.download(
            "https://cdn.example.org/video.mp4", target, allowed_root=allowed_root
        )

    assert len(requests) == 1
    assert target.read_bytes() == b"unowned collision evidence"
    http.close()


def test_download_without_allowed_root_is_rejected_without_transport(tmp_path):
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(TypeError):
        client.download("https://cdn.example.org/video.mp4", tmp_path / "out.mp4")

    assert requests == []
    http.close()


def test_download_rejects_reserved_hostname_before_transport(tmp_path):
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download(
            "https://host.local/private.mp4", tmp_path / "out.mp4", allowed_root=tmp_path
        )

    assert requests == []
    http.close()


def test_download_rejects_reparse_output_directory_before_transport(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import stat
    import kling_workflow.client as client_module

    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    target = allowed_root / "out.mp4"
    original_lstat = Path.lstat

    def synthetic_reparse(path):
        if path == allowed_root:
            return SimpleNamespace(
                st_mode=stat.S_IFDIR,
                st_dev=1,
                st_ino=1,
                st_file_attributes=0x400,
            )
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", synthetic_reparse)
    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download("https://cdn.example.org/video.mp4", target, allowed_root=allowed_root)

    assert requests == []
    http.close()


def test_download_rejects_real_symlink_parent_when_platform_allows_it(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    linked_parent = allowed_root / "linked"
    try:
        linked_parent.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {type(exc).__name__}")

    requests: list[httpx.Request] = []
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200, content=b"x", request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/video.mp4",
            linked_parent / "out.mp4",
            allowed_root=allowed_root,
        )

    assert requests == []
    assert list(outside.iterdir()) == []
    http.close()


@pytest.mark.parametrize("content", [b"", b"12345"])
def test_download_rejects_empty_or_over_limit_body_without_publishing(tmp_path, content):
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=content, request=request)
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
        max_download_bytes=4,
    )
    destination = tmp_path / "limited.mp4"

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/video.mp4", destination, allowed_root=tmp_path
        )

    assert not destination.exists()
    assert list(tmp_path.glob("*.download")) == []
    http.close()


def test_download_enforces_actual_stream_limit_without_content_length(tmp_path):
    class Chunks(httpx.SyncByteStream):
        def __iter__(self):
            yield b"123"
            yield b"456"

    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                stream=Chunks(),
                headers={"Content-Type": "video/mp4"},
                request=request,
            )
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
        max_download_bytes=4,
    )
    destination = tmp_path / "stream.mp4"

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/video.mp4", destination, allowed_root=tmp_path
        )

    assert not destination.exists()
    assert list(tmp_path.glob("*.download")) == []
    http.close()


def test_download_rejects_declared_oversize_before_reading_body(tmp_path):
    class NeverRead(httpx.SyncByteStream):
        def __init__(self):
            self.iterated = False

        def __iter__(self):
            self.iterated = True
            yield b"12345"

    stream = NeverRead()
    http = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                stream=stream,
                headers={"Content-Length": "5", "Content-Type": "video/mp4"},
                request=request,
            )
        )
    )
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=http._transport,
        download_transport=http._transport,
        host_resolver=lambda _host: ["93.184.216.34"],
        max_download_bytes=4,
    )

    with pytest.raises(KlingError):
        client.download(
            "https://cdn.example.org/video.mp4",
            tmp_path / "too-big.mp4",
            allowed_root=tmp_path,
        )

    assert not stream.iterated
    assert not (tmp_path / "too-big.mp4").exists()
    assert list(tmp_path.glob("*.download")) == []
    http.close()


def test_download_validates_directory_snapshot_helper_detects_directory_replacement(tmp_path):
    import kling_workflow.client as client_module

    root = tmp_path / "allowed"
    root.mkdir()
    child = root / "child"
    child.mkdir()
    snapshot = client_module._capture_directory_snapshot(root, child)
    moved = tmp_path / "moved"
    child.rename(moved)
    child.mkdir()

    with pytest.raises(KlingError):
        client_module._verify_directory_snapshot(snapshot)


def test_safe_temp_cleanup_preserves_replaced_temp_file(tmp_path):
    import kling_workflow.client as client_module

    temporary = tmp_path / ".owned.download"
    temporary.write_bytes(b"owned")
    identity = client_module._file_identity(temporary)
    temporary.unlink()
    temporary.write_bytes(b"replacement")

    client_module._safe_unlink_owned_temp(temporary, identity)

    assert temporary.read_bytes() == b"replacement"


@pytest.mark.parametrize(
    ("approved_ip", "returned_ips"),
    [
        ("93.184.216.34", ["93.184.216.34"]),
        ("2606:4700:4700::1111", ["2606:4700:4700::1111"]),
    ],
)
def test_download_binds_checked_ipv4_or_ipv6_to_connection_and_preserves_tls_host(
    tmp_path, approved_ip, returned_ips
):
    signed_url = "https://cdn.example.org/file.mp4?signature=private"
    response = (
        b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 4\r\n"
        b"Connection: close\r\n\r\ndata"
    )
    backend = _MemoryBackend(response)
    transport = _transport_with_memory_backend(backend)
    resolution_calls: list[str] = []

    def resolver(host):
        resolution_calls.append(host)
        if len(resolution_calls) == 1:
            return returned_ips
        return ["10.0.0.7"]

    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=transport,
        host_resolver=resolver,
    )
    try:
        client.download(signed_url, tmp_path / "pinned.mp4", allowed_root=tmp_path)
    finally:
        client.close()

    assert backend.connect_hosts == [approved_ip]
    assert resolution_calls == ["cdn.example.org"]
    assert backend.sni_hosts == ["cdn.example.org"]
    assert b"Host: cdn.example.org" in backend.streams[0]._request_bytes


def test_pinned_download_pool_does_not_reuse_tls_connection_for_another_host(tmp_path):
    response = b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 4\r\n\r\ndata"
    backend = _MemoryBackend(response)
    transport = _transport_with_memory_backend(backend)
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    try:
        client.download("https://cdn-one.example.org/one.mp4", tmp_path / "one.mp4", allowed_root=tmp_path)
        client.download("https://cdn-two.example.org/two.mp4", tmp_path / "two.mp4", allowed_root=tmp_path)
    finally:
        client.close()

    assert backend.connect_hosts == ["93.184.216.34", "93.184.216.34"]
    assert backend.sni_hosts == ["cdn-one.example.org", "cdn-two.example.org"]


@pytest.mark.parametrize(
    ("scenario", "response", "fail_connect"),
    [
        (
            "success",
            b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 4\r\n"
            b"Connection: close\r\n\r\ndata",
            False,
        ),
        (
            "redirect",
            b"HTTP/1.1 302 Found\r\nLocation: https://cdn.example.org/next.mp4?signature=log-secret\r\n"
            b"Content-Length: 0\r\nConnection: close\r\n\r\n",
            False,
        ),
        ("network-error", None, True),
    ],
)
def test_real_httpcore_logs_are_context_redacted_and_outside_logs_unchanged(
    tmp_path, caplog, scenario, response, fail_connect
):
    signed_url = "https://cdn.example.org/file.mp4?signature=log-secret"
    backend = _MemoryBackend(response, fail_connect=fail_connect)
    transport = _transport_with_memory_backend(backend)
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    caplog.set_level(logging.DEBUG, logger="httpx")
    caplog.set_level(logging.DEBUG, logger="httpcore")
    start = len(caplog.records)
    try:
        if scenario == "success":
            client.download(signed_url, tmp_path / "ok.mp4", allowed_root=tmp_path)
        else:
            with pytest.raises(KlingError):
                client.download(signed_url, tmp_path / "bad.mp4", allowed_root=tmp_path)
        workflow_records = caplog.records[start:]
        assert workflow_records
        assert all("log-secret" not in record.getMessage() for record in workflow_records)
        if scenario == "redirect":
            assert any("Location" in record.getMessage() or "location" in record.getMessage() for record in workflow_records)
    finally:
        client.close()

    logging.getLogger("httpx").info("unrelated outside request %s", signed_url)
    assert "log-secret" in caplog.records[-1].getMessage()


def test_request_log_redaction_does_not_change_concurrent_unrelated_thread(caplog, tmp_path):
    signed_url = "https://cdn.example.org/file.mp4?signature=thread-private"
    logger = logging.getLogger("httpx")

    def handler(request):
        logger.info("workflow request URL %s", signed_url)
        unrelated = threading.Thread(
            target=lambda: logger.info("unrelated thread URL %s", signed_url)
        )
        unrelated.start()
        unrelated.join()
        return httpx.Response(200, content=b"video", request=request)

    transport = httpx.MockTransport(handler)
    client = KlingClient(
        BASE_URL,
        api_key_provider=lambda: "unused",
        api_transport=httpx.MockTransport(lambda request: httpx.Response(500, request=request)),
        download_transport=transport,
        host_resolver=lambda _host: ["93.184.216.34"],
    )
    caplog.set_level(logging.INFO, logger="httpx")
    try:
        client.download(
            signed_url, tmp_path / "thread.mp4", allowed_root=tmp_path
        )
    finally:
        client.close()

    workflow = next(record for record in caplog.records if record.getMessage().startswith("workflow request"))
    unrelated = next(record for record in caplog.records if record.getMessage().startswith("unrelated thread"))
    assert "thread-private" not in workflow.getMessage()
    assert "thread-private" in unrelated.getMessage()
