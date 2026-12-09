import json
from pathlib import Path

from PIL import Image
import pytest

import kling_workflow.importer as importer_module
from kling_workflow.importer import (
    infer_sku,
    import_and_prepare,
    import_standard_folder,
    prepare_existing_reference_group,
    preflight_current_sku_folder,
    suggest_standard_names,
)
from kling_workflow.models import ProjectPaths
from kling_workflow.reference_groups import (
    find_prepared_reference_group_runs,
    select_numbered_reference_groups,
)
from kling_workflow.workflow import Workflow, WorkflowError
from test_gemini_parity import _offline_analyzer


SKU = "YF96400660"


def test_select_numbered_reference_groups_without_number_returns_all_direct_children(tmp_path):
    materials = tmp_path / "01_素材库"
    parent = materials / SKU
    parent.mkdir(parents=True)
    for number in (10, 2, 1):
        child = parent / f"{SKU} {number}"
        child.mkdir()
        (child / f"{SKU}_动作参考_01.mp4").write_bytes(b"video")
    (parent / "历史资料").mkdir()
    (materials / "OTHER").mkdir()

    result = select_numbered_reference_groups(materials, SKU)

    assert result["mode"] == "all"
    assert [item["number"] for item in result["groups"]] == [1, 2, 10]
    assert [Path(item["path"]).name for item in result["groups"]] == [
        f"{SKU} 1", f"{SKU} 2", f"{SKU} 10"
    ]


def test_select_reference_groups_accepts_numeric_direct_child_names(tmp_path):
    materials = tmp_path / "01_素材库"
    parent = materials / SKU
    for name in ("1", "2", "3"):
        (parent / name).mkdir(parents=True, exist_ok=True)

    result = select_numbered_reference_groups(materials, SKU)

    assert result["missing"] is None
    assert [(item["number"], item["name"]) for item in result["groups"]] == [
        (1, "1"),
        (2, "2"),
        (3, "3"),
    ]


def test_select_numeric_reference_group_with_number_returns_only_exact_child(tmp_path):
    materials = tmp_path / "01_素材库"
    parent = materials / SKU
    for name in ("1", "2", "3"):
        (parent / name).mkdir(parents=True, exist_ok=True)

    result = select_numbered_reference_groups(materials, SKU, requested_number=2)

    assert result["missing"] is None
    assert [(item["number"], item["name"]) for item in result["groups"]] == [(2, "2")]


def test_select_numbered_reference_groups_with_number_returns_only_exact_child(tmp_path):
    parent = tmp_path / "01_素材库" / SKU
    (parent / f"{SKU} 9").mkdir(parents=True)
    (parent / f"{SKU} 10").mkdir()

    result = select_numbered_reference_groups(tmp_path / "01_素材库", SKU, requested_number="9")

    assert result["mode"] == "one"
    assert [item["number"] for item in result["groups"]] == [9]
    assert result["missing"] is None


def test_select_numbered_reference_groups_missing_explicit_child_is_fail_closed(tmp_path):
    parent = tmp_path / "01_素材库" / SKU
    parent.mkdir(parents=True)
    (parent / f"{SKU} 8").mkdir()

    result = select_numbered_reference_groups(tmp_path / "01_素材库", SKU, requested_number=9)

    assert result == {
        "mode": "one",
        "sku": SKU,
        "parent": str(parent.resolve()),
        "groups": [],
        "missing": f"{SKU} 9",
    }


