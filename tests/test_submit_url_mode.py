import argparse
import hashlib
import json
from pathlib import Path
import sys
import types

import cv2
import numpy as np
import pytest

from kling_workflow.minimax_bridge import CURRENT_FOUR_IMAGE_ROLES, MiniMaxTaskStore
from test_minimax_bridge import _make_manifest
from tools import submit_url_mode


EXPECTED_BIND_FIELDS = {
    "schema_version", "provider", "sku", "version", "group_number", "model", "mode",
    "prompt_sha256", "request_body_sha256", "roles", "asset_fingerprints", "action_source",
    "reference_video", "duration", "ratio",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _current_manifest(root: Path, *, version: str = "v004") -> Path:
    manifest = _make_manifest(
        root,
        version=version,
        group_number=4,
        model="minimax-h3-pro-768p",
        front_flat=True,
    )
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["images"] = {role: data["images"][role] for role in CURRENT_FOUR_IMAGE_ROLES}
    video = root / "01_素材库" / "JF96463785" / "4" / "reference_video_4p9s.mp4"
    video.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (32, 48))
    assert writer.isOpened()
    for _ in range(147):
        writer.write(np.zeros((48, 32, 3), dtype=np.uint8))
    writer.release()
    data["reference_video"] = {
        "path": video.relative_to(root).as_posix(),
        "sha256": _sha256(video),
    }
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return manifest


def _stage_a_approval(manifest: Path) -> Path:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    path = manifest.parent / f"{data['version']}.stage-a-approved.json"
    path.write_text(json.dumps({
        "decision": "approved_stage_a_upload_only",
        "approved_by_supervisor": True,
        "sku": data["sku"],
        "version": data["version"],
        "manifest_sha256": _sha256(manifest),
        "submit_url_tool_sha256": _sha256(Path(submit_url_mode.__file__)),
        "roles": list(CURRENT_FOUR_IMAGE_ROLES),
        "compress_media": False,
        "stage_a_upload_authorized": True,
        "generation_submission_authorized": False,
        "lifetime_paid_create_limit": 1,
        "lifetime_paid_create_posts_used": 0,
        "no_retry": True,
    }), encoding="utf-8")
    return path


def _fake_uploader(path: Path) -> str:
    return f"https://uploads.example.test/{path.name}"


def _stage_b_approval_doc(preview_path: Path) -> dict:
    preview = json.loads(preview_path.read_text(encoding="utf-8"))
    return {
        "decision": "approved_stage_b_create_once",
        "approved_by_supervisor": True,
        "sku": "JF96463785",
        "version": "v004",
        "upload_preview_sha256": _sha256(preview_path),
        "request_body_sha256": preview["request_body_sha256"],
        "request_body_bytes": preview["request_body_bytes"],
        "submit_url_tool_sha256": _sha256(Path(submit_url_mode.__file__)),
        "lifetime_paid_create_limit": 1,
        "lifetime_paid_create_posts_used": 0,
        "no_retry": True,
        "requires_current_message_post_authorization": True,
        "current_message_post_authorization": True,
        "generation_submission_authorized": True,
    }


def _run_stage_a(root: Path, manifest: Path) -> tuple[dict, Path]:
    output = root / "stage-a" / "JF96463785" / "v004"
    result = submit_url_mode.stage_a_upload_and_freeze(
        project_root=root,
        manifest_path=manifest,
        approval_path=_stage_a_approval(manifest),
        output_dir=output,
        uploader=_fake_uploader,
    )
    return result, output


def test_stage_a_rejects_historical_roles_instead_of_relabeling_them(tmp_path):
    manifest = _make_manifest(
        tmp_path,
        version="v004",
        group_number=4,
        model="minimax-h3-pro-768p",
    )
    uploaded = []

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="historical|CURRENT_FOUR_IMAGE_ROLES"):
        submit_url_mode.stage_a_upload_and_freeze(
            project_root=tmp_path,
            manifest_path=manifest,
            approval_path=_stage_a_approval(manifest),
            output_dir=tmp_path / "stage-a",
            uploader=lambda path: uploaded.append(path) or "https://uploads.example.test/file",
        )

    assert uploaded == []
    assert not (tmp_path / "stage-a").exists()


