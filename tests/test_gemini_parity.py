from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import cv2
import numpy as np
from PIL import Image

from kling_workflow.assets import PreparedAssets, PreparedImage
from kling_workflow.models import ProjectPaths, ShotPlan, TaskStatus
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX, OBJECT_CONTINUITY_SUFFIX, PromptError, build_video_payload, render_prompt_markdown
from kling_workflow.task_store import TaskStore
from kling_workflow.video_analysis import SEMANTIC_FIELDS, AnalysisManifest, VideoMetadata
from kling_workflow.validation import validate_video
from kling_workflow.workflow import Workflow, WorkflowError


SKU = "YF96400660"


def _write_release_gates(workflow, run_dir: Path, digest: str, prompt_sha) -> None:
    """Stamp the two release gates the way the pipeline would for a checked file."""
    audio_gate = {
        "schema_version": 1,
        "gate": "audio_silence",
        "sku": SKU,
        "version": "v001",
        "video_file": "v001.mp4",
        "file_sha256": digest,
        "checked_at": "2026-10-29T00:00:00+00:00",
        "decision": "pass",
        "audio_status": "present",
        "audio_silent": False,
    }
    review = {
        "schema_version": 1,
        "review_kind": "post_generation_visual",
        "sku": SKU,
        "version": "v001",
        "decision": "pass",
        "file_sha256": digest,
        "prompt_sha256": prompt_sha,
        "reviewed_at": "2026-10-29T00:00:00+00:00",
    }
    for name, payload in (
        ("audio_gate.json", audio_gate),
        ("ai_review.json", review),
    ):
        workflow._write_exclusive(
            Path(run_dir) / name,
            (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
        )


def _make_gemini_style_project(root: Path, *, with_video: bool = True) -> Path:
    sku_dir = root / "01_素材库" / SKU
    sku_dir.mkdir(parents=True)
    (sku_dir / "审核标准.txt").write_text("服装颜色、版型和细节保持一致。", encoding="utf-8")
    (sku_dir / "需求.txt").write_text(
        "主参考图：正面上身.jpg\n"
        "服装细节参考：面料.jpg、反面.jpg\n"
        "场景参考：场景.jpg\n"
        f"动作参考视频：{'动作.mp4' if with_video else '无'}\n",
        encoding="utf-8",
    )
    for filename, color in (
        ("正面上身.jpg", (210, 20, 30)),
        ("面料.jpg", (30, 200, 40)),
        ("反面.jpg", (30, 40, 200)),
        ("场景.jpg", (180, 180, 30)),
    ):
        Image.new("RGB", (1792, 2400), color).save(sku_dir / filename)
    if with_video:
        (sku_dir / "动作.mp4").write_bytes(b"offline motion fixture")
    return sku_dir


def _offline_analyzer(video_paths, run_dir):
    rows = []
    for path in video_paths:
        path = Path(path)
        rows.append(
            VideoMetadata(
                path=path,
                status="success",
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                backend_name="offline-fixture",
                frame_count=2,
                fps=0.2,
                width=48,
                height=64,
                duration_seconds=10.0,
                sample_timestamps=[0.0, 5.0],
                contact_sheet=Path(run_dir) / "contact.png",
            )
        )
    return AnalysisManifest(rows)


def _reviewed_analysis(run_dir, extra=None):
    payload = json.loads((Path(run_dir) / "动作分镜分析-输入.json").read_text(encoding="utf-8"))
    manifest = payload["video_manifest"]
    for row in manifest["videos"]:
        row["semantic_review"] = {field: "未知" for field in SEMANTIC_FIELDS}
    result = {"video_manifest": manifest}
    if extra:
        result.update(extra)
    return result


def test_workflow_reads_gemini_style_sku_folder_and_allocates_v_versions(tmp_path):
    _make_gemini_style_project(tmp_path)
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)

    first = workflow.prepare(SKU)
    second = workflow.prepare(SKU)

    assert first == tmp_path / "04_历史版本" / SKU / ".workflow" / "v001"
    assert second == tmp_path / "04_历史版本" / SKU / ".workflow" / "v002"
    assert (tmp_path / "04_历史版本" / SKU / "v001.json").is_file()
    assert (tmp_path / "04_历史版本" / SKU / "v002.json").is_file()
    metadata = workflow._read_metadata(first)
    prepared = metadata["prepared"]
    assert prepared["frontal"]["role"] == "主参考图"
    assert sorted(item["role"] for item in prepared["references"]) == sorted(
        ["服装细节参考", "服装细节参考", "场景参考"]
    )
    assert {path.name for path in first.iterdir()} >= {"动作分镜分析-输入.json", "workflow.json"}


