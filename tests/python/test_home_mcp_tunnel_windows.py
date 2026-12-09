"""Repo-side contracts for the native Windows tunnel, using synthetic data."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "config/home-mcp-tunnel"
WINDOWS = ROOT / "config/windows/home-mcp-tunnel"
INSTALLER = ROOT / "scripts/install-home-mcp-tunnel-windows.ps1"


def test_windows_artifact_and_shared_npm_lock_agree():
    shared = json.loads((SHARED / "pins.json").read_text())
    windows = json.loads((WINDOWS / "pins.json").read_text())
    commander = shared["desktopCommander"]
    client = shared["tunnelClient"]
    lock = json.loads((SHARED / "package-lock.json").read_text())
    package = json.loads((SHARED / "package.json").read_text())
    assert windows["asset"] == f"tunnel-client-v{windows['version']}-windows-amd64.zip"
    assert re.fullmatch(r"[a-f0-9]{40}", windows["gitSha"])
    assert re.fullmatch(r"[a-f0-9]{64}", windows["sha256"])
    assert windows["sha256"] != client["sha256"]
    assert windows["healthListenAddr"] == "127.0.0.1:49188"
    assert windows["healthListenAddr"] != shared["healthListenAddr"]
    assert package["dependencies"][commander["package"]] == commander["version"]
    entry = lock["packages"][f"node_modules/{commander['package']}"]
    assert entry["version"] == commander["version"]
    assert entry["integrity"] == commander["integrity"]


def test_installer_verifies_archive_before_extract_and_promotion():
    script = INSTALLER.read_text()
    assert script.index("Invoke-WebRequest") < script.index("Get-FileHash -LiteralPath $archive")
    assert script.index("Get-FileHash -LiteralPath $archive") < script.index("Expand-Archive")
    assert script.index("Confirm-Runtime $stage") < script.index("[IO.Directory]::Move")
    assert "ci --prefix $stage --ignore-scripts" in script


def test_launcher_scrubs_tunnel_environment_before_loading_child(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the launcher fixture")
    launcher = tmp_path / "desktop-commander.mjs"
    shutil.copyfile(WINDOWS / launcher.name, launcher)
    entry = tmp_path / "node_modules/@wonderwhy-er/desktop-commander/dist/index.js"
    entry.parent.mkdir(parents=True)
    entry.write_text("console.log(JSON.stringify(process.env));\n")
    result = subprocess.run(
        [node, launcher],
        env={
            "PATH": os.defpath,
            "CONTROL_PLANE_API_KEY": "synthetic-key",
            "CONTROL_PLANE_TUNNEL_ID": "synthetic-tunnel",
            "Control_Plane_Test": "synthetic-override",
            "WSK_FIXTURE": "retained",
        },
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    environment = json.loads(result.stdout)
    assert environment["WSK_FIXTURE"] == "retained"
    assert not any(key.upper().startswith("CONTROL_PLANE_") for key in environment)


def test_smoke_branches_before_runtime_credentials_are_loaded():
    script = (WINDOWS / "Home-McpTunnel.ps1").read_text()
    assert script.index("$start.Environment.Clear()") < script.index("if ($Action -eq 'Smoke')")
    assert script.index("if ($Action -eq 'Smoke')") < script.index("Get-Content -Raw -LiteralPath $credentialsPath")
    assert "--control-plane.api-key" not in script
    assert "-LogonType Interactive -RunLevel Limited" in script
    assert "-MultipleInstances IgnoreNew" in script


def test_windows_node_lts_contract():
    pattern = re.search(r"nodeInfo -notmatch '([^']+)'", INSTALLER.read_text()).group(1)
    for version in ("24.1.0", "26.14.0"):
        assert re.match(pattern, f"win32 x64 {version}")
    for value in ("win32 x64 23.1.0", "win32 x64 25.1.0", "linux x64 26.14.0", "win32 arm64 26.14.0"):
        assert not re.match(pattern, value)


def test_scheduled_startup_contract():
    script = (WINDOWS / "Home-McpTunnel.ps1").read_text()
    registration, runtime = script.split("$start = [Diagnostics.ProcessStartInfo]::new()", 1)
    assert "New-ScheduledTaskTrigger -AtLogOn -User $identity.Name" in registration
    assert "$trigger.Delay = 'PT1M'" in registration
    assert "-StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries" in registration
    assert "-RestartCount 3" in registration
    assert "-RestartInterval (New-TimeSpan -Minutes 1)" in registration
    assert "-ExecutionTimeLimit ([TimeSpan]::Zero)" in registration
    assert '-NonInteractive -WindowStyle Hidden -File "{0}" -Action Run' in registration
    assert "Resolve-TunnelPowerShell -Path $runtime.powershell" in registration
    assert "New-ScheduledTaskAction -Execute $powershell" in registration
    assert r"Set-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $taskAction" in registration
    assert runtime.count("'run.lock'") == 1
    assert runtime.count("ConvertTo-SecureString $credentials.protectedKey") == 1
