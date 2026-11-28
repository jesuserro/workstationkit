# Explicit read-only observation. Never dot-source the mutating updater.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ResultsPath)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Get-ChatGptVerification {
  param([string]$Path)
  $rows = @(Import-Csv -LiteralPath $Path -Delimiter "`t" -Encoding UTF8 -ErrorAction Stop)
  if ($rows.Count -eq 0) { throw "Empty WinGet results TSV" }
  foreach ($column in @("package_id", "status", "exit_code", "version_target")) {
    if ($column -notin $rows[0].PSObject.Properties.Name) { throw "Incompatible WinGet results TSV" }
  }
  $matches = @($rows | Where-Object { $_.package_id -eq "OpenAI.ChatGPT" })
  if ($matches.Count -ne 1) { throw "Expected exactly one OpenAI.ChatGPT result; refusing ambiguous evidence" }
  $row = $matches[0]
  $result = [ordered]@{
    package_id = "OpenAI.ChatGPT"
    original_status = $row.status
    installer_exit = $row.exit_code
    target = $row.version_target
    observed = "unknown/not verified"
    verification = "PENDING_VERIFICATION"
    source = "current-user Appx registration (offline)"
    reason = ""
  }
  # Never relabel an installer failure as a successful update, even if a later
  # observation could match. This command does not rewrite historical evidence.
  if ($row.status -eq "FAIL" -or ($row.exit_code -match '^-?\d+$' -and [long]$row.exit_code -ne 0)) {
    $result.verification = "FAILED"
    $result.reason = "Original installer failed; inspect the original log"
    return [pscustomobject]$result
  }
  if ($row.status -notin @("OK", "WARN") -or $row.exit_code -ne "0" -or
      $row.version_target -notmatch '^\d+\.\d+\.\d+\.\d+$') {
    $result.reason = "No successful installer/valid MSIX target evidence"
    return [pscustomobject]$result
  }
  try {
    # WinGet OpenAI.ChatGPT uses this MSIX family. Deliberately exclude the
    # legacy OpenAI.ChatGPT-Desktop package and unrelated publisher identities.
    $packages = @(Get-AppxPackage -Name "OpenAI.Codex" -ErrorAction Stop | Where-Object {
      $_.Name -eq "OpenAI.Codex" -and $_.PackageFamilyName -eq "OpenAI.Codex_2p2nqsd0c76g0"
    })
    if ($packages.Count -ne 1 -or "$($packages[0].Version)" -notmatch '^\d+\.\d+\.\d+\.\d+$') {
      $result.reason = "Exact package identity/version absent or ambiguous"
    } else {
      $package = $packages[0]
      $result.observed = [string]$package.Version
      if ([version]$result.observed -eq [version]$row.version_target -and
          "$($package.Status)" -eq "Ok" -and -not $package.IsPartiallyStaged) {
        $result.verification = "CONFIRMED"
        $result.reason = "Registered package matches the attempted target; app restart/runtime itself was not observed"
      } else {
        $result.reason = "Target not confirmed or package unhealthy; restart manually if requested, then reverify"
      }
    }
  } catch {
    # Do not print exception payloads containing host paths or other app data.
    $result.reason = "Local package query unavailable; no update inferred"
  }
  return [pscustomobject]$result
}

try {
  $result = Get-ChatGptVerification $ResultsPath
  $result | ConvertTo-Json -Compress
  if ($result.verification -eq "CONFIRMED") { exit 0 }
  if ($result.verification -eq "FAILED") { exit 1 }
  exit 2
} catch {
  Write-Output '{"verification":"PENDING_VERIFICATION","reason":"Missing, incompatible or ambiguous WinGet TSV; no host action performed"}'
  exit 2
}
