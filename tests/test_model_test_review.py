from pathlib import Path
import hashlib
import json

import cv2
import numpy as np
import pytest
from PIL import Image

from kling_workflow import model_test_review as review
from kling_workflow.media_audio import AudioProbe


@pytest.fixture
def clip(tmp_path):
    source = tmp_path / 'source.mp4'
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*'mp4v'), 5, (720, 96))
    assert writer.isOpened()
    for index in range(5):
        writer.write(np.full((96, 720, 3), index * 40, dtype=np.uint8))
    writer.release()
    return source


def test_full_decode_preserves_source_and_keeps_human_pending(tmp_path, clip):
    before = clip.read_bytes(), clip.stat().st_mtime_ns
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run')
    assert result['status'] == 'technical_pass'
    assert result['human_review'] == 'pending'
    assert (result['width'], result['height'], result['decoded_frames']) == (720, 96, 5)
    assert result['duration_seconds'] == 1
    assert result['fps'] == 5
    assert result['sha256'] == hashlib.sha256(before[0]).hexdigest()
    assert (clip.read_bytes(), clip.stat().st_mtime_ns) == before
    assert len(result['frames']) == 3
    for frame in result['frames']:
        with Image.open(frame['path']) as image:
            assert image.size == (720, 96)
    assert Path(result['contact_sheet']).is_file()
    again = review.inspect_candidate(tmp_path, clip, tmp_path / 'run')
    assert again['contact_sheet'] != result['contact_sheet']


@pytest.mark.parametrize('policy,check', [
    ({'min_width': 721}, 'min_width'),
    ({'expected_duration_seconds': 2}, 'duration'),
    ({'expected_aspect_ratio': 1}, 'aspect_ratio'),
    ({'sample_times': [2]}, 'sample_times'),
    ({'require_audio': True}, 'audio'),
])
def test_technical_failures(tmp_path, clip, policy, check):
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run', policy=policy)
    assert result['status'] == 'technical_fail'
    assert result['checks'][check] in ('fail', 'unverified')
    assert result['human_review'] == 'pending'


def test_unknown_audio_fails_closed(tmp_path, clip, monkeypatch):
    monkeypatch.setattr(review, 'probe_audio', lambda path: AudioProbe('unknown'))
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run', policy={'require_audio': True})
    assert result['status'] == 'technical_fail'
    assert result['checks']['audio'] == 'unverified'


def test_requested_samples_use_sequential_decoded_frames(tmp_path, clip):
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run', policy={'sample_times': [0.2, 0.8]})
    assert [frame['frame_index'] for frame in result['frames']] == [1, 4]


def test_corrupt_and_missing_media(tmp_path):
    source = tmp_path / 'bad.mp4'
    source.write_bytes(b'local invalid media')
    assert review.inspect_candidate(tmp_path, source, tmp_path / 'run')['status'] == 'technical_fail'
    assert review.inspect_candidate(tmp_path, tmp_path / 'missing.mp4', tmp_path / 'run')['status'] == 'unavailable'


def test_rejects_paths_outside_project_without_writes(tmp_path, clip):
    root = tmp_path / 'project'
    root.mkdir()
    result = review.inspect_candidate(root, clip, root / 'run')
    assert result['status'] == 'unavailable'
    assert not (root / 'run').exists()
    result = review.inspect_candidate(root, root / 'missing.mp4', tmp_path / 'outside')
    assert result['status'] == 'unavailable'
    assert not (tmp_path / 'outside').exists()


def test_output_cannot_be_source_or_source_parent(tmp_path, clip):
    for output in (clip, clip.parent):
        result = review.inspect_candidate(tmp_path, clip, output)
        assert result['status'] == 'unavailable'
    assert sorted(p.name for p in tmp_path.iterdir()) == ['source.mp4']


def test_symlink_rejected(tmp_path, clip):
    link = tmp_path / 'link'
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip('symlink privilege unavailable')
    assert review.inspect_candidate(tmp_path, link / clip.name, tmp_path / 'run')['status'] == 'unavailable'
    with pytest.raises(ValueError):
        review.write_batch_report(link / 'run', {})


