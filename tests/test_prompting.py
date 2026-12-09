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
    OBJECT_CONTINUITY_SUFFIX,
    PORTRAIT_OUTPUT_RULE,
    PromptError,
    build_video_payload,
    prompt_sha256,
    render_prompt_markdown,
    validate_shots,
)
from kling_workflow.video_analysis import AnalysisManifest, VideoMetadata


OBJECT_CONTINUITY_TEXT = OBJECT_CONTINUITY_SUFFIX


def valid_shot(index=1, duration=5, action="模特正面自然站立"):
    return ShotPlan(
        index=index,
        duration=duration,
        prompt=f"<<<element_1>>> {action}。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )


def reviewed_prompt_kwargs(prompt="完整已审核最终提示词：全动作时间线、引用映射和 9:16 方向硬限制。"):
    return {
        "full_prompt_markdown": prompt,
        "confirmed_prompt_sha256": prompt_sha256(prompt),
    }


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


def test_validate_shots_requires_exact_total_duration_without_fixed_ten_second_cap():
    with pytest.raises(PromptError, match="分镜总时长必须等于 10 秒"):
        validate_shots([valid_shot(1, 4), valid_shot(2, 5)], duration=10)
    validate_shots([valid_shot(1, 11)], duration=11)


def test_validate_shots_accepts_finite_fractional_durations_and_exact_decimal_sum():
    validate_shots([valid_shot(1, 0.1), valid_shot(2, 0.2)], duration=0.3)
    with pytest.raises(PromptError, match="分镜总时长必须等于 0.31 秒"):
        validate_shots([valid_shot(1, 0.1), valid_shot(2, 0.2)], duration=0.31)


def test_non_integer_duration_is_rejected_at_api_contract_boundary(tmp_path):
    prepared = make_prepared_frame(tmp_path, "first-frame.png", png_frame_bytes())
    with pytest.raises(PromptError, match="API.*整数秒.*4.5"):
        build_video_payload(
            prepared,
            [valid_shot(1, 4.5)],
            element_id=123,
            external_task_id="offline-run",
            **reviewed_prompt_kwargs(),
        )


def test_exact_four_second_reference_keeps_original_speed_without_time_remapping():
    markdown = render_prompt_markdown(
        [valid_shot(1, 4)], duration=4, reference_duration_seconds=4.0
    )
    assert "4 秒" in markdown
    assert "原速" in markdown
    assert "压缩比例" not in markdown


def test_mismatched_reference_duration_is_not_compressed_or_stretched():
    with pytest.raises(PromptError, match="参考动作时长 4.5 秒.*不得压缩、加速或减速"):
        render_prompt_markdown(
            [valid_shot(1, 4)], duration=4, reference_duration_seconds=4.5
        )


def test_reference_duration_is_the_only_shot_total_and_4_point_5_cannot_be_extended():
    with pytest.raises(PromptError, match="时长.*完全相等"):
        render_prompt_markdown(
            [valid_shot(1, 5)], duration=5, reference_duration_seconds=4.5
        )


def test_fractional_reference_duration_can_be_reviewed_without_changing_its_exact_duration():
    markdown = render_prompt_markdown(
        [valid_shot(1, 4.5)], duration=4.5, reference_duration_seconds=4.5
    )
    assert "总时长：4.5 秒" in markdown
    assert "参考时长：4.5 秒" in markdown
    assert "原速" in markdown


def test_rendered_prompt_applies_jump_replacement_policy_to_future_storyboards():
    markdown = render_prompt_markdown(
        [valid_shot(1, 10)], duration=10, reference_duration_seconds=10
    )

    assert "跳跃动作默认删除" in markdown
    assert "同组参考视频后 5 秒" in markdown
    assert "后 5 秒没有可用替代动作" in markdown
    assert "跳跃放在成片结尾" in markdown
    assert "全部可见动作按原顺序保留，不得删减" not in markdown


def test_integral_float_shot_durations_are_encoded_as_exact_integer_seconds(tmp_path):
    prepared = make_prepared_frame(tmp_path, "first-frame.png", png_frame_bytes())
    payload = build_video_payload(
        prepared,
        [valid_shot(1, 2.0), valid_shot(2, 2.0, "缓慢转身")],
        element_id=123,
        external_task_id="offline-run",
        **reviewed_prompt_kwargs(),
    )
    assert payload["duration"] == "4"
    assert payload["multi_shot"] is False
    assert "multi_prompt" not in payload
    assert payload["prompt"] == reviewed_prompt_kwargs()["full_prompt_markdown"]
    assert not {"speed", "motion_speed"}.intersection(payload)


def test_fractional_multi_shot_duration_is_never_rounded_into_api_payload(tmp_path):
    prepared = make_prepared_frame(tmp_path, "first-frame.png", png_frame_bytes())
    with pytest.raises(PromptError, match="API.*整数秒.*4.5"):
        build_video_payload(
            prepared,
            [valid_shot(1, 2.25), valid_shot(2, 2.25)],
            element_id=123,
            external_task_id="offline-run",
            **reviewed_prompt_kwargs(),
        )


def test_video_payload_sets_standard_speed_explicitly(tmp_path):
    prepared = make_prepared_frame(tmp_path, "first-frame.png", png_frame_bytes())
    payload = build_video_payload(
        prepared, [valid_shot(1, 4)], element_id=123, external_task_id="offline-run",
        **reviewed_prompt_kwargs(),
    )
    assert payload["local_generation_policy"]["speed"] == "standard"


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


def test_validate_shots_requires_explicit_object_continuity_rule_per_shot():
    prompt_without_object_rule = (
        f"<<<element_1>>> 模特正面自然站立。{GARMENT_PROTECTION_SUFFIX}"
    )

    with pytest.raises(PromptError, match="固定物品连续性约束"):
        validate_shots([ShotPlan(1, 10, prompt_without_object_rule)], duration=10)


def test_object_interaction_requires_structured_confirmation_that_prop_exists_in_both_baselines():
    contradictory = (
        f"<<<element_1>>> 模特中途拿起新包并换手。"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )

    with pytest.raises(PromptError, match="物品动作与基准状态冲突"):
        validate_shots([ShotPlan(1, 10, contradictory)], duration=10)


def test_confirmed_existing_prop_may_be_used_without_globally_banning_bag_actions():
    confirmed_marker = "<<<object_baseline:包|主参考图与输出首帧均确认存在>>>"
    prompt = (
        f"<<<element_1>>> {confirmed_marker} 模特将同一只包从左手换到右手，全程保持同一只包。"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )

    validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_object_conflict_after_garment_rule_cannot_escape_validation():
    prompt = (
        f"<<<element_1>>> 模特自然转身。{GARMENT_PROTECTION_SUFFIX}"
        f"模特中途拿起新包。{OBJECT_CONTINUITY_SUFFIX}"
    )

    with pytest.raises(PromptError, match="固定保护约束|物品动作与基准状态冲突"):
        validate_shots([ShotPlan(1, 10, prompt)], duration=10)


@pytest.mark.parametrize(
    "action",
    [
        "模特转身时肩上多了一只红色皮包",
        "第六秒画面里出现一只手袋",
        "模特从画面外接过一个背包",
    ],
)
def test_common_new_object_phrasing_is_rejected(action):
    prompt = (
        f"<<<element_1>>> {action}。"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )

    with pytest.raises(PromptError, match="物品动作与基准状态冲突"):
        validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_unconfirmed_object_interaction_is_rejected_even_without_new_object_wording():
    prompt = (
        f"<<<element_1>>> 模特将包从左手换到右手。"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )

    with pytest.raises(PromptError, match="物品动作与基准状态冲突"):
        validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_generic_or_mismatched_object_baseline_cannot_authorize_bag_action():
    prompts = [
        (
            "<<<element_1>>> <<<object_baseline:物品|主参考图与输出首帧均确认存在>>> "
            f"模特将包从左手换到右手。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
        ),
        (
            "<<<element_1>>> <<<object_baseline:饰品|主参考图与输出首帧均确认存在>>> "
            f"模特将包从左手换到右手。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
        ),
    ]

    for prompt in prompts:
        with pytest.raises(PromptError, match="物品基准确认标记格式无效|物品动作与基准状态冲突"):
            validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_confirmed_baseline_still_rejects_adding_a_second_prop():
    marker = "<<<object_baseline:包|主参考图与输出首帧均确认存在>>>"
    prompt = (
        f"<<<element_1>>> {marker} 模特右手新增第二只包。"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )

    with pytest.raises(PromptError, match="物品动作与基准状态冲突"):
        validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_fixed_rules_must_appear_once_in_canonical_tail_order():
    prompts = [
        # 两条约束各出现一次但结尾附加了额外文本，尾缀不在末尾，
        # 必须命中固定保护约束错误而不是字符上限错误。
        f"<<<element_1>>>{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}额外结尾",
        # 顺序错位：物品连续性在前、服装保护在后。
        (
            f"<<<element_1>>>{OBJECT_CONTINUITY_SUFFIX}"
            f"{GARMENT_PROTECTION_SUFFIX}"
        ),
    ]

    for prompt in prompts:
        with pytest.raises(PromptError, match="固定保护约束"):
            validate_shots([ShotPlan(1, 10, prompt)], duration=10)


def test_ordinary_garment_motion_without_prop_language_still_passes():
    validate_shots([valid_shot(1, 10, "模特自然转身展示正侧背面")], duration=10)


def test_validate_shots_enforces_per_shot_prompt_character_limit():
    too_long = f"<<<element_1>>> {'动作' * 500}{GARMENT_PROTECTION_SUFFIX}"
    with pytest.raises(PromptError, match="单段提示词不得超过 512 个字符"):
        validate_shots([ShotPlan(1, 10, too_long)], duration=10)


def test_two_fixed_rules_preserve_exact_512_character_budget_and_payload_appends_portrait_limit(tmp_path):
    prefix = "<<<element_1>>> "
    fixed_tail = f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    exact_512 = prefix + ("动" * (512 - len(prefix) - len(fixed_tail))) + fixed_tail
    over_512 = exact_512 + "作"
    shot = ShotPlan(1, 10, exact_512)

    validate_shots([shot], duration=10)
    with pytest.raises(PromptError, match="单段提示词不得超过 512 个字符"):
        validate_shots([ShotPlan(1, 10, over_512)], duration=10)

    prepared = make_prepared_frame(tmp_path, "frame.png", png_frame_bytes())
    payload = build_video_payload(
        prepared,
        [shot],
        element_id=7,
        external_task_id="budget-test",
        **reviewed_prompt_kwargs("完整提示词不由 shot.prompt 派生。"),
    )
    assert payload["prompt"] == "完整提示词不由 shot.prompt 派生。"


def test_render_prompt_markdown_is_reviewable_and_hash_is_deterministic():
    shots = [
        ShotPlan(
            1,
            4,
            f"<<<element_1>>> 模特正面自然站立。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_TEXT}",
        ),
        ShotPlan(
            2,
            6,
            f"<<<element_1>>> 缓慢转向侧面展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_TEXT}",
        ),
    ]
    markdown = render_prompt_markdown(
        shots,
        duration=10,
        sku="KF123456",
        analysis="正面站立后缓慢转身，镜头保持中景并平稳跟随。",
    )

    assert markdown.startswith("# 可灵图生视频提示词（等待确认）")
    assert "款号：KF123456" in markdown
    assert "固定 9:16" in markdown
    assert "禁止生成横版" in markdown
    assert "不得跟随横版动作参考改变输出方向" in markdown
    assert "模型：kling-v3" in markdown
    assert "模式：pro" in markdown
    assert "原生音频：关闭" in markdown
    assert "总时长：10 秒" in markdown
    assert "参考动作与镜头分析" in markdown
    assert "缓慢转向侧面展示" in markdown
    assert markdown.count(GARMENT_PROTECTION_SUFFIX) == 2
    assert markdown.count(OBJECT_CONTINUITY_TEXT) == 3
    assert "动作参考中的包、手提袋、提绳一律忽略，人物双手保持空手" in markdown
    assert render_prompt_markdown(
        shots,
        duration=10,
        sku="KF123456",
        analysis="正面站立后缓慢转身，镜头保持中景并平稳跟随。",
    ) == markdown
    assert prompt_sha256(markdown) == hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    assert prompt_sha256(markdown) == prompt_sha256(markdown)
    assert len(prompt_sha256(markdown)) == 64


def test_render_prompt_requires_fixed_nine_sixteen_portrait_output():
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 模特正面展示并缓慢转身。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_TEXT}",
    )
    markdown = render_prompt_markdown([shot], duration=10)

    assert "高度必须大于宽度" in markdown
    assert "固定 9:16" in markdown
    assert "禁止生成横版" in markdown
    assert "不得跟随横版动作参考改变输出方向" in markdown


