"""机位位移闸门的判定回归（不依赖 ffmpeg，只测 classify / compare）。

覆盖 §6.9「手持感的下限」四个分支：
* 位移为 0 -> 看不出手持，FAIL
* 单向持续位移 -> 运镜，FAIL
* 小幅度来回 -> PASS
* 同批 >=3 组主方向相同且 p90 落在 2 倍带宽 -> 统一偏移，FAIL
* 同批仅 2 组命中 -> 只提示，不判不合格
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import check_camera as camera  # noqa: E402


def make_run(name: str, xs: list[int], ys: list[int] | None = None) -> camera.Run:
    ys = ys or [0] * len(xs)
    run = camera.Run(name=name, steps=list(zip(xs, ys)))
    run.sad = [1.0] * len(xs)
    return camera.classify(run)


def test_zero_shift_is_locked() -> None:
    run = make_run("locked.mp4", [0] * 20)
    assert run.verdict == "FAIL"
    assert any("看不出手持" in reason for reason in run.reasons)


def test_single_direction_is_run() -> None:
    run = make_run("run.mp4", [2] * 20)
    assert run.verdict == "FAIL"
    assert any("单向运镜" in reason for reason in run.reasons)


def test_small_oscillation_passes() -> None:
    xs = [2, -3, 1, 4, -2, 3, -1, 2, -4, 1, 3, -2, 2, -1, 3, -2, 1, -3, 2, -1]
    run = make_run("natural.mp4", xs)
    assert run.verdict in {"PASS", "PASS*"}, run.reasons
    assert run.metrics["p90"] >= camera.P90_MIN
    assert run.metrics["sign_ratio"] < camera.SIGN_RATIO_MAX


def test_oversized_shift_fails() -> None:
    xs = [14, -13, 15, -14, 13, -15, 14, -13, 15, -14] * 2
    run = make_run("big.mp4", xs)
    assert run.verdict == "FAIL"
    assert any("幅值过大" in reason for reason in run.reasons)


def test_batch_cluster_is_uniform() -> None:
    runs = [
        make_run("v002.mp4", [6] * 10),
        make_run("v003.mp4", [-8] * 10),
        make_run("v004.mp4", [9] * 10),
    ]
    fails, warns = camera.compare(runs)
    assert fails, "三组同向、p90 6–9 px（跨度 1.5 倍）应判统一偏移"
    assert not warns


def test_batch_pair_only_warns() -> None:
    runs = [make_run("v001.mp4", [6] * 10), make_run("v002.mp4", [-7] * 10)]
    fails, warns = camera.compare(runs)
    assert not fails
    assert warns, "只有两组命中时应当提示人工复核"


def test_mixed_axis_is_not_uniform() -> None:
    runs = [
        make_run("a.mp4", [6] * 10),
        make_run("b.mp4", [0] * 10, [6] * 10),
        make_run("c.mp4", [0] * 10, [-7] * 10),
    ]
    fails, _ = camera.compare(runs)
    assert not fails, "主方向不同不应判统一偏移"


def test_cluster_survives_outlier() -> None:
    """一个离群小组不应把整批的雷同判据打散（旧批 v001 仅 2.1 px）。"""
    runs = [
        make_run("v001.mp4", [2] * 10),
        make_run("v002.mp4", [6] * 10),
        make_run("v003.mp4", [8] * 10),
        make_run("v004.mp4", [9] * 10),
        make_run("v005.mp4", [-12] * 10),
    ]
    fails, _ = camera.compare(runs)
    assert fails, "6/8/9/12 四组落在 2 倍带宽内，应判统一偏移"


def test_low_res_cluster_only_warns() -> None:
    """三组 p90 全落在 1–3 px 的量化下限区，同值来自离散化，不得判统一偏移。"""
    runs = [
        make_run("v001.mp4", [2, -1, 1, -2, 1, 2, -1, 1, -2, 1]),
        make_run("v004.mp4", [2, -2, 1, -1, 2, -2, 1, -1, 2, -1]),
        make_run("v005.mp4", [1, -2, 2, -1, 1, -1, 2, -2, 1, -1]),
    ]
    fails, warns = camera.compare(runs)
    assert not fails, "幅值 <= 3 px 时同簇只可能是量化撞值"
    assert warns, "应提示提高精度复测"
