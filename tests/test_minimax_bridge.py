import base64
import hashlib
import json
from pathlib import Path

import cv2
import httpx
import numpy as np
from PIL import Image
import pytest

from kling_workflow.minimax_bridge import MiniMaxBridge, MiniMaxBridgeError
from kling_workflow.minimax_client import MiniMaxClient
from kling_workflow.processing_log import ProcessingLog


ROLES = ("model_image", "reverse_flat", "action_storyboard", "reverse_worn")
CURRENT_FOUR_ROLES = ("model_image", "reverse_worn", "front_flat", "action_storyboard")


def _make_manifest(root: Path, *, prompt: str = "完整提示词", version: str = "v001",
                   group_number: int = 3, model: str = "minimax-h3-2k",
                   front_flat: bool = False) -> Path:
    image_paths = {}
    for index, role in enumerate(ROLES + (("front_flat",) if front_flat else ())):
        path = root / "01_素材库" / "JF96463785" / str(group_number) / f"{role}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (256 + index, 256 + index), (index * 30, 20, 10)).save(path)
        image_paths[role] = path.relative_to(root).as_posix()

    prompt_path = root / "04_历史版本" / "JF96463785" / f"minimax-h3-2k-{version}" / "最终提示词.txt"
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(prompt, encoding="utf-8")

    action_path = root / "01_素材库" / "JF96463785" / str(group_number) / "动作参考.mp4"
    writer = cv2.VideoWriter(str(action_path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (32, 48))
    assert writer.isOpened()
    for _ in range(405):
        writer.write(np.zeros((48, 32, 3), dtype=np.uint8))
    writer.release()
    manifest = {
        "schema_version": 1,
        "sku": "JF96463785",
        "version": version,
        "group_number": group_number,
        "model": model,
        "duration": 10,
        "ratio": "9:16",
        "prompt_file": prompt_path.relative_to(root).as_posix(),
        "images": image_paths,
        "action_source": {
            "path": action_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(action_path.read_bytes()).hexdigest(),
            "source_start_seconds": 3.5,
            "source_end_seconds": 13.5,
        },
    }
    manifest_path = root / ".minimax_bridge" / "manifests" / "JF96463785" / f"{version}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest_path


def test_prepare_uses_exact_original_image_bytes_and_four_roles(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path)

    prepared = bridge.prepare(manifest)

    assert prepared.model == "minimax-h3-2k"
    assert prepared.duration == 10
    assert prepared.ratio == "9:16"
    assert prepared.roles == ROLES
    assert set(prepared.body) == {"model", "prompt", "duration", "ratio", "referenceImages"}
    assert "mute_voice" not in prepared.body
    assert "referenceVideos" not in prepared.body
    assert "resolution" not in prepared.body
    assert len(prepared.body["referenceImages"]) == 4
    for role, data_uri in zip(ROLES, prepared.body["referenceImages"]):
        encoded = data_uri.split(",", 1)[1]
        sent = base64.b64decode(encoded, validate=True)
        source = tmp_path / "01_素材库" / "JF96463785" / "3" / f"{role}.png"
        assert sent == source.read_bytes()


def test_prepare_uses_current_four_image_order_without_aliasing_roles(tmp_path):
    manifest = _make_manifest(tmp_path, front_flat=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    images = data["images"]
    data["images"] = {role: images[role] for role in CURRENT_FOUR_ROLES}
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    bridge = MiniMaxBridge(tmp_path)

    prepared = bridge.prepare(manifest)

    assert prepared.roles == CURRENT_FOUR_ROLES
    assert [asset.role for asset in prepared.assets] == list(CURRENT_FOUR_ROLES)
    for role, data_uri in zip(CURRENT_FOUR_ROLES, prepared.body["referenceImages"]):
        sent = base64.b64decode(data_uri.split(",", 1)[1], validate=True)
        source = tmp_path / data["images"][role]
        assert sent == source.read_bytes()


@pytest.mark.parametrize(
    ("width", "height", "accepted"),
    [
        (255, 256, False),
        (256, 256, True),
        (5760, 256, True),
        (5761, 256, False),
        (256, 5760, True),
        (256, 5761, False),
    ],
)
def test_prepare_enforces_provider_confirmed_image_dimension_edges(tmp_path, width, height, accepted):
    manifest = _make_manifest(tmp_path)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    model_path = tmp_path / data["images"]["model_image"]
    Image.new("RGB", (width, height), (80, 90, 100)).save(model_path, format="PNG")
    bridge = MiniMaxBridge(tmp_path, source_video_probe=lambda _path: 13.5)

    if accepted:
        prepared = bridge.prepare(manifest)
        assert prepared.assets[0].width == width
        assert prepared.assets[0].height == height
    else:
        with pytest.raises(MiniMaxBridgeError, match="256.*5760"):
            bridge.prepare(manifest)


def test_prepare_rejects_overlong_prompt_without_silent_truncation(tmp_path):
    manifest = _make_manifest(tmp_path, prompt="字" * 7001)
    bridge = MiniMaxBridge(tmp_path)

    with pytest.raises(MiniMaxBridgeError, match="7000"):
        bridge.prepare(manifest)


class FakeCredentialStore:
    def __init__(self, state="PRESENT"):
        self.state = state
        self.read_count = 0
        self.status_count = 0

    def status(self):
        self.status_count += 1
        return {"api-key": self.state}

    def read(self):
        self.read_count += 1
        return "in-memory-test-key"


class FakeMiniMaxClient:
    def __init__(self, before_post=None, response=None, query_response=None, downloader=None):
        self.before_post = before_post
        self.response = response or {"task_id": "task_minimax_g3_001", "status": "queued"}
        self.query_response = query_response
        self.downloader = downloader
        self.post_bodies = []
        self.query_calls = []
        self.download_calls = 0

    def prepare_credentials(self):
        return None

    def post_video(self, body):
        self.post_bodies.append(body)
        if self.before_post:
            self.before_post(body)
        return 200, self.response

    def get_task(self, model, task_id):
        self.query_calls.append((model, task_id))
        return 200, self.query_response or {"task_id": task_id, "status": "in_progress"}

    def download_candidate(self, url, destination, *, allowed_root):
        self.download_calls += 1
        assert url == "https://media.example.net/result.mp4?signature=private"
        assert Path(destination).is_relative_to(Path(allowed_root))
        if self.downloader:
            return self.downloader(url, destination, allowed_root=allowed_root)
        Path(destination).write_bytes(b"candidate-video")
        return Path(destination)


def _approval(prepared):
    return {
        "reviewer": "主管",
        "decision": "approved",
        "sku": prepared.sku,
        "version": prepared.version,
        "group_number": prepared.group_number,
        "model": prepared.model,
        "prompt_sha256": prepared.prompt_sha256,
        "request_body_sha256": prepared.body_sha256,
        "roles": list(prepared.roles),
        "asset_fingerprints": [
            {"role": asset.role, "sha256": asset.sha256, "size_bytes": asset.size_bytes,
             "width": asset.width, "height": asset.height, "mime_type": asset.mime_type}
            for asset in prepared.assets
        ],
        "action_source": dict(prepared.action_source),
        "reference_video": prepared.reference_video,
        "duration": prepared.duration,
        "ratio": prepared.ratio,
    }


@pytest.mark.parametrize("front_flat", [False, True], ids=["legacy-four", "five"])
def test_submit_binds_original_images_and_reviewed_body_byte_for_byte(tmp_path, front_flat):
    manifest = _make_manifest(tmp_path, front_flat=front_flat)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    roles = ROLES + (("front_flat",) if front_flat else ())
    # JSON member order must not determine reference-image order.
    data["images"] = dict(reversed(list(data["images"].items())))
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    prompt_bytes = "完整提示词\r\n保持所有细节。".encode("utf-8")
    (tmp_path / data["prompt_file"]).write_bytes(prompt_bytes)
    originals = [(tmp_path / data["images"][role]).read_bytes() for role in roles]
    expected_body = {
        "model": "minimax-h3-2k", "prompt": prompt_bytes.decode("utf-8"),
        "duration": 10, "ratio": "9:16",
        "referenceImages": ["data:image/png;base64," + base64.b64encode(raw).decode("ascii")
                            for raw in originals],
    }
    expected_bytes = json.dumps(expected_body, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8")
    expected_fingerprints = [
        {"role": role, "sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw),
         "width": 256 + index, "height": 256 + index, "mime_type": "image/png"}
        for index, (role, raw) in enumerate(zip(roles, originals))
    ]
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"task_id": "task_minimax_g3_001", "status": "queued"})

    credentials = FakeCredentialStore()
    with MiniMaxClient(api_key_provider=credentials.read, transport=httpx.MockTransport(handle)) as client:
        bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
        prepared = bridge.prepare(manifest)
        review = bridge.review(prepared)
        approval = _approval(prepared)
        assert prepared.roles == roles
        assert prepared.body_sha256 == hashlib.sha256(expected_bytes).hexdigest()
        assert prepared.request_json_bytes == len(expected_bytes)
        assert approval["roles"] == list(roles)
        assert approval["asset_fingerprints"] == expected_fingerprints
        result = bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)

    assert result["state"] == "task_known"
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path == "/v1/videos"
    assert requests[0].content == expected_bytes
    assert (tmp_path / review["prompt_review_path"]).read_bytes() == prompt_bytes
    records = [bridge.store.review_record(prepared.sku, prepared.version),
               bridge.store.task_record(prepared.sku, prepared.version),
               json.loads((tmp_path / ".minimax_bridge" / "approvals" / prepared.sku /
                           f"{prepared.version}.json").read_text(encoding="utf-8"))]
    for record in records:
        assert record["roles"] == list(roles)
        assert record["asset_fingerprints"] == expected_fingerprints
        assert record["request_body_sha256"] == hashlib.sha256(expected_bytes).hexdigest()
    assert records[1]["task_id"] == "task_minimax_g3_001"
    assert records[1]["generation_attempts"] == 1
    assert records[2] == approval