def test_render_prompt_includes_each_reference_role_and_file_mapping():
    markdown = render_prompt_markdown(
        [valid_shot(1, 8)],
        duration=8,
        analysis="动作参考视频：0-8秒全身连续转身。",
        reference_mapping={
            "主参考图": ["front.jpg"],
            "服装细节参考": ["detail.png", "fabric.jpg"],
            "场景参考": ["room.png"],
            "动作参考视频": ["walk.mp4"],
        },
    )

    assert "<<<element_1>>> ← 主参考图：front.jpg" in markdown
    assert "服装细节参考：detail.png、fabric.jpg" in markdown
    assert "场景参考：room.png" in markdown
    assert "动作参考视频：walk.mp4" in markdown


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


def test_render_prompt_markdown_rejects_multiple_shots_for_nested_continuous_reference():
    analysis = {
        "video_manifest": {
            "videos": [
                {
                    "semantic_review": {
                        "镜头连续性与真实切镜": "单一连续镜头",
                    }
                }
            ]
        }
    }

    with pytest.raises(PromptError, match="单一连续镜头，不得拆分"):
        render_prompt_markdown(
            [valid_shot(1, 4), valid_shot(2, 6, "补一个背面分镜")],
            duration=10,
            analysis=analysis,
        )


@pytest.mark.parametrize(
    "continuity",
    ["连续镜头，全程无切镜", "全程一镜到底，无真实切镜"],
)
def test_render_prompt_markdown_rejects_multiple_shots_for_natural_nested_continuity_synonyms(
    continuity,
):
    analysis = {
        "video_manifest": {
            "videos": [
                {"semantic_review": {"镜头连续性与真实切镜": continuity}}
            ]
        }
    }

    with pytest.raises(PromptError, match="单一连续镜头，不得拆分"):
        render_prompt_markdown(
            [valid_shot(1, 4), valid_shot(2, 6, "补一个背面分镜")],
            duration=10,
            analysis=analysis,
        )


