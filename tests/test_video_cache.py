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


def complete_semantic_review():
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
        "未知与冲突": "未发现未知或相互冲突证据",
    }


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
        "semantic_analysis_status": "semantic_pending",
        "semantic_review": {},
    }
    entry_path = cache.store(record, "analysis-v1", {"interval": 0.25})

    lookup = cache.load(source, "analysis-v1", {"interval": 0.25})
    assert lookup.hit is True
    assert lookup.semantic_hit is False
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
        "semantic_analysis_status": "semantic_pending", "semantic_review": {},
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
    row = manifest.to_dict()["videos"][0]
    assert row["semantic_analysis_status"] == "semantic_pending"
    assert row["semantic_review"] == {}


def test_cache_does_not_treat_semantic_placeholders_as_complete(tmp_path):
    from kling_workflow.video_cache import VideoAnalysisCache

    source = tmp_path / "action.mp4"
    source.write_bytes(b"stable")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend_name": "offline", "frame_count": 4, "fps": 1.0, "width": 48,
        "height": 32, "duration_seconds": 4.0, "sample_timestamps": [0.0, 1.0],
        "scene_boundaries": [], "contact_sheet": str(sheet),
        "file_size_bytes": source.stat().st_size, "mtime_ns": source.stat().st_mtime_ns,
        "aspect_ratio": 1.5, "decode_status": "complete", "key_frames": [0.0],
        "action_timeline": [{"time": 0.0, "action": "未知；待按联系表复核"}],
        "shot_table": [{"start": 0.0, "end": 4.0}], "camera_angle": "未知；待按联系表复核",
        "person_orientation": "未知；待按联系表复核", "transitions": "未知；待按联系表复核",
        "final_conclusion": "本地解码完整；语义结论待复核",
        "semantic_analysis_status": "semantic_complete",
        "semantic_review": {"动作时间轴": "未知；待按联系表复核"},
    }
    cache = VideoAnalysisCache(tmp_path / "cache")
    with pytest.raises(ValueError):
        cache.store(record, "v1", {})


def test_semantic_cache_hit_requires_all_structured_review_fields(tmp_path):
    from kling_workflow.video_cache import VideoAnalysisCache

    source = tmp_path / "action.mp4"
    source.write_bytes(b"stable")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    review = complete_semantic_review()
    record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": digest, "backend_name": "offline", "frame_count": 4, "fps": 1.0,
        "width": 48, "height": 32, "duration_seconds": 4.0,
        "sample_timestamps": [0.0, 1.0], "scene_boundaries": [],
        "contact_sheet": str(sheet), "file_size_bytes": source.stat().st_size,
        "mtime_ns": source.stat().st_mtime_ns, "aspect_ratio": 1.5,
        "decode_status": "complete", "key_frames": [0.0],
        "action_timeline": [{"timestamp_seconds": 0.0, "action": "正面站立"}, {"timestamp_seconds": 1.0, "action": "向右转身"}],
        "shot_table": [{"start": 0.0, "end": 4.0, "description": "固定全身镜头"}],
        "camera_angle": "平视机位；全身景别；正面居中构图；固定镜头",
        "person_orientation": "正面转向右侧；向右约 90 度",
        "transitions": review["镜头连续性与真实切镜"],
        "final_conclusion": review["未知与冲突"],
        "semantic_analysis_status": "semantic_complete", "semantic_review": review,
    }
    cache = VideoAnalysisCache(tmp_path / "cache")
    cache.store(record, "v1", {})
    lookup = cache.load(source, "v1", {})
    assert lookup.hit is True
    assert lookup.semantic_hit is True


