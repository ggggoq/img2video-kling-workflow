import hashlib
import json
import os
import tempfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

import kling_workflow.feishu_analysis as feishu_analysis
from kling_workflow.video_analysis import AnalysisManifest, VideoMetadata


SKU = "YF96461930"
TASK_FIELDS = {
    "task_id",
    "sku",
    "reference_group",
    "scene_image",
    "flatlay_front",
    "flatlay_back",
    "fabric_detail",
    "action_video",
    "storyboard_image",
    "action_duration_seconds",
    "shooting_script",
    "prompt",
    "prompt_sha256",
    "material_sha256",
    "analysis_status",
}


def local_workspace():
    temp_root = Path(os.environ.get("TEMP", tempfile.gettempdir())).resolve()
    context = tempfile.TemporaryDirectory(prefix="feishu-analysis-", dir=temp_root)
    root = Path(context.name)
    assert root.is_relative_to(temp_root)
    return context, root


def make_image(path: Path, color: tuple[int, int, int]) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 96), color).save(path, format="PNG")
    return path.read_bytes()


def make_group(materials: Path, number: int, *, omit_scene=False, same_front_back=False):
    group = materials / SKU / f"{number:02d}"
    group.mkdir(parents=True)
    payloads = {}
    if not omit_scene:
        name = f"{SKU}_场景参考_01.png"
        payloads[name] = make_image(group / name, (30 + number, 70, 110))
    front = f"{SKU}_服装细节_正面_01.png"
    back = f"{SKU}_服装细节_背面_01.png"
    payloads[front] = make_image(group / front, (180, 20 + number, 30))
    payloads[back] = (
        (group / front).read_bytes()
        if same_front_back
        else make_image(group / back, (20, 170, 30 + number))
    )
    if same_front_back:
        (group / back).write_bytes(payloads[back])
        payloads[back] = (group / back).read_bytes()
    fabric = f"{SKU}_服装细节_面料_01.png"
    payloads[fabric] = make_image(group / fabric, (20, 30, 180 + number))
    action = f"{SKU}_动作参考_01.mp4"
    action_bytes = f"offline-video-fixture-group-{number}".encode()
    (group / action).write_bytes(action_bytes)
    payloads[action] = action_bytes
    return group, payloads


