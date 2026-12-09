from __future__ import annotations

import hashlib
import json
import base64
import os
import sys
import threading
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from kling_workflow import omni_bridge


PROMPT = "PROMPT_PRIVATE_SENTINEL: 服装与动作约束"
KEY = "fake-aimaxhug-secret-key"
MODEL = "omni-fast-no-water"


class FakeCredentialStore:
    def __init__(self, key=KEY, state="PRESENT"):
        self.key = key
        self.state = state
        self.reads = 0

    def status(self):
        return {"api-key": self.state}

    def read(self):
        self.reads += 1
        if self.state != "PRESENT":
            raise RuntimeError("absent")
        return self.key


class FakeOmni:
    MODELS = ("omni-fast-v2v-no-water", "omni-fast", MODEL)
    VIDEO_ENDPOINT = "https://apis.aimaxhug.cloud/v1/videos"
    DONE = {"completed", "complete", "succeeded", "success", "done", "finished"}
    FAILED = {"failed", "failure", "error", "cancelled", "canceled", "rejected"}

    class AimaxhugError(Exception):
        def __init__(self, message, status_code=0):
            self.status_code = status_code
            super().__init__(message)

    @staticmethod
    def build_body(args):
        return {
            "model": args.model,
            # The installed provider builder strips the prompt at its boundary.
            "prompt": args.prompt.strip(),
            "aspect_ratio": args.ratio,
            "duration": args.duration,
            "image_url": args.image_url,
            "images": args.images,
        }

    @staticmethod
    def task_id_of(response):
        for node in (response.get("data", response), response):
            for key in ("task_id", "taskId", "id"):
                value = node.get(key)
                if isinstance(value, (str, int)) and not isinstance(value, bool):
                    return str(value)
        return ""

    @staticmethod
    def status_of(response):
        for node in (response.get("data", response), response):
            for key in ("task_status", "state", "status"):
                value = node.get(key)
                if isinstance(value, str) and value.strip() and not value.isdigit():
                    return value.lower().strip()
        return ""

    @staticmethod
    def video_url_of(response, inputs=()):
        for node in (response.get("data", response), response):
            value = node.get("video_url")
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value
        return ""

    @staticmethod
    def status_endpoint(model, task_id):
        return f"/v1/videos/{model}/{task_id}"

    @staticmethod
    def query(client, model, task_id, **kwargs):
        code, response = client.get_with_status(
            FakeOmni.status_endpoint(model, task_id), timeout=30
        )
        assert 200 <= code < 300
        state = response.get("state", "processing")
        result = {"state": state, "model": model, "task_id": task_id}
        if response.get("video_url"):
            result["video_url"] = response["video_url"]
        return result


class FakeClient:
    def __init__(self, *, events=None, receipt_path=None, post_response=None, get_response=None,
                 post_exception=None, get_exception=None):
        self.events = events if events is not None else []
        self.receipt_path = receipt_path
        self.post_response = post_response or (200, {"data": {"task_id": "task_123"}})
        self.get_response = get_response or (200, {"state": "processing"})
        self.post_exception = post_exception
        self.get_exception = get_exception
        self.post_calls = 0
        self.get_calls = 0
        self._requests = requests

    def post_with_status(self, path, *, json, **kwargs):
        self.events.append(("POST", path))
        self.post_calls += 1
        assert self.receipt_path is not None and self.receipt_path.exists()
        receipt = json_module.loads(self.receipt_path.read_text(encoding="utf-8"))
        assert receipt["state"] == "creation_unknown"
        assert set(json) == {"model", "prompt", "aspect_ratio", "duration", "image_url", "images"}
        assert json["aspect_ratio"] == "9:16" and json["duration"] == 10
        assert len(json["images"]) == 2
        root = self.receipt_path.parents[3]
        expected = [
            "data:image/png;base64," + base64.b64encode((root / filename).read_bytes()).decode("ascii")
            for filename in ("model.png", "reverse.png", "storyboard.png")
        ]
        assert json["image_url"] == expected[0]
        assert json["images"] == expected[1:]
        if self.post_exception is not None:
            raise self.post_exception
        return self.post_response

    def get_with_status(self, path, **kwargs):
        self.events.append(("GET", path))
        self.get_calls += 1
        if path == f"{FakeOmni.VIDEO_ENDPOINT}/models":
            return 200, {"data": {"models": [MODEL, "seedance-private-model"]}}
        if self.get_exception is not None:
            raise self.get_exception
        return self.get_response


json_module = json


def make_fixture(tmp_path: Path, *, extra_images=None):
    for name, color in (("model.png", "red"), ("reverse.png", "blue"), ("storyboard.png", "green")):
        Image.new("RGB", (24, 32), color).save(tmp_path / name)
    (tmp_path / "prompt.txt").write_text(PROMPT, encoding="utf-8")
    digest = hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()
    manifest = {
        "schema_version": 1,
        "sku": "KF0001",
        "version": "v001",
        "model": MODEL,
        "prompt_file": "prompt.txt",
        "prompt_review": {"reviewer": "Sol", "decision": "approved", "sha256": digest},
        "images": {
            "model_image": "model.png",
            "reverse_flat": "reverse.png",
            "action_storyboard": "storyboard.png",
        },
    }
    if extra_images:
        manifest["images"].update(extra_images)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return Path("manifest.json")