def test_stage_a_rejects_mixed_current_and_historical_roles_before_upload(tmp_path):
    manifest = _current_manifest(tmp_path)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["images"]["reverse_flat"] = data["images"]["front_flat"]
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    uploaded = []

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="exactly|CURRENT_FOUR_IMAGE_ROLES"):
        submit_url_mode.stage_a_upload_and_freeze(
            project_root=tmp_path,
            manifest_path=manifest,
            approval_path=_stage_a_approval(manifest),
            output_dir=tmp_path / "stage-a",
            uploader=lambda path: uploaded.append(path) or "https://uploads.example.test/file",
        )

    assert uploaded == []


def test_stage_a_rejects_approval_for_different_tool_bytes_before_upload(tmp_path):
    manifest = _current_manifest(tmp_path)
    approval = _stage_a_approval(manifest)
    data = json.loads(approval.read_text(encoding="utf-8"))
    data["submit_url_tool_sha256"] = "0" * 64
    approval.write_text(json.dumps(data), encoding="utf-8")
    uploaded = []

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="tool"):
        submit_url_mode.stage_a_upload_and_freeze(
            project_root=tmp_path,
            manifest_path=manifest,
            approval_path=approval,
            output_dir=tmp_path / "stage-a",
            uploader=lambda path: uploaded.append(path) or "https://uploads.example.test/file",
        )

    assert uploaded == []


def test_stage_a_freezes_real_url_body_in_current_role_order_without_create_post(tmp_path):
    manifest = _current_manifest(tmp_path)

    result, output = _run_stage_a(tmp_path, manifest)

    request_bytes = (output / "request_body.json").read_bytes()
    body = json.loads(request_bytes)
    preview = json.loads((output / "upload_preview.json").read_text(encoding="utf-8"))
    asset_record = json.loads((output / "asset_url_record.json").read_text(encoding="utf-8"))
    assert result["state"] == "stage_a_complete_waiting_stage_b_approval"
    assert body == {
        "duration": 10,
        "model": "minimax-h3-pro-768p",
        "prompt": "完整提示词",
        "ratio": "9:16",
        "referenceImages": [
            "https://uploads.example.test/model_image.png",
            "https://uploads.example.test/reverse_worn.png",
            "https://uploads.example.test/front_flat.png",
            "https://uploads.example.test/action_storyboard.png",
        ],
        "referenceVideos": ["https://uploads.example.test/reference_video_4p9s.mp4"],
    }
    assert len(request_bytes) < 100 * 1024
    assert preview["request_body_sha256"] == hashlib.sha256(request_bytes).hexdigest()
    assert preview["request_body_bytes"] == len(request_bytes)
    assert preview["submit_url_tool_sha256"] == _sha256(Path(submit_url_mode.__file__))
    assert preview["formal_submission_ready"] is False
    assert preview["generation_submission_authorized"] is False
    assert preview["roles"] == list(CURRENT_FOUR_IMAGE_ROLES)
    assert [row["role"] for row in asset_record["images"]] == list(CURRENT_FOUR_IMAGE_ROLES)
    assert preview["lifetime_paid_create_posts_used"] == 0
    assert preview["lifetime_paid_create_limit"] == 1
    assert preview["no_retry"] is True
    assert not (tmp_path / ".minimax_bridge" / "tasks" / "JF96463785" / "v004.json").exists()


def test_stage_a_writes_immutable_canonical_review_with_url_body_binding(tmp_path):
    manifest = _current_manifest(tmp_path)

    _, output = _run_stage_a(tmp_path, manifest)

    store = MiniMaxTaskStore(tmp_path)
    review = store.review_record("JF96463785", "v004")
    request_bytes = (output / "request_body.json").read_bytes()
    assert EXPECTED_BIND_FIELDS <= set(review)
    assert review["provider"] == "aimaxhug"
    assert review["mode"] == "reference_images_video"
    assert review["request_body_sha256"] == hashlib.sha256(request_bytes).hexdigest()
    assert review["roles"] == list(CURRENT_FOUR_IMAGE_ROLES)
    prompt_path = tmp_path / ".minimax_bridge" / "previews" / "JF96463785" / "v004.prompt.txt"
    assert prompt_path.read_bytes() == "完整提示词".encode("utf-8")


