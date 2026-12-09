from __future__ import annotations

import asyncio
import json
import logging

import pytest

from kling_workflow.credentials import CredentialError, CredentialStore


class FakeKeyring:
    def __init__(self, entries: dict[tuple[str, str], str] | None = None) -> None:
        self.entries = dict(entries or {})
        self.events: list[tuple[str, str, str | None]] = []

    def get_password(self, service: str, username: str) -> str | None:
        value = self.entries.get((service, username))
        self.events.append(("read", username, value))
        return value

    def set_password(self, service: str, username: str, password: str) -> None:
        self.events.append(("write", username, password))
        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self.events.append(("delete", username, None))
        self.entries.pop((service, username), None)


def test_status_and_read_use_only_api_key_and_ignore_legacy_entries() -> None:
    keyring = FakeKeyring(
        {
            ("可灵图生视频", "api-key"): "private-api-key",
            ("可灵图生视频", "access-key"): "ignored-access-key",
            ("可灵图生视频", "secret-key"): "ignored-secret-key",
        }
    )

    store = CredentialStore(keyring)

    assert store.status() == {"api-key": "PRESENT"}
    assert store.read() == "private-api-key"
    assert all(event[1] not in {"access-key", "secret-key"} for event in keyring.events)


def test_status_reports_absent_without_exposing_api_key() -> None:
    assert CredentialStore(FakeKeyring()).status() == {"api-key": "ABSENT"}


def test_interactive_setup_commits_one_api_key_after_readback(monkeypatch) -> None:
    import kling_workflow.credentials as credentials_module

    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return "private-api-key"

    monkeypatch.setattr(credentials_module.getpass, "getpass", fake_getpass)
    keyring = FakeKeyring()

    CredentialStore(keyring).set_interactive()

    assert prompts == ["请输入可灵 API Key："]
    marker_write = keyring.events.index(
        ("write", "credential-state", credentials_module._INCOMPLETE_MARKER)
    )
    api_write = keyring.events.index(("write", "api-key", "private-api-key"))
    marker_delete = keyring.events.index(("delete", "credential-state", None))
    assert marker_write < api_write < marker_delete
    assert ("read", "api-key", "private-api-key") in keyring.events[api_write:marker_delete]
    assert CredentialStore(keyring).read() == "private-api-key"


def test_transaction_marker_blocks_status_and_read_without_leaking_values(caplog) -> None:
    import kling_workflow.credentials as credentials_module

    keyring = FakeKeyring(
        {
            ("可灵图生视频", "credential-state"): credentials_module._INCOMPLETE_MARKER,
            ("可灵图生视频", "api-key"): "private-api-key",
        }
    )
    caplog.set_level(logging.DEBUG)
    store = CredentialStore(keyring)

    status = store.status()
    with pytest.raises(CredentialError) as caught:
        store.read()

    public_text = json.dumps(status) + str(caught.value)
    assert status == {"api-key": "ABSENT"}
    assert "private-api-key" not in public_text
    assert credentials_module._INCOMPLETE_MARKER not in public_text
    assert all("private-api-key" not in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("exception_type", [EOFError, KeyboardInterrupt, asyncio.CancelledError])
def test_cancelled_hidden_input_never_writes(monkeypatch, exception_type) -> None:
    import kling_workflow.credentials as credentials_module

    def cancel(_prompt: str) -> str:
        raise exception_type("cancelled")

    monkeypatch.setattr(credentials_module.getpass, "getpass", cancel)
    keyring = FakeKeyring()

    with pytest.raises(CredentialError):
        CredentialStore(keyring).set_interactive()

    assert not any(event[0] == "write" for event in keyring.events)


def test_getpass_warning_never_writes(monkeypatch) -> None:
    import warnings

    import kling_workflow.credentials as credentials_module

    def warning(_prompt: str) -> str:
        warnings.warn("echo may be enabled", credentials_module.getpass.GetPassWarning)
        return "private-api-key"

    monkeypatch.setattr(credentials_module.getpass, "getpass", warning)
    keyring = FakeKeyring()

    with pytest.raises(CredentialError):
        CredentialStore(keyring).set_interactive()

    assert not any(event[0] == "write" for event in keyring.events)


def test_api_key_write_failure_keeps_cross_instance_lock(monkeypatch) -> None:
    import kling_workflow.credentials as credentials_module

    class FailingKeyring(FakeKeyring):
        def set_password(self, service: str, username: str, password: str) -> None:
            if username == "api-key":
                self.entries[(service, username)] = password
                raise RuntimeError("write failed after commit")
            super().set_password(service, username, password)

    monkeypatch.setattr(
        credentials_module.getpass, "getpass", lambda _prompt: "private-api-key"
    )
    keyring = FailingKeyring()

    with pytest.raises(CredentialError) as caught:
        CredentialStore(keyring).set_interactive()

    recovered = CredentialStore(keyring)
    assert "private-api-key" not in str(caught.value)
    assert recovered.status() == {"api-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered.read()


def test_empty_api_key_is_rejected_before_keyring_write(monkeypatch) -> None:
    import kling_workflow.credentials as credentials_module

    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: "")
    keyring = FakeKeyring()

    with pytest.raises(CredentialError, match="API Key 不能为空"):
        CredentialStore(keyring).set_interactive()

    assert not any(event[0] == "write" for event in keyring.events)
