"""Exercise real subprocess isolation, response validation and failure boundaries offline."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/opencode_go_smoke.py"
KEY = "test-only-credential-do-not-print"


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    home = tmp_path / "home"
    auth = home / ".local/share/opencode/auth.json"
    auth.parent.mkdir(parents=True)
    auth.write_text(json.dumps({"opencode": {"type": "api", "key": KEY},
                                "openai": {"type": "oauth", "refresh": "preserve-me"}}))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    source = f"#!{sys.executable}\n" + '''
import json, os, re, sys, time
from pathlib import Path
args = sys.argv[1:]
log = os.environ.get('INVOKE_LOG')
if log:
    with open(log, 'a') as fh:
        print('client', file=fh)
key = os.environ['OPENCODE_API_KEY']
assert key == 'test-only-credential-do-not-print'
assert key not in ' '.join(args)
assert os.environ['HOME'] != os.environ['ORIGINAL_HOME']
assert 'OPENCODE_CONFIG' not in os.environ
assert 'PI_PACKAGE_DIR' not in os.environ
assert not (Path(os.environ['XDG_DATA_HOME']) / 'opencode/auth.json').exists()
assert Path('.git').is_dir()
assert sys.stdin.read() == ''
cfg = json.loads(os.environ['OPENCODE_CONFIG_CONTENT'])
assert cfg['enabled_providers'] == ['opencode-go']
assert cfg['small_model'].startswith('opencode-go/')
assert cfg['provider']['opencode-go']['options']['baseURL'].endswith('/zen/go/v1')
assert cfg['permission'] == {'*': 'deny'}
mode = os.environ.get('FAKE_MODE', 'pass')
if mode == 'timeout':
    import subprocess
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    Path(os.environ['CHILD_PID_FILE']).write_text(str(child.pid))
    time.sleep(30)
if mode == 'large':
    print('x' * 200000)
    time.sleep(30)
if mode == 'auth':
    print('401 unauthorized ' + key, file=sys.stderr)
    sys.exit(1)
if mode == 'forbidden':
    print('403 forbidden: subscription not entitled', file=sys.stderr)
    sys.exit(1)
if mode == 'ratelimit':
    print('HTTP 429 Too Many Requests', file=sys.stderr)
    sys.exit(1)
if mode == 'conflict':
    print('HTTP 429 unauthorized quota exceeded', file=sys.stderr)
    sys.exit(1)
if mode == 'client_timeout':
    print('request timed out: context deadline exceeded')
    sys.exit(1)
token = re.search(r'PKC_GO_[a-f0-9]+', args[-1])[0]
if Path(sys.argv[0]).name == 'pi':
    assert '--no-tools' in args and '--no-session' in args
    assert args[args.index('--provider')+1] == 'opencode-go'
    print(token if mode == 'pass' else 'catalog only')
elif mode == 'pass':
    print(json.dumps({'type': 'text', 'part': {'text': token}}))
    print(json.dumps({'type': 'step_finish', 'part': {'reason': 'stop'}}))
elif mode == 'error_after_text':
    print(json.dumps({'type': 'text', 'part': {'text': token}}))
    print(json.dumps({'type': 'step_finish', 'part': {'reason': 'stop'}}))
    print(json.dumps({'type': 'error', 'error': key}))
elif mode == 'unfinished':
    print(json.dumps({'type': 'text', 'part': {'text': token}}))
else:
    print(token)
'''
    for name in ("pi", "opencode"):
        client = bin_dir / name
        client.write_text(source)
        client.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ORIGINAL_HOME", str(home))
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("OPENCODE_CONFIG", "/must-not-load.json")
    monkeypatch.setenv("PI_PACKAGE_DIR", "/must-not-load")
    monkeypatch.setenv("CHILD_PID_FILE", str(tmp_path / "child.pid"))
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("INVOKE_LOG", str(tmp_path / "invokes.log"))
    return tmp_path, auth


def invoke(sandbox, *args):
    root, auth = sandbox
    before = auth.read_bytes(), auth.stat().st_mtime_ns
    result = subprocess.run([sys.executable, str(SCRIPT), "--scratch-parent", str(root), *args],
                            check=False, capture_output=True, text=True, timeout=10)
    assert (auth.read_bytes(), auth.stat().st_mtime_ns) == before
    assert KEY not in result.stdout + result.stderr
    assert not list(root.glob("pkc-go-*"))
    return result, json.loads(result.stdout)


@pytest.mark.parametrize("harness", ["opencode", "pi"])
def test_actual_response_required_and_auth_unchanged(sandbox, harness):
    result, report = invoke(sandbox, "--harness", harness)
    assert result.returncode == 0
    assert report["status"] == "PASS"
    assert report["reason"] == "real_response_verified"
    assert report["routing_changed"] is False


@pytest.mark.parametrize("mode,reason,code", [
    ("wrong", "client_or_provider_error", 1),
    ("unfinished", "client_or_provider_error", 1),
    ("error_after_text", "client_or_provider_error", 1),
    ("auth", "authentication_failed", 1),
    ("forbidden", "access_forbidden", 1),
    ("ratelimit", "quota_or_rate_limit", 1),
    ("conflict", "quota_or_rate_limit", 1),
    ("client_timeout", "client_reported_timeout", 1),
    ("large", "output_limit", 1),
    ("timeout", "timeout", 124),
])
def test_fail_closed_without_raw_output(sandbox, monkeypatch, mode, reason, code):
    monkeypatch.setenv("FAKE_MODE", mode)
    result, report = invoke(sandbox, "--timeout", "1")
    assert result.returncode == code
    assert report["status"] == "FAIL"
    assert report["reason"] == reason
    if mode == "timeout":
        child = int((sandbox[0] / "child.pid").read_text())
        stat = Path(f"/proc/{child}/stat")
        assert not stat.exists() or stat.read_text().split()[2] == "Z"


def test_check_is_not_execution_proof(sandbox):
    result, report = invoke(sandbox, "--check")
    assert result.returncode == 0
    assert report["status"] == "CREDENTIAL_AVAILABLE"
    assert report["execution_verified"] is False


@pytest.mark.parametrize("bad_model", ["opencode/glm-5.3", "anthropic/claude", "big-pickle"])
def test_rejects_non_go_models(sandbox, bad_model):
    result = subprocess.run([sys.executable, str(SCRIPT), "--model", bad_model],
                            check=False, capture_output=True, text=True)
    assert result.returncode == 2
    assert KEY not in result.stdout + result.stderr


def test_missing_and_malformed_auth_are_clear(sandbox):
    _, auth = sandbox
    auth.write_text("{}")
    result, report = invoke(sandbox)
    assert result.returncode == 2
    assert report["reason"] == "credentials_not_configured"
    auth.write_text("{")
    result, report = invoke(sandbox)
    assert result.returncode == 2
    assert report["reason"] == "credential_store_unreadable"


def test_go_specific_key_has_precedence(sandbox):
    _, auth = sandbox
    auth.write_text(json.dumps({"opencode-go": {"type": "api", "key": KEY},
                                "opencode": {"type": "api", "key": "do-not-use"}}))
    result, report = invoke(sandbox)
    assert result.returncode == 0
    assert report["credential_source"] == "opencode-store:opencode-go"


def test_nonce_substrings_are_not_http_statuses():
    classify = runpy.run_path(str(SCRIPT))["classify_failure"]
    assert classify("PKC_GO_abc401def403abc429") == "client_or_provider_error"
    assert classify('{"status":401}') == "authentication_failed"
    assert classify("HTTP 403 Forbidden") == "access_forbidden"
    assert classify("HTTP 429 Too Many Requests") == "quota_or_rate_limit"
    assert classify("request timed out: context deadline exceeded") == "client_reported_timeout"
    assert classify("provider timeout: 45000") == "client_or_provider_error"


def test_explicit_http_status_beats_ambiguous_keywords():
    classify = runpy.run_path(str(SCRIPT))["classify_failure"]
    assert classify("HTTP 403 authentication failed") == "access_forbidden"
    assert classify("HTTP 429 unauthorized quota exceeded") == "quota_or_rate_limit"
    assert classify("401 forbidden") == "authentication_failed"
    assert classify("401 then 429 mixed") == "authentication_failed"


def test_single_client_invocation_even_on_failure(sandbox, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "auth")
    result, report = invoke(sandbox)
    assert result.returncode == 1
    assert report["reason"] == "authentication_failed"
    assert (sandbox[0] / "invokes.log").read_text().count("client") == 1


def test_cooldown_blocks_repeat_probe_without_new_spend(sandbox):
    first, report = invoke(sandbox, "--harness", "pi")
    assert first.returncode == 0
    assert report["status"] == "PASS"
    log = sandbox[0] / "invokes.log"
    assert log.read_text().count("client") == 1
    second, report = invoke(sandbox, "--harness", "pi")
    assert second.returncode == 2
    assert report["status"] == "FAIL"
    assert report["reason"] == "probe_cooldown_active"
    assert report["cooldown_remaining_seconds"] > 0
    assert log.read_text().count("client") == 1


def test_cooldown_is_scoped_per_harness_and_model(sandbox):
    invoke(sandbox, "--harness", "pi", "--model", "glm-5.3-flash")
    for allowed in (("--harness", "opencode", "--model", "glm-5.3-flash"),
                    ("--harness", "pi", "--model", "glm-5.3")):
        result, report = invoke(sandbox, *allowed)
        assert result.returncode == 0
        assert report["status"] == "PASS"


def test_cooldown_zero_and_stale_marker_allow_probe(sandbox):
    invoke(sandbox, "--harness", "pi")
    result, report = invoke(sandbox, "--harness", "pi", "--cooldown", "0")
    assert result.returncode == 0
    assert report["status"] == "PASS"
    marker = sandbox[0] / ("home/.local/state/pkc/opencode-go-smoke/probes/"
                           "pi__opencode-go_glm-5.3-flash.json")
    data = json.loads(marker.read_text())
    data["epoch"] -= 3600
    marker.write_text(json.dumps(data))
    result, report = invoke(sandbox, "--harness", "pi")
    assert result.returncode == 0
    assert report["status"] == "PASS"


def test_cooldown_prevents_ab_a_bypass(sandbox):
    invoke(sandbox, "--harness", "pi", "--model", "glm-5.3-flash")
    result, report = invoke(sandbox, "--harness", "opencode", "--model", "glm-5.3-flash")
    assert result.returncode == 0
    assert report["status"] == "PASS"
    again, report = invoke(sandbox, "--harness", "pi", "--model", "glm-5.3-flash")
    assert again.returncode == 2
    assert report["reason"] == "probe_cooldown_active"
    log = sandbox[0] / "invokes.log"
    assert log.read_text().count("client") == 2  # no third client invocation


def test_marker_is_sanitized_and_check_never_records_or_blocks(sandbox):
    marker = sandbox[0] / ("home/.local/state/pkc/opencode-go-smoke/probes/"
                          "pi__opencode-go_glm-5.3-flash.json")
    _, report = invoke(sandbox, "--check")
    assert report["status"] == "CREDENTIAL_AVAILABLE"
    assert not marker.parent.exists()
    invoke(sandbox, "--harness", "pi")
    data = json.loads(marker.read_text())
    assert set(data) == {"harness", "model", "epoch"}
    assert KEY not in marker.read_text()
    _, report = invoke(sandbox, "--check")
    assert report["status"] == "CREDENTIAL_AVAILABLE"
