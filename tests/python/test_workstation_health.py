"""Exercise the shared maintenance collector without Windows or Docker."""

import base64
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/maintenance/storage_health.py"
SPEC = importlib.util.spec_from_file_location("storage_health", SCRIPT)
assert SPEC and SPEC.loader
health = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(health)


def test_no_probes_on_unsupported_host(monkeypatch, capsys):
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    monkeypatch.setattr(health.os, "uname", lambda: SimpleNamespace(release="6.8.0-generic"))

    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected subprocess")

    monkeypatch.setattr(health.subprocess, "run", unexpected)
    health.main()
    output = capsys.readouterr().out
    assert "WSL Core · unavailable" in output
    assert "Windows Ubuntu VHDX file · unavailable" in output
    assert "Low free space" not in output


def test_wsl_probes_are_bounded_and_local(monkeypatch, capsys):
    distro = "Fixture’'; Write-Host Unexpected"
    monkeypatch.setenv("WSL_DISTRO_NAME", distro)
    monkeypatch.setattr(health.os, "uname", lambda: SimpleNamespace(release="6.18.58.1-microsoft-standard-WSL2"))
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid:2375")
    monkeypatch.setattr(health.shutil, "disk_usage", lambda _: SimpleNamespace(total=100, used=91, free=9))
    calls = []

    def probe(args, *, timeout, **kwargs):
        calls.append((args, timeout))
        if args[0] == "curl":
            assert args == [
                "curl", "--disable", "--noproxy", "*", "--silent", "--fail",
                "--unix-socket", "/var/run/docker.sock", "http://localhost/_ping",
            ]
            return subprocess.CompletedProcess(args, 0, stdout="OK")
        if args[0] == "systemctl":
            return subprocess.CompletedProcess(args, 0, stdout="LoadState=loaded\nActiveState=inactive\n")
        assert args[:4] == ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand"]
        command = base64.b64decode(args[-1]).decode("utf-16-le")
        assert distro not in command
        assert base64.b64encode(distro.encode()).decode("ascii") in command
        return subprocess.CompletedProcess(
            args, 0, stdout='{"system_free":100,"system_total":500,"windows_connector":"running"}',
        )

    monkeypatch.setattr(health.subprocess, "run", probe)
    health.main()
    output = capsys.readouterr().out
    assert [timeout for _, timeout in calls] == [3, 3, 15]
    assert "Windows connector task · running" in output
    assert "WSL Docker local engine · responding" in output
    assert "WSL connector service · inactive" in output
    assert "Low free space" in output
    assert distro not in output and "example.invalid" not in output


def test_timeout_and_host_values_fail_closed(monkeypatch):
    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(health.subprocess, "run", timeout)
    assert health.windows_storage("Fixture") == {}
    lines = health.report("Fixture", {"system_free": "private-path", "docker_vhdx": False}, None, False, "")
    assert not any("private-path" in line or "Low free space" in line for line in lines)
    assert "Windows Docker Desktop data VHDX file · unavailable" in lines



@pytest.mark.parametrize("server", ["wsl.localhost", "wsl$"])
def test_wsl_core_without_distro_env(monkeypatch, capsys, server):
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    monkeypatch.setattr(health.os, "uname", lambda: SimpleNamespace(release="6.18.58.1-microsoft-standard-WSL2"))
    monkeypatch.setattr(health.shutil, "disk_usage", lambda _: SimpleNamespace(total=100, used=80, free=20))
    calls = []

    def probe(args, *, timeout, **kwargs):
        calls.append((args, timeout))
        if args == ["wslpath", "-w", "/"]:
            return subprocess.CompletedProcess(args, 0, stdout=f"\\\\{server}\\Ubuntu-24.04\\\n")
        return subprocess.CompletedProcess(args, 1, stdout="")

    def host(distro):
        assert distro == "Ubuntu-24.04"
        return {"ubuntu_vhdx": 2**30}

    monkeypatch.setattr(health.subprocess, "run", probe)
    monkeypatch.setattr(health, "windows_storage", host)
    health.main()
    assert calls[0] == (["wslpath", "-w", "/"], 3)
    output = capsys.readouterr().out
    assert "WSL Core · responding" in output
    assert "Windows Ubuntu VHDX file · 1.0 GiB" in output


@pytest.mark.parametrize("root", [
    r"\\other-host\Ubuntu", r"\\wsl.localhost\Ubuntu\home", r"\\wsl$\..",
    r"\\wsl.localhost\Ubuntu/extra", r"C:\Ubuntu", "\\\\wsl$\\Ubuntu\nunexpected",
])
def test_malformed_wsl_root_stops_probes(monkeypatch, capsys, root):
    monkeypatch.setenv("WSL_DISTRO_NAME", "../Ubuntu")
    monkeypatch.setattr(health.os, "uname", lambda: SimpleNamespace(release="6.18.58.1-microsoft-standard-WSL2"))

    def probe(args, **kwargs):
        assert args == ["wslpath", "-w", "/"]
        return subprocess.CompletedProcess(args, 0, stdout=root)

    monkeypatch.setattr(health.subprocess, "run", probe)
    health.main()
    assert "WSL Core · unavailable" in capsys.readouterr().out