def test_find_prepared_reference_group_runs_keeps_each_numbered_child_isolated(tmp_path):
    materials = tmp_path / "01_素材库"
    history = tmp_path / "04_历史版本"
    parent = materials / "KF1"
    first = parent / "KF1 2"
    second = parent / "KF1 9"
    first.mkdir(parents=True)
    second.mkdir()
    history_sku = history / "KF1"
    history_sku.mkdir(parents=True)
    for group_id, source, version, sha in (
        ("group-0001", first, "v001", "1" * 64),
        ("group-0002", second, "v002", "2" * 64),
    ):
        manifest = history_sku / f"{group_id}.json"
        manifest.write_text(
            json.dumps(
                {
                    "group_id": group_id,
                    "sku": "KF1",
                    "source_folder": str(source.resolve()),
                    "video_version": version,
                    "video_versions": [{"version": version, "group_id": group_id}],
                }
            ),
            encoding="utf-8",
        )
        workflow_dir = history_sku / ".workflow" / version
        workflow_dir.mkdir(parents=True)
        (history_sku / f"{version}.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "run_dir": str(workflow_dir.resolve()),
                    "status": "等待用户确认",
                    "prompt_sha256": sha,
                }
            ),
            encoding="utf-8",
        )
        (workflow_dir / "workflow.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "reference_group_id": group_id,
                    "reference_group_manifest": str(manifest.resolve()),
                    "prompt_sha256": sha,
                }
            ),
            encoding="utf-8",
        )

    result = find_prepared_reference_group_runs(materials, history, "KF1")

    assert result["ready"] is True
    assert [item["number"] for item in result["candidates"]] == [2, 9]
    assert [item["version"] for item in result["candidates"]] == ["v001", "v002"]
    assert result["missing_preparation"] == []


def test_find_prepared_reference_group_runs_reports_unprepared_child_without_fallback(tmp_path):
    materials = tmp_path / "01_素材库"
    history = tmp_path / "04_历史版本"
    (materials / "KF1" / "KF1 9").mkdir(parents=True)

    result = find_prepared_reference_group_runs(materials, history, "KF1", requested_number=9)

    assert result["ready"] is False
    assert result["candidates"] == []
    assert result["missing_preparation"] == ["KF1 9"]


