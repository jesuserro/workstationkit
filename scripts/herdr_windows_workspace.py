#!/usr/bin/env python3
"""Reconcile the HEC Windows workspace through the running native App."""

import argparse
import json
import ntpath
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "config/windows/herdr-app/hec/windows-home.json"


def space_inventory(value):
    """Keep only the fields needed to identify spaces and recover a create."""
    if not isinstance(value, dict) or not isinstance(value.get("spaces"), list):
        raise ValueError("Invalid Herdr space inventory.")
    spaces = []
    ids = set()
    for row in value["spaces"]:
        if not isinstance(row, dict) or not {"id", "name", "machine", "folder"} <= row.keys():
            raise ValueError("Invalid Herdr space record.")
        if not isinstance(row["id"], str) or not row["id"] or row["id"] in ids:
            raise ValueError("Missing or repeated Herdr space ID.")
        if not isinstance(row["name"], str) or any(
            row[key] is not None and not isinstance(row[key], str)
            for key in ("machine", "folder")
        ):
            raise ValueError("Invalid Herdr space identity.")
        ids.add(row["id"])
        spaces.append({key: row[key] for key in ("id", "name", "machine", "folder")})
    return {"spaces": spaces}


def local_path_key(path):
    drive, tail = ntpath.splitdrive(path or "")
    if len(drive) == 2 and drive[0].isalpha() and drive[1] == ":" and tail.startswith(("\\", "/")):
        return ntpath.normcase(ntpath.normpath(path))
    return None


def reconcile(inventory, name, home):
    home_key = local_path_key(home)
    if home_key is None:
        raise ValueError("Windows home must be on a native drive.")
    matches = [
        row for row in inventory["spaces"]
        if row["machine"] is None and row["name"].casefold() == name.casefold()
    ]
    if not matches:
        return "create"
    if len(matches) == 1 and local_path_key(matches[0]["folder"]) == home_key:
        return "reuse"
    raise ValueError("Windows workspace conflicts with existing local spaces. Review the private inventory.")


def private_path(path):
    path = path.resolve()
    if any((parent / ".git").exists() for parent in path.parents):
        raise ValueError("Keep the inventory outside Git checkouts.")
    return path


def save_inventory(path, inventory):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(inventory, file, ensure_ascii=False, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())


def native_json(exe, *args):
    try:
        result = subprocess.run(
            [str(exe), *args], check=True, capture_output=True, encoding="utf-8",
            timeout=45,
        )
        value = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("Herdr App command failed. Inspect the App before retrying.") from None
    if not isinstance(value, dict) or "error" in value:
        raise ValueError("Herdr App rejected the command. Inspect the App before retrying.")
    return value


def probe_powershell(exe, major, minor=0):
    result = subprocess.run(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
         f"if ($PSVersionTable.PSVersion.Major -ne {major} -or "
         f"$PSVersionTable.PSVersion.Minor -lt {minor} -or "
         "-not (Test-Path -LiteralPath $HOME -PathType Container)) { exit 1 }; "
         "@{ home = $HOME; shell = (Get-Process -Id $PID).Path } | ConvertTo-Json -Compress"],
        capture_output=True, encoding="utf-8", timeout=15,
    )
    if result.returncode:
        raise ValueError("Could not verify native PowerShell.")
    info = json.loads(result.stdout)
    if not isinstance(info, dict) or any(
        not isinstance(info.get(key), str) or not local_path_key(info[key])
        for key in ("home", "shell")
    ):
        raise ValueError("PowerShell did not report native Windows paths.")
    # A Store installation can report a protected WindowsApps process path.
    # Core launches the same native command by name under the Windows user.
    command = "pwsh.exe" if major == 7 else "powershell.exe"
    if ntpath.basename(info["shell"]).lower() != command:
        raise ValueError("PowerShell reported an unexpected executable.")
    return info["home"], command


def windows_shell(pwsh):
    if pwsh is not None:
        return probe_powershell(pwsh, 7)
    preferred = shutil.which("pwsh.exe")
    if preferred:
        try:
            return probe_powershell(preferred, 7)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    fallback = shutil.which("powershell.exe")
    if fallback is None:
        raise ValueError("Native PowerShell was not found. Provide --pwsh or expose powershell.exe to WSL.")
    return probe_powershell(fallback, 5, 1)


def apply(app, inventory, backup, spec, home, shell):
    if reconcile(inventory, spec["name"], home) == "reuse":
        return "reuse"
    save_inventory(backup, inventory)
    reply = native_json(app, "do", "space.new", json.dumps({
        "name": spec["name"], "tab": spec["tab"], "machine": "", "folder": home,
        "argv": [shell, "-NoLogo"], "focus": False,
    }))
    space = reply.get("space")
    if not isinstance(space, str) or not space or "/" in space:
        raise ValueError("Creation could not be confirmed. Compare the App with the backup before retrying.")
    return f"created {space}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "plan", "apply"))
    parser.add_argument("--inventory", required=True, type=Path,
                        help="Private JSON output for inventory/apply, or input for plan.")
    parser.add_argument("--app", type=Path, help="WSL path to the running herdr-app.exe.")
    parser.add_argument("--pwsh", type=Path, help="WSL path to the native PowerShell 7 pwsh.exe.")
    args = parser.parse_args()
    if args.pwsh is not None and (
        not args.pwsh.is_absolute() or args.pwsh.name.lower() != "pwsh.exe"
    ):
        parser.error("Provide the absolute WSL path to native pwsh.exe.")
    try:
        path = private_path(args.inventory)
        if args.action == "plan":
            inventory = space_inventory(json.loads(path.read_text(encoding="utf-8")))
        else:
            if args.app is None or not args.app.is_absolute() or args.app.name.lower() != "herdr-app.exe":
                raise ValueError("Provide the absolute path to the running herdr-app.exe.")
            inventory = space_inventory(native_json(args.app, "ls"))
        if args.action == "inventory":
            save_inventory(path, inventory)
            print("Inventory saved.")
            return
        spec = json.loads(SPEC.read_text(encoding="utf-8"))
        home, shell = windows_shell(args.pwsh)
        if args.action == "apply":
            print(apply(args.app, inventory, path, spec, home, shell))
        else:
            print(reconcile(inventory, spec["name"], home))
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        parser.exit(1, "Could not read the inputs, write the inventory, or verify native PowerShell.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
