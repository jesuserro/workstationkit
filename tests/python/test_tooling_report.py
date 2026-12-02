"""Tooling reports preserve unknowns, launcher safety and package ownership."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "tooling_inventory", ROOT / "scripts/versions_inventory.py"
)
v = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = v
spec.loader.exec_module(v)


def item(name, version="1", status="ok", **kwargs):
    return {
        "name": name,
        "version": version,
        "status": status,
        "category": "test",
        "owner": "Nix",
        **kwargs,
    }


def test_full_outer_report_preserves_unknown_missing_and_unchanged():
    before = {
        "items": [
            item("same"),
            item("changed"),
            item("failed"),
            item("missing", "", "missing"),
            item("removed"),
        ]
    }
    after = {
        "items": [
            item("same"),
            item("changed", "2"),
            item("failed", "error text", "timeout"),
            item("missing", "", "missing"),
            item("added", "", "unknown"),
        ]
    }
    rows = {row["name"]: row for row in v.tooling_rows(before, after)}
    assert len(rows) == 6
    assert rows["same"]["status"] == "unchanged"
    assert rows["changed"]["status"] == "version changed"
    assert rows["failed"]["after"] == rows["failed"]["status"] == "unknown"
    assert rows["missing"]["after"] == rows["missing"]["status"] == "missing"
    assert rows["added"]["after"] == "unknown"
    assert rows["added"]["status"] == "added"
    assert rows["removed"]["status"] == "removed"
    assert v.tooling_rows(None, after)[0]["status"] == "no baseline"


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (item("t", ""), item("t", "1.2"), "unknown"),
        (item("t", "1.0"), item("t", ""), "unknown"),
        (item("t", "", "timeout"), item("t", "1.2"), "verification improved"),
    ],
)
def test_unversioned_observation_never_claims_version_change(before, after, expected):
    rows = v.tooling_rows({"items": [before]}, {"items": [after]})
    assert rows[0]["status"] == expected


def test_mcp_inventory_matches_manifest_without_running_or_printing_payload(
    monkeypatch,
):
    import yaml

    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: pytest.fail("must not launch MCP")
    )
    entries = yaml.safe_load((ROOT / "ai/assets/mcps/MANIFEST.yaml").read_text())[
        "mcps"
    ]
    rows = v.mcp_launcher_inventory()
    assert {r["name"] for r in rows} == {e["id"] for e in entries}
    assert all(r["status"] == "unknown" and r["version"] == "" for r in rows)
    assert all("args" not in r and "env" not in r and "secrets" not in r for r in rows)


def test_offline_report_cli_uses_existing_snapshot_wrapper_and_escapes_markdown(
    tmp_path,
):
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    payload = {"items": [item("tool|<x>\nnext")]}
    before.write_text(json.dumps({"payload": payload}))
    after.write_text(json.dumps(payload))
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/versions_inventory.py"),
            "report",
            "--before",
            str(before),
            "--after",
            str(after),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert (
        "| Scope | Tool | Owner / provenance | Installed before | Installed / observed after | Approved state | Upstream / candidate state | Run state |"
        in result.stdout
    )
    assert "tool&#124;&lt;x&gt; next" in result.stdout
    assert "unchanged" in result.stdout
    assert len(list(tmp_path.iterdir())) == 2


def test_report_separates_states_and_reconciles_exact_package_evidence():
    before = {"generated_at": "before", "items": [
        item("Cursor", "3.32.10", category="windows", owner="Windows", id="Anysphere.Cursor"),
        item("Desktop Commander", "0.3.4", "unknown", owner="HOME DC local (pinned release)"),
    ]}
    after = {"generated_at": "after", "items": [
        item("Cursor", "", "missing", category="windows", owner="Windows", id="Anysphere.Cursor"),
        item("Desktop Commander", "0.3.4", "ok", owner="HOME DC local (pinned release)"),
    ]}
    winget = {
        "observed": True,
        "inventory": [],
        "results": {"Anysphere.Cursor": {
            "package_id": "Anysphere.Cursor", "package_name": "Cursor",
            "version_before": "3.32.10", "version_target": "3.32.25",
            "version_after": "3.32.25", "status": "OK", "exit_code": "0", "message": "verified",
        }},
    }
    md = v.tooling_report_markdown(before, after, winget=winget)
    assert "Installed / observed after" in md
    assert "Approved state" in md and "Upstream / candidate state" in md and "Run state" in md
    assert "3.32.25" in md and "package-specific WinGet verification reconciled broad inventory miss" in md
    assert "| 0.3.4 | 0.3.4 | PIN_OWNED" in md
    assert "verification improved" in md


def test_restart_section_includes_windows_apps_and_wsl_without_inference():
    events = [
        {"phase": "Restart assessment", "state": "RESTART_NOT_REQUIRED", "item": "Windows",
         "before": "", "after": "RESTART_NOT_REQUIRED", "message": "bounded markers absent"},
        {"phase": "Restart assessment", "state": "RESTART_NOT_PROBED", "item": "Cursor",
         "before": "", "after": "RESTART_NOT_PROBED", "message": "process not inspected"},
        {"phase": "WSL", "state": "RESTART_UNKNOWN", "item": "WSL restart assessment",
         "before": "", "after": "RESTART_UNKNOWN", "message": "output inconclusive"},
    ]
    md = v.tooling_report_markdown({"items": []}, {"items": []}, events=events)
    section = md.split("## Restart assessment", 1)[1].split("## Updates", 1)[0]
    assert "Windows" in section and "Cursor" in section and "WSL restart assessment" in section
    assert "RESTART_UNKNOWN" in section and "RESTART_NOT_PROBED" in section


def test_new_package_and_probe_contracts():
    source = (ROOT / "nix/modules/base.nix").read_text()
    for pkg in ('pkgs."yq-go"', "taplo", "cloudflared", "act"):
        assert pkg in source
    assert "\n      yq\n" not in source
    assert "azure" not in source.lower()
    assert "cursor-agent" not in source
    names = {p.name for p in v.LINUX_PROBES}
    assert {
        "Claude",
        "Cursor Agent",
        "Cursor Agent (agent)",
        "Codex",
        "OpenCode",
        "Vercel",
        "Neon",
        "cloudflared",
        "yq (Mike Farah)",
        "taplo",
        "act",
        "npm",
        "pnpm",
        "Docker CLI",
    } <= names


def test_manual_reporting_brackets_the_whole_run_once():
    """Before is observed ahead of APT; after once at the end; Nix never re-probes."""
    source = (ROOT / "scripts/maintenance/manual-linux.sh").read_text()
    run_body = source[source.index("--run) ;;") :]
    assert "versions_inventory.py" not in run_body
    assert "--skip-windows" not in source
    assert source.count("versions_inventory.py\" inventory --skip-gh-shadow") == 2
    assert "--tooling-before)" in source and "--tooling-report)" in source
    assert "--no-open --print-url" in source
    windows = (ROOT / "scripts/maintenance/manual-windows.ps1").read_text()
    order = [
        windows.index('"Tooling baseline" $wsl'),
        windows.index('Invoke-Stage 2 7 "APT"'),
        windows.index('"--run", $runId'),
        windows.index('Invoke-Stage 4 7 "WinGet"'),
        windows.index('Invoke-Stage 5 7 "WSL"'),
        windows.index('Invoke-Stage 6 7 "FirstMate"'),
        windows.index("Write-MaintenanceEventsTsv $eventsFile\n    $toolingStage"),
        windows.index('"--tooling-report", $runId, $eventsFile, $wingetRun'),
    ]
    assert order == sorted(order)


def _inventory(generated, items):
    return {"generated_at": generated, "items": items, "notes": ["note <b>"]}


def _win(name, version, package_id):
    return {"name": name, "version": version, "status": "ok", "category": "windows",
            "owner": "Windows", "id": package_id}


def _write_tsv(path, header, rows):
    path.write_text("\n".join(["\t".join(header), *("\t".join(r) for r in rows)]) + "\n", encoding="utf-8")


@pytest.fixture
def run_evidence(tmp_path):
    winget = tmp_path / "winget-results"
    winget.mkdir()
    _write_tsv(
        winget / "windows-winget-inventory.tsv",
        ["package_id", "package_name", "installed_version", "available_version", "source",
         "coverage_status", "update_selected", "duplicate_count", "message"],
        [
            ["Microsoft.PowerShell", "PowerShell 7", "7.6.10.0", "7.7.0.0", "winget", "upgradeable", "true", "1", "m"],
            ["Docker.DockerDesktop", "Docker Desktop", "4.99.0", "", "winget", "covered-no-update", "false", "1", "m"],
            ["Microsoft.VCLibs.14", "VCLibs", "14.0", "", "winget", "covered-no-update", "false", "2", "m"],
            ["Microsoft.VCLibs.14", "VCLibs", "14.0", "", "winget", "covered-no-update", "false", "2", "m"],
            ["Amazon.Kindle", "Kindle", "2.9", "", "winget", "covered-no-update", "false", "1", "m"],
        ],
    )
    _write_tsv(
        winget / "windows-winget-results.tsv",
        ["package_id", "package_name", "version_before", "version_target", "version_after", "status",
         "exit_code", "duration_seconds", "log_path", "message"],
        [["Microsoft.PowerShell", "PowerShell 7", "7.6.10.0", "7.7.0.0", "7.6.10.0", "HOLD", "", "0", "l",
          "HOLD/SKIPPED: pinned MSI PowerShell; candidate is MSIX-only"]],
    )
    events = tmp_path / "maintenance-events.tsv"
    _write_tsv(
        events,
        ["phase", "state", "item", "before", "after", "message"],
        [
            ["APT", "PHASED", "APT phased updates", "", "7 deferred", "benign Ubuntu phased rollout, not a failure"],
            ["WinGet", "HELD", "PowerShell 7 [Microsoft.PowerShell]", "7.6.10.0", "7.6.10.0", "known MSI->MSIX migration hold"],
            ["Nix/Home Manager", "UPDATED", "codex", "0.1", "0.2", "verified"],
            ["WSL", "UNCHANGED", "WSL", "3.0.5.0", "3.0.5.0", "already current"],
        ],
    )
    before = _inventory("2026-11-17T15:35:40Z", [
        item("Codex", "codex 0.1", category="agent"),
        item("Wrangler", "", "missing", category="infra", owner="project-local"),
        item("Docker CLI", "29.9.3", category="linux", owner="Docker Desktop/WSL"),
        item("Claude", "", "timeout", category="agent"),
    ])
    after = _inventory("2026-11-17T15:37:00Z", [
        item("Codex", "codex 0.2", category="agent"),
        item("Wrangler", "", "missing", category="infra", owner="project-local"),
        item("Docker CLI", "29.9.3", category="linux", owner="Docker Desktop/WSL"),
        item("Claude", "", "timeout", category="agent"),
        _win("PowerShell", "7.6.10.0", "Microsoft.PowerShell"),
        _win("Docker Desktop", "4.99.0", "Docker.DockerDesktop"),
    ])
    return before, after, events, winget


def test_single_report_covers_windows_wsl_events_and_winget_without_faking(run_evidence):
    before, after, events, winget = run_evidence
    md = v.tooling_report_markdown(
        before, after, events=v._read_tsv(events), winget=v.load_winget_evidence(winget), run_id="20261117T153536Z-1"
    )
    assert md.startswith("# Tooling report - maintenance run 20261117T153536Z-1")
    assert "- Before: 2026-11-17T15:35:40Z" in md and "- Windows inventory: observed" in md
    # Summary distinguishes benign deferral and intentional hold; UNCHANGED is not notable.
    assert "deferred (phased rollout, benign): 1" in md and "held (intentional): 1" in md
    assert "| WSL | UNCHANGED |" not in md
    # Focus groups in order, scope-labelled.
    for heading in ("### AI coding agents", "### Docker", "### Cloud CLIs"):
        assert heading in md
    assert md.index("### AI coding agents") < md.index("### Docker") < md.index("### Cloud CLIs")
    assert (
        "| WSL | Codex | Nix | codex 0.1 | codex 0.2 | NOT_TRACKED | "
        "lock-owned (flake PR) | version changed |"
    ) in md
    # Unknown stays unknown; baseline missing for Windows is "not observed", never "added".
    assert "| WSL | Claude | Nix | unknown | unknown |" in md
    assert (
        "| Windows | PowerShell | Windows (WinGet Microsoft.PowerShell) | not observed | 7.6.10.0 | "
        "NOT_TRACKED | 7.7.0.0 | "
        "no baseline; WinGet held: known MSI-&gt;MSIX migration; candidate 7.7.0.0 not applied |"
    ) in md
    assert (
        "| Windows | Docker Desktop | Windows (WinGet Docker.DockerDesktop) | not observed | 4.99.0 | "
        "NOT_TRACKED | none offered (WinGet) | no baseline |"
    ) in md
    assert "project-local only (no global install by policy)" in md
    # WinGet evidence: relevant rows only, repeated IDs explained, no full dump.
    assert "Repeated package IDs: 1 (informational, not a problem" in md
    assert "Amazon.Kindle" not in md and "Microsoft.VCLibs.14 |" not in md
    assert "| Docker Desktop | Docker.DockerDesktop | 4.99.0 | none | current (no update offered) |" in md
    assert "note &lt;b&gt;" in md


def test_report_without_baseline_or_events_says_not_observed(run_evidence):
    _, after, _, _ = run_evidence
    md = v.tooling_report_markdown(None, after)
    assert "- Before: not observed (no pre-maintenance baseline)" in md
    assert "Maintenance events: not observed" in md
    assert "WinGet evidence not observed for this run" in md
    assert "| WSL | Codex | Nix | not observed | codex 0.2 |" in md
    assert "version changed" not in md


def _fake_python(tmp_path, inventory_json):
    """Real python for report/HTML; canned output for live inventory probes."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    shim = fakebin / "python3"
    runtime = tmp_path / "runtime.json"
    rows = {name: {"gate": "UNKNOWN", "auth": "STORED_UNVERIFIED", "execution": "NOT_PROBED"} for name in ("codex", "claude", "opencode", "go", "cursor", "vercel", "neon", "dc")}
    rows["neon"].update(gate="HOLD", auth="AUTH_EXPIRED", recovery="RENEW_AVAILABLE")
    runtime.write_text(json.dumps({"gate": "HOLD", "runtimes": rows, "policy": "READ_ONLY_NO_MODEL_EXECUTION"}))
    shim.write_text(
        "#!/bin/sh\n"
        f'if [ "$2" = inventory ]; then {"cat " + str(inventory_json) if inventory_json else "exit 1"}; exit $?; fi\n'
        f'case "$1" in */agent_runtime_health.py) cat "{runtime}"; exit 1;; esac\n'
        f'exec {sys.executable} "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)
    (fakebin / "wslpath").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (fakebin / "wslpath").chmod(0o755)
    return fakebin


def _linux(tmp_path, fakebin, *args):
    import os

    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path / "state"), "PATH": f"{fakebin}:{os.environ['PATH']}",
           "DOTFILES_TOOLING_PYTHON": str(fakebin / "python3")}
    return subprocess.run(
        ["bash", str(ROOT / "scripts/maintenance/manual-linux.sh"), *args],
        capture_output=True, text=True, timeout=30, check=False, env=env,
    )


