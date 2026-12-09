from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from kling_workflow import media_audio

feishu_postprocess = (
    importlib.import_module("kling_workflow.feishu_postprocess")
    if importlib.util.find_spec("kling_workflow.feishu_postprocess")
    else None
)


@pytest.fixture
def local_media(monkeypatch):
    """Build synthetic local inputs under the operating system TEMP directory."""
    if feishu_postprocess is None:
        pytest.fail("expected missing feature: kling_workflow.feishu_postprocess has not been implemented")
    with tempfile.TemporaryDirectory(prefix="feishu-postprocess-") as raw_root:
        root = Path(raw_root)
        generated = root / "generated.mp4"
        reference = root / "reference.mp4"
        output = root / "review-copy.mp4"
        generated.write_bytes(b"synthetic generated video")
        reference.write_bytes(b"synthetic action reference")

        facts = {
            generated: {"duration": 6.0, "width": 720, "height": 1280, "fps": 30.0},
            reference: {"duration": 4.0, "width": 1920, "height": 1080, "fps": 25.0},
        }
        audio = {
            generated: media_audio.AudioProbe("present", 6.0),
            reference: media_audio.AudioProbe("present", 4.0),
        }
        commands: list[list[str]] = []
        analysis_stderr = ""

        def fake_run(arguments, *, timeout):
            nonlocal analysis_stderr
            args = [str(item) for item in arguments]
            commands.append(args)
            if "ffprobe" in Path(args[0]).name:
                source = Path(args[-1])
                item = facts[source]
                streams = [{
                    "codec_type": "video",
                    "duration": str(item["duration"]),
                    "width": item["width"],
                    "height": item["height"],
                    "r_frame_rate": f"{item['fps']}/1",
                }]
                audio_probe = audio.get(source, media_audio.AudioProbe("absent"))
                if audio_probe.status == "present":
                    streams.append({"codec_type": "audio", "duration": str(audio_probe.duration_seconds)})
                payload = {"streams": streams, "format": {"duration": str(item["duration"])}}
                return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

            if "-f" in args and args[args.index("-f") + 1] == "null":
                return SimpleNamespace(returncode=0, stdout="", stderr=analysis_stderr)

            target = Path(args[-1])
            target.write_bytes(b"synthetic processed video")
            source = Path(args[args.index("-i") + 1])
            ref = Path(args[args.index("-i", args.index("-i") + 1) + 1])
            target_duration = float(args[args.index("-t") + 1]) if "-t" in args else facts[source]["duration"]
            facts[target] = {**facts[source], "duration": target_duration}
            audio[target] = (
                media_audio.AudioProbe("present", target_duration)
                if audio[ref].status == "present"
                else media_audio.AudioProbe("absent")
            )
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr(feishu_postprocess, "_run_command", fake_run)
        monkeypatch.setattr(media_audio, "resolve_ffmpeg", lambda explicit=None: "fake-ffmpeg")
        monkeypatch.setattr(feishu_postprocess.shutil, "which", lambda name: "fake-ffprobe")

        def fake_validate(path, **_kwargs):
            item = facts[Path(path)]
            return SimpleNamespace(
                ok=True,
                errors=[],
                width=item["width"],
                height=item["height"],
                duration=item["duration"],
                decoder_backend="synthetic",
            )

        def set_analysis_stderr(value):
            nonlocal analysis_stderr
            analysis_stderr = value

        monkeypatch.setattr(feishu_postprocess.validation, "validate_video", fake_validate)
        monkeypatch.setattr(media_audio, "probe_audio", lambda path: audio.get(Path(path), media_audio.AudioProbe("unknown")))
        yield SimpleNamespace(
            root=root,
            generated=generated,
            reference=reference,
            output=output,
            facts=facts,
            audio=audio,
            commands=commands,
            set_analysis_stderr=set_analysis_stderr,
        )


