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


def guard_remote_path_filesystem_access(monkeypatch):
    active = {"value": True}
    accessed = []

    def is_remote_path(path):
        normalized = str(path).replace("\\", "/")
        return normalized.startswith("//") or "://" in normalized

    for method_name in ("lstat", "resolve", "exists", "mkdir", "stat", "open"):
        original = getattr(Path, method_name)

        def guarded(path, *args, _original=original, _name=method_name, **kwargs):
            if active["value"] and is_remote_path(path):
                accessed.append((_name, str(path)))
                raise AssertionError(f"unexpected filesystem access to {path}")
            return _original(path, *args, **kwargs)

        monkeypatch.setattr(Path, method_name, guarded)

    original_cwd = Path.cwd

    def guarded_cwd(*_args, **_kwargs):
        if active["value"]:
            accessed.append(("cwd", ""))
            raise AssertionError("unexpected current-directory filesystem access")
        return original_cwd()

    monkeypatch.setattr(Path, "cwd", guarded_cwd)

    def deactivate():
        active["value"] = False

    return accessed, deactivate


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


def test_extract_manifest_accepts_decodable_video_with_arbitrary_suffix(tmp_path):
    video, _ = make_video(tmp_path / "inputs" / "reference.mkv")
    video.write_bytes(b"\x1a\x45\xdf\xa3" + b"offline reference video fixture")
    decoder = FakeDecoder([solid_frame((20, 40, 60)) for _ in range(2)], fps=1.0)

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: decoder
    )

    assert manifest.videos[0].status == "success"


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
        "动作时间轴",
        "身体朝向",
        "转身方向与角度",
        "左右手动作",
        "手提物状态与换手",
        "步伐",
        "头部与视线",
        "摆臂",
        "衣服整理",
        "插兜",
        "机位高度",
        "景别",
        "构图",
        "运镜",
        "镜头连续性与真实切镜",
        "未知与冲突",
    ]
    assert "仅根据本地生成的高密度联系表证据" in payload["semantic_analysis"]["instruction"]


def test_dense_motion_evidence_defaults_to_quarter_second_and_exposes_exact_review_slots(
    tmp_path,
):
    video, _ = make_video(tmp_path / "inputs" / "precise-motion.mp4")
    frames = [solid_frame((40, 40, 40)) for _ in range(16)]
    frames[4:8] = [solid_frame((220, 20, 20)) for _ in range(4)]
    frames[8:12] = [solid_frame((20, 220, 20)) for _ in range(4)]
    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: FakeDecoder(frames, fps=4.0)
    )

    item = manifest.videos[0]
    assert all(
        right - left <= 0.250001
        for left, right in zip(item.sample_timestamps, item.sample_timestamps[1:])
    )
    assert any(abs(timestamp - 2.0) <= 0.25 for timestamp in item.scene_boundaries)
    payload = manifest.to_dict()
    fields = payload["semantic_analysis"]["fields"]
    assert {
        "身体朝向",
        "转身方向与角度",
        "左右手动作",
        "手提物状态与换手",
        "步伐",
        "头部与视线",
        "衣服整理",
        "插兜",
        "机位高度",
        "景别",
        "构图",
        "运镜",
        "镜头连续性与真实切镜",
    } <= set(fields)
    assert "应避免的动作" not in fields
    assert "关键动作不得改写为应避免的动作" in payload["semantic_analysis"]["instruction"]


def test_30fps_dense_evidence_never_loses_quarter_second_anchors_near_scene_cuts(
    tmp_path,
):
    video, _ = make_video(tmp_path / "inputs" / "30fps-motion.mp4")
    cuts = {8, 20, 33, 40, 48, 55, 63, 70, 78, 85, 93, 100}
    frames = []
    state = 0
    for frame_index in range(451):
        if frame_index in cuts:
            state = 1 - state
        frames.append(solid_frame((255 * state, 255 * state, 255 * state)))

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: FakeDecoder(frames, fps=30.0)
    )

    timestamps = manifest.videos[0].sample_timestamps
    assert timestamps[0] == 0.0
    assert timestamps[-1] >= 15.0
    assert all(
        right - left <= 0.25 + 1 / 30
        for left, right in zip(timestamps, timestamps[1:])
    )


