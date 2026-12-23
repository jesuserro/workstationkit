"""Offline contracts for the DevXKit v1.1.0 consumer inventory.

The candidate was adopted for the home-wsl profile only (non-forced HM
materialization of ~/.config/devxkit/repos.toml); the office profile never
declares it. Adoption record: docs/runbooks/devxkit-consumer.md.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "config" / "devxkit" / "repos.toml"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def _load() -> dict:
    return tomllib.loads(INVENTORY.read_text(encoding="utf-8"))


def test_inventory_matches_devxkit_schema_one() -> None:
    data = _load()
    assert set(data) == {"schema_version", "repos"}
    assert data["schema_version"] == 1
    for repo in data["repos"]:
        assert set(repo) <= {"name", "path", "branch", "upstream"}
        assert {"name", "path"} <= set(repo)
        assert NAME.fullmatch(repo["name"])


def test_inventory_is_home_only_unique_and_explicit() -> None:
    repos = _load()["repos"]
    names = [r["name"] for r in repos]
    paths = [r["path"] for r in repos]
    assert len(set(names)) == len(names)
    assert len(set(paths)) == len(paths)
    assert {r["name"]: r["path"] for r in repos}["devxkit"] == "~/devxkit"
    assert "devx" not in names
    assert {r["name"]: r["path"] for r in repos}["workstationkit"] == "~/workstationkit"
    assert "dotfiles" not in names
    assert not (ROOT / "config/devx/repos.toml").exists()
    for path in paths:
        assert path.startswith("~/") and ".." not in Path(path).parts
        assert not path.startswith(("~/proyectos/devxkit", "/mnt/"))  # symlink alias / office


def test_inventory_is_the_exact_public_set() -> None:
    # Public repositories only, in declaration order; private or professional
    # repositories belong solely in the machine-local inventory.
    repos = _load()["repos"]
    assert [(r["name"], r["path"]) for r in repos] == [
        ("workstationkit", "~/workstationkit"),
        ("devxkit", "~/devxkit"),
        ("obsigen", "~/proyectos/obsigen"),
        ("sacra73", "~/proyectos/sacra73"),
    ]


def test_branch_and_upstream_are_full_local_refs() -> None:
    expected = {
        "workstationkit": "main",
        "devxkit": "main",
        "obsigen": "main",
        "sacra73": "main",
    }
    repos = {r["name"]: r for r in _load()["repos"]}
    assert {n: r["branch"] for n, r in repos.items()} == expected
    for name, repo in repos.items():
        assert repo["upstream"] == f"refs/remotes/origin/{expected[name]}"


def test_inventory_is_materialized_on_home_wsl_only_non_forced() -> None:
    home = (ROOT / "nix" / "hosts" / "home-wsl.nix").read_text(encoding="utf-8")
    office = (ROOT / "nix" / "hosts" / "office-wsl.nix").read_text(encoding="utf-8")
    assert 'home.file.".config/devxkit/repos.toml"' in home
    assert "config/devxkit/repos.toml" in home
    assert 'home.file.".config/devx/repos.toml"' not in home
    # Non-forced ownership: an existing user file wins; activation fails closed.
    assert "force = false" in home
    # Never the office (build-only) profile.
    assert "devxkit" not in office and "repos.toml" not in office


def test_workstation_agent_delegators_are_declared() -> None:
    ws = (ROOT / "nix" / "modules" / "workstation.nix").read_text(encoding="utf-8")
    assert "devxkit_delegator.sh" in ws
    assert 'devxkit_delegator_run agent-%s 3 agent %s "$@"' in ws
    assert "for cmd in status tail; do" in ws