def bridge(tmp_path, *, client=None, creds=None, events=None, validator=None, downloader=None):
    manifest_path = make_fixture(tmp_path)
    receipt_path = tmp_path / ".omni_bridge" / "tasks" / "KF0001" / "v001.json"
    if client is None:
        client = FakeClient(events=events, receipt_path=receipt_path)
    factory_calls = []

    def client_factory(*, api_key):
        factory_calls.append(api_key)
        return client

    instance = omni_bridge.OmniBridge(
        tmp_path,
        credential_store=creds or FakeCredentialStore(),
        omni_module=FakeOmni,
        client_factory=client_factory,
        video_validator=validator,
        downloader=downloader,
    )
    return instance, manifest_path, receipt_path, factory_calls


def seed_task_record(record_path, task_id="exact_task_7"):
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "task_known", "task_id": task_id,
    }), encoding="utf-8")


def processing_log_entries(root):
    return [
        json.loads(line)
        for path in sorted((root / "06_处理日志").glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def test_preview_only_reports_safe_contract_and_never_prompt_or_base64(tmp_path):
    instance, manifest, _, _ = bridge(tmp_path)

    result = instance.preview(manifest)
    rendered = json.dumps(result, ensure_ascii=False)

    assert result["aspect_ratio"] == "9:16"
    assert result["duration_seconds"] == 10
    assert [row["role"] for row in result["inputs"]] == [
        "model_image", "reverse_flat", "action_storyboard"
    ]
    assert PROMPT not in rendered
    assert hashlib.sha256(PROMPT.encode()).hexdigest() not in rendered
    assert "base64" not in rendered.lower()


def test_offline_preview_writes_started_and_finished_log(tmp_path):
    instance, manifest, _, _ = bridge(tmp_path)

    instance.preview(manifest)

    entries = processing_log_entries(tmp_path)
    assert [entry["event"] for entry in entries] == ["started", "step", "finished"]
    assert entries[0]["network_mode"] == "offline"
    assert entries[-1]["status"] == "success"


def test_powershell_launcher_routes_omni_and_legacy_modules_separately():
    script = Path("04系统配置/运行可灵工作流.ps1").read_text(encoding="utf-8")
    marker = "if ($Command.StartsWith('Omni'"
    assert marker in script
    omni_branch, remainder = script.split(marker, 1)[1].split("} else {", 1)
    legacy_branch = remainder.split("}", 1)[0]

    assert "& $ProjectPython @CliArguments" in omni_branch
    assert "-m kling_workflow.cli" not in omni_branch
    assert "& $ProjectPython -m kling_workflow.cli @CliArguments" in legacy_branch


def test_set_credential_cli_logs_safe_result_without_opening_dialog(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(omni_bridge, "setup_credential", lambda: {"state": "cancelled"})

    assert omni_bridge.main(["set-credential"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "cancelled"
    entries = processing_log_entries(tmp_path)
    assert [entry["event"] for entry in entries] == ["started", "step", "finished"]
    assert all("api_key" not in json.dumps(entry).lower() for entry in entries)


@pytest.mark.parametrize("argv,secret", [
    (["read-only-check", "--model", "https://URL-SENTINEL.invalid/private?token=SECRET"],
     "https://URL-SENTINEL.invalid/private?token=SECRET"),
    (["preview", "--manifest", "manifest.json", "--unknown-secret", "RAW-ARG-SENTINEL"],
     "RAW-ARG-SENTINEL"),
])
def test_cli_parse_errors_hide_raw_arguments_and_write_safe_failure_log(
    tmp_path, monkeypatch, capsys, argv, secret
):
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(tmp_path))

    exit_code = omni_bridge.main(argv)

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert secret not in captured.err
    assert "参数无效" in captured.err
    entries = processing_log_entries(tmp_path)
    assert [entry["event"] for entry in entries] == ["started", "step", "finished"]
    assert entries[0]["command"] == "omni-parse-error"
    assert entries[-1]["status"] == "failure"
    assert entries[-1]["exit_code"] == 2
    assert secret not in json.dumps(entries, ensure_ascii=False)


def test_omni_video_validator_requires_ten_seconds_and_full_decode(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        omni_bridge,
        "validate_video",
        lambda path, **kwargs: calls.append((path, kwargs)) or {"ok": False},
    )
    instance = omni_bridge.OmniBridge(tmp_path, omni_module=FakeOmni)

    instance.video_validator(tmp_path / "candidate.mp4")

    assert calls[0][1]["decode_all_frames"] is True
    assert calls[0][1]["expected_duration_seconds"] == 10.0


def test_request_body_preserves_reviewed_prompt_bytes_after_provider_builder(tmp_path):
    instance, manifest_path, _, _ = bridge(tmp_path)
    reviewed_prompt = f"\n{PROMPT}\r\n"
    prompt_path = tmp_path / "prompt.txt"
    prompt_path.write_bytes(reviewed_prompt.encode("utf-8"))
    manifest_file = tmp_path / manifest_path
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest["prompt_review"]["sha256"] = hashlib.sha256(
        reviewed_prompt.encode("utf-8")
    ).hexdigest()
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

    prepared = instance._prepare(manifest_path, include_image_bytes=True)
    body = instance._body(prepared)

    assert body["prompt"].encode("utf-8") == reviewed_prompt.encode("utf-8")
    assert hashlib.sha256(body["prompt"].encode("utf-8")).hexdigest() == manifest[
        "prompt_review"
    ]["sha256"]


@pytest.mark.parametrize("extra", [
    {"front_flat": "model.png"},
    {"fabric_photo": "reverse.png"},
    {"action_video": "storyboard.png"},
])
def test_preview_rejects_any_extra_reference_role(tmp_path, extra):
    path = make_fixture(tmp_path, extra_images=extra)
    instance = omni_bridge.OmniBridge(tmp_path, omni_module=FakeOmni)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.preview(path)


def test_preview_rejects_prompt_changed_after_review(tmp_path):
    path = make_fixture(tmp_path)
    (tmp_path / "prompt.txt").write_text(PROMPT + " changed", encoding="utf-8")
    instance = omni_bridge.OmniBridge(tmp_path, omni_module=FakeOmni)

    with pytest.raises(omni_bridge.OmniBridgeError, match="审核记录"):
        instance.preview(path)


def test_submit_requires_explicit_paid_confirmation_before_credentials(tmp_path):
    creds = FakeCredentialStore()
    instance, manifest, _, factory_calls = bridge(tmp_path, creds=creds)

    with pytest.raises(omni_bridge.OmniBridgeError, match="paid"):
        instance.submit(manifest, paid_confirmation=False)

    assert creds.reads == 0
    assert factory_calls == []
    entries = processing_log_entries(tmp_path)
    assert [entry["event"] for entry in entries] == ["started", "finished"]
    assert entries[0]["paid_authorization_present"] is False
    assert entries[-1]["paid_creation_status"] == "not_observed"


def test_absent_key_never_constructs_client_or_posts(tmp_path):
    events = []
    creds = FakeCredentialStore(state="ABSENT")
    instance, manifest, _, factory_calls = bridge(tmp_path, creds=creds, events=events)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    assert factory_calls == []
    assert events == []


def test_missing_real_client_dependency_is_detected_before_credential_access(tmp_path, monkeypatch):
    class CountingCredentialStore:
        status_calls = 0
        read_calls = 0

        def status(self):
            self.status_calls += 1
            return {"api-key": "PRESENT"}

        def read(self):
            self.read_calls += 1
            return KEY

    store = CountingCredentialStore()
    instance = omni_bridge.OmniBridge(
        tmp_path, credential_store=store, omni_module=FakeOmni
    )
    monkeypatch.setattr(omni_bridge.importlib.util, "find_spec", lambda name: None)

    with pytest.raises(omni_bridge.OmniBridgeError, match="requests"):
        instance._client()

    assert store.status_calls == 0
    assert store.read_calls == 0


def test_loading_installed_module_disables_dotenv_file_loading(tmp_path, monkeypatch):
    scripts = tmp_path / ".codex" / "skills" / "aimaxhug-generation" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "omni_video.py").write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
        "from shared_client import AimaxhugClient\n"
        "from shared_markers import mark_url\n"
        "MODELS = ()\nVIDEO_ENDPOINT = 'https://example.test/videos'\n",
        encoding="utf-8",
    )
    (scripts / "shared_client.py").write_text(
        "from shared_config import load_config\n"
        "class AimaxhugClient:\n    def __init__(self, api_key=None): pass\n",
        encoding="utf-8",
    )
    (scripts / "shared_config.py").write_text(
        "from dotenv import load_dotenv\n"
        "load_dotenv()\ndef load_config(): return {}\n",
        encoding="utf-8",
    )
    (scripts / "shared_markers.py").write_text(
        "def mark_url(value): return value\n", encoding="utf-8"
    )
    dotenv = types.ModuleType("dotenv")
    calls = []

    def forbidden_load_dotenv(*args, **kwargs):
        calls.append("called")
        raise AssertionError("dotenv loader must be disabled before importing the skill")

    dotenv.load_dotenv = forbidden_load_dotenv
    monkeypatch.setitem(sys.modules, "dotenv", dotenv)
    for module_name in (
        "shared_client", "shared_config", "shared_markers", "_codex_aimaxhug_omni_video"
    ):
        monkeypatch.delitem(sys.modules, module_name, raising=False)
    monkeypatch.setattr(omni_bridge.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "0")
    original_path = list(sys.path)

    try:
        module = omni_bridge._load_omni_module()
    finally:
        sys.path[:] = original_path

    assert module.MODELS == ()
    assert calls == []
    assert os.environ["PYTHON_DOTENV_DISABLED"] == "0"


def test_submit_injects_key_in_memory_and_persists_task_id_before_status_get(tmp_path):
    events = []
    receipt_path = tmp_path / ".omni_bridge" / "tasks" / "KF0001" / "v001.json"
    client = FakeClient(events=events, receipt_path=receipt_path)
    instance, manifest, _, factory_calls = bridge(tmp_path, client=client, events=events)
    original_get = client.get_with_status
    get_observations = []

    def observing_get(path, **kwargs):
        main_record = json.loads(receipt_path.read_text(encoding="utf-8"))
        task_receipt = json.loads(
            receipt_path.with_name("v001.task.json").read_text(encoding="utf-8")
        )
        assert main_record["state"] == "task_known"
        assert main_record["task_id"] == "task_123"
        assert task_receipt["state"] == "task_known"
        assert task_receipt["task_id"] == main_record["task_id"]
        assert path == f"/v1/videos/{MODEL}/task_123"
        get_observations.append(path)
        return original_get(path, **kwargs)

    client.get_with_status = observing_get
    result = instance.submit(manifest, paid_confirmation=True)

    assert factory_calls == [KEY]
    assert result["task_id"] == "task_123"
    assert get_observations == [f"/v1/videos/{MODEL}/task_123"]
    assert events[0][0] == "POST" and events[1][0] == "GET"
    receipt_text = receipt_path.read_text(encoding="utf-8")
    assert KEY not in receipt_text and PROMPT not in receipt_text
    log_text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "06_处理日志").glob("*.jsonl"))
    assert KEY not in log_text and PROMPT not in log_text
    assert hashlib.sha256(PROMPT.encode()).hexdigest() not in log_text
    assert "data:image" not in log_text and "https://" not in log_text
    assert processing_log_entries(tmp_path)[-1]["paid_creation_status"] == "task_known"