def test_streaming_sampling_retains_only_bounded_thumbnails_for_many_cuts(
    tmp_path, monkeypatch
):
    video, _ = make_video(tmp_path / "inputs" / "many-cuts.mp4")

    class StreamingDecoder:
        def __init__(self):
            self.position = 0
            self.frame = np.zeros((288, 384, 3), dtype=np.uint8)

        def isOpened(self):
            return True

        def getBackendName(self):
            return "streaming-test"

        def get(self, property_id):
            return {
                cv2.CAP_PROP_FRAME_COUNT: 121,
                cv2.CAP_PROP_FPS: 1.0,
                cv2.CAP_PROP_FRAME_WIDTH: 384,
                cv2.CAP_PROP_FRAME_HEIGHT: 288,
            }.get(property_id, 0.0)

        def read(self):
            if self.position >= 121:
                return False, None
            self.frame.fill(0 if self.position % 2 == 0 else 255)
            self.position += 1
            return True, self.frame

        def release(self):
            return None

    retained_batches = []
    make_sheet = video_analysis._make_contact_sheet

    def capture_retained_samples(samples):
        retained_batches.append(list(samples))
        return make_sheet(samples)

    monkeypatch.setattr(video_analysis, "_make_contact_sheet", capture_retained_samples)
    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: StreamingDecoder()
    )

    item = manifest.videos[0]
    retained = retained_batches[0]
    assert item.status == "success"
    assert len(retained) <= video_analysis._MAX_INTERVAL_SAMPLES + video_analysis._MAX_SCENE_SAMPLES
    assert len(item.sample_timestamps) <= video_analysis._MAX_INTERVAL_SAMPLES + video_analysis._MAX_SCENE_SAMPLES
    assert len(item.scene_boundaries) <= 15
    assert item.sample_timestamps == sorted(item.sample_timestamps)
    assert all(isinstance(frame, Image.Image) for _, frame in retained)
    assert all(frame.width <= 320 and frame.height <= 240 for _, frame in retained)
    assert sum(len(frame.tobytes()) for _, frame in retained) <= (
        video_analysis._MAX_INTERVAL_SAMPLES + video_analysis._MAX_SCENE_SAMPLES
    ) * 320 * 240 * 3


def test_streaming_scene_dedup_preserves_separated_boundaries_after_burst(tmp_path):
    video, _ = make_video(tmp_path / "inputs" / "scene-burst.mp4")

    class BurstThenSeparatedCutsDecoder:
        def __init__(self):
            self.position = 0
            self.frame = np.full((48, 64, 3), 128, dtype=np.uint8)

        def isOpened(self):
            return True

        def getBackendName(self):
            return "burst-test"

        def get(self, property_id):
            return {
                cv2.CAP_PROP_FRAME_COUNT: 1440,
                cv2.CAP_PROP_FPS: 120.0,
                cv2.CAP_PROP_FRAME_WIDTH: 64,
                cv2.CAP_PROP_FRAME_HEIGHT: 48,
            }.get(property_id, 0.0)

        def read(self):
            if self.position >= 1440:
                return False, None
            frame_index = self.position
            burst = frame_index in range(1, 24) and frame_index % 2 == 1
            isolated_cut = frame_index in {600, 720, 840, 960, 1080, 1200, 1320}
            self.frame.fill(0 if burst or isolated_cut else 128)
            self.position += 1
            return True, self.frame

        def release(self):
            return None

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: BurstThenSeparatedCutsDecoder()
    )

    item = manifest.videos[0]
    assert item.status == "success"
    assert len(item.scene_boundaries) <= 15
    assert any(timestamp >= 5.0 for timestamp in item.scene_boundaries)


