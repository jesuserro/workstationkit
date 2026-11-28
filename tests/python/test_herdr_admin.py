"""Trusted launch permissions and Windows settings changes in disposable fixtures."""

import os
import runpy
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_pkc_wave6 import _install_visible_harness_stubs
from test_workstation_docker import powershell

ROOT = Path(__file__).resolve().parents[2]
CLEANUP = runpy.run_path(str(ROOT / "scripts/cleanup-docker-completion-backup.py"))


def test_terminal_profile_backup_preview_and_idempotence(tmp_path: Path) -> None:
    source = str(ROOT / "config/windows/Set-HerdrAdminProfile.ps1")
    if not shutil.which("pwsh") and shutil.which("powershell.exe"):
        source = subprocess.check_output(["wslpath", "-w", source], text=True).strip()
    result = powershell(
        r"""
$ErrorActionPreference = 'Stop'
$source = 'SOURCE'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $fixture
try {
$path = Join-Path $fixture 'settings.json'
$original = @'
{
 // retain semantics and original backup, including URL strings
 "defaultProfile":"{human}",
 "custom":{"url":"https://example.com/a,}", "unicode":"Jesús",},
 "profiles":{"defaults":{"elevate":false},"list":[
   {"guid":"{human}","name":"Human","commandline":"pwsh.exe"},
 ]}
}
'@
[IO.File]::WriteAllText($path, $original, [Text.UTF8Encoding]::new($false))
& $source -SettingsPath $path -DryRun
if ([IO.File]::ReadAllText($path) -cne $original) { throw 'dry-run wrote settings' }
if (@(Get-ChildItem "$path.herdr-*").Count) { throw 'dry-run created files' }
& $source -SettingsPath $path
$after = [IO.File]::ReadAllText($path)
$s = $after | ConvertFrom-Json
if ($s.defaultProfile -ne '{human}' -or $s.profiles.defaults.elevate -ne $false) { throw 'defaults changed' }
if ($s.custom.url -cne 'https://example.com/a,}' -or $s.custom.unicode -cne 'Jesús') { throw 'custom settings lost' }
if ($s.profiles.list.Count -ne 2 -or $s.profiles.list[0].commandline -ne 'pwsh.exe') { throw 'other profile changed' }
$p = $s.profiles.list[1]
if ($p.name -ne 'Herdr (Administrador)' -or $p.elevate -ne $true -or $p.hidden -ne $false) { throw 'profile incorrect' }
if ($p.commandline -cne 'wsl.exe --distribution Ubuntu --user jesus --cd ~ --exec /bin/zsh -l -c "exec herdr"') { throw 'incorrect launch identity' }
$backups = @(Get-ChildItem "$path.herdr-*.bak")
if ($backups.Count -ne 1 -or [IO.File]::ReadAllText($backups[0].FullName) -cne $original) { throw 'backup not original' }
& $source -SettingsPath $path
if ([IO.File]::ReadAllText($path) -cne $after -or @(Get-ChildItem "$path.herdr-*.bak").Count -ne 1) { throw 'not idempotent' }
# Update existing dedicated profile without losing its GUID or custom icon.
$p.elevate = $false
$p.guid = '{existing}'
$p | Add-Member -NotePropertyName icon -NotePropertyValue 'keep.ico'
$s | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $path -Encoding UTF8
& $source -SettingsPath $path
$s = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
if ($s.profiles.list.Count -ne 2 -or $s.profiles.list[1].guid -ne '{existing}' -or $s.profiles.list[1].icon -ne 'keep.ico' -or $s.profiles.list[1].elevate -ne $true) { throw 'update lost identity/settings' }
} finally { Remove-Item -LiteralPath $fixture -Recurse -Force }
""".replace("SOURCE", source),
        tmp_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "content",
    [
        "{invalid",
        '{"profiles":[]}',
        '{"profiles":{"list":{}}}',
        '{"profiles":{"list":[{"name":"Herdr (Administrador)"},{"name":"Herdr (Administrador)"}]}}',
    ],
)
def test_terminal_profile_refuses_ambiguous_or_malformed_settings(
    tmp_path: Path, content: str
) -> None:
    source = str(ROOT / "config/windows/Set-HerdrAdminProfile.ps1")
    if not shutil.which("pwsh") and shutil.which("powershell.exe"):
        source = subprocess.check_output(["wslpath", "-w", source], text=True).strip()
    result = powershell(
        "$path = Join-Path $PSScriptRoot 'bad.json'\n"
        f"$original = '{content}'\n"
        "[IO.File]::WriteAllText($path, $original)\n"
        f"try {{ & '{source}' -SettingsPath $path; throw 'UNEXPECTED_SUCCESS' }} catch {{ if ($_ -match 'UNEXPECTED_SUCCESS') {{ throw }} }}\n"
        "if ([IO.File]::ReadAllText($path) -cne $original -or @(Get-ChildItem \"$path.herdr-*\").Count) { throw 'modified invalid settings' }\n",
        tmp_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_scoped_pi_trust_and_existing_primary_gate(tmp_path: Path) -> None:
    firstmate, pi_log, _ = _install_visible_harness_stubs(tmp_path)
    state = tmp_path / "state"
    (state / "firstmate/dotfiles/state").mkdir(parents=True)
    env = {
        **os.environ,
        "HERDR_ENV": "1",
        "FIRSTMATE_SRC": str(firstmate),
        "XDG_STATE_HOME": str(state),
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
    }
    command = [
        "bash",
        str(ROOT / "scripts/pkc-firstmate-visible.sh"),
        "--project",
        "dotfiles",
    ]
    result = subprocess.run(
        command, env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "args=--approve" in pi_log.read_text()
    pi_log.unlink()
    inbox = firstmate / "bin/fm-inbox.sh"
    inbox.write_text('#!/bin/sh\necho \'{"lock":{"state":"held","pid":123}}\'\n')
    for mode in [[], ["--codex"], ["--cursor-auto"]]:
        result = subprocess.run(
            command + mode, env=env, capture_output=True, text=True, check=False
        )
        assert result.returncode == 3, result.stderr
    assert not pi_log.exists()


@pytest.mark.parametrize(
    "failure", ["", "owner", "target", "regular", "package", "query-error"]
)
def test_backup_cleanup_guards_and_preserves_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    target = CLEANUP["TARGET"]
    main = tmp_path / "_docker"
    backup = tmp_path / "_docker.broken-backup"
    main.symlink_to(target)
    if failure == "regular":
        backup.write_text("keep")
    else:
        backup.symlink_to("/unexpected" if failure == "target" else target)
    original_lstat = Path.lstat
    real_run = subprocess.run

    def fake_owner(path, *args, **kwargs):
        info = original_lstat(path, *args, **kwargs)
        return SimpleNamespace(
            st_mode=info.st_mode,
            st_uid=1000 if failure == "owner" else 0,
            st_dev=info.st_dev,
            st_ino=info.st_ino,
            st_ctime_ns=info.st_ctime_ns,
        )

    monkeypatch.setattr(Path, "lstat", fake_owner)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=0
            if failure == "package"
            else 2
            if failure == "query-error"
            else 1,
            stdout="package" if failure == "package" else "",
        ),
    )
    cleanup = CLEANUP["cleanup"]
    if failure:
        with pytest.raises(ValueError):
            cleanup(tmp_path, True)
        assert backup.is_symlink() or backup.is_file()
    else:
        assert "Would unlink only" in cleanup(tmp_path)
        assert backup.is_symlink()
        assert "Removed" in cleanup(tmp_path, True)
        assert not backup.is_symlink()
        assert "absent" in cleanup(tmp_path, True)
        packaged = tmp_path / "packaged"
        packaged.mkdir()
        (packaged / "_docker").write_text("#compdef docker\nreturn 0\n")
        for _ in range(2):
            result = real_run(
                [
                    "zsh",
                    "-f",
                    "-c",
                    'fpath=($1 $2 $fpath); autoload -Uz compinit; compinit -d "$2/dump"; print -r -- "$_comps[docker]"',
                    "fixture",
                    str(packaged),
                    str(tmp_path),
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            assert result.returncode == 0, result.stderr
            assert not result.stderr
            assert result.stdout.strip() == "_docker"
    assert main.is_symlink() and os.readlink(main) == target


def test_interactive_comments_declaration_and_behavior() -> None:
    module = (ROOT / "nix/modules/shell.nix").read_text()
    assert (
        "setopt interactive_comments"
        in module.split("initContent = lib.mkOrder 1000 ''", 1)[1]
    )
    result = subprocess.run(
        [
            "zsh",
            "-f",
            "-i",
            "-c",
            "setopt interactive_comments\n# pasted comment\nprint accepted # trailing comment",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "accepted"
    assert not result.stderr
