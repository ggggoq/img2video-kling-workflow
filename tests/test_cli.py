from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import kling_workflow.cli as _cli_module
from kling_workflow.client import ConnectionResult, KlingError


_ORIGINAL_PROJECT_ROOT = _cli_module._project_root


def _legacy_process_project(tmp_path):
    # Subprocess exception tests must not inherit the real project's provider
    # selection or consult real credentials when their fake factory is bypassed.
    root = tmp_path / "legacy-project"
    (root / "src" / "kling_workflow").mkdir(parents=True)
    (root / "04系统配置").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "kling-image-to-video-workflow"\n', encoding="utf-8"
    )
    return root


class FakeRecord:
    def __init__(self, run_dir: Path, status: str = "等待用户确认") -> None:
        self.sku = "KF1"
        self.run_dir = run_dir
        self.status = status
        self.prompt_sha256 = "a" * 64
        self.element_task_id = None
        self.video_task_id = None


class FakeStore:
    def __init__(self, status=None):
        self.status_value = status or {"api-key": "PRESENT"}
        self.status_calls = 0
        self.set_calls = 0
        self.read_calls = 0

    def status(self):
        self.status_calls += 1
        return dict(self.status_value)

    def set_interactive(self):
        self.set_calls += 1

    def read(self):
        self.read_calls += 1
        return "fake-api-key"


class FakeClient:
    def __init__(self):
        self.connection_calls = 0
        self.post_calls = 0
        self.resume_queries = 0
        self.closed = False

    def check_connection(self):
        self.connection_calls += 1
        return ConnectionResult(
            request_id="POISON_REQUEST_ID",
            message="POISON_SERVER_MESSAGE https://signed.example",
            element_count=1,
        )

    def create_element(self, *_args, **_kwargs):
        self.post_calls += 1

    def create_video(self, *_args, **_kwargs):
        self.post_calls += 1

    def close(self):
        self.closed = True


class FakeWorkflow:
    def __init__(self, run_dir: Path):
        self.run_dir = run_dir
        self.calls: list[tuple[str, tuple, dict]] = []
        self.record = FakeRecord(run_dir)

    def prepare(self, sku, from_version=None):
        kwargs = {"from_version": from_version} if from_version else {}
        self.calls.append(("prepare", (sku,), kwargs))
        return self.run_dir

    def save_prompt(self, run_dir, analysis, shots):
        self.calls.append(("save_prompt", (run_dir, analysis, shots), {}))
        return self.record

    def preflight_generate(self, *_args, **_kwargs):
        return {"ok": True}

    def generate(
        self,
        sku,
        prompt_sha,
        paid_confirmation,
        *,
        version=None,
        submit_only=False,
        batch_group_id=None,
        predecessor_group_ids=(),
    ):
        kwargs = {"version": version} if version is not None else {}
        if submit_only:
            kwargs["submit_only"] = True
        if batch_group_id is not None:
            kwargs["batch_group_id"] = batch_group_id
        if predecessor_group_ids:
            kwargs["predecessor_group_ids"] = predecessor_group_ids
        self.calls.append(("generate", (sku, prompt_sha, paid_confirmation), kwargs))
        return self.record

    def resume(self, sku):
        self.calls.append(("resume", (sku,), {}))
        return self.record

    def resolve_creation_unknown(
        self, sku, version, *, confirmed_no_task_no_charge=False
    ):
        self.calls.append(
            (
                "resolve_creation_unknown",
                (sku, version),
                {"confirmed_no_task_no_charge": confirmed_no_task_no_charge},
            )
        )
        return self.record

    def approve(self, sku, version):
        self.calls.append(("approve", (sku, version), {}))
        return {"ok": True, "sku": sku, "version": version, "approval_decision": "审核通过"}

    def reject(self, sku, version, reason):
        self.calls.append(("reject", (sku, version, reason), {}))
        return {"ok": True, "sku": sku, "version": version, "status": "审核不通过已归档"}

    def register_external_task(self, **kwargs):
        self.calls.append(("register_external_task", (), kwargs))
        return self.record

    def complete_external_task(self, **kwargs):
        self.calls.append(("complete_external_task", (), kwargs))
        return self.record

    def resume_local_validation(self, sku, version, task_id=None):
        self.calls.append(("resume_local_validation", (sku, version), {"task_id": task_id}))
        return self.record


@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    import kling_workflow.cli as cli
    from kling_workflow.provider_config import ProviderConfig

    # These tests exercise the legacy CLI contract explicitly, not whatever
    # provider the user's working project currently selects.
    monkeypatch.setattr(cli, "load_provider_config", lambda root: ProviderConfig(provider="kling"))

    root = tmp_path / "project with spaces"
    run_dir = root / "03生成结果" / "KF1" / "20261023-093000"
    run_dir.mkdir(parents=True)
    store = FakeStore()
    client = FakeClient()
    workflow = FakeWorkflow(run_dir)
    built = {"stores": 0, "clients": 0, "workflows": 0, "offline_workflows": 0, "local_validation_workflows": 0}

    def make_store():
        built["stores"] += 1
        return store

    def make_client(_store):
        built["clients"] += 1
        return client

    def make_workflow(_root, _store=None, _client=None, *, online=False, local_validation=False, processing_log=None):
        built["workflows"] += 1
        if not online:
            built["offline_workflows"] += 1
        if local_validation:
            built["local_validation_workflows"] += 1
        return workflow

    monkeypatch.setattr(cli, "_project_root", lambda: root)
    monkeypatch.setattr(cli, "_make_credential_store", make_store)
    monkeypatch.setattr(cli, "_make_client", make_client)
    monkeypatch.setattr(cli, "_make_workflow", make_workflow)
    return cli, root, run_dir, store, client, workflow, built


def invoke(cli_env, args):
    cli, *_ = cli_env
    return cli.main(args)


def test_cli_success_writes_one_compact_utf8_json_line(cli_env, capsys):
    result = invoke(cli_env, ["prepare", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    assert captured.out.count("\n") == 1
    assert captured.out.endswith("\n")
    assert "\"run_dir\":" in captured.out
    assert captured.out.startswith('{"ok":true,"run_dir":')
    assert json.loads(captured.out) == {
        "ok": True,
        "run_dir": str(cli_env[2]),
    }


def test_classify_sku_command_returns_only_current_folder_roles_and_scene_media_type(cli_env, capsys):
    cli, root, *_rest = cli_env
    current = root / "01_素材库" / "KF1"
    current.mkdir(parents=True)
    (current / "KF1_正面.jpg").write_bytes(b"front")
    (current / "店铺场景.png").write_bytes(b"scene")
    (current / "动作.mp4").write_bytes(b"action")
    (current / "说明.txt").write_text("notes", encoding="utf-8")
    other = root / "01_素材库" / "KF2"
    other.mkdir()
    (other / "KF2_面料.jpg").write_bytes(b"other")

    result = cli.main(["classify-sku", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    classifications = payload["classifications"]
    assert classifications["garment_front"] == ["KF1_正面.jpg"]
    assert classifications["action_reference"] == ["动作.mp4"]
    assert classifications["scene_reference"] == [
        {"name": "店铺场景.png", "media_type": "image"}
    ]
    assert classifications["unrelated"] == ["说明.txt"]
    assert classifications["fabric_reference"] == []


def test_select_reference_groups_command_returns_all_numbered_children(cli_env, capsys):
    cli, root, *_rest = cli_env
    parent = root / "01_素材库" / "KF1"
    (parent / "KF1 10").mkdir(parents=True)
    (parent / "KF1 2").mkdir()
    (root / "01_素材库" / "KF2" / "KF2 1").mkdir(parents=True)

    result = cli.main(["select-reference-groups", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    assert payload["mode"] == "all"
    assert [item["number"] for item in payload["groups"]] == [2, 10]
    assert captured.err == ""


def test_select_reference_groups_command_missing_explicit_child_stops(cli_env, capsys):
    cli, root, *_rest = cli_env
    (root / "01_素材库" / "KF1" / "KF1 2").mkdir(parents=True)

    result = cli.main(["select-reference-groups", "--sku", "KF1", "--number", "9"])
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    assert payload["mode"] == "one"
    assert payload["groups"] == []
    assert payload["missing"] == "KF1 9"
    assert captured.err == ""


def test_group_order_uses_folder_number_even_when_import_ids_were_created_out_of_order(
    tmp_path,
):
    from kling_workflow.reference_groups import resolve_reference_group_order

    materials = tmp_path / "01_素材库" / "KF1"
    history = tmp_path / "04_历史版本" / "KF1"
    second = materials / "KF1 2"
    ninth = materials / "KF1 9"
    second.mkdir(parents=True)
    ninth.mkdir()
    history.mkdir(parents=True)
    for group_id, source in (("group-0001", ninth), ("group-0002", second)):
        (history / f"{group_id}.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "group_id": group_id,
                    "source_folder": str(source.resolve()),
                }
            ),
            encoding="utf-8",
        )

    result = resolve_reference_group_order(
        tmp_path / "01_素材库", tmp_path / "04_历史版本", "KF1"
    )

    assert result["conflicts"] == []
    assert [(item["number"], item["group_id"]) for item in result["group_order"]] == [
        (2, "group-0002"),
        (9, "group-0001"),
    ]


def test_batch_generate_submits_each_prepared_numbered_group_once(cli_env, capsys):
    cli, root, _run_dir, _store, _client, workflow, built = cli_env
    materials = root / "01_素材库" / "KF1"
    history = root / "04_历史版本" / "KF1"
    for number, group_id, version, sha in (
        (2, "group-0001", "v001", "1" * 64),
        (9, "group-0002", "v002", "2" * 64),
    ):
        source = materials / f"KF1 {number}"
        source.mkdir(parents=True)
        history.mkdir(parents=True, exist_ok=True)
        manifest = history / f"{group_id}.json"
        manifest.write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "group_id": group_id,
                    "source_folder": str(source.resolve()),
                    "video_versions": [{"version": version, "group_id": group_id}],
                }
            ),
            encoding="utf-8",
        )
        sidecar = history / ".workflow" / version
        sidecar.mkdir(parents=True)
        (history / f"{version}.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "run_dir": str(sidecar.resolve()),
                    "status": "等待用户确认",
                    "prompt_sha256": sha,
                }
            ),
            encoding="utf-8",
        )
        (sidecar / "workflow.json").write_text(
            json.dumps(
                {
                    "sku": "KF1",
                    "reference_group_id": group_id,
                    "prompt_sha256": sha,
                }
            ),
            encoding="utf-8",
        )

    result = cli.main(["batch-generate", "--sku", "KF1", "--confirm-paid-request"])
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    assert payload["mode"] == "batch"
    assert [item["number"] for item in payload["submitted"]] == [2, 9]
    assert [call[2]["version"] for call in workflow.calls if call[0] == "generate"] == ["v001", "v002"]
    assert built["clients"] == 1


