from __future__ import annotations

import asyncio
import importlib
import importlib.util
import warnings

import pytest

from kling_workflow.credentials import CredentialError


SERVICE = "Aimaxhug视频生成"
KEY = "fake-seedance-secret"


class FakeKeyring:
    def __init__(self, entries=None):
        self.entries = dict(entries or {})
        self.events = []

    def get_password(self, service, username):
        assert service == SERVICE, "Must never read legacy Kling credentials"
        self.events.append(("read", service, username))
        return self.entries.get((service, username))

    def set_password(self, service, username, password):
        assert service == SERVICE
        self.events.append(("write", service, username))
        self.entries[service, username] = password

    def delete_password(self, service, username):
        assert service == SERVICE
        self.events.append(("delete", service, username))
        self.entries.pop((service, username), None)


def module():
    assert importlib.util.find_spec("kling_workflow.seedance_credentials") is not None, "Seedance credential store is not implemented"
    return importlib.import_module("kling_workflow.seedance_credentials")


@pytest.fixture(autouse=True)
def no_real_keyring(monkeypatch):
    import keyring
    def forbidden(*args, **kwargs):
        pytest.fail("Real keyring access is forbidden")
    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring, name, forbidden)


def test_namespace_isolation_and_absent_never_fall_back_to_kling():
    backend = FakeKeyring({("可灵图生视频", "api-key"): "legacy-fake"})
    store = module().SeedanceCredentialStore(backend)
    assert store.status() == {"api-key": "ABSENT"}
    with pytest.raises(CredentialError) as caught:
        store.read()
    assert "Aimaxhug" in str(caught.value)
    assert "可灵" not in str(caught.value)
    backend.entries[SERVICE, "api-key"] = KEY
    assert store.status() == {"api-key": "PRESENT"}
    assert store.read() == KEY


def test_interactive_hidden_input_transaction_and_namespace(monkeypatch):
    m = module()
    prompts = []
    def hidden(prompt):
        prompts.append(prompt)
        return KEY
    monkeypatch.setattr(m.getpass, "getpass", hidden)
    backend = FakeKeyring()
    store = m.SeedanceCredentialStore(backend)
    store.set_interactive()
    assert len(prompts) == 1 and "Aimaxhug" in prompts[0] and "可灵" not in prompts[0]
    assert store.read() == KEY
    events = [(op, username) for op, service, username in backend.events]
    assert events.index(("write", "credential-state")) < events.index(("write", "api-key")) < events.index(("delete", "credential-state"))
    assert (SERVICE, "credential-state") not in backend.entries


def test_set_secret_uses_existing_transaction_without_echo_input(monkeypatch):
    m = module()
    backend = FakeKeyring()
    store = m.SeedanceCredentialStore(backend)
    monkeypatch.setattr(m.getpass, "getpass", lambda prompt: pytest.fail("no terminal prompt"))

    store.set_secret(KEY)

    assert store.status() == {"api-key": "PRESENT"}
    assert store.read() == KEY
    events = [(op, username) for op, service, username in backend.events]
    assert events.index(("write", "credential-state")) < events.index(("write", "api-key")) < events.index(("delete", "credential-state"))


@pytest.mark.parametrize("value", ["", "bad\r\nheader"])
def test_set_secret_rejects_invalid_values_without_writes(value):
    backend = FakeKeyring()
    with pytest.raises(CredentialError):
        module().SeedanceCredentialStore(backend).set_secret(value)
    assert backend.events == []


@pytest.mark.parametrize("mode", ["write-failure", "readback-mismatch"])
def test_partial_save_stays_locked_across_instances(monkeypatch, mode):
    m = module()
    monkeypatch.setattr(m.getpass, "getpass", lambda prompt: KEY)
    class Broken(FakeKeyring):
        def set_password(self, service, username, password):
            super().set_password(service, username, password)
            if username == "api-key":
                if mode == "write-failure":
                    raise RuntimeError(KEY)
                self.entries[service, username] = "other-fake"
    backend = Broken()
    with pytest.raises(CredentialError) as caught:
        m.SeedanceCredentialStore(backend).set_interactive()
    assert KEY not in str(caught.value)
    assert "可灵" not in str(caught.value)
    assert m.SeedanceCredentialStore(backend).status() == {"api-key": "ABSENT"}
    with pytest.raises(CredentialError):
        m.SeedanceCredentialStore(backend).read()


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt, asyncio.CancelledError])
def test_cancelled_input_never_writes(monkeypatch, error):
    m = module()
    def cancel(prompt):
        raise error(KEY)
    monkeypatch.setattr(m.getpass, "getpass", cancel)
    backend = FakeKeyring()
    with pytest.raises(CredentialError) as caught:
        m.SeedanceCredentialStore(backend).set_interactive()
    assert KEY not in str(caught.value)
    assert backend.events == []


@pytest.mark.parametrize("value", ["", " ", "bad\r\nheader"])
def test_empty_or_unsafe_key_never_writes(monkeypatch, value):
    m = module()
    monkeypatch.setattr(m.getpass, "getpass", lambda prompt: value)
    backend = FakeKeyring()
    with pytest.raises(CredentialError):
        m.SeedanceCredentialStore(backend).set_interactive()
    assert backend.events == []


def test_echo_warning_is_not_allowed(monkeypatch):
    m = module()
    def echo(prompt):
        warnings.warn("fake warning", m.getpass.GetPassWarning)
        return KEY
    monkeypatch.setattr(m.getpass, "getpass", echo)
    backend = FakeKeyring()
    with pytest.raises(CredentialError):
        m.SeedanceCredentialStore(backend).set_interactive()
    assert backend.events == []


def test_backend_errors_are_safe(caplog):
    class Broken(FakeKeyring):
        def get_password(self, service, username):
            raise RuntimeError(KEY)
    store = module().SeedanceCredentialStore(Broken())
    for operation in (store.status, store.read):
        with pytest.raises(CredentialError) as caught:
            operation()
        assert KEY not in str(caught.value)
    assert KEY not in caplog.text
