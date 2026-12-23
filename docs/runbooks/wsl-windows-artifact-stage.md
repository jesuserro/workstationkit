# WSL to Windows private artifact stage

`scripts/wsl_windows_stage.py` copies **one explicit WSL file** into **one
existing local Windows folder you choose**. It verifies the copy with SHA-256
and prints a JSON receipt with a usable Windows path. It is a one-shot command.
It has no daemon, watcher, service or wrapper, and it needs no new
credentials, permissions or ACLs.

```bash
python3 scripts/wsl_windows_stage.py "/home/me/out/informe final ñ.md" \
  --dest-dir 'C:\Users\me\Staging privado'
# optional: --name "otro nombre.md"   --windows-hash auto|require|off
```

Pick a private folder that is **not synchronized**, such as a local staging
folder or `%TEMP%\<subfolder>`. A OneDrive or other synced folder would
republish the file. The tool cannot detect that, so the choice is yours.

## Contract

| Property | Behavior |
| --- | --- |
| Source | Regular file only. Any symlink in the path (the file or any parent) is refused, and the open uses `O_NOFOLLOW`. A size, mtime or hash change during the copy fails the run. |
| Destination | Must already exist. Accepts a drive path (`C:\...`, mapped with `wslpath`) or a `/mnt/<x>/...` path. Must be a DrvFS mount of a local drive letter. UNC, `\\wsl$`, network shares, non-DrvFS paths and symlinked components are refused. |
| Names | Spaces and UTF-8 are supported. Characters Windows rejects, trailing space or dot, reserved device names and over-long names are refused. |
| No overwrite | Data goes to a hidden `.<name>.<random>.wsk-partial` file created with `O_EXCL`. That file is fsynced, re-hashed, then published with `link(2)`, which fails with `EEXIST` and never replaces. A filesystem without hard links **fails closed**. There is no rename fallback. |
| Verification | Checked against the source SHA-256: the temporary copy, the published file read back through DrvFS, and, when `powershell.exe` is reachable, a native Windows `Get-FileHash`. With `--windows-hash require`, missing PowerShell is a failure. With `auto`, the receipt records `skipped-unavailable`. |
| Cleanup | The temporary inode stays open as a read-only pin for the whole run. Rollback removes the temporary or published name only if that name still points to the pinned inode. A file swapped in by someone else is never deleted. |
| Result | Exit 0 and `"status": "staged"` only after every enabled check matched. Any failure prints `"status": "failed"` with an error and exits 1. |

Receipt fields: `source.{path,bytes,sha256}`,
`destination.{windows_path,wsl_path,bytes,sha256_readback,windows_hash}`,
`publish`, `overwrite: false`, `network: false`, `finished_at`.

## Last hop to ChatGPT

The receipt's `windows_path` is the useful end of this bridge. Getting the
file into ChatGPT is a separate, authorized step:

- If the environment can materialize the file (for example, the ChatGPT
  desktop app's file picker, an authorized upload, or the Library), the
  operator or the authorized connector delivers it from `windows_path`.
- A WSL process does **not** upload to ChatGPT by itself. This tool never
  sends anything over the network and does not create, read or change
  credentials. Do not improvise a public URL or a Library entry.
- If no authorized delivery path is available, the verified Windows path plus
  the receipt is the deliverable.

Verified for small explicit text only (#59, 2026-12-23): one 87-byte synthetic
UTF-8 file was staged to an unsynced private local `%TEMP%` folder and verified
there with native Windows SHA-256. An authorized connector then read the exact
short text, materialized it with the same SHA-256 and uploaded it to the private
Library. Re-materializing the pinned version matched the original byte for byte
(`cmp`), and the conversation accepted it as an attachment. For a similar small
text artifact, compare the SHA-256 at each hop with the receipt. This does not
establish binary, large-file or unattended delivery and adds no uploader. Hand
any other artifact over manually from `windows_path`.

## Tests

Deterministic contracts run in `make test-pkc`
(`tests/python/test_wsl_windows_stage.py`). The real WSL to Windows test
writes synthetic text into its own folder under Windows `%TEMP%` (NTFS),
requires native `Get-FileHash`, confirms that a second run refuses to
overwrite, and removes only that folder. It runs only when explicitly
enabled:

```bash
WSK_REAL_WINDOWS_STAGE=1 nix develop -c python3 -m pytest tests/python/test_wsl_windows_stage.py -q
```
