from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from kling_workflow.assets import ImageAsset, _inspect_image
from kling_workflow.models import ShotPlan
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX, OBJECT_CONTINUITY_SUFFIX, PromptError, render_prompt_markdown
from kling_workflow.scene_image_analysis import (
    SCENE_IMAGE_ANALYZER_VERSION,
    SceneImageAnalysisError,
    analyze_scene_images,
)


def _asset(path: Path) -> ImageAsset:
    return _inspect_image(path, "场景参考")


def _make_image(path: Path, size: tuple[int, int], format: str = "JPEG") -> None:
    Image.new("RGB", size, (120, 80, 60)).save(path, format=format)


def test_scene_image_manifest_records_exact_dimensions_ratio_and_stable_order(tmp_path):
    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    second = allowed / "zeta.dat"
    first = allowed / "alpha.bin"
    _make_image(second, (800, 1200), "PNG")
    _make_image(first, (600, 900))

    result = analyze_scene_images(
        [_asset(second), _asset(first)],
        sku="KF1",
        reference_group_id="group-0001",
        allowed_root=allowed,
        cache_root=tmp_path / "history" / ".scene-image-cache",
    )

    assert [row["filename"] for row in result["images"]] == ["alpha.bin", "zeta.dat"]
    assert result["images"][0]["absolute_path"] == str(first.resolve())
    assert result["images"][0]["sha256"] == hashlib.sha256(first.read_bytes()).hexdigest()
    assert result["images"][0]["file_size_bytes"] == first.stat().st_size
    assert result["images"][0]["mtime_ns"] == first.stat().st_mtime_ns
    assert result["images"][0]["format"] == "JPEG"
    assert result["images"][0]["width"] == 600
    assert result["images"][0]["height"] == 900
    assert result["images"][0]["ratio"] == {"numerator": 2, "denominator": 3}
    assert result["images"][0]["direction"] == "portrait"
    assert result["images"][0]["decode_status"] == "complete"
    assert result["analyzer_version"] == SCENE_IMAGE_ANALYZER_VERSION


