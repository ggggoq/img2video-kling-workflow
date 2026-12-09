from __future__ import annotations

import os
import stat
from pathlib import Path

import numpy as np
import pytest

import kling_workflow.validation as validation
from kling_workflow.validation import VideoValidationError, validate_video


class FakeCapture:
    def __init__(
        self,
        *,
        width: int = 90,
        height: int = 160,
        frame_count: int = 5,
        fps: float = 1.0,
        failing_frames: set[int] | None = None,
        bad_shape: bool = False,
        set_ok: bool = True,
        seek_mode: str = "normal",
        wrong_read_position: float | None = None,
        backend: str = "FFMPEG",
    ) -> None:
        self.width = width
        self.height = height
        self.frame_count = frame_count
        self.fps = fps
        self.failing_frames = set(failing_frames or ())
        self.bad_shape = bad_shape
        self.set_ok = set_ok
        self.seek_mode = seek_mode
        self.wrong_read_position = wrong_read_position
        self.backend = backend
        self.position = 0
        self.requested: list[int] = []
        self.observed_positions: list[float] = []
        self.read_count = 0
        self.released = False

    def isOpened(self):
        return True

    def get(self, prop):
        if prop == validation.cv2.CAP_PROP_POS_FRAMES:
            position = (
                self.wrong_read_position
                if self.read_count and self.wrong_read_position is not None
                else self.position
            )
            self.observed_positions.append(float(position))
            return position
        values = {
            validation.cv2.CAP_PROP_FRAME_COUNT: self.frame_count,
            validation.cv2.CAP_PROP_FPS: self.fps,
            validation.cv2.CAP_PROP_FRAME_WIDTH: self.width,
            validation.cv2.CAP_PROP_FRAME_HEIGHT: self.height,
        }
        return values.get(prop, 0)

    def set(self, prop, value):
        if prop == validation.cv2.CAP_PROP_POS_FRAMES:
            target = int(value)
            self.requested.append(target)
            if self.seek_mode == "normal":
                self.position = target
            elif self.seek_mode == "offset":
                self.position = target + 1
            elif self.seek_mode != "ignore":
                raise AssertionError("unknown seek mode")
            return self.set_ok
        return False

    def read(self):
        if self.position >= self.frame_count:
            return False, None
        if self.position in self.failing_frames:
            return False, None
        if self.bad_shape:
            return True, np.zeros((0, 0, 3), dtype=np.uint8)
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        self.position += 1
        self.read_count += 1
        return True, frame

    def getBackendName(self):
        return self.backend

    def release(self):
        self.released = True


@pytest.fixture
def video_file(tmp_path: Path) -> Path:
    path = tmp_path / "candidate.mp4"
    path.write_bytes(b"offline fake mp4 bytes")
    return path


def decoder_for(capture: FakeCapture):
    return lambda _path: capture


def test_validate_decodes_first_middle_and_last_and_serializes_safe_fields(video_file):
    capture = FakeCapture()

    result = validate_video(video_file, decoder=decoder_for(capture))

    assert result.ok is True
    assert result.errors == []
    assert capture.requested == [0, 2, 4]
    assert capture.observed_positions == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    assert capture.released is True
    assert result.width == 90
    assert result.height == 160
    assert result.duration == 5.0
    assert result.decoder_backend == "FFMPEG"
    assert result.file_size == len(b"offline fake mp4 bytes")
    assert len(result.sha256) == 64
    assert set(result.to_dict()) == {
        "ok", "errors", "width", "height", "duration", "decoder_backend", "file_size", "sha256"
    }


def test_validate_full_decode_rejects_corrupt_unsampled_frame(video_file):
    capture = FakeCapture(frame_count=300, fps=30.0, failing_frames={60})

    result = validate_video(
        video_file,
        decoder=decoder_for(capture),
        write_report=False,
        decode_all_frames=True,
    )

    assert result.ok is False
    assert "完整解码" in " ".join(result.errors)
    assert capture.read_count == 60
    assert capture.released is True


def test_validate_full_decode_reads_every_advertised_frame(video_file):
    capture = FakeCapture(frame_count=5, fps=0.5)

    result = validate_video(
        video_file,
        decoder=decoder_for(capture),
        write_report=False,
        decode_all_frames=True,
    )

    assert result.ok is True
    assert capture.read_count == 5
    assert capture.requested == [0]


@pytest.mark.parametrize(
    "capture",
    [
        FakeCapture(seek_mode="ignore"),
        FakeCapture(seek_mode="offset"),
        FakeCapture(wrong_read_position=500.0),
        FakeCapture(wrong_read_position=float("nan")),
    ],
    ids=["ignored-seek", "off-by-one-seek", "wrong-post-read-position", "non-finite-post-read-position"],
)
def test_validate_rejects_unverifiable_target_frame_positions(video_file, capture):
    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert result.errors
    assert all("C:\\" not in error and "AK_PRIVATE" not in error for error in result.errors)
    assert capture.released is True


