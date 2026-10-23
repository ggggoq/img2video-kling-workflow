import base64
import hashlib
import io
import re
import struct
import zlib

import pytest
from PIL import Image

from kling_workflow.assets import PreparedAssets, PreparedImage
from kling_workflow.models import ShotPlan
from kling_workflow.prompting import (
    GARMENT_PROTECTION_SUFFIX,
    PromptError,
    build_video_payload,
    prompt_sha256,
    render_prompt_markdown,
    validate_shots,
)
from kling_workflow.video_analysis import AnalysisManifest, VideoMetadata


def valid_shot(index=1, duration=5, action="模特正面自然站立"):
    return ShotPlan(
        index=index,
        duration=duration,
        prompt=f"<<<element_1>>> {action}。{GARMENT_PROTECTION_SUFFIX}",
    )


def png_frame_bytes(size=(1080, 1920)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color=(20, 30, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


def bad_idat_png_bytes():
    def chunk(kind, data):
        checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", 1080, 1920, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", b"not a zlib pixel stream")
        + chunk(b"IEND", b"")
    )


def truncated_jpeg_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (1080, 1920), color=(20, 30, 40)).save(
        buffer, format="JPEG", quality=95
    )
    encoded = buffer.getvalue()
    return encoded[: len(encoded) // 4]


def make_prepared_frame(tmp_path, filename, frame_bytes):
    first_frame = tmp_path / filename
    first_frame.write_bytes(frame_bytes)
    frontal = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    return PreparedAssets("KF1", frontal, (), first_frame)


def test_validate_shots_requires_contiguous_ordered_numbering():
    with pytest.raises(PromptError, match="编号必须从 1 开始连续递增"):
        validate_shots([valid_shot(1, 4), valid_shot(3, 6)], duration=10)
    with pytest.raises(PromptError, match="编号必须从 1 开始连续递增"):
        validate_shots([valid_shot(2, 5), valid_shot(1, 5)], duration=10)


def test_validate_shots_requires_exact_total_duration_and_ten_second_cap():
    with pytest.raises(PromptError, match="分镜总时长必须等于 10 秒"):
        validate_shots([valid_shot(1, 4), valid_shot(2, 5)], duration=10)
    with pytest.raises(PromptError, match="不超过 10 秒"):
        validate_shots([valid_shot(1, 11)], duration=11)


def test_validate_shots_requires_requested_duration_to_be_an_integer():
    with pytest.raises(PromptError, match="请求总时长必须为整数秒"):
        validate_shots([valid_shot(1, 10)], duration=10.0)


def test_validate_shots_enforces_count_each_prompt_placeholder_and_fixed_suffix():
    with pytest.raises(PromptError, match="分镜必须为 1–6 段"):
        validate_shots([], duration=0)
    with pytest.raises(PromptError, match="分镜必须为 1–6 段"):
        validate_shots([valid_shot(index, 1) for index in range(1, 8)], duration=7)
    with pytest.raises(PromptError, match="必须包含 <<<element_1>>>"):
        validate_shots(
            [ShotPlan(1, 10, f"模特正面站立。{GARMENT_PROTECTION_SUFFIX}")],
            duration=10,
        )
    with pytest.raises(PromptError, match="固定服装保护约束"):
        validate_shots([ShotPlan(1, 10, "<<<element_1>>> 模特正面站立")], duration=10)


def test_validate_shots_enforces_per_shot_prompt_character_limit():
    too_long = f"<<<element_1>>> {'动作' * 500}{GARMENT_PROTECTION_SUFFIX}"
    with pytest.raises(PromptError, match="单段提示词不得超过 512 个字符"):
        validate_shots([ShotPlan(1, 10, too_long)], duration=10)


def test_render_prompt_markdown_is_reviewable_and_hash_is_deterministic():
    shots = [valid_shot(1, 4), valid_shot(2, 6, "缓慢转向侧面展示")]
    markdown = render_prompt_markdown(
        shots,
        duration=10,
        sku="KF123456",
        analysis="正面站立后缓慢转身，镜头保持中景并平稳跟随。",
    )

    assert markdown.startswith("# 可灵图生视频提示词（等待确认）")
    assert "款号：KF123456" in markdown
    assert "画幅：9:16" in markdown
    assert "模型：kling-v3" in markdown
    assert "模式：pro" in markdown
    assert "原生音频：关闭" in markdown
    assert "总时长：10 秒" in markdown
    assert "参考动作与镜头分析" in markdown
    assert "缓慢转向侧面展示" in markdown
    assert markdown.count(GARMENT_PROTECTION_SUFFIX) == 2
    assert render_prompt_markdown(
        shots,
        duration=10,
        sku="KF123456",
        analysis="正面站立后缓慢转身，镜头保持中景并平稳跟随。",
    ) == markdown
    assert prompt_sha256(markdown) == hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    assert prompt_sha256(markdown) == prompt_sha256(markdown)
    assert len(prompt_sha256(markdown)) == 64


def test_render_prompt_markdown_canonicalizes_nested_analysis_for_stable_hashing():
    shots = [valid_shot(1, 10)]
    first = render_prompt_markdown(
        shots,
        duration=10,
        analysis={"动作顺序": "站立", "细节": {"运镜": "固定", "节奏": "慢"}},
    )
    reordered = render_prompt_markdown(
        shots,
        duration=10,
        analysis={"细节": {"节奏": "慢", "运镜": "固定"}, "动作顺序": "站立"},
    )

    assert first == reordered
    assert prompt_sha256(first) == prompt_sha256(reordered)


def test_render_prompt_markdown_rejects_duration_mismatch_instead_of_silently_rewriting():
    with pytest.raises(PromptError, match="分镜总时长必须等于 10 秒"):
        render_prompt_markdown([valid_shot(1, 9)], duration=10)


def test_render_prompt_markdown_reports_invalid_shot_container_as_prompt_error():
    with pytest.raises(PromptError, match="分镜结构无效"):
        render_prompt_markdown(None)


def test_render_prompt_markdown_refuses_manifest_with_failed_reference_video(tmp_path):
    failed_path = tmp_path / "corrupt-reference.mp4"
    manifest = AnalysisManifest(
        videos=[
            VideoMetadata(
                path=failed_path,
                status="failed",
                error=f"参考视频无法解码：{failed_path}",
            )
        ]
    )

    with pytest.raises(PromptError, match=re.escape(str(failed_path))):
        render_prompt_markdown(
            [valid_shot(1, 10)], duration=10, analysis=manifest.to_dict()
        )


def test_render_prompt_markdown_refuses_failed_video_row_when_aggregate_fields_are_absent():
    analysis = {
        "videos": [
            {
                "path": "denied.mp4",
                "status": "failed",
                "error": "拒绝读取视频",
            }
        ]
    }

    with pytest.raises(PromptError) as raised:
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)

    assert "denied.mp4" in str(raised.value)
    assert "拒绝读取视频" in str(raised.value)