def test_tooling_stages_write_one_report_html_and_links_without_opening(tmp_path, run_evidence):
    _, after, events, winget = run_evidence
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps(after), encoding="utf-8")
    fakebin = _fake_python(tmp_path, inventory)
    run_id = "20261117T153536Z-25952"
    res = _linux(tmp_path, fakebin, "--tooling-before", run_id)
    assert res.returncode == 0, res.stderr
    assert "@@MAINT@@\tCHECKED\ttooling baseline" in res.stdout
    res = _linux(tmp_path, fakebin, "--tooling-report", run_id, str(events), str(winget))
    assert res.returncode == 0, res.stderr
    run = tmp_path / "state/dotfiles/manual-maintenance/runs" / run_id
    md = (run / "tooling.md").read_text(encoding="utf-8")
    assert "- Before: 2026-11-17T15:37:00Z" in md and "deferred (phased rollout, benign): 1" in md
    assert "## Agent Runtime Health" in md and "Aggregate gate: HOLD" in md
    assert "stored session expired (native renewal available)" in md
    assert (run / "runtime-health-after.json").is_file()
    assert "@@MAINT@@\tWARN\truntime neon\tobserved\tHOLD" in res.stdout
    assert "@@MAINT@@\tstate" not in res.stdout
    assert "@@MAINT@@\tWARN\tAgent Runtime Health" in res.stdout
    html_text = (run / "tooling.html").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html_text and "<script" not in html_text
    assert f"TOOLING_MD={run / 'tooling.md'}" in res.stdout
    # WSL converts to a Windows file://wsl.localhost/Ubuntu/... URL; plain Linux uses file:///...
    url = next(line.partition("=")[2] for line in res.stdout.splitlines() if line.startswith("TOOLING_URL="))
    assert url.startswith("file://") and url.endswith("/tooling.html") and "~" not in url
    assert "open=" not in res.stdout  # never launches a browser
    latest = (tmp_path / "state/dotfiles/manual-maintenance/latest-tooling.tsv").read_text()
    assert f"md={run / 'tooling.md'}" in latest


