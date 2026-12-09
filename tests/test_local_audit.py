from pathlib import Path
import json

import cv2
import numpy as np
from PIL import Image

from kling_workflow.local_audit import write_local_audit


def test_local_audit_writes_01_style_artifacts_and_never_claims_human_approval(tmp_path):
    history = tmp_path / "04_历史版本" / "YF95452332"
    history.mkdir(parents=True)
    video = tmp_path / "02_待审核" / "YF95452332" / "v001.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"offline generated video")

    result = write_local_audit(
        sku="YF95452332",
        version="v001",
        video_path=video,
        history_sku_dir=history,
        validation={"ok": True, "duration_seconds": 10.0, "width": 720, "height": 960},
        reference_names=["YF95452332_动作参考_01.mp4"],
        evidence_frames=[(0.0, Image.new("RGB", (32, 48), (20, 40, 60)))],
    )

    assert Path(result["json"]).name == "v001_审核数据.json"
    assert Path(result["html"]).name == "v001_审核报告.html"
    assert Path(result["suggestions"]).name == "v001_修改建议.txt"
    assert Path(result["screenshots"]).name == "v001_问题截图"
    assert list(Path(result["screenshots"]).glob("*.jpg"))
    report = __import__("json").loads(Path(result["json"]).read_text(encoding="utf-8"))
    assert report["audit_mode"] == "local_only"
    assert report["audit_status"] == "需要人工复核"
    assert report["video_sha256"]
    assert "人工逐帧复核" in Path(result["suggestions"]).read_text(encoding="utf-8")
    repeated = write_local_audit(
        sku="YF95452332",
        version="v001",
        video_path=video,
        history_sku_dir=history,
        validation={"ok": True, "duration_seconds": 10.0, "width": 720, "height": 960},
        reference_names=["YF95452332_动作参考_01.mp4"],
        evidence_frames=[(0.0, Image.new("RGB", (32, 48), (20, 40, 60)))],
    )
    assert repeated == result


def test_local_audit_extracts_local_output_keyframes_when_not_supplied(tmp_path, monkeypatch):
    history = tmp_path / "04_历史版本" / "YF95452332"
    history.mkdir(parents=True)
    video = tmp_path / "02_待审核" / "YF95452332" / "v001.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"offline generated video")

    class Capture:
        position = 0

        def isOpened(self):
            return True

        def get(self, prop):
            return {cv2.CAP_PROP_FPS: 2.0, cv2.CAP_PROP_FRAME_COUNT: 4}.get(prop, 0)

        def set(self, prop, value):
            if prop == cv2.CAP_PROP_POS_FRAMES:
                self.position = int(value)
            return True

        def read(self):
            frame = np.full((24, 16, 3), self.position * 30, dtype=np.uint8)
            return True, frame

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoCapture", lambda _path: Capture())

    result = write_local_audit(
        sku="YF95452332",
        version="v001",
        video_path=video,
        history_sku_dir=history,
        validation={"ok": True, "duration_seconds": 2.0, "width": 720, "height": 960},
        reference_names=["YF95452332_动作参考_01.mp4"],
    )

    screenshots = list(Path(result["screenshots"]).glob("*.jpg"))
    report = json.loads(Path(result["json"]).read_text(encoding="utf-8"))
    assert screenshots
    assert report["keyframes"]
    assert all((Path(result["screenshots"]) / row["path"]).is_file() for row in report["keyframes"])
