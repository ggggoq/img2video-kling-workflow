from __future__ import annotations

import json
import hashlib
import os
import stat
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import httpx
import numpy as np
from PIL import Image

from kling_workflow.assets import PreparedAssets
from kling_workflow.client import DownloadTargetExists, KlingClient, NetworkUnknownOutcome, RemoteElement, RemoteTask, RemoteVideo
from kling_workflow.models import ProjectPaths, RunRecord, ShotPlan, TaskStatus
from kling_workflow.processing_log import ProcessingLog
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX, OBJECT_CONTINUITY_SUFFIX
from kling_workflow.task_store import TaskStore
from kling_workflow.video_analysis import SEMANTIC_FIELDS, AnalysisManifest, VideoMetadata
from kling_workflow.validation import validate_video
from kling_workflow.workflow import ApprovalError, Workflow, WorkflowError


class SimulatedCrash(BaseException):
    pass


class FakeClock:
    def __init__(self):
        self.seconds = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.seconds

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.seconds += seconds

    def now(self) -> datetime:
        return datetime(2026, 10, 23, tzinfo=timezone.utc) + timedelta(
            seconds=int(self.seconds)
        )

    def now_iso(self) -> str:
        return self.now().isoformat()


class FakeIds:
    def __init__(self):
        self.counter = 0

    def new(self, kind: str, sku: str) -> str:
        self.counter += 1
        return f"{kind}-{sku}-00000000-0000-4000-8000-{self.counter:012d}"


class CredentialProbe:
    def __init__(self):
        self.read_count = 0

    def read(self):
        self.read_count += 1
        return "fake-api-key"


class FakeValidator:
    def __init__(self):
        self.paths: list[Path] = []

    def __call__(self, path: Path, *, expected_aspect_ratio: float = 9 / 16):
        self.paths.append(Path(path))
        return {
            "ok": True,
            "errors": [],
            "duration_seconds": 8.0,
            "aspect_ratio": f"{expected_aspect_ratio:.8f}:1",
            "width": 900,
            "height": 1600,
            "watermark_verification": "verified_no_watermark",
        }


class FakeClient:
    def __init__(self, store: TaskStore):
        self.store = store
        self.run_dir: Path | None = None
        self.create_element_calls: list[tuple[PreparedAssets, str, str]] = []
        self.create_video_calls: list[dict[str, object]] = []
        self.query_element_calls: list[tuple[str | None, str | None]] = []
        self.query_video_calls: list[tuple[str | None, str | None]] = []
        self.query_video_external_calls: list[str] = []
        self.download_calls: list[tuple[str, Path, Path]] = []
        self.element_response: RemoteTask = RemoteTask("element-task", "submitted")
        self.element_query_response: RemoteElement = RemoteElement(
            "element-task", "succeed", element_id=42
        )
        self.video_response: RemoteTask = RemoteTask("video-task", "submitted")
        self.video_query_response: RemoteVideo = RemoteVideo(
            "video-task",
            "succeed",
            video_id="video-result",
            download_url="https://media.invalid/signed.mp4?token=private",
            watermark_enabled=False,
        )
        self.on_create_element = None
        self.on_create_video = None
        self.on_query_video = None
        self.on_download = None
        self.download_payload = b"verified fake mp4 bytes"

    def attach_run(self, run_dir: Path) -> None:
        self.run_dir = run_dir

    def _current_run(self) -> RunRecord:
        assert self.run_dir is not None
        return self.store.load(self.run_dir)

    def create_element(self, prepared: PreparedAssets, sku: str, external_task_id: str):
        self.create_element_calls.append((prepared, sku, external_task_id))
        run = self._current_run()
        assert run.status is TaskStatus.ELEMENT_SUBMITTING
        assert run.element_external_id == external_task_id
        if self.on_create_element:
            return self.on_create_element(prepared, sku, external_task_id)
        return self.element_response

    def query_element(self, task_id: str | None = None, external_task_id: str | None = None):
        self.query_element_calls.append((task_id, external_task_id))
        result = self.element_query_response
        return replace(result, external_task_id=external_task_id) if external_task_id and not result.external_task_id else result

    def create_video(self, payload):
        self.create_video_calls.append(dict(payload))
        run = self._current_run()
        assert run.status is TaskStatus.VIDEO_SUBMITTING
        assert run.video_external_id == payload["external_task_id"]
        if self.on_create_video:
            return self.on_create_video(payload)
        return self.video_response

    def query_video(self, task_id: str | None = None, external_task_id: str | None = None):
        self.query_video_calls.append((task_id, external_task_id))
        if self.on_query_video:
            result = self.on_query_video(task_id, external_task_id)
        else:
            result = self.video_query_response
        return replace(result, external_task_id=external_task_id) if external_task_id and not result.external_task_id else result

    def query_video_by_external_id(self, external_task_id: str):
        self.query_video_external_calls.append(external_task_id)
        return self.query_video(external_task_id=external_task_id)

    def download(self, url: str, destination: str | Path, *, allowed_root: str | Path):
        target = Path(destination)
        root = Path(allowed_root)
        self.download_calls.append((url, target, root))
        if self.on_download:
            return self.on_download(url, target, root)
        with target.open("xb") as stream:
            stream.write(self.download_payload)
        return target


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "01效果参考视频").mkdir(parents=True)
    sku_dir = root / "02款号参考图" / "KF1"
    sku_dir.mkdir(parents=True)
    Image.new("RGB", (600, 900), (30, 60, 90)).save(sku_dir / "01正面.jpg")
    Image.new("RGB", (600, 900), (90, 60, 30)).save(sku_dir / "02侧面.jpg")
    (sku_dir / "reference.mp4").write_bytes(b"offline video fixture")
    (root / "01效果参考视频" / "reference.mp4").write_bytes(b"offline video fixture")
    paths = ProjectPaths(root)
    store = TaskStore(paths)
    clock = FakeClock()
    creds = CredentialProbe()
    client = FakeClient(store)
    validator = FakeValidator()

    def analyzer(video_paths, run_dir):
        rows = [
            VideoMetadata(
                path=Path(video_path),
                status="success",
                sha256=hashlib.sha256(Path(video_path).read_bytes()).hexdigest(),
                backend_name="offline-fixture",
                frame_count=2,
                fps=0.2,
                width=600,
                height=900,
                duration_seconds=10.0,
                sample_timestamps=[0.0, 5.0],
                contact_sheet=Path(run_dir) / "contact-01.png",
            )
            for video_path in video_paths
        ]
        return AnalysisManifest(rows)

    workflow = Workflow(
        paths,
        store=store,
        credential_store=creds,
        client=client,
        clock=clock,
        ids=FakeIds(),
        validator=validator,
        video_analyzer=analyzer,
        poll_interval_seconds=10,
        poll_timeout_seconds=1800,
    )
    return SimpleNamespace(
        root=root,
        paths=paths,
        store=store,
        clock=clock,
        creds=creds,
        client=client,
        validator=validator,
        workflow=workflow,
    )


PAID_REQUEST_CRASHES = [
    ("record_approved", 0, 0),
    ("metadata_approved", 0, 0),
    ("record_element_submitting", 0, 0),
    ("metadata_element_submitting", 0, 0),
    ("element_post_accepted", 1, 0),
    ("before_element_task", 1, 0),
    ("record_element_task", 1, 0),
    ("metadata_element_processing", 1, 0),
    ("metadata_element_ready", 1, 0),
    ("record_video_submitting", 1, 0),
    ("metadata_video_submitting", 1, 0),
    ("video_post_accepted", 1, 1),
    ("before_video_task", 1, 1),
    ("record_video_task", 1, 1),
    ("metadata_video_processing", 1, 1),
    ("metadata_download_planned", 1, 1),
    ("download_published", 1, 1),
    ("report_published", 1, 1),
    ("metadata_complete", 1, 1),
]


