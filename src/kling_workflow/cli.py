from __future__ import annotations

import argparse
import ctypes
import gc
import json
import math
import os
import re
import stat
import sys
import threading
import tomllib
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from pathlib import PureWindowsPath
from typing import Mapping

from .auth import encode_token
from .client import BASE_URL, ConnectionResult, KlingClient, KlingError
from .credentials import CredentialStore
from .models import ProjectPaths, RunRecord, ShotPlan
from .task_store import TaskStore
from .validation import validate_video
from .workflow import Workflow


_PROMPT_SHA = re.compile(r"^[0-9a-fA-F]{64}$")
_MAX_JSON_BYTES = 1024 * 1024
_OUTPUT_DIRS = ("01效果参考视频", "02款号参考图", "03生成结果", "04系统配置")
_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_PROJECT_ROOT_ENV = "KLING_WORKFLOW_PROJECT_ROOT"
_PROJECT_NAME = "kling-image-to-video-workflow"
_DEPENDENCY_ERROR = "命令依赖异常退出，操作未完成"
_GENERIC_ERROR = "命令执行失败，请检查本地任务状态和输入文件"
_CANCELLED_ERROR = "操作已取消"
_USAGE_ERROR = "命令参数无效，请按固定命令格式重新输入"
_PAID_CONFIRMATION_ERROR = "开始生成必须提供 --confirm-paid-request"
_CONNECTION_FAILURE_BY_KIND = {
    "credential": "无法读取可灵凭据，请重新设置凭据",
    "auth": "可灵鉴权失败，请检查凭据和接口权限",
    "endpoint": "可灵北京接口不支持当前连接检查路径",
    "network": "无法连接可灵北京 API，请检查网络后重试",
    "invalid_response": "可灵连接检查返回的数据结构无效",
    "api_rejected": "可灵接口拒绝了连接检查请求",
    "http": "可灵连接检查收到异常 HTTP 响应",
}
_CLI_USAGE_MESSAGES = frozenset({_USAGE_ERROR, _PAID_CONFIRMATION_ERROR})
_CLI_FAILURE_MESSAGES = frozenset(
    {
        "配置的项目目录无效或包含链接/重解析点",
        "无法定位有效的可灵工作流项目目录",
        _DEPENDENCY_ERROR,
        _GENERIC_ERROR,
        "无法安全读取可灵凭据状态",
        "可灵连接检查返回的数据结构无效",
        _PAID_CONFIRMATION_ERROR,
        "提示词 SHA 必须是 64 位十六进制字符串",
        "不支持的固定命令",
        "本地任务返回的数据结构无效",
        *_CONNECTION_FAILURE_BY_KIND.values(),
        "项目目录不存在或包含链接/重解析点",
        "固定项目目录必须是普通目录",
        "固定项目目录创建时发生冲突",
        "无法创建固定项目目录",
        "固定项目目录创建后校验失败",
        "提示词 JSON 必须是当前任务目录内的普通本地文件",
        "动作分析 JSON 必须是非空对象",
        "分镜 JSON 必须包含 1 到 6 个镜头",
        "分镜 JSON 字段必须为 index、duration、prompt",
        "分镜 JSON 的编号、时长或提示词无效",
        "提示词 JSON 必须是普通文件",
        "提示词 JSON 超过本地读取上限",
        "提示词 JSON 在读取前发生变化",
        "无法安全读取提示词 JSON",
        "提示词 JSON 在读取过程中发生变化",
        "提示词 JSON 格式无效",
        "动作分析 JSON 包含无效数字",
        "动作分析 JSON 结构无效",
        "命令返回的数据结构无法安全序列化",
        "命令结果无法安全序列化",
    }
)


class _CliUsageError(Exception):
    pass


class _CliFailure(Exception):
    pass


class _FixedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        if "--confirm-paid-request" in message:
            raise _CliUsageError("开始生成必须提供 --confirm-paid-request")
        raise _CliUsageError("命令参数无效，请按固定命令格式重新输入")

    def exit(self, status: int = 0, message: str | None = None) -> None:
        raise _CliUsageError("命令参数无效，请按固定命令格式重新输入")


