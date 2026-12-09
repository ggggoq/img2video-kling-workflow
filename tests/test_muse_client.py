import json

import httpx
import pytest

from kling_workflow.muse_client import MuseClient, MuseClientError


KEY = "test-key-not-for-output"


def client_for(handler):
    return MuseClient(api_key_provider=lambda: KEY, transport=httpx.MockTransport(handler))


def test_model_catalog_is_public_and_uses_fixed_endpoint_without_credentials():
    seen = []

    def handler(request):
        seen.append(request)
        assert request.method == "GET"
        assert str(request.url) == "https://apis.aimaxhug.cloud/v1/videos/models"
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"models": {"muse-video-pro": {"supported_durations": [10]}}})

    client = client_for(handler)
    code, payload = client.get_model_catalog()

    assert code == 200
    assert payload["models"]["muse-video-pro"]["supported_durations"] == [10]
    assert len(seen) == 1


def test_model_catalog_preserves_root_array_for_value_based_model_detection():
    client = client_for(lambda _request: httpx.Response(200, json=["other-model", "muse-video-pro"]))

    code, payload = client.get_model_catalog()

    assert code == 200
    assert payload == ["other-model", "muse-video-pro"]


def test_prepare_credentials_caches_secret_in_memory_without_output_or_network(capsys):
    reads = []
    client = MuseClient(api_key_provider=lambda: reads.append(True) or KEY,
                        transport=httpx.MockTransport(lambda _request: pytest.fail("unexpected network")))

    client.prepare_credentials()

    assert reads == [True]
    assert KEY not in capsys.readouterr().out + capsys.readouterr().err


def test_create_sends_string_seconds_boolean_mute_and_no_redirect_following():
    def handler(request):
        assert request.method == "POST"
        assert str(request.url) == "https://apis.aimaxhug.cloud/v1/videos"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        payload = json.loads(request.content)
        assert payload["seconds"] == "10"
        assert type(payload["seconds"]) is str
        assert payload["mute_voice"] is False
        assert type(payload["mute_voice"]) is bool
        return httpx.Response(302, headers={"location": "http://127.0.0.1/steal"})

    client = client_for(handler)
    code, response = client.post_video({"model": "muse-video-pro", "seconds": "10", "mute_voice": False})

    assert code == 302
    assert response == {}


def test_task_query_uses_model_bound_url_and_escapes_task_id():
    def handler(request):
        assert request.method == "GET"
        assert str(request.url) == "https://apis.aimaxhug.cloud/v1/videos/muse-video-pro/task%2Fpart"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        return httpx.Response(200, json={"task_id": "task/part", "status": "processing"})

    client = client_for(handler)

    code, payload = client.get_task("task/part")

    assert code == 200
    assert payload["task_id"] == "task/part"


def test_video_upload_posts_exact_unmodified_bytes_without_compression():
    original = bytes(range(256)) * 3
    seen = []

    def handler(request):
        seen.append(request)
        assert request.method == "POST"
        assert str(request.url) == "https://base-api.aimaxhug.com/api/v2/upload/file"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert original in request.content
        assert b"action-source.mp4" in request.content
        return httpx.Response(200, json={"data": {"tmp_url": "https://cdn.example.com/source.mp4"}})

    client = client_for(handler)
    result = client.upload_video(original, "action-source.mp4", "video/mp4")

    assert result == "https://cdn.example.com/source.mp4"
    assert len(seen) == 1


def test_http_and_transport_errors_are_safe_and_never_echo_secrets_or_urls(capsys):
    secret_body = "private-message https://media.example.invalid/signed?sig=private"
    client = client_for(lambda _request: httpx.Response(500, json={"message": secret_body}))

    code, _response = client.post_video({"model": "muse-video-pro", "seconds": "10", "mute_voice": False})
    assert code == 500
    assert capsys.readouterr().out == ""
    assert capsys.readouterr().err == ""

    failing = client_for(lambda _request: (_ for _ in ()).throw(httpx.ConnectError(secret_body)))
    with pytest.raises(MuseClientError) as caught:
        failing.post_video({"model": "muse-video-pro", "seconds": "10", "mute_voice": False})
    assert caught.value.kind == "transport_unknown"
    assert secret_body not in str(caught.value)
    assert KEY not in str(caught.value)


def test_upload_uncertain_transport_is_not_mislabeled_timeout(capsys):
    detail = "private timeout response with signed url"
    client = client_for(lambda _request: (_ for _ in ()).throw(httpx.ReadTimeout(detail)))

    with pytest.raises(MuseClientError) as caught:
        client.upload_video(b"original", "a.mp4", "video/mp4")

    assert caught.value.kind == "upload_unknown"
    assert "timeout" not in str(caught.value).lower()
    assert detail not in str(caught.value)
    assert KEY not in capsys.readouterr().out + capsys.readouterr().err


def test_upload_rejects_non_https_or_signed_url_response_without_logging_url():
    signed = "http://media.example.invalid/source.mp4?secret=token"
    client = client_for(lambda _request: httpx.Response(200, json={"data": {"tmp_url": signed}}))

    with pytest.raises(MuseClientError) as caught:
        client.upload_video(b"original", "a.mp4", "video/mp4")

    assert caught.value.kind == "upload_unknown"
    assert signed not in str(caught.value)


def test_candidate_download_uses_injected_safe_downloader_without_reading_key(tmp_path):
    calls = []

    class Downloader:
        def download(self, url, destination, *, allowed_root):
            calls.append((url, destination, allowed_root))
            return destination

    client = MuseClient(api_key_provider=lambda: pytest.fail("download must not read credentials"),
                        transport=httpx.MockTransport(lambda _request: pytest.fail("unexpected HTTP")),
                        downloader=Downloader())
    target = tmp_path / ".muse_bridge" / "candidate.mp4"

    result = client.download_candidate("https://cdn.example.com/candidate.mp4", target, allowed_root=tmp_path)

    assert result == target
    assert calls == [("https://cdn.example.com/candidate.mp4", target, tmp_path)]

