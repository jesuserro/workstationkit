#!/usr/bin/env python3
"""Contracts for read-only Dotfiles version inventory commands."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "versions_inventory.py"

spec = importlib.util.spec_from_file_location("versions_inventory", MODULE_PATH)
assert spec is not None and spec.loader is not None
versions_inventory = importlib.util.module_from_spec(spec)
sys.modules["versions_inventory"] = versions_inventory
spec.loader.exec_module(versions_inventory)


class FakeRunner:
    def __init__(self, responses: dict[tuple[str, ...], versions_inventory.CommandResult]):
        self.responses = responses
        self.calls: list[tuple[str, ...]] = []

    def run(self, args, timeout=4.0):
        key = tuple(args)
        self.calls.append(key)
        return self.responses.get(
            key,
            versions_inventory.CommandResult(key, 0, f"{key[0]} 1.0.0\n", ""),
        )


def make_executable(path: Path, content: str = "executable") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.mark.parametrize(
    ("returncode", "stdout", "expected_available", "expected_note"),
    [
        (0, "a" * 40 + "\trefs/heads/main\n", "a" * 12, "matches pinned checkout"),
        (0, "b" * 40 + "\trefs/heads/main\n", "b" * 12, "requires Pi/Herdr compatibility"),
        (0, "invalid-upstream-response", "unknown", "never claim up to date"),
        (1, "", "unknown", "never claim up to date"),
        (None, "", "unknown", "never claim up to date"),
    ],
)
@pytest.mark.parametrize(("requested_timeout", "bounded_timeout"), [(0.1, 4.0), (120, 15.0)])
def test_firstmate_candidate_is_bounded_read_only_and_never_promotes(
    monkeypatch, returncode, stdout, expected_available, expected_note,
    requested_timeout, bounded_timeout,
) -> None:
    monkeypatch.setattr(
        versions_inventory, "firstmate_inventory",
        lambda: {"pin": "a" * 40, "checkout": "a" * 40},
    )
    command = (
        "git", "ls-remote", "https://github.com/kunchenguid/firstmate.git", "refs/heads/main",
    )
    runner = FakeRunner({
        command: versions_inventory.CommandResult(command, returncode, stdout, ""),
    })
    observed_timeouts = []
    original_run = runner.run

    def bounded_run(args, timeout):
        observed_timeouts.append(timeout)
        return original_run(args, timeout)

    monkeypatch.setattr(runner, "run", bounded_run)
    candidate, note = versions_inventory.firstmate_upstream_candidate(runner, requested_timeout)

    assert runner.calls == [command]  # No fetch, checkout, reconcile or runtime update.
    assert observed_timeouts == [bounded_timeout]
    assert candidate["current"] == "a" * 12
    assert candidate["available"] == expected_available
    assert candidate["status"] == ("unknown" if expected_available == "unknown" else "manual-review")
    assert expected_note in candidate["note"]
    assert "NOT proof of compatibility" in note


def test_inventory_is_read_only_and_degrades_without_windows(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda command: f"/home/jesus/.nix-profile/bin/{command}" if command != "powershell.exe" else None,
    )
    monkeypatch.setattr(versions_inventory, "_is_wsl", lambda: False)

    payload = versions_inventory.collect_inventory(FakeRunner({}), include_windows=False)

    assert payload["schema_version"] == 1
    assert any(item["name"] == "Python" for item in payload["items"])
    assert any("Windows inventory skipped" in note for note in payload["notes"])
    assert not (tmp_path / "state").exists()


def test_find_duplicates_groups_aliases_by_identity_and_preserves_path_priority(tmp_path, monkeypatch) -> None:
    target = make_executable(tmp_path / "store" / "tool")
    first = tmp_path / "first" / "tool"
    first.parent.mkdir()
    first.symlink_to(target)
    hardlink = tmp_path / "hardlink" / "tool"
    hardlink.parent.mkdir()
    os.link(target, hardlink)
    distinct = make_executable(tmp_path / "distinct" / "tool", "other executable")
    monkeypatch.setenv(
        "PATH",
        os.pathsep.join(
            [str(first.parent), str(first.parent), str(hardlink.parent), str(distinct.parent)]
        ),
    )

    rows = versions_inventory.find_duplicates(["tool", "tool"])

    assert len(rows) == 1
    assert rows[0]["paths"] == [str(first), str(distinct)]
    assert rows[0]["priority_path"] == str(first)
    assert rows[0]["priority_canonical"] == str(target)
    assert rows[0]["alternatives"] == [
        {"path": str(distinct), "canonical": str(distinct), "owner": ""}
    ]
    assert rows[0]["classification"] in {"safe-overlap", "dangerous-shadow", "review"}
    assert "kind" in rows[0]
    assert "rationale" in rows[0]


def test_find_duplicates_suppresses_symlink_and_hardlink_aliases(tmp_path, monkeypatch) -> None:
    target = make_executable(tmp_path / "store" / "tool")
    symlink = tmp_path / "symlink" / "tool"
    symlink.parent.mkdir()
    symlink.symlink_to(target)
    hardlink = tmp_path / "hardlink" / "tool"
    hardlink.parent.mkdir()
    os.link(target, hardlink)
    monkeypatch.setenv("PATH", os.pathsep.join([str(symlink.parent), str(hardlink.parent)]))

    assert versions_inventory.find_duplicates(["tool"]) == []


def test_find_duplicates_ignores_empty_missing_dead_and_unreadable_entries(tmp_path, monkeypatch) -> None:
    dead = tmp_path / "dead" / "tool"
    dead.parent.mkdir()
    dead.symlink_to(tmp_path / "missing-target")
    unreadable = make_executable(tmp_path / "unreadable" / "tool")
    original_access = versions_inventory.os.access

    def access(path, mode):
        if Path(path) == unreadable:
            raise PermissionError("fixture is unreadable")
        return original_access(path, mode)

    monkeypatch.setattr(versions_inventory.os, "access", access)
    monkeypatch.setenv(
        "PATH",
        os.pathsep.join(["", str(tmp_path / "missing-dir"), str(dead.parent), str(unreadable.parent)]),
    )

    assert versions_inventory.find_duplicates(["tool"]) == []


def test_print_inventory_shows_full_priority_and_alternative_paths(capsys) -> None:
    priority = "/a/priority/path/that/is/longer/than/the/old/table/limit/tool"
    canonical = "/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-tool/bin/tool"
    alternative = "/mnt/wsl/docker-desktop/cli-tools/usr/bin/tool"
    payload = {
        "generated_at": "2026-10-15T00:00:00+00:00",
        "items": [],
        "duplicates": [
            {
                "name": "tool",
                "paths": [priority, alternative],
                "status": "safe-overlap",
                "note": "Distinct executable targets found in PATH.",
                "priority_path": priority,
                "priority_canonical": canonical,
                "priority_owner": "Nix/Home Manager",
                "classification": "safe-overlap",
                "kind": "host-boundary",
                "rationale": "Docker Desktop/WSL CLI boundary.",
                "alternatives": [
                    {
                        "path": alternative,
                        "canonical": alternative,
                        "owner": "Docker Desktop/WSL",
                    }
                ],
            }
        ],
        "notes": [],
    }

    versions_inventory.print_inventory(payload)

    output = capsys.readouterr().out
    assert f"tool [safe-overlap/host-boundary]: {priority} -> {canonical} [Nix/Home Manager]" in output
    assert f"alternative: {alternative} -> {alternative} [Docker Desktop/WSL]" in output
    assert "disposition: Docker Desktop/WSL CLI boundary." in output


def test_classify_path_conflict_marks_cursor_agent_session_shadow() -> None:
    row = {
        "name": "node",
        "priority_path": "/home/jesus/.local/share/cursor-agent/versions/x/node",
        "priority_owner": "Cursor agent (session)",
        "alternatives": [
            {
                "path": "/home/jesus/.nix-profile/bin/node",
                "canonical": "/nix/store/node",
                "owner": "Nix/Home Manager",
            }
        ],
    }
    classified = versions_inventory.classify_path_conflict(row)
    assert classified["classification"] == "dangerous-shadow"
    assert classified["kind"] == "session-injected"
    assert classified["host_action"] == "none"


def test_classify_path_conflict_marks_hm_over_apt_as_safe() -> None:
    row = {
        "name": "git",
        "priority_path": "/home/jesus/.nix-profile/bin/git",
        "priority_owner": "Nix/Home Manager",
        "alternatives": [
            {"path": "/usr/bin/git", "canonical": "/usr/bin/git", "owner": "APT/Ubuntu"}
        ],
    }
    classified = versions_inventory.classify_path_conflict(row)
    assert classified["classification"] == "safe-overlap"
    assert classified["kind"] == "nix-apt-parallel"


def test_snapshot_is_explicit_and_outside_repo(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda command: f"/home/jesus/.nix-profile/bin/{command}",
    )
    payload = versions_inventory.collect_inventory(FakeRunner({}), include_windows=False)

    snapshot = versions_inventory.save_snapshot(payload, state_dir=tmp_path / "versions")

    assert snapshot.is_file()
    assert snapshot.parent == tmp_path / "versions" / "snapshots"
    assert (tmp_path / "versions" / "latest.json").is_file()
    assert ROOT not in snapshot.parents


def test_parse_apt_upgradable_reports_cached_candidates() -> None:
    rows = versions_inventory.parse_apt_upgradable(
        """Listing...
