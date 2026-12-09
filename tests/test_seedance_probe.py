import importlib.util


def test_paid_probe_module_exists_as_separate_diagnostic_entrypoint():
    assert importlib.util.find_spec("kling_workflow.seedance_probe") is not None


def test_probe_requires_explicit_paid_test_flag_before_credentials(tmp_path, monkeypatch):
    from kling_workflow import seedance_probe
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "status",
                        lambda self: (_ for _ in ()).throw(AssertionError("credentials touched")))
    assert seedance_probe.main([], root=tmp_path) == 2


def test_probe_unknown_creation_is_never_retried(tmp_path, monkeypatch):
    import json
    from kling_workflow import seedance_probe
    folder = tmp_path / ".review-seedance-20261031" / "live-probe"
    folder.mkdir(parents=True)
    (folder / "probe.json").write_text(json.dumps({
        "provider": "aimaxhug", "model": "Seedance-2.0-pro", "duration": 4,
        "synthetic_only": True, "generation_attempts": 1, "stage": "creation_unknown",
    }), encoding="utf-8")
    calls = []
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "status", lambda self: calls.append(True))
    assert seedance_probe.main(["--confirm-paid-test"], root=tmp_path) == 2
    assert calls == []


def test_response_shape_never_persists_unknown_keys_that_may_be_secrets():
    from kling_workflow.seedance_probe import _shape
    import json
    shaped = json.dumps(_shape({"data": {"status": "completed", "PRIVATE_CREDENTIAL_VALUE": "hidden"}}))
    assert "PRIVATE_CREDENTIAL_VALUE" not in shaped
    assert "status" in shaped


def test_tampered_probe_state_is_rejected_before_credentials(tmp_path, monkeypatch):
    from kling_workflow import seedance_probe
    import json
    folder = tmp_path / ".review-seedance-20261031" / "live-probe"
    folder.mkdir(parents=True)
    (folder / "probe.json").write_text(json.dumps({
        "provider": "aimaxhug", "model": "Seedance-2.0-fast", "task_id": "task_example",
        "duration": 4, "stage": "submitted", "generation_attempts": 1,
        "synthetic_only": True, "download_url": "https://private.example.com/file",
    }), encoding="utf-8")
    calls = []
    def status(self):
        calls.append(True)
        raise AssertionError("credentials touched")
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "status", status)
    assert seedance_probe.main(["--resume"], root=tmp_path) == 2
    assert calls == []


def _mock_probe(monkeypatch, handler):
    import httpx
    from PIL import Image
    from kling_workflow import seedance_probe, seedance_upload
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "status", lambda self: {"api-key": "PRESENT"})
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "read", lambda self: "mock-credential-only")
    monkeypatch.setattr(seedance_probe, "_ObservedTransport", lambda observations: httpx.MockTransport(handler))

    def sources(root, folder):
        picture, video = folder / "test.png", folder / "test.mp4"
        Image.new("RGB", (360, 640), "red").save(picture)
        video.write_bytes(b"synthetic-test-only")
        return picture, video

    class Upload:
        def __init__(self, **kwargs):
            pass

        def upload_file(self, path, *, expected_sha256, **kwargs):
            return seedance_upload.UploadResult("https://cdn.example.com/private-test.mp4",
                expected_sha256, path.name, "video/mp4", path.stat().st_size)

        def close(self):
            pass

    monkeypatch.setattr(seedance_probe, "_synthetic_sources", sources)
    monkeypatch.setattr(seedance_upload, "SeedanceUploader", Upload)
    return seedance_probe


def test_probe_post_timeout_persists_unknown_and_reentry_never_posts(tmp_path, monkeypatch, capsys):
    import httpx
    import json
    requests = []

    def handler(request):
        requests.append(request)
        raise httpx.ReadTimeout("private-server-message", request=request)

    probe = _mock_probe(monkeypatch, handler)
    assert probe.main(["--confirm-paid-test"], root=tmp_path) == 2
    state_path = tmp_path / ".review-seedance-20261031/live-probe/probe.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["stage"] == "creation_unknown" and state["generation_attempts"] == 1
    assert probe.main(["--confirm-paid-test"], root=tmp_path) == 2
    assert probe.main(["--resume"], root=tmp_path) == 2
    assert [r.method for r in requests] == ["POST"]
    assert "private-server-message" not in capsys.readouterr().out


