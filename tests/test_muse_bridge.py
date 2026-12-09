import base64
import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from kling_workflow.muse_bridge import (
    MuseBridge,
    MuseBridgeError,
    _output_video_url,
    extract_model_catalog_status,
    prepare_image_request,
    prepare_video_continuation_request,
)
from kling_workflow.muse_client import MuseClientError


def image_bytes(color):
    stream = io.BytesIO()
    Image.new("RGB", (7, 5), color).save(stream, format="PNG")
    return stream.getvalue()


def write_image(path, color):
    path.write_bytes(image_bytes(color))
    return path


def prepared_images(tmp_path):
    model = write_image(tmp_path / "model.png", (1, 2, 3))
    reverse = write_image(tmp_path / "reverse.png", (4, 5, 6))
    action = write_image(tmp_path / "action.png", (7, 8, 9))
    return model, reverse, action


def test_default_image_request_binds_original_bytes_roles_and_wire_types(tmp_path):
    paths = prepared_images(tmp_path)
    prompt = "模特自然向前走，动作保持分镜顺序。"

    prepared = prepare_image_request(prompt.encode("utf-8"), *paths)

    assert prepared.body["model"] == "muse-video-pro"
    assert prepared.body["seconds"] == "10"
    assert type(prepared.body["seconds"]) is str
    assert prepared.body["aspect_ratio"] == "9:16"
    assert type(prepared.body["mute_voice"]) is bool
    assert prepared.body["mute_voice"] is True
    assert prepared.body["images"] == [base64.b64encode(path.read_bytes()).decode("ascii") for path in paths]
    assert prepared.roles == ("model_image", "reverse_flat", "action_storyboard")
    assert prepared.prompt_sha256 == hashlib.sha256(prepared.body["prompt"].encode("utf-8")).hexdigest()
    assert [item["sha256"] for item in prepared.asset_fingerprints] == [
        hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
    ]


def test_four_role_image_request_binds_front_detail_as_fourth_slot(tmp_path):
    model, reverse, action = prepared_images(tmp_path)
    front = write_image(tmp_path / "front.png", (10, 11, 12))

    prepared = prepare_image_request("模特自然向前走。".encode("utf-8"), model, reverse, action,
                                     front_detail=front)

    assert prepared.mode == "image_four_roles"
    assert prepared.roles == ("model_image", "reverse_flat", "action_storyboard", "front_detail")
    assert len(prepared.body["images"]) == 4
    assert prepared.body["images"][3] == base64.b64encode(front.read_bytes()).decode("ascii")
    assert "四图职责与成片要求" in prepared.body["prompt"]
    assert prepared.body["mute_voice"] is True
    assert prepared.body["seconds"] == "10"


def test_back_pair_mode_puts_wear_shot_after_flat_and_moves_storyboard_to_fourth(tmp_path):
    model, reverse, action = prepared_images(tmp_path)
    wear = write_image(tmp_path / "wear.png", (13, 14, 15))

    prepared = prepare_image_request("模特自然向前走。".encode("utf-8"), model, reverse, action,
                                     back_wear=wear)

    assert prepared.mode == "image_back_pair"
    assert prepared.roles == ("model_image", "reverse_flat", "back_wear", "action_storyboard")
    assert len(prepared.body["images"]) == 4
    assert prepared.body["images"][2] == base64.b64encode(wear.read_bytes()).decode("ascii")
    assert prepared.body["images"][3] == base64.b64encode(action.read_bytes()).decode("ascii")
    assert "背面平铺原图（images第2张）是背面图案的唯一权威来源" in prepared.body["prompt"]


def test_back_pair_plus_front_detail_swaps_storyboard_for_front_slot(tmp_path):
    model, reverse, action = prepared_images(tmp_path)
    wear = write_image(tmp_path / "wear.png", (16, 17, 18))
    front = write_image(tmp_path / "front.png", (19, 20, 21))

    prepared = prepare_image_request("模特自然向前走。".encode("utf-8"), model, reverse, action,
                                     front_detail=front, back_wear=wear)

    assert prepared.mode == "image_back_pair_front"
    assert prepared.roles == ("model_image", "reverse_flat", "back_wear", "front_detail")
    assert prepared.body["images"][2] == base64.b64encode(wear.read_bytes()).decode("ascii")
    assert prepared.body["images"][3] == base64.b64encode(front.read_bytes()).decode("ascii")
    assert "不提供动作分镜参考图" in prepared.body["prompt"]


