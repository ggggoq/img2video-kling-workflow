import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

import kling_workflow.video_analysis as video_analysis
from kling_workflow.video_analysis import (
    AnalysisManifest,
    VideoAnalysisError,
    extract_analysis_manifest,
)


class FakeDecoder:
    def __init__(self, frames, *, fps=1.0, opened=True, width=None, height=None):
        self.frames = [frame.copy() for frame in frames]
        self.fps = fps
        self.opened = opened
        self.width = width if width is not None else frames[0].shape[1]
        self.height = height if height is not None else frames[0].shape[0]
        self.position = 0
        self.released = False

    def isOpened(self):
        return self.opened

    def getBackendName(self):
        return "fake-backend"

    def get(self, property_id):
        return {
            cv2.CAP_PROP_FRAME_COUNT: len(self.frames),
            cv2.CAP_PROP_FPS: self.fps,
            cv2.CAP_PROP_FRAME_WIDTH: self.width,
            cv2.CAP_PROP_FRAME_HEIGHT: self.height,
        }.get(property_id, 0.0)

    def read(self):
        if not self.opened or self.position >= len(self.frames):
            return False, None
        frame = self.frames[self.position]
        self.position += 1
        return True, frame.copy()

    def release(self):
        self.released = True


def make_video(path: Path) -> tuple[Path, bytes]:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = b"offline reference video fixture"
    path.write_bytes(payload)
    return path, payload


def solid_frame(color, size=(32, 48)):
    width, height = size
    return np.full((height, width, 3), color, dtype=np.uint8)


def test_extract_manifest_keeps_source_hash_metadata_and_timestamped_frames(tmp_path):
    video, original_bytes = make_video(tmp_path / "inputs" / "reference.mp4")
    decoder = FakeDecoder([solid_frame((20, 40, 60)) for _ in range(4)], fps=1.0)

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: decoder
    )

    item = manifest.videos[0]
    assert item.status == "success"
    assert item.sha256 == hashlib.sha256(original_bytes).hexdigest()
    assert item.backend_name == "fake-backend"
    assert (item.frame_count, item.fps, item.width, item.height) == (4, 1.0, 32, 48)
    assert item.duration_seconds == 4.0
    assert item.sample_timestamps == [0.0, 1.0, 2.0, 3.0]
    assert manifest.contact_sheets[0].exists()
    with Image.open(manifest.contact_sheets[0]) as sheet:
        assert sheet.format == "PNG"
        assert sheet.width > 0 and sheet.height > 0
        assert sheet.getpixel((110, 20)) == (60, 40, 20)
    assert video.read_bytes() == original_bytes
    assert decoder.released


def test_extract_manifest_samples_histogram_scene_boundaries_and_records_analysis_contract(tmp_path):
    video, _ = make_video(tmp_path / "inputs" / "scene-cut.mov")
    frames = [
        solid_frame((0, 0, 255)),
        solid_frame((0, 0, 255)),
        solid_frame((255, 0, 0)),
        solid_frame((255, 0, 0)),
    ]
    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: FakeDecoder(frames, fps=4.0)
    )

    item = manifest.videos[0]
    assert any(abs(timestamp - 0.5) <= 0.25 for timestamp in item.scene_boundaries)
    assert any(abs(timestamp - 0.5) <= 0.25 for timestamp in item.sample_timestamps)
    assert all(
        right - left >= 0.25
        for left, right in zip(item.sample_timestamps, item.sample_timestamps[1:])
    )
    payload = manifest.to_dict()
    assert payload["semantic_analysis"]["fields"] == [
        "动作顺序",
        "朝向变化",
        "景别与机位",
        "运镜方式",
        "剪辑节奏",
        "建议分镜",
        "应避免的动作",
    ]
    assert "仅根据联系表可见证据" in payload["semantic_analysis"]["instruction"]