def test_task_id_receipt_survives_main_record_replace_failure_and_resume(tmp_path, monkeypatch):
    events = []
    instance, manifest, receipt_path, _ = bridge(tmp_path, events=events)

    def fail_replace(source, destination):
        raise PermissionError("simulated replace failure")

    monkeypatch.setattr(omni_bridge.os, "replace", fail_replace)
    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    task_receipt_path = receipt_path.with_name("v001.task.json")
    assert json.loads(task_receipt_path.read_text(encoding="utf-8"))["task_id"] == "task_123"
    assert json.loads(receipt_path.read_text(encoding="utf-8"))["state"] == "creation_unknown"

    result = instance.resume("KF0001", "v001")

    assert result["task_id"] == "task_123"
    assert events == [("POST", FakeOmni.VIDEO_ENDPOINT), ("GET", f"/v1/videos/{MODEL}/task_123")]


def test_submit_blocks_repost_when_only_canonical_task_receipt_survives(tmp_path):
    events = []
    instance, manifest, record_path, _ = bridge(tmp_path, events=events)
    instance.submit(manifest, paid_confirmation=True)
    task_receipt = record_path.with_name("v001.task.json")
    assert task_receipt.is_file()

    record_path.unlink()
    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    assert [event[0] for event in events].count("POST") == 1