def test_import_nested_numbered_reference_group_allows_direct_child_source(tmp_path):
    paths = ProjectPaths(tmp_path / "project")
    paths.root.mkdir()
    child = paths.materials / SKU / f"{SKU} 9"
    child.mkdir(parents=True)
    Image.new("RGB", (400, 600), (20, 30, 40)).save(child / "main.jpg")
    Image.new("RGB", (400, 600), (40, 30, 20)).save(child / "detail.jpg")
    (child / "motion.mp4").write_bytes(b"video")

    result = import_standard_folder(
        child,
        SKU,
        paths,
        role_assignments={
            "main.jpg": "主参考图",
            "detail.jpg": "服装细节_正面",
            "motion.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )

    assert result["ok"] is True
    assert result["group_id"] == "group-0001"
    assert Path(result["materials_folder"]) == paths.materials / SKU
    assert (paths.materials / SKU / f"{SKU}_主参考图_01.jpg").is_file()
    assert (child / "main.jpg").is_file()

    workflow = Workflow(paths, video_analyzer=_offline_analyzer)
    run_dir = workflow.prepare(SKU, reference_group=Path(result["group_manifest"]))
    metadata = workflow._read_metadata(run_dir)
    assert metadata["reference_group_id"] == "group-0001"


def test_import_normalizes_mislabelled_png_without_touching_source(tmp_path):
    paths = ProjectPaths(tmp_path / "project")
    paths.root.mkdir()
    child = tmp_path / "source" / f"{SKU} 9"
    child.mkdir(parents=True)
    image = child / "main.jpg"
    Image.new("RGB", (400, 600), (20, 30, 40)).save(image, format="PNG")
    original = image.read_bytes()
    (child / "motion.mp4").write_bytes(b"video")

    result = import_standard_folder(
        child,
        SKU,
        paths,
        role_assignments={"main.jpg": "主参考图", "motion.mp4": "动作参考视频"},
        video_probe=lambda _path: True,
    )

    assert result["name_mapping"]["main.jpg"] == f"{SKU}_主参考图_01.png"
    assert (paths.materials / SKU / f"{SKU}_主参考图_01.png").read_bytes() == original
    assert image.read_bytes() == original


def test_import_and_prepare_keeps_scene_reference_in_manifest_but_limits_element_to_four_images(tmp_path):
    source = tmp_path / "source" / f"{SKU} 9"
    source.mkdir(parents=True)
    roles = {
        "main.jpg": "主参考图",
        "front.jpg": "服装细节_正面",
        "back.jpg": "服装细节_背面",
        "fabric.jpg": "服装细节_面料",
        "scene.jpg": "场景参考",
        "motion.mp4": "动作参考视频",
    }
    for name in roles:
        if name.endswith(".jpg"):
            Image.new("RGB", (400, 600), (20, 30, 40)).save(source / name)
        else:
            (source / name).write_bytes(b"video")
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)

    result = import_and_prepare(
        source,
        SKU,
        workflow,
        role_assignments=roles,
        video_probe=lambda _path: True,
    )

    metadata = workflow._read_metadata(Path(result["run_dir"]))
    assert len(metadata["prepared"]["references"]) == 3
    assert all(item["role"] != "场景参考" for item in metadata["prepared"]["references"])
    assert metadata["material_roles"]["场景参考"]
    scene_manifest = json.loads(
        (Path(result["run_dir"]) / "scene_image_manifest.json").read_text(encoding="utf-8")
    )
    assert [row["filename"] for row in scene_manifest["images"]] == metadata["material_roles"]["场景参考"]
    assert metadata["element_excluded_scene_references"] == metadata["material_roles"]["场景参考"]


def test_current_sku_preflight_does_not_read_sibling_or_nested_sku_files(tmp_path):
    materials = tmp_path / "01_素材库"
    current = materials / "KF1"
    current.mkdir(parents=True)
    (current / "KF1_正面.jpg").write_bytes(b"front")
    nested = current / "archive"
    nested.mkdir()
    (nested / "KF1_背面.jpg").write_bytes(b"historical")
    other = materials / "KF2"
    other.mkdir()
    (other / "KF2_面料.jpg").write_bytes(b"other sku")

    result = preflight_current_sku_folder(materials, "KF1")

    assert [path.name for path in result["garment_front"]] == ["KF1_正面.jpg"]
    assert result["garment_back"] == []
    assert result["fabric_reference"] == []
    assert all(Path(item).parent == current for values in result.values() for item in values if isinstance(item, Path))


def test_scene_video_flows_through_import_asset_preparation_and_analysis(tmp_path):
    from kling_workflow.assets import scan_project_materials

    source = tmp_path / "picked-current-sku"
    source.mkdir()
    Image.new("RGB", (400, 600), (20, 30, 40)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (40, 30, 20)).save(source / "detail.jpg")
    (source / "scene.mp4").write_bytes(b"scene video")
    (source / "action.mp4").write_bytes(b"action video")
    paths = ProjectPaths(tmp_path / "project")
    paths.root.mkdir()
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)

    imported = import_standard_folder(
        source, SKU, paths,
        role_assignments={
            "front.jpg": "主参考图", "detail.jpg": "服装细节_正面",
            "scene.mp4": "场景参考", "action.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )
    materials = scan_project_materials(paths, SKU)
    run_dir = workflow.prepare(SKU, reference_group=Path(imported["group_manifest"]))
    run_record = workflow.store.load(run_dir)
    metadata = workflow._read_metadata(run_dir)
    rows = metadata["video_manifest"]["videos"]

    assert {Path(row["path"]).name for row in rows} == {
        imported["mapping"]["场景参考"][0], imported["mapping"]["动作参考视频"][0]
    }
    assert {row["role"] for row in rows} == {"scene_reference", "action_reference"}
    assert materials.scene_videos[0].name == imported["mapping"]["场景参考"][0]
    assert run_record.sku == SKU


def test_suggestions_continue_numbering_and_preserve_source_extension(tmp_path):
    source = tmp_path / "YF96400660 2"
    source.mkdir()
    (source / "main.png").write_bytes(b"main")
    (source / "room.webp").write_bytes(b"scene")
    (source / "motion.mov").write_bytes(b"motion")

    materials = tmp_path / "01_素材库" / SKU
    materials.mkdir(parents=True)
    (materials / f"{SKU}_场景参考_01.jpg").write_bytes(b"old scene")
    (materials / f"{SKU}_场景参考_02.png").write_bytes(b"older scene")
    (materials / f"{SKU}_动作参考_01.mp4").write_bytes(b"old motion")

    suggestions = suggest_standard_names(
        source,
        SKU,
        {
            "main.png": "主参考图",
            "room.webp": "场景参考",
            "motion.mov": "动作参考视频",
        },
        materials_root=tmp_path / "01_素材库",
    )

    assert suggestions == {
        "main.png": f"{SKU}_主参考图_01.png",
        "room.webp": f"{SKU}_场景参考_03.webp",
        "motion.mov": f"{SKU}_动作参考_02.mov",
    }


def test_png_named_action_reference_can_be_suggested_as_static_scene_image(tmp_path):
    source = tmp_path / "YF95452332"
    source.mkdir()
    (source / "YF95452332_动作参考_01.png").write_bytes(b"static image")
    (source / "YF95452332_主参考图_01.jpg").write_bytes(b"primary image")

    suggestions = suggest_standard_names(
        source,
        "YF95452332",
        {
            "YF95452332_动作参考_01.png": "场景参考",
            "YF95452332_主参考图_01.jpg": "主参考图",
        },
        materials_root=tmp_path / "01_素材库",
    )

    assert suggestions["YF95452332_动作参考_01.png"] == "YF95452332_场景参考_01.png"


def test_infer_sku_uses_unique_filename_identity_for_disambiguated_folder(tmp_path):
    source = tmp_path / "YF96400660 2"
    source.mkdir()
    (source / "YF96400660_动作参考_01.mp4").write_bytes(b"video")

    assert infer_sku(source) == "YF96400660"


def test_import_ignores_only_allowlisted_instruction_text_without_touching_source(tmp_path):
    source = tmp_path / "JF95496780"
    source.mkdir()
    instructions = {
        "需求.txt": "主参考图：front.jpg\n动作参考视频：motion.mp4\n",
        "审核标准.txt": "人工复核，不自动通过。\n",
    }
    for name, content in instructions.items():
        (source / name).write_text(content, encoding="utf-8")
    Image.new("RGB", (400, 600), (11, 21, 31)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (31, 21, 11)).save(source / "room.png")
    (source / "motion.mp4").write_bytes(b"offline motion")
    original_text = {name: (source / name).read_bytes() for name in instructions}
    roles = {
        "front.jpg": "主参考图",
        "room.png": "场景参考",
        "motion.mp4": "动作参考视频",
    }
    paths = ProjectPaths(tmp_path / "project")

    assert infer_sku(source) == "JF95496780"
    suggestions = suggest_standard_names(
        source, "JF95496780", roles, materials_root=paths.materials
    )
    result = import_standard_folder(
        source,
        "JF95496780",
        paths,
        role_assignments=roles,
        video_probe=lambda _path: True,
    )

    assert suggestions["front.jpg"] == "JF95496780_主参考图_01.jpg"
    assert result["sku"] == "JF95496780"
    assert all((source / name).read_bytes() == content for name, content in original_text.items())
    target = paths.materials / "JF95496780"
    assert "JF95496780_主参考图_01.jpg" in (target / "需求.txt").read_text(encoding="utf-8")
    assert "人工复核，不自动通过。" not in (target / "审核标准.txt").read_text(encoding="utf-8")


def test_import_still_rejects_unknown_nonmedia_file(tmp_path):
    source = tmp_path / "JF95496780"
    source.mkdir()
    (source / "notes.txt").write_text("unrecognized", encoding="utf-8")

    with pytest.raises(importer_module.ImportError, match="不支持的文件.*notes.txt"):
        infer_sku(source)


def test_suggestions_keep_uncertain_files_explicitly_pending(tmp_path):
    source = tmp_path / "YF95452332"
    source.mkdir()
    (source / "main.jpg").write_bytes(b"main")
    (source / "unknown.png").write_bytes(b"unknown")

    suggestions = suggest_standard_names(
        source,
        "YF95452332",
        {"main.jpg": "主参考图", "unknown.png": "待确认"},
        materials_root=tmp_path / "01_素材库",
    )

    assert suggestions["unknown.png"] == "待确认"


def test_import_stages_and_creates_formal_mapping_and_reference_group(tmp_path):
    source = tmp_path / "source" / "YF96400660 2"
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(
        source / f"{SKU}_主参考图_01.png"
    )
    Image.new("RGB", (400, 600), (30, 20, 10)).save(
        source / f"{SKU}_场景参考_01.png"
    )
    (source / f"{SKU}_动作参考_01.mp4").write_bytes(b"fake local video")
    original_hashes = {
        path.name: __import__("hashlib").sha256(path.read_bytes()).hexdigest()
        for path in source.iterdir()
    }

    result = import_standard_folder(
        source,
        SKU,
        ProjectPaths(tmp_path / "project"),
        video_probe=lambda _path: True,
    )

    target = tmp_path / "project" / "01_素材库" / SKU
    assert result["sku"] == SKU
    assert result["group_id"] == "group-0001"
    assert (target / "需求.txt").read_text(encoding="utf-8").count("场景参考：") == 1
    assert "动作参考视频：" in (target / "需求.txt").read_text(encoding="utf-8")
    assert (target / "审核标准.txt").is_file()
    assert (target / f"{SKU}_主参考图_01.png").is_file()
    assert (target / f"{SKU}_动作参考_01.mp4").is_file()
    assert Path(result["group_manifest"]).is_file()
    assert all(
        __import__("hashlib").sha256(path.read_bytes()).hexdigest() == original_hashes[path.name]
        for path in source.iterdir()
    )


def test_import_normalizes_user_named_files_by_explicit_offline_role_mapping(tmp_path):
    source = tmp_path / "source" / f"{SKU} 2"
    source.mkdir(parents=True)
    sources = {
        "motion.mp4": b"local motion video",
    }
    for name, payload in sources.items():
        (source / name).write_bytes(payload)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (20, 30, 40)).save(source / "room.png")
    sources.update({"front.jpg": (source / "front.jpg").read_bytes(), "room.png": (source / "room.png").read_bytes()})
    role_assignments = {
        "front.jpg": "主参考图",
        "room.png": "场景参考",
        "motion.mp4": "动作参考视频",
    }

    result = import_standard_folder(
        source,
        SKU,
        ProjectPaths(tmp_path / "project"),
        role_assignments=role_assignments,
        video_probe=lambda _path: True,
    )

    target = tmp_path / "project" / "01_素材库" / SKU
    assert result["mapping"] == {
        "主参考图": [f"{SKU}_主参考图_01.jpg"],
        "服装细节参考": [],
        "场景参考": [f"{SKU}_场景参考_01.png"],
        "动作参考图": [],
        "动作参考视频": [f"{SKU}_动作参考_01.mp4"],
    }
    assert (target / f"{SKU}_主参考图_01.jpg").read_bytes() == sources["front.jpg"]
    assert (target / f"{SKU}_场景参考_01.png").read_bytes() == sources["room.png"]
    assert (target / f"{SKU}_动作参考_01.mp4").read_bytes() == sources["motion.mp4"]
    assert {path.name for path in source.iterdir()} == set(sources)
    manifest = __import__("json").loads(Path(result["group_manifest"]).read_text(encoding="utf-8"))
    assert {item["source_name"] for item in manifest["files"]} == set(sources)
    assert {item["target_name"] for item in manifest["files"]} == {
        f"{SKU}_主参考图_01.jpg",
        f"{SKU}_场景参考_01.png",
        f"{SKU}_动作参考_01.mp4",
    }


def test_import_collision_cleanup_preserves_concurrent_reference_group_file(tmp_path, monkeypatch):
    source = tmp_path / "source" / SKU
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / f"{SKU}_主参考图_01.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(source / f"{SKU}_场景参考_01.png")
    (source / f"{SKU}_动作参考_01.mp4").write_bytes(b"offline fake video")
    paths = ProjectPaths(tmp_path / "project")
    group_path = paths.history / SKU / "group-0001.json"
    concurrent_payload = b"created by another importer"
    original_open = Path.open

    def create_concurrent_group(path, mode="r", *args, **kwargs):
        if path == group_path and mode == "xb":
            with original_open(path, "wb") as stream:
                stream.write(concurrent_payload)
            raise FileExistsError
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(importer_module.Path, "open", create_concurrent_group)

    with pytest.raises(importer_module.ImportError, match="参考组编号发生并发冲突"):
        import_standard_folder(source, SKU, paths, video_probe=lambda _path: True)

    assert group_path.read_bytes() == concurrent_payload


def test_import_fallback_cleanup_preserves_concurrent_target_file(tmp_path, monkeypatch):
    source = tmp_path / "source" / SKU
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(source / "room.png")
    (source / "motion.mp4").write_bytes(b"offline fake video")
    paths = ProjectPaths(tmp_path / "project")
    target_file = paths.materials / SKU / f"{SKU}_主参考图_01.jpg"
    concurrent_payload = b"concurrent external file"
    original_open = Path.open

    def no_hard_links(_source, _target):
        raise OSError("hard links are unavailable")

    def external_target(path, mode="r", *args, **kwargs):
        if path == target_file and mode == "xb":
            with original_open(path, "wb") as stream:
                stream.write(concurrent_payload)
            raise FileExistsError
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(importer_module.os, "link", no_hard_links)
    monkeypatch.setattr(importer_module.Path, "open", external_target)

    with pytest.raises(importer_module.ImportError, match="无法排他发布素材"):
        import_standard_folder(
            source,
            SKU,
            paths,
            role_assignments={
                "front.jpg": "主参考图",
                "room.png": "场景参考",
                "motion.mp4": "动作参考视频",
            },
            video_probe=lambda _path: True,
        )

    assert target_file.read_bytes() == concurrent_payload


def test_import_requirement_fallback_cleanup_preserves_concurrent_file(tmp_path, monkeypatch):
    source = tmp_path / "source" / SKU
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(source / "room.png")
    (source / "motion.mp4").write_bytes(b"offline fake video")
    paths = ProjectPaths(tmp_path / "project")
    request_path = paths.materials / SKU / "需求.txt"
    concurrent_payload = b"concurrent request file"
    original_open = Path.open

    def no_hard_links(_source, _target):
        raise OSError("hard links are unavailable")

    def external_request(path, mode="r", *args, **kwargs):
        if path == request_path and mode == "xb":
            with original_open(path, "wb") as stream:
                stream.write(concurrent_payload)
            raise FileExistsError
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(importer_module.os, "link", no_hard_links)
    monkeypatch.setattr(importer_module.Path, "open", external_request)

    with pytest.raises(importer_module.ImportError, match="无法排他创建需求.txt"):
        import_standard_folder(
            source,
            SKU,
            paths,
            role_assignments={
                "front.jpg": "主参考图",
                "room.png": "场景参考",
                "motion.mp4": "动作参考视频",
            },
            video_probe=lambda _path: True,
        )

    assert request_path.read_bytes() == concurrent_payload


def test_second_reference_group_reuses_same_hash_clothing_and_keeps_one_sku_folder(tmp_path):
    paths = ProjectPaths(tmp_path / "project")
    first = tmp_path / "source" / SKU
    first.mkdir(parents=True)
    detail_path = first / f"{SKU}_服装细节_正面_01.jpg"
    Image.new("RGB", (400, 600), (50, 60, 70)).save(detail_path, format="JPEG")
    detail_bytes = detail_path.read_bytes()
    Image.new("RGB", (400, 600), (10, 20, 30)).save(
        first / f"{SKU}_主参考图_01.png"
    )
    Image.new("RGB", (400, 600), (30, 20, 10)).save(
        first / f"{SKU}_场景参考_01.png"
    )
    (first / f"{SKU}_动作参考_01.mp4").write_bytes(b"video 1")
    import_standard_folder(first, SKU, paths, video_probe=lambda _path: True)

    second = tmp_path / "source" / f"{SKU} 2"
    second.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(
        second / f"{SKU}_主参考图_02.png"
    )
    (second / f"{SKU}_服装细节_正面_02.jpg").write_bytes(detail_bytes)
    Image.new("RGB", (400, 600), (80, 20, 10)).save(
        second / f"{SKU}_场景参考_02.png"
    )
    (second / f"{SKU}_动作参考_02.mp4").write_bytes(b"video 2")

    result = import_standard_folder(
        second, SKU, paths, video_probe=lambda _path: True
    )

    target = paths.materials / SKU
    assert result["group_id"] == "group-0002"
    assert result["reused_files"] == [f"{SKU}_服装细节_正面_01.jpg"]
    assert (target / f"{SKU}_场景参考_02.png").is_file()
    assert (target / f"{SKU}_动作参考_02.mp4").is_file()
    assert not (target / f"{SKU}_服装细节_正面_02.jpg").exists()
    assert {path.name for path in target.iterdir() if path.is_dir()} == set()


def test_import_and_prepare_analyzes_only_new_group_and_binds_version(tmp_path):
    source = tmp_path / "source" / f"{SKU} 2"
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(
        source / f"{SKU}_主参考图_01.png"
    )
    Image.new("RGB", (400, 600), (30, 20, 10)).save(
        source / f"{SKU}_场景参考_01.png"
    )
    (source / f"{SKU}_动作参考_01.mp4").write_bytes(b"fake local video")
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)

    result = import_and_prepare(
        source,
        SKU,
        workflow,
        video_probe=lambda _path: True,
    )

    run_dir = Path(result["run_dir"])
    metadata = workflow._read_metadata(run_dir)
    group = __import__("json").loads(Path(result["group_manifest"]).read_text(encoding="utf-8"))
    assert result["version"] == "v001"
    assert metadata["reference_group_id"] == "group-0001"
    assert metadata["reference_group_sha256"] == __import__("hashlib").sha256(
        Path(result["group_manifest"]).read_bytes()
    ).hexdigest()
    assert group["video_version"] == "v001"
    assert [Path(row["path"]).name for row in metadata["video_manifest"]["videos"]] == [
        f"{SKU}_动作参考_01.mp4"
    ]


