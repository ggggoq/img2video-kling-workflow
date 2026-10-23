import hashlib
import random
from pathlib import Path

from PIL import Image, ImageDraw
import pytest

import kling_workflow.assets as assets_module
from kling_workflow.assets import AssetError, element_fingerprint, prepare_api_images, scan_sku_images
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

    with pytest.raises(AssetError, match="不支持.*03背面.gif"):
        scan_sku_images(project, "KF1")


def test_scan_rejects_suffix_that_does_not_match_image_format(project, make_image):
    make_image(sku_dir(project) / "01正面.jpg", image_format="PNG")
    make_image(sku_dir(project) / "02侧面.jpg")

    with pytest.raises(AssetError, match="扩展名与图片格式不一致"):
        scan_sku_images(project, "KF1")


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


def test_prepare_converts_webp_and_pads_first_frame_without_touching_sources(project, make_image, tmp_path):
    front = make_image(sku_dir(project) / "01正面.webp", size=(1200, 1200))
    draw_front = Image.open(front).convert("RGB")
    ImageDraw.Draw(draw_front).rectangle((350, 250, 850, 950), fill=(255, 0, 0))
    draw_front.save(front, format="WEBP", lossless=True)
    reference = make_image(sku_dir(project) / "02背面.jpg", size=(1200, 1600))
    before = {path: digest(path) for path in (front, reference)}

    prepared = prepare_api_images(scan_sku_images(project, "KF1"), tmp_path / "run")

    with Image.open(prepared.first_frame) as first_frame:
        assert first_frame.size == (1080, 1920)
        assert first_frame.getpixel((0, 0)) == (240, 240, 240)
        assert first_frame.getpixel((540, 960)) == (255, 0, 0)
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

    with pytest.raises(AssetError, match="扫描后.*变化"):
        prepare_api_images(assets, tmp_path / "run")


def test_prepare_rejects_source_modified_while_creating_derived_copy(
    project, make_image, tmp_path, monkeypatch
):
    source = make_image(sku_dir(project) / "01正面.jpg")
    make_image(sku_dir(project) / "02背面.jpg")
    assets = scan_sku_images(project, "KF1")
    make_copy = assets_module._make_api_copy

    def modify_after_copy(asset):
        result = make_copy(asset)
        if asset.path == source:
            make_image(source, color=(10, 20, 30))
        return result

    monkeypatch.setattr(assets_module, "_make_api_copy", modify_after_copy)

    with pytest.raises(AssetError, match="源图在扫描后发生变化"):
        prepare_api_images(assets, tmp_path / "run")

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
    assert not (tmp_path / "run" / "api_images").exists()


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