def test_pathological_frame_count_is_rejected_before_decoder_reads_or_unbounded_ranges(
    tmp_path, monkeypatch
):
    video, _ = make_video(tmp_path / "inputs" / "pathological.mp4")

    class PathologicalDecoder(FakeDecoder):
        def __init__(self):
            super().__init__([solid_frame((10, 20, 30))])
            self.read_calls = 0

        def get(self, property_id):
            if property_id == cv2.CAP_PROP_FRAME_COUNT:
                return 1_000_000_000_000
            return super().get(property_id)

        def read(self):
            self.read_calls += 1
            return super().read()

    decoder = PathologicalDecoder()

    def bounded_range(stop, *args):
        if stop > 10_000:
            raise AssertionError("metadata-driven range would be unbounded")
        return range(stop, *args)

    monkeypatch.setattr(video_analysis, "range", bounded_range, raising=False)
    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", lambda _: decoder
    )

    item = manifest.videos[0]
    assert item.status == "failed"
    assert "超过离线分析安全上限" in item.error
    assert str(video) in item.error
    assert decoder.read_calls == 0
    assert decoder.released
    assert not (tmp_path / "run").exists()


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


@pytest.mark.parametrize(
    "remote_dir",
    [r"\\offline-example\share\run", "https://offline.example/run"],
)
def test_extract_manifest_rejects_remote_run_dir_before_any_filesystem_access(
    tmp_path, monkeypatch, remote_dir
):
    video, _ = make_video(tmp_path / "inputs" / "reference.mp4")
    accessed, deactivate = guard_remote_path_filesystem_access(monkeypatch)
    try:
        with pytest.raises(VideoAnalysisError, match="输出目录必须是本地路径"):
            extract_analysis_manifest(
                [video], Path(remote_dir), lambda _: pytest.fail("decoder must not run")
            )
    finally:
        deactivate()
    assert accessed == []


def test_direct_contact_sheet_publisher_rejects_remote_run_dir_before_filesystem_access(
    monkeypatch,
):
    accessed, deactivate = guard_remote_path_filesystem_access(monkeypatch)
    try:
        with pytest.raises(VideoAnalysisError, match="输出目录必须是本地路径"):
            video_analysis._publish_contact_sheets(Path("smb://offline.example/run"), [])
    finally:
        deactivate()
    assert accessed == []


def test_output_directory_validator_rejects_remote_path_before_filesystem_access(
    monkeypatch,
):
    accessed, deactivate = guard_remote_path_filesystem_access(monkeypatch)
    try:
        with pytest.raises(VideoAnalysisError, match="输出目录必须是本地路径"):
            video_analysis._validate_output_directory(
                Path(r"\\offline-example\share\run"), []
            )
    finally:
        deactivate()
    assert accessed == []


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
    bad.write_bytes(b"bad video fixture")

    def factory(snapshot_path):
        if snapshot_path.read_bytes() == b"bad video fixture":
            return FakeDecoder([solid_frame((10, 20, 30))], opened=False)
        return FakeDecoder([solid_frame((40, 50, 60))] * 2)

    manifest = extract_analysis_manifest([good, bad], tmp_path / "run", factory)

    assert manifest.status == "partial"
    assert [video.status for video in manifest.videos] == ["success", "failed"]
    assert len(manifest.contact_sheets) == 1
    assert manifest.videos[1].error and str(bad) in manifest.videos[1].error
    assert len(manifest.to_dict()["videos"]) == 2