def test_submit_blocks_post_when_only_staged_receipt_exists(tmp_path):
    events = []
    instance, manifest, record_path, _ = bridge(tmp_path, events=events)
    record_path.parent.mkdir(parents=True)
    _, staged = instance._task_receipt_paths(record_path)
    staged.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "task_known", "task_id": "task_123",
    }), encoding="utf-8")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    assert events == []


def test_submit_blocks_post_when_canonical_and_staged_receipts_conflict(tmp_path):
    events = []
    instance, manifest, record_path, _ = bridge(tmp_path, events=events)
    record_path.parent.mkdir(parents=True)
    canonical, staged = instance._task_receipt_paths(record_path)
    canonical_record = {
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "task_known", "task_id": "task_canonical",
    }
    staged_record = {**canonical_record, "task_id": "task_staged"}
    canonical.write_text(json.dumps(canonical_record), encoding="utf-8")
    staged.write_text(json.dumps(staged_record), encoding="utf-8")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    assert events == []


def test_same_version_concurrent_submit_is_serialized_across_post(tmp_path):
    events = []
    entered_post = threading.Event()
    release_post = threading.Event()

    class BlockingClient(FakeClient):
        def post_with_status(self, path, *, json, **kwargs):
            result = super().post_with_status(path, json=json, **kwargs)
            entered_post.set()
            assert release_post.wait(5)
            return result

    first_client = BlockingClient(
        events=events, receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json"
    )
    first, manifest, record_path, _ = bridge(tmp_path, client=first_client, events=events)
    second, second_manifest, _, _ = bridge(tmp_path, events=events)

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        first_submit = pool.submit(first.submit, manifest, paid_confirmation=True)
        try:
            assert entered_post.wait(5)
            # Reproduce removal of the main record while the first POST is unresolved.
            record_path.unlink()
            with pytest.raises(omni_bridge.OmniBridgeError):
                second.submit(second_manifest, paid_confirmation=True)
        finally:
            release_post.set()
        first_submit.result(timeout=5)

    assert [event[0] for event in events].count("POST") == 1


def test_missing_task_id_stays_unknown_and_blocks_a_second_post(tmp_path):
    events = []
    client = FakeClient(
        events=events,
        receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json",
        post_response=(502, {"message": "provider response includes private sentinel"}),
    )
    instance, manifest, receipt_path, _ = bridge(tmp_path, client=client, events=events)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)
    assert json.loads(receipt_path.read_text(encoding="utf-8"))["state"] == "creation_unknown"
    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)
    assert [event[0] for event in events] == ["POST"]
    assert "private sentinel" not in str(events)
    log_text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "06_处理日志").glob("*.jsonl"))
    assert "private sentinel" not in log_text
    finished = [entry for entry in processing_log_entries(tmp_path) if entry["event"] == "finished"]
    assert [entry["paid_creation_status"] for entry in finished] == [
        "creation_unknown", "not_observed"
    ]


def wrapped_client_error(cause, status_code):
    try:
        raise cause
    except Exception as inner:
        try:
            raise FakeOmni.AimaxhugError("PRIVATE_DIAGNOSTIC_SENTINEL", status_code) from inner
        except FakeOmni.AimaxhugError as wrapped:
            return wrapped


