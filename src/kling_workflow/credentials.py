from __future__ import annotations

import getpass
from typing import Protocol

import keyring


SERVICE = "可灵图生视频"
ACCESS_USER = "access-key"
SECRET_USER = "secret-key"


class _Keyring(Protocol):
    def get_password(self, service: str, username: str) -> str | None: ...

    def set_password(self, service: str, username: str, password: str) -> None: ...


class CredentialError(RuntimeError):
    """A credential setup or read error that never contains a credential value."""


class CredentialStore:
    def __init__(self, backend: _Keyring | None = None) -> None:
        self._backend = keyring if backend is None else backend

    def status(self) -> dict[str, str]:
        try:
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器状态") from None
        return {
            ACCESS_USER: "PRESENT" if access_key else "ABSENT",
            SECRET_USER: "PRESENT" if secret_key else "ABSENT",
        }

    def read(self) -> tuple[str, str]:
        try:
            access_key = self._backend.get_password(SERVICE, ACCESS_USER)
            secret_key = self._backend.get_password(SERVICE, SECRET_USER)
        except Exception:
            raise CredentialError("无法读取 Windows 凭据管理器") from None
        if not access_key or not secret_key:
            raise CredentialError("可灵凭据未完整配置，请先运行“设置可灵凭据”")
        return access_key, secret_key

    def set_interactive(self) -> None:
        access_key = getpass.getpass("请输入可灵 Access Key：")
        secret_key = getpass.getpass("请输入可灵 Secret Key：")
        if not access_key or not secret_key:
            raise CredentialError("Access Key 和 Secret Key 均不能为空")
        try:
            self._backend.set_password(SERVICE, ACCESS_USER, access_key)
            self._backend.set_password(SERVICE, SECRET_USER, secret_key)
        except Exception:
            raise CredentialError("无法保存可灵凭据到 Windows 凭据管理器") from None