def test_decoder_reads_hashed_private_snapshot_and_snapshot_is_removed_after_aba_change(
    tmp_path,
):
    video, original_bytes = make_video(tmp_path / "inputs" / "aba.mp4")
    replacement_bytes = b"different content during decoder open"
    observed = []
    snapshot_paths = []

    def factory(snapshot_path):
        snapshot_paths.append(snapshot_path)
        video.write_bytes(replacement_bytes)
        observed.append(snapshot_path.read_bytes())
        video.write_bytes(original_bytes)
        return FakeDecoder([solid_frame((10, 20, 30))] * 2)

    manifest = extract_analysis_manifest([video], tmp_path / "run", factory)

    item = manifest.videos[0]
    assert item.status == "success"
    assert item.path == video
    assert item.sha256 == hashlib.sha256(original_bytes).hexdigest()
    assert observed == [original_bytes]
    assert snapshot_paths[0] != video
    assert _is_within_path(snapshot_paths[0], tmp_path / "run")
    assert not snapshot_paths[0].exists()
    assert not snapshot_paths[0].parent.exists()
    assert video.read_bytes() == original_bytes


def test_snapshot_collision_never_overwrites_or_deletes_preexisting_staging_content(
    tmp_path, monkeypatch
):
    video, original_bytes = make_video(tmp_path / "inputs" / "collision.mp4")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    original_open = video_analysis.os.open
    collision = {"path": None}

    def create_collision_before_exclusive_open(path, flags, mode=0o777, **kwargs):
        target = Path(path)
        if target.name == "snapshot.mp4" and collision["path"] is None:
            target.write_bytes(b"pre-existing staging content")
            collision["path"] = target
        return original_open(path, flags, mode, **kwargs)

    monkeypatch.setattr(video_analysis.os, "open", create_collision_before_exclusive_open)
    manifest = extract_analysis_manifest(
        [video], run_dir, lambda _: pytest.fail("snapshot collision must stop before decoding")
    )

    assert manifest.videos[0].status == "failed"
    assert collision["path"] is not None
    assert collision["path"].read_bytes() == b"pre-existing staging content"
    assert video.read_bytes() == original_bytes


@pytest.mark.parametrize(
    ("decoder_open", "expected_status"),
    [(True, "success"), (False, "failed")],
    ids=["analysis-success", "decoder-failure"],
)
def test_snapshot_cleanup_preserves_atomic_path_replacement(
    tmp_path, decoder_open, expected_status
):
    video, original_bytes = make_video(tmp_path / "inputs" / "snapshot-replaced.mp4")
    replacement_bytes = b"replacement marker must survive snapshot cleanup"
    replacement_details = {}

    def replace_snapshot(snapshot_path):
        original_stat = snapshot_path.stat()
        marker_path = snapshot_path.with_name("replacement-marker.tmp")
        marker_path.write_bytes(replacement_bytes)
        marker_stat = marker_path.stat()
        video_analysis.os.replace(marker_path, snapshot_path)
        replacement_details.update(
            path=snapshot_path,
            directory=snapshot_path.parent,
            original_identity=(original_stat.st_dev, original_stat.st_ino),
            replacement_identity=(marker_stat.st_dev, marker_stat.st_ino),
        )
        return FakeDecoder(
            [solid_frame((30, 40, 50))] * 2,
            opened=decoder_open,
        )

    manifest = extract_analysis_manifest(
        [video], tmp_path / "run", replace_snapshot
    )

    assert manifest.videos[0].status == expected_status
    assert replacement_details["original_identity"] != replacement_details[
        "replacement_identity"
    ]
    assert replacement_details["path"].read_bytes() == replacement_bytes
    assert replacement_details["directory"].is_dir()
    assert list(replacement_details["directory"].iterdir()) == [
        replacement_details["path"]
    ]
    assert video.read_bytes() == original_bytes