def test_tooling_stage_failures_warn_without_faking_or_failing(tmp_path):
    fakebin = _fake_python(tmp_path, None)
    run_id = "20261117T153536Z-1"
    res = _linux(tmp_path, fakebin, "--tooling-before", run_id)
    assert res.returncode == 0
    assert "@@MAINT@@\tWARN\ttooling baseline" in res.stdout
    res = _linux(tmp_path, fakebin, "--tooling-report", run_id)
    assert res.returncode == 0
    assert "@@MAINT@@\tWARN\ttooling report" in res.stdout and "TOOLING_URL" not in res.stdout
    run = tmp_path / "state/dotfiles/manual-maintenance/runs" / run_id
    assert not (run / "tooling-before.json").exists() and not (run / "tooling.md").exists()
    assert _linux(tmp_path, fakebin, "--tooling-report", "../escape").returncode == 2


def test_yq_rejects_python_implementation_and_vendor_probes_use_official_paths(
    monkeypatch,
):
    monkeypatch.setattr(v.shutil, "which", lambda executable: executable)

    class Runner:
        def run(self, args, timeout):
            return v.CommandResult(tuple(args), 0, "yq 3.4.3", "")

    spec = next(p for p in v.LINUX_PROBES if p.name == "yq (Mike Farah)")
    row = v.probe_linux_tool(spec, Runner(), 1)
    assert row["status"] == "unknown" and row["version"] == ""
    for spec in (p for p in v.LINUX_PROBES if p.owner_hint == "Cursor vendor"):
        assert spec.command == (
            str(Path.home() / ".local/bin" / Path(spec.executable).name),
            "--version",
        )
        assert v.probe_linux_tool(spec, Runner(), 1)["owner"] == "Cursor vendor"


