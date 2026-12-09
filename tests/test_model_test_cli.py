import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from kling_workflow import model_test_cli as cli


RUN_ID = 'r20261105T120000-0123456789abcdef'
MARKER = 'Bearer sensitive-fixture https://invalid.example/?token=fixture'


class FakeRunner:
    calls = []

    def __init__(self, root):
        self.root = root
        self.calls.append(('init', root))

    def result(self):
        return {'run_id': RUN_ID, 'status': 'prepared', 'prompt_sha256': 'a' * 64,
                'inputs': MARKER, 'jobs': [{'key': 'job-1', 'model': 'minimax-h3-2k',
                'state': 'prepared', 'task_id': 'task-1', 'candidate_path': MARKER,
                'error': MARKER}], 'reports': {'json': MARKER}}

    def prepare(self, plan):
        self.calls.append(('prepare', plan))
        return self.result()

    def run(self, run_id, *, confirm_paid_request=False):
        self.calls.append(('run', run_id, confirm_paid_request))
        return self.result()

    def resume(self, run_id):
        self.calls.append(('resume', run_id))
        return self.result()

    def status(self, run_id):
        self.calls.append(('status', run_id))
        return self.result()


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    FakeRunner.calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('KLING_WORKFLOW_PROJECT_ROOT', raising=False)


def logs(root):
    files = list((root / '06_处理日志').glob('*.jsonl'))
    assert len(files) == 1
    return [json.loads(line) for line in files[0].read_text(encoding='utf-8').splitlines()]


@pytest.mark.parametrize('args,operation,mode', [
    (['prepare', '--plan', '中文 计划.json'], 'prepare', 'offline'),
    (['--plan', '中文 计划.json'], 'prepare', 'offline'),
    (['run', '--run-id', RUN_ID, '--confirm-paid-request'], 'run', 'paid'),
    (['resume', '--run-id', RUN_ID], 'resume', 'read_only'),
    (['status', '--run-id', RUN_ID], 'status', 'offline'),
])
def test_dispatch_and_safe_log(args, operation, mode, tmp_path, capsys):
    assert cli.main(args, runner_factory=FakeRunner) == 0
    assert FakeRunner.calls[1][0] == operation
    if operation == 'run':
        assert FakeRunner.calls[1][2] is True
    output = capsys.readouterr()
    assert MARKER not in output.out + output.err
    assert 'a' * 64 not in output.out
    summary = json.loads(output.out)
    assert summary['run_id'] == RUN_ID
    assert summary['jobs'][0]['task_id'] == 'task-1'
    records = logs(tmp_path)
    assert records[0]['network_mode'] == mode
    assert records[-1]['status'] == 'success'
    assert MARKER not in json.dumps(records)
    assert 'prompt_sha256' not in json.dumps(records)


@pytest.mark.parametrize('args', [[], ['run', '--run-id', RUN_ID],
    ['resume', '--run-id', RUN_ID, '--confirm-paid-request'],
    ['prepare', '--plan', 'x', '--confirm-paid-request'],
    ['status', '--run-id', MARKER], ['bad-' + MARKER],
    ['prepare', '--unknown', MARKER], ['--project-root'],
    ['run', '--run-id', RUN_ID, '--confirm-paid-req']])
def test_refusal_has_log_and_zero_runner_calls(args, tmp_path, capsys):
    assert cli.main(args, runner_factory=FakeRunner) == 2
    assert FakeRunner.calls == []
    output = capsys.readouterr()
    assert MARKER not in output.out + output.err
    assert logs(tmp_path)[-1]['status'] == 'refused'


def test_exception_and_incidental_output_redacted(tmp_path, capsys):
    class Broken(FakeRunner):
        def prepare(self, plan):
            print(MARKER)
            raise RuntimeError(MARKER)
    assert cli.main(['prepare', '--plan', 'x'], runner_factory=Broken) == 1
    output = capsys.readouterr()
    assert MARKER not in output.out + output.err
    assert logs(tmp_path)[-1]['status'] == 'failure'