def test_prepare_existing_reference_group_creates_new_version_without_duplicate_group(tmp_path):
    source = tmp_path / "source" / SKU
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(source / "scene.png")
    (source / "motion.mp4").write_bytes(b"local motion")
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)
    first = import_and_prepare(
        source,
        SKU,
        workflow,
        role_assignments={
            "front.jpg": "主参考图",
            "scene.png": "场景参考",
            "motion.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )
    manifest = Path(first["group_manifest"])
    original_materials = {
        path.name: path.read_bytes()
        for path in (paths.materials / SKU).iterdir()
        if path.is_file()
    }

    second = prepare_existing_reference_group(manifest, SKU, workflow)

    assert second["version"] == "v002"
    assert second["group_id"] == "group-0001"
    assert [path.name for path in (paths.history / SKU).glob("group-*.json")] == [
        "group-0001.json"
    ]
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assert record["video_version"] == "v002"
    assert [item["version"] for item in record["video_versions"]] == ["v001", "v002"]
    metadata = workflow._read_metadata(Path(second["run_dir"]))
    assert metadata["reference_group_id"] == "group-0001"
    assert metadata["reference_group_sha256"] == __import__("hashlib").sha256(
        manifest.read_bytes()
    ).hexdigest()
    assert {
        path.name: path.read_bytes()
        for path in (paths.materials / SKU).iterdir()
        if path.is_file()
    } == original_materials


def test_import_and_prepare_passes_explicit_role_mapping_into_offline_analysis(tmp_path):
    source = tmp_path / "source" / f"{SKU} 2"
    source.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(source / "front.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(source / "room.png")
    (source / "motion.mp4").write_bytes(b"offline fake motion")
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)

    result = import_and_prepare(
        source,
        SKU,
        workflow,
        role_assignments={
            "front.jpg": "主参考图",
            "room.png": "场景参考",
            "motion.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )

    assert result["version"] == "v001"
    assert result["name_mapping"] == {
        "front.jpg": f"{SKU}_主参考图_01.jpg",
        "room.png": f"{SKU}_场景参考_01.png",
        "motion.mp4": f"{SKU}_动作参考_01.mp4",
    }
    metadata = workflow._read_metadata(Path(result["run_dir"]))
    assert [Path(row["path"]).name for row in metadata["video_manifest"]["videos"]] == [
        f"{SKU}_动作参考_01.mp4"
    ]


def test_static_action_reference_is_group_linked_but_not_uploaded_as_garment_asset(tmp_path):
    sku = "YF95452332"
    source = tmp_path / "source" / sku
    source.mkdir(parents=True)
    image_roles = {
        "main.jpg": "主参考图",
        "front.jpg": "服装细节_正面",
        "back.jpg": "服装细节_背面",
        "fabric.jpg": "服装细节_面料",
        "action.png": "动作参考图",
    }
    for index, name in enumerate(image_roles, start=1):
        image_format = "PNG" if name.endswith(".png") else "JPEG"
        Image.new("RGB", (400, 600), (index * 10, index * 20, index * 5)).save(
            source / name, format=image_format
        )
    (source / "motion.mp4").write_bytes(b"offline action video")
    roles = {**image_roles, "motion.mp4": "动作参考视频"}
    original = {path.name: path.read_bytes() for path in source.iterdir()}
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)

    result = import_and_prepare(
        source,
        sku,
        workflow,
        role_assignments=roles,
        video_probe=lambda _path: True,
    )

    manifest = __import__("json").loads(Path(result["group_manifest"]).read_text(encoding="utf-8"))
    metadata = workflow._read_metadata(Path(result["run_dir"]))
    assert result["name_mapping"]["action.png"] == f"{sku}_动作参考_01.png"
    assert manifest["reference_files"]["动作参考图"] == [f"{sku}_动作参考_01.png"]
    assert metadata["material_roles"]["动作参考图"] == [f"{sku}_动作参考_01.png"]
    assert len(metadata["prepared"]["references"]) == 3
    assert all(
        item["source"].split("/")[-1] != f"{sku}_动作参考_01.png"
        for item in metadata["prepared"]["references"]
    )
    assert {path.name: path.read_bytes() for path in source.iterdir()} == original


def test_prepare_validates_only_the_selected_group_when_sku_has_two_primary_images(tmp_path):
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)
    first = tmp_path / "source" / SKU
    first.mkdir(parents=True)
    Image.new("RGB", (400, 600), (10, 20, 30)).save(first / "front.jpg")
    Image.new("RGB", (400, 600), (30, 20, 10)).save(first / "scene.png")
    (first / "motion.mp4").write_bytes(b"first local motion")
    first_result = import_standard_folder(
        first,
        SKU,
        paths,
        role_assignments={
            "front.jpg": "主参考图",
            "scene.png": "场景参考",
            "motion.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )
    second = tmp_path / "source" / f"{SKU} 2"
    second.mkdir(parents=True)
    Image.new("RGB", (400, 600), (40, 50, 60)).save(second / "main.jpg")
    Image.new("RGB", (400, 600), (60, 50, 40)).save(second / "room.png")
    (second / "walk.mp4").write_bytes(b"second local motion")
    second_result = import_standard_folder(
        second,
        SKU,
        paths,
        role_assignments={
            "main.jpg": "主参考图",
            "room.png": "场景参考",
            "walk.mp4": "动作参考视频",
        },
        video_probe=lambda _path: True,
    )

    run_dir = workflow.prepare(SKU, reference_group=Path(second_result["group_manifest"]))
    metadata = workflow._read_metadata(run_dir)
    second_manifest = __import__("json").loads(
        Path(second_result["group_manifest"]).read_text(encoding="utf-8")
    )

    assert second_manifest["group_id"] == "group-0002"
    assert metadata["reference_group_id"] == "group-0002"
    assert [item["source"].split("/")[-1] for item in metadata["prepared"]["references"]] == [
        second_manifest["reference_files"]["场景参考"][0]
    ]
    assert first_result["group_id"] == "group-0001"


def test_paid_gate_checks_selected_group_only_and_rejects_selected_sha_change(tmp_path):
    paths = ProjectPaths(tmp_path / "project")
    workflow = Workflow(paths, video_analyzer=_offline_analyzer)
    groups = []
    for index, folder_name in enumerate((SKU, f"{SKU} 2"), start=1):
        source = tmp_path / "source" / folder_name
        source.mkdir(parents=True)
        Image.new("RGB", (400, 600), (10 * index, 20, 30)).save(source / "front.jpg")
        Image.new("RGB", (400, 600), (30, 20 * index, 10)).save(source / "scene.png")
        (source / "motion.mp4").write_bytes(f"local motion {index}".encode())
        imported = import_standard_folder(
            source,
            SKU,
            paths,
            role_assignments={
                "front.jpg": "主参考图",
                "scene.png": "场景参考",
                "motion.mp4": "动作参考视频",
            },
            video_probe=lambda _path: True,
        )
        groups.append(imported)
    selected = groups[1]
    run_dir = workflow.prepare(SKU, reference_group=Path(selected["group_manifest"]))
    metadata = workflow._read_metadata(run_dir)

    old_main = paths.materials / SKU / groups[0]["mapping"]["主参考图"][0]
    Image.new("RGB", (400, 600), (90, 80, 70)).save(old_main)
    assert workflow._prepare_current_assets(workflow._load_run(run_dir), metadata)
    workflow._verify_reference_video_sources(metadata)

    selected_scene = paths.materials / SKU / selected["mapping"]["场景参考"][0]
    Image.new("RGB", (400, 600), (99, 88, 77)).save(selected_scene)
    with pytest.raises(WorkflowError, match="SHA-256 不匹配"):
        workflow._prepare_current_assets(workflow._load_run(run_dir), metadata)
    with pytest.raises(WorkflowError, match="SHA-256 不匹配"):
        workflow._verify_reference_video_sources(metadata)