def test_neon_package_runtime_lock_and_no_language_manager_owner():
    manifest = json.loads((ROOT / "nix/pkgs/neon-cli/package.json").read_text())
    lock = json.loads((ROOT / "nix/pkgs/neon-cli/package-lock.json").read_text())
    assert manifest["name"] == "neon" and manifest["version"] == "9.9.10"
    assert manifest["bin"] == {"neon": "dist/cli.js"}
    assert "devDependencies" not in manifest
    assert manifest["dependencies"] == lock["packages"][""]["dependencies"]
    for name, package in lock["packages"].items():
        if name:
            assert package["resolved"].startswith("https://registry.npmjs.org/")
            assert package["integrity"].startswith("sha512-")
    source = (ROOT / "nix/pkgs/neon-cli.nix").read_text()
    assert "buildNpmPackage {" in source
    assert '"--ignore-scripts"' in source
    assert '"$out/bin/neon" --version' in source


@pytest.mark.parametrize("name,expected", [
    ("pytest", "devshell-only"), ("GitNexus", "optional"), ("Neon legacy alias", "optional"), ("Wrangler", "project-local"),
    ("cloudflared", "missing"),
])
def test_absent_probe_ownership_is_explicit_without_installing(monkeypatch, name, expected):
    monkeypatch.setattr(v.shutil, "which", lambda _: None)

    class NoRunner:
        def run(self, *args, **kwargs):
            pytest.fail("absent probes must not run installers or environment managers")

    spec = next(p for p in v.LINUX_PROBES if p.name == name)
    absent = v.probe_linux_tool(spec, NoRunner(), 1)
    assert absent["status"] == expected and absent["version"] == ""
    rows = v.tooling_rows({"items": [absent]}, {"items": [absent]})
    assert rows[0]["status"] == expected
    md = v.tooling_report_markdown({"items": [absent]}, {"items": [absent]})
    assert expected in md
    assert "scoped installation not verified" in absent["note"] or expected == "missing"


@pytest.mark.parametrize("name", ["pytest", "GitNexus", "Neon legacy alias", "Wrangler"])
def test_scoped_probe_errors_stay_unknown_and_successes_are_observed(monkeypatch, name):
    monkeypatch.setattr(v.shutil, "which", lambda _: "/test/bin/tool")
    spec = next(p for p in v.LINUX_PROBES if p.name == name)

    class Runner:
        def __init__(self, code):
            self.code = code

        def run(self, args, timeout):
            return v.CommandResult(tuple(args), self.code, "observed 1.0" if self.code == 0 else "failed")

    for code, expected in [(0, "unchanged"), (1, "unknown")]:
        observed = v.probe_linux_tool(spec, Runner(code), 1)
        rows = v.tooling_rows({"items": [observed]}, {"items": [observed]})
        assert rows[0]["status"] == expected


def test_scoped_absence_to_observed_version_does_not_claim_update():
    before = {"items": [item("pytest", "", "devshell-only")]}
    after = {"items": [item("pytest", "pytest 9.1")]}
    assert v.tooling_rows(before, after)[0]["status"] == "scope changed"


