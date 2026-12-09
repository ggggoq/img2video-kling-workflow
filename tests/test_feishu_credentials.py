from __future__ import annotations

from kling_workflow.feishu_credentials import FeishuCredentialStore


class FakeKeyring:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}
        self.calls: list[tuple[str, str]] = []

    def get_password(self, service: str, username: str) -> str | None:
        self.calls.append(("get", username))
        return self.values.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.calls.append(("set", username))
        self.values[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self.calls.append(("delete", username))
        self.values.pop((service, username), None)


def test_hidden_inputs_are_saved_to_injected_keyring_and_status_exposes_presence_only():
    backend = FakeKeyring()
    answers = iter(("app-id-private", "app-secret-private"))
    store = FeishuCredentialStore(backend=backend, hidden_input=lambda prompt: next(answers))

    store.set_interactive()

    assert store.status() == "PRESENT"
    assert "app-secret-private" not in repr(store.status())
    assert backend.values
    assert all("app-secret-private" not in username for _, username in backend.calls)


def test_partial_or_missing_credentials_report_absent_without_returning_values():
    backend = FakeKeyring()
    store = FeishuCredentialStore(backend=backend, hidden_input=lambda prompt: "unused")
    backend.set_password("Feishu 视频工作流", "app-id", "app-id-private")

    assert store.status() == "ABSENT"


def test_empty_hidden_input_does_not_store_partial_credentials():
    backend = FakeKeyring()
    answers = iter(("app-id-private", ""))
    store = FeishuCredentialStore(backend=backend, hidden_input=lambda prompt: next(answers))

    try:
        store.set_interactive()
    except ValueError as error:
        assert "app-secret-private" not in str(error)
    else:
        raise AssertionError("empty app secret should be rejected")

    assert backend.values == {}