def test_extract_manifest_returns_explicit_failure_for_unreadable_or_invalid_video(tmp_path):
    missing = tmp_path / "inputs" / "missing.mp4"
    invalid = tmp_path / "inputs" / "unsupported.avi"
    invalid.parent.mkdir()
    invalid.write_bytes(b"not a supported video")

    manifest = extract_analysis_manifest(
        [missing, invalid],
        tmp_path / "run",
        lambda _: pytest.fail("invalid inputs must not reach the decoder"),
    )

    assert isinstance(manifest, AnalysisManifest)
    assert [item.status for item in manifest.videos] == ["failed", "failed"]
    assert str(missing) in manifest.videos[0].error
    assert str(invalid) in manifest.videos[1].error
    assert manifest.videos[1].sha256 == hashlib.sha256(invalid.read_bytes()).hexdigest()
    assert manifest.failures == [manifest.videos[0], manifest.videos[1]]
    assert manifest.contact_sheets == []
    assert not (tmp_path / "run").exists()


def test_extract_manifest_rejects_an_empty_reference_list_explicitly(tmp_path):
    with pytest.raises(VideoAnalysisError, match="未提供参考视频"):
        extract_analysis_manifest([], tmp_path / "run", lambda _: pytest.fail())


def test_extract_manifest_rejects_empty_video_before_invoking_decoder(tmp_path):
    empty = tmp_path / "inputs" / "empty.mp4"
    empty.parent.mkdir()
    empty.write_bytes(b"")

    manifest = extract_analysis_manifest(
        [empty],
        tmp_path / "run",
        lambda _: pytest.fail("empty input must not reach the decoder"),
    )

    item = manifest.videos[0]
    assert item.status == "failed"
    assert item.sha256 == hashlib.sha256(b"").hexdigest()
    assert str(empty) in item.error
    assert "空文件" in item.error
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize(
    "remote_path",
    [
        r"\\example-server\share\reference.mp4",
        "https://example.test/reference.mp4",
    ],
)
def test_extract_manifest_rejects_network_paths_without_opening_them(tmp_path, remote_path):
    manifest = extract_analysis_manifest(
        [Path(remote_path)],
        tmp_path / "run",
        lambda _: pytest.fail("network paths must never reach a decoder"),
    )

    item = manifest.videos[0]
    assert item.status == "failed"
    assert "网络路径" in item.error
    assert manifest.contact_sheets == []
    assert not (tmp_path / "run").exists()


def test_extract_manifest_reports_decoder_failure_and_does_not_leave_partial_outputs(tmp_path):
    video, original_bytes = make_video(tmp_path / "inputs" / "bad.mp4")
    decoder = FakeDecoder([solid_frame((10, 20, 30))], opened=False)

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: decoder
    )

    item = manifest.videos[0]
    assert item.status == "failed"
    assert str(video) in item.error
    assert item.sha256 == hashlib.sha256(original_bytes).hexdigest()
    assert manifest.contact_sheets == []
    assert not (tmp_path / "run").exists()
    assert video.read_bytes() == original_bytes
    assert decoder.released


def test_extract_manifest_reports_invalid_metadata_with_source_hash_and_exact_path(tmp_path):
    video, original_bytes = make_video(tmp_path / "inputs" / "zero-fps.mp4")
    decoder = FakeDecoder([solid_frame((10, 20, 30))], fps=0.0)

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: decoder
    )

    item = manifest.videos[0]
    assert item.status == "failed"
    assert item.sha256 == hashlib.sha256(original_bytes).hexdigest()
    assert str(video) in item.error
    assert "元数据无效" in item.error
    assert manifest.contact_sheets == []
    assert not (tmp_path / "run").exists()
    assert decoder.released


