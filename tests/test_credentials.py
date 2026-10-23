from __future__ import annotations

import pytest

from kling_workflow.credentials import CredentialError, CredentialStore


class FakeKeyring:
    def __init__(self, entries: dict[tuple[str, str], str] | None = None) -> None:
        self.entries = dict(entries or {})
        self.reads: list[tuple[str, str]] = []
        self.writes: list[tuple[str, str, str]] = []

    def get_password(self, service: str, username: str) -> str | None:
        self.reads.append((service, username))
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.writes.append((service, username, password))
        self.entries[(service, username)] = password


def test_status_reports_presence_without_returning_credential_values():
    keyring = FakeKeyring(
        {
            ("可灵图生视频", "access-key"): "actual-ak",
            ("可灵图生视频", "secret-key"): "actual-sk",
        }
    )
    store = CredentialStore(keyring)

    status = store.status()

    assert status == {"access-key": "PRESENT", "secret-key": "PRESENT"}
    assert "actual-ak" not in repr(status)
    assert "actual-sk" not in repr(status)
    assert keyring.reads == [
        ("可灵图生视频", "access-key"),
        ("可灵图生视频", "secret-key"),
    ]


def test_read_returns_values_only_when_both_credentials_exist():
    keyring = FakeKeyring(
        {
            ("可灵图生视频", "access-key"): "test-ak",
            ("可灵图生视频", "secret-key"): "test-sk",
        }
    )

    assert CredentialStore(keyring).read() == ("test-ak", "test-sk")


def test_status_reports_absent_for_missing_credentials():
    assert CredentialStore(FakeKeyring()).status() == {
        "access-key": "ABSENT",
        "secret-key": "ABSENT",
    }


def test_read_rejects_incomplete_credentials_without_echoing_existing_value():
    keyring = FakeKeyring({("可灵图生视频", "access-key"): "private-ak"})

    with pytest.raises(CredentialError) as caught:
        CredentialStore(keyring).read()

    assert str(caught.value) == "可灵凭据未完整配置，请先运行“设置可灵凭据”"
    assert "private-ak" not in str(caught.value)


def test_interactive_setup_writes_only_to_the_fixed_keyring_entries(monkeypatch, capsys):
    import kling_workflow.credentials as credentials_module

    entered = iter(("hidden-ak", "hidden-sk"))
    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return next(entered)

    monkeypatch.setattr(credentials_module.getpass, "getpass", fake_getpass)
    keyring = FakeKeyring()

    CredentialStore(keyring).set_interactive()

    assert keyring.writes == [
        ("可灵图生视频", "access-key", "hidden-ak"),
        ("可灵图生视频", "secret-key", "hidden-sk"),
    ]
    assert len(prompts) == 2
    output = capsys.readouterr().out
    assert "hidden-ak" not in output
    assert "hidden-sk" not in output