def test_real_opencv_seek_positions_are_verified_for_first_middle_last(tmp_path):
    path = tmp_path / "real-position.mp4"
    writer = validation.cv2.VideoWriter(
        str(path), validation.cv2.VideoWriter_fourcc(*"mp4v"), 8.0, (90, 160)
    )
    if not writer.isOpened():
        writer.release()
        pytest.skip("本机 OpenCV 未提供 mp4v 编码器")
    for index in range(16):
        writer.write(np.full((160, 90, 3), index * 12, dtype=np.uint8))
    writer.release()

    class TrackingCapture:
        def __init__(self, file_path):
            self.capture = validation.cv2.VideoCapture(str(file_path))
            self.positions: list[float] = []
            self.frame_means: list[float] = []

        def isOpened(self):
            return self.capture.isOpened()

        def get(self, prop):
            value = self.capture.get(prop)
            if prop == validation.cv2.CAP_PROP_POS_FRAMES:
                self.positions.append(float(value))
            return value

        def set(self, prop, value):
            return self.capture.set(prop, value)

        def read(self):
            success, frame = self.capture.read()
            if success:
                self.frame_means.append(float(frame.mean()))
            return success, frame

        def getBackendName(self):
            return self.capture.getBackendName()

        def release(self):
            self.capture.release()

    capture = TrackingCapture(path)
    result = validate_video(path, decoder=lambda _path: capture, write_report=False)

    assert result.ok is True, result.errors
    assert capture.positions == pytest.approx([0, 1, 7, 8, 15, 16], abs=0.25)
    assert capture.frame_means == pytest.approx([0, 84, 180], abs=30)


@pytest.mark.parametrize("frame_index", [0, 2, 4], ids=["first", "middle", "last"])
def test_validate_fails_if_any_target_frame_cannot_be_decoded(video_file, frame_index):
    capture = FakeCapture(failing_frames={frame_index})

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert result.errors
    assert capture.released is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"frame_count": 0},
        {"fps": 0.0},
        {"width": 0},
        {"height": 0},
        {"width": -1},
        {"height": -1},
    ],
    ids=["zero-frames", "zero-fps", "zero-width", "zero-height", "negative-width", "negative-height"],
)
def test_validate_rejects_nonpositive_metadata(video_file, kwargs):
    capture = FakeCapture(**kwargs)

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert result.errors
    assert capture.released is True


def test_validate_accepts_durations_beyond_previous_ten_second_cap(video_file):
    capture = FakeCapture(frame_count=48, fps=4.0)

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is True
    assert result.duration == 12.0


def test_validate_accepts_one_percent_aspect_ratio_boundary(video_file):
    capture = FakeCapture(width=891, height=1600)

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is True


def test_validate_accepts_any_portrait_aspect_ratio(video_file):
    capture = FakeCapture(width=890, height=1600)

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is True
    assert result.width / result.height == pytest.approx(890 / 1600)


def test_validate_rejects_landscape_output_even_when_specific_ratio_is_not_required(video_file):
    capture = FakeCapture(width=160, height=90)

    result = validate_video(
        video_file,
        decoder=decoder_for(capture),
        expected_aspect_ratio=160 / 90,
        write_report=False,
    )

    assert result.ok is False
    assert any("竖版" in error for error in result.errors)


def test_validate_rejects_empty_file_without_constructing_decoder(tmp_path):
    path = tmp_path / "empty.mp4"
    path.write_bytes(b"")
    constructed = []

    result = validate_video(path, decoder=lambda value: constructed.append(value))

    assert result.ok is False
    assert constructed == []
    assert result.file_size == 0
    assert not any("变化" in error for error in result.errors)


def test_validate_rejects_truncated_file_when_decoder_cannot_open(video_file):
    capture = FakeCapture()
    capture.isOpened = lambda: False

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert capture.released is True


def test_validate_rejects_invalid_decoded_frame_shape(video_file):
    capture = FakeCapture(bad_shape=True)

    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert capture.released is True


def test_validate_rejects_non_mp4_regular_file(video_file):
    path = video_file.with_suffix(".mov")
    video_file.rename(path)
    constructed = []

    result = validate_video(path, decoder=lambda value: constructed.append(value))

    assert result.ok is False
    assert constructed == []


def test_validate_rejects_symbolic_link(video_file, tmp_path):
    link = tmp_path / "linked.mp4"
    try:
        link.symlink_to(video_file)
    except OSError as exc:
        pytest.skip(f"symbolic links unavailable: {type(exc).__name__}")

    result = validate_video(link, decoder=decoder_for(FakeCapture()), write_report=False)

    assert result.ok is False


