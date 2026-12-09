from __future__ import annotations

import struct
from pathlib import Path

import pytest


def _box(name: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", len(payload) + 8, name) + payload


def _audio_mp4(duration: int = 3, timescale: int = 1) -> bytes:
    hdlr = b"\x00" * 8 + b"soun" + b"\x00" * 8
    mdhd = b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, timescale, duration)
    trak = _box(b"trak", _box(b"mdia", _box(b"hdlr", hdlr) + _box(b"mdhd", mdhd)))
    return _box(b"ftyp", b"isom\x00\x00\x00\x00") + _box(b"moov", trak)


def test_probe_audio_detects_reference_track_and_duration(tmp_path: Path):
    from kling_workflow.media_audio import probe_audio

    source = tmp_path / "reference.mp4"
    source.write_bytes(_audio_mp4(7))

    result = probe_audio(source)

    assert result.status == "present"
    assert result.duration_seconds == 7.0


def test_probe_audio_distinguishes_video_without_audio(tmp_path: Path):
    from kling_workflow.media_audio import probe_audio

    source = tmp_path / "silent.mp4"
    source.write_bytes(_box(b"ftyp", b"isom\x00\x00\x00\x00") + _box(b"moov", b""))

    assert probe_audio(source).status == "absent"


def test_mcp_audio_arguments_keep_original_or_generate_music():
    from kling_workflow.media_audio import mcp_audio_arguments

    assert mcp_audio_arguments("preserve_original") == {
        "enable_audio": False,
        "keepOriginalSound": True,
    }
    assert mcp_audio_arguments("generate_music") == {
        "enable_audio": True,
        "keepOriginalSound": False,
    }


def test_reference_audio_policy_uses_only_action_video_evidence():
    from kling_workflow.workflow import Workflow, WorkflowError

    assert Workflow._reference_audio_policy({
        "video_manifest": {"videos": [
            {"role": "action_reference", "audio_status": "present"},
            {"role": "scene_reference", "audio_status": "absent"},
        ]}
    }) == "preserve_original"
    assert Workflow._reference_audio_policy({
        "video_manifest": {"videos": [
            {"role": "action_reference", "audio_status": "absent"},
        ]}
    }) == "generate_music"
    with pytest.raises(WorkflowError, match="音轨无法确定"):
        Workflow._reference_audio_policy({
            "video_manifest": {"videos": [
                {"role": "action_reference", "audio_status": "unknown"},
            ]}
        })


def test_prompt_and_payload_use_music_only_policy_when_reference_is_silent(tmp_path: Path):
    from PIL import Image

    from kling_workflow.assets import PreparedAssets
    from kling_workflow.models import ShotPlan
    from kling_workflow.prompting import (
        GARMENT_PROTECTION_SUFFIX,
        OBJECT_CONTINUITY_SUFFIX,
        build_video_payload,
        render_prompt_markdown,
    )

    image = tmp_path / "front.jpg"
    Image.new("RGB", (600, 900)).save(image)
    prepared = PreparedAssets("KF1", frontal=None, references=(), first_frame=image)
    shot = ShotPlan(
        1,
        3,
        f"<<<element_1>>> 模特原地展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}",
    )

    markdown = render_prompt_markdown([shot], sku="KF1", audio_policy="generate_music")
    import hashlib

    payload = build_video_payload(
        prepared,
        [shot],
        1,
        "video-kf1",
        audio_policy="generate_music",
        full_prompt_markdown=markdown,
        confirmed_prompt_sha256=hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
    )

    assert "无歌词、无对白、无环境音，仅生成纯音乐" in markdown
    assert payload["prompt"] == markdown
    assert payload["sound"] == "on"


def test_output_validation_requires_audio_stream_when_enabled(tmp_path: Path, monkeypatch):
    import cv2
    import numpy as np

    from kling_workflow.validation import validate_video

    target = tmp_path / "candidate.mp4"
    writer = cv2.VideoWriter(
        str(target), cv2.VideoWriter_fourcc(*"mp4v"), 1.0, (48, 80)
    )
    for _ in range(3):
        writer.write(np.zeros((80, 48, 3), dtype=np.uint8))
    writer.release()

    monkeypatch.setattr(
        "kling_workflow.validation.probe_audio",
        lambda _path: type("Probe", (), {"status": "absent", "duration_seconds": None})(),
    )
    report = validate_video(target, require_audio=True, write_report=False)

    assert report.ok is False
    assert any("音轨" in error for error in report.errors)
