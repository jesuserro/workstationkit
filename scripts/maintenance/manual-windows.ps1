# WorkstationKit manually invoked Windows+WSL workstation maintenance.
# No scheduled task registration, cron, background timer or privileged service.
[CmdletBinding()]
param(
  [switch]$Run,[switch]$Status,[switch]$DryRun,[switch]$Report,
  [switch]$Simulate,[switch]$Color,[switch]$Hyperlinks,[switch]$FullOutput,
  [ValidateSet("success", "no-change", "localized-unknown", "partial-failure", "winget-missing", "winget-source-failure")][string]$Scenario = "success",
  [string]$FixtureRoot = "",
  [string]$StateRoot = "",
  [int]$HeartbeatIntervalSeconds = 15
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$state = if ($StateRoot) { $StateRoot } elseif ($env:LOCALAPPDATA) {
  Join-Path $env:LOCALAPPDATA "dotfiles\maintenance"
} else {
  Join-Path ([System.IO.Path]::GetTempPath()) "dotfiles\maintenance"
}
$wsl = Join-Path $env:WINDIR "System32\wsl.exe"
# The WSL-side checkout is resolved inside WSL at call time: canonical WORKSTATIONKIT_ROOT, then
# ~/workstationkit, then the pre-cutover ~/dotfiles (docs/WORKSTATION_CUTOVER.md). The stage
# script name arrives as $0 so the same resolver serves every stage; no home path is probed here.
$wslRootResolver = 'r="${WORKSTATIONKIT_ROOT:-/home/jesus/workstationkit}"; [ -d "$r" ] || r=/home/jesus/dotfiles; exec /bin/bash "$r/scripts/maintenance/$0" "$@"'
$aptScript = "manual-apt.sh"
$nixScript = "manual-linux.sh"
$repoRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$winUpdater = Join-Path $repoRoot "scripts\update\update-windows.ps1"
$wslUpdater = Join-Path $PSScriptRoot "manual-wsl.ps1"
$fixtureEmitter = Join-Path $PSScriptRoot "simulate-stage.ps1"
$latestStatus = Join-Path $state "latest-manual-status.json"
$latestReport = Join-Path $state "latest-maintenance-report.txt"
$script:Events = New-Object 'System.Collections.Generic.List[object]'
$script:Stages = New-Object 'System.Collections.Generic.List[object]'
$script:UseColor = ($Color -or (-not [Console]::IsOutputRedirected)) -and
  [string]::IsNullOrEmpty($env:NO_COLOR) -and ($env:TERM -ne "dumb")
# OSC 8 links only when the Makefile saw an interactive terminal.
$script:UseHyperlinks = $Hyperlinks -and ($env:TERM -ne "dumb") -and [string]::IsNullOrEmpty($env:DOTFILES_NO_HYPERLINKS)
# Compact terminal by default: stage chatter goes to the per-stage log only.
$script:FullOutput = $FullOutput -or ($env:DOTFILES_MAINTENANCE_FULL_OUTPUT -eq "1")
$script:ToolingLinks = @{}
$heartbeatSeconds = [Math]::Max(1, $HeartbeatIntervalSeconds)
if ($env:DOTFILES_MAINTENANCE_HEARTBEAT_SECONDS -match '^\d+$') {
  $heartbeatSeconds = [Math]::Max(1, [int]$env:DOTFILES_MAINTENANCE_HEARTBEAT_SECONDS)
}

function Write-MaintenanceLine {
  param([string]$Text)
  [Console]::Out.WriteLine($Text)
}

function Write-StateLine {
  param([string]$State, [string]$Message)
  $prefix = switch ($State) {
    "PASS" { ([char]::ConvertFromUtf32(0x2705) + " PASS") }
    "WARN" { ([char]::ConvertFromUtf32(0x26A0) + [char]::ConvertFromUtf32(0xFE0F) + " WARN") }
    "FAIL" { ([char]::ConvertFromUtf32(0x274C) + " FAIL") }
    default { $State }
  }
  $line = "[{0}] {1}  {2}" -f (Get-Date).ToString("HH:mm:ss"), $prefix, $Message
  if (-not $script:UseColor) { Write-MaintenanceLine $line; return }
  $esc = [char]27
  $color = switch ($State) {
    "PASS" { "${esc}[32m" }
    "WARN" { "${esc}[33m" }
    "FAIL" { "${esc}[31m" }
    { $_ -in @("START", "RUNNING") } { "${esc}[36m" }
    default { "" }
  }
  Write-MaintenanceLine ("{0}{1}{2}[0m" -f $color, $line, $esc)
}

function Get-CleanText {
  param([AllowNull()][object]$Value)
  if ($null -eq $Value) { return "" }
  $text = [string]$Value
  $text = $text -replace "`e\[[0-9;?]*[ -/]*[@-~]", ""
  $text = $text -replace "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", ""
  $text = $text -replace "(?i)ghs_[A-Za-z0-9._-]{36,}", "<redacted-token>"
  $text = $text -replace "(?i)\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]+", "<redacted-token>"
  $text = $text -replace "(?i)\b(Bearer|token)\s+[A-Za-z0-9._~+/=-]+", '$1 <redacted>'
  $text = $text -replace "(?i)[A-Z]:\\Users\\[^\\\s]+", "%USERPROFILE%"
  $text = $text -replace "/home/[^/\s]+", "~"
  return ($text -replace "(`r`n|`r|`n|`t)+", " ").Trim()
}

function Get-SafeLogPath {
  param([string]$Path, [string]$RunDirectory)
  if (-not $Path) { return "" }
  if ($RunDirectory -and $Path.StartsWith($RunDirectory, [System.StringComparison]::OrdinalIgnoreCase)) {
    $relative = $Path.Substring($RunDirectory.Length).TrimStart('\', '/')
    if (-not $relative) { return "<run>" }
    return "<run>/$($relative -replace '\\', '/')"
  }
  return Get-CleanText $Path
}

# Lines that must stay visible even in compact mode. Everything else is kept
# verbatim in the stage log; failed stages also replay their hidden tail.
function Test-ImportantStageLine {
  param([string]$Text)
  return ($Text -cmatch '^(E|W|Err):|^(WARN|ERROR|FAIL|CRITICAL|BLOCKED)\b') -or
    ($Text -match '(?i)\b(error|errors|failed|failure|fatal|critical|denied|blocked|warning|cannot|unable to)\b')
}

function Get-SafeLinkValue {
  param([AllowNull()][string]$Value)
  if ($null -eq $Value) { return "" }
  return ($Value -replace "[\x00-\x1f\x7f]", "").Trim()
}

function Add-MaintenanceEvent {
  param(
    [string]$Phase,[string]$State,[string]$Item,
    [string]$Before = "",[string]$After = "",[string]$Message = "",[string]$LogPath = ""
  )
  $stateName = $State.ToUpperInvariant()
  if ($stateName -eq "RUNNING") {
    Write-StateLine "RUNNING" ("{0} - {1}" -f $Phase, (Get-CleanText $Message))
    return
  }
  $event = [pscustomobject]@{
    Phase=$Phase; State=$stateName; Item=(Get-CleanText $Item)
    Before=(Get-CleanText $Before); After=(Get-CleanText $After)
    Message=(Get-CleanText $Message); LogPath=$LogPath
  }
  [void]$script:Events.Add($event)
  $transition = if ($event.Before -and $event.After) {
    "{0} -> {1}" -f $event.Before, $event.After
  } elseif ($event.After) { $event.After } else { $event.Before }
  $detail = @($stateName, $event.Item, $transition, $event.Message) | Where-Object { $_ }
  $displayState = switch ($stateName) {
    { $_ -in @("UPDATED", "UNCHANGED", "VALIDATED", "ACTIVATED", "CHECKED", "FROZEN", "PHASED") } { "PASS"; break }
    { $_ -in @("WARN", "HELD", "CANDIDATE", "RESTART_REQUIRED", "RESTART_UNKNOWN") } { "WARN"; break }
    "FAIL" { "FAIL"; break }
    "SKIPPED" { "SKIPPED"; break }
    default { "PASS" }
  }
  Write-StateLine $displayState ("{0} - {1}" -f $Phase, ($detail -join " | "))
}

function Add-MarkerLine {
  param([string]$Phase,[string]$Line,[string]$LogPath)
  if (-not $Line.StartsWith("@@MAINT@@`t")) { return $false }
  $parts = $Line -split "`t", 6
  if ($parts.Count -lt 3) {
    Add-MaintenanceEvent $Phase "WARN" "malformed evidence" "" "unknown/not verified" "see stage log" $LogPath
    return $true
  }
  $before = if ($parts.Count -gt 3) { $parts[3] } else { "" }
  $after = if ($parts.Count -gt 4) { $parts[4] } else { "" }
  $message = if ($parts.Count -gt 5) { $parts[5] } else { "" }
  Add-MaintenanceEvent $Phase $parts[1] $parts[2] $before $after $message $LogPath
  return $true
}

function Join-NativeArguments {
  param([string[]]$NativeArguments)
  $quoted = @()
  foreach ($arg in $NativeArguments) {
    if ($arg -match '[\s"]') {
      $quoted += '"' + ($arg -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
    } else { $quoted += $arg }
  }
  return ($quoted -join ' ')
}

function Invoke-Stage {
  param(
    [int]$Index,[int]$Total,[string]$Name,[string]$Executable,
    [string[]]$Arguments,[string]$RunDirectory,[bool]$DeferFinalStatus = $false
  )
  $slug = (($Name -replace '[^A-Za-z0-9]+', '-').Trim('-')).ToLowerInvariant()
  $log = Join-Path $RunDirectory "$slug.log"
  Write-MaintenanceLine ""
  Write-MaintenanceLine ("[{0}/{1}] {2}" -f $Index, $Total, $Name)
  Write-StateLine "START" ("{0} | log={1}" -f $Name, (Get-SafeLogPath $log $RunDirectory))
  $watch = [System.Diagnostics.Stopwatch]::StartNew()
  $code = $null
  $process = $null
  $writer = $null
  $hiddenCount = 0
  $activePackage = ""
  $hiddenTail = New-Object 'System.Collections.Generic.Queue[string]'
  try {
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $Executable
    $psi.Arguments = Join-NativeArguments $Arguments
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $psi.StandardErrorEncoding = [System.Text.UTF8Encoding]::new($false)
    $psi.CreateNoWindow = $true
    $writer = [System.IO.StreamWriter]::new($log, $false, $script:Utf8NoBom)
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi
    [void]$process.Start()
    $stdoutDone = $false
    $stderrDone = $false
    $stdoutTask = $process.StandardOutput.ReadLineAsync()
    $stderrTask = $process.StandardError.ReadLineAsync()
    $nextHeartbeat = $heartbeatSeconds
    while ((-not $stdoutDone) -or (-not $stderrDone)) {
      $activeTasks = @()
      if (-not $stdoutDone) { $activeTasks += $stdoutTask }
      if (-not $stderrDone) { $activeTasks += $stderrTask }
      if ($activeTasks.Count -eq 0) { break }
      [void][System.Threading.Tasks.Task]::WaitAny([System.Threading.Tasks.Task[]]$activeTasks, 200)
      if ((-not $stdoutDone) -and $stdoutTask.IsCompleted) {
        $line = $stdoutTask.Result
        if ($null -eq $line) { $stdoutDone = $true } else {
          $writer.WriteLine($line); $writer.Flush()
          if ($Name -eq "WinGet" -and $line.StartsWith("@@WINGET_PROGRESS@@`t")) {
            # Only show structured plan metadata. Arbitrary installer text stays
            # in the stage log and cannot become progress output.
            $parts = $line -split "`t", 5
            if ($parts.Count -eq 5) {
              $label = Get-CleanText $parts[1]
              $id = Get-CleanText $parts[2]
              $before = Get-CleanText $parts[3]
              $after = Get-CleanText $parts[4]
              if ($label -and $id -and $before -and $after) {
                $activePackage = "{0} [{1}] {2} -> {3}" -f $label, $id, $before, $after
                Write-StateLine "RUNNING" ("WinGet - updating {0}" -f $activePackage)
              }
            }
          } elseif ($line -match '^(TOOLING_[A-Z_]+)=(.*)$') {
            $script:ToolingLinks[$Matches[1]] = Get-SafeLinkValue $Matches[2]
          } elseif (-not (Add-MarkerLine $Name $line $log)) {
            $visible = Get-CleanText $line
            if ($visible -and ($script:FullOutput -or (Test-ImportantStageLine $visible))) {
              Write-MaintenanceLine ("[{0}] {1}" -f $Name, $visible)
            } elseif ($visible) {
              $hiddenCount++
              $hiddenTail.Enqueue($visible)
              if ($hiddenTail.Count -gt 15) { [void]$hiddenTail.Dequeue() }
            }
          }
          $stdoutTask = $process.StandardOutput.ReadLineAsync()
        }
      }
      if ((-not $stderrDone) -and $stderrTask.IsCompleted) {
        $line = $stderrTask.Result
        if ($null -eq $line) { $stderrDone = $true } else {
          $writer.WriteLine("[stderr] $line"); $writer.Flush()
          if (-not (Add-MarkerLine $Name $line $log)) {
            $visible = Get-CleanText $line
            if ($visible) { Write-MaintenanceLine ("[{0} stderr] {1}" -f $Name, $visible) }
          }
          $stderrTask = $process.StandardError.ReadLineAsync()
        }
      }
      if ($watch.Elapsed.TotalSeconds -ge $nextHeartbeat) {
        $active = if ($Name -eq "WinGet" -and $activePackage) { " | active=$activePackage" } else { "" }
        Write-StateLine "RUNNING" ("{0} | elapsed={1}s{2}" -f $Name, [int]$watch.Elapsed.TotalSeconds, $active)
        $nextHeartbeat += $heartbeatSeconds
      }
    }
    $process.WaitForExit()
    $code = [int]$process.ExitCode
  } catch {
    $code = 126
    $reason = Get-CleanText $_.Exception.Message
    if ($null -ne $writer) { $writer.WriteLine("ERROR: $reason"); $writer.Flush() }
    Add-MaintenanceEvent $Name "FAIL" "manager command" "" "unknown/not verified" "exit=$code; $reason" $log
  } finally {
    $watch.Stop()
    if ($null -ne $writer) { $writer.Dispose() }
    if ($null -ne $process) { $process.Dispose() }
  }
  if ($hiddenCount -gt 0) {
    if (($null -eq $code) -or ($code -ne 0)) {
      Write-MaintenanceLine ("[{0}] last {1} of {2} hidden detail lines:" -f $Name, $hiddenTail.Count, $hiddenCount)
      foreach ($tail in $hiddenTail) { Write-MaintenanceLine ("[{0}]   {1}" -f $Name, $tail) }
    } else {
      Write-MaintenanceLine ("[{0}] {1} detail lines kept in log={2}" -f $Name, $hiddenCount, (Get-SafeLogPath $log $RunDirectory))
    }
  }
  $declaredSkip = ($code -eq 75) -and (@($script:Events | Where-Object { $_.Phase -eq $Name -and $_.State -eq "SKIPPED" }).Count -gt 0)
  if ((($null -eq $code) -or ($code -ne 0)) -and (-not $declaredSkip)) {
    $exitValue = if ($null -eq $code) { "unknown" } else { [string]$code }
    Add-MaintenanceEvent $Name "FAIL" "manager command" "" "unknown/not verified" ("exit={0}; inspect {1}" -f $exitValue, (Get-SafeLogPath $log $RunDirectory)) $log
  }
  $phaseEvents = @($script:Events | Where-Object { $_.Phase -eq $Name })
  $result = if ($declaredSkip) {
    "SKIPPED"
  } elseif (($code -ne 0) -or ($phaseEvents.State -contains "FAIL")) {
    "FAIL"
  } elseif (@($phaseEvents | Where-Object { $_.State -in @("WARN", "HELD", "CANDIDATE", "RESTART_REQUIRED", "RESTART_UNKNOWN") }).Count -gt 0) {
    "WARN"
  } elseif (($phaseEvents.Count -gt 0) -and (@($phaseEvents | Where-Object { $_.State -ne "SKIPPED" }).Count -eq 0)) {
    "SKIPPED"
  } else { "PASS" }
  $elapsed = [Math]::Max(0, [int][Math]::Floor($watch.Elapsed.TotalSeconds))
  $stage = [pscustomobject]@{ Name=$Name; Result=$result; ExitCode=$code; ElapsedSeconds=$elapsed; LogPath=$log }
  [void]$script:Stages.Add($stage)
  if ($DeferFinalStatus) {
    Write-StateLine "RUNNING" ("{0} command completed; reconciling verified package evidence" -f $Name)
  } else {
    Write-StateLine $result ("{0} | elapsed={1}s | exit={2} | log={3}" -f $Name, $elapsed, $code, (Get-SafeLogPath $log $RunDirectory))
  }
  return $stage
}

function Update-StageResultFromEvidence {
  param([object]$Stage,[string]$RunDirectory)
  $phaseEvents = @($script:Events | Where-Object { $_.Phase -eq $Stage.Name })
  if ($phaseEvents.State -contains "FAIL") {
    $Stage.Result = "FAIL"
  } elseif (($Stage.Result -eq "PASS") -and (@($phaseEvents | Where-Object { $_.State -in @("WARN", "HELD", "CANDIDATE", "RESTART_REQUIRED", "RESTART_UNKNOWN") }).Count -gt 0)) {
    $Stage.Result = "WARN"
  }
  Write-StateLine $Stage.Result ("{0} | elapsed={1}s | exit={2} | log={3}" -f $Stage.Name, $Stage.ElapsedSeconds, $Stage.ExitCode, (Get-SafeLogPath $Stage.LogPath $RunDirectory))
}

function Import-WinGetEvidence {
  param([string]$WinGetRunDirectory,[string]$RunDirectory)
  $commandResultFile = Join-Path $WinGetRunDirectory "windows-results.tsv"
  $resultFile = Join-Path $WinGetRunDirectory "windows-winget-results.tsv"
  $inventoryFile = Join-Path $WinGetRunDirectory "windows-winget-inventory.tsv"
  $commandRows = if (Test-Path $commandResultFile) {
    @(Import-Csv -LiteralPath $commandResultFile -Delimiter "`t" -Header "status", "area", "name", "message" | Where-Object {
      -not [string]::IsNullOrWhiteSpace($_.status)
    })
  } else { @() }
  $commandIssues = @($commandRows | Where-Object {
    ($_.status -match '^(WARN|FAIL|INCIDENT)$') -and
    ($_.name -in @("WinGet", "WinGet sources", "WinGet packages", "WinGet package details"))
  })
  $verifiedEmptyPlan = @($commandRows | Where-Object {
    ($_.status -eq "OK") -and ($_.name -eq "WinGet packages") -and ($_.message -match '(?i)no packages to upgrade')
  }).Count -gt 0
  $commandEvidenceLog = Get-SafeLogPath $commandResultFile $RunDirectory
  foreach ($row in $commandIssues) {
    $stateName = if ($row.status -match '^(FAIL|INCIDENT)$') { "FAIL" } else { "WARN" }
    Add-MaintenanceEvent "WinGet" $stateName $row.name "" "unknown/not verified" ("{0}; evidence={1}" -f (Get-CleanText $row.message), $commandEvidenceLog) $commandResultFile
  }
  $rows = if (Test-Path $resultFile) { @(Import-Csv -LiteralPath $resultFile -Delimiter "`t") } else { @() }
  foreach ($row in $rows) {
    $before = Get-CleanText $row.version_before
    $after = Get-CleanText $row.version_after
    $target = Get-CleanText $row.version_target
    $item = if ($row.package_name) { "$($row.package_name) [$($row.package_id)]" } else { $row.package_id }
    $safeLog = Get-SafeLogPath ([string]$row.log_path) $RunDirectory
    if ($row.status -eq "OK") {
      if ($before -and $after) {
        $stateName = if ($before -eq $after) { "UNCHANGED" } else { "UPDATED" }
        Add-MaintenanceEvent "WinGet" $stateName $item $before $after "verified post-install; log=$safeLog" $row.log_path
      } else {
        Add-MaintenanceEvent "WinGet" "WARN" $item $before "unknown/not verified" "upgrade returned success but post-version was not proven; log=$safeLog" $row.log_path
      }
    } elseif ($row.status -eq "HOLD") {
      # Intentional pin (e.g. PowerShell MSI 7.6 -> MSIX-only 7.7): visible, never an error.
      $known = if ($row.message -match 'MSIX') { "known MSI->MSIX migration hold" } else { "intentional hold" }
      $verifiedAfter = if ($after) { $after } else { $before }
      Add-MaintenanceEvent "WinGet" "HELD" $item $before $verifiedAfter ("{0}; candidate={1} not applied; not an error; log={2}" -f $known, $target, $safeLog) $row.log_path
    } else {
      $stateName = if ($row.status -eq "FAIL") { "FAIL" } else { "WARN" }
      $verificationNote = if ($row.status -eq "WARN" -and "$($row.exit_code)" -eq "0") {
        if ($row.package_id -eq "OpenAI.ChatGPT") {
          "PENDING_VERIFICATION (installer succeeded; update not confirmed); after manually restarting ChatGPT use make maintenance-reverify-chatgpt WINGET_RESULTS=<TSV>; "
        } else { "PENDING_VERIFICATION (installer succeeded; update not confirmed); " }
      } else { "" }
      $verifiedAfter = if ($after) { $after } else { "unknown/not verified" }
      $targetText = if ($target) { "target=$target; " } else { "" }
      Add-MaintenanceEvent "WinGet" $stateName $item $before $verifiedAfter ("{0}exit={1}; {2}{3}; log={4}" -f $targetText, $row.exit_code, $verificationNote, (Get-CleanText $row.message), $safeLog) $row.log_path
    }
    $restartState = if ((Get-CleanText $row.message) -match '(?i)application restart pending/required') {
      "RESTART_REQUIRED"
    } else { "RESTART_NOT_PROBED" }
    $restartNote = if ($restartState -eq "RESTART_REQUIRED") {
      "installer explicitly requested an application restart; maintenance never restarts applications"
    } else {
      "package registration was observed, but the running application/process version was not; no restart claim"
    }
    Add-MaintenanceEvent "Restart assessment" $restartState $item "" $restartState $restartNote $row.log_path
  }
  if (Test-Path $inventoryFile) {
    foreach ($row in @(Import-Csv -LiteralPath $inventoryFile -Delimiter "`t")) {
      if (($row.coverage_status -eq "unknown-version") -and ($row.update_selected -ne "true")) {
        Add-MaintenanceEvent "WinGet" "SKIPPED" "$($row.package_name) [$($row.package_id)]" $row.installed_version "unknown/not verified" "unknown available version; not selected by safety policy" $inventoryFile
      }
    }
  }
  if ($rows.Count -eq 0) {
    if (($commandIssues.Count -eq 0) -and $verifiedEmptyPlan) {
      Add-MaintenanceEvent "WinGet" "UNCHANGED" "managed packages" "" "" "no packages to upgrade"
    } elseif ($commandIssues.Count -eq 0) {
      Add-MaintenanceEvent "WinGet" "WARN" "package discovery" "" "unknown/not verified" "no verified empty-plan evidence; inspect $commandEvidenceLog" $commandResultFile
    }
  }
}

function Get-WindowsRestartAssessment {
  # Read-only pending-reboot evidence. Absence is asserted only when every
  # bounded registry query was accessible; any inaccessible source is UNKNOWN.
  $markers = @(
    @{ Path='HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'; Property='' },
    @{ Path='HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'; Property='' },
    @{ Path='HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager'; Property='PendingFileRenameOperations' }
  )
  $pending = New-Object System.Collections.ArrayList
  try {
    foreach ($marker in $markers) {
      if ($marker.Property) {
        $value = Get-ItemProperty -LiteralPath $marker.Path -ErrorAction Stop
        if ($null -ne $value.($marker.Property)) { [void]$pending.Add($marker.Property) }
      } elseif (Test-Path -LiteralPath $marker.Path -ErrorAction Stop) {
        [void]$pending.Add((Split-Path $marker.Path -Leaf))
      }
    }
  } catch {
    return [pscustomobject]@{ State='RESTART_UNKNOWN'; Message='Windows restart evidence inaccessible; no restart attempted' }
  }
  if ($pending.Count -gt 0) {
    return [pscustomobject]@{ State='RESTART_REQUIRED'; Message=("Windows pending-restart markers observed: " + ($pending -join ', ') + '; no restart attempted') }
  }
  return [pscustomobject]@{ State='RESTART_NOT_REQUIRED'; Message='all bounded Windows pending-restart markers accessible and absent' }
}

function Format-StageReportLine {
  param([object]$Stage, [string]$RunDirectory)
  $base = ("- {0}: {1} ({2}s, exit={3}, log={4})" -f $Stage.Name, $Stage.Result, $Stage.ElapsedSeconds, $Stage.ExitCode, (Get-SafeLogPath $Stage.LogPath $RunDirectory))
  if (($Stage.Name -eq "WinGet") -and ($Stage.Result -eq "FAIL") -and ("$($Stage.ExitCode)" -eq "0")) {
    return ($base + " [aggregate package FAIL; process exit=0 is not authoritative]")
  }
  return $base
}

function Test-MaintenanceReportCurrentFormat {
  param([string]$Text)
  if ([string]::IsNullOrWhiteSpace($Text)) { return $false }
  # Normalize CRLF so (?m)$ anchors do not fail on Windows line endings.
  $normalized = $Text -replace "`r`n", "`n" -replace "`r", "`n"
  # Accept legacy report markers so existing state remains readable; newly
  # generated reports use the WorkstationKit product name.
  $markers = (($normalized -match '(?m)^--- BEGIN WORKSTATIONKIT MAINTENANCE REPORT ---$') -and
              ($normalized -match '(?m)^--- END WORKSTATIONKIT MAINTENANCE REPORT ---$')) -or
             (($normalized -match '(?m)^--- BEGIN DOTFILES MAINTENANCE REPORT ---$') -and
              ($normalized -match '(?m)^--- END DOTFILES MAINTENANCE REPORT ---$'))
  return $markers -and ($normalized -match '(?m)^Summary:')
}

function Get-MaintenanceReportDisposition {
  param([string]$StateRoot)
  $reportPath = Join-Path $StateRoot "latest-maintenance-report.txt"
  $runsRoot = Join-Path $StateRoot "manual-runs"
  $hasRuns = (Test-Path -LiteralPath $runsRoot) -and (@(Get-ChildItem -LiteralPath $runsRoot -Directory -ErrorAction SilentlyContinue).Count -gt 0)
  if (-not (Test-Path -LiteralPath $reportPath)) {
    if ($hasRuns) {
      return [pscustomobject]@{
        Disposition = "legacy-incompatible"
        Detail = "manual-runs history exists but latest-maintenance-report.txt is missing or was never promoted"
      }
    }
    return [pscustomobject]@{
      Disposition = "never-run"
      Detail = "no maintenance report available"
    }
  }
  $text = [System.IO.File]::ReadAllText($reportPath)
  if (-not (Test-MaintenanceReportCurrentFormat $text)) {
    return [pscustomobject]@{
      Disposition = "legacy-incompatible"
      Detail = "latest report exists but lacks current BEGIN/END/Summary markers; not fabricated as current"
    }
  }
  $statusPath = Join-Path $StateRoot "latest-manual-status.json"
  if (Test-Path -LiteralPath $statusPath) {
    try {
      $status = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
      $phaseValues = @($status.tooling_before, $status.apt, $status.nix, $status.winget, $status.wsl, $status.firstmate, $status.tooling) | Where-Object { $_ }
      if ($phaseValues -contains "NOT_RUN") {
        return [pscustomobject]@{
          Disposition = "partial"
          Detail = "current-format report present but status JSON still lists NOT_RUN phases"
        }
      }
    } catch {
      return [pscustomobject]@{
        Disposition = "partial"
        Detail = "current-format report present but status JSON is unreadable"
      }
    }
  }
  if ($text -match '(?m)^Summary:.*FAIL=[1-9]') {
    # Complete copyable report that recorded failures remains "current", not fabricated history.
    return [pscustomobject]@{
      Disposition = "current"
      Detail = "latest report matches current format (may include FAIL stages)"
    }
  }
  return [pscustomobject]@{
    Disposition = "current"
    Detail = "latest report matches current format"
  }
}

function Write-MaintenanceReport {
  param([string]$RunDirectory,[datetime]$Started,[datetime]$Finished)
  $revisionEvent = @($script:Events | Where-Object { $_.Item -eq "origin/main revision" } | Select-Object -Last 1)
  $revision = if ($revisionEvent.Count -gt 0) { $revisionEvent[0].After } else { "unknown/not verified" }
  $hostName = if ($env:COMPUTERNAME) { Get-CleanText $env:COMPUTERNAME } else { "unknown-host" }
  $lines = New-Object 'System.Collections.Generic.List[string]'
  [void]$lines.Add("--- BEGIN WORKSTATIONKIT MAINTENANCE REPORT ---")
  [void]$lines.Add(("WORKSTATIONKIT MAINTENANCE | {0} | host={1} | profile=home-wsl | approved_git={2}" -f $Started.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ"), $hostName, $revision))
  [void]$lines.Add(("Elapsed: {0}s" -f [int]($Finished - $Started).TotalSeconds))
  [void]$lines.Add("Phases:")
  foreach ($stage in $script:Stages) {
    [void]$lines.Add((Format-StageReportLine $stage $RunDirectory))
  }
  $updated = @($script:Events | Where-Object { $_.State -eq "UPDATED" -and $_.Before -and $_.After -and $_.After -ne "unknown/not verified" -and $_.Before -ne "unknown/not verified" -and $_.Before -ne $_.After } | Sort-Object -Property Phase, Item, Before, After -Unique)
  [void]$lines.Add(("Verified update events ({0}):" -f $updated.Count))
  if ($updated.Count -eq 0) { [void]$lines.Add("- none") }
  foreach ($event in $updated) { [void]$lines.Add(("- {0} / {1}: {2} -> {3}" -f $event.Phase, $event.Item, $event.Before, $event.After)) }
  [void]$lines.Add("Counts: UPDATED counts deduplicated manager events, not tool versions. Observed version changes and new installations are counted separately in tooling.md; do not add these counts.")
  $deferred = @($script:Events | Where-Object { $_.State -eq "PHASED" })
  [void]$lines.Add(("Deferred, benign ({0}):" -f $deferred.Count))
  if ($deferred.Count -eq 0) { [void]$lines.Add("- none") }
  foreach ($event in $deferred) { [void]$lines.Add(("- {0} / {1}: {2} | {3}" -f $event.Phase, $event.Item, $event.After, $event.Message)) }
  $notices = @($script:Events | Where-Object { $_.State -in @("WARN", "HELD", "CANDIDATE", "RESTART_REQUIRED", "RESTART_UNKNOWN", "SKIPPED", "FAIL") })
  [void]$lines.Add(("Warnings/errors/skips ({0}):" -f $notices.Count))
  if ($notices.Count -eq 0) { [void]$lines.Add("- none") }
  foreach ($event in $notices) {
    $transition = if ($event.Before -or $event.After) { " | $($event.Before) -> $($event.After)" } else { "" }
    [void]$lines.Add(("- {0} {1} / {2}{3} | {4}" -f $event.State, $event.Phase, $event.Item, $transition, $event.Message))
  }
  $counts = @{}
  foreach ($name in @("PASS", "WARN", "FAIL", "SKIPPED")) { $counts[$name] = @($script:Stages | Where-Object { $_.Result -eq $name }).Count }
  $failedItems = @($script:Events | Where-Object { $_.State -eq "FAIL" }).Count
  $skippedItems = @($script:Events | Where-Object { $_.State -eq "SKIPPED" }).Count
  [void]$lines.Add(("Summary: PASS={0} WARN={1} FAIL={2} SKIPPED={3} UPDATED={4} FAILED_ITEMS={5} SKIPPED_ITEMS={6} DEFERRED_ITEMS={7}" -f $counts.PASS, $counts.WARN, $counts.FAIL, $counts.SKIPPED, $updated.Count, $failedItems, $skippedItems, $deferred.Count))
  if ($script:ToolingLinks["TOOLING_MD"]) {
    [void]$lines.Add("Tooling: tooling.md + tooling.html (Windows + WSL before/after) in the WSL run directory; open with make tooling-open")
  } else {
    [void]$lines.Add("Tooling: report not generated this run; see the Tooling report stage log")
  }
  [void]$lines.Add("Logs: <run>/ (local detailed logs; report sanitized for sharing)")
  [void]$lines.Add("--- END WORKSTATIONKIT MAINTENANCE REPORT ---")
  $cleanLines = @($lines | ForEach-Object { Get-CleanText $_ })
  $reportPath = Join-Path $RunDirectory "maintenance-report.txt"
  [System.IO.File]::WriteAllLines($reportPath, $cleanLines, $script:Utf8NoBom)
  $tempReport = "$latestReport.tmp.$PID"
  [System.IO.File]::WriteAllLines($tempReport, $cleanLines, $script:Utf8NoBom)
  Move-Item -Force -LiteralPath $tempReport -Destination $latestReport
  Write-MaintenanceLine ""
  $cleanLines | ForEach-Object { Write-MaintenanceLine $_ }
  return $reportPath
}

function Write-MaintenanceEventsTsv {
  param([string]$Path)
  # Sanitized evidence for the WSL-side tooling report (no re-probing).
  $rows = New-Object 'System.Collections.Generic.List[string]'
  [void]$rows.Add("phase`tstate`titem`tbefore`tafter`tmessage")
  foreach ($event in $script:Events) {
    [void]$rows.Add((@($event.Phase, $event.State, $event.Item, $event.Before, $event.After, $event.Message) | ForEach-Object { Get-CleanText $_ }) -join "`t")
  }
  [System.IO.File]::WriteAllLines($Path, $rows, $script:Utf8NoBom)
}

function Write-ToolingLinkBlock {
  $url = $script:ToolingLinks["TOOLING_URL"]
  if ($url -notmatch '^file://[^\s]+$') { $url = "" }
  Write-MaintenanceLine ""
  if (-not $url) {
    Write-MaintenanceLine "Tooling report: not generated this run (see Tooling report stage log)."
    Write-MaintenanceLine "  Fallback: make tooling-open  (opens the latest existing report; no re-probe)"
    return
  }
  $label = if ($script:ToolingLinks["TOOLING_HTML_WINDOWS"]) { $script:ToolingLinks["TOOLING_HTML_WINDOWS"] } else { $url }
  Write-MaintenanceLine "Tooling report (Windows + WSL, before -> after):"
  if ($script:UseHyperlinks) {
    $esc = [char]27
    Write-MaintenanceLine ("  Open:     {0}]8;;{1}{0}\{2}{0}]8;;{0}\  (Ctrl+click)" -f $esc, $url, $label)
  } else {
    Write-MaintenanceLine ("  Open:     {0}" -f $url)
  }
  if ($script:ToolingLinks["TOOLING_HTML"]) { Write-MaintenanceLine ("  HTML:     {0}" -f $script:ToolingLinks["TOOLING_HTML"]) }
  if ($script:ToolingLinks["TOOLING_MD"]) { Write-MaintenanceLine ("  Markdown: {0}" -f $script:ToolingLinks["TOOLING_MD"]) }
  Write-MaintenanceLine "  Fallback: make tooling-open  (re-renders HTML and opens Chrome only when you run it)"
}

if ($Status) {
  $disposition = Get-MaintenanceReportDisposition $state
  Write-MaintenanceLine ("report_disposition={0} ({1})" -f $disposition.Disposition, $disposition.Detail)
  if (Test-Path $latestStatus) { Get-Content -LiteralPath $latestStatus } else { Write-MaintenanceLine "status=never-run (no scheduled maintenance)" }
  return
}
if ($Report) {
  $disposition = Get-MaintenanceReportDisposition $state
  Write-MaintenanceLine ("report={0} ({1})" -f $disposition.Disposition, $disposition.Detail)
  if ($disposition.Disposition -eq "current" -or $disposition.Disposition -eq "partial") {
    if (Test-Path $latestReport) { Get-Content -LiteralPath $latestReport }
  } elseif ($disposition.Disposition -eq "legacy-incompatible") {
    Write-MaintenanceLine "report_body=omitted (legacy/incompatible; refuse to fabricate current status from history)"
  }
  return
}
if ($DryRun) {
  Write-MaintenanceLine "DRY_RUN: Nothing is scheduled. Only 'make maintenance-run' initiates APT, Nix/Home Manager, WinGet and WSL."
  Write-MaintenanceLine "DRY_RUN: APT upgrade; exact approved Git main Nix validation/build/downgrade guard/activation; verified WinGet packages; WSL update."
  Write-MaintenanceLine "DRY_RUN: FirstMate/Herdr/Treehouse/nonessential PKC are PIN-FROZEN; no upstream probe, refresh, or cutover."
  Write-MaintenanceLine "DRY_RUN: one tooling.md per run (Windows + WSL observed before APT and after all stages) with a click-to-open HTML link; 'make tooling-open' is the fallback (no auto-open)."
  Write-MaintenanceLine "DRY_RUN: terminal stays compact (stage chatter in per-stage logs); MAINTENANCE_FULL_OUTPUT=1 streams everything."
  Write-MaintenanceLine "DRY_RUN: 'make maintenance-report' only reprints the latest sanitized report."
  return
}
if ((-not $Run) -and (-not $Simulate)) { throw "Usage: -Run | -Status | -DryRun | -Report | -Simulate" }
if ((-not $Simulate) -and (-not (Test-Path -LiteralPath $winUpdater))) { throw "Windows update implementation missing: $winUpdater" }
if ($Simulate -and ((-not $FixtureRoot) -or (-not (Test-Path -LiteralPath $FixtureRoot)))) { throw "Simulation fixture root missing: $FixtureRoot" }

New-Item -ItemType Directory -Force -Path $state | Out-Null
$mutex = New-Object System.Threading.Mutex($false, "Local\DotfilesManualMaintenance")
$acquired = $false
try {
  $acquired = $mutex.WaitOne(0)
  if (-not $acquired) { Write-StateLine "SKIPPED" "another manual maintenance run is active"; return }
  $started = Get-Date
  # One run id shared with the WSL side (tooling baseline, Nix stage, tooling report).
  $runId = $started.ToUniversalTime().ToString("yyyyMMddTHHmmssZ") + "-$PID"
  $runDir = Join-Path $state ("manual-runs\" + $runId)
  New-Item -ItemType Directory -Force -Path $runDir | Out-Null
  $eventsFile = Join-Path $runDir "maintenance-events.tsv"
  $outcomes = [ordered]@{ started=$started.ToString("o"); tooling_before="NOT_RUN"; apt="NOT_RUN"; nix="NOT_RUN"; winget="NOT_RUN"; wsl="NOT_RUN"; firstmate="NOT_RUN"; tooling="NOT_RUN"; run_dir=$runDir }
  Write-MaintenanceLine ("WORKSTATIONKIT MAINTENANCE - {0} | manual only" -f $started.ToString("yyyy-MM-dd HH:mm:ss zzz"))
  if ($Simulate) { Write-MaintenanceLine "SIMULATION: $Scenario (no host maintenance commands)" }

  if ($Simulate) {
    $scenarioDir = Join-Path $FixtureRoot $Scenario
    $stagePlan = @(
      @("Tooling baseline", "tooling-before.stream"),
      @("APT", "apt.stream"), @("Nix/Home Manager", "nix.stream"),
      @("WinGet", "winget.stream"), @("WSL", "wsl.stream"),
      @("FirstMate", "firstmate.stream"),
      @("Tooling report", "tooling-report.stream")
    )
    for ($i = 0; $i -lt $stagePlan.Count; $i++) {
      $name = $stagePlan[$i][0]
      $fixture = Join-Path $scenarioDir $stagePlan[$i][1]
      $deferEvidence = ($name -eq "WinGet")
      if ($name -eq "Tooling report") { Write-MaintenanceEventsTsv $eventsFile }
      $stage = Invoke-Stage ($i + 1) $stagePlan.Count $name (Join-Path $PSHOME "powershell.exe") @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $fixtureEmitter, "-Fixture", $fixture) $runDir $deferEvidence
      switch ($name) {
        "Tooling baseline" { $outcomes.tooling_before = $stage.Result }
        "Tooling report" { $outcomes.tooling = $stage.Result }
        "APT" { $outcomes.apt = $stage.Result }
        "Nix/Home Manager" { $outcomes.nix = $stage.Result }
        "WinGet" { $outcomes.winget = $stage.Result }
        "WSL" { $outcomes.wsl = $stage.Result }
        "FirstMate" { $outcomes.firstmate = $stage.Result }
      }
      if ($name -eq "WinGet") {
        $wingetRun = Join-Path $runDir "winget-results"
        New-Item -ItemType Directory -Force -Path $wingetRun | Out-Null
        foreach ($fileName in @("windows-results.tsv", "windows-winget-results.tsv", "windows-winget-inventory.tsv")) {
          $source = Join-Path $scenarioDir $fileName
          if (Test-Path $source) { Copy-Item -LiteralPath $source -Destination (Join-Path $wingetRun $fileName) }
        }
        Import-WinGetEvidence $wingetRun $runDir
        Update-StageResultFromEvidence $stage $runDir
        $outcomes.winget = $stage.Result
      }
    }
  } else {
    # No implicit elevation or password prompts; no reboot or FirstMate cutover.
    # Read-only pre-maintenance observation; must precede every mutating stage.
    $baseline = Invoke-Stage 1 7 "Tooling baseline" $wsl @("-d", "Ubuntu", "-u", "jesus", "--exec", "/bin/bash", "-c", $wslRootResolver, $nixScript, "--tooling-before", $runId) $runDir
    $outcomes.tooling_before = $baseline.Result
    $apt = Invoke-Stage 2 7 "APT" $wsl @("-d", "Ubuntu", "-u", "root", "--exec", "/bin/bash", "-c", $wslRootResolver, $aptScript, "--run") $runDir
    $outcomes.apt = $apt.Result
    $nix = Invoke-Stage 3 7 "Nix/Home Manager" $wsl @("-d", "Ubuntu", "-u", "jesus", "--exec", "/bin/bash", "-c", $wslRootResolver, $nixScript, "--run", $runId) $runDir
    $outcomes.nix = $nix.Result
    $env:DOTFILES_MAINTENANCE_NONINTERACTIVE = "1"
    try {
      $wingetRun = Join-Path $runDir "winget-results"
      $winget = Invoke-Stage 4 7 "WinGet" (Join-Path $PSHOME "powershell.exe") @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $winUpdater, "-RunDir", $wingetRun, "-SkipWsl") $runDir $true
      Import-WinGetEvidence $wingetRun $runDir
      Update-StageResultFromEvidence $winget $runDir
      $outcomes.winget = $winget.Result
    } finally {
      Remove-Item Env:DOTFILES_MAINTENANCE_NONINTERACTIVE -ErrorAction SilentlyContinue
    }
    $wslStage = Invoke-Stage 5 7 "WSL" (Join-Path $PSHOME "powershell.exe") @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $wslUpdater, "-Run") $runDir
    $outcomes.wsl = $wslStage.Result
    $windowsRestart = Get-WindowsRestartAssessment
    Add-MaintenanceEvent "Restart assessment" $windowsRestart.State "Windows" "" $windowsRestart.State $windowsRestart.Message ""
    $firstmate = Invoke-Stage 6 7 "FirstMate" $wsl @("-d", "Ubuntu", "-u", "jesus", "--exec", "/bin/bash", "-c", $wslRootResolver, $nixScript, "--firstmate") $runDir
    $outcomes.firstmate = $firstmate.Result
    # Post-maintenance observation + single report from this run's evidence.
    Write-MaintenanceEventsTsv $eventsFile
    $toolingStage = Invoke-Stage 7 7 "Tooling report" $wsl @("-d", "Ubuntu", "-u", "jesus", "--exec", "/bin/bash", "-c", $wslRootResolver, $nixScript, "--tooling-report", $runId, $eventsFile, $wingetRun, "--renew") $runDir
    $outcomes.tooling = $toolingStage.Result
  }
  $finished = Get-Date
  $reportPath = Write-MaintenanceReport $runDir $started $finished
  Write-ToolingLinkBlock
  $outcomes.finished = $finished.ToString("o")
  $outcomes.report = $reportPath
  $json = $outcomes | ConvertTo-Json -Depth 4
  $temp = "$latestStatus.tmp.$PID"
  [System.IO.File]::WriteAllText($temp, $json, $script:Utf8NoBom)
  Move-Item -Force -LiteralPath $temp -Destination $latestStatus
  if (@($script:Stages | Where-Object { $_.Result -eq "FAIL" }).Count -gt 0) { exit 1 }
} finally {
  if ($acquired) { $mutex.ReleaseMutex() }
  $mutex.Dispose()
}
