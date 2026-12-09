"""回归测试：整段 mean 电平合格、但声音中途断掉的成片必须被判不合格。

背景：YF95402255 五组第一次交付时，音轨用 4.87 秒的参考切片 ``-c:a copy``
铺 10 秒，第 5 秒起完全静音。整体 mean 仍有 -24 dB、max 有 -6.6 dB，旧判定
只看这两个数就放过了；``_silence_gaps`` 又把"静音持续到片尾"的半开区间丢弃。
这两个漏洞都必须被下面的用例钉死。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kling_workflow import media_audio  # noqa: E402


def fake_present(duration: float, mean_db: float = -24.0, max_db: float = -6.6):
    return media_audio.AudioMeasurement(
        status="present",
        duration_seconds=duration,
        method="ffmpeg",
        mean_db=mean_db,
        max_db=max_db,
        silent=False,
    )


def patch(monkeypatch, *, duration, gaps, segments, mean_db=-24.0, max_db=-6.6):
    monkeypatch.setattr(media_audio, "measure_audio", lambda *a, **k: fake_present(duration, mean_db, max_db))
    monkeypatch.setattr(media_audio, "_silence_gaps", lambda *a, **k: gaps)
    monkeypatch.setattr(media_audio, "_segment_levels", lambda *a, **k: segments)
    monkeypatch.setattr(media_audio, "resolve_ffmpeg", lambda *a, **k: "ffmpeg")


def test_truncated_track_fails_even_when_mean_level_is_healthy(monkeypatch):
    """4.88 秒音轨铺 10 秒：整体电平正常，但时长差必须直接判不合格。"""
    patch(
        monkeypatch,
        duration=4.88,
        gaps=[],
        segments=[-27.0, -28.0, -28.0, -31.0, -27.0],
    )
    report = media_audio.validate_audio("ignored.mp4", expected_duration=10.0)
    assert report["audio_ok"] is False
    assert any("音频时长必须与视频时长一致" in text for text in report["audio_errors"])
    assert any("同起点连续取满" in text for text in report["audio_errors"])


def test_open_ended_silence_gap_is_not_dropped(monkeypatch):
    """silencedetect 对"一直静到片尾"不输出 silence_end，这种段不能豁免。"""
    patch(
        monkeypatch,
        duration=10.0,
        gaps=[(5.0, None)],
        segments=[-27.0] * 5 + [-70.0, None, None, None, None],
    )
    report = media_audio.validate_audio("ignored.mp4", expected_duration=10.0)
    assert report["audio_ok"] is False
    assert any("片尾" in text for text in report["audio_errors"])


def test_dead_second_detected_inside_clip(monkeypatch):
    """音轨时长够，但中间整秒没声音，也必须拦住。"""
    patch(
        monkeypatch,
        duration=10.0,
        gaps=[],
        segments=[-24.0] * 6 + [None, -23.0, -24.0, -25.0],
    )
    report = media_audio.validate_audio("ignored.mp4", expected_duration=10.0)
    assert report["audio_ok"] is False
    assert any("存在整秒无声段" in text for text in report["audio_errors"])


def test_continuous_audio_passes(monkeypatch):
    """五组修复后的真实电平形态：每秒 -10 到 -30 dB，应全部通过。"""
    patch(
        monkeypatch,
        duration=9.985,
        gaps=[],
        segments=[-27.5, -26.8, -28.7, -28.4, -30.6, -26.3, -27.4, -26.4, -26.5, -24.8],
        mean_db=-23.5,
        max_db=-6.8,
    )
    report = media_audio.validate_audio("ignored.mp4", expected_duration=10.0)
    assert report["audio_ok"] is True, report["audio_errors"]
    assert report["audio_min_segment_db"] == media_audio.AUDIO_MIN_SEGMENT_DB
    assert len(report["audio_segment_db"]) == 10


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
