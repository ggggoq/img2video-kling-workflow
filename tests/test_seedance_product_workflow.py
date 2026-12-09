"""Synthetic product coordination: no real credentials, media or network."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image

from kling_workflow.client import RemoteTask, RemoteVideo
from kling_workflow.models import ProjectPaths, ShotPlan, TaskStatus
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX, OBJECT_CONTINUITY_SUFFIX
from kling_workflow.provider_config import ProviderConfig, ProviderContractError
from kling_workflow.seedance_client import SeedanceUnknownOutcome
from kling_workflow.seedance_upload import UploadResult, UploadUnknownOutcome
from kling_workflow.seedance_workflow import SeedanceWorkflow
from kling_workflow.video_analysis import AnalysisManifest, VideoMetadata, SEMANTIC_FIELDS
from kling_workflow.workflow import WorkflowError


def make_flow(root, *, count=5, videos=2, duration=8, model="seedance2-0-pro-2"):
    folder = root / "01_素材库" / "KF1"
    folder.mkdir(parents=True)
    names = ["main.png"]
    roles = {"主参考图": names[:], "服装细节参考": [], "场景参考": [], "动作参考图": []}
    for index in range(1, count):
        role = "场景参考" if index == 1 else "动作参考图" if index == 2 else "服装细节参考"
        name = f"ref{index}.png"
        roles[role].append(name)
        names.append(name)
    for index, name in enumerate(names):
        Image.new("RGB", (360, 640), (index * 10, 25, 80)).save(folder / name)
    roles["动作参考视频"] = ["motion.mp4"]
    for index in range(videos):
        name = "motion.mp4" if index == 0 else f"scene{index}.mp4"
        (folder / name).write_bytes(f"synthetic video {index}".encode())
        if index:
            roles["场景参考"].append(name)
    (folder / "需求.txt").write_text("\n".join(f"{r}：{'、'.join(n) or '无'}" for r, n in roles.items()), encoding="utf-8")
    (folder / "审核标准.txt").write_text("服装与原图一致。", encoding="utf-8")

    def analyze(paths, run_dir):
        return AnalysisManifest([VideoMetadata(
            path=Path(p), status="success", sha256=hashlib.sha256(Path(p).read_bytes()).hexdigest(),
            backend_name="synthetic", frame_count=80, fps=10, width=360, height=640,
            duration_seconds=duration, audio_status="absent", contact_sheet=run_dir / "contact.png",
        ) for p in paths])

    class Clock:
        seconds = 0
        def monotonic(self): return self.seconds
        def sleep(self, delay): self.seconds += delay

    flow = SeedanceWorkflow(ProjectPaths(root), provider_config=ProviderConfig(model=model),
                            video_analyzer=analyze, clock=Clock(), poll_timeout_seconds=20)
    return flow, folder


def _write_test_video(path: Path, *, frames: int, fps: int = 10) -> None:
    writer = cv2.VideoWriter(
        str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (32, 48)
    )
    assert writer.isOpened()
    try:
        for index in range(frames):
            frame = np.full((48, 32, 3), index % 255, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()


def test_seedance_prepare_trims_fractional_action_video_to_floor_before_analysis(
    tmp_path,
):
    folder = tmp_path / "01_素材库" / "KF1"
    folder.mkdir(parents=True)
    Image.new("RGB", (360, 640), (20, 30, 40)).save(folder / "main.png")
    source_video = folder / "motion.mp4"
    _write_test_video(source_video, frames=48)
    source_digest = hashlib.sha256(source_video.read_bytes()).hexdigest()
    (folder / "需求.txt").write_text(
        "主参考图：main.png\n"
        "服装细节参考：无\n"
        "场景参考：无\n"
        "动作参考图：无\n"
        "动作参考视频：motion.mp4\n",
        encoding="utf-8",
    )
    (folder / "审核标准.txt").write_text("服装与原图一致。", encoding="utf-8")
    flow = SeedanceWorkflow(
        ProjectPaths(tmp_path),
        provider_config=ProviderConfig(
            model="Seedance-2.0-pro",
            resolution="720p",
        ),
    )

    run_dir = flow.prepare("KF1")
    metadata = flow._read_metadata(run_dir)
    action = next(
        row
        for row in metadata["video_manifest"]["videos"]
        if row["role"] == "action_reference"
    )
    source_action = next(
        row
        for row in metadata["seedance_source_video_manifest"]["videos"]
        if row["role"] == "action_reference"
    )
    evidence = metadata["seedance_video_preprocessing"][0]

    assert action["duration_seconds"] == 4.0
    assert source_action["duration_seconds"] == 4.8
    assert evidence["source_duration_seconds"] == 4.8
    assert evidence["target_duration_seconds"] == 4
    assert evidence["method"] == "tail_trim_floor"
    assert Path(action["path"]).is_relative_to(
        tmp_path
        / "04_历史版本"
        / "KF1"
        / ".seedance-video-derivatives"
        / run_dir.name
    )
    assert hashlib.sha256(source_video.read_bytes()).hexdigest() == source_digest


def test_standard_seedance_prompt_and_payload_use_documented_reference_names(
    tmp_path,
):
    flow, _ = make_flow(tmp_path, model="Seedance-2.0-pro")
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)

    prompt = (run.run_dir / "可灵MCP提交提示词.txt").read_text(encoding="utf-8")
    payload = flow._local_payload(run, metadata)

    assert "@image1" in prompt
    assert "@video1" in prompt
    assert "图片1" not in prompt
    assert set(payload) == {
        "model",
        "prompt",
        "duration",
        "aspect_ratio",
        "resolution",
        "image_url",
        "reference_image_urls",
        "reference_videos",
    }
    assert payload["image_url"].startswith("data:image/")
    assert len(payload["reference_image_urls"]) == 4
    assert payload["reference_videos"] == []


def reviewed(flow, *, durations=(8,), sol=True, body="模特平稳展示服装。", group=None):
    run_dir = flow.prepare("KF1", reference_group=group)
    data = json.loads((run_dir / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    for row in data["video_manifest"]["videos"]:
        row["semantic_review"] = {field: "未知" for field in SEMANTIC_FIELDS}
    shots = [ShotPlan(i, d, f"<<<element_1>>> {body}{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")
             for i, d in enumerate(durations, 1)]
    run = flow.save_prompt(run_dir, {"video_manifest": data["video_manifest"]}, shots)
    if sol:
        flow.record_role_step(sku="KF1", version=run_dir.name, model="Sol", role="review",
                              reason="离线审核", result="approved", evidence="合成测试")
    return run


def attach_remote(flow, run, *, create_status="submitted", query_status="failed", create_error=None, upload_error=None):
    calls = []
    class Client:
        model = flow.provider_config.model
        def create_video(self, payload):
            assert flow._read_metadata(run.run_dir)["stage"] == "creation_unknown"
            assert flow.store.load(run.run_dir).status is TaskStatus.APPROVED
            calls.append(("POST", payload))
            if create_error: raise create_error
            return RemoteTask("task_test", create_status)
        def query_video(self, *, task_id):
            assert flow.store.load(run.run_dir).video_task_id == task_id == "task_test"
            calls.append(("GET", task_id))
            return RemoteVideo(task_id, query_status)
        def download(self, *a, **kw): pytest.fail("unverified result contract")
    class Uploader:
        def upload_file(self, path, *, allowed_root, expected_sha256):
            raw = Path(path).read_bytes()
            assert Path(path).is_relative_to(allowed_root)
            assert hashlib.sha256(raw).hexdigest() == expected_sha256
            calls.append(("UPLOAD", Path(path).name))
            if upload_error: raise upload_error
            return UploadResult("https://cdn.example.com/" + Path(path).name, expected_sha256, Path(path).name, "video/mp4", len(raw))
    flow.client = Client()
    flow.uploader = Uploader()
    return calls


@pytest.mark.parametrize("count", [1, 5, 9])
def test_prepare_keeps_all_images_with_deterministic_roles(tmp_path, count):
    flow, folder = make_flow(tmp_path, count=count)
    run_dir = flow.prepare("KF1")
    metadata = flow._read_metadata(run_dir)
    media = metadata["seedance_media"]
    assert len(media["images"]) == count
    assert [r["index"] for r in media["images"]] == list(range(1, count + 1))
    assert media["images"][0]["role"] == "主参考图"
    if count >= 3:
        assert {r["role"] for r in media["images"]} >= {"场景参考", "动作参考图"}
    assert [r["role"] for r in media["videos"]] == ["action_reference", "scene_reference"]
    assert metadata["generation_model"] == flow.provider_config.model
    assert metadata["generation_provider"] == "aimaxhug"


@pytest.mark.parametrize("count,videos", [(10, 1), (1, 4)])
def test_prepare_rejects_provider_media_limits_before_run(tmp_path, count, videos):
    flow, _ = make_flow(tmp_path, count=count, videos=videos)
    with pytest.raises(WorkflowError): flow.prepare("KF1")
    assert not (tmp_path / "04_历史版本" / "KF1" / ".workflow").exists()


@pytest.mark.parametrize(
    "model,marker",
    [("seedance2-0-pro-2", "图片1"), ("Seedance-2.0-pro", "@image1")],
)
def test_complete_prompt_converted_before_review_and_sha(tmp_path, model, marker):
    flow, _ = make_flow(tmp_path, model=model)
    run = reviewed(flow)
    prompt = (run.run_dir / "可灵MCP提交提示词.txt").read_text(encoding="utf-8")
    assert model in prompt and marker in prompt
    assert "ref2.png" in prompt and "动作参考图" in prompt
    for forbidden in ("<<<element_", "kling-v3", "可灵音频参数", "原生音频", "enable_audio", "keepOriginalSound"):
        assert forbidden not in prompt
    assert hashlib.sha256(prompt.encode()).hexdigest() == run.prompt_sha256
    flow._verify_saved_prompt(run, flow._read_metadata(run.run_dir))


def test_submit_only_returns_after_task_id_without_get(tmp_path, monkeypatch):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)

    result = flow.generate("KF1", run.prompt_sha256, True, submit_only=True)

    assert result.status is TaskStatus.VIDEO_PROCESSING
    assert result.video_task_id == "task_test"
    assert [call[0] for call in calls] == ["UPLOAD", "UPLOAD", "POST"]
    assert flow._read_metadata(run.run_dir)["stage"] == "video_processing"


@pytest.mark.parametrize("create_status", ["submitted", "processing", "succeed", "failed"])
def test_one_post_persist_id_then_query_and_no_resubmit(tmp_path, monkeypatch, create_status):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run, create_status=create_status)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    result = flow.generate("KF1", run.prompt_sha256, True)
    assert result.status is TaskStatus.FAILED
    assert [c[0] for c in calls] == ["UPLOAD", "UPLOAD", "POST", "GET"]
    payload = next(c[1] for c in calls if c[0] == "POST")
    assert set(payload) == {"model", "prompt", "duration", "aspect_ratio", "resolution", "images", "referenceVideos"}
    assert payload["duration"] == 8 and payload["aspect_ratio"] == "9:16"
    assert len(payload["images"]) == 5 and all(v.startswith("data:image/") for v in payload["images"])
    assert payload["prompt"] == (run.run_dir / "可灵MCP提交提示词.txt").read_text(encoding="utf-8")
    with pytest.raises(WorkflowError): flow.generate("KF1", run.prompt_sha256, True)
    flow.resume("KF1")
    assert len(calls) == 4
    assert "https://cdn.example.com" not in (run.run_dir / "workflow.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", ["create", "upload"])
def test_unknown_outcome_never_retries(tmp_path, monkeypatch, kind):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run, create_error=SeedanceUnknownOutcome() if kind == "create" else None,
                          upload_error=UploadUnknownOutcome() if kind == "upload" else None)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    with pytest.raises(WorkflowError): flow.generate("KF1", run.prompt_sha256, True)
    before = len(calls)
    with pytest.raises(WorkflowError): flow.generate("KF1", run.prompt_sha256, True)
    with pytest.raises(WorkflowError): flow.resume("KF1")
    assert len(calls) == before
    assert flow._read_metadata(run.run_dir)["stage"] == ("creation_unknown" if kind == "create" else "upload_unknown")


def test_explicit_manual_no_task_no_charge_resolution_reopens_creation_unknown_only(
    tmp_path, monkeypatch
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run, create_error=SeedanceUnknownOutcome())
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )
    with pytest.raises(WorkflowError):
        flow.generate("KF1", run.prompt_sha256, True)
    before = list(calls)

    recovered = flow.resolve_creation_unknown(
        "KF1",
        run.run_dir.name,
        confirmed_no_task_no_charge=True,
    )

    metadata = flow._read_metadata(run.run_dir)
    assert recovered.status is TaskStatus.WAITING_APPROVAL
    assert metadata["stage"] == "waiting_approval"
    assert metadata["creation_unknown_resolutions"][-1]["decision"] == (
        "confirmed_no_task_no_charge"
    )
    assert calls == before


def test_creation_unknown_resolution_accepts_sha_verified_restored_numbered_group(
    tmp_path
):
    flow, folder = make_flow(tmp_path)
    reference_files = {
        "主参考图": ["main.png"],
        "服装细节参考": ["ref3.png", "ref4.png"],
        "场景参考": ["ref1.png", "scene1.mp4"],
        "动作参考图": ["ref2.png"],
        "动作参考视频": ["motion.mp4"],
    }
    source_folder = folder / "1"
    source_folder.mkdir()
    rows = []
    for role, names in reference_files.items():
        for name in names:
            raw = (folder / name).read_bytes()
            (source_folder / name).write_bytes(raw)
            rows.append(
                {
                    "role": role,
                    "source_name": name,
                    "target_name": name,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    manifest = flow.paths.history / "KF1" / "group-0001.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps(
            {
                "sku": "KF1",
                "group_id": "group-0001",
                "source_folder": str(source_folder.resolve()),
                "reference_files": reference_files,
                "files": rows,
            }
        ),
        encoding="utf-8",
    )
    run = reviewed(flow, group=manifest)
    metadata = flow._read_metadata(run.run_dir)
    metadata["stage"] = "creation_unknown"
    flow._write_metadata(run.run_dir, metadata)
    flow.store.update(run.run_dir, status=TaskStatus.APPROVED)

    recovered = flow.resolve_creation_unknown(
        "KF1",
        run.run_dir.name,
        confirmed_no_task_no_charge=True,
    )

    assert recovered.status is TaskStatus.WAITING_APPROVAL
    assert flow._read_metadata(run.run_dir)["stage"] == "waiting_approval"


@pytest.mark.parametrize("confirmation", [False, None, 1, "yes"])
def test_creation_unknown_resolution_requires_exact_explicit_confirmation(
    tmp_path, confirmation
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["stage"] = "creation_unknown"
    flow._write_metadata(run.run_dir, metadata)
    flow.store.update(run.run_dir, status=TaskStatus.APPROVED)

    with pytest.raises(WorkflowError, match="未创建任务且未扣费"):
        flow.resolve_creation_unknown(
            "KF1",
            run.run_dir.name,
            confirmed_no_task_no_charge=confirmation,
        )

    assert flow.store.load(run.run_dir).status is TaskStatus.APPROVED
    assert flow._read_metadata(run.run_dir)["stage"] == "creation_unknown"


@pytest.mark.parametrize("unsafe_state", ["upload_unknown", "waiting_approval"])
def test_creation_unknown_resolution_refuses_other_stages(tmp_path, unsafe_state):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["stage"] = unsafe_state
    flow._write_metadata(run.run_dir, metadata)
    flow.store.update(run.run_dir, status=TaskStatus.APPROVED)

    with pytest.raises(WorkflowError, match="仅可恢复创建结果未知"):
        flow.resolve_creation_unknown(
            "KF1",
            run.run_dir.name,
            confirmed_no_task_no_charge=True,
        )


@pytest.mark.parametrize(
    "identity_field",
    [
        "video_task_id",
        "video_external_id",
        "element_task_id",
        "element_external_id",
        "external_provider",
    ],
)
def test_creation_unknown_resolution_refuses_any_persisted_remote_identity(
    tmp_path, identity_field
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["stage"] = "creation_unknown"
    if identity_field == "external_provider":
        metadata[identity_field] = "api"
    flow._write_metadata(run.run_dir, metadata)
    changes = {"status": TaskStatus.APPROVED}
    if identity_field != "external_provider":
        changes[identity_field] = "task_already_exists"
    flow.store.update(run.run_dir, **changes)

    with pytest.raises(ProviderContractError):
        flow.resolve_creation_unknown(
            "KF1",
            run.run_dir.name,
            confirmed_no_task_no_charge=True,
        )


def test_creation_unknown_resolution_validates_sku_before_lock_creation(tmp_path):
    flow, _ = make_flow(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    unsafe_sku = str(outside.resolve())

    with pytest.raises(WorkflowError, match="款号必须是有效"):
        flow.resolve_creation_unknown(
            unsafe_sku,
            "v001",
            confirmed_no_task_no_charge=True,
        )

    assert not (outside / ".seedance-submit.lock").exists()


def test_creation_unknown_resolution_rejects_v000_before_lock(tmp_path, monkeypatch):
    flow, _ = make_flow(tmp_path)
    monkeypatch.setattr(
        flow,
        "_submission_lock_path",
        lambda _sku: pytest.fail("invalid version must be rejected before locking"),
    )

    with pytest.raises(WorkflowError, match="指定任务版本无效"):
        flow.resolve_creation_unknown(
            "KF1",
            "v000",
            confirmed_no_task_no_charge=True,
        )


@pytest.mark.parametrize("failure_point", ["task_record", "metadata"])
def test_creation_unknown_resolution_write_failures_remain_frozen_and_recoverable(
    tmp_path, monkeypatch, failure_point
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["stage"] = "creation_unknown"
    flow._write_metadata(run.run_dir, metadata)
    flow.store.update(run.run_dir, status=TaskStatus.APPROVED)
    original_update = flow._update_run
    original_write = flow._write_metadata

    if failure_point == "task_record":
        monkeypatch.setattr(
            flow,
            "_update_run",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                WorkflowError("synthetic task write failure")
            ),
        )
    else:
        def fail_waiting_metadata(path, value, **kwargs):
            if value.get("stage") == "waiting_approval":
                raise WorkflowError("synthetic metadata write failure")
            return original_write(path, value, **kwargs)

        monkeypatch.setattr(flow, "_write_metadata", fail_waiting_metadata)

    with pytest.raises(WorkflowError, match="synthetic"):
        flow.resolve_creation_unknown(
            "KF1",
            run.run_dir.name,
            confirmed_no_task_no_charge=True,
        )

    assert flow._read_metadata(run.run_dir)["stage"] == "creation_unknown"
    expected_status = (
        TaskStatus.APPROVED
        if failure_point == "task_record"
        else TaskStatus.WAITING_APPROVAL
    )
    assert flow.store.load(run.run_dir).status is expected_status

    monkeypatch.setattr(flow, "_update_run", original_update)
    monkeypatch.setattr(flow, "_write_metadata", original_write)
    recovered = flow.resolve_creation_unknown(
        "KF1",
        run.run_dir.name,
        confirmed_no_task_no_charge=True,
    )
    assert recovered.status is TaskStatus.WAITING_APPROVAL
    assert flow._read_metadata(run.run_dir)["stage"] == "waiting_approval"


def test_unknown_same_group_blocks_a_new_waiting_version_before_remote_calls(
    tmp_path, monkeypatch
):
    flow, _ = make_flow(tmp_path)
    first = reviewed(flow)
    first_metadata = flow._read_metadata(first.run_dir)
    first_metadata["stage"] = "creation_unknown"
    flow._write_metadata(first.run_dir, first_metadata)
    flow.store.update(first.run_dir, status=TaskStatus.APPROVED)

    second = reviewed(flow)
    calls = attach_remote(flow, second)
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )

    with pytest.raises(WorkflowError, match="同一参考组|未知"):
        flow.generate("KF1", second.prompt_sha256, True, submit_only=True)

    assert calls == []
    assert flow.store.load(second.run_dir).status is TaskStatus.WAITING_APPROVAL


@pytest.mark.parametrize("provider_value", ["aimaxhug", None])
def test_any_unknown_group_freezes_all_new_posts_for_the_sku(
    tmp_path, monkeypatch, provider_value
):
    flow, _ = make_flow(tmp_path)
    current = reviewed(flow)
    unknown = flow.store.create_run("KF1")
    flow.store.update(unknown.run_dir, status=TaskStatus.APPROVED)
    unknown_metadata = {
        "sku": "KF1",
        "stage": "creation_unknown",
        "generation_model": flow.provider_config.model,
        "reference_group_id": "group-9999",
    }
    if provider_value is not None:
        unknown_metadata["generation_provider"] = provider_value
    (unknown.run_dir / "workflow.json").write_text(
        json.dumps(unknown_metadata), encoding="utf-8"
    )
    calls = attach_remote(flow, current)
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )

    with pytest.raises(WorkflowError, match="未知.*款号|款号.*未知"):
        flow.generate(
            "KF1",
            current.prompt_sha256,
            True,
            version=current.run_dir.name,
            submit_only=True,
        )

    assert calls == []


@pytest.mark.parametrize("invalid_kind", ["model", "external"])
def test_predecessor_requires_native_seedance_provenance_and_saved_model(
    tmp_path, invalid_kind
):
    flow, _ = make_flow(tmp_path)
    current = reviewed(flow)
    current_metadata = flow._read_metadata(current.run_dir)
    current_metadata["reference_group_id"] = "group-0002"
    flow._write_metadata(current.run_dir, current_metadata)
    for index in (1, 2):
        source = flow.paths.materials / "KF1" / f"KF1 {index}"
        source.mkdir()
        (flow.paths.history / "KF1" / f"group-{index:04d}.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "group_id": f"group-{index:04d}",
                    "source_folder": str(source.resolve()),
                }
            ),
            encoding="utf-8",
        )
    predecessor = flow.store.create_run("KF1")
    flow.store.update(
        predecessor.run_dir,
        status=TaskStatus.FAILED,
        video_task_id="task_predecessor",
        video_external_id="external_predecessor" if invalid_kind == "external" else None,
    )
    predecessor_metadata = {
        "sku": "KF1",
        "stage": "failed",
        "generation_provider": "aimaxhug",
        "generation_model": (
            "invalid-model" if invalid_kind == "model" else flow.provider_config.model
        ),
        "reference_group_id": "group-0001",
    }
    if invalid_kind == "external":
        predecessor_metadata["external_provider"] = "api"
    (predecessor.run_dir / "workflow.json").write_text(
        json.dumps(predecessor_metadata), encoding="utf-8"
    )

    with pytest.raises(WorkflowError, match="前序参考组.*Seedance|模型|来源"):
        flow._assert_submission_guard(
            current,
            current_metadata,
            batch_group_id="group-0002",
            predecessor_group_ids=("group-0001",),
        )


def test_declared_predecessor_without_persisted_task_id_blocks_before_remote_calls(
    tmp_path, monkeypatch
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run)
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )

    with pytest.raises(WorkflowError, match="前序参考组"):
        flow.generate(
            "KF1",
            run.prompt_sha256,
            True,
            submit_only=True,
            batch_group_id="flat-layout",
            predecessor_group_ids=("group-0001",),
        )

    assert calls == []
    assert flow.store.load(run.run_dir).status is TaskStatus.WAITING_APPROVAL


def test_numbered_group_cannot_bypass_order_guard_through_single_generate(
    tmp_path, monkeypatch
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["reference_group_id"] = "group-0002"
    flow._write_metadata(run.run_dir, metadata)
    for index in (1, 2):
        source = flow.paths.materials / "KF1" / f"KF1 {index}"
        source.mkdir()
        manifest = flow.paths.history / "KF1" / f"group-{index:04d}.json"
        manifest.write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "group_id": f"group-{index:04d}",
                    "source_folder": str(source.resolve()),
                }
            ),
            encoding="utf-8",
        )
    calls = attach_remote(flow, run)
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )

    with pytest.raises(WorkflowError, match="batch-generate|批量"):
        flow.generate("KF1", run.prompt_sha256, True, submit_only=True)

    assert calls == []


def test_numbered_group_rejects_an_incomplete_predecessor_context(
    tmp_path, monkeypatch
):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    metadata = flow._read_metadata(run.run_dir)
    metadata["reference_group_id"] = "group-0002"
    flow._write_metadata(run.run_dir, metadata)
    for index in (1, 2):
        source = flow.paths.materials / "KF1" / f"KF1 {index}"
        source.mkdir()
        manifest = flow.paths.history / "KF1" / f"group-{index:04d}.json"
        manifest.write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "group_id": f"group-{index:04d}",
                    "source_folder": str(source.resolve()),
                }
            ),
            encoding="utf-8",
        )
    calls = attach_remote(flow, run)
    monkeypatch.setattr(
        "kling_workflow.seedance_workflow.require_generation_contract", lambda: None
    )

    with pytest.raises(WorkflowError, match="前序参考组|参考组顺序"):
        flow.generate(
            "KF1",
            run.prompt_sha256,
            True,
            submit_only=True,
            batch_group_id="group-0002",
            predecessor_group_ids=(),
        )

    assert calls == []


@pytest.mark.parametrize("change", ["model", "sha", "sol", "action_image", "scene_image", "video", "manifest"])
def test_preflight_blocks_mutation_before_upload(tmp_path, monkeypatch, change):
    flow, folder = make_flow(tmp_path)
    run = reviewed(flow, sol=change != "sol")
    calls = attach_remote(flow, run)
    digest = run.prompt_sha256
    if change == "model": flow.provider_config = ProviderConfig(model="seedance-fast-2")
    if change == "sha": digest = "0" * 64
    if change in {"action_image", "scene_image"}:
        Image.new("RGB", (360, 640), "white").save(folder / ("ref2.png" if change == "action_image" else "ref1.png"))
    if change == "video": (folder / "motion.mp4").write_bytes(b"changed")
    if change == "manifest":
        meta = flow._read_metadata(run.run_dir)
        meta["seedance_media"]["images"].reverse()
        flow._write_metadata(run.run_dir, meta)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    with pytest.raises(WorkflowError): flow.generate("KF1", digest, True)
    assert calls == []


@pytest.mark.parametrize("duration", [3, 16])
def test_unrepresentable_floor_stops_during_offline_preparation(tmp_path, duration):
    flow, _ = make_flow(tmp_path, duration=duration)
    flow.credential_store = SimpleNamespace(
        read=lambda: pytest.fail("offline duration gate must not read credentials")
    )

    with pytest.raises(WorkflowError, match="4–15 秒整数"):
        flow.prepare("KF1")


def test_fractional_shots_are_allowed_when_exact_total_is_valid(tmp_path, monkeypatch):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow, durations=(3.5, 4.5))
    calls = attach_remote(flow, run)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    flow.generate("KF1", run.prompt_sha256, True)
    assert next(c[1] for c in calls if c[0] == "POST")["duration"] == 8


def test_completed_remains_separately_gated_after_id_persistence(tmp_path, monkeypatch):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run, create_status="succeed", query_status="succeed")
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    with pytest.raises(ProviderContractError): flow.generate("KF1", run.prompt_sha256, True)
    assert flow.store.load(run.run_dir).video_task_id == "task_test"
    assert calls[-1][0] == "GET"
    assert flow._read_metadata(run.run_dir)["stage"] == "seedance_result_contract_pending"


def test_conversion_preserves_ordinary_garment_design_words(tmp_path):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow, body="保留现有设计元素，模特平稳展示服装。")
    prompt = (run.run_dir / "可灵MCP提交提示词.txt").read_text(encoding="utf-8")
    assert "保留现有设计元素" in prompt
    assert "服装以参考图片为准" in prompt
    assert "服装以元素为准" not in prompt


@pytest.mark.parametrize("resolution", ["480p", "1080p"])
def test_programmatic_config_requires_selected_720p(tmp_path, resolution):
    flow, _ = make_flow(tmp_path)
    flow.provider_config = ProviderConfig(resolution=resolution)
    with pytest.raises(WorkflowError): flow.prepare("KF1")


def test_absent_production_key_does_not_mark_upload_unknown(tmp_path, monkeypatch):
    from kling_workflow.credentials import CredentialError
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    def absent(): raise CredentialError("synthetic missing key")
    flow.credential_store = SimpleNamespace(read=absent)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    with pytest.raises(WorkflowError, match="凭据"):
        flow.generate("KF1", run.prompt_sha256, True)
    assert flow._read_metadata(run.run_dir)["stage"] == "waiting_approval"
    assert flow.store.load(run.run_dir).status is TaskStatus.WAITING_APPROVAL
    assert flow.client is None and flow.uploader is None


@pytest.mark.parametrize("group_index", [1, 2])
def test_numbered_group_images_videos_and_review_are_isolated(tmp_path, monkeypatch, group_index):
    flow, folder = make_flow(tmp_path)
    # Each imported group has its own main/detail/scene/action image and videos.
    all_roles = {role: [] for role in ("主参考图", "服装细节参考", "场景参考", "动作参考图", "动作参考视频")}
    groups = []
    original = {"主参考图": ["main.png"], "服装细节参考": ["ref3.png", "ref4.png"],
                "场景参考": ["ref1.png", "scene1.mp4"], "动作参考图": ["ref2.png"], "动作参考视频": ["motion.mp4"]}
    for index in (1, 2):
        selected = {}
        for role, names in original.items():
            selected[role] = []
            for name in names:
                target = name if index == 1 else "second-" + name
                if index == 2: (folder / target).write_bytes((folder / name).read_bytes())
                selected[role].append(target)
                all_roles[role].append(target)
        source_folder = folder / f"KF1 {index}"
        source_folder.mkdir()
        group_path = flow.paths.history / "KF1" / f"group-{index:04d}.json"
        group_path.parent.mkdir(parents=True, exist_ok=True)
        group_path.write_text(json.dumps({"sku": "KF1", "group_id": f"group-{index:04d}",
            "source_folder": str(source_folder.resolve()),
            "reference_files": selected, "files": [{"target_name": name,
              "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest()}
              for names in selected.values() for name in names]}), encoding="utf-8")
        groups.append(group_path)
    (folder / "需求.txt").write_text("\n".join(f"{r}：{'、'.join(n)}" for r, n in all_roles.items()), encoding="utf-8")
    predecessors = () if group_index == 1 else ("group-0001",)
    run = reviewed(flow, group=groups[group_index - 1])
    media = flow._read_metadata(run.run_dir)["seedance_media"]
    names = {Path(row["source"]).name for rows in media.values() for row in rows}
    expected = {name if group_index == 1 else "second-" + name for rows in original.values() for name in rows}
    assert names == expected and len(media["images"]) == 5
    assert any(row["role"] == "动作参考图" for row in media["images"])
    flow.preflight_generate(
        "KF1",
        run.prompt_sha256,
        version=run.run_dir.name,
        batch_group_id=f"group-{group_index:04d}",
        predecessor_group_ids=predecessors,
    )
    if group_index == 2:
        prior = flow.store.create_run("KF1")
        flow.store.update(
            prior.run_dir,
            status=TaskStatus.FAILED,
            video_task_id="task_group_0001",
        )
        (prior.run_dir / "workflow.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "stage": "failed",
                    "generation_provider": "aimaxhug",
                    "generation_model": flow.provider_config.model,
                    "reference_group_id": "group-0001",
                }
            ),
            encoding="utf-8",
        )
    calls = attach_remote(flow, run)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    flow.generate(
        "KF1",
        run.prompt_sha256,
        True,
        version=run.run_dir.name,
        batch_group_id=f"group-{group_index:04d}",
        predecessor_group_ids=predecessors,
    )
    payload = next(c[1] for c in calls if c[0] == "POST")
    assert len(payload["images"]) == 5 and len(payload["referenceVideos"]) == 2
    if group_index == 1: assert "second-" not in payload["prompt"]
    assert ("second-ref2.png" if group_index == 2 else "ref2.png") in payload["prompt"]


@pytest.mark.parametrize("point", ["before_id", "after_id"])
def test_persistence_failure_never_reposts_and_saved_id_can_resume(tmp_path, monkeypatch, point):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    update, write = flow._update_run, flow._write_metadata
    def fail_update(path, **kw):
        if kw.get("video_task_id"): raise WorkflowError("synthetic persistence failure")
        return update(path, **kw)
    def fail_metadata(path, meta, **kw):
        if meta.get("stage") == "video_processing": raise WorkflowError("synthetic persistence failure")
        return write(path, meta, **kw)
    monkeypatch.setattr(flow, "_update_run" if point == "before_id" else "_write_metadata",
                        fail_update if point == "before_id" else fail_metadata)
    with pytest.raises(WorkflowError): flow.generate("KF1", run.prompt_sha256, True)
    assert calls[-1][0] == "POST"
    monkeypatch.setattr(flow, "_update_run", update)
    monkeypatch.setattr(flow, "_write_metadata", write)
    if point == "before_id":
        with pytest.raises(WorkflowError): flow.resume("KF1")
    else:
        assert flow.resume("KF1").status is TaskStatus.FAILED
        assert calls[-1][0] == "GET"
    assert len([c for c in calls if c[0] == "POST"]) == 1


def test_owned_resources_share_key_provider_and_close_on_completed_gate(tmp_path, monkeypatch):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    closed, providers = [], []
    flow.credential_store = SimpleNamespace(read=lambda: "synthetic-only")
    class Client:
        def __init__(self, *, model, api_key_provider):
            self.model = model
            providers.append(api_key_provider)
        def create_video(self, payload): return RemoteTask("task_test", "succeed")
        def query_video(self, *, task_id): return RemoteVideo(task_id, "succeed")
        def close(self): closed.append("client")
    class Uploader:
        def __init__(self, *, api_key_provider): providers.append(api_key_provider)
        def upload_file(self, path, *, allowed_root, expected_sha256):
            return UploadResult("https://cdn.example.com/test.mp4", expected_sha256, path.name, "video/mp4", 10)
        def close(self): closed.append("uploader")
    monkeypatch.setattr("kling_workflow.seedance_client.SeedanceClient", Client)
    monkeypatch.setattr("kling_workflow.seedance_upload.SeedanceUploader", Uploader)
    monkeypatch.setattr("kling_workflow.seedance_workflow.require_generation_contract", lambda: None)
    with pytest.raises(ProviderContractError): flow.generate("KF1", run.prompt_sha256, True)
    assert providers[0] is providers[1]
    assert closed == ["uploader", "client"]
    assert flow.client is None and flow.uploader is None