@pytest.mark.parametrize(
    "continuity",
    ["单一连续镜头，在转身处出现剪辑", "固定连续镜头，结尾处有一次切镜"],
)
def test_render_prompt_markdown_does_not_treat_explicit_real_cut_as_continuous(continuity):
    analysis = {
        "video_manifest": {
            "videos": [
                {
                    "semantic_review": {
                        "镜头连续性与真实切镜": continuity
                    }
                }
            ]
        }
    }

    markdown = render_prompt_markdown(
        [valid_shot(1, 4), valid_shot(2, 6, "转身后展示背面")],
        duration=10,
        analysis=analysis,
    )

    assert "转身后展示背面" in markdown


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
            , **reviewed_prompt_kwargs()
        )


def test_build_video_payload_rejects_unsupported_prepared_frame_format(tmp_path):
    buffer = io.BytesIO()
    Image.new("RGB", (1080, 1920), color=(20, 30, 40)).save(buffer, format="GIF")
    prepared = make_prepared_frame(tmp_path, "frame.gif", buffer.getvalue())

    with pytest.raises(PromptError, match="首帧格式仅支持 PNG 或 JPEG"):
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1"
            , **reviewed_prompt_kwargs()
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

    final_prompt = render_prompt_markdown(shots, duration=10, sku="KF1", analysis="完整动作与镜头约束")
    payload = build_video_payload(
        prepared, shots, element_id=163, external_task_id="run-1",
        **reviewed_prompt_kwargs(final_prompt),
    )

    assert payload == {
        "model_name": "kling-v3",
        "image": base64.b64encode(frame_bytes).decode("ascii"),
        "aspect_ratio": "9:16",
        "multi_shot": False,
        "prompt": final_prompt,
        "negative_prompt": "",
        "element_list": [{"element_id": 163}],
        "duration": "10",
        "mode": "pro",
        "sound": "off",
        "external_task_id": "run-1",
        "watermark_info": {"enabled": False},
        "local_generation_policy": {"speed": "standard"},
    }
    assert not payload["image"].startswith("data:")
    assert "multi_prompt" not in payload


