"""Synthetic contracts for the Local CI collector (observation v1/v2, states, notifications)."""

import copy
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import textwrap
import time

import pytest

sys.dont_write_bytecode = True  # keep __pycache__ out of the shipped mod folder

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "config/windows/herdr-app/mods/local-ci/collect.py"
FIXTURES = ROOT / "tests/fixtures/local_ci"
SPEC = importlib.util.spec_from_file_location("local_ci_collect", SCRIPT)
assert SPEC and SPEC.loader
collect = importlib.util.module_from_spec(SPEC)
sys.modules["local_ci_collect"] = collect
SPEC.loader.exec_module(collect)

T0 = datetime(2026, 12, 4, 15, 0, 0, tzinfo=timezone.utc).timestamp()
HEAD = "a" * 40


def iso(offset):
    return datetime.fromtimestamp(T0 + offset, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def run_id(n):
    return f"20261204T15{n // 60:02d}{n % 60:02d}Z-aaaaaaaaaaaa-{n:06d}"


def step(index, state="pass", step_id=None, **extra):
    row = {
        "index": index, "id": f"{'b' * 64}:{index}", "state": state,
        "process_state": "live" if state == "running" else "unknown",
        "phase": "launched" if state == "running" else None,
        "started_at": iso(index), "finished_at": None if state in ("running", "not_run") else iso(index + 1),
        "elapsed_seconds": 5.0 if state == "running" else None,
        "executed_seconds": 1.0 if state in ("pass", "fail", "timeout") else None,
        "reused_seconds": None, "source_run_id": None, "log_kind": "child_output",
        "dependency_wait_seconds": 0, "resource_wait_seconds": 0, "exit_code": None,
        "log_ref": f"{run_id(1)}/step-{index:02d}.log", "step_id": step_id or f"gate-{index}",
        "needs": [], "group": None, "resources": [], "wait_reason": None, "slot_wait_seconds": 0,
    }
    row.update(extra)
    return row


def run(n=1, *, state="complete", result="pass", mode="full", steps=None, project="example-project",
        branch="feature/42-example", start=0, matches=True, **extra):
    steps = steps if steps is not None else [step(1), step(2)]
    row = {
        "run_id": run_id(n), "head": HEAD, "matches_current_head": matches, "mode": mode, "state": state,
        "result": result, "started_at": iso(start), "finished_at": iso(start + 10) if state == "complete" else None,
        "wall_seconds": 10.0 if state == "complete" else None,
        "elapsed_seconds": 12.0 if state == "live" else None, "executed_step_seconds": 2.0,
        "reused_step_seconds": 0.0, "dag_critical_path_seconds": None, "observed_critical_path_seconds": None,
        "steps": steps, "project": project, "branch": branch, "agent": None,
        "receipt_ref": f"{run_id(n)}/result.json", "execution": "sequential", "cleanup": None, "limits": None,
    }
    row.update(extra)
    return row


def observation(runs=(), *, active=None, version=2, worktree_id="0123456789abcdef", head=HEAD, **extra):
    runs = list(runs)
    doc = {
        "schema_version": version, "kind": "local_ci_observation", "scope": "local", "current_head": head,
        "worktree_id": worktree_id, "current": runs[0] if runs else None,
        "active": [r for r in runs if r["state"] == "live"] if active is None else active,
        "history": runs, "history_truncated": False, "receipts_scanned": len(runs), "scan_truncated": False,
        "problems": {}, "performance": {}, "hosted": {},
    }
    doc.update(extra)
    return doc


def normalize(doc):
    return collect.parse_observation(copy.deepcopy(doc))


def status_of(doc):
    return collect.headline(normalize(doc))[0]


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Executable stand-in for `devxkit` keyed by the worktree directory name."""
    folder = tmp_path / "fake-dxk"
    folder.mkdir()
    program = folder / "devxkit"
    program.write_text(textwrap.dedent("""\
        #!/usr/bin/env python3
        import json, os, sys, time
        from pathlib import Path
        base = Path(os.environ["FAKE_DXK_DIR"]); name = Path.cwd().name
        with open(base / "calls.log", "a") as log:
            log.write(json.dumps({"e": "start", "name": name, "t": time.time(), "argv": sys.argv[1:]}) + "\\n")
        if (base / f"{name}.sleep").exists():
            time.sleep(float((base / f"{name}.sleep").read_text()))
        code = int((base / f"{name}.rc").read_text()) if (base / f"{name}.rc").exists() else 0
        raw = base / f"{name}.raw"
        sys.stdout.write(raw.read_text() if raw.exists() else (base / f"{name}.json").read_text())
        with open(base / "calls.log", "a") as log:
            log.write(json.dumps({"e": "end", "name": name, "t": time.time()}) + "\\n")
        sys.exit(code)
        """))
    program.chmod(0o700)
    monkeypatch.setenv("FAKE_DXK_DIR", str(folder))

    class Fake:
        path = str(program)
        dir = folder

        def put(self, name, doc):
            (folder / f"{name}.json").write_text(json.dumps(doc))

        def calls(self):
            log = folder / "calls.log"
            return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    return Fake()


def git(*args, cwd):
    subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=cwd, check=True, capture_output=True,
    )


def make_repo(base, name, branches=(), *, ci_contract=True):
    repo = base / name
    repo.mkdir()
    git("init", "-q", "-b", "main", cwd=repo)
    (repo / "file.txt").write_text("fixture")
    if ci_contract:
        (repo / ".project.toml").write_text(
            '[project]\nname = "fixture"\n[devxkit.agent.validation]\ncommands = ["true"]\n'
        )
    git("add", ".", cwd=repo)
    git("commit", "-qm", "fixture", cwd=repo)
    trees = {"main": repo}
    for branch in branches:
        path = base / f"{name}-{branch.replace('/', '_')}"
        git("worktree", "add", "-q", "-b", branch, str(path), cwd=repo)
        trees[branch] = path
    return trees


class Clock:
    def __init__(self, at=T0 + 30):
        self.at = at

    def __call__(self):
        return self.at

    def advance(self, seconds):
        self.at += seconds


@pytest.fixture
def world(tmp_path, fake):
    """A monitor with private config/state, one repository and a controllable clock."""
    clock = Clock()
    trees = make_repo(tmp_path, "proj", ("feature/42-example",))
    config, state = tmp_path / "config", tmp_path / "state"

    class World:
        pass

    world = World()
    world.clock, world.trees, world.fake, world.tmp = clock, trees, fake, tmp_path
    world.main, world.feature = trees["main"], trees["feature/42-example"]
    world.monitor = collect.Monitor(config, state, clock=clock, devxkit=fake.path)
    world.config, world.state = config, state
    world.monitor.save_config({"roots": [{"path": str(world.main), "evidence_dir": None}], "evidence_dir": None})
    for name in (world.main.name, world.feature.name):
        fake.put(name, observation([]))
    return world


def titles(result):
    return [event["title"] for event in result["notifications"]]


# ------------------------------------------------------------------ DXK contract fixtures


def test_dxk_v2_example_renders_concurrent_gates_and_waits():
    parsed = normalize(json.loads((FIXTURES / "dxk-v1.18.0-example.v2.json").read_text()))
    status, headline_run, _ = collect.headline(parsed)
    assert status == "RUNNING"
    assert headline_run["execution"] == "parallel"
    live = [s for s in headline_run["steps"] if s["state"] == "running"]
    assert [s["step_id"] for s in live] == ["build", "lint"]
    waiting = [s for s in headline_run["steps"] if s["state"] == "not_run"]
    assert [(s["step_id"], s["wait_reason"], s["resources"]) for s in waiting] == [("check", "resource", ["generated"])]
    counts = headline_run["counts"]
    assert (counts["passed"], counts["running"], counts["waiting"], counts["total"]) == (1, 2, 1, 4)
    assert headline_run["limits"] == {"max_parallel": 3, "groups": {"checks": 2}, "resources": {"generated": 1}}
    # Unknown stays unknown: nothing invents a critical path or aggregate.
    assert headline_run["dag_estimate"] is None and headline_run["observed_critical_path"] is None


def test_v1_snapshot_is_supported_without_inventing_v2_fields():
    parsed = normalize(json.loads((FIXTURES / "v1-pass.json").read_text()))
    status, selected, _ = collect.headline(parsed)
    assert parsed["schema_version"] == 1 and status == "PASS"
    assert selected["execution"] == "unknown" and selected["cleanup"] is None and selected["limits"] is None
    assert collect.full_gate(selected)
    assert [s["step_id"] for s in selected["steps"]] == [None, None, None]


def test_jec_acceptance_fixture_matches_captain_shape(world):
    doc = json.loads((FIXTURES / "jec-acceptance.v2.json").read_text())
    for name in (world.main.name, world.feature.name):
        world.fake.put(name, doc)
    snap = world.monitor.snapshot(force=True)
    row = next(w for w in snap["worktrees"] if w["branch"] == "feature/490-postgres-canonical")
    assert row["status"] == "RUNNING" and row["agent"] is None
    assert row["issue"] == {"number": 490, "source": "branch"}
    selected = row["runs"]["active"][0]
    assert selected["counts"]["total"] == 15 and selected["counts"]["passed"] == 14
    assert selected["elapsed"] == 1047.0  # 17m27s wall
    active = [s for s in selected["steps"] if s["state"] == "running"]
    assert [(s["step_id"], s["elapsed"]) for s in active] == [("canonical-ci", 512.0)]  # 8m32s active gate
    assert "log_ref" not in json.dumps(snap) and "receipt_ref" not in json.dumps(snap)


# ------------------------------------------------------------------ state derivation


@pytest.mark.parametrize(("doc", "expected"), [
    (observation([]), "IDLE"),
    (observation([run(result="pass")]), "PASS"),
    (observation([run(result="fail", steps=[step(1), step(2, "fail")])]), "FAIL"),
    (observation([run(result="drift")]), "FAIL"),
    (observation([run(result="timeout")]), "TIMEOUT"),
    (observation([run(result="cancelled")]), "CANCELLED"),
    (observation([run(result="incomplete")]), "UNKNOWN"),
    (observation([run(state="interrupted", result="incomplete")]), "INTERRUPTED"),
    (observation([run(state="unknown", result="incomplete")]), "UNKNOWN"),
    (observation([run(state="live", result="incomplete", steps=[step(1), step(2, "running")])]), "RUNNING"),
    (observation([run(state="live", result="incomplete", steps=[
        step(1), step(2, "not_run", wait_reason="dependency")])]), "WAITING"),
    (observation([run(cleanup="unknown")]), "HOLD"),
    (observation([run(state="complete", result="pass", steps=[step(1, "running")])]), "UNKNOWN"),
])
def test_headline_states(doc, expected):
    assert status_of(doc) == expected


def test_future_state_tokens_are_unknown_not_success():
    doc = observation([run(state="quantum", result="superb", mode="bespoke",
                           steps=[step(1, "levitating")])])
    parsed = normalize(doc)
    assert collect.headline(parsed)[0] == "UNKNOWN"
    only = parsed["current"]
    assert only["mode"] == "unknown" and only["steps"][0]["state"] == "unknown"
    assert only["counts"]["other"] == 1 and not collect.full_gate(only)


def test_selective_and_composite_never_read_as_a_full_gate():
    selective = normalize(observation([run(mode="selective", result="pass")]))
    status, selected, _ = collect.headline(selective)
    assert status == "PASS" and not collect.full_gate(selected)
    assert collect.display_label(status, selected) == "PASS selective"
    composite = normalize(observation([run(mode="composite", result="covered")]))
    status, selected, _ = collect.headline(composite)
    assert status == "PASS" and collect.display_label(status, selected) == "COVERED"
    assert not collect.full_gate(selected)


def test_hold_surfaces_cleanup_with_run_reference_and_beats_other_states():
    doc = observation([run(1, cleanup="unknown", result="fail"), run(2, result="pass")], active=[])
    status, selected, _ = collect.headline(normalize(doc))
    assert status == "HOLD" and selected["run_id"] == run_id(1)


def test_stale_revision_never_shows_an_old_pass_as_current():
    parsed = normalize(observation([run(result="pass", matches=False)]))
    status, selected, reasons = collect.headline(parsed)
    assert status == "IDLE" and reasons == ["other_revision"] and selected["result"] == "pass"


def test_wall_aggregate_and_reused_times_stay_distinct_and_unknown_is_null():
    row = run(result="pass", mode="selective", wall_seconds=30.0, executed_step_seconds=12.5,
              reused_step_seconds=7.25, dag_critical_path_seconds=None, execution="parallel")
    selected = normalize(observation([row]))["current"]
    assert (selected["wall"], selected["executed"], selected["reused"]) == (30.0, 12.5, 7.25)
    assert selected["dag_estimate"] is None and selected["observed_critical_path"] is None
    garbage = run(wall_seconds=-1, executed_step_seconds=True, reused_step_seconds=float("inf"),
                  elapsed_seconds="12", dag_critical_path_seconds=float("nan"))
    parsed = normalize(observation([garbage]))["current"]
    assert (parsed["wall"], parsed["executed"], parsed["reused"], parsed["elapsed"], parsed["dag_estimate"]) == (None,) * 5


def test_issue_attribution_is_branch_derived_and_conservative():
    assert collect.issue_from_branch("feature/490-postgres") == {"number": 490, "source": "branch"}
    assert collect.issue_from_branch("fix/7") == {"number": 7, "source": "branch"}
    for branch in ("main", "release/2026-12", "feature/no-number", "1234-leading", None, "feature/0-zero"):
        assert collect.issue_from_branch(branch) is None


@pytest.mark.parametrize("document", [
    [], {"kind": "local_ci_run"}, {"kind": "local_ci_observation", "scope": "hosted", "schema_version": 2},
    observation([], version=3), observation([], version=True), observation([], head="short"),
])
def test_invalid_or_unsupported_documents_are_rejected(document):
    with pytest.raises(collect.ObservationError):
        collect.parse_observation(document)


def test_unusable_runs_are_counted_not_trusted():
    doc = observation([run(), {"run_id": "bad"}], active=[])
    parsed = normalize(doc)
    assert len(parsed["history"]) == 1 and parsed["problems"]["invalid_run"] == 1


# ------------------------------------------------------------------ discovery, privacy, fail closed


def test_all_registered_worktrees_of_each_project_are_observed(tmp_path, fake):
    other = make_repo(tmp_path, "second", ("fix/9-thing",))
    one = make_repo(tmp_path, "first", ("feature/1-a", "feature/2-b"))
    monitor = collect.Monitor(tmp_path / "c", tmp_path / "s", clock=Clock(), devxkit=fake.path)
    monitor.save_config({"roots": [{"path": str(one["main"]), "evidence_dir": None},
                                   {"path": str(other["main"]), "evidence_dir": None}], "evidence_dir": None})
    for tree in (*one.values(), *other.values()):
        fake.put(tree.name, observation([run(project=None, branch=None)], worktree_id=collect.hashlib.sha256(
            tree.name.encode()).hexdigest()[:16]))
    snap = monitor.snapshot(force=True)
    assert snap["totals"]["worktrees"] == 5 and not snap["problems"]
    assert {w["project"] for w in snap["worktrees"]} == {"first", "second"}
    assert {c["name"] for c in fake.calls() if c["e"] == "start"} == {tree.name for tree in (*one.values(), *other.values())}


def test_observe_is_called_per_worktree_with_limit_ten_and_configured_evidence(world):
    evidence = world.tmp / "custom-evidence"
    world.monitor.save_config({"roots": [{"path": str(world.main), "evidence_dir": str(evidence)}], "evidence_dir": None})
    world.monitor.snapshot(force=True)
    for call in world.fake.calls():
        if call["e"] == "start":
            assert call["argv"] == ["ci", "observe", "--limit", "10", "--evidence-dir", str(evidence)]


def test_known_roots_from_herdr_spaces_persist_for_the_windows_notifier(world):
    world.monitor.save_config({"roots": [], "evidence_dir": None})
    assert world.monitor.snapshot(force=True)["worktrees"] == []
    first = world.monitor.snapshot([str(world.feature)], force=True)
    assert len(first["worktrees"]) == 2
    # The notifier has no Herdr: it still sees the remembered root.
    again = collect.Monitor(world.config, world.state, clock=world.clock, devxkit=world.fake.path)
    assert len(again.snapshot(force=True)["worktrees"]) == 2


def test_vault_like_roots_stay_out_of_observe_unless_explicitly_configured(world):
    vault = make_repo(world.tmp, "vault-like", ci_contract=False)["main"]
    inventory = world.tmp / "repos.toml"
    inventory.write_text(f'[[repos]]\npath = "{vault}"\n')
    world.monitor.inventory = inventory
    with world.monitor.locked():
        world.monitor.remember_roots([str(vault)])

    snap = world.monitor.snapshot([str(vault)], force=True)
    assert snap["problems"] == {"worktrees_without_ci_contract": 1}
    assert {w["label"] for w in snap["worktrees"]} == {world.main.name, world.feature.name}
    assert vault.name not in {c["name"] for c in world.fake.calls()}

    config = world.monitor.config()
    config["roots"].append({"path": str(vault), "evidence_dir": None})
    world.monitor.save_config(config)
    world.fake.put(vault.name, observation([]))
    snap = world.monitor.snapshot(force=True)
    assert vault.name in {w["label"] for w in snap["worktrees"]}
    assert vault.name in {c["name"] for c in world.fake.calls() if c["e"] == "start"}


def test_snapshot_exports_no_private_paths_logs_commands_or_receipts(world):
    leaky = run(result="pass", steps=[step(1, log_kind="child_output", log_ref=f"{run_id(1)}/step-01.log"),
                                      step(2, exit_code=0)], command="export SECRET=1", env={"TOKEN": "x"})
    for name in (world.main.name, world.feature.name):
        world.fake.put(name, observation([leaky]))
    text = json.dumps(world.monitor.snapshot(force=True))
    for forbidden in (str(world.tmp), "result.json", ".log", "SECRET", "TOKEN", "command", "receipt", "/home/"):
        assert forbidden not in text
    saved = (world.state / "snapshot.json").read_text()
    assert str(world.tmp) not in saved and "result.json" not in saved


@pytest.mark.parametrize(("setup", "reason"), [
    ("missing", "devxkit_missing"), ("timeout", "timeout"), ("exit", "exit_3"),
    ("json", "invalid_json"), ("schema", "unsupported_schema"), ("refused", "refused"),
])
def test_unavailable_evidence_fails_closed_as_unknown(world, monkeypatch, setup, reason):
    name = world.feature.name
    if setup == "missing":
        world.monitor._devxkit = str(world.tmp / "absent")
        monitor = collect.Monitor(world.config, world.state, clock=world.clock, devxkit=None)
        git_path = shutil.which("git")
        monkeypatch.setenv("PATH", "/nonexistent")
        monkeypatch.setenv("HOME", str(world.tmp / "nohome"))
        monkeypatch.setattr(collect, "find_tool", lambda tool, env=None: git_path if tool == "git" else None)
        row = next(w for w in monitor.snapshot(force=True)["worktrees"] if w["label"] == name)
    else:
        if setup == "timeout":
            monkeypatch.setattr(collect, "OBSERVE_TIMEOUT", 0.3)
            (world.fake.dir / f"{name}.sleep").write_text("2")
        elif setup == "exit":
            (world.fake.dir / f"{name}.rc").write_text("3")
        elif setup == "json":
            (world.fake.dir / f"{name}.raw").write_text("not json")
        elif setup == "schema":
            world.fake.put(name, observation([run()], version=9))
        else:
            (world.fake.dir / f"{name}.rc").write_text("2")
            world.fake.put(name, {"kind": "local_ci_run", "result": "refused", "reasons": ["secret reason"]})
        row = next(w for w in world.monitor.snapshot(force=True)["worktrees"] if w["label"] == name)
    assert row["status"] == "UNKNOWN" and row["unavailable"] == reason
    assert row["runs"] == {"active": [], "current": None, "history": []}
    assert "secret reason" not in json.dumps(row)


def test_exec_failure_in_one_worktree_does_not_hide_the_others(world):
    world.fake.put(world.main.name, observation([run(result="fail")]))
    (world.fake.dir / f"{world.feature.name}.rc").write_text("1")
    states = {w["label"]: w["status"] for w in world.monitor.snapshot(force=True)["worktrees"]}
    assert states == {world.main.name: "FAIL", world.feature.name: "UNKNOWN"}


def test_unsafe_state_directory_fails_closed(world):
    world.state.mkdir(mode=0o755)
    world.state.chmod(0o755)
    snap = world.monitor.snapshot(force=True)
    assert snap["unavailable"] == "unsafe_state_directory"
    assert all(w["status"] == "UNKNOWN" for w in snap["worktrees"])
    with pytest.raises(collect.CollectorError, match="unsafe_state_directory"):
        world.monitor.notify()


def test_state_files_are_private(world):
    world.monitor.notify()
    assert stat.S_IMODE(world.state.stat().st_mode) == 0o700
    for name in ("snapshot.json", "notifier-state.json"):
        assert stat.S_IMODE((world.state / name).stat().st_mode) == 0o600
    world.monitor.save_preferences(world.monitor.preferences())
    assert stat.S_IMODE((world.config / "preferences.json").stat().st_mode) == 0o600


# ------------------------------------------------------------------ concurrency and lightweight refresh


def test_many_worktrees_are_observed_in_parallel(tmp_path, fake):
    trees = make_repo(tmp_path, "many", tuple(f"feature/{n}-x" for n in range(1, 8)))
    monitor = collect.Monitor(tmp_path / "c", tmp_path / "s", devxkit=fake.path)
    monitor.save_config({"roots": [{"path": str(trees["main"]), "evidence_dir": None}], "evidence_dir": None})
    for tree in trees.values():
        fake.put(tree.name, observation([]))
        (fake.dir / f"{tree.name}.sleep").write_text("0.5")
    started = time.monotonic()
    snap = monitor.snapshot(force=True)
    elapsed = time.monotonic() - started
    assert snap["totals"]["worktrees"] == 8
    # Eight 0.5 s observations take about 1 s with four workers; serial execution takes 4 s.
    assert elapsed < 2.5
    events = sorted((c["t"], c["e"]) for c in fake.calls())
    depth = peak = 0
    for _, kind in events:
        depth += 1 if kind == "start" else -1
        peak = max(peak, depth)
    assert 2 <= peak <= collect.MAX_WORKERS


def test_idle_worktrees_are_not_reobserved_until_evidence_changes(world):
    evidence = world.tmp / "evidence"
    world.monitor.save_config({"roots": [{"path": str(world.main), "evidence_dir": None}],
                               "evidence_dir": str(evidence)})
    marker = evidence / "0123456789abcdef"
    marker.mkdir(parents=True, mode=0o700)

    def observes():
        return len([c for c in world.fake.calls() if c["e"] == "start"])

    world.monitor.snapshot(force=True)
    first = observes()
    world.clock.advance(1)  # the first read had no pre-read stat: it is repeated once before any reuse
    world.monitor.snapshot(force=True)
    second = observes()
    assert second == first * 2
    world.clock.advance(40)  # hinted: unchanged evidence directory means no new process
    world.monitor.snapshot(force=True)
    assert observes() == second
    (marker / "new-run").mkdir()  # a new run directory changes the documented evidence directory
    world.clock.advance(5)
    world.monitor.snapshot(force=True)
    third = observes()
    assert third == second * 2 - first
    # The hint is never authoritative: everything is observed again after the ceiling.
    world.clock.advance(collect.IDLE_REVALIDATE_HINTED + 1)
    world.monitor.snapshot(force=True)
    assert observes() == third + first


def test_evidence_with_problems_is_never_cached_as_idle(world):
    """A run directory without a readable receipt yet must not hide the run for minutes."""
    evidence = world.tmp / "evidence"
    world.monitor.save_config({"roots": [{"path": str(world.main), "evidence_dir": None}],
                               "evidence_dir": str(evidence)})
    (evidence / "0123456789abcdef").mkdir(parents=True, mode=0o700)
    for name in (world.main.name, world.feature.name):
        world.fake.put(name, observation([], problems={"unusable_receipt": 1}))
    world.monitor.snapshot(force=True)
    world.clock.advance(1)
    world.monitor.snapshot(force=True)  # a hint exists now, but the observation reported problems
    world.clock.advance(1)
    world.monitor.snapshot(force=True)
    before = len([c for c in world.fake.calls() if c["e"] == "start"])
    for name in (world.main.name, world.feature.name):
        world.fake.put(name, observation([run(state="live", result="incomplete", steps=[step(1, "running")])]))
    world.clock.advance(5)
    row = next(w for w in world.monitor.snapshot(force=True)["worktrees"] if w["label"] == world.main.name)
    assert row["status"] == "RUNNING"
    assert len([c for c in world.fake.calls() if c["e"] == "start"]) > before


def test_live_worktrees_are_observed_on_every_refresh(world):
    live = observation([run(state="live", result="incomplete", steps=[step(1, "running")])])
    for name in (world.main.name, world.feature.name):
        world.fake.put(name, live)
    world.monitor.snapshot(force=True)
    world.clock.advance(5)
    world.monitor.snapshot(force=True)
    assert len([c for c in world.fake.calls() if c["e"] == "start"]) == 4


def test_timed_out_checkout_is_retried_later_without_slowing_other_rows(world, monkeypatch):
    """#39: one slow checkout must not make every refresh, and the lock, last OBSERVE_TIMEOUT."""
    monkeypatch.setattr(collect, "OBSERVE_TIMEOUT", 0.3)
    slow = world.feature.name
    (world.fake.dir / f"{slow}.sleep").write_text("2")

    def starts(name):
        return len([c for c in world.fake.calls() if c["e"] == "start" and c["name"] == name])

    world.monitor.snapshot(force=True)
    assert starts(slow) == 1
    world.fake.put(world.main.name, observation([run(state="live", result="incomplete", steps=[step(1, "running")])]))
    world.clock.advance(5)
    started = time.monotonic()
    snap = world.monitor.snapshot(force=True)
    assert time.monotonic() - started < 0.3 + 1.0  # the slow checkout was not awaited again
    rows = {w["label"]: w for w in snap["worktrees"]}
    assert rows[world.main.name]["status"] == "RUNNING"
    assert rows[slow]["status"] == "UNKNOWN" and rows[slow]["unavailable"] == "timeout"
    assert rows[slow]["runs"] == {"active": [], "current": None, "history": []}
    assert starts(slow) == 1
    world.clock.advance(collect.TIMEOUT_RETRY)
    world.monitor.snapshot(force=True)
    assert starts(slow) == 2


def test_busy_lock_returns_a_labelled_recent_snapshot_not_all_unknown(world, monkeypatch):
    monkeypatch.setattr(collect, "READER_LOCK_WAIT", 0.1)
    world.fake.put(world.main.name, observation([run(result="pass")]))
    world.monitor.snapshot(force=True)
    world.clock.advance(collect.SNAPSHOT_TTL + 1)
    with world.monitor.locked():  # the notifier (or another panel) owns the refresh
        started = time.monotonic()
        snap = world.monitor.snapshot()
    assert time.monotonic() - started < collect.LOCK_TIMEOUT / 2
    assert snap["refreshing"] is True and "unavailable" not in snap
    assert snap["generated_at"] == T0 + 30  # its real age, never re-stamped as current
    rows = {w["label"]: w["status"] for w in snap["worktrees"]}
    assert rows[world.main.name] == "PASS"


def test_busy_lock_with_stale_snapshot_still_fails_closed(world, monkeypatch):
    monkeypatch.setattr(collect, "READER_LOCK_WAIT", 0.1)
    world.fake.put(world.main.name, observation([run(result="pass")]))
    world.monitor.snapshot(force=True)
    # Within STALE_AFTER when the call starts, past it once the lock wait is over.
    world.clock.advance(collect.STALE_AFTER - 1)
    real_sleep = time.sleep
    monkeypatch.setattr(collect.time, "sleep", lambda s: (world.clock.advance(1), real_sleep(s)))
    with world.monitor.locked():
        snap = world.monitor.snapshot()
    assert snap["unavailable"] == "lock_timeout" and "refreshing" not in snap
    assert all(w["status"] == "UNKNOWN" for w in snap["worktrees"])


def test_busy_lock_without_any_snapshot_waits_then_fails_closed(world, monkeypatch):
    monkeypatch.setattr(collect, "LOCK_TIMEOUT", 0.2)
    with world.monitor.locked():
        snap = world.monitor.snapshot([str(world.main)], force=True)
    assert snap["unavailable"] == "lock_timeout" and snap["worktrees"] == []


def test_cached_snapshot_is_shared_between_panel_and_notifier(world):
    world.monitor.snapshot(force=True)
    calls = len(world.fake.calls())
    world.clock.advance(1)
    world.monitor.snapshot()  # within the TTL: no new observe
    assert len(world.fake.calls()) == calls


# ------------------------------------------------------------------ notifications


def start_run(world, name=None, *, n=1, mode="full", project="example-project"):
    world.fake.put(name or world.feature.name, observation([
        run(n, state="live", result="incomplete", mode=mode, project=project, start=int(world.clock.at - T0) - 5,
            steps=[step(1), step(2, "running")])]))


def finish_run(world, name=None, *, n=1, result="pass", mode="full", **extra):
    world.fake.put(name or world.feature.name, observation([
        run(n, result=result, mode=mode, start=int(world.clock.at - T0) - 40,
            steps=[step(1), step(2, "pass" if result == "pass" else "fail")], **extra)]))


def test_first_poll_is_a_silent_baseline_even_with_history_and_live_runs(world):
    world.fake.put(world.main.name, observation([run(1, result="fail"), run(2, result="pass")]))
    start_run(world)
    first = world.monitor.notify()
    assert first["baseline"] and first["notifications"] == []
    world.clock.advance(60)
    assert world.monitor.notify()["notifications"] == []


def test_start_then_terminal_notifies_exactly_once_each(world):
    world.monitor.notify()  # baseline
    world.clock.advance(200)
    start_run(world)
    started = world.monitor.notify()
    assert titles(started) == ["Local CI started"]
    assert started["notifications"][0]["lines"][0].startswith("example-project · feature/42-example @ aaaaaaa")
    assert world.monitor.notify()["notifications"] == []
    world.clock.advance(10)
    finish_run(world)
    done = world.monitor.notify()
    assert titles(done) == ["Local CI passed"]
    assert "2/2 gates" in done["notifications"][0]["lines"][1] and "#42" in done["notifications"][0]["lines"][1]
    for _ in range(3):
        world.clock.advance(300)
        assert world.monitor.notify()["notifications"] == []


def test_restart_of_collector_windows_or_herdr_does_not_replay(world):
    world.monitor.notify()
    world.clock.advance(200)
    start_run(world)
    assert titles(world.monitor.notify()) == ["Local CI started"]
    # A new process with the same persisted state: nothing is announced twice.
    restarted = collect.Monitor(world.config, world.state, clock=world.clock, devxkit=world.fake.path)
    world.clock.advance(10)
    assert restarted.notify()["notifications"] == []
    finish_run(world)
    world.clock.advance(10)
    assert titles(restarted.notify()) == ["Local CI passed"]
    again = collect.Monitor(world.config, world.state, clock=world.clock, devxkit=world.fake.path)
    world.clock.advance(10)
    assert again.notify()["notifications"] == []


def test_run_that_finishes_while_the_notifier_was_down_is_announced_once_if_recent(world):
    world.monitor.notify()
    world.clock.advance(200)
    finish_run(world, result="fail")
    result = world.monitor.notify()
    assert titles(result) == ["Local CI failed"]  # no stale "started" for an already finished run
    assert "failed: gate-2" in result["notifications"][0]["lines"][1]


def test_historical_events_after_a_long_outage_are_suppressed(world):
    world.monitor.notify()
    world.clock.advance(3 * 3600)
    world.fake.put(world.feature.name, observation([run(7, result="pass", start=int(T0 - T0) + 60)]))
    assert world.monitor.notify()["notifications"] == []
    world.clock.advance(300)
    assert world.monitor.notify()["notifications"] == []


def test_corrupt_state_resets_to_a_silent_baseline(world):
    world.monitor.notify()
    (world.state / "notifier-state.json").write_text("{not json")
    world.clock.advance(200)
    start_run(world)
    result = world.monitor.notify()
    assert result["state_reset"] and result["notifications"] == []
    assert (world.state / "notifier-state.json.corrupt").exists()


def test_dry_run_reports_without_claiming(world):
    world.monitor.notify()
    world.clock.advance(200)
    start_run(world)
    preview = world.monitor.notify(dry_run=True)
    assert titles(preview) == ["Local CI started"] and preview["dry_run"]
    assert titles(world.monitor.notify()) == ["Local CI started"]
    assert world.monitor.notify()["notifications"] == []


def test_unavailable_evidence_never_notifies_or_forgets(world):
    world.monitor.notify()
    world.clock.advance(200)
    start_run(world)
    world.monitor.notify()
    (world.fake.dir / f"{world.feature.name}.rc").write_text("1")
    world.clock.advance(50)
    assert world.monitor.notify()["notifications"] == []
    (world.fake.dir / f"{world.feature.name}.rc").unlink()
    finish_run(world)
    world.clock.advance(50)
    assert titles(world.monitor.notify()) == ["Local CI passed"]


@pytest.mark.parametrize(("kind", "build", "title"), [
    ("fail", lambda w: finish_run(w, result="fail"), "Local CI failed"),
    ("fail", lambda w: finish_run(w, result="drift"), "Local CI failed (drift)"),
    ("timeout", lambda w: finish_run(w, result="timeout"), "Local CI timed out"),
    ("cancelled", lambda w: finish_run(w, result="cancelled"), "Local CI cancelled"),
    ("pass", lambda w: finish_run(w, mode="selective"), "Selective check passed (not a full gate)"),
    ("pass", lambda w: finish_run(w, mode="composite", result="covered"), "Composite coverage recorded (not a full gate)"),
    ("hold", lambda w: finish_run(w, cleanup="unknown"), "Local CI HOLD: cleanup unverified"),
])
def test_terminal_and_hold_transitions(world, kind, build, title):
    world.monitor.notify()
    world.clock.advance(200)
    build(world)
    result = world.monitor.notify()
    assert title in titles(result)
    event = next(e for e in result["notifications"] if e["title"] == title)
    assert event["category"] == kind and event["level"] in ("success", "error", "warning", "info")


def test_interrupted_runner_notifies_once(world):
    world.monitor.notify()
    world.clock.advance(200)
    start_run(world)
    world.monitor.notify()
    world.fake.put(world.feature.name, observation([run(
        1, state="interrupted", result="incomplete", steps=[step(1), step(2, "interrupted")])], active=[]))
    world.clock.advance(20)
    assert titles(world.monitor.notify()) == ["Local CI interrupted"]
    world.clock.advance(20)
    assert world.monitor.notify()["notifications"] == []


def test_notifications_work_without_any_ai_agent_and_carry_no_secrets(world):
    world.monitor.notify()
    world.clock.advance(200)
    finish_run(world, result="fail", command="npm run secret-task", env={"API_TOKEN": "x"})
    result = world.monitor.notify()
    text = json.dumps(result)
    assert result["notifications"] and "agent" not in text.lower()
    for forbidden in ("secret-task", "API_TOKEN", str(world.tmp), ".log", "result.json"):
        assert forbidden not in text


def test_preferences_gate_notifications_and_suppressed_events_are_not_replayed(world):
    world.monitor.notify()
    world.clock.advance(200)
    world.monitor.save_preferences({**world.monitor.preferences(), "categories": {
        **world.monitor.preferences()["categories"], "start": False}})
    start_run(world)
    assert world.monitor.notify()["notifications"] == []  # category off, recorded as seen
    prefs = world.monitor.preferences()
    prefs["categories"]["start"] = True
    world.monitor.save_preferences(prefs)
    world.clock.advance(10)
    assert world.monitor.notify()["notifications"] == []  # re-enabling never replays history
    finish_run(world)
    world.clock.advance(10)
    assert titles(world.monitor.notify()) == ["Local CI passed"]


def test_master_switch_modes_and_muted_projects(world):
    world.monitor.notify()
    world.clock.advance(200)
    prefs = world.monitor.preferences()
    prefs["modes"]["selective"] = False
    world.monitor.save_preferences(prefs)
    finish_run(world, mode="selective", n=1)
    assert world.monitor.notify()["notifications"] == []
    prefs["modes"]["selective"] = True
    prefs["muted_projects"] = ["example-project"]
    world.monitor.save_preferences(prefs)
    finish_run(world, n=2)
    world.clock.advance(5)
    assert world.monitor.notify()["notifications"] == []
    prefs["muted_projects"], prefs["enabled"] = [], False
    world.monitor.save_preferences(prefs)
    finish_run(world, n=3, result="fail")
    world.clock.advance(5)
    assert world.monitor.notify()["notifications"] == []


def test_sound_is_off_by_default_and_follows_preferences(world):
    assert world.monitor.preferences()["sound"] is False
    assert world.monitor.notify()["sound"] is False
    prefs = world.monitor.preferences()
    prefs["sound"] = True
    world.monitor.save_preferences(prefs)
    assert world.monitor.notify()["sound"] is True


def test_multiple_projects_are_announced_with_their_own_identity(tmp_path, fake):
    clock = Clock()
    one, two = make_repo(tmp_path, "alpha"), make_repo(tmp_path, "beta")
    monitor = collect.Monitor(tmp_path / "c", tmp_path / "s", clock=clock, devxkit=fake.path)
    monitor.save_config({"roots": [{"path": str(one["main"]), "evidence_dir": None},
                                   {"path": str(two["main"]), "evidence_dir": None}], "evidence_dir": None})
    for tree, wid in ((one["main"], "1" * 16), (two["main"], "2" * 16)):
        fake.put(tree.name, observation([], worktree_id=wid))
    monitor.notify()
    clock.advance(200)
    for tree, wid, project in ((one["main"], "1" * 16, "alpha"), (two["main"], "2" * 16, "beta")):
        fake.put(tree.name, observation([run(1, state="live", result="incomplete", project=project, start=190,
                                             steps=[step(1, "running")])], worktree_id=wid))
    result = monitor.notify()
    assert sorted(e["lines"][0].split(" · ")[0] for e in result["notifications"]) == ["alpha", "beta"]
    assert len({e["id"] for e in result["notifications"]}) == 2


def test_new_worktree_after_baseline_only_announces_fresh_events(world):
    world.monitor.notify()
    world.clock.advance(400)
    extra = make_repo(world.tmp, "late", ())
    world.monitor.save_config({"roots": [{"path": str(world.main), "evidence_dir": None},
                                         {"path": str(extra["main"]), "evidence_dir": None}], "evidence_dir": None})
    world.fake.put("late", observation([run(5, result="pass", start=int(world.clock.at - T0) - 3000)],
                                       worktree_id="3" * 16))
    assert world.monitor.notify()["notifications"] == []  # old history of a new worktree stays silent
    world.clock.advance(collect.IDLE_REVALIDATE_HINTED + 1)  # idle worktrees are re-read after the ceiling
    world.fake.put("late", observation([run(6, state="live", result="incomplete", start=int(world.clock.at - T0) - 2,
                                            steps=[step(1, "running")])], worktree_id="3" * 16))
    assert titles(world.monitor.notify()) == ["Local CI started"]


def test_event_storm_is_coalesced(world):
    world.monitor.notify()
    world.clock.advance(200)
    rows = [run(n, result="fail", start=int(world.clock.at - T0) - 30) for n in range(1, 9)]
    world.fake.put(world.feature.name, observation(rows, active=[]))
    result = world.monitor.notify()
    assert len(result["notifications"]) == collect.MAX_EVENTS_PER_POLL
    assert result["notifications"][-1]["kind"] == "summary"
    world.clock.advance(5)
    assert world.monitor.notify()["notifications"] == []


def test_notification_text_is_single_line_bounded_and_clean():
    row = {"project": "p" * 200, "branch": "b x\x07", "issue": None}
    parsed = normalize(observation([run(result="pass", project="ok")]))
    title, lines = collect.compose("pass", row, parsed["current"])
    assert len(title) <= 80 and all(len(line) <= 160 and "\n" not in line and "\x07" not in line for line in lines)


# ------------------------------------------------------------------ command line


def cli(capsys, tmp_path, *argv):
    code = collect.main(["--config-dir", str(tmp_path / "config"), "--state-dir", str(tmp_path / "state"), *argv])
    return code, json.loads(capsys.readouterr().out)


def test_cli_preferences_and_roots(capsys, tmp_path):
    code, prefs = cli(capsys, tmp_path, "prefs", "show")
    assert code == 0 and prefs["sound"] is False and prefs["enabled"] is True
    code, prefs = cli(capsys, tmp_path, "prefs", "set", "sound=true", "categories.start=false", "modes.selective=false")
    assert prefs["sound"] is True and prefs["categories"]["start"] is False and prefs["modes"]["selective"] is False
    code, prefs = cli(capsys, tmp_path, "prefs", "mute", "noisy-project")
    assert prefs["muted_projects"] == ["noisy-project"]
    code, prefs = cli(capsys, tmp_path, "prefs", "unmute", "noisy-project")
    assert prefs["muted_projects"] == []
    for bad in ("sound=maybe", "nonsense=true", "categories.nope=true"):
        code, out = cli(capsys, tmp_path, "prefs", "set", bad)
        assert code == 1 and out == {"error": "invalid_preference"}
    target = tmp_path / "repo"
    target.mkdir()
    code, out = cli(capsys, tmp_path, "roots", "add", str(target))
    assert out["roots"] == [str(target)]
    assert cli(capsys, tmp_path, "roots", "remove", str(target))[1]["roots"] == []
    assert cli(capsys, tmp_path, "roots", "add", "relative")[1] == {"error": "invalid_root"}


def test_cli_snapshot_and_notify_emit_one_json_document(capsys, world, monkeypatch):
    monkeypatch.setattr(collect, "find_tool", lambda tool, env=None: world.fake.path if tool == "devxkit" else shutil.which("git"))
    code = collect.main(["--config-dir", str(world.config), "--state-dir", str(world.state), "snapshot", "--force"])
    snap = json.loads(capsys.readouterr().out)
    assert code == 0 and snap["kind"] == "wsk_local_ci_snapshot" and snap["schema"] == 1
    assert snap["preferences"]["sound"] is False and snap["notifier"]["alive"] is False
    code = collect.main(["--config-dir", str(world.config), "--state-dir", str(world.state), "notify"])
    notified = json.loads(capsys.readouterr().out)
    assert code == 0 and notified["schema"] == 1 and notified["baseline"] is True
    code = collect.main(["--config-dir", str(world.config), "--state-dir", str(world.state), "snapshot"])
    assert json.loads(capsys.readouterr().out)["notifier"]["alive"] is True


def test_collector_is_standard_library_only_and_never_writes_to_worktrees(world):
    source = SCRIPT.read_text()
    imported = set(re.findall(r"^(?:from|import) ([a-z_]+)", source, re.M))
    assert imported <= {"argparse", "contextlib", "fcntl", "hashlib", "json", "math", "os", "pathlib", "re",
                        "shutil", "subprocess", "sys", "tempfile", "time", "concurrent", "datetime", "__future__"}
    before = subprocess.check_output(["git", "status", "--porcelain"], cwd=world.main, text=True)
    world.monitor.notify()
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=world.main, text=True) == before
    assert os.environ.get("GIT_OPTIONAL_LOCKS") is None


