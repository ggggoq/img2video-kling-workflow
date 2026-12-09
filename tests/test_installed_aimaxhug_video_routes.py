from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


SCRIPTS = Path.home() / ".codex" / "skills" / "aimaxhug-generation" / "scripts"
CREATE = "https://apis.aimaxhug.cloud/v1/videos"


def _load(name: str):
    path = SCRIPTS / f"{name}.py"
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location(f"_endpoint_test_{name}", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SCRIPTS))


def test_installed_minimax_tool_uses_cloud_for_create_and_query():
    module = _load("minimax_video")

    assert module.VIDEO_ENDPOINT == CREATE
    assert module._poll_endpoint("seedance2-0-pro-2", "task_1") == (
        CREATE + "/seedance2-0-pro-2/task_1"
    )
    assert module._poll_endpoint("minimax-h3-pro-768p", "task_2") == (
        CREATE + "/minimax-h3/task_2"
    )


def test_installed_omni_tool_uses_cloud_for_create_and_query():
    module = _load("omni_video")

    assert module.VIDEO_ENDPOINT == CREATE
    assert module.status_endpoint("omni-fast", "task_3") == CREATE + "/omni-fast/task_3"


def test_installed_muse_tool_uses_cloud_for_create_and_query():
    module = _load("muse_video")

    assert module.VIDEO_ENDPOINT == CREATE
    assert module.status_endpoint("task_4") == CREATE + "/muse-video-pro/task_4"
