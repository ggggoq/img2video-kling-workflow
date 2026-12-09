from __future__ import annotations

import json
from pathlib import Path

import pytest

from kling_workflow.feishu_client import FeishuUnknownOutcome
from kling_workflow.feishu_sync import (
    FeishuSyncConflict,
    SyncStateStore,
    build_sync_plan,
    load_config,
    sync_tasks,
)


CONFIG_PATH = Path(__file__).parents[1] / "04系统配置" / "飞书工作流配置模板.json"


def _config() -> dict:
    config = load_config(CONFIG_PATH)
    config.update({"app_token": "app-token", "table_id": "table-id", "view_id": "view-id"})
    return config


def _task(task_id: str = "YF96461930-03") -> dict:
    return {
        "task_id": task_id,
        "sku": "YF96461930",
        "reference_group": "03",
        "scene_image": "模特图.jpg",
        "flatlay_front": "正面.jpg",
        "flatlay_back": "背面.jpg",
        "fabric_detail": None,
        "action_video": "动作.mp4",
        "storyboard_image": "分镜.png",
        "action_duration_seconds": 15.0,
        "shooting_script": "动作脚本",
        "prompt": "分时码提示词",
        "prompt_sha256": "a" * 64,
        "material_sha256": "b" * 64,
        "analysis_status": "完成",
    }


def _record(task: dict, config: dict, *, record_id: str = "rec-1") -> dict:
    names = config["field_mapping"]
    return {"record_id": record_id, "fields": {names[key]: value for key, value in task.items()}}


def test_load_config_returns_public_ids_and_validated_field_mapping():
    config = _config()
    assert config["app_token"] == "app-token"
    assert config["table_id"] == "table-id"
    assert config["field_mapping"]["task_id"] == "任务编号"
    assert "app_secret" not in config


def test_build_sync_plan_creates_new_task_without_touching_human_fields():
    config = _config()
    plan = build_sync_plan([_task()], [], config)

    assert plan["status"] == "ready"
    assert plan["create"] == 1 and plan["update"] == 0 and plan["conflict"] == 0
    assert plan["records"][0]["status"] == "create"
    assert plan["records"][0]["fields"]["任务编号"] == "YF96461930-03"
    assert "AI图文生视频" not in plan["records"][0]["fields"].values()


def test_build_sync_plan_blocks_duplicate_remote_task_ids():
    task = _task()
    config = _config()
    plan = build_sync_plan([task], [_record(task, config, record_id="r1"), _record(task, config, record_id="r2")], config)

    assert plan["status"] == "conflict"
    assert plan["conflict"] == 1
    assert plan["records"][0]["status"] == "conflict"
    assert plan["records"][0]["reason"] == "duplicate_remote_task_id"


def test_build_sync_plan_detects_human_edit_to_managed_field_from_snapshot():
    task = _task()
    config = _config()
    remote = _record(task, config)
    remote["fields"]["提示词"] = "人工改过的提示词"
    snapshot = {"snapshots": {task["task_id"]: {"record_id": "rec-1", "fields": _record(task, config)["fields"]}}}

    plan = build_sync_plan([task], [remote], config, local_sync_state=snapshot)

    assert plan["status"] == "conflict"
    assert plan["records"][0]["reason"] == "managed_field_changed_since_sync"
    assert "提示词" in plan["records"][0]["changed_fields"]


def test_build_sync_plan_refuses_to_create_when_duplicate_task_ids_are_in_input():
    config = _config()
    plan = build_sync_plan([_task(), _task()], [], config)
    assert plan["status"] == "conflict"
    assert plan["create"] == 0
    assert plan["conflict"] == 2


class _UnknownCreateClient:
    def __init__(self) -> None:
        self.list_calls = 0
        self.create_calls = 0

    def list_records(self, app_token: str, table_id: str, view_id: str | None = None) -> list[dict]:
        self.list_calls += 1
        return []

    def create_record(self, app_token: str, table_id: str, fields: dict) -> dict:
        self.create_calls += 1
        raise FeishuUnknownOutcome("write outcome unknown")


def test_unknown_create_is_frozen_and_next_plan_does_not_resend(tmp_path):
    config = _config()
    task = _task()
    store = SyncStateStore(tmp_path / "feishu-sync-state.json")
    client = _UnknownCreateClient()
    plan = build_sync_plan([task], [], config, local_sync_state=store.load())

    result = sync_tasks(client, plan, store)
    next_plan = build_sync_plan([task], [], config, local_sync_state=store.load())

    assert result["status"] == "creation_unknown"
    assert client.create_calls == 1
    assert next_plan["status"] == "conflict"
    assert next_plan["records"][0]["reason"] == "creation_outcome_unknown"


def test_sync_rejects_plan_with_conflicts_before_any_remote_write(tmp_path):
    config = _config()
    task = _task()
    duplicate_records = [_record(task, config, record_id="r1"), _record(task, config, record_id="r2")]

    class Client:
        writes = 0

        def list_records(self, app_token: str, table_id: str, view_id: str | None = None) -> list[dict]:
            return duplicate_records

        def create_record(self, *args, **kwargs):
            self.writes += 1

    client = Client()
    plan = build_sync_plan([task], duplicate_records, config)
    with pytest.raises(FeishuSyncConflict):
        sync_tasks(client, plan, SyncStateStore(tmp_path / "state.json"))
    assert client.writes == 0