def test_synthetic_observed_update_reaches_html_from_same_markdown():
    spec = importlib.util.spec_from_file_location("tooling_open", ROOT / "scripts/maintenance/tooling_open.py")
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    before = {"items": [item("cloudflared", "2026.10.3"), item("same", "1")]}
    after = {"items": [item("cloudflared", "2026.11.1"), item("same", "1")]}
    markdown = v.tooling_report_markdown(before, after)
    out = ui.markdown_to_safe_html(markdown)
    assert "2026.10.3" in out and "2026.11.1" in out
    assert "UPDATED: 1" in out and "UNCHANGED: 1" in out
    assert '<tr class="status-updated" data-attention="false">' in out
    assert '> UPDATED</strong> version changed' in out



def test_pytest_in_nix_devshell_is_not_reported_as_global_home_manager(monkeypatch):
    monkeypatch.setattr(v.shutil, "which", lambda _: "/nix/store/example-python-env/bin/pytest")

    class Runner:
        def run(self, args, timeout):
            return v.CommandResult(tuple(args), 0, "pytest 9.1")

    spec = next(p for p in v.LINUX_PROBES if p.name == "pytest")
    observed = v.probe_linux_tool(spec, Runner(), 1)
    assert observed["status"] == "ok" and observed["owner"] == "Nix devShell / Python environment"


def test_python_and_home_dc_have_separate_focus_sections_without_claimed_updates():
    items = [
        item("pyright", "", "optional", category="linux",
             owner="optional project Python checker"),
        item("Desktop Commander", "0.3.3", category="tunnel"),
        item("OpenAI Tunnel Client", "0.0.21", category="tunnel"),
    ]
    md = v.tooling_report_markdown(None, {"generated_at": "now", "items": items})
    assert "### Python: uv, ruff, ty, pyright" in md
    assert "### HOME Desktop Commander (local)" in md
    python_section = md.split("### Python: uv, ruff, ty, pyright", 1)[1].split("### HOME", 1)[0]
    dc_section = md.split("### HOME Desktop Commander (local)", 1)[1].split("## Other tracked tools", 1)[0]
    assert "| pyright |" in python_section
    assert "| Desktop Commander |" in dc_section and "| OpenAI Tunnel Client |" in dc_section
    assert "0.3.3" in dc_section and "0.0.21" in dc_section
    assert "version changed" not in dc_section  # No historical baseline, no invented update.


f = v._freshness_helper()
CHECKED = "2026-11-21T10:00:00+00:00"


def freshness_evidence(**entry):
    return {"evaluated_at": CHECKED, "pins": {"ruff": "0.17.5"},
            "tools": {"ruff": {"latest": "0.17.6", "checked_at": CHECKED, **entry}}}


def test_unchanged_ruff_is_separately_update_available_with_known_pr():
    observed = {"items": [item("ruff", "ruff 0.17.5")]}
    evidence = freshness_evidence(pr="https://github.com/jesuserro/workstationkit/pull/123")
    assert v.tooling_rows(observed, observed)[0]["status"] == "unchanged"
    row = f.rows(observed["items"], evidence)[0]
    assert row["freshness"] == "UPDATE AVAILABLE"
    assert row["pin"] == "0.17.5" and row["latest"] == "0.17.6"
    assert row["checked"] == CHECKED and row["evidence"] == "age=0s"
    md = v.tooling_report_markdown(observed, observed, freshness=evidence)
    ui_spec = importlib.util.spec_from_file_location("tooling_open", ROOT / "scripts/maintenance/tooling_open.py")
    ui = importlib.util.module_from_spec(ui_spec)
    ui_spec.loader.exec_module(ui)
    rendered = ui.markdown_to_safe_html(md)
    assert "UNCHANGED: 1" in rendered and "UPDATE AVAILABLE" in rendered
    assert CHECKED in rendered and 'href="https://github.com/jesuserro/workstationkit/pull/123"' in rendered
    assert "UNCHANGED does not mean latest" in rendered


@pytest.mark.parametrize("entry,evaluated,expected", [
    ({"latest": "0.17.5"}, CHECKED, "UP TO DATE"),
    ({"latest": "0.17.5"}, "2026-11-21T16:00:00+00:00", "UNVERIFIED"),
    ({"latest": "0.17.5", "error": "offline"}, CHECKED, "UNVERIFIED"),
    ({"latest": "0.17.5", "checked_at": "tomorrow"}, CHECKED, "UNVERIFIED"),
    ({"latest": "0.17.5", "checked_at": "2026-11-22T10:00:00Z"}, CHECKED, "UNVERIFIED"),
    ({"hold": "security review pending"}, CHECKED, "HOLD"),
    ({"latest": "0.17.4"}, CHECKED, "UNVERIFIED"),
])
def test_freshness_requires_recent_valid_success(entry, evaluated, expected):
    evidence = freshness_evidence(**entry)
    evidence["evaluated_at"] = evaluated
    row = f.rows([item("ruff", "ruff 0.17.5")], evidence)[0]
    assert row["freshness"] == expected
    assert row["pr"] == "not observed"


def test_installed_and_pin_must_both_match_latest():
    evidence = freshness_evidence(latest="0.17.6")
    assert f.rows([item("ruff", "ruff 0.17.6")], evidence)[0]["freshness"] == "UPDATE AVAILABLE"
    evidence["pins"]["ruff"] = "0.17.6"
    assert f.rows([item("ruff", "ruff 0.17.5")], evidence)[0]["freshness"] == "UPDATE AVAILABLE"
    assert f.rows([item("ruff", "", "timeout")], evidence)[0]["freshness"] == "UNVERIFIED"


