# Deterministic fixture emitter for staging; never invokes a package manager.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Fixture)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
if (-not (Test-Path -LiteralPath $Fixture)) { throw "Fixture not found: $Fixture" }
$exitCode = 0
foreach ($line in Get-Content -LiteralPath $Fixture -Encoding UTF8) {
  if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) { continue }
  $parts = $line -split "`t", 2
  $kind = $parts[0]
  $value = if ($parts.Count -gt 1) { $parts[1] } else { "" }
  switch ($kind) {
    "OUT" { [Console]::Out.WriteLine($value) }
    "ERR" { [Console]::Error.WriteLine($value) }
    "EVENT" { [Console]::Out.WriteLine("@@MAINT@@`t$value") }
    "WAIT" { Start-Sleep -Milliseconds ([int]$value) }
    "EXIT" { $exitCode = [int]$value }
    default { throw "Unknown fixture directive: $kind" }
  }
}
exit $exitCode
