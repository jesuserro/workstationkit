"""Bounded GET-only GitHub release/tag reporting contracts."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "project_versions", ROOT / "scripts/project_versions.py"
)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def test_release_preferred_without_tag_requests():
    calls = []

    def get(endpoint):
        calls.append(endpoint)
        return {
            "tag_name": "v2",
            "published_at": "2026-11-01",
            "html_url": "https://github.com/jesuserro/devxkit/releases/tag/v2",
        }, "ok"

    row = p.project_version("devxkit", get)
    assert row["kind"] == "release" and row["version"] == "v2"
    assert calls == ["repos/jesuserro/devxkit/releases/latest"]


def test_fallback_selects_commit_date_and_labels_bounded_provenance():
    calls = []

    def get(endpoint):
        calls.append(endpoint)
        if endpoint.endswith("/latest"):
            return None, "404"
        if "/tags?" in endpoint:
            return [
                {"name": "v9", "commit": {"sha": "a" * 40}},
                {"name": "v1", "commit": {"sha": "b" * 40}},
            ], "ok"
        return {
            "commit": {
                "committer": {
                    "date": "2026-11-02"
                    if endpoint.endswith("b" * 40)
                    else "2026-11-01"
                }
            }
        }, "ok"

    row = p.project_version("obsigen", get)
    assert row["kind"] == "tag" and row["version"] == "v1"
    assert "creation date unknown" in row["status"]
    assert len(calls) == 4


@pytest.mark.parametrize(
    "status",
    ["unavailable (API/auth/rate limit)", "unavailable (gh missing or timed out)"],
)
def test_error_does_not_pretend_no_release_or_fall_back(status):
    calls = []

    def get(endpoint):
        calls.append(endpoint)
        return None, status

    assert p.project_version("dotfiles", get)["version"] == "unknown"
    assert len(calls) == 1


def test_empty_tags_and_incomplete_dates():
    assert (
        "no release or tags"
        in p.project_version(
            "vault", lambda e: (None, "404") if e.endswith("latest") else ([], "ok")
        )["status"]
    )

    def get(endpoint):
        if endpoint.endswith("latest"):
            return None, "404"
        if "/tags?" in endpoint:
            return [{"name": "v1", "commit": {"sha": "a" * 40}}], "ok"
        return {}, "ok"

    assert p.project_version("obsigen", get)["version"] == "unknown"


def test_gh_contract_is_noninteractive_get_bounded_and_suppresses_stderr(monkeypatch):
    def run(args, **kwargs):
        assert args[:7] == [
            "gh",
            "api",
            "--hostname",
            "github.com",
            "--method",
            "GET",
            "repos/jesuserro/obsigen/tags",
        ]
        assert kwargs["timeout"] == 20
        assert kwargs["env"]["GH_PROMPT_DISABLED"] == "1"
        return subprocess.CompletedProcess(args, 1, "", "credential-sensitive HTTP 429")

    monkeypatch.setattr(p.subprocess, "run", run)
    payload, status = p.github_get("repos/jesuserro/obsigen/tags", timeout=999)
    assert payload is None and "credential-sensitive" not in status


def test_cli_rejects_foreign_paths_and_render_escapes(capsys):
    with pytest.raises(SystemExit):
        p.main(["--repo", "other/repo"])
    with pytest.raises(SystemExit):
        p.main(["--repo", ".."])


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.TimeoutExpired("gh", 1)]
)
def test_transport_failure_is_explicit_unknown(monkeypatch, error):
    def run(*args, **kwargs):
        raise error

    monkeypatch.setattr(p.subprocess, "run", run)
    assert p.github_get("repos/jesuserro/obsigen/releases/latest")[0] is None


def test_success_and_invalid_json_do_not_emit_arbitrary_payload(monkeypatch):
    monkeypatch.setattr(
        p.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, '{"tag_name":"v1"}', ""),
    )
    assert p.github_get("x") == ({"tag_name": "v1"}, "ok")
    monkeypatch.setattr(
        p.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(
            a, 0, "sensitive invalid payload", ""
        ),
    )
    assert p.github_get("x") == (None, "unavailable (invalid JSON)")


def test_main_curated_defaults_and_json(monkeypatch, capsys):
    assert "devxkit" in p.PROJECTS and "devx" not in p.PROJECTS
    monkeypatch.setattr(p, "project_version", lambda repo: {"project": repo})
    assert p.main(["--json"]) == 0
    assert [
        row["project"] for row in __import__("json").loads(capsys.readouterr().out)
    ] == list(p.PROJECTS)
