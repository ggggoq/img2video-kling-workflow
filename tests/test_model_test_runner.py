import threading
import time
import json

import pytest

from kling_workflow.model_test_runner import BatchRunner, BatchError


class Adapter:
    def __init__(self, *, ready=True, unknown=False):
        self.ready = ready
        self.unknown = unknown
        self.fingerprint = 'a' * 64
        self.posts = 0
        self.queries = []

    def preflight(self, job):
        return {'fingerprint': self.fingerprint, 'paid_ready': self.ready, 'cache_hits': 1}

    def submit(self, job, *, paid_confirmation):
        assert paid_confirmation is True
        self.posts += 1
        if self.unknown:
            return {'state': 'creation_unknown'}
        return {'state': 'task_known', 'task_id': 'task_' + job['key']}

    def resume(self, job):
        self.queries.append(job.get('task_id'))
        return {'state': 'remote_failed', 'task_id': 'task_' + job['key']}


def plan(n=1, concurrency=1):
    return {'schema_version': 1, 'max_concurrency': concurrency,
            'poll_interval_seconds': .05, 'poll_timeout_seconds': 1,
            'jobs': [{'key': f'j{i}', 'provider': 'minimax', 'sku': 'JF',
                      'version': f'v{i:03}', 'model': 'minimax-h3-2k',
                      'manifest': f'm{i}.json'} for i in range(n)]}


def runner(tmp_path, adapter):
    return BatchRunner(tmp_path, adapter_factory=lambda _: adapter, sleep=lambda _: None)


def test_all_approvals_checked_before_any_post(tmp_path):
    a = Adapter(ready=False)
    r = runner(tmp_path, a)
    s = r.prepare(plan(2))
    with pytest.raises(BatchError):
        r.run(s['run_id'], confirm_paid_request=True)
    assert a.posts == 0


def test_changed_binding_blocks_whole_batch(tmp_path):
    a = Adapter()
    r = runner(tmp_path, a)
    s = r.prepare(plan())
    a.fingerprint = 'b' * 64
    with pytest.raises(BatchError):
        r.run(s['run_id'], confirm_paid_request=True)
    assert a.posts == 0


def test_once_and_resume_never_posts(tmp_path):
    a = Adapter()
    r = runner(tmp_path, a)
    s = r.prepare(plan())
    s = r.run(s['run_id'], confirm_paid_request=True)
    assert a.posts == 1 and a.queries == ['task_j0']
    r.run(s['run_id'], confirm_paid_request=True)
    r.resume(s['run_id'])
    assert a.posts == 1


def test_unknown_stops_not_started_jobs(tmp_path):
    a = Adapter(unknown=True)
    r = runner(tmp_path, a)
    s = r.prepare(plan(3))
    s = r.run(s['run_id'], confirm_paid_request=True)
    assert a.posts == 1
    assert [x['state'] for x in s['jobs']] == ['creation_unknown', 'not_started', 'not_started']
    assert s['status'] == 'needs_attention'


def test_unique_runs_duplicate_identity_and_no_implicit_authority(tmp_path):
    a = Adapter()
    r = runner(tmp_path, a)
    one, two = r.prepare(plan()), r.prepare(plan())
    assert one['run_id'] != two['run_id']
    with pytest.raises(BatchError):
        r.run(one['run_id'], confirm_paid_request=False)
    bad = plan(2)
    bad['jobs'][1]['version'] = 'v000'
    with pytest.raises(BatchError):
        r.prepare(bad)
    assert a.posts == 0


def test_concurrency_two_and_submitting_saved_before_call(tmp_path):
    a = Adapter()
    r = runner(tmp_path, a)
    original = a.submit
    active = maximum = 0
    lock = threading.Lock()
    barrier = threading.Barrier(2)
    s = r.prepare(plan(2, 2))

    def submit(job, **kwargs):
        nonlocal active, maximum
        disk = r.status(s['run_id'])
        assert next(j for j in disk['jobs'] if j['key'] == job['key'])['state'] == 'submitting'
        with lock:
            active += 1
            maximum = max(active, maximum)
        barrier.wait(timeout=3)
        time.sleep(.01)
        value = original(job, **kwargs)
        with lock:
            active -= 1
        return value

    a.submit = submit
    r.run(s['run_id'], confirm_paid_request=True)
    assert maximum == 2 and a.posts == 2


def test_resume_unknown_recovers_registered_task_without_post(tmp_path):
    a = Adapter(unknown=True)
    r = runner(tmp_path, a)
    s = r.run(r.prepare(plan())['run_id'], confirm_paid_request=True)
    r.resume(s['run_id'])
    assert a.posts == 1 and a.queries == [None]


def test_safe_failure_and_path_escape(tmp_path):
    a = Adapter()
    a.submit = lambda *args, **kw: (_ for _ in ()).throw(RuntimeError('Bearer secret https://private?token=x'))
    r = runner(tmp_path, a)
    s = r.run(r.prepare(plan())['run_id'], confirm_paid_request=True)
    assert 'Bearer' not in str(s) and 'https://' not in str(s)
    with pytest.raises(BatchError):
        r.status('../escape')


@pytest.mark.parametrize('policy', [
    {'min_width': False}, {'require_audio': 'yes'},
    {'expected_aspect_ratio': '9:16'}, {'expected_duration_seconds': -1},
    {'sample_times': []}, {'sample_times': [float('nan')]},
])
def test_invalid_review_policy_rejected_before_prepare_or_post(tmp_path, policy):
    a = Adapter()
    r = runner(tmp_path, a)
    value = plan()
    value['jobs'][0]['review_policy'] = policy
    with pytest.raises(BatchError):
        r.prepare(value)
    assert a.posts == 0