git/jammy-updates 1:2.34.1-1ubuntu1.15 amd64 [upgradable from: 1:2.34.1-1ubuntu1.14]
not-a-candidate/jammy 1 amd64
"""
    )

    assert rows == [
        {
            "name": "git",
            "manager": "APT",
            "current": "1:2.34.1-1ubuntu1.14",
            "available": "1:2.34.1-1ubuntu1.15",
            "status": "candidate",
            "scope": "APT cache",
            "note": "Read from apt list --upgradable; apt cache freshness depends on the last human apt update.",
        }
    ]


def test_parse_winget_upgrade_table_reports_candidates() -> None:
    rows = versions_inventory.parse_winget_upgrade(
        """Name             Id                         Version       Available     Source
-----------------------------------------------------------------------------
GitHub CLI       GitHub.cli                 2.78.0        2.79.0        winget
Docker Desktop   Docker.DockerDesktop       4.45.0        4.46.0        winget
"""
    )

    assert [row["id"] for row in rows] == ["GitHub.cli", "Docker.DockerDesktop"]
    assert rows[0]["current"] == "2.78.0"
    assert rows[0]["available"] == "2.79.0"


def test_outdated_scope_distinguishes_apt_winget_and_nix_manual_review(monkeypatch) -> None:
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda command: "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        if command == "powershell.exe"
        else None,
    )
    runner = FakeRunner(
        {
            ("apt", "list", "--upgradable"): versions_inventory.CommandResult(
                ("apt", "list", "--upgradable"),
                0,
                "git/jammy 2 amd64 [upgradable from: 1]\n",
                "",
            ),
            (
                "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "winget upgrade --accept-source-agreements --disable-interactivity",
            ): versions_inventory.CommandResult(
                ("powershell.exe",),
                0,
                "Name  Id           Version  Available  Source\n"
                "App   Example.App  1        2          winget\n",
                "",
            ),
        }
    )

    payload = versions_inventory.collect_outdated(runner, include_windows=True)

    managers = {row["manager"] for row in payload["candidates"]}
    assert {"APT", "WinGet", "Nix"} <= managers
    nix = next(row for row in payload["candidates"] if row["manager"] == "Nix")
    assert nix["status"] == "manual-review"
    assert any("never treat absence here as upstream-current" in note for note in payload["notes"])


def test_home_manager_generation_diff_strips_ansi_escape_sequences(monkeypatch) -> None:
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda command: f"/home/jesus/.nix-profile/bin/{command}" if command in {"home-manager", "nix"} else None,
    )
    runner = FakeRunner(
        {
            ("home-manager", "generations"): versions_inventory.CommandResult(
                ("home-manager", "generations"),
                0,
                "2026-10-09 /nix/store/new-generation\n2026-10-08 /nix/store/old-generation\n",
                "",
            ),
            ("nix", "store", "diff-closures", "/nix/store/old-generation", "/nix/store/new-generation"): versions_inventory.CommandResult(
                ("nix", "store", "diff-closures"),
                0,
                "\x1b[32;1muv: 0.11.21 -> 0.12.22\x1b[0m\n",
                "",
            ),
        }
    )

    payload = versions_inventory.home_manager_generation_diff(runner, timeout=1.0)

    assert payload["status"] == "ok"
    assert payload["lines"] == ["uv: 0.11.21 -> 0.12.22"]


def test_diff_uses_latest_snapshot_without_writing(tmp_path, monkeypatch) -> None:
    previous = {
        "items": [
            {
                "category": "linux",
                "name": "git",
                "status": "ok",
                "version": "git version 1",
                "path": "/usr/bin/git",
                "owner": "APT/Ubuntu",
            }
        ]
    }
    state = tmp_path / "state"
    state.mkdir()
    (state / "latest.json").write_text(versions_inventory.json.dumps(previous), encoding="utf-8")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(versions_inventory.shutil, "which", lambda command: f"/usr/bin/{command}")
    monkeypatch.setattr(versions_inventory, "_is_wsl", lambda: False)

    payload = versions_inventory.collect_diff(
        FakeRunner({("git", "--version"): versions_inventory.CommandResult(("git", "--version"), 0, "git version 2\n", "")}),
        include_windows=False,
        state_dir=state,
    )

    assert payload["has_previous_snapshot"] is True
    assert any(row["change"] == "changed" and row["name"] == "git" for row in payload["changes"])
    assert not (state / "snapshots").exists()


def test_makefile_help_documents_read_only_versions_targets() -> None:
    help_text = (ROOT / "tests" / "Makefile.tests").read_text(encoding="utf-8")
    versions_mk = (ROOT / "versions.mk").read_text(encoding="utf-8")

    assert "make versions" in help_text
    assert "versions-outdated" in versions_mk
    assert "versions-snapshot" in versions_mk
    assert "diagnose-windows-gh" in versions_mk
    assert "./result/activate" not in versions_mk


def test_parse_winget_upgrade_spanish_table_reports_candidates() -> None:
    rows = versions_inventory.parse_winget_upgrade(
        """Nombre      Id                    Versión Disponible Origen
