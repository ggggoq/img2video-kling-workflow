import json

import pytest

from kling_workflow.processing_log import ProcessingLog


def test_processing_log_api_rejects_prompt_hash_and_never_serializes_it(tmp_path):
    log = ProcessingLog.start(
        tmp_path, command="run", network_mode="offline", paid_authorization_present=False
    )
    path = log.path
    try:
        with pytest.raises(TypeError):
            log.record_step(
                model="local", role="download", reason="本地复核",
                result="pending", evidence="SHA 已核对", prompt_sha256="a" * 64,
            )
        log.record_step(
            model="local", role="download", reason="本地复核",
            result="pending", evidence="SHA 已核对",
        )
    finally:
        log.finish(status="success", exit_code=0)
    assert "prompt_sha256" not in path.read_text(encoding="utf-8")
    assert all("prompt_sha256" not in row for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()))


def test_processing_log_tracks_serial_paid_tasks_in_one_batch(tmp_path):
    log = ProcessingLog.start(
        tmp_path, command="minimax-batch-submit", sku="JF96463785", version="v001",
        network_mode="paid", paid_authorization_present=True,
    )
    log.set_paid_creation_status("creation_unknown")
    log.set_paid_creation_status("task_known")
    log.set_paid_creation_status("creation_unknown")
    log.set_paid_creation_status("task_known")
    path = log.path
    log.finish(status="success", exit_code=0)

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["paid_creation_status"] == "task_known"
