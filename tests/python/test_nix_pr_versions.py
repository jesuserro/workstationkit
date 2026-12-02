"""Contracts for the flake PR closure forecast; unknowns stay explicit."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "nix_pr_versions", ROOT / "scripts/nix_pr_versions.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def package(name="codex", version="1.0", drv="a"):
    return {"name": name, "version": version, "drvPath": f"/nix/store/{drv}.drv"}


def profile(*packages):
    return {"packages": report.parse_packages(list(packages)), "error": ""}


def test_versions_derivations_additions_removals_and_unknowns():
    before = profile(
        package(), package("git"), package("removed"), package("wrapper", None)
    )
    after = profile(
        package(version="2.0"),
        package("git", drv="b"),
        package("added"),
        package("wrapper", None),
    )
    rows = {row[0]: row[1:] for row in report.compare(before, after)}
    assert rows["codex"] == ("1.0", "2.0", "UPDATED")
    assert rows["git"] == ("1.0", "1.0", "DERIVATION_CHANGED")
    assert rows["removed"] == ("1.0", "—", "REMOVED")
    assert rows["added"] == ("—", "1.0", "ADDED")
    assert rows["wrapper"] == (
        "NO_VERIFICADO",
        "NO_VERIFICADO",
        "NO_VERIFICADO: version metadata missing",
    )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        [None],
        [{}],
        [package(version=12)],
        [package(), package(version="2")],
        [{**package(), "drvPath": "unknown"}],
    ],
)
def test_invalid_or_ambiguous_metadata_is_rejected(bad):
    with pytest.raises((TypeError, ValueError)):
        report.parse_packages(bad)


@pytest.mark.parametrize(
    "before,after",
    [
        (None, profile(package())),
        ({"packages": {}, "error": "evaluation failed"}, profile(package())),
        (profile(package()), None),
        ({"packages": None}, profile(package())),
    ],
)
def test_missing_profile_is_not_reported_as_mass_addition_or_removal(before, after):
    rows = report.compare(before, after)
    assert len(rows) == 1
    assert rows[0][1:3] == (report.UNKNOWN, report.UNKNOWN)
    assert rows[0][3].startswith(report.UNKNOWN)


def test_render_escapes_markdown_and_html_and_separates_profiles():
    data = {
        "profiles": {"jesus@home-wsl": profile(package("evil|<x>\nnext"))},
        "inputs": {"nixpkgs": {"rev": "abc"}},
    }
    text = report.render(data, data)
    assert "evil&#124;&lt;x&gt; next" in text
    assert "| Name | BEFORE | AFTER | Status | Profile |" in text
    assert "jesus@home-wsl" in text and "jesus@office-wsl" in text
    assert "missing profile data" in text
    assert "activation forecast, not installed" in text
    assert "successful independent CI before merging" in text
    assert "Runtime membership: NO_VERIFICADO in this body" in text
    assert "base runtime closure is never built" in text
    assert "pending dispatched test.yml" in text
    assert "make nix-check`: NO_VERIFICADO" in text
    assert "<details>" in text


def test_no_changes_is_explicit_and_input_revisions_are_only_context():
    data = {"profiles": {p: profile(package()) for p in report.PROFILES}}
    before = {**data, "inputs": {"nixpkgs": {"rev": "old"}}}
    after = {**data, "inputs": {"nixpkgs": {"rev": "new"}}}
    text = report.render(before, after)
    assert "No declared package changes." in text
    assert "UNCHANGED=2" in text
    assert "| nixpkgs | old | new |" in text


def test_added_package_with_missing_version_counts_both_facts():
    before = {"profiles": {p: profile() for p in report.PROFILES}}
    after = {"profiles": {p: profile(package(version=None)) for p in report.PROFILES}}
    text = report.render(before, after)
    assert "ADDED=2" in text and "NO_VERIFICADO=2" in text
    assert "ADDED · NO_VERIFICADO: version metadata missing" in text


def test_snapshot_uses_locked_profile_evaluations_and_handles_failure(
    tmp_path, monkeypatch
):
    (tmp_path / "flake.lock").write_text(
        json.dumps({"nodes": {"nixpkgs": {"locked": {"rev": "exact"}}}})
    )
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["check"] and kwargs["timeout"] == 300
        if any("office-wsl" in arg for arg in args):
            raise subprocess.CalledProcessError(1, args, stderr="sensitive stderr")
        return subprocess.CompletedProcess(args, 0, json.dumps([package()]))

    monkeypatch.setattr(report.subprocess, "run", run)
    data = report.snapshot(tmp_path, closure=False)
    assert len(calls) == 2
    assert all("--no-update-lock-file" in call for call in calls)
    assert all(call[-1] == report.PACKAGE_EXPR for call in calls)
    assert data["profiles"]["jesus@home-wsl"]["packages"]["codex"]["version"] == "1.0"
    assert "CalledProcessError" in data["profiles"]["jesus@office-wsl"]["error"]
    assert "sensitive stderr" not in json.dumps(data)


def test_updater_updates_pr_body_and_delegates_builds_without_skipping_ci():
    wf = yaml.safe_load((ROOT / ".github/workflows/update-flake-lock.yml").read_text())
    steps = wf["jobs"]["lockfile"]["steps"]
    runs = "\n".join(step.get("run", "") for step in steps)
    assert "nix build" not in runs and "make home-build-all" not in runs
    assert runs.index("snapshot --output") < runs.index("nix flake update")
    assert runs.index("nix flake update") < runs.index("--after")
    assert 'mktemp -d "$RUNNER_TEMP/' in runs
    # CI is no longer dispatched: the maintenance App authors the PR, so the
    # ordinary pull_request run starts without an approval hold.
    assert "gh workflow run test.yml" not in runs
    cpr = next(step for step in steps if step.get("id") == "cpr")
    assert cpr["with"]["token"] == "${{ steps.app-token.outputs.token }}"
    assert "body-path" in cpr["with"] and "body" not in cpr["with"]
    assert "gh pr comment" not in runs
    ci = (ROOT / ".github/workflows/test.yml").read_text()
    assert (
        "make workstation-check pkc-acpx-check"
        in ci
    )


def test_nix_extraction_expression_without_daemon():
    nix = shutil.which("nix")
    if not nix:
        pytest.skip("nix unavailable")
    # Pure expression exercises the exact --apply expression without a daemon,
    # downloads, package builds or any fabricated real profile evidence.
    expression = (
        "(" + report.PACKAGE_EXPR + ") "
        '[{ pname = "fixture"; version = "1.0"; drvPath = "/nix/store/fixture.drv"; } '
        '{ name = "fixture-wrapper"; drvPath = "/nix/store/wrapper.drv"; } '
        '{ pname = "real-metadata"; name = "misleading-99"; version = "2.3"; '
        'drvPath = "/nix/store/not-a-version-88.drv"; } '
        '{ name = "python3-3.13.17-env"; drvPath = "/nix/store/python-env.drv"; }]'
    )
    result = subprocess.run(
        [nix, "--store", "dummy://", "eval", "--json", "--expr", expression],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    packages = report.parse_packages(json.loads(result.stdout))
    assert packages["fixture"]["version"] == "1.0"
    assert packages["fixture-wrapper"]["version"] is None
    assert packages["real-metadata"]["version"] == "2.3"
    assert packages["python3-3.13.17-env"]["version"] is None


@pytest.mark.parametrize(
    "failure",
    [
        FileNotFoundError("nix unavailable"),
        subprocess.TimeoutExpired(["nix"], 300),
        ValueError("invalid JSON"),
    ],
)
def test_failed_evaluations_remain_explicit_unknowns(tmp_path, monkeypatch, failure):
    (tmp_path / "flake.lock").write_text('{"nodes": {}}')

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(report.subprocess, "run", fail)
    snapshot = report.snapshot(tmp_path)
    text = report.render(snapshot, snapshot)
    assert "NO_VERIFICADO" in text and type(failure).__name__ in text
    assert "BEFORE: profile evaluation/parsing failed" in text
    assert "AFTER: profile evaluation/parsing failed" in text
    assert "No declared package changes." not in text
    assert "ADDED=0" in text and "REMOVED=0" in text


def test_long_change_list_is_collapsible():
    before = {"profiles": {p: profile() for p in report.PROFILES}}
    after = {
        "profiles": {
            p: profile(*(package(f"tool-{i}") for i in range(20)))
            for p in report.PROFILES
        }
    }
    text = report.render(before, after)
    assert "ADDED=40" in text
    assert "<details><summary>Changed declared packages</summary>" in text
    assert text.count("<details>") == text.count("</details>")


@pytest.mark.parametrize("versions", [(None, None), ("1.0", None), (None, "2.0")])
def test_unknown_versions_do_not_hide_derivation_changes(versions):
    old, new = versions
    before = {"profiles": {p: profile(package(version=old)) for p in report.PROFILES}}
    after = {
        "profiles": {p: profile(package(version=new, drv="b")) for p in report.PROFILES}
    }
    text = report.render(before, after)
    assert "DERIVATION_CHANGED=2" in text
    assert "NO_VERIFICADO=2" in text
    assert "DERIVATION_CHANGED · NO_VERIFICADO: version metadata missing" in text
    assert "UPDATED=0" in text
    assert "No declared package changes." not in text


def test_dispatched_ci_builds_both_profiles_unconditionally(tmp_path):
    ci = yaml.safe_load((ROOT / ".github/workflows/test.yml").read_text())
    steps = ci["jobs"]["nix-validate"]["steps"]
    detection = next(step for step in steps if step.get("id") == "nix")
    output = tmp_path / "github-output"
    subprocess.run(
        [
            "bash",
            "-eu",
            "-c",
            detection["run"]
            .replace("${{ github.event_name }}", "workflow_dispatch")
            .replace("${{ github.event.pull_request.base.sha }}", "invalid-pr-base"),
        ],
        cwd=tmp_path,
        env={"GITHUB_OUTPUT": str(output), "EVENT": "workflow_dispatch"},
        check=True,
    )
    assert output.read_text() == "changed=true\n"
    build = next(step for step in steps if "make workstation-check pkc-acpx-check" in step.get("run", ""))
    assert build["if"] == "steps.nix.outputs.changed == 'true'"
    result = subprocess.run(
        ["make", "--no-print-directory", "-n", "workstation-check", "pkc-acpx-check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    for p in report.PROFILES:
        assert f'homeConfigurations."{p}".activationPackage' in result.stdout
    assert result.stdout.count("nix build --no-update-lock-file --no-link") == 2


def drv(name, pname=None, version=None, key=None, fixed=False, structured=True):
    """One record in `nix derivation show` v4 JSON (store prefix omitted)."""
    meta = {"name": name}
    if pname:
        meta |= {"pname": pname, "version": version}
    record = {
        "name": name,
        "env": {} if structured else meta,
        "outputs": {"out": {"path": f"{key or name}-out"}},
        "version": 4,
    }
    if structured:
        record["structuredAttrs"] = meta
    if fixed:
        record["outputs"]["out"] = {"hash": "sha256-x", "method": "flat"}
    return f"{key or name}.drv", record


def closure_profile(*records):
    payload = {"version": 4, "derivations": dict(records)}
    return {
        "packages": {},
        "error": "",
        "closure": {
            "drv": "/nix/store/top.drv",
            "derivations": report.parse_closure(payload),
            "error": "",
        },
    }


def test_parse_closure_reads_explicit_metadata_only_in_both_formats():
    v4 = report.parse_closure(
        {
            "version": 4,
            "derivations": dict(
                [
                    drv("git-2.54.0", "git", "2.54.0", key="a"),
                    drv("python3-3.13.17-env", key="b"),
                    drv("src.tar.gz", key="c", fixed=True),
                ]
            ),
        }
    )
    assert v4["/nix/store/a.drv"]["pname"] == "git"
    assert v4["/nix/store/a.drv"]["version"] == "2.54.0"
    assert v4["/nix/store/a.drv"]["outputs"] == ["/nix/store/a-out"]
    # The v4 top-level "version": 4 is the format, never a package version.
    assert v4["/nix/store/b.drv"]["version"] is None
    assert v4["/nix/store/b.drv"]["pname"] is None
    assert v4["/nix/store/c.drv"]["fixed"] is True
    old = report.parse_closure(
        {
            "/nix/store/d.drv": {
                "outputs": {"out": {"path": "/nix/store/d-out"}},
                "env": {"name": "zsh-5.9", "pname": "zsh", "version": "5.9"},
            },
            "/nix/store/e.drv": {
                "outputs": {"out": {"path": "/nix/store/e-out"}},
                "env": {
                    "__json": json.dumps(
                        {"name": "uv-1", "pname": "uv", "version": "1"}
                    )
                },
            },
        }
    )
    assert old["/nix/store/d.drv"]["name"] == "zsh-5.9"
    assert old["/nix/store/d.drv"]["version"] == "5.9"
    assert old["/nix/store/e.drv"]["pname"] == "uv"


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        {"derivations": {}},
        {"x.drv": {"name": "x"}},
        {"x": {"name": "x", "outputs": {"out": {}}}},
    ],
)
def test_parse_closure_rejects_invalid_payloads(bad):
    with pytest.raises((TypeError, ValueError)):
        report.parse_closure(bad)


def test_closure_statuses_cover_transitive_and_derivation_only_changes():
    before = closure_profile(
        drv("codex-1.0", "codex", "1.0", key="c1"),
        drv("openssl-3.5", "openssl", "3.5", key="o1"),
        drv("python3-3.9", "python3", "3.9", key="p9"),
        drv("python3-3.13", "python3", "3.13", key="p13"),
        drv("gone-1", "gone", "1", key="g1"),
        drv("same-1", "same", "1", key="s1"),
        drv("setup-hook.sh", key="h1"),
        drv("old.tar.gz", key="f1", fixed=True),
    )
    after = closure_profile(
        drv("codex-1.1", "codex", "1.1", key="c2"),
        drv("openssl-3.5", "openssl", "3.5", key="o2"),
        drv("python3-3.9", "python3", "3.9", key="p9"),
        drv("python3-3.10", "python3", "3.10", key="p10"),
        drv("new-2", "new", "2", key="n2"),
        drv("same-1", "same", "1", key="s1"),
        drv("setup-hook.sh", key="h2"),
        drv("new.tar.gz", key="f2", fixed=True),
        drv("new2.tar.gz", key="f3", fixed=True),
    )
    rows, stats = report.compare_closure(before, after)
    by = {r["name"]: r for r in rows}
    assert (by["codex"]["before"], by["codex"]["after"], by["codex"]["status"]) == (
        "1.0",
        "1.1",
        "UPDATED",
    )
    assert by["openssl"]["status"] == "DERIVATION_CHANGED"
    assert (by["python3"]["before"], by["python3"]["after"]) == (
        "3.9, 3.13",
        "3.9, 3.10",
    )
    assert by["python3"]["status"] == "UPDATED"
    assert (by["gone"]["after"], by["gone"]["status"]) == ("—", "REMOVED")
    assert (by["new"]["before"], by["new"]["status"]) == ("—", "ADDED")
    assert by["same"]["status"] == "UNCHANGED"
    hook = by["setup-hook.sh"]
    assert hook["versioned"] is False
    assert (
        hook["status"] == "DERIVATION_CHANGED · NO_VERIFICADO: version metadata missing"
    )
    assert hook["before"] == hook["after"] == "NO_VERIFICADO"
    assert all(r["runtime"] in ("NO_VERIFICADO", "—") for r in rows)
    assert "old.tar.gz" not in by and "new.tar.gz" not in by
    assert stats == {
        "derivations": (8, 9),
        "fixed_added": 2,
        "fixed_removed": 1,
        "runtime_paths": None,
    }


def test_runtime_membership_uses_only_built_candidate_paths():
    before = closure_profile(
        drv("python3-3.13", "python3", "3.13", key="p13"),
        drv("gone-1", "gone", "1", key="g"),
    )
    after = closure_profile(
        drv("python3-3.13", "python3", "3.13", key="p13"),
        drv("python3-3.14", "python3", "3.14", key="p14"),
        drv("gcc-15", "gcc", "15", key="gcc"),
    )
    live = {"paths": ["/nix/store/p14-out"], "error": ""}
    by = {r["name"]: r for r in report.compare_closure(before, after, live)[0]}
    assert by["python3"]["runtime"] == "runtime: 3.14"
    assert by["gcc"]["runtime"] == "build-only"
    assert by["gone"]["runtime"] == "—"
    failed = {"paths": [], "error": "runtime closure query failed (CalledProcessError)"}
    by = {r["name"]: r for r in report.compare_closure(before, after, failed)[0]}
    assert by["gcc"]["runtime"] == "NO_VERIFICADO"


@pytest.mark.parametrize(
    "before_closure",
    [
        None,
        {
            "drv": "",
            "derivations": {},
            "error": "derivation closure failed (TimeoutExpired)",
        },
    ],
)
def test_missing_closure_is_unknown_not_mass_addition(before_closure):
    before = {"packages": {}, "error": ""}
    if before_closure:
        before["closure"] = before_closure
    after = closure_profile(drv("codex-1.0", "codex", "1.0"))
    rows, stats = report.compare_closure(before, after)
    assert len(rows) == 1 and stats == {}
    assert rows[0]["status"].startswith("NO_VERIFICADO: BEFORE:")
    profiles = {p: before for p in report.PROFILES}
    text = report.render(
        {"profiles": profiles}, {"profiles": {p: after for p in report.PROFILES}}
    )
    assert "No closure changes." not in text
    assert "| ADDED |" not in text.split("### Declared")[0].replace(
        "| UPDATED | DERIVATION_CHANGED | ADDED |", ""
    )


def test_render_merges_equal_profiles_and_keeps_differences_visible():
    base = closure_profile(
        drv("codex-1.0", "codex", "1.0", key="c1"), drv("git-2", "git", "2", key="g")
    )
    home = closure_profile(
        drv("codex-1.1", "codex", "1.1", key="c2"), drv("git-2", "git", "2", key="g")
    )
    office = closure_profile(
        drv("codex-1.1", "codex", "1.1", key="c2"), drv("git-3", "git", "3", key="g3")
    )
    text = report.render(
        {"profiles": {p: base for p in report.PROFILES}},
        {"profiles": {"jesus@home-wsl": home, "jesus@office-wsl": office}},
    )
    assert "| codex | 1.0 | 1.1 | UPDATED | home-wsl, office-wsl |" in text
    assert "| git | 2 | 2 | UNCHANGED | home-wsl |" in text
    assert "| git | 2 | 3 | UPDATED | office-wsl |" in text
    assert "Not found under an explicit `pname`" in text and "`starship`" in text
    assert "| AFTER runtime |" not in text
    assert text.count("<details>") == text.count("</details>")


def test_render_with_runtime_adds_column_and_build_status():
    data = closure_profile(drv("codex-1.0", "codex", "1.0", key="c"))
    live = {
        "profiles": {
            p: {"paths": ["/nix/store/c-out"], "error": ""} for p in report.PROFILES
        }
    }
    text = report.render(
        {"profiles": {p: data for p in report.PROFILES}},
        {"profiles": {p: data for p in report.PROFILES}},
        "passed",
        live,
    )
    assert "| Package | BEFORE | AFTER | Change | Profile | AFTER runtime |" in text
    assert (
        "| codex | 1.0 | 1.0 | UNCHANGED | home-wsl, office-wsl | runtime: 1.0 |"
        in text
    )
    assert "No closure changes." in text
    assert "both candidate profiles built in this run" in text
    assert "pending dispatched test.yml" not in text


def test_long_closure_reports_fit_pr_body_limit_and_point_to_artifact():
    before = closure_profile(
        *(drv(f"pkg{i}-1", f"pkg{i}", "1", key=f"a{i}") for i in range(3000))
    )
    after = closure_profile(
        *(drv(f"pkg{i}-2", f"pkg{i}", "2", key=f"b{i}") for i in range(3000))
    )
    snapshots = [
        {"profiles": {p: side for p in report.PROFILES}} for side in (before, after)
    ]
    full = report.render(*snapshots, limit=None)
    body = report.render(*snapshots)
    assert len(full) > report.BODY_LIMIT >= len(body)
    assert "more rows omitted to fit the PR body" in body
    assert f"`{report.ARTIFACT}` workflow artifact" in body
    assert "omitted" not in full
    assert body.count("<details>") == body.count("</details>")


def test_snapshot_instantiates_closure_without_building_and_hides_stderr(
    tmp_path, monkeypatch
):
    (tmp_path / "flake.lock").write_text(json.dumps({"nodes": {}}))
    calls = []
    shown = {
        "version": 4,
        "derivations": dict([drv("codex-1.0", "codex", "1.0", key="c")]),
    }

    def run(args, **kwargs):
        calls.append(args)
        assert kwargs["check"] and kwargs["timeout"] in (300, 600)
        if args[1] == "derivation":
            if "office" in calls[-2][-1]:
                raise subprocess.CalledProcessError(
                    1, args, stderr="secret /home/jesus"
                )
            return subprocess.CompletedProcess(args, 0, json.dumps(shown))
        if args[-1].endswith(".drvPath"):
            return subprocess.CompletedProcess(args, 0, "/nix/store/top.drv\n")
        return subprocess.CompletedProcess(args, 0, json.dumps([package()]))

    monkeypatch.setattr(report.subprocess, "run", run)
    data = report.snapshot(tmp_path)
    flat = [" ".join(call) for call in calls]
    assert not any(
        word in call for call in flat for word in ("nix build", "realise", "--realize")
    )
    assert all("--no-update-lock-file" in call for call in calls if call[1] == "eval")
    home = data["profiles"]["jesus@home-wsl"]["closure"]
    assert home["drv"] == "/nix/store/top.drv"
    assert home["derivations"]["/nix/store/c.drv"]["version"] == "1.0"
    office = data["profiles"]["jesus@office-wsl"]["closure"]
    assert office["error"] == "derivation closure failed (CalledProcessError)"
    assert "secret" not in json.dumps(data)


def test_runtime_queries_existing_paths_only(tmp_path, monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if args[0] == "nix":
            return subprocess.CompletedProcess(
                args, 0, f"/nix/store/{'o' if 'office-wsl' in args[-1] else 'h'}-gen"
            )
        if args[-1] == "/nix/store/o-gen":
            raise subprocess.CalledProcessError(1, args, stderr="path is not valid")
        return subprocess.CompletedProcess(
            args, 0, "/nix/store/h-gen\n/nix/store/dep\n"
        )

    monkeypatch.setattr(report.subprocess, "run", run)
    data = report.runtime(tmp_path)
    assert all(
        c[0] == "nix-store" and c[1:3] == ["--query", "--requisites"]
        for c in calls
        if c[0] != "nix"
    )
    assert not any("build" in c or "--realise" in c for c in calls)
    assert data["profiles"]["jesus@home-wsl"]["paths"] == [
        "/nix/store/dep",
        "/nix/store/h-gen",
    ]
    assert "candidate not built" in data["profiles"]["jesus@office-wsl"]["error"]
    assert "not valid" not in json.dumps(data)


def test_ci_reuses_candidate_build_for_runtime_forecast_without_pr_writes():
    ci = yaml.safe_load((ROOT / ".github/workflows/test.yml").read_text())
    job = ci["jobs"]["nix-validate"]
    steps = job["steps"]
    names = [step.get("name", "") for step in steps]
    build = next(
        i for i, s in enumerate(steps) if "make workstation-check pkc-acpx-check" in s.get("run", "")
    )
    forecast = names.index("Closure forecast with candidate runtime membership")
    assert build < forecast
    run = steps[forecast]["run"]
    assert steps[forecast]["if"] == "steps.nix.outputs.changed == 'true'"
    assert "nix build" not in run and "home-build" not in run
    assert "runtime --output" in run and "--runtime" in run
    assert "GITHUB_STEP_SUMMARY" in run and "gh " not in run
    assert 'git merge-base "$PR_BASE" HEAD' in run
    assert "git rev-parse --verify HEAD^" in run
    upload = steps[forecast + 1]
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["with"]["name"] == report.ARTIFACT
    assert ci["permissions"] == {"contents": "read"}
    assert job["timeout-minutes"] <= 30


def test_updater_uploads_full_report_and_keeps_body_as_single_surface():
    wf = yaml.safe_load((ROOT / ".github/workflows/update-flake-lock.yml").read_text())
    steps = wf["jobs"]["lockfile"]["steps"]
    runs = "\n".join(step.get("run", "") for step in steps)
    assert "--full-output" in runs and "--runtime" not in runs
    upload = next(
        s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@")
    )
    assert upload["with"]["name"] == report.ARTIFACT
    assert "gh pr comment" not in runs and "gh pr edit" not in runs


def test_real_nix_derivation_show_fixture_without_daemon(tmp_path):
    nix = shutil.which("nix")
    if not nix:
        pytest.skip("nix unavailable")
    # A private chroot store: instantiation only, no daemon, network or build.
    (tmp_path / "f.nix").write_text(
        """let
  mk = a: derivation ({ builder = "/bin/sh"; system = builtins.currentSystem; } // a);
  src = mk { name = "fixture-src.tar.gz"; outputHashMode = "flat"; outputHashAlgo = "sha256";
    outputHash = "0000000000000000000000000000000000000000000000000000"; };
  dep = mk { name = "dep-2.0"; pname = "dep"; version = "2.0"; __structuredAttrs = true; inherit src; };
  old = mk { name = "old-1.5"; pname = "old"; version = "1.5"; };
in mk { name = "python3-3.13.17-env"; inherit dep old; }
"""
    )
    store = ["--store", f"local?root={tmp_path / 'root'}"]
    try:
        top = subprocess.run(
            [
                nix,
                *store,
                "eval",
                "--raw",
                "--file",
                str(tmp_path / "f.nix"),
                "drvPath",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
        shown = subprocess.run(
            [nix, *store, "derivation", "show", "--recursive", top],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"local chroot store unavailable: {type(exc).__name__}")
    finally:
        subprocess.run(["chmod", "-R", "u+w", str(tmp_path)], check=False)
    closure = report.parse_closure(json.loads(shown))
    by = {r["name"]: r for r in closure.values()}
    assert by["dep-2.0"]["pname"] == "dep" and by["dep-2.0"]["version"] == "2.0"
    assert by["old-1.5"]["version"] == "1.5"
    assert by["python3-3.13.17-env"]["version"] is None
    assert by["fixture-src.tar.gz"]["fixed"] is True
    assert all(
        o.startswith("/nix/store/") for r in closure.values() for o in r["outputs"]
    )
