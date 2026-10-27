from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from PIL import Image

from .assets import PreparedAssets
from .models import ShotPlan
from .video_analysis import SEMANTIC_FIELDS


GARMENT_PROTECTION_SUFFIX = (
    "服装保持与参考元素一致：款式、版型、长度、颜色、面料纹理、印花、纽扣、拉链、口袋及其他可见装饰不变；"
    "不新增外套、配饰、文字、商标或参考图中不存在的结构。"
)
OBJECT_CONTINUITY_SUFFIX = (
    "物品连续性以主参考图和输出首帧为准：任一基准中未出现或无法确认的包、饰品、配件、手持道具及其他物品，"
    "全程不得新增、凭空出现、消失后重现；动作参考中的冲突物品一律忽略，只保留不依赖该物品的动作；"
    "无法保证从首帧到结尾稳定一致时，宁可全程不出现。"
)
_FIXED_PROMPT_TAIL = GARMENT_PROTECTION_SUFFIX + OBJECT_CONTINUITY_SUFFIX
_VIDEO_MANIFEST_KEYS = frozenset(
    {"schema_version", "status", "semantic_analysis", "videos", "failures"}
)
_VIDEO_ROW_KEYS = frozenset(
    {
        "path",
        "status",
        "sha256",
        "backend_name",
        "frame_count",
        "fps",
        "width",
        "height",
        "duration_seconds",
        "sample_timestamps",
        "scene_boundaries",
        "contact_sheet",
        "error",
        "semantic_review",
        "absolute_path",
        "file_size_bytes",
        "mtime_ns",
        "aspect_ratio",
        "decode_status",
        "key_frames",
        "action_timeline",
        "shot_table",
        "camera_angle",
        "person_orientation",
        "transitions",
        "final_conclusion",
    }
)
_CUT_EDIT_TERMS = re.compile(r"切镜|切换镜头|镜头切换|剪辑|转场")
_CONTINUOUS_SHOT_CUES = re.compile(
    r"一镜到底|一镜完成|一镜拍完|单一镜头|单镜头|同一镜头|一个镜头|"
    r"连续镜头|长镜头|镜头(?:不间断|不中断|不断|连续|持续)"
)
_NEGATION_BEFORE_CUE = re.compile(
    r"(?:没有|并无|未见|未发生|未出现|不存在|不擅自|不应|不得|禁止|避免|不要|无需|不能|并非|不是|无|未|不|非)"
    r"[^，。；,;!?！？]{0,6}$"
)
_SEMANTIC_ANALYSIS_KEYS = frozenset(
    {"instruction", "fields", "per_video_template"}
)
_OBJECT_BASELINE_MARKER = re.compile(
    r"<<<object_baseline:(包|饰品|配件|手持道具|道具|手提物)\|主参考图与输出首帧均确认存在>>>"
)
_MALFORMED_OBJECT_BASELINE_MARKER = re.compile(r"<<<object_baseline:[^>]*>>>")
_OBJECT_ALIASES = {
    "包": ("手提袋", "手袋", "背包", "提包", "挎包", "皮包", "箱包", "包"),
    "饰品": ("饰品", "首饰", "项链", "耳环", "耳饰", "手链", "戒指", "发饰"),
    "配件": ("配件",),
    "手持道具": ("手持道具", "手机", "雨伞", "花束", "书本", "水杯"),
    "道具": ("道具",),
    "手提物": ("手提物", "行李箱"),
}
_OBJECT_ALIAS_TO_CATEGORY = {
    alias: category
    for category, aliases in _OBJECT_ALIASES.items()
    for alias in aliases
}
_OBJECT_TERM = re.compile(
    "|".join(
        re.escape(alias)
        for alias in sorted(
            (*_OBJECT_ALIAS_TO_CATEGORY, "物品"), key=len, reverse=True
        )
    )
)
_NEW_OBJECT_CONFLICT = re.compile(
    r"突然|凭空|新增|新生成|多了|多出|增加|冒出|变出|"
    r"中途出现|后续出现|后来出现|首次出现|出现(?:了)?(?:一|新)|"
    r"画面里出现|画面中出现|从画面外|从镜头外|接过|递来|递给|"
    r"拿到|得到|获得|拿起新|取出新|生成(?:了)?(?:一|新)|"
    r"消失|离开画面|离开镜头|扔掉|丢掉"
)