def test_stage_a_rejects_any_existing_canonical_file_before_first_upload(tmp_path):
    manifest = _current_manifest(tmp_path)
    approval = _stage_a_approval(manifest)
    canonical = tmp_path / ".minimax_bridge" / "previews" / "JF96463785" / "v004.prompt.txt"
    canonical.parent.mkdir(parents=True)
    canonical.write_bytes("已有审核".encode("utf-8"))
    uploaded = []

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="canonical|版本|存在|existing"):
        submit_url_mode.stage_a_upload_and_freeze(
            project_root=tmp_path,
            manifest_path=manifest,
            approval_path=approval,
            output_dir=tmp_path / "stage-a" / "JF96463785" / "v004",
            uploader=lambda path: uploaded.append(path) or "https://uploads.example.test/file",
        )

    assert uploaded == []


def test_upload_uses_original_file_with_compression_disabled(tmp_path, monkeypatch):
    source = tmp_path / "source.png"
    source.write_bytes(b"original-bytes")
    calls = []

    class FakeAimaxhugClient:
        def post_file(self, endpoint, path, mime, *, compress_media):
            calls.append((endpoint, path, mime, compress_media, Path(path).read_bytes()))
            return {"tmp_url": "https://uploads.example.test/source.png"}

    module = types.ModuleType("shared_client")
    module.AimaxhugClient = FakeAimaxhugClient
    monkeypatch.setitem(sys.modules, "shared_client", module)

    assert submit_url_mode.upload(source) == "https://uploads.example.test/source.png"
    assert calls == [
        ("/api/v2/upload/file", str(source), "image/png", False, b"original-bytes"),
    ]


def test_stage_b_requires_exact_approved_bytes_and_consumes_lifetime_before_one_post(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(_stage_b_approval_doc(preview_path)), encoding="utf-8")
    preview = json.loads(preview_path.read_text(encoding="utf-8"))

    class FakeClient:
        def __init__(self):
            self.bodies = []

        def post_video(self, body):
            consumption = json.loads((output / "paid_create_consumption.json").read_text(encoding="utf-8"))
            assert consumption["lifetime_paid_create_posts_used"] == 1
            record = MiniMaxTaskStore(tmp_path).task_record("JF96463785", "v004")
            assert record["state"] == "creation_unknown"
            assert record["generation_attempts"] == 1
            assert record["lifetime_paid_create_posts_used"] == 1
            assert record["no_retry"] is True
            self.bodies.append(body)
            return 200, {"status": "queued"}

    client = FakeClient()
    result = submit_url_mode.stage_b_submit_once(
        project_root=tmp_path,
        upload_preview_path=preview_path,
        approval_path=approval,
        client=client,
    )

    assert result["state"] == "creation_unknown"
    assert len(client.bodies) == 1
    task = json.loads((tmp_path / ".minimax_bridge" / "tasks" / "JF96463785" / "v004.json").read_text(encoding="utf-8"))
    assert task["state"] == "creation_unknown"
    assert task["generation_attempts"] == 1
    assert task["request_body_sha256"] == preview["request_body_sha256"]
    with pytest.raises(submit_url_mode.UrlSubmissionError, match="already consumed|used=1"):
        submit_url_mode.stage_b_submit_once(
            project_root=tmp_path,
            upload_preview_path=preview_path,
            approval_path=approval,
            client=client,
        )
    assert len(client.bodies) == 1


def test_stage_b_persists_unique_task_id_receipt_for_canonical_recovery(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(_stage_b_approval_doc(preview_path)), encoding="utf-8")

    class FakeClient:
        def post_video(self, body):
            intent = MiniMaxTaskStore(tmp_path).task_record("JF96463785", "v004")
            assert intent["state"] == "creation_unknown"
            return 200, {"task_id": "task_url_mode_v004", "status": "queued"}

    result = submit_url_mode.stage_b_submit_once(
        project_root=tmp_path,
        upload_preview_path=preview_path,
        approval_path=approval,
        client=FakeClient(),
    )

    store = MiniMaxTaskStore(tmp_path)
    known = store.task_record("JF96463785", "v004")
    receipt_path = tmp_path / ".minimax_bridge" / "receipts" / "JF96463785" / "v004.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert result["state"] == "task_known"
    assert result["task_id"] == "task_url_mode_v004"
    assert known["state"] == "task_known"
    assert known["task_id"] == "task_url_mode_v004"
    assert EXPECTED_BIND_FIELDS <= set(receipt)
    assert receipt["task_id"] == "task_url_mode_v004"
    task_path = tmp_path / ".minimax_bridge" / "tasks" / "JF96463785" / "v004.json"
    task_path.unlink()
    recovered = store.task_record("JF96463785", "v004")
    assert recovered["state"] == "task_known"
    assert recovered["task_id"] == "task_url_mode_v004"


