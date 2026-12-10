# HOME ThinkPad WSL resource profile

The HOME ThinkPad baseline has 64 GB RAM and 14 logical CPUs. The opt-in
profile caps the WSL 2 VM at 32 GB and 10 processors, sets 8 GB of swap,
and keeps localhost forwarding enabled. It sets gradual memory reclamation
and enables sparse VHDs for newly created virtual disks. The Linux drop-in
sets `vm.swappiness=10`. The WSL VM limits apply to all WSL 2 distributions
on the selected Windows host. Configuration details are in the
[WSL settings reference](https://learn.microsoft.com/en-us/windows/wsl/wsl-config).

The operator already verified these settings after a HOME reboot. The files
in this checkout reproduce that baseline. This workflow is manual and has
no Home Manager activation or office profile wiring.

## Plan, apply and roll back

On the registered HOME WSL Core, set `WSK_HOME_HOST` to the hostname from
the private HOME inventory, `WSK_WINDOWS_HOME` to the mounted Windows
user-profile directory, and `WSK_RESOURCE_BACKUP` to a new private path on
the Linux filesystem outside Git and the managed directories.

```bash
python3 scripts/wsl_home_resources.py plan \
  --home-host "$WSK_HOME_HOST" --windows-home "$WSK_WINDOWS_HOME" \
  --sysctl-dir /etc/sysctl.d --backup "$WSK_RESOURCE_BACKUP"
```

The plan lists paths only. Review it and use the same arguments with
`apply` to persist the files. The process must have write access to the
destinations it needs to change. To manage the Windows file alone, omit
`--sysctl-dir`. An operator with the appropriate Linux permissions can
install the tracked
[drop-in](../../config/wsl/home/90-local-wsl-memory.conf) separately after
reviewing any existing file at that path. The script will accept an
identical drop-in and reject a conflicting one.

The Windows edit keeps unrelated keys, sections, and comments. An absent
networking mode uses WSL's NAT default; explicit NAT is preserved.
The profile removes `[experimental] hostAddressLoopback` under NAT and
rejects other networking modes, duplicate sections or keys, and ambiguous
managed values. A second apply with identical settings and a fresh backup
path makes no writes.

To undo a recorded apply, use `rollback` with the same arguments and the
original backup path. It restores the original file bytes or removes a
file the apply created. Rollback refuses when a managed file has changed
since that apply. For a separately installed Linux drop-in, use the
operator's original backup or remove the file if the operator created it.

The workflow writes files only. At the operator's next scheduled WSL
restart, verify the VM settings and run `sysctl -n vm.swappiness` in the
selected distribution.