class PromptError(ValueError):
    """A user-actionable error in the reviewable shot prompt or Kling payload."""


def validate_shots(shots: Sequence[ShotPlan], duration: int | float) -> None:
    if not isinstance(shots, Sequence) or isinstance(shots, (str, bytes)):
        raise PromptError("分镜结构无效")
    if not 1 <= len(shots) <= 6:
        raise PromptError("分镜必须为 1–6 段")
    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or not math.isfinite(float(duration))
        or duration <= 0
    ):
        raise PromptError("请求总时长必须是正数秒")
    if not float(duration).is_integer():
        raise PromptError(
            f"{duration:g} 秒无法由可灵整数秒时长精确表达；禁止取整、压缩、加速或减速"
        )
    for expected_index, shot in enumerate(shots, start=1):
        if not isinstance(shot, ShotPlan):
            raise PromptError("分镜结构无效")
        if (
            not isinstance(shot.index, int)
            or isinstance(shot.index, bool)
            or shot.index != expected_index
        ):
            raise PromptError("分镜编号必须从 1 开始连续递增")
        if (
            not isinstance(shot.duration, (int, float))
            or isinstance(shot.duration, bool)
            or not math.isfinite(float(shot.duration))
            or shot.duration <= 0
        ):
            raise PromptError("每段分镜至少 1 秒")
        if not float(shot.duration).is_integer():
            raise PromptError(
                f"{shot.duration:g} 秒无法由可灵整数秒时长精确表达；禁止取整、压缩、加速或减速"
            )
    total = sum(shot.duration for shot in shots)
    if total != duration:
        raise PromptError(f"分镜总时长必须等于 {duration} 秒")
    for shot in shots:
        if not isinstance(shot.prompt, str):
            raise PromptError("单段提示词必须是文本")
        if len(shot.prompt) > 512:
            raise PromptError("单段提示词不得超过 512 个字符")
        if "<<<element_1>>>" not in shot.prompt:
            raise PromptError("每段提示词必须包含 <<<element_1>>> 服装参考占位符")
        if GARMENT_PROTECTION_SUFFIX not in shot.prompt:
            raise PromptError("每段提示词必须包含固定服装保护约束")
        if OBJECT_CONTINUITY_SUFFIX not in shot.prompt:
            raise PromptError("每段提示词必须包含固定物品连续性约束")
        if (
            shot.prompt.count(GARMENT_PROTECTION_SUFFIX) != 1
            or shot.prompt.count(OBJECT_CONTINUITY_SUFFIX) != 1
            or not shot.prompt.endswith(_FIXED_PROMPT_TAIL)
        ):
            raise PromptError("两条固定保护约束必须各出现一次，并按服装保护、物品连续性的顺序位于提示词末尾")
        _validate_object_actions(shot.prompt)


def _validate_object_actions(prompt: str) -> None:
    action_text = prompt[: -len(_FIXED_PROMPT_TAIL)]
    markers = list(_OBJECT_BASELINE_MARKER.finditer(action_text))
    for marker in _MALFORMED_OBJECT_BASELINE_MARKER.finditer(action_text):
        if not _OBJECT_BASELINE_MARKER.fullmatch(marker.group(0)):
            raise PromptError("物品基准确认标记格式无效")
    confirmed_objects = {marker.group(1) for marker in markers}
    if len(confirmed_objects) != len(markers):
        raise PromptError("物品基准确认标记重复或无法区分具体物品")

    action_without_markers = _OBJECT_BASELINE_MARKER.sub("", action_text)
    for clause in re.split(r"[。；，,!?！？\n]", action_without_markers):
        mentions = list(_OBJECT_TERM.finditer(clause))
        if not mentions:
            continue
        if _NEW_OBJECT_CONFLICT.search(clause):
            raise PromptError("物品动作与基准状态冲突：禁止新增、突然出现、中途获得或移除物品")
        for mention in mentions:
            alias = mention.group(0)
            if alias == "物品":
                raise PromptError("物品描述过于笼统：请明确具体类别并人工确认基准")
            category = _OBJECT_ALIAS_TO_CATEGORY[alias]
            if category not in confirmed_objects:
                raise PromptError(
                    "物品动作与基准状态冲突：只有主参考图与输出首帧均确认存在的同一类别物品才可参与动作"
                )

    for marker in markers:
        category = marker.group(1)
        if not any(
            _OBJECT_ALIAS_TO_CATEGORY[mention.group(0)] == category
            for mention in _OBJECT_TERM.finditer(action_without_markers)
            if mention.group(0) != "物品"
        ):
            raise PromptError(
                "物品基准确认标记没有对应的具体物品描述，请删除无效标记或补充已确认动作"
            )