@pytest.mark.parametrize('position', ['before', 'after', 'env'])
def test_project_root(tmp_path, monkeypatch, position):
    root = tmp_path / '中文 项目'
    root.mkdir()
    args = ['status', '--run-id', RUN_ID]
    if position == 'env':
        monkeypatch.setenv('KLING_WORKFLOW_PROJECT_ROOT', str(root))
    elif position == 'before':
        args = ['--project-root', str(root)] + args
    else:
        monkeypatch.setenv('KLING_WORKFLOW_PROJECT_ROOT', str(tmp_path / 'missing'))
        args += ['--project-root', str(root)]
    assert cli.main(args, runner_factory=FakeRunner) == 0
    assert FakeRunner.calls[0] == ('init', root.resolve())
    assert logs(root)[-1]['exit_code'] == 0


def test_providers_no_runner(tmp_path, capsys):
    assert cli.main(['providers'], runner_factory=FakeRunner,
                    provider_registry=lambda: ['minimax', 'muse', 'omni', MARKER]) == 0
    assert FakeRunner.calls == []
    assert json.loads(capsys.readouterr().out)['providers'] == ['minimax', 'muse', 'omni']
    assert logs(tmp_path)[0]['network_mode'] == 'offline'


def test_unwritable_audit_blocks_dispatch(tmp_path, capsys):
    (tmp_path / '06_处理日志').write_text('occupied')
    assert cli.main(['run', '--run-id', RUN_ID, '--confirm-paid-request'], runner_factory=FakeRunner) == 1
    assert not FakeRunner.calls
    assert 'Traceback' not in capsys.readouterr().err


def test_invalid_root_audited_in_cwd_without_dispatch(tmp_path, capsys):
    assert cli.main(['--project-root', str(tmp_path / 'missing'), 'providers'],
                    runner_factory=FakeRunner) == 2
    assert not FakeRunner.calls
    assert logs(tmp_path)[-1]['status'] == 'refused'
    assert 'missing' not in capsys.readouterr().err


@pytest.mark.parametrize('interrupt,code,outcome', [(False, 1, 'failure'), (True, 130, 'cancelled')])
def test_paid_exception_never_retries_and_finishes_log(tmp_path, capsys, interrupt, code, outcome):
    class Broken(FakeRunner):
        def run(self, run_id, *, confirm_paid_request=False):
            self.calls.append(('run', run_id, confirm_paid_request))
            if interrupt:
                raise KeyboardInterrupt()
            raise RuntimeError(MARKER)
    assert cli.main(['run', '--run-id', RUN_ID, '--confirm-paid-request'], runner_factory=Broken) == code
    assert [c[0] for c in FakeRunner.calls] == ['init', 'run']
    records = logs(tmp_path)
    assert records[0]['paid_authorization_present'] is True
    assert records[-1]['status'] == outcome
    assert MARKER not in capsys.readouterr().err + json.dumps(records)


def test_failure_state_is_nonzero_and_logged(tmp_path, capsys):
    class Failed(FakeRunner):
        def result(self):
            result = super().result()
            result['status'] = 'needs_attention'
            return result
    assert cli.main(['resume', '--run-id', RUN_ID], runner_factory=Failed) == 1
    assert [c[0] for c in FakeRunner.calls] == ['init', 'resume']
    assert logs(tmp_path)[-1]['status'] == 'failure'
    assert json.loads(capsys.readouterr().out)['status'] == 'needs_attention'


def test_safe_paths_and_untrusted_state(tmp_path, capsys):
    run = tmp_path / '.model_tests' / 'runs' / RUN_ID
    run.mkdir(parents=True)
    candidate = run / 'jobs' / 'job-1' / 'candidate-abcd.mp4'
    report = run / 'report-abc' / 'summary.json'
    class Paths(FakeRunner):
        def result(self):
            result = super().result()
            result['jobs'][0]['candidate_path'] = str(candidate)
            result['reports'] = {'json': str(report), 'raw': MARKER}
            result['jobs'].append({'key': MARKER, 'model': 'a' * 64, 'state': MARKER, 'task_id': MARKER})
            return result
    assert cli.main(['status', '--run-id', RUN_ID], runner_factory=Paths) == 0
    out = capsys.readouterr().out
    assert MARKER not in out and 'a' * 64 not in out
    result = json.loads(out)
    assert result['jobs'][0]['candidate_path'] == str(candidate)
    assert result['reports']['json'] == str(report)


@pytest.mark.parametrize('length', [128, 129, 180, 181])
def test_task_id_has_independent_180_limit(tmp_path, capsys, length):
    class LongID(FakeRunner):
        def result(self):
            result = super().result()
            result['jobs'][0].update(task_id='t' * length, model='m' * 129, key='k' * 129)
            return result
    assert cli.main(['status', '--run-id', RUN_ID], runner_factory=LongID) == 0
    job = json.loads(capsys.readouterr().out)['jobs'][0]
    assert job['task_id'] == ('t' * length if length <= 180 else None)
    assert job['model'] is None and job['key'] is None


