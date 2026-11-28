"""Exercise the evaluated completion init with isolated homes and vendor mounts."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def completion_init():
    home = '(builtins.getFlake (toString ./.)).homeConfigurations."jesus@home-wsl"'
    result = subprocess.run(
        [
            "nix", "eval", "--impure", "--json", "--expr",
            f"let init = {home}.config.programs.zsh.completionInit; in "
            "{ inherit init; dependencies = builtins.attrNames (builtins.getContext init); }",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    # Build only the completion dependency, without activation or a result link.
    evaluated = json.loads(result.stdout)
    for dependency in evaluated["dependencies"]:
        subprocess.run(
            ["nix", "build", "--no-link", dependency + "^out"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    return evaluated["init"]


@pytest.mark.parametrize(
    "shell", list(dict.fromkeys(filter(None, [shutil.which("zsh"), "/usr/bin/zsh"])))
)
@pytest.mark.parametrize("home_link", ["absent", "dangling"])
def test_evaluated_compinit_survives_mount_transitions(
    completion_init, shell, home_link, tmp_path
):
    if not Path(shell).exists():
        pytest.skip("Distribution zsh unavailable")
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "_other").write_text("#compdef other\nreturn 0\n")
    target = tmp_path / "desktop-completion"
    link = vendor / "_docker"
    link.symlink_to(target)
    if home_link == "dangling":
        managed = tmp_path / ".local/share/zsh/docker-completion"
        managed.mkdir(parents=True)
        (managed / "_docker").symlink_to(tmp_path / "missing-generation")
    script = 'fpath=("$1" $fpath)\n' + completion_init + r'''
        print -r -- "docker=$_comps[docker] other=$_comps[other]"
        autoload +X _docker
        print -r -- "loaded=$?"
    '''
    # Cold/warm absent mount, restoration, disappearance, restoration.
    for mounted in [False, False, True, False, True]:
        if mounted:
            target.write_text("#compdef docker\nreturn 0\n")
        else:
            target.unlink(missing_ok=True)
        result = subprocess.run(
            [shell, "-f", "-c", script, "fixture", str(vendor)],
            env={**os.environ, "HOME": str(tmp_path), "ZDOTDIR": str(tmp_path)},
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        assert "docker=_docker other=_other" in result.stdout
        assert "loaded=0" in result.stdout
    assert link.is_symlink()
    assert (vendor / "_other").exists()
    assert (tmp_path / ".zcompdump").exists()


def test_unrelated_completion_errors_remain_visible(completion_init, tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    broken = vendor / "_unrelated"
    broken.symlink_to(tmp_path / "missing")
    result = subprocess.run(
        ["zsh", "-f", "-c", 'fpath=("$1" $fpath)\n' + completion_init,
         "fixture", str(vendor)],
        env={**os.environ, "HOME": str(tmp_path), "ZDOTDIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert "no such file or directory" in result.stderr
    assert str(broken) in result.stderr
