from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
import pytest

from kling_workflow.assets import PreparedAssets, PreparedImage
from kling_workflow.client import (
    BASE_URL,
    KlingClient,
    KlingError,
    NetworkUnknownOutcome,
)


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


def client_for(handler, token_provider=lambda: "jwt-test"):
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    http = httpx.Client(transport=httpx.MockTransport(record))
    return KlingClient(BASE_URL, token_provider=token_provider, http=http), http, requests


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
    client._token_provider = lambda: next(tokens)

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
    payload = {"model_name": "kling-v3", "external_task_id": "video-run-1"}

    result = client.create_video(payload)

    assert calls == 1
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url == "https://api-beijing.klingai.com/v1/videos/image2video"
    assert json.loads(requests[0].content) == payload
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
            token_provider=lambda: "jwt-test",
            http=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))),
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
        token_provider=lambda: token,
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

    client, http, requests = client_for(fail, token_provider=lambda: "private-jwt")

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
    client = KlingClient(BASE_URL, token_provider=lambda: "must-not-be-sent", http=http)

    saved = client.download("https://cdn.example/file.mp4?signature=secret", destination)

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
    client = KlingClient(BASE_URL, token_provider=lambda: "jwt", http=http)

    with pytest.raises(KlingError):
        client.download("https://cdn.example/file.mp4?signature=private", destination)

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
    client = KlingClient(BASE_URL, token_provider=lambda: "jwt", http=http)

    with pytest.raises(KlingError) as caught:
        client.download(f"https://cdn.example/file.mp4?{private_query}", tmp_path / "out.mp4")

    assert private_query not in str(caught.value)
    assert "cdn.example" not in str(caught.value)
    assert not (tmp_path / "out.mp4").exists()
    http.close()