def test_render_prompt_markdown_refuses_failed_video_row_hidden_by_ready_aggregate():
    analysis = {
        "schema_version": 1,
        "status": "ready",
        "semantic_analysis": {"instruction": "", "fields": [], "per_video_template": {}},
        "videos": [
            {
                "path": "corrupt.mp4",
                "status": "failed",
                "error": "解码失败",
                "semantic_review": {},
            }
        ],
        "failures": [],
    }

    with pytest.raises(PromptError) as raised:
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)

    assert "corrupt.mp4" in str(raised.value)
    assert "解码失败" in str(raised.value)


@pytest.mark.parametrize("row_status", ["partial", "unknown"])
def test_render_prompt_markdown_rejects_partial_or_unknown_per_video_status(row_status):
    analysis = {
        "schema_version": 1,
        "status": "ready",
        "semantic_analysis": {"instruction": "", "fields": [], "per_video_template": {}},
        "videos": [
            {
                "path": "uncertain.mov",
                "status": row_status,
                "error": "状态无法确认",
                "semantic_review": {},
            }
        ],
        "failures": [],
    }

    with pytest.raises(PromptError) as raised:
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)

    assert "uncertain.mov" in str(raised.value)
    assert row_status in str(raised.value)


def test_render_prompt_markdown_rejects_aggregate_status_inconsistent_with_video_rows():
    analysis = {
        "schema_version": 1,
        "status": "partial",
        "semantic_analysis": {"instruction": "", "fields": [], "per_video_template": {}},
        "videos": [
            {
                "path": "complete.mp4",
                "status": "success",
                "error": None,
                "semantic_review": {},
            }
        ],
        "failures": [],
    }

    with pytest.raises(PromptError, match="complete.mp4"):
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)


def test_render_prompt_markdown_rejects_success_row_missing_canonical_metadata(tmp_path):
    analysis = AnalysisManifest(
        videos=[
            VideoMetadata(
                path=tmp_path / "incomplete.mp4",
                status="success",
                sha256="a" * 64,
                backend_name="fixture",
                frame_count=1,
                fps=1.0,
                width=1080,
                height=1920,
                duration_seconds=1.0,
                sample_timestamps=[0.0],
                contact_sheet=tmp_path / "contact.png",
            )
        ]
    ).to_dict()
    del analysis["videos"][0]["frame_count"]

    with pytest.raises(PromptError, match="incomplete.mp4"):
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)


