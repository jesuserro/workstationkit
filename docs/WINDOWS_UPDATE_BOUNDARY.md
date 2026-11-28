# Windows update boundary

Home Manager configures the Linux user profile; it does not own Windows packages. `make update-windows` invokes the repository's WSL-to-PowerShell boundary and uses native WinGet discovery and upgrade commands.

```bash
make update-windows
```

The PowerShell implementation captures exit codes and output, parses WinGet tables, and applies the normal upgrade pass followed by the explicit include-unknown pass. It does not route through a second workstation updater.

Keep Windows mutations explicit and interactive. Tests may validate parsing and command construction, but they must not fake a successful physical Windows update.

## Installer-technology mismatches (0x8A15008E)

When WinGet exits `-1978335090` (`0x8A15008E` UPDATE_INSTALL_TECHNOLOGY_MISMATCH), the installed build uses a different installer technology than the candidate and no in-place upgrade exists (observed 2026-11-28: Logitech.OptionsPlus 2.9.1013853 → 3.0.1024647, Spanish-locale installer). The updater classifies this as an actionable permanent incompatibility: it preserves the honest FAIL row, excludes the package from automated retry plans, and never uninstalls or reinstalls. The only resolution is the documented human migration (backup settings; uninstall/install the exact id with a version check) in [WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md](WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md).