def diagnostic_entry(root):
    return next(
        entry for entry in processing_log_entries(root)
        if entry.get("event") == "step" and entry.get("reason") == "Omni创建调用诊断"
    )


def diagnostic_fields(entry):
    return dict(part.split("=", 1) for part in entry["evidence"].split(";"))


@pytest.mark.parametrize(("failure", "status", "failure_kind"), [
    ("timeout", 0, "timeout"),
    ("connection", 0, "connection"),
    ("non_json_502", 502, "response_parse"),
])
def test_submit_logs_allowlisted_post_exception_diagnostics_without_sensitive_text(
    tmp_path, failure, status, failure_kind
):
    import requests

    cause_type = {
        "timeout": requests.exceptions.Timeout,
        "connection": requests.exceptions.ConnectionError,
        "non_json_502": ValueError,
    }[failure]
    events = []
    client = FakeClient(
        events=events,
        receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json",
        post_exception=wrapped_client_error(cause_type("PRIVATE_DIAGNOSTIC_SENTINEL"), status),
    )
    client._requests = requests
    instance, manifest, record_path, _ = bridge(tmp_path, client=client, events=events)
    prepared = instance._prepare(manifest, include_image_bytes=True)
    expected_body = instance._body(prepared)
    expected_bytes = len(
        requests.models.complexjson.dumps(expected_body, allow_nan=False).encode("utf-8")
    )

    with pytest.raises(omni_bridge.OmniBridgeError) as raised:
        instance.submit(manifest, paid_confirmation=True)

    entry = diagnostic_entry(tmp_path)
    fields = diagnostic_fields(entry)
    assert entry["result"] == "creation_unknown"
    assert entry["exception"] == failure_kind
    assert fields["phase"] == "create_post"
    assert int(fields["elapsed_ms"]) >= 0
    assert fields["attempt_count"] == "1"
    assert fields["reference_count"] == "3"
    assert fields["request_json_bytes"] == str(expected_bytes)
    assert fields["http_status"] == ("null" if status == 0 else str(status))
    assert client.post_calls == 1 and [event[0] for event in events] == ["POST"]
    assert json.loads(record_path.read_text(encoding="utf-8"))["state"] == "creation_unknown"
    all_safe_output = json.dumps(processing_log_entries(tmp_path), ensure_ascii=False) + str(raised.value)
    assert "PRIVATE_DIAGNOSTIC_SENTINEL" not in all_safe_output


def test_submit_logs_http_rejection_without_task_id_as_safe_diagnostic(tmp_path):
    events = []
    client = FakeClient(
        events=events,
        receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json",
        post_response=(422, {"message": "PRIVATE_DIAGNOSTIC_SENTINEL"}),
    )
    instance, manifest, record_path, _ = bridge(tmp_path, client=client, events=events)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.submit(manifest, paid_confirmation=True)

    entry = diagnostic_entry(tmp_path)
    fields = diagnostic_fields(entry)
    assert entry["result"] == "creation_unknown"
    assert entry["exception"] == "http_rejection"
    assert fields["http_status"] == "422"
    assert fields["attempt_count"] == "1"
    assert client.post_calls == 1 and [event[0] for event in events] == ["POST"]
    assert json.loads(record_path.read_text(encoding="utf-8"))["task_id"] is None
    assert "PRIVATE_DIAGNOSTIC_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)


def test_submit_persists_task_id_before_diagnostic_for_http_error_with_task_id(tmp_path):
    events = []
    client = FakeClient(
        events=events,
        receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json",
        post_response=(400, {"data": {"task_id": "task_123"}, "message": "PRIVATE_DIAGNOSTIC_SENTINEL"}),
    )
    instance, manifest, record_path, _ = bridge(tmp_path, client=client, events=events)

    result = instance.submit(manifest, paid_confirmation=True)

    entry = diagnostic_entry(tmp_path)
    fields = diagnostic_fields(entry)
    receipt_path = record_path.with_name("v001.task.json")
    assert result["task_id"] == "task_123" and result["state"] == "task_known"
    assert json.loads(receipt_path.read_text(encoding="utf-8"))["task_id"] == "task_123"
    assert json.loads(record_path.read_text(encoding="utf-8"))["state"] == "task_known"
    assert entry["result"] == "task_known"
    assert entry["exception"] == "http_rejection"
    assert fields["http_status"] == "400"
    assert client.post_calls == 1 and [event[0] for event in events] == ["POST", "GET"]
    assert "PRIVATE_DIAGNOSTIC_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)


def test_diagnostic_log_failure_does_not_lose_persisted_task_id_or_repeat_post(
    tmp_path, monkeypatch
):
    events = []
    client = FakeClient(
        events=events,
        receipt_path=tmp_path / ".omni_bridge/tasks/KF0001/v001.json",
        post_response=(400, {"data": {"task_id": "task_123"}}),
    )
    instance, manifest, record_path, _ = bridge(tmp_path, client=client, events=events)
    original_record_step = omni_bridge.ProcessingLog.record_step

    def fail_diagnostic(self, **kwargs):
        if kwargs.get("reason") == "Omni创建调用诊断":
            raise omni_bridge.ProcessingLogError("PRIVATE_DIAGNOSTIC_SENTINEL")
        return original_record_step(self, **kwargs)

    monkeypatch.setattr(omni_bridge.ProcessingLog, "record_step", fail_diagnostic)
    with pytest.raises(omni_bridge.ProcessingLogError):
        instance.submit(manifest, paid_confirmation=True)

    receipt_path = record_path.with_name("v001.task.json")
    assert json.loads(receipt_path.read_text(encoding="utf-8"))["task_id"] == "task_123"
    assert json.loads(record_path.read_text(encoding="utf-8"))["state"] == "task_known"
    assert client.post_calls == 1 and [event[0] for event in events] == ["POST"]


