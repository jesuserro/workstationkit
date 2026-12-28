"""Fork trust and fresh-root CI contracts, without network or forge writes."""
import json
import os
import re
import runpy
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


# The only approved reusable-workflow caller: an exact document, compared whole,
# so any added key, trigger, permission, secret, step or ref change falls back to
# the generic checks below and fails.
MAIN_GUARD = ("github.repository == 'jesuserro/workstationkit' && github.ref == 'refs/heads/main'"
              " && github.event.repository.default_branch == 'main'")
APPROVED_REUSABLE_CALLERS = {
    'hec-wake.yml': {
        'name': 'HEC wake',
        True: {'workflow_run': {'workflows': ['test'], 'types': ['completed']}},
        'permissions': {},
        'jobs': {'notify': {
            'if': MAIN_GUARD,
            'permissions': {'actions': 'read', 'pull-requests': 'write'},
            'uses': 'jesuserro/devxkit/.github/workflows/hec-wake-notify.yml@a303d7eca536eb4d54a02e76391935bc6e55f5d4',
            'with': {'workflow_name': 'test'},
        }},
    },
}


def is_approved_reusable_caller(name, workflow):
    return name in APPROVED_REUSABLE_CALLERS and workflow == APPROVED_REUSABLE_CALLERS[name]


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
        approved_caller = is_approved_reusable_caller(name, w)
        for job in w['jobs'].values():
            if 'write' in job.get('permissions', {}).values():
                guard = job['if']
                for clause in ("github.repository == 'jesuserro/workstationkit'", "github.ref == 'refs/heads/main'", "github.event.repository.default_branch == 'main'"):
                    assert clause in guard
                if approved_caller:
                    continue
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
    sentinel = ci['jobs']['main-sentinel']
    assert sentinel['permissions'] == {'contents': 'read', 'actions': 'read', 'pull-requests': 'read'}
    assert sentinel['if'] == "github.event_name == 'push'"
    assert [step['run'] for step in sentinel['steps'] if 'run' in step] == [
        'python3 scripts/ci_main_integration.py',
        'nix develop --command make ai-mcp-governance',
        'nix develop --command make test-ci-main',
    ]
    for job in ci['jobs'].values():
        assert job['steps'][0]['with']['ref'] == '${{ github.sha }}'
    assert [step['name'] for step in sentinel['steps'] if 'GH_TOKEN' in step.get('env', {})] == [
        'Verify completed PR integration',
    ]


@pytest.mark.parametrize('event, result, reuse, docs, cancelled, expected', [
    ('pull_request', 'skipped', '', '', False, (True, True)),
    ('workflow_dispatch', 'skipped', '', '', False, (True, True)),
    ('push', 'success', 'true', 'false', False, (False, False)),
    ('push', 'success', 'false', 'false', False, (True, True)),
    ('push', 'success', '', '', False, (True, True)),
    ('push', 'failure', 'true', 'false', False, (True, True)),
    ('push', 'success', 'false', 'false', True, (False, False)),
    # Docs-only not-applicable only ever suppresses nix-validate, never validate.
    ('push', 'success', 'false', 'true', False, (True, False)),
    ('push', 'failure', 'false', 'true', False, (True, True)),
    ('push', 'success', 'false', '', False, (True, True)),
    ('pull_request', 'skipped', '', 'true', False, (True, True)),
    ('workflow_dispatch', 'skipped', '', 'true', False, (True, True)),
])
def test_required_job_routing(event, result, reuse, docs, cancelled, expected):
    jobs = workflows()['test.yml']['jobs']
    for index, name in enumerate(['validate', 'nix-validate']):
        job = jobs[name]
        assert job['needs'] == 'main-sentinel'
        expression = job['if']
        for token, value in {
            '!cancelled()': not cancelled,
            'github.event_name': event,
            'needs.main-sentinel.result': result,
            'needs.main-sentinel.outputs.reuse_validate': 'true' if index else reuse,
            'needs.main-sentinel.outputs.reuse_nix': reuse,
            'needs.main-sentinel.outputs.nix_docs_not_applicable': docs,
        }.items():
            expression = expression.replace(token, repr(value))
        assert 'needs.' not in expression
        expression = expression.replace('&&', ' and ').replace('||', ' or ')
        assert eval(expression, {'__builtins__': {}}) is expected[index]
    assert 'nix_docs_not_applicable' not in jobs['validate']['if']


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