def _shot_total_duration(shots: Sequence[ShotPlan]) -> int | float:
    if not isinstance(shots, Sequence) or isinstance(shots, (str, bytes)):
        raise PromptError("分镜结构无效")
    if any(not isinstance(shot, ShotPlan) for shot in shots):
        raise PromptError("分镜结构无效")
    total = sum(shot.duration for shot in shots)
    return int(total) if isinstance(total, float) and total.is_integer() else total


def render_prompt_markdown(
    shots: Sequence[ShotPlan],
    duration: int | None = None,
    *,
    sku: str | None = None,
    analysis: str | Mapping[str, object] | None = None,
    source_dimensions: tuple[int, int] | None = None,
    reference_duration_seconds: float | None = None,
    modification_feedback: str | None = None,
) -> str:
    requested_duration = _shot_total_duration(shots) if duration is None else duration
    validate_shots(shots, requested_duration)
    _reject_failed_video_analysis(analysis)
    if _is_continuous_reference(analysis) and len(shots) != 1:
        raise PromptError("参考视频是单一连续镜头，不得拆分为多段分镜")
    if modification_feedback is not None and (
        not isinstance(modification_feedback, str) or not modification_feedback.strip()
    ):
        raise PromptError("修改反馈必须是非空文本")
    if source_dimensions is not None:
        if (
            not isinstance(source_dimensions, tuple)
            or len(source_dimensions) != 2
            or any(not isinstance(value, int) or isinstance(value, bool) or value <= 0 for value in source_dimensions)
        ):
            raise PromptError("主参考图尺寸记录无效")
        source_width, source_height = source_dimensions
        source_ratio = source_width / source_height
        if not 1 / 2.5 <= source_ratio <= 2.5:
            raise PromptError("可灵模型不支持主参考图原始比例，已阻止提交")
        aspect_line = (
            f"- 画幅：{source_width}×{source_height}（原始比例 {source_ratio:.4f}:1，"
            "严格沿用主参考图比例）"
        )
    else:
        aspect_line = "- 画幅：严格沿用款号主参考图的原始比例（不补边、不裁切、不强制 9:16）"
    lines = [
        "# 可灵图生视频提示词（等待确认）",
        "",
        f"- 款号：{sku or '未指定'}",
        "- 模型：kling-v3",
        "- 模式：pro",
        "- 速度策略：standard（本地固定策略；接口不提供速度字段时不向接口发送该策略字段）",
        aspect_line,
        "- 原生音频：关闭",
        f"- 物品连续性最高优先级：{OBJECT_CONTINUITY_SUFFIX}",
        "- 物品动作审核：未写基准确认标记时按不存在处理；只有 `<<<object_baseline:物品类别|主参考图与输出首帧均确认存在>>>` 明确确认的同一物品才可参与动作。",
        f"- 总时长：{requested_duration} 秒",
        "",
        "## 参考动作与镜头分析",
        "",
    ]
    if analysis is None:
        lines.append("未提供参考视频分析内容；请根据每 0.25 秒联系表证据填写完整动作时间轴。")
    elif isinstance(analysis, str):
        lines.append(analysis.strip() or "未提供可用的参考视频分析内容。")
    elif isinstance(analysis, Mapping):
        if any(not isinstance(key, str) for key in analysis):
            raise PromptError("参考视频分析字段名必须是文本")
        for key in sorted(analysis, key=lambda item: str(item)):
            rendered = _render_analysis_value(analysis[key])
            lines.append(f"- {key}：{rendered or '未知'}")
    else:
        raise PromptError("参考视频分析内容必须是文本或字段映射")

    lines.extend(["", "## 精确动作复刻与原速", ""])
    if reference_duration_seconds is not None:
        if (
            not isinstance(reference_duration_seconds, (int, float))
            or isinstance(reference_duration_seconds, bool)
            or not math.isfinite(float(reference_duration_seconds))
            or reference_duration_seconds <= 0
        ):
            raise PromptError("参考视频时长记录无效")
        reference_duration = float(reference_duration_seconds)
        if not math.isclose(reference_duration, float(requested_duration), rel_tol=0, abs_tol=1e-9):
            raise PromptError(
                f"参考动作时长 {reference_duration:g} 秒与分镜总时长 {requested_duration:g} 秒必须完全相等；"
                "参考动作时长是唯一时长来源，不得压缩、加速或减速，不得截断或补帧"
            )
        lines.append(
            f"- 参考时长：{reference_duration:g} 秒；动作按原速呈现，不得加速、减速、截断、补帧或删减。"
        )
    else:
        lines.append(
            "- 依据每 0.25 秒证据逐项复刻完整动作时间轴并保持原速；无法确认的动作标为未知，全部可见动作按原顺序保留，不得删减。"
        )
    if _is_continuous_reference(analysis):
        lines.append("- 镜头连续性：参考为单一连续镜头，使用一个连续镜头呈现，不得增加真实切镜。")
    else:
        lines.append("- 镜头连续性：只在联系表证明确有切镜时保留切镜；不得为了分镜结构新增切镜。")
    if modification_feedback is not None:
        lines.extend(
            [
                "",
                "## 修改反馈",
                "",
                modification_feedback.strip(),
                "只执行上述明确修改，其余服装结构、颜色、面料和未要求改变的动作保持不变。",
            ]
        )

    lines.extend(
        [
            "",
            "## 分镜脚本",
            "",
        ]
    )
    for shot in shots:
        lines.extend(
            [
                f"### 分镜 {shot.index}（{shot.duration:g} 秒）",
                "",
                shot.prompt,
                "",
            ]
        )
    lines.extend(
        [
            "## 全局画面约束",
            "",
            "- 画面沿用主参考图原始宽高比，不补边、不拉伸、不裁切改比例，模特与服装主体完整可见。",
            "- 按已确认的分镜展示正面、侧面和背面；镜头平稳，避免遮挡主要卖点。",
            "- 避免肢体畸形、衣服穿模、突然换装、背景跳变及镜头裁切服装。",
            "- 生成结果可能无法保证商标、小字、印花和每个服装细节与实拍完全一致。",
            "",
            "## 提交参数",
            "",
            "- 使用款号服装元素作为角色与服装参考。",
            "- 关闭原生音频，不额外生成自由文本提示词字段。",
            "- 创建任务前必须由用户完整检查并确认本文件。",
            "",
        ]
    )
    return "\n".join(lines)


