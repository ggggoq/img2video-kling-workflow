from __future__ import annotations

from kling_workflow.models import ShotPlan
from kling_workflow.prompting import (
    GARMENT_PROTECTION_SUFFIX,
    OBJECT_CONTINUITY_SUFFIX,
    render_prompt_markdown,
)
from kling_workflow.workflow import Workflow


def _video_row(name: str, role: str) -> dict[str, object]:
    return {"path": rf"F:\materials\SKU\{name}", "role": role}


def test_reference_mapping_dedupes_action_video_from_roles_and_manifest():
    metadata = {
        "material_roles": {
            "主参考图": ["SKU_主参考图_01.jpg"],
            "动作参考图": [],
            "动作参考视频": ["SKU_动作参考_01.mp4"],
        },
        "video_manifest": {
            "videos": [_video_row("SKU_动作参考_01.mp4", "action_reference")]
        },
    }

    mapping = Workflow._reference_mapping(metadata)

    assert mapping["动作参考视频"] == ["SKU_动作参考_01.mp4"]
    assert mapping["主参考图"] == ["SKU_主参考图_01.jpg"]
    # 空角色不产生键，沿用原有“不输出空行”的行为
    assert "动作参考图" not in mapping


def test_reference_mapping_keeps_distinct_action_videos_in_first_seen_order():
    metadata = {
        "material_roles": {"动作参考视频": ["SKU_动作参考_01.mp4"]},
        "video_manifest": {
            "videos": [
                _video_row("SKU_动作参考_01.mp4", "action_reference"),
                _video_row("SKU_动作参考_02.mp4", "action_reference"),
            ]
        },
    }

    assert Workflow._reference_mapping(metadata)["动作参考视频"] == [
        "SKU_动作参考_01.mp4",
        "SKU_动作参考_02.mp4",
    ]


def test_reference_mapping_dedupes_scene_reference_video():
    metadata = {
        "material_roles": {
            "场景参考视频": ["SKU_场景参考_01.mp4"],
            "场景参考": ["SKU_场景参考_01.jpg"],
        },
        "video_manifest": {
            "videos": [_video_row("SKU_场景参考_01.mp4", "scene_reference")]
        },
    }

    mapping = Workflow._reference_mapping(metadata)

    assert mapping["场景参考视频"] == ["SKU_场景参考_01.mp4"]
    assert mapping["场景参考"] == ["SKU_场景参考_01.jpg"]


def test_reference_mapping_dedupes_repeated_names_within_material_roles():
    metadata = {
        "material_roles": {
            "主参考图": ["SKU_主参考图_01.jpg", "SKU_主参考图_01.jpg"],
            "服装细节参考": [
                "SKU_服装细节_面料_01.jpg",
                "SKU_服装细节_背面_01.jpg",
                "SKU_服装细节_面料_01.jpg",
            ],
        },
    }

    mapping = Workflow._reference_mapping(metadata)

    assert mapping["主参考图"] == ["SKU_主参考图_01.jpg"]
    assert mapping["服装细节参考"] == [
        "SKU_服装细节_面料_01.jpg",
        "SKU_服装细节_背面_01.jpg",
    ]


def test_reference_mapping_dedupes_prepared_references_without_material_roles():
    metadata = {
        "prepared": {
            "frontal": {"source": "01_素材库/SKU/SKU_主参考图_01.jpg"},
            "references": [
                {"role": "场景参考", "source": "01_素材库/SKU/SKU_场景参考_01.jpg"},
                {"role": "场景参考", "source": "01_素材库/SKU/SKU_场景参考_01.jpg"},
                {"role": "服装细节参考", "source": "01_素材库/SKU/SKU_服装细节_面料_01.jpg"},
            ],
        },
    }

    mapping = Workflow._reference_mapping(metadata)

    assert mapping["主参考图"] == ["SKU_主参考图_01.jpg"]
    assert mapping["场景参考"] == ["SKU_场景参考_01.jpg"]
    assert mapping["服装细节参考"] == ["SKU_服装细节_面料_01.jpg"]


def test_reference_mapping_line_lists_each_file_name_once():
    metadata = {
        "material_roles": {
            "主参考图": ["SKU_主参考图_01.jpg"],
            "动作参考视频": ["SKU_动作参考_01.mp4"],
        },
        "video_manifest": {
            "videos": [_video_row("SKU_动作参考_01.mp4", "action_reference")]
        },
    }
    shot = ShotPlan(
        1,
        10,
        f"<<<element_1>>> 模特展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )

    prompt = render_prompt_markdown(
        [shot], reference_mapping=Workflow._reference_mapping(metadata)
    )

    lines = prompt.splitlines()
    assert "- 动作参考视频：SKU_动作参考_01.mp4" in lines
    assert "- <<<element_1>>> ← 主参考图：SKU_主参考图_01.jpg" in lines
    action_line = next(line for line in lines if line.startswith("- 动作参考视频："))
    assert action_line.count("SKU_动作参考_01.mp4") == 1
