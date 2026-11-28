"""Release-only Treehouse bump: deterministic tests without network or secrets."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/treehouse_release_bump.py"
spec = importlib.util.spec_from_file_location("treehouse_release_bump", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

SOURCE = '''inputs = {
  treehouse = {
    url = "github:kunchenguid/treehouse/v3.1.2";
  };
  nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
};
'''


def payload(tag="v3.1.5", **kwargs):
    return {
        "tag_name": tag,
        "published_at": "2026-10-21T13:20:14Z",
        "draft": False,
        "prerelease": False,
        **kwargs,
    }


def test_only_treehouse_release_tag_changes():
    result = module.proposed_version(SOURCE, payload())
    assert result
    source, tag = result
    assert tag == "v3.1.5"
    assert source == SOURCE.replace("treehouse/v3.1.2", "treehouse/v3.1.5")
    assert module.proposed_version(source, payload()) is None


@pytest.mark.parametrize("tag", ["v3.1.1", "v3.1.2", "v2.999.999"])
def test_never_downgrades_or_reapplies(tag):
    assert module.proposed_version(SOURCE, payload(tag)) is None


@pytest.mark.parametrize("bad", ["v3.1.5-rc1", "3.1.5", "v3.1.5foo", "v3", "../../repo"])
def test_invalid_release_tag_fails_closed(bad):
    with pytest.raises(ValueError, match="not_stable_semver"):
        module.proposed_version(SOURCE, payload(bad))


@pytest.mark.parametrize("field", ["draft", "prerelease"])
def test_nonstable_release_fails_closed(field):
    with pytest.raises(ValueError, match="not_published_stable"):
        module.proposed_version(SOURCE, payload(**{field: True}))


def test_missing_date_fails_closed():
    with pytest.raises(ValueError, match="missing_publish_date"):
        module.proposed_version(SOURCE, payload(published_at=None))


def test_duplicate_treehouse_input_fails_closed():
    with pytest.raises(ValueError, match="expected_one"):
        module.proposed_version(SOURCE + SOURCE, payload())


def test_no_matching_input_fails_closed():
    with pytest.raises(ValueError, match="expected_one"):
        module.proposed_version(SOURCE.replace("kunchenguid", "wrong-owner"), payload())


def test_semantic_numeric_order():
    assert module.proposed_version(SOURCE, payload("v3.10.0"))
    assert module.proposed_version(SOURCE, payload("v4.0.0"))


def test_workflow_never_automerge_or_selfupdate():
    source = (ROOT / ".github/workflows/update-treehouse.yml").read_text()
    assert "treehouse_release_bump.py --apply" in source
    assert "nix flake update treehouse" in source
    assert "make home-build-all" in source
    assert "make nix-check" in source
    assert "gh workflow run test.yml" in source
    assert "create-pull-request@3ffccacd46053766916f087ce41d627c0b8cf2d1" in source
    assert "treehouse update" not in source.replace("No auto-merge, `treehouse update`", "")
    assert "auto-merge: true" not in source
    assert "cancel-in-progress: true" in source


def test_release_input_contract_is_dynamic():
    source = (ROOT / "tests/python/test_pkc_toolchain.py").read_text()
    assert 'github:kunchenguid/treehouse/v3.1.2"' not in source