@pytest.mark.parametrize("missing_role", tuple(role for role in ROLES if role != "reverse_flat"))
def test_fifth_image_cannot_replace_any_required_role(tmp_path, missing_role):
    manifest = _make_manifest(tmp_path, front_flat=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    del data["images"][missing_role]
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(MiniMaxBridgeError, match="角色集合无效"):
        MiniMaxBridge(tmp_path).prepare(manifest)


def test_removing_reverse_flat_falls_back_to_valid_four_image_mode(tmp_path):
    """reverse_flat 在四图模式下不是必需角色，删除后应落回历史四图角色集合而不是报错。"""
    manifest = _make_manifest(tmp_path, front_flat=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    del data["images"]["reverse_flat"]
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    prepared = MiniMaxBridge(tmp_path).prepare(manifest)
    assert prepared.roles == ("model_image", "reverse_worn", "front_flat", "action_storyboard")


@pytest.mark.parametrize("six_images", [False, True], ids=["unknown-fifth", "six-images"])
def test_prepare_rejects_unknown_roles_and_six_images(tmp_path, six_images):
    manifest = _make_manifest(tmp_path, front_flat=six_images)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["images"]["unknown_role"] = data["images"]["model_image"]
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(MiniMaxBridgeError, match="角色集合无效"):
        MiniMaxBridge(tmp_path).prepare(manifest)


@pytest.mark.parametrize("reprepare", [False, True], ids=["stale-prepared", "stale-review"])
def test_changed_fifth_image_blocks_submission_before_credentials(tmp_path, reprepare):
    manifest = _make_manifest(tmp_path, front_flat=True)
    credentials = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    approval = _approval(prepared)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    Image.new("RGB", (260, 260), (10, 90, 80)).save(tmp_path / data["images"]["front_flat"])
    if reprepare:
        prepared = bridge.prepare(manifest)

    with pytest.raises(MiniMaxBridgeError, match="预检时不同|主管审核"):
        bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)

    assert credentials.status_count == credentials.read_count == 0
    assert client.post_bodies == []
    assert bridge.store.task_record(prepared.sku, prepared.version) is None


@pytest.mark.parametrize("front_flat", [False, True], ids=["add-fifth", "remove-fifth"])
def test_review_cannot_be_reused_after_adding_or_removing_fifth_role(tmp_path, front_flat):
    manifest = _make_manifest(tmp_path, front_flat=front_flat)
    credentials = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if front_flat:
        del data["images"]["front_flat"]
    else:
        data["images"]["front_flat"] = data["images"]["model_image"]
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    current = bridge.prepare(manifest)

    with pytest.raises(MiniMaxBridgeError, match="主管审核"):
        bridge.submit(current, supervisor_approval=_approval(current), paid_confirmation=True)

    assert credentials.status_count == credentials.read_count == 0
    assert client.post_bodies == []
    assert bridge.store.task_record(prepared.sku, prepared.version) is None


@pytest.mark.parametrize("target", ["review", "approval"])
@pytest.mark.parametrize("field", ["roles", "asset_fingerprints", "request_body_sha256"])
def test_five_image_submission_requires_complete_review_and_approval_binding(tmp_path, target, field):
    manifest = _make_manifest(tmp_path, front_flat=True)
    credentials = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
    prepared = bridge.prepare(manifest)
    review = bridge.review(prepared)
    approval = _approval(prepared)
    review_path = tmp_path / review["review_record_path"]
    document = json.loads(review_path.read_text(encoding="utf-8")) if target == "review" else approval
    if field == "request_body_sha256":
        document[field] = "0" * 64
    else:
        document[field].pop()  # A four-image binding must never authorize five images.
    if target == "review":
        review_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(MiniMaxBridgeError, match="主管审核"):
        bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)

    assert credentials.status_count == credentials.read_count == 0
    assert client.post_bodies == []
    assert bridge.store.task_record(prepared.sku, prepared.version) is None