def test_batch_generate_missing_explicit_group_stops_before_credentials(cli_env, capsys):
    cli, root, _run_dir, _store, _client, workflow, built = cli_env
    (root / "01_素材库" / "KF1" / "KF1 2").mkdir(parents=True)

    result = cli.main(
        ["batch-generate", "--sku", "KF1", "--number", "9", "--confirm-paid-request"]
    )
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    assert payload["missing"] == "KF1 9"
    assert payload["submitted"] == []
    assert built["clients"] == 0
    assert not [call for call in workflow.calls if call[0] == "generate"]


def test_batch_generate_stops_after_unknown_and_reports_prior_task_ids(
    cli_env, capsys, monkeypatch
):
    from kling_workflow.models import TaskStatus
    from kling_workflow.provider_config import ProviderConfig
    from kling_workflow.workflow import WorkflowError

    cli, root, run_dir, _store, _client, workflow, _built = cli_env
    monkeypatch.setattr(cli, "load_provider_config", lambda _root: ProviderConfig())
    monkeypatch.setattr(cli, "require_generation_contract", lambda: None)
    candidates = [
        {
            "number": number,
            "name": f"KF1 {number}",
            "group_id": f"group-{number:04d}",
            "version": f"v00{number}",
            "prompt_sha": str(number) * 64,
            "run_dir": str(run_dir.parent / f"v00{number}"),
        }
        for number in (1, 2, 3)
    ]
    monkeypatch.setattr(
        cli,
        "_preflight_generation",
        lambda *_args: {"ready": True, "legacy": False, "candidates": candidates},
    )
    calls = []

    def generate(
        sku,
        prompt_sha,
        paid_confirmation,
        *,
        version=None,
        submit_only=False,
        batch_group_id=None,
        predecessor_group_ids=(),
    ):
        calls.append((version, submit_only))
        if submit_only is not True:
            raise AssertionError("batch must use submit-only mode")
        assert batch_group_id == f"group-{int(version[-1]):04d}"
        assert predecessor_group_ids == tuple(
            f"group-{number:04d}" for number in range(1, int(version[-1]))
        )
        if version == "v002":
            raise WorkflowError("synthetic creation unknown")
        record = FakeRecord(Path(candidates[int(version[-1]) - 1]["run_dir"]), TaskStatus.VIDEO_PROCESSING)
        record.video_task_id = f"task-{version}"
        return record

    monkeypatch.setattr(workflow, "generate", generate)

    result = cli.main(["batch-generate", "--sku", "KF1", "--confirm-paid-request"])
    captured = capsys.readouterr()

    assert result == 2
    payload = json.loads(captured.out)
    assert [(item["version"], item["task_id"]) for item in payload["submitted"]] == [
        ("v001", "task-v001")
    ]
    assert payload["stopped_at"] == {
        "number": 2,
        "name": "KF1 2",
        "group_id": "group-0002",
        "version": "v002",
    }
    assert calls == [("v001", True), ("v002", True)]
    assert "后续参考组未提交" in captured.err


def test_batch_generate_never_advances_without_persisted_task_id(
    cli_env, capsys, monkeypatch
):
    from kling_workflow.models import TaskStatus
    from kling_workflow.provider_config import ProviderConfig

    cli, _root, run_dir, _store, _client, workflow, _built = cli_env
    monkeypatch.setattr(cli, "load_provider_config", lambda _root: ProviderConfig())
    monkeypatch.setattr(cli, "require_generation_contract", lambda: None)
    candidates = [
        {
            "number": number,
            "name": f"KF1 {number}",
            "group_id": f"group-{number:04d}",
            "version": f"v00{number}",
            "prompt_sha": str(number) * 64,
            "run_dir": str(run_dir.parent / f"v00{number}"),
        }
        for number in (1, 2)
    ]
    monkeypatch.setattr(
        cli,
        "_preflight_generation",
        lambda *_args: {"ready": True, "legacy": False, "candidates": candidates},
    )
    calls = []

    def generate(
        _sku,
        _prompt_sha,
        paid_confirmation,
        *,
        version=None,
        submit_only=False,
        batch_group_id=None,
        predecessor_group_ids=(),
    ):
        assert paid_confirmation is True
        assert batch_group_id == f"group-{int(version[-1]):04d}"
        assert predecessor_group_ids == tuple(
            f"group-{number:04d}" for number in range(1, int(version[-1]))
        )
        calls.append(version)
        record = FakeRecord(Path(candidates[int(version[-1]) - 1]["run_dir"]), TaskStatus.VIDEO_PROCESSING)
        record.video_task_id = None
        return record

    monkeypatch.setattr(workflow, "generate", generate)

    result = cli.main(["batch-generate", "--sku", "KF1", "--confirm-paid-request"])
    captured = capsys.readouterr()

    assert result == 2
    assert json.loads(captured.out)["submitted"] == []
    assert calls == ["v001"]
    assert "后续参考组未提交" in captured.err


def test_aimax_batch_deep_preflights_every_group_before_first_generate(
    cli_env, capsys, monkeypatch
):
    from kling_workflow.provider_config import ProviderConfig
    from kling_workflow.workflow import WorkflowError

    cli, _root, run_dir, _store, _client, workflow, _built = cli_env
    monkeypatch.setattr(cli, "load_provider_config", lambda _root: ProviderConfig())
    monkeypatch.setattr(cli, "require_generation_contract", lambda: None)
    candidates = [
        {
            "number": number,
            "name": f"KF1 {number}",
            "group_id": f"group-000{number}",
            "version": f"v00{number}",
            "prompt_sha": str(number) * 64,
            "run_dir": str(run_dir.parent / f"v00{number}"),
        }
        for number in (1, 2)
    ]
    monkeypatch.setattr(
        cli,
        "_preflight_generation",
        lambda *_args: {
            "ready": True,
            "legacy": False,
            "candidates": candidates,
            "group_order": [
                {"number": item["number"], "group_id": item["group_id"]}
                for item in candidates
            ],
        },
    )
    checked = []

    def preflight_generate(
        _sku, _prompt_sha, *, version=None, predecessor_group_ids=(), **_kwargs
    ):
        checked.append((version, predecessor_group_ids))
        if version == "v002":
            raise WorkflowError("synthetic deep preflight failure")

    monkeypatch.setattr(workflow, "preflight_generate", preflight_generate, raising=False)
    monkeypatch.setattr(
        workflow,
        "generate",
        lambda *_args, **_kwargs: pytest.fail("no group may generate before all preflights pass"),
    )

    result = cli.main(["batch-generate", "--sku", "KF1", "--confirm-paid-request"])
    captured = capsys.readouterr()

    assert result == 0
    payload = json.loads(captured.out)
    assert payload["ready"] is False
    assert payload["submitted"] == []
    assert payload["preflight_failed_at"]["version"] == "v002"
    assert checked == [
        ("v001", ()),
        ("v002", ("group-0001",)),
    ]