def test_build_video_payload_binds_full_confirmed_markdown_and_its_sha_to_each_shot(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    first_frame.write_bytes(png_frame_bytes())
    frontal = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    prepared = PreparedAssets("KF1", frontal, (), first_frame)
    shots = [valid_shot(1, 4), valid_shot(2, 6, "转身并展示背面")]
    confirmed = (
        "# 动作时间轴\n0.00-5.00 秒：正面行走。\n"
        "动作时间线：0-10秒正面行走并转身；固定机位，不新增切镜。\n"
        "引用映射：主参考图<<<element_1>>>；音频遵循参考音轨要求。\n"
        "仅允许竖版，画面高度必须大于宽度，固定9:16；禁止横版，不得跟随横版动作参考改变方向。\n"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )
    digest = prompt_sha256(confirmed)

    payload = build_video_payload(
        prepared,
        shots,
        element_id=163,
        external_task_id="run-1",
        full_prompt_markdown=confirmed,
        confirmed_prompt_sha256=digest,
    )

    assert payload["multi_shot"] is False
    assert payload["prompt"].encode("utf-8") == confirmed.encode("utf-8")
    assert payload["aspect_ratio"] == "9:16"


def test_reviewed_final_prompt_is_sent_byte_for_byte_as_single_prompt_with_fixed_ratio(tmp_path):
    first_frame = tmp_path / "first-frame.png"
    first_frame.write_bytes(png_frame_bytes())
    frontal = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
    )
    prepared = PreparedAssets("KF1", frontal, (), first_frame)
    final_prompt = (
        "主参考图<<<element_1>>>；动作0-4秒正面行走、转身展示背面，固定全身机位、连续镜头。\n"
        "逐时间码完整动作：0-1秒正面站立，1-2秒右脚向前迈步，2-3秒自然转向侧面，3-4秒转身展示背面；"
        "全程保持同一人物、同一景别与固定机位，主体居中并完整入镜，镜头不跟随、不摇移、不切镜，动作按原速连续呈现。"
        "保持左右手自然摆动、头部与视线跟随身体转向，不新增摆拍停顿；服装正面和背面均完整可见，场景背景稳定，人物不走出画面。\n"
        "引用分工：主参考图只确定人物与服装，动作参考只确定动作顺序速度，场景参考只确定背景氛围；各引用不得互相覆盖。\n"
        "音频按参考音轨规则。仅允许竖版，画面高度必须大于宽度，固定9:16；禁止横版，"
        "不得跟随横版动作参考改变方向。\n"
        f"{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )
    assert len(final_prompt) > 512
    payload = build_video_payload(
        prepared,
        [valid_shot(1, 4)],
        element_id=163,
        external_task_id="run-1",
        full_prompt_markdown=final_prompt,
        confirmed_prompt_sha256=prompt_sha256(final_prompt),
    )

    assert payload["aspect_ratio"] == "9:16"
    assert payload["multi_shot"] is False
    assert payload["prompt"].encode("utf-8") == final_prompt.encode("utf-8")


def test_build_video_payload_requires_full_reviewed_prompt_and_matching_sha(tmp_path):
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

    with pytest.raises(PromptError, match="完整已审核最终提示词"):
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1"
        )


