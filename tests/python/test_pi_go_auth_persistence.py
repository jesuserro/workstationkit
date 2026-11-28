"""Pi OpenCode Go auth persistence contract; offline, never reads a credential store."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# A provider entry in Pi/OpenCode auth.json shape carrying a real-looking value.
STORE_ENTRY = re.compile(r'"opencode(?:-go)?"\s*:\s*\{[^}]*"key"\s*:\s*"[^"]{16,}"')
# A SOPS secret name that would duplicate the Pi/OpenCode Go credential.
PI_GO_SECRET_NAME = re.compile(r"(?i)opencode|(?:^|[/_.-])pi(?:[/_.-]|$)")


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / p for p in out.decode().split("\0") if p]


def test_home_manager_never_owns_credential_stores():
    for path in [ROOT / "flake.nix", *sorted((ROOT / "nix").rglob("*.nix"))]:
        text = path.read_text(encoding="utf-8")
        assert "auth.json" not in text, path
        for ref in re.findall(r'"\.pi/agent/[^"]*"', text):
            assert ref == '".pi/agent/AGENTS.md"', (path, ref)


def test_sops_declares_no_pi_or_opencode_secret():
    # Only the Pi/OpenCode Go credential must stay out of SOPS; other namespaces are free.
    assert PI_GO_SECRET_NAME.search("pi/opencode_go_api_key")
    assert not PI_GO_SECRET_NAME.search("mcp/minio_api_key")
    secrets = (ROOT / "nix/modules/secrets.nix").read_text(encoding="utf-8")
    declared = re.findall(r'"([^"]+/[^"]+)"', secrets.split("secretNames = [", 1)[1].split("];", 1)[0])
    # The synthetic input mirrors the declared names; the real encrypted file is private and not read.
    fixture = (ROOT / "tests/fixtures/secrets/synthetic-input.yaml").read_text(encoding="utf-8")
    sops_keys = re.findall(r"(?m)^([A-Za-z0-9_.-]+):", fixture)
    assert declared
    assert not [name for name in [*declared, *sops_keys] if PI_GO_SECRET_NAME.search(name)]


def test_no_tracked_file_contains_an_auth_store_entry():
    for path in tracked_files():
        if not path.is_file() or path.suffix in {".tgz", ".png", ".jpg", ".lock"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        assert not STORE_ENTRY.search(text), path.relative_to(ROOT)
