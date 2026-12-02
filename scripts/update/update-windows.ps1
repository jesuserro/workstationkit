[CmdletBinding()]
param(
  [string]$RunDir = "",
  [switch]$IncludeUnknown,
  [switch]$ShowInventory,
  [string]$RetryFailedFromTsv = "",
  [switch]$SelfTestNativeArguments,
  [switch]$SelfTestWinGetPackageResults,
  [switch]$SelfTestWinGetPackageWorkflow,
  [switch]$SelfTestWinGetAmbiguousVerification,
  [switch]$SelfTestWinGetInventory,
  [switch]$SelfTestWinGetPresentationNoPackages,
  [switch]$SelfTestWinGetPresentationWarnings,
  [switch]$SelfTestPowerShellMsiMsixHold,
  [switch]$SelfTestLiveLogging,
  [switch]$SkipWsl
)

$ErrorActionPreference = "Continue"
if ([string]::IsNullOrWhiteSpace($RunDir)) {
  if ($SelfTestNativeArguments -or $SelfTestWinGetPackageResults -or $SelfTestWinGetPackageWorkflow -or $SelfTestWinGetAmbiguousVerification -or $SelfTestWinGetInventory -or $SelfTestWinGetPresentationNoPackages -or $SelfTestWinGetPresentationWarnings -or $SelfTestPowerShellMsiMsixHold -or $SelfTestLiveLogging) {
    $RunDir = Join-Path ([System.IO.Path]::GetTempPath()) ("dotfiles-update-native-args-" + [System.Guid]::NewGuid().ToString("N"))
  } else {
    $runRoot = if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
      Join-Path $env:LOCALAPPDATA "dotfiles\update-runs"
    } else {
      Join-Path ([System.IO.Path]::GetTempPath()) "dotfiles\update-runs"
    }
    $RunDir = Join-Path $runRoot ("{0}-{1}" -f (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ"), $PID)
  }
}
$LogDir = Join-Path $RunDir "logs"
$ResultFile = Join-Path $RunDir "windows-results.tsv"
$WinGetResultFile = Join-Path $RunDir "windows-winget-results.tsv"
$WinGetSnapshotFile = Join-Path $RunDir "windows-winget-snapshot.tsv"
$WinGetInventoryFile = Join-Path $RunDir "windows-winget-inventory.tsv"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Set-Content -Path $ResultFile -Value "" -Encoding UTF8
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)

$script:Utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Write-TsvNoBom {
  param([string]$Path, [string[]]$Lines)
  [System.IO.File]::WriteAllLines($Path, $Lines, $script:Utf8NoBom)
}

function Add-TsvLineNoBom {
  param([string]$Path, [string]$Line)
  [System.IO.File]::AppendAllText($Path, $Line + [Environment]::NewLine, $script:Utf8NoBom)
}

function Initialize-WinGetTsvFiles {
  Write-TsvNoBom -Path $WinGetResultFile -Lines @("package_id`tpackage_name`tversion_before`tversion_target`tversion_after`tstatus`texit_code`tduration_seconds`tlog_path`tmessage")
  Write-TsvNoBom -Path $WinGetSnapshotFile -Lines @("tool`tpackage_id`tversion_before`tversion_after`tresult")
  Write-TsvNoBom -Path $WinGetInventoryFile -Lines @("package_id`tpackage_name`tinstalled_version`tavailable_version`tsource`tcoverage_status`tupdate_selected`tduplicate_count`tmessage")
}

Initialize-WinGetTsvFiles

# Fixture/self-test override for read-only PowerShell MSI/MSIX host evidence. Never set in live runs.
$script:PowerShellHostInstallEvidenceOverride = $null

function Add-Result {
  param([string]$Status, [string]$Name, [string]$Message)
  Add-Content -Path $ResultFile -Value "$Status`tWindows`t$Name`t$Message" -Encoding UTF8
}

