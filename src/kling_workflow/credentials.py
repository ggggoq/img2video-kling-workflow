from __future__ import annotations

import asyncio
import getpass
import warnings
from typing import Protocol

import keyring


SERVICE = "可灵图生视频"
ACCESS_USER = "access-key"
SECRET_USER = "secret-key"
_INCOMPLETE_MARKER = "\u241eKLING_WORKFLOW_CREDENTIAL_PAIR_INCOMPLETE\u241e"


class _Keyring(Protocol):
    def get_password(self, service: str, username: str) -> str | None: ...

    def set_password(self, service: str, username: str, password: str) -> None: ...

    def delete_password(self, service: str, username: str) -> None: ...


class CredentialError(RuntimeError):
    """A credential setup or read error that never contains a credential value."""


class CredentialStore:
    def __init__(self, backend: _Keyring | None = None) -> None:
        self._backend = keyring if backend is None else backend
        self._incomplete = False

    def status(self) -> dict[str, str]:
        if self._incomplete:
            return {ACCESS_USER: "ABSENT", SECRET_USER: "ABSENT"}
        try:
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器状态") from None
        if _INCOMPLETE_MARKER in (access_key, secret_key):
            self._incomplete = True
            return {ACCESS_USER: "ABSENT", SECRET_USER: "ABSENT"}
        return {
            ACCESS_USER: "PRESENT" if access_key else "ABSENT",
            SECRET_USER: "PRESENT" if secret_key else "ABSENT",
        }

    def read(self) -> tuple[str, str]:
        if self._incomplete:
            raise CredentialError("可灵凭据状态不完整，请重新运行“设置可灵凭据”")
        try:
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器") from None
        if _INCOMPLETE_MARKER in (access_key, secret_key):
            self._incomplete = True
            raise CredentialError("可灵凭据状态不完整，请重新运行“设置可灵凭据”")
        if not access_key or not secret_key:
            raise CredentialError("可灵凭据未完整配置，请先运行“设置可灵凭据”")
        return access_key, secret_key

    def set_interactive(self) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                access_key = getpass.getpass("请输入可灵 Access Key：")
                secret_key = getpass.getpass("请输入可灵 Secret Key：")
        except (
            getpass.GetPassWarning,
            EOFError,
            KeyboardInterrupt,
            asyncio.CancelledError,
        ):
            raise CredentialError("无法安全读取凭据输入；请在支持隐藏输入的终端中重试") from None
        if not access_key or not secret_key:
            raise CredentialError("Access Key 和 Secret Key 均不能为空")

        try:
            old_access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            old_secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取原有凭据，未进行保存") from None

        try:
            self._backend.set_password(SERVICE, ACCESS_USER, access_key)
        except Exception:
            if self._rollback_pair(old_access_key, old_secret_key):
                self._incomplete = _INCOMPLETE_MARKER in (old_access_key, old_secret_key)
                raise CredentialError("无法保存可灵凭据；原有凭据已恢复") from None
            self._incomplete = True
            if not self._persist_incomplete_marker():
                self._clear_pair_best_effort()
            raise CredentialError(
                "可灵凭据保存失败且回滚失败，当前状态不完整；请重新设置凭据"
            ) from None

        try:
            self._backend.set_password(SERVICE, SECRET_USER, secret_key)
        except Exception:
            if self._rollback_pair(old_access_key, old_secret_key):
                self._incomplete = _INCOMPLETE_MARKER in (old_access_key, old_secret_key)
                raise CredentialError("无法保存可灵凭据；原有凭据已恢复") from None
            self._incomplete = True
            if not self._persist_incomplete_marker():
                self._clear_pair_best_effort()
            raise CredentialError(
                "可灵凭据保存失败且回滚失败，当前状态不完整；请重新设置凭据"
            ) from None
        self._incomplete = False

    def _rollback_pair(self, old_access_key: str | None, old_secret_key: str | None) -> bool:
        access_ok = self._restore_entry(ACCESS_USER, old_access_key)
        secret_ok = self._restore_entry(SECRET_USER, old_secret_key)
        return access_ok and secret_ok

    def _restore_entry(self, username: str, value: str | None) -> bool:
        try:
            if value is None:
                if self._backend.get_password(SERVICE, username) is None:
                    return True
                self._backend.delete_password(SERVICE, username)
            else:
                self._backend.set_password(SERVICE, username, value)
        except Exception:
            return False
        return True

    def _clear_pair_best_effort(self) -> None:
        for username in (ACCESS_USER, SECRET_USER):
            try:
                self._backend.delete_password(SERVICE, username)
            except Exception:
                pass

    def _persist_incomplete_marker(self) -> bool:
        for username in (SECRET_USER, ACCESS_USER):
            try:
                self._backend.set_password(SERVICE, username, _INCOMPLETE_MARKER)
                return True
            except Exception:
                continue
        return False