def test_review_uses_minimax_namespace_and_never_persists_prompt_or_base64(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path)
    prepared = bridge.prepare(manifest)

    review = bridge.review(prepared)

    assert review["state"] == "awaiting_supervisor"
    review_path = tmp_path / review["review_record_path"]
    prompt_path = tmp_path / review["prompt_review_path"]
    assert ".minimax_bridge" in review_path.parts
    assert not (tmp_path / ".muse_bridge").exists()
    record_text = review_path.read_text(encoding="utf-8")
    assert prepared.prompt not in record_text
    assert "data:image/" not in record_text
    assert prepared.prompt_sha256 in record_text
    assert prepared.body_sha256 in record_text
    assert prompt_path.read_bytes() == prepared.prompt.encode("utf-8")


def test_submit_requires_paid_and_supervisor_approval_before_credentials_or_post(tmp_path):
    manifest = _make_manifest(tmp_path)
    creds = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=creds)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)

    with pytest.raises(MiniMaxBridgeError, match="主管审核"):
        bridge.submit(prepared, supervisor_approval=None, paid_confirmation=True)
    with pytest.raises(MiniMaxBridgeError, match="付费提交"):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=False)

    assert creds.read_count == 0
    assert client.post_bodies == []


@pytest.mark.parametrize("change", [
    {"sku": "OTHER-SKU"},
    {"version": "v002"},
    {"group_number": 4},
    {"model": "minimax-h3-pro-2k"},
    {"duration": 9},
    {"ratio": "16:9"},
    {"action_source": {"source_start_seconds": 2.5, "source_end_seconds": 12.5}},
])
def test_manifest_scope_and_source_window_cannot_change_after_review(tmp_path, change):
    manifest = _make_manifest(tmp_path)
    credentials = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    value = json.loads(manifest.read_text(encoding="utf-8"))
    for key, item in change.items():
        if key == "action_source":
            value[key].update(item)
        else:
            value[key] = item
    manifest.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(MiniMaxBridgeError):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    assert credentials.read_count == 0
    assert client.post_bodies == []