def test_bounded_cache_offline_failure_and_recovery(tmp_path, monkeypatch):
    import datetime as dt

    cache = tmp_path / "cache.json"
    now = dt.datetime.fromisoformat(CHECKED)
    monkeypatch.setattr(f, "approved_pins", lambda _: {"ruff": "0.17.5"})
    calls = []

    def fetch(tool):
        calls.append(tool)
        return {"latest": "0.17.6", "source": "official"}

    first = f.collect(ROOT, ["ruff", "unknown"], cache=cache, now=now, fetch=fetch)
    assert calls == ["ruff"] and first["tools"]["ruff"]["checked_at"] == CHECKED
    f.collect(ROOT, ["ruff"], cache=cache, now=now, fetch=fetch)
    assert calls == ["ruff"]  # fresh cache makes no requests
    original = cache.read_bytes()
    offline = f.collect(ROOT, ["ruff"], cache=cache, now=now, offline=True, fetch=fetch)
    assert calls == ["ruff"] and cache.read_bytes() == original
    assert f.rows([item("ruff", "0.17.5")], offline)[0]["freshness"] == "UNVERIFIED"

    def fail(_):
        raise OSError("offline")

    later = now + dt.timedelta(hours=7)
    failed = f.collect(ROOT, ["ruff"], cache=cache, now=later, fetch=fail)
    row = f.rows([item("ruff", "0.17.5")], failed)[0]
    assert row["freshness"] == "UNVERIFIED" and row["checked"] == CHECKED
    assert row["evidence"] == "age=25200s" and "unavailable" in row["note"]
    f.collect(ROOT, ["ruff"], cache=cache, now=later, fetch=fetch)
    assert calls == ["ruff"]  # bounded failure retry cooldown
    recovered = f.collect(ROOT, ["ruff"], cache=cache, now=later + dt.timedelta(minutes=16), fetch=fetch)
    assert calls == ["ruff", "ruff"] and "error" not in recovered["tools"]["ruff"]


@pytest.mark.parametrize("response", ['[]', '{"tag_name":"nightly"}', '{"tag_name":"0.17.6","prerelease":true}'])
def test_invalid_upstream_is_nonfatal(tmp_path, monkeypatch, response):
    def run(args, **kwargs):
        assert kwargs["timeout"] == 4
        assert "--max-time" in args and "--retry" not in args
        return subprocess.CompletedProcess(args, 0, response, "")

    monkeypatch.setattr(f, "approved_pins", lambda _: {})
    monkeypatch.setattr(f, "review_decisions", lambda _: {})
    monkeypatch.setattr(f.subprocess, "run", run)
    evidence = f.collect(ROOT, ["ruff"], cache=tmp_path / "cache", fetch=f.fetch_release)
    assert "error" in evidence["tools"]["ruff"]


def test_pins_read_git_head_not_working_copy(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    pin = tmp_path / "nix/pkgs/astral-binaries.nix"
    pin.parent.mkdir(parents=True)
    pin.write_text('  ruff = mkAstralBinary {\n    pname = "ruff";\n    version = "0.17.5";\n  };\n')
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "core.hooksPath=/dev/null", "-c", "user.name=Test",
                    "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"], check=True)
    pin.write_text(pin.read_text().replace("0.17.5", "0.17.6"))
    assert f.approved_pins(tmp_path) == {"ruff": "0.17.5"}


def test_cache_write_failure_and_corrupt_cache_are_nonfatal(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "approved_pins", lambda _: {"ruff": "0.17.5"})
    cache = tmp_path / "cache"
    cache.write_text("invalid json")
    fetch = lambda _: {"latest": "0.17.6"}
    evidence = f.collect(ROOT, ["ruff"], cache=cache, fetch=fetch)
    assert evidence["tools"]["ruff"]["latest"] == "0.17.6"
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    evidence = f.collect(ROOT, ["ruff"], cache=blocker / "cache", fetch=fetch)
    row = f.rows([item("ruff", "0.17.5")], evidence)[0]
    assert row["freshness"] == "UPDATE AVAILABLE" and "cache could not be saved" in row["note"]


def test_cli_explicit_freshness_snapshot_never_checks_network(tmp_path):
    after = tmp_path / "after.json"
    after.write_text(json.dumps({"items": [item("ruff", "0.17.5"), item("ty", "0.0.105")]}))
    evidence = tmp_path / "evidence.json"
    evidence.write_text(json.dumps(freshness_evidence()))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/versions_inventory.py"), "report",
         "--before", str(after), "--after", str(after), "--freshness-evidence", str(evidence)],
        check=True, capture_output=True, text=True, timeout=5,
    )
    assert "UPDATE AVAILABLE" in result.stdout and CHECKED in result.stdout
    assert "| ty | unknown | not observed | UNVERIFIED |" in result.stdout
    assert len(list(tmp_path.iterdir())) == 2


def test_cloudflare_cli_is_a_separate_read_only_inventory_probe(monkeypatch):
    cf = next(p for p in v.LINUX_PROBES if p.name == "Cloudflare CLI")
    tunnel = next(p for p in v.LINUX_PROBES if p.name == "cloudflared")
    assert cf.command == ("cf", "--version")
    assert cf.owner_hint == "Nix/Home Manager" and cf.category == "infra"
    assert cf.executable == "cf" and tunnel.executable == "cloudflared"
    monkeypatch.setattr(
        v.shutil,
        "which",
        lambda name: "/home/jesus/.nix-profile/bin/cf" if name == "cf" else None,
    )

    class Runner:
        def run(self, args, timeout):
            assert tuple(args) == ("cf", "--version")
            return v.CommandResult(tuple(args), 0, "cf version 1.0.0-rc.2\n")

    row = v.probe_linux_tool(cf, Runner(), 3)
    assert row["status"] == "ok" and row["version"] == "cf version 1.0.0-rc.2"
    assert row["owner"] == "Nix/Home Manager"