def test_approved_reusable_caller_is_exact_and_fail_closed():
    import copy
    actual = workflows()['hec-wake.yml']
    assert is_approved_reusable_caller('hec-wake.yml', actual)
    job = lambda w: w['jobs']['notify']
    tampers = [
        lambda w: job(w).update(uses=job(w)['uses'].replace('a303d7eca536eb4d54a02e76391935bc6e55f5d4', 'v1.22.11')),
        lambda w: job(w).update(secrets='inherit'),
        lambda w: job(w).update(steps=[{'uses': 'actions/checkout@' + '0' * 40}]),
        lambda w: job(w)['permissions'].update(contents='write'),
        lambda w: job(w)['with'].update(workflow_name='Test'),
        lambda w: job(w).update({'if': "github.repository == 'jesuserro/workstationkit'"}),
        lambda w: w[True].update(pull_request=None),
        lambda w: w[True]['workflow_run'].update(types=['requested', 'completed']),
        lambda w: w['permissions'].update(actions='read'),
        lambda w: w['jobs'].update(extra=copy.deepcopy(job(w))),
    ]
    for tamper in tampers:
        tampered = copy.deepcopy(actual)
        tamper(tampered)
        assert not is_approved_reusable_caller('hec-wake.yml', tampered)
    assert not is_approved_reusable_caller('other.yml', actual)


def git(repo, *args):
    return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=Synthetic Contributor', '-c', 'user.email=contributor@example.invalid', '-C', str(repo), *args], text=True).strip()


@pytest.mark.parametrize('event', ['push', 'workflow_dispatch', 'pull_request'])
@pytest.mark.parametrize('path', [
    'flake.lock', 'nix/pkgs/astral-binaries.nix', 'config/prøfile',
    'scripts/home_mcp_host_selector.py', 'README.md',
])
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


@pytest.fixture
def integration(tmp_path, monkeypatch):
    policy = runpy.run_path(str(ROOT / 'scripts/ci_main_integration.py'))
    before, after, head, tested, tree = [letter * 40 for letter in 'abcde']
    repo = {'id': 42, 'full_name': policy['REPO'], 'default_branch': 'main'}
    event = {
        'before': before, 'after': after, 'ref': 'refs/heads/main',
        'created': False, 'deleted': False, 'forced': False,
        'repository': repo, 'sender': {'login': 'synthetic'},
    }
    started = '2026-01-01T10:00:00Z'
    merged = '2026-01-01T10:01:00Z'
    job = {
        'run_id': 123, 'head_sha': head, 'status': 'completed', 'conclusion': 'success',
        'completed_at': started,
    }
    validation = [{**job, 'name': name, 'steps': [
        {'name': step, 'conclusion': 'success'} for step in steps
    ]} for name, steps in [
        ('validate', [f'PR 7 checkout {tested}', 'MCP governance', 'CI validation suite']),
        ('nix-validate', ['Detect Nix-related path changes', 'Validate locked flake and both HM profiles']),
    ]]
    evidence = {
        f'commits/{after}': {'sha': after, 'committer': {'login': 'web-flow'}, 'commit': {
            'verification': {'verified': True, 'reason': 'valid'},
        }},
        f'commits/{after}/pulls?per_page=2': [{'number': 7}],
        'pulls/7': {
            'number': 7, 'merged': True, 'state': 'closed', 'merge_commit_sha': after,
            'merged_by': event['sender'].copy(), 'merged_at': merged,
            'base': {'sha': before, 'ref': 'main', 'repo': repo},
            'head': {'sha': head, 'repo': repo},
        },
        f'actions/workflows/test.yml/runs?event=pull_request&head_sha={head}&per_page=2': {
            'total_count': 1, 'workflow_runs': [{
                'id': 123, 'event': 'pull_request', 'path': policy['WORKFLOW'], 'head_sha': head,
                'repository': repo, 'head_repository': repo, 'run_attempt': 1,
                'status': 'completed', 'conclusion': 'success', 'updated_at': started,
            }],
        },
        'actions/runs/123/attempts/1/jobs?per_page=100': {'total_count': 2, 'jobs': validation},
        f'git/commits/{tested}': {
            'sha': tested, 'parents': [{'sha': before}, {'sha': head}], 'tree': {'sha': tree},
        },
    }
    checkout = {'rev-list': f'{after} {before} {head}', 'diff': '', 'rev-parse': tree, 'raw': ''}

    def api(endpoint):
        result = evidence[endpoint]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setitem(policy['verify'].__globals__, 'api', api)
    monkeypatch.setitem(policy['verify'].__globals__, 'git', lambda command, *_: checkout[command])

    def raw_diff(old, new):
        assert (old, new) == (before, after)
        if isinstance(checkout['raw'], Exception):
            raise checkout['raw']
        return checkout['raw']

    monkeypatch.setitem(policy['verify'].__globals__, 'raw_diff', raw_diff)
    event_path = tmp_path / 'event.json'
    output = tmp_path / 'output'
    monkeypatch.setenv('GITHUB_EVENT_PATH', str(event_path))
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))
    monkeypatch.setenv('GITHUB_SHA', after)

    def verify():
        event_path.write_text(json.dumps(event))
        policy['main']()
        return output.read_text() if output.exists() else ''

    return verify, checkout, event, evidence, validation


