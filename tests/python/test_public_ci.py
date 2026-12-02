"""Fork trust and fresh-root CI contracts, without network or forge writes."""
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def workflows():
    return {p.name: yaml.safe_load(p.read_text()) for p in (ROOT / '.github/workflows').glob('*.yml')}


APP_SECRET_WORKFLOWS = {'update-flake-lock.yml', 'update-astral-pins.yml', 'astral-automerge.yml'}
APP_TOKEN_ACTION = 'actions/create-github-app-token@bcd2ba49218906704ab6c1aa796996da409d3eb1'
APP_PRESENCE_CHECK = 'Require governed maintenance App credentials'


def assert_governed_app_secret_step(name, job, step):
    """Only the maintenance App ID/key, only to mint a token or prove presence."""
    assert name in APP_SECRET_WORKFLOWS
    referenced = set(re.findall(r'secrets\.([A-Za-z0-9_]+)', str(step)))
    assert referenced <= {'WSK_MAINTENANCE_APP_ID', 'WSK_MAINTENANCE_APP_PRIVATE_KEY'}
    assert step.get('uses') == APP_TOKEN_ACTION or step.get('name') == APP_PRESENCE_CHECK
    if step.get('name') == APP_PRESENCE_CHECK:
        assert 'secrets.' not in step['run']
    guard = job['if']
    assert "github.repository == 'jesuserro/workstationkit'" in guard
    assert "github.event.repository.default_branch == 'main'" in guard


def test_public_workflow_trust_boundaries():
    for name, w in workflows().items():
        assert not any(v == 'write' for v in w.get('permissions', {}).values())
        trigger = w.get('on', w.get(True))
        assert 'pull_request_target' not in trigger
        for job in w['jobs'].values():
            if 'write' in job.get('permissions', {}).values():
                guard = job['if']
                for clause in ("github.repository == 'jesuserro/workstationkit'", "github.ref == 'refs/heads/main'", "github.event.repository.default_branch == 'main'"):
                    assert clause in guard
                assert set(trigger) <= {'schedule', 'workflow_dispatch'}
                assert 'id-token' not in job['permissions']
            for step in job['steps']:
                if 'uses' in step:
                    assert re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40}', step['uses'])
                if step.get('uses', '').startswith('actions/checkout@'):
                    assert step['with']['persist-credentials'] is False
                if 'secrets.' in str(step):
                    assert_governed_app_secret_step(name, job, step)
                assert 'download-artifact' not in step.get('uses', '')
    ci = workflows()['test.yml']
    assert ci['permissions'] == {'contents': 'read'}
    assert ci.get('on', ci.get(True))['pull_request'] is None


def test_fork_and_non_default_refs_cannot_enter_updater_write_jobs():
    for name, w in workflows().items():
        for job in w['jobs'].values():
            if 'write' not in job.get('permissions', {}).values():
                continue
            guard = job['if']
            for repo, ref, default, expected in [
                ('someone/fork', 'refs/heads/main', 'main', False),
                ('jesuserro/workstationkit', 'refs/heads/untrusted', 'main', False),
                ('jesuserro/workstationkit', 'refs/heads/main', 'other', False),
                ('jesuserro/workstationkit', 'refs/heads/main', 'main', True),
            ]:
                expression = guard.replace('github.repository', repr(repo)).replace('github.ref', repr(ref)).replace('github.event.repository.default_branch', repr(default)).replace('&&', ' and ')
                assert eval(expression, {'__builtins__': {}}) is expected


def git(repo, *args):
    return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=Synthetic Contributor', '-c', 'user.email=contributor@example.invalid', '-C', str(repo), *args], text=True).strip()


@pytest.mark.parametrize('event', ['push', 'workflow_dispatch', 'pull_request'])
@pytest.mark.parametrize('path', ['flake.lock', 'nix/pkgs/astral-binaries.nix', 'config/profile', 'README.md'])
def test_root_and_fork_pr_path_detection(tmp_path, event, path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    (repo / 'README.md').write_text('synthetic root\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'synthetic root')
    base = git(repo, 'rev-parse', 'HEAD')
    # Test the no-parent fallback used by the closure forecast on initial push.
    fallback = subprocess.check_output(['bash', '-c', 'git rev-parse --verify HEAD^ 2>/dev/null || git rev-parse HEAD'], cwd=repo, text=True).strip()
    assert fallback == base
    if event == 'pull_request':
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text('synthetic PR change\n')
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', 'synthetic fork PR')
    steps = workflows()['test.yml']['jobs']['nix-validate']['steps']
    step = next(s for s in steps if s.get('id') == 'nix')
    output = tmp_path / 'output'
    subprocess.run(['bash', '-eu', '-c', step['run']], cwd=repo, env={**os.environ, 'EVENT': event, 'PR_BASE': base, 'RUNNER_TEMP': str(tmp_path), 'GITHUB_OUTPUT': str(output)}, check=True)
    expected = event != 'pull_request' or path != 'README.md'
    assert output.read_text() == f'changed={str(expected).lower()}\n'


def test_dispatched_multi_commit_forecast_uses_main_merge_base(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    (repo / 'file').write_text('root\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'synthetic root')
    base = git(repo, 'rev-parse', 'HEAD')
    git(repo, 'update-ref', 'refs/remotes/origin/main', base)
    for i in range(2):
        (repo / 'file').write_text(f'candidate {i}\n')
        git(repo, 'add', '.')
        git(repo, 'commit', '-qm', f'synthetic update {i}')
    step = next(s for s in workflows()['test.yml']['jobs']['nix-validate']['steps'] if s.get('name') == 'Closure forecast with candidate runtime membership')
    script = step['run'].split('git worktree add', 1)[0] + 'printf "%s" "$base"\n'
    output = subprocess.check_output(['bash', '-eu', '-c', script], cwd=repo, env={**os.environ, 'EVENT': 'workflow_dispatch', 'PR_BASE': '', 'RUNNER_TEMP': str(tmp_path), 'GITHUB_ENV': str(tmp_path / 'env')}, text=True)
    assert output == base
    assert output != git(repo, 'rev-parse', 'HEAD^')