def test_image_prompt_separates_reference_roles_and_omits_exact_print_description(tmp_path):
    paths = prepared_images(tmp_path)
    prepared = prepare_image_request("人物走到镜头前。".encode(), *paths)
    prompt = prepared.body["prompt"]

    assert "人物身份" in prompt and "服装底色" in prompt and "场景" in prompt
    assert "仅" in prompt and "背面" in prompt and "绣花/印花" in prompt
    assert "动作方向、速度、顺序、镜头和构图" in prompt
    assert "不描述具体图案" in prompt
    assert "后续由本地流程替换" in prompt
    assert "模特自然向前走" not in prompt


def test_invalid_image_does_not_get_recompressed_or_submitted(tmp_path):
    model, reverse, action = prepared_images(tmp_path)
    reverse.write_bytes(b"not an image")

    with pytest.raises(MuseBridgeError, match="图片素材无效"):
        prepare_image_request("动作。".encode(), model, reverse, action)


def test_base_prompt_cannot_contain_specific_reverse_print_or_embroidery_details(tmp_path):
    paths = prepared_images(tmp_path)

    with pytest.raises(MuseBridgeError, match="提示词不得描述具体图案"):
        prepare_image_request("反面印花是蓝色樱桃，背后有英文字母。".encode(), *paths)