def outputs(reuse_nix, docs_only):
    return (f'reuse_validate=true\nreuse_nix={str(reuse_nix).lower()}\n'
            f'nix_docs_not_applicable={str(docs_only).lower()}\n')


def raw_entry(path, old='100644', new='100644', status='M', a='1' * 40, b='2' * 40):
    return f':{old} {new} {a} {b} {status}\0{path}\0'


DOCS_ONLY = raw_entry('docs/GIT_WORKFLOW.md') + raw_entry('docs/runbooks/herdr-native-agents.md')


@pytest.mark.parametrize('nix_build', ['success', 'skipped'])
def test_exact_integration_reuses_only_checks_that_ran(integration, nix_build):
    verify, _, _, _, jobs = integration
    jobs[1]['steps'][1]['conclusion'] = nix_build
    assert verify() == outputs(nix_build == 'success', False)


def test_docs_only_integration_marks_nix_not_applicable(integration, capsys):
    verify, checkout, _, _, jobs = integration
    jobs[1]['steps'][1]['conclusion'] = 'skipped'
    checkout['raw'] = DOCS_ONLY
    assert verify() == outputs(False, True)
    log = capsys.readouterr().out
    assert 'not applicable' in log and 'skipped' in log
    assert not re.search(r'pass|succe|reus(ed|ing) .*build', log.replace('no Nix build result is reused', ''), re.IGNORECASE)


def test_successful_build_never_doubles_as_docs_only(integration):
    verify, checkout, _, _, _ = integration
    checkout['raw'] = DOCS_ONLY
    assert verify() == outputs(True, False)


@pytest.mark.parametrize('build', [None, 'failure', 'cancelled', 'duplicate', 'neutral'])
def test_docs_only_requires_explicitly_skipped_build(integration, build):
    verify, checkout, _, _, jobs = integration
    checkout['raw'] = DOCS_ONLY
    steps = jobs[1]['steps']
    if build is None:
        steps.pop()
    elif build == 'duplicate':
        steps[1]['conclusion'] = 'skipped'
        steps.append(dict(steps[1]))
    else:
        steps[1]['conclusion'] = build
    assert verify() == outputs(False, False)