def _stamp_release_gates(workflow, run_dir, sku, version, digest, prompt_sha):
    """Write the two release-gate records the pipeline requires before approval."""
    audio_gate = {
        "schema_version": 1,
        "gate": "audio_silence",
        "sku": sku,
        "version": version,
        "video_file": f"{version}.mp4",
        "file_sha256": digest,
        "checked_at": "2026-10-29T00:00:00+00:00",
        "decision": "pass",
        "audio_status": "present",
        "audio_silent": False,
    }
    review = {
        "schema_version": 1,
        "review_kind": "post_generation_visual",
        "sku": sku,
        "version": version,
        "decision": "pass",
        "file_sha256": digest,
        "prompt_sha256": prompt_sha,
        "reviewed_at": "2026-10-29T00:00:00+00:00",
    }
    for name, payload in (("audio_gate.json", audio_gate), ("ai_review.json", review)):
        workflow._write_exclusive(
            Path(run_dir) / name,
            (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
        )


def valid_shots(duration: int = 10):
    return [
        ShotPlan(
            1,
            duration,
            f"<<<element_1>>> 模特正面展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
        )
    ]


def test_version_targeted_waiting_run_does_not_require_single_sku_waiting_run(tmp_path):
    root = tmp_path / "project"
    (root / "01_素材库" / "KF1").mkdir(parents=True)
    paths = ProjectPaths(root)
    store = TaskStore(paths)
    workflow = Workflow(paths, store=store)
    first = store.create_run("KF1")
    second = store.create_run("KF1")
    store.update(first.run_dir, status=TaskStatus.WAITING_APPROVAL, prompt_sha256="1" * 64)
    store.update(second.run_dir, status=TaskStatus.WAITING_APPROVAL, prompt_sha256="2" * 64)

    selected = workflow._find_waiting_run("KF1", version=second.run_dir.name)

    assert selected == second.run_dir


def reviewed_gemini_analysis(run_dir, extra=None):
    source = json.loads((Path(run_dir) / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    manifest = source["video_manifest"]
    for row in manifest["videos"]:
        row["semantic_review"] = {field: "未知" for field in SEMANTIC_FIELDS}
    result = {"video_manifest": manifest}
    if extra:
        result.update(extra)
    return result


def seed_pending_semantic_cache(project, source):
    from kling_workflow.video_analysis import ANALYSIS_VERSION, DECODE_CONFIG

    sheet = source.parent / f"{source.stem}-cache-contact.png"
    Image.new("RGB", (2, 2), (1, 2, 3)).save(sheet, format="PNG")
    stat_result = source.stat()
    project.workflow.video_cache.store(
        {
            "path": str(source),
            "absolute_path": str(source.resolve()),
            "status": "success",
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "backend_name": "offline",
            "frame_count": 4,
            "fps": 1.0,
            "width": 48,
            "height": 32,
            "duration_seconds": 10.0,
            "sample_timestamps": [0.0, 1.0],
            "scene_boundaries": [],
            "contact_sheet": str(sheet),
            "file_size_bytes": stat_result.st_size,
            "mtime_ns": stat_result.st_mtime_ns,
            "aspect_ratio": 1.5,
            "decode_status": "complete",
            "key_frames": [0.0],
            "action_timeline": [{"timestamp_seconds": 0, "action": "待人工语义分析"}],
            "shot_table": [{"start": 0.0, "end": 10.0}],
            "camera_angle": "待人工语义分析",
            "person_orientation": "待人工语义分析",
            "transitions": "待人工语义分析",
            "final_conclusion": "待人工语义分析",
            "semantic_analysis_status": "semantic_pending",
            "semantic_review": {},
        },
        ANALYSIS_VERSION,
        DECODE_CONFIG,
    )


def valid_video_semantic_review():
    return {
        "动作时间轴": "0.00 秒正面站立，1.00 秒向右转身。",
        "身体朝向": "正面转向侧面",
        "转身方向与角度": "向右约 90 度",
        "左右手动作": "左手自然下垂，右手轻触衣摆",
        "手提物状态与换手": "全程未持物",
        "步伐": "原地站立，无迈步",
        "头部与视线": "转身时视线跟随朝向右侧",
        "摆臂": "双臂自然小幅摆动",
        "衣服整理": "转身前轻整左侧衣摆",
        "插兜": "未出现插兜动作",
        "机位高度": "平视机位",
        "景别": "全身景别",
        "构图": "人物居中且头顶留白",
        "运镜": "固定机位，无推拉摇移",
        "镜头连续性与真实切镜": "单一连续镜头，无真实切镜",
        "未知与冲突": "未发现未知或冲突",
    }


def prepare_waiting(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    project.workflow.save_prompt(
        run_dir,
        {"动作顺序": "正面站立后缓慢转向侧面", "机位": {"景别": "全身"}},
        valid_shots(),
    )
    project.workflow.record_role_step(
        sku="KF1", version=run_dir.name, model="Sol", role="review",
        reason="独立审核已确认当前版本", result="approved", evidence="当前提示词 SHA",
    )
    return run_dir


def test_generate_requires_persisted_sol_review_bound_to_current_prompt(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    project.workflow.save_prompt(
        run_dir, {"动作顺序": "正面站立"}, valid_shots()
    )
    run = project.store.load(run_dir)

    with pytest.raises(ApprovalError, match="Sol 最终审核记录"):
        project.workflow.generate("KF1", run.prompt_sha256, paid_confirmation=True)

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []


def test_persisted_sol_review_survives_rebuilt_workflow_and_cannot_repeat(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    project.workflow.save_prompt(run_dir, {"动作顺序": "正面站立"}, valid_shots())
    run = project.store.load(run_dir)
    project.workflow.record_role_step(
        sku="KF1", version=run_dir.name, model="Sol", role="review",
        reason="复核当前已保存提示词", result="approved", evidence="当前 SHA",
    )

    rebuilt = Workflow(project.paths, store=project.store, credential_store=project.creds,
                       client=project.client, clock=project.clock, ids=FakeIds(),
                       validator=project.workflow.validator)
    with pytest.raises(WorkflowError, match="只允许一次"):
        rebuilt.record_role_step(
            sku="KF1", version=run_dir.name, model="Sol", role="review",
            reason="再次审核", result="approved", evidence="当前 SHA",
        )
    assert project.store.load(run_dir).prompt_sha256 == run.prompt_sha256


def test_legacy_prepare_never_scans_shared_reference_folder(project):
    (project.root / "02款号参考图" / "KF1" / "reference.mp4").unlink()
    with pytest.raises(WorkflowError, match="当前款号目录.*动作参考视频|显式绑定"):
        project.workflow.prepare("KF1")


def test_reference_duration_uses_only_selected_action_video_and_rejects_conflicts():
    action_and_scene = {
        "video_manifest": {"videos": [
            {"role": "action_reference", "duration_seconds": 4.0},
            {"role": "scene_reference", "duration_seconds": 12.0},
        ]}
    }
    assert Workflow._reference_duration(action_and_scene) == 4.0

    conflicting_actions = {
        "video_manifest": {"videos": [
            {"role": "action_reference", "duration_seconds": 4.0},
            {"role": "action_reference", "duration_seconds": 5.0},
        ]}
    }
    with pytest.raises(WorkflowError, match="动作参考视频时长冲突.*待处理"):
        Workflow._reference_duration(conflicting_actions)


def test_reference_duration_override_cannot_round_action_evidence_to_integer():
    metadata = {
        "video_manifest": {
            "videos": [{"role": "action_reference", "duration_seconds": 14.968333333333334}]
        },
        "reference_duration_override": {
            "source_seconds": 14.968333333333334,
            "target_seconds": 15,
            "user_authorized": True,
        },
    }
    with pytest.raises(WorkflowError, match="不得改变动作参考的真实时长"):
        Workflow._reference_duration(metadata)

    metadata["reference_duration_override"]["target_seconds"] = 14.968333333333334
    assert Workflow._reference_duration(metadata) == 14.968333333333334

    metadata["reference_duration_override"]["user_authorized"] = False
    with pytest.raises(WorkflowError, match="时长例外必须有当前用户授权"):
        Workflow._reference_duration(metadata)


def test_validator_without_explicit_watermark_verification_is_not_success(project, tmp_path):
    path = tmp_path / "candidate.mp4"
    path.write_bytes(b"candidate")
    project.workflow.validator = lambda _path: {
        "ok": True, "errors": [], "width": 600, "height": 900,
    }

    with pytest.raises(WorkflowError, match="水印验证状态.*人工复核待处理"):
        project.workflow._validate_video(path)


@pytest.mark.parametrize("boundary,element_posts,video_posts", PAID_REQUEST_CRASHES)
def test_all_paid_request_crash_windows_resume_without_a_second_post(
    project, monkeypatch, boundary, element_posts, video_posts
):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    hit = {"value": False}

    def checkpoint(name):
        if name == boundary and not hit["value"]:
            hit["value"] = True
            raise SimulatedCrash()

    original_update = project.store.update

    def update(path, **changes):
        if changes.get("element_task_id"):
            checkpoint("before_element_task")
        if changes.get("video_task_id"):
            checkpoint("before_video_task")
        result = original_update(path, **changes)
        status = changes.get("status")
        for expected, name in (
            (TaskStatus.APPROVED, "record_approved"),
            (TaskStatus.ELEMENT_SUBMITTING, "record_element_submitting"),
            (TaskStatus.VIDEO_SUBMITTING, "record_video_submitting"),
        ):
            if status is expected:
                checkpoint(name)
        if changes.get("element_task_id"):
            checkpoint("record_element_task")
        if changes.get("video_task_id"):
            checkpoint("record_video_task")
        return result

    original_metadata = project.workflow._write_metadata

    def metadata(path, value, **kwargs):
        original_metadata(path, value, **kwargs)
        checkpoint("metadata_" + str(value.get("stage", "")))

    original_exclusive = project.workflow._write_exclusive

    def exclusive(path, payload):
        original_exclusive(path, payload)
        if Path(path).name == "视频校验.json":
            checkpoint("report_published")

    def element_post(_prepared, _sku, external_id):
        checkpoint("element_post_accepted")
        return RemoteTask("element-task", "submitted", external_task_id=external_id)

    def video_post(payload):
        checkpoint("video_post_accepted")
        return RemoteTask(
            "video-task", "submitted", external_task_id=payload["external_task_id"]
        )

    def download(url, target, root):
        with Path(target).open("xb") as stream:
            stream.write(project.client.download_payload)
        checkpoint("download_published")
        return Path(target)

    monkeypatch.setattr(project.store, "update", update)
    monkeypatch.setattr(project.workflow, "_write_metadata", metadata)
    monkeypatch.setattr(project.workflow, "_write_exclusive", exclusive)
    project.client.on_create_element = element_post
    project.client.on_create_video = video_post
    project.client.on_download = download

    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert hit["value"]
    assert (len(project.client.create_element_calls), len(project.client.create_video_calls)) == (
        element_posts,
        video_posts,
    )
    monkeypatch.undo()
    project.client.on_create_element = None
    project.client.on_create_video = None
    project.client.on_download = None

    fresh = Workflow(
        project.paths,
        store=project.store,
        credential_store=project.creds,
        client=project.client,
        clock=project.clock,
        ids=FakeIds(),
        validator=project.validator,
        video_analyzer=project.workflow.video_analyzer,
    )
    with pytest.raises(ApprovalError):
        fresh.generate("KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True)
    for _ in range(2):
        try:
            fresh.resume("KF1")
        except WorkflowError:
            pass
    assert (len(project.client.create_element_calls), len(project.client.create_video_calls)) == (
        element_posts,
        video_posts,
    )


def test_prepare_is_offline_and_never_reads_credentials(project):
    run_dir = project.workflow.prepare("KF1")

    assert run_dir.is_dir()
    assert project.creds.read_count == 0
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.client.query_element_calls == []
    assert project.client.query_video_calls == []
    assert project.client.download_calls == []
    payload = json.loads((run_dir / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    assert payload["element_fingerprint"]


def test_validation_requires_actual_width_and_height_not_only_aspect_ratio(project, tmp_path):
    candidate = tmp_path / "candidate.mp4"
    candidate.write_bytes(b"local diagnostic candidate")
    project.workflow.validator = lambda _path, **_kwargs: {
        "ok": True,
        "errors": [],
        "aspect_ratio": "9:16",
        "watermark_verification": "verified_no_watermark",
    }

    with pytest.raises(WorkflowError, match="width|height|宽度|高度"):
        project.workflow._validate_video(candidate, watermark_verified=True)


def test_save_prompt_persists_both_documents_and_the_exact_prompt_hash(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)

    run = project.workflow.save_prompt(
    run_dir, {"动作顺序": "正面站立"}, valid_shots(10)
    )

    prompt = (run_dir / "可灵提示词.md").read_text(encoding="utf-8")
    final_prompt = (run_dir / "可灵MCP提交提示词.txt").read_bytes()
    assert "总时长：10 秒" in prompt
    assert len(final_prompt) > 512
    assert "固定 9:16" in prompt
    assert "不得跟随横版动作参考改变输出方向" in prompt
    assert final_prompt == (run_dir / "可灵提示词.md").read_bytes()
    assert run.prompt_sha256
    assert project.store.load(run_dir).prompt_sha256 == run.prompt_sha256
    assert project.store.load(run_dir).status is TaskStatus.WAITING_APPROVAL
    assert (run_dir / "动作分镜分析.md").is_file()


def test_fractional_action_duration_can_be_saved_without_any_paid_request(project, monkeypatch):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    monkeypatch.setattr(project.workflow, "_reference_duration", lambda _metadata: 4.5)
    fractional = [
        ShotPlan(
            1,
            4.5,
            f"<<<element_1>>> 模特正面展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
        )
    ]

    saved = project.workflow.save_prompt(run_dir, {"动作顺序": "原速站立"}, fractional)

    assert saved.status is TaskStatus.WAITING_APPROVAL
    assert "总时长：4.5 秒" in (run_dir / "可灵提示词.md").read_text(encoding="utf-8")
    project.workflow.record_role_step(
        sku="KF1", version=run_dir.name, model="Sol", role="review",
        reason="审核小数时长提示词", result="approved", evidence=saved.prompt_sha256,
    )
    with pytest.raises(WorkflowError, match="API.*整数秒.*4.5"):
        project.workflow.generate("KF1", saved.prompt_sha256, paid_confirmation=True)
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.store.load(run_dir).status is TaskStatus.WAITING_APPROVAL


@pytest.mark.parametrize(
    ("analysis", "shots", "message"),
    [
        ("free text is not a structured analysis", valid_shots(), "结构化"),
        ({"动作": float("nan")}, valid_shots(), "结构"),
        ({"动作": "站立"}, [], "分镜"),
    ],
)
def test_save_prompt_rejects_invalid_structure_before_publishing(project, analysis, shots, message):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)

    with pytest.raises((WorkflowError, ValueError), match=message):
        project.workflow.save_prompt(run_dir, analysis, shots)

    assert not (run_dir / "动作分镜分析.md").exists()
    assert not (run_dir / "可灵提示词.md").exists()
    assert project.store.load(run_dir).status is TaskStatus.ANALYZING


def test_save_prompt_preserves_conflicting_existing_output(project):
    run_dir = project.workflow.prepare("KF1")
    original = "keep user content"
    (run_dir / "可灵提示词.md").write_text(original, encoding="utf-8")

    with pytest.raises(WorkflowError, match="已存在且内容不同"):
        project.workflow.save_prompt(run_dir, {"动作": "站立"}, valid_shots())

    assert (run_dir / "可灵提示词.md").read_text(encoding="utf-8") == original
    assert not (run_dir / "动作分镜分析.md").exists()
    assert project.store.load(run_dir).status is TaskStatus.ANALYZING


def test_generate_requires_current_paid_confirmation_and_matching_prompt_hash(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    run = project.store.load(run_dir)

    with pytest.raises(ApprovalError, match="缺少用户当前明确的开始生成确认"):
        project.workflow.generate("KF1", run.prompt_sha256, paid_confirmation=False)
    with pytest.raises(ApprovalError, match="提示词版本不一致"):
        project.workflow.generate("KF1", "wrong", paid_confirmation=True)

    assert project.store.load(run_dir).status is TaskStatus.WAITING_APPROVAL
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.client.query_element_calls == []
    assert project.creds.read_count == 0


def test_generate_persists_external_ids_before_each_post_and_passes_allowed_root(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    run = project.store.load(run_dir)
    assert run.status is TaskStatus.COMPLETED
    assert run.element_external_id
    assert run.video_external_id
    assert project.client.create_element_calls[0][2] == run.element_external_id
    assert project.client.create_video_calls[0]["external_task_id"] == run.video_external_id
    assert project.client.download_calls[0][2] == project.paths.results
    assert project.validator.paths == [project.client.download_calls[0][1]]
    assert project.creds.read_count == 1


def test_real_video_payload_contains_exact_confirmed_prompt_and_matching_sha(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    run = project.store.load(run_dir)
    confirmed_bytes = (run_dir / "可灵MCP提交提示词.txt").read_bytes()

    project.workflow.generate("KF1", run.prompt_sha256, paid_confirmation=True)

    payload = project.client.create_video_calls[0]
    expected_sha = hashlib.sha256(confirmed_bytes).hexdigest()
    assert payload["prompt"].encode("utf-8") == confirmed_bytes
    assert payload["aspect_ratio"] == "9:16"
    assert payload["multi_shot"] is False
    assert expected_sha == run.prompt_sha256


def test_generate_rejects_changed_final_prompt_before_any_paid_post(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    run = project.store.load(run_dir)
    final_path = run_dir / "可灵MCP提交提示词.txt"
    final_path.write_bytes(final_path.read_bytes() + "篡改".encode("utf-8"))

    with pytest.raises(ApprovalError, match="最终提交提示词与审核版本不一致"):
        project.workflow.generate("KF1", run.prompt_sha256, paid_confirmation=True)

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.creds.read_count == 0


def test_mcp_retry_rejects_changed_final_prompt_before_creating_coordinator(project):
    from kling_workflow.mcp_retry import InMemoryAssetCache

    source_run = prepare_waiting(project)
    (project.paths.materials / "KF1").mkdir(parents=True)
    version_record = project.store.create_run("KF1")
    run_dir = version_record.run_dir
    for name in ("动作分镜分析.md", "可灵提示词.md", "可灵MCP提交提示词.txt", "动作分镜分析-输入.json"):
        (run_dir / name).write_bytes((source_run / name).read_bytes())
    metadata = project.workflow._read_metadata(source_run)
    project.workflow._write_metadata(run_dir, metadata)
    project.store.update(
        run_dir,
        status=TaskStatus.WAITING_APPROVAL,
        prompt_sha256=metadata["prompt_sha256"],
    )
    final_path = run_dir / "可灵MCP提交提示词.txt"
    final_path.write_bytes(final_path.read_bytes() + "篡改".encode("utf-8"))

    with pytest.raises(WorkflowError, match="最终提交提示词与审核版本不一致"):
        project.workflow.create_mcp_retry_coordinator(
            sku="KF1", version=run_dir.name,
            cache=InMemoryAssetCache(), required_assets=("front.jpg",),
        )


def test_approval_rejects_pending_video_replaced_after_generation(project):
    sku_dir = project.root / "01_素材库" / "KF1"
    sku_dir.mkdir(parents=True)
    (sku_dir / "审核标准.txt").write_text("服装保持一致。", encoding="utf-8")
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n服装细节参考：细节.jpg\n场景参考：无\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    Image.new("RGB", (600, 900), (30, 60, 90)).save(sku_dir / "主.jpg")
    Image.new("RGB", (600, 900), (90, 60, 30)).save(sku_dir / "细节.jpg")
    (sku_dir / "动作.mp4").write_bytes(b"offline action fixture")
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    run = project.workflow.save_prompt(
        run_dir, reviewed_gemini_analysis(run_dir, {"动作时间轴": "正面站立"}), valid_shots()
    )
    project.workflow.record_role_step(
        sku="KF1", version=run_dir.name, model="Sol", role="review",
        reason="复核保存后的提示词", result="approved", evidence=run.prompt_sha256,
    )
    project.workflow.generate("KF1", run.prompt_sha256, paid_confirmation=True)
    pending = project.root / "02_待审核" / "KF1" / "v001.mp4"
    pending.write_bytes(b"tampered after generation")

    with pytest.raises(WorkflowError, match="SHA-256.*不匹配"):
        project.workflow.approve("KF1", "v001")

    assert not (project.root / "03_审核通过" / "KF1" / "KF1_v001.mp4").exists()


def test_reject_archives_copy_and_reason_without_overwriting_and_logs_evidence(project, tmp_path):
    sku_dir = project.root / "01_素材库" / "KF1"
    sku_dir.mkdir(parents=True)
    (sku_dir / "审核标准.txt").write_text("服装保持一致。", encoding="utf-8")
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n服装细节参考：细节.jpg\n场景参考：无\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    Image.new("RGB", (600, 900), (30, 60, 90)).save(sku_dir / "主.jpg")
    Image.new("RGB", (600, 900), (90, 60, 30)).save(sku_dir / "细节.jpg")
    (sku_dir / "动作.mp4").write_bytes(b"offline action fixture")
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    prompt = project.workflow.save_prompt(
        run_dir,
        reviewed_gemini_analysis(run_dir, {"动作时间轴": "正面站立展示"}),
        valid_shots(),
    )
    project.workflow.record_role_step(
        sku="KF1", version=run_dir.name, model="Sol", role="review",
        reason="审核成片提示词", result="approved", evidence=prompt.prompt_sha256,
    )
    project.workflow.generate("KF1", prompt.prompt_sha256, paid_confirmation=True)
    source = project.root / "02_待审核" / "KF1" / "v001.mp4"
    original = source.read_bytes()

    manifest_path = project.root / "04_历史版本" / "KF1" / "group-0001.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps({
            "sku": "KF1",
            "group_id": "group-0001",
            "source_folder": str(tmp_path / "source" / "KF1 3"),
        }),
        encoding="utf-8",
    )
    metadata = project.workflow._read_metadata(run_dir)
    metadata.update({
        "reference_group_id": "group-0001",
        "reference_group_manifest": str(manifest_path.resolve()),
    })
    project.workflow._write_metadata(run_dir, metadata)

    first_log = ProcessingLog.start(
        project.root, command="reject", sku="KF1", version="v001",
        network_mode="offline", paid_authorization_present=False,
    )
    project.workflow.processing_log = first_log
    first = project.workflow.reject("KF1", "v001", "动作与参考不符")
    first_log.finish(status="success", exit_code=0)
    second_log = ProcessingLog.start(
        project.root, command="reject", sku="KF1", version="v001",
        network_mode="offline", paid_authorization_present=False,
    )
    project.workflow.processing_log = second_log
    second = project.workflow.reject("KF1", "v001", "动作与参考不符")
    second_log.finish(status="success", exit_code=0)

    archive_dir = project.root / "02_待审核" / "00-gpt审核未通过" / "KF1 3"
    assert Path(first["archive_file"]).parent == archive_dir
    assert Path(first["archive_file"]).read_bytes() == original
    assert Path(first["reason_file"]).read_text(encoding="utf-8").strip() == "动作与参考不符"
    assert Path(second["archive_file"]).name == "v001 (2).mp4"
    assert source.read_bytes() == original
    assert project.store.load(run_dir).status is TaskStatus.COMPLETED

    log_entries = [
        json.loads(line)
        for path in (project.root / "06_处理日志").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("event") == "review_rejection_archived"
    ]
    assert len(log_entries) == 2
    assert log_entries[0]["sku"] == "KF1"
    assert log_entries[0]["reference_folder"] == "KF1 3"
    assert log_entries[0]["source_video_path"] == str(source.resolve())
    assert log_entries[0]["archive_video_path"] == first["archive_file"]
    assert log_entries[0]["rejection_reason"] == "动作与参考不符"
    assert log_entries[0]["recorded_at_utc"]


def test_download_refuses_result_without_explicit_unwatermarked_marker(project):
    run_dir = prepare_waiting(project)
    run = project.workflow._update_run(
        run_dir, status=TaskStatus.VIDEO_PROCESSING, video_task_id="video-task"
    )
    remote = RemoteVideo(
        "video-task", "succeed", video_id="video-result",
        download_url="https://media.invalid/signed.mp4?token=private",
    )

    with pytest.raises(WorkflowError, match="明确标记为无水印"):
        project.workflow._poll_download_and_validate(run, remote)

    assert project.client.download_calls == []
    assert project.store.load(run_dir).status is TaskStatus.VIDEO_PROCESSING


def test_downloaded_video_with_detected_kling_watermark_never_completes(project):
    run_dir = prepare_waiting(project)
    run = project.workflow._update_run(
        run_dir, status=TaskStatus.VIDEO_PROCESSING, video_task_id="video-task"
    )
    project.workflow.validator = lambda _path, *, expected_aspect_ratio: {
        "ok": True,
        "errors": [],
        "duration_seconds": 8.0,
        "aspect_ratio": f"{expected_aspect_ratio:.8f}:1",
        "watermark_detected": True,
    }
    remote = RemoteVideo(
        "video-task", "succeed", video_id="video-result",
        download_url="https://media.invalid/signed.mp4?token=private",
        watermark_enabled=False,
    )

    with pytest.raises(WorkflowError, match="水印"):
        project.workflow._poll_download_and_validate(run, remote)

    assert len(project.client.download_calls) == 1
    assert project.store.load(run_dir).status is TaskStatus.DOWNLOADING
    assert not (project.root / "02_待审核" / "KF1" / "v001.mp4").exists()


def test_workflow_log_records_local_query_and_download_outcomes(project):
    from kling_workflow.processing_log import ProcessingLog

    log = ProcessingLog.start(
        project.root,
        command="generate",
        sku="KF1",
        network_mode="paid",
        paid_authorization_present=True,
    )
    project.workflow.processing_log = log
    run_dir = prepare_waiting(project)

    result = project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )
    log.finish(status="success", exit_code=0)

    steps = [
        json.loads(line)
        for line in log.path.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("event") == "step"
    ]
    assert result.status is TaskStatus.COMPLETED
    assert [(row["model"], row["role"]) for row in steps] == [
        ("Luna", "initial_draft"), ("Sol", "review"),
        ("local", "query"), ("local", "download")
    ]


def test_post_timeout_recovers_by_external_id_before_any_second_post(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_create_video = lambda payload: (_ for _ in ()).throw(
        NetworkUnknownOutcome("response lost")
    )
    responses = iter(
        [
            RemoteVideo("video-task", "processing"),
            RemoteVideo(
                "video-task",
                "succeed",
                download_url="https://media.invalid/recovered.mp4",
                watermark_enabled=False,
            ),
        ]
    )
    project.client.on_query_video = lambda task_id, external_task_id: next(responses)

    result = project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    assert result.status is TaskStatus.COMPLETED
    assert len(project.client.create_video_calls) == 1
    assert project.client.query_video_external_calls == [result.video_external_id]


def test_confirmed_not_found_after_unknown_post_never_reposts(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_create_video = lambda payload: (_ for _ in ()).throw(NetworkUnknownOutcome())
    project.client.on_query_video = lambda task_id, external_task_id: (_ for _ in ()).throw(
        WorkflowError("remote task not found")
    )

    with pytest.raises(WorkflowError, match="人工处理"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert len(project.client.create_video_calls) == 1
    assert project.client.query_video_external_calls
    assert project.store.load(run_dir).status is TaskStatus.VIDEO_SUBMITTING


def test_element_post_timeout_recovers_by_external_id_without_second_post(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_create_element = lambda *args: (_ for _ in ()).throw(
        NetworkUnknownOutcome("response lost")
    )

    project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    run = project.store.load(run_dir)
    assert len(project.client.create_element_calls) == 1
    assert project.client.query_element_calls[0] == (None, run.element_external_id)
    assert len(project.client.create_video_calls) == 1


def test_element_post_unknown_not_found_is_manual_and_never_reposted(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_create_element = lambda *args: (_ for _ in ()).throw(
        NetworkUnknownOutcome()
    )
    project.client.query_element = lambda **kwargs: (_ for _ in ()).throw(
        WorkflowError("not found")
    )

    with pytest.raises(WorkflowError, match="人工处理"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    run = project.store.load(run_dir)
    assert run.status is TaskStatus.ELEMENT_SUBMITTING
    assert run.element_external_id
    assert len(project.client.create_element_calls) == 1
    assert project.client.create_video_calls == []


def test_existing_element_external_id_is_queried_instead_of_reposted(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    external_id = "element-KF1-00000000-0000-4000-8000-000000000876"
    project.store.update(run_dir, element_external_id=external_id)

    project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    assert project.client.create_element_calls == []
    assert project.client.query_element_calls[0] == (None, external_id)
    assert len(project.client.create_video_calls) == 1


def test_resume_of_submitting_run_queries_external_id_and_never_posts(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    run = project.store.update(
        run_dir,
        status=TaskStatus.VIDEO_SUBMITTING,
        video_external_id="video-KF1-00000000-0000-4000-8000-000000000999",
    )
    project.client.video_query_response = RemoteVideo("video-task", "processing")

    resumed = project.workflow.resume("KF1")

    assert resumed.video_external_id == run.video_external_id
    assert project.client.query_video_external_calls == [run.video_external_id]
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []


def test_resume_after_unknown_not_found_keeps_manual_recovery_state(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.store.update(
        run_dir,
        status=TaskStatus.VIDEO_SUBMITTING,
        video_external_id="video-KF1-00000000-0000-4000-8000-000000000111",
    )
    project.client.on_query_video = lambda task_id, external_task_id: (_ for _ in ()).throw(
        WorkflowError("not found")
    )

    with pytest.raises(WorkflowError, match="人工处理"):
        project.workflow.resume("KF1")

    assert project.store.load(run_dir).status is TaskStatus.VIDEO_SUBMITTING
    assert project.client.create_video_calls == []
    assert project.client.create_element_calls == []


def test_duplicate_generate_does_not_create_second_paid_task(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    prompt_sha = project.store.load(run_dir).prompt_sha256
    project.workflow.generate("KF1", prompt_sha, paid_confirmation=True)

    with pytest.raises(ApprovalError, match="等待确认"):
        project.workflow.generate("KF1", prompt_sha, paid_confirmation=True)

    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1


def test_same_fingerprint_cache_is_confirmed_by_get_before_element_reuse(project):
    first = prepare_waiting(project)
    project.client.attach_run(first)
    project.workflow.generate(
        "KF1", project.store.load(first).prompt_sha256, paid_confirmation=True
    )
    assert (project.paths.results / "element-cache.json").is_file()
    project.clock.seconds += 1
    second = prepare_waiting(project)
    project.client.attach_run(second)

    project.workflow.generate(
        "KF1", project.store.load(second).prompt_sha256, paid_confirmation=True
    )

    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 2
    assert project.client.query_element_calls[-1][0] == "element-task"


def test_stale_cached_element_can_be_rebuilt_only_during_fresh_approved_run(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    metadata = json.loads((run_dir / "workflow.json").read_text(encoding="utf-8"))
    cache = project.paths.results / "element-cache.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(
        json.dumps(
            {
                metadata["element_fingerprint"]: [
                    {"element_id": 7, "task_id": "stale-element-task"}
                ]
            }
        ),
        encoding="utf-8",
    )
    project.client.query_element_calls.clear()
    project.client.on_create_element = None
    project.client.element_query_response = RemoteElement("element-task", "succeed", element_id=42)

    project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    assert project.client.query_element_calls[0] == ("stale-element-task", None)
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1


@pytest.mark.parametrize("field", ["approved", "element_external", "video_external"])
def test_crash_boundaries_leave_recoverable_state_without_duplicate_post(project, field):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    if field == "approved":
        project.workflow.ids.new = lambda kind, sku: (_ for _ in ()).throw(SimulatedCrash())
        with pytest.raises(SimulatedCrash):
            project.workflow.generate(
                "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
            )
        assert project.store.load(run_dir).status is TaskStatus.APPROVED
        with pytest.raises(WorkflowError, match="不会自动提交"):
            project.workflow.resume("KF1")
        assert project.client.create_element_calls == []
    elif field == "element_external":
        project.client.on_create_element = lambda *args: (_ for _ in ()).throw(SimulatedCrash())
        with pytest.raises(SimulatedCrash):
            project.workflow.generate(
                "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
            )
        run = project.store.load(run_dir)
        assert run.status is TaskStatus.ELEMENT_SUBMITTING
        assert run.element_external_id
        project.client.on_create_element = None
        project.client.element_query_response = RemoteElement(
            "element-task", "succeed", external_task_id=run.element_external_id, element_id=42
        )
        project.workflow.resume("KF1")
        assert len(project.client.create_element_calls) == 1
        assert project.client.create_video_calls == []
    else:
        original_update = project.store.update
        crash_once = {"enabled": True}

        def crash_before_task_id(run_dir_arg, **kwargs):
            if kwargs.get("video_task_id") and crash_once["enabled"]:
                crash_once["enabled"] = False
                raise SimulatedCrash()
            return original_update(run_dir_arg, **kwargs)

        project.store.update = crash_before_task_id
        with pytest.raises(SimulatedCrash):
            project.workflow.generate(
                "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
            )
        pending = original_update(run_dir, status=None)
        assert pending.status is TaskStatus.VIDEO_SUBMITTING
        assert pending.video_external_id
        project.store.update = original_update
        project.workflow.resume("KF1")
        assert len(project.client.create_video_calls) == 1
        assert project.client.query_video_external_calls == [pending.video_external_id]


def test_interrupted_poll_can_resume_with_get_only(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.element_response = RemoteElement(
        "element-task", "succeed", element_id=42
    )
    project.client.video_response = RemoteTask("video-task", "processing")
    project.client.video_query_response = RemoteVideo("video-task", "processing")
    project.clock.sleep = lambda _: (_ for _ in ()).throw(SimulatedCrash())

    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    pending = project.store.load(run_dir)
    assert pending.status is TaskStatus.VIDEO_PROCESSING
    project.clock.sleep = lambda seconds: None
    project.client.video_query_response = RemoteVideo(
        "video-task", "succeed", download_url="https://media.invalid/recovered.mp4",
        watermark_enabled=False,
    )
    project.workflow.resume("KF1")
    assert len(project.client.create_video_calls) == 1
    assert len(project.client.create_element_calls) == 1


def test_interrupted_download_recovery_validates_existing_file_without_redownload(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    original_write = project.workflow._write_metadata
    crashed = {"done": False}

    def crash_after_download_ownership(path, value, **kwargs):
        original_write(path, value, **kwargs)
        transaction = value.get("download_transaction")
        if not crashed["done"] and isinstance(transaction, dict) and transaction.get("status") == "downloaded":
            crashed["done"] = True
            raise SimulatedCrash()

    project.workflow._write_metadata = crash_after_download_ownership

    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.store.load(run_dir).status is TaskStatus.DOWNLOADING
    project.workflow._write_metadata = original_write
    project.workflow.resume("KF1")

    assert len(project.client.download_calls) == 1
    assert project.validator.paths == [project.client.download_calls[0][1]]
    assert project.store.load(run_dir).status is TaskStatus.COMPLETED


def test_existing_video_output_is_preserved_and_not_treated_as_a_download(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.element_response = RemoteElement("element-task", "succeed", element_id=42)
    target = run_dir / f"KF1_{run_dir.name}.mp4"
    original = b"user-owned existing output"
    target.write_bytes(original)

    with pytest.raises(WorkflowError, match="视频输出已存在"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert target.read_bytes() == original
    assert project.client.download_calls == []
    assert project.store.load(run_dir).status is TaskStatus.VIDEO_PROCESSING


def test_remote_failure_saves_only_sanitized_fields(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.element_response = RemoteElement(
        "element-task", "succeed", element_id=42
    )
    project.client.video_response = RemoteTask("video-task", "processing")
    project.client.video_query_response = RemoteVideo(
        "video-task",
        "failed",
        request_id="req-safe-1",
        message=(
            "审核未通过；Bearer fake-api-key eyJabcdefghijklmnopqrstuvwxyz.abcdef.ghijklmnop "
            "https://media.invalid/file.mp4?signature=private " + "Q" * 96
        ),
        final_unit_deduction="0",
    )

    result = project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )
    record = json.loads((run_dir / "workflow.json").read_text(encoding="utf-8"))

    assert result.status is TaskStatus.FAILED
    assert record["remote_error"]["request_id"] == "req-safe-1"
    assert "审核未通过" in record["remote_error"]["message"]
    serialized = json.dumps(record, ensure_ascii=False)
    assert "Bearer " not in serialized
    assert "signed.mp4?token=" not in serialized
    assert "fake-api-key" not in serialized
    assert "signature=private" not in serialized
    assert "eyJabcdefghijklmnopqrstuvwxyz" not in serialized
    assert "Q" * 96 not in serialized
    assert project.client.download_calls == []


def test_poll_timeout_persists_timeout_state_and_resume_still_never_posts(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.element_response = RemoteElement(
        "element-task", "succeed", element_id=42
    )
    project.client.video_response = RemoteTask("video-task", "processing")
    project.client.video_query_response = RemoteVideo("video-task", "processing")
    project.workflow.poll_timeout_seconds = 20
    project.workflow.poll_interval_seconds = 10

    timed_out = project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    assert timed_out.status is TaskStatus.TIMED_OUT
    assert project.clock.sleeps == [10, 10]
    project.client.video_query_response = RemoteVideo(
        "video-task",
        "succeed",
        download_url="https://media.invalid/resumed.mp4",
        watermark_enabled=False,
    )
    project.workflow.resume("KF1")
    assert len(project.client.create_video_calls) == 1
    assert len(project.client.create_element_calls) == 1


def test_existing_run_is_not_reused_and_workflow_lock_prevents_concurrent_post(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_create_element = lambda *args: (
        entered.set(),
        release.wait(timeout=5),
        RemoteTask("element-task", "submitted"),
    )[-1]
    entered = threading.Event()
    release = threading.Event()
    errors = []

    worker = threading.Thread(
        target=lambda: project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )
    )
    worker.start()
    assert entered.wait(timeout=5)
    second = threading.Thread(
        target=lambda: _capture_error(
            errors,
            lambda: project.workflow.generate(
                "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
            ),
        )
    )
    second.start()
    release.set()
    worker.join(timeout=5)
    second.join(timeout=5)

    assert not worker.is_alive() and not second.is_alive()
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1
    assert errors and isinstance(errors[0], ApprovalError)


def _capture_error(target, action):
    try:
        action()
    except Exception as exc:
        target.append(exc)


def test_generate_rejects_reparse_point_in_run_path_before_reading_record(project, monkeypatch):
    run_dir = prepare_waiting(project)
    original_lstat = Path.lstat

    def fake_lstat(path):
        if path == run_dir:
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(WorkflowError, match="重解析点"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []


def test_prepare_rejects_reparse_source_directory_before_scanning(project, monkeypatch):
    sku_dir = project.root / "02款号参考图" / "KF1"
    original_lstat = Path.lstat

    def fake_lstat(path):
        if path == sku_dir:
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(WorkflowError, match="重解析点"):
        project.workflow.prepare("KF1")

    assert not project.paths.results.exists()
    assert project.creds.read_count == 0
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []


def test_prepare_does_not_reuse_or_overwrite_same_timestamp_run(project):
    first = project.workflow.prepare("KF1")
    previous = (first / "动作分镜分析-输入.json").read_bytes()

    with pytest.raises(WorkflowError, match="无法创建新的任务目录"):
        project.workflow.prepare("KF1")

    assert (first / "动作分镜分析-输入.json").read_bytes() == previous
    assert len(list((project.paths.results / "KF1").iterdir())) == 1


def test_malformed_cache_is_preserved_and_stops_before_any_post(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    cache = project.paths.results / "element-cache.json"
    cache.write_text('{"not-a-fingerprint": []}', encoding="utf-8")
    original = cache.read_bytes()

    with pytest.raises(WorkflowError, match="缓存键无效"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert cache.read_bytes() == original
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.store.load(run_dir).status is TaskStatus.APPROVED


def test_reparse_element_cache_path_is_rejected_before_get_or_post(project, monkeypatch):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    cache = project.paths.results / "element-cache.json"
    cache.write_text("{}", encoding="utf-8")
    original_lstat = Path.lstat

    def fake_lstat(path):
        if path == cache:
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(WorkflowError, match="重解析点"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.client.query_element_calls == []


def test_source_change_after_approval_stops_before_billable_requests(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    source = project.root / "02款号参考图" / "KF1" / "01正面.jpg"
    Image.new("RGB", (600, 900), (1, 2, 3)).save(source)

    with pytest.raises(WorkflowError, match="发生变化"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.store.load(run_dir).status is TaskStatus.WAITING_APPROVAL


def test_validation_crash_resumes_with_get_and_existing_download_only(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    calls = {"count": 0}

    def crash_once(path, *, expected_aspect_ratio=9 / 16):
        calls["count"] += 1
        if calls["count"] == 1:
            raise SimulatedCrash()
        return {
            "ok": True,
            "errors": [],
            "duration_seconds": 8.0,
            "aspect_ratio": f"{expected_aspect_ratio:.8f}:1",
            "width": 900,
            "height": 1600,
            "watermark_verification": "verified_no_watermark",
        }

    project.workflow.validator = crash_once
    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.store.load(run_dir).status is TaskStatus.DOWNLOADING
    project.workflow.resume("KF1")

    assert len(project.client.create_video_calls) == 1
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.download_calls) == 1
    assert calls["count"] == 2
    assert project.store.load(run_dir).status is TaskStatus.COMPLETED


@pytest.mark.parametrize(("width", "height"), [(None, None), (1920, 1080)])
def test_validated_download_recovery_rechecks_saved_real_dimensions_before_publish(
    project, monkeypatch, width, height
):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)

    def crash_before_publish(_candidate, _final):
        raise SimulatedCrash()

    monkeypatch.setattr(project.workflow, "_publish_video_candidate", crash_before_publish)
    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    metadata = project.workflow._read_metadata(run_dir)
    transaction = metadata["download_transaction"]
    assert transaction["status"] == "validated"
    candidate = run_dir / transaction["candidate"]
    assert candidate.is_file()
    validation = dict(transaction["validation"])
    if width is None:
        validation.pop("width", None)
        validation.pop("height", None)
    else:
        validation["width"] = width
        validation["height"] = height
    transaction["validation"] = validation
    metadata["video_report"]["validation"] = dict(validation)
    project.workflow._write_metadata(run_dir, metadata)

    with pytest.raises(WorkflowError, match="width < height"):
        project.workflow.resume("KF1")

    pending = project.root / "02_待审核" / "KF1" / f"{run_dir.name}.mp4"
    assert candidate.is_file()
    assert not pending.exists()
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1
    assert len(project.client.download_calls) == 1


@pytest.mark.parametrize(
    "validator",
    [
        None,
        lambda path: {"valid": True, "duration_seconds": 8.0},
        lambda path: {"ok": False, "errors": ["offline decode failure"]},
        lambda path: {"ok": True, "errors": ["offline decode failure"]},
        lambda path: SimpleNamespace(ok=False, errors=["offline decode failure"]),
        lambda path: SimpleNamespace(ok=True),
    ],
    ids=["missing", "unknown-shape", "mapping-not-ok", "mapping-errors", "task6-negative", "task6-missing-errors"],
)
def test_video_validation_requires_explicit_success_contract(project, validator):
    run_dir = prepare_waiting(project)
    project.workflow.validator = validator
    final = run_dir / f"KF1_{run_dir.name}.mp4"

    with pytest.raises(WorkflowError, match="等待真实视频校验|未通过真实视频校验"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    transaction = project.workflow._read_metadata(run_dir).get("download_transaction")
    assert transaction["status"] == "downloaded"
    assert list(run_dir.glob(".c-*.mp4")), "Failed validation evidence must remain in the run"
    assert not final.exists(), "Unvalidated media must never be published under its formal filename"
    assert project.store.load(run_dir).status is TaskStatus.DOWNLOADING


def test_gemini_style_generation_publishes_only_to_pending_then_explicitly_approves(project):
    sku = "KF2"
    sku_dir = project.root / "01_素材库" / sku
    sku_dir.mkdir(parents=True)
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n"
        "服装细节参考：细节.jpg\n"
        "场景参考：场景.jpg\n"
        "动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    (sku_dir / "审核标准.txt").write_text("颜色与版型保持一致。", encoding="utf-8")
    for name, color in (
        ("主.jpg", (20, 40, 60)),
        ("细节.jpg", (60, 40, 20)),
        ("场景.jpg", (40, 60, 20)),
    ):
        Image.new("RGB", (600, 900), color).save(sku_dir / name, format="JPEG")
    (sku_dir / "动作.mp4").write_bytes(b"offline action reference")

    run_dir = project.workflow.prepare(sku)
    assert run_dir == project.root / "04_历史版本" / sku / ".workflow" / "v001"
    assert (project.root / "04_历史版本" / sku / "v001.json").is_file()
    project.client.attach_run(run_dir)
    analysis = reviewed_gemini_analysis(
        run_dir, {"动作时间轴": "未知；测试夹具未提供可视视频帧。"}
    )
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 按完整动作时间轴连续呈现，保持原始比例。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    project.workflow.save_prompt(run_dir, analysis, [shot])
    prompt_sha = project.store.load(run_dir).prompt_sha256
    project.workflow.record_role_step(
        sku=sku, version=run_dir.name, model="Sol", role="review",
        reason="复核保存后的提示词", result="approved", evidence=prompt_sha,
    )

    completed = project.workflow.generate(sku, prompt_sha, paid_confirmation=True)

    pending = project.root / "02_待审核" / sku / "v001.mp4"
    approved = project.root / "03_审核通过" / sku / f"{sku}_v001.mp4"
    assert completed.status is TaskStatus.COMPLETED
    assert pending.is_file()
    assert not list(run_dir.glob("*.mp4"))
    assert not approved.exists()
    local_audit = project.root / "04_历史版本" / sku / "v001_审核数据.json"
    local_report = project.root / "04_历史版本" / sku / "v001_审核报告.html"
    local_suggestions = project.root / "04_历史版本" / sku / "v001_修改建议.txt"
    assert local_audit.is_file()
    assert local_report.is_file()
    assert local_suggestions.is_file()
    audit_data = json.loads(local_audit.read_text(encoding="utf-8"))
    assert audit_data["audit_mode"] == "local_only"
    assert audit_data["audit_status"] == "需要人工复核"
    assert audit_data["video_sha256"] == hashlib.sha256(pending.read_bytes()).hexdigest()
    assert audit_data["keyframes"] == []
    assert audit_data["keyframes_available"] is False
    assert not list((project.root / "04_历史版本" / sku / "v001_问题截图").glob("*.jpg"))

    _stamp_release_gates(
        project.workflow,
        run_dir,
        sku,
        "v001",
        hashlib.sha256(pending.read_bytes()).hexdigest(),
        prompt_sha,
    )
    decision = project.workflow.approve(sku, "v001")

    assert decision["approval_decision"] == "审核通过"
    assert approved.read_bytes() == pending.read_bytes()


def test_external_api_task_uses_local_version_prompt_hash_and_pending_gate(project, tmp_path):
    sku = "KF3"
    sku_dir = project.root / "01_素材库" / sku
    sku_dir.mkdir(parents=True)
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n服装细节参考：细节.jpg\n场景参考：场景.jpg\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    (sku_dir / "审核标准.txt").write_text("服装和动作按参考保持一致。", encoding="utf-8")
    for name in ("主.jpg", "细节.jpg", "场景.jpg"):
        Image.new("RGB", (600, 900), (20, 40, 60)).save(sku_dir / name)
    (sku_dir / "动作.mp4").write_bytes(b"offline action fixture")
    run_dir = project.workflow.prepare(sku)
    project.client.attach_run(run_dir)
    saved = project.workflow.save_prompt(
        run_dir, reviewed_gemini_analysis(run_dir), valid_shots()
    )
    project.workflow.record_role_step(
        sku=sku, version=run_dir.name, model="Sol", role="review",
        reason="复核保存后的提示词", result="approved", evidence=saved.prompt_sha256,
    )

    registered = project.workflow.register_external_task(
        sku=sku,
        version="v001",
        prompt_sha256=saved.prompt_sha256,
        task_id="mcp-task-001",
        external_task_id="mcp-external-001",
        paid_confirmation=True,
        provider="api",
    )

    assert registered.status is TaskStatus.VIDEO_PROCESSING
    assert registered.prompt_sha256 == saved.prompt_sha256
    assert registered.video_task_id == "mcp-task-001"
    assert registered.video_external_id == "mcp-external-001"
    metadata = project.workflow._read_metadata(run_dir)
    assert metadata["external_provider"] == "api"
    assert metadata["prompt_sha256"] == saved.prompt_sha256
    assert "download_url" not in json.dumps(metadata)
    assert project.workflow._trusted_external_watermark(
        {"watermark_enabled": False}, registered
    ) is None
    # Only an authenticated client query can supply server watermark proof; the
    # imported media itself remains unknown until human review.
    project.client.video_query_response = RemoteVideo(
        "mcp-task-001", "succeed", external_task_id="mcp-external-001",
        watermark_enabled=False,
    )
    project.workflow.resume(sku)
    assert project.client.query_video_calls == [(None, "mcp-external-001")]
    project.workflow.validator = lambda path, **kwargs: {
        "ok": True, "errors": [], "duration_seconds": 8.0,
        "aspect_ratio": "0.66666667:1",
        "width": 600, "height": 900,
    }

    external_video = tmp_path / "mcp-result.mp4"
    external_video.write_bytes(b"offline MCP result bytes")
    with pytest.raises(WorkflowError, match="水印验证状态未知"):
        project.workflow.complete_external_task(
            sku=sku, version="v001", task_id="mcp-task-001", video_path=external_video,
        )
    assert project.workflow._read_metadata(run_dir)["stage"] == "validation_pending"
    review = project.workflow.verify_no_watermark(run_dir, evidence="逐帧人工复核确认无水印")
    assert review["status"] == "verified_no_watermark"
    newer_run = project.workflow.store.create_run(sku).run_dir
    assert newer_run.name == "v002"
    with pytest.raises(WorkflowError, match="task-id 与本地任务不匹配"):
        project.workflow.resume_local_validation(sku, "v001", task_id="wrong-task")
    assert project.workflow._read_metadata(run_dir)["stage"] == "validation_pending"
    completed = project.workflow.resume_local_validation(sku, "v001", task_id="mcp-task-001")

    pending = project.root / "02_待审核" / sku / "v001.mp4"
    assert completed.status is TaskStatus.COMPLETED
    assert (run_dir / "视频校验.json").is_file()
    assert pending.read_bytes() == external_video.read_bytes()
    assert project.creds.read_count == 0
    assert project.client.create_video_calls == []
    assert project.client.download_calls == []


def test_landscape_external_result_stays_diagnostic_and_never_reaches_pending(project, tmp_path):
    sku = "KF4"
    sku_dir = project.root / "01_素材库" / sku
    sku_dir.mkdir(parents=True)
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n服装细节参考：细节.jpg\n场景参考：场景.jpg\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    (sku_dir / "审核标准.txt").write_text("服装和动作按参考保持一致。", encoding="utf-8")
    for name in ("主.jpg", "细节.jpg", "场景.jpg"):
        Image.new("RGB", (600, 900), (20, 40, 60)).save(sku_dir / name)
    (sku_dir / "动作.mp4").write_bytes(b"offline action fixture")
    run_dir = project.workflow.prepare(sku)
    saved = project.workflow.save_prompt(run_dir, reviewed_gemini_analysis(run_dir), valid_shots())
    project.workflow.record_role_step(
        sku=sku, version=run_dir.name, model="Sol", role="review",
        reason="复核最终提示词", result="approved", evidence=saved.prompt_sha256,
    )
    project.workflow.register_external_task(
        sku=sku, version="v001", prompt_sha256=saved.prompt_sha256,
        task_id="mcp-task-landscape", external_task_id="mcp-external-landscape",
        paid_confirmation=True, provider="api",
    )
    project.client.video_query_response = RemoteVideo(
        "mcp-task-landscape", "succeed", external_task_id="mcp-external-landscape",
        watermark_enabled=False,
    )
    project.workflow.resume(sku)
    project.workflow.validator = lambda _path, **_kwargs: {
        "ok": True, "errors": [], "width": 1920, "height": 1080,
        "aspect_ratio": "16:9", "watermark_verification": "verified_no_watermark",
    }
    external_video = tmp_path / "landscape.mp4"
    external_video.write_bytes(b"diagnostic landscape result")

    with pytest.raises(WorkflowError, match="width < height"):
        project.workflow.complete_external_task(
            sku=sku, version="v001", task_id="mcp-task-landscape", video_path=external_video,
        )

    pending = project.root / "02_待审核" / sku / "v001.mp4"
    metadata = project.workflow._read_metadata(run_dir)
    transaction = metadata["download_transaction"]
    candidate = run_dir / transaction["candidate"]
    assert not pending.exists()
    assert candidate.is_file()
    assert metadata["stage"] == "validation_pending"
    assert transaction["source"] == "local_external_result"
    assert project.store.load(run_dir).status is not TaskStatus.COMPLETED


def test_saving_real_structured_semantic_review_promotes_existing_decode_cache(project):
    from kling_workflow.video_analysis import ANALYSIS_VERSION, DECODE_CONFIG

    sku = "KF4"
    sku_dir = project.root / "01_素材库" / sku
    sku_dir.mkdir(parents=True)
    (sku_dir / "需求.txt").write_text(
        "主参考图：主.jpg\n服装细节参考：细节.jpg\n场景参考：场景.jpg\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    (sku_dir / "审核标准.txt").write_text("服装和动作按参考保持一致。", encoding="utf-8")
    for name in ("主.jpg", "细节.jpg", "场景.jpg"):
        Image.new("RGB", (600, 900), (20, 40, 60)).save(sku_dir / name)
    source = sku_dir / "动作.mp4"
    source.write_bytes(b"offline action cache fixture")
    run_dir = project.workflow.prepare(sku)

    sheet = run_dir / "cache-contact.png"
    Image.new("RGB", (2, 2), (1, 2, 3)).save(sheet, format="PNG")
    stat_result = source.stat()
    pending_record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "backend_name": "offline",
        "frame_count": 4, "fps": 1.0, "width": 48, "height": 32,
        "duration_seconds": 10.0, "sample_timestamps": [0.0, 1.0], "scene_boundaries": [],
        "contact_sheet": str(sheet), "file_size_bytes": stat_result.st_size,
        "mtime_ns": stat_result.st_mtime_ns, "aspect_ratio": 1.5, "decode_status": "complete",
        "key_frames": [0.0], "action_timeline": [{"timestamp_seconds": 0, "action": "待人工语义分析"}],
        "shot_table": [{"start": 0.0, "end": 10.0}], "camera_angle": "待人工语义分析",
        "person_orientation": "待人工语义分析", "transitions": "待人工语义分析",
        "final_conclusion": "待人工语义分析", "semantic_analysis_status": "semantic_pending",
        "semantic_review": {},
    }
    project.workflow.video_cache.store(pending_record, ANALYSIS_VERSION, DECODE_CONFIG)
    analysis = reviewed_gemini_analysis(run_dir)
    row = analysis["video_manifest"]["videos"][0]
    review = {
        "动作时间轴": "0.00 秒正面站立，1.00 秒向右转身。",
        "身体朝向": "正面转向侧面",
        "转身方向与角度": "向右约 90 度",
        "左右手动作": "左手自然下垂，右手轻触衣摆",
        "手提物状态与换手": "全程未持物",
        "步伐": "原地站立，无迈步",
        "头部与视线": "转身时视线跟随朝向右侧",
        "摆臂": "双臂自然小幅摆动",
        "衣服整理": "转身前轻整左侧衣摆",
        "插兜": "未出现插兜动作",
        "机位高度": "平视机位",
        "景别": "全身景别",
        "构图": "人物居中且头顶留白",
        "运镜": "固定机位，无推拉摇移",
        "镜头连续性与真实切镜": "单一连续镜头，无真实切镜",
        "未知与冲突": "未发现未知或冲突",
    }
    row["semantic_review"] = review

    project.workflow.save_prompt(run_dir, analysis, valid_shots())

    lookup = project.workflow.video_cache.load(source, ANALYSIS_VERSION, DECODE_CONFIG)
    assert lookup.hit is True
    assert lookup.semantic_hit is True
    assert lookup.record["semantic_review"] == review


def test_legacy_semantic_review_cannot_read_or_promote_another_sku_video(project, monkeypatch):
    from kling_workflow.video_analysis import ANALYSIS_VERSION, DECODE_CONFIG
    import kling_workflow.video_cache as video_cache_module

    run_dir = project.workflow.prepare("KF1")
    own_source = project.root / "02款号参考图" / "KF1" / "reference.mp4"
    other_source = project.root / "02款号参考图" / "KF2" / "evil.mp4"
    other_source.parent.mkdir(parents=True)
    other_source.write_bytes(b"other SKU private video bytes")
    seed_pending_semantic_cache(project, other_source)
    input_payload = json.loads((run_dir / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    candidate = json.loads(json.dumps(input_payload["video_manifest"]))
    row = candidate["videos"][0]
    row.update(
        {
            "path": str(other_source),
            "absolute_path": str(other_source.resolve()),
            "sha256": hashlib.sha256(other_source.read_bytes()).hexdigest(),
            "semantic_review": valid_video_semantic_review(),
        }
    )
    reads = []
    original_hash = video_cache_module._sha256_file

    def observe_hash(path):
        reads.append(str(path))
        return original_hash(path)

    monkeypatch.setattr(video_cache_module, "_sha256_file", observe_hash)
    project.workflow.save_prompt(
        run_dir, {"video_manifest": candidate}, valid_shots()
    )

    assert str(other_source) not in reads
    lookup = project.workflow.video_cache.load(other_source, ANALYSIS_VERSION, DECODE_CONFIG)
    assert lookup.hit is True
    assert lookup.semantic_hit is False
    assert lookup.record["semantic_analysis_status"] == "semantic_pending"
    assert project.client.create_video_calls == []


def test_legacy_semantic_review_promotes_video_bound_to_current_sku(project):
    from kling_workflow.video_analysis import ANALYSIS_VERSION, DECODE_CONFIG

    run_dir = project.workflow.prepare("KF1")
    source = project.root / "02款号参考图" / "KF1" / "reference.mp4"
    seed_pending_semantic_cache(project, source)
    input_payload = json.loads((run_dir / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    candidate = json.loads(json.dumps(input_payload["video_manifest"]))
    candidate["videos"][0]["semantic_review"] = valid_video_semantic_review()

    project.workflow.save_prompt(run_dir, {"video_manifest": candidate}, valid_shots())

    lookup = project.workflow.video_cache.load(source, ANALYSIS_VERSION, DECODE_CONFIG)
    assert lookup.hit is True
    assert lookup.semantic_hit is True
    assert lookup.record["semantic_analysis_status"] == "semantic_complete"


def test_workflow_never_publishes_video_when_real_validator_cannot_confirm_seek_position(project):
    class IgnoredSeekCapture:
        def __init__(self):
            self.position = 0
            self.released = False

        def isOpened(self):
            return True

        def get(self, prop):
            import cv2

            return {
                cv2.CAP_PROP_FRAME_COUNT: 5,
                cv2.CAP_PROP_FPS: 1.0,
                cv2.CAP_PROP_FRAME_WIDTH: 90,
                cv2.CAP_PROP_FRAME_HEIGHT: 160,
                cv2.CAP_PROP_POS_FRAMES: self.position,
            }.get(prop, 0)

        def set(self, prop, _value):
            import cv2

            return prop == cv2.CAP_PROP_POS_FRAMES

        def read(self):
            frame = np.zeros((160, 90, 3), dtype=np.uint8)
            self.position += 1
            return True, frame

        def getBackendName(self):
            return "FFMPEG"

        def release(self):
            self.released = True

    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    capture = IgnoredSeekCapture()
    project.workflow.validator = lambda path, *, expected_aspect_ratio: validate_video(
        path,
        decoder=lambda _path: capture,
        expected_aspect_ratio=expected_aspect_ratio,
        write_report=False,
    )
    final = run_dir / f"KF1_{run_dir.name}.mp4"

    with pytest.raises(WorkflowError, match="未通过真实视频校验"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    transaction = project.workflow._read_metadata(run_dir)["download_transaction"]
    assert transaction["status"] == "downloaded"
    assert list(run_dir.glob(".c-*.mp4"))
    assert not final.exists()
    assert not (run_dir / "视频校验.json").exists()
    assert capture.released is True


@pytest.mark.parametrize(
    "bad",
    [
        "https://media.example.invalid/clip.mp4?signature=OFFLINE_ONLY",
        "Bearer REVIEW_ONLY",
        "Q" * 96,
    ],
    ids=["signed-url", "bearer", "base64-like"],
)
def test_sensitive_shots_are_rejected_before_any_markdown_publish(project, bad):
    run_dir = project.workflow.prepare("KF1")
    before_metadata = (run_dir / "workflow.json").read_bytes()

    with pytest.raises(WorkflowError):
        project.workflow.save_prompt(run_dir, {"动作": "站立"}, valid_shots(10)[:-1] + [
            ShotPlan(1, 10, f"<<<element_1>>> 正面展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX} {bad}")
        ])

    assert not (run_dir / "动作分镜分析.md").exists()
    assert not (run_dir / "可灵提示词.md").exists()
    assert (run_dir / "workflow.json").read_bytes() == before_metadata
    assert project.store.load(run_dir).status is TaskStatus.ANALYZING


@pytest.mark.parametrize("field", ["access-key", "secret-key", "Authorization", "jwt-token"])
def test_credential_named_analysis_fields_are_rejected_before_publish(project, field):
    run_dir = project.workflow.prepare("KF1")

    with pytest.raises(WorkflowError):
        project.workflow.save_prompt(run_dir, {"nested": [{field: "REVIEW_PLACEHOLDER"}]}, valid_shots(10))

    assert not list(run_dir.glob("*.md"))
    assert project.store.load(run_dir).status is TaskStatus.ANALYZING


@pytest.mark.parametrize("point", ["analysis_markdown", "prompt_markdown", "metadata", "record"])
def test_save_prompt_recovers_after_each_persistent_write(project, monkeypatch, point):
    run_dir = project.workflow.prepare("KF1")
    analysis = {"动作顺序": "正面展示后转向侧面"}
    shots = valid_shots(10)
    if point in {"analysis_markdown", "prompt_markdown"}:
        original_write = project.workflow._write_exclusive

        def stop_after_markdown(path, payload):
            original_write(path, payload)
            if Path(path).name == ("动作分镜分析.md" if point == "analysis_markdown" else "可灵提示词.md"):
                raise SimulatedCrash()

        monkeypatch.setattr(project.workflow, "_write_exclusive", stop_after_markdown)
    elif point == "metadata":
        original_write = project.workflow._write_metadata

        def stop_after_metadata(path, value, **kwargs):
            original_write(path, value, **kwargs)
            if value.get("stage") == "waiting_approval":
                raise SimulatedCrash()

        monkeypatch.setattr(project.workflow, "_write_metadata", stop_after_metadata)
    else:
        original_update = project.store.update

        def stop_after_record(path, **changes):
            result = original_update(path, **changes)
            if changes.get("status") is TaskStatus.WAITING_APPROVAL:
                raise SimulatedCrash()
            return result

        monkeypatch.setattr(project.store, "update", stop_after_record)

    with pytest.raises(SimulatedCrash):
        project.workflow.save_prompt(run_dir, analysis, shots)

    monkeypatch.undo()
    recovered = Workflow(
        project.paths,
        store=project.store,
        credential_store=project.creds,
        client=project.client,
        clock=project.clock,
        ids=FakeIds(),
        validator=project.validator,
        video_analyzer=project.workflow.video_analyzer,
    ).save_prompt(run_dir, analysis, shots)
    assert recovered.status is TaskStatus.WAITING_APPROVAL
    assert recovered.prompt_sha256 == project.store.load(run_dir).prompt_sha256


def test_save_prompt_retry_refuses_conflicting_recovery_content(project, monkeypatch):
    run_dir = project.workflow.prepare("KF1")
    original_write = project.workflow._write_metadata

    def stop_after_metadata(path, value, **kwargs):
        original_write(path, value, **kwargs)
        if value.get("stage") == "waiting_approval":
            raise SimulatedCrash()

    monkeypatch.setattr(project.workflow, "_write_metadata", stop_after_metadata)
    with pytest.raises(SimulatedCrash):
        project.workflow.save_prompt(run_dir, {"动作": "原始内容"}, valid_shots(10))
    monkeypatch.undo()
    prompt_bytes = (run_dir / "可灵提示词.md").read_bytes()

    with pytest.raises(WorkflowError, match="内容冲突|不会覆盖"):
        project.workflow.save_prompt(run_dir, {"动作": "不同内容"}, valid_shots(10))

    assert (run_dir / "可灵提示词.md").read_bytes() == prompt_bytes
    assert project.store.load(run_dir).status is TaskStatus.ANALYZING


@pytest.mark.parametrize("change", ["content", "added", "deleted", "renamed"])
def test_reference_video_set_and_hash_are_rechecked_before_credentials(project, change):
    run_dir = prepare_waiting(project)
    video_dir = project.root / "02款号参考图" / "KF1"
    source = video_dir / "reference.mp4"
    if change == "content":
        source.write_bytes(b"changed after analysis")
    elif change == "added":
        (video_dir / "new-reference.mov").write_bytes(b"new reference")
    elif change == "deleted":
        source.unlink()
    else:
        source.rename(video_dir / "renamed.mp4")

    with pytest.raises(WorkflowError, match="参考视频.*变化|重新离线分析|当前款号目录"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.creds.read_count == 0
    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []


def test_existing_video_identifiers_are_recovered_before_any_element_post(project):
    run_dir = prepare_waiting(project)
    external_id = "video-KF1-00000000-0000-4000-8000-000000000123"
    project.store.update(run_dir, video_external_id=external_id)
    project.client.video_query_response = RemoteVideo(
        "prior-video-task",
        "succeed",
        external_task_id=external_id,
        video_id="prior-result",
        download_url="https://media.invalid/prior.mp4?signature=fake",
        watermark_enabled=False,
    )

    project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    assert project.client.create_element_calls == []
    assert project.client.create_video_calls == []
    assert project.client.query_video_external_calls == [external_id]


def test_real_task4_cached_element_contract_reuses_historical_external_id(project):
    remote = {"element_external_id": None, "video_external_id": None}
    requests = []

    def api(request):
        path = request.url.path
        is_element = "advanced-custom-elements" in path
        requests.append((request.method, path))
        if request.method == "POST":
            body = json.loads(request.content)
            if is_element:
                remote["element_external_id"] = body["external_task_id"]
            else:
                remote["video_external_id"] = body["external_task_id"]
        ext = remote["element_external_id"] if is_element else remote["video_external_id"]
        data = {
            "task_id": "task4-element" if is_element else "task4-video",
            "task_status": "submitted" if request.method == "POST" else "succeed",
            "task_info": {"external_task_id": ext},
        }
        if request.method == "GET":
            data["task_result"] = (
                {"elements": [{"element_id": 87}]}
                if is_element
                    else {"videos": [{"id": "task4-video-result", "url": "https://cdn.example.org/fake.mp4", "duration": "9", "watermark_info": {"enabled": False}}]}
            )
        return httpx.Response(200, json={"code": 0, "request_id": "offline-request", "data": data})

    client = KlingClient(
        api_key_provider=lambda: "offline-fake-api-key",
        api_transport=httpx.MockTransport(api),
        download_transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"offline fake video")),
        host_resolver=lambda host: ("93.184.216.34",),
    )
    try:
        project.workflow.client = client
        first = prepare_waiting(project)
        project.workflow.generate("KF1", project.store.load(first).prompt_sha256, paid_confirmation=True)
        project.clock.seconds += 1
        second = prepare_waiting(project)
        project.workflow.generate("KF1", project.store.load(second).prompt_sha256, paid_confirmation=True)
    finally:
        client.close()

    element_posts = [path for method, path in requests if method == "POST" and "advanced-custom-elements" in path]
    element_gets = [path for method, path in requests if method == "GET" and "advanced-custom-elements" in path]
    assert len(element_posts) == 1
    assert len(element_gets) >= 2


def test_unowned_candidate_after_download_collision_is_never_adopted(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)

    def competing_writer(url, target, root):
        target.write_bytes(b"unowned competing file")
        raise FileExistsError("candidate already exists")

    project.client.on_download = competing_writer
    with pytest.raises(WorkflowError):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )
    transaction = project.workflow._read_metadata(run_dir).get("download_transaction")
    assert isinstance(transaction, dict), "The download plan must be persisted before the client writes"
    candidate = run_dir / transaction["candidate"]
    original = candidate.read_bytes()
    project.client.on_download = None

    with pytest.raises(WorkflowError, match="候选.*冲突|未拥有|归属"):
        project.workflow.resume("KF1")

    assert candidate.read_bytes() == original
    assert not (run_dir / f"KF1_{run_dir.name}.mp4").exists()
    assert project.store.load(run_dir).status is not TaskStatus.COMPLETED


def test_download_plan_uses_short_candidate_name_and_persists_full_nonce(project, monkeypatch):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    hit = {"value": False}
    original_write = project.workflow._write_metadata

    def crash_after_plan(path, value, **kwargs):
        original_write(path, value, **kwargs)
        transaction = value.get("download_transaction")
        if (
            not hit["value"]
            and isinstance(transaction, dict)
            and transaction.get("status") == "planned"
        ):
            hit["value"] = True
            raise SimulatedCrash()

    monkeypatch.setattr(project.workflow, "_write_metadata", crash_after_plan)
    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    transaction = project.workflow._read_metadata(run_dir)["download_transaction"]
    final_name = f"KF1_{run_dir.name}.mp4"
    assert transaction["candidate_nonce"] == transaction["candidate_nonce"].lower()
    assert len(transaction["candidate_nonce"]) == 32
    assert transaction["candidate"] == f".c-{transaction['candidate_nonce'][:16]}.mp4"
    assert len(transaction["candidate"]) <= len(final_name)
    assert project.client.download_calls == []


@pytest.mark.skipif(os.name != "nt", reason="Windows Task 4 temporary-path budget")
def test_overlong_task4_temporary_path_is_rejected_before_download(project, monkeypatch):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    actual_download_paths = project.workflow._download_paths

    def overlong_download_paths(run_path, sku, transaction):
        _, final = actual_download_paths(run_path, sku, transaction)
        candidate_name = transaction["candidate"]
        target_candidate_length = 255
        parent_length = target_candidate_length - len(candidate_name) - 1
        filler_length = parent_length - len(str(run_path)) - 1
        assert filler_length > 0
        candidate = run_path / ("x" * filler_length) / candidate_name
        task4_temp = candidate.parent / f".{candidate.name}.{'x' * 8}.download"
        assert len(str(candidate)) == target_candidate_length
        assert len(str(task4_temp)) > 259
        return candidate, final

    monkeypatch.setattr(project.workflow, "_download_paths", overlong_download_paths)
    with pytest.raises(WorkflowError, match="路径过长"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.client.download_calls == []


@pytest.mark.skipif(os.name != "nt", reason="Windows Task 4 UTF-16 path budget")
@pytest.mark.parametrize(
    ("parent_component", "expected_units", "rejected"),
    [
        ("a" * 213, 259, False),
        ("a" * 214, 260, True),
        ("中" * 213, 259, False),
        ("中" * 214, 260, True),
    ],
)
def test_task4_temp_path_ascii_and_bmp_boundaries_use_one_utf16_unit(
    project, parent_component, expected_units, rejected
):
    candidate = (
        Path("C:/") / parent_component / ".c-0123456789abcdef.mp4"
    )
    temp_name = f".{candidate.name}.{'x' * 8}.download"
    temp_path = candidate.parent / temp_name
    expected = len(str(temp_path).encode("utf-16-le")) // 2
    assert expected == expected_units
    assert len(str(temp_path)) == expected_units

    if rejected:
        with pytest.raises(WorkflowError, match="路径过长") as error:
            project.workflow._assert_task4_temporary_path_budget(candidate)
        assert str(candidate.parent) not in str(error.value)
    else:
        project.workflow._assert_task4_temporary_path_budget(candidate)


@pytest.mark.skipif(os.name != "nt", reason="Windows Task 4 UTF-16 path budget")
def test_task4_temp_path_rejects_non_bmp_utf16_overflow(project):
    parent_component = "a" * 198 + "😀" * 10
    candidate = Path("C:/") / parent_component / ".c-0123456789abcdef.mp4"
    temp_name = f".{candidate.name}.{'x' * 8}.download"
    temp_path = candidate.parent / temp_name
    rendered = str(temp_path)
    assert len(rendered) == 254
    assert len(rendered.encode("utf-16-le")) // 2 == 264

    with pytest.raises(WorkflowError, match="路径过长") as error:
        project.workflow._assert_task4_temporary_path_budget(candidate)
    assert str(candidate.parent) not in str(error.value)


@pytest.mark.skipif(os.name != "nt", reason="Windows Task 4 UTF-16 path budget")
def test_non_bmp_overflow_fails_before_real_client_resolver_or_download(project, monkeypatch):
    run_dir = prepare_waiting(project)
    run = project.store.update(
        run_dir,
        status=TaskStatus.VIDEO_PROCESSING,
        video_external_id="video-ext-safe",
        video_task_id="video-task-safe",
    )
    remote = RemoteVideo(
        "video-task-safe",
        "succeed",
        external_task_id="video-ext-safe",
        download_url="https://cdn.example.org/video.mp4",
        watermark_enabled=False,
    )
    resolver_calls = []
    download_requests = []
    api_requests = []
    client = KlingClient(
        api_key_provider=lambda: "offline-fake-api-key",
        api_transport=httpx.MockTransport(
            lambda request: api_requests.append(request) or httpx.Response(200, request=request)
        ),
        download_transport=httpx.MockTransport(
            lambda request: download_requests.append(request)
            or httpx.Response(200, content=b"offline fake video", request=request)
        ),
        host_resolver=lambda host: resolver_calls.append(host) or ("93.184.216.34",),
    )
    download_calls = []
    original_download = client.download

    def observed_download(*args, **kwargs):
        download_calls.append(args[0])
        return original_download(*args, **kwargs)

    client.download = observed_download
    project.workflow.client = client
    original_download_paths = project.workflow._download_paths

    def non_bmp_overflow_paths(path, sku, transaction):
        _, final = original_download_paths(path, sku, transaction)
        parent_text = str(path)
        temp_name = f".{transaction['candidate']}.{'x' * 8}.download"
        filler_characters = 254 - len(parent_text) - 2 - len(temp_name)
        filler = "a" * (filler_characters - 10) + "😀" * 10
        candidate = path / filler / transaction["candidate"]
        rendered_temp = str(candidate.parent / temp_name)
        assert len(rendered_temp) == 254
        assert len(rendered_temp.encode("utf-16-le")) // 2 == 264
        return candidate, final

    monkeypatch.setattr(project.workflow, "_download_paths", non_bmp_overflow_paths)
    try:
        with pytest.raises(WorkflowError, match="路径过长") as error:
            project.workflow._download_and_validate(run, remote)
    finally:
        client.close()

    assert "F:\\" not in str(error.value)
    assert download_calls == []
    assert resolver_calls == []
    assert download_requests == []
    assert api_requests == []


def test_known_exclusive_candidate_collision_replans_and_retries_without_posts(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    collided = []

    def collide_once(url, target, root):
        if not collided:
            target.write_bytes(b"unowned collision evidence")
            collided.append(target)
            raise DownloadTargetExists()
        with target.open("xb") as stream:
            stream.write(project.client.download_payload)
        return target

    project.client.on_download = collide_once
    run = project.workflow.generate(
        "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
    )

    metadata = project.workflow._read_metadata(run_dir)
    transaction = metadata["download_transaction"]
    published_candidate_name = transaction["candidate"]
    assert len(project.client.download_calls) == 2
    assert published_candidate_name != collided[0].name
    assert collided[0].read_bytes() == b"unowned collision evidence"
    assert not (run_dir / published_candidate_name).exists()
    assert run.status is TaskStatus.COMPLETED
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1


def test_candidate_collision_retries_are_bounded_and_never_repeat_posts(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    attempts = []

    def always_collide(url, target, root):
        target.write_bytes(b"preserved collision evidence")
        attempts.append(target)
        raise DownloadTargetExists()

    project.client.on_download = always_collide
    with pytest.raises(WorkflowError, match="连续发生排他冲突"):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert len(attempts) == 8
    assert len({path.name for path in attempts}) == len(attempts)
    assert all(path.read_bytes() == b"preserved collision evidence" for path in attempts)
    assert len(project.client.create_element_calls) == 1
    assert len(project.client.create_video_calls) == 1


@pytest.mark.parametrize("point", ["planned", "downloaded", "validated", "renamed", "published"])
def test_download_transaction_crash_matrix_resumes_without_posts(project, monkeypatch, point):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    hit = {"value": False}
    original_write = project.workflow._write_metadata

    def crash_at_metadata(path, value, **kwargs):
        original_write(path, value, **kwargs)
        transaction = value.get("download_transaction")
        if not hit["value"] and isinstance(transaction, dict) and transaction.get("status") == point:
            hit["value"] = True
            raise SimulatedCrash()

    monkeypatch.setattr(project.workflow, "_write_metadata", crash_at_metadata)
    if point == "renamed":
        original_rename = os.rename

        def crash_after_rename(source, destination, *args, **kwargs):
            result = original_rename(source, destination, *args, **kwargs)
            if (
                not hit["value"]
                and Path(source).name.startswith(".c-")
                and Path(destination).name.endswith(".mp4")
                and not Path(destination).name.startswith(".c-")
            ):
                hit["value"] = True
                raise SimulatedCrash()
            return result

        monkeypatch.setattr(os, "rename", crash_after_rename)

    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )
    assert hit["value"]
    element_posts = len(project.client.create_element_calls)
    video_posts = len(project.client.create_video_calls)
    monkeypatch.undo()

    project.workflow.resume("KF1")

    assert len(project.client.create_element_calls) == element_posts
    assert len(project.client.create_video_calls) == video_posts
    assert project.store.load(run_dir).status is TaskStatus.COMPLETED
    assert (run_dir / f"KF1_{run_dir.name}.mp4").is_file()