def test_prepared_request_body_is_immutable_and_checked_again_before_submit(tmp_path):
    manifest = _make_manifest(tmp_path)
    credentials = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)

    with pytest.raises(TypeError):
        prepared.body["prompt"] = "changed"

    object.__setattr__(prepared, "body", {**prepared.body, "prompt": "changed"})
    with pytest.raises(MiniMaxBridgeError, match="预检时不同"):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    assert credentials.read_count == 0
    assert client.post_bodies == []


def test_submit_persists_creation_unknown_before_single_post_and_binds_task_id(tmp_path):
    manifest = _make_manifest(tmp_path)
    creds = FakeCredentialStore()
    bridge = MiniMaxBridge(tmp_path, credential_store=creds)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)

    def check_intent(_body):
        record = bridge.store.task_record(prepared.sku, prepared.version)
        assert record["state"] == "creation_unknown"
        assert record["generation_attempts"] == 1

    client = FakeMiniMaxClient(before_post=check_intent)
    bridge.client = client
    result = bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    assert result["state"] == "task_known"
    assert result["task_id"] == "task_minimax_g3_001"
    assert len(client.post_bodies) == 1
    assert client.post_bodies[0] == prepared.body
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["task_id"] == result["task_id"]
    assert record["model"] == "minimax-h3-2k"
    assert record["request_body_sha256"] == prepared.body_sha256
    assert "https://" not in json.dumps(record)


