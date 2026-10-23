from __future__ import annotations

import base64
import hashlib
import io
import json
import math
from collections.abc import Mapping, Sequence

from PIL import Image

from .assets import PreparedAssets
from .models import ShotPlan
from .video_analysis import SEMANTIC_FIELDS


GARMENT_PROTECTION_SUFFIX = (
    "服装保持与参考元素一致：款式、版型、长度、颜色、面料纹理、印花、纽扣、拉链、口袋及其他可见装饰不变；"
    "不新增外套、配饰、文字、商标或参考图中不存在的结构。"
)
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
    }
)
_SEMANTIC_ANALYSIS_KEYS = frozenset(
    {"instruction", "fields", "per_video_template"}
)


class PromptError(ValueError):
    """A user-actionable error in the reviewable shot prompt or Kling payload."""


def validate_shots(shots: Sequence[ShotPlan], duration: int) -> None:
    if not isinstance(shots, Sequence) or isinstance(shots, (str, bytes)):
        raise PromptError("分镜结构无效")
    if not isinstance(duration, int) or isinstance(duration, bool):
        raise PromptError("请求总时长必须为整数秒")
    if not 1 <= len(shots) <= 6:
        raise PromptError("分镜必须为 1–6 段")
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
            not isinstance(shot.duration, int)
            or isinstance(shot.duration, bool)
            or shot.duration < 1
        ):
            raise PromptError("每段分镜至少 1 秒")
    total = sum(shot.duration for shot in shots)
    if total != duration or duration > 10:
        raise PromptError(f"分镜总时长必须等于 {duration} 秒且不超过 10 秒")
    for shot in shots:
        if not isinstance(shot.prompt, str):
            raise PromptError("单段提示词必须是文本")
        if len(shot.prompt) > 512:
            raise PromptError("单段提示词不得超过 512 个字符")
        if "<<<element_1>>>" not in shot.prompt:
            raise PromptError("每段提示词必须包含 <<<element_1>>> 服装参考占位符")
        if GARMENT_PROTECTION_SUFFIX not in shot.prompt:
            raise PromptError("每段提示词必须包含固定服装保护约束")


def _shot_total_duration(shots: Sequence[ShotPlan]) -> int:
    if not isinstance(shots, Sequence) or isinstance(shots, (str, bytes)):
        raise PromptError("分镜结构无效")
    if any(not isinstance(shot, ShotPlan) for shot in shots):
        raise PromptError("分镜结构无效")
    return sum(shot.duration for shot in shots)


def render_prompt_markdown(
    shots: Sequence[ShotPlan],
    duration: int | None = None,
    *,
    sku: str | None = None,
    analysis: str | Mapping[str, object] | None = None,
) -> str:
    requested_duration = _shot_total_duration(shots) if duration is None else duration
    validate_shots(shots, requested_duration)
    _reject_failed_video_analysis(analysis)
    lines = [
        "# 可灵图生视频提示词（等待确认）",
        "",
        f"- 款号：{sku or '未指定'}",
        "- 模型：kling-v3",
        "- 模式：pro",
        "- 画幅：9:16",
        "- 原生音频：关闭",
        f"- 总时长：{requested_duration} 秒",
        "",
        "## 参考动作与镜头分析",
        "",
    ]
    if analysis is None:
        lines.append("未提供参考视频分析内容；请根据联系表可见证据填写动作、朝向、机位、运镜与节奏。")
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
                f"### 分镜 {shot.index}（{shot.duration} 秒）",
                "",
                shot.prompt,
                "",
            ]
        )
    lines.extend(
        [
            "## 全局画面约束",
            "",
            "- 9:16 电商竖屏构图，模特全身和服装主体始终完整可见。",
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
        if set(video) != _VIDEO_ROW_KEYS:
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
) -> dict[str, object]:
    duration = _shot_total_duration(shots)
    validate_shots(shots, duration)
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
        raise PromptError(f"无法读取 9:16 首帧文件：{prepared.first_frame}") from exc
    if not first_frame:
        raise PromptError(f"9:16 首帧文件为空：{prepared.first_frame}")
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
        raise PromptError(f"9:16 首帧文件无法读取或已损坏：{prepared.first_frame}") from exc
    if frame_size != (1080, 1920):
        raise PromptError(
            f"首帧必须为 1080×1920 的 9:16 画幅：{prepared.first_frame}"
        )
    return {
        "model_name": "kling-v3",
        "image": base64.b64encode(first_frame).decode("ascii"),
        "multi_shot": True,
        "shot_type": "customize",
        "multi_prompt": [
            {"index": shot.index, "prompt": shot.prompt, "duration": str(shot.duration)}
            for shot in shots
        ],
        "negative_prompt": "",
        "element_list": [{"element_id": element_id}],
        "duration": str(duration),
        "mode": "pro",
        "sound": "off",
        "external_task_id": external_task_id,
        "watermark_info": {"enabled": False},
    }
