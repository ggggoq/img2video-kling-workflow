"""Production contracts tested with real bridges and offline transport doubles."""
import hashlib
import importlib
import importlib.util
import json
import socket
from types import SimpleNamespace

import pytest
from PIL import Image

from kling_workflow import minimax_bridge, muse_bridge, omni_bridge


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network forbidden")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(muse_bridge, "probe_video_source", lambda path: 20.0)
    monkeypatch.setattr(omni_bridge, "_load_omni_module", lambda: SimpleNamespace(
        MODELS=omni_bridge._MODELS))


def api():
    assert importlib.util.find_spec("kling_workflow.model_test_adapters"), "adapter missing"
    return importlib.import_module("kling_workflow.model_test_adapters")


def make_job(root, provider="minimax"):
    images = {}
    for role in ("model_image", "reverse_flat", "action_storyboard", "reverse_worn"):
        path = root / (role + ".png")
        Image.new("RGB", (256, 256), "blue").save(path)
        images[role] = path.name
    (root / "prompt.txt").write_text("保持动作速度与顺序", encoding="utf-8")
    (root / "source.mp4").write_bytes(b"offline source fixture")
    model = {"minimax": "minimax-h3-2k", "muse": "muse-video-pro",
             "omni": "omni-fast-no-water"}[provider]
    job = dict(key="case-1", provider=provider, sku="SKU1", version="v3007", model=model)
    if provider == "muse":
        job["inputs"] = dict(prompt_file="prompt.txt", **{
            k: v for k, v in images.items() if k != "reverse_worn"})
        return job
    data = dict(schema_version=1, sku="SKU1", version="v3007", model=model,
                prompt_file="prompt.txt", images=images)
    if provider == "minimax":
        data.update(group_number=3, duration=10, ratio="9:16", action_source={
            "path": "source.mp4", "sha256": hashlib.sha256((root / "source.mp4").read_bytes()).hexdigest(),
            "source_start_seconds": 3.5, "source_end_seconds": 13.5})
    else:
        data["images"].pop("reverse_worn")
        data["prompt_review"] = dict(reviewer="Sol", decision="approved",
            sha256=hashlib.sha256((root / "prompt.txt").read_bytes()).hexdigest())
    (root / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    job["manifest"] = "manifest.json"
    return job


class Credentials:
    def status(self):
        return {"api-key": "PRESENT"}


class Client:
    def __init__(self):
        self.posts = []
        self.queries = []
    def post_video(self, body):
        self.posts.append(body)
        return 200, {"task_id": "exact-123", "status": "queued"}
    def get_task(self, *args):
        self.queries.append(args)
        return 200, {"task_id": "exact-123", "status": "processing"}
    def close(self):
        pass


def approve(root, job):
    if job["provider"] == "minimax":
        bridge = minimax_bridge.MiniMaxBridge(root)
        prepared = bridge.prepare(job["manifest"])
        bridge.review(prepared)
        doc = bridge.store.review_record(job["sku"], job["version"])
        approval = {k: v for k, v in doc.items() if k in minimax_bridge._APPROVAL_FIELDS}
        approval.update(reviewer="human", decision="approved")
        (root / "approval.json").write_text(json.dumps(approval), encoding="utf-8")
        job["approval_file"] = "approval.json"
    else:
        prepared = muse_bridge.prepare_image_request((root / "prompt.txt").read_bytes(),
            root / "model_image.png", root / "reverse_flat.png", root / "action_storyboard.png")
        muse_bridge.MuseBridge(root, client=None, credential_store=None).review(
            prepared, sku=job["sku"], version=job["version"])
        job["prompt_sha256"] = prepared.prompt_sha256


def test_registry_is_explicit(tmp_path):
    registry = api().ProductionAdapters(tmp_path)
    assert registry.supported_providers() == ["minimax", "muse", "omni"]
    assert api().supported_providers() == registry.supported_providers()
    with pytest.raises(api().AdapterError, match="unsupported_provider"):
        registry.get("kling")
    with pytest.raises(api().AdapterError, match="unsupported_provider"):
        registry.get("seedance")


@pytest.mark.parametrize("provider", ["minimax", "muse", "omni"])
def test_preflight_offline_identity_fingerprint_and_inputs(tmp_path, provider):
    job = make_job(tmp_path, provider)
    adapter = api().ProductionAdapters(tmp_path).get(provider)
    first = adapter.preflight(job)
    assert first["state"] == "offline_preflight_passed"
    assert first["sku"] == job["sku"] and len(first["fingerprint"]) == 64
    assert first["inputs"]
    Image.new("RGB", (256, 256), "red").save(tmp_path / "model_image.png")
    assert adapter.preflight(job)["fingerprint"] != first["fingerprint"]
    assert adapter.submit(job, paid_confirmation=False)["error_category"] == "paid_confirmation_required"


@pytest.mark.parametrize("field,value", [("sku", "OTHER"), ("version", "v002"),
    ("model", "minimax-h3-768p"), ("group_number", 2)])
def test_identity_mismatch_blocks_before_execution(tmp_path, field, value):
    job = make_job(tmp_path)
    job[field] = value
    result = api().ProductionAdapters(tmp_path).get("minimax").preflight(job)
    assert result["error_category"] == "identity_mismatch"


def test_draft_preflight_does_not_fabricate_approval(tmp_path):
    job = make_job(tmp_path)
    adapter = api().ProductionAdapters(tmp_path).get("minimax")
    assert adapter.preflight(job)["approval_present"] is False
    assert adapter.preflight(job)["paid_ready"] is False
    assert adapter.submit(job, paid_confirmation=True)["error_category"] == "approval_required"
    assert not (tmp_path / ".minimax_bridge" / "approvals").exists()


@pytest.mark.parametrize("provider", ["minimax", "muse"])
def test_single_native_post_exact_resume_and_duplicate_block(tmp_path, monkeypatch, provider):
    job = make_job(tmp_path, provider)
    approve(tmp_path, job)
    client = Client()
    module = api()
    monkeypatch.setattr(module, "_execution_dependencies", lambda provider: (Credentials(), client))
    adapter = module.ProductionAdapters(tmp_path).get(provider)
    result = adapter.submit(job, paid_confirmation=True)
    assert result["task_id"] == "exact-123"
    assert len(client.posts) == 1
    assert adapter.submit(job, paid_confirmation=True)["state"] == "blocked"
    assert len(client.posts) == 1
    bad = adapter.resume(dict(job, task_id="wrong"))
    assert bad["error_category"] == "task_id_mismatch" and client.queries == []
    result = adapter.resume(dict(job, task_id="exact-123"))
    assert result["state"] == "processing" and result["task_id"] == "exact-123"
    assert client.queries == [(job["model"], "exact-123")] if provider == "minimax" else client.queries == [("exact-123",)]
    assert len(client.posts) == 1


@pytest.mark.parametrize("path", ["../prompt.txt", "C:/outside.txt", "https://example.test/a", "C:relative.txt"])
def test_strict_project_paths(tmp_path, path):
    job = make_job(tmp_path)
    job["manifest"] = path
    result = api().ProductionAdapters(tmp_path).get("minimax").preflight(job)
    assert result["error_category"] == "invalid_project_file"


def test_omni_native_approval_and_muse_prompt_binding(tmp_path):
    job = make_job(tmp_path, "omni")
    doc = json.loads((tmp_path / "manifest.json").read_text())
    doc["prompt_review"]["decision"] = "pending"
    (tmp_path / "manifest.json").write_text(json.dumps(doc))
    assert api().ProductionAdapters(tmp_path).get("omni").preflight(job)["state"] == "blocked"
    job = make_job(tmp_path, "muse")
    job["prompt_sha256"] = "0" * 64
    assert api().ProductionAdapters(tmp_path).get("muse").preflight(job)["error_category"] == "prompt_binding_mismatch"


@pytest.mark.parametrize("provider", ["minimax", "muse"])
def test_paid_readiness_requires_existing_native_review(tmp_path, provider):
    job = make_job(tmp_path, provider)
    adapter = api().ProductionAdapters(tmp_path).get(provider)
    assert not adapter.preflight(job)["paid_ready"]
    approve(tmp_path, job)
    result = adapter.preflight(job)
    assert result["paid_ready"] is True
    assert not result["credentials_checked"]
    if provider == "minimax":
        path = tmp_path / job["approval_file"]
        data = json.loads(path.read_text())
        data["group_number"] = 2
        path.write_text(json.dumps(data))
        assert adapter.preflight(job)["error_category"] == "approval_binding_mismatch"
    else:
        review = tmp_path / ".muse_bridge/previews/SKU1/v3007.prompt.txt"
        review.write_text("changed", encoding="utf-8")
        assert adapter.preflight(job)["error_category"] == "review_binding_mismatch"


def test_cache_skips_native_decode_but_rechecks_source_and_approval(tmp_path, monkeypatch):
    from kling_workflow.model_test_cache import PreflightCache
    job = make_job(tmp_path)
    probes = []
    monkeypatch.setattr(muse_bridge, "probe_video_source", lambda path: probes.append(path) or 20.0)
    adapter = api().ProductionAdapters(tmp_path, PreflightCache(tmp_path)).get("minimax")
    first = adapter.preflight(job)
    assert first["state"] == "offline_preflight_passed"
    assert len(probes) == 1
    second = adapter.preflight(job)
    assert second["fingerprint"] == first["fingerprint"]
    assert all(item["cache_hit"] for item in second["cache_hits"])
    assert len(probes) == 1
    # Prompt changes invalidate native metadata, but not the source video decode.
    (tmp_path / "prompt.txt").write_text("新的完整动作要求", encoding="utf-8")
    third = adapter.preflight(job)
    assert third["fingerprint"] != first["fingerprint"] and len(probes) == 1
    (tmp_path / "source.mp4").write_bytes(b"changed original source")
    assert adapter.preflight(job)["error_category"] == "source_binding_mismatch"


def test_unknown_creation_never_retries_and_sanitizes_provider_text(tmp_path, monkeypatch):
    job = make_job(tmp_path)
    approve(tmp_path, job)
    client = Client()
    def unknown(body):
        client.posts.append(body)
        raise RuntimeError("Authorization: Bearer private-value https://example.test/private")
    client.post_video = unknown
    monkeypatch.setattr(api(), "_execution_dependencies", lambda provider: (Credentials(), client))
    adapter = api().ProductionAdapters(tmp_path).get("minimax")
    result = adapter.submit(job, paid_confirmation=True)
    assert result["state"] == "creation_unknown"
    assert "private-value" not in json.dumps(result)
    adapter.submit(job, paid_confirmation=True)
    assert len(client.posts) == 1
    assert adapter.resume(job)["error_category"] == "exact_task_required"


def test_omni_native_submit_resume_and_candidate_mapping(tmp_path, monkeypatch):
    job = make_job(tmp_path, "omni")
    client = Client()
    def post(url, *, json, timeout):
        client.posts.append(json)
        return 200, {"task_id": "exact-123", "status": "queued"}
    def get(url, *, timeout):
        client.queries.append(url)
        return 200, {"task_id": "exact-123", "status": "processing"}
    client.post_with_status, client.get_with_status = post, get
    module = SimpleNamespace(MODELS=omni_bridge._MODELS, VIDEO_ENDPOINT="offline-video-endpoint",
        build_body=lambda args: dict(model=args.model, prompt=args.prompt, aspect_ratio="9:16",
                                    duration=10, image_url=args.image_url, images=args.images),
        task_id_of=lambda value: value.get("task_id"), status_of=lambda value: value.get("status"),
        video_url_of=lambda value: None, status_endpoint=lambda model, task: (model, task))
    monkeypatch.setattr(omni_bridge, "_load_omni_module", lambda: module)
    monkeypatch.setattr(omni_bridge.OmniBridge, "_client", lambda self: client)
    adapter = api().ProductionAdapters(tmp_path).get("omni")
    assert adapter.preflight(job)["paid_ready"] is True
    result = adapter.submit(job, paid_confirmation=True)
    assert result["task_id"] == "exact-123" and len(client.posts) == 1
    assert adapter.resume(dict(job, task_id="wrong"))["error_category"] == "task_id_mismatch"
    result = adapter.resume(dict(job, task_id="exact-123"))
    assert result["task_id"] == "exact-123" and len(client.posts) == 1
    assert client.queries == [(job["model"], "exact-123")] * 2
    record_path = tmp_path / ".omni_bridge/tasks/SKU1/v3007.json"
    record = json.loads(record_path.read_text())
    path = tmp_path / "02_待审核/Omni_SKU1_v3007_sample.mp4"
    path.parent.mkdir()
    path.write_bytes(b"candidate fixture")
    record.update(state="pending_human_review", local_path=path.relative_to(tmp_path).as_posix())
    record_path.write_text(json.dumps(record))
    result = adapter.resume(dict(job, task_id="exact-123"))
    assert result["candidate_path"] == "02_待审核/Omni_SKU1_v3007_sample.mp4"
    assert result["state"] == "pending_human_review"


def test_raw_enum_text_is_not_passed_through(tmp_path):
    adapter = api().ProductionAdapters(tmp_path).get("muse")
    result = adapter._normalise({"state": "processing", "failure_category": "unrecognized_private_value",
                                "payload": "anything", "download_url": "https://example.test/private"})
    assert result == {"state": "processing"}


def test_resume_rereads_task_id_inside_native_lock(tmp_path, monkeypatch):
    job = make_job(tmp_path, "muse")
    approve(tmp_path, job)
    client = Client()
    monkeypatch.setattr(api(), "_execution_dependencies", lambda provider: (Credentials(), client))
    adapter = api().ProductionAdapters(tmp_path).get("muse")
    adapter.submit(job, paid_confirmation=True)
    original = muse_bridge.MuseTaskStore.task_record
    reads = []
    def changed(store, sku, version):
        value = original(store, sku, version)
        reads.append(1)
        if len(reads) > 1:
            value["task_id"] = "changed-task"
        return value
    monkeypatch.setattr(muse_bridge.MuseTaskStore, "task_record", changed)
    result = adapter.resume(dict(job, task_id="exact-123"))
    assert result["error_category"] == "task_id_mismatch"
    assert client.queries == []


@pytest.mark.parametrize("options,roles", [
    ({"back_wear": "reverse_worn.png"}, ["model_image", "reverse_flat", "back_wear", "action_storyboard"]),
    ({"front_detail": "reverse_worn.png"}, ["model_image", "reverse_flat", "action_storyboard", "front_detail"]),
    ({"back_wear": "reverse_worn.png", "front_detail": "model_image.png"},
     ["model_image", "reverse_flat", "back_wear", "front_detail"]),
])
def test_muse_optional_roles_keep_native_order(tmp_path, options, roles):
    job = make_job(tmp_path, "muse")
    job["inputs"].update(options)
    result = api().ProductionAdapters(tmp_path).get("muse").preflight(job)
    assert result["roles"] == roles


def test_fingerprint_binds_approval_bytes_and_adapter_version(tmp_path, monkeypatch):
    job = make_job(tmp_path)
    approve(tmp_path, job)
    module = api()
    adapter = module.ProductionAdapters(tmp_path).get("minimax")
    first = adapter.preflight(job)
    path = tmp_path / "approval.json"
    path.write_text(json.dumps(json.loads(path.read_text()), indent=2))
    second = adapter.preflight(job)
    assert second["paid_ready"] and second["fingerprint"] != first["fingerprint"]
    monkeypatch.setattr(module, "ADAPTER_VERSION", "test-policy-change")
    third = adapter.preflight(job)
    assert third["fingerprint"] != second["fingerprint"]


def test_failed_preflight_never_reports_paid_ready(tmp_path):
    job = make_job(tmp_path)
    job["sku"] = "WRONG"
    result = api().ProductionAdapters(tmp_path).get("minimax").preflight(job)
    assert result["paid_ready"] is False


def test_resume_compares_manifest_group_with_registered_task(tmp_path, monkeypatch):
    job = make_job(tmp_path)
    approve(tmp_path, job)
    client = Client()
    monkeypatch.setattr(api(), "_execution_dependencies", lambda provider: (Credentials(), client))
    adapter = api().ProductionAdapters(tmp_path).get("minimax")
    adapter.submit(job, paid_confirmation=True)
    path = tmp_path / job["manifest"]
    doc = json.loads(path.read_text())
    doc["group_number"] = 7
    path.write_text(json.dumps(doc))
    result = adapter.resume(dict(job, task_id="exact-123"))
    assert result["error_category"] == "identity_mismatch"
    assert client.queries == []


def test_registered_candidate_path_survives_missing_local_file(tmp_path):
    adapter = api().ProductionAdapters(tmp_path).get("minimax")
    result = adapter._normalise({"state": "candidate_download_failed"},
        {"task_id": "exact-123", "candidate_path": ".minimax_bridge/candidates/SKU1/v3007.mp4"})
    assert result["candidate_path"] == ".minimax_bridge/candidates/SKU1/v3007.mp4"
    unsafe = adapter._normalise({}, {"candidate_path": "../outside.mp4"})
    assert "candidate_path" not in unsafe


@pytest.mark.parametrize("provider", ["minimax", "muse", "omni"])
def test_report_params_only_come_from_native_metadata(tmp_path, provider):
    job = make_job(tmp_path, provider)
    job.update(duration_seconds=999, aspect_ratio="1:1", params={"payload": "private"})
    result = api().ProductionAdapters(tmp_path).get(provider).preflight(job)
    assert result["params"] == {"duration_seconds": 10, "aspect_ratio": "9:16"}


@pytest.mark.parametrize("value", [None, 12, "a" * 63, "g" * 64, "a" * 64 + "\n"])
def test_submit_rejects_invalid_expected_fingerprint_before_client(tmp_path, monkeypatch, value):
    job = make_job(tmp_path)
    approve(tmp_path, job)
    calls = []
    monkeypatch.setattr(api(), "_execution_dependencies", lambda p: calls.append(p))
    job["expected_preflight_fingerprint"] = value
    result = api().ProductionAdapters(tmp_path).get("minimax").submit(job, paid_confirmation=True)
    assert result["error_category"] == "invalid_preflight_fingerprint"
    assert calls == []


def test_changed_batch_binding_rejects_before_client_even_if_approval_still_valid(tmp_path, monkeypatch):
    job = make_job(tmp_path)
    approve(tmp_path, job)
    adapter = api().ProductionAdapters(tmp_path).get("minimax")
    job["expected_preflight_fingerprint"] = adapter.preflight(job)["fingerprint"]
    # Same approved meaning, different actual bytes: native approval alone accepts it.
    path = tmp_path / "approval.json"
    path.write_text(json.dumps(json.loads(path.read_text()), indent=2))
    assert adapter.preflight(job)["paid_ready"]
    calls = []
    monkeypatch.setattr(api(), "_execution_dependencies", lambda p: calls.append(p))
    result = adapter.submit(job, paid_confirmation=True)
    assert result["error_category"] == "preflight_fingerprint_mismatch"
    assert calls == []


@pytest.mark.parametrize("provider", ["minimax", "muse"])
def test_locked_fingerprint_accepts_unchanged_single_post(tmp_path, monkeypatch, provider):
    job = make_job(tmp_path, provider)
    approve(tmp_path, job)
    client = Client()
    monkeypatch.setattr(api(), "_execution_dependencies", lambda p: (Credentials(), client))
    adapter = api().ProductionAdapters(tmp_path).get(provider)
    job["expected_preflight_fingerprint"] = adapter.preflight(job)["fingerprint"]
    result = adapter.submit(job, paid_confirmation=True)
    assert result["task_id"] == "exact-123" and len(client.posts) == 1


def test_omni_image_change_after_submit_preflight_is_zero_post(tmp_path, monkeypatch):
    job = make_job(tmp_path, "omni")
    adapter = api().ProductionAdapters(tmp_path).get("omni")
    job["expected_preflight_fingerprint"] = adapter.preflight(job)["fingerprint"]
    native_prepare = omni_bridge.OmniBridge._prepare
    def change_at_native_prepare(bridge, manifest, *, include_image_bytes):
        if include_image_bytes:
            Image.new("RGB", (256, 256), "red").save(tmp_path / "model_image.png")
        return native_prepare(bridge, manifest, include_image_bytes=include_image_bytes)
    monkeypatch.setattr(omni_bridge.OmniBridge, "_prepare", change_at_native_prepare)
    client_calls = []
    monkeypatch.setattr(omni_bridge.OmniBridge, "_client", lambda b: client_calls.append(1))
    result = adapter.submit(job, paid_confirmation=True)
    assert result["error_category"] == "preflight_fingerprint_mismatch"
    assert client_calls == []