def test_cloudflare_candidate_lock_has_official_runtime_only_sources():
    package_dir = ROOT / "nix/pkgs/cloudflare-cli"
    manifest = json.loads((package_dir / "package.json").read_text())
    lock = json.loads((package_dir / "package-lock.json").read_text())
    source = json.loads((package_dir / "source.json").read_text())
    assert manifest["name"] == source["name"] == "cf"
    assert manifest["version"] == source["version"] == "1.0.0-rc.2"
    assert manifest["bin"] == {"cf": "./bin/cf", "cloudflare": "./bin/cf"}
    assert manifest["engines"] == source["engines"]
    assert "^24.22.0" in manifest["engines"]["node"]
    assert "devDependencies" not in manifest and "scripts" not in manifest
    assert manifest["dependencies"] == lock["packages"][""]["dependencies"]
    assert lock["packages"][""]["version"] == manifest["version"]
    assert (
        source["dist"]["tarball"] == "https://registry.npmjs.org/cf/-/cf-1.0.0-rc.2.tgz"
    )
    assert source["dist"]["integrity"].startswith("sha512-")
    for name, entry in lock["packages"].items():
        if name:
            assert entry["resolved"].startswith("https://registry.npmjs.org/")
            assert entry["integrity"].startswith("sha512-")


