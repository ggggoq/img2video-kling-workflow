from __future__ import annotations

import json
import stat
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from kling_workflow.assets import PreparedAssets
from kling_workflow.client import NetworkUnknownOutcome, RemoteElement, RemoteTask, RemoteVideo
from kling_workflow.models import ProjectPaths, RunRecord, ShotPlan, TaskStatus
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX
from kling_workflow.task_store import TaskStore
from kling_workflow.video_analysis import AnalysisManifest, VideoMetadata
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
        return "fake-ak", "fake-sk"


class FakeValidator:
    def __init__(self):
        self.paths: list[Path] = []

    def __call__(self, path: Path):
        self.paths.append(Path(path))
        return {"valid": True, "duration_seconds": 8.0, "aspect_ratio": "9:16"}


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
        return self.element_query_response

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
            return self.on_query_video(task_id, external_task_id)
        return self.video_query_response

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
                sha256="a" * 64,
                backend_name="offline-fixture",
                frame_count=2,
                fps=1.0,
                width=600,
                height=900,
                duration_seconds=2.0,
                sample_timestamps=[0.0, 1.0],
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


def valid_shots(duration: int = 10):
    return [
        ShotPlan(
            1,
            duration,
            f"<<<element_1>>> 模特正面展示。{GARMENT_PROTECTION_SUFFIX}",
        )
    ]


def prepare_waiting(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)
    project.workflow.save_prompt(
        run_dir,
        {"动作顺序": "正面站立后缓慢转向侧面", "机位": {"景别": "全身"}},
        valid_shots(),
    )
    return run_dir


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


def test_save_prompt_persists_both_documents_and_the_exact_prompt_hash(project):
    run_dir = project.workflow.prepare("KF1")
    project.client.attach_run(run_dir)

    run = project.workflow.save_prompt(
        run_dir, {"动作顺序": "正面站立"}, valid_shots(9)
    )

    prompt = (run_dir / "可灵提示词.md").read_text(encoding="utf-8")
    assert "总时长：9 秒" in prompt
    assert run.prompt_sha256
    assert project.store.load(run_dir).prompt_sha256 == run.prompt_sha256
    assert project.store.load(run_dir).status is TaskStatus.WAITING_APPROVAL
    assert (run_dir / "动作分镜分析.md").is_file()


@pytest.mark.parametrize(
    ("analysis", "shots", "message"),
    [
        ("free text is not a structured analysis", valid_shots(), "结构化"),
        ({"动作": float("nan")}, valid_shots(), "结构"),
        ({"动作": "站立"}, valid_shots(11), "不超过 10 秒"),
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
        "video-task", "succeed", download_url="https://media.invalid/recovered.mp4"
    )
    project.workflow.resume("KF1")
    assert len(project.client.create_video_calls) == 1
    assert len(project.client.create_element_calls) == 1


def test_interrupted_download_recovery_validates_existing_file_without_redownload(project):
    run_dir = prepare_waiting(project)
    project.client.attach_run(run_dir)
    project.client.on_download = lambda url, target, root: (
        target.write_bytes(b"complete before crash"),
        (_ for _ in ()).throw(SimulatedCrash()),
    )[1]

    with pytest.raises(SimulatedCrash):
        project.workflow.generate(
            "KF1", project.store.load(run_dir).prompt_sha256, paid_confirmation=True
        )

    assert project.store.load(run_dir).status is TaskStatus.DOWNLOADING
    project.client.on_download = None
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
            "审核未通过；Bearer fake-ak eyJabcdefghijklmnopqrstuvwxyz.abcdef.ghijklmnop "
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
    assert "fake-ak" not in serialized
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

    def crash_once(path):
        calls["count"] += 1
        if calls["count"] == 1:
            raise SimulatedCrash()
        return {"valid": True, "duration_seconds": 8.0}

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