def fake_manifest(paths, run_dir):
    action_path = Path(list(paths)[0])
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    contact = run_dir / "fake-contact-sheet.png"
    cell_w, cell_h = 340, 288
    sheet = Image.new("RGB", (cell_w * 3, cell_h * 3), (246, 246, 246))
    draw = ImageDraw.Draw(sheet)
    timestamps = [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75]
    for index, timestamp in enumerate(timestamps):
        x, y = (index % 3) * cell_w + 10, (index // 3) * cell_h + 10
        draw.rectangle((x, y, x + 319, y + 239), fill=(40 + index * 20, 100, 170))
    sheet.save(contact, format="PNG")
    digest = hashlib.sha256(action_path.read_bytes()).hexdigest()
    return AnalysisManifest(
        videos=[
            VideoMetadata(
                path=action_path,
                status="success",
                sha256=digest,
                backend_name="test-decoder",
                frame_count=8,
                fps=4.0,
                width=48,
                height=64,
                duration_seconds=2.0,
                sample_timestamps=timestamps,
                scene_boundaries=[0.75],
                contact_sheet=contact,
                decode_status="complete",
                key_frames=[
                    {"timestamp_seconds": timestamp, "evidence": "contact_sheet_sample"}
                    for timestamp in timestamps
                ],
            )
        ]
    )


@pytest.fixture
def install_fake_manifest(monkeypatch):
    monkeypatch.setattr(feishu_analysis, "extract_analysis_manifest", fake_manifest)


def test_maps_only_requested_group_and_emits_strict_feishu_task_with_readonly_hashes(
    install_fake_manifest,
):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        group1, _ = make_group(materials, 1)
        group3, payloads3 = make_group(materials, 3)
        before = {path: path.read_bytes() for path in (*group1.iterdir(), *group3.iterdir())}

        result = feishu_analysis.analyze_reference_groups(
            materials, SKU, root / "out", requested_groups=[3]
        )

        assert result["status"] == "needs_semantic_review"
        assert result["errors"] == []
        assert len(result["tasks"]) == 1
        task = result["tasks"][0]
        assert set(task) == TASK_FIELDS
        assert task["task_id"] == "YF96461930-03"
        assert task["sku"] == SKU
        assert task["reference_group"] == "03"
        assert Path(task["scene_image"]).name == f"{SKU}_场景参考_01.png"
        assert Path(task["flatlay_front"]).name == f"{SKU}_服装细节_正面_01.png"
        assert Path(task["flatlay_back"]).name == f"{SKU}_服装细节_背面_01.png"
        assert Path(task["fabric_detail"]).name == f"{SKU}_服装细节_面料_01.png"
        assert Path(task["action_video"]).name == f"{SKU}_动作参考_01.mp4"
        assert task["action_duration_seconds"] == 2.0
        assert task["analysis_status"] == "needs_semantic_review"
        assert task["prompt_sha256"] == hashlib.sha256(task["prompt"].encode("utf-8")).hexdigest()
        assert len(task["material_sha256"]) == 64
        assert task["storyboard_image"].endswith(".png")
        with Image.open(task["storyboard_image"]) as storyboard:
            assert storyboard.width >= 600
            assert storyboard.height >= 250
        assert {path: path.read_bytes() for path in before} == before
        assert all(Path(task[field]).parent == group3 for field in (
            "scene_image", "flatlay_front", "flatlay_back", "fabric_detail", "action_video"
        ))
        assert group1.is_dir()
        assert set(payloads3)


def test_duplicate_material_content_blocks_group_before_creating_task(install_fake_manifest):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        group, _ = make_group(materials, 1, same_front_back=True)

        result = feishu_analysis.analyze_reference_groups(materials, SKU, root / "out")

        assert result["status"] == "blocked"
        assert result["tasks"] == []
        assert any("SHA-256" in message or "重复" in message for message in result["errors"])
        assert not list((root / "out").glob("*.png"))
        assert group.is_dir()


def test_missing_required_scene_image_blocks_group_without_falling_back_to_other_group(
    install_fake_manifest,
):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        make_group(materials, 1, omit_scene=True)
        make_group(materials, 2)

        result = feishu_analysis.analyze_reference_groups(
            materials, SKU, root / "out", requested_groups=[1]
        )

        assert result["status"] == "blocked"
        assert result["tasks"] == []
        assert any("场景" in message for message in result["errors"])
        assert not list((root / "out").glob("*.png"))


def test_unconfirmed_video_semantics_are_never_invented_and_block_dry_run(install_fake_manifest):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        make_group(materials, 3)

        result = feishu_analysis.analyze_reference_groups(
            materials, SKU, root / "out", requested_groups=[3]
        )

        task = result["tasks"][0]
        assert result["status"] == "needs_semantic_review"
        assert task["analysis_status"] == "needs_semantic_review"
        assert "待本地视觉语义复核" in task["shooting_script"]
        assert "待本地视觉语义复核" in task["prompt"]
        assert "向前走两步" not in task["prompt"]
        assert "0.750" in task["shooting_script"]
        assert "dry_run_blocked" in result or result["status"] != "ready"


def test_locally_confirmed_timeline_is_timecoded_and_prompt_sha_tracks_it(
    install_fake_manifest,
):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        make_group(materials, 1)
        confirmed = {
            1: {
                "locally_visual_confirmed": True,
                "timeline": [
                    {"timestamp_seconds": 0.0, "action": "向前走两步"},
                    {"timestamp_seconds": 0.75, "action": "在真实切镜后转向侧面"},
                ],
            }
        }

        result = feishu_analysis.analyze_reference_groups(
            materials,
            SKU,
            root / "out",
            requested_groups=[1],
            semantic_overrides=confirmed,
        )

        task = result["tasks"][0]
        assert result["status"] == "ready"
        assert task["analysis_status"] == "ready"
        assert "00.000" in task["shooting_script"]
        assert "向前走两步" in task["shooting_script"]
        assert "00.750" in task["prompt"]
        assert "在真实切镜后转向侧面" in task["prompt"]
        assert task["prompt_sha256"] == hashlib.sha256(task["prompt"].encode("utf-8")).hexdigest()


def test_ambiguous_duplicate_role_blocks_selected_group(install_fake_manifest):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        group, _ = make_group(materials, 1)
        make_image(group / f"{SKU}_服装细节_正面_02.png", (1, 2, 3))

        result = feishu_analysis.analyze_reference_groups(materials, SKU, root / "out")

        assert result["status"] == "blocked"
        assert result["tasks"] == []
        assert any("正面" in message for message in result["errors"])


def test_missing_and_repeated_requested_groups_are_fail_closed(install_fake_manifest):
    context, root = local_workspace()
    with context:
        materials = root / "materials"
        make_group(materials, 1)

        missing = feishu_analysis.analyze_reference_groups(
            materials, SKU, root / "out-missing", requested_groups=[9]
        )
        repeated = feishu_analysis.analyze_reference_groups(
            materials, SKU, root / "out-repeat", requested_groups=[1, "01"]
        )

        assert missing["status"] == "blocked"
        assert missing["tasks"] == []
        assert repeated["status"] == "blocked"
        assert repeated["tasks"] == []
        assert any("9" in message for message in missing["errors"])
        assert any("重复" in message for message in repeated["errors"])