def test_scene_image_cache_hit_skips_decoder_and_is_isolated_by_sku_and_group(tmp_path, monkeypatch):
    import kling_workflow.scene_image_analysis as module

    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.png"
    _make_image(image_path, (600, 900), "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"
    first = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )

    def forbidden_decode(_path):
        raise AssertionError("cache hit must not decode image")

    monkeypatch.setattr(module, "_decode_scene_image", forbidden_decode)
    cached = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert cached["images"][0]["cache_status"] == "hit"
    assert cached["images"][0]["width"] == first["images"][0]["width"]
    monkeypatch.undo()

    other_sku = analyze_scene_images(
        [_asset(image_path)], sku="KF2", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    other_group = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0002",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert other_sku["images"][0]["cache_status"] == "miss"
    assert other_group["images"][0]["cache_status"] == "miss"


def test_scene_image_cache_invalidates_analyzer_version_and_decode_config(tmp_path, monkeypatch):
    import kling_workflow.scene_image_analysis as module

    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.png"
    _make_image(image_path, (600, 900), "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"
    first = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    original_version = module.SCENE_IMAGE_ANALYZER_VERSION
    monkeypatch.setattr(module, "SCENE_IMAGE_ANALYZER_VERSION", "scene-image-technical-v-next")
    second = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    monkeypatch.setattr(module, "SCENE_IMAGE_ANALYZER_VERSION", original_version)
    monkeypatch.setitem(module.SCENE_IMAGE_DECODE_CONFIG, "decoder_policy", "test-config-change")
    third = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert first["images"][0]["cache_status"] == "miss"
    assert second["images"][0]["cache_status"] == "miss"
    assert third["images"][0]["cache_status"] == "miss"


def test_scene_image_cache_invalidates_changed_sha_and_preserves_old_entry(tmp_path):
    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.jpg"
    _make_image(image_path, (600, 900))
    cache_root = tmp_path / "history" / ".scene-image-cache"
    before = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    before_files = {path.name: path.read_bytes() for path in cache_root.glob("*.json")}
    _make_image(image_path, (900, 1200))
    after = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert after["images"][0]["cache_status"] == "miss"
    assert after["images"][0]["sha256"] != before["images"][0]["sha256"]
    assert all((cache_root / name).read_bytes() == value for name, value in before_files.items())


def test_incomplete_cache_reanalyzes_without_overwriting_damaged_entry(tmp_path, monkeypatch):
    import kling_workflow.scene_image_analysis as module

    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.png"
    _make_image(image_path, (600, 900), "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"
    analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    cache_path = next(cache_root.glob("*.json"))
    original = json.loads(cache_path.read_text(encoding="utf-8"))
    damaged = json.loads(json.dumps(original))
    del damaged["decoded"]["width"]
    cache_path.write_text(json.dumps(damaged), encoding="utf-8")
    damaged_bytes = cache_path.read_bytes()
    calls = 0
    decode = module._decode_scene_image

    def counted_decode(snapshot):
        nonlocal calls
        calls += 1
        return decode(snapshot)

    monkeypatch.setattr(module, "_decode_scene_image", counted_decode)
    result = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert calls == 1
    assert result["images"][0]["cache_status"] == "miss"
    assert cache_path.read_bytes() == damaged_bytes


def test_scene_image_same_sha_with_changed_mtime_reuses_cached_decode(tmp_path, monkeypatch):
    import kling_workflow.scene_image_analysis as module

    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.png"
    _make_image(image_path, (600, 900), "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"
    first = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    image_path.touch()
    monkeypatch.setattr(
        module, "_decode_scene_image",
        lambda _snapshot: (_ for _ in ()).throw(AssertionError("must reuse cache")),
    )
    second = analyze_scene_images(
        [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
        allowed_root=allowed, cache_root=cache_root,
    )
    assert second["images"][0]["cache_status"] == "hit"
    assert second["images"][0]["sha256"] == first["images"][0]["sha256"]


@pytest.mark.parametrize(
    ("size", "reason"),
    [((1200, 800), "横版"), ((800, 800), "方形")],
)
def test_scene_image_landscape_and_square_fail_closed_before_cache_publish(tmp_path, size, reason):
    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    image_path = allowed / "scene.png"
    _make_image(image_path, size, "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"

    with pytest.raises(SceneImageAnalysisError, match=reason):
        analyze_scene_images(
            [_asset(image_path)], sku="KF1", reference_group_id="group-0001",
            allowed_root=allowed, cache_root=cache_root,
        )
    assert not cache_root.exists()


def test_multiple_scene_ratios_conflict_and_missing_or_corrupt_files_stop(tmp_path):
    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    portrait = allowed / "portrait.png"
    landscape_ratio = allowed / "different.png"
    _make_image(portrait, (600, 900), "PNG")
    _make_image(landscape_ratio, (800, 1000), "PNG")
    cache_root = tmp_path / "history" / ".scene-image-cache"
    with pytest.raises(SceneImageAnalysisError, match="比例冲突"):
        analyze_scene_images(
            [_asset(portrait), _asset(landscape_ratio)], sku="KF1",
            reference_group_id="group-0001", allowed_root=allowed, cache_root=cache_root,
        )

    missing = allowed / "missing.png"
    with pytest.raises(SceneImageAnalysisError, match="缺失"):
        analyze_scene_images(
            [_asset(portrait), ImageAsset(missing, "场景参考", "0" * 64, 600, 900)],
            sku="KF1", reference_group_id="group-0001", allowed_root=allowed,
            cache_root=cache_root,
        )

    corrupt = allowed / "corrupt.png"
    corrupt.write_bytes(b"not an image")
    with pytest.raises(SceneImageAnalysisError, match="解码"):
        analyze_scene_images(
            [ImageAsset(corrupt, "场景参考", hashlib.sha256(corrupt.read_bytes()).hexdigest(), 600, 900)],
            sku="KF1", reference_group_id="group-0001", allowed_root=allowed,
            cache_root=cache_root,
        )


def test_prompt_renders_each_scene_image_with_exact_ratio_and_portrait_policy():
    scene_manifest = {
        "images": [
            {"filename": "room-a.bin", "width": 600, "height": 900,
             "ratio": {"numerator": 2, "denominator": 3}, "direction": "portrait"},
            {"filename": "room-b.bin", "width": 800, "height": 1200,
             "ratio": {"numerator": 2, "denominator": 3}, "direction": "portrait"},
        ]
    }
    shot = ShotPlan(
        1, 10,
        f"<<<element_1>>> 模特展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    prompt = render_prompt_markdown([shot], scene_image_manifest=scene_manifest)
    assert "场景参考图共 2 张，精确比例均为 2:3" in prompt
    assert "room-a.bin：600×900，精确比例 2:3，portrait" in prompt
    assert "room-b.bin：800×1200，精确比例 2:3，portrait" in prompt
    assert "不强求与场景图精确同一比例" in prompt
    assert "场景参考图只约束背景和构图，同时覆盖人物服装身份" in prompt


def test_reference_mapping_without_scene_manifest_does_not_add_scene_constraints():
    shot = ShotPlan(
        1, 10,
        f"<<<element_1>>> 模特展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    prompt = render_prompt_markdown(
        [shot], reference_mapping={"主参考图": ["front.jpg"]}
    )

    assert "<<<element_1>>> ← 主参考图：front.jpg" in prompt
    assert "这些场景图决定背景与构图参考范围" not in prompt
    assert "场景参考图只约束背景和构图" not in prompt


def test_required_scene_image_list_cannot_be_empty(tmp_path):
    allowed = tmp_path / "materials" / "KF1"
    allowed.mkdir(parents=True)
    with pytest.raises(SceneImageAnalysisError, match="名单为空"):
        analyze_scene_images(
            [], sku="KF1", reference_group_id="group-0001", allowed_root=allowed,
            cache_root=tmp_path / "history" / ".scene-image-cache", required=True,
        )


def test_prompt_rejects_inconsistent_scene_manifest_ratios():
    shot = ShotPlan(
        1, 10,
        f"<<<element_1>>> 模特展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )
    with pytest.raises(PromptError, match="场景参考图比例冲突"):
        render_prompt_markdown(
            [shot],
            scene_image_manifest={
                "images": [
                    {"filename": "a.png", "width": 600, "height": 900,
                     "ratio": {"numerator": 2, "denominator": 3}, "direction": "portrait"},
                    {"filename": "b.png", "width": 800, "height": 1000,
                     "ratio": {"numerator": 4, "denominator": 5}, "direction": "portrait"},
                ]
            },
        )
