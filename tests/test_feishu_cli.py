from __future__ import annotations

from importlib import import_module, util
from types import SimpleNamespace

import pytest



def _load_cli():
    assert util.find_spec("kling_workflow.feishu_cli") is not None, "Feishu CLI is not implemented"
    return import_module("kling_workflow.feishu_cli")


def test_sync_command_defaults_to_dry_run_without_remote_write() -> None:
    cli = _load_cli()
    args = cli.build_parser().parse_args(["--command", "同步飞书", "--sku", "YF96461930"])
    calls: list[str] = []
    services = SimpleNamespace(
        analyze=lambda **_: {"status": "ready", "tasks": []},
        dry_run=lambda **_: calls.append("dry_run") or {"status": "ready"},
        sync=lambda **_: calls.append("sync") or {"status": "written"},
        process=lambda **_: {"status": "ready"},
    )

    assert cli.run_command(args, services) == 0
    assert calls == ["dry_run"]


def test_sync_write_requires_explicit_execute_flag() -> None:
    cli = _load_cli()
    args = cli.build_parser().parse_args(
        ["--command", "同步飞书", "--sku", "YF96461930", "--execute"]
    )
    calls: list[str] = []
    services = SimpleNamespace(
        analyze=lambda **_: {"status": "ready", "tasks": []},
        dry_run=lambda **_: calls.append("dry_run") or {"status": "ready"},
        sync=lambda **_: calls.append("sync") or {"status": "written"},
        process=lambda **_: {"status": "ready"},
    )

    assert cli.run_command(args, services) == 0
    assert calls == ["dry_run", "sync"]


def test_sync_never_writes_when_dry_run_is_blocked() -> None:
    cli = _load_cli()
    args = cli.build_parser().parse_args(
        ["--command", "同步飞书", "--sku", "YF96461930", "--execute"]
    )
    calls: list[str] = []
    services = SimpleNamespace(
        analyze=lambda **_: {"status": "ready", "tasks": []},
        dry_run=lambda **_: calls.append("dry_run") or {"status": "blocked"},
        sync=lambda **_: calls.append("sync") or {"status": "written"},
        process=lambda **_: {"status": "ready"},
    )

    assert cli.run_command(args, services) != 0
    assert calls == ["dry_run"]


def test_cli_has_no_model_generation_command() -> None:
    cli = _load_cli()
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--command", "开始生成", "--sku", "YF96461930"])


def test_analyze_command_passes_local_scope_and_output_to_service() -> None:
    cli = _load_cli()
    args = cli.build_parser().parse_args(
        [
            "--command",
            "分析飞书素材",
            "--sku",
            "YF96461930",
            "--group",
            "03",
            "--output",
            "C:/temp/feishu-analysis",
        ]
    )
    calls: list[dict[str, object]] = []
    services = SimpleNamespace(
        analyze=lambda **kwargs: calls.append(kwargs) or {"status": "ready", "tasks": []},
        dry_run=lambda **_: {"status": "ready"},
        sync=lambda **_: {"status": "written"},
        process=lambda **_: {"status": "ready"},
    )

    assert cli.run_command(args, services) == 0
    assert calls == [
        {
            "sku": "YF96461930",
            "groups": ["03"],
            "output": "C:/temp/feishu-analysis",
        }
    ]


def test_process_command_uses_existing_task_result_without_generation() -> None:
    cli = _load_cli()
    args = cli.build_parser().parse_args(
        ["--command", "处理飞书成片", "--task-id", "YF96461930-03"]
    )
    calls: list[dict[str, object]] = []
    services = SimpleNamespace(
        analyze=lambda **_: {"status": "ready", "tasks": []},
        dry_run=lambda **_: {"status": "ready"},
        sync=lambda **_: {"status": "written"},
        process=lambda **kwargs: calls.append(kwargs) or {"status": "ready"},
    )

    assert cli.run_command(args, services) == 0
    assert calls == [{"task_id": "YF96461930-03", "output": None}]