def test_scene_image_manifest_is_saved_bound_and_used_in_prompt_hash(tmp_path):
    _make_gemini_style_project(tmp_path)
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU)
    manifest_path = run_dir / "scene_image_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metadata = workflow._read_metadata(run_dir)
    assert manifest["reference_group_id"] == "flat-layout"
    assert manifest["images"][0]["filename"] == "场景.jpg"
    assert manifest["images"][0]["ratio"] == {"numerator": 56, "denominator": 75}
    assert metadata["scene_image_manifest_version"] == manifest["analyzer_version"]
    assert metadata["scene_image_manifest_sha256"] == manifest["manifest_sha256"]

    run = workflow.save_prompt(
        run_dir,
        _reviewed_analysis(run_dir),
        [ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")],
    )
    prompt = (run_dir / "可灵提示词.md").read_text(encoding="utf-8")
    assert "场景.jpg：1792×2400，精确比例 56:75，portrait" in prompt
    assert "场景参考图共 1 张，精确比例均为 56:75" in prompt
    assert run.prompt_sha256 == hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def test_scene_image_change_blocks_generation_prompt_reuse(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU)
    workflow.save_prompt(
        run_dir,
        _reviewed_analysis(run_dir),
        [ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")],
    )
    Image.new("RGB", (1792, 2400), (10, 30, 50)).save(sku_dir / "场景.jpg")

    with pytest.raises(WorkflowError, match="场景参考图.*发生变化|名单已变化"):
        workflow._verify_reference_video_sources(
            workflow._read_metadata(run_dir), run_dir
        )


def test_landscape_scene_image_stops_prepare_before_video_analysis_or_run_creation(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    Image.new("RGB", (2400, 1792), (10, 30, 50)).save(sku_dir / "场景.jpg")
    calls = []

    def forbidden_analyzer(*_args, **_kwargs):
        calls.append("called")
        raise AssertionError("scene conflict must stop before action-video analysis")

    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=forbidden_analyzer)
    with pytest.raises(WorkflowError, match="场景参考图为横版"):
        workflow.prepare(SKU)

    assert calls == []
    assert not (tmp_path / "04_历史版本" / SKU / ".workflow").exists()
    assert not (tmp_path / "04_历史版本" / ".scene-image-cache").exists()


def test_primary_only_project_materials_are_blocked_during_offline_analysis(tmp_path):
    sku_dir = tmp_path / "01_素材库" / SKU
    sku_dir.mkdir(parents=True)
    (sku_dir / "审核标准.txt").write_text("服装保持一致。", encoding="utf-8")
    (sku_dir / "需求.txt").write_text(
        "主参考图：主图.jpg\n服装细节参考：无\n场景参考：无\n动作参考视频：动作.mp4\n",
        encoding="utf-8",
    )
    Image.new("RGB", (720, 960), (20, 40, 60)).save(sku_dir / "主图.jpg")
    (sku_dir / "动作.mp4").write_bytes(b"offline motion fixture")
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)

    with pytest.raises(WorkflowError, match="至少需要一张额外参考图"):
        workflow.prepare(SKU)

    assert not (tmp_path / "04_历史版本" / SKU).exists()


def test_gemini_style_prompt_cannot_be_saved_without_per_video_semantic_review(tmp_path):
    _make_gemini_style_project(tmp_path)
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU)

    with pytest.raises(WorkflowError, match="视频逐项语义复核"):
        workflow.save_prompt(
            run_dir,
            {"动作时间轴": "未知"},
            [ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")],
        )

    assert not (run_dir / "可灵提示词.md").exists()
    assert not (run_dir / "动作分镜分析.md").exists()


def test_gemini_style_prompt_rejects_generic_semantic_fillers(tmp_path):
    _make_gemini_style_project(tmp_path)
    workflow = Workflow(ProjectPaths(tmp_path), video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU)
    reviewed = _reviewed_analysis(run_dir)
    for row in reviewed["video_manifest"]["videos"]:
        row["semantic_review"] = {field: "正常展示即可" for field in SEMANTIC_FIELDS}

    with pytest.raises(WorkflowError, match="泛化描述"):
        workflow.save_prompt(
            run_dir,
            reviewed,
            [ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")],
        )


def test_explicit_approval_copies_pending_video_once_and_records_hash(tmp_path):
    _make_gemini_style_project(tmp_path, with_video=False)
    paths = ProjectPaths(tmp_path)
    store = TaskStore(paths)
    run = store.create_run(SKU)
    store.update(run.run_dir, status=TaskStatus.COMPLETED)
    pending = tmp_path / "02_待审核" / SKU
    pending.mkdir(parents=True)
    source = pending / "v001.mp4"
    source.write_bytes(b"locally validated fake video")
    approved = tmp_path / "03_审核通过" / SKU / f"{SKU}_v001.mp4"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    source_stat = source.stat()
    report = {
        "validated": True,
        "watermark_enabled": False,
        "watermark_verification": "verified_no_watermark",
        "candidate": source.name,
        "size_bytes": source_stat.st_size,
        "sha256": digest,
        "validation": {"ok": True, "errors": []},
    }
    workflow = Workflow(paths, store=store)
    workflow._write_exclusive(
        run.run_dir / "视频校验.json",
        (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )
    workflow._write_metadata(
        run.run_dir,
        {
            "schema_version": 1,
            "sku": SKU,
            "stage": "complete",
            "video_report": report,
            "download_transaction": {
                "status": "published",
                "planned_final": source.name,
                "final": source.name,
                "file_identity": {
                    "device": source_stat.st_dev,
                    "inode": source_stat.st_ino,
                },
                "size_bytes": source_stat.st_size,
                "sha256": digest,
                "video_task_id": "offline-task-1",
                "video_external_id": "offline-external-1",
                "watermark_enabled": False,
            },
        },
        create=True,
    )

    assert not approved.exists()
    _write_release_gates(workflow, run.run_dir, digest, store.load(run.run_dir).prompt_sha256)
    result = workflow.approve(SKU, "v001")

    assert approved.read_bytes() == source.read_bytes()
    assert result["approval_decision"] == "审核通过"
    assert result["source_sha256"] == digest
    assert result["approved_sha256"] == digest
    with pytest.raises(WorkflowError, match="不覆盖|已存在"):
        workflow.approve(SKU, "v001")
    assert approved.read_bytes() == source.read_bytes()


def test_approval_rejects_completed_record_without_generation_sha_proof(tmp_path):
    _make_gemini_style_project(tmp_path, with_video=False)
    paths = ProjectPaths(tmp_path)
    store = TaskStore(paths)
    run = store.create_run(SKU)
    store.update(run.run_dir, status=TaskStatus.COMPLETED)
    pending = tmp_path / "02_待审核" / SKU
    pending.mkdir(parents=True)
    (pending / "v001.mp4").write_bytes(b"unbound video")

    with pytest.raises(WorkflowError, match="生成校验 SHA-256 记录缺失"):
        Workflow(paths, store=store).approve(SKU, "v001")


def test_primary_reference_image_ratio_is_preserved_without_padded_canvas(tmp_path):
    _make_gemini_style_project(tmp_path, with_video=False)
    run_dir = Workflow(ProjectPaths(tmp_path)).prepare(SKU)
    metadata = Workflow(ProjectPaths(tmp_path))._read_metadata(run_dir)
    first_frame_path = run_dir / metadata["prepared"]["first_frame"]

    with Image.open(first_frame_path) as first_frame:
        assert first_frame.size == (1792, 2400)
        assert first_frame.width / first_frame.height == pytest.approx(1792 / 2400)


def test_prompt_reports_primary_reference_ratio_instead_of_fixed_portrait():
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 模特保持连续镜头完成完整动作。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    markdown = render_prompt_markdown(
        [shot], duration=10, source_dimensions=(1792, 2400)
    )

    assert "画幅：1792×2400" in markdown
    assert "固定 9:16" in markdown


def test_prompt_refuses_to_compress_reference_actions_into_a_shorter_request():
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 按原动作顺序完成全部动作，保持连续镜头。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    with pytest.raises(PromptError, match="时长.*完全相等"):
        render_prompt_markdown(
            [shot], duration=10, reference_duration_seconds=15.03
        )


def test_continuous_reference_rejects_multishot_plan():
    shots = [
        ShotPlan(
            index,
            5,
            f"<<<element_1>>> 模特保持连续展示动作 {index}。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
        )
        for index in (1, 2)
    ]

    with pytest.raises(PromptError, match="单一连续镜头.*不得拆分"):
        render_prompt_markdown(
            shots,
            duration=10,
            analysis={"镜头连续性与真实切镜": "固定机位单一连续镜头，无真实切镜"},
        )


def test_from_version_allocates_new_history_version_and_binds_feedback_to_source(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    (sku_dir / "修改反馈.txt").write_text("袖口长度缩短一点，其余服装细节保持不变。", encoding="utf-8")
    paths = ProjectPaths(tmp_path)
    store = TaskStore(paths)
    source_run = store.create_run(SKU)
    store.update(source_run.run_dir, status=TaskStatus.COMPLETED)
    source_video_dir = tmp_path / "02_待审核" / SKU
    source_video_dir.mkdir(parents=True)
    source_video = source_video_dir / "v001.mp4"
    source_video.write_bytes(b"offline source version")
    workflow = Workflow(paths, store=store, video_analyzer=_offline_analyzer)

    new_run = workflow.prepare(SKU, from_version="v001")

    assert new_run == tmp_path / "04_历史版本" / SKU / ".workflow" / "v002"
    metadata = workflow._read_metadata(new_run)
    assert metadata["from_version"] == "v001"
    assert metadata["modification_feedback"] == "袖口长度缩短一点，其余服装细节保持不变。"
    assert metadata["source_video_sha256"] == hashlib.sha256(source_video.read_bytes()).hexdigest()
    workflow.save_prompt(
        new_run,
        _reviewed_analysis(
            new_run,
            {"动作时间轴": "0–2 秒：未知；仅为离线测试夹具。", "镜头连续性与真实切镜": "未知"},
        ),
        [ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")],
    )
    assert "袖口长度缩短一点，其余服装细节保持不变。" in (
        new_run / "可灵提示词.md"
    ).read_text(encoding="utf-8")


def test_from_version_requires_waiting_review_source_and_feedback_before_allocating(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    paths = ProjectPaths(tmp_path)
    store = TaskStore(paths)
    workflow = Workflow(paths, store=store, video_analyzer=_offline_analyzer)

    with pytest.raises(WorkflowError, match="修改源版本"):
        workflow.prepare(SKU, from_version="v001")

    assert not (tmp_path / "04_历史版本" / SKU / ".workflow" / "v001").exists()


def test_prompt_includes_explicit_modification_feedback():
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 只调整袖口长度，其他细节保持不变。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    markdown = render_prompt_markdown(
        [shot],
        modification_feedback="袖口长度缩短一点，其余服装细节保持不变。",
    )

    assert "## 修改反馈" in markdown
    assert "袖口长度缩短一点，其余服装细节保持不变。" in markdown


def test_modification_feedback_is_sent_in_video_api_prompt(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    Image.new("RGB", (1792, 2400), (20, 30, 40)).save(first_frame, format="PNG")
    prepared = PreparedAssets(
        "KF1",
        PreparedImage(
            source=tmp_path / "主参考图.jpg",
            api_path=tmp_path / "主参考图.jpg",
            role="主参考图",
            source_sha256="a" * 64,
            derived_sha256="b" * 64,
            width=1792,
            height=2400,
        ),
        (),
        first_frame,
    )
    shot = ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")
    reviewed_prompt = render_prompt_markdown(
        [shot], modification_feedback="袖口长度缩短一点，其余细节保持不变。"
    )

    payload = build_video_payload(
        prepared,
        [shot],
        element_id=7,
        external_task_id="run-1",
        modification_feedback="袖口长度缩短一点，其余细节保持不变。",
        full_prompt_markdown=reviewed_prompt,
        confirmed_prompt_sha256=hashlib.sha256(reviewed_prompt.encode("utf-8")).hexdigest(),
    )

    assert payload["prompt"] == reviewed_prompt
    assert "袖口长度缩短一点，其余细节保持不变。" in payload["prompt"]


def test_modified_source_change_blocks_submission_before_remote_calls(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    (sku_dir / "修改反馈.txt").write_text("袖口长度缩短一点。", encoding="utf-8")
    paths = ProjectPaths(tmp_path)
    store = TaskStore(paths)
    source_run = store.create_run(SKU)
    store.update(source_run.run_dir, status=TaskStatus.COMPLETED)
    pending = tmp_path / "02_待审核" / SKU
    pending.mkdir(parents=True)
    source_video = pending / "v001.mp4"
    source_video.write_bytes(b"original source version")

    class CredentialProbe:
        reads = 0

        def read(self):
            self.reads += 1
            return None

    credentials = CredentialProbe()
    workflow = Workflow(
        paths,
        store=store,
        credential_store=credentials,
        video_analyzer=_offline_analyzer,
    )
    run_dir = workflow.prepare(SKU, from_version="v001")
    shot = ShotPlan(1, 10, f"<<<element_1>>> 模特展示服装。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}")
    record = workflow.save_prompt(
        run_dir,
        _reviewed_analysis(
            run_dir,
            {"动作时间轴": "0–2 秒：未知；仅为离线测试夹具。", "镜头连续性与真实切镜": "未知"},
        ),
        [shot],
    )
    workflow.record_role_step(
        sku=SKU, version=run_dir.name, model="Sol", role="review",
        reason="复核保存后的提示词", result="approved", evidence=record.prompt_sha256,
    )
    source_video.write_bytes(b"changed source version")

    with pytest.raises(WorkflowError, match="修改源视频或反馈"):
        workflow.generate(SKU, record.prompt_sha256, paid_confirmation=True)

    assert credentials.reads == 0


def test_video_payload_accepts_native_main_image_dimensions(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    Image.new("RGB", (1792, 2400), (20, 30, 40)).save(first_frame, format="PNG")
    frontal = PreparedImage(
        source=tmp_path / "主参考图.jpg",
        api_path=tmp_path / "主参考图.jpg",
        role="主参考图",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
        width=1792,
        height=2400,
    )
    prepared = PreparedAssets("KF1", frontal, (), first_frame)
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 模特保持连续镜头完成完整动作。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )

    reviewed_prompt = render_prompt_markdown([shot], source_dimensions=(1792, 2400))
    payload = build_video_payload(
        prepared,
        [shot],
        element_id=7,
        external_task_id="run-1",
        full_prompt_markdown=reviewed_prompt,
        confirmed_prompt_sha256=hashlib.sha256(reviewed_prompt.encode("utf-8")).hexdigest(),
    )

    assert payload["multi_shot"] is False
    assert "multi_prompt" not in payload
    assert "shot_type" not in payload
    assert payload["prompt"] == reviewed_prompt
    assert "固定 9:16" in payload["prompt"]
    assert "高度必须大于宽度" in payload["prompt"]
    assert payload["aspect_ratio"] == "9:16"


def test_prepare_uses_only_the_selected_imported_reference_group(tmp_path):
    sku_dir = _make_gemini_style_project(tmp_path)
    second_video = sku_dir / "动作参考_02.mp4"
    second_video.write_bytes(b"second reference group motion")
    request_path = sku_dir / "需求.txt"
    request_path.write_text(
        "主参考图：正面上身.jpg\n"
        "服装细节参考：面料.jpg、反面.jpg\n"
        "场景参考：场景.jpg\n"
        "动作参考视频：动作.mp4、动作参考_02.mp4\n",
        encoding="utf-8",
    )
    paths = ProjectPaths(tmp_path)
    group_path = paths.history / SKU / "group-0002.json"
    group_path.parent.mkdir(parents=True)
    group_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "group_id": "group-0002",
                "sku": SKU,
                "reference_files": {
                    "主参考图": ["正面上身.jpg"],
                    "服装细节参考": ["面料.jpg", "反面.jpg"],
                    "场景参考": ["场景.jpg"],
                    "动作参考视频": [second_video.name],
                },
                "files": [
                    {
                        "target_name": path.name,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                    for path in (sku_dir / name for name in (
                        "正面上身.jpg", "面料.jpg", "反面.jpg", "场景.jpg", second_video.name
                    ))
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    workflow = Workflow(paths, video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU, reference_group=group_path)
    metadata = workflow._read_metadata(run_dir)

    assert metadata["reference_group_id"] == "group-0002"
    assert [Path(row["path"]).name for row in metadata["video_manifest"]["videos"]] == [
        second_video.name
    ]


def test_output_video_validation_requires_portrait_but_not_a_fixed_ratio(tmp_path):
    candidate = tmp_path / "candidate.mp4"
    candidate.write_bytes(b"offline fake mp4")

    class RatioCapture:
        position = 0

        def isOpened(self):
            return True

        def get(self, prop):
            return {
                cv2.CAP_PROP_POS_FRAMES: self.position,
                cv2.CAP_PROP_FRAME_COUNT: 5,
                cv2.CAP_PROP_FPS: 1.0,
                cv2.CAP_PROP_FRAME_WIDTH: 90,
                cv2.CAP_PROP_FRAME_HEIGHT: 120,
            }.get(prop, 0)

        def set(self, _prop, value):
            self.position = int(value)
            return True

        def read(self):
            self.position += 1
            return True, np.zeros((120, 90, 3), dtype=np.uint8)

        def getBackendName(self):
            return "FFMPEG"

        def release(self):
            return None

    result = validate_video(
        candidate,
        decoder=lambda _: RatioCapture(),
        expected_aspect_ratio=1792 / 2400,
        write_report=False,
    )

    assert result.ok is True
    assert result.width < result.height
    assert result.width / result.height == pytest.approx(90 / 120, abs=0.01)