function Join-NativeArguments {
  param([string[]]$NativeArguments)
  $quoted = @()
  foreach ($arg in $NativeArguments) {
    if ($arg -match '[\s"]') {
      $quoted += '"' + ($arg -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
    } else {
      $quoted += $arg
    }
  }
  return ($quoted -join ' ')
}

function Get-NativeEncoding {
  param([string]$EncodingName)
  switch ($EncodingName) {
    "unicode" { return [System.Text.Encoding]::Unicode }
    "utf8" { return [System.Text.UTF8Encoding]::new($false) }
    default { return [System.Text.UTF8Encoding]::new($false) }
  }
}

function Get-WinGetConsoleLine {
  param([string]$Text)
  if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
  $line = ($Text -replace "`e\[[0-9;?]*[ -/]*[@-~]", "").TrimEnd()
  if ([string]::IsNullOrWhiteSpace($line)) { return $null }
  if ($line -match '^\s*[-\\|/]\s*$') { return $null }
  if ($line -match '^\s*[\u2588\u2592\s]+(?:\d{1,3}%\s*)?$') { return $null }
  if ($line -match '(?i)(Updating (?:all sources|source)|Actualizando (?:todos los or(?:i|\u00ed)genes|origen)|Done|Listo|Encontrado|Found|Descargando|Downloading|El hash del instalador se verific(?:o|\u00f3) correctamente|Installer hash|Iniciando instalaci(?:o|\u00f3)n|Installing|Iniciando la desinstalaci(?:o|\u00f3)n|Uninstalling|Instalado correctamente|Se instal(?:o|\u00f3) correctamente|Successfully installed|Successfully updated|Error|failed|exit code|c(?:o|\u00f3)digo de salida|actualizaciones disponibles|upgrades available)') {
    return $line
  }
  return $null
}

function Invoke-NativeLiveProcess {
  param(
    [string]$FileName,
    [string[]]$NativeArguments,
    [string]$LogPath,
    [string]$OutputEncoding = "utf8",
    [scriptblock]$ConsoleLineFilter = $null,
    [bool]$DisplayOutput = $true,
    [bool]$VerboseOutput = $false
  )
  $encoding = Get-NativeEncoding $OutputEncoding
  $argumentString = Join-NativeArguments -NativeArguments $NativeArguments
  $psi = [System.Diagnostics.ProcessStartInfo]::new()
  $psi.FileName = $FileName
  $psi.Arguments = $argumentString
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = $encoding
  $psi.StandardErrorEncoding = $encoding
  $psi.CreateNoWindow = $true

  $writer = [System.IO.StreamWriter]::new($LogPath, $false, [System.Text.UTF8Encoding]::new($false))
  try {
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi
    [void]$process.Start()
    $stdoutDone = $false
    $stderrDone = $false
    $stdoutTask = $process.StandardOutput.ReadLineAsync()
    $stderrTask = $process.StandardError.ReadLineAsync()
    while ((-not $stdoutDone) -or (-not $stderrDone)) {
      $activeTasks = @()
      if (-not $stdoutDone) { $activeTasks += $stdoutTask }
      if (-not $stderrDone) { $activeTasks += $stderrTask }
      if ($activeTasks.Count -eq 0) { break }
      [void][System.Threading.Tasks.Task]::WaitAny($activeTasks, 100)

      if ((-not $stdoutDone) -and $stdoutTask.IsCompleted) {
        $line = $stdoutTask.Result
        if ($null -eq $line) {
          $stdoutDone = $true
        } else {
          $writer.WriteLine($line)
          $writer.Flush()
          $displayLine = if ($null -eq $ConsoleLineFilter) { $line } else { & $ConsoleLineFilter $line }
          if ($DisplayOutput -and (-not [string]::IsNullOrWhiteSpace($displayLine))) {
            if ($VerboseOutput) { Write-Verbose $displayLine } else { Write-Host $displayLine }
          }
          $stdoutTask = $process.StandardOutput.ReadLineAsync()
        }
      }
      if ((-not $stderrDone) -and $stderrTask.IsCompleted) {
        $line = $stderrTask.Result
        if ($null -eq $line) {
          $stderrDone = $true
        } else {
          $writer.WriteLine($line)
          $writer.Flush()
          $displayLine = if ($null -eq $ConsoleLineFilter) { $line } else { & $ConsoleLineFilter $line }
          if ($DisplayOutput -and (-not [string]::IsNullOrWhiteSpace($displayLine))) {
            if ($VerboseOutput) { Write-Verbose $displayLine } else { Write-Host $displayLine }
          }
          $stderrTask = $process.StandardError.ReadLineAsync()
        }
      }
    }
    $process.WaitForExit()
    return [int]$process.ExitCode
  } finally {
    $writer.Dispose()
    if ($null -ne $process) { $process.Dispose() }
  }
}

function Invoke-WinGetLiveFiltered {
  param(
    [string[]]$NativeArguments,
    [string]$LogPath,
    [string]$OutputEncoding = "utf8",
    [string]$FileName = "winget",
    [bool]$DisplayOutput = $true,
    [bool]$VerboseOutput = $false
  )
  return Invoke-NativeLiveProcess -FileName $FileName -NativeArguments $NativeArguments -LogPath $LogPath -OutputEncoding $OutputEncoding -ConsoleLineFilter { param($line) Get-WinGetConsoleLine $line } -DisplayOutput $DisplayOutput -VerboseOutput $VerboseOutput
}

function Run-NativeLogged {
  param(
    [string]$Name,
    [string]$LogName,
    [string]$FileName,
    [string[]]$NativeArguments,
    [string]$OutputEncoding = "utf8",
    [bool]$DisplayOutput = $true,
    [bool]$DisplayStep = $true
  )
  $log = Join-Path $LogDir $LogName
  $start = Get-Date
  $encoding = Get-NativeEncoding $OutputEncoding
  $argumentString = Join-NativeArguments -NativeArguments $NativeArguments
  if ($DisplayStep) {
    Write-Host ""
    Write-Host "==> $Name"
  }
  if (($NativeArguments.Count -gt 0) -and [string]::IsNullOrWhiteSpace($argumentString)) {
    $message = "native arguments were not serialized; refusing to run $FileName without expected arguments"
    [System.IO.File]::WriteAllText($log, $message, [System.Text.UTF8Encoding]::new($false))
    if ($DisplayStep) { Write-Host $message }
    Add-Result "WARN" $Name "$message; log: $log"
    $script:LastRunLog = $log
    $script:LastRunCode = $null
    $script:LastRunContent = $message
    $script:LastRunElapsed = 0
    return
  }
  $psi = [System.Diagnostics.ProcessStartInfo]::new()
  $psi.FileName = $FileName
  $psi.Arguments = $argumentString
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = $encoding
  $psi.StandardErrorEncoding = $encoding
  $psi.CreateNoWindow = $true
  try {
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi
    [void]$process.Start()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.Result
    $stderr = $stderrTask.Result
    $code = [int]$process.ExitCode
    $content = (($stdout, $stderr) | Where-Object { -not [string]::IsNullOrEmpty($_) }) -join [Environment]::NewLine
    $content = $content -replace "`r`n", "`n" -replace "`r", "`n"
    [System.IO.File]::WriteAllText($log, $content, [System.Text.UTF8Encoding]::new($false))
    if ($DisplayOutput -and (-not [string]::IsNullOrWhiteSpace($content))) {
      Write-Host $content
    }
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    if ($code -eq 0) {
      Add-Result "OK" $Name "completed in ${elapsed}s; log: $log"
      if ($DisplayStep) { Write-Host "OK $Name (${elapsed}s)" }
    } else {
      Add-Result "WARN" $Name "exit $code in ${elapsed}s; log: $log"
      if ($DisplayStep) { Write-Host "WARN $Name exit $code (${elapsed}s); log: $log" }
    }
  } catch {
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    [System.IO.File]::WriteAllText($log, $_.Exception.ToString(), [System.Text.UTF8Encoding]::new($false))
    Add-Result "WARN" $Name "exception in ${elapsed}s: $($_.Exception.Message); log: $log"
    if ($DisplayStep) { Write-Host "WARN $Name exception in ${elapsed}s: $($_.Exception.Message); log: $log" }
    $code = $null
  }
  $script:LastRunLog = $log
  $script:LastRunCode = $code
  $script:LastRunContent = if ($null -eq $content) { "" } else { $content }
  $script:LastRunElapsed = $elapsed
  if (-not $DisplayStep) {
    Write-Verbose "$Name log: $log"
    if (-not [string]::IsNullOrWhiteSpace($script:LastRunContent)) {
      Write-Verbose $script:LastRunContent
    }
  }
}

function Run-NativeLiveLogged {
  param(
    [string]$Name,
    [string]$LogName,
    [string]$FileName,
    [string[]]$NativeArguments,
    [string]$OutputEncoding = "utf8",
    [string]$StartMessage = "",
    [bool]$FilterWinGetConsole = $false
  )
  $log = Join-Path $LogDir $LogName
  $start = Get-Date
  $encoding = Get-NativeEncoding $OutputEncoding
  $argumentString = Join-NativeArguments -NativeArguments $NativeArguments
  Write-Host ""
  Write-Host "==> $Name"
  if (-not [string]::IsNullOrWhiteSpace($StartMessage)) {
    Write-Host $StartMessage
  }
  Write-Host "Full log: $log"
  if (($NativeArguments.Count -gt 0) -and [string]::IsNullOrWhiteSpace($argumentString)) {
    $message = "native arguments were not serialized; refusing to run $FileName without expected arguments"
    [System.IO.File]::WriteAllText($log, $message, [System.Text.UTF8Encoding]::new($false))
    Write-Host $message
    Add-Result "WARN" $Name "$message; log: $log"
    $script:LastRunLog = $log
    $script:LastRunCode = $null
    $script:LastRunContent = $message
    $script:LastRunElapsed = 0
    return
  }

  $script:LiveRunCode = $null
  try {
    if ($FilterWinGetConsole) {
      $code = Invoke-WinGetLiveFiltered -FileName $FileName -NativeArguments $NativeArguments -LogPath $log -OutputEncoding $OutputEncoding
    } else {
      $code = Invoke-NativeLiveProcess -FileName $FileName -NativeArguments $NativeArguments -LogPath $log -OutputEncoding $OutputEncoding
    }
    $content = if (Test-Path $log) { Get-Content -Path $log -Raw -ErrorAction SilentlyContinue } else { "" }
    $content = $content -replace "`r`n", "`n" -replace "`r", "`n"
    [System.IO.File]::WriteAllText($log, $content, $encoding)
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    if ($code -eq 0) {
      Add-Result "OK" $Name "completed in ${elapsed}s; log: $log"
      Write-Host "OK $Name (${elapsed}s)"
    } else {
      Add-Result "WARN" $Name "exit $code in ${elapsed}s; log: $log"
      Write-Host "WARN $Name exit $code (${elapsed}s); log: $log"
    }
  } catch {
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    [System.IO.File]::WriteAllText($log, $_.Exception.ToString(), [System.Text.UTF8Encoding]::new($false))
    Add-Result "WARN" $Name "exception in ${elapsed}s: $($_.Exception.Message); log: $log"
    Write-Host "WARN $Name exception in ${elapsed}s: $($_.Exception.Message); log: $log"
    $code = $null
    $content = $_.Exception.ToString()
  }
  $script:LastRunLog = $log
  $script:LastRunCode = $code
  $script:LastRunContent = if ($null -eq $content) { "" } else { $content }
  $script:LastRunElapsed = $elapsed
}

function Write-WinGetListStatus {
  param([string]$Name)
  $elapsed = if ($null -eq $script:LastRunElapsed) { 0 } else { $script:LastRunElapsed }
  if ($script:LastRunCode -eq 0) {
    Write-Host "OK $Name (${elapsed}s)"
  } else {
    Write-Host "WARN $Name exit $script:LastRunCode (${elapsed}s); log: $script:LastRunLog"
  }
}

function Add-WinGetPackageResults {
  param([string]$LogPath)
  if (-not (Test-Path $LogPath)) { return }
  $text = Get-Content -Path $LogPath -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
  if ([string]::IsNullOrWhiteSpace($text)) { return }

  $currentName = $null
  $currentId = $null
  $foundAny = $false
  foreach ($line in ($text -split "`r?`n")) {
    if ($line -match '^\(\d+/\d+\)\s+(?:Encontrado|Found)\s+(.+?)\s+\[([^\]]+)\]') {
      $currentName = $Matches[1].Trim()
      $currentId = $Matches[2].Trim()
      continue
    }
    if ($currentName -and $line -match '(?:c(?:o|\u00f3)digo de salida|exit code):\s*(-?\d+)') {
      Add-Result "WARN" "WinGet package $currentName [$currentId]" "upgrade failed with code $($Matches[1])"
      $foundAny = $true
      $currentName = $null
      $currentId = $null
      continue
    }
    if ($currentName -and $line -match '(?:Se instal(?:o|\u00f3) correctamente|Successfully installed|Successfully updated)') {
      Add-Result "OK" "WinGet package $currentName [$currentId]" "updated successfully"
      $foundAny = $true
      $currentName = $null
      $currentId = $null
      continue
    }
  }
  if ((-not $foundAny) -and ($script:LastRunCode -ne 0)) {
    Add-Result "WARN" "WinGet package details" "could not parse package-level results; see log: $LogPath"
  }
}

function ConvertTo-TsvValue {
  param([AllowNull()][object]$Value)
  if ($null -eq $Value) { return "" }
  return ([string]$Value) -replace "`t", " " -replace "(`r`n|`r|`n)", " "
}

function Add-WinGetDetailedResult {
  param(
    [string]$PackageId,
    [string]$PackageName,
    [string]$VersionBefore,
    [string]$VersionTarget,
    [string]$VersionAfter,
    [ValidateSet("OK", "WARN", "FAIL", "HOLD")][string]$Status,
    [AllowNull()][object]$ExitCode,
    [int]$DurationSeconds,
    [string]$LogPath,
    [string]$Message
  )
  $fields = @(
    $PackageId,
    $PackageName,
    $VersionBefore,
    $VersionTarget,
    $VersionAfter,
    $Status,
    $ExitCode,
    $DurationSeconds,
    $LogPath,
    $Message
  ) | ForEach-Object { ConvertTo-TsvValue $_ }
  Add-TsvLineNoBom -Path $WinGetResultFile -Line ($fields -join "`t")
}

function Add-WinGetInventoryResult {
  param(
    [string]$PackageId,
    [string]$PackageName,
    [string]$InstalledVersion,
    [string]$AvailableVersion,
    [string]$Source,
    [ValidateSet("upgradeable", "covered-no-update", "unknown-version", "ambiguous-or-unmanaged", "missing")][string]$CoverageStatus,
    [bool]$UpdateSelected,
    [int]$DuplicateCount = 1,
    [string]$Message
  )
  $selectedText = if ($UpdateSelected) { "true" } else { "false" }
  $fields = @(
    $PackageId,
    $PackageName,
    $InstalledVersion,
    $AvailableVersion,
    $Source,
    $CoverageStatus,
    $selectedText,
    $DuplicateCount,
    $Message
  ) | ForEach-Object { ConvertTo-TsvValue $_ }
  Add-TsvLineNoBom -Path $WinGetInventoryFile -Line ($fields -join "`t")
}

function Add-WinGetSnapshotResult {
  param(
    [string]$Tool,
    [string]$PackageId,
    [string]$VersionBefore,
    [string]$VersionAfter,
    [string]$Result
  )
  $fields = @($Tool, $PackageId, $VersionBefore, $VersionAfter, $Result) | ForEach-Object { ConvertTo-TsvValue $_ }
  Add-TsvLineNoBom -Path $WinGetSnapshotFile -Line ($fields -join "`t")
}

function Test-Truthy {
  param([string]$Value)
  return ($Value -match '^(?i:1|true|yes|y|on)$')
}

function Get-WinGetIncludeUnknownEnabled {
  return ($IncludeUnknown.IsPresent -or (Test-Truthy $env:DOTFILES_WINGET_INCLUDE_UNKNOWN))
}

function Get-ColumnIndex {
  param([string]$Header, [string[]]$Labels)
  foreach ($label in $Labels) {
    $index = $Header.IndexOf($label, [System.StringComparison]::OrdinalIgnoreCase)
    if ($index -ge 0) { return $index }
  }
  return -1
}

function Get-Slice {
  param([string]$Text, [int]$Start, [int]$End)
  if ($Start -lt 0 -or $Start -ge $Text.Length) { return "" }
  $length = if ($End -lt 0) { $Text.Length - $Start } else { [Math]::Min($End, $Text.Length) - $Start }
  if ($length -le 0) { return "" }
  return $Text.Substring($Start, $length).Trim()
}

function Get-WinGetTableRowsFromText {
  param([string]$Text)
  $rows = New-Object System.Collections.ArrayList
  if ([string]::IsNullOrWhiteSpace($Text)) { return @() }

  $lines = @(($Text -replace "`r", "`n") -split "`n")
  $headerIndex = -1
  $columns = $null
  for ($i = 0; $i -lt $lines.Count; $i++) {
    $header = ($lines[$i] -replace "`e\[[0-9;?]*[ -/]*[@-~]", "").TrimEnd()
    $nameStart = Get-ColumnIndex $header @("Name", "Nombre")
    $idStart = Get-ColumnIndex $header @("Id")
    $versionStart = Get-ColumnIndex $header @("Version", "Versi")
    if (($nameStart -ge 0) -and ($versionStart -gt $nameStart)) {
      $availableStart = Get-ColumnIndex $header @("Available", "Disponible")
      $sourceStart = Get-ColumnIndex $header @("Source", "Origen")
      $columns = [pscustomobject]@{
        Name = $nameStart
        Id = $idStart
        Version = $versionStart
        Available = $availableStart
        Source = $sourceStart
      }
      $headerIndex = $i
      break
    }
  }
  if ($headerIndex -lt 0) { return @() }

  $afterSeparator = $false
  for ($i = $headerIndex + 1; $i -lt $lines.Count; $i++) {
    $line = ($lines[$i] -replace "`e\[[0-9;?]*[ -/]*[@-~]", "").TrimEnd()
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    if ($line -match '^\s*-{3,}') {
      $afterSeparator = $true
      continue
    }
    if (-not $afterSeparator) { continue }
    if ($line -match '(?i)(upgrades?|actualizaci(?:o|\u00f3)n(?:es)?)\s+(?:available|disponible)') { break }
    if ($line -match '(?i)^(No installed package found|No se encontr(?:o|\u00f3)|No hay actualizaciones|No available upgrades)') { break }

    $end = -1
    $idEnd = if ($columns.Id -ge 0) { $columns.Version } else { -1 }
    $versionEnd = if ($columns.Available -gt $columns.Version) {
      $columns.Available
    } elseif ($columns.Source -gt $columns.Version) {
      $columns.Source
    } else {
      -1
    }
    $availableEnd = if ($columns.Source -gt $columns.Available) { $columns.Source } else { -1 }

    $name = if ($columns.Id -gt $columns.Name) { Get-Slice $line $columns.Name $columns.Id } else { Get-Slice $line $columns.Name $columns.Version }
    $id = if ($columns.Id -ge 0) { Get-Slice $line $columns.Id $idEnd } else { "" }
    $current = Get-Slice $line $columns.Version $versionEnd
    $available = if ($columns.Available -gt $columns.Version) { Get-Slice $line $columns.Available $availableEnd } else { "" }
    $source = if ($columns.Source -gt $columns.Version) { Get-Slice $line $columns.Source $end } else { "" }
    if ([string]::IsNullOrWhiteSpace($name) -and [string]::IsNullOrWhiteSpace($id)) { continue }
    [void]$rows.Add([pscustomobject]@{
      PackageName = $name
      PackageId = $id
      CurrentVersion = $current
      AvailableVersion = $available
      Source = $source
    })
  }
  return @($rows)
}

function Get-WinGetPackagePlanFromText {
  param([string]$Text)
  $packages = New-Object System.Collections.ArrayList
  foreach ($row in (Get-WinGetTableRowsFromText $Text)) {
    if ([string]::IsNullOrWhiteSpace($row.PackageId) -or [string]::IsNullOrWhiteSpace($row.AvailableVersion)) { continue }
    [void]$packages.Add($row)
  }
  return @($packages)
}

function Get-WinGetInstalledVersionFromText {
  param([string]$Text, [string]$PackageId)
  # Installed-only rows have no Available column. Use the inventory parser,
  # preserve exact IDs and reject ambiguous duplicates rather than guessing
  # from whitespace (a fully occupied column can have just one separator).
  $installedRows = @(Get-WinGetTableRowsFromText $Text | Where-Object { $_.PackageId -eq $PackageId })
  if ($installedRows.Count -eq 1) {
    return $installedRows[0].CurrentVersion
  }
  return ""
}

function Get-WinGetInstalledEvidenceFromText {
  param([string]$Text, [string]$PackageId)
  # Verification is package-ID exact and registration-aware. A repeated ID may
  # represent user/machine, architecture or channel registrations; never pick
  # one row or infer a scope from display text.
  $matches = @(Get-WinGetTableRowsFromText $Text | Where-Object { $_.PackageId -ceq $PackageId })
  return [pscustomobject]@{
    PackageId = $PackageId
    MatchCount = $matches.Count
    Version = if ($matches.Count -eq 1) { [string]$matches[0].CurrentVersion } else { "" }
    Scope = if ($matches.Count -eq 1) { "single-registration" } else { "unknown-or-ambiguous" }
  }
}

function Get-WinGetVerifiedVersionDecision {
  param(
    [string]$PackageId,
    [string]$VersionBefore,
    [string]$VersionTarget,
    [string]$VersionAfter,
    [int]$MatchCount = 1
  )
  $decision = [ordered]@{ Confirmed = $false; State = "UNKNOWN"; Message = "version evidence unavailable" }
  if ([string]::IsNullOrWhiteSpace($PackageId) -or $MatchCount -ne 1) {
    $decision.Message = "package identity/scope ambiguous (exact id registrations=$MatchCount)"
    return [pscustomobject]$decision
  }
  if ([string]::IsNullOrWhiteSpace($VersionAfter) -or [string]::IsNullOrWhiteSpace($VersionTarget)) {
    return [pscustomobject]$decision
  }
  # TryParse, never a cast: a component above Int32 must fail closed, not throw
  # out of the package loop.
  $strict = '^\d+(?:\.\d+){1,3}$'
  $parse = {
    param([string]$Text)
    $parsed = $null
    if (($Text -match $strict) -and [version]::TryParse($Text, [ref]$parsed)) { return $parsed }
    return $null
  }
  $before = & $parse $VersionBefore
  $target = & $parse $VersionTarget
  $after = & $parse $VersionAfter
  if ($null -ne $before -and $null -ne $target -and $target -lt $before) {
    $decision.Message = "target is a downgrade from the verified pre-install version"
    return [pscustomobject]$decision
  }
  # Exact literal equality with the offered target needs no numeric
  # interpretation, so an unknown pre-install version (-IncludeUnknown) or a
  # non-numeric target still verifies exactly as before the package-aware rules.
  if ($VersionAfter -ceq $VersionTarget) {
    return [pscustomobject]@{ Confirmed = $true; State = "EXACT"; Message = "exact target version verified" }
  }
  if ($null -eq $before -or $null -eq $target -or $null -eq $after) {
    $decision.Message = "unknown or prerelease version; strict numeric comparison refused"
    return [pscustomobject]$decision
  }
  # Oh My Posh's package registration uses a four-component Windows version
  # while the WinGet manifest uses three components. Permit only the observed
  # trailing-zero representation for this exact package identity.
  if ($PackageId -ceq "JanDeDobbeleer.OhMyPosh" -and
      $VersionAfter -ceq ($VersionTarget + ".0")) {
    return [pscustomobject]@{ Confirmed = $true; State = "EQUIVALENT"; Message = "target verified with package-specific trailing-zero normalization" }
  }
  # A newer stable numeric registration can supersede the offered target while
  # WinGet is running. It is confirmed only when both target and observation
  # advance from the exact pre-install version; downgrades remain UNKNOWN.
  if ($after -gt $target -and $target -gt $before) {
    return [pscustomobject]@{ Confirmed = $true; State = "SUPERSEDED"; Message = "newer stable package version verified after install" }
  }
  $decision.Message = "observed version does not safely satisfy the target"
  return [pscustomobject]$decision
}

function Get-WinGetRetryPlanFromTsv {
  param([string]$Path)
  if (-not (Test-Path $Path)) {
    Add-Result "WARN" "WinGet retry" "retry TSV not found: $Path"
    return @()
  }
  # HOLD/SKIPPED pins are intentional; do not retry unsupported MSI→MSIX upgrades.
  # Legacy WARN + exit 0 is pending verification, never a reinstall candidate.
  $candidates = @(Import-Csv -Path $Path -Delimiter "`t" -ErrorAction SilentlyContinue | Where-Object {
    $_.status -notin @("OK", "HOLD") -and -not ($_.status -eq "WARN" -and "$($_.exit_code)" -eq "0")
  })
  # Known-incompatible installer-technology mismatches (0x8A15008E) are permanent:
  # an automated retry cannot succeed, so they stay out of the retry plan while
  # their FAIL evidence is preserved for the documented human migration.
  $excludedIncompatible = 0
  $rows = New-Object System.Collections.ArrayList
  foreach ($row in $candidates) {
    if (Test-WinGetUpdateTechnologyMismatch $row.exit_code $row.message) {
      $excludedIncompatible++
      continue
    }
    [void]$rows.Add($row)
  }
  $script:WinGetRetryExcludedIncompatible = $excludedIncompatible
  $packages = New-Object System.Collections.ArrayList
  foreach ($row in $rows) {
    if ([string]::IsNullOrWhiteSpace($row.package_id)) { continue }
    [void]$packages.Add([pscustomobject]@{
      PackageName = $row.package_name
      PackageId = $row.package_id
      CurrentVersion = $row.version_before
      AvailableVersion = $row.version_target
      Source = ""
    })
  }
  return @($packages)
}

function Get-SafeLogToken {
  param([string]$Value)
  $safe = $Value -replace '[^A-Za-z0-9._-]+', '_'
  if ([string]::IsNullOrWhiteSpace($safe)) { return "package" }
  return $safe
}

function Test-WinGetUpdateTechnologyMismatch {
  param([AllowNull()][object]$ExitCode, [string]$Text = "")
  # 0x8A15008E = APPINSTALLER_CLI_ERROR_UPDATE_INSTALL_TECHNOLOGY_MISMATCH
  # (signed -1978335090 / unsigned 2316632206). Keys are locale-independent on
  # purpose: installer chatter is localized (observed in Spanish), the code is not.
  if ("$ExitCode" -in @("-1978335090", "2316632206")) { return $true }
  return ($Text -match '(?i)(0x8A15008E|UPDATE_INSTALL_TECHNOLOGY_MISMATCH)')
}

function Get-WinGetKnownMessage {
  param([AllowNull()][object]$ExitCode, [string]$Text, [string]$PackageId = "")
  if ($Text -match '(?i)\berror\s*:?\s*1730\b') {
    return "MSI 1730: administrator required to remove this application. Preserve FAIL and evidence; request a separately approved supported repair with rollback. No unattended elevation or retry."
  }
  if ($Text -match '(?i)0x80070002' -or "$ExitCode" -in @("-2147024894", "2147942402")) {
    return "0x80070002: file not found; cause not yet verified. For ChatGPT, inspect App Installer/Store package identity, AppXDeployment-Server events and installer logs (hash success does not prove deployment). No blind reinstall, app reset or cache deletion."
  }
  if ("$ExitCode" -eq "1603" -or $Text -match '(?i)(\b1603\b|0x80070643)') {
    return "MSI 1603: preserve upgrade/uninstall logs and inspect the failing action (Return value 3) and MsiInstaller events. No forced uninstall or automatic retry; human approval required."
  }
  if ("$ExitCode" -eq "1618" -or $Text -match '(?i)(another installation|another installer|msi transaction|instalaci(?:o|\u00f3)n.*curso)') {
    return "Another installer/MSI transaction is already running. Rerun later."
  }
  if ($Text -match '(?i)(0x80071130|Fast Cache data not found)') {
    return "WinGet cache/source issue. Suggested fix: winget source reset --force; winget source update"
  }
  if (Test-WinGetUpdateTechnologyMismatch $ExitCode $Text) {
    $migrationId = if ([string]::IsNullOrWhiteSpace($PackageId)) { "<package-id>" } else { $PackageId }
    return "0x8A15008E UPDATE_INSTALL_TECHNOLOGY_MISMATCH: the installed build uses a different installer technology than the winget candidate; in-place upgrade is permanently unavailable for this version pair and retrying cannot succeed. Preserve FAIL; classification: actionable permanent incompatibility. This updater never automatically uninstalls or reinstalls packages. Human migration only (interactive, at your own pace): back up the application's settings, then winget uninstall --id $migrationId --exact, then winget install --id $migrationId --exact, then verify winget list --id $migrationId --exact reports the target version before removing the backup; restore the backup if verification fails. Excluded from automated retry plans."
  }
  # 0x8A150014 = NO_APPLICATIONS_FOUND (signed -1978335212 / unsigned 2316632084).
  if (
    ("$ExitCode" -in @("-1978335212", "2316632084")) -or
    $Text -match '(?i)(0x8A150014|NO_APPLICATIONS_FOUND|No (?:installed )?packages? found matching(?: the)? input criteria|No se encontr[o\u00f3] ning[u\u00fa]n paquete que coincida)'
  ) {
    return "0x8A150014 NO_APPLICATIONS_FOUND: source/list identity mismatch for --id --exact (global list/upgrade may still advertise the package). Preserve FAIL. Read-only inspect: winget list; winget list/upgrade --id <Id> --exact; duplicate display names vs IDs; machine vs user/registry scope remains ambiguous. Do not uninstall, reinstall, repair, delete, or guess package ID/channel."
  }
  if ($null -ne $ExitCode -and "$ExitCode" -ne "") {
    return "exit $ExitCode"
  }
  return "unknown result"
}

function Get-PandocMsiEvidence {
  param([datetime]$Started)
  # Bound to this attempt, provider, event and product; never run installer repair.
  try {
    $events = @(Get-WinEvent -FilterHashtable @{
      LogName = "Application"; ProviderName = "MsiInstaller"; Id = 11730
      StartTime = $Started; EndTime = (Get-Date)
    } -MaxEvents 20 -ErrorAction Stop | Where-Object {
      $_.Message -match '(?i)\bPandoc\b' -and $_.Message -match '\b1730\b'
    })
    return (($events | ForEach-Object {
      "MsiInstaller event=11730 record=$($_.RecordId) time=$($_.TimeCreated.ToString('o')): $($_.Message)"
    }) -join [Environment]::NewLine)
  } catch {
    return "" # No event access/evidence is not proof of an administrator gate.
  }
}

function ConvertTo-NormalizedVersionParts {
  param([string]$Version)
  if ([string]::IsNullOrWhiteSpace($Version)) { return $null }
  if ($Version -notmatch '^(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?') { return $null }
  return [pscustomobject]@{
    Major = [int]$Matches[1]
    Minor = [int]$Matches[2]
    Build = if ($Matches[3]) { [int]$Matches[3] } else { 0 }
    Revision = if ($Matches[4]) { [int]$Matches[4] } else { 0 }
  }
}

function Test-IsPowerShell76FamilyVersion {
  param([string]$Version)
  $parts = ConvertTo-NormalizedVersionParts $Version
  return (($null -ne $parts) -and ($parts.Major -eq 7) -and ($parts.Minor -eq 6))
}

function Test-IsPowerShell77OrNewerVersion {
  param([string]$Version)
  $parts = ConvertTo-NormalizedVersionParts $Version
  if ($null -eq $parts) { return $false }
  return (($parts.Major -gt 7) -or (($parts.Major -eq 7) -and ($parts.Minor -ge 7)))
}

function New-PowerShellHostInstallEvidence {
  param(
    [bool]$MsiPwshPresent = $false,
    [string]$MsiPwshPath = "",
    [int]$MsiUninstallCount = 0,
    [bool]$MsiCorroborated = $false,
    [bool]$MsixAbsentConfirmed = $false,
    [bool]$MsixPresent = $false,
    [string]$Notes = ""
  )
  return [pscustomobject]@{
    MsiPwshPresent = $MsiPwshPresent
    MsiPwshPath = $MsiPwshPath
    MsiUninstallCount = $MsiUninstallCount
    MsiCorroborated = $MsiCorroborated
    MsixAbsentConfirmed = $MsixAbsentConfirmed
    MsixPresent = $MsixPresent
    Notes = $Notes
  }
}

function Get-PowerShellHostInstallEvidence {
  # Read-only MSI/MSIX corroboration for the known MSI 7.6 pin. Never install/uninstall.
  if ($null -ne $script:PowerShellHostInstallEvidenceOverride) {
    return $script:PowerShellHostInstallEvidenceOverride
  }

  $pwshPath = Join-Path $env:ProgramFiles "PowerShell\7\pwsh.exe"
  $msiPwshPresent = Test-Path -LiteralPath $pwshPath
  $uninstallHits = New-Object System.Collections.ArrayList
  $roots = @(
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
  )
  foreach ($root in $roots) {
    if (-not (Test-Path -LiteralPath $root)) { continue }
    Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue | ForEach-Object {
      try {
        $props = Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction Stop
        $publisher = [string]$props.Publisher
        $uninstall = [string]$props.UninstallString
        $installLocation = [string]$props.InstallLocation
        $displayVersion = [string]$props.DisplayVersion
        $windowsInstaller = $props.WindowsInstaller
        $publisherOk = $publisher -match '(?i)^Microsoft Corporation$'
        $msiMarker = (($windowsInstaller -eq 1) -or ($uninstall -match '(?i)\bmsiexec(\.exe)?\b'))
        if (-not ($publisherOk -and $msiMarker)) { return }
        $locationOk = $false
        if (-not [string]::IsNullOrWhiteSpace($installLocation)) {
          $normalized = $installLocation.TrimEnd('\')
          $locationOk = ($normalized -match '(?i)[\\/]PowerShell[\\/]7$') -or
            (Test-Path -LiteralPath (Join-Path $normalized "pwsh.exe") -ErrorAction SilentlyContinue)
        }
        # Fail closed: never accept DisplayName alone; require path or 7.6 DisplayVersion with live pwsh.
        if (-not ($locationOk -or ($msiPwshPresent -and (Test-IsPowerShell76FamilyVersion $displayVersion)))) {
          return
        }
        [void]$uninstallHits.Add([pscustomobject]@{
          Key = $_.PSChildName
          DisplayVersion = $displayVersion
          InstallLocation = $installLocation
        })
      } catch {
        # Skip unreadable uninstall keys; absence of hits fails closed below.
      }
    }
  }

  $msiCorroborated = $msiPwshPresent -and ($uninstallHits.Count -ge 1)
  $msixPresent = $false
  $msixAbsentConfirmed = $false
  try {
    $msixPackages = @(Get-AppxPackage -Name "Microsoft.PowerShell" -ErrorAction Stop)
    $msixPresent = $msixPackages.Count -gt 0
    $msixAbsentConfirmed = -not $msixPresent
  } catch {
    $msixAbsentConfirmed = $false
  }

  return New-PowerShellHostInstallEvidence `
    -MsiPwshPresent:$msiPwshPresent `
    -MsiPwshPath $(if ($msiPwshPresent) { $pwshPath } else { "" }) `
    -MsiUninstallCount $uninstallHits.Count `
    -MsiCorroborated:$msiCorroborated `
    -MsixAbsentConfirmed:$msixAbsentConfirmed `
    -MsixPresent:$msixPresent `
    -Notes ("uninstall_hits={0}" -f $uninstallHits.Count)
}

function Get-PowerShellMsiMsixHoldEvidenceIdentity {
  param(
    [string]$VersionBefore,
    [string]$VersionTarget,
    [object]$HostEvidence
  )
  $path = if ($null -eq $HostEvidence) { "" } else { [string]$HostEvidence.MsiPwshPath }
  $count = if ($null -eq $HostEvidence) { 0 } else { [int]$HostEvidence.MsiUninstallCount }
  $material = "Microsoft.PowerShell|msi|{0}|uninstalls={1}|msix-absent|before={2}|target={3}" -f $path, $count, $VersionBefore, $VersionTarget
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($material)
    return (($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") }) -join "")
  } finally {
    $sha.Dispose()
  }
}

function Test-PowerShellMsiMsixMigrationHold {
  param(
    [string]$PackageId,
    [string]$VersionBefore,
    [string]$VersionTarget,
    [AllowNull()][object]$HostEvidence = $null
  )
  $decision = [pscustomobject]@{
    Apply = $false
    Reason = "unchecked"
    EvidenceIdentity = ""
    Message = ""
  }
  # Exact WinGet package ID only; display-name matches never authorize a HOLD.
  if ($PackageId -ne "Microsoft.PowerShell") {
    $decision.Reason = "package-id-mismatch"
    return $decision
  }
  if (-not (Test-IsPowerShell76FamilyVersion $VersionBefore)) {
    $decision.Reason = "before-not-76-family"
    return $decision
  }
  if (-not (Test-IsPowerShell77OrNewerVersion $VersionTarget)) {
    $decision.Reason = "target-not-77-or-newer"
    return $decision
  }

  $evidence = if ($null -ne $HostEvidence) { $HostEvidence } else { Get-PowerShellHostInstallEvidence }
  if ($null -eq $evidence -or -not $evidence.MsiCorroborated -or -not $evidence.MsixAbsentConfirmed -or $evidence.MsixPresent) {
    $decision.Reason = "host-evidence-not-corroborated"
    return $decision
  }

  $identity = Get-PowerShellMsiMsixHoldEvidenceIdentity $VersionBefore $VersionTarget $evidence
  $decision.Apply = $true
  $decision.Reason = "pinned-msi-76-msix-migration-hold"
  $decision.EvidenceIdentity = $identity
  $decision.Message = (
    "HOLD/SKIPPED: pinned MSI PowerShell {0}; WinGet candidate {1} is MSIX-only beginning 7.7. " +
    "Unsupported winget upgrade --id Microsoft.PowerShell --exact not attempted. " +
    "EvidenceIdentity={2}. Candidate preserved for optional vendor MSIX migration " +
    "(see docs/UPDATE.md, PowerShell MSI/MSIX hold). Not updated."
  ) -f $VersionBefore, $VersionTarget, $identity
  return $decision
}

function Get-WinGetDuplicateMessage {
  param([string]$PackageId)
  $ambiguous = "ambiguous repeated package id; not proof of duplicate installations; inspect scope, architecture, channel and owner before action"
  if ($PackageId -ne "GitHub.cli" -or $SelfTestWinGetInventory) { return $ambiguous }
  try {
    $diagnostic = Join-Path $PSScriptRoot "../../config/windows/Diagnose-GitHubCliShadow.ps1"
    $evidence = (& $diagnostic | Out-String | ConvertFrom-Json -ErrorAction Stop)
    $files = @($evidence.commands | ForEach-Object { $_.meta } | Where-Object {
      $_.path -and $_.signature_status -eq "Valid" -and $_.signer -match 'GitHub'
    } | Sort-Object -Property path -Unique)
    $versions = @($files | Select-Object -ExpandProperty product_version -Unique)
    if ($files.Count -lt 2 -or $versions.Count -lt 2) { return "$ambiguous; see make diagnose-windows-gh (#303)" }
    $resolved = @($files | Where-Object { $_.path -eq $evidence.resolved.source })
    $newest = $files | Sort-Object { [version]$_.product_version } -Descending | Select-Object -First 1
    $classification = "verified coexisting signed installations; PATH resolution unverified"
    if ($resolved.Count -eq 1) {
      $classification = if ([version]$resolved[0].product_version -lt [version]$newest.product_version) {
        "verified Windows PATH shadow"
      } else { "verified coexisting signed installations; modern version resolves" }
    }
    $paths = ($files | ForEach-Object { "$($_.path) version=$($_.product_version) owner=Windows host / signed GitHub binary (installer registration: #303)" }) -join "; "
    return "$classification; $paths; resolved=$($evidence.resolved.source); #303 host repair remains gated; no automatic cleanup"
  } catch {
    return "$ambiguous; gh evidence unavailable; see make diagnose-windows-gh (#303)"
  }
}

function Get-WinGetRowKey {
  param([object]$Row)
  if (($null -eq $Row) -or [string]::IsNullOrWhiteSpace($Row.PackageId)) { return "" }
  return $Row.PackageId.ToLowerInvariant()
}

function New-WinGetRowMap {
  param([object[]]$Rows)
  $map = @{}
  foreach ($row in $Rows) {
    $key = Get-WinGetRowKey $row
    if (-not [string]::IsNullOrWhiteSpace($key) -and -not $map.ContainsKey($key)) {
      $map[$key] = $row
    }
  }
  return $map
}

function Get-WinGetDuplicateCounts {
  param([object[]]$Rows)
  $counts = @{}
  foreach ($row in $Rows) {
    $key = Get-WinGetRowKey $row
    if ([string]::IsNullOrWhiteSpace($key)) { continue }
    if (-not $counts.ContainsKey($key)) { $counts[$key] = 0 }
    $counts[$key]++
  }
  return $counts
}

function Update-WinGetInventory {
  param(
    [string]$InstalledText,
    [string]$NormalUpgradeText,
    [string]$IncludeUnknownUpgradeText,
    [bool]$IncludeUnknownEnabled,
    [string]$InstalledSource = ""
  )
  Write-TsvNoBom -Path $WinGetInventoryFile -Lines @("package_id`tpackage_name`tinstalled_version`tavailable_version`tsource`tcoverage_status`tupdate_selected`tduplicate_count`tmessage")
  Write-TsvNoBom -Path $WinGetSnapshotFile -Lines @("tool`tpackage_id`tversion_before`tversion_after`tresult")

  $installedRows = @(Get-WinGetTableRowsFromText $InstalledText)
  $normalUpgradeRows = @(Get-WinGetPackagePlanFromText $NormalUpgradeText)
  $includeUnknownRows = @(Get-WinGetPackagePlanFromText $IncludeUnknownUpgradeText)
  $normalMap = New-WinGetRowMap $normalUpgradeRows
  $includeUnknownMap = New-WinGetRowMap $includeUnknownRows
  $duplicateCounts = Get-WinGetDuplicateCounts $installedRows
  $seen = @{}
  $inventoryRows = New-Object System.Collections.ArrayList
  $duplicateMessages = @{}

  foreach ($row in $installedRows) {
    # WinGet omits Source when list is explicitly filtered to one source.
    # Only that caller-supplied provenance may fill a canonical, untruncated ID;
    # ARP/MSIX identities and arbitrary unfiltered input remain unresolved.
    if ([string]::IsNullOrWhiteSpace($row.Source) -and $InstalledSource -eq "winget" -and $row.PackageId -match '^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+$') {
      $row.Source = $InstalledSource
    }
    $key = Get-WinGetRowKey $row
    $duplicateCount = if (-not [string]::IsNullOrWhiteSpace($key) -and $duplicateCounts.ContainsKey($key)) { [int]$duplicateCounts[$key] } else { 1 }
    $status = "covered-no-update"
    $available = ""
    $selected = $false
    $message = "recognized by WinGet; no update available"
    if ([string]::IsNullOrWhiteSpace($row.PackageId) -or [string]::IsNullOrWhiteSpace($row.Source)) {
      $status = "ambiguous-or-unmanaged"
      $message = "missing reliable package id or source"
    } elseif ($normalMap.ContainsKey($key)) {
      $status = "upgradeable"
      $available = $normalMap[$key].AvailableVersion
      $selected = $true
      $message = "selected for update"
    } elseif ($includeUnknownMap.ContainsKey($key)) {
      $status = "unknown-version"
      $available = $includeUnknownMap[$key].AvailableVersion
      $selected = $IncludeUnknownEnabled
      $message = if ($IncludeUnknownEnabled) { "selected by include-unknown opt-in" } else { "not selected; include-unknown is opt-in" }
    }
    if ($duplicateCount -gt 1) {
      if (-not $duplicateMessages.ContainsKey($key)) {
        $duplicateMessages[$key] = Get-WinGetDuplicateMessage $row.PackageId
      }
      $message = "$message; multiple installed entries share the same WinGet package id; $($duplicateMessages[$key])"
    }
    [void]$inventoryRows.Add([pscustomobject]@{
      PackageId = $row.PackageId
      PackageName = $row.PackageName
      InstalledVersion = $row.CurrentVersion
      AvailableVersion = $available
      Source = $row.Source
      CoverageStatus = $status
      UpdateSelected = $selected
      DuplicateCount = $duplicateCount
      Message = $message
    })
    if (-not [string]::IsNullOrWhiteSpace($key)) { $seen[$key] = $true }
  }

  foreach ($row in $includeUnknownRows) {
    $key = Get-WinGetRowKey $row
    if ([string]::IsNullOrWhiteSpace($key) -or $seen.ContainsKey($key)) { continue }
    $selected = $IncludeUnknownEnabled
    [void]$inventoryRows.Add([pscustomobject]@{
      PackageId = $row.PackageId
      PackageName = $row.PackageName
      InstalledVersion = $row.CurrentVersion
      AvailableVersion = $row.AvailableVersion
      Source = $row.Source
      CoverageStatus = if ($normalMap.ContainsKey($key)) { "upgradeable" } else { "unknown-version" }
      UpdateSelected = $selected
      DuplicateCount = 1
      Message = if ($selected) { "selected by include-unknown opt-in" } else { "not selected; include-unknown is opt-in" }
    })
  }

  foreach ($item in $inventoryRows) {
    Add-WinGetInventoryResult $item.PackageId $item.PackageName $item.InstalledVersion $item.AvailableVersion $item.Source $item.CoverageStatus $item.UpdateSelected $item.DuplicateCount $item.Message
  }

  $rows = @(Import-Csv -Path $WinGetInventoryFile -Delimiter "`t" -ErrorAction SilentlyContinue)
  $script:WinGetInventorySummary = [pscustomobject]@{
    Recognized = @($rows | Where-Object { $_.coverage_status -in @("covered-no-update", "upgradeable", "unknown-version") }).Count
    Upgradeable = @($rows | Where-Object { $_.coverage_status -eq "upgradeable" }).Count
    Unknown = @($rows | Where-Object { $_.coverage_status -eq "unknown-version" }).Count
    Ambiguous = @($rows | Where-Object { $_.coverage_status -eq "ambiguous-or-unmanaged" }).Count
    Duplicates = @($rows | Where-Object { [int]($_.duplicate_count) -gt 1 } | Select-Object -ExpandProperty package_id -Unique).Count
  }

  Write-WinGetTrackedToolsSnapshot -InventoryRows $rows
  if ($VerbosePreference -ne "SilentlyContinue") {
    Write-Verbose "WinGet inventory preview:"
    $rows | Select-Object -First 10 | ForEach-Object {
      Write-Verbose ("  {0} [{1}] {2} selected={3}" -f $_.package_name, $_.package_id, $_.coverage_status, $_.update_selected)
    }
  }
}

function Write-WinGetTrackedToolsSnapshot {
  param([object[]]$InventoryRows)
  $tracked = @(
    [pscustomobject]@{ Tool = "GitHub CLI"; PackageId = "GitHub.cli" },
    [pscustomobject]@{ Tool = "Pandoc"; PackageId = "JohnMacFarlane.Pandoc" },
    [pscustomobject]@{ Tool = "Visual Studio Code"; PackageId = "Microsoft.VisualStudioCode" },
    [pscustomobject]@{ Tool = "Cursor"; PackageId = "Anysphere.Cursor" },
    [pscustomobject]@{ Tool = "WSL"; PackageId = "Microsoft.WSL" }
  )
  $upgradeRows = @()
  if (Test-Path $WinGetResultFile) {
    $upgradeRows = @(Import-Csv -Path $WinGetResultFile -Delimiter "`t" -ErrorAction SilentlyContinue)
  }
  foreach ($tool in $tracked) {
    $inventory = @($InventoryRows | Where-Object { $_.package_id -eq $tool.PackageId })
    if ($inventory.Count -gt 1) {
      $duplicateResult = if (@($upgradeRows | Where-Object { $_.package_id -eq $tool.PackageId -and $_.status -eq "FAIL" }).Count -gt 0) { "failed" } else { "ambiguous" }
      Add-WinGetSnapshotResult $tool.Tool $tool.PackageId (($inventory.installed_version | Select-Object -Unique) -join ", ") "" $duplicateResult
      continue
    }
    if ($inventory.Count -eq 0) {
      Add-WinGetSnapshotResult $tool.Tool $tool.PackageId "" "" "missing"
      continue
    }
    $before = $inventory[0].installed_version
    $after = $before
    $result = "unchanged"
    $upgrade = @($upgradeRows | Where-Object { $_.package_id -eq $tool.PackageId } | Select-Object -First 1)
    if ($upgrade.Count -gt 0) {
      $after = $upgrade[0].version_after
      $result = if ($upgrade[0].status -eq "OK" -and [string]::IsNullOrWhiteSpace($after)) {
        "warning"
      } elseif ($upgrade[0].status -eq "OK" -and $after -ne $before) {
        "updated"
      } elseif ($upgrade[0].status -eq "OK") {
        "unchanged"
      } else {
        $upgrade[0].status.ToLowerInvariant()
      }
    } elseif (($inventory[0].coverage_status -eq "upgradeable" -or $inventory[0].coverage_status -eq "unknown-version") -and $inventory[0].update_selected -eq "true") {
      $after = if ([string]::IsNullOrWhiteSpace($inventory[0].available_version)) { $before } else { $inventory[0].available_version }
      $result = "pending"
    }
    Add-WinGetSnapshotResult $tool.Tool $tool.PackageId $before $after $result
  }
}

function Write-WinGetPlan {
  param([object[]]$Packages, [bool]$RetryMode)
  if ($Packages.Count -eq 0) { return }
  if ($RetryMode) {
    Write-Host ""
    Write-Host "Retry plan:"
  } else {
    Write-Host ""
    Write-Host "Plan:"
  }
  for ($i = 0; $i -lt $Packages.Count; $i++) {
    $package = $Packages[$i]
    Write-Host ("  {0}. {1} [{2}] {3} -> {4}" -f ($i + 1), $package.PackageName, $package.PackageId, $package.CurrentVersion, $package.AvailableVersion)
  }
}

function Write-WinGetNoPackages {
  param([int]$ElapsedSeconds)
  Write-Host ("OK no packages to upgrade in {0}s" -f $ElapsedSeconds)
  $script:WinGetConsoleSummary = [pscustomobject]@{
    Planned = 0
    Updated = 0
    Failed = 0
    NoPackages = $true
    FailedRows = @()
    RetryMode = $false
  }
}

function Invoke-NativeCaptured {
  param(
    [string]$LogName,
    [string]$FileName,
    [string[]]$NativeArguments,
    [string]$OutputEncoding = "utf8"
  )
  $log = Join-Path $LogDir $LogName
  $start = Get-Date
  $encoding = Get-NativeEncoding $OutputEncoding
  $argumentString = Join-NativeArguments -NativeArguments $NativeArguments
  $content = ""
  $code = $null
  try {
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $FileName
    $psi.Arguments = $argumentString
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = $encoding
    $psi.StandardErrorEncoding = $encoding
    $psi.CreateNoWindow = $true
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi
    [void]$process.Start()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $code = [int]$process.ExitCode
    $content = (($stdoutTask.Result, $stderrTask.Result) | Where-Object { -not [string]::IsNullOrEmpty($_) }) -join [Environment]::NewLine
    $content = $content -replace "`r`n", "`n" -replace "`r", "`n"
  } catch {
    $content = $_.Exception.ToString()
  } finally {
    if ($null -ne $process) { $process.Dispose() }
  }
  [System.IO.File]::WriteAllText($log, $content, [System.Text.UTF8Encoding]::new($false))
  return [pscustomobject]@{
    ExitCode = $code
    Content = $content
    LogPath = $log
    Elapsed = [int]((Get-Date) - $start).TotalSeconds
  }
}

function Invoke-WinGetPackageUpgrades {
  param([object[]]$Packages, [bool]$IncludeUnknownEnabled, [bool]$RetryMode)
  $updated = 0
  $failed = 0
  $warned = 0
  $skipped = 0
  Write-Host ""
  Write-Host "Upgrading:"
  for ($i = 0; $i -lt $Packages.Count; $i++) {
    $package = $Packages[$i]
    $logName = "windows-winget-upgrade-{0:D3}-{1}.log" -f ($i + 1), (Get-SafeLogToken $package.PackageId)
    $log = Join-Path $LogDir $logName
    Write-Host ("  [{0}/{1}] {2} [{3}]" -f ($i + 1), $Packages.Count, $package.PackageName, $package.PackageId)
    Write-Host ("        {0} -> {1}" -f $package.CurrentVersion, $package.AvailableVersion)
    # Structured progress for the compact maintenance wrapper. Metadata comes
    # from the already-discovered WinGet upgrade plan, never installer chatter.
    Write-Host ("@@WINGET_PROGRESS@@`t{0}`t{1}`t{2}`t{3}" -f (ConvertTo-TsvValue $package.PackageName), (ConvertTo-TsvValue $package.PackageId), (ConvertTo-TsvValue $package.CurrentVersion), (ConvertTo-TsvValue $package.AvailableVersion))

    # The MSI/MSIX hold is PowerShell-specific. Do not invoke its host probe
    # (or require its helper) when upgrading unrelated packages.
    $hold = $null
    if ($package.PackageId -eq "Microsoft.PowerShell") {
      $hold = Test-PowerShellMsiMsixMigrationHold -PackageId $package.PackageId -VersionBefore $package.CurrentVersion -VersionTarget $package.AvailableVersion
    }
    if ($null -ne $hold -and $hold.Apply) {
      $status = "HOLD"
      $code = ""
      $elapsed = 0
      $versionAfter = $package.CurrentVersion
      $message = $hold.Message
      [System.IO.File]::WriteAllText($log, $message, [System.Text.UTF8Encoding]::new($false))
      $skipped++
      Write-Host ("        HOLD/SKIPPED MSI pin 7.6; MSIX migration candidate {0}; not updated" -f $package.AvailableVersion)
      Add-WinGetDetailedResult $package.PackageId $package.PackageName $package.CurrentVersion $package.AvailableVersion $versionAfter $status $code $elapsed $log $message
      Add-Result "WARN" "WinGet package $($package.PackageName) [$($package.PackageId)]" "$($package.CurrentVersion) -> candidate $($package.AvailableVersion); $message; log: $log"
      continue
    }

    $arguments = @("upgrade", "--id", $package.PackageId, "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements")
    if ($env:DOTFILES_MAINTENANCE_NONINTERACTIVE -eq "1") { $arguments += "--disable-interactivity" }
    if ($IncludeUnknownEnabled) { $arguments += "--include-unknown" }
    Write-Verbose "Package log: $log"
    $start = Get-Date
    $verboseNativeOutput = ($VerbosePreference -ne "SilentlyContinue")
    $code = Invoke-WinGetLiveFiltered -FileName "winget" -NativeArguments $arguments -LogPath $log -OutputEncoding "utf8" -DisplayOutput $verboseNativeOutput -VerboseOutput $true
    $content = if (Test-Path $log) { Get-Content -Path $log -Raw -Encoding UTF8 -ErrorAction SilentlyContinue } else { "" }
    $elapsed = [int]((Get-Date) - $start).TotalSeconds
    $versionAfter = ""
    $resultLog = $log
    $status = "OK"
    $message = "verification_state=CONFIRMED; updated successfully"
    if ($code -ne 0) {
      $status = "FAIL"
      $failed++
      if ($package.PackageId -eq "JohnMacFarlane.Pandoc" -and ("$code" -eq "1603" -or $content -match '(?i)(\b1603\b|0x80070643)')) {
        $msiEvidence = Get-PandocMsiEvidence $start
        if (-not [string]::IsNullOrWhiteSpace($msiEvidence)) {
          Add-TsvLineNoBom -Path $log -Line ([Environment]::NewLine + $msiEvidence)
          $content += [Environment]::NewLine + $msiEvidence
        }
      }
      $message = "verification_state=FAILED; " + (Get-WinGetKnownMessage $code $content $package.PackageId)
      Write-Host ("        WARN failed exit {0}; log: {1}" -f $code, $log)
    } else {
      $verify = Invoke-NativeCaptured ("windows-winget-verify-{0:D3}-{1}.log" -f ($i + 1), (Get-SafeLogToken $package.PackageId)) "winget" @("list", "--id", $package.PackageId, "--exact", "--disable-interactivity") "utf8"
      Write-Verbose "Verification log: $($verify.LogPath)"
      $verification = if ($verify.ExitCode -eq 0) {
        Get-WinGetInstalledEvidenceFromText $verify.Content $package.PackageId
      } else {
        [pscustomobject]@{ PackageId=$package.PackageId; MatchCount=0; Version=""; Scope="unknown-or-ambiguous" }
      }
      $versionAfter = $verification.Version
      if ([string]::IsNullOrWhiteSpace($versionAfter)) {
        $resultLog = $verify.LogPath
        $status = "WARN"
        $warned++
        $message = "verification_status=WARN; verification_state=PENDING_VERIFICATION; could not parse final installed version; expected $($package.AvailableVersion)"
        Write-Host ("        WARN verification ambiguous; log: {0}" -f $resultLog)
      } else {
        $versionDecision = Get-WinGetVerifiedVersionDecision $package.PackageId $package.CurrentVersion $package.AvailableVersion $versionAfter $verification.MatchCount
        if (-not $versionDecision.Confirmed) {
        $resultLog = $verify.LogPath
        $status = "WARN"
        $warned++
        $message = "verification_status=WARN; verification_state=PENDING_VERIFICATION; installed version $versionAfter differs from target $($package.AvailableVersion); $($versionDecision.Message)"
        if ($content -match '(?i)(restart (?:the )?application|application restart (?:pending|required)|reinicie (?:la )?aplicaci[o\u00f3]n|reinici(?:ar|e).{0,40}aplicaci)') {
          $message = "verification_status=WARN; verification_state=PENDING_VERIFICATION; application restart pending/required; installer exit=0 but installed version still $versionAfter; target $($package.AvailableVersion); not verified"
        }
        Write-Host ("        WARN verification ambiguous; log: {0}" -f $resultLog)
        } else {
          $updated++
          $message = "verification_state=CONFIRMED; verification_match=$($versionDecision.State); $($versionDecision.Message)"
          Write-Host ("        OK updated in {0}s ({1})" -f $elapsed, $versionDecision.State)
        }
      }
    }
    Add-WinGetDetailedResult $package.PackageId $package.PackageName $package.CurrentVersion $package.AvailableVersion $versionAfter $status $code $elapsed $resultLog $message
    if ($status -eq "OK") {
      Add-Result "OK" "WinGet package $($package.PackageName) [$($package.PackageId)]" "$($package.CurrentVersion) -> $versionAfter; log: $log"
    } elseif ($status -eq "WARN") {
      $observedAfter = if ([string]::IsNullOrWhiteSpace($versionAfter)) { "unknown/not verified" } else { $versionAfter }
      Add-Result "WARN" "WinGet package $($package.PackageName) [$($package.PackageId)]" "$($package.CurrentVersion) -> $observedAfter; target=$($package.AvailableVersion); $message; log: $resultLog"
    } else {
      Add-Result "WARN" "WinGet package $($package.PackageName) [$($package.PackageId)]" "$($package.CurrentVersion) -> $($package.AvailableVersion) exit $code; $message; log: $log"
    }
  }
  return [pscustomobject]@{
    Planned = $Packages.Count
    Updated = $updated
    Warned = $warned
    Failed = $failed
    Skipped = $skipped
    RetryMode = $RetryMode
  }
}

function Write-WinGetPackageSummary {
  param([object]$Summary)
  $rows = @(Import-Csv -Path $WinGetResultFile -Delimiter "`t" -ErrorAction SilentlyContinue)
  $heldRows = @($rows | Where-Object { $_.status -eq "HOLD" })
  $failedRows = @($rows | Where-Object { $_.status -notin @("OK", "HOLD") })
  $status = if (($failedRows.Count -eq 0) -and ($heldRows.Count -eq 0)) { "OK" } else { "WARN" }
  Write-Host ""
  Write-Host "==> WinGet package summary"
  if ($Summary.RetryMode) {
    Write-Host ("{0} {1} planned, {2} updated, {3} still failed" -f $status, $Summary.Planned, $Summary.Updated, $failedRows.Count)
  } else {
    Write-Host ("{0} {1} planned, {2} updated, {3} failed, {4} skipped" -f $status, $Summary.Planned, $Summary.Updated, $failedRows.Count, $Summary.Skipped)
  }
  $updatedRows = @($rows | Where-Object { $_.status -eq "OK" })
  if ($updatedRows.Count -gt 0) {
    Write-Host ""
    Write-Host "Updated:"
    foreach ($row in $updatedRows) {
      Write-Host ("  OK {0} {1} -> {2}" -f $row.package_name, $row.version_before, $row.version_after)
    }
  }
  if ($heldRows.Count -gt 0) {
    Write-Host ""
    Write-Host "Held:"
    foreach ($row in $heldRows) {
      $target = if ([string]::IsNullOrWhiteSpace($row.version_target)) { $row.version_after } else { $row.version_target }
      Write-Host ("  HOLD/SKIPPED {0} {1} -> candidate {2}" -f $row.package_name, $row.version_before, $target)
      Write-Host ("    message: {0}" -f $row.message)
    }
  }
  if ($failedRows.Count -gt 0) {
    Write-Host ""
    Write-Host "Failed:"
    foreach ($row in $failedRows) {
      $target = if ([string]::IsNullOrWhiteSpace($row.version_target)) { $row.version_after } else { $row.version_target }
      Write-Host ("  WARN {0} {1} -> {2} exit {3}" -f $row.package_name, $row.version_before, $target, $row.exit_code)
      Write-Host ("    message: {0}" -f $row.message)
    }
    # Known-incompatible mismatches keep their FAIL row and migration advice but
    # are never offered as automated retry candidates.
    $incompatibleRows = @($failedRows | Where-Object { Test-WinGetUpdateTechnologyMismatch $_.exit_code $_.message })
    $retryableRows = @($failedRows | Where-Object { -not (Test-WinGetUpdateTechnologyMismatch $_.exit_code $_.message) })
    if ($retryableRows.Count -gt 0) {
      Write-Host ""
      Write-Host ("Retry failed packages: .\scripts\update\update-windows.ps1 -RetryFailedFromTsv `"{0}`"" -f $WinGetResultFile)
    } elseif ($incompatibleRows.Count -gt 0) {
      Write-Host ""
      Write-Host "No automated retry: known-incompatible installer-technology mismatch (0x8A15008E) is permanent; follow the documented human migration (backup settings; uninstall/install exact id with version check): docs/WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md"
    }
  }
  Write-Host "WinGet package results: $WinGetResultFile"
}

function Set-WinGetConsoleSummary {
  param([object]$Summary)
  $rows = @(Import-Csv -Path $WinGetResultFile -Delimiter "`t" -ErrorAction SilentlyContinue)
  $failedRows = @($rows | Where-Object { $_.status -eq "FAIL" })
  $warnedRows = @($rows | Where-Object { $_.status -eq "WARN" })
  $heldRows = @($rows | Where-Object { $_.status -eq "HOLD" })
  if (Test-Path $WinGetInventoryFile) {
    $inventoryRows = @(Import-Csv -Path $WinGetInventoryFile -Delimiter "`t" -ErrorAction SilentlyContinue)
    Write-TsvNoBom -Path $WinGetSnapshotFile -Lines @("tool`tpackage_id`tversion_before`tversion_after`tresult")
    Write-WinGetTrackedToolsSnapshot -InventoryRows $inventoryRows
  }
  $script:WinGetConsoleSummary = [pscustomobject]@{
    Planned = $Summary.Planned
    Updated = $Summary.Updated
    Failed = $failedRows.Count
    Warned = $warnedRows.Count
    PendingRows = @($warnedRows | Where-Object { "$($_.exit_code)" -eq "0" })
    Held = $heldRows.Count
    Skipped = if ($null -ne $Summary.Skipped) { [int]$Summary.Skipped } else { $heldRows.Count }
    NoPackages = $false
    FailedRows = $failedRows
    HeldRows = $heldRows
    RetryMode = $Summary.RetryMode
  }
}

function Get-WslConsoleSummary {
  param([string]$StatusText, [AllowNull()][object]$StatusCode, [AllowNull()][object]$UpdateCode)
  if (($StatusCode -ne 0) -or ($UpdateCode -ne 0)) {
    return "WSL: warnings; see logs"
  }
  $distro = ""
  $version = ""
  foreach ($line in (($StatusText -replace "`r", "`n") -split "`n")) {
    if ($line -match '(?i)^\s*Default Distribution:\s*(.+)$') { $distro = $Matches[1].Trim() }
    if ($line -match '(?i)^\s*Distribuci(?:o|\u00f3)n predeterminada:\s*(.+)$') { $distro = $Matches[1].Trim() }
    if ($line -match '(?i)^\s*Default Version:\s*(.+)$') { $version = $Matches[1].Trim() }
    if ($line -match '(?i)^\s*Versi(?:o|\u00f3)n predeterminada:\s*(.+)$') { $version = $Matches[1].Trim() }
  }
  if (-not [string]::IsNullOrWhiteSpace($distro) -and -not [string]::IsNullOrWhiteSpace($version)) {
    return "WSL: $distro, version $version, up to date"
  }
  if (-not [string]::IsNullOrWhiteSpace($distro)) {
    return "WSL: $distro, up to date"
  }
  return "WSL: up to date"
}

function Format-WinGetSummaryValue {
  param([AllowNull()][object]$Value, [int]$Width)
  $text = if ($null -eq $Value) { "" } else { [string]$Value }
  if (($Width -gt 3) -and ($text.Length -gt $Width)) {
    return $text.Substring(0, $Width - 3) + "..."
  }
  return $text
}

function Get-WinGetSummaryResultColor {
  param([AllowNull()][object]$Result)
  $text = if ($null -eq $Result) { "" } else { ([string]$Result).Trim().ToLowerInvariant() }
  switch ($text) {
    "unchanged" { return "" }
    { $_ -in @("updated", "installed") } { return "Green" }
    { $_ -in @("warn", "warning", "skipped", "hold", "unknown", "ambiguous") } { return "Yellow" }
    { $_ -in @("fail", "failed", "error") } { return "Red" }
    default {
      if (($text -like "*unknown*") -or ($text -like "*ambiguous*") -or ($text -like "*warn*") -or ($text -like "*skipped*") -or ($text -like "*hold*")) { return "Yellow" }
      if (($text -like "*fail*") -or ($text -like "*error*")) { return "Red" }
      return ""
    }
  }
}

function Test-WinGetSummaryResultColorContract {
  $cases = @(
    @{ Result = "unchanged"; Color = "" },
    @{ Result = " updated "; Color = "Green" },
    @{ Result = "installed"; Color = "Green" },
    @{ Result = "warn"; Color = "Yellow" },
    @{ Result = " WARNING "; Color = "Yellow" },
    @{ Result = "skipped"; Color = "Yellow" },
    @{ Result = "hold"; Color = "Yellow" },
    @{ Result = "unknown-version"; Color = "Yellow" },
    @{ Result = "ambiguous-or-unmanaged"; Color = "Yellow" },
    @{ Result = "fail"; Color = "Red" },
    @{ Result = " failed "; Color = "Red" },
    @{ Result = "error"; Color = "Red" },
    @{ Result = "pending"; Color = "" }
  )
  foreach ($case in $cases) {
    $actual = Get-WinGetSummaryResultColor $case.Result
    if ($actual -ne $case.Color) {
      Write-Host ("WARN result color mismatch for '{0}': expected '{1}', got '{2}'" -f $case.Result, $case.Color, $actual)
      return $false
    }
  }
  return $true
}

function Get-WinGetManagedInventoryDisplayRows {
  if (-not (Test-Path $WinGetInventoryFile)) { return @() }
  $inventoryRows = @(Import-Csv -Path $WinGetInventoryFile -Delimiter "`t" -ErrorAction SilentlyContinue | Where-Object {
    $_.coverage_status -in @("covered-no-update", "upgradeable", "unknown-version")
  })
  $resultRowsById = @{}
  if (Test-Path $WinGetResultFile) {
    foreach ($row in @(Import-Csv -Path $WinGetResultFile -Delimiter "`t" -ErrorAction SilentlyContinue)) {
      if (-not [string]::IsNullOrWhiteSpace($row.package_id)) {
        $resultRowsById[$row.package_id] = $row
      }
    }
  }

  $displayRows = New-Object System.Collections.ArrayList
  foreach ($row in $inventoryRows) {
    $before = $row.installed_version
    $after = $row.installed_version
    $result = "unchanged"
    $resultRow = if ($resultRowsById.ContainsKey($row.package_id)) { $resultRowsById[$row.package_id] } else { $null }

    if ($row.coverage_status -eq "upgradeable") {
      if ($null -ne $resultRow) {
        $before = if ([string]::IsNullOrWhiteSpace($resultRow.version_before)) { $row.installed_version } else { $resultRow.version_before }
        if ($resultRow.status -eq "OK") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $resultRow.version_target } else { $resultRow.version_after }
          $result = "updated"
        } elseif ($resultRow.status -eq "FAIL") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "failed"
        } elseif ($resultRow.status -eq "HOLD") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "hold"
        } else {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "warning"
        }
      } else {
        $result = "pending"
      }
    } elseif ($row.coverage_status -eq "unknown-version") {
      $result = "unknown-version"
      if ($null -ne $resultRow) {
        $before = if ([string]::IsNullOrWhiteSpace($resultRow.version_before)) { $row.installed_version } else { $resultRow.version_before }
        if ($resultRow.status -eq "OK") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $row.installed_version } else { $resultRow.version_after }
          $result = "updated"
        } elseif ($resultRow.status -eq "FAIL") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "failed"
        } elseif ($resultRow.status -eq "HOLD") {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "hold"
        } else {
          $after = if ([string]::IsNullOrWhiteSpace($resultRow.version_after)) { $before } else { $resultRow.version_after }
          $result = "warning"
        }
      }
    }

    if ([int]$row.duplicate_count -gt 1) {
      if ($result -ne "failed") { $result = "ambiguous" }
      $after = "unknown/not verified"
    }
    if ([string]::IsNullOrWhiteSpace($after)) { $after = $before }
    [void]$displayRows.Add([pscustomobject]@{
      PackageName = $row.package_name
      PackageId = $row.package_id
      Before = $before
      After = $after
      Result = $result
    })
  }
  return @($displayRows)
}