@pytest.mark.parametrize("profile", ["home", "office"])
def test_cloudflare_has_one_evaluated_owner_separate_from_tunnel(profile):
    expression = (
        f"let f = builtins.getFlake (toString {ROOT}); "
        f'ps = f.homeConfigurations."jesus@{profile}-wsl".config.home.packages; '
        'in map (p: { name = p.pname or ""; version = p.version or ""; }) '
        '(builtins.filter (p: builtins.elem (p.pname or "") '
        '[ "cloudflare-cli" "cf" "cloudflared" "wrangler" ]) ps)'
    )
    result = subprocess.run(
        ["nix", "eval", "--impure", "--json", "--expr", expression],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    rows = json.loads(result.stdout)
    assert sorted(rows, key=lambda row: row["name"]) == [
        {"name": "cloudflare-cli", "version": "1.0.0-rc.2"},
        {"name": "cloudflared", "version": "2026.11.1"},
    ]
    ownership = (ROOT / "docs/TOOL_OWNERSHIP.md").read_text()
    assert "automatic updates HOLD" in ownership
    assert "Project-local only" in ownership
    assert "no additional WSL MCP" in ownership


def test_reconcile_seven_events_nine_versions_and_one_installation():
    before_items = [item(f"tool-{n}", "1") for n in range(9)]
    after_items = [item(f"tool-{n}", "2") for n in range(9)]
    before_items.append(item("cf", "", "missing"))
    after_items.append(item("cf", "1.0.0-rc.2"))
    events = [{"phase": "Nix/Home Manager", "state": "UPDATED", "item": f"package-{n}",
               "before": "1", "after": "2", "message": "verified"} for n in range(7)]
    # Duplicate capture and repeated inventory entries must not inflate either count.
    md = v.tooling_report_markdown(
        {"items": before_items + before_items[:1]},
        {"items": after_items + after_items[:1]}, events=events + events[:1],
    )
    assert "Observed versions: 9 changes; 1 new installations" in md
    assert "Maintenance events (deduplicated): updated: 7" in md
    assert "Do not add these counts" in md
    assert md.count("| Nix/Home Manager | updated | package-0 |") == 1


@pytest.mark.parametrize("previous_status", ["missing", "timeout", "unknown"])
def test_only_confirmed_absence_proves_new_installation(previous_status):
    md = v.tooling_report_markdown(
        {"items": [item("cf", "", previous_status)]},
        {"items": [item("cf", "1.0.0-rc.2")]},
    )
    count = 1 if previous_status == "missing" else 0
    assert f"Observed versions: 0 changes; {count} new installations" in md


def test_newly_tracked_tool_and_whole_missing_baseline_are_not_installations():
    after = {"items": [item("cf", "1.0.0-rc.2")]}
    for before in (None, {"items": [item("other")]}):
        md = v.tooling_report_markdown(before, after)
        assert "Observed versions: 0 changes; 0 new installations" in md


def test_chatgpt_pending_evidence_is_neither_failed_nor_confirmed():
    evidence = {"package_id": "OpenAI.ChatGPT", "status": "WARN", "exit_code": "0",
                "version_target": "26.1013.4894.0", "version_after": "", "message": "legacy WARN"}
    text = v._winget_result_text(evidence)
    assert "PENDING_VERIFICATION" in text and "observed unknown" in text
    assert "maintenance-reverify-chatgpt" in text
    assert "FAILED" not in text and "(verified)" not in text


@pytest.mark.parametrize("name,pin", [
    ("Neon", "9.6.0"), ("Vercel", "65.14.0"), ("cloudflared", "2026.11.1"),
    ("Desktop Commander", "0.3.4"),
])
def test_extended_freshness_offline_evidence(name, pin):
    key = f.ALIASES.get(name, name)
    evidence = {"evaluated_at": CHECKED, "pins": {key: pin},
                "tools": {key: {"latest": pin, "checked_at": CHECKED}}}
    observed = item(name, pin, active_version=pin, active_status="ok")
    assert f.rows([observed], evidence)[0]["freshness"] == "UP TO DATE"
    evidence["tools"][key]["error"] = "network unavailable"
    assert f.rows([observed], evidence)[0]["freshness"] == "UNVERIFIED"


def test_explicit_neon_hold_survives_network_unknown_without_promoting():
    evidence = {"evaluated_at": CHECKED, "pins": {"neon": "9.6.0"},
                "decisions": {"neon": {"candidate": "9.9.2", "hold": "authenticated_readonly=AUTH_REQUIRED"}},
                "tools": {"neon": {"error": "network unknown"}}}
    row = f.rows([item("Neon", "9.6.0")], evidence)[0]
    assert (row["pin"], row["candidate"], row["installed"], row["freshness"]) == (
        "9.6.0", "9.9.2", "9.6.0", "HOLD")
    assert row["latest"] == "not observed" and "AUTH_REQUIRED" in row["note"]


def test_cf_beta_requires_explicit_hold_and_never_becomes_up_to_date():
    evidence = {"evaluated_at": CHECKED, "pins": {"cloudflare-cli": "1.0.0-rc.2"},
                "tools": {"cloudflare-cli": {"latest": "1.0.0-rc.2", "checked_at": CHECKED}}}
    observed = [item("Cloudflare CLI", "cf 1.0.0-rc.2")]
    assert f.rows(observed, evidence)[0]["freshness"] == "UNVERIFIED"
    evidence["decisions"] = {"cloudflare-cli": {"candidate": "1.0.0-rc.2", "hold": "manual review"}}
    row = f.rows(observed, evidence)[0]
    assert row["freshness"] == "HOLD" and row["installed"] == "1.0.0-rc.2"


def test_dc_candidate_live_deduplication_and_conflicting_observations():
    evidence = {"evaluated_at": CHECKED, "pins": {"desktop-commander": "0.3.4"},
                "tools": {"desktop-commander": {"latest": "0.3.4", "checked_at": CHECKED}}}
    observed = item("Desktop Commander", "0.3.4", "unknown", category="tunnel",
                    active_version="0.3.3", active_status="ok")
    rows = f.rows([observed, dict(observed), item("Desktop Commander", "0.3.4", category="mcp")], evidence)
    assert len(rows) == 1
    row = rows[0]
    assert (row["pin"], row["active"], row["candidate"], row["freshness"]) == (
        "0.3.4", "0.3.3", "0.3.4", "UPDATE AVAILABLE")
    unknown = dict(observed, active_version="", active_status="unknown")
    assert f.rows([unknown], evidence)[0]["freshness"] == "UNVERIFIED"
    assert f.rows([observed, dict(observed, active_version="0.3.4")], evidence)[0]["freshness"] == "UNVERIFIED"


@pytest.mark.parametrize("tool,package,latest", [
    ("neon", "neon", "9.9.2"), ("vercel", "@vercel/vc-native-linux-x64", "65.14.0"),
    ("cloudflare-cli", "cf", "1.0.0-rc.2"),
    ("desktop-commander", "@wonderwhy-er/desktop-commander", "0.3.4"),
    ("cloudflared", None, "2026.11.1"),
])
def test_extended_detectors_reuse_validation_with_bounded_transport(monkeypatch, tool, package, latest):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["timeout"] == 4 and "--max-time" in args and "--max-filesize" in args
        data = ({"name": package, "version": latest, "dist": {"integrity": "sha512-fixture"}}
                if package else {"tag_name": latest, "draft": False, "prerelease": False})
        return subprocess.CompletedProcess(args, 0, json.dumps(data), "")

    monkeypatch.setattr(f.subprocess, "run", run)
    result = f.fetch_release(tool)
    assert result["latest"] == latest and len(calls) == 1
    assert result["source"].startswith("https://")


def test_extended_committed_pins_holds_and_cache_alias_dedup(tmp_path, monkeypatch):
    import datetime as dt

    files = {
        "nix/pkgs/neon-cli.nix": '  # freshness-hold: 9.9.2 authenticated_readonly=AUTH_REQUIRED\n  version = "9.6.0";',
        "nix/pkgs/cloudflare-cli.nix": '  # freshness-hold: 1.0.0-rc.2 manual review\n  version = "1.0.0-rc.2";',
        "nix/pkgs/vercel-native.nix": '  version = "65.14.0";',
        "nix/pkgs/cloudflared.nix": '  version = "2026.11.1";',
        str(f.upstream.PINS): json.dumps({"desktopCommander": {"version": "0.3.4"}}),
    }
    monkeypatch.setattr(f, "committed_file", lambda _, path: files.get(path, ""))
    assert f.approved_pins(tmp_path) == {"neon": "9.6.0", "vercel": "65.14.0", "cloudflare-cli": "1.0.0-rc.2",
                                         "cloudflared": "2026.11.1", "desktop-commander": "0.3.4"}
    calls = []

    def fetch(tool):
        calls.append(tool)
        return {"latest": "9.9.2"}

    cache = tmp_path / "cache.json"
    now = dt.datetime.fromisoformat(CHECKED)
    first = f.collect(tmp_path, ["Neon", "neon", "Neon legacy alias"], cache=cache, now=now, fetch=fetch)
    f.collect(tmp_path, ["Neon"], cache=cache, now=now, fetch=fetch)
    assert calls == ["neon"]
    assert first["decisions"]["neon"]["hold"] == "authenticated_readonly=AUTH_REQUIRED"
    offline = f.collect(tmp_path, ["Neon"], cache=cache, now=now, offline=True, fetch=fetch)
    assert f.rows([item("Neon", "9.6.0")], offline)[0]["freshness"] == "HOLD"