def _reject_failed_video_analysis(analysis: object) -> None:
    if not isinstance(analysis, Mapping):
        return
    if "videos" in analysis:
        _validate_canonical_video_manifest(analysis)
        return
    failures = analysis.get("failures")
    status = analysis.get("status")
    if not failures and status not in {"failed", "partial"}:
        return
    details: list[str] = []
    if isinstance(failures, Sequence) and not isinstance(failures, (str, bytes)):
        for failure in failures:
            if isinstance(failure, Mapping):
                path = failure.get("path") or "未知路径"
                error = failure.get("error") or "解码或校验失败"
                details.append(f"{path}：{error}")
    if not details:
        details.append("参考视频分析未完整成功")
    raise PromptError("参考视频分析存在失败，禁止生成提示词：" + "；".join(details))


def _validate_canonical_video_manifest(analysis: Mapping[str, object]) -> None:
    videos = analysis.get("videos")
    if not isinstance(videos, Sequence) or isinstance(videos, (str, bytes)) or not videos:
        raise PromptError("参考视频分析清单结构无效：videos 必须是非空列表")

    path_context = "参考视频"
    for index, video in enumerate(videos, start=1):
        if not isinstance(video, Mapping):
            raise PromptError(f"参考视频分析清单结构无效：第 {index} 项不是字段映射")
        path = video.get("path")
        path_text = path if isinstance(path, str) and path.strip() else f"第 {index} 个参考视频"
        path_context = path_text
        if not isinstance(path, str) or not path.strip():
            raise PromptError(f"参考视频分析清单缺少有效路径：{path_text}")
        if "status" not in video or "error" not in video:
            raise PromptError(f"参考视频分析清单字段不完整：{path_text}：缺少 status/error")
        status = video["status"]
        error = video["error"]
        if status == "failed":
            detail = error if isinstance(error, str) and error.strip() else "未提供失败原因"
            raise PromptError(f"参考视频分析存在失败，禁止生成提示词：{path}：{detail}")
        if status != "success":
            detail = f"状态无效：{status!r}"
            if isinstance(error, str) and error.strip():
                detail += f"；{error}"
            raise PromptError(f"参考视频分析未完整成功，禁止生成提示词：{path}：{detail}")
        if error not in (None, ""):
            raise PromptError(f"参考视频分析清单状态与错误字段不一致：{path}：{error}")
        if not _VIDEO_ROW_KEYS <= set(video) or not set(video) <= _VIDEO_ROW_KEYS | {"role"}:
            raise PromptError(f"参考视频分析清单视频行字段不符合规范：{path}")
        if not _valid_video_row(video):
            raise PromptError(f"参考视频分析清单视频行数据无效：{path}")

    schema_version = analysis.get("schema_version")
    if (
        not isinstance(schema_version, int)
        or isinstance(schema_version, bool)
        or schema_version != 1
    ):
        raise PromptError(f"参考视频分析清单版本无效：{path_context}")
    if set(analysis) != _VIDEO_MANIFEST_KEYS:
        raise PromptError(f"参考视频分析清单顶层字段不符合规范：{path_context}")
    if "status" not in analysis or "failures" not in analysis:
        raise PromptError(f"参考视频分析清单缺少聚合状态或失败列表：{path_context}")
    if analysis.get("status") != "ready":
        raise PromptError(
            f"参考视频分析聚合状态与视频行不一致：{path_context}：{analysis.get('status')!r}"
        )

    semantic_analysis = analysis.get("semantic_analysis")
    if (
        not isinstance(semantic_analysis, Mapping)
        or set(semantic_analysis) != _SEMANTIC_ANALYSIS_KEYS
        or semantic_analysis.get("fields") != list(SEMANTIC_FIELDS)
        or not isinstance(semantic_analysis.get("instruction"), str)
        or not semantic_analysis.get("instruction", "").strip()
    ):
        raise PromptError(f"参考视频分析语义契约不符合规范：{path_context}")
    template = semantic_analysis.get("per_video_template")
    if (
        not isinstance(template, Mapping)
        or set(template) != set(SEMANTIC_FIELDS)
        or any(not isinstance(value, str) for value in template.values())
    ):
        raise PromptError(f"参考视频分析语义模板不符合规范：{path_context}")

    failures = analysis.get("failures")
    if not isinstance(failures, Sequence) or isinstance(failures, (str, bytes)):
        raise PromptError(f"参考视频分析失败列表结构无效：{path_context}")
    if failures:
        details = []
        for failure in failures:
            if not isinstance(failure, Mapping):
                raise PromptError(f"参考视频分析失败列表结构无效：{path_context}")
            failed_path = failure.get("path")
            failed_error = failure.get("error")
            if not isinstance(failed_path, str) or not failed_path.strip():
                failed_path = path_context
            if not isinstance(failed_error, str) or not failed_error.strip():
                failed_error = "聚合失败列表与视频行不一致"
            details.append(f"{failed_path}：{failed_error}")
        raise PromptError("参考视频分析聚合失败列表与视频行不一致：" + "；".join(details))