def test_missing_task_id_is_creation_unknown_and_cannot_be_posted_again(tmp_path):
    manifest = _make_manifest(tmp_path)
    creds = FakeCredentialStore()
    client = FakeMiniMaxClient(response={"status": "queued"})
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=creds)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)

    result = bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    assert result["state"] == "creation_unknown"
    assert bridge.store.task_record(prepared.sku, prepared.version)["state"] == "creation_unknown"
    with pytest.raises(MiniMaxBridgeError, match="已有任务记录"):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    assert len(client.post_bodies) == 1


def test_transport_failure_category_is_logged_without_secrets_and_never_reposted(tmp_path):
    manifest = _make_manifest(tmp_path)
    credentials = FakeCredentialStore()
    prepared = MiniMaxBridge(tmp_path).prepare(manifest)
    requests = []
    sensitive_error = (
        "Authorization: Bearer private-test-secret "
        "https://private.example/path?signature=private-query"
    )

    def transport(request):
        requests.append(request)
        raise httpx.ReadTimeout(sensitive_error)

    client = MiniMaxClient(
        api_key_provider=credentials.read,
        transport=httpx.MockTransport(transport),
    )
    audit = ProcessingLog.start(
        tmp_path, command="minimax-submit", sku=prepared.sku, version=prepared.version,
        network_mode="paid", paid_authorization_present=True,
    )
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=credentials, audit_log=audit)
    bridge.review(prepared)
    approval = _approval(prepared)

    result = bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)

    assert result == {
        "state": "creation_unknown",
        "failure_category": "read_timeout",
        "failure_stage": "send",
        "failure_log_status": "recorded",
    }
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["state"] == "creation_unknown"
    assert record["generation_attempts"] == 1
    assert record["failure_category"] == "read_timeout"
    assert record["failure_stage"] == "send"
    assert "private-test-secret" not in json.dumps(record)
    assert "private-query" not in json.dumps(result)
    assert len(requests) == 1

    with pytest.raises(MiniMaxBridgeError, match="已有任务记录"):
        bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)
    assert len(requests) == 1

    audit.finish(status="failure", exit_code=1)
    log_text = audit.path.read_text(encoding="utf-8")
    assert "read_timeout" in log_text
    assert '"failure_stage":"send"' in log_text
    assert "private-test-secret" not in log_text
    assert "private-client-key" not in log_text
    assert "private-query" not in log_text
    assert "private.example" not in log_text
    client.close()


def test_resume_requires_exact_task_echo_and_never_publishes_review_candidate(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore(),
                           video_validator=lambda _path: {"duration": 10.0, "width": 1080,
                                                          "height": 1920, "decoded": True})
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    approval = _approval(prepared)
    bridge.submit(prepared, supervisor_approval=approval, paid_confirmation=True)
    client = FakeMiniMaxClient(query_response={
        "task_id": "task_minimax_g3_001", "status": "completed",
        "video_url": "https://media.example.net/result.mp4?signature=private",
    })
    bridge.client = client

    with pytest.raises(MiniMaxBridgeError, match="其他参考组"):
        bridge.resume(prepared.sku, prepared.version, group_number=2)
    assert client.query_calls == []

    result = bridge.resume(prepared.sku, prepared.version)

    assert client.query_calls == [(prepared.model, "task_minimax_g3_001")]
    assert result["state"] == "candidate_isolated_for_review"
    candidate = tmp_path / result["candidate_path"]
    assert candidate.is_file()
    assert ".minimax_bridge" in candidate.parts
    assert not (tmp_path / "02_待审核").exists()
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert "https://" not in json.dumps(record)
    assert record["watermark_status"] == "unproven"