def _project_root() -> Path:
    configured = os.environ.get(_PROJECT_ROOT_ENV)
    if configured is not None:
        root = _validated_project_root(configured)
        if root is None:
            raise _CliFailure("配置的项目目录无效或包含链接/重解析点")
        return root

    source_file = Path(os.path.abspath(__file__))
    if len(source_file.parents) >= 3:
        source_root = _validated_project_root(source_file.parents[2])
        if source_root is not None:
            return source_root

    cwd_root = _validated_project_root(Path.cwd())
    if cwd_root is not None:
        return cwd_root
    raise _CliFailure("无法定位有效的可灵工作流项目目录")


def _validated_project_root(candidate: str | os.PathLike[str]) -> Path | None:
    try:
        raw = os.fspath(candidate)
        if not isinstance(raw, str) or not raw.strip():
            return None
        windows_path = PureWindowsPath(raw)
        if windows_path.drive.startswith("\\\\"):
            return None
        path = Path(raw)
        if not path.is_absolute() or ".." in path.parts:
            return None
        if os.name == "nt":
            drive, _tail = os.path.splitdrive(os.fspath(path))
            if not drive or drive.startswith("\\\\") or not _is_local_project_path(path):
                return None
        _reject_reparse_components(path)
        metadata = path.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or _is_reparse(metadata):
            return None
        root = path.resolve(strict=True)

        pyproject = root / "pyproject.toml"
        _reject_reparse_components(pyproject)
        pyproject_metadata = pyproject.lstat()
        if _is_reparse(pyproject_metadata) or not stat.S_ISREG(pyproject_metadata.st_mode):
            return None
        if pyproject_metadata.st_size > 256 * 1024:
            return None
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        if not isinstance(project, dict) or project.get("project", {}).get("name") != _PROJECT_NAME:
            return None
        if not _safe_existing_directory(root / "src" / "kling_workflow"):
            return None
        if not _safe_existing_directory(root / "04系统配置"):
            return None
        return root
    except Exception:
        return None


def _is_local_project_path(path: Path) -> bool:
    if os.name != "nt":
        return True
    try:
        drive_type = ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor))
        return drive_type not in {0, 1, 4}
    except Exception:
        return False


def _make_credential_store() -> CredentialStore:
    return CredentialStore()


def _make_client(store: CredentialStore) -> KlingClient:
    def token_provider() -> str:
        access_key, secret_key = store.read()
        return encode_token(access_key, secret_key)

    return KlingClient(BASE_URL, token_provider=token_provider)


