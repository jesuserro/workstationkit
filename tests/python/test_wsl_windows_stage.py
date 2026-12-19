"""Synthetic contracts for the private WSL -> Windows artifact stage."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/wsl_windows_stage.py"
MODULE = importlib.util.spec_from_file_location("wsl_windows_stage", SCRIPT)
assert MODULE and MODULE.loader
stage_mod = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(stage_mod)

MOUNTS = (
    "none / ext4 rw 0 0\n"
    "C:\\134 /mnt/c 9p rw,noatime,aname=drvfs;path=C:\\134;uid=1000 0 0\n"
    "\\\\srv\\share /mnt/n 9p rw,aname=drvfs;path=\\\\srv\\share 0 0\n"
    "tmpfs /mnt/c/tmp tmpfs rw 0 0\n"
)


def fake_windows(path):
    return "C:\\Staging\\" + os.path.basename(path)


def run_stage(src, dest, **kw):
    kw.setdefault("check_mount", False)
    kw.setdefault("to_windows", fake_windows)
    kw.setdefault("windows_hash", "off")
    return stage_mod.stage(str(src), str(dest), **kw)


def listing(path):
    return sorted(p.name for p in path.iterdir())


@pytest.fixture
def artifact(tmp_path):
    src_dir = tmp_path / "wsl"
    src_dir.mkdir()
    src = src_dir / "informe final ñandú ✓.md"
    src.write_text("# Sintético\nlínea con UTF-8 ✓\n", encoding="utf-8")
    dest = tmp_path / "win stage"
    dest.mkdir()
    return src, dest


def test_stages_spaces_and_utf8_with_verified_receipt(artifact):
    src, dest = artifact
    expected = hashlib.sha256(src.read_bytes()).hexdigest()
    receipt = run_stage(src, dest, win_hasher=lambda p: expected)
    assert receipt["status"] == "staged"
    assert receipt["source"]["sha256"] == expected
    assert receipt["destination"]["sha256_readback"] == expected
    assert receipt["destination"]["windows_hash"] == "verified"
    assert receipt["destination"]["windows_path"] == "C:\\Staging\\" + src.name
    assert receipt["overwrite"] is False and receipt["network"] is False
    assert receipt["publish"] == "hardlink-noreplace"
    assert listing(dest) == [src.name]
    assert (dest / src.name).read_bytes() == src.read_bytes()


def test_refuses_overwrite_and_leaves_existing_file(artifact):
    src, dest = artifact
    (dest / src.name).write_text("keep", encoding="utf-8")
    with pytest.raises(stage_mod.StageError, match="overwrite"):
        run_stage(src, dest)
    assert (dest / src.name).read_text(encoding="utf-8") == "keep"
    assert listing(dest) == [src.name]


def test_link_collision_after_precheck_is_refused(artifact, monkeypatch):
    src, dest = artifact
    real_link = os.link

    def racing_link(a, b):
        Path(b).write_text("racer", encoding="utf-8")
        return real_link(a, b)

    monkeypatch.setattr(stage_mod.os, "link", racing_link)
    with pytest.raises(stage_mod.StageError, match="overwrite"):
        run_stage(src, dest)
    assert listing(dest) == [src.name]
    assert (dest / src.name).read_text(encoding="utf-8") == "racer"


def test_filesystem_without_hardlinks_fails_closed(artifact, monkeypatch):
    src, dest = artifact

    def no_link(_a, _b):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(stage_mod.os, "link", no_link)
    with pytest.raises(stage_mod.StageError, match="atomic no-overwrite"):
        run_stage(src, dest)
    assert listing(dest) == []


def test_rollback_never_deletes_a_foreign_replacement(artifact):
    src, dest = artifact
    final = dest / src.name

    def swap_then_mismatch(_win_path):
        final.unlink()
        final.write_text("foreign", encoding="utf-8")
        return "0" * 64

    with pytest.raises(stage_mod.StageError, match="Windows hash"):
        run_stage(src, dest, win_hasher=swap_then_mismatch)
    assert listing(dest) == [src.name]
    assert final.read_text(encoding="utf-8") == "foreign"


def test_refuses_symlink_in_source_parent(artifact, tmp_path):
    src, dest = artifact
    alias = tmp_path / "alias-dir"
    alias.symlink_to(src.parent)
    with pytest.raises(stage_mod.StageError, match="symlink component"):
        run_stage(alias / src.name, dest)
    assert listing(dest) == []


def test_windows_hash_mismatch_fails_and_removes_own_output(artifact):
    src, dest = artifact
    with pytest.raises(stage_mod.StageError, match="Windows hash"):
        run_stage(src, dest, win_hasher=lambda p: "0" * 64)
    assert listing(dest) == []


def test_refuses_symlink_source(artifact):
    src, dest = artifact
    link = src.parent / "link.md"
    link.symlink_to(src)
    with pytest.raises(stage_mod.StageError, match="symlink"):
        run_stage(link, dest)
    assert listing(dest) == []


def test_refuses_directory_source(artifact):
    src, dest = artifact
    with pytest.raises(stage_mod.StageError):
        run_stage(src.parent, dest, name="x")


def test_require_without_powershell_fails_before_writing(artifact, monkeypatch):
    src, dest = artifact
    monkeypatch.setattr(stage_mod.shutil, "which", lambda _name: None)
    with pytest.raises(stage_mod.StageError, match="PowerShell"):
        run_stage(src, dest, windows_hash="require")
    assert listing(dest) == []
    receipt = run_stage(src, dest, windows_hash="auto")
    assert receipt["destination"]["windows_hash"] == "skipped-unavailable"


@pytest.mark.parametrize("name", [
    "a:b.txt", "a?.md", "trailing.", "trailing ", "CON", "con.txt", "COM1.log",
    "..", "x" * 256, ".foo.abc.wsk-partial",
])
def test_invalid_windows_names_are_refused(name):
    with pytest.raises(stage_mod.StageError):
        stage_mod.validate_name(name)


def test_valid_names_with_spaces_and_utf8():
    for name in ("informe final.md", "ñandú ✓ 日本.txt", "CONSOLE.txt"):
        assert stage_mod.validate_name(name) == name


def test_drvfs_mount_detection():
    assert stage_mod.drvfs_mount("/mnt/c/Users/x/Staging", MOUNTS) == "C"
    with pytest.raises(stage_mod.StageError, match="DrvFS"):
        stage_mod.drvfs_mount("/home/x", MOUNTS)
    with pytest.raises(stage_mod.StageError, match="DrvFS"):
        stage_mod.drvfs_mount("/mnt/c/tmp/x", MOUNTS)
    with pytest.raises(stage_mod.StageError, match="local Windows drive"):
        stage_mod.drvfs_mount("/mnt/n/x", MOUNTS)


@pytest.mark.parametrize("dest", [
    r"\\server\share\x", r"\\wsl$\Ubuntu\tmp", "//server/share", "C:relative", "relative/dir",
])
def test_resolve_destination_refuses_unc_and_relative(dest):
    with pytest.raises(stage_mod.StageError):
        stage_mod.resolve_destination(dest)


def test_resolve_destination_refuses_symlink_and_missing(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "alias").symlink_to(real)
    with pytest.raises(stage_mod.StageError, match="symlink"):
        stage_mod.resolve_destination(str(tmp_path / "alias"))
    with pytest.raises(stage_mod.StageError, match="exist"):
        stage_mod.resolve_destination(str(tmp_path / "missing"))
    assert stage_mod.resolve_destination(str(real)) == str(real)


def test_powershell_hash_quotes_path_inside_encoded_command(monkeypatch):
    seen = {}

    def fake_run(argv, **_kw):
        import base64
        seen["script"] = base64.b64decode(argv[-1]).decode("utf-16-le")
        return subprocess.CompletedProcess(argv, 0, b"AB" * 32 + b"\r\n", b"\xa2")

    monkeypatch.setattr(stage_mod.subprocess, "run", fake_run)
    value = stage_mod.powershell_sha256("C:\\Stage\\it's ñ.md", "powershell.exe")
    assert value == "ab" * 32
    assert "-LiteralPath 'C:\\Stage\\it''s ñ.md'" in seen["script"]


def test_cli_failure_prints_failed_receipt(tmp_path, capsys):
    code = stage_mod.main([str(tmp_path / "missing"), "--dest-dir", str(tmp_path)])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["status"] == "failed" and "error" in out


REAL = os.environ.get("WSK_REAL_WINDOWS_STAGE") == "1"


@pytest.mark.skipif(not REAL, reason="set WSK_REAL_WINDOWS_STAGE=1 on WSL with interop")
def test_real_wsl_to_windows_stage(tmp_path):
    cmd = shutil.which("cmd.exe")
    assert cmd and shutil.which("powershell.exe"), "WSL interop is required"
    temp_win = subprocess.run(
        [cmd, "/d", "/c", "echo %TEMP%"], check=True, capture_output=True,
        encoding="utf-8", cwd="/mnt/c",
    ).stdout.strip()
    temp_wsl = subprocess.run(
        ["wslpath", "-u", temp_win], check=True, capture_output=True, encoding="utf-8",
    ).stdout.strip()
    root = Path(temp_wsl) / f"wsk-stage-test-{os.getpid()}"
    root.mkdir()
    try:
        dest = root / "carpeta con espacios ñ"
        dest.mkdir()
        src = tmp_path / "artefacto sintético ✓.txt"
        src.write_text("contenido sintético WSL→Windows ✓\n" * 100, encoding="utf-8")
        dest_win = subprocess.run(
            ["wslpath", "-w", str(dest)], check=True, capture_output=True, encoding="utf-8",
        ).stdout.strip()
        argv = [sys.executable, str(SCRIPT), str(src), "--dest-dir", dest_win,
                "--windows-hash", "require"]
        first = subprocess.run(argv, capture_output=True, encoding="utf-8", check=False)
        receipt = json.loads(first.stdout)
        assert first.returncode == 0, receipt
        expected = hashlib.sha256(src.read_bytes()).hexdigest()
        assert receipt["destination"]["windows_hash"] == "verified"
        assert receipt["destination"]["sha256_readback"] == expected
        assert receipt["destination"]["windows_path"] == dest_win + "\\" + src.name
        second = subprocess.run(argv, capture_output=True, encoding="utf-8", check=False)
        assert second.returncode == 1
        assert json.loads(second.stdout)["status"] == "failed"
        assert listing(dest) == [src.name]
    finally:
        shutil.rmtree(root)