def test_resume_identity_mismatch_never_downloads(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    client = FakeMiniMaxClient(query_response={
        "task_id": "some_other_task", "status": "completed",
        "video_url": "https://media.example.net/result.mp4?signature=private",
    })
    bridge.client = client

    result = bridge.resume(prepared.sku, prepared.version)

    assert result["state"] == "identity_mismatch"
    assert not list((tmp_path / ".minimax_bridge").rglob("*.mp4"))


def test_query_uses_public_id_when_response_also_has_internal_task_id(tmp_path):
    manifest = _make_manifest(tmp_path)
    public_id = "task_minimax_g3_001"
    internal_id = "mmq07d0b9a3c2604f0abaaca798"
    client = FakeMiniMaxClient(query_response={
        "id": public_id,
        "task_id": internal_id,
        "model": "minimax-h3",
        "status": "failed",
        "error": {"code": "generation_failed", "message": "content dimension rejected"},
    })
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    result = bridge.resume(prepared.sku, prepared.version, group_number=3)

    assert result["state"] == "remote_failed"
    assert result["remote_status"] == "failed"
    assert client.query_calls == [(prepared.model, public_id)]
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["state"] == "remote_failed"
    assert record["task_id"] == public_id
    assert record["generation_attempts"] == 1
    assert record.get("candidate_attempts") is None


def test_query_rejects_other_public_id_even_if_internal_task_id_matches(tmp_path):
    manifest = _make_manifest(tmp_path)
    public_id = "task_minimax_g3_001"
    client = FakeMiniMaxClient(query_response={
        "id": "task_minimax_g3_other",
        "task_id": public_id,
        "status": "failed",
    })
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    result = bridge.resume(prepared.sku, prepared.version, group_number=3)

    assert result["state"] == "identity_mismatch"
    assert client.query_calls == [(prepared.model, public_id)]
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["state"] == "task_known"
    assert record["last_query_state"] == "identity_mismatch"
    assert record["task_id"] == public_id
    assert record["generation_attempts"] == 1


def test_task_id_persistence_is_idempotent_and_rejects_a_different_id(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    known = bridge.store.task_record(prepared.sku, prepared.version)

    assert bridge.store.persist_task_id(known, "task_minimax_g3_001") == "both"
    with pytest.raises(MiniMaxBridgeError, match="冲突任务号"):
        bridge.store.persist_task_id(known, "task_minimax_g3_002")
    assert bridge.store.task_record(prepared.sku, prepared.version)["task_id"] == "task_minimax_g3_001"


def test_task_store_recovers_main_record_from_matching_receipt(tmp_path):
    manifest = _make_manifest(tmp_path)
    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    damaged = dict(bridge.store.task_record(prepared.sku, prepared.version))
    damaged.pop("task_id")
    damaged["state"] = "creation_unknown"
    bridge.store.update_task(prepared.sku, prepared.version, damaged)

    recovered = bridge.store.task_record(prepared.sku, prepared.version)

    assert recovered["task_id"] == "task_minimax_g3_001"
    main = bridge.store._read_json(bridge.store._path("tasks", prepared.sku, prepared.version))
    assert main["task_id"] == "task_minimax_g3_001"
    assert main["state"] == "task_known"


def test_validation_interruption_revalidates_same_hash_bound_candidate(tmp_path):
    manifest = _make_manifest(tmp_path)
    validation_calls = 0

    def validator(_path):
        nonlocal validation_calls
        validation_calls += 1
        if validation_calls == 1:
            raise RuntimeError("injected validator interruption")
        return {"duration": 10.0, "width": 1080, "height": 1920, "decoded": True}

    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore(),
                           video_validator=validator)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    client = FakeMiniMaxClient(query_response={
        "task_id": "task_minimax_g3_001", "status": "completed",
        "video_url": "https://media.example.net/result.mp4?signature=private",
    })
    bridge.client = client

    first = bridge.resume(prepared.sku, prepared.version, group_number=3)
    first_record = bridge.store.task_record(prepared.sku, prepared.version)
    first_attempt = first_record["candidate_attempts"][-1]
    second = bridge.resume(prepared.sku, prepared.version, group_number=3)

    assert first["state"] == "candidate_validation_pending"
    assert first_attempt["state"] == "downloaded_unvalidated"
    assert first_attempt["sha256"]
    assert second["state"] == "candidate_isolated_for_review"
    assert second["candidate_path"] == first_attempt["candidate_path"]
    assert client.download_calls == 1


def test_tampered_pending_candidate_is_preserved_and_redownload_uses_new_path(tmp_path):
    manifest = _make_manifest(tmp_path)
    validation_calls = 0

    def validator(_path):
        nonlocal validation_calls
        validation_calls += 1
        if validation_calls == 1:
            raise RuntimeError("injected validator interruption")
        return {"duration": 10.0, "width": 1080, "height": 1920, "decoded": True}

    bridge = MiniMaxBridge(tmp_path, client=FakeMiniMaxClient(), credential_store=FakeCredentialStore(),
                           video_validator=validator)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    submission_client = bridge.client
    client = FakeMiniMaxClient(query_response={
        "task_id": "task_minimax_g3_001", "status": "completed",
        "video_url": "https://media.example.net/result.mp4?signature=private",
    })
    bridge.client = client

    interrupted = bridge.resume(prepared.sku, prepared.version, group_number=3)
    record = bridge.store.task_record(prepared.sku, prepared.version)
    first_attempt = record["candidate_attempts"][-1]
    first_path = tmp_path / first_attempt["candidate_path"]
    first_path.write_bytes(b"changed-after-interruption")

    recovered = bridge.resume(prepared.sku, prepared.version, group_number=3)
    updated = bridge.store.task_record(prepared.sku, prepared.version)
    second_attempt = updated["candidate_attempts"][-1]

    assert interrupted["state"] == "candidate_validation_pending"
    assert first_attempt["sha256"] != hashlib.sha256(first_path.read_bytes()).hexdigest()
    assert updated["candidate_attempts"][0]["state"] == "candidate_identity_failed"
    assert recovered["state"] == "candidate_isolated_for_review"
    assert second_attempt["candidate_path"] != first_attempt["candidate_path"]
    assert first_path.read_bytes() == b"changed-after-interruption"
    assert client.download_calls == 2
    assert len(submission_client.post_bodies) == 1


def test_task_id_write_failure_preserves_returned_id_without_reposting(tmp_path, monkeypatch):
    manifest = _make_manifest(tmp_path)
    creds = FakeCredentialStore()
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=creds)
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    original_write = bridge.store._write_json

    def fail_task_and_receipt(path, value, *, replace):
        if path.parent.parent.name in {"tasks", "receipts"} and (path.parent.parent.name == "receipts" or replace):
            raise OSError("injected persistence failure")
        return original_write(path, value, replace=replace)

    monkeypatch.setattr(bridge.store, "_write_json", fail_task_and_receipt)

    result = bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    assert result["state"] == "task_id_persistence_failed"
    assert result["task_id"] == "task_minimax_g3_001"
    assert len(client.post_bodies) == 1
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["state"] == "creation_unknown"
    assert record.get("task_id") is None
    with pytest.raises(MiniMaxBridgeError, match="已有任务记录"):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    assert len(client.post_bodies) == 1