def _make_workflow(
    root: Path,
    store: CredentialStore | None = None,
    client: KlingClient | None = None,
    *,
    online: bool = False,
) -> Workflow:
    paths = ProjectPaths(Path(root))
    return Workflow(
        paths,
        store=TaskStore(paths),
        credential_store=store,
        client=client,
        validator=(lambda path: validate_video(path, write_report=False)) if online else None,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = _FixedArgumentParser(prog="kling-workflow", add_help=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_FixedArgumentParser)

    sub.add_parser("init", add_help=False)

    prepare = sub.add_parser("prepare", add_help=False)
    prepare.add_argument("--sku", required=True)

    save = sub.add_parser("save-prompt", add_help=False)
    save.add_argument("--run", type=Path, required=True)
    save.add_argument("--analysis", type=Path, required=True)
    save.add_argument("--shots", type=Path, required=True)

    sub.add_parser("credential-status", add_help=False)
    sub.add_parser("credential-set", add_help=False)
    sub.add_parser("check-connection", add_help=False)

    generate = sub.add_parser("generate", add_help=False)
    generate.add_argument("--sku", required=True)
    generate.add_argument("--prompt-sha", required=True)
    generate.add_argument("--confirm-paid-request", action="store_true", required=True)

    resume = sub.add_parser("resume", add_help=False)
    resume.add_argument("--sku", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    exit_code, output_line, error_line = _execute_with_unraisable_guard(argv)
    if output_line is not None:
        _write_line(sys.stdout, output_line)
    if error_line is not None:
        _write_error(error_line)
    return exit_code


def _execute_with_unraisable_guard(
    argv: list[str] | None,
) -> tuple[int, str | None, str | None]:
    previous_hook = sys.unraisablehook
    cli_thread_id = threading.get_ident()
    observed = [False]

    def scoped_unraisable_hook(details: object) -> None:
        if threading.get_ident() == cli_thread_id:
            observed[0] = True
            return
        previous_hook(details)

    outcome: tuple[int, str | None, str | None] = (2, None, _GENERIC_ERROR)
    parser: argparse.ArgumentParser | None = None
    args: argparse.Namespace | None = None
    result: object | None = None
    output_line: str | None = None
    try:
        sys.unraisablehook = scoped_unraisable_hook
        try:
            try:
                parser = _build_parser()
                args = parser.parse_args(argv)
                result = _dispatch(args)
                output_line = _json_line(result)
                outcome = (0, output_line, None)
            except _CliUsageError as error:
                message = _safe_cli_message(error, _CLI_USAGE_MESSAGES, _USAGE_ERROR)
                outcome = (2, None, message)
            except _CliFailure as error:
                message = _safe_cli_message(error, _CLI_FAILURE_MESSAGES, _GENERIC_ERROR)
                outcome = (2, None, message)
            except SystemExit:
                outcome = (2, None, _DEPENDENCY_ERROR)
            except KeyboardInterrupt:
                outcome = (2, None, _CANCELLED_ERROR)
            except BaseException:
                outcome = (2, None, _GENERIC_ERROR)
        finally:
            parser = None
            args = None
            result = None
            output_line = None
            argv = None
            try:
                gc.collect()
            except BaseException:
                outcome = (2, None, _GENERIC_ERROR)
    finally:
        sys.unraisablehook = previous_hook

    if observed[0]:
        return (2, None, _DEPENDENCY_ERROR)
    return outcome


def _safe_cli_message(
    error: BaseException,
    allowed_messages: frozenset[str],
    fallback: str,
) -> str:
    arguments = error.args
    if type(arguments) is tuple and len(arguments) == 1 and type(arguments[0]) is str:
        message = arguments[0]
        if message in allowed_messages:
            return message
    return fallback


def _dispatch(args: argparse.Namespace) -> dict[str, object]:
    root = _project_root()
    command = args.command

    if command == "init":
        return {"ok": True, "directories": [str(path) for path in _initialize_directories(root)]}

    if command == "credential-status":
        store = _make_credential_store()
        status = store.status()
        if set(status) != {"access-key", "secret-key"} or any(
            value not in {"PRESENT", "ABSENT"} for value in status.values()
        ):
            raise _CliFailure("无法安全读取可灵凭据状态")
        return {"access-key": status["access-key"], "secret-key": status["secret-key"]}

    if command == "credential-set":
        _make_credential_store().set_interactive()
        return {"ok": True, "message": "凭据设置完成"}

    if command == "prepare":
        workflow = _make_workflow(root)
        run_dir = workflow.prepare(args.sku)
        return {"ok": True, "run_dir": str(run_dir)}

    if command == "save-prompt":
        analysis, shots = _load_prompt_inputs(root, args.run, args.analysis, args.shots)
        workflow = _make_workflow(root)
        record = workflow.save_prompt(args.run, analysis, shots)
        return _run_record_result(record)

    if command == "check-connection":
        store = _make_credential_store()
        client = _make_client(store)
        try:
            result = client.check_connection()
        except KlingError as error:
            kind = error.kind if type(error.kind) is str else None
            message = _CONNECTION_FAILURE_BY_KIND.get(kind, _GENERIC_ERROR)
            try:
                _close_client(client)
            except BaseException:
                pass
            raise _CliFailure(message) from None
        except BaseException:
            try:
                _close_client(client)
            except BaseException:
                pass
            raise
        else:
            _close_client(client)
        if type(result) is not ConnectionResult:
            raise _CliFailure("可灵连接检查返回的数据结构无效")
        return {
            "ok": True,
            "connected": True,
            "element_count": result.element_count,
        }

    if command == "generate":
        if args.confirm_paid_request is not True:
            raise _CliFailure("开始生成必须提供 --confirm-paid-request")
        if not isinstance(args.prompt_sha, str) or not _PROMPT_SHA.fullmatch(args.prompt_sha):
            raise _CliFailure("提示词 SHA 必须是 64 位十六进制字符串")
        store = _make_credential_store()
        client = _make_client(store)
        try:
            workflow = _make_workflow(root, store, client, online=True)
            record = workflow.generate(args.sku, args.prompt_sha.lower(), paid_confirmation=True)
            return _run_record_result(record)
        finally:
            _close_client(client)

    if command == "resume":
        store = _make_credential_store()
        client = _make_client(store)
        try:
            workflow = _make_workflow(root, store, client, online=True)
            return _run_record_result(workflow.resume(args.sku))
        finally:
            _close_client(client)

    raise _CliFailure("不支持的固定命令")


def _run_record_result(record: RunRecord | object) -> dict[str, object]:
    if isinstance(record, RunRecord):
        run_dir = record.run_dir
        status = record.status.value
    else:
        run_dir = getattr(record, "run_dir", None)
        status_value = getattr(record, "status", None)
        status = status_value.value if isinstance(status_value, Enum) else status_value
    if not isinstance(run_dir, (str, Path)):
        raise _CliFailure("本地任务返回的数据结构无效")
    result: dict[str, object] = {"ok": True, "run_dir": str(run_dir)}
    if isinstance(status, str):
        result["status"] = status
    return result


def _initialize_directories(root: Path) -> tuple[Path, ...]:
    root = Path(root)
    if not _safe_existing_directory(root):
        raise _CliFailure("项目目录不存在或包含链接/重解析点")
    directories: list[Path] = []
    for name in _OUTPUT_DIRS:
        target = root / name
        if target.exists() or target.is_symlink():
            if not _safe_existing_directory(target):
                raise _CliFailure("固定项目目录必须是普通目录")
        else:
            try:
                target.mkdir()
            except FileExistsError:
                if not _safe_existing_directory(target):
                    raise _CliFailure("固定项目目录创建时发生冲突") from None
            except OSError:
                raise _CliFailure("无法创建固定项目目录") from None
            if not _safe_existing_directory(target):
                raise _CliFailure("固定项目目录创建后校验失败")
        directories.append(target)
    return tuple(directories)


def _safe_existing_directory(path: Path) -> bool:
    try:
        _reject_reparse_components(path)
        metadata = path.lstat()
        return stat.S_ISDIR(metadata.st_mode) and not _is_reparse(metadata)
    except OSError:
        return False


def _load_prompt_inputs(
    root: Path,
    run_dir: Path,
    analysis_path: Path,
    shots_path: Path,
) -> tuple[dict[str, object], list[ShotPlan]]:
    try:
        _reject_reparse_components(run_dir)
        run_real = run_dir.resolve(strict=True)
        results = (Path(root) / "03生成结果").resolve(strict=True)
        relative = run_real.relative_to(results)
        if len(relative.parts) != 2 or not _safe_existing_directory(run_real):
            raise ValueError
        analysis_value = _read_bounded_json(analysis_path, run_real)
        shots_value = _read_bounded_json(shots_path, run_real)
    except _CliFailure:
        raise
    except Exception:
        raise _CliFailure("提示词 JSON 必须是当前任务目录内的普通本地文件") from None

    if not isinstance(analysis_value, dict) or not analysis_value:
        raise _CliFailure("动作分析 JSON 必须是非空对象")
    _validate_json_tree(analysis_value)
    if not isinstance(shots_value, list) or not 1 <= len(shots_value) <= 6:
        raise _CliFailure("分镜 JSON 必须包含 1 到 6 个镜头")
    shots: list[ShotPlan] = []
    for shot in shots_value:
        if not isinstance(shot, dict) or set(shot) != {"index", "duration", "prompt"}:
            raise _CliFailure("分镜 JSON 字段必须为 index、duration、prompt")
        index = shot["index"]
        duration = shot["duration"]
        prompt = shot["prompt"]
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
            or not isinstance(duration, int)
            or isinstance(duration, bool)
            or duration < 1
            or not isinstance(prompt, str)
            or not prompt.strip()
        ):
            raise _CliFailure("分镜 JSON 的编号、时长或提示词无效")
        shots.append(ShotPlan(index=index, duration=duration, prompt=prompt))
    return analysis_value, shots


def _read_bounded_json(path: Path, run_dir: Path) -> object:
    path = Path(path)
    _reject_reparse_components(path)
    resolved = path.resolve(strict=True)
    resolved.relative_to(run_dir)
    metadata = path.lstat()
    if _is_reparse(metadata) or not stat.S_ISREG(metadata.st_mode):
        raise _CliFailure("提示词 JSON 必须是普通文件")
    if metadata.st_size > _MAX_JSON_BYTES:
        raise _CliFailure("提示词 JSON 超过本地读取上限")
    before = _file_identity(metadata)
    try:
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if _file_identity(opened) != before:
                raise _CliFailure("提示词 JSON 在读取前发生变化")
            payload = stream.read(_MAX_JSON_BYTES + 1)
            after_open = os.fstat(stream.fileno())
        after_path = path.lstat()
    except _CliFailure:
        raise
    except Exception:
        raise _CliFailure("无法安全读取提示词 JSON") from None
    if (
        len(payload) > _MAX_JSON_BYTES
        or _file_identity(after_open) != before
        or _file_identity(after_path) != before
        or len(payload) != int(after_path.st_size)
    ):
        raise _CliFailure("提示词 JSON 在读取过程中发生变化")
    try:
        text = payload.decode("utf-8", errors="strict")
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
        )
    except Exception:
        raise _CliFailure("提示词 JSON 格式无效") from None


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _validate_json_tree(value: object) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if math.isfinite(value):
            return
        raise _CliFailure("动作分析 JSON 包含无效数字")
    if isinstance(value, list):
        for item in value:
            _validate_json_tree(item)
        return
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _validate_json_tree(item)
        return
    raise _CliFailure("动作分析 JSON 结构无效")


