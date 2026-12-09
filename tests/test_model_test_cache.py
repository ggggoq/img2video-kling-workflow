import hashlib
import json
import os
from types import SimpleNamespace

import pytest
from PIL import Image

from kling_workflow.model_test_cache import PreflightCache


def test_hit_and_same_size_changed_bytes(tmp_path):
    path = tmp_path / 'input.bin'
    path.write_bytes(b'aaaa')
    cache = PreflightCache(tmp_path)
    calls = []

    def analyse(p):
        calls.append(p)
        return {'value': p.read_text()}

    def run():
        return cache.get_or_compute(path, scope='sku/group/model/role',
                                    analysis_version='v1', analyser=analyse)

    first = run()
    assert not first['cache_hit']
    assert run()['cache_hit']
    assert len(calls) == 1
    before = path.stat()
    path.write_bytes(b'bbbb')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    changed = run()
    assert not changed['cache_hit']
    assert changed['analysis'] == {'value': 'bbbb'}
    assert changed['file_sha256'] == hashlib.sha256(b'bbbb').hexdigest()
    assert changed['size_bytes'] == 4
    assert changed['elapsed_seconds'] >= 0


def test_image_key_isolation_and_metadata(tmp_path):
    path = tmp_path / 'image.png'
    Image.new('RGB', (256, 256)).save(path)
    original = path.read_bytes()
    cache = PreflightCache(tmp_path)
    def run(scope='sku/g/role', model='minimax-h3-2k', version='image-v1'):
        return cache.inspect_image(path, scope=scope, model=model, analysis_version=version)
    assert run()['analysis'] == dict(width=256, height=256, format='PNG', mode='RGB', frames=1)
    assert run()['cache_hit']
    assert not run(scope='other/g/role')['cache_hit']
    assert not run(model='other')['cache_hit']
    assert not run(version='v2')['cache_hit']
    assert path.read_bytes() == original


@pytest.mark.parametrize('size', [(256, 256), (5760, 256), (256, 5760)])
def test_valid_bounds(tmp_path, size):
    path = tmp_path / 'a.png'
    Image.new('L', size).save(path)
    assert PreflightCache(tmp_path).inspect_image(path, scope='s', model='minimax-h3-2k')['analysis']['width'] == size[0]


@pytest.mark.parametrize('size', [(255, 256), (256, 255), (5761, 256), (256, 5761)])
def test_invalid_bounds_only_apply_to_verified_model(tmp_path, size):
    path = tmp_path / 'a.png'
    Image.new('L', size).save(path)
    cache = PreflightCache(tmp_path)
    for _ in range(2):
        with pytest.raises(ValueError, match='256.*5760'):
            cache.inspect_image(path, scope='s', model='minimax-h3-2k')
    assert cache.inspect_image(path, scope='s', model='unknown')['analysis']['height'] == size[1]


@pytest.mark.parametrize('damage', ['json', 'checksum', 'key', 'schema'])
def test_corruption_rebuilds(tmp_path, damage):
    path = tmp_path / 'a'
    path.write_bytes(b'abc')
    cache = PreflightCache(tmp_path)
    def run():
        return cache.get_or_compute(path, scope='s', analysis_version='v', analyser=lambda p: {'n': 3})
    run()
    entry = next((tmp_path / '.model_tests/cache').glob('*.json'))
    if damage == 'json':
        entry.write_text('{')
    else:
        data = json.loads(entry.read_text())
        data[damage] = 'bad'
        entry.write_text(json.dumps(data))
    assert not run()['cache_hit']
    assert run()['cache_hit']


def test_bad_paths(tmp_path):
    root = tmp_path / 'project'
    root.mkdir()
    outside = tmp_path / 'outside'
    outside.write_bytes(b'x')
    cache = PreflightCache(root)
    for path in [outside, root / '..' / 'outside', root, root / 'missing']:
        with pytest.raises(ValueError):
            cache.get_or_compute(path, scope='s', analysis_version='v', analyser=lambda p: {})


def test_reparse_denied_without_windows_link_privilege(tmp_path, monkeypatch):
    path = tmp_path / 'a'
    path.write_bytes(b'x')
    cache = PreflightCache(tmp_path)
    original = type(path).lstat
    def lstat(p, *args, **kwargs):
        if p == path:
            return SimpleNamespace(st_mode=original(p).st_mode, st_file_attributes=0x400)
        return original(p, *args, **kwargs)
    monkeypatch.setattr(type(path), 'lstat', lstat)
    with pytest.raises(ValueError):
        cache.get_or_compute(path, scope='s', analysis_version='v', analyser=lambda p: {})


def test_mutation_during_analysis_is_not_cached(tmp_path):
    path = tmp_path / 'a'
    path.write_bytes(b'old')
    def mutate(p):
        p.write_bytes(b'new')
        return {}
    with pytest.raises(ValueError, match='changed'):
        PreflightCache(tmp_path).get_or_compute(path, scope='s', analysis_version='v', analyser=mutate)
    assert not list((tmp_path / '.model_tests/cache').glob('*.json'))


def test_cache_directory_reparse_denied(tmp_path, monkeypatch):
    path = tmp_path / 'a'
    path.write_bytes(b'x')
    cache = PreflightCache(tmp_path)
    folder = tmp_path / '.model_tests'
    folder.mkdir()
    original = type(path).lstat
    def lstat(p, *args, **kwargs):
        if p == folder:
            return SimpleNamespace(st_mode=original(p).st_mode, st_file_attributes=0x400)
        return original(p, *args, **kwargs)
    monkeypatch.setattr(type(path), 'lstat', lstat)
    with pytest.raises(ValueError):
        cache.get_or_compute(path, scope='s', analysis_version='v', analyser=lambda p: {})
    assert not (folder / 'cache').exists()


def test_relative_path_and_no_scope_disclosure(tmp_path):
    (tmp_path / 'a').write_bytes(b'x')
    result = PreflightCache(tmp_path).get_or_compute(
        type(tmp_path)('a'), scope='private-sku/group/model/role',
        analysis_version='v', analyser=lambda p: {'n': 1})
    assert set(result) == {'file_sha256', 'size_bytes', 'analysis', 'cache_hit', 'elapsed_seconds'}
    record = next((tmp_path / '.model_tests/cache').glob('*.json')).read_text()
    assert 'private-sku' not in record
    assert 'approval' not in record


def test_analyser_error_is_redacted(tmp_path):
    path = tmp_path / 'a'
    path.write_bytes(b'x')
    def fail(p):
        raise RuntimeError('sensitive-test-marker')
    with pytest.raises(ValueError) as error:
        PreflightCache(tmp_path).get_or_compute(path, scope='s', analysis_version='v', analyser=fail)
    assert 'sensitive-test-marker' not in str(error.value)


@pytest.mark.parametrize('kind', ['fake', 'truncated', 'animated', 'mime'])
def test_invalid_images(tmp_path, kind):
    path = tmp_path / 'a.png'
    if kind == 'fake':
        path.write_bytes(b'not an image')
    elif kind == 'animated':
        Image.new('RGB', (256, 256), 'red').save(path, format='GIF', save_all=True,
            append_images=[Image.new('RGB', (256, 256), 'blue')])
    elif kind == 'mime':
        Image.new('RGB', (256, 256)).save(path, format='JPEG')
    else:
        Image.new('RGB', (256, 256)).save(path)
        path.write_bytes(path.read_bytes()[:50])
    with pytest.raises(ValueError):
        PreflightCache(tmp_path).inspect_image(path, scope='s', model='other')
