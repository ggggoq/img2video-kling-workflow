import importlib
import hashlib

from pathlib import Path

import pytest
from PIL import Image
import io


def contact_sheet_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (1, 2, 3)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_cache_hit_reuses_record_without_constructing_decoder_and_invalidates_digest_or_config(tmp_path):
    try:
        cache_module = importlib.import_module("kling_workflow.video_cache")
    except ImportError:
        pytest.fail("独立视频分析缓存 API 尚未实现")

    source = tmp_path / "inputs" / "action.mp4"
    source.parent.mkdir()
    source.write_bytes(b"first content")
    cache = cache_module.VideoAnalysisCache(tmp_path / "cache")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    record = {
        "path": str(source),
        "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend_name": "offline",
        "frame_count": 4,
        "fps": 1.0,
        "width": 48,
        "height": 32,
        "duration_seconds": 4.0,
        "sample_timestamps": [0.0, 1.0, 2.0, 3.0],
        "scene_boundaries": [],
        "contact_sheet": str(sheet),
        "file_size_bytes": source.stat().st_size,
        "mtime_ns": source.stat().st_mtime_ns,
        "absolute_path": str(source.resolve()),
        "aspect_ratio": 1.5,
        "decode_status": "complete",
        "key_frames": [0.0, 3.0],
        "action_timeline": [{"time": 0.0, "action": "未知"}],
        "shot_table": [{"start": 0.0, "end": 4.0}],
        "camera_angle": "未知",
        "person_orientation": "未知",
        "transitions": "未知",
        "final_conclusion": "结构化证据已记录",
    }
    entry_path = cache.store(record, "analysis-v1", {"interval": 0.25})

    lookup = cache.load(source, "analysis-v1", {"interval": 0.25})
    assert lookup.hit is True
    assert lookup.record["duration_seconds"] == 4.0

    source.write_bytes(b"changed content")
    assert cache.load(source, "analysis-v1", {"interval": 0.25}).hit is False
    source.write_bytes(b"first content")
    assert cache.load(source, "analysis-v2", {"interval": 0.25}).hit is False
    assert cache.load(source, "analysis-v1", {"interval": 0.5}).hit is False
    other_sku = tmp_path / "other-sku" / "action.mp4"
    other_sku.parent.mkdir()
    other_sku.write_bytes(b"first content")
    assert cache.load(other_sku, "analysis-v1", {"interval": 0.25}).hit is True
    stored = __import__("json").loads(entry_path.read_text(encoding="utf-8"))
    del stored["record"]["fps"]
    entry_path.write_text(__import__("json").dumps(stored), encoding="utf-8")
    assert cache.load(source, "analysis-v1", {"interval": 0.25}).hit is False


def test_cache_miss_when_any_full_evidence_contract_field_is_missing(tmp_path):
    from kling_workflow.video_cache import VideoAnalysisCache

    source = tmp_path / "action.mp4"
    source.write_bytes(b"stable")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend_name": "offline", "frame_count": 4, "fps": 1.0, "width": 48,
        "height": 32, "duration_seconds": 4.0, "sample_timestamps": [0.0, 1.0, 2.0, 3.0],
        "scene_boundaries": [], "contact_sheet": str(sheet),
        "file_size_bytes": source.stat().st_size, "mtime_ns": source.stat().st_mtime_ns,
        "aspect_ratio": 1.5, "decode_status": "complete", "key_frames": [0.0],
        "action_timeline": [{"time": 0.0, "action": "未知"}],
        "shot_table": [{"start": 0.0, "end": 4.0}], "camera_angle": "未知",
        "person_orientation": "未知", "transitions": "未知",
        "final_conclusion": "结构化证据已记录",
    }
    cache = VideoAnalysisCache(tmp_path / "cache")
    entry = cache.store(record, "v1", {})
    assert cache.load(source, "v1", {}).hit
    import json
    payload = json.loads(entry.read_text(encoding="utf-8"))
    del payload["record"]["action_timeline"]
    entry.write_text(json.dumps(payload), encoding="utf-8")
    assert not cache.load(source, "v1", {}).hit


def test_cached_analysis_manifest_does_not_construct_decoder_on_repeat(tmp_path):
    try:
        cache_module = importlib.import_module("kling_workflow.video_cache")
        analysis_module = importlib.import_module("kling_workflow.video_analysis")
        from test_video_analysis import FakeDecoder, solid_frame
    except ImportError:
        pytest.fail("独立视频分析缓存尚未接入动作分析")

    source = tmp_path / "inputs" / "action.mp4"
    source.parent.mkdir()
    source.write_bytes(b"stable content")
    cache = cache_module.VideoAnalysisCache(tmp_path / "cache")
    first_calls = []

    def decoder(path):
        first_calls.append(path)
        return FakeDecoder(
            [solid_frame((20, 30, 40)) for _ in range(4)], fps=1.0
        )

    initial = analysis_module.extract_analysis_manifest(
        [source], tmp_path / "first-run", decoder, cache=cache
    )

    def fail_if_decoded(_path):
        raise AssertionError("a cache hit must not create a decoder")

    manifest = analysis_module.extract_analysis_manifest(
        [source], tmp_path / "second-run", fail_if_decoded, cache=cache
    )
    assert initial.videos[0].status == "success"
    assert manifest.videos[0].status == "success"
    assert "action_templates" not in manifest.to_dict()
    assert len(first_calls) == 1
