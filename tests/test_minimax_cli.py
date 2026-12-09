import json
from argparse import Namespace
from pathlib import Path

from kling_workflow.minimax_bridge import MiniMaxBridge
from kling_workflow import minimax_cli
from test_minimax_bridge import _approval, _make_manifest


def test_preview_emits_complete_prompt_and_binding_without_request_images(tmp_path, monkeypatch, capsys):
    manifest = _make_manifest(tmp_path, prompt="逐字完整审核提示词")
    monkeypatch.setenv("KLING_WORKFLOW_PROJECT_ROOT", str(tmp_path))

    result = minimax_cli.main(["preview", "--manifest", str(manifest)])

    raw_output = capsys.readouterr().out
    output = json.loads(raw_output)
    assert result == 0
    assert output["prompt_text"] == "逐字完整审核提示词"
    assert output["group_number"] == 3
    assert output["model"] == "minimax-h3-2k"
    assert output["video_create_endpoint"] == "https://apis.aimaxhug.cloud/v1/videos"
    assert output["video_query_endpoint_template"] == (
        "https://apis.aimaxhug.cloud/v1/videos/{model}/{task_id}"
    )
    assert output["submitted"] is False
    assert "data:image/" not in raw_output
    assert output["approval_template"]["decision"] == "awaiting_supervisor"


def test_batch_submit_stops_after_first_creation_without_task_id(tmp_path, monkeypatch):
    manifests = [
        _make_manifest(tmp_path, version="v001", group_number=1),
        _make_manifest(tmp_path, version="v002", group_number=2),
    ]
    approvals = []
    bridge = MiniMaxBridge(tmp_path)
    for index, manifest in enumerate(manifests, 1):
        prepared = bridge.prepare(manifest)
        bridge.review(prepared)
        approval_path = tmp_path / "04_历史版本" / "主管审核" / f"{prepared.version}.json"
        approval_path.parent.mkdir(parents=True, exist_ok=True)
        approval_path.write_text(json.dumps(_approval(prepared), ensure_ascii=False), encoding="utf-8")
        approvals.append(approval_path)

    class FakeCredentials:
        def __init__(self):
            self.status_calls = 0

        def status(self):
            self.status_calls += 1
            return {"api-key": "PRESENT"}

        def read(self):
            return "in-memory-test-key"

    class FakeClient:
        posts = []
        credentials = None

        def __init__(self, api_key_provider):
            self.api_key_provider = api_key_provider

        def prepare_credentials(self):
            self.api_key_provider()

        def post_video(self, body):
            self.posts.append(body)
            return 200, {"status": "queued"}

        def close(self):
            pass

    creds = FakeCredentials()
    FakeClient.posts = []
    monkeypatch.setattr(minimax_cli, "SeedanceCredentialStore", lambda: creds)
    monkeypatch.setattr("kling_workflow.minimax_client.MiniMaxClient", FakeClient)
    audit = type("Audit", (), {"set_paid_creation_status": lambda self, _status: None})()
    args = Namespace(command="batch-submit", manifest=[str(path) for path in manifests],
                     approval_file=[str(path) for path in approvals], confirm_paid_request=True)

    result = minimax_cli._run(args, tmp_path, audit)

    assert len(FakeClient.posts) == 1
    assert len(result["submitted"]) == 1
    assert result["submitted"][0]["state"] == "creation_unknown"
    first = bridge.store.task_record("JF96463785", "v001")
    assert first["state"] == "creation_unknown"
    assert bridge.store.task_record("JF96463785", "v002") is None


def test_batch_submit_validates_every_approval_before_reading_credentials_or_post(tmp_path, monkeypatch):
    manifests = [
        _make_manifest(tmp_path, version="v001", group_number=1),
        _make_manifest(tmp_path, version="v002", group_number=2),
    ]
    approvals = []
    bridge = MiniMaxBridge(tmp_path)
    for manifest in manifests:
        prepared = bridge.prepare(manifest)
        bridge.review(prepared)
        doc = _approval(prepared)
        approvals.append(doc)
    approvals[1]["model"] = "minimax-h3-pro-2k"

    class Credentials:
        called = False

        def status(self):
            self.called = True
            return {"api-key": "PRESENT"}

    class FakeClient:
        posts = 0

        def __init__(self, api_key_provider):
            pass

        def close(self):
            pass

        def post_video(self, body):
            self.posts += 1
            return 200, {"task_id": "unexpected"}

    credential_store = Credentials()
    monkeypatch.setattr(minimax_cli, "SeedanceCredentialStore", lambda: credential_store)
    monkeypatch.setattr("kling_workflow.minimax_client.MiniMaxClient", FakeClient)
    audit = type("Audit", (), {"set_paid_creation_status": lambda self, _status: None})()
    bridge_for_paths = MiniMaxBridge(tmp_path)
    approval_files = []
    for index, doc in enumerate(approvals):
        path = tmp_path / "04_历史版本" / "主管审核" / f"bad-{index}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        approval_files.append(str(path))
    args = Namespace(command="batch-submit", manifest=[str(path) for path in manifests],
                     approval_file=approval_files, confirm_paid_request=True)

    try:
        minimax_cli._run(args, tmp_path, audit)
    except Exception as error:
        assert "主管审核" in str(error)
    else:
        raise AssertionError("conflicting approval was accepted")

    assert credential_store.called is False
    assert FakeClient.posts == 0
    assert bridge_for_paths.store.task_record("JF96463785", "v001") is None


def test_batch_order_and_resume_group_are_explicit(tmp_path):
    bridge = MiniMaxBridge(tmp_path)
    first = bridge.prepare(_make_manifest(tmp_path, version="v001", group_number=2))
    second = bridge.prepare(_make_manifest(tmp_path, version="v002", group_number=1))

    try:
        minimax_cli._same_batch([first, second])
    except Exception as error:
        assert "升序" in str(error)
    else:
        raise AssertionError("descending group order was accepted")

    try:
        minimax_cli._build_parser().parse_args(["resume", "--sku", "JF96463785", "--version", "v001"])
    except SystemExit as error:
        assert error.code == 2
    else:
        raise AssertionError("resume accepted an omitted reference group")