def _valid_video_row(video: Mapping[str, object]) -> bool:
    digest = video.get("sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        return False
    if any(character not in "0123456789abcdef" for character in digest):
        return False
    if not isinstance(video.get("backend_name"), str) or not video["backend_name"].strip():
        return False
    for key in ("frame_count", "width", "height"):
        value = video.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            return False
    for key in ("fps", "duration_seconds"):
        value = video.get(key)
        if (
            not _is_finite_number(value)
            or value <= 0
        ):
            return False
    for key, require_values in (("sample_timestamps", True), ("scene_boundaries", False)):
        values = video.get(key)
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            return False
        if require_values and not values:
            return False
        if any(
            not _is_finite_number(value)
            or value < 0
            for value in values
        ):
            return False
        if list(values) != sorted(values):
            return False
    if not isinstance(video.get("contact_sheet"), str) or not video["contact_sheet"].strip():
        return False
    if not isinstance(video.get("absolute_path"), str) or not Path(video["absolute_path"]).is_absolute():
        return False
    for key in ("file_size_bytes", "mtime_ns"):
        value = video.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return False
    if (
        not _is_finite_number(video.get("aspect_ratio"))
        or video["aspect_ratio"] <= 0
        or not math.isclose(video["aspect_ratio"], video["width"] / video["height"], rel_tol=0, abs_tol=1e-9)
        or video.get("decode_status") != "complete"
    ):
        return False
    if any(not isinstance(video.get(key), list) for key in ("key_frames", "action_timeline", "shot_table")):
        return False
    if any(
        not isinstance(video.get(key), str) or not video[key].strip()
        for key in ("camera_angle", "person_orientation", "transitions", "final_conclusion")
    ):
        return False
    if "role" in video and video["role"] not in {"action_reference", "scene_reference"}:
        return False
    review = video.get("semantic_review")
    return (
        isinstance(review, Mapping)
        and set(review) == set(SEMANTIC_FIELDS)
        and all(isinstance(value, str) for value in review.values())
    )


def _is_finite_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _render_analysis_value(value: object) -> str:
    if value is None:
        return "未知"
    if isinstance(value, str):
        return value.strip() or "未知"
    if isinstance(value, (bool, int, float, list, dict)):
        try:
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise PromptError("参考视频分析内容必须可确定地序列化") from exc
    raise PromptError("参考视频分析字段必须是文本、数字、列表、映射或空值")


def prompt_sha256(markdown: str) -> str:
    if not isinstance(markdown, str):
        raise PromptError("提示词内容必须是文本")
    return hashlib.sha256(markdown.encode("utf-8")).hexdigest()


def build_video_payload(
    prepared: PreparedAssets,
    shots: Sequence[ShotPlan],
    element_id: int,
    external_task_id: str,
    *,
    modification_feedback: str | None = None,
    full_prompt_markdown: str | None = None,
    confirmed_prompt_sha256: str | None = None,
) -> dict[str, object]:
    duration = _shot_total_duration(shots)
    validate_shots(shots, duration)
    if modification_feedback is not None and (
        not isinstance(modification_feedback, str) or not modification_feedback.strip()
    ):
        raise PromptError("修改反馈必须是非空文本")
    if full_prompt_markdown is None:
        if confirmed_prompt_sha256 is not None:
            raise PromptError("缺少与确认 SHA 绑定的完整提示词")
    else:
        if not isinstance(full_prompt_markdown, str) or not full_prompt_markdown.strip():
            raise PromptError("完整已确认提示词必须是非空文本")
        if (
            not isinstance(confirmed_prompt_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", confirmed_prompt_sha256)
            or prompt_sha256(full_prompt_markdown) != confirmed_prompt_sha256
        ):
            raise PromptError("完整提示词与已确认 SHA-256 不一致")
    if not isinstance(element_id, int) or isinstance(element_id, bool) or element_id < 1:
        raise PromptError("element_id 必须是正整数")
    if (
        not isinstance(external_task_id, str)
        or not external_task_id.strip()
        or external_task_id != external_task_id.strip()
    ):
        raise PromptError("external_task_id 必须是非空文本")
    try:
        first_frame = prepared.first_frame.read_bytes()
    except OSError as exc:
        raise PromptError(f"无法读取主参考图比例首帧文件：{prepared.first_frame}") from exc
    if not first_frame:
        raise PromptError(f"主参考图比例首帧文件为空：{prepared.first_frame}")
    try:
        with Image.open(io.BytesIO(first_frame)) as image:
            if image.format not in {"PNG", "JPEG"}:
                raise PromptError(
                    f"首帧格式仅支持 PNG 或 JPEG：{prepared.first_frame}"
                )
            frame_size = image.size
            image.load()
    except PromptError:
        raise
    except Exception as exc:
        raise PromptError(f"主参考图比例首帧文件无法读取或已损坏：{prepared.first_frame}") from exc
    ratio = frame_size[0] / frame_size[1]
    if frame_size[0] < 1 or frame_size[1] < 1 or not 1 / 2.5 <= ratio <= 2.5:
        raise PromptError("首帧比例超出可灵支持范围，已在付费提交前阻止")
    if prepared.frontal.width and prepared.frontal.height:
        source_ratio = prepared.frontal.width / prepared.frontal.height
        if abs(ratio - source_ratio) / source_ratio > 0.01:
            raise PromptError("首帧比例与主参考图不一致，不能静默改变输出画幅")
    payload: dict[str, object] = {
        "model_name": "kling-v3",
        "image": base64.b64encode(first_frame).decode("ascii"),
        "negative_prompt": "",
        "element_list": [{"element_id": element_id}],
        "duration": str(duration),
        "mode": "pro",
        "local_generation_policy": {"speed": "standard"},
        "sound": "off",
        "external_task_id": external_task_id,
        "watermark_info": {"enabled": False},
    }
    def prompt_for(shot: ShotPlan) -> str:
        prompt = shot.prompt
        if modification_feedback is None:
            pass
        else:
            prompt = (
                f"{prompt}\n明确修改反馈：{modification_feedback.strip()}\n"
                "仅修改反馈明确内容；其余人物、脸部、身材、服装、面料、场景和动作保持不变。"
            )
        if full_prompt_markdown is not None:
            prompt = (
                f"完整已确认提示词（SHA-256: {confirmed_prompt_sha256}）：\n"
                f"{full_prompt_markdown}\n\n当前镜头具体动作：\n{prompt}"
            )
        return prompt

    if len(shots) == 1:
        payload.update({"multi_shot": False, "prompt": prompt_for(shots[0])})
    else:
        payload.update(
            {
                "multi_shot": True,
                "shot_type": "customize",
                "multi_prompt": [
                    {"index": shot.index, "prompt": prompt_for(shot), "duration": str(int(shot.duration))}
                    for shot in shots
                ],
            }
        )
    return payload


def _is_continuous_reference(analysis: object) -> bool:
    continuity_values: list[str] = []
    if isinstance(analysis, Mapping):
        direct = analysis.get("镜头连续性与真实切镜")
        if isinstance(direct, str):
            continuity_values.append(direct)
        manifests = [analysis]
        video_manifest = analysis.get("video_manifest")
        if isinstance(video_manifest, Mapping):
            manifests.append(video_manifest)
        for manifest in manifests:
            videos = manifest.get("videos")
            if isinstance(videos, Sequence) and not isinstance(videos, (str, bytes)):
                for video in videos:
                    if isinstance(video, Mapping):
                        review = video.get("semantic_review")
                        if isinstance(review, Mapping):
                            value = review.get("镜头连续性与真实切镜")
                            if isinstance(value, str):
                                continuity_values.append(value)
    def clause_prefix(value: str, start: int) -> str:
        prefix = value[:start]
        clauses = re.split(r"[，。；,;!?！？]|但是|不过|然而|可是", prefix)
        return clauses[-1]

    def is_negated(value: str, start: int) -> bool:
        return bool(_NEGATION_BEFORE_CUE.search(clause_prefix(value, start)))

    for value in continuity_values:
        compact = re.sub(r"\s+", "", value)
        # Any un-negated edit/cut event overrides continuity wording in the
        # same semantic review, so a mixed sentence cannot suppress real edits.
        if any(not is_negated(compact, match.start()) for match in _CUT_EDIT_TERMS.finditer(compact)):
            continue
        if any(
            not is_negated(compact, match.start())
            for match in _CONTINUOUS_SHOT_CUES.finditer(compact)
        ):
            return True
    return False
