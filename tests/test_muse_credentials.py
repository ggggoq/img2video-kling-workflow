import pytest

from kling_workflow.muse_credentials import (
    MuseCredentialError,
    MuseCredentialStore,
    MUSE_SERVICE,
)


class FakeKeyring:
    def __init__(self):
        self.values = {}
        self.writes = []

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.writes.append((service, username))
        self.values[(service, username)] = password

    def delete_password(self, service, username):
        self.writes.append((service, username, "deleted"))
        self.values.pop((service, username), None)


class FakeFallback:
    def __init__(self, value="existing-key-only-in-memory"):
        self.value = value
        self.reads = 0
        self.writes = 0

    def read(self):
        self.reads += 1
        return self.value

    def status(self):
        return {"api-key": "PRESENT" if self.value else "ABSENT"}


def test_muse_key_takes_precedence_and_is_stored_in_own_namespace():
    backend = FakeKeyring()
    fallback = FakeFallback()
    store = MuseCredentialStore(backend=backend, fallback=fallback)

    store.set_secret("muse-dedicated-key")

    assert store.read() == "muse-dedicated-key"
    assert fallback.reads == 0
    assert all(item[0] == MUSE_SERVICE for item in backend.writes)
    assert backend.values[(MUSE_SERVICE, "api-key")] == "muse-dedicated-key"


def test_existing_aimaxhug_credential_is_read_only_fallback():
    backend = FakeKeyring()
    fallback = FakeFallback()
    store = MuseCredentialStore(backend=backend, fallback=fallback)

    assert store.read() == "existing-key-only-in-memory"
    assert fallback.reads == 1
    assert fallback.writes == 0
    assert backend.writes == []


def test_cancelled_masked_dialog_does_not_modify_either_store():
    backend = FakeKeyring()
    fallback = FakeFallback()
    store = MuseCredentialStore(backend=backend, fallback=fallback)

    with pytest.raises(MuseCredentialError, match="已取消"):
        store.set_interactive(prompt_dialog=lambda: None)

    assert backend.writes == []
    assert fallback.writes == 0


def test_masked_dialog_saves_only_muse_credential_without_echoing_value():
    backend = FakeKeyring()
    fallback = FakeFallback()
    store = MuseCredentialStore(backend=backend, fallback=fallback)

    store.set_interactive(prompt_dialog=lambda: "new-muse-secret")

    assert store.read() == "new-muse-secret"
    assert fallback.reads == 0
    assert all(item[0] == MUSE_SERVICE for item in backend.writes)


def test_default_dialog_uses_masked_program_window(monkeypatch):
    import tkinter
    from tkinter import simpledialog

    calls = {}

    class Root:
        def withdraw(self):
            calls["hidden"] = True

        def destroy(self):
            calls["closed"] = True

    def askstring(title, prompt, *, parent, show):
        calls.update(title=title, prompt=prompt, parent=parent, show=show)
        return "masked-window-secret"

    monkeypatch.setattr(tkinter, "Tk", Root)
    monkeypatch.setattr(simpledialog, "askstring", askstring)
    store = MuseCredentialStore(backend=FakeKeyring(), fallback=FakeFallback())

    store.set_interactive()

    assert calls["hidden"] is True and calls["closed"] is True
    assert calls["show"] == "*"
    assert store.status()["api-key"] == "PRESENT"


def test_invalid_key_failure_never_contains_secret_value():
    store = MuseCredentialStore(backend=FakeKeyring(), fallback=FakeFallback())

    with pytest.raises(MuseCredentialError) as caught:
        store.set_secret("bad key with spaces")

    assert "bad key with spaces" not in str(caught.value)