def test_resume_pending_review_local_return_is_logged(tmp_path):
    instance, _, receipt_path, _ = bridge(tmp_path)
    review_dir = tmp_path / "02_待审核"
    review_dir.mkdir()
    output = review_dir / "Omni_KF0001_v001_existing.mp4"
    output.write_bytes(b"already validated")
    receipt_path.parent.mkdir(parents=True)
    receipt_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "pending_human_review", "task_id": "task_review",
        "local_path": "02_待审核/Omni_KF0001_v001_existing.mp4",
    }), encoding="utf-8")

    result = instance.resume("KF0001", "v001")

    assert result["review_status"] == "pending_human_review"
    entries = processing_log_entries(tmp_path)
    assert [entry["event"] for entry in entries] == ["started", "step", "finished"]
    assert entries[0]["network_mode"] == "read_only"


def test_resume_queries_exact_recorded_task_without_creating(tmp_path):
    events = []
    instance, manifest, receipt_path, _ = bridge(tmp_path, events=events)
    receipt_path.parent.mkdir(parents=True)
    receipt_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "task_known", "task_id": "exact_task_7",
    }), encoding="utf-8")

    result = instance.resume("KF0001", "v001")

    assert result["task_id"] == "exact_task_7"
    assert events == [("GET", f"/v1/videos/{MODEL}/exact_task_7")]


def test_resume_records_matching_http_200_remote_failure_as_terminal(tmp_path):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=(200, {
        "success": False,
        "data": {"task_id": task_id, "task_status": "failed", "message": "PRIVATE_STATUS_SENTINEL"},
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    result = instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert result["state"] == "remote_failed"
    assert result["remote_state"] == "failed"
    assert saved["state"] == "remote_failed" and saved["task_id"] == task_id
    assert entry["result"] == "remote_failed"
    assert "task_id_echo=matched" in entry["evidence"]
    assert "video_field_present=false" in entry["evidence"]
    assert client.get_calls == 1 and client.post_calls == 0
    assert "PRIVATE_STATUS_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)

    result = instance.resume("KF0001", "v001")
    assert result["state"] == "remote_failed"
    assert client.get_calls == 1 and client.post_calls == 0


@pytest.mark.parametrize("response", [
    {"success": False, "status": "error", "message": "PRIVATE_STATUS_SENTINEL"},
    {"success": False, "status": "failed", "message": "PRIVATE_STATUS_SENTINEL"},
    {"status": "completed", "video_url": "https://cdn.example.test/private.mp4"},
])
def test_unmatched_terminal_or_media_response_without_task_id_echo_is_not_accepted(tmp_path, response):
    events = []
    client = FakeClient(events=events, get_response=(200, response))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path)
    download_calls = []
    instance._download_validate_and_publish = lambda *args: download_calls.append(args)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert saved["state"] == "task_known" and saved["task_id"] == "exact_task_7"
    assert entry["result"] == "task_id_unverified"
    assert "task_id_echo=absent" in entry["evidence"]
    assert client.get_calls == 1 and client.post_calls == 0
    assert download_calls == []
    assert "PRIVATE_STATUS_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)


@pytest.mark.parametrize(("error_code", "failure_kind"), [
    ("context_deadline_exceeded", "timeout"),
    ("reference_upload_timeout", "upload_timeout"),
    ("upload_timeout", "upload_timeout"),
])
def test_task_failure_error_code_uses_supported_specificity(tmp_path, error_code, failure_kind):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=(200, {
        "task_id": task_id, "state": "failed", "error_code": error_code,
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    result = instance.resume("KF0001", "v001")

    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert result["state"] == "remote_failed"
    assert entry["exception"] == failure_kind
    assert client.get_calls == 1 and client.post_calls == 0


@pytest.mark.parametrize(("get_response", "get_exception", "failure_kind"), [
    ((502, {"success": False, "data": {"task_id": "exact_task_7", "state": "failed"}}), None, "server_error"),
    (None, requests.exceptions.Timeout("PRIVATE_STATUS_SENTINEL"), "timeout"),
    (None, requests.exceptions.ConnectionError("PRIVATE_STATUS_SENTINEL"), "connection"),
    (None, wrapped_client_error(ValueError("PRIVATE_STATUS_SENTINEL"), 502), "parse"),
])
def test_resume_query_failure_keeps_task_known_and_logs_fixed_category(
    tmp_path, get_response, get_exception, failure_kind
):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=get_response, get_exception=get_exception)
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert saved["state"] == "task_known" and saved["task_id"] == task_id
    assert entry["exception"] == failure_kind
    assert client.get_calls == 1 and client.post_calls == 0
    assert "PRIVATE_STATUS_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)


def test_resume_generic_success_false_is_not_terminal_without_failed_task_state(tmp_path):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=(200, {
        "success": False,
        "data": {"task_id": task_id, "state": "processing", "message": "PRIVATE_STATUS_SENTINEL"},
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert saved["state"] == "task_known"
    assert entry["result"] == "query_unavailable"
    assert entry["exception"] == "unknown"
    assert client.get_calls == 1 and client.post_calls == 0
    assert "PRIVATE_STATUS_SENTINEL" not in json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)


def test_resume_processing_state_is_preserved_and_returned(tmp_path):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=(200, {
        "data": {"task_id": task_id, "task_status": "processing"},
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    result = instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    assert result["state"] == "task_known" and result["remote_state"] == "processing"
    assert saved["state"] == "task_known" and saved["task_id"] == task_id
    assert client.get_calls == 1 and client.post_calls == 0


def test_resume_rejects_mismatched_task_id_echo_without_accepting_status_or_media(tmp_path):
    events = []
    client = FakeClient(events=events, get_response=(200, {
        "task_id": "different_task", "state": "failed",
        "video_url": "https://cdn.example.test/PRIVATE_STATUS_SENTINEL.mp4",
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path)

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert saved["state"] == "task_known"
    assert entry["result"] == "task_id_mismatch"
    assert "task_id_echo=mismatch" in entry["evidence"]
    assert "video_field_present=false" in entry["evidence"]
    assert client.get_calls == 1 and client.post_calls == 0
    rendered = json.dumps(processing_log_entries(tmp_path), ensure_ascii=False)
    assert "PRIVATE_STATUS_SENTINEL" not in rendered


def test_resume_completed_without_video_field_is_distinguished_and_keeps_task(tmp_path):
    events = []
    task_id = "exact_task_7"
    client = FakeClient(events=events, get_response=(200, {
        "task_id": task_id, "state": "completed",
    }))
    instance, _, record_path, _ = bridge(tmp_path, client=client, events=events)
    seed_task_record(record_path, task_id)

    with pytest.raises(omni_bridge.OmniBridgeError, match="没有提供成片地址"):
        instance.resume("KF0001", "v001")

    saved = json.loads(record_path.read_text(encoding="utf-8"))
    entry = next(item for item in processing_log_entries(tmp_path)
                 if item.get("reason") == "Omni状态查询诊断")
    assert saved["state"] == "task_known" and saved["task_id"] == task_id
    assert entry["result"] == "completed_without_video"
    assert "video_field_present=false" in entry["evidence"]
    assert client.get_calls == 1 and client.post_calls == 0


def test_resume_unknown_without_task_id_makes_no_network_call(tmp_path):
    events = []
    instance, _, receipt_path, _ = bridge(tmp_path, events=events)
    receipt_path.parent.mkdir(parents=True)
    receipt_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "creation_unknown", "task_id": None,
    }), encoding="utf-8")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")
    assert events == []


def test_resume_rejects_recovery_receipt_for_different_model(tmp_path):
    events = []
    instance, _, receipt_path, _ = bridge(tmp_path, events=events)
    receipt_path.parent.mkdir(parents=True)
    receipt_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "creation_unknown", "task_id": None,
    }), encoding="utf-8")
    receipt_path.with_name("v001.task.json").write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": "omni-fast", "state": "task_known", "task_id": "task_wrong_model",
    }), encoding="utf-8")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")

    assert events == []