def test_validate_rejects_reparse_file_without_creating_a_link(video_file, monkeypatch):
    original = validation._is_reparse
    target_identity = (video_file.stat().st_dev, video_file.stat().st_ino)

    def marked_reparse(metadata):
        if (metadata.st_dev, metadata.st_ino) == target_identity:
            return True
        return original(metadata)

    constructed = []
    monkeypatch.setattr(validation, "_is_reparse", marked_reparse)
    result = validate_video(video_file, decoder=lambda path: constructed.append(path), write_report=False)

    assert result.ok is False
    assert constructed == []


def test_validate_rejects_reparse_parent(video_file, tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    source_file = source_dir / "candidate.mp4"
    source_file.write_bytes(video_file.read_bytes())
    junction = tmp_path / "junction"
    try:
        junction.symlink_to(source_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory reparse points unavailable: {type(exc).__name__}")

    result = validate_video(
        junction / "candidate.mp4",
        decoder=decoder_for(FakeCapture()),
        write_report=False,
    )

    assert result.ok is False


def test_validate_detects_file_replacement_during_decode(video_file):
    class ReplacingDecoder(FakeCapture):
        def read(self):
            if not getattr(self, "replaced", False):
                self.replaced = True
                replacement = video_file.with_name("replacement.mp4")
                replacement.write_bytes(b"x" * video_file.stat().st_size)
                os.replace(replacement, video_file)
            return super().read()

    capture = ReplacingDecoder()
    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert any("发生变化" in error for error in result.errors)
    assert capture.released is True


def test_validate_does_not_decode_if_path_changes_after_initial_hash(video_file, monkeypatch):
    original_hash = validation._sha256_file
    constructed = []

    def replace_after_hash(path, expected_identity):
        digest = original_hash(path, expected_identity)
        replacement = path.with_name("replacement-before-decode.mp4")
        replacement.write_bytes(b"y" * path.stat().st_size)
        os.replace(replacement, path)
        return digest

    monkeypatch.setattr(validation, "_sha256_file", replace_after_hash)
    result = validate_video(video_file, decoder=lambda path: constructed.append(path), write_report=False)

    assert result.ok is False
    assert constructed == []
    assert any("发生变化" in error for error in result.errors)


def test_decoder_exceptions_are_safe_and_capture_is_released(video_file):
    class ThrowingCapture(FakeCapture):
        def set(self, _prop, _value):
            raise RuntimeError(f"C:\\private\\candidate.mp4 AK_PRIVATE JWT_PRIVATE")

    capture = ThrowingCapture()
    result = validate_video(video_file, decoder=decoder_for(capture), write_report=False)

    assert result.ok is False
    assert all("private" not in error.lower() for error in result.errors)
    assert all("C:\\" not in error for error in result.errors)
    assert capture.released is True


def test_failed_backend_metadata_is_not_returned_as_raw_text(video_file):
    class ThrowingBackend(FakeCapture):
        def getBackendName(self):
            raise RuntimeError("C:\\secret\\path\nJWT_PRIVATE")

    result = validate_video(
        video_file,
        decoder=decoder_for(ThrowingBackend()),
        write_report=False,
    )

    assert result.ok is False
    assert "C:\\secret" not in str(result.to_dict())
    assert "JWT_PRIVATE" not in str(result.to_dict())


def test_validate_writes_deterministic_report_atomically(video_file):
    capture = FakeCapture()

    result = validate_video(video_file, decoder=decoder_for(capture))

    report = video_file.parent / "视频校验.json"
    assert result.ok is True
    assert report.is_file()
    assert report.read_bytes().endswith(b"\n")
    assert b"candidate.mp4" not in report.read_bytes()
    assert b"C:\\" not in report.read_bytes()
    assert not list(video_file.parent.glob(".视频校验.json.*.tmp"))


def test_validate_never_overwrites_conflicting_report(video_file):
    report = video_file.parent / "视频校验.json"
    report.write_text("外来内容", encoding="utf-8")

    with pytest.raises(VideoValidationError, match="现有校验报告内容不同"):
        validate_video(video_file, decoder=decoder_for(FakeCapture()))

    assert report.read_text(encoding="utf-8") == "外来内容"


def test_validate_reuses_identical_existing_report(video_file):
    capture = FakeCapture()
    first = validate_video(video_file, decoder=decoder_for(capture))
    expected = (video_file.parent / "视频校验.json").read_bytes()

    second = validate_video(video_file, decoder=decoder_for(FakeCapture()))

    assert second == first
    assert (video_file.parent / "视频校验.json").read_bytes() == expected


def test_validation_report_write_can_be_deferred_to_workflow(video_file):
    result = validate_video(video_file, decoder=decoder_for(FakeCapture()), write_report=False)

    assert result.ok is True
    assert not (video_file.parent / "视频校验.json").exists()