def test_trims_only_the_tail_replaces_generated_audio_and_requires_human_review(local_media):
    generated_hash = hashlib.sha256(local_media.generated.read_bytes()).hexdigest()
    reference_hash = hashlib.sha256(local_media.reference.read_bytes()).hexdigest()

    result = feishu_postprocess.process_generated_video(
        local_media.generated,
        local_media.reference,
        local_media.output,
        ffmpeg="fake-ffmpeg",
    )

    assert result["status"] == "manual_review_required"
    assert result["output_path"] == str(local_media.output)
    assert result["duration"] == 4.0
    assert result["sha"] == hashlib.sha256(local_media.output.read_bytes()).hexdigest()
    assert result["manual_review_required"] is True
    assert result["checks"]["resolution"]["ok"] is True
    assert result["checks"]["aspect_ratio"]["ok"] is True
    assert result["checks"]["duration"]["ok"] is True
    assert result["checks"]["audio_source"]["source"] == "reference"
    assert result["checks"]["audio_source"]["ok"] is True
    assert result["checks"]["watermark"]["status"] == "manual_review"
    assert result["checks"]["garment_and_person_identity"]["status"] == "manual_review"
    transform = next(command for command in local_media.commands if "-i" in command and "-f" not in command)
    assert transform[transform.index("-map") + 1] == "0:v:0"
    assert "1:a:0" in transform
    assert transform[transform.index("-t") + 1] == "4.0"
    assert not any(flag in transform for flag in ("-vf", "-filter:v", "-r"))
    assert hashlib.sha256(local_media.generated.read_bytes()).hexdigest() == generated_hash
    assert hashlib.sha256(local_media.reference.read_bytes()).hexdigest() == reference_hash


def test_shorter_generated_video_fails_without_creating_output_or_running_ffmpeg(local_media):
    local_media.facts[local_media.generated]["duration"] = 3.5

    result = feishu_postprocess.process_generated_video(
        local_media.generated, local_media.reference, local_media.output, ffmpeg="fake-ffmpeg"
    )

    assert result["status"] == "failed"
    assert result["output_path"] is None
    assert not local_media.output.exists()
    assert local_media.commands == []


def test_existing_output_is_never_overwritten_or_sent_to_runner(local_media):
    local_media.output.write_bytes(b"keep this existing file")

    result = feishu_postprocess.process_generated_video(
        local_media.generated, local_media.reference, local_media.output, ffmpeg="fake-ffmpeg"
    )

    assert result["status"] == "failed"
    assert local_media.output.read_bytes() == b"keep this existing file"
    assert local_media.commands == []


def test_reference_without_audio_strips_all_audio_including_generated_track(local_media):
    local_media.audio[local_media.reference] = media_audio.AudioProbe("absent")

    result = feishu_postprocess.process_generated_video(
        local_media.generated, local_media.reference, local_media.output, ffmpeg="fake-ffmpeg"
    )

    assert result["status"] == "manual_review_required"
    assert result["checks"]["audio_source"]["source"] == "none"
    assert result["checks"]["audio_source"]["ok"] is True
    transform = next(command for command in local_media.commands if "-i" in command and "-f" not in command)
    assert "-an" in transform
    assert "1:a:0" not in transform


def test_detected_black_or_frozen_frames_block_local_ready_status(local_media):
    local_media.set_analysis_stderr("black_start:0 black_end:0.3 freeze_start:1 freeze_end:2")

    result = feishu_postprocess.process_generated_video(
        local_media.generated, local_media.reference, local_media.output, ffmpeg="fake-ffmpeg"
    )

    assert result["status"] == "failed"
    assert result["checks"]["black_frames"]["ok"] is False
    assert result["checks"]["frozen_frames"]["ok"] is False
    assert result["manual_review_required"] is True
    assert not local_media.output.exists()


def test_formal_pending_review_folder_is_rejected_before_processing(local_media):
    pending = local_media.root / "02_待审核"
    pending.mkdir()
    output = pending / "candidate.mp4"

    result = feishu_postprocess.process_generated_video(
        local_media.generated, local_media.reference, output, ffmpeg="fake-ffmpeg"
    )

    assert result["status"] == "failed"
    assert result["output_path"] is None
    assert local_media.commands == []
