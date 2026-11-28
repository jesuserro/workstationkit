#!/usr/bin/env python3
"""Bounded, subscription-only inference check; never publishes credentials or routing."""

import argparse
import json
import os
import re
import secrets
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

MODELS = ("glm-5.3-flash", "glm-5.3", "kimi-k3")
GO_URL = "https://opencode.ai/zen/go/v1"


def read_credential():
    """Read the existing key without login, refresh, rewriting, or shell evaluation."""
    if os.environ.get("OPENCODE_API_KEY"):
        return os.environ["OPENCODE_API_KEY"], "environment"
    path = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
    path /= "opencode/auth.json"
    try:
        auth = json.loads(path.read_text())
        for provider in ("opencode-go", "opencode"):
            entry = auth.get(provider, {})
            if entry.get("type") == "api" and isinstance(entry.get("key"), str) and entry["key"]:
                return entry["key"], f"opencode-store:{provider}"
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError, TypeError):
        raise ValueError("credential_store_unreadable") from None
    raise ValueError("credentials_not_configured")


def smoke_environment(root, key, model):
    # Drop ambient config overrides and credentials from unrelated providers.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("OPENCODE_", "PI_", "FM_"))
           and not k.endswith(("_API_KEY", "_AUTH_TOKEN", "_OAUTH_TOKEN"))}
    env.update(HOME=str(root / "home"), OPENCODE_API_KEY=key,
               PI_CODING_AGENT_DIR=str(root / "pi"), PI_OFFLINE="1", PI_TELEMETRY="0",
               XDG_CONFIG_HOME=str(root / "config"), XDG_DATA_HOME=str(root / "data"),
               XDG_CACHE_HOME=str(root / "cache"), XDG_STATE_HOME=str(root / "state"))
    # Both main and title requests stay on Go; no Zen PAYG small-model selection.
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps({
        "enabled_providers": ["opencode-go"], "model": f"opencode-go/{model}",
        "small_model": f"opencode-go/{model}", "share": "disabled", "autoupdate": False,
        "snapshot": False, "mcp": {}, "permission": {"*": "deny"},
        "provider": {"opencode-go": {"options": {"baseURL": GO_URL, "timeout": 45000}}},
    })
    return env


def classify_failure(output):
    """Only emit fixed categories, never raw vendor messages or credential bytes."""
    output = output.lower()
    # Explicit HTTP status digits win over ambiguous vendor keywords.
    for status, category in (("401", "authentication_failed"),
                             ("403", "access_forbidden"),
                             ("429", "quota_or_rate_limit")):
        if re.search(r"\b" + status + r"\b", output):
            return category
    if any(s in output for s in ("unauthorized", "api key", "authentication")):
        return "authentication_failed"
    if "forbidden" in output:
        return "access_forbidden"
    if any(s in output for s in ("rate limit", "quota exceeded")):
        return "quota_or_rate_limit"
    if any(s in output for s in ("timed out", "timeout exceeded", "deadline exceeded",
                                 "deadline_exceeded", "etimedout", "request timeout",
                                 "socket timeout")):
        return "client_reported_timeout"
    return "client_or_provider_error"


DEFAULT_COOLDOWN_SECONDS = 60
COOLDOWN_DIR = Path("pkc/opencode-go-smoke/probes")


def state_root():
    """Parent for the loop guard markers; sanitized, never a credential store."""
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))


def probe_marker(state, harness, model):
    """One bounded marker file per (harness, model) pair; sanitized name."""
    name = f"{harness}__{model}".replace("/", "_")
    return state / COOLDOWN_DIR / f"{name}.json"


def cooldown_remaining(state, harness, model, cooldown):
    """Seconds a same harness/model live probe must wait, or None when allowed."""
    if cooldown <= 0:
        return None
    try:
        data = json.loads(probe_marker(state, harness, model).read_text())
        elapsed = time.time() - float(data.get("epoch", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if data.get("harness") == harness and data.get("model") == model and 0 <= elapsed < cooldown:
        return round(cooldown - elapsed, 1)
    return None


def record_probe_attempt(state, harness, model):
    """Best-effort loop guard: one timestamped marker, no credentials, no failure."""
    try:
        marker = probe_marker(state, harness, model)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"harness": harness, "model": model,
                                      "epoch": time.time()}))
    except OSError:
        pass


def verify_response(harness, output, token):
    if harness == "pi":
        return output.strip() == token
    texts, finished = [], False
    try:
        for line in output.splitlines():
            event = json.loads(line)
            if event.get("type") == "error":
                return False
            if event.get("type") == "text":
                texts.append(event["part"]["text"])
            if event.get("type") == "step_finish":
                finished = event["part"].get("reason") == "stop"
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return finished and "".join(texts).strip() == token