def test_resume_after_process_crash_never_creates(tmp_path):
    a = Adapter()
    r = runner(tmp_path, a)
    state = r.prepare(plan())
    state['jobs'][0]['state'] = 'submitting'
    path = tmp_path / '.model_tests' / 'runs' / state['run_id'] / 'state.json'
    path.write_text(json.dumps(state), encoding='utf-8')
    restored = runner(tmp_path, a).run(state['run_id'], confirm_paid_request=True)
    assert a.posts == 0 and a.queries == [None]
    assert restored['jobs'][0]['state'] == 'remote_failed'


def test_conflicting_executor_rejected(tmp_path):
    from kling_workflow.model_test_runner import _run_lock
    a = Adapter()
    r = runner(tmp_path, a)
    state = r.prepare(plan())
    directory = tmp_path / '.model_tests' / 'runs' / state['run_id']
    with _run_lock(tmp_path, directory):
        with pytest.raises(BatchError):
            runner(tmp_path, a).run(state['run_id'], confirm_paid_request=True)
    assert a.posts == 0


def test_stage_timing_binding_cache_and_candidate_handoff(tmp_path, monkeypatch):
    from kling_workflow import model_test_review
    a = Adapter()
    clock = [0.0]
    def advance(value):
        clock[0] += value
    a.preflight = lambda job: {'fingerprint': a.fingerprint, 'paid_ready': True,
        'cache_hits': [{'cache_hit': True}, {'cache_hit': False}],
        'params': {'duration_seconds': 10, 'aspect_ratio': '9:16'}}
    original = a.submit
    def submit(job, **kwargs):
        assert job['expected_preflight_fingerprint'] == a.fingerprint
        return original(job, **kwargs)
    a.submit = submit
    source = tmp_path / 'native-candidate.mp4'
    source.write_bytes(b'fixture for copy; decoder is tested separately')
    def resume(job):
        advance(3)
        return {'state': 'candidate_pending_review', 'task_id': 'task_j0', 'candidate_path': source.name}
    a.resume = resume
    def inspect(root, path, output, **kwargs):
        assert path.read_bytes() == source.read_bytes()
        advance(5)
        return {'status': 'technical_pass', 'human_review': 'pending'}
    monkeypatch.setattr(model_test_review, 'inspect_candidate', inspect)
    r = BatchRunner(tmp_path, adapter_factory=lambda _: a, sleep=advance, monotonic=lambda: clock[0])
    state = r.run(r.prepare(plan())['run_id'], confirm_paid_request=True)
    job = state['jobs'][0]
    assert job['state'] == 'awaiting_review' and job['human_review'] == 'pending'
    assert job['preflight']['cache_hits'] == 1 and job['preflight']['cache_checks'] == 2
    assert job['timings_seconds'] == {'preparation': 0, 'submission': 0,
        'query_download': 3, 'polling_wait': .05, 'technical_review': 5, 'total': 8.05}
    from pathlib import Path
    report = json.loads(Path(state['reports']['json']).read_text(encoding='utf-8'))
    assert report['jobs'][0]['params'] == {'duration_seconds': 10, 'aspect_ratio': '9:16'}
    assert report['jobs'][0]['candidate_path']
    assert a.posts == 1


@pytest.mark.parametrize('remote', ['technical_validation_failed', 'identity_mismatch', 'remote_completed_no_media'])
def test_native_failure_cannot_be_promoted_by_candidate_path(tmp_path, monkeypatch, remote):
    a = Adapter()
    a.resume = lambda job: {'state': remote, 'task_id': 'task_j0', 'candidate_path': 'anything.mp4'}
    r = runner(tmp_path, a)
    inspected = []
    monkeypatch.setattr(r, '_review', lambda *args: inspected.append(True))
    state = r.run(r.prepare(plan())['run_id'], confirm_paid_request=True)
    assert not inspected
    assert state['jobs'][0]['state'] == 'needs_attention'
    assert state['jobs'][0]['error_category'] == remote


def test_worker_persistence_error_immediately_stops_queued_creates(tmp_path, monkeypatch):
    a = Adapter()
    r = runner(tmp_path, a)
    state = r.prepare(plan(3, 2))
    persisted = r._persist
    failed = threading.Event()
    posted = []
    def persist(directory, current):
        second = current['jobs'][1]
        if second.get('task_id') and not failed.is_set():
            failed.set()
            raise OSError('injected transient write failure')
        return persisted(directory, current)
    def submit(job, **kwargs):
        posted.append(job['key'])
        if job['key'] == 'j0':
            assert failed.wait(3)
            # Keep the first future active while the failed worker picks up j2.
            time.sleep(.1)
        return {'state': 'task_known', 'task_id': 'task_' + job['key']}
    monkeypatch.setattr(r, '_persist', persist)
    a.submit = submit
    final = r.run(state['run_id'], confirm_paid_request=True)
    assert set(posted) == {'j0', 'j1'}
    assert final['jobs'][2]['state'] == 'not_started'


def test_candidate_review_unavailable_can_resume_without_post(tmp_path, monkeypatch):
    a = Adapter()
    a.resume = lambda job: {'state': 'candidate_pending_review', 'task_id': 'task_j0', 'candidate_path': 'later.mp4'}
    r = runner(tmp_path, a)
    state = r.run(r.prepare(plan())['run_id'], confirm_paid_request=True)
    assert state['jobs'][0]['error_category'] == 'candidate_review_unavailable'
    inspections = []
    def inspect(directory, job, item, candidate, persist):
        inspections.append(candidate)
        persist(item, state='awaiting_review', error_category=None)
    monkeypatch.setattr(r, '_review', inspect)
    final = r.resume(state['run_id'])
    assert len(inspections) == 1 and a.posts == 1
    assert final['jobs'][0]['state'] == 'awaiting_review'
