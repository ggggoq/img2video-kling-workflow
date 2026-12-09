"""Synthetic/offline tests of a candidate upload wire contract, NOT a live proof."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import logging
import os
from pathlib import Path
import socket
from types import SimpleNamespace
import traceback

import httpx
import pytest

from kling_workflow.client import KlingError, NetworkUnknownOutcome


KEY = "fake-upload-key"
URL = "https://media.example.org/temp/file.mp4?sig=fake-upload-secret"
CONTENT = b"synthetic-upload-bytes-only"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def module():
    assert importlib.util.find_spec("kling_workflow.seedance_upload") is not None, "Seedance uploader not implemented"
    return importlib.import_module("kling_workflow.seedance_upload")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import keyring
    def forbidden(*args, **kwargs):
        pytest.fail("No real network, DNS, or keyring allowed")
    for owner, name in ((socket, "create_connection"), (socket, "getaddrinfo"),
                        (socket.socket, "connect"), (socket.socket, "connect_ex"),
                        (keyring, "get_password"), (keyring, "set_password"), (keyring, "delete_password")):
        monkeypatch.setattr(owner, name, forbidden)


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "sample.mp4"
    path.write_bytes(CONTENT)
    return path


@pytest.fixture
def make_uploader():
    clients = []
    def make(response=None, handler=None, provider=lambda: KEY):
        requests = []
        def handle(request):
            requests.append(request)
            if handler:
                return handler(request)
            return httpx.Response(200, json=response if response is not None else {"tmp_url": URL})
        client = module().SeedanceUploader(provider, transport=httpx.MockTransport(handle))
        clients.append(client)
        return client, requests
    yield make
    for client in clients:
        client.close()


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("extension,mime", [(".png", "image/png"), (".mp4", "video/mp4"), (".mp3", "audio/mpeg")])
def test_candidate_multipart_posts_one_verified_snapshot_and_returns_safe_metadata(make_uploader, tmp_path, wrapped, extension, mime):
    source = tmp_path / ("sample" + extension)
    source.write_bytes(CONTENT)
    before = source.stat()
    response = {"tmp_url": URL, "name": "untrusted-server-name", "type": KEY, "size": 987654,
                "message": KEY, "raw": "do-not-propagate"}
    client, requests = make_uploader({"data": response} if wrapped else response)
    result = client.upload_file(source, allowed_root=tmp_path, expected_sha256=DIGEST)
    assert isinstance(result, module().UploadResult)
    assert (result.url, result.sha256, result.name, result.mime_type, result.size) == (URL, DIGEST, source.name, mime, len(CONTENT))
    assert all(value not in repr(result) for value in (URL, "fake-upload-secret", KEY, "untrusted-server-name"))
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://base-api.aimaxhug.com/api/v2/upload/file"
    assert request.headers["authorization"] == "Bearer " + KEY
    assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="file"' in request.content
    assert ('filename="' + source.name + '"').encode() in request.content
    assert ("Content-Type: " + mime).encode() in request.content
    assert CONTENT in request.content
    assert request.content.count(b"Content-Disposition:") == 1
    assert request.extensions["timeout"] == {"connect": 30., "read": 30., "write": 30., "pool": 30.}
    assert source.read_bytes() == CONTENT
    assert (source.stat().st_size, source.stat().st_mtime_ns) == (before.st_size, before.st_mtime_ns)


@pytest.mark.parametrize("bad_sha", [None, "", "g" * 64, "a" * 63, "a" * 64, True])
def test_sha_validation_precedes_credentials_and_request(make_uploader, source, bad_sha):
    client, requests = make_uploader(provider=lambda: pytest.fail("Key must not be read"))
    with pytest.raises(KlingError):
        client.upload_file(source, allowed_root=source.parent, expected_sha256=bad_sha)
    assert requests == []


@pytest.mark.parametrize("scenario", ["outside-root", "missing", "directory", "parent-traversal", "unsupported-mime", "empty", "oversized", "unc", "alternate-stream"])
def test_invalid_source_is_rejected_locally_without_credentials(make_uploader, source, scenario):
    root = source.parent
    path = source
    if scenario == "outside-root":
        root = source.parent / "inside"
        root.mkdir()
    elif scenario == "missing":
        path = source.parent / "missing.mp4"
    elif scenario == "directory":
        path = root
    elif scenario == "parent-traversal":
        path = root / ".." / root.name / source.name
    elif scenario == "unsupported-mime":
        path = root / "file.unknownextension"
        path.write_bytes(CONTENT)
    elif scenario == "empty":
        path.write_bytes(b"")
    elif scenario == "oversized":
        with path.open("wb") as stream:
            stream.truncate(256 * 1024 * 1024 + 1)
    elif scenario == "unc":
        path = r"\\unreachable.invalid\private\file.mp4"
    elif scenario == "alternate-stream":
        path = str(path) + ":hidden.mp4"
    client, requests = make_uploader(provider=lambda: pytest.fail("Key must not be read"))
    with pytest.raises(KlingError) as caught:
        client.upload_file(path, allowed_root=root, expected_sha256=DIGEST)
    assert "unreachable" not in str(caught.value)
    assert str(source) not in str(caught.value)
    assert requests == []


@pytest.mark.parametrize("target", ["file", "parent"])
def test_reparse_points_are_rejected_before_key_and_post(make_uploader, source, monkeypatch, target):
    original = Path.lstat
    bad = source if target == "file" else source.parent
    def lstat(path, *args, **kwargs):
        value = original(path, *args, **kwargs)
        if path == bad:
            fields = {name: getattr(value, name) for name in dir(value) if name.startswith("st_")}
            fields["st_file_attributes"] = fields.get("st_file_attributes", 0) | 0x400
            return SimpleNamespace(**fields)
        return value
    monkeypatch.setattr(Path, "lstat", lstat)
    client, requests = make_uploader(provider=lambda: pytest.fail("Key must not be read"))
    with pytest.raises(KlingError):
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert requests == []


def test_same_bytes_with_changed_file_timestamp_during_read_is_not_stable(make_uploader, source, monkeypatch):
    original = os.read
    original_stat = source.stat()
    changed = False
    def read(fd, amount):
        nonlocal changed
        data = original(fd, amount)
        if not changed and data:
            changed = True
            os.utime(source, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns + 1_000_000_000))
        return data
    monkeypatch.setattr(os, "read", read)
    client, requests = make_uploader(provider=lambda: pytest.fail("Key must not be read"))
    with pytest.raises(KlingError):
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert changed and requests == []


def test_changed_source_after_snapshot_does_not_change_uploaded_bytes(make_uploader, source):
    def provider():
        source.write_bytes(b"later-changed-by-test")
        return KEY
    client, requests = make_uploader(provider=provider)
    result = client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert CONTENT in requests[0].content
    assert b"later-changed-by-test" not in requests[0].content
    assert result.sha256 == DIGEST


def test_path_and_descriptor_ctime_semantics_may_differ_but_each_must_stay_stable(make_uploader, source, monkeypatch):
    original = os.fstat
    def fstat(fd):
        value = original(fd)
        fields = {name: getattr(value, name) for name in dir(value) if name.startswith("st_")}
        fields["st_ctime_ns"] += 1_000_000_000
        return SimpleNamespace(**fields)
    monkeypatch.setattr(os, "fstat", fstat)
    client, requests = make_uploader()
    result = client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert result.sha256 == DIGEST and len(requests) == 1


@pytest.mark.parametrize("url", ["http://media.example.org/a", "https://media.example.org/a"])
def test_returned_public_http_and_https_urls_are_accepted(make_uploader, source, url):
    client, _ = make_uploader({"tmp_url": url})
    assert client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST).url == url


@pytest.mark.parametrize("response", [
    {}, [], {"tmp_url": None}, {"tmp_url": "http://127.0.0.1/private"},
    {"tmp_url": "https://[::1]/private"}, {"tmp_url": "https://10.0.0.1/a"},
    {"tmp_url": "https://host.local/a"}, {"tmp_url": "file:///private.mp4"},
    {"tmp_url": "https://user:password@media.example.org/a"}, {"tmp_url": "data:video/mp4;base64,YWJj"},
    {"tmp_url": URL, "data": {"tmp_url": "https://media.example.org/different"}},
    {"tmp_url": URL, "data": []},
])
def test_unusable_response_is_upload_unknown_not_paid_creation_unknown(make_uploader, source, response):
    client, requests = make_uploader(response)
    with pytest.raises(module().UploadUnknownOutcome) as caught:
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert not isinstance(caught.value, NetworkUnknownOutcome)
    assert "上传" in str(caught.value) and "重试" in str(caught.value)
    assert len(requests) == 1
    assert URL not in str(caught.value)


@pytest.mark.parametrize("scenario", ["timeout", "runtime", "interrupt", "bad-json", "duplicate-url", 408, 500, 503])
def test_upload_unknown_never_retries_or_leaks_details(make_uploader, source, scenario, caplog):
    def handler(request):
        logging.getLogger("httpcore.http11").debug("%s %s %s", dict(request.headers), request.content, URL)
        if scenario in {"timeout", "runtime", "interrupt"}:
            error = {"timeout": httpx.ReadTimeout, "runtime": RuntimeError, "interrupt": KeyboardInterrupt}[scenario]
            raise error(KEY + URL)
        if scenario == "duplicate-url":
            return httpx.Response(200, text='{"tmp_url":"https://media.example.org/one","tmp_url":"https://media.example.org/two"}')
        return httpx.Response(scenario if isinstance(scenario, int) else 200, text=KEY + URL)
    caplog.set_level(logging.DEBUG)
    client, requests = make_uploader(handler=handler)
    with pytest.raises(module().UploadUnknownOutcome) as caught:
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert len(requests) == 1
    text = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert all(value not in text for value in (KEY, URL, "authorization", CONTENT.decode()))


@pytest.mark.parametrize("status,kind", [(301, "http"), (307, "http"), (401, "auth"), (403, "auth"), (429, "http")])
def test_definite_rejection_never_redirects_or_retries(make_uploader, source, status, kind):
    client, requests = make_uploader(handler=lambda r: httpx.Response(status, text=KEY, headers={"location": "https://other.example.org/steal"}))
    with pytest.raises(KlingError) as caught:
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert caught.value.kind == kind
    assert not isinstance(caught.value, module().UploadUnknownOutcome)
    assert KEY not in str(caught.value)
    assert len(requests) == 1


@pytest.mark.parametrize("value", [None, "", " ", "bad\r\nheader", "非ASCII"])
def test_invalid_key_never_reaches_transport(make_uploader, source, value):
    client, requests = make_uploader(provider=lambda: value)
    with pytest.raises(KlingError) as caught:
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert caught.value.kind == "credential"
    assert requests == []


def test_provider_failure_is_sanitized(make_uploader, source):
    def provider():
        raise RuntimeError(KEY + URL)
    client, requests = make_uploader(provider=provider)
    with pytest.raises(KlingError) as caught:
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert caught.value.kind == "credential"
    assert KEY not in "".join(traceback.format_exception(caught.value))
    assert requests == []


def test_proxy_cookie_and_mutable_url_cannot_change_upload_origin_or_auth(make_uploader, source, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("SSL_CERT_FILE", "nonexistent-offline-ca")
    keys = iter(("fake-key-one", "fake-key-two"))
    client, requests = make_uploader(provider=lambda: next(keys), handler=lambda r: httpx.Response(200, json={"tmp_url": URL}, headers={"set-cookie": "session=poison"}))
    client.base_url = "https://other.example.org"
    for _ in range(2):
        client.upload_file(source, allowed_root=source.parent, expected_sha256=DIGEST)
    assert [r.headers["authorization"] for r in requests] == ["Bearer fake-key-one", "Bearer fake-key-two"]
    assert all(str(r.url) == "https://base-api.aimaxhug.com/api/v2/upload/file" for r in requests)
    assert all("cookie" not in r.headers and "proxy-authorization" not in r.headers for r in requests)


def test_close_closes_owned_transport_and_configured_client_is_rejected():
    class Transport(httpx.MockTransport):
        closed = False
        def close(self):
            self.closed = True
    transport = Transport(lambda r: httpx.Response(200))
    client = module().SeedanceUploader(lambda: KEY, transport=transport)
    client.close()
    assert transport.closed
    configured = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    try:
        with pytest.raises(KlingError):
            module().SeedanceUploader(lambda: KEY, transport=configured)
    finally:
        configured.close()
