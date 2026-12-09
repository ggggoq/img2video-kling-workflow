from __future__ import annotations

from kling_workflow.credentials import CredentialStore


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


def test_store_status_and_read_use_only_single_api_key() -> None:
    backend = FakeKeyring(
        {
            ("可灵图生视频", "api-key"): "one-private-api-key",
            ("可灵图生视频", "access-key"): "ignored-legacy-access-key",
            ("可灵图生视频", "secret-key"): "ignored-legacy-secret-key",
        }
    )

    store = CredentialStore(backend)

    assert store.status() == {"api-key": "PRESENT"}
    assert store.read() == "one-private-api-key"
    assert all(event[1] not in {"access-key", "secret-key"} for event in backend.events)


def test_interactive_setup_prompts_once_and_commits_one_api_key(monkeypatch) -> None:
    import kling_workflow.credentials as credentials_module

    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return "one-private-api-key"

    monkeypatch.setattr(credentials_module.getpass, "getpass", fake_getpass)
    backend = FakeKeyring()

    CredentialStore(backend).set_interactive()

    assert prompts == ["请输入可灵 API Key："]
    assert CredentialStore(backend).status() == {"api-key": "PRESENT"}
    assert CredentialStore(backend).read() == "one-private-api-key"
    assert ("可灵图生视频", "access-key") not in backend.entries
    assert ("可灵图生视频", "secret-key") not in backend.entries


def test_production_client_reads_fresh_api_key_without_jwt_translation(monkeypatch) -> None:
    import kling_workflow.cli as cli

    reads: list[int] = []

    class Store:
        def read(self) -> str:
            reads.append(len(reads) + 1)
            return f"api-key-{len(reads)}"

    class BuiltClient:
        def __init__(self, base_url, *, api_key_provider):
            self.base_url = base_url
            self.api_key_provider = api_key_provider

    monkeypatch.setattr(cli, "KlingClient", BuiltClient)

    client = cli._make_client(Store())

    assert client.base_url == "https://api-beijing.klingai.com"
    assert client.api_key_provider() == "api-key-1"
    assert client.api_key_provider() == "api-key-2"
    assert reads == [1, 2]