def _file_identity(metadata: os.stat_result) -> tuple[int, int, int, int]:
    return (
        int(metadata.st_dev),
        int(metadata.st_ino),
        int(metadata.st_size),
        int(getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000))),
    )


def _is_reparse(metadata: os.stat_result) -> bool:
    attributes = getattr(metadata, "st_file_attributes", 0)
    return stat.S_ISLNK(metadata.st_mode) or bool(attributes & _REPARSE_ATTRIBUTE)


def _reject_reparse_components(path: Path) -> None:
    absolute = Path(os.path.abspath(os.fspath(path)))
    for component in reversed((absolute, *absolute.parents)):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        if _is_reparse(metadata):
            raise OSError("reparse component")


def _json_value(value: object) -> object:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return _json_value(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise _CliFailure("命令返回的数据结构无法安全序列化")


def _json_line(value: object) -> str:
    try:
        return json.dumps(_json_value(value), ensure_ascii=False, separators=(",", ":")) + "\n"
    except _CliFailure:
        raise
    except Exception:
        raise _CliFailure("命令结果无法安全序列化") from None


def _close_client(client: object) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        close()


def _write_line(stream: object, value: str) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(encoding="utf-8", errors="strict")
        except (OSError, ValueError):
            pass
    stream.write(value)
    flush = getattr(stream, "flush", None)
    if callable(flush):
        flush()


def _write_error(message: str) -> None:
    _write_line(sys.stderr, message.replace("\r", " ").replace("\n", " ") + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
