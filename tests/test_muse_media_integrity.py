import io

import pytest
from PIL import Image

from kling_workflow import muse_bridge as mb


def test_truncated_jpeg_is_rejected_without_reencoding(tmp_path):
    valid = tmp_path / "valid.png"
    Image.new("RGB", (32, 32), (7, 8, 9)).save(valid)
    stream = io.BytesIO()
    Image.new("RGB", (128, 128), (10, 20, 30)).save(stream, format="JPEG")
    damaged_bytes = stream.getvalue()[:-64]
    damaged = tmp_path / "damaged.jpg"
    damaged.write_bytes(damaged_bytes)

    with pytest.raises(OSError):
        with Image.open(io.BytesIO(damaged_bytes)) as image:
            image.load()
    with pytest.raises(mb.MuseBridgeError):
        mb.prepare_image_request("模特自然转身。".encode(), damaged, valid, valid)
    assert damaged.read_bytes() == damaged_bytes


def test_early_video_decode_end_is_not_complete(tmp_path, monkeypatch):
    import cv2

    class Capture:
        def __init__(self, *_args):
            self.count = 0

        def isOpened(self):
            return True

        def get(self, prop):
            return {
                cv2.CAP_PROP_FRAME_WIDTH: 90,
                cv2.CAP_PROP_FRAME_HEIGHT: 160,
                cv2.CAP_PROP_FPS: 30.0,
                cv2.CAP_PROP_FRAME_COUNT: 300,
            }[prop]

        def read(self):
            self.count += 1
            return (True, object()) if self.count <= 299 else (False, None)

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoCapture", Capture)
    with pytest.raises(mb.MuseBridgeError):
        mb._probe_candidate(tmp_path / "synthetic-damaged.mp4")


@pytest.mark.parametrize("field", ["input_video", "request_params", "reference_video", "input_reference"])
def test_input_echo_containers_are_never_output_candidates(field):
    payload = {"task_id": "task-1", "status": "completed",
               field: {"video_url": "https://example.com/source.mp4"}}
    assert mb._output_video_url(payload) == ""


def test_conflicting_output_urls_are_not_selected():
    payload = {"video_url": "https://example.com/one.mp4",
               "result": {"video_url": "https://example.com/two.mp4"}}
    assert mb._output_video_url(payload) == ""