def test_resume_rejects_tampered_pending_path_before_returning_local_file(tmp_path):
    events = []
    instance, _, receipt_path, _ = bridge(tmp_path, events=events)
    receipt_path.parent.mkdir(parents=True)
    receipt_path.write_text(json.dumps({
        "schema_version": 1, "sku": "KF0001", "version": "v001",
        "model": MODEL, "state": "pending_human_review", "task_id": "task_known",
        "local_path": "../../prompt.txt",
    }), encoding="utf-8")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")
    assert events == []


def test_read_only_check_uses_only_get_and_filters_model_names(tmp_path):
    events = []
    instance, _, _, factory_calls = bridge(tmp_path, events=events)

    result = instance.read_only_check(MODEL)

    assert factory_calls == [KEY]
    assert events == [("GET", f"{FakeOmni.VIDEO_ENDPOINT}/models")]
    assert result["endpoint_access"] == "http_2xx"
    assert result["http_status"] == 200
    assert result["selected_model_listed"] is True
    assert "seedance-private-model" not in json.dumps(result)


@pytest.mark.parametrize("url", [
    "http://media.example.test/video.mp4",
    "https://127.0.0.1/private.mp4",
    "https://user:password@media.example.test/video.mp4",
    "https://media.example.test/video.mp4#fragment",
])
def test_output_url_guard_rejects_unsafe_urls_even_with_public_dns(url, monkeypatch):
    calls = []
    monkeypatch.setattr(
        omni_bridge.socket,
        "getaddrinfo",
        lambda host, port, type: calls.append((host, port)) or [
            (None, None, None, None, ("93.184.216.34", port))
        ],
    )
    with pytest.raises(omni_bridge.OmniBridgeError):
        omni_bridge._public_https_url(url)
    assert calls == []


def test_output_url_guard_accepts_public_https_host_using_fake_dns(monkeypatch):
    monkeypatch.setattr(
        omni_bridge.socket,
        "getaddrinfo",
        lambda host, port, type: [(None, None, None, None, ("93.184.216.34", port))],
    )

    assert omni_bridge._public_https_url("https://cdn.example.test/output.mp4") == (
        "https://cdn.example.test/output.mp4"
    )