def test_extract_manifest_keeps_success_and_failure_rows_in_one_complete_manifest(tmp_path):
    good, _ = make_video(tmp_path / "inputs" / "good.mp4")
    bad, _ = make_video(tmp_path / "inputs" / "bad.mp4")

    def factory(path):
        if path == bad:
            return FakeDecoder([solid_frame((10, 20, 30))], opened=False)
        return FakeDecoder([solid_frame((40, 50, 60))] * 2)

    manifest = extract_analysis_manifest([good, bad], tmp_path / "run", factory)

    assert manifest.status == "partial"
    assert [video.status for video in manifest.videos] == ["success", "failed"]
    assert len(manifest.contact_sheets) == 1
    assert manifest.videos[1].error and str(bad) in manifest.videos[1].error
    assert len(manifest.to_dict()["videos"]) == 2


def test_extract_manifest_reuses_identical_contact_sheet_without_replacing_it(tmp_path):
    video, original_bytes = make_video(tmp_path / "inputs" / "reference.mp4")
    frames = [solid_frame((40, 50, 60)) for _ in range(3)]
    decoder_factory = lambda _: FakeDecoder(frames, fps=1.0)
    run_dir = tmp_path / "run"

    first = extract_analysis_manifest([video], run_dir, decoder_factory)
    sheet = first.contact_sheets[0]
    before = (sheet.read_bytes(), sheet.stat().st_ino)
    second = extract_analysis_manifest([video], run_dir, decoder_factory)

    assert second.contact_sheets == [sheet]
    assert (sheet.read_bytes(), sheet.stat().st_ino) == before
    assert video.read_bytes() == original_bytes
    assert not list(run_dir.glob("*.tmp-*"))


def test_extract_manifest_preserves_conflicting_existing_sheet(tmp_path):
    video, original_bytes = make_video(tmp_path / "inputs" / "reference.mp4")
    frames = [solid_frame((70, 80, 90)) for _ in range(2)]
    factory = lambda _: FakeDecoder(frames)
    run_dir = tmp_path / "run"
    first = extract_analysis_manifest([video], run_dir, factory)
    sheet = first.contact_sheets[0]
    sheet.write_bytes(b"existing user content")
    before = sheet.read_bytes()

    with pytest.raises(VideoAnalysisError, match="现有输出内容冲突"):
        extract_analysis_manifest([video], run_dir, factory)

    assert sheet.read_bytes() == before
    assert video.read_bytes() == original_bytes
    assert not list(run_dir.glob("*.tmp-*"))


def test_extract_manifest_rolls_back_only_new_outputs_after_publish_failure(
    tmp_path, monkeypatch
):
    first, first_bytes = make_video(tmp_path / "inputs" / "first.mp4")
    second, second_bytes = make_video(tmp_path / "inputs" / "second.mp4")

    def factory(_):
        return FakeDecoder([solid_frame((50, 60, 70))] * 2)

    original_publish = video_analysis._publish_exclusive
    calls = 0

    def fail_second_publish(temp_path, target_path):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected second contact-sheet publish failure")
        return original_publish(temp_path, target_path)

    monkeypatch.setattr(video_analysis, "_publish_exclusive", fail_second_publish)

    with pytest.raises(VideoAnalysisError, match="无法保存参考视频联系表") as raised:
        extract_analysis_manifest([first, second], tmp_path / "run", factory)

    assert isinstance(raised.value.__cause__, OSError)
    assert calls == 2
    assert not (tmp_path / "run").exists()
    assert first.read_bytes() == first_bytes
    assert second.read_bytes() == second_bytes
    assert not list(tmp_path.rglob("*.tmp-*"))


def test_extract_manifest_rejects_output_tree_that_contains_reference_video(tmp_path):
    source_dir = tmp_path / "inputs"
    video, original_bytes = make_video(source_dir / "reference.mp4")

    with pytest.raises(VideoAnalysisError, match="输出路径.*源视频"):
        extract_analysis_manifest([video], source_dir, lambda _: pytest.fail())

    assert video.read_bytes() == original_bytes
    assert set(source_dir.iterdir()) == {video}