def test_create_completed_is_saved_before_query_and_never_recreated(tmp_path, monkeypatch):
    import httpx
    import json
    requests = []
    state_path = tmp_path / ".review-seedance-20261031/live-probe/probe.json"

    def handler(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"task_id": "task-1", "status": "SUCCESS"}})
        state = json.loads(state_path.read_text(encoding="utf-8"))
        assert state["task_id"] == "task-1" and state["generation_attempts"] == 1
        return httpx.Response(200, json={"data": {"task_id": "task-1", "status": "failed"}})

    probe = _mock_probe(monkeypatch, handler)
    assert probe.main(["--confirm-paid-test"], root=tmp_path) == 2
    assert [r.method for r in requests] == ["POST", "GET"]
    assert json.loads(state_path.read_text(encoding="utf-8"))["stage"] == "failed"
    assert probe.main(["--resume"], root=tmp_path) == 2
    assert [r.method for r in requests] == ["POST", "GET", "GET"]


def test_explicit_auth_retry_uses_next_number_and_preserves_all_prior_shapes(tmp_path, monkeypatch):
    import httpx
    import json
    from kling_workflow import seedance_probe, seedance_upload
    folder = tmp_path / ".review-seedance-20261031" / "live-probe"
    folder.mkdir(parents=True)
    (folder / "probe.json").write_text(json.dumps({
        "provider": "aimaxhug", "model": "Seedance-2.0-pro", "duration": 4,
        "synthetic_only": True, "generation_attempts": 0, "stage": "preparing",
    }), encoding="utf-8")
    first_shapes = '{"observations":[{"method":"POST","http_status":401}]}'
    (folder / "response-shapes.json").write_text(first_shapes, encoding="utf-8")
    retry_one_shapes = '{"observations":[{"method":"POST","http_status":401,"attempt":1}]}'
    (folder / "response-shapes-retry-1.json").write_text(retry_one_shapes, encoding="utf-8")
    (folder / "synthetic-retry-1.png").write_bytes(b"prior-image")
    (folder / "synthetic-retry-1.mp4").write_bytes(b"prior-video")
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "status", lambda self: {"api-key": "PRESENT"})
    monkeypatch.setattr(seedance_probe.SeedanceCredentialStore, "read", lambda self: "mock-credential-only")
    calls = []

    def sources(root, target, *, suffix=""):
        assert suffix == "-retry-2"
        picture, video = target / "synthetic-retry-2.png", target / "synthetic-retry-2.mp4"
        from PIL import Image
        Image.new("RGB", (360, 640), "red").save(picture)
        video.write_bytes(b"fresh-synthetic-retry")
        return picture, video

    class Upload:
        def __init__(self, **kwargs): pass
        def upload_file(self, path, *, expected_sha256, **kwargs):
            calls.append(("UPLOAD", path.name))
            return seedance_upload.UploadResult("https://cdn.example.com/retry.mp4",
                expected_sha256, path.name, "video/mp4", path.stat().st_size)
        def close(self): pass

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"task_id": "task_retry", "status": "queued"})
        return httpx.Response(200, json={"task_id": "task_retry", "status": "failed"})

    monkeypatch.setattr(seedance_probe, "_synthetic_sources", sources)
    monkeypatch.setattr(seedance_upload, "SeedanceUploader", Upload)
    monkeypatch.setattr(seedance_probe, "_ObservedTransport", lambda observations: httpx.MockTransport(handler))
    log_modes = []
    class Log:
        @classmethod
        def start(cls, root, **kwargs):
            log_modes.append((kwargs["network_mode"], kwargs["paid_authorization_present"]))
            return cls()
        def finish(self, **kwargs): pass
    monkeypatch.setattr(seedance_probe, "ProcessingLog", Log)
    assert seedance_probe.main(["--retry-upload-after-auth"], root=tmp_path) == 2
    assert calls == [("UPLOAD", "synthetic-retry-2.mp4"), ("POST", "/v1/videos"),
                     ("GET", "/v1/videos/Seedance-2.0-pro/task_retry")]
    assert (folder / "response-shapes.json").read_text(encoding="utf-8") == first_shapes
    assert (folder / "response-shapes-retry-1.json").read_text(encoding="utf-8") == retry_one_shapes
    assert (folder / "response-shapes-retry-2.json").is_file()
    assert json.loads((folder / "probe.json").read_text(encoding="utf-8"))["stage"] == "failed"
    assert log_modes == [("paid", True)]
