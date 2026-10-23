from __future__ import annotations

import asyncio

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

    def delete_password(self, service: str, username: str) -> None:
        self.entries.pop((service, username), None)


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


@pytest.mark.parametrize("warn_on_prompt", [1, 2])
def test_getpass_warning_fails_before_any_keyring_write(monkeypatch, warn_on_prompt):
    import warnings

    import kling_workflow.credentials as credentials_module

    calls = 0

    def warning_getpass(_prompt: str) -> str:
        nonlocal calls
        calls += 1
        if calls == warn_on_prompt:
            warnings.warn("echo may be enabled", getpass_warning())
        return f"fake-{calls}"

    def getpass_warning():
        return credentials_module.getpass.GetPassWarning

    monkeypatch.setattr(credentials_module.getpass, "getpass", warning_getpass)
    keyring = FakeKeyring()

    with pytest.raises(CredentialError) as caught:
        CredentialStore(keyring).set_interactive()

    assert "fake-" not in str(caught.value)
    assert keyring.writes == []


@pytest.mark.parametrize("exception_type", [EOFError, KeyboardInterrupt, asyncio.CancelledError])
@pytest.mark.parametrize("fail_on_prompt", [1, 2])
def test_interactive_cancel_or_eof_fails_before_writing(monkeypatch, exception_type, fail_on_prompt):
    import kling_workflow.credentials as credentials_module

    calls = 0

    def cancel_getpass(_prompt: str) -> str:
        nonlocal calls
        calls += 1
        if calls == fail_on_prompt:
            raise exception_type("cancelled")
        return "fake-value"

    monkeypatch.setattr(credentials_module.getpass, "getpass", cancel_getpass)
    keyring = FakeKeyring()

    with pytest.raises(CredentialError) as caught:
        CredentialStore(keyring).set_interactive()

    assert "fake-value" not in str(caught.value)
    assert keyring.writes == []


def test_second_keyring_write_failure_rolls_back_original_pair(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class FailingSecondWrite(FakeKeyring):
        def set_password(self, service, username, password):
            if username == "secret-key" and password == "new-sk":
                raise RuntimeError("backend failure with new-sk")
            super().set_password(service, username, password)

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = FailingSecondWrite(
        {
            ("可灵图生视频", "access-key"): "old-ak",
            ("可灵图生视频", "secret-key"): "old-sk",
        }
    )

    with pytest.raises(CredentialError) as caught:
        CredentialStore(keyring).set_interactive()

    assert keyring.entries == {
        ("可灵图生视频", "access-key"): "old-ak",
        ("可灵图生视频", "secret-key"): "old-sk",
    }
    assert "old-ak" not in str(caught.value)
    assert "new-sk" not in str(caught.value)


def test_second_write_failure_preserves_a_preexisting_partial_pair(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class FailingSecretWrite(FakeKeyring):
        def set_password(self, service, username, password):
            if username == "secret-key" and password == "new-sk":
                raise RuntimeError("fake secret failure")
            super().set_password(service, username, password)

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = FailingSecretWrite({("可灵图生视频", "access-key"): "old-ak"})
    store = CredentialStore(keyring)

    with pytest.raises(CredentialError):
        store.set_interactive()

    assert keyring.entries == {("可灵图生视频", "access-key"): "old-ak"}
    assert store.status() == {"access-key": "PRESENT", "secret-key": "ABSENT"}


def test_first_write_that_mutates_then_raises_is_also_rolled_back(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class MutatingFirstWrite(FakeKeyring):
        def set_password(self, service, username, password):
            if username == "access-key" and password == "new-ak":
                self.entries[(service, username)] = password
                raise RuntimeError("fake write-after-commit failure")
            super().set_password(service, username, password)

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = MutatingFirstWrite(
        {
            ("可灵图生视频", "access-key"): "old-ak",
            ("可灵图生视频", "secret-key"): "old-sk",
        }
    )
    store = CredentialStore(keyring)

    with pytest.raises(CredentialError):
        store.set_interactive()

    assert keyring.entries == {
        ("可灵图生视频", "access-key"): "old-ak",
        ("可灵图生视频", "secret-key"): "old-sk",
    }
    assert store.status() == {"access-key": "PRESENT", "secret-key": "PRESENT"}


def test_second_write_failure_without_prior_pair_removes_first_new_key(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class FailingSecretWrite(FakeKeyring):
        def set_password(self, service, username, password):
            if username == "secret-key":
                raise RuntimeError("fake secret failure")
            super().set_password(service, username, password)

        def delete_password(self, service, username):
            self.entries.pop((service, username), None)

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = FailingSecretWrite()

    with pytest.raises(CredentialError):
        CredentialStore(keyring).set_interactive()

    assert keyring.entries == {}


def test_rollback_failure_is_reported_and_store_does_not_report_complete(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class FailingRollback(FakeKeyring):
        def __init__(self):
            super().__init__({
                ("可灵图生视频", "access-key"): "old-ak",
                ("可灵图生视频", "secret-key"): "old-sk",
            })
            self.failed_new_secret = False

        def set_password(self, service, username, password):
            if username == "secret-key" and password == "new-sk":
                self.failed_new_secret = True
                raise RuntimeError("save failed")
            if username == "access-key" and password == "old-ak" and self.failed_new_secret:
                raise RuntimeError("rollback failed")
            super().set_password(service, username, password)

        def delete_password(self, service, username):
            raise RuntimeError("delete failed")

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = FailingRollback()
    store = CredentialStore(keyring)

    with pytest.raises(CredentialError) as caught:
        store.set_interactive()

    assert "状态不完整" in str(caught.value)
    assert store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    recovered_store = CredentialStore(keyring)
    assert recovered_store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered_store.read()
