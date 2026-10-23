from __future__ import annotations

import asyncio
import json
import logging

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


def test_incomplete_marker_is_verified_before_either_credential_changes(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class RecordingKeyring(FakeKeyring):
        def __init__(self):
            super().__init__()
            self.events: list[tuple[str, str, str | None]] = []

        def get_password(self, service, username):
            value = super().get_password(service, username)
            self.events.append(("read", username, value))
            return value

        def set_password(self, service, username, password):
            self.events.append(("write", username, password))
            super().set_password(service, username, password)

        def delete_password(self, service, username):
            self.events.append(("delete", username, None))
            super().delete_password(service, username)

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = RecordingKeyring()

    CredentialStore(keyring).set_interactive()

    state_writes = [i for i, event in enumerate(keyring.events) if event[:2] == ("write", "credential-state")]
    access_writes = [i for i, event in enumerate(keyring.events) if event[:2] == ("write", "access-key")]
    secret_writes = [i for i, event in enumerate(keyring.events) if event[:2] == ("write", "secret-key")]
    assert len(state_writes) == 1
    assert state_writes[0] < access_writes[0] < secret_writes[0]
    assert any(event == ("read", "credential-state", "␞KLING_WORKFLOW_CREDENTIAL_PAIR_INCOMPLETE␞") for event in keyring.events[:access_writes[0]])
    state_delete = next(
        i for i, event in enumerate(keyring.events) if event[:2] == ("delete", "credential-state")
    )
    assert ("read", "access-key", "new-ak") in keyring.events[:state_delete]
    assert ("read", "secret-key", "new-sk") in keyring.events[:state_delete]
    assert CredentialStore(keyring).read() == ("new-ak", "new-sk")


def test_new_store_refuses_pair_after_post_marker_write_is_interrupted(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class GoesReadOnlyAfterAccessWrite(FakeKeyring):
        def __init__(self):
            super().__init__({
                ("可灵图生视频", "access-key"): "old-ak",
                ("可灵图生视频", "secret-key"): "old-sk",
            })
            self.read_only = False

        def set_password(self, service, username, password):
            if username == "credential-state":
                super().set_password(service, username, password)
                return
            if self.read_only:
                raise KeyboardInterrupt("backend interrupted")
            super().set_password(service, username, password)
            if username == "access-key" and password == "new-ak":
                self.read_only = True

        def delete_password(self, service, username):
            raise RuntimeError("backend is read-only")

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = GoesReadOnlyAfterAccessWrite()

    caught: BaseException | None = None
    try:
        CredentialStore(keyring).set_interactive()
    except BaseException as exc:
        caught = exc
    assert isinstance(caught, CredentialError)

    recovered = CredentialStore(keyring)
    assert recovered.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered.read()


def test_marker_write_that_commits_then_raises_never_starts_key_write(monkeypatch):
    import kling_workflow.credentials as credentials_module

    class MarkerWriteRaisesAfterCommit(FakeKeyring):
        def set_password(self, service, username, password):
            super().set_password(service, username, password)
            if username == "credential-state":
                raise KeyboardInterrupt("write confirmed ambiguously")

    inputs = iter(("new-ak", "new-sk"))
    monkeypatch.setattr(credentials_module.getpass, "getpass", lambda _prompt: next(inputs))
    keyring = MarkerWriteRaisesAfterCommit()

    caught: BaseException | None = None
    try:
        CredentialStore(keyring).set_interactive()
    except BaseException as exc:
        caught = exc
    assert isinstance(caught, CredentialError)

    assert ("可灵图生视频", "access-key") not in keyring.entries
    assert ("可灵图生视频", "secret-key") not in keyring.entries
    recovered = CredentialStore(keyring)
    assert recovered.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered.read()


def test_transaction_marker_and_credentials_never_enter_public_status_or_logs(caplog):
    from kling_workflow.credentials import (
        STATE_USER,
        _INCOMPLETE_MARKER,
    )

    assert STATE_USER == "credential-state"
    assert _INCOMPLETE_MARKER == "␞KLING_WORKFLOW_CREDENTIAL_PAIR_INCOMPLETE␞"

    keyring = FakeKeyring(
        {
            ("可灵图生视频", "credential-state"): _INCOMPLETE_MARKER,
            ("可灵图生视频", "access-key"): "private-ak-for-redaction-test",
            ("可灵图生视频", "secret-key"): "private-sk-for-redaction-test",
        }
    )
    caplog.set_level(logging.DEBUG)
    store = CredentialStore(keyring)
    status = store.status()
    status_json = json.dumps(status, ensure_ascii=False)

    with pytest.raises(CredentialError) as caught:
        store.read()

    public_text = status_json + repr(status) + str(caught.value)
    assert json.loads(status_json) == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    assert set(json.loads(status_json)) == {"access-key", "secret-key"}
    assert "credential-state" not in json.loads(status_json)
    for value in (
        _INCOMPLETE_MARKER,
        "private-ak-for-redaction-test",
        "private-sk-for-redaction-test",
    ):
        assert value not in public_text
        assert all(value not in record.getMessage() for record in caplog.records)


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
        ("可灵图生视频", "credential-state"),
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
        ("可灵图生视频", "credential-state", credentials_module._INCOMPLETE_MARKER),
        ("可灵图生视频", "access-key", "hidden-ak"),
        ("可灵图生视频", "secret-key", "hidden-sk"),
    ]
    assert ("可灵图生视频", "credential-state") not in keyring.entries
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


def test_second_keyring_write_failure_keeps_marker_and_blocks_mixed_pair(monkeypatch):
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

    assert keyring.entries[("可灵图生视频", "access-key")] == "new-ak"
    assert keyring.entries[("可灵图生视频", "secret-key")] == "old-sk"
    assert keyring.entries[("可灵图生视频", "credential-state")] == credentials_module._INCOMPLETE_MARKER
    assert "old-ak" not in str(caught.value)
    assert "new-sk" not in str(caught.value)
    recovered = CredentialStore(keyring)
    assert recovered.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered.read()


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

    assert keyring.entries[("可灵图生视频", "credential-state")] == credentials_module._INCOMPLETE_MARKER
    assert store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        CredentialStore(keyring).read()


def test_first_write_that_mutates_then_raises_keeps_cross_instance_lock(monkeypatch):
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

    assert keyring.entries[("可灵图生视频", "access-key")] == "new-ak"
    assert keyring.entries[("可灵图生视频", "secret-key")] == "old-sk"
    assert store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        CredentialStore(keyring).read()


def test_second_write_failure_without_prior_pair_remains_unavailable(monkeypatch):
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

    assert keyring.entries[("可灵图生视频", "access-key")] == "new-ak"
    assert keyring.entries[("可灵图生视频", "credential-state")] == credentials_module._INCOMPLETE_MARKER
    recovered = CredentialStore(keyring)
    assert recovered.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered.read()


def test_second_write_failure_is_locked_before_rollback_or_delete_is_needed(monkeypatch):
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

    assert "状态已锁定" in str(caught.value)
    assert keyring.entries[("可灵图生视频", "credential-state")] == credentials_module._INCOMPLETE_MARKER
    assert store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    recovered_store = CredentialStore(keyring)
    assert recovered_store.status() == {"access-key": "ABSENT", "secret-key": "ABSENT"}
    with pytest.raises(CredentialError):
        recovered_store.read()