def test_report_whitelists_fields_and_never_approves(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    candidate = run / 'candidate.mp4'
    candidate.write_bytes(b'fake local fixture')
    state = {'run_id': 'run-1', 'status': 'completed', 'authorization': 'DO_NOT_SAVE', 'jobs': [{
        'key': 'job-1', 'provider': 'local', 'model': 'test-model', 'sku': 'SKU1',
        'version': 'v001', 'group_number': 1, 'state': 'downloaded', 'task_id': 'exact-task-123',
        'candidate_path': str(candidate), 'timings_seconds': {'total': 1.25, 'raw': 'DO_NOT_SAVE'},
        'params': {'duration_seconds': 1, 'prompt': 'DO_NOT_SAVE'},
        'preflight': {'status': 'passed', 'payload': 'DO_NOT_SAVE'},
        'review': {'status': 'technical_pass', 'human_review': 'approved', 'raw': 'DO_NOT_SAVE'},
        'error_category': 'https://invalid.example/?token=DO_NOT_SAVE',
        'download_url': 'https://invalid.example/DO_NOT_SAVE', 'error': 'DO_NOT_SAVE',
    }]}
    paths = review.write_batch_report(run, state)
    assert set(paths) == {'json', 'csv', 'markdown'}
    for path in paths.values():
        text = Path(path).read_text(encoding='utf-8')
        assert 'DO_NOT_SAVE' not in text
        assert 'https://' not in text
        assert 'exact-task-123' in text
        assert 'pending' in text
    saved = json.loads(Path(paths['json']).read_text(encoding='utf-8'))
    assert saved['jobs'][0]['review']['human_review'] == 'pending'
    assert saved['jobs'][0]['params'] == {'duration_seconds': 1}
    assert saved['jobs'][0]['timings_seconds'] == {'total': 1.25}
    again = review.write_batch_report(run, state)
    assert set(paths.values()).isdisjoint(again.values())
    assert candidate.read_bytes() == b'fake local fixture'


def test_report_rejects_traversal_and_unsafe_candidate(tmp_path):
    with pytest.raises(ValueError):
        review.write_batch_report(tmp_path / 'x' / '..' / 'escape', {})
    paths = review.write_batch_report(tmp_path / 'run', {'jobs': [{
        'model': '=FORMULA()', 'candidate_path': '../private', 'task_id': 'Bearer secret',
    }]})
    text = Path(paths['json']).read_text(encoding='utf-8')
    assert 'private' not in text and 'FORMULA' not in text and 'secret' not in text


def test_truncated_decode_is_not_passed(tmp_path, clip, monkeypatch):
    original = cv2.VideoCapture

    class TruncatedCapture:
        def __init__(self, path):
            self.capture = original(path)
            self.reads = 0

        def __getattr__(self, name):
            return getattr(self.capture, name)

        def read(self):
            self.reads += 1
            return (False, None) if self.reads == 4 else self.capture.read()

    monkeypatch.setattr(review.cv2, 'VideoCapture', TruncatedCapture)
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run')
    assert result['decoded_frames'] == 3
    assert result['status'] == 'technical_fail'
    assert result['checks']['full_decode'] == 'fail'


def test_reparse_attribute_blocks_source_and_output(tmp_path, clip, monkeypatch):
    from types import SimpleNamespace
    original = Path.lstat
    marked = tmp_path / 'junction'
    marked.mkdir()

    def lstat(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if path == marked:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    monkeypatch.setattr(Path, 'lstat', lstat)
    result = review.inspect_candidate(tmp_path, clip, marked / 'output')
    assert result['status'] == 'unavailable'
    assert list(marked.iterdir()) == []
    with pytest.raises(ValueError):
        review.write_batch_report(marked, {})


@pytest.mark.parametrize('policy', [{'min_width': True}, {'require_audio': 'false'},
                                   {'expected_duration_seconds': float('nan')},
                                   {'sample_times': [-1]}, {'unknown': 1}])
def test_invalid_policy_fails_without_artifacts(tmp_path, clip, policy):
    result = review.inspect_candidate(tmp_path, clip, tmp_path / 'run', policy=policy)
    assert result['status'] == 'technical_fail'
    assert result['checks']['policy'] == 'fail'
    assert not (tmp_path / 'run').exists()


def test_report_candidate_cannot_inject_csv_formula(tmp_path):
    candidate = tmp_path / '=formula.mp4'
    candidate.write_bytes(b'fake')
    paths = review.write_batch_report(tmp_path, {'jobs': [{'candidate_path': str(candidate)}]})
    assert '=formula' not in Path(paths['csv']).read_text(encoding='utf-8')


def test_report_preserves_runner_timings_and_safe_preflight(tmp_path):
    timings = {'preparation': 1, 'submission': 2, 'query_download': 3,
               'polling_wait': 4, 'technical_review': 5, 'total': 15}
    paths = review.write_batch_report(tmp_path / 'run', {'jobs': [{
        'timings_seconds': timings,
        'preflight': {'cache_hits': 2, 'cache_checks': 3, 'paid_ready': True,
                      'fingerprint': 'DO_NOT_PERSIST_BINDING'},
    }]})
    data = json.loads(Path(paths['json']).read_text(encoding='utf-8'))
    assert data['jobs'][0]['timings_seconds'] == timings
    assert data['jobs'][0]['preflight'] == {
        'status': 'prepared', 'cache_hits': 2, 'cache_checks': 3, 'paid_ready': True}
    for path in paths.values():
        text = Path(path).read_text(encoding='utf-8')
        assert 'DO_NOT_PERSIST_BINDING' not in text and 'fingerprint' not in text
        assert all(name in text for name in timings)


@pytest.mark.parametrize('invalid', [True, False, '2', -1, float('nan'),
                                    float('inf'), float('-inf'), None, {'raw': 2}])
def test_report_omits_invalid_cache_counts_and_timings(tmp_path, invalid):
    paths = review.write_batch_report(tmp_path / 'run', {'jobs': [{
        'timings_seconds': {'polling_wait': invalid},
        'preflight': {'status': 'blocked', 'cache_hits': invalid,
                      'cache_checks': invalid, 'paid_ready': False},
    }]})
    data = json.loads(Path(paths['json']).read_text(encoding='utf-8'))['jobs'][0]
    assert data['timings_seconds'] == {}
    assert data['preflight'] == {'status': 'blocked', 'paid_ready': False}


@pytest.mark.parametrize('invalid', [0, 1, 'true', 'false', None, {}, []])
def test_report_paid_ready_requires_actual_bool(tmp_path, invalid):
    paths = review.write_batch_report(tmp_path / 'run', {'jobs': [{
        'preflight': {'cache_hits': 0, 'cache_checks': 2.0, 'paid_ready': invalid},
    }]})
    data = json.loads(Path(paths['json']).read_text(encoding='utf-8'))['jobs'][0]
    assert data['preflight'] == {'status': 'prepared', 'cache_hits': 0, 'cache_checks': 2.0}