@pytest.mark.parametrize('raw', [
    '', None, 'garbage', DOCS_ONLY[:-1],
    raw_entry('README.md'),
    raw_entry('docs/AGENT_WORKFLOW.md'),
    raw_entry('docs/runbooks/nested/x.md'),
    raw_entry('docs/runbooks/x.txt'),
    raw_entry('docs/runbooks/a b.md'),
    raw_entry('docs/runbooks/.hidden.md'),
    raw_entry('docs/runbooks/x.md\nflake.nix'),
    DOCS_ONLY + raw_entry('scripts/ci_main_integration.py'),
    DOCS_ONLY + raw_entry('flake.lock'),
    raw_entry('docs/GIT_WORKFLOW.md', status='A', old='000000', a='0' * 40),
    raw_entry('docs/GIT_WORKFLOW.md', status='D', new='000000', b='0' * 40),
    raw_entry('docs/GIT_WORKFLOW.md', status='R100'),
    raw_entry('docs/GIT_WORKFLOW.md', status='T', new='120000'),
    raw_entry('docs/GIT_WORKFLOW.md', new='100755'),
    raw_entry('docs/GIT_WORKFLOW.md', old='120000', new='120000'),
    raw_entry('docs/GIT_WORKFLOW.md', old='160000', new='160000'),
    raw_entry('docs/GIT_WORKFLOW.md', b='1' * 40),
    raw_entry('docs/GIT_WORKFLOW.md', a='1' * 7, b='2' * 7),
    raw_entry('docs/runbooks/x.md') * 65,
])
def test_non_eligible_integrated_diffs_keep_main_nix(integration, raw):
    verify, checkout, _, _, jobs = integration
    jobs[1]['steps'][1]['conclusion'] = 'skipped'
    checkout['raw'] = raw
    assert verify() == outputs(False, False)


@pytest.mark.parametrize('error', [
    subprocess.TimeoutExpired('git', 15), subprocess.CalledProcessError(128, 'git'),
    UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'synthetic'), OSError('synthetic'),
])
def test_unavailable_integrated_diff_keeps_main_nix(integration, error):
    verify, checkout, _, _, jobs = integration
    jobs[1]['steps'][1]['conclusion'] = 'skipped'
    checkout['raw'] = error
    assert verify() == outputs(False, False)


def commit_all(repo, message):
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', message)
    return git(repo, 'rev-parse', 'HEAD')


@pytest.mark.parametrize('change, expected', [
    ('edit-docs', True), ('edit-readme', False), ('mixed', False), ('other-doc', False),
    ('add', False), ('delete', False), ('rename', False), ('mode', False),
    ('symlink', False), ('submodule', False), ('none', False),
])
def test_real_git_raw_diff_classification(tmp_path, monkeypatch, change, expected):
    policy = runpy.run_path(str(ROOT / 'scripts/ci_main_integration.py'))
    repo = tmp_path / 'repo'
    (repo / 'docs/runbooks').mkdir(parents=True)
    git(repo, 'init', '-q')
    for path in ['README.md', 'docs/GIT_WORKFLOW.md', 'docs/AGENT_WORKFLOW.md',
                 'docs/runbooks/one.md', 'scripts.py']:
        (repo / path).write_text(f'synthetic {path}\n')
    before = commit_all(repo, 'synthetic base')
    runbook = repo / 'docs/runbooks/one.md'
    if change == 'edit-docs':
        runbook.write_text('edited\n')
        (repo / 'docs/GIT_WORKFLOW.md').write_text('edited\n')
    elif change == 'edit-readme':
        (repo / 'README.md').write_text('edited\n')
    elif change == 'mixed':
        runbook.write_text('edited\n')
        (repo / 'scripts.py').write_text('edited\n')
    elif change == 'other-doc':
        (repo / 'docs/AGENT_WORKFLOW.md').write_text('edited\n')
    elif change == 'add':
        (repo / 'docs/runbooks/two.md').write_text('new\n')
    elif change == 'delete':
        runbook.unlink()
    elif change == 'rename':
        runbook.rename(repo / 'docs/runbooks/two.md')
    elif change == 'mode':
        runbook.chmod(0o755)
    elif change == 'symlink':
        runbook.unlink()
        runbook.symlink_to('../GIT_WORKFLOW.md')
    elif change == 'submodule':
        runbook.unlink()
        git(repo, 'rm', '-q', '--cached', 'docs/runbooks/one.md')
        git(repo, 'update-index', '--add', '--cacheinfo', f'160000,{before},docs/runbooks/one.md')
    if change == 'none':
        git(repo, 'commit', '-q', '--allow-empty', '-m', 'synthetic empty')
    elif change == 'submodule':
        git(repo, 'commit', '-qm', 'synthetic gitlink')
    else:
        commit_all(repo, 'synthetic change')
    after = git(repo, 'rev-parse', 'HEAD')
    monkeypatch.chdir(repo)
    assert policy['nix_not_applicable'](before, after) is expected