def test_stage_b_exception_preserves_creation_unknown_intent_and_consumed_slot(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(_stage_b_approval_doc(preview_path)), encoding="utf-8")

    class FailingClient:
        def post_video(self, body):
            intent = MiniMaxTaskStore(tmp_path).task_record("JF96463785", "v004")
            assert intent["state"] == "creation_unknown"
            raise RuntimeError("injected transport failure")

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="used=1|no retry"):
        submit_url_mode.stage_b_submit_once(
            project_root=tmp_path,
            upload_preview_path=preview_path,
            approval_path=approval,
            client=FailingClient(),
        )

    record = MiniMaxTaskStore(tmp_path).task_record("JF96463785", "v004")
    assert record["state"] == "creation_unknown"
    assert record["generation_attempts"] == 1
    assert record["lifetime_paid_create_posts_used"] == 1
    assert record["no_retry"] is True
    assert json.loads((output / "paid_create_consumption.json").read_text(encoding="utf-8"))[
        "lifetime_paid_create_posts_used"
    ] == 1


def test_stage_b_canonical_task_write_failure_happens_before_post(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(_stage_b_approval_doc(preview_path)), encoding="utf-8")
    unsafe_parent = tmp_path / ".minimax_bridge" / "tasks" / "JF96463785"
    unsafe_parent.parent.mkdir(parents=True, exist_ok=True)
    unsafe_parent.write_bytes(b"not-a-directory")
    calls = []

    class NeverClient:
        def post_video(self, body):
            calls.append(body)
            return 200, {"id": "must_not_exist"}

    with pytest.raises(submit_url_mode.UrlSubmissionError):
        submit_url_mode.stage_b_submit_once(
            project_root=tmp_path,
            upload_preview_path=preview_path,
            approval_path=approval,
            client=NeverClient(),
        )

    assert calls == []
    assert not (output / "paid_create_consumption.json").exists()


def test_stage_b_rejects_request_byte_change_before_client_call(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(_stage_b_approval_doc(preview_path)), encoding="utf-8")
    (output / "request_body.json").write_bytes((output / "request_body.json").read_bytes() + b" ")

    class NeverClient:
        def post_video(self, body):
            raise AssertionError("client must not be called")

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="byte|hash"):
        submit_url_mode.stage_b_submit_once(
            project_root=tmp_path,
            upload_preview_path=preview_path,
            approval_path=approval,
            client=NeverClient(),
        )
    assert not (output / "paid_create_consumption.json").exists()


def test_stage_b_rejects_approval_for_different_tool_bytes_before_post(tmp_path):
    manifest = _current_manifest(tmp_path)
    _, output = _run_stage_a(tmp_path, manifest)
    preview_path = output / "upload_preview.json"
    approval_doc = _stage_b_approval_doc(preview_path)
    approval_doc["submit_url_tool_sha256"] = "0" * 64
    approval = output / "stage_b_approval.json"
    approval.write_text(json.dumps(approval_doc), encoding="utf-8")

    class NeverClient:
        def post_video(self, body):
            raise AssertionError("client must not be called")

    with pytest.raises(submit_url_mode.UrlSubmissionError, match="tool"):
        submit_url_mode.stage_b_submit_once(
            project_root=tmp_path,
            upload_preview_path=preview_path,
            approval_path=approval,
            client=NeverClient(),
        )
    assert not (output / "paid_create_consumption.json").exists()


def test_cli_has_explicit_stages_and_rejects_ambiguous_dry_run_flag():
    parser = submit_url_mode.build_parser()
    stage_a = parser.parse_args([
        "stage-a", "--manifest", "manifest.json", "--approval-file", "approval.json",
        "--output-dir", "preview",
    ])
    stage_b = parser.parse_args([
        "stage-b", "--upload-preview", "preview.json", "--approval-file", "approval.json",
    ])
    assert isinstance(stage_a, argparse.Namespace) and stage_a.command == "stage-a"
    assert isinstance(stage_b, argparse.Namespace) and stage_b.command == "stage-b"
    with pytest.raises(SystemExit):
        parser.parse_args([
            "stage-a", "--manifest", "manifest.json", "--approval-file", "approval.json",
            "--output-dir", "preview", "--dry-run",
        ])
