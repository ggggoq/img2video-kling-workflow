from argparse import Namespace
from pathlib import Path
import importlib.util
import json

import pytest

from kling_workflow import cli
from kling_workflow.provider_config import (
    ProviderContractError,
    load_provider_config,
    require_generation_contract,
)
from kling_workflow.workflow import Workflow, WorkflowError


def settings(root: Path, **changes):
    data = {"provider": "aimaxhug", "model": "Seedance-2.0-pro",
            "resolution": "720p", "aspect_ratio": "9:16", "poll_interval_seconds": 10}
    data.update(changes)
    folder = root / "04系统配置"
    folder.mkdir(exist_ok=True)
    (folder / "视频接口.json").write_text(json.dumps(data), encoding="utf-8")


def test_provider_configuration_is_available():
    assert importlib.util.find_spec("kling_workflow.provider_config") is not None


def test_selected_seedance_20_pro_uses_720p(tmp_path):
    settings(
        tmp_path,
        model="Seedance-2.0-pro",
        resolution="720p",
    )

    config = load_provider_config(tmp_path)

    assert config.model == "Seedance-2.0-pro"
    assert config.resolution == "720p"
    assert type(cli._make_workflow(tmp_path)).__name__ == "SeedanceWorkflow"


def test_selected_provider_keeps_offline_workflow_and_never_falls_back(tmp_path):
    settings(tmp_path)
    workflow = cli._make_workflow(tmp_path)
    assert isinstance(workflow, Workflow)
    assert type(workflow).__name__ == "SeedanceWorkflow"
    assert workflow.poll_interval_seconds == 10


@pytest.mark.parametrize("change", [
    {"provider": "other"}, {"model": "kling-video-v4_0"},
    {"resolution": "1080p"}, {"aspect_ratio": "16:9"},
    {"poll_interval_seconds": 5}, {"api_key": "placeholder"},
])
def test_invalid_or_requirement_weakening_configuration_stops_locally(tmp_path, change):
    settings(tmp_path, **change)
    with pytest.raises(WorkflowError):
        cli._make_workflow(tmp_path)


def test_absent_config_keeps_offline_methods_but_never_selects_legacy_provider(tmp_path):
    assert type(cli._make_workflow(tmp_path)).__name__ == "SeedanceWorkflow"


@pytest.mark.parametrize("command", ["generate", "batch-generate", "check-connection"])
def test_deleted_config_cannot_reactivate_old_paid_client(tmp_path, monkeypatch, command):
    monkeypatch.setattr(cli, "_make_credential_store", lambda: pytest.fail("legacy credentials selected"))
    monkeypatch.setattr(cli, "_make_client", lambda *a: pytest.fail("legacy API selected"))
    args = Namespace(command=command, sku="KF1", prompt_sha="a" * 64, number=None,
                     confirm_paid_request=True)
    if command == "batch-generate":
        result = cli._dispatch(args, root=tmp_path)
        assert result["ready"] is False
        assert result["submitted"] == []
    else:
        with pytest.raises(WorkflowError):
            cli._dispatch(args, root=tmp_path)


