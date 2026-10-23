from __future__ import annotations

import base64
import hashlib
import io
import json
from collections.abc import Mapping, Sequence

from PIL import Image, UnidentifiedImageError

from .assets import PreparedAssets
from .models import ShotPlan


GARMENT_PROTECTION_SUFFIX = (
    "服装保持与参考元素一致：款式、版型、长度、颜色、面料纹理、印花、纽扣、拉链、口袋及其他可见装饰不变；"
    "不新增外套、配饰、文字、商标或参考图中不存在的结构。"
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
            frame_size = image.size
            image.verify()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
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
