import hashlib
import os
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw
import pytest

import kling_workflow.assets as assets_module
from kling_workflow.assets import (
    AssetError,
    element_fingerprint,
    prepare_api_images,
    scan_project_materials,
    scan_sku_images,
)
from kling_workflow.models import ProjectPaths


@pytest.fixture
def project(tmp_path):
    return ProjectPaths(tmp_path)


@pytest.fixture
def make_image():
    def create(path, *, size=(1200, 1600), color=(240, 240, 240), image_format=None):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
        Image.new("RGB", size, color).save(path, format=image_format or formats[path.suffix.lower()])
        return path

    return create


def sku_dir(project, sku="KF1"):
    return project.root / "02款号参考图" / sku


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_snapshot(root):
    return {
        path.relative_to(root).as_posix(): (
            path.is_dir(), None if path.is_dir() else path.read_bytes()
        )
        for path in root.rglob("*")
    }


def test_scan_requires_exactly_one_front_image(project, make_image):
    make_image(sku_dir(project) / "01侧面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")

    with pytest.raises(AssetError, match="恰好一张.*正面"):
        scan_sku_images(project, "KF1")


def test_scan_rejects_more_than_four_without_dropping(project, make_image):
    for name in ("01正面.jpg", "02侧面.jpg", "03背面.jpg", "04细节.jpg", "05细节.jpg"):
        make_image(sku_dir(project) / name)

    with pytest.raises(AssetError, match="最多 4 张"):
        scan_sku_images(project, "KF1")


