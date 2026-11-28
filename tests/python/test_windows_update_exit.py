"""Exercise the production updater tail with fixture-only native command results."""

from pathlib import Path

import pytest
from test_workstation_docker import powershell

ROOT = Path(__file__).resolve().parents[2]
UPDATER = ROOT / "scripts/update/update-windows.ps1"


@pytest.mark.parametrize(
    "failure",
    [
        "package",
        "source",
        "discovery",
        "installed",
        "unknown",
        "empty",
        "no-upgrades",
        "unverified",
    ],
)
def test_updater_process_exit(tmp_path, failure):
    source = UPDATER.read_text()
    if failure in ("package", "unverified"):
        # Existing native presentation fixture includes an actual FAIL result row.
        source = source.replace(
            "if ($SelfTestWinGetPresentationWarnings) {", "if ($true) {"
        )
        if failure == "unverified":
            source = source.replace(
                '"" "FAIL" 1618 2 $failedLog', '"" "WARN" 0 2 $failedLog'
            )
    else:
        boundary = source.rindex('Write-Verbose "Run directory: $RunDir"')
        stubs = r"""
function winget {}
function Invoke-NativeCaptured {
  param($LogName, $FileName, $NativeArguments, $OutputEncoding)
  $code = 0
  if ('FAILURE' -eq 'source' -and $LogName -eq 'windows-winget-source.log') { $code = 17 }
  if ('FAILURE' -eq 'discovery' -and $LogName -eq 'windows-winget-list.log') { $code = 42 }
  if ('FAILURE' -eq 'installed' -and $LogName -eq 'windows-winget-list-installed.log') { $code = 42 }
  if ('FAILURE' -eq 'unknown' -and $LogName -eq 'windows-winget-list-include-unknown.log') { $code = 42 }
  if ('FAILURE' -eq 'no-upgrades' -and $NativeArguments[0] -eq 'upgrade') { $code = -1978335189 }
  [pscustomobject]@{ExitCode=$code; Content=''; Elapsed=0; LogPath=$LogName}
}
""".replace("FAILURE", failure)
        source = source[:boundary] + stubs + source[boundary:]
    # The helper prepends encoding setup; remove the advanced-script param block.
    source = (
        "$RunDir = $PSScriptRoot\n$SkipWsl = $true\n"
        + source[source.index("$ErrorActionPreference") :]
    )
    result = powershell(source, tmp_path)
    assert result.returncode == (
        0 if failure in ("empty", "no-upgrades", "unverified") else 1
    ), result.stdout + result.stderr
    if failure in ("discovery", "installed", "unknown"):
        assert "no packages to upgrade" not in result.stdout
    if failure == "unverified":
        assert "WinGet: WARN" in result.stdout
        assert "WinGet: FAIL" not in result.stdout
    if failure == "package":
        assert "FAIL (exit=1)" in result.stdout