def test_pending_semantic_cache_can_be_promoted_for_same_analysis_across_skus(tmp_path):
    from kling_workflow.video_cache import VideoAnalysisCache

    source = tmp_path / "sku-a" / "action.mp4"
    source.parent.mkdir()
    source.write_bytes(b"stable action source")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend_name": "offline", "frame_count": 4, "fps": 1.0, "width": 48,
        "height": 32, "duration_seconds": 4.0, "sample_timestamps": [0.0, 1.0],
        "scene_boundaries": [], "contact_sheet": str(sheet),
        "file_size_bytes": source.stat().st_size, "mtime_ns": source.stat().st_mtime_ns,
        "aspect_ratio": 1.5, "decode_status": "complete", "key_frames": [0.0],
        "action_timeline": [{"timestamp_seconds": 0.0, "action": "待人工语义分析"}],
        "shot_table": [{"start": 0.0, "end": 4.0}], "camera_angle": "待人工语义分析",
        "person_orientation": "待人工语义分析", "transitions": "待人工语义分析",
        "final_conclusion": "待人工语义分析", "semantic_analysis_status": "semantic_pending",
        "semantic_review": {},
    }
    cache = VideoAnalysisCache(tmp_path / "cache")
    cache.store(record, "analysis-v1", {"interval": 0.25})
    review = complete_semantic_review()
    other_sku_copy = tmp_path / "sku-b" / "action.mp4"
    other_sku_copy.parent.mkdir()
    other_sku_copy.write_bytes(source.read_bytes())

    promoted = cache.promote_semantic_review(
        other_sku_copy, "analysis-v1", {"interval": 0.25}, review
    )

    assert promoted is True
    lookup = cache.load(other_sku_copy, "analysis-v1", {"interval": 0.25})
    assert lookup.hit is True
    assert lookup.semantic_hit is True
    assert lookup.record["semantic_review"] == review
    assert lookup.record["semantic_analysis_status"] == "semantic_complete"
    assert lookup.record["shot_table"] == [
        {"start": 0.0, "end": 1.0, "description": "正面站立"},
        {"start": 1.0, "end": 4.0, "description": "向右转身"},
    ]


@pytest.mark.parametrize("mutation", ["missing", "placeholder", "generic", "wrong_source_config"])
def test_semantic_cache_promotion_rejects_incomplete_review_or_identity(tmp_path, mutation):
    from kling_workflow.video_cache import VideoAnalysisCache

    source = tmp_path / "action.mp4"
    source.write_bytes(b"stable action source")
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(contact_sheet_bytes())
    record = {
        "path": str(source), "absolute_path": str(source.resolve()), "status": "success",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "backend_name": "offline", "frame_count": 4, "fps": 1.0, "width": 48,
        "height": 32, "duration_seconds": 4.0, "sample_timestamps": [0.0, 1.0],
        "scene_boundaries": [], "contact_sheet": str(sheet),
        "file_size_bytes": source.stat().st_size, "mtime_ns": source.stat().st_mtime_ns,
        "aspect_ratio": 1.5, "decode_status": "complete", "key_frames": [0.0],
        "action_timeline": [{"timestamp_seconds": 0.0, "action": "待人工语义分析"}],
        "shot_table": [{"start": 0.0, "end": 4.0}], "camera_angle": "待人工语义分析",
        "person_orientation": "待人工语义分析", "transitions": "待人工语义分析",
        "final_conclusion": "待人工语义分析", "semantic_analysis_status": "semantic_pending",
        "semantic_review": {},
    }
    cache = VideoAnalysisCache(tmp_path / "cache")
    cache.store(record, "analysis-v1", {"interval": 0.25})
    review = complete_semantic_review()
    if mutation == "missing":
        del review["摆臂"]
    elif mutation == "placeholder":
        review["动作时间轴"] = "未知；待复核"
    elif mutation == "generic":
        review["摆臂"] = "根据证据填写第八项观察结果"

    if mutation == "wrong_source_config":
        promoted = cache.promote_semantic_review(source, "analysis-v2", {"interval": 0.25}, review)
    else:
        promoted = cache.promote_semantic_review(source, "analysis-v1", {"interval": 0.25}, review)

    assert promoted is False
    assert cache.load(source, "analysis-v1", {"interval": 0.25}).semantic_hit is False