function Get-WindowsUpdateExitCode {
  # Native process success must agree with the persisted command/package evidence.
  if (Test-Path $ResultFile) {
    $rows = @(Import-Csv -LiteralPath $ResultFile -Delimiter "`t" -Header "status", "area", "name", "message")
    if (@($rows | Where-Object { $_.status -in @("FAIL", "INCIDENT") }).Count -gt 0) { return 1 }
  }
  if (Test-Path $WinGetResultFile) {
    $rows = @(Import-Csv -LiteralPath $WinGetResultFile -Delimiter "`t")
    if (@($rows | Where-Object { $_.status -eq "FAIL" }).Count -gt 0) { return 1 }
  }
  return 0
}

function Write-WindowsSemanticSummary {
  $resultRows = @()
  if (Test-Path $ResultFile) {
    $resultRows = @(Import-Csv -Path $ResultFile -Delimiter "`t" -Header "status", "area", "name", "message" | Where-Object { -not [string]::IsNullOrWhiteSpace($_.status) })
  }
  $warningRows = @($resultRows | Where-Object { $_.status -match '^(WARN|FAIL|INCIDENT)$' })
  $winGetFailures = @()
  if ($null -ne $script:WinGetConsoleSummary) {
    $winGetFailures = @($script:WinGetConsoleSummary.FailedRows)
  }
  $status = if ((Get-WindowsUpdateExitCode) -ne 0) { "FAIL" } elseif (($warningRows.Count -gt 0) -or ($winGetFailures.Count -gt 0)) { "WARN" } else { "OK" }

  Write-Host ""
  Write-Host "==> Summary"
  if ($status -eq "OK") {
    Write-Host "OK Windows update completed"
  } elseif ($status -eq "FAIL") {
    Write-Host "FAIL Windows update completed with failures"
  } else {
    Write-Host "WARN Windows update completed with warnings"
  }

  if ($null -eq $script:WinGetConsoleSummary) {
    Write-Host "WinGet: not available"
  } elseif ($script:WinGetConsoleSummary.NoPackages) {
    Write-Host "WinGet: no packages to upgrade"
  } elseif ([int]$script:WinGetConsoleSummary.Failed -gt 0) {
    Write-Host ("WinGet: FAIL (exit={0}) - {1} updated, {2} failed; inspect package evidence" -f (Get-WindowsUpdateExitCode), $script:WinGetConsoleSummary.Updated, $script:WinGetConsoleSummary.Failed)
  } elseif (($null -ne $script:WinGetConsoleSummary.Held) -and ([int]$script:WinGetConsoleSummary.Held -gt 0)) {
    Write-Host ("WinGet: HOLD/SKIPPED - {0} updated, {1} held (MSI pin); upgrade candidate preserved; not counted as FAIL or updated" -f $script:WinGetConsoleSummary.Updated, $script:WinGetConsoleSummary.Held)
  } elseif ([int]$script:WinGetConsoleSummary.Warned -gt 0) {
    Write-Host ("WinGet: WARN - {0} updated, {1} unverified; inspect package evidence" -f $script:WinGetConsoleSummary.Updated, $script:WinGetConsoleSummary.Warned)
  } else {
    Write-Host ("WinGet: {0} updated, {1} failed" -f $script:WinGetConsoleSummary.Updated, $script:WinGetConsoleSummary.Failed)
  }

  $pendingRows = @($script:WinGetConsoleSummary.PendingRows | Where-Object { $null -ne $_ })
  if ($pendingRows.Count -gt 0) {
    Write-Host ("Pending verification ({0}): installer exit=0; update not confirmed" -f $pendingRows.Count)
    foreach ($row in $pendingRows) {
      $observed = if ($row.version_after) { $row.version_after } else { "unknown/not verified" }
      Write-Host ("  PENDING_VERIFICATION {0}; observed={1}; target={2}" -f $row.package_name, $observed, $row.version_target)
    }
    if (@($pendingRows | Where-Object { $_.package_id -eq "OpenAI.ChatGPT" }).Count -gt 0) {
      Write-Host "After manually restarting ChatGPT: make maintenance-reverify-chatgpt WINGET_RESULTS=<WSL-path-to-windows-winget-results.tsv> (read-only; no reinstall)"
    }
  }

  if (-not [string]::IsNullOrWhiteSpace($script:WslConsoleSummary)) {
    Write-Host $script:WslConsoleSummary
  }

  if ($null -ne $script:WinGetInventorySummary) {
    Write-Host "WinGet coverage"
    Write-Host ("  Recognized packages:        {0}" -f $script:WinGetInventorySummary.Recognized)
    Write-Host ("  Upgrade candidates:         {0}" -f $script:WinGetInventorySummary.Upgradeable)
    Write-Host ("  Unknown-version candidates: {0}" -f $script:WinGetInventorySummary.Unknown)
    Write-Host ("  Ambiguous/unmanaged:        {0}" -f $script:WinGetInventorySummary.Ambiguous)
    Write-Host ("  Duplicate package ids:      {0}" -f $script:WinGetInventorySummary.Duplicates)
    Write-Host "  Repeated IDs are candidates, not proven duplicate programs."
    if (Test-Path $WinGetInventoryFile) {
      Import-Csv -Path $WinGetInventoryFile -Delimiter "`t" | Where-Object { [int]$_.duplicate_count -gt 1 } |
        Select-Object package_id, message -Unique | ForEach-Object { Write-Host "  $($_.package_id): $($_.message)" }
    }
    Write-Host ("  Inventory: {0}" -f $WinGetInventoryFile)
  }

  $managedRows = @(Get-WinGetManagedInventoryDisplayRows)
  if ($managedRows.Count -gt 0) {
    Write-Host "WinGet managed apps"
    Write-Host ("  {0,-34} {1,-44} {2,-14} {3,-14} {4,-15}" -f "Package", "Id", "Before", "After", "Result")
    Write-Host ("  {0,-34} {1,-44} {2,-14} {3,-14} {4,-15}" -f "----------------------------------", "--------------------------------------------", "--------------", "--------------", "---------------")
    foreach ($row in $managedRows) {
      $packageName = Format-WinGetSummaryValue $row.PackageName 34
      $packageId = Format-WinGetSummaryValue $row.PackageId 44
      $line = "  {0,-34} {1,-44} {2,-14} {3,-14} {4,-15}" -f $packageName, $packageId, $row.Before, $row.After, $row.Result
      $color = Get-WinGetSummaryResultColor $row.Result
      if ([string]::IsNullOrWhiteSpace($color)) {
        Write-Host $line
      } else {
        Write-Host $line -ForegroundColor $color
      }
    }
  }

  if ($winGetFailures.Count -gt 0) {
    Write-Host "Failed:"
    foreach ($row in $winGetFailures) {
      Write-Host ("  {0} [{1}] exit {2}" -f $row.package_name, $row.package_id, $row.exit_code)
    }
    $retryableFailures = @($winGetFailures | Where-Object { -not (Test-WinGetUpdateTechnologyMismatch $_.exit_code $_.message) })
    if ($retryableFailures.Count -gt 0) {
      Write-Host "Retry:"
      Write-Host ("  .\scripts\update\update-windows.ps1 -RetryFailedFromTsv `"{0}`"" -f $WinGetResultFile)
    } else {
      Write-Host "No automated retry: known-incompatible installer-technology mismatch (0x8A15008E) is permanent; follow the documented human migration (backup settings; uninstall/install exact id with version check): docs/WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md"
    }
  }
  Write-Host "Logs: $LogDir"
}

function Get-NonEmptyLines {
  param([string]$Path)
  if (-not (Test-Path $Path)) { return @() }
  return @(Get-Content -Path $Path -ErrorAction Stop | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
}

function Assert-LinesEqual {
  param(
    [string]$Name,
    [string[]]$Expected,
    [string[]]$Actual
  )
  if ($Expected.Count -ne $Actual.Count) {
    Write-Host "WARN $Name line count mismatch: expected $($Expected.Count), got $($Actual.Count)"
    Write-Host "Expected:"
    $Expected | ForEach-Object { Write-Host "  $_" }
    Write-Host "Actual:"
    $Actual | ForEach-Object { Write-Host "  $_" }
    return $false
  }
  for ($i = 0; $i -lt $Expected.Count; $i++) {
    if ($Expected[$i] -ne $Actual[$i]) {
      Write-Host "WARN $Name mismatch at line $($i + 1)"
      Write-Host "Expected: $($Expected[$i])"
      Write-Host "Actual:   $($Actual[$i])"
      return $false
    }
  }
  return $true
}

if ($SelfTestNativeArguments) {
  Write-Host "WorkstationKit Windows update native argument self-test"
  Write-Host "Run directory: $RunDir"
  $separator = [char]31
  $echoScript = Join-Path $RunDir "echo-native-args.ps1"
  [System.IO.File]::WriteAllText($echoScript, 'Write-Output ($args -join [char]31)', [System.Text.UTF8Encoding]::new($false))
  Run-NativeLogged "Argument self-test source" "native-args-source.log" "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $echoScript, "source", "update", "value with spaces", 'quote"inside') "utf8"
  Run-NativeLogged "Argument self-test status" "native-args-status.log" "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $echoScript, "--status") "utf8"
  $sourceLog = Get-Content -Path (Join-Path $LogDir "native-args-source.log") -Raw
  $statusLog = Get-Content -Path (Join-Path $LogDir "native-args-status.log") -Raw
  $sourceExpected = "source${separator}update${separator}value with spaces${separator}quote`"inside"
  if (($sourceLog -notlike "*$sourceExpected*") -or ($statusLog -notlike "*--status*")) {
    Add-Result "WARN" "Argument self-test" "native arguments did not reach child process"
    Write-Host "WARN native argument self-test failed"
    exit 64
  }
  Add-Result "OK" "Argument self-test" "native arguments reached child process"
  Write-Host "OK native argument self-test passed"
  exit 0
}

if ($SelfTestWinGetPackageResults) {
  Write-Host "WorkstationKit Windows update WinGet package parser self-test"
  Write-Host "Run directory: $RunDir"
  $repoRoot = Resolve-Path (Join-Path $PSScriptRoot "../..")
  $fixtureDir = Join-Path $repoRoot "tests/fixtures/winget"
  $cases = @("english-success", "english-failure", "spanish-mixed", "unknown")
  foreach ($caseName in $cases) {
    $log = Join-Path $fixtureDir "${caseName}.input.txt"
    $expected = Join-Path $fixtureDir "${caseName}.expected.tsv"
    if ((-not (Test-Path $log)) -or (-not (Test-Path $expected))) {
      Add-Result "WARN" "WinGet package parser self-test" "missing fixture for ${caseName}"
      Write-Host "WARN missing fixture for ${caseName}"
      exit 67
    }
    Set-Content -Path $ResultFile -Value "" -Encoding UTF8
    $script:LastRunCode = 0
    Add-WinGetPackageResults $log
    $actualLines = Get-NonEmptyLines $ResultFile
    $expectedLines = Get-NonEmptyLines $expected
    if (-not (Assert-LinesEqual $caseName $expectedLines $actualLines)) {
      Add-Result "WARN" "WinGet package parser self-test" "${caseName} fixture mismatch"
      exit 67
    }
    Write-Host "OK ${caseName}"
  }
  Set-Content -Path $ResultFile -Value "" -Encoding UTF8
  Add-Result "OK" "WinGet package parser self-test" "fixtures matched"
  Write-Host "OK WinGet package parser self-test passed"
  exit 0
}

if ($SelfTestWinGetPackageWorkflow) {
  Write-Host "WorkstationKit Windows update WinGet package workflow self-test"
  Write-Host "Run directory: $RunDir"
  $sample = @(
    "Name             Id                         Version       Available     Source"
    "----------------------------------------------------------------------------"
    "GitHub CLI       GitHub.cli                 2.78.0        2.79.0        winget"
    "Pandoc           JohnMacFarlane.Pandoc      3.7.0         3.8.0         winget"
    "2 upgrades available."
  ) -join [Environment]::NewLine
  $packages = @(Get-WinGetPackagePlanFromText $sample)
  if (($packages.Count -ne 2) -or ($packages[0].PackageId -ne "GitHub.cli") -or ($packages[1].AvailableVersion -ne "3.8.0")) {
    Add-Result "WARN" "WinGet package workflow self-test" "upgrade table parsing failed"
    Write-Host "WARN WinGet package workflow self-test failed"
    exit 68
  }
  Add-WinGetDetailedResult "GitHub.cli" "GitHub CLI" "2.78.0" "2.79.0" "2.79.0" "OK" 0 4 "logs/windows-winget-upgrade-001-GitHub.cli.log" "updated successfully"
  Add-WinGetDetailedResult "JohnMacFarlane.Pandoc" "Pandoc" "3.7.0" "3.8.0" "" "FAIL" 1618 5 "logs/windows-winget-upgrade-002-JohnMacFarlane.Pandoc.log" (Get-WinGetKnownMessage 1618 "")
  $retry = @(Get-WinGetRetryPlanFromTsv $WinGetResultFile)
  $header = (Get-Content -Path $WinGetResultFile -TotalCount 1)
  $previousIncludeUnknown = $env:DOTFILES_WINGET_INCLUDE_UNKNOWN
  $env:DOTFILES_WINGET_INCLUDE_UNKNOWN = "1"
  $includeUnknownFromEnv = Get-WinGetIncludeUnknownEnabled
  $env:DOTFILES_WINGET_INCLUDE_UNKNOWN = $previousIncludeUnknown
  if (($header -ne "package_id`tpackage_name`tversion_before`tversion_target`tversion_after`tstatus`texit_code`tduration_seconds`tlog_path`tmessage") -or ($retry.Count -ne 1) -or ($retry[0].PackageId -ne "JohnMacFarlane.Pandoc") -or ($retry[0].CurrentVersion -ne "3.7.0") -or (-not $includeUnknownFromEnv) -or ((Get-WinGetKnownMessage 1 "Fast Cache data not found") -notlike "*winget source reset --force*")) {
    Add-Result "WARN" "WinGet package workflow self-test" "TSV, retry, include-unknown, or known-error behavior failed"
    Write-Host "WARN WinGet package workflow self-test failed"
    exit 68
  }
  Set-Content -Path $ResultFile -Value "" -Encoding UTF8
  Add-Result "OK" "WinGet package workflow self-test" "package workflow helpers passed"
  Write-Host "OK WinGet package workflow self-test passed"
  exit 0
}

if ($SelfTestWinGetAmbiguousVerification) {
  Write-Host "WorkstationKit Windows update WinGet ambiguous verification self-test"
  Write-Host "Run directory: $RunDir"
  function Invoke-WinGetLiveFiltered {
    param(
      [string]$FileName,[string[]]$NativeArguments,[string]$LogPath,
      [string]$OutputEncoding,[bool]$DisplayOutput,[bool]$VerboseOutput
    )
    [System.IO.File]::WriteAllText($LogPath, "Successfully installed", [System.Text.UTF8Encoding]::new($false))
    return 0
  }
  function Invoke-NativeCaptured {
    param([string]$LogName,[string]$FileName,[string[]]$NativeArguments,[string]$OutputEncoding = "utf8")
    $log = Join-Path $LogDir $LogName
    $content = "Salida localizada sin una tabla de versiones reconocible"
    [System.IO.File]::WriteAllText($log, $content, [System.Text.UTF8Encoding]::new($false))
    return [pscustomobject]@{ ExitCode = 0; Content = $content; LogPath = $log; Elapsed = 0 }
  }
  $packages = @([pscustomobject]@{
    PackageName = "Cursor"
    PackageId = "Anysphere.Cursor"
    CurrentVersion = "1.0"
    AvailableVersion = "2.0"
  })
  [void](Invoke-WinGetPackageUpgrades -Packages $packages -IncludeUnknownEnabled $false -RetryMode $false)
  $row = @(Import-Csv -Path $WinGetResultFile -Delimiter "`t")[0]
  Write-WinGetTrackedToolsSnapshot -InventoryRows @([pscustomobject]@{
    package_name = "Cursor"
    package_id = "Anysphere.Cursor"
    installed_version = "1.0"
    available_version = "2.0"
    coverage_status = "upgradeable"
    update_selected = "true"
  })
  $snapshot = @(Import-Csv -Path $WinGetSnapshotFile -Delimiter "`t" | Where-Object { $_.package_id -eq "Anysphere.Cursor" })[0]
  if (($row.version_target -ne "2.0") -or (-not [string]::IsNullOrWhiteSpace($row.version_after)) -or ($row.status -ne "WARN") -or (-not [string]::IsNullOrWhiteSpace($snapshot.version_after)) -or ($snapshot.result -ne "warn")) {
    Add-Result "WARN" "WinGet ambiguous verification self-test" "target was recorded as an observed post-version"
    Write-Host "WARN WinGet ambiguous verification self-test failed"
    exit 70
  }
  Add-Result "OK" "WinGet ambiguous verification self-test" "unverified post-version remained empty"
  Write-Host "OK WinGet ambiguous verification self-test passed"
  exit 0
}

if ($SelfTestWinGetInventory) {
  Write-Host "WorkstationKit Windows update WinGet inventory self-test"
  Write-Host "Run directory: $RunDir"
  $installed = @(
    "Name                         Id                         Version   Source"
    "--------------------------------------------------------------------------"
    "GitHub CLI                   GitHub.cli                 2.94.0    winget"
    "GitHub CLI Preview           GitHub.cli                 2.94.0    winget"
    "Pandoc                       JohnMacFarlane.Pandoc      3.10      winget"
    "Failing Tool                 Example.FailingTool        1.0       winget"
    "Visual Studio Code           Microsoft.VisualStudioCode 1.124.2   winget"
    "Cursor                       Anysphere.Cursor           3.7.27    winget"
    "WSL                          Microsoft.WSL              2.7.8     winget"
    "Loose App                                               1.0"
  ) -join [Environment]::NewLine
  $normalUpgrade = @(
    "Name                         Id                         Version   Available Source"
    "---------------------------------------------------------------------------------"
    "GitHub CLI                   GitHub.cli                 2.94.0    2.95.0    winget"
    "Failing Tool                 Example.FailingTool        1.0       2.0       winget"
    "2 upgrades available."
  ) -join [Environment]::NewLine
  $includeUnknownUpgrade = @(
    "Name                         Id                         Version   Available Source"
    "---------------------------------------------------------------------------------"
    "GitHub CLI                   GitHub.cli                 2.94.0    2.95.0    winget"
    "Cursor                       Anysphere.Cursor           3.7.27    3.8.0     winget"
    "2 upgrades available."
  ) -join [Environment]::NewLine
  Update-WinGetInventory -InstalledText $installed -NormalUpgradeText $normalUpgrade -IncludeUnknownUpgradeText $includeUnknownUpgrade -IncludeUnknownEnabled (Get-WinGetIncludeUnknownEnabled)
  Add-WinGetDetailedResult "GitHub.cli" "GitHub CLI" "2.94.0" "2.95.0" "2.95.0" "OK" 0 4 "logs/windows-winget-upgrade-001-GitHub.cli.log" "updated successfully"
  Add-WinGetDetailedResult "Example.FailingTool" "Failing Tool" "1.0" "2.0" "" "FAIL" 1618 5 "logs/windows-winget-upgrade-002-Example.FailingTool.log" (Get-WinGetKnownMessage 1618 "")
  $script:WinGetConsoleSummary = [pscustomobject]@{
    Planned = 2
    Updated = 1
    Failed = 1
    NoPackages = $false
    FailedRows = @([pscustomobject]@{ package_name = "Failing Tool"; package_id = "Example.FailingTool"; exit_code = 1618 })
    RetryMode = $false
  }
  $script:WslConsoleSummary = "WSL: Ubuntu, version 2, up to date"
  if (-not (Test-WinGetSummaryResultColorContract)) {
    Write-Host "WARN WinGet inventory self-test failed: managed apps result color contract"
    exit 69
  }
  Write-WindowsSemanticSummary
  Write-Host "OK WinGet inventory self-test passed"
  exit 0
}

if ($SelfTestWinGetPresentationNoPackages) {
  Write-Verbose "Run directory: $RunDir"
  Write-Host "==> WinGet"
  Write-Verbose "WinGet sources log: $(Join-Path $LogDir "windows-winget-source.log")"
  Write-Verbose "WinGet package list log: $(Join-Path $LogDir "windows-winget-list.log")"
  Write-Host "OK sources updated in 3s"
  Add-Result "OK" "WinGet sources" "completed in 3s; log: $(Join-Path $LogDir "windows-winget-source.log")"
  Add-Result "OK" "WinGet packages" "no packages to upgrade"
  Write-WinGetNoPackages -ElapsedSeconds 4
  $script:WslConsoleSummary = "WSL: Ubuntu, version 2, up to date"
  Write-WindowsSemanticSummary
  exit 0
}

if ($SelfTestWinGetPresentationWarnings) {
  Write-Verbose "Run directory: $RunDir"
  Write-Host "==> WinGet"
  Write-Host "OK sources updated in 3s"
  $packages = @(
    [pscustomobject]@{ PackageName = "GitHub CLI"; PackageId = "GitHub.cli"; CurrentVersion = "2.78.0"; AvailableVersion = "2.79.0" },
    [pscustomobject]@{ PackageName = "Pandoc"; PackageId = "JohnMacFarlane.Pandoc"; CurrentVersion = "3.7.0"; AvailableVersion = "3.8.0" }
  )
  Write-WinGetPlan -Packages $packages -RetryMode $false
  $failedLog = Join-Path $LogDir "windows-winget-upgrade-002-JohnMacFarlane.Pandoc.log"
  Write-Host ""
  Write-Host "Upgrading:"
  Write-Host "  [1/2] GitHub CLI [GitHub.cli]"
  Write-Host "        2.78.0 -> 2.79.0"
  Write-Host "        OK updated in 58s"
  Write-Host "  [2/2] Pandoc [JohnMacFarlane.Pandoc]"
  Write-Host "        3.7.0 -> 3.8.0"
  Write-Host "        WARN failed exit 1618; log: $failedLog"
  Add-WinGetDetailedResult "GitHub.cli" "GitHub CLI" "2.78.0" "2.79.0" "2.79.0" "OK" 0 58 (Join-Path $LogDir "windows-winget-upgrade-001-GitHub.cli.log") "updated successfully"
  Add-WinGetDetailedResult "JohnMacFarlane.Pandoc" "Pandoc" "3.7.0" "3.8.0" "" "FAIL" 1618 2 $failedLog (Get-WinGetKnownMessage 1618 "")
  Add-Result "OK" "WinGet package GitHub CLI [GitHub.cli]" "2.78.0 -> 2.79.0; log: $(Join-Path $LogDir "windows-winget-upgrade-001-GitHub.cli.log")"
  $knownMessage = Get-WinGetKnownMessage 1618 ""
  Add-Result "WARN" "WinGet package Pandoc [JohnMacFarlane.Pandoc]" "3.7.0 -> 3.8.0 exit 1618; $knownMessage; log: $failedLog"
  Set-WinGetConsoleSummary -Summary ([pscustomobject]@{ Planned = 2; Updated = 1; RetryMode = $false })
  $script:WslConsoleSummary = "WSL: Ubuntu, version 2, up to date"
  Write-WindowsSemanticSummary
  exit (Get-WindowsUpdateExitCode)
}

if ($SelfTestPowerShellMsiMsixHold) {
  Write-Host "WorkstationKit Windows update PowerShell MSI/MSIX HOLD self-test"
  Write-Host "Run directory: $RunDir"
  $knownEvidence = New-PowerShellHostInstallEvidence `
    -MsiPwshPresent:$true `
    -MsiPwshPath "C:\Program Files\PowerShell\7\pwsh.exe" `
    -MsiUninstallCount 2 `
    -MsiCorroborated:$true `
    -MsixAbsentConfirmed:$true `
    -MsixPresent:$false `
    -Notes "fixture-known-host"
  $script:PowerShellHostInstallEvidenceOverride = $knownEvidence

  $positive = Test-PowerShellMsiMsixMigrationHold -PackageId "Microsoft.PowerShell" -VersionBefore "7.6.10" -VersionTarget "7.7.0"
  $identityA = Get-PowerShellMsiMsixHoldEvidenceIdentity "7.6.10" "7.7.0" $knownEvidence
  $identityB = Get-PowerShellMsiMsixHoldEvidenceIdentity "7.6.10" "7.7.0" $knownEvidence
  if ((-not $positive.Apply) -or ($positive.Reason -ne "pinned-msi-76-msix-migration-hold") -or ($positive.EvidenceIdentity -ne $identityA) -or ($identityA -ne $identityB) -or ($identityA.Length -ne 64)) {
    Add-Result "WARN" "PowerShell MSI/MSIX HOLD self-test" "positive known-host HOLD or live hash identity failed"
    Write-Host "WARN PowerShell MSI/MSIX HOLD self-test failed: positive/hash"
    exit 71
  }

  $falsePositives = @(
    @{ PackageId = "Microsoft.WindowsTerminal"; Before = "1.0"; Target = "2.0"; Reason = "package-id-mismatch" },
    @{ PackageId = "Microsoft.PowerShell"; Before = "7.5.4"; Target = "7.7.0"; Reason = "before-not-76-family" },
    @{ PackageId = "Microsoft.PowerShell"; Before = "7.6.10"; Target = "7.6.11"; Reason = "target-not-77-or-newer" },
    @{ PackageId = "Microsoft.PowerShell"; Before = "PowerShell 7.6.10"; Target = "7.7.0"; Reason = "before-not-76-family" }
  )
  foreach ($case in $falsePositives) {
    $decision = Test-PowerShellMsiMsixMigrationHold -PackageId $case.PackageId -VersionBefore $case.Before -VersionTarget $case.Target
    if ($decision.Apply -or ($decision.Reason -ne $case.Reason)) {
      Add-Result "WARN" "PowerShell MSI/MSIX HOLD self-test" "false-positive case failed for $($case.PackageId)"
      Write-Host ("WARN false-positive mismatch for {0}: apply={1} reason={2}" -f $case.PackageId, $decision.Apply, $decision.Reason)
      exit 71
    }
  }

  $uncorroborated = @(
    (New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath "C:\Program Files\PowerShell\7\pwsh.exe" -MsiUninstallCount 0 -MsiCorroborated:$false -MsixAbsentConfirmed:$true -MsixPresent:$false),
    (New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath "C:\Program Files\PowerShell\7\pwsh.exe" -MsiUninstallCount 2 -MsiCorroborated:$true -MsixAbsentConfirmed:$false -MsixPresent:$false),
    (New-PowerShellHostInstallEvidence -MsiPwshPresent:$true -MsiPwshPath "C:\Program Files\PowerShell\7\pwsh.exe" -MsiUninstallCount 2 -MsiCorroborated:$true -MsixAbsentConfirmed:$false -MsixPresent:$true)
  )
  foreach ($evidence in $uncorroborated) {
    $decision = Test-PowerShellMsiMsixMigrationHold -PackageId "Microsoft.PowerShell" -VersionBefore "7.6.10" -VersionTarget "7.7.0" -HostEvidence $evidence
    if ($decision.Apply -or ($decision.Reason -ne "host-evidence-not-corroborated")) {
      Add-Result "WARN" "PowerShell MSI/MSIX HOLD self-test" "fail-closed corroboration failed"
      Write-Host "WARN fail-closed corroboration failed"
      exit 71
    }
  }

  function Invoke-WinGetLiveFiltered {
    param(
      [string]$FileName, [string[]]$NativeArguments, [string]$LogPath,
      [string]$OutputEncoding, [bool]$DisplayOutput, [bool]$VerboseOutput
    )
    if ($NativeArguments -contains "Microsoft.PowerShell") {
      throw "HOLD must not invoke winget upgrade for Microsoft.PowerShell"
    }
    [System.IO.File]::WriteAllText($LogPath, "exit 1618 another installation in progress", [System.Text.UTF8Encoding]::new($false))
    return 1618
  }
  function Invoke-NativeCaptured {
    param([string]$LogName, [string]$FileName, [string[]]$NativeArguments, [string]$OutputEncoding = "utf8")
    throw "HOLD path must not verify packages via winget"
  }

  $packages = @(
    [pscustomobject]@{ PackageName = "PowerShell"; PackageId = "Microsoft.PowerShell"; CurrentVersion = "7.6.10"; AvailableVersion = "7.7.0" },
    [pscustomobject]@{ PackageName = "Pandoc"; PackageId = "JohnMacFarlane.Pandoc"; CurrentVersion = "3.7.0"; AvailableVersion = "3.8.0" }
  )

  # HOLD-only run must not count as FAIL or updated while candidate remains visible.
  Initialize-WinGetTsvFiles
  $script:PowerShellHostInstallEvidenceOverride = $knownEvidence
  $holdOnly = Invoke-WinGetPackageUpgrades -Packages @($packages[0]) -IncludeUnknownEnabled $false -RetryMode $false
  Set-WinGetConsoleSummary -Summary $holdOnly
  if (
    ($holdOnly.Updated -ne 0) -or ($holdOnly.Failed -ne 0) -or ($holdOnly.Skipped -ne 1) -or
    ((Get-WindowsUpdateExitCode) -ne 0) -or ($script:WinGetConsoleSummary.Held -ne 1) -or ($script:WinGetConsoleSummary.Failed -ne 0)
  ) {
    Add-Result "WARN" "PowerShell MSI/MSIX HOLD self-test" "HOLD-only aggregate incorrectly failed or claimed update"
    Write-Host "WARN PowerShell MSI/MSIX HOLD self-test failed: HOLD-only aggregate"
    exit 71
  }

  # Mixed plan last so fixture TSV retains HOLD plus an unrelated FAIL.
  Initialize-WinGetTsvFiles
  $script:PowerShellHostInstallEvidenceOverride = $knownEvidence
  $summary = Invoke-WinGetPackageUpgrades -Packages $packages -IncludeUnknownEnabled $false -RetryMode $false
  Set-WinGetConsoleSummary -Summary $summary
  $rows = @(Import-Csv -Path $WinGetResultFile -Delimiter "`t")
  $holdRow = @($rows | Where-Object { $_.package_id -eq "Microsoft.PowerShell" })[0]
  $failRow = @($rows | Where-Object { $_.package_id -eq "JohnMacFarlane.Pandoc" })[0]
  $retry = @(Get-WinGetRetryPlanFromTsv $WinGetResultFile)
  $exitCode = Get-WindowsUpdateExitCode
  if (
    ($summary.Updated -ne 0) -or ($summary.Skipped -ne 1) -or ($summary.Failed -ne 1) -or
    ($holdRow.status -ne "HOLD") -or ($holdRow.version_target -ne "7.7.0") -or ($holdRow.version_after -ne "7.6.10") -or
    ($failRow.status -ne "FAIL") -or ($failRow.exit_code -ne "1618") -or
    ($retry.Count -ne 1) -or ($retry[0].PackageId -ne "JohnMacFarlane.Pandoc") -or
    ($script:WinGetConsoleSummary.Held -ne 1) -or ($script:WinGetConsoleSummary.Failed -ne 1) -or
    ($exitCode -ne 1)
  ) {
    Add-Result "WARN" "PowerShell MSI/MSIX HOLD self-test" "upgrade workflow HOLD/FAIL aggregate contract failed"
    Write-Host "WARN PowerShell MSI/MSIX HOLD self-test failed: workflow aggregate"
    exit 71
  }

  $script:PowerShellHostInstallEvidenceOverride = $null
  Add-Result "OK" "PowerShell MSI/MSIX HOLD self-test" "exact scenario, false positives, other package FAIL, and live hash identity passed"
  Write-Host ("OK PowerShell MSI/MSIX HOLD self-test passed; evidence identity {0}" -f $identityA)
  exit 0
}

if ($SelfTestLiveLogging) {
  Write-Host "WorkstationKit Windows update live logging self-test"
  Write-Host "Run directory: $RunDir"
  $emitScript = Join-Path $RunDir "emit-live-output.ps1"
  [System.IO.File]::WriteAllText($emitScript, 'Write-Output "live-first"; Start-Sleep -Seconds 2; Write-Output "live-second"; exit 23', [System.Text.UTF8Encoding]::new($false))
  Run-NativeLiveLogged "Live logging self-test" "native-live.log" "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $emitScript) "utf8" "Updating 2 packages with WinGet..."
  if (($script:LastRunCode -ne 23) -or ($script:LastRunContent -notlike "*live-first*") -or ($script:LastRunContent -notlike "*live-second*")) {
    Add-Result "WARN" "Live logging self-test verification" "live output or exit code was not preserved"
    Write-Host "WARN live logging self-test failed"
    exit 66
  }
  Write-Host "OK live logging self-test passed"
  exit 0
}

Write-Verbose "Run directory: $RunDir"

if (Get-Command winget -ErrorAction SilentlyContinue) {
  $includeUnknownEnabled = Get-WinGetIncludeUnknownEnabled
  $retryMode = -not [string]::IsNullOrWhiteSpace($RetryFailedFromTsv)
  Write-Host "==> WinGet"
  $sourceStatus = Invoke-NativeCaptured "windows-winget-source.log" "winget" @("source", "update")
  if ($sourceStatus.ExitCode -eq 0) {
    Write-Host ("OK sources updated in {0}s" -f $sourceStatus.Elapsed)
    Add-Result "OK" "WinGet sources" "completed in $($sourceStatus.Elapsed)s; log: $($sourceStatus.LogPath)"
  } else {
    Write-Host ("WARN sources update exit {0}; log: {1}" -f $sourceStatus.ExitCode, $sourceStatus.LogPath)
    Add-Result "FAIL" "WinGet sources" "exit $($sourceStatus.ExitCode); log: $($sourceStatus.LogPath)"
  }

  $installedStatus = Invoke-NativeCaptured "windows-winget-list-installed.log" "winget" @("list", "--source", "winget", "--accept-source-agreements")
  $installedPackageText = $installedStatus.Content

  $winGetListName = "WinGet packages to upgrade"
  $normalStatus = Invoke-NativeCaptured "windows-winget-list.log" "winget" @("upgrade", "--source", "winget", "--accept-source-agreements")
  $packageListElapsed = $normalStatus.Elapsed
  $normalUpgradeText = $normalStatus.Content

  $unknownStatus = Invoke-NativeCaptured "windows-winget-list-include-unknown.log" "winget" @("upgrade", "--source", "winget", "--include-unknown", "--accept-source-agreements")
  $includeUnknownUpgradeText = $unknownStatus.Content
  # APPINSTALLER_CLI_ERROR_UPDATE_NOT_APPLICABLE is a verified empty upgrade plan.
  $discoveryOk = ($installedStatus.ExitCode -eq 0) -and
    ($normalStatus.ExitCode -in @(0, -1978335189)) -and
    ($unknownStatus.ExitCode -in @(0, -1978335189))
  if (-not $discoveryOk) {
    Add-Result "FAIL" "WinGet packages" "discovery failed; installed=$($installedStatus.ExitCode), normal=$($normalStatus.ExitCode), unknown=$($unknownStatus.ExitCode); no upgrade plan executed"
    $script:WinGetConsoleSummary = $null
  } else {
    Update-WinGetInventory -InstalledText $installedPackageText -NormalUpgradeText $normalUpgradeText -IncludeUnknownUpgradeText $includeUnknownUpgradeText -IncludeUnknownEnabled $includeUnknownEnabled -InstalledSource "winget"

    if ($retryMode) {
      $packages = @(Get-WinGetRetryPlanFromTsv $RetryFailedFromTsv)
      if ($script:WinGetRetryExcludedIncompatible -gt 0) {
        Add-Result "FAIL" "WinGet retry" ("{0} failed row(s) excluded from automated retry: known-incompatible installer-technology mismatch (0x8A15008E); human uninstall/reinstall migration or fresh version verification required; historical evidence: {1}" -f $script:WinGetRetryExcludedIncompatible, $RetryFailedFromTsv)
        Write-Host ("WARN {0} known-incompatible failed row(s) excluded from automated retry; human uninstall/reinstall migration or verification required; see docs/WINDOWS_WINGET_TECHNOLOGY_MISMATCH.md" -f $script:WinGetRetryExcludedIncompatible)
      }
      Write-Verbose "Retry TSV: $RetryFailedFromTsv"
    } else {
      $packageText = if ($includeUnknownEnabled) { $includeUnknownUpgradeText } else { $normalUpgradeText }
      $packages = @(Get-WinGetPackagePlanFromText $packageText)
    }
    Write-WinGetPlan -Packages $packages -RetryMode $retryMode
    if ($packages.Count -eq 0) {
      if ($retryMode -and ($script:WinGetRetryExcludedIncompatible -gt 0)) {
        Write-Host "No retryable packages; unresolved historical failure retained."
      } else {
        Add-Result "OK" "WinGet packages" "no packages to upgrade"
        Write-WinGetNoPackages -ElapsedSeconds $packageListElapsed
      }
    } else {
      $winGetSummary = Invoke-WinGetPackageUpgrades -Packages $packages -IncludeUnknownEnabled $includeUnknownEnabled -RetryMode $retryMode
      Set-WinGetConsoleSummary -Summary $winGetSummary
    }
  }
} else {
  Add-Result "FAIL" "WinGet" "winget not found on Windows PATH"
  $script:WinGetConsoleSummary = $null
}

if ($SkipWsl) {
  $script:WslConsoleSummary = ""
} elseif (Get-Command wsl -ErrorAction SilentlyContinue) {
  Run-NativeLogged "WSL status" "windows-wsl-status.log" "wsl" @("--status") "unicode" $false $false
  $wslStatusContent = $script:LastRunContent
  $wslStatusCode = $script:LastRunCode
  Run-NativeLogged "WSL update" "windows-wsl-update.log" "wsl" @("--update") "unicode" $false $false
  $wslUpdateCode = $script:LastRunCode
  if (($wslStatusCode -ne 0) -or ($wslUpdateCode -ne 0)) {
    Add-Result "FAIL" "WSL update" "status exit=$wslStatusCode; update exit=$wslUpdateCode"
  }
  $script:WslConsoleSummary = Get-WslConsoleSummary -StatusText $wslStatusContent -StatusCode $wslStatusCode -UpdateCode $wslUpdateCode
  Add-Result "INFO" "WSL restart" "If WSL reports a pending restart, run later from PowerShell after this WSL session: wsl --shutdown"
} else {
  Add-Result "WARN" "WSL update" "wsl command not found on Windows PATH"
  $script:WslConsoleSummary = "WSL: command not found"
}

Write-WindowsSemanticSummary
if (($null -ne $script:WinGetConsoleSummary) -and ([int]$script:WinGetConsoleSummary.Failed -gt 0)) {
  Add-Result "FAIL" "WinGet packages" "aggregate package failures; see windows-winget-results.tsv"
}
exit (Get-WindowsUpdateExitCode)