def test_task_id_write_and_store_read_failure_returns_in_memory_id(tmp_path, monkeypatch):
    manifest = _make_manifest(tmp_path)
    client = FakeMiniMaxClient()
    bridge = MiniMaxBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = bridge.prepare(manifest)
    bridge.review(prepared)
    original_read = bridge.store._read_json
    original_write = bridge.store._write_json
    post_reads = 0

    def fail_task_and_receipt_write(path, value, *, replace):
        if path.parent.parent.name == "receipts" or (path.parent.parent.name == "tasks" and replace):
            raise OSError("injected persistence failure")
        return original_write(path, value, replace=replace)

    def fail_store_read_after_persist_attempt(path):
        nonlocal post_reads
        if client.post_bodies:
            post_reads += 1
            if post_reads >= 3:
                raise MiniMaxBridgeError("injected unreadable store")
        return original_read(path)

    monkeypatch.setattr(bridge.store, "_write_json", fail_task_and_receipt_write)
    monkeypatch.setattr(bridge.store, "_read_json", fail_store_read_after_persist_attempt)

    result = bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)

    assert result["state"] == "task_id_persistence_failed"
    assert result["task_id"] == "task_minimax_g3_001"
    assert result["failure_category"] == "manual_task_id_recovery_required"
    assert post_reads == 3
    assert len(client.post_bodies) == 1

    monkeypatch.setattr(bridge.store, "_read_json", original_read)
    record = bridge.store.task_record(prepared.sku, prepared.version)
    assert record["state"] == "creation_unknown"
    assert record.get("task_id") is None
    with pytest.raises(MiniMaxBridgeError, match="已有任务记录"):
        bridge.submit(prepared, supervisor_approval=_approval(prepared), paid_confirmation=True)
    assert len(client.post_bodies) == 1


