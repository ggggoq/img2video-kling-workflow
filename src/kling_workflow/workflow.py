from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from .assets import (
    PreparedAssets,
    element_fingerprint,
    prepare_api_images,
    scan_sku_images,
)
from .client import (
    KlingError,
    NetworkUnknownOutcome,
    RemoteElement,
    RemoteTask,
    RemoteVideo,
)
from .models import ProjectPaths, RunRecord, ShotPlan, TaskStatus
from .prompting import PromptError, build_video_payload, prompt_sha256, render_prompt_markdown
from .task_store import TaskStore, _validate_sku_segment
from .video_analysis import AnalysisManifest, VideoAnalysisError, extract_analysis_manifest


_METADATA_NAME = "workflow.json"
_INPUT_NAME = "动作分镜分析-输入.json"
_ANALYSIS_NAME = "动作分镜分析.md"
_PROMPT_NAME = "可灵提示词.md"
_VIDEO_REPORT_NAME = "视频校验.json"
_CACHE_NAME = "element-cache.json"
_RUN_NAME = re.compile(r"^\d{8}-\d{6}$")
_JWT_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
_URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_BASE64_PATTERN = re.compile(
    r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{80,}={0,2}(?![A-Za-z0-9+/])"
)
_KEY_PATTERN = re.compile(
    r"(?i)\b(?:access[-_ ]?key|secret[-_ ]?key|api[-_ ]?key)\s*[:=]\s*[^\s,;]+"
)
_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_GLOBAL_LOCK_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.RLock] = {}


class WorkflowError(RuntimeError):
    """Safe, actionable errors raised by the local workflow coordinator."""


class ApprovalError(WorkflowError):
    """A generation request did not pass the current confirmation gate."""


class _SystemClock:
    @staticmethod
    def monotonic() -> float:
        return time.monotonic()

    @staticmethod
    def sleep(seconds: float) -> None:
        time.sleep(seconds)

    @staticmethod
    def now() -> datetime:
        return datetime.now(timezone.utc)

    @classmethod
    def now_iso(cls) -> str:
        return cls.now().isoformat()


class _UuidFactory:
    @staticmethod
    def new(kind: str, sku: str) -> str:
        return f"{kind}-{sku}-{uuid.uuid4()}"