def test_provider_status_reports_missing_video_contract_without_credentials(tmp_path, monkeypatch):
    settings(tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail("offline provider status must not read credentials or create a client")
    monkeypatch.setattr(cli, "_make_credential_store", forbidden)
    monkeypatch.setattr(cli, "_make_client", forbidden)
    result = cli._dispatch(Namespace(command="provider-status"), root=tmp_path)
    assert result["provider"] == "aimaxhug"
    assert result["video_create_endpoint"] == "https://apis.aimaxhug.cloud/v1/videos"
    assert result["video_query_endpoint_template"] == (
        "https://apis.aimaxhug.cloud/v1/videos/{model}/{task_id}"
    )
    assert result["ready_for_generation"] is False
    assert result["poll_interval_seconds"] == 10
    assert len(result["blockers"]) >= 4


def test_aimaxhug_status_opens_safe_submission_but_not_delivery(tmp_path):
    settings(tmp_path)

    result = cli._dispatch(Namespace(command="provider-status"), root=tmp_path)

    assert result["ready_for_batch_submission"] is True
    assert result["ready_for_delivery"] is False
    require_generation_contract()


def test_seedance_credential_commands_never_read_kling_store(tmp_path, monkeypatch):
    settings(tmp_path)
    from kling_workflow.seedance_credentials import SeedanceCredentialStore
    monkeypatch.setattr(SeedanceCredentialStore, "status", lambda self: {"api-key": "ABSENT"})
    monkeypatch.setattr(cli, "_make_credential_store", lambda: pytest.fail("legacy credentials selected"))
    assert cli._dispatch(Namespace(command="credential-status"), root=tmp_path) == {"api-key": "ABSENT"}


def test_connection_check_does_not_invent_endpoint_or_create_video(tmp_path, monkeypatch):
    settings(tmp_path)
    monkeypatch.setattr(cli, "_make_client", lambda *a: pytest.fail("legacy endpoint contacted"))
    with pytest.raises(Exception, match="只读|合同|文档"):
        cli._dispatch(Namespace(command="check-connection"), root=tmp_path)


def test_seedance_generate_without_waiting_task_stops_before_credentials_and_old_element_api(tmp_path, monkeypatch):
    settings(tmp_path)
    monkeypatch.setattr(cli, "_make_credential_store", lambda: pytest.fail("legacy credentials selected"))
    monkeypatch.setattr(cli, "_make_client", lambda *a: pytest.fail("legacy client selected"))
    args = Namespace(command="generate", sku="KF1", prompt_sha="a" * 64, confirm_paid_request=True)
    with pytest.raises(WorkflowError, match="等待确认"):
        cli._dispatch(args, root=tmp_path)


def test_old_tasks_cannot_be_queried_at_new_provider(tmp_path):
    settings(tmp_path)
    from kling_workflow.models import TaskStatus
    workflow = cli._make_workflow(tmp_path)
    run_dir = workflow.store.create_run("KF1").run_dir
    workflow.store.update(run_dir, status=TaskStatus.VIDEO_PROCESSING, video_task_id="legacy-task")
    (run_dir / "workflow.json").write_text(json.dumps({"sku": "KF1", "stage": "video_processing"}), encoding="utf-8")
    with pytest.raises(WorkflowError, match="供应商|旧任务"):
        workflow.resume("KF1")


def test_aimaxhug_rejects_legacy_external_task_registration(tmp_path, monkeypatch):
    settings(tmp_path)
    monkeypatch.setattr(
        cli,
        "_make_workflow",
        lambda *_args, **_kwargs: pytest.fail("external task workflow must not be reached"),
    )
    args = Namespace(
        command="register-external-task",
        sku="KF1",
        version="v001",
        prompt_sha="a" * 64,
        task_id="task_external",
        external_task_id="external_1",
        provider="api",
        confirm_paid_request=True,
    )

    with pytest.raises(ProviderContractError, match="外部任务|Seedance"):
        cli._dispatch(args, root=tmp_path)


@pytest.mark.parametrize("command", ["generate", "batch-generate"])
def test_generation_dispatch_uses_seedance_even_after_contract_is_verified(tmp_path, monkeypatch, command):
    from types import SimpleNamespace
    settings(tmp_path, model="Seedance-2.5")
    monkeypatch.setattr(cli, "require_generation_contract", lambda: None)
    monkeypatch.setattr(cli, "_make_credential_store", lambda: pytest.fail("legacy credential factory reached"))
    monkeypatch.setattr(cli, "_make_client", lambda *a: pytest.fail("legacy client factory reached"))
    calls = []
    record = SimpleNamespace(
        run_dir=tmp_path / "v001",
        video_task_id="task_routing",
    )

    class Flow:
        def preflight_generate(self, *_args, **_kwargs):
            return {"ok": True}

        def generate(self, *args, **kwargs):
            calls.append((args, kwargs))
            return record

    def make_workflow(root, store=None, client=None, **kwargs):
        assert root == tmp_path and store is None and client is None
        assert kwargs["online"] is True
        return Flow()

    monkeypatch.setattr(cli, "_make_workflow", make_workflow)
    monkeypatch.setattr(cli, "_run_record_result", lambda run: {"ok": run is record})
    monkeypatch.setattr(cli, "_preflight_generation", lambda *args: {
        "ready": True, "candidates": [{"number": 1, "name": "1", "group_id": "group-0001",
            "version": "v001", "prompt_sha": "a" * 64, "run_dir": str(tmp_path / "v001")}],
    })
    result = cli._dispatch(Namespace(command=command, sku="KF1", prompt_sha="a" * 64,
                                    number=None, confirm_paid_request=True), root=tmp_path)
    assert result["ok"] is True
    assert len(calls) == 1
    assert calls[0][0] == ("KF1", "a" * 64)
    assert calls[0][1]["paid_confirmation"] is True