-----------------------------------------------------------
Obsidian    Obsidian.Obsidian     1.13.7  1.14.4     winget
Pandoc 3.10 JohnMacFarlane.Pandoc 3.10    3.12.1     winget
2 actualizaciones disponibles.
"""
    )
    assert [(r["id"], r["current"], r["available"]) for r in rows] == [
        ("Obsidian.Obsidian", "1.13.7", "1.14.4"),
        ("JohnMacFarlane.Pandoc", "3.10", "3.12.1"),
    ]


def test_docker_desktop_wsl_symlink_is_not_mislabeled_apt(monkeypatch) -> None:
    original_realpath = versions_inventory.os.path.realpath
    monkeypatch.setattr(
        versions_inventory.os.path,
        "realpath",
        lambda value: "/mnt/wsl/docker-desktop/cli-tools/usr/bin/docker"
        if value == "/usr/bin/docker"
        else original_realpath(value),
    )
    assert versions_inventory.classify_owner("/usr/bin/docker", "external host boundary") == "Docker Desktop/WSL"


def test_windows_inventory_includes_msix_os_and_avoids_wt_launch(monkeypatch) -> None:
    power = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda executable: power if executable == "powershell.exe" else None,
    )
    result = versions_inventory.CommandResult(
        (power,),
        0,
        '[{"name":"Windows","version":"Windows 11 26H2 (build 26300.9550)",'
        '"status":"ok","owner":"Windows","path":"","source":"registry","note":""},'
        '{"name":"Windows Terminal","version":"1.25.2733.0","status":"ok",'
        '"owner":"Windows","path":"","source":"Windows Appx/MSIX","note":""}]',
        "",
    )
    runner = FakeRunner({})
    runner.run = lambda args, timeout=25.0: result
    items, notes = versions_inventory.windows_inventory(runner, timeout=25.0)
    assert notes == []
    assert {row["name"] for row in items} == {"Windows", "Windows Terminal"}


def test_windows_inventory_powershell_msix_preferred_and_registry_fallback_preserved(monkeypatch) -> None:
    """Contract: MSIX registration outranks stale MSI records, without losing MSI fallback."""
    power = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    monkeypatch.setattr(
        versions_inventory.shutil,
        "which",
        lambda executable: power if executable == "powershell.exe" else None,
    )
    runner = FakeRunner({})
    windows_json = (
        '[{"name":"PowerShell","version":"7.7.0.0","status":"ok",'
        '"owner":"Windows","path":"C:\\\\Program Files\\\\WindowsApps\\\\Microsoft.PowerShell_7.7",'
        '"source":"Windows Appx/MSIX","note":"Registered user package"}]'
    )

    def fake_run(args, timeout=25.0):
        runner.calls.append(tuple(args))
        return versions_inventory.CommandResult(tuple(args), 0, windows_json, "")

    monkeypatch.setattr(runner, "run", fake_run)
    items, notes = versions_inventory.windows_inventory(runner, timeout=25.0)
    assert notes == []
    assert [(r["name"], r["version"], r["source"]) for r in items] == [
        ("PowerShell", "7.7.0.0", "Windows Appx/MSIX"),
    ]
    assert items[0]["path"].startswith("C:\\Program Files\\WindowsApps")

    script = runner.calls[0][-1]
    assert "'PowerShell'='Microsoft.PowerShell'" in script
    assert "$package = Get-AppxPackage -Name $storePackages[$app.Name]" in script
    assert script.index("if ($package -and $app.Name -eq 'PowerShell') {") < script.index("} elseif ($match) {")
    assert "} elseif ($match) {" in script  # MSI-only hosts still use the registry.
    assert "source='Windows registry'; note=[string]$match.Publisher" in script
    for tool in ("node.exe", "npm.cmd", "rg.exe"):
        assert f"'{tool}' @('--version') -ReportMissing" in script


def _dc_release(tmp_path, version):
    """Installer identity: DC version plus the exact npm lock digest prefix."""
    import hashlib
    digest = hashlib.sha256((tmp_path / "package-lock.json").read_bytes()).hexdigest()[:16]
    return f"desktop-commander-{version}-lock-{digest}"


def _home_tunnel_fixture(tmp_path):
    """Create pinned release fixtures; no service, network, or secrets."""
    import json
    pins = {
        "desktopCommander": {"version": "0.3.3"},
        "tunnelClient": {"version": "0.0.21", "gitSha": "a" * 40},
    }
    pins_path = tmp_path / "pins.json"
    pins_path.write_text(json.dumps(pins), encoding="utf-8")
    (tmp_path / "package-lock.json").write_text('{"lockfileVersion": 3}\n', encoding="utf-8")
    releases = tmp_path / "releases"
    pkg = releases / f"{_dc_release(tmp_path, '0.3.3')}/node_modules/@wonderwhy-er/desktop-commander/package.json"
    pkg.parent.mkdir(parents=True)
    pkg.write_text(json.dumps({"version": "0.3.3"}), encoding="utf-8")
    entry = pkg.with_name("dist") / "index.js"
    entry.parent.mkdir()
    entry.write_text("// fixture", encoding="utf-8")
    executable = make_executable(releases / "tunnel-client-0.0.21/tunnel-client")
    return pins_path, releases, entry, executable


def test_home_tunnel_reports_active_verified_versions_without_launching_mcp(tmp_path):
    pins, releases, entry, executable = _home_tunnel_fixture(tmp_path)

    class SafeRunner:
        def __init__(self):
            self.calls = []

        def run(self, args, timeout):
            self.calls.append(tuple(args))
            if args == (str(executable), "--version"):
                return versions_inventory.CommandResult(args, 0, "0.0.21+" + "a" * 40 + " (git sha: " + "a" * 40 + ")")
            assert args == ("systemctl", "--user", "show", "home-mcp-tunnel.service",
                            "--property=ActiveState", "--property=ExecStart", "--no-pager")
            return versions_inventory.CommandResult(
                args, 0, "ActiveState=active\nExecStart=" + str(entry) + " " + str(executable)
            )

    runner = SafeRunner()
    rows = versions_inventory.home_tunnel_runtime_inventory(
        runner, pins_path=pins, releases_dir=releases
    )
    assert [(r["name"], r["version"], r["status"]) for r in rows] == [
        ("Desktop Commander", "0.3.3", "ok"),
        ("OpenAI Tunnel Client", "0.0.21", "ok"),
    ]
    assert len(runner.calls) == 2
    assert all("runtime.env" not in str(row) for row in rows)
    assert all("version" in str(args) or "systemctl" in str(args) for args in runner.calls)


def test_home_tunnel_does_not_claim_active_if_unit_inactive_or_stale(tmp_path):
    pins, releases, _entry, executable = _home_tunnel_fixture(tmp_path)

    class Fake:
        def __init__(self, active):
            self.active = active

        def run(self, args, timeout):
            if args[0] == str(executable):
                return versions_inventory.CommandResult(args, 0, "0.0.21+" + "a" * 40 + " (git sha: a)")
            # A stale ExecStart is not proof that these releases are active.
            return versions_inventory.CommandResult(args, 0,
                f"ActiveState={self.active}\nExecStart=/old/desktop-commander-0.3.2 /old/tunnel-client-0.0.20")

    for active in ("active", "inactive"):
        rows = versions_inventory.home_tunnel_runtime_inventory(
            Fake(active), pins_path=pins, releases_dir=releases
        )
        assert [r["status"] for r in rows] == ["unknown", "unknown"]


def test_home_tunnel_missing_or_mismatched_release_does_not_invent_version(tmp_path):
    pins, releases, entry, _executable = _home_tunnel_fixture(tmp_path)
    entry.unlink()

    class Fake:
        def run(self, args, timeout):
            return versions_inventory.CommandResult(args, 0, "ActiveState=active")

    rows = versions_inventory.home_tunnel_runtime_inventory(
        Fake(), pins_path=pins, releases_dir=releases
    )
    assert rows[0]["status"] == "unknown" and rows[0]["version"] == ""
    assert rows[1]["status"] == "unknown"
    rows = versions_inventory.home_tunnel_runtime_inventory(
        Fake(), pins_path=tmp_path / "unavailable.json", releases_dir=releases
    )
    assert all(r["status"] == "unknown" and not r["version"] for r in rows)


def test_pyright_is_devshell_only_and_not_misreported_as_installed(monkeypatch):
    monkeypatch.setattr(versions_inventory.shutil, "which", lambda _: None)
    spec = next(p for p in versions_inventory.LINUX_PROBES if p.name == "pyright")

    class NoLaunch:
        def run(self, *args, **kwargs):
            pytest.fail("absent devshell tool must never be executed")

    row = versions_inventory.probe_linux_tool(spec, NoLaunch(), 2)
    assert row["status"] == "devshell-only" and row["version"] == ""
    assert row["owner"] == "Nix dev shell (CI)"


def test_home_dc_candidate_is_distinct_from_verified_live_release(tmp_path):
    import json

    pins, releases, live_entry, executable = _home_tunnel_fixture(tmp_path)
    data = json.loads(pins.read_text())
    data["desktopCommander"]["version"] = "0.3.4"
    pins.write_text(json.dumps(data))
    candidate = releases / f"{_dc_release(tmp_path, '0.3.4')}/node_modules/@wonderwhy-er/desktop-commander"
    (candidate / "dist").mkdir(parents=True)
    (candidate / "package.json").write_text(json.dumps({"version": "0.3.4"}))
    (candidate / "dist/index.js").write_text("// candidate fixture")

    class ReadOnly:
        def run(self, args, timeout):
            if args == (str(executable), "--version"):
                return versions_inventory.CommandResult(args, 0, "0.0.21+" + "a" * 40 + " (fixture)")
            assert args[:4] == ("systemctl", "--user", "show", "home-mcp-tunnel.service")
            return versions_inventory.CommandResult(args, 0, f"ActiveState=active\nExecStart={live_entry} {executable}")

    row = versions_inventory.home_tunnel_runtime_inventory(ReadOnly(), pins_path=pins, releases_dir=releases)[0]
    assert (row["version"], row["status"], row["active_version"], row["active_status"]) == (
        "0.3.4", "unknown", "0.3.3", "ok")
    live_entry.unlink()
    row = versions_inventory.home_tunnel_runtime_inventory(ReadOnly(), pins_path=pins, releases_dir=releases)[0]
    assert row["active_version"] == "" and row["active_status"] == "unknown"


def test_home_dc_same_version_old_release_is_reported_stale_not_current(tmp_path):
    import json

    pins, releases, current_entry, executable = _home_tunnel_fixture(tmp_path)
    # Pre-identity install of the same version: version-only directory, still live.
    legacy = releases / "desktop-commander-0.3.3/node_modules/@wonderwhy-er/desktop-commander"
    (legacy / "dist").mkdir(parents=True)
    (legacy / "package.json").write_text(json.dumps({"version": "0.3.3"}))
    (legacy / "dist/index.js").write_text("// legacy fixture")

    class Live:
        def __init__(self, entry):
            self.entry = entry

        def run(self, args, timeout):
            if args == (str(executable), "--version"):
                return versions_inventory.CommandResult(args, 0, "0.0.21+" + "a" * 40 + " (fixture)")
            return versions_inventory.CommandResult(
                args, 0, f"ActiveState=active\nExecStart={self.entry} {executable}")

    row = versions_inventory.home_tunnel_runtime_inventory(
        Live(legacy / "dist/index.js"), pins_path=pins, releases_dir=releases)[0]
    assert (row["status"], row["active_version"], row["active_release"], row["active_status"]) == (
        "unknown", "0.3.3", "desktop-commander-0.3.3", "stale")
    row = versions_inventory.home_tunnel_runtime_inventory(
        Live(current_entry), pins_path=pins, releases_dir=releases)[0]
    assert (row["status"], row["active_release"], row["active_status"]) == (
        "ok", _dc_release(tmp_path, "0.3.3"), "ok")
    assert legacy.is_dir()