def test_each_cli_invocation_writes_started_and_finished_processing_log(cli_env, capsys):
    result = invoke(cli_env, ["prepare", "--sku", "KF1"])
    capsys.readouterr()

    assert result == 0
    log_files = list((cli_env[1] / "06_处理日志").glob("*.jsonl"))
    assert len(log_files) == 1
    entries = [json.loads(line) for line in log_files[0].read_text(encoding="utf-8").splitlines()]
    assert entries[0]["command"] == "prepare"
    assert entries[0]["sku"] == "KF1"
    assert entries[0]["network_mode"] == "offline"
    assert entries[0]["paid_authorization_present"] is False
    assert entries[0]["paid_creation_status"] == "not_applicable"
    assert entries[0]["started_at_utc"].endswith("Z")
    assert entries[1]["event"] == "finished"
    assert entries[1]["status"] == "success"
    assert entries[1]["exit_code"] == 0
    assert entries[1]["paid_creation_status"] == "not_applicable"
    assert entries[1]["finished_at_utc"].endswith("Z")


def test_paid_gate_refusal_is_logged_without_prompt_sha_or_secrets(cli_env, capsys):
    poison_sha = "b" * 64
    result = invoke(
        cli_env,
        ["generate", "--sku", "KF1", "--prompt-sha", poison_sha],
    )
    capsys.readouterr()

    assert result == 2
    log_files = list((cli_env[1] / "06_处理日志").glob("*.jsonl"))
    assert len(log_files) == 1
    log_text = log_files[0].read_text(encoding="utf-8")
    entries = [json.loads(line) for line in log_text.splitlines()]
    assert entries[0]["paid_authorization_present"] is False
    assert entries[0]["paid_creation_status"] == "not_observed"
    assert entries[-1]["status"] == "refused"
    assert entries[-1]["exit_code"] == 2
    assert entries[-1]["paid_creation_status"] == "not_observed"
    assert poison_sha not in log_text
    assert "prompt-sha" not in log_text


def test_unknown_command_is_redacted_in_processing_log(cli_env, capsys):
    secret_like_command = "private-secret-command"
    result = invoke(cli_env, [secret_like_command])
    capsys.readouterr()

    assert result == 2
    log_files = list((cli_env[1] / "06_处理日志").glob("*.jsonl"))
    assert len(log_files) == 1
    log_text = log_files[0].read_text(encoding="utf-8")
    assert secret_like_command not in log_text
    assert json.loads(log_text.splitlines()[0])["command"] == "unknown"