@pytest.mark.parametrize('ready,hits,checks,seconds', [
    (False, 0, 4, 0), (True, 3, 4, 1.25),
    ('true', True, -1, float('inf')), (1, 1.5, '4', float('nan')),
    (None, None, False, -1), (False, 0, 0, True),
])
def test_safe_preflight_summary(tmp_path, capsys, ready, hits, checks, seconds):
    class Preflight(FakeRunner):
        def result(self):
            result = super().result()
            result['jobs'][0].update(
                preflight={'paid_ready': ready, 'cache_hits': hits, 'cache_checks': checks,
                           'fingerprint': 'f' * 64}, timings_seconds={'preparation': seconds})
            return result
    assert cli.main(['prepare', '--plan', 'draft.json'], runner_factory=Preflight) == 0
    output = capsys.readouterr().out
    job = json.loads(output)['jobs'][0]
    assert job['preflight'] == {
        'paid_ready': ready is True,
        'cache_hits': hits if type(hits) is int and hits >= 0 else 0,
        'cache_checks': checks if type(checks) is int and checks >= 0 else 0}
    if type(seconds) in (int, float) and seconds in (0, 1.25):
        assert job['preparation_seconds'] == seconds
    else:
        assert 'preparation_seconds' not in job
    assert 'fingerprint' not in output and 'f' * 64 not in output


def test_real_launcher_providers_external_cwd_network_blocked(tmp_path):
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        pytest.skip('PowerShell unavailable')
    # Only a network audit guard is injected; the CLI and registry come from
    # the project's real editable venv, not a fake package or source path.
    guard = tmp_path / 'audit_guard'
    guard.mkdir()
    evidence = tmp_path / 'network_audit.txt'
    (guard / 'sitecustomize.py').write_text(
        'import sys\nfrom pathlib import Path\n'
        f'evidence = Path({str(evidence)!r})\n'
        'evidence.write_text("installed\\n")\n'
        'def audit(event, args):\n'
        '    if event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto", "socket.sendmsg"):\n'
        '        with evidence.open("a") as stream: stream.write("blocked\\n")\n'
        '        raise RuntimeError("network forbidden in local verification")\n'
        'sys.addaudithook(audit)\n', encoding='utf-8')
    launcher = Path(__file__).resolve().parents[1] / '04系统配置' / '运行模型测试.ps1'
    env = dict(os.environ, PYTHONPATH=str(guard))
    env.pop('KLING_WORKFLOW_PROJECT_ROOT', None)
    result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-File', str(launcher),
        '-Command', 'providers', '-ProjectRoot', str(tmp_path)], cwd=tmp_path,
        env=env, capture_output=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {'providers': ['minimax', 'muse', 'omni']}
    assert evidence.read_text() == 'installed\n'
    records = logs(tmp_path)
    assert records[0]['network_mode'] == 'offline'
    assert records[-1]['status'] == 'success'


@pytest.mark.parametrize('command,extra,expected', [
    ('prepare', ['-Plan', '中文 空格计划.json'], ['--plan', '中文 空格计划.json']),
    ('resume', ['-RunId', RUN_ID, '-ConfirmPaidRequest'], ['--run-id', RUN_ID, '--confirm-paid-request']),
])
def test_launcher_unicode_arguments_and_exit_code(tmp_path, command, extra, expected):
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        pytest.skip('PowerShell unavailable')
    package = tmp_path / 'kling_workflow'
    package.mkdir()
    (package / '__init__.py').write_text('')
    (package / 'model_test_cli.py').write_text(
        'import json,sys\nprint(json.dumps(sys.argv[1:],ensure_ascii=False))\nprint("fixed failure",file=sys.stderr)\nsys.exit(7)\n', encoding='utf-8')
    launcher = Path(__file__).resolve().parents[1] / '04系统配置' / '运行模型测试.ps1'
    env = dict(os.environ, PYTHONPATH=str(tmp_path))
    result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-File', str(launcher),
        '-Command', command, '-ProjectRoot', str(tmp_path), *extra],
        env=env, capture_output=True, encoding='utf-8')
    assert result.returncode == 7
    assert json.loads(result.stdout) == ['--project-root', str(tmp_path), command, *expected]
