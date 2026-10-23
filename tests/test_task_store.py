import json
from datetime import datetime, timezone

import pytest

from kling_workflow.models import TaskStatus
from kling_workflow.task_store import ProjectPaths, TaskStore


def test_create_run_uses_sku_and_utc_timestamp(tmp_path):
    store = TaskStore(ProjectPaths(tmp_path))

    run = store.create_run(
        "KF123456",
        now=datetime(2026, 10, 23, 9, 30, tzinfo=timezone.utc),
    )

    assert run.run_dir == tmp_path / "03生成结果" / "KF123456" / "20261023-093000"
    assert run.status is TaskStatus.ANALYZING
    assert (run.run_dir / "任务记录.json").is_file()


def test_create_run_fails_instead_of_reusing_existing_directory(tmp_path):
    store = TaskStore(ProjectPaths(tmp_path))
    now = datetime(2026, 10, 23, 9, 30, tzinfo=timezone.utc)
    first = store.create_run("KF123456", now=now)

    with pytest.raises(FileExistsError):
        store.create_run("KF123456", now=now)

    assert store.load(first.run_dir).sku == "KF123456"


def test_create_run_rejects_sku_path_traversal(tmp_path):
    store = TaskStore(ProjectPaths(tmp_path))

    with pytest.raises(ValueError, match="单级目录名"):
        store.create_run("../outside")


def test_update_is_atomic_and_preserves_existing_fields(tmp_path):
    store = TaskStore(ProjectPaths(tmp_path))
    run = store.create_run(
        "KF123456",
        now=datetime(2026, 10, 23, 9, 30, tzinfo=timezone.utc),
    )
    store.update(run.run_dir, element_task_id="element-task-123")

    store.update(
        run.run_dir,
        status=TaskStatus.WAITING_APPROVAL,
        prompt_sha256="a" * 64,
    )
    loaded = store.load(run.run_dir)
    payload = json.loads((run.run_dir / "任务记录.json").read_text(encoding="utf-8"))

    assert loaded.status is TaskStatus.WAITING_APPROVAL
    assert loaded.prompt_sha256 == "a" * 64
    assert loaded.element_task_id == "element-task-123"
    assert loaded.sku == "KF123456"
    assert payload["status"] == "等待用户确认"
    assert not list(run.run_dir.glob("*.tmp"))