class Workflow:
    """Coordinate offline preparation, explicit approval, and resumable Kling tasks."""

    def __init__(
        self,
        paths: ProjectPaths,
        store: TaskStore | None = None,
        credential_store: object | None = None,
        client: object | None = None,
        *,
        clock: object | None = None,
        ids: object | None = None,
        validator: Callable[[Path], object] | object | None = None,
        video_analyzer: Callable[..., AnalysisManifest] | None = None,
        poll_interval_seconds: float = 10,
        poll_timeout_seconds: float = 1800,
    ) -> None:
        if poll_interval_seconds <= 0 or poll_timeout_seconds <= 0:
            raise ValueError("轮询间隔和截止时间必须大于 0")
        self.paths = paths
        self.store = store or TaskStore(paths)
        self.credential_store = credential_store
        self.client = client
        self.clock = clock or _SystemClock()
        self.ids = ids or _UuidFactory()
        self.validator = validator
        self._sensitive_values: set[str] = set()
        self.video_analyzer = video_analyzer or extract_analysis_manifest
        self.poll_interval_seconds = float(poll_interval_seconds)
        self.poll_timeout_seconds = float(poll_timeout_seconds)

    def prepare(self, sku: str) -> Path:
        """Create an offline run, prepare local derivatives, and record video inputs."""
        _validate_sku_segment(sku)
        self._check_project_paths()
        sku_source = self.paths.root / "02款号参考图" / sku
        video_source = self.paths.root / "01效果参考视频"
        self._require_safe_source_directory(sku_source, "款号参考图")
        self._require_safe_source_directory(video_source, "效果参考视频")
        self._check_source_children(sku_source)
        assets = scan_sku_images(self.paths, sku)
        video_paths = self._reference_videos(video_source)
        if not video_paths:
            raise WorkflowError("效果参考视频目录中没有 MP4 或 MOV 文件")

        try:
            run = self.store.create_run(sku, now=self._now())
        except Exception:
            # Filesystem exceptions can include absolute paths and platform-specific
            # details. The user only needs the safe outcome; retain no raw exception.
            raise WorkflowError("无法创建新的任务目录") from None
        run_dir = Path(run.run_dir)
        try:
            self._assert_safe_run_dir(run_dir, sku)
            prepared = prepare_api_images(assets, run_dir)
            manifest = self.video_analyzer(video_paths, run_dir)
            if not isinstance(manifest, AnalysisManifest):
                raise WorkflowError("参考视频分析器返回的数据结构无效")
            payload = self._prepared_payload(prepared, manifest)
            self._write_exclusive(run_dir / _INPUT_NAME, _json_bytes(payload))
            self._write_metadata(
                run_dir,
                {
                    "schema_version": 1,
                    "sku": sku,
                    "stage": "analysis",
                    "element_fingerprint": element_fingerprint(prepared),
                    "prepared": self._prepared_record(prepared),
                    "video_manifest": manifest.to_dict(),
                    "shots": None,
                    "analysis": None,
                },
                create=True,
            )
        except WorkflowError:
            raise
        except (OSError, ValueError, VideoAnalysisError, PromptError) as exc:
            raise WorkflowError(_safe_text(str(exc)) or "离线素材准备失败") from None
        except Exception as exc:
            raise WorkflowError(f"离线素材准备失败（{type(exc).__name__}）") from None
        return run_dir

    def save_prompt(
        self,
        run_dir: str | Path,
        analysis: object,
        shots: Sequence[ShotPlan],
    ) -> RunRecord:
        run_path = self._assert_safe_run_dir(Path(run_dir))
        with _locked(run_path / ".workflow.lock"):
            run = self._load_run(run_path)
            metadata = self._read_metadata(run_path)
            if run.status is not TaskStatus.ANALYZING:
                if run.status is TaskStatus.WAITING_APPROVAL:
                    expected = self._render_saved_prompt(run, metadata)
                    if _same_file_bytes(run_path / _PROMPT_NAME, expected.encode("utf-8")):
                        return run
                raise WorkflowError("只有分析中的任务可以保存提示词；已有任务内容不会被覆盖")
            if not isinstance(analysis, Mapping) or not analysis:
                raise WorkflowError("动作与镜头分析必须是非空结构化字段映射")
            try:
                analysis_bytes = _json_bytes(dict(analysis))
                parsed_analysis = json.loads(analysis_bytes.decode("utf-8"))
                prompt_markdown = render_prompt_markdown(
                    shots,
                    duration=sum(shot.duration for shot in shots)
                    if isinstance(shots, Sequence) and all(isinstance(shot, ShotPlan) for shot in shots)
                    else None,
                    sku=run.sku,
                    analysis=parsed_analysis,
                )
            except (PromptError, TypeError, ValueError, OverflowError) as exc:
                raise WorkflowError(_safe_text(str(exc)) or "分镜或结构化分析无效") from None
            if metadata.get("sku") != run.sku or metadata.get("stage") != "analysis":
                raise WorkflowError("任务分析记录不完整或款号不匹配")
            manifest = metadata.get("video_manifest")
            if not isinstance(manifest, Mapping) or manifest.get("status") != "ready":
                raise WorkflowError("参考视频未全部成功离线分析，不能保存待确认提示词")

            analysis_markdown = _render_analysis_markdown(parsed_analysis)
            self._write_exclusive_group(
                (
                    (run_path / _ANALYSIS_NAME, analysis_markdown.encode("utf-8")),
                    (run_path / _PROMPT_NAME, prompt_markdown.encode("utf-8")),
                )
            )
            metadata.update(
                {
                    "stage": "waiting_approval",
                    "analysis": parsed_analysis,
                    "shots": [
                        {"index": shot.index, "duration": shot.duration, "prompt": shot.prompt}
                        for shot in shots
                    ],
                }
            )
            self._write_metadata(run_path, metadata)
            return self._update_run(
                run_path,
                status=TaskStatus.WAITING_APPROVAL,
                prompt_sha256=prompt_sha256(prompt_markdown),
            )

    def generate(
        self,
        sku: str,
        prompt_sha: str,
        paid_confirmation: bool,
    ) -> RunRecord:
        if paid_confirmation is not True:
            raise ApprovalError("缺少用户当前明确的开始生成确认")
        run_dir = self._find_unique_waiting_run(sku)
        with _locked(run_dir / ".workflow.lock"):
            current = self._find_unique_waiting_run(sku)
            if current != run_dir:
                raise ApprovalError("该款号的待确认任务已发生变化，请重新显示并确认")
            run = self._load_run(run_dir)
            if run.status is not TaskStatus.WAITING_APPROVAL:
                raise ApprovalError("该任务不是等待确认状态")
            if (
                not isinstance(prompt_sha, str)
                or not isinstance(run.prompt_sha256, str)
                or not hmac.compare_digest(run.prompt_sha256, prompt_sha)
            ):
                raise ApprovalError("提示词版本不一致，请重新显示并确认")
            metadata = self._read_metadata(run_dir)
            self._verify_saved_prompt(run, metadata)
            prepared = self._prepare_current_assets(run, metadata)
            self._read_credentials_if_configured()

            run = self._update_run(run_dir, status=TaskStatus.APPROVED)
            metadata.update({"stage": "approved", "approved_at": self._now_iso()})
            self._write_metadata(run_dir, metadata)

            try:
                element = self._confirmed_cached_element(run, metadata)
                if element is None:
                    if run.element_external_id:
                        element = self._query_element_external(run, run.element_external_id)
                        run = self._persist_element_task(run, element)
                        element = self._poll_element(run, element)
                    else:
                        external_id = self._new_external_id("element", sku)
                        run = self._update_run(
                            run_dir,
                            status=TaskStatus.ELEMENT_SUBMITTING,
                            element_external_id=external_id,
                        )
                        metadata.update({"stage": "element_submitting"})
                        self._write_metadata(run_dir, metadata)
                        remote = self._create_or_recover_element(run, prepared, external_id)
                        run = self._persist_element_task(run, remote)
                        element = self._poll_element(run, remote)
                else:
                    run = self._persist_element_task(run, element)

                if element.status != "succeed" or not self._valid_element_id(element.element_id):
                    raise WorkflowError("可灵元素尚未完成，任务保留待续查；不会重复提交")
                self._cache_element(run, metadata, element)
                metadata.update(
                    {
                        "stage": "element_ready",
                        "element_id": element.element_id,
                        "element_task_id": self._safe_remote_identifier(element.task_id),
                    }
                )
                self._write_metadata(run_dir, metadata)
                return self._submit_video(run, metadata, prepared, element)
            except WorkflowError:
                raise
            except Exception as exc:
                raise WorkflowError(f"工作流处理中断（{type(exc).__name__}）；任务可继续查询") from None

    def resume(self, sku: str) -> RunRecord:
        run_dir = self._find_latest_run(sku)
        if run_dir is None:
            raise WorkflowError("该款号没有可续查的本地任务")
        with _locked(run_dir / ".workflow.lock"):
            latest = self._find_latest_run(sku)
            if latest != run_dir:
                raise WorkflowError("续查期间出现了更新任务，请重新选择该款号最近任务")
            run = self._load_run(run_dir)
            metadata = self._read_metadata(run_dir)
            if run.status in {TaskStatus.COMPLETED, TaskStatus.FAILED}:
                return run
            if run.status is TaskStatus.WAITING_APPROVAL:
                return run
            if run.status is TaskStatus.ANALYZING:
                return run
            if run.status is TaskStatus.APPROVED and not run.element_external_id:
                raise WorkflowError("已确认但尚无远程任务标识；请人工处理，本程序不会自动提交")

            stage = metadata.get("stage")
            if run.element_external_id and not run.element_task_id and not run.video_external_id:
                element = self._query_element_external(run, run.element_external_id)
                run = self._persist_element_task(run, element)
                element = self._poll_element(run, element)
                if element.status == "succeed" and self._valid_element_id(element.element_id):
                    self._cache_element(run, metadata, element)
                    metadata.update(
                        {
                            "stage": "element_ready",
                            "element_id": element.element_id,
                            "element_task_id": self._safe_remote_identifier(element.task_id),
                        }
                    )
                    self._write_metadata(run_dir, metadata)
                return self.store.load(run_dir)
            if run.element_task_id and stage in {
                "element_submitting",
                "element_processing",
                "element_ready",
                "element_timed_out",
            } and not run.video_external_id:
                element = self._query_element_task(run, run.element_task_id)
                element = self._poll_element(run, element)
                if element.status == "succeed" and self._valid_element_id(element.element_id):
                    self._cache_element(run, metadata, element)
                    metadata.update({"stage": "element_ready", "element_id": element.element_id})
                    self._write_metadata(run_dir, metadata)
                return self.store.load(run_dir)

            if run.video_external_id and not run.video_task_id:
                remote_video = self._query_video_external(run, run.video_external_id)
                run = self._persist_video_task(run, remote_video)
                return self._poll_download_and_validate(run, remote_video)
            if run.video_task_id:
                remote_video = self._query_video_task(run, run.video_task_id)
                return self._poll_download_and_validate(run, remote_video)
            if run.status is TaskStatus.TIMED_OUT:
                raise WorkflowError("超时任务缺少可查询的远程任务标识；请人工处理")
            raise WorkflowError("当前任务没有安全的只读续查路径；不会创建新任务")

    def _submit_video(
        self,
        run: RunRecord,
        metadata: dict[str, object],
        prepared: PreparedAssets,
        element: RemoteElement,
    ) -> RunRecord:
        if run.video_external_id:
            remote = self._query_video_external(run, run.video_external_id)
            run = self._persist_video_task(run, remote)
            return self._poll_download_and_validate(run, remote)

        external_id = self._new_external_id("video", run.sku)
        try:
            payload = build_video_payload(
                prepared,
                self._saved_shots(metadata),
                int(element.element_id),
                external_id,
            )
        except (PromptError, OSError, ValueError, TypeError) as exc:
            raise WorkflowError(_safe_text(str(exc)) or "无法构造可灵视频请求") from None
        run = self._update_run(
            run.run_dir,
            status=TaskStatus.VIDEO_SUBMITTING,
            video_external_id=external_id,
            element_task_id=self._safe_remote_identifier(element.task_id),
        )
        metadata.update({"stage": "video_submitting"})
        self._write_metadata(run.run_dir, metadata)
        try:
            remote = self._client().create_video(payload)
        except NetworkUnknownOutcome:
            remote = self._query_video_external(run, external_id, unknown_outcome=True)
        except Exception as exc:
            self._fail_safely(run, metadata, "video_post", exc)
            raise WorkflowError(f"可灵视频创建失败（{type(exc).__name__}）；不会自动重试") from None
        run = self._persist_video_task(run, remote)
        return self._poll_download_and_validate(run, remote)

    def _create_or_recover_element(
        self, run: RunRecord, prepared: PreparedAssets, external_id: str
    ) -> RemoteElement:
        try:
            remote = self._client().create_element(prepared, run.sku, external_id)
        except NetworkUnknownOutcome:
            return self._query_element_external(run, external_id, unknown_outcome=True)
        except Exception as exc:
            self._fail_safely(run, self._read_metadata(run.run_dir), "element_post", exc)
            raise WorkflowError(f"可灵元素创建失败（{type(exc).__name__}）；不会自动重试") from None
        return self._as_element(remote)

    def _query_element_external(
        self, run: RunRecord, external_id: str, *, unknown_outcome: bool = False
    ) -> RemoteElement:
        try:
            remote = self._client().query_element(external_task_id=external_id)
        except Exception as exc:
            if self._is_not_found(exc):
                raise WorkflowError(
                    "可灵未找到已提交元素；为避免重复付费，请人工处理，不会再次提交"
                ) from None
            raise WorkflowError("无法安全查询可灵元素；保留 external_task_id 供后续续查") from None
        if not isinstance(remote, RemoteElement):
            remote = self._as_element(remote)
        return remote

    def _query_element_task(self, run: RunRecord, task_id: str) -> RemoteElement:
        try:
            remote = self._client().query_element(task_id=task_id)
        except Exception:
            raise WorkflowError("无法安全查询可灵元素任务；保留本地状态供后续续查") from None
        return remote if isinstance(remote, RemoteElement) else self._as_element(remote)

    def _confirmed_cached_element(
        self, run: RunRecord, metadata: dict[str, object]
    ) -> RemoteElement | None:
        fingerprint = metadata.get("element_fingerprint")
        if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            raise WorkflowError("任务缺少有效素材指纹，不能安全提交")
        entries = self._read_cache(fingerprint)
        for entry in entries:
            try:
                remote = self._client().query_element(task_id=entry["task_id"])
            except Exception as exc:
                if self._is_not_found(exc):
                    continue
                raise WorkflowError("无法确认缓存元素状态；为避免重复付费，已停止") from None
            if (
                isinstance(remote, RemoteElement)
                and remote.status == "succeed"
                and remote.element_id == entry["element_id"]
                and self._valid_element_id(remote.element_id)
            ):
                return remote
            if isinstance(remote, RemoteElement) and remote.status in {"failed", "succeed"}:
                continue
            if isinstance(remote, RemoteElement):
                run = self._update_run(
                    run.run_dir,
                    status=TaskStatus.ELEMENT_PROCESSING,
                    element_task_id=self._safe_remote_identifier(remote.task_id),
                )
                metadata.update({"stage": "element_processing"})
                self._write_metadata(run.run_dir, metadata)
                remote = self._poll_element(run, remote)
                if remote.status == "succeed" and remote.element_id == entry["element_id"]:
                    return remote
                if remote.status != "failed":
                    raise WorkflowError("缓存元素仍在处理中；为避免重复付费，已停止")
        return None

    def _poll_element(self, run: RunRecord, initial: RemoteElement | RemoteTask) -> RemoteElement:
        remote = self._as_element(initial)
        deadline = self._monotonic() + self.poll_timeout_seconds
        while remote.status not in {"succeed", "failed"}:
            if self._monotonic() >= deadline:
                self._mark_timed_out(run, "element")
                return remote
            self._sleep(min(self.poll_interval_seconds, deadline - self._monotonic()))
            if run.element_task_id:
                remote = self._query_element_task(run, run.element_task_id)
            elif run.element_external_id:
                remote = self._query_element_external(run, run.element_external_id)
            else:
                raise WorkflowError("元素任务缺少可查询的远程标识")
            run = self._update_run(
                run.run_dir,
                status=TaskStatus.ELEMENT_PROCESSING,
                element_task_id=self._safe_remote_identifier(remote.task_id),
            )
            if self._monotonic() >= deadline and remote.status not in {"succeed", "failed"}:
                self._mark_timed_out(run, "element")
                return remote
        if remote.status == "failed":
            self._record_remote_failure(run, remote, "element")
            return remote
        if not self._valid_element_id(remote.element_id):
            raise WorkflowError("可灵元素任务已成功，但缺少有效 element_id")
        return remote

    def _persist_element_task(self, run: RunRecord, remote: RemoteTask) -> RunRecord:
        task_id = self._safe_remote_identifier(remote.task_id)
        if task_id is None:
            raise WorkflowError("可灵元素响应缺少安全任务编号；保留 external_task_id")
        if remote.external_task_id and remote.external_task_id != run.element_external_id:
            raise WorkflowError("可灵元素响应编号与本地 external_task_id 不一致")
        run = self._update_run(
            run.run_dir,
            status=TaskStatus.ELEMENT_PROCESSING,
            element_task_id=task_id,
        )
        metadata = self._read_metadata(run.run_dir)
        metadata.update({"stage": "element_processing"})
        self._write_metadata(run.run_dir, metadata)
        return run

    def _persist_video_task(self, run: RunRecord, remote: RemoteTask) -> RunRecord:
        task_id = self._safe_remote_identifier(remote.task_id)
        if task_id is None:
            raise WorkflowError("可灵视频响应缺少安全任务编号；保留 external_task_id")
        if remote.external_task_id and remote.external_task_id != run.video_external_id:
            raise WorkflowError("可灵视频响应编号与本地 external_task_id 不一致")
        run = self._update_run(
            run.run_dir,
            status=TaskStatus.VIDEO_PROCESSING,
            video_task_id=task_id,
        )
        metadata = self._read_metadata(run.run_dir)
        metadata.update({"stage": "video_processing"})
        self._write_metadata(run.run_dir, metadata)
        return run

    def _poll_download_and_validate(
        self, run: RunRecord, initial: RemoteTask | RemoteVideo
    ) -> RunRecord:
        remote = self._as_video(initial)
        deadline = self._monotonic() + self.poll_timeout_seconds
        while remote.status not in {"succeed", "failed"}:
            if self._monotonic() >= deadline:
                self._mark_timed_out(run, "video")
                return self.store.load(run.run_dir)
            self._sleep(min(self.poll_interval_seconds, deadline - self._monotonic()))
            if run.video_task_id:
                remote = self._query_video_task(run, run.video_task_id)
            elif run.video_external_id:
                remote = self._query_video_external(run, run.video_external_id)
            else:
                raise WorkflowError("视频任务缺少可查询的远程标识")
            run = self._update_run(
                run.run_dir,
                status=TaskStatus.VIDEO_PROCESSING,
                video_task_id=self._safe_remote_identifier(remote.task_id),
            )
            if self._monotonic() >= deadline and remote.status not in {"succeed", "failed"}:
                self._mark_timed_out(run, "video")
                return self.store.load(run.run_dir)
        if remote.status == "failed":
            return self._record_remote_failure(run, remote, "video")
        if not isinstance(remote, RemoteVideo) or not remote.download_url:
            raise WorkflowError("可灵视频已成功，但没有安全的本地下载结果")
        return self._download_and_validate(run, remote)

    def _download_and_validate(self, run: RunRecord, remote: RemoteVideo) -> RunRecord:
        target = run.run_dir / f"{run.sku}_{run.run_dir.name}.mp4"
        self._assert_safe_run_dir(run.run_dir, run.sku)
        _reject_reparse_components(target)
        metadata = self._read_metadata(run.run_dir)
        if target.exists() and not metadata.get("download_started"):
            raise WorkflowError(f"视频输出已存在，已保留原文件：{target.name}")
        metadata.update({"stage": "download", "download_started": True})
        self._write_metadata(run.run_dir, metadata)
        run = self._update_run(run.run_dir, status=TaskStatus.DOWNLOADING)
        try:
            if not target.exists():
                self._client().download(
                    remote.download_url,
                    target,
                    allowed_root=self.paths.results,
                )
            self._assert_regular_output(target, run.run_dir)
            validation = self._validate_video(target)
            report = {
                "validated": True,
                "size_bytes": target.stat().st_size,
                "sha256": _sha256_file(target),
                "validation": validation,
            }
            self._write_exclusive(run.run_dir / _VIDEO_REPORT_NAME, _json_bytes(report))
            metadata.update(
                {
                    "stage": "complete",
                    "video_report": report,
                    "remote_result": self._safe_remote_fields(remote),
                }
            )
            self._write_metadata(run.run_dir, metadata)
            return self._update_run(run.run_dir, status=TaskStatus.COMPLETED)
        except WorkflowError as exc:
            raise WorkflowError(
                f"下载或校验失败（{type(exc).__name__}）；可用只读续查继续"
            ) from None
        except Exception as exc:
            metadata.update({"stage": "download", "last_error_type": type(exc).__name__})
            self._write_metadata(run.run_dir, metadata)
            raise WorkflowError(f"下载或校验失败（{type(exc).__name__}）；可用只读续查继续") from None

    def _validate_video(self, path: Path) -> object:
        if self.validator is None:
            # Task 6 supplies the decoder/geometry validator. Task 5 still verifies
            # that a nonempty regular file was downloaded and records its digest.
            return {"nonempty_regular_file": True, "media_decode": "pending Task 6"}
        try:
            if callable(self.validator):
                value = self.validator(path)
            else:
                validate = getattr(self.validator, "validate", None)
                if not callable(validate):
                    raise TypeError("validator must be callable")
                value = validate(path)
        except Exception as exc:
            raise WorkflowError(f"本地视频校验失败（{type(exc).__name__}）") from None
        if value is False:
            raise WorkflowError("本地视频校验失败")
        try:
            return _json_safe_value(value)
        except (TypeError, ValueError, OverflowError):
            raise WorkflowError("视频校验器返回了无法安全保存的数据") from None

    def _query_video_external(
        self, run: RunRecord, external_id: str, *, unknown_outcome: bool = False
    ) -> RemoteVideo:
        try:
            query_by_external = getattr(self._client(), "query_video_by_external_id", None)
            if callable(query_by_external):
                remote = query_by_external(external_id)
            else:
                remote = self._client().query_video(external_task_id=external_id)
        except Exception as exc:
            if self._is_not_found(exc):
                raise WorkflowError(
                    "可灵未找到该 external_task_id；为避免重复付费，请人工处理，不会再次提交"
                ) from None
            raise WorkflowError("无法安全查询可灵视频任务；保留 external_task_id 供后续续查") from None
        return self._as_video(remote)

    def _query_video_task(self, run: RunRecord, task_id: str) -> RemoteVideo:
        try:
            remote = self._client().query_video(task_id=task_id)
        except Exception:
            raise WorkflowError("无法安全查询可灵视频任务；保留本地状态供后续续查") from None
        return self._as_video(remote)

    def _record_remote_failure(
        self, run: RunRecord, remote: RemoteTask, stage: str
    ) -> RunRecord:
        metadata = self._read_metadata(run.run_dir)
        metadata.update(
            {
                "stage": f"{stage}_failed",
                "remote_error": self._safe_remote_fields(remote),
            }
        )
        self._write_metadata(run.run_dir, metadata)
        return self._update_run(run.run_dir, status=TaskStatus.FAILED)

    def _fail_safely(
        self,
        run: RunRecord,
        metadata: dict[str, object],
        stage: str,
        error: Exception,
    ) -> None:
        request_id = _safe_identifier(getattr(error, "request_id", None))
        metadata.update(
            {
                "stage": f"{stage}_failed",
                "remote_error": {
                    "error_type": type(error).__name__,
                    "request_id": request_id,
                },
            }
        )
        self._write_metadata(run.run_dir, metadata)
        self._update_run(run.run_dir, status=TaskStatus.FAILED)

    def _mark_timed_out(self, run: RunRecord, stage: str) -> None:
        metadata = self._read_metadata(run.run_dir)
        metadata.update({"stage": f"{stage}_timed_out"})
        self._write_metadata(run.run_dir, metadata)
        self._update_run(run.run_dir, status=TaskStatus.TIMED_OUT)

    def _cache_element(
        self, run: RunRecord, metadata: dict[str, object], element: RemoteElement
    ) -> None:
        fingerprint = metadata.get("element_fingerprint")
        task_id = self._safe_remote_identifier(element.task_id)
        element_id = element.element_id
        if (
            not isinstance(fingerprint, str)
            or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
            or task_id is None
            or not self._valid_element_id(element_id)
        ):
            raise WorkflowError("无法安全保存已确认的服装元素缓存")
        cache_path = self.paths.results / _CACHE_NAME
        self._check_output_parent(self.paths.results)
        with _locked(self.paths.results / ".element-cache.lock"):
            current = self._read_cache_document(cache_path)
            entries = current.setdefault(fingerprint, [])
            if not isinstance(entries, list):
                raise WorkflowError("元素缓存结构冲突，已保留原文件")
            candidate = {"element_id": element_id, "task_id": task_id}
            if candidate in entries:
                return
            entries.append(candidate)
            encoded = _json_bytes(current)
            if cache_path.exists():
                self._atomic_replace(cache_path, encoded)
            else:
                self._write_exclusive(cache_path, encoded)

    def _read_cache(self, fingerprint: str) -> list[dict[str, object]]:
        document = self._read_cache_document(self.paths.results / _CACHE_NAME)
        if not document:
            return []
        raw = document.get(fingerprint, [])
        if not isinstance(raw, list):
            raise WorkflowError("元素缓存结构无效；为避免重复付费，已停止")
        entries: list[dict[str, object]] = []
        for item in raw:
            if (
                not isinstance(item, Mapping)
                or not self._valid_element_id(item.get("element_id"))
                or self._safe_remote_identifier(item.get("task_id")) is None
            ):
                raise WorkflowError("元素缓存条目无效；为避免重复付费，已停止")
            entries.append(
                {"element_id": item["element_id"], "task_id": str(item["task_id"])}
            )
        return entries

    def _read_cache_document(self, path: Path) -> dict[str, object]:
        _reject_reparse_components(path)
        if not path.exists():
            return {}
        self._assert_regular_file(path)
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise WorkflowError("元素缓存无法安全读取；为避免覆盖原内容，已停止") from None
        if not isinstance(document, dict):
            raise WorkflowError("元素缓存结构无效；为避免覆盖原内容，已停止")
        for key, value in document.items():
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
                raise WorkflowError("元素缓存键无效；为避免覆盖原内容，已停止")
            if not isinstance(value, list):
                raise WorkflowError("元素缓存条目无效；为避免覆盖原内容，已停止")
            for item in value:
                if (
                    not isinstance(item, Mapping)
                    or set(item) != {"element_id", "task_id"}
                    or not self._valid_element_id(item.get("element_id"))
                    or self._safe_remote_identifier(item.get("task_id")) is None
                ):
                    raise WorkflowError("元素缓存条目无效；为避免覆盖原内容，已停止")
        return document

    def _read_credentials_if_configured(self) -> None:
        if self.credential_store is None:
            return
        read = getattr(self.credential_store, "read", None)
        if not callable(read):
            raise WorkflowError("凭据读取器配置无效")
        try:
            values = read()
        except Exception as exc:
            raise WorkflowError(f"可灵凭据不可用（{type(exc).__name__}）") from None
        finally:
            if "values" in locals():
                if isinstance(values, (tuple, list)):
                    self._sensitive_values.update(
                        item for item in values if isinstance(item, str) and item
                    )
                del values

    def _prepare_current_assets(self, run: RunRecord, metadata: dict[str, object]) -> PreparedAssets:
        source = self.paths.root / "02款号参考图" / run.sku
        self._require_safe_source_directory(source, "款号参考图")
        self._check_source_children(source)
        try:
            assets = scan_sku_images(self.paths, run.sku)
            prepared = prepare_api_images(assets, run.run_dir)
        except Exception as exc:
            raise WorkflowError(_safe_text(str(exc)) or "无法核对本次款号素材") from None
        expected = metadata.get("element_fingerprint")
        actual = element_fingerprint(prepared)
        if not isinstance(expected, str) or not hmac.compare_digest(expected, actual):
            raise WorkflowError("款号参考图自分析后发生变化，请重新离线分析并确认")
        return prepared

    def _verify_saved_prompt(self, run: RunRecord, metadata: dict[str, object]) -> None:
        if metadata.get("sku") != run.sku or metadata.get("stage") != "waiting_approval":
            raise ApprovalError("任务不是完整的待确认记录")
        prompt = self._render_saved_prompt(run, metadata)
        expected_sha = prompt_sha256(prompt)
        actual_file = run.run_dir / _PROMPT_NAME
        if not _same_file_bytes(actual_file, prompt.encode("utf-8")):
            raise ApprovalError("本地提示词文件与保存版本不一致，请重新确认")
        if not isinstance(run.prompt_sha256, str) or not hmac.compare_digest(
            run.prompt_sha256, expected_sha
        ):
            raise ApprovalError("提示词版本不一致，请重新显示并确认")

    def _render_saved_prompt(self, run: RunRecord, metadata: dict[str, object]) -> str:
        analysis = metadata.get("analysis")
        if not isinstance(analysis, Mapping):
            raise WorkflowError("待确认任务缺少结构化动作分析")
        shots = self._saved_shots(metadata)
        try:
            return render_prompt_markdown(
                shots,
                duration=sum(shot.duration for shot in shots),
                sku=run.sku,
                analysis=analysis,
            )
        except (PromptError, TypeError, ValueError) as exc:
            raise WorkflowError(_safe_text(str(exc)) or "待确认分镜结构无效") from None

    def _saved_shots(self, metadata: Mapping[str, object]) -> list[ShotPlan]:
        rows = metadata.get("shots")
        if not isinstance(rows, list) or not rows:
            raise WorkflowError("待确认任务缺少分镜内容")
        try:
            shots = [
                ShotPlan(index=row["index"], duration=row["duration"], prompt=row["prompt"])
                for row in rows
                if isinstance(row, Mapping)
            ]
        except (KeyError, TypeError, ValueError):
            raise WorkflowError("待确认分镜记录无效") from None
        if len(shots) != len(rows):
            raise WorkflowError("待确认分镜记录无效")
        return shots

    def _prepared_payload(
        self, prepared: PreparedAssets, manifest: AnalysisManifest
    ) -> dict[str, object]:
        return {
            "schema_version": 1,
            "sku": prepared.sku,
            "element_fingerprint": element_fingerprint(prepared),
            "prepared": self._prepared_record(prepared),
            "video_manifest": manifest.to_dict(),
        }

    def _prepared_record(self, prepared: PreparedAssets) -> dict[str, object]:
        def item(image):
            return {
                "source": self._relative_project_path(image.source),
                "api_path": self._relative_run_path(image.api_path, image.api_path.parents[1]),
                "role": image.role,
                "source_sha256": image.source_sha256,
                "derived_sha256": image.derived_sha256,
            }

        return {
            "frontal": item(prepared.frontal),
            "references": [item(image) for image in prepared.references],
            "first_frame": prepared.first_frame.name,
        }

    def _relative_project_path(self, path: Path) -> str:
        resolved_root = self.paths.root.resolve(strict=True)
        resolved_path = Path(path).resolve(strict=True)
        try:
            return resolved_path.relative_to(resolved_root).as_posix()
        except ValueError:
            raise WorkflowError("源素材路径超出项目目录") from None

    @staticmethod
    def _relative_run_path(path: Path, run_dir: Path) -> str:
        try:
            return path.resolve(strict=True).relative_to(run_dir.resolve(strict=True)).as_posix()
        except (OSError, ValueError):
            raise WorkflowError("衍生素材路径超出当前任务目录") from None

    def _render_analysis_markdown(self, analysis: Mapping[str, object]) -> str:
        return _render_analysis_markdown(analysis)

    def _reference_videos(self, directory: Path) -> list[Path]:
        try:
            paths = sorted(
                (
                    entry
                    for entry in directory.iterdir()
                    if entry.is_file() and entry.suffix.lower() in {".mp4", ".mov"}
                ),
                key=lambda path: (path.name.casefold(), path.name),
            )
        except OSError:
            raise WorkflowError("无法读取效果参考视频目录") from None
        for path in paths:
            _reject_reparse_components(path)
            if not path.is_file():
                raise WorkflowError("效果参考视频必须是普通本地文件")
            self._require_within(path, directory)
        return paths

    def _check_project_paths(self) -> None:
        _reject_reparse_components(self.paths.root)
        _reject_reparse_components(self.paths.results)
        try:
            resolved_root = self.paths.root.resolve(strict=True)
            resolved_results = self.paths.results.resolve(strict=False)
            resolved_results.relative_to(resolved_root)
        except (OSError, ValueError):
            raise WorkflowError("项目结果目录超出项目根目录或无法安全解析") from None

    def _check_output_parent(self, path: Path) -> None:
        _reject_reparse_components(path)
        try:
            root = self.paths.root.resolve(strict=True)
            resolved = path.resolve(strict=False)
            resolved.relative_to(root)
        except (OSError, ValueError):
            raise WorkflowError("输出路径超出项目根目录") from None

    def _require_safe_source_directory(self, path: Path, label: str) -> None:
        _reject_reparse_components(path)
        try:
            resolved_root = self.paths.root.resolve(strict=True)
            resolved_path = path.resolve(strict=True)
            resolved_path.relative_to(resolved_root)
        except (OSError, ValueError):
            raise WorkflowError(f"{label}目录不存在或超出项目根目录") from None
        if not path.is_dir():
            raise WorkflowError(f"{label}路径不是文件夹")

    def _check_source_children(self, directory: Path) -> None:
        _reject_reparse_components(directory)
        for child in directory.iterdir():
            _reject_reparse_components(child)
            try:
                resolved_child = child.resolve(strict=True)
                resolved_parent = directory.resolve(strict=True)
                resolved_child.relative_to(resolved_parent)
            except (OSError, ValueError):
                raise WorkflowError("源素材路径链接或逃逸出原始素材目录") from None
            if child.is_dir():
                for nested in child.iterdir():
                    _reject_reparse_components(nested)
                    try:
                        nested.resolve(strict=True).relative_to(resolved_parent)
                    except (OSError, ValueError):
                        raise WorkflowError("源素材路径链接或逃逸出原始素材目录") from None

    @staticmethod
    def _require_within(path: Path, root: Path) -> None:
        try:
            Path(path).resolve(strict=True).relative_to(Path(root).resolve(strict=True))
        except (OSError, ValueError):
            raise WorkflowError("源素材路径超出允许目录") from None

    def _find_unique_waiting_run(self, sku: str) -> Path:
        latest = self._find_latest_run(sku)
        if latest is None:
            raise ApprovalError("该款号没有等待确认的任务")
        if self._load_run(latest).status is not TaskStatus.WAITING_APPROVAL:
            raise ApprovalError("该任务不是等待确认状态")
        waiting: list[Path] = []
        sku_dir = self.paths.results / sku
        for candidate in self._run_directories(sku_dir):
            run = self._load_run(candidate)
            if run.status is TaskStatus.WAITING_APPROVAL:
                waiting.append(candidate)
        if len(waiting) != 1 or waiting[0] != latest:
            raise ApprovalError("该款号必须只有一份最新的等待确认任务")
        return latest

    def _find_latest_run(self, sku: str) -> Path | None:
        try:
            _validate_sku_segment(sku)
        except (TypeError, ValueError):
            raise WorkflowError("款号必须是有效的 Windows 单级目录名") from None
        self._check_project_paths()
        sku_dir = self.paths.results / sku
        _reject_reparse_components(sku_dir)
        if not sku_dir.exists():
            return None
        if not sku_dir.is_dir():
            raise WorkflowError("款号任务路径不是文件夹")
        runs = self._run_directories(sku_dir)
        return runs[-1] if runs else None

    def _run_directories(self, sku_dir: Path) -> list[Path]:
        try:
            candidates = sorted(
                (
                    path
                    for path in sku_dir.iterdir()
                    if _RUN_NAME.fullmatch(path.name) and path.is_dir()
                ),
                key=lambda path: path.name,
            )
        except OSError:
            raise WorkflowError("无法读取款号任务目录") from None
        result: list[Path] = []
        for path in candidates:
            self._assert_safe_run_dir(path, sku_dir.name)
            result.append(path)
        return result

    def _assert_safe_run_dir(self, run_dir: Path, sku: str | None = None) -> Path:
        path = Path(run_dir)
        if ".." in path.parts:
            raise WorkflowError("任务路径包含父目录跳转")
        _reject_reparse_components(path)
        _reject_reparse_components(self.paths.results)
        try:
            results = self.paths.results.resolve(strict=True)
            resolved = path.resolve(strict=True)
            relative = resolved.relative_to(results)
        except (OSError, ValueError):
            raise WorkflowError("任务路径超出项目 03生成结果 目录或不存在") from None
        if len(relative.parts) != 2 or not _RUN_NAME.fullmatch(relative.parts[1]):
            raise WorkflowError("任务路径必须是款号下的时间戳目录")
        if sku is not None and relative.parts[0] != sku:
            raise WorkflowError("任务路径与款号不匹配")
        self._assert_regular_file(path / "任务记录.json")
        return path

    def _load_run(self, run_dir: Path) -> RunRecord:
        path = self._assert_safe_run_dir(run_dir)
        try:
            payload = json.loads((path / "任务记录.json").read_text(encoding="utf-8"))
            record = self.store.load(path)
        except Exception:
            raise WorkflowError("任务记录损坏或无法读取；未执行网络操作") from None
        if not isinstance(payload, dict) or payload.get("run_dir") is None:
            raise WorkflowError("任务记录缺少本地运行目录")
        try:
            recorded_dir = Path(payload["run_dir"]).resolve(strict=True)
            current_dir = path.resolve(strict=True)
        except (OSError, TypeError, ValueError):
            raise WorkflowError("任务记录目录路径无效") from None
        if os.path.normcase(str(recorded_dir)) != os.path.normcase(str(current_dir)):
            raise WorkflowError("任务记录目录与当前任务不一致")
        if payload.get("sku") != record.sku or record.run_dir.resolve() != path.resolve():
            raise WorkflowError("任务记录款号或路径不一致")
        return record

    def _update_run(self, run_dir: Path, **changes: object) -> RunRecord:
        path = self._assert_safe_run_dir(run_dir)
        self._check_task_store_temp(path)
        try:
            return self.store.update(path, **changes)
        except Exception as exc:
            raise WorkflowError(f"任务状态无法安全保存（{type(exc).__name__}）") from None

    @staticmethod
    def _check_task_store_temp(run_dir: Path) -> None:
        temporary = run_dir / "任务记录.json.tmp"
        _reject_reparse_components(temporary)
        if temporary.exists():
            raise WorkflowError("任务记录临时文件已存在；为避免覆盖，已停止")

    def _read_metadata(self, run_dir: Path) -> dict[str, object]:
        path = run_dir / _METADATA_NAME
        _reject_reparse_components(path)
        self._assert_regular_file(path)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise WorkflowError("工作流本地状态损坏或无法读取") from None
        if not isinstance(value, dict):
            raise WorkflowError("工作流本地状态结构无效")
        return value

    def _write_metadata(
        self,
        run_dir: Path,
        value: dict[str, object],
        *,
        create: bool = False,
    ) -> None:
        path = run_dir / _METADATA_NAME
        encoded = _json_bytes(value)
        if create:
            self._write_exclusive(path, encoded)
        else:
            self._atomic_replace(path, encoded)

    def _write_exclusive(self, path: Path, payload: bytes) -> None:
        self._write_exclusive_group(((Path(path), payload),))

    def _write_exclusive_group(self, outputs: Sequence[tuple[Path, bytes]]) -> None:
        reusable: set[Path] = set()
        for path, payload in outputs:
            path = Path(path)
            self._check_output_parent(path.parent)
            _reject_reparse_components(path)
            if path.exists():
                self._assert_regular_file(path)
                if _same_file_bytes(path, payload):
                    reusable.add(path)
                else:
                    raise WorkflowError(f"现有输出已存在且内容不同，已保留原文件：{path.name}")

        staged: list[tuple[Path, Path, bytes, tuple[int, int]]] = []
        published: list[tuple[Path, tuple[int, int]]] = []
        try:
            for path, payload in outputs:
                if path in reusable:
                    continue
                temp_path, identity = self._write_temp(path, payload)
                staged.append((temp_path, path, payload, identity))
            for temp_path, path, payload, identity in staged:
                _reject_reparse_components(path)
                published.append((path, identity))
                try:
                    if os.name == "nt":
                        os.rename(temp_path, path)
                    else:
                        os.link(temp_path, path)
                        temp_path.unlink()
                except FileExistsError:
                    published.pop()
                    if not _same_file_bytes(path, payload):
                        raise WorkflowError(
                            f"现有输出已存在且内容不同，已保留原文件：{path.name}"
                        ) from None
        except WorkflowError:
            for target, identity in reversed(published):
                _unlink_owned(target, identity)
            raise
        except OSError as exc:
            for target, identity in reversed(published):
                _unlink_owned(target, identity)
            raise WorkflowError(f"无法安全发布输出文件（{type(exc).__name__}）") from None
        finally:
            for temp_path, _, _, identity in staged:
                _unlink_owned(temp_path, identity)

    def _atomic_replace(self, path: Path, payload: bytes) -> None:
        path = Path(path)
        self._check_output_parent(path.parent)
        _reject_reparse_components(path)
        if path.exists():
            self._assert_regular_file(path)
        temp_path, identity = self._write_temp(path, payload)
        try:
            _reject_reparse_components(path)
            if path.exists():
                self._assert_regular_file(path)
            os.replace(temp_path, path)
        except OSError as exc:
            raise WorkflowError(f"无法原子更新本地工作流状态（{type(exc).__name__}）") from None
        finally:
            _unlink_owned(temp_path, identity)

    def _write_temp(self, target: Path, payload: bytes) -> tuple[Path, tuple[int, int]]:
        descriptor: int | None = None
        temp_path: Path | None = None
        identity: tuple[int, int] | None = None
        succeeded = False
        try:
            descriptor, raw_path = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
            )
            temp_path = Path(raw_path)
            metadata = os.fstat(descriptor)
            identity = (metadata.st_dev, metadata.st_ino)
            with os.fdopen(descriptor, "wb") as stream:
                descriptor = None
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            succeeded = True
            return temp_path, identity
        except OSError as exc:
            raise WorkflowError(f"无法创建本地临时文件（{type(exc).__name__}）") from None
        finally:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            if not succeeded and temp_path is not None and identity is not None:
                _unlink_owned(temp_path, identity)

    @staticmethod
    def _assert_regular_file(path: Path) -> None:
        _reject_reparse_components(path)
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            raise WorkflowError(f"本地文件不存在：{path.name}") from None
        except OSError:
            raise WorkflowError(f"无法检查本地文件：{path.name}") from None
        if not stat.S_ISREG(metadata.st_mode):
            raise WorkflowError(f"本地路径不是普通文件：{path.name}")

    def _assert_regular_output(self, path: Path, run_dir: Path) -> None:
        path = Path(path)
        _reject_reparse_components(path)
        self._assert_regular_file(path)
        try:
            path.resolve(strict=True).relative_to(run_dir.resolve(strict=True))
            if path.stat().st_size <= 0:
                raise WorkflowError("下载的视频文件为空")
        except (OSError, ValueError):
            raise WorkflowError("视频输出路径逃逸出当前任务目录") from None

    def _client(self):
        if self.client is None:
            raise WorkflowError("可灵客户端未配置")
        return self.client

    def _new_external_id(self, kind: str, sku: str) -> str:
        new = getattr(self.ids, "new", None)
        if not callable(new):
            raise WorkflowError("外部任务编号生成器无效")
        value = new(kind, sku)
        if not isinstance(value, str) or not _SAFE_IDENTIFIER.fullmatch(value):
            raise WorkflowError("外部任务编号无效，未提交请求")
        if not re.search(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$", value):
            raise WorkflowError("外部任务编号必须包含 UUID，未提交请求")
        return value

    def _safe_remote_fields(self, remote: RemoteTask) -> dict[str, object]:
        result: dict[str, object] = {}
        task_id = self._safe_remote_identifier(getattr(remote, "task_id", None))
        request_id = self._safe_remote_identifier(getattr(remote, "request_id", None))
        message = self._redact_known(_safe_text(getattr(remote, "message", "")))
        if task_id:
            result["task_id"] = task_id
        if request_id:
            result["request_id"] = request_id
        if message:
            result["message"] = message[:512]
        deduction = self._redact_known(_safe_text(getattr(remote, "final_unit_deduction", None)))
        if deduction:
            result["final_unit_deduction"] = deduction[:64]
        balance = getattr(remote, "final_balance_deduction", None)
        if isinstance(balance, Mapping):
            clean = {}
            for key, value in balance.items():
                if not isinstance(key, str) or self._safe_remote_identifier(key) is None:
                    continue
                if not isinstance(value, (str, int, float)):
                    continue
                safe_value = self._redact_known(_safe_text(str(value)))[:64]
                if safe_value:
                    clean[key] = safe_value
            if clean:
                result["final_balance_deduction"] = clean
        return result

    def _is_not_found(self, exc: Exception) -> bool:
        message = self._redact_known(_safe_text(str(exc))).casefold()
        return any(token in message for token in ("not found", "不存在", "未找到", "找不到"))

    def _safe_remote_identifier(self, value: object) -> str | None:
        identifier = _safe_identifier(value)
        if identifier is None:
            return None
        if any(secret in identifier for secret in self._sensitive_values):
            return None
        return identifier

    def _redact_known(self, value: str) -> str:
        cleaned = value
        for secret in sorted(self._sensitive_values, key=len, reverse=True):
            cleaned = cleaned.replace(secret, "[敏感信息已隐藏]")
        return cleaned

    @staticmethod
    def _as_element(remote: RemoteTask | RemoteElement) -> RemoteElement:
        if isinstance(remote, RemoteElement):
            return remote
        if not isinstance(remote, RemoteTask):
            raise WorkflowError("可灵元素接口返回了无效任务对象")
        return RemoteElement(**remote.__dict__, element_id=None)

    @staticmethod
    def _as_video(remote: RemoteTask | RemoteVideo) -> RemoteVideo:
        if isinstance(remote, RemoteVideo):
            return remote
        if not isinstance(remote, RemoteTask):
            raise WorkflowError("可灵视频接口返回了无效任务对象")
        return RemoteVideo(**remote.__dict__)

    @staticmethod
    def _valid_element_id(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value > 0

    def _now(self) -> datetime:
        method = getattr(self.clock, "now", None)
        if callable(method):
            value = method()
            if isinstance(value, datetime):
                return value
        return datetime.now(timezone.utc)

    def _now_iso(self) -> str:
        method = getattr(self.clock, "now_iso", None)
        if callable(method):
            value = method()
            if isinstance(value, str):
                return _safe_text(value)
        return self._now().isoformat()

    def _monotonic(self) -> float:
        method = getattr(self.clock, "monotonic", None)
        return float(method()) if callable(method) else time.monotonic()

    def _sleep(self, seconds: float) -> None:
        method = getattr(self.clock, "sleep", None)
        if callable(method):
            method(max(0.0, seconds))
        else:
            time.sleep(max(0.0, seconds))


def _locked(path: Path) -> Iterator[None]:
    @contextmanager
    def acquire() -> Iterator[None]:
        _reject_reparse_components(path)
        key = os.path.normcase(str(path.absolute()))
        with _GLOBAL_LOCK_GUARD:
            lock = _THREAD_LOCKS.setdefault(key, threading.RLock())
        with lock:
            descriptor: int | None = None
            try:
                existed = path.exists()
                descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
                metadata = os.fstat(descriptor)
                if not stat.S_ISREG(metadata.st_mode):
                    raise WorkflowError("工作流锁不是普通文件")
                _reject_reparse_components(path)
                if not existed and os.fstat(descriptor).st_size == 0:
                    os.write(descriptor, b"\0")
                    os.fsync(descriptor)
                os.lseek(descriptor, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_EX)
                yield
            except WorkflowError:
                raise
            except Exception as exc:
                raise WorkflowError(f"无法取得本地任务锁（{type(exc).__name__}）") from None
            finally:
                if descriptor is not None:
                    try:
                        if os.name == "nt":
                            import msvcrt

                            os.lseek(descriptor, 0, os.SEEK_SET)
                            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(descriptor, fcntl.LOCK_UN)
                    except OSError:
                        pass
                    os.close(descriptor)

    return acquire()


def _reject_reparse_components(path: Path) -> None:
    path = Path(path)
    if ".." in path.parts:
        raise WorkflowError("路径包含父目录跳转，拒绝访问")
    absolute = path if path.is_absolute() else Path.cwd() / path
    for component in reversed((absolute, *absolute.parents)):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise WorkflowError("无法检查路径组件，已停止访问") from None
        attributes = getattr(metadata, "st_file_attributes", 0)
        if stat.S_ISLNK(metadata.st_mode) or attributes & 0x400:
            raise WorkflowError("路径经过符号链接或 Windows 重解析点，已停止访问")


def _json_bytes(value: object) -> bytes:
    _validate_json_shape(value)
    try:
        rendered = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError):
        raise WorkflowError("结构化分析或本地记录包含无效数据，无法安全序列化") from None
    sensitive = _find_sensitive(rendered)
    if sensitive:
        raise WorkflowError("分析或任务记录包含禁止保存的凭据、令牌、Base64 或下载链接")
    return (rendered + "\n").encode("utf-8")


def _json_safe_value(value: object) -> object:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in {float("inf"), float("-inf")}:
            raise ValueError("non-finite value")
        return value
    if isinstance(value, str):
        if _find_sensitive(value):
            return _safe_text(value)
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe_value(item) for item in value]
    if hasattr(value, "__dict__"):
        return _json_safe_value(vars(value))
    raise TypeError("unsupported value")