def test_scan_rejects_fewer_than_two_images(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg")

    with pytest.raises(AssetError, match="2–4 张"):
        scan_sku_images(project, "KF1")


def test_legacy_image_scan_ignores_bound_video_media(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    (sku_dir(project) / "03动作参考.mp4").write_bytes(b"video fixture")

    assets = scan_sku_images(project, "KF1")

    assert {asset.path.name for asset in assets} == {"01正面.jpg", "02背面.jpg"}


def test_scan_rejects_multiple_front_images(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02正面细节.jpg")
    make_image(sku_dir(project) / "03背面.jpg")

    with pytest.raises(AssetError, match="恰好一张.*正面"):
        scan_sku_images(project, "KF1")


def test_scan_accepts_four_images_without_omitting_any(project, make_image):
    names = ("01正面.jpg", "02侧面.jpg", "03背面.jpg", "04细节.jpg")
    for name in names:
        make_image(sku_dir(project) / name)

    assets = scan_sku_images(project, "KF1")

    assert [asset.path.name for asset in assets] == list(names)


def test_scan_rejects_unsupported_files_instead_of_omitting_them(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02侧面.jpg")
    (sku_dir(project) / "03背面.gif").write_bytes(b"not a supported image")

    with pytest.raises(AssetError, match="不支持或无法识别.*03背面.gif"):
        scan_sku_images(project, "KF1")


def test_scan_accepts_image_content_when_suffix_does_not_match(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg", image_format="PNG")
    make_image(sku_dir(project) / "02侧面.jpg")

    assets = scan_sku_images(project, "KF1")

    assert len(assets) == 2


def test_scan_and_prepare_accept_arbitrary_decodable_image_suffixes(project, make_image, tmp_path):
    front = make_image(sku_dir(project) / "01正面.bin", image_format="TIFF")
    reference = make_image(sku_dir(project) / "02背面.tiff", image_format="TIFF")

    assets = scan_sku_images(project, "KF1")
    prepared = prepare_api_images(assets, tmp_path / "run")

    assert {asset.path for asset in assets} == {front, reference}
    assert all(item.api_path.suffix.lower() in {".jpg", ".png"} for item in (prepared.frontal, *prepared.references))


def test_current_sku_preflight_classifies_only_local_files_and_marks_ambiguous_names(tmp_path):
    import kling_workflow.assets as module

    classify = getattr(module, "classify_current_sku_files", None)
    assert callable(classify), "当前款号全文件分类预检尚未实现"
    folder = tmp_path / "KF1"
    folder.mkdir()
    for name, contents in (
        ("正面.jpg", b"front"),
        ("背面.png", b"back"),
        ("动作.mp4", b"action"),
        ("店铺场景.png", b"scene-image"),
        ("场景街景.mov", b"scene-video"),
        ("面料.jpg", b"fabric"),
        ("说明.txt", b"notes"),
        ("未命名.jpg", b"ambiguous"),
    ):
        (folder / name).write_bytes(contents)

    classified = classify(folder)

    assert set(classified) >= {
        "garment_front", "garment_back", "action_reference",
        "scene_reference", "fabric_reference", "unrelated", "needs_review",
    }
    assert [Path(item).name for item in classified["garment_front"]] == ["正面.jpg"]
    assert [Path(item).name for item in classified["garment_back"]] == ["背面.png"]
    assert [Path(item).name for item in classified["action_reference"]] == ["动作.mp4"]
    scenes = {Path(item["path"]).name: item["media_type"] for item in classified["scene_reference"]}
    assert scenes == {"店铺场景.png": "image", "场景街景.mov": "video"}
    assert [Path(item).name for item in classified["fabric_reference"]] == ["面料.jpg"]
    assert [Path(item).name for item in classified["unrelated"]] == ["说明.txt"]
    assert [Path(item).name for item in classified["needs_review"]] == ["未命名.jpg"]
    assert len(classified["unrelated"]) == 1


def test_current_sku_classifier_checks_media_type_before_filename_role(tmp_path):
    from kling_workflow.assets import classify_current_sku_files

    folder = tmp_path / "KF1"
    folder.mkdir()
    (folder / "正面说明.txt").write_text("notes", encoding="utf-8")
    (folder / "正面.mp4").write_bytes(b"video")
    (folder / "背面.mov").write_bytes(b"video")

    classified = classify_current_sku_files(folder)

    assert [path.name for path in classified["unrelated"]] == ["正面说明.txt"]
    assert [path.name for path in classified["needs_review"]] == ["正面.mp4", "背面.mov"]
    assert not classified["garment_front"]
    assert not classified["garment_back"]


def test_readonly_integration_on_formal_materials_directory():
    root = Path(__file__).resolve().parents[1]
    sku = "JF95496780"
    folder = root / "01_素材库" / sku
    if not folder.is_dir():
        pytest.skip("formal project sample is not present in this checkout")
    if not (folder / "需求.txt").is_file():
        pytest.skip("该款为 1–5 分组结构，不走根目录平铺+需求.txt 的老式扫描路径")

    before = {
        item.name: (item.stat().st_size, item.stat().st_mtime_ns)
        for item in folder.iterdir() if item.is_file()
    }
    materials = scan_project_materials(ProjectPaths(root), sku)
    after = {
        item.name: (item.stat().st_size, item.stat().st_mtime_ns)
        for item in folder.iterdir() if item.is_file()
    }

    assert before == after
    assert len(materials.images) >= 2
    assert [path.name for path in materials.action_videos] == [f"{sku}_动作参考_01.mp4"]


def test_scan_and_prepare_accept_jpeg_suffix_with_real_mpo_container(tmp_path):
    sku = "JF95496780"
    folder = tmp_path / "project" / "01_素材库" / sku
    folder.mkdir(parents=True)
    source_bytes = {}
    for index, name in enumerate(("main.jpg", "detail.jpg", "scene.jpg"), start=1):
        Image.new("RGB", (400, 600), (index * 20, index * 10, index * 5)).save(
            folder / name,
            format="MPO",
            save_all=True,
            append_images=[Image.new("RGB", (400, 600), (index * 5, index * 10, index * 20))],
        )
        source_bytes[name] = (folder / name).read_bytes()
        with Image.open(folder / name) as source:
            assert source.format == "MPO"
    (folder / "需求.txt").write_text(
        "主参考图：main.jpg\n"
        "服装细节参考：detail.jpg\n"
        "场景参考：scene.jpg\n"
        "动作参考视频：无\n",
        encoding="utf-8",
    )
    (folder / "审核标准.txt").write_text("人工复核。\n", encoding="utf-8")
    paths = ProjectPaths(tmp_path / "project")

    materials = scan_project_materials(paths, sku)
    prepared = prepare_api_images(materials.images, tmp_path / "run" / "v001")

    assert len(materials.images) == 3
    for item in (prepared.frontal, *prepared.references):
        with Image.open(item.api_path) as api_image:
            assert api_image.format == "MPO"
            assert api_image.size == (400, 600)
        assert item.api_path.read_bytes() == source_bytes[item.source.name]
    assert {path.name: path.read_bytes() for path in folder.glob("*.jpg")} == source_bytes


@pytest.mark.parametrize(
    ("size", "message"),
    [((299, 1200), "边长.*300"), ((1200, 299), "边长.*300"), ((300, 1000), "比例"), ((1000, 300), "比例")],
)
def test_scan_rejects_images_outside_api_dimensions_or_ratio(project, make_image, size, message):
    make_image(sku_dir(project) / "01正面.jpg", size=size)
    make_image(sku_dir(project) / "02侧面.jpg")

    with pytest.raises(AssetError, match=message):
        scan_sku_images(project, "KF1")


def test_scan_accepts_inclusive_ratio_boundaries_and_sorts_roles(project, make_image):
    make_image(sku_dir(project) / "03正面.jpg", size=(400, 1000))
    make_image(sku_dir(project) / "02背面.jpg", size=(2500, 1000))

    assets = scan_sku_images(project, "KF1")

    assert [(item.path.name, item.role) for item in assets] == [
        ("02背面.jpg", "reference"),
        ("03正面.jpg", "frontal"),
    ]
    assert all(len(item.sha256) == 64 for item in assets)


def test_prepare_converts_webp_and_preserves_first_frame_ratio_without_touching_sources(project, make_image, tmp_path):
    front = make_image(sku_dir(project) / "01正面.webp", size=(1200, 1200))
    draw_front = Image.open(front).convert("RGB")
    ImageDraw.Draw(draw_front).rectangle((350, 250, 850, 950), fill=(255, 0, 0))
    draw_front.save(front, format="WEBP", lossless=True)
    reference = make_image(sku_dir(project) / "02背面.jpg", size=(1200, 1600))
    before = {path: digest(path) for path in (front, reference)}

    prepared = prepare_api_images(scan_sku_images(project, "KF1"), tmp_path / "run")

    with Image.open(prepared.first_frame) as first_frame:
        assert first_frame.size == (1200, 1200)
        assert first_frame.getpixel((0, 0)) == (240, 240, 240)
        assert first_frame.getpixel((600, 600)) == (255, 0, 0)
    assert prepared.frontal.api_path.suffix.lower() == ".png"
    assert prepared.frontal.api_path != front
    assert prepared.frontal.source_sha256 == before[front]
    assert prepared.frontal.derived_sha256 == digest(prepared.frontal.api_path)
    assert prepared.references[0].source_sha256 == before[reference]
    assert prepared.references[0].derived_sha256 == digest(prepared.references[0].api_path)
    assert prepared.references[0].derived_sha256 == prepared.references[0].source_sha256
    assert all(digest(path) == source_hash for path, source_hash in before.items())
    assert prepared.first_frame.is_relative_to(tmp_path / "run")
    assert all(item.api_path.is_relative_to(tmp_path / "run") for item in (prepared.frontal, *prepared.references))


def test_prepare_reuses_same_first_frame_for_the_same_sources(project, make_image, tmp_path):
    make_image(sku_dir(project) / "01正面.jpg", size=(900, 1600), color=(220, 30, 80))
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")

    first = prepare_api_images(assets, tmp_path / "run")
    first_bytes = first.first_frame.read_bytes()
    second = prepare_api_images(assets, tmp_path / "run")

    assert second.first_frame == first.first_frame
    assert second.first_frame.read_bytes() == first_bytes


@pytest.mark.parametrize("output_kind", ["same-directory", "nested-directory", "ancestor-directory"])
def test_prepare_rejects_output_directory_overlapping_sources_before_writing(
    project, make_image, tmp_path, output_kind
):
    source_dir = sku_dir(project)
    front = make_image(source_dir / "01正面.jpg")
    reference = make_image(source_dir / "02背面.jpg")
    before = {path: path.read_bytes() for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    before_tree = tree_snapshot(project.root)
    run_dir = {
        "same-directory": source_dir,
        "nested-directory": source_dir / "derived",
        "ancestor-directory": project.root,
    }[output_kind]

    with pytest.raises(AssetError, match="输出.*源素材"):
        prepare_api_images(assets, run_dir)

    assert {path: path.read_bytes() for path in before} == before
    assert {path.name for path in source_dir.iterdir()} == {front.name, reference.name}
    assert tree_snapshot(project.root) == before_tree


def test_prepare_rejects_output_directory_symlink_to_source_before_writing(
    project, make_image, tmp_path
):
    source_dir = sku_dir(project)
    front = make_image(source_dir / "01正面.jpg")
    reference = make_image(source_dir / "02背面.jpg")
    before = {path: path.read_bytes() for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    alias = tmp_path / "source-alias"
    try:
        alias.symlink_to(source_dir, target_is_directory=True)
    except OSError as exc:
        junction = subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", str(alias), str(source_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if junction.returncode != 0 or not alias.exists():
            pytest.skip(f"此 Windows 环境不允许创建目录链接或 junction：{exc}; {junction.stderr}")

    try:
        with pytest.raises(AssetError, match="输出.*源素材|重解析点"):
            prepare_api_images(assets, alias)

        assert {path: path.read_bytes() for path in before} == before
        assert {path.name for path in source_dir.iterdir()} == {front.name, reference.name}
    finally:
        if alias.exists() and getattr(alias.lstat(), "st_file_attributes", 0) & 0x400:
            os.rmdir(alias)


def test_prepare_rejects_windows_reparse_component_before_creating_output(
    project, make_image, tmp_path, monkeypatch
):
    front = make_image(sku_dir(project) / "01正面.jpg")
    reference = make_image(sku_dir(project) / "02背面.jpg")
    source_hashes = {path: digest(path) for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    reparse_component = tmp_path / "junction-component"
    reparse_component.mkdir()
    lstat = Path.lstat

    def mark_as_reparse(path):
        metadata = lstat(path)
        if path == reparse_component:
            return type(
                "ReparseStat",
                (),
                {"st_mode": metadata.st_mode, "st_file_attributes": 0x400},
            )()
        return metadata

    monkeypatch.setattr(Path, "lstat", mark_as_reparse)

    with pytest.raises(AssetError, match="重解析点"):
        prepare_api_images(assets, reparse_component / "run")

    assert {path: digest(path) for path in source_hashes} == source_hashes
    assert list(reparse_component.iterdir()) == []


def test_prepare_compresses_oversize_copy_without_downscaling_below_1080(project, make_image, tmp_path):
    source = sku_dir(project) / "01正面.jpg"
    source.parent.mkdir(parents=True, exist_ok=True)
    pixels = random.Random(7).randbytes(3000 * 3000 * 3)
    Image.frombytes("RGB", (3000, 3000), pixels).save(source, format="JPEG", quality=100, subsampling=0)
    make_image(sku_dir(project) / "02背面.jpg")
    before = digest(source)
    assert source.stat().st_size > 10 * 1024 * 1024

    prepared = prepare_api_images(scan_sku_images(project, "KF1"), tmp_path / "run")

    with Image.open(prepared.frontal.api_path) as converted:
        assert max(converted.size) >= 1080
        assert converted.format == "JPEG"
    assert prepared.frontal.api_path.stat().st_size <= 10 * 1024 * 1024
    assert prepared.frontal.source_sha256 == before
    assert digest(source) == before


def test_prepare_rejects_source_changed_after_scan(project, make_image, tmp_path):
    source = make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    make_image(source, color=(20, 40, 60))
    changed_after_scan = source.read_bytes()

    with pytest.raises(AssetError, match="扫描后.*变化"):
        prepare_api_images(assets, tmp_path / "run")
    assert source.read_bytes() == changed_after_scan
    assert not (tmp_path / "run").exists()


def test_scan_binds_metadata_and_hash_to_bytes_captured_before_jpeg_png_swap(
    project, make_image, tmp_path, monkeypatch
):
    front = make_image(sku_dir(project) / "01正面.jpg", size=(500, 500), image_format="JPEG")
    make_image(sku_dir(project) / "02背面.jpg")
    original_bytes = front.read_bytes()
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    path_read_bytes = Path.read_bytes
    file_hash = assets_module.sha256_file
    swapped = False

    def read_and_swap(path):
        nonlocal swapped
        payload = path_read_bytes(path)
        if path == front and not swapped:
            swapped = True
            make_image(front, size=(100, 100), image_format="PNG")
        return payload

    def hash_after_swap(path):
        nonlocal swapped
        if path == front and not swapped:
            swapped = True
            make_image(front, size=(100, 100), image_format="PNG")
        return file_hash(path)

    monkeypatch.setattr(Path, "read_bytes", read_and_swap)
    monkeypatch.setattr(assets_module, "sha256_file", hash_after_swap)

    assets = scan_sku_images(project, "KF1")
    frontal = next(asset for asset in assets if asset.role == "frontal")
    swapped_bytes = front.read_bytes()

    assert (frontal.width, frontal.height, frontal.sha256) == (500, 500, original_hash)
    assert hashlib.sha256(swapped_bytes).hexdigest() != original_hash
    with pytest.raises(AssetError, match="扫描后发生变化"):
        prepare_api_images(assets, tmp_path / "run")
    assert not (tmp_path / "run").exists()
    assert front.read_bytes() == swapped_bytes


def test_prepare_derives_from_the_validated_snapshot_when_source_swaps_and_returns(
    project, make_image, tmp_path, monkeypatch
):
    front = make_image(sku_dir(project) / "01正面.jpg", size=(500, 500), image_format="JPEG")
    make_image(sku_dir(project) / "02背面.jpg")
    original_bytes = front.read_bytes()
    bad_png = tmp_path / "small.png"
    make_image(bad_png, size=(100, 100), image_format="PNG")
    bad_bytes = bad_png.read_bytes()
    assets = scan_sku_images(project, "KF1")
    make_copy = assets_module._make_api_copy

    def swap_while_copying(asset):
        if asset.path == front:
            front.write_bytes(bad_bytes)
            try:
                return make_copy(asset)
            finally:
                front.write_bytes(original_bytes)
        return make_copy(asset)

    monkeypatch.setattr(assets_module, "_make_api_copy", swap_while_copying)
    prepared = prepare_api_images(assets, tmp_path / "run")

    with Image.open(prepared.frontal.api_path) as derived:
        assert (derived.size, derived.format) == ((500, 500), "JPEG")
    assert hashlib.sha256(front.read_bytes()).digest() == hashlib.sha256(original_bytes).digest()


def test_prepare_rejects_source_modified_while_creating_derived_copy(
    project, make_image, tmp_path, monkeypatch
):
    source = make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    make_copy = assets_module._make_api_copy
    modified_bytes = []

    def modify_after_copy(asset):
        result = make_copy(asset)
        if asset.path == source:
            make_image(source, color=(10, 20, 30))
            modified_bytes.append(source.read_bytes())
        return result

    monkeypatch.setattr(assets_module, "_make_api_copy", modify_after_copy)

    with pytest.raises(AssetError, match="源图在扫描后发生变化"):
        prepare_api_images(assets, tmp_path / "run")

    assert source.read_bytes() == modified_bytes[0]
    assert not (tmp_path / "run").exists()
    assert not (tmp_path / "run" / "api_images").exists()


def test_prepare_stops_when_size_limit_cannot_be_met_without_low_resolution(
    project, make_image, tmp_path, monkeypatch
):
    source = make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    before = digest(source)
    assets = scan_sku_images(project, "KF1")
    monkeypatch.setattr("kling_workflow.assets.MAX_BYTES", 1)

    with pytest.raises(AssetError, match="1080 像素以下"):
        prepare_api_images(assets, tmp_path / "run")

    assert digest(source) == before
    assert not (tmp_path / "run").exists()
    assert not (tmp_path / "run" / "api_images").exists()


def test_prepare_reuses_identical_existing_outputs_without_replacing_them(project, make_image, tmp_path):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    first = prepare_api_images(assets, tmp_path / "run")
    paths = (*[item.api_path for item in (first.frontal, *first.references)], first.first_frame)
    before = {path: (path.read_bytes(), path.stat().st_ino) for path in paths}

    second = prepare_api_images(assets, tmp_path / "run")
    after_paths = (*[item.api_path for item in (second.frontal, *second.references)], second.first_frame)

    assert after_paths == paths
    assert {path: (path.read_bytes(), path.stat().st_ino) for path in after_paths} == before


def test_prepare_preserves_conflicting_existing_output_and_other_files(project, make_image, tmp_path):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    source_hashes = {asset.path: asset.sha256 for asset in assets}
    prepared = prepare_api_images(assets, tmp_path / "run")
    outputs = (*[item.api_path for item in (prepared.frontal, *prepared.references)], prepared.first_frame)
    conflict = outputs[0]
    conflict.write_bytes(b"pre-existing conflicting artifact")
    before = {path: path.read_bytes() for path in outputs}

    with pytest.raises(AssetError, match="现有输出内容冲突"):
        prepare_api_images(assets, tmp_path / "run")

    assert {path: path.read_bytes() for path in outputs} == before
    assert {path: digest(path) for path in source_hashes} == source_hashes


def test_prepare_rolls_back_only_new_files_after_second_publish_failure_and_allows_retry(
    project, make_image, tmp_path, monkeypatch
):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    source_hashes = {asset.path: asset.sha256 for asset in assets}
    run_dir = tmp_path / "run"
    initial = prepare_api_images(assets, run_dir)
    outputs = (*[item.api_path for item in (initial.frontal, *initial.references)], initial.first_frame)
    reused = outputs[0]
    reused_before = (reused.read_bytes(), reused.stat().st_ino)
    for path in outputs[1:]:
        path.unlink()
    publish = getattr(assets_module, "_publish_exclusive", None)
    calls = 0

    def fail_second_publish(temp_path, target_path):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected second publish error")
        assert publish is not None
        return publish(temp_path, target_path)

    monkeypatch.setattr(assets_module, "_publish_exclusive", fail_second_publish, raising=False)

    with pytest.raises(AssetError, match="衍生图片") as raised:
        prepare_api_images(assets, run_dir)
    assert isinstance(raised.value.__cause__, OSError)
    assert (reused.read_bytes(), reused.stat().st_ino) == reused_before
    assert all(not path.exists() for path in outputs[1:])
    assert not list(run_dir.rglob("*.tmp-*"))
    assert {path: digest(path) for path in source_hashes} == source_hashes

    monkeypatch.undo()
    retried = prepare_api_images(assets, run_dir)
    assert all(path.is_file() for path in (*[item.api_path for item in (retried.frontal, *retried.references)], retried.first_frame))
    assert (reused.read_bytes(), reused.stat().st_ino) == reused_before


def test_prepare_rolls_back_file_published_before_publish_reports_failure(
    project, make_image, tmp_path, monkeypatch
):
    make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    source_hashes = {asset.path: asset.sha256 for asset in assets}
    run_dir = tmp_path / "run"
    initial = prepare_api_images(assets, run_dir)
    outputs = (*[item.api_path for item in (initial.frontal, *initial.references)], initial.first_frame)
    reused = outputs[0]
    reused_before = (reused.read_bytes(), reused.stat().st_ino)
    for path in outputs[1:]:
        path.unlink()
    publish = assets_module._publish_exclusive

    def publish_then_fail(temp_path, target_path):
        publish(temp_path, target_path)
        raise OSError("injected failure after publish")

    monkeypatch.setattr(assets_module, "_publish_exclusive", publish_then_fail)

    with pytest.raises(AssetError, match="衍生图片") as raised:
        prepare_api_images(assets, run_dir)

    assert isinstance(raised.value.__cause__, OSError)
    assert (reused.read_bytes(), reused.stat().st_ino) == reused_before
    assert all(not path.exists() for path in outputs[1:])
    assert not list(run_dir.rglob("*.tmp-*"))
    assert {path: digest(path) for path in source_hashes} == source_hashes


def test_prepare_wraps_pillow_save_error_with_source_path_and_cause(project, make_image, tmp_path, monkeypatch):
    front = make_image(sku_dir(project) / "01正面.webp")
    make_image(sku_dir(project) / "02背面.jpg")
    before = {path: digest(path) for path in (front, sku_dir(project) / "02背面.jpg")}
    assets = scan_sku_images(project, "KF1")
    save = Image.Image.save

    def fail_png_save(image, fp, format=None, **params):
        if format == "PNG":
            raise OSError("injected Pillow save error")
        return save(image, fp, format=format, **params)

    monkeypatch.setattr(Image.Image, "save", fail_png_save)

    with pytest.raises(AssetError, match="01正面.webp") as raised:
        prepare_api_images(assets, tmp_path / "run")

    assert isinstance(raised.value.__cause__, OSError)
    assert {path: digest(path) for path in before} == before
    assert not (tmp_path / "run").exists()


def test_prepare_wraps_output_stat_error_with_path(project, make_image, tmp_path, monkeypatch):
    front = make_image(sku_dir(project) / "01正面.jpg")
    reference = make_image(sku_dir(project) / "02背面.jpg")
    source_hashes = {path: digest(path) for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    run_dir = tmp_path / "run"
    lstat = Path.lstat

    def fail_run_dir_stat(path):
        if path == run_dir:
            raise PermissionError("injected stat error")
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", fail_run_dir_stat)

    with pytest.raises(AssetError, match="run") as raised:
        prepare_api_images(assets, run_dir)

    assert isinstance(raised.value.__cause__, PermissionError)
    assert {path: digest(path) for path in source_hashes} == source_hashes
    assert not run_dir.exists()


def test_prepare_wraps_mkdir_error_with_output_path(project, make_image, tmp_path, monkeypatch):
    front = make_image(sku_dir(project) / "01正面.jpg")
    reference = make_image(sku_dir(project) / "02背面.jpg")
    source_hashes = {path: digest(path) for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    run_dir = tmp_path / "run"
    mkdir = Path.mkdir

    def fail_api_dir_mkdir(path, *args, **kwargs):
        if path.name == "api_images":
            raise PermissionError("injected mkdir error")
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_api_dir_mkdir)

    with pytest.raises(AssetError, match="api_images") as raised:
        prepare_api_images(assets, run_dir)

    assert isinstance(raised.value.__cause__, PermissionError)
    assert {path: digest(path) for path in source_hashes} == source_hashes
    assert not run_dir.exists()


def test_prepare_closes_descriptor_and_removes_unique_temp_when_opening_temp_fails(
    project, make_image, tmp_path, monkeypatch
):
    front = make_image(sku_dir(project) / "01正面.webp")
    reference = make_image(sku_dir(project) / "02背面.jpg")
    before = {path: digest(path) for path in (front, reference)}
    assets = scan_sku_images(project, "KF1")
    descriptors = []

    def fail_fdopen(descriptor, *args, **kwargs):
        descriptors.append(descriptor)
        raise OSError("injected fdopen error")

    monkeypatch.setattr(assets_module.os, "fdopen", fail_fdopen)

    with pytest.raises(AssetError, match="临时文件") as raised:
        prepare_api_images(assets, tmp_path / "run")

    assert isinstance(raised.value.__cause__, OSError)
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    assert not list(tmp_path.rglob("*.tmp-*"))
    assert not (tmp_path / "run").exists()
    assert {path: digest(path) for path in before} == before


def test_element_fingerprint_is_stable_across_run_directories_and_changes_with_source(tmp_path, make_image):
    project_a = ProjectPaths(tmp_path / "a")
    project_b = ProjectPaths(tmp_path / "b")
    for project in (project_a, project_b):
        make_image(sku_dir(project) / "01正面.png", color=(80, 90, 100))
        make_image(sku_dir(project) / "02背面.jpg", color=(120, 130, 140))

    prepared_a = prepare_api_images(scan_sku_images(project_a, "KF1"), tmp_path / "run-a")
    prepared_b = prepare_api_images(scan_sku_images(project_b, "KF1"), tmp_path / "run-b")
    fingerprint = element_fingerprint(prepared_a)

    assert fingerprint == element_fingerprint(prepared_b)
    assert len(fingerprint) == 64
    make_image(sku_dir(project_b, "KF1") / "02背面.jpg", color=(121, 130, 140))
    prepared_changed = prepare_api_images(scan_sku_images(project_b, "KF1"), tmp_path / "run-b-changed")
    assert element_fingerprint(prepared_changed) != fingerprint