# ------------------------------------------------------------------ real DevXKit (skipped where it is not installed)


@pytest.mark.skipif(shutil.which("devxkit") is None, reason="devxkit is not installed")
def test_real_devxkit_parallel_run_is_observed_with_concurrent_gates(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "feature/777-real-parallel", cwd=repo)
    (repo / ".project.toml").write_text(textwrap.dedent("""\
        [project]
        name = "synthetic-parallel"

        [devxkit.agent.validation]
        commands = ["sleep 0.4", "sleep 8", "sleep 8", "sleep 0.4"]

        [devxkit.agent.validation.parallel]
        max_parallel = 2
        groups = { checks = 2, setup = 1 }
        resources = { generated = 1 }
        steps = [
          { index = 1, id = "prepare", group = "setup", needs = [], resources = [] },
          { index = 2, id = "build", group = "checks", needs = ["prepare"], resources = ["generated"] },
          { index = 3, id = "lint", group = "checks", needs = ["prepare"], resources = [] },
          { index = 4, id = "check", group = "checks", needs = ["build"], resources = ["generated"] },
        ]
        """))
    git("add", ".project.toml", cwd=repo)
    git("commit", "-qm", "contract", cwd=repo)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    evidence = tmp_path / "evidence"
    evidence.mkdir(mode=0o700)
    for name in ("config", "state"):
        (tmp_path / name).mkdir(mode=0o700)
    monitor = collect.Monitor(tmp_path / "config", tmp_path / "state")
    monitor.save_config({"roots": [{"path": str(repo), "evidence_dir": None}], "evidence_dir": str(evidence)})
    process = subprocess.Popen(
        ["devxkit", "ci", "run", "--parallel", "--expected-head", head, "--evidence-dir", str(evidence), "--json"],
        cwd=repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    saw_concurrent = saw_complete = False
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and not saw_complete:
        row = monitor.snapshot(force=True)["worktrees"][0]
        for selected in row["runs"]["active"]:
            running = {s["step_id"] for s in selected["steps"] if s["state"] == "running"}
            saw_concurrent |= {"build", "lint"} <= running
        if row["status"] in ("PASS", "FAIL") and not row["runs"]["active"]:
            saw_complete = True
        time.sleep(0.3)
    process.wait(timeout=60)
    assert saw_concurrent and saw_complete and row["status"] == "PASS"
    selected = row["runs"]["current"]
    assert selected["execution"] == "parallel" and selected["cleanup"] == "verified" and selected["full_gate"]
    assert selected["observed_critical_path"] is None  # DevXKit leaves it unknown; so do we
    assert selected["executed"] > selected["wall"]  # aggregate execution exceeds wall time when gates overlap
    assert row["issue"] == {"number": 777, "source": "branch"} and row["schema_version"] == 2


# ------------------------------------------------------------------ DevXKit repository inventory


def test_devxkit_inventory_registers_repositories_without_herdr(tmp_path, fake):
    trees = make_repo(tmp_path, "listed", ("feature/5-x",))
    inventory = tmp_path / "repos.toml"
    inventory.write_text(f'schema_version = 1\n[[repos]]\nname = "listed"\npath = "{trees["main"]}"\n'
                         '[[repos]]\nname = "gone"\npath = "/nonexistent/repo"\n')
    monitor = collect.Monitor(tmp_path / "c", tmp_path / "s", devxkit=fake.path, inventory=inventory)
    for tree in trees.values():
        fake.put(tree.name, observation([]))
    snap = monitor.snapshot(force=True)
    assert snap["totals"]["worktrees"] == 2 and not snap["problems"]
    inventory.write_text("not = [valid toml")
    broken = monitor.snapshot(force=True)
    assert broken["problems"] == {"inventory_unreadable": 1} and broken["totals"]["worktrees"] == 0
    assert collect.Monitor(tmp_path / "c2", tmp_path / "s2", devxkit=fake.path).snapshot(force=True)["worktrees"] == []