def _validate_json_shape(value: object) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if value != value or value in {float("inf"), float("-inf")}:
            raise WorkflowError("结构化分析或本地记录包含无效数字")
        return
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise WorkflowError("结构化分析字段名必须是文本")
        for item in value.values():
            _validate_json_shape(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_json_shape(item)
        return
    raise WorkflowError("结构化分析包含不支持的数据类型")


def _render_analysis_markdown(analysis: Mapping[str, object]) -> str:
    try:
        encoded = json.dumps(
            analysis,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError):
        raise WorkflowError("动作与镜头分析必须是有效结构化数据") from None
    if _find_sensitive(encoded):
        raise WorkflowError("动作与镜头分析包含禁止保存的敏感内容")
    return "# 动作与镜头分析\n\n```json\n" + encoded + "\n```\n"


def _safe_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = value
    text = _BEARER_PATTERN.sub("[敏感信息已隐藏]", text)
    text = _JWT_PATTERN.sub("[敏感信息已隐藏]", text)
    text = _URL_PATTERN.sub("[下载链接已隐藏]", text)
    text = _BASE64_PATTERN.sub("[Base64已隐藏]", text)
    text = _KEY_PATTERN.sub("[凭据已隐藏]", text)
    return text[:2048]


def _find_sensitive(value: str) -> bool:
    return bool(
        _BEARER_PATTERN.search(value)
        or _JWT_PATTERN.search(value)
        or _URL_PATTERN.search(value)
        or _BASE64_PATTERN.search(value)
        or _KEY_PATTERN.search(value)
    )


def _safe_identifier(value: object) -> str | None:
    if not isinstance(value, str) or not _SAFE_IDENTIFIER.fullmatch(value):
        return None
    if _find_sensitive(value) or value in {".", ".."}:
        return None
    return value


def _same_file_bytes(path: Path, payload: bytes) -> bool:
    _reject_reparse_components(path)
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return False
    if not stat.S_ISREG(metadata.st_mode):
        raise WorkflowError(f"現有輸出不是普通文件：{path.name}")
    try:
        return path.read_bytes() == payload
    except OSError:
        raise WorkflowError(f"無法核对现有输出：{path.name}") from None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _unlink_owned(path: Path, identity: tuple[int, int]) -> None:
    try:
        metadata = path.lstat()
        if (metadata.st_dev, metadata.st_ino) == identity and stat.S_ISREG(metadata.st_mode):
            path.unlink()
    except OSError:
        pass
