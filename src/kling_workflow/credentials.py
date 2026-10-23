from __future__ import annotations

import asyncio
import getpass
import warnings
from typing import Protocol

import keyring


SERVICE = "可灵图生视频"
ACCESS_USER = "access-key"
SECRET_USER = "secret-key"
STATE_USER = "credential-state"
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

    def status(self) -> dict[str, str]:
        try:
            marker = self._backend.get_password(SERVICE, STATE_USER)
            if marker:
                return {ACCESS_USER: "ABSENT", SECRET_USER: "ABSENT"}
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器状态") from None
        if _INCOMPLETE_MARKER in (access_key, secret_key):
            return {ACCESS_USER: "ABSENT", SECRET_USER: "ABSENT"}
        return {
            ACCESS_USER: "PRESENT" if access_key else "ABSENT",
            SECRET_USER: "PRESENT" if secret_key else "ABSENT",
        }

    def read(self) -> tuple[str, str]:
        try:
            marker = self._backend.get_password(SERVICE, STATE_USER)
            if marker:
                raise CredentialError("可灵凭据状态不完整，请重新运行“设置可灵凭据”")
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except CredentialError:
            raise
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器") from None
        if _INCOMPLETE_MARKER in (access_key, secret_key):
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
            self._backend.set_password(SERVICE, STATE_USER, _INCOMPLETE_MARKER)
            if self._backend.get_password(SERVICE, STATE_USER) != _INCOMPLETE_MARKER:
                raise CredentialError("无法确认凭据写入状态，未进行保存")
        except (Exception, KeyboardInterrupt, asyncio.CancelledError):
            raise CredentialError("无法确认凭据写入状态，未进行保存") from None

        try:
            self._backend.set_password(SERVICE, ACCESS_USER, access_key)
            if self._backend.get_password(SERVICE, ACCESS_USER) != access_key:
                raise CredentialError("无法确认可灵凭据保存结果")
            self._backend.set_password(SERVICE, SECRET_USER, secret_key)
            if self._backend.get_password(SERVICE, SECRET_USER) != secret_key:
                raise CredentialError("无法确认可灵凭据保存结果")
        except (Exception, KeyboardInterrupt, asyncio.CancelledError):
            raise CredentialError("可灵凭据保存失败；状态已锁定，请重新设置") from None

        try:
            if (
                self._backend.get_password(SERVICE, ACCESS_USER) != access_key
                or self._backend.get_password(SERVICE, SECRET_USER) != secret_key
            ):
                raise CredentialError("无法确认可灵凭据对，状态已锁定")
            self._backend.delete_password(SERVICE, STATE_USER)
            if self._backend.get_password(SERVICE, STATE_USER) is not None:
                raise CredentialError("无法确认凭据状态提交，状态仍已锁定")
        except (Exception, KeyboardInterrupt, asyncio.CancelledError):
            raise CredentialError("无法确认凭据状态提交；请重新设置") from None
