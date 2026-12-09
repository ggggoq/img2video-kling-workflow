from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest


def _box(name: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", len(payload) + 8, name) + payload


def _audio_mp4(sample_sizes: list[int]) -> bytes:
    """Build a minimal MP4 whose audio track advertises the given sample sizes."""
    samples = b"".join(bytes([index % 251]) * size for index, size in enumerate(sample_sizes))
    mdat = _box(b"mdat", samples)
    ftyp = _box(b"ftyp", b"isom\x00\x00\x00\x00")
    first_sample_offset = len(ftyp) + 8

    hdlr = b"\x00" * 8 + b"soun" + b"\x00" * 8
    mdhd = b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 48000, len(sample_sizes) * 1024)
    stsd = (
        b"\x00\x00\x00\x00"
        + struct.pack(">I", 1)
        + struct.pack(">I", 36)
        + b"mp4a"
        + b"\x00" * 28
    )
    stsz = (
        b"\x00\x00\x00\x00"
        + struct.pack(">I", 0)
        + struct.pack(">I", len(sample_sizes))
        + b"".join(struct.pack(">I", size) for size in sample_sizes)
    )
    stco = b"\x00\x00\x00\x00" + struct.pack(">I", 1) + struct.pack(">I", first_sample_offset)
    stbl = _box(b"stbl", _box(b"stsd", stsd) + _box(b"stsz", stsz) + _box(b"stco", stco))
    minf = _box(b"minf", stbl)
    mdia = _box(b"mdia", _box(b"hdlr", hdlr) + _box(b"mdhd", mdhd) + minf)
    moov = _box(b"moov", _box(b"trak", mdia))
    return ftyp + mdat + moov


@pytest.fixture()
def no_ffmpeg(monkeypatch):
    monkeypatch.setattr("kling_workflow.media_audio.resolve_ffmpeg", lambda *_a, **_k: None)


def test_constant_sample_sizes_are_treated_as_digital_silence(tmp_path: Path, no_ffmpeg):
    from kling_workflow.media_audio import measure_audio, validate_audio

    source = tmp_path / "silent.mp4"
    source.write_bytes(_audio_mp4([341, 342] * 240))

    measurement = measure_audio(source)

    assert measurement.status == "present"
    assert measurement.method == "container-sizes"
    assert measurement.silent is True
    report = validate_audio(source)
    assert report["audio_ok"] is False
    assert any("数字静音" in error for error in report["audio_errors"])


def test_varied_sample_sizes_are_accepted_as_audible(tmp_path: Path, no_ffmpeg):
    from kling_workflow.media_audio import measure_audio, validate_audio

    source = tmp_path / "audible.mp4"
    sizes = [200 + (index * 37) % 260 for index in range(300)]
    source.write_bytes(_audio_mp4(sizes))

    measurement = measure_audio(source)

    assert measurement.silent is False
    assert validate_audio(source)["audio_ok"] is True


def test_short_tracks_are_not_judged_silent(tmp_path: Path, no_ffmpeg):
    from kling_workflow.media_audio import measure_audio

    source = tmp_path / "short.mp4"
    source.write_bytes(_audio_mp4([341] * 10))

    assert measure_audio(source).silent is None


def test_video_without_audio_track_is_silent(tmp_path: Path, no_ffmpeg):
    from kling_workflow.media_audio import measure_audio, validate_audio

    source = tmp_path / "no-audio.mp4"
    source.write_bytes(_box(b"ftyp", b"isom\x00\x00\x00\x00") + _box(b"moov", b""))

    assert measure_audio(source).silent is True
    assert any("音轨" in error for error in validate_audio(source)["audio_errors"])


def test_reference_policy_switches_to_music_when_track_is_silent(tmp_path: Path, no_ffmpeg):
    from kling_workflow.workflow import Workflow

    silent = tmp_path / "ref.mp4"
    silent.write_bytes(_audio_mp4([341, 342] * 240))
    audible = tmp_path / "ref2.mp4"
    audible.write_bytes(_audio_mp4([200 + index % 300 for index in range(300)]))

    def manifest(path: Path) -> dict[str, object]:
        return {
            "video_manifest": {
                "videos": [
                    {"role": "action_reference", "audio_status": "present", "absolute_path": str(path)}
                ]
            }
        }

    assert Workflow._reference_audio_policy(manifest(silent)) == "generate_music"
    assert Workflow._reference_audio_policy(manifest(audible)) == "preserve_original"