def test_snapshot_stream_open_failure_closes_descriptor_and_removes_staging(
    tmp_path, monkeypatch
):
    video, original_bytes = make_video(tmp_path / "inputs" / "fdopen-failure.mp4")
    run_dir = tmp_path / "run"
    original_fdopen = video_analysis.os.fdopen
    opened_descriptors = []

    def fail_stream_open(descriptor, mode):
        opened_descriptors.append(descriptor)
        raise OSError("injected fdopen failure")

    monkeypatch.setattr(video_analysis.os, "fdopen", fail_stream_open)

    try:
        manifest = extract_analysis_manifest(
            [video], run_dir, lambda _: pytest.fail("snapshot write must fail first")
        )

        assert manifest.videos[0].status == "failed"
        assert "安全快照" in manifest.videos[0].error
        assert not run_dir.exists()
        assert video.read_bytes() == original_bytes
        assert len(opened_descriptors) == 1
        with pytest.raises(OSError):
            video_analysis.os.fstat(opened_descriptors[0])
    finally:
        monkeypatch.setattr(video_analysis.os, "fdopen", original_fdopen)
        for descriptor in opened_descriptors:
            try:
                video_analysis.os.close(descriptor)
            except OSError:
                pass


def test_snapshot_unexpected_write_error_becomes_video_failure_and_cleans_staging(
    tmp_path, monkeypatch
):
    video, original_bytes = make_video(tmp_path / "inputs" / "unexpected-write.mp4")
    run_dir = tmp_path / "run"

    def fail_sync(_descriptor):
        raise RuntimeError("unexpected fixture write failure")

    monkeypatch.setattr(video_analysis.os, "fsync", fail_sync)
    manifest = extract_analysis_manifest(
        [video], run_dir, lambda _: pytest.fail("snapshot must fail before decoding")
    )

    assert manifest.videos[0].status == "failed"
    assert str(video) in manifest.videos[0].error
    assert "安全快照" in manifest.videos[0].error
    assert not run_dir.exists()
    assert video.read_bytes() == original_bytes


def _is_within_path(path: Path, parent: Path) -> bool:
    return path.resolve().is_relative_to(parent.resolve())


def test_source_permission_error_becomes_failed_row_without_losing_other_videos(
    tmp_path, monkeypatch
):
    good, _ = make_video(tmp_path / "inputs" / "good.mp4")
    denied, denied_bytes = make_video(tmp_path / "inputs" / "denied.mp4")
    original_stat = Path.stat

    def denied_stat(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("access denied by fixture")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", denied_stat)
    manifest = extract_analysis_manifest(
        [good, denied],
        tmp_path / "run",
        lambda _: FakeDecoder([solid_frame((30, 40, 50))] * 2),
    )

    assert [video.status for video in manifest.videos] == ["success", "failed"]
    assert str(denied) in manifest.videos[1].error
    assert "无法检查" in manifest.videos[1].error
    assert manifest.videos[1].sha256 is None
    assert denied.read_bytes() == denied_bytes
    assert len(manifest.contact_sheets) == 1


def test_native_samefile_permission_error_becomes_one_failed_row_and_keeps_success_sheet(
    tmp_path, monkeypatch
):
    good, good_bytes = make_video(tmp_path / "inputs" / "good.mp4")
    denied, denied_bytes = make_video(tmp_path / "inputs" / "denied-native-stat.mp4")
    denied_path = str(denied.resolve())
    original_samefile = video_analysis.os.path.samefile
    decoder_inputs = []

    def deny_native_samefile(first, second):
        if denied_path in {str(first), str(second)}:
            raise PermissionError("native stat denied by fixture")
        return original_samefile(first, second)

    monkeypatch.setattr(video_analysis.os.path, "samefile", deny_native_samefile)

    def factory(snapshot_path):
        decoder_inputs.append(snapshot_path.read_bytes())
        return FakeDecoder([solid_frame((20, 30, 40))] * 2)

    manifest = extract_analysis_manifest(
        [good, denied], tmp_path / "run", factory
    )

    assert [video.status for video in manifest.videos] == ["success", "failed"]
    assert str(denied) in manifest.videos[1].error
    assert "无法比较" in manifest.videos[1].error
    assert manifest.contact_sheets == [manifest.videos[0].contact_sheet]
    assert manifest.contact_sheets[0].is_file()
    assert decoder_inputs == [good_bytes]
    assert denied.read_bytes() == denied_bytes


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
