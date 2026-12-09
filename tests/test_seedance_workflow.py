import json
from datetime import datetime, timezone

import httpx
import pytest

from kling_workflow.models import ProjectPaths, TaskStatus
from kling_workflow.provider_config import ProviderConfig
from kling_workflow.seedance_client import SeedanceClient
from kling_workflow.seedance_workflow import SeedanceWorkflow
from kling_workflow.workflow import WorkflowError


class Clock:
    seconds = 0

    def __init__(self):
        self.sleeps = []

    def monotonic(self):
        return self.seconds

    def sleep(self, delay):
        self.sleeps.append(delay)
        self.seconds += delay


def workflow_for(tmp_path, responses, *, model="seedance2-0-pro-2", timeout=1800):
    requests = []

    def transport(request):
        requests.append(request)
        return httpx.Response(200, json=responses.pop(0))

    client = SeedanceClient(model=model, api_key_provider=lambda: "test-only-key",
                            api_transport=httpx.MockTransport(transport))
    clock = Clock()
    workflow = SeedanceWorkflow(ProjectPaths(tmp_path), client=client, clock=clock,
                                poll_timeout_seconds=timeout,
                                provider_config=ProviderConfig(provider="aimaxhug", model=model))
    run_dir = workflow.store.create_run("KF1").run_dir
    workflow.store.update(run_dir, status=TaskStatus.VIDEO_PROCESSING, video_task_id="task_example")
    (run_dir / "workflow.json").write_text(json.dumps({
        "sku": "KF1", "stage": "video_processing", "generation_provider": "aimaxhug",
        "generation_model": model,
    }), encoding="utf-8")
    return workflow, client, requests, clock, run_dir


def test_submitted_processing_are_polled_each_ten_seconds_and_failed_is_not_retried(tmp_path):
    flow, client, requests, clock, run_dir = workflow_for(tmp_path, [
        {"task_id": "task_example", "status": state}
        for state in ("submitted", "processing", "failed")
    ])
    try:
        result = flow.resume("KF1")
        assert result.status is TaskStatus.FAILED
        assert clock.sleeps == [10, 10]
        assert [r.method for r in requests] == ["GET", "GET", "GET"]
        assert all(r.url.path == "/v1/videos/seedance2-0-pro-2/task_example" for r in requests)
        flow.resume("KF1")
        assert len(requests) == 3
    finally:
        client.close()


def test_timeout_preserves_id_for_query_and_never_posts(tmp_path):
    flow, client, requests, clock, run_dir = workflow_for(tmp_path, [
        {"task_id": "task_example", "status": "processing"} for _ in range(3)
    ], timeout=20)
    try:
        result = flow.resume("KF1")
        assert result.status is TaskStatus.TIMED_OUT
        assert result.video_task_id == "task_example"
        assert clock.sleeps == [10, 10]
        assert len(requests) == 3 and all(r.method == "GET" for r in requests)
    finally:
        client.close()


def test_resume_batch_queries_every_known_id_without_post(tmp_path):
    flow, client, requests, _clock, first_run = workflow_for(tmp_path, [
        {"task_id": "task_example", "status": "failed"},
        {"task_id": "task_second", "status": "failed"},
    ])
    second_run = flow.store.create_run(
        "KF1", now=datetime(2099, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    ).run_dir
    flow.store.update(
        second_run, status=TaskStatus.VIDEO_PROCESSING, video_task_id="task_second"
    )
    (second_run / "workflow.json").write_text(json.dumps({
        "sku": "KF1",
        "stage": "video_processing",
        "generation_provider": "aimaxhug",
        "generation_model": "seedance2-0-pro-2",
    }), encoding="utf-8")

    try:
        result = flow.resume_batch("KF1")
    finally:
        client.close()

    assert result["ok"] is True
    assert {item["task_id"] for item in result["tasks"]} == {
        "task_example", "task_second"
    }
    assert all(item["status"] == TaskStatus.FAILED.value for item in result["tasks"])
    assert [request.method for request in requests] == ["GET", "GET"]
    assert {request.url.path.rsplit("/", 1)[-1] for request in requests} == {
        "task_example", "task_second"
    }
    assert flow.store.load(first_run).status is TaskStatus.FAILED
    assert flow.store.load(second_run).status is TaskStatus.FAILED


def test_resume_batch_uses_saved_model_after_default_model_changes(tmp_path):
    flow, client, requests, _clock, _run_dir = workflow_for(
        tmp_path, [{"task_id": "task_example", "status": "failed"}]
    )
    flow.provider_config = ProviderConfig(
        provider="aimaxhug", model="seedance-fast-2"
    )

    try:
        result = flow.resume_batch("KF1")
    finally:
        client.close()

    assert result["tasks"][0]["state"] == "finished"
    assert [request.method for request in requests] == ["GET"]


def test_resume_batch_reports_unknown_without_post_and_still_queries_known_id(tmp_path):
    flow, client, requests, _clock, _known_run = workflow_for(tmp_path, [
        {"task_id": "task_example", "status": "failed"},
    ])
    unknown_run = flow.store.create_run(
        "KF1", now=datetime(2099, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    ).run_dir
    flow.store.update(unknown_run, status=TaskStatus.APPROVED)
    (unknown_run / "workflow.json").write_text(json.dumps({
        "sku": "KF1",
        "stage": "creation_unknown",
        "generation_provider": "aimaxhug",
        "generation_model": "seedance2-0-pro-2",
    }), encoding="utf-8")

    try:
        result = flow.resume_batch("KF1")
    finally:
        client.close()

    assert result["ok"] is False
    assert any(item["state"] == "unknown_without_task_id" for item in result["tasks"])
    assert [request.method for request in requests] == ["GET"]


def test_provisional_result_alias_does_not_unlock_delivery_before_contract_confirmation(tmp_path, monkeypatch):
    flow, client, requests, clock, run_dir = workflow_for(tmp_path, [{
        "task_id": "task_example", "status": "completed",
        "urlWithoutWatermark": "https://cdn.example.com/result.mp4",
    }])
    monkeypatch.setattr(client, "download", lambda *a, **kw: pytest.fail("unverified schema cannot authorize delivery"))
    try:
        with pytest.raises(WorkflowError, match="结果合同"):
            flow.resume("KF1")
        assert len(requests) == 1
        assert not flow.paths.pending.exists()
    finally:
        client.close()


def test_saved_model_mismatch_blocks_before_network(tmp_path):
    flow, client, requests, clock, run_dir = workflow_for(tmp_path, [])
    data = json.loads((run_dir / "workflow.json").read_text(encoding="utf-8"))
    data["generation_model"] = "seedance-fast-2"
    (run_dir / "workflow.json").write_text(json.dumps(data), encoding="utf-8")
    try:
        with pytest.raises(WorkflowError, match="模型"):
            flow.resume("KF1")
        assert requests == []
    finally:
        client.close()
