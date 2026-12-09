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


def test_gemini_layout_reserves_flat_history_record_and_sidecar_run(tmp_path):
    (tmp_path / "01_素材库" / "KF123456").mkdir(parents=True)
    store = TaskStore(ProjectPaths(tmp_path))

    run = store.create_run("KF123456")

    assert run.run_dir == tmp_path / "04_历史版本" / "KF123456" / ".workflow" / "v001"
    assert (tmp_path / "04_历史版本" / "KF123456" / "v001.json").is_file()
    assert not (tmp_path / "04_历史版本" / "KF123456" / "v001").exists()
    assert (tmp_path / "02_待审核" / "KF123456").is_dir() is False


def test_version_allocation_uses_numeric_order_across_v999_and_v1000(tmp_path):
    sku_dir = tmp_path / "01_素材库" / "KF123456"
    sku_dir.mkdir(parents=True)
    history = tmp_path / "04_历史版本" / "KF123456"
    (history / ".workflow" / "v999").mkdir(parents=True)
    (history / "v1000.json").write_text("{}", encoding="utf-8")
    store = TaskStore(ProjectPaths(tmp_path))

    run = store.create_run("KF123456")

    assert run.run_dir == history / ".workflow" / "v1001"
    assert (history / "v1001.json").is_file()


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


@pytest.mark.parametrize("sku", ["KF123456.", "KF123456 "])
def test_create_run_rejects_windows_space_or_period_aliases_before_mkdir(tmp_path, sku):
    store = TaskStore(ProjectPaths(tmp_path))

    try:
        with pytest.raises(ValueError, match="Windows 单级目录名"):
            store.create_run(sku)
    finally:
        assert not store.paths.results.exists()


@pytest.mark.parametrize(
    "sku",
    [
        "CON",
        "con.txt",
        "PRN",
        "AUX",
        "NUL.tar.gz",
        "COM1",
        "COM9",
        "COM¹",
        "LPT1",
        "LPT9",
        "LPT³",
        "CONIN$",
        "CONOUT$",
    ],
)
def test_create_run_rejects_windows_reserved_device_names(tmp_path, sku):
    store = TaskStore(ProjectPaths(tmp_path))

    with pytest.raises(ValueError, match="Windows 单级目录名"):
        store.create_run(sku)

    assert not store.paths.results.exists()


@pytest.mark.parametrize(
    "sku",
    [
        "sku<bad",
        "sku>bad",
        "sku:bad",
        'sku"bad',
        "sku/bad",
        "sku\\bad",
        "sku|bad",
        "sku?bad",
        "sku*bad",
        "sku\u0000bad",
        "sku\u0001bad",
        "sku\u001fbad",
    ],
)
def test_create_run_rejects_windows_invalid_filename_characters(tmp_path, sku):
    store = TaskStore(ProjectPaths(tmp_path))

    with pytest.raises(ValueError, match="Windows 单级目录名"):
        store.create_run(sku)

    assert not store.paths.results.exists()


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


def test_update_reloads_and_rejects_a_mismatched_committed_record(
    tmp_path, monkeypatch
):
    import kling_workflow.task_store as task_store

    store = TaskStore(ProjectPaths(tmp_path))
    run = store.create_run(
        "KF123456",
        now=datetime(2026, 10, 23, 9, 30, tzinfo=timezone.utc),
    )
    original_atomic_json = task_store._atomic_json

    def corrupt_after_replace(path, payload):
        original_atomic_json(path, payload)
        committed = json.loads(path.read_text(encoding="utf-8"))
        committed["video_task_id"] = "different-task"
        path.write_text(json.dumps(committed), encoding="utf-8")

    monkeypatch.setattr(task_store, "_atomic_json", corrupt_after_replace)

    with pytest.raises(RuntimeError, match="写入后校验"):
        store.update(run.run_dir, video_task_id="task-expected")