def test_completed_download_is_validated_and_pending_human_review(tmp_path, monkeypatch):
    events = []
    task_id = "task_download"
    client = FakeClient(events=events, get_response=(200, {
        "task_id": task_id, "state": "completed",
        "video_url": "https://cdn.example.test/private-output.mp4?signature=hidden",
    }))
    instance, manifest, receipt_path, _ = bridge(tmp_path, client=client, events=events)
    candidate_source = tmp_path / "candidate.mp4"
    candidate_source.write_bytes(b"mock-video-bytes")

    def downloader(url, staging_path):
        assert url == "https://cdn.example.test/private-output.mp4?signature=hidden"
        staging_path.write_bytes(candidate_source.read_bytes())
        return staging_path

    def validator(path):
        assert path.read_bytes() == b"mock-video-bytes"
        return {"ok": True, "width": 1080, "height": 1920, "duration": 10.0}

    instance.downloader = downloader
    instance.video_validator = validator
    monkeypatch.setattr(
        omni_bridge.socket,
        "getaddrinfo",
        lambda host, port, type: [(None, None, None, None, ("93.184.216.34", port))],
    )
    receipt_path.parent.mkdir(parents=True)
    seed_task_record(receipt_path, task_id)

    result = instance.resume("KF0001", "v001")

    path = Path(result["local_path"])
    assert path.parent == tmp_path / "02_待审核"
    assert path.is_file() and result["review_status"] == "pending_human_review"
    assert "signature=hidden" not in json.dumps(result)
    assert "private-output" not in receipt_path.read_text(encoding="utf-8")


def test_failed_publish_copy_never_leaves_partial_mp4_in_review_folder(tmp_path, monkeypatch):
    instance, _, _, _ = bridge(tmp_path)

    def stage_candidate(url, staging):
        staging.write_bytes(b"complete-candidate")
        return staging

    instance.downloader = stage_candidate
    instance.video_validator = lambda path: {
        "ok": True, "width": 1080, "height": 1920, "duration": 10.0
    }
    monkeypatch.setattr(
        omni_bridge.socket,
        "getaddrinfo",
        lambda host, port, type: [(None, None, None, None, ("93.184.216.34", port))],
    )

    def copy_then_fail(source, target, length):
        target.write(source.read(4))
        raise OSError("simulated disk interruption")

    monkeypatch.setattr(omni_bridge.shutil, "copyfileobj", copy_then_fail)
    with pytest.raises(omni_bridge.OmniBridgeError):
        instance._download_validate_and_publish(
            "https://cdn.example.test/candidate.mp4",
            {"sku": "KF0001", "version": "v001"},
        )

    review_dir = tmp_path / "02_待审核"
    assert not list(review_dir.glob("*.mp4"))
    assert not list(review_dir.glob("*.tmp"))


@pytest.mark.parametrize("report", [
    # Omni 仍按 9:16 精确判定：横版 1920x1080 属于不合格样本。
    # 宽度 >= 720 的放宽口径只适用于 MiniMax，不适用于 Omni。
    {"ok": True, "width": 1920, "height": 1080, "duration": 10.0},
    {"ok": True, "width": 1080, "height": 1920, "duration": 10.01},
    {"ok": False, "width": 1080, "height": 1920, "duration": 10.0},
])
def test_invalid_completed_video_never_enters_review_folder(tmp_path, monkeypatch, report):
    instance, _, receipt_path, _ = bridge(tmp_path)
    staged_bytes = b"mock-video"

    def downloader(url, staging_path):
        staging_path.write_bytes(staged_bytes)
        return staging_path

    instance.downloader = downloader
    instance.video_validator = lambda path: report
    monkeypatch.setattr(
        omni_bridge.socket,
        "getaddrinfo",
        lambda host, port, type: [(None, None, None, None, ("93.184.216.34", port))],
    )
    receipt_path.parent.mkdir(parents=True)
    client = FakeClient(get_response=(200, {
        "task_id": "task_invalid_output", "state": "completed",
        "video_url": "https://cdn.example.test/output.mp4",
    }))
    instance.client_factory = lambda **kwargs: client
    seed_task_record(receipt_path, "task_invalid_output")

    with pytest.raises(omni_bridge.OmniBridgeError):
        instance.resume("KF0001", "v001")
    assert not list((tmp_path / "02_待审核").glob("*.mp4"))


def test_existing_credential_skips_dialog_and_reports_only_presence():
    creds = FakeCredentialStore()
    asked = []

    result = omni_bridge.setup_credential(creds, ask_secret=lambda: asked.append(True))

    assert result == {"state": "credential_present", "updated": False}
    assert asked == []
    assert creds.reads == 0


def test_absent_credential_dialog_cancellation_does_not_store():
    class Store(FakeCredentialStore):
        def set_secret(self, value):
            pytest.fail("cancel must not write")

    result = omni_bridge.setup_credential(
        Store(state="ABSENT"), ask_secret=lambda: None
    )

    assert result == {"state": "cancelled", "updated": False}


def test_absent_credential_is_saved_without_echoing_secret():
    class Store(FakeCredentialStore):
        def __init__(self):
            super().__init__(state="ABSENT")
            self.saved = None

        def set_secret(self, value):
            self.saved = value
            self.state = "PRESENT"

    store = Store()
    result = omni_bridge.setup_credential(store, ask_secret=lambda: KEY)

    assert result == {"state": "credential_present", "updated": True}
    assert store.saved == KEY
    assert KEY not in json.dumps(result)

