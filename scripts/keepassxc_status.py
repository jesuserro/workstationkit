#!/usr/bin/env python3
"""KeePassXC CLI availability: installed, source and version as fixed facts.

The native Windows KeePassXC installation owns the CLI (docs/TOOL_OWNERSHIP.md).
This check accepts no database, key file, entry or group argument. It runs only
`keepassxc-cli --version` with stdin closed, a minimal environment and a short
timeout, and prints fixed categories. Raw CLI output is never printed. It never
opens, unlocks, lists or reads a vault. Procedure: docs/runbooks/local-technical-auth.md.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WINDOWS_CLI = Path("Program Files/KeePassXC/keepassxc-cli.exe")
LINUX_CLI = "keepassxc-cli"
# Interop needs these to reach the Windows host; nothing else is passed through.
PASS_ENV = ("WSL_INTEROP", "WSL_DISTRO_NAME")
VERSION_RE = re.compile(r"(?:keepassxc-cli\s+)?(\d+\.\d+\.\d+)")
TIMEOUT = 10


def windows_root(env):
    return Path(env.get("WSK_WINDOWS_ROOT") or "/mnt/c")


def probe_version(binary, env, timeout=TIMEOUT):
    """Run exactly `<binary> --version`; return a version or a fixed category."""
    child = {k: env[k] for k in PASS_ENV if env.get(k)}
    child["PATH"] = "/usr/bin:/bin"
    with tempfile.TemporaryDirectory(prefix="keepassxc-status-") as cwd:
        try:
            done = subprocess.run(
                [str(binary), "--version"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                cwd=cwd,
                env=child,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "TIMEOUT"
        except OSError:
            return "NOT_EXECUTABLE"
    match = VERSION_RE.fullmatch(done.stdout.strip())
    if done.returncode != 0 or not match:
        return "UNRECOGNIZED"
    return match[1]


def status(env, timeout=TIMEOUT):
    native = windows_root(env) / WINDOWS_CLI
    linux = shutil.which(LINUX_CLI, path=env.get("PATH", ""))
    if native.is_file():
        source, binary = "windows-native", native
    elif linux:
        source, binary = "linux-path", Path(linux)
    else:
        source, binary = "none", None
    version = probe_version(binary, env, timeout) if binary else "NOT_PROBED"
    return {
        "installed": "YES" if binary else "NO",
        "source": source,
        "version": version,
        # The Windows install is the owner; a Linux copy is an ownership duplicate.
        "duplicate": "YES" if source == "windows-native" and linux else "NO",
        "vault": "NOT_INSPECTED",
        "mcp_registration": "HOLD",
    }


def ready(row):
    return row["installed"] == "YES" and VERSION_RE.fullmatch(row["version"]) is not None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args(argv)
    row = status(dict(os.environ))
    if args.json:
        print(json.dumps(row, sort_keys=True))
    else:
        for key, value in row.items():
            print(f"keepassxc {key}: {value}")
    return 0 if ready(row) else 1


if __name__ == "__main__":
    sys.exit(main())