def test_prompt_tail_enforces_element_priority_and_turn_continuity():
    from kling_workflow.models import ShotPlan
    from kling_workflow.prompting import (
        GARMENT_PROTECTION_SUFFIX,
        LEGACY_GARMENT_PROTECTION_SUFFIX,
        OBJECT_CONTINUITY_SUFFIX,
        PromptError,
        refresh_fixed_tail,
        validate_shots,
    )

    legacy_prompt = (
        f"<<<element_1>>> 模特正面展示。"
        f"{LEGACY_GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}"
    )
    refreshed = refresh_fixed_tail(legacy_prompt)

    assert refreshed.startswith("<<<element_1>>> 模特正面展示。")
    assert "以元素为准" in refreshed
    assert "忽略参考视频里那个人穿的衣服" in refreshed
    assert "转身" in refreshed and "不得换装" in refreshed
    assert refreshed.endswith(OBJECT_CONTINUITY_SUFFIX)
    assert refresh_fixed_tail(refreshed) == refreshed
    validate_shots([ShotPlan(1, 10, refreshed)], 10)

    without_priority = f"<<<element_1>>> 模特正面展示。{GARMENT_PROTECTION_SUFFIX}{OBJECT_CONTINUITY_SUFFIX}".replace(
        "以元素为准", "保持一致"
    )
    with pytest.raises(PromptError, match="服装保护约束|元素优先约束"):
        validate_shots([ShotPlan(1, 10, without_priority)], 10)


def test_marker_gate_fires_when_suffix_loses_element_priority(monkeypatch):
    from kling_workflow import prompting
    from kling_workflow.models import ShotPlan
    from kling_workflow.prompting import OBJECT_CONTINUITY_SUFFIX, PromptError

    weakened = "服装保持与参考元素一致：款式、颜色不变；不新增外套、配饰、文字或商标。"
    monkeypatch.setattr(prompting, "GARMENT_PROTECTION_SUFFIX", weakened)
    prompt = f"<<<element_1>>> 模特展示。{weakened}{OBJECT_CONTINUITY_SUFFIX}"

    with pytest.raises(PromptError, match="元素优先约束"):
        prompting.validate_shots([ShotPlan(1, 10, prompt)], 10)


def test_release_gates_reject_missing_or_mismatched_records(tmp_path: Path):
    from types import SimpleNamespace

    from kling_workflow.task_store import TaskStore
    from kling_workflow.models import ProjectPaths
    from kling_workflow.workflow import Workflow, WorkflowError

    paths = ProjectPaths(tmp_path)
    for name in ("02_待审核", "03_审核通过", "04_历史版本", "01_素材库", "06_处理日志"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    run_dir = tmp_path / "04_历史版本" / "KF9" / ".workflow" / "v001"
    run_dir.mkdir(parents=True)
    workflow = Workflow(paths, store=TaskStore(paths))
    video = tmp_path / "02_待审核" / "KF9" / "v001.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"candidate")
    digest = __import__("hashlib").sha256(video.read_bytes()).hexdigest()
    run = SimpleNamespace(prompt_sha256="a" * 64)

    with pytest.raises(WorkflowError, match="缺少音频实测闸门"):
        workflow._require_release_gates(run_dir, run, video, digest)

    (run_dir / "audio_gate.json").write_text(
        json.dumps(
            {
                "file_sha256": digest,
                "decision": "pass",
                "audio_status": "present",
                "audio_silent": False,
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(WorkflowError, match="缺少成片复审记录"):
        workflow._require_release_gates(run_dir, run, video, digest)

    (run_dir / "ai_review.json").write_text(
        json.dumps(
            {
                "file_sha256": digest,
                "prompt_sha256": "a" * 64,
                "decision": "fail",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(WorkflowError, match="复审判定不是通过"):
        workflow._require_release_gates(run_dir, run, video, digest)

    (run_dir / "ai_review.json").write_text(
        json.dumps(
            {
                "file_sha256": digest,
                "prompt_sha256": "a" * 64,
                "decision": "pass",
            }
        ),
        encoding="utf-8",
    )
    workflow._require_release_gates(run_dir, run, video, digest)