def collect_output(process, timeout):
    """Cap combined output at 128 KiB and reap only this probe's process group."""
    deadline = time.monotonic() + timeout
    chunks = {process.stdout: bytearray(), process.stderr: bytearray()}
    size = 0
    try:
        with selectors.DefaultSelector() as selector:
            for pipe in chunks:
                selector.register(pipe, selectors.EVENT_READ)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(process.args, timeout)
                for event, _ in selector.select(min(remaining, 0.25)):
                    data = os.read(event.fileobj.fileno(), 8192)
                    if not data:
                        selector.unregister(event.fileobj)
                        continue
                    size += len(data)
                    if size > 131072:
                        raise OverflowError("output_limit")
                    chunks[event.fileobj].extend(data)
            process.wait(timeout=max(0.001, deadline - time.monotonic()))
        return tuple(bytes(chunks[p]).decode("utf-8", errors="replace") for p in chunks)
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        for pipe in chunks:
            pipe.close()


def opencode_go_smoke(harness, model, timeout, key, scratch_parent):
    executable = shutil.which(harness)
    if executable is None:
        return {"status": "FAIL", "reason": "client_not_installed"}, 2
    token = "PKC_GO_" + secrets.token_hex(12)
    prompt = f"Reply with exactly {token} and nothing else."
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="pkc-go-", dir=scratch_parent) as td:
        root = Path(td)
        for name in ("home", "work", "pi", "config", "data", "cache", "state"):
            (root / name).mkdir()
        # A separate git root prevents traversal into parent project config/instructions.
        subprocess.run(["git", "init", "--quiet", str(root / "work")], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        env = smoke_environment(root, key, model)
        if harness == "pi":
            argv = [executable, "--offline", "--no-extensions", "--no-skills", "--no-context-files",
                    "--no-prompt-templates", "--no-themes", "--no-tools", "--no-session",
                    "--provider", "opencode-go", "--model", model, "--thinking", "low",
                    "--print", prompt]
        else:
            argv = [executable, "run", "--pure", "--model", f"opencode-go/{model}",
                    "--format", "json", prompt]
        process = subprocess.Popen(argv, cwd=root / "work", env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
        try:
            out, err = collect_output(process, timeout)
        except subprocess.TimeoutExpired:
            return {"status": "FAIL", "reason": "timeout",
                    "elapsed_seconds": round(time.monotonic() - started, 2)}, 124
        except OverflowError:
            return {"status": "FAIL", "reason": "output_limit"}, 1
        passed = process.returncode == 0 and verify_response(harness, out, token)
        result = {"status": "PASS" if passed else "FAIL",
                  "reason": "real_response_verified" if passed else classify_failure(out + err),
                  "elapsed_seconds": round(time.monotonic() - started, 2),
                  "client_exit_code": process.returncode}
        return result, 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", choices=("opencode", "pi"), default="opencode")
    parser.add_argument("--model", choices=MODELS, default=MODELS[0])
    parser.add_argument("--timeout", type=int, choices=range(1, 121), metavar="1..120", default=60)
    parser.add_argument("--cooldown", type=int, choices=range(86401),
                        metavar="0..86400", default=DEFAULT_COOLDOWN_SECONDS,
                        help="min seconds between live probes of the same harness+model; "
                             "0 disables the quota loop guard (default: 60)")
    parser.add_argument("--scratch-parent", type=Path, default=Path.cwd(),
                        help="existing parent for disposable state (default: current directory)")
    parser.add_argument("--check", action="store_true", help="credential presence only; never PASS")
    args = parser.parse_args()
    base = {"harness": args.harness, "model": f"opencode-go/{args.model}",
            "endpoint": GO_URL, "routing_changed": False,
            "cooldown_seconds": args.cooldown}
    try:
        key, source = read_credential()
        base["credential_source"] = source
        if args.check:
            result, code = {"status": "CREDENTIAL_AVAILABLE", "execution_verified": False}, 0
        else:
            state = state_root()
            remaining = cooldown_remaining(state, args.harness, base["model"],
                                           args.cooldown)
            if remaining is not None:
                result, code = {"status": "FAIL", "reason": "probe_cooldown_active",
                                "cooldown_remaining_seconds": remaining}, 2
            else:
                # Record before launching so a crash still counts the spend attempt.
                record_probe_attempt(state, args.harness, base["model"])
                result, code = opencode_go_smoke(args.harness, args.model, args.timeout, key,
                                                 args.scratch_parent.resolve())
    except ValueError as exc:
        result, code = {"status": "FAIL", "reason": str(exc)}, 2
    except (OSError, subprocess.SubprocessError):
        result, code = {"status": "FAIL", "reason": "local_process_or_scratch_error"}, 2
    print(json.dumps(base | result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
