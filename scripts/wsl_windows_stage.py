#!/usr/bin/env python3
"""Stage one explicit WSL artifact into an explicit local Windows folder.

The copy is verified by SHA-256 on the source, the private temporary file,
the published file read back through DrvFS and, when PowerShell is reachable,
the published file hashed natively by Windows. It never overwrites, never
follows a symlinked source or destination component, never creates folders
and never touches the network. A JSON receipt is printed to stdout; the exit
status is 0 only after every enabled verification matched.
"""

import argparse
import base64
import datetime as dt
import hashlib
import json
import ntpath
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = "wsk.artifact-stage.v1"
CHUNK = 1024 * 1024
PARTIAL_SUFFIX = ".wsk-partial"
INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{base}{n}" for base in ("COM", "LPT") for n in "123456789¹²³"
}


class StageError(Exception):
    """A refusal or failed verification that must not report success."""


def sha256_fd(fd):
    digest = hashlib.sha256()
    size = 0
    os.lseek(fd, 0, os.SEEK_SET)
    while chunk := os.read(fd, CHUNK):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def identity(st):
    return st.st_dev, st.st_ino


def sha256_owned(path, ident):
    """Hash path only if it is still the inode this run created."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if identity(os.fstat(fd)) != ident:
            raise StageError("Staged file was replaced by another writer.")
        return sha256_fd(fd)
    finally:
        os.close(fd)


def unlink_owned(path, ident):
    """Remove path only when it is still our inode; never delete a foreign file."""
    try:
        if identity(os.lstat(path)) == ident:
            os.unlink(path)
    except FileNotFoundError:
        pass


def validate_name(name):
    if not name or name in {".", ".."} or INVALID_NAME.search(name):
        raise StageError("Artifact name is not a valid Windows file name.")
    if name != name.rstrip(" ."):
        raise StageError("Artifact name must not end with a space or dot.")
    if name.split(".")[0].rstrip(" ").upper() in RESERVED:
        raise StageError("Artifact name is a reserved Windows device name.")
    if len(name.encode("utf-16-le")) // 2 > 255 or len(name.encode("utf-8")) > 255:
        raise StageError("Artifact name is too long.")
    if name.startswith(".") and name.endswith(PARTIAL_SUFFIX):
        raise StageError("Artifact name collides with the staging temporary pattern.")
    return name


def drvfs_mount(path, mounts_text):
    """Return the local drive letter backing path, or raise when it is not DrvFS."""
    best = None
    for line in mounts_text.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        point = fields[1].replace("\\040", " ")
        inside = path == point or path.startswith(point.rstrip("/") + "/")
        if inside and (best is None or len(point) >= len(best[0])):
            best = (point, fields[2], fields[3])
    if best is None:
        raise StageError("Destination mount could not be identified.")
    _point, fstype, options = best
    opts = dict(
        item.split("=", 1) if "=" in item else (item, "")
        for part in options.split(",") for item in part.split(";")
    )
    if fstype not in {"9p", "drvfs"} or (fstype == "9p" and opts.get("aname") != "drvfs"):
        raise StageError("Destination is not a Windows DrvFS folder.")
    drive = opts.get("path", "").replace("\\134", "\\")
    if not re.fullmatch(r"[A-Za-z]:\\?", drive):
        raise StageError("Destination is not on a local Windows drive letter.")
    return drive[0].upper()


def resolve_destination(dest, wslpath="wslpath"):
    """Map an explicit Windows or /mnt path to a POSIX folder without following links."""
    if dest.startswith(("\\\\", "//")):
        raise StageError("UNC and network destinations are refused.")
    if ntpath.splitdrive(dest)[0]:
        drive, tail = ntpath.splitdrive(dest)
        if len(drive) != 2 or not tail.startswith(("\\", "/")):
            raise StageError("Windows destination must be an absolute drive path.")
        try:
            dest = subprocess.run(
                [wslpath, "-u", dest], check=True, capture_output=True,
                encoding="utf-8", timeout=15,
            ).stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError):
            raise StageError("wslpath could not map the Windows destination.") from None
    if not os.path.isabs(dest):
        raise StageError("Destination folder must be absolute.")
    folder = os.path.normpath(dest)
    if os.path.realpath(folder) != folder:
        raise StageError("Destination path contains a symlink component.")
    if not os.path.isdir(folder):
        raise StageError("Destination folder must already exist.")
    return folder


def windows_path(path, wslpath="wslpath"):
    try:
        out = subprocess.run(
            [wslpath, "-w", path], check=True, capture_output=True,
            encoding="utf-8", timeout=15,
        ).stdout.rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        raise StageError("wslpath could not map the published file.") from None
    if not ntpath.splitdrive(out)[0] or out.startswith("\\\\"):
        raise StageError("Published file did not map to a local Windows path.")
    return out


def powershell_sha256(win_path, exe):
    """Hash through native Windows; the path travels inside UTF-16 EncodedCommand."""
    literal = win_path.replace("'", "''")
    script = (
        "$ErrorActionPreference = 'Stop'; "
        f"(Get-FileHash -LiteralPath '{literal}' -Algorithm SHA256).Hash"
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            check=False, capture_output=True, timeout=60, cwd="/",
        )
    except (OSError, subprocess.SubprocessError):
        raise StageError("Windows hash command failed to run.") from None
    value = result.stdout.decode("ascii", "replace").strip().lower()
    if result.returncode or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise StageError("Windows could not hash the published file.")
    return value


def open_source(source):
    try:
        before = os.lstat(source)
    except OSError:
        raise StageError("Source artifact does not exist.") from None
    if os.path.realpath(source) != source:
        raise StageError("Source path must not contain any symlink component.")
    if not os.path.isfile(source) or os.path.islink(source):
        raise StageError("Source must be a regular file, not a symlink.")
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise StageError("Source artifact could not be opened safely.") from None
    st = os.fstat(fd)
    if (st.st_dev, st.st_ino) != (before.st_dev, before.st_ino):
        os.close(fd)
        raise StageError("Source changed while it was opened.")
    return fd, st


def publish(temp, final):
    """Atomic no-clobber publish: link(2) fails with EEXIST and never replaces.

    Filesystems without hard links fail closed; there is no rename fallback.
    """
    try:
        os.link(temp, final)
    except FileExistsError:
        raise StageError("Destination file already exists; refusing to overwrite.") from None
    except OSError:
        raise StageError(
            "Destination filesystem refused an atomic no-overwrite hard link; nothing was published."
        ) from None


def stage(source, dest_dir, name=None, windows_hash="auto", *,
          check_mount=True, to_windows=windows_path, win_hasher=None):
    source = os.path.normpath(os.path.abspath(source))
    name = validate_name(name or os.path.basename(source))
    if check_mount:
        drvfs_mount(dest_dir, Path("/proc/mounts").read_text(encoding="utf-8"))
    final = os.path.join(dest_dir, name)
    if os.path.lexists(final):
        raise StageError("Destination file already exists; refusing to overwrite.")
    if win_hasher is None and windows_hash != "off":
        exe = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if exe:
            win_hasher = lambda p: powershell_sha256(p, exe)
        elif windows_hash == "require":
            raise StageError("Windows hash verification required but PowerShell is unavailable.")

    src_fd, src_stat = open_source(source)
    temp = os.path.join(dest_dir, f".{name}.{secrets.token_hex(6)}{PARTIAL_SUFFIX}")
    # The temp fd stays open until cleanup so its inode cannot be recycled;
    # (st_dev, st_ino) then reliably identifies files this run created.
    ident = out_fd = None
    published = False
    try:
        out_fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        ident = identity(os.fstat(out_fd))
        digest = hashlib.sha256()
        written = 0
        while chunk := os.read(src_fd, CHUNK):
            digest.update(chunk)
            view = memoryview(chunk)
            while view:
                n = os.write(out_fd, view)
                view = view[n:]
                written += n
        os.fsync(out_fd)
        # Swap the write handle for a read-only pin: Windows readers such as
        # Get-FileHash refuse to share a file that still has a writer open.
        pin = os.open(temp, os.O_RDONLY | os.O_NOFOLLOW)
        os.close(out_fd)
        out_fd = pin
        if identity(os.fstat(out_fd)) != ident:
            raise StageError("Staged file was replaced by another writer.")
        source_sha = digest.hexdigest()
        after = os.fstat(src_fd)
        if (written != src_stat.st_size or after.st_size != src_stat.st_size
                or after.st_mtime_ns != src_stat.st_mtime_ns):
            raise StageError("Source changed or was truncated during the copy.")
        if sha256_fd(src_fd) != (source_sha, written):
            raise StageError("Source changed during the copy.")
        if sha256_fd(out_fd) != (source_sha, written):
            raise StageError("Temporary copy does not match the source.")

        publish(temp, final)
        published = True
        unlink_owned(temp, ident)
        final_sha, final_size = sha256_owned(final, ident)
        if (final_sha, final_size) != (source_sha, written):
            raise StageError("Published file does not match the source.")
        win_path = to_windows(final)
        if win_hasher is not None:
            if win_hasher(win_path) != source_sha:
                raise StageError("Windows hash of the published file does not match.")
            win_state = "verified"
        else:
            win_state = "off" if windows_hash == "off" else "skipped-unavailable"
    except BaseException:
        if published:
            unlink_owned(final, ident)
        raise
    finally:
        os.close(src_fd)
        if ident is not None:
            unlink_owned(temp, ident)
        if out_fd is not None:
            os.close(out_fd)

    return {
        "schema": SCHEMA,
        "status": "staged",
        "source": {"path": source, "bytes": written, "sha256": source_sha},
        "destination": {
            "windows_path": win_path,
            "wsl_path": final,
            "bytes": final_size,
            "sha256_readback": final_sha,
            "windows_hash": win_state,
        },
        "publish": "hardlink-noreplace",
        "overwrite": False,
        "network": False,
        "finished_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="explicit WSL artifact (regular file)")
    parser.add_argument("--dest-dir", required=True,
                        help=r"existing local Windows folder, e.g. 'C:\Users\me\Staging' or /mnt/c/...")
    parser.add_argument("--name", help="published file name (default: source basename)")
    parser.add_argument("--windows-hash", choices=("auto", "require", "off"), default="auto",
                        help="native Windows SHA-256 check (default: auto when PowerShell is reachable)")
    args = parser.parse_args(argv)
    try:
        receipt = stage(args.source, resolve_destination(args.dest_dir), args.name, args.windows_hash)
    except Exception as exc:  # noqa: BLE001 - every failure must yield a failed receipt
        if isinstance(exc, StageError):
            message = str(exc)
        elif isinstance(exc, OSError):
            message = f"I/O failure: {exc.strerror}"
        else:
            message = f"Unexpected failure: {type(exc).__name__}"
        print(json.dumps({"schema": SCHEMA, "status": "failed", "error": message},
                         ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