def test_build_video_payload_rejects_non_portrait_first_frame(tmp_path):
    first_frame = tmp_path / "square-frame.png"
    first_frame.write_bytes(png_frame_bytes((1080, 1080)))
    image = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
        width=600,
        height=900,
    )
    prepared = PreparedAssets("KF1", image, (), first_frame)

    with pytest.raises(PromptError, match="首帧必须为竖版") as exc_info:
        build_video_payload(
            prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1",
            **reviewed_prompt_kwargs(),
        )
    assert "最终提交参数固定为 9:16" in str(exc_info.value)
    assert "不固定具体比例" not in str(exc_info.value)


def test_build_video_payload_submits_only_complete_reviewed_prompt(tmp_path):
    first_frame = tmp_path / "portrait-frame.png"
    first_frame.write_bytes(png_frame_bytes((900, 1600)))
    image = PreparedImage(
        source=tmp_path / "01正面.jpg",
        api_path=tmp_path / "01正面.jpg",
        role="frontal",
        source_sha256="a" * 64,
        derived_sha256="b" * 64,
        width=600,
        height=900,
    )
    prepared = PreparedAssets("KF1", image, (), first_frame)

    payload = build_video_payload(
        prepared, [valid_shot(1, 10)], element_id=163, external_task_id="run-1",
        **reviewed_prompt_kwargs("审核原文：仅竖版，固定 9:16。"),
    )

    assert payload["prompt"] == "审核原文：仅竖版，固定 9:16。"
    assert payload["multi_shot"] is False
    assert "multi_prompt" not in payload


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
        build_video_payload(prepared, [valid_shot(1, 10)], element_id=0, external_task_id="run-1", **reviewed_prompt_kwargs())
    with pytest.raises(PromptError, match="external_task_id"):
        build_video_payload(prepared, [valid_shot(1, 10)], element_id=163, external_task_id="", **reviewed_prompt_kwargs())
