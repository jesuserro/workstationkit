"""Public configuration boundaries; private identifier blacklists stay outside this tree."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_professional_paths_are_local_overrides_not_defaults():
    gitconfig = (ROOT / "config/home/gitconfig").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\[safe\]", gitconfig) and not re.search(r"(?m)^\s*directory\s*=", gitconfig)
    assert "~/.gitconfig.local" in gitconfig  # the explicit local override remains


def test_identity_check_has_no_built_in_office_organization():
    script = (ROOT / "scripts/github-identity-check.sh").read_text(encoding="utf-8")
    assert "DOTFILES_GITHUB_OFFICE_ORIGINS" in script


def test_postgres_launcher_pins_exact_version_and_documents_argv_exposure():
    text = (ROOT / "bin/mcp-postgres-launcher").read_text(encoding="utf-8")
    assert re.search(r'npx -y "@modelcontextprotocol/server-postgres@\d+\.\d+\.\d+"', text)
    assert "process list" in text
    assert "ps" in text


def test_generic_launcher_defaults_are_loopback_only():
    for name in ("mcp-minio-launcher", "mcp-grafana-launcher"):
        text = (ROOT / "bin" / name).read_text(encoding="utf-8")
        urls = re.findall(r"https?://[^\s\"'}]+", text)
        assert urls, name
        assert all(re.match(r"https?://(localhost|127\.0\.0\.1)(:\d+)?$", u) for u in urls), (name, urls)


def test_windows_capture_fixture_carries_no_real_profile_path():
    fixture = (ROOT / "tests/fixtures/windows_gh_shadow_sample.json").read_text(encoding="utf-8")
    assert "Users\\\\example\\\\" in fixture
    assert "Users\\\\jesus" not in fixture


def test_managed_git_identity_is_local_only():
    gitconfig = (ROOT / "config/home/gitconfig").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*(name|email)\s*=", gitconfig)
    assert re.search(r"(?m)^\s*useConfigOnly\s*=\s*true$", gitconfig)
    assert not re.search(r"(?m)^\s*helper\s*=\s*store\s*$", gitconfig)
    wrapper = (ROOT / "local/bin/git-ai-wrapper").read_text(encoding="utf-8")
    assert not re.search(r'(?m)^HUMAN_(NAME|EMAIL)=', wrapper)
    assert "config --get user.name" in wrapper
    assert "config --get user.email" in wrapper


def test_git_author_fixtures_use_reserved_identity_domains():
    fixture = (ROOT / "tests/bats/git-ai-author.bats").read_text(encoding="utf-8")
    domains = re.findall(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)", fixture)
    assert domains
    assert set(domains) <= {"example.com", "example.org", "example.net", "dotfiles.local"}