def test_nix_does_not_read_docs_only_allowlist():
    # Nix may copy the tree; no expression may read, import or execute a doc path.
    for path in [ROOT / 'flake.nix', *(ROOT / 'nix').rglob('*.nix')]:
        code = path.read_text()
        assert not re.search(r'\.\.?/(\.\./)*docs\b|\}/docs\b', code), path
        assert re.findall(r'\$\{sourceRoot\}[^"]*', code) in ([], ['${sourceRoot}/scripts/install-home-mcp-tunnel.sh']), path
        assert not re.search(r'readDir|filterSource|fileset', code), path
    installer = (ROOT / 'scripts/install-home-mcp-tunnel.sh').read_text()
    assert 'docs' not in installer


@pytest.mark.parametrize('ambiguity', [
    'direct', 'force', 'fork', 'bypass', 'wrong-sender', 'policy-change',
    'multiple-prs', 'wrong-pr', 'stale-base', 'wrong-checkout', 'different-tree',
    'rerun', 'different-workflow', 'missing-job', 'failed-job', 'unchecked-nix',
    'missing-marker', 'api-error',
])
def test_unproven_integration_runs_full_suite(integration, ambiguity):
    verify, checkout, event, evidence, jobs = integration
    pr = evidence['pulls/7']
    after = event['after']
    tested = evidence[f'git/commits/{"d" * 40}']
    run = next(value['workflow_runs'][0] for key, value in evidence.items()
               if key.startswith('actions/workflows/'))
    # Docs-only evidence never rescues a failed integration check.
    checkout['raw'] = DOCS_ONLY
    jobs[1]['steps'][1]['conclusion'] = 'skipped'
    if ambiguity == 'direct':
        checkout['rev-list'] = f'{after} {event["before"]}'
    elif ambiguity == 'force':
        event['forced'] = True
    elif ambiguity == 'fork':
        pr['head']['repo'] = {'id': 43}
    elif ambiguity == 'bypass':
        jobs[0]['completed_at'] = '2026-01-01T10:02:00Z'
    elif ambiguity == 'wrong-sender':
        event['sender']['login'] = 'different'
    elif ambiguity == 'policy-change':
        checkout['diff'] = '.github/workflows/test.yml'
    elif ambiguity == 'multiple-prs':
        evidence[f'commits/{after}/pulls?per_page=2'].append({'number': 6})
    elif ambiguity == 'wrong-pr':
        pr['merge_commit_sha'] = '0' * 40
    elif ambiguity == 'stale-base':
        tested['parents'][0]['sha'] = 'f' * 40
    elif ambiguity == 'wrong-checkout':
        checkout['rev-list'] = checkout['rev-list'].replace(after, 'f' * 40)
    elif ambiguity == 'different-tree':
        tested['tree']['sha'] = 'f' * 40
    elif ambiguity == 'rerun':
        run['run_attempt'] = 2
    elif ambiguity == 'different-workflow':
        run['path'] = '.github/workflows/other.yml'
    elif ambiguity == 'missing-job':
        jobs.pop()
    elif ambiguity == 'failed-job':
        jobs[1]['conclusion'] = 'failure'
    elif ambiguity == 'unchecked-nix':
        jobs[1]['steps'][0]['conclusion'] = 'skipped'
    elif ambiguity == 'missing-marker':
        jobs[0]['steps'].pop(0)
    elif ambiguity == 'api-error':
        evidence[f'commits/{after}'] = subprocess.TimeoutExpired('gh', 15)
    assert verify() == ''