def test_render_prompt_markdown_rejects_incomplete_semantic_contract(tmp_path):
    analysis = AnalysisManifest(
        videos=[
            VideoMetadata(
                path=tmp_path / "complete.mp4",
                status="success",
                sha256="a" * 64,
                backend_name="fixture",
                frame_count=1,
                fps=1.0,
                width=1080,
                height=1920,
                duration_seconds=1.0,
                sample_timestamps=[0.0],
                contact_sheet=tmp_path / "contact.png",
            )
        ]
    ).to_dict()
    del analysis["semantic_analysis"]["fields"]

    with pytest.raises(PromptError, match="complete.mp4"):
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)


def test_render_prompt_markdown_reports_out_of_range_metadata_as_prompt_error(tmp_path):
    analysis = AnalysisManifest(
        videos=[
            VideoMetadata(
                path=tmp_path / "oversized.mp4",
                status="success",
                sha256="a" * 64,
                backend_name="fixture",
                frame_count=1,
                fps=10**1000,
                width=1080,
                height=1920,
                duration_seconds=1.0,
                sample_timestamps=[0.0],
                contact_sheet=tmp_path / "contact.png",
            )
        ]
    ).to_dict()

    with pytest.raises(PromptError, match="oversized.mp4"):
        render_prompt_markdown([valid_shot(1, 10)], duration=10, analysis=analysis)


@pytest.mark.parametrize(
    ("filename", "frame_bytes"),
    [
        ("bad-idat.png", bad_idat_png_bytes()),
        ("truncated.jpg", truncated_jpeg_bytes()),
    ],
)
def test_build_video_payload_rejects_frames_that_open_but_cannot_fully_decode(
    tmp_path, filename, frame_bytes
):
    prepared = make_prepared_frame(tmp_path, filename, frame_bytes)

    with pytest.raises(PromptError, match="首帧文件无法读取或已损坏"):
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1"
        )


def test_build_video_payload_rejects_unsupported_prepared_frame_format(tmp_path):
    buffer = io.BytesIO()
    Image.new("RGB", (1080, 1920), color=(20, 30, 40)).save(buffer, format="GIF")
    prepared = make_prepared_frame(tmp_path, "frame.gif", buffer.getvalue())

    with pytest.raises(PromptError, match="首帧格式仅支持 PNG 或 JPEG"):
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1"
        )


def test_build_video_payload_matches_kling_v3_pro_sound_off_portrait_contract(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    frame_bytes = png_frame_bytes()
    first_frame.write_bytes(frame_bytes)
    frontal = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    prepared = PreparedAssets(
        sku="KF1",
        frontal=frontal,
        references=(),
        first_frame=first_frame,
    )
    shots = [valid_shot(1, 4), valid_shot(2, 6, "缓慢转身展示背面")]

    payload = build_video_payload(
        prepared, shots, element_id=163, external_task_id="run-1"
    )

    assert payload == {
        "model_name": "kling-v3",
        "image": base64.b64encode(frame_bytes).decode("ascii"),
        "multi_shot": True,
        "shot_type": "customize",
        "multi_prompt": [
            {"index": shot.index, "prompt": shot.prompt, "duration": str(shot.duration)}
            for shot in shots
        ],
        "negative_prompt": "",
        "element_list": [{"element_id": 163}],
        "duration": "10",
        "mode": "pro",
        "sound": "off",
        "external_task_id": "run-1",
        "watermark_info": {"enabled": False},
    }
    assert not payload["image"].startswith("data:")
    assert "prompt" not in payload


def test_build_video_payload_rejects_first_frame_that_is_not_exactly_nine_by_sixteen(tmp_path):
    first_frame = tmp_path / "square-frame.png"
    first_frame.write_bytes(png_frame_bytes((1080, 1080)))
    image = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    prepared = PreparedAssets("KF1", image, (), first_frame)

    with pytest.raises(PromptError, match="首帧必须为 1080×1920"):
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1"
        )


def test_build_video_payload_rejects_invalid_element_and_external_task_id(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    first_frame.write_bytes(png_frame_bytes())
    image = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    prepared = PreparedAssets("KF1", image, (), first_frame)

    with pytest.raises(PromptError, match="element_id"):
        build_video_payload(prepared, [valid_shot(1, 10)], element_id=0, external_task_id="run-1")
    with pytest.raises(PromptError, match="external_task_id"):
        build_video_payload(prepared, [valid_shot(1, 10)], element_id=163, external_task_id="")
