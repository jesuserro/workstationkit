# Explicitly invoked Windows-owned WSL update stage. Never reboots or shuts down WSL.
[CmdletBinding()]
param([switch]$Run)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
if (-not $Run) { throw "Usage: manual-wsl.ps1 -Run" }

function Get-WslVersionFromText {
  param([string]$Text)
  $match = [regex]::Match(($Text -replace "`0", ""), '\b\d+\.\d+(?:\.\d+){0,2}\b')
  if ($match.Success) { return $match.Value }
  return ""
}

function Write-WslEvent {
  param([string]$State,[string]$Item,[string]$Before,[string]$After,[string]$Message)
  $values = @($State, $Item, $Before, $After, $Message) | ForEach-Object { ([string]$_) -replace "(`r`n|`r|`n|`t)", " " }
  [Console]::Out.WriteLine("@@MAINT@@`t" + ($values -join "`t"))
}

$wsl = Join-Path $env:WINDIR "System32\wsl.exe"
if (-not (Test-Path -LiteralPath $wsl)) {
  Write-WslEvent "FAIL" "WSL" "unknown/not verified" "unknown/not verified" "wsl.exe not found; exit=127"
  exit 127
}
$beforeOutput = (& $wsl --version 2>&1 | Out-String) -replace "`0", ""
$beforeCode = $LASTEXITCODE
$before = if ($beforeCode -eq 0) { Get-WslVersionFromText $beforeOutput } else { "" }
Write-WslEvent "RUNNING" "WSL status" "" "" "checking Windows-owned WSL update"
& $wsl --status
$statusCode = $LASTEXITCODE
$updateLines = @(& $wsl --update 2>&1 | ForEach-Object {
  $line = ([string]$_) -replace "`0", ""
  [Console]::Out.WriteLine($line)
  $line
})
$updateOutput = $updateLines -join [Environment]::NewLine
$updateCode = $LASTEXITCODE
$afterOutput = (& $wsl --version 2>&1 | Out-String) -replace "`0", ""
$afterCode = $LASTEXITCODE
$after = if ($afterCode -eq 0) { Get-WslVersionFromText $afterOutput } else { "" }
if (($statusCode -ne 0) -or ($updateCode -ne 0) -or ($afterCode -ne 0)) {
  $beforeValue = if ($before) { $before } else { "unknown/not verified" }
  Write-WslEvent "FAIL" "WSL" $beforeValue "unknown/not verified" "status_exit=$statusCode update_exit=$updateCode verify_exit=$afterCode"
  if ($updateCode -ne 0) { exit $updateCode }
  exit 1
}
$beforeValue = if ($before) { $before } else { "unknown/not verified" }
$afterValue = if ($after) { $after } else { "unknown/not verified" }
if ($updateOutput -match '(?i)restart|reboot|shutdown|reinici|cerrar.*WSL') {
  Write-WslEvent "RESTART_REQUIRED" "WSL" $beforeValue $afterValue "update completed; run wsl --shutdown later if appropriate"
} elseif ($before -and $after -and ($before -ne $after)) {
  Write-WslEvent "UPDATED" "WSL" $before $after "versions verified with wsl --version"
} elseif ($before -and $after) {
  Write-WslEvent "UNCHANGED" "WSL" $before $after "already current"
} else {
  Write-WslEvent "WARN" "WSL" "unknown/not verified" "unknown/not verified" "update completed but versions could not be verified"
}
if ($updateOutput -match '(?i)restart|reboot|shutdown|reinici|cerrar.*WSL') {
  Write-WslEvent "RESTART_REQUIRED" "WSL restart assessment" "" "RESTART_REQUIRED" "explicit update output requested restart/shutdown; maintenance never performs it"
} elseif ($updateOutput -match '(?i)(most recent version|already (?:up.to.date|installed)|latest version|versi[o\u00f3]n m[a\u00e1]s reciente|ya est[a\u00e1].*actualizad)') {
  Write-WslEvent "RESTART_NOT_REQUIRED" "WSL restart assessment" "" "RESTART_NOT_REQUIRED" "updater explicitly reported an already-current installation"
} else {
  Write-WslEvent "RESTART_UNKNOWN" "WSL restart assessment" "" "RESTART_UNKNOWN" "update output did not prove restart required or not required; no shutdown attempted"
}