def test_same_version_cannot_reuse_another_reference_group_record(tmp_path):
    bridge = MiniMaxBridge(tmp_path)
    first = bridge.prepare(_make_manifest(tmp_path, version="v001", group_number=3))
    bridge.review(first)
    second = bridge.prepare(_make_manifest(tmp_path, version="v001", group_number=4))

    with pytest.raises(MiniMaxBridgeError, match="不同的审核或素材绑定"):
        bridge.review(second)

    assert bridge.store.review_record("JF96463785", "v001")["group_number"] == 3




def _attach_reference_video(manifest: Path, root: Path) -> None:
    video = root / "01_素材库" / "JF96463785" / "3" / "参考视频.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"fake-mp4-bytes" * 100)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["reference_video"] = {
        "path": video.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
    }
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _duration_probe(values):
    def probe(path):
        return values[Path(path).name]

    return probe


def test_reference_video_requires_pro_model(tmp_path):
    manifest = _make_manifest(tmp_path)
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": 4.9}))

    with pytest.raises(MiniMaxBridgeError, match="仅Pro档"):
        bridge.prepare(manifest)


@pytest.mark.parametrize("seconds", [1.9, 5.1], ids=["too-short", "too-long"])
def test_reference_video_duration_must_be_two_to_five_seconds(tmp_path, seconds):
    manifest = _make_manifest(tmp_path, model="minimax-h3-pro-768p")
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": seconds}))

    with pytest.raises(MiniMaxBridgeError, match="2至5秒"):
        bridge.prepare(manifest)


def test_reference_video_is_bound_into_request_body(tmp_path):
    manifest = _make_manifest(tmp_path, model="minimax-h3-pro-768p")
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": 4.9}))

    prepared = bridge.prepare(manifest)

    assert set(prepared.body) == {"model", "prompt", "duration", "ratio",
                                  "referenceImages", "referenceVideos"}
    assert len(prepared.body["referenceVideos"]) == 1
    assert prepared.body["referenceVideos"][0].startswith("data:video/mp4;base64,")
    assert prepared.reference_video["duration_seconds"] == 4.9
    assert prepared.reference_video["mime_type"] == "video/mp4"


def _attach_reference_video(manifest: Path, root: Path) -> None:
    video = root / "01_素材库" / "JF96463785" / "3" / "参考视频.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"fake-mp4-bytes" * 100)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["reference_video"] = {
        "path": video.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
    }
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _duration_probe(values):
    def probe(path):
        return values[Path(path).name]

    return probe


def test_reference_video_requires_pro_model(tmp_path):
    manifest = _make_manifest(tmp_path)
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": 4.9}))

    with pytest.raises(MiniMaxBridgeError, match="仅Pro档"):
        bridge.prepare(manifest)


@pytest.mark.parametrize("seconds", [1.9, 5.1], ids=["too-short", "too-long"])
def test_reference_video_duration_must_be_two_to_five_seconds(tmp_path, seconds):
    manifest = _make_manifest(tmp_path, model="minimax-h3-pro-768p")
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": seconds}))

    with pytest.raises(MiniMaxBridgeError, match="2至5秒"):
        bridge.prepare(manifest)


def test_reference_video_is_bound_into_request_body(tmp_path):
    manifest = _make_manifest(tmp_path, model="minimax-h3-pro-768p")
    _attach_reference_video(manifest, tmp_path)
    bridge = MiniMaxBridge(tmp_path, source_video_probe=_duration_probe(
        {"动作参考.mp4": 13.98, "参考视频.mp4": 4.9}))

    prepared = bridge.prepare(manifest)

    assert set(prepared.body) == {"model", "prompt", "duration", "ratio",
                                  "referenceImages", "referenceVideos"}
    assert len(prepared.body["referenceVideos"]) == 1
    assert prepared.body["referenceVideos"][0].startswith("data:video/mp4;base64,")
    assert prepared.reference_video["duration_seconds"] == 4.9
    assert prepared.reference_video["mime_type"] == "video/mp4"