def test_video_continuation_preserves_requested_total_and_rejects_ten_seconds(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    video.write_bytes(b"video source")

    with pytest.raises(MuseBridgeError, match="至少 20 秒"):
        prepare_video_continuation_request(
            "续写原视频。".encode(), model, reverse, video, requested_seconds=10, source_duration_seconds=8.2
        )


@pytest.mark.parametrize("duration", [20.0, 20.1, 31.0])
def test_video_continuation_rejects_source_not_shorter_than_target(tmp_path, duration):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    video.write_bytes(b"video source")

    with pytest.raises(MuseBridgeError, match="必须短于目标总时长"):
        prepare_video_continuation_request(
            "续写原视频。".encode(), model, reverse, video, requested_seconds=20, source_duration_seconds=duration
        )


def test_video_continuation_preflight_does_not_call_it_verified_action_transfer(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    video.write_bytes(b"video source")

    prepared = prepare_video_continuation_request(
        "沿用源视频动作顺序。".encode(), model, reverse, video, requested_seconds=20, source_duration_seconds=18.0
    )

    assert prepared.body["seconds"] == "20"
    assert prepared.body["aspect_ratio"] == "9:16"
    assert prepared.body["images"] == [base64.b64encode(model.read_bytes()).decode(),
                                       base64.b64encode(reverse.read_bytes()).decode()]
    assert "video_url" not in prepared.body
    assert prepared.mode == "video_continuation"
    assert prepared.preflight["source_duration_seconds"] == 18.0
    assert prepared.preflight["available_continuation_seconds"] == 2.0
    assert prepared.preflight["verified_action_transfer"] is False


def test_long_supported_video_duration_is_preserved_with_stability_warning(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    video.write_bytes(b"video source")

    prepared = prepare_video_continuation_request(
        "按原视频动作续写。".encode(), model, reverse, video,
        requested_seconds=60, source_duration_seconds=58.0,
    )

    assert prepared.body["seconds"] == "60"
    assert prepared.preflight["warnings"]
    assert "不会自动裁剪" in prepared.preflight["warnings"][0] or "稳定" in prepared.preflight["warnings"][0]


@pytest.mark.parametrize(
    "payload",
    [
        {"models": {"muse-video-pro": {"supported_durations": [10]}}},
        {"data": [{"model": "muse-video-pro", "seconds": [10]}]},
        {"data": {"models": [{"id": "muse-video-pro"}]}},
    ],
)
def test_model_catalog_parser_finds_key_and_value_registrations_without_auth_claim(payload):
    result = extract_model_catalog_status(200, payload)

    assert result == {
        "http_status": 200,
        "model": "muse-video-pro",
        "model_status": "listed",
        "credential_verified": False,
        "generation_permission_verified": False,
    }


def test_model_catalog_non_success_or_missing_model_is_not_verified():
    assert extract_model_catalog_status(503, {"models": {"muse-video-pro": {}}})["model_status"] == "http_error"
    assert extract_model_catalog_status(200, {"models": {"other": "muse-video-pro"}})["model_status"] == "not_established"


class FakeCredentialStore:
    def __init__(self):
        self.reads = 0
        self.status_calls = 0

    def status(self):
        self.status_calls += 1
        return {"api-key": "PRESENT", "source": "test"}


class MissingThenPromptCredentialStore(FakeCredentialStore):
    def __init__(self, *, cancel=False):
        super().__init__()
        self.cancel = cancel
        self.prompts = 0

    def status(self):
        self.status_calls += 1
        return {"api-key": "PRESENT" if self.prompts and not self.cancel else "ABSENT"}

    def set_interactive(self):
        self.prompts += 1
        if self.cancel:
            raise RuntimeError("do not leak")

    def read(self):
        self.reads += 1
        return "fake-key-only-in-memory"


class FakeMuseClient:
    def __init__(self, root, post_result=None, get_result=None, post_error=None, get_error=None):
        self.root = Path(root)
        self.post_result = post_result if post_result is not None else (200, {"task_id": "task-1"})
        self.get_result = get_result if get_result is not None else (200, {})
        self.post_error = post_error
        self.get_error = get_error
        self.post_calls = []
        self.get_calls = []
        self.uploads = []
        self.download_calls = []
        self.prepared_credentials = 0

    def prepare_credentials(self):
        self.prepared_credentials += 1

    def post_video(self, body):
        self.post_calls.append(body)
        if self.post_error:
            raise self.post_error
        return self.post_result

    def get_task(self, task_id):
        self.get_calls.append(task_id)
        task_file = self.root / ".muse_bridge" / "tasks" / "SKU1" / "v001.json"
        assert json.loads(task_file.read_text(encoding="utf-8"))["task_id"] == task_id
        if self.get_error:
            raise self.get_error
        return self.get_result

    def upload_video(self, content, filename, mime_type):
        self.uploads.append((content, filename, mime_type))
        return "https://cdn.example.com/uploaded-source.mp4"

    def download_candidate(self, url, destination, *, allowed_root):
        self.download_calls.append(url)
        assert url == "https://cdn.example.com/result.mp4"
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"validated-by-probe-fake")
        return target


def make_prepared(tmp_path):
    return prepare_image_request("人物保持自然动作。".encode(), *prepared_images(tmp_path))


def test_submit_requires_explicit_paid_request_before_credentials_or_network(tmp_path):
    credential_store = FakeCredentialStore()
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=credential_store)
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    with pytest.raises(MuseBridgeError, match="必须显式确认付费提交"):
        bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256)

    assert credential_store.reads == 0
    assert credential_store.status_calls == 0
    assert client.post_calls == []
    assert not (tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").exists()


def test_submit_persists_unknown_before_single_post_and_task_id_before_resume_get(tmp_path):
    credential_store = FakeCredentialStore()
    client = FakeMuseClient(tmp_path)
    original_post = client.post_video

    def inspect_intent(body):
        record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
        assert record["state"] == "creation_unknown"
        return original_post(body)

    client.post_video = inspect_intent
    bridge = MuseBridge(tmp_path, client=client, credential_store=credential_store)
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    result = bridge.submit(
        prepared,
        sku="SKU1",
        version="v001",
        confirmed_prompt_sha256=prepared.prompt_sha256,
        confirm_paid_request=True,
    )

    record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert result["state"] == "task_known"
    assert record["task_id"] == "task-1"
    assert record["state"] == "task_known"
    assert credential_store.reads == 0
    assert credential_store.status_calls == 1
    assert len(client.post_calls) == 1
    assert client.get_calls == []


def test_task_id_receipt_recovers_if_main_record_write_fails_after_create(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    original_post = client.post_video

    def fail_main_after_post(body):
        result = original_post(body)
        original_write = bridge.store._write_json

        def fail_task_write(path, value):
            if path.parent.name == "SKU1" and path.parent.parent.name == "tasks":
                raise MuseBridgeError("simulated safe record failure")
            return original_write(path, value)

        bridge.store._write_json = fail_task_write
        return result

    client.post_video = fail_main_after_post
    result = bridge.submit(prepared, sku="SKU1", version="v001",
                           confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert result["state"] == "task_known_receipt_saved"
    assert result["task_id"] == "task-1"
    receipt = json.loads((tmp_path / ".muse_bridge" / "receipts" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert receipt["task_id"] == "task-1"
    assert client.get_calls == []


def test_credential_read_failure_happens_before_unknown_intent_is_written(tmp_path):
    credential_store = FakeCredentialStore()
    client = FakeMuseClient(tmp_path)
    client.prepare_credentials = lambda: (_ for _ in ()).throw(MuseClientError("credential_unavailable"))
    bridge = MuseBridge(tmp_path, client=client, credential_store=credential_store)
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    with pytest.raises(MuseBridgeError, match="提交前无法使用凭据"):
        bridge.submit(prepared, sku="SKU1", version="v001",
                      confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert not (tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").exists()
    assert client.post_calls == []


def test_missing_credential_opens_dedicated_prompt_only_after_explicit_paid_request(tmp_path):
    credentials = MissingThenPromptCredentialStore()
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=credentials)
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    with pytest.raises(MuseBridgeError, match="必须显式确认付费提交"):
        bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256)
    assert credentials.prompts == 0

    result = bridge.submit(prepared, sku="SKU1", version="v001",
                           confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)
    assert credentials.prompts == 1
    assert result["state"] == "task_known"


def test_cancelled_missing_credential_dialog_writes_no_unknown_task_or_post(tmp_path):
    credentials = MissingThenPromptCredentialStore(cancel=True)
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=credentials)
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    with pytest.raises(MuseBridgeError, match="输入已取消或保存失败"):
        bridge.submit(prepared, sku="SKU1", version="v001",
                      confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert credentials.prompts == 1
    assert not (tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").exists()
    assert client.post_calls == []


def test_missing_task_id_blocks_same_version_retry_and_keeps_creation_unknown(tmp_path):
    client = FakeMuseClient(tmp_path, post_result=(200, {"status": "processing"}))
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    kwargs = dict(sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    first = bridge.submit(prepared, **kwargs)
    assert first["state"] == "creation_unknown"
    with pytest.raises(MuseBridgeError, match="禁止再次提交"):
        bridge.submit(prepared, **kwargs)
    with pytest.raises(MuseBridgeError, match="禁止重新提交"):
        bridge.resume("SKU1", "v001")
    assert len(client.post_calls) == 1
    assert client.get_calls == []


def test_http_failure_is_separate_from_remote_failed_task_state(tmp_path):
    client = FakeMuseClient(tmp_path, post_result=(503, {"status": "failed"}))
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    result = bridge.submit(prepared, sku="SKU1", version="v001",
                           confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert result["state"] == "creation_unknown"
    assert result["failure_category"] == "http_error"
    record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert record["state"] == "creation_unknown"
    assert "remote_status" not in record
    assert client.get_calls == []


def test_transport_error_is_not_remote_task_failure_or_retry_permission(tmp_path):
    client = FakeMuseClient(tmp_path, post_error=RuntimeError("secret response body and signed url"))
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    result = bridge.submit(prepared, sku="SKU1", version="v001",
                           confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert result["state"] == "creation_unknown"
    assert result["failure_category"] == "transport_unknown"
    record_text = (tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8")
    assert "secret response body" not in record_text and "signed url" not in record_text
    assert len(client.post_calls) == 1


def test_video_submission_requires_upload_and_continuation_ack_and_sends_original_video_bytes(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    original_video = bytes(range(251)) * 2
    video.write_bytes(original_video)
    prepared = prepare_video_continuation_request(
        "按原视频动作顺序续写。".encode(), model, reverse, video,
        requested_seconds=20, source_duration_seconds=18.0,
    )
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    bridge.review(prepared, sku="SKU1", version="v001")
    common = dict(sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    with pytest.raises(MuseBridgeError, match="确认上传"):
        bridge.submit(prepared, **common)
    with pytest.raises(MuseBridgeError, match="确认其为续写模式"):
        bridge.submit(prepared, **common, confirm_media_upload=True)
    assert client.uploads == [] and client.post_calls == []

    result = bridge.submit(prepared, **common, confirm_media_upload=True, confirm_video_continuation=True)

    assert result["state"] == "task_known"
    assert client.uploads == [(original_video, "action.mp4", "video/mp4")]
    assert client.post_calls[0]["video_url"] == "https://cdn.example.com/uploaded-source.mp4"
    assert client.post_calls[0]["seconds"] == "20"
    assert type(client.post_calls[0]["seconds"]) is str
    record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert record["upload_attempts"] == 1
    assert record["generation_attempts"] == 1
    assert "uploaded-source.mp4" not in json.dumps(record)


def test_uncertain_video_upload_is_recorded_and_never_automatically_retried(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    video = tmp_path / "action.mp4"
    video.write_bytes(b"original video bytes")
    prepared = prepare_video_continuation_request(
        "按原视频动作顺序续写。".encode(), model, reverse, video,
        requested_seconds=20, source_duration_seconds=18.0,
    )
    client = FakeMuseClient(tmp_path)
    client.upload_video = lambda *_args: (_ for _ in ()).throw(MuseClientError("upload_unknown"))
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    bridge.review(prepared, sku="SKU1", version="v001")
    kwargs = dict(sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True, confirm_media_upload=True, confirm_video_continuation=True)

    result = bridge.submit(prepared, **kwargs)

    assert result == {"state": "upload_unknown", "failure_category": "upload_unknown"}
    record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert record["state"] == "upload_unknown"
    with pytest.raises(MuseBridgeError, match="禁止再次提交"):
        bridge.submit(prepared, **kwargs)
    assert client.post_calls == []


def test_review_and_task_records_never_store_prompt_or_base64(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    records = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / ".muse_bridge").rglob("*.json"))
    assert prepared.body["prompt"] not in records
    assert prepared.body["images"][0] not in records
    assert "Authorization" not in records and "Bearer" not in records


def test_review_writes_exact_composed_prompt_artifact_bound_to_sha(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)

    bridge.review(prepared, sku="SKU1", version="v001")

    prompt_path = tmp_path / ".muse_bridge" / "previews" / "SKU1" / "v001.prompt.txt"
    assert prompt_path.read_bytes() == prepared.body["prompt"].encode("utf-8")
    assert hashlib.sha256(prompt_path.read_bytes()).hexdigest() == prepared.prompt_sha256


def test_existing_task_version_lock_blocks_create_before_network(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")

    with bridge.store.lock("SKU1", "v001"):
        with pytest.raises(MuseBridgeError, match="正在处理"):
            bridge.submit(prepared, sku="SKU1", version="v001",
                          confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)

    assert client.post_calls == []


def test_resume_distinguishes_http_error_transport_and_remote_failure(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    client.get_result = (503, {"status": "failed", "task_id": "task-1"})
    assert bridge.resume("SKU1", "v001")["state"] == "http_error"
    client.get_error = RuntimeError("sensitive transport body")
    assert bridge.resume("SKU1", "v001")["state"] == "transport_error"
    client.get_error = None
    client.get_result = (200, {"status": "failed", "task_id": "task-1"})
    assert bridge.resume("SKU1", "v001")["state"] == "remote_failed"


def test_task_echo_mismatch_cannot_become_terminal_or_download_candidate(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed", "task_id": "task-other",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "identity_mismatch"
    assert client.get_calls == ["task-1"]
    assert not client.uploads
    assert not (tmp_path / "02_待审核").exists()


def test_query_response_with_conflicting_task_ids_is_rejected(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    # Conflicting identity fields are ambiguous even when one matches the saved ID.
    client.get_result = (200, {"status": "queued", "task_id": "task-internal-0",
                               "id": "task-1", "progress": 0})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "identity_mismatch"
    assert client.get_calls == ["task-1"]
    assert not (tmp_path / "02_待审核").exists()


def test_query_without_external_id_match_still_fails_closed(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed", "task_id": "task-internal-0",
                               "id": "task-unrelated",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "identity_mismatch"
    assert client.get_calls == ["task-1"]
    assert not (tmp_path / "02_待审核").exists()


def test_terminal_media_without_task_id_echo_cannot_be_accepted(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "echo_missing"
    assert not (tmp_path / "02_待审核").exists()


def test_completed_echoed_candidate_is_validated_and_stays_pending_review(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path,
        client=client,
        credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 10.0, "width": 720, "height": 1280, "decoded": True},
    )
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed", "task_id": "task-1",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "candidate_pending_review"
    assert result["candidate_path"].startswith("02_待审核")
    assert (tmp_path / result["candidate_path"]).read_bytes() == b"validated-by-probe-fake"
    record = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))
    assert "result.mp4" not in json.dumps(record)
    assert not (tmp_path / "03_审核通过").exists()


def test_top_level_result_video_url_is_accepted_after_matching_task_echo(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path, client=client, credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 10.0, "width": 720, "height": 1280, "decoded": True},
    )
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed", "task_id": "task-1",
                               "data": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "candidate_pending_review"


def test_echoed_output_url_without_remote_status_can_complete_candidate(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path, client=client, credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 10.0, "width": 720, "height": 1280, "decoded": True},
    )
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"task_id": "task-1", "data": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "candidate_pending_review"


def test_uploaded_source_video_echo_is_excluded_from_candidate_selection(tmp_path):
    model, reverse, _action = prepared_images(tmp_path)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"original video")
    prepared = prepare_video_continuation_request(
        "按源视频动作顺序续写。".encode(), model, reverse, source,
        requested_seconds=20, source_duration_seconds=18.0,
    )
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path, client=client, credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 20.0, "width": 720, "height": 1280, "decoded": True},
    )
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True, confirm_media_upload=True, confirm_video_continuation=True)
    client.get_result = (200, {
        "status": "completed", "task_id": "task-1",
        "video_url": "https://cdn.example.com/uploaded-source.mp4",
        "output": {"video_url": "https://cdn.example.com/result.mp4"},
    })

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "candidate_pending_review"
    assert (tmp_path / result["candidate_path"]).read_bytes() == b"validated-by-probe-fake"


def test_candidate_with_wrong_duration_or_ratio_does_not_enter_review_folder(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path,
        client=client,
        credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 9.0, "width": 720, "height": 1280, "decoded": True},
    )
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"status": "completed", "task_id": "task-1",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "technical_validation_failed"
    assert not (tmp_path / "02_待审核").exists()


def test_candidate_collision_never_overwrites_an_existing_review_file(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(
        tmp_path, client=client, credential_store=FakeCredentialStore(),
        media_probe=lambda _path: {"duration": 10.0, "width": 720, "height": 1280, "decoded": True},
    )
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    target = tmp_path / "02_待审核" / "Muse" / "SKU1" / "v001.mp4"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"existing candidate")
    client.get_result = (200, {"status": "completed", "task_id": "task-1",
                               "output": {"video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "technical_validation_failed"
    assert target.read_bytes() == b"existing candidate"


def test_orphan_receipt_blocks_recreation_and_reconstructs_only_bound_record(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    kwargs = dict(sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    bridge.submit(prepared, **kwargs)
    (tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").unlink()

    with pytest.raises(MuseBridgeError):
        bridge.submit(prepared, **kwargs)

    assert len(client.post_calls) == 1
    assert bridge.store.task_record("SKU1", "v001")["task_id"] == "task-1"


def test_receipt_task_id_conflict_blocks_resume_before_get(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    receipt_path = tmp_path / ".muse_bridge" / "receipts" / "SKU1" / "v001.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["task_id"] = "task-other"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    with pytest.raises(MuseBridgeError):
        bridge.resume("SKU1", "v001")

    assert client.get_calls == []


def test_receipt_write_failure_still_persists_task_id_in_main_record(tmp_path, monkeypatch):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    original = bridge.store._write_json

    def fail_receipt(path, value):
        if path.parent.parent.name == "receipts":
            raise MuseBridgeError("synthetic receipt write failure")
        return original(path, value)

    monkeypatch.setattr(bridge.store, "_write_json", fail_receipt)
    result = bridge.submit(prepared, sku="SKU1", version="v001",
                           confirmed_prompt_sha256=prepared.prompt_sha256, confirm_paid_request=True)
    task = json.loads((tmp_path / ".muse_bridge" / "tasks" / "SKU1" / "v001.json").read_text(encoding="utf-8"))

    assert task["task_id"] == "task-1"
    assert result["task_id"] == "task-1"
    assert client.get_calls == []


def test_if_both_task_id_copies_fail_return_id_and_never_retry(tmp_path, monkeypatch):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    original_post = client.post_video

    def break_both_copies(body):
        result = original_post(body)
        monkeypatch.setattr(bridge.store, "_write_json",
                            lambda *_args, **_kwargs: (_ for _ in ()).throw(MuseBridgeError("write failure")))
        return result

    client.post_video = break_both_copies
    result = bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                           confirm_paid_request=True)

    assert result == {"state": "task_id_persistence_failed", "task_id": "task-1"}
    assert client.get_calls == []
    with pytest.raises(MuseBridgeError):
        bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                      confirm_paid_request=True)
    assert len(client.post_calls) == 1


@pytest.mark.parametrize("mutation", ["images", "model", "mute_voice", "extra_video"])
def test_mutated_reviewed_body_is_refused_before_post(tmp_path, mutation):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    if mutation == "images":
        prepared.body["images"][0] = prepared.body["images"][1]
    elif mutation == "model":
        prepared.body["model"] = "other-model"
    elif mutation == "mute_voice":
        prepared.body["mute_voice"] = "false"
    else:
        prepared.body["video_url"] = "https://example.com/unreviewed.mp4"

    with pytest.raises(MuseBridgeError):
        bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                      confirm_paid_request=True)

    assert client.post_calls == []


def test_changed_source_image_after_review_is_refused_before_post(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    Path(prepared.source_paths[0]).write_bytes(image_bytes((30, 20, 10)))

    with pytest.raises(MuseBridgeError):
        bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                      confirm_paid_request=True)

    assert client.post_calls == []


def test_conflicting_creation_echoes_keep_creation_unknown_and_block_retry(tmp_path):
    client = FakeMuseClient(tmp_path, post_result=(200, {"task_id": "task-1", "data": {"task_id": "task-other"}}))
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    kwargs = dict(sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    result = bridge.submit(prepared, **kwargs)

    assert result["state"] == "creation_unknown"
    assert result["failure_category"] == "task_id_ambiguous"
    assert len(client.post_calls) == 1
    with pytest.raises(MuseBridgeError):
        bridge.submit(prepared, **kwargs)
    assert len(client.post_calls) == 1


def test_conflicting_remote_task_echoes_cannot_download(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)
    client.get_result = (200, {"task_id": "task-other", "data": {
        "task_id": "task-1", "status": "completed",
        "video_url": "https://cdn.example.com/result.mp4"}})

    result = bridge.resume("SKU1", "v001")

    assert result["state"] == "identity_mismatch"
    assert client.download_calls == []


def test_task_state_is_authoritative_and_api_error_is_not_remote_failure(tmp_path):
    client = FakeMuseClient(tmp_path)
    bridge = MuseBridge(tmp_path, client=client, credential_store=FakeCredentialStore())
    prepared = make_prepared(tmp_path)
    bridge.review(prepared, sku="SKU1", version="v001")
    bridge.submit(prepared, sku="SKU1", version="v001", confirmed_prompt_sha256=prepared.prompt_sha256,
                  confirm_paid_request=True)

    client.get_result = (200, {"task_id": "task-1", "task_state": "failed", "status": "success"})
    failed = bridge.resume("SKU1", "v001")
    assert failed["state"] == "remote_failed"

    client.get_result = (200, {"task_id": "task-1", "success": False, "status": "error",
                               "message": "context_deadline_exceeded"})
    envelope = bridge.resume("SKU1", "v001")
    assert envelope["state"] not in {"remote_failed", "candidate_pending_review"}


def test_input_echo_paths_and_conflicting_output_urls_are_rejected():
    for field in ("input_video", "request_params", "reference_video", "input_reference"):
        assert not _output_video_url({field: {"video_url": "https://example.com/source.mp4"}})
    assert _output_video_url({"video_url": "https://example.com/one.mp4",
                              "result": {"video_url": "https://example.com/two.mp4"}}) == ""