def test_unsafe_processing_log_directory_blocks_workflow_before_dispatch(cli_env, capsys):
    log_path = cli_env[1] / "06_处理日志"
    log_path.write_text("not a directory", encoding="utf-8")

    result = invoke(cli_env, ["prepare", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.err == "无法安全写入处理日志，操作未执行\n"
    assert cli_env[5].calls == []


def test_repeated_invocations_create_distinct_processing_logs_without_overwrite(cli_env, capsys):
    assert invoke(cli_env, ["prepare", "--sku", "KF1"]) == 0
    capsys.readouterr()
    assert invoke(cli_env, ["prepare", "--sku", "KF1"]) == 0
    capsys.readouterr()

    log_files = list((cli_env[1] / "06_处理日志").glob("*.jsonl"))
    assert len(log_files) == 2
    assert len({path.name for path in log_files}) == 2
    assert all(len(path.read_text(encoding="utf-8").splitlines()) == 2 for path in log_files)


def test_finish_log_failure_reports_possible_execution_and_forbids_retry(
    cli_env, monkeypatch, capsys
):
    cli = cli_env[0]

    class FinishFails:
        def finish(self, **_kwargs):
            raise cli.ProcessingLogError("simulated finish failure")

    monkeypatch.setattr(cli, "_start_processing_log", lambda *_args, **_kwargs: FinishFails())

    result = invoke(cli_env, ["prepare", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.err == "处理可能已经执行，但结束日志写入失败；请核对本地任务记录，禁止自动重试\n"
    assert cli_env[5].calls == [("prepare", ("KF1",), {})]


def test_prepare_cli_accepts_explicit_modification_source_version(cli_env, capsys):
    result = invoke(cli_env, ["prepare", "--sku", "KF1", "--from", "v001"])
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {"ok": True, "run_dir": str(cli_env[2])}
    assert cli_env[5].calls == [("prepare", ("KF1",), {"from_version": "v001"})]


def test_suggest_names_cli_is_local_and_returns_copyable_per_file_lines(cli_env, tmp_path, capsys):
    cli, root, _run_dir, store, client, _workflow, built = cli_env
    source = tmp_path / "YF95452332"
    source.mkdir()
    (source / "YF95452332_主参考图_01.png").write_bytes(b"main")
    (source / "YF95452332_动作参考_01.png").write_bytes(b"static ref")
    roles = {
        "YF95452332_主参考图_01.png": "主参考图",
        "YF95452332_动作参考_01.png": "场景参考",
    }

    result = cli.main(
        ["suggest-names", "--source", str(source), "--roles-json", json.dumps(roles, ensure_ascii=False)]
    )
    captured = capsys.readouterr()

    assert result == 0
    value = json.loads(captured.out)
    assert value["sku"] == "YF95452332"
    assert value["total"] == 2
    assert value["identified"] == 2
    assert value["pending"] == 0
    assert value["copyable_names"] == [
        "YF95452332_主参考图_01.png -> YF95452332_主参考图_01.png",
        "YF95452332_动作参考_01.png -> YF95452332_场景参考_01.png",
    ]
    assert built["stores"] == 0 and built["clients"] == 0 and store.read_calls == 0


def test_import_and_prepare_cli_passes_role_assignments_without_creating_client(cli_env, monkeypatch, tmp_path, capsys):
    cli, _root, _run_dir, store, client, _workflow, built = cli_env
    source = tmp_path / "source"
    source.mkdir()
    roles = {"front.jpg": "主参考图", "motion.mp4": "动作参考视频"}
    observed = {}

    def fake_import(source_folder, sku, workflow, *, role_assignments=None):
        observed.update(
            source=source_folder,
            sku=sku,
            workflow=workflow,
            role_assignments=role_assignments,
        )
        return {"ok": True, "sku": sku, "version": "v001"}

    monkeypatch.setattr(cli, "import_and_prepare", fake_import)
    result = cli.main(
        [
            "import-and-prepare",
            "--source", str(source),
            "--sku", "YF95452332",
            "--roles-json", json.dumps(roles, ensure_ascii=False),
        ]
    )
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {"ok": True, "sku": "YF95452332", "version": "v001"}
    assert observed["source"] == source
    assert observed["sku"] == "YF95452332"
    assert observed["role_assignments"] == roles
    assert built["stores"] == 0 and built["clients"] == 0 and store.read_calls == 0


def test_external_task_cli_requires_current_confirmation_and_uses_offline_workflow(cli_env, capsys):
    result = invoke(
        cli_env,
        [
            "register-external-task", "--sku", "KF1", "--version", "v001",
            "--prompt-sha", "a" * 64, "--task-id", "mcp-task-1",
            "--external-task-id", "mcp-external-1", "--provider", "mcp",
            "--confirm-paid-request",
        ],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {
        "ok": True, "run_dir": str(cli_env[2]), "status": "等待用户确认"
    }
    assert cli_env[5].calls == [
        (
            "register_external_task", (), {
                "sku": "KF1", "version": "v001", "prompt_sha256": "a" * 64,
                "task_id": "mcp-task-1", "external_task_id": "mcp-external-1",
                "provider": "mcp", "paid_confirmation": True,
            }
        )
    ]
    assert cli_env[6]["offline_workflows"] == 1
    assert cli_env[6]["local_validation_workflows"] == 0
    assert cli_env[6]["stores"] == cli_env[6]["clients"] == 0


def test_resume_local_validation_cli_targets_explicit_version_and_optional_task_id(cli_env, capsys):
    result = invoke(
        cli_env,
        [
            "resume-local-validation", "--sku", "KF1", "--version", "v001",
            "--task-id", "mcp-task-1",
        ],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out)["ok"] is True
    assert cli_env[5].calls == [
        ("resume_local_validation", ("KF1", "v001"), {"task_id": "mcp-task-1"})
    ]
    assert cli_env[6]["offline_workflows"] == 1
    assert cli_env[6]["local_validation_workflows"] == 1
    assert cli_env[6]["stores"] == cli_env[6]["clients"] == 0


def test_external_result_cli_uses_local_path_without_credentials_or_client(cli_env, tmp_path, capsys):
    video = tmp_path / "result.mp4"
    video.write_bytes(b"offline fixture")
    result = invoke(
        cli_env,
        [
            "complete-external-task", "--sku", "KF1", "--version", "v001",
            "--task-id", "mcp-task-1", "--video-path", str(video),
        ],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out)["ok"] is True
    assert cli_env[5].calls == [
        (
            "complete_external_task", (), {
                "sku": "KF1", "version": "v001", "task_id": "mcp-task-1",
                "video_path": video,
            }
        )
    ]
    assert cli_env[6]["offline_workflows"] == 1
    assert cli_env[6]["local_validation_workflows"] == 1
    assert cli_env[6]["stores"] == cli_env[6]["clients"] == 0


def test_external_registration_cli_has_no_self_asserted_watermark_flag(cli_env, capsys):
    result = invoke(
        cli_env,
        [
            "register-external-task", "--sku", "KF1", "--version", "v001",
            "--prompt-sha", "a" * 64, "--task-id", "mcp-task-1",
            "--external-task-id", "mcp-external-1", "--provider", "mcp",
            "--watermark-enabled", "false", "--confirm-paid-request",
        ],
    )
    captured = capsys.readouterr()
    assert result == 2
    assert not any(call[0] == "register_external_task" for call in cli_env[5].calls)


def test_unknown_command_has_one_safe_chinese_error_without_traceback(cli_env, capsys):
    result = invoke(cli_env, ["run", "--secret-key", "DO_NOT_ECHO"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err.count("\n") == 1
    assert "Traceback" not in captured.err
    assert "DO_NOT_ECHO" not in captured.err
    assert "C:\\" not in captured.err
    assert re.search(r"[\u4e00-\u9fff]", captured.err)


def test_paid_confirmation_gate_runs_before_store_client_or_workflow(cli_env, capsys):
    result = invoke(cli_env, ["generate", "--sku", "KF1", "--prompt-sha", "a" * 64])
    captured = capsys.readouterr()

    assert result == 2
    assert "--confirm-paid-request" in captured.err
    assert cli_env[6] == {"stores": 0, "clients": 0, "workflows": 0, "offline_workflows": 0, "local_validation_workflows": 0}


@pytest.mark.parametrize("bad_sha", ["a" * 63, "g" * 64, "A" * 65, "a" * 63 + "!"])
def test_generate_rejects_non_64_hex_prompt_sha_before_dependencies(cli_env, capsys, bad_sha):
    result = invoke(
        cli_env,
        ["generate", "--sku", "KF1", "--prompt-sha", bad_sha, "--confirm-paid-request"],
    )
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err.count("\n") == 1
    assert cli_env[6] == {"stores": 0, "clients": 0, "workflows": 0, "offline_workflows": 0, "local_validation_workflows": 0}


def test_generate_requires_paid_confirmation_and_calls_workflow_only_after_gate(cli_env, capsys):
    result = invoke(
        cli_env,
        ["generate", "--sku", "KF1", "--prompt-sha", "a" * 64, "--confirm-paid-request"],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "ok": True,
        "run_dir": str(cli_env[2]),
        "status": "等待用户确认",
    }
    assert cli_env[5].calls == [("generate", ("KF1", "a" * 64, True), {})]
    assert cli_env[6]["stores"] == 1
    assert cli_env[6]["clients"] == 1
    assert cli_env[6]["workflows"] == 1


def test_credential_status_has_exactly_one_redacted_api_key_value(cli_env, capsys):
    cli, root, run_dir, store, client, workflow, _built = cli_env
    store.status_value = {"api-key": "PRESENT"}

    result = cli.main(["credential-status"])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.out == '{"api-key":"PRESENT"}\n'
    assert "fake-ak" not in captured.out + captured.err
    assert "fake-sk" not in captured.out + captured.err
    assert store.status_calls == 1
    assert client.connection_calls == 0


def test_credential_set_uses_only_interactive_hidden_input_and_no_client(cli_env, capsys):
    result = invoke(cli_env, ["credential-set"])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.out == '{"ok":true,"message":"凭据设置完成"}\n'
    assert captured.err == ""
    assert cli_env[3].set_calls == 1
    assert cli_env[4].connection_calls == 0


def test_credential_set_rejects_plaintext_arguments_before_constructing_store(cli_env, capsys):
    cli_env[3].set_calls = 0
    cli_env[6]["stores"] = 0

    result = invoke(cli_env, ["credential-set", "fake-ak", "fake-sk"])
    captured = capsys.readouterr()

    assert result == 2
    assert "fake-ak" not in captured.err
    assert "fake-sk" not in captured.err
    assert cli_env[3].set_calls == 0
    assert cli_env[6]["stores"] == 0


def test_check_connection_calls_only_read_only_connection_method(cli_env, capsys):
    result = invoke(cli_env, ["check-connection"])
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {
        "connected": True,
        "element_count": 1,
        "ok": True,
    }
    assert "POISON_REQUEST_ID" not in captured.out + captured.err
    assert "POISON_SERVER_MESSAGE" not in captured.out + captured.err
    assert "signed.example" not in captured.out + captured.err
    assert cli_env[4].connection_calls == 1
    assert cli_env[4].post_calls == 0
    assert cli_env[3].read_calls == 0


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("credential", "无法读取可灵凭据，请重新设置凭据"),
        ("auth", "可灵鉴权失败，请检查凭据和接口权限"),
        ("endpoint", "可灵北京接口不支持当前连接检查路径"),
        ("network", "无法连接可灵北京 API，请检查网络后重试"),
        ("invalid_response", "可灵连接检查返回的数据结构无效"),
        ("api_rejected", "可灵接口拒绝了连接检查请求"),
        ("http", "可灵连接检查收到异常 HTTP 响应"),
    ],
)
def test_check_connection_reports_static_safe_failure_category(
    cli_env, capsys, kind, expected
):
    client = cli_env[4]

    def fail():
        client.connection_calls += 1
        raise KlingError("POISON_SECRET https://signed.example", kind=kind)

    client.check_connection = fail

    result = invoke(cli_env, ["check-connection"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err == expected + "\n"
    assert "POISON_SECRET" not in captured.err
    assert "signed.example" not in captured.err
    assert client.connection_calls == 1
    assert client.post_calls == 0
    assert client.closed is True


def test_check_connection_unknown_client_failure_stays_generic(cli_env, capsys):
    client = cli_env[4]

    def fail():
        raise KlingError("POISON_SECRET", kind="unexpected")

    client.check_connection = fail

    result = invoke(cli_env, ["check-connection"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err == "命令执行失败，请检查本地任务状态和输入文件\n"
    assert "POISON_SECRET" not in captured.err
    assert client.post_calls == 0
    assert client.closed is True


def test_check_connection_preserves_classified_failure_when_close_also_fails(
    cli_env, capsys
):
    client = cli_env[4]

    def fail_check():
        raise KlingError("POISON_PRIMARY", kind="network")

    def fail_close():
        raise RuntimeError("POISON_CLOSE")

    client.check_connection = fail_check
    client.close = fail_close

    result = invoke(cli_env, ["check-connection"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err == "无法连接可灵北京 API，请检查网络后重试\n"
    assert "POISON_PRIMARY" not in captured.err
    assert "POISON_CLOSE" not in captured.err
    assert client.post_calls == 0


def test_resume_dispatches_to_read_only_workflow_entry(cli_env, capsys):
    result = invoke(cli_env, ["resume", "--sku", "KF1"])
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {
        "ok": True,
        "run_dir": str(cli_env[2]),
        "status": "等待用户确认",
    }
    assert cli_env[5].calls == [("resume", ("KF1",), {})]


def test_resolve_creation_unknown_dispatches_offline_with_exact_confirmation(
    cli_env, capsys, monkeypatch
):
    from kling_workflow.provider_config import ProviderConfig

    cli, _root, _run_dir, _store, _client, workflow, built = cli_env
    monkeypatch.setattr(
        cli,
        "load_provider_config",
        lambda _root: ProviderConfig(
            provider="aimaxhug",
            model="Seedance-2.0-pro",
            resolution="720p",
            aspect_ratio="9:16",
        ),
    )

    result = cli.main(
        [
            "resolve-creation-unknown",
            "--sku",
            "KF1",
            "--version",
            "v006",
            "--confirm-no-task-no-charge",
        ]
    )
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    assert json.loads(captured.out)["ok"] is True
    assert workflow.calls == [
        (
            "resolve_creation_unknown",
            ("KF1", "v006"),
            {"confirmed_no_task_no_charge": True},
        )
    ]
    assert built["clients"] == 0
    assert built["stores"] == 0
    assert built["offline_workflows"] == 1


def test_resolve_creation_unknown_cli_refuses_missing_confirmation(
    cli_env, capsys, monkeypatch
):
    from kling_workflow.provider_config import ProviderConfig

    cli, _root, _run_dir, _store, _client, workflow, _built = cli_env
    monkeypatch.setattr(
        cli,
        "load_provider_config",
        lambda _root: ProviderConfig(
            provider="aimaxhug",
            model="Seedance-2.0-pro",
            resolution="720p",
            aspect_ratio="9:16",
        ),
    )

    result = cli.main(
        ["resolve-creation-unknown", "--sku", "KF1", "--version", "v006"]
    )
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert "命令参数无效" in captured.err
    assert workflow.calls == []


def test_approval_cli_requires_explicit_sku_and_version_and_calls_local_approval(cli_env, capsys):
    result = invoke(cli_env, ["approve", "--sku", "KF1", "--version", "v003"])
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {
        "ok": True,
        "sku": "KF1",
        "version": "v003",
        "approval_decision": "审核通过",
    }
    assert cli_env[5].calls == [("approve", ("KF1", "v003"), {})]
    assert cli_env[4].post_calls == 0


def test_rejection_archive_cli_requires_reason_and_calls_local_workflow(cli_env, capsys):
    result = invoke(
        cli_env,
        ["reject", "--sku", "KF1", "--version", "v003", "--reason", "动作与参考不符"],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert json.loads(captured.out) == {
        "ok": True,
        "sku": "KF1",
        "version": "v003",
        "status": "审核不通过已归档",
    }
    assert cli_env[5].calls == [("reject", ("KF1", "v003", "动作与参考不符"), {})]
    assert cli_env[4].post_calls == 0


def test_save_prompt_reads_only_bounded_json_files_inside_run(cli_env, capsys):
    _cli, _root, run_dir, _store, _client, workflow, _built = cli_env
    analysis_path = run_dir / "analysis.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text('{"动作顺序":"正面展示后转向侧面"}', encoding="utf-8")
    shots_path.write_text(
        '[{"index":1,"duration":2,"prompt":"模特正面展示"}]', encoding="utf-8"
    )

    result = invoke(
        cli_env,
        ["save-prompt", "--run", str(run_dir), "--analysis", str(analysis_path), "--shots", str(shots_path)],
    )
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    assert workflow.calls[0][0] == "save_prompt"
    assert workflow.calls[0][1][1] == {"动作顺序": "正面展示后转向侧面"}
    shot = workflow.calls[0][1][2][0]
    assert (shot.index, shot.duration, shot.prompt) == (1, 2, "模特正面展示")


def test_save_prompt_json_accepts_finite_fractional_shot_duration(cli_env):
    _cli, _root, run_dir, _store, _client, _workflow, _built = cli_env
    analysis_path = run_dir / "analysis.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text('{"动作":"原速站立"}', encoding="utf-8")
    shots_path.write_text(
        '[{"index":1,"duration":4.5,"prompt":"原速展示"}]', encoding="utf-8"
    )

    _analysis, shots = _cli_module._load_prompt_inputs(
        _root, run_dir, analysis_path, shots_path
    )

    assert [(shot.index, shot.duration) for shot in shots] == [(1, 4.5)]


def test_legacy_run_remains_saveable_after_init_creates_empty_materials_root(tmp_path):
    root = tmp_path / "project"
    (root / "01_素材库").mkdir(parents=True)
    run_dir = root / "03生成结果" / "KF1" / "20261023-093000"
    run_dir.mkdir(parents=True)
    analysis_path = run_dir / "analysis.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text('{"动作":"正面转向侧面"}', encoding="utf-8")
    shots_path.write_text('[{"index":1,"duration":2,"prompt":"展示背面"}]', encoding="utf-8")

    analysis, shots = _cli_module._load_prompt_inputs(
        root, run_dir, analysis_path, shots_path
    )

    assert analysis == {"动作": "正面转向侧面"}
    assert [(shot.index, shot.duration, shot.prompt) for shot in shots] == [
        (1, 2, "展示背面")
    ]


@pytest.mark.parametrize(
    "contents",
    [
        ("{}", '[{"index":1,"duration":2,"prompt":"ok","extra":1}]'),
        ('{"动作":"ok","动作":"dup"}', '[{"index":1,"duration":2,"prompt":"ok"}]'),
        ('{"动作":"ok"}', '[{"index":true,"duration":2,"prompt":"ok"}]'),
        ('{"动作":"ok"}', '[{"index":1,"duration":0,"prompt":"ok"}]'),
        ('{"动作":"ok"}', '[]'),
    ],
    ids=["unknown-shot-field", "duplicate-json-key", "boolean-index", "zero-duration", "empty-shots"],
)
def test_save_prompt_rejects_malformed_json_shapes_without_workflow_call(cli_env, capsys, contents):
    _cli, _root, run_dir, _store, _client, workflow, _built = cli_env
    analysis_path = run_dir / "analysis.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text(contents[0], encoding="utf-8")
    shots_path.write_text(contents[1], encoding="utf-8")

    result = invoke(
        cli_env,
        ["save-prompt", "--run", str(run_dir), "--analysis", str(analysis_path), "--shots", str(shots_path)],
    )
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err.count("\n") == 1
    assert workflow.calls == []


def test_save_prompt_rejects_file_outside_run_and_size_limit(cli_env, tmp_path, capsys):
    _cli, _root, run_dir, _store, _client, workflow, _built = cli_env
    analysis_path = run_dir.parent / "outside.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text('{"动作":"ok"}', encoding="utf-8")
    shots_path.write_text('[{"index":1,"duration":2,"prompt":"ok"}]', encoding="utf-8")

    result = invoke(
        cli_env,
        ["save-prompt", "--run", str(run_dir), "--analysis", str(analysis_path), "--shots", str(shots_path)],
    )
    assert result == 2
    assert workflow.calls == []

    analysis_path = run_dir / "analysis.json"
    analysis_path.write_bytes(b" " * (1024 * 1024 + 1))
    result = invoke(
        cli_env,
        ["save-prompt", "--run", str(run_dir), "--analysis", str(analysis_path), "--shots", str(shots_path)],
    )
    captured = capsys.readouterr()
    assert result == 2
    assert "Traceback" not in captured.err
    assert workflow.calls == []


def test_init_creates_only_fixed_directories_without_replacing_existing(cli_env, capsys):
    cli, root, _run_dir, _store, _client, _workflow, _built = cli_env
    existing = root / "01_素材库"
    existing.mkdir()
    sentinel = existing / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")

    result = cli.main(["init"])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert sorted(path.name for path in root.iterdir() if path.is_dir()) == [
        "01_素材库", "02_待审核", "03_审核通过", "03生成结果", "04_历史版本", "04系统配置", "05_系统配置", "06_处理日志", "成片"
    ]


def test_init_refuses_existing_reparse_directory(cli_env, capsys):
    cli, root, _run_dir, _store, _client, _workflow, _built = cli_env
    source = root / "real"
    source.mkdir()
    link = root / "01_素材库"
    try:
        link.symlink_to(source, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symbolic links unavailable: {type(exc).__name__}")

    result = cli.main(["init"])
    captured = capsys.readouterr()

    assert result == 2
    assert link.is_symlink()
    assert captured.out == ""


def test_init_refuses_reparse_directory_without_creating_a_link(cli_env, monkeypatch, capsys):
    cli, root, _run_dir, _store, _client, _workflow, _built = cli_env
    marked = root / "01_素材库"
    marked.mkdir()
    original = cli._is_reparse
    target_identity = (marked.stat().st_dev, marked.stat().st_ino)

    def marked_reparse(metadata):
        if (metadata.st_dev, metadata.st_ino) == target_identity:
            return True
        return original(metadata)

    monkeypatch.setattr(cli, "_is_reparse", marked_reparse)
    result = cli.main(["init"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert marked.is_dir()


def test_production_client_uses_fixed_beijing_base_and_fresh_api_key_per_request(monkeypatch):
    import kling_workflow.cli as cli

    reads = []

    class Store:
        def read(self):
            reads.append(len(reads) + 1)
            return f"api-key-{len(reads)}"

    class BuiltClient:
        def __init__(self, base_url, *, api_key_provider):
            self.base_url = base_url
            self.api_key_provider = api_key_provider

    monkeypatch.setattr(cli, "KlingClient", BuiltClient)
    client = cli._make_client(Store())

    assert client.base_url == "https://api-beijing.klingai.com"
    assert client.api_key_provider() == "api-key-1"
    assert client.api_key_provider() == "api-key-2"
    assert reads == [1, 2]


def test_production_workflow_injects_real_validator_without_duplicate_report(monkeypatch, tmp_path):
    import kling_workflow.cli as cli

    built = {}
    validation_calls = []
    expected = object()

    class BuiltWorkflow:
        def __init__(self, _paths, **kwargs):
            built.update(kwargs)

    def fake_validate(path, *, expected_aspect_ratio=9 / 16, write_report=True):
        validation_calls.append((path, expected_aspect_ratio, write_report))
        return expected

    monkeypatch.setattr(cli, "Workflow", BuiltWorkflow)
    from kling_workflow import seedance_workflow
    monkeypatch.setattr(seedance_workflow, "SeedanceWorkflow", BuiltWorkflow)
    monkeypatch.setattr(cli, "validate_video", fake_validate)

    workflow = cli._make_workflow(tmp_path, object(), object(), online=True)
    candidate = tmp_path / "candidate.mp4"

    assert callable(built["validator"])
    assert built["validator"](candidate) is expected
    assert validation_calls == [(candidate, 9 / 16, False)]


def _make_marked_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "kling-image-to-video-workflow"\n', encoding="utf-8"
    )
    (root / "src" / "kling_workflow").mkdir(parents=True, exist_ok=True)
    (root / "04系统配置").mkdir(exist_ok=True)
    return root


def test_project_root_uses_valid_wrapper_root_before_cwd(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    wrapper_root = _make_marked_project(tmp_path / "wrapper project")
    cwd_root = _make_marked_project(tmp_path / "cwd project")
    monkeypatch.chdir(cwd_root)
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(wrapper_root))

    assert cli._project_root() == wrapper_root.resolve()


def test_project_root_invalid_wrapper_env_fails_closed_even_with_marked_cwd(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    cwd_root = _make_marked_project(tmp_path / "cwd project")
    monkeypatch.chdir(cwd_root)
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(tmp_path / "unmarked"))

    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_accepts_only_valid_source_layout_or_marked_cwd(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    source_root = _make_marked_project(tmp_path / "source project")
    fake_cli = source_root / "src" / "kling_workflow" / "cli.py"
    fake_cli.write_text("", encoding="utf-8")
    unmarked_cwd = tmp_path / "unmarked cwd"
    unmarked_cwd.mkdir()
    monkeypatch.chdir(unmarked_cwd)
    monkeypatch.delenv("KLING_WORKFLOW_PROJECT_ROOT", raising=False)
    monkeypatch.setattr(cli, "__file__", str(fake_cli))

    assert cli._project_root() == source_root.resolve()

    monkeypatch.setattr(cli, "__file__", str(tmp_path / "site-packages" / "kling_workflow" / "cli.py"))
    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_rejects_unc_candidate(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    cwd_root = _make_marked_project(tmp_path / "cwd project")
    monkeypatch.chdir(cwd_root)
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", r"\\server\share\project")

    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_rejects_reparse_candidate_when_link_creation_is_available(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    target = _make_marked_project(tmp_path / "real target")
    link = tmp_path / "linked project"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symbolic links unavailable: {type(exc).__name__}")
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(link))
    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_rejects_synthetic_reparse_root_without_link_privilege(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    root = _make_marked_project(tmp_path / "marked root")
    identity = (root.stat().st_dev, root.stat().st_ino)
    original = cli._is_reparse

    def marked_reparse(metadata):
        if (metadata.st_dev, metadata.st_ino) == identity:
            return True
        return original(metadata)

    monkeypatch.setattr(cli, "_is_reparse", marked_reparse)
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(root))

    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_rejects_non_normalized_parent_components(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    root = _make_marked_project(tmp_path / "marked root")
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(root.parent / "unmarked" / ".." / root.name))

    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_project_root_rejects_nonlocal_drive_candidates(cli_env, monkeypatch, tmp_path):
    cli, *_ = cli_env
    monkeypatch.setattr(cli, "_project_root", _ORIGINAL_PROJECT_ROOT)
    root = _make_marked_project(tmp_path / "marked root")
    monkeypatch.setattr(cli, "_is_local_project_path", lambda _path: False)
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(root))

    with pytest.raises(cli._CliFailure):
        cli._project_root()


def test_cli_errors_never_echo_sensitive_payloads_or_backend_text(cli_env, monkeypatch, capsys):
    cli, *_ = cli_env

    def fail(*_args, **_kwargs):
        raise RuntimeError("C:\\private\\x.mp4 AK_PRIVATE JWT_PRIVATE " + "B" * 100)

    monkeypatch.setattr(cli, "_make_credential_store", fail)
    result = cli.main(["credential-status"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err.count("\n") == 1
    assert "C:\\private" not in captured.err
    assert "AK_PRIVATE" not in captured.err
    assert "JWT_PRIVATE" not in captured.err
    assert "B" * 80 not in captured.err


@pytest.mark.parametrize(
    ("command", "failure_point", "exit_code"),
    [
        ("credential-status", "factory", "POISON_TEXT"),
        ("check-connection", "client-factory", "0"),
        ("check-connection", "method", "37"),
        ("resume", "workflow-factory", "POISON_TEXT"),
        ("resume", "workflow", "0"),
        ("generate", "workflow", "POISON_TEXT"),
        ("generate", "validator", "37"),
        ("check-connection", "close", "POISON_TEXT"),
    ],
    ids=[
        "credential-factory", "client-factory-zero", "connection-method", "workflow-factory",
        "resume-method-zero", "generate-method", "validator-exit", "client-close",
    ],
)
def test_dependency_system_exit_is_sanitized_in_a_process(command, failure_point, exit_code, tmp_path):
    root = _legacy_process_project(tmp_path)
    probe = r'''
import sys
import kling_workflow.cli as cli

command, point, exit_code = sys.argv[1:]
from kling_workflow.provider_config import ProviderConfig
cli.load_provider_config = lambda root: ProviderConfig(provider="kling")
poison = "POISON_TEXT C:\\private\\x.mp4 AK_PRIVATE JWT_PRIVATE https://host.invalid/x?signature=SIGNED_PRIVATE"
def crash():
    raise SystemExit(int(exit_code) if exit_code.isdigit() else poison)

class Store:
    def status(self):
        return {"api-key": "ABSENT"}
    def read(self):
        return "fake-api-key"
class Client:
    def check_connection(self):
        if point == "method": crash()
        return {"connected": True}
    def close(self):
        if point == "close": crash()
class Workflow:
    def resume(self, sku):
        if point == "workflow": crash()
    def generate(self, *args, **kwargs):
        if point == "workflow": crash()
        if point == "validator": cli.validate_video(None)
cli._make_credential_store = (lambda: crash()) if point == "factory" else (lambda: Store())
cli._make_client = (lambda store: crash()) if point == "client-factory" else (lambda store: Client())
cli._make_workflow = (lambda *args, **kwargs: crash()) if point == "workflow-factory" else (lambda *args, **kwargs: Workflow())
if point == "validator": cli.validate_video = lambda path: crash()
args = {
    "credential-status": ["credential-status"],
    "check-connection": ["check-connection"],
    "resume": ["resume", "--sku", "KF1"],
    "generate": ["generate", "--sku", "KF1", "--prompt-sha", "a" * 64, "--confirm-paid-request"],
}[command]
raise SystemExit(cli.main(args))
'''
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["KLING_WORKFLOW_PROJECT_ROOT"] = str(root)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, "-c", probe, command, failure_point, exit_code],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=root,
        env=env,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr == "命令依赖异常退出，操作未完成\n"
    for sensitive in ("POISON_TEXT", "C:\\private", "AK_PRIVATE", "JWT_PRIVATE", "SIGNED_PRIVATE", "host.invalid"):
        assert sensitive not in completed.stdout + completed.stderr


@pytest.mark.parametrize(
    ("finalizer_kind", "cyclic", "dispatch_fails", "destroy_at"),
    [
        ("system-exit-text", False, False, "factory"),
        ("system-exit-zero", False, False, "factory"),
        ("system-exit-37", False, False, "factory"),
        ("runtime-error", False, False, "factory"),
        ("system-exit-text", True, False, "factory"),
        ("system-exit-text", True, True, "factory"),
        ("system-exit-text", False, False, "client"),
        ("system-exit-zero", False, False, "client"),
        ("system-exit-37", False, False, "client"),
    ],
)
def test_cli_finalizer_failures_are_sanitized_and_never_report_success(
    finalizer_kind, cyclic, dispatch_fails, destroy_at, tmp_path
):
    root = _legacy_process_project(tmp_path)
    probe = r'''
import sys
import kling_workflow.cli as cli

kind, cyclic, dispatch_fails, destroy_at = sys.argv[1:]
from kling_workflow.provider_config import ProviderConfig
cli.load_provider_config = lambda root: ProviderConfig(provider="kling")
cyclic = cyclic == "True"
dispatch_fails = dispatch_fails == "True"
poison = "POISON_TEXT C:\\private\\x.mp4 AK_PRIVATE JWT_PRIVATE https://host.invalid/x?signature=SIGNED_PRIVATE"
original_hook = sys.unraisablehook

class BadFinalizer:
    def __init__(self):
        if cyclic:
            self.cycle = self
    def __del__(self):
        if kind == "runtime-error":
            raise RuntimeError(poison)
        if kind == "system-exit-zero":
            raise SystemExit(0)
        if kind == "system-exit-37":
            raise SystemExit(37)
        raise SystemExit(poison)

class Store:
    def status(self):
        return {"api-key": "ABSENT"}

class Client(BadFinalizer):
    def check_connection(self):
        return {"connected": True}
    def close(self):
        pass

def make_store():
    if destroy_at == "factory":
        bad = BadFinalizer()
        del bad
    return Store()

cli._make_credential_store = make_store
if destroy_at == "client":
    cli._make_client = lambda _store: Client()
if dispatch_fails:
    def fail_status(self):
        bad = BadFinalizer()
        del bad
        raise SystemExit(poison)
    Store.status = fail_status

args = ["check-connection"] if destroy_at == "client" else ["credential-status"]
result = cli.main(args)
restored = sys.unraisablehook is original_hook
raise SystemExit(result if restored else 91)
'''
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["KLING_WORKFLOW_PROJECT_ROOT"] = str(root)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, "-c", probe, finalizer_kind, str(cyclic), str(dispatch_fails), destroy_at],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=root,
        env=env,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr == "命令依赖异常退出，操作未完成\n"
    for sensitive in (
        "POISON_TEXT", "C:\\private", "AK_PRIVATE", "JWT_PRIVATE", "SIGNED_PRIVATE",
        "host.invalid", "Traceback", "Exception ignored",
    ):
        assert sensitive not in completed.stdout + completed.stderr


def test_cli_unraisable_guard_forwards_other_thread_events_and_restores_hook(tmp_path):
    root = _legacy_process_project(tmp_path)
    probe = r'''
import sys
import threading
import kling_workflow.cli as cli
from kling_workflow.provider_config import ProviderConfig
cli.load_provider_config = lambda root: ProviderConfig(provider="kling")

events = []
def original_hook(_unraisable):
    events.append(threading.get_ident())
sys.unraisablehook = original_hook
original_hook_object = sys.unraisablehook
poison = "POISON_TEXT C:\\private\\x.mp4 AK_PRIVATE JWT_PRIVATE https://host.invalid/x?signature=SIGNED_PRIVATE"

class BadFinalizer:
    def __del__(self):
        raise RuntimeError(poison)

class Store:
    def status(self):
        guard_was_installed.append(sys.unraisablehook is not original_hook_object)
        def worker():
            bad = BadFinalizer()
            del bad
        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        return {"api-key": "ABSENT"}

cli._make_credential_store = lambda: Store()
guard_was_installed = []
result = cli.main(["credential-status"])
restored = sys.unraisablehook is original_hook_object
raise SystemExit(
    0 if result == 0 and restored and guard_was_installed == [True] and len(events) == 1 else 91
)
'''
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["KLING_WORKFLOW_PROJECT_ROOT"] = str(root)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=root,
        env=env,
    )

    assert completed.returncode == 0
    assert completed.stdout == '{"api-key":"ABSENT"}\n'
    assert completed.stderr == ""


@pytest.mark.parametrize(
    ("method_error", "finalizer_error", "exit_code", "cyclic"),
    [
        (method_error, finalizer_error, exit_code, cyclic)
        for method_error in ("runtime-error", "system-exit")
        for finalizer_error, exit_code in (
            ("runtime-error", ""),
            ("system-exit", "text"),
            ("system-exit", "0"),
            ("system-exit", "37"),
        )
        for cyclic in (False, True)
    ],
)
def test_method_exception_cannot_outlive_guard_before_client_finalizer(
    method_error, finalizer_error, exit_code, cyclic, tmp_path
):
    root = _legacy_process_project(tmp_path)
    probe = r'''
import sys
import kling_workflow.cli as cli

method_error, finalizer_error, exit_code, cyclic = sys.argv[1:]
from kling_workflow.provider_config import ProviderConfig
cli.load_provider_config = lambda root: ProviderConfig(provider="kling")
cyclic = cyclic == "True"
poison = "POISON_TEXT C:\\private\\x.mp4 AK_PRIVATE JWT_PRIVATE https://host.invalid/x?signature=SIGNED_PRIVATE"

class Store:
    def read(self):
        return "fake-api-key"

class Client:
    def __init__(self):
        if cyclic:
            self.cycle = self
    def check_connection(self):
        if method_error == "runtime-error":
            raise RuntimeError(poison)
        raise SystemExit(poison)
    def close(self):
        pass
    def __del__(self):
        if finalizer_error == "runtime-error":
            raise RuntimeError(poison)
        if exit_code == "0":
            raise SystemExit(0)
        if exit_code == "37":
            raise SystemExit(37)
        raise SystemExit(poison)

cli._make_credential_store = lambda: Store()
cli._make_client = lambda _store: Client()
raise SystemExit(cli.main(["check-connection"]))
'''
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["KLING_WORKFLOW_PROJECT_ROOT"] = str(root)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [
            sys.executable, "-c", probe, method_error, finalizer_error,
            exit_code, str(cyclic),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=root,
        env=env,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr == "命令依赖异常退出，操作未完成\n"
    for sensitive in (
        "POISON_TEXT", "C:\\private", "AK_PRIVATE", "JWT_PRIVATE",
        "SIGNED_PRIVATE", "host.invalid", "Traceback", "Exception ignored",
    ):
        assert sensitive not in completed.stdout + completed.stderr


def test_importing_cli_does_not_replace_unraisable_hook():
    root = Path(__file__).resolve().parents[1]
    probe = r'''
import sys
def sentinel(_details):
    pass
sys.unraisablehook = sentinel
expected_hook = sys.unraisablehook
import kling_workflow.cli
raise SystemExit(0 if sys.unraisablehook is expected_hook else 91)
'''
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        cwd=root,
        env=env,
    )

    assert completed.returncode == 0
    assert completed.stdout == ""
    assert completed.stderr == ""


def test_cli_usage_error_keeps_safe_chinese_exit_code(cli_env, capsys):
    result = invoke(cli_env, ["prepare"])
    captured = capsys.readouterr()

    assert result == 2
    assert captured.out == ""
    assert captured.err.count("\n") == 1
    assert "命令参数无效" in captured.err
    assert "Traceback" not in captured.err


def test_powershell_entrypoints_keep_fixed_commands_and_offline_installer_contract():
    root = Path(__file__).resolve().parents[1]
    config = root / "04系统配置"
    installer = (config / "安装环境.ps1").read_text(encoding="utf-8")
    runner = (config / "运行可灵工作流.ps1").read_text(encoding="utf-8")
    credentials = (config / "设置可灵凭据.ps1").read_text(encoding="utf-8")

    assert "--no-index" in installer
    assert "--find-links" in installer
    assert r"F:\桌面 历史资料\个人资料总\gggpt\软件\kling-workflow-install\wheelhouse" in installer
    assert "requirements.lock.txt" in installer
    assert "离线依赖目录不存在，未联网安装" in installer
    assert "setuptools==84.2.1" in installer
    assert "wheel==0.48.0" in installer
    assert "--no-deps" in installer
    assert "--no-build-isolation" in installer
    assert "-e" in installer
    assert "'--no-build-isolation', '-e', $ProjectRoot" in installer
    assert "$ProjectRoot" in installer
    for text in (installer, runner, credentials):
        assert "Invoke-Expression" not in text
        assert "AK" not in text
        assert "SK" not in text
        assert "JWT" not in text
        assert "Authorization" not in text
        assert "Base64" not in text
    for command in ("初始化", "建议命名", "导入并分析", "分析款号", "检查凭据", "设置凭据", "检查连接", "确认未创建恢复", "开始生成", "审核通过", "审核不通过归档", "继续查询", "登记外部任务", "导入外部结果"):
        assert f"'{command}'" in runner
    for cli_command in ("init", "suggest-names", "import-and-prepare", "prepare", "credential-status", "credential-set", "check-connection", "resolve-creation-unknown", "generate", "approve", "reject", "resume", "register-external-task", "complete-external-task"):
        assert f"'{cli_command}'" in runner
    assert "SourceFolder" in runner
    assert "RolesJson" in runner
    assert "if (-not [string]::IsNullOrWhiteSpace($RolesJson)) { $CliArguments += @('--roles-json', $RolesJson) }" in runner
    assert "save-prompt" not in runner
    assert "FromVersion" in runner
    assert "--from" in runner
    assert "^v(?:00[1-9]|0[1-9]\\d|[1-9]\\d{2,})$" in runner
    assert "PYTHONPATH" not in runner
    assert "PYTHONPATH" not in credentials
    for text in (runner, credentials):
        assert "KLING_WORKFLOW_PROJECT_ROOT" in text
        assert "GetEnvironmentVariable" in text
        assert "Remove-Item Env:" in text or "SetEnvironmentVariable" in text
    assert "getpass" in credentials or "credential-set" in credentials
    assert "Read-Host" not in credentials


def test_fresh_venv_can_install_local_project_offline(tmp_path_factory):
    root = Path(__file__).resolve().parents[1]
    wheelhouse = Path(r"F:\桌面 历史资料\个人资料总\gggpt\软件\kling-workflow-install\wheelhouse")
    if not wheelhouse.is_dir():
        pytest.skip("固定离线 wheelhouse 不可用")

    scratch = tmp_path_factory.getbasetemp() / "t6"
    scratch.mkdir()
    clean_root = scratch / "p"
    clean_root.mkdir()
    shutil.copy2(root / "pyproject.toml", clean_root / "pyproject.toml")
    shutil.copytree(root / "src" / "kling_workflow", clean_root / "src" / "kling_workflow")
    shutil.copytree(root / "04系统配置", clean_root / "04系统配置")

    venv = scratch / "v"
    clean_env = dict(os.environ)
    clean_env.pop("PYTHONPATH", None)
    temp_area = scratch / "t"
    temp_area.mkdir()
    for variable in ("TMP", "TEMP", "TMPDIR"):
        clean_env[variable] = str(temp_area)
    subprocess.run(
        [sys.executable, "-m", "venv", str(venv)],
        check=True,
        capture_output=True,
        env=clean_env,
    )
    python = venv / "Scripts" / "python.exe" if sys.platform == "win32" else venv / "bin" / "python"

    commands = [
        [
            str(python), "-m", "pip", "install", "--no-index", "--find-links", str(wheelhouse),
            "--no-deps", "setuptools==84.2.1", "wheel==0.48.0",
        ],
        [
            str(python), "-m", "pip", "install", "--no-index", "--find-links", str(wheelhouse),
            "--requirement", str(root / "requirements.lock.txt"),
        ],
        [
            str(python), "-m", "pip", "install", "--no-index", "--no-deps",
            "--no-build-isolation", str(clean_root),
        ],
        [
            str(python), "-c", "import kling_workflow.cli; print('local CLI import OK')",
        ],
    ]
    for command in commands:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, encoding="utf-8",
            errors="replace", env=clean_env
        )
        assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "local CLI import OK"

    # A normal non-editable install must resolve a valid marked cwd instead of venv/Lib.
    init_result = subprocess.run(
        [str(python), "-m", "kling_workflow.cli", "init"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=clean_root,
        env={key: value for key, value in clean_env.items() if key != "KLING_WORKFLOW_PROJECT_ROOT"},
    )
    assert init_result.returncode == 0, init_result.stderr
    assert json.loads(init_result.stdout) == {
        "ok": True,
        "directories": [str(clean_root / name) for name in ("01_素材库", "02_待审核", "03_审核通过", "04_历史版本", "05_系统配置", "06_处理日志", "成片", "04系统配置")],
    }
    assert not (venv / "Lib" / "01_素材库").exists()
    assert not (venv / "Lib" / "02_待审核").exists()
    assert not (venv / "Lib" / "03_审核通过").exists()

    # Invalid cwd with no wrapper environment fails safely without touching site-packages.
    invalid_cwd = scratch / "unmarked"
    invalid_cwd.mkdir()
    failed_init = subprocess.run(
        [str(python), "-m", "kling_workflow.cli", "init"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=invalid_cwd,
        env={key: value for key, value in clean_env.items() if key != "KLING_WORKFLOW_PROJECT_ROOT"},
    )
    assert failed_init.returncode == 2
    assert failed_init.stdout == ""
    assert "项目目录" in failed_init.stderr
    assert not (venv / "Lib" / "01_素材库").exists()
    assert list(invalid_cwd.iterdir()) == []

    # Wrapper root allows installed CLI prepare/save-prompt calls from any cwd.
    (clean_root / "01_素材库" / "KF1").mkdir(parents=True)
    run_dir = clean_root / "04_历史版本" / "KF1" / ".workflow" / "v001"
    run_dir.mkdir(parents=True)
    analysis_path = run_dir / "analysis.json"
    shots_path = run_dir / "shots.json"
    analysis_path.write_text('{"动作":"展示"}', encoding="utf-8")
    shots_path.write_text('[{"index":1,"duration":2,"prompt":"展示"}]', encoding="utf-8")
    probe = r'''
import sys
from pathlib import Path
import kling_workflow.cli as cli

root = Path(sys.argv[1]).resolve()
seen = []
class Record:
    run_dir = root / "04_历史版本" / "KF1" / ".workflow" / "v001"
    status = "等待用户确认"
class FakeWorkflow:
    def __init__(self, paths, **kwargs):
        seen.append(paths.root)
    def prepare(self, sku):
        return root / "04_历史版本" / sku / ".workflow" / "v002"
    def save_prompt(self, *args):
        return Record()
cli.Workflow = FakeWorkflow
from kling_workflow import seedance_workflow
seedance_workflow.SeedanceWorkflow = FakeWorkflow
assert cli.main(["prepare", "--sku", "KF1"]) == 0
assert seen[-1] == root
assert cli.main(["save-prompt", "--run", str(root / "04_历史版本" / "KF1" / ".workflow" / "v001"), "--analysis", str(root / "04_历史版本" / "KF1" / ".workflow" / "v001" / "analysis.json"), "--shots", str(root / "04_历史版本" / "KF1" / ".workflow" / "v001" / "shots.json")]) == 0
assert seen[-1] == root
'''
    probe_env = dict(clean_env)
    probe_env["KLING_WORKFLOW_PROJECT_ROOT"] = str(clean_root)
    root_probe = subprocess.run(
        [str(python), "-c", probe, str(clean_root)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=invalid_cwd,
        env=probe_env,
    )
    assert root_probe.returncode == 0, root_probe.stderr
    assert len(root_probe.stdout.splitlines()) == 2

    editable_install = subprocess.run(
        [
            str(python), "-m", "pip", "install", "--no-index", "--no-deps",
            "--no-build-isolation", "-e", str(clean_root),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=clean_env,
    )
    assert editable_install.returncode == 0, editable_install.stderr[-2000:]
    editable_probe = subprocess.run(
        [
            str(python), "-c",
            "import kling_workflow.cli as c,sys; assert str(c._project_root()) == sys.argv[1]; print('ROOT_OK')",
            str(clean_root),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=invalid_cwd,
        env={key: value for key, value in clean_env.items() if key != "KLING_WORKFLOW_PROJECT_ROOT"},
    )
    assert editable_probe.returncode == 0, editable_probe.stderr
    assert editable_probe.stdout.strip() == "ROOT_OK"
