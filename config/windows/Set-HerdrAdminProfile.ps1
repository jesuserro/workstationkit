#requires -Version 5.1
<#
.SYNOPSIS
Adds a user-scoped Windows Terminal stable profile. Run -DryRun before applying.
No elevation is needed to edit settings; launching the profile still uses UAC.
#>
[CmdletBinding()]
param(
    [string]$SettingsPath = (Join-Path $env:LOCALAPPDATA 'Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json'),
    [switch]$DryRun
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Tokenize strings before comments/commas: URLs and escaped quotes stay literal.
# Windows PowerShell 5.1 ConvertFrom-Json does not accept Terminal's JSONC.
function ConvertFrom-TerminalJson {
    param([string]$Text)
    $strings = '"(?:[^"\\]|\\.)*"'
    $clean = [regex]::Replace($Text, "$strings|//[^\r\n]*|/\*[\s\S]*?\*/", {
        param($m)
        if ($m.Value.StartsWith('"')) { return $m.Value }
        return ' '
    })
    $clean = [regex]::Replace($clean, "$strings|,\s*(?=[}\]])", {
        param($m)
        if ($m.Value.StartsWith('"')) { return $m.Value }
        return ''
    })
    return ConvertFrom-Json -InputObject $clean
}

$SettingsPath = [IO.Path]::GetFullPath($SettingsPath)
if (-not [IO.File]::Exists($SettingsPath)) {
    throw 'Stable Terminal settings.json must already exist. Open stable Terminal Settings first, or pass its user settings path.'
}
$originalBytes = [IO.File]::ReadAllBytes($SettingsPath)
$original = [IO.File]::ReadAllText($SettingsPath)
$settings = ConvertFrom-TerminalJson $original
if ($settings -isnot [pscustomobject]) { throw 'Expected a settings object.' }
if (-not $settings.PSObject.Properties['profiles']) {
    $settings | Add-Member -NotePropertyName profiles -NotePropertyValue ([pscustomobject]@{})
}
if ($settings.profiles -isnot [pscustomobject]) { throw 'Expected modern profiles object; refusing to rewrite legacy profiles.' }
if (-not $settings.profiles.PSObject.Properties['list']) {
    $settings.profiles | Add-Member -NotePropertyName list -NotePropertyValue @()
}
if ($settings.profiles.list -isnot [array]) { throw 'Expected profiles.list array.' }
$guid = '{ec0dd96a-f387-4bc1-a971-65ba0b9ddf34}'
$name = 'Herdr (Administrador)'
$matches = @($settings.profiles.list | Where-Object {
    ($_.PSObject.Properties['name'] -and $_.name -eq $name) -or
    ($_.PSObject.Properties['guid'] -and $_.guid -eq $guid)
})
if ($matches.Count -gt 1) { throw 'Ambiguous Herdr profiles; resolve duplicates manually.' }
if ($matches.Count -eq 1) {
    $profile = $matches[0]
} else {
    $profile = [pscustomobject]@{ guid = $guid }
    $settings.profiles.list = @($settings.profiles.list) + @($profile)
}
$desired = [ordered]@{
    name = $name
    elevate = $true
    commandline = 'wsl.exe --distribution Ubuntu --user jesus --cd ~ --exec /bin/zsh -l -c "exec herdr"'
    hidden = $false
}
$changed = $matches.Count -eq 0
foreach ($key in $desired.Keys) {
    $property = $profile.PSObject.Properties[$key]
    if (-not $property -or $property.Value -cne $desired[$key]) {
        $profile | Add-Member -NotePropertyName $key -NotePropertyValue $desired[$key] -Force
        $changed = $true
    }
}
if (-not $changed) { Write-Output 'Herdr admin profile already configured; no writes.'; return }
$updated = $settings | ConvertTo-Json -Depth 100
# Round-trip before any filesystem mutation. Unknown settings remain intact.
$null = ConvertFrom-Json -InputObject $updated
if ($DryRun) {
    Write-Output "Would update $SettingsPath (backup before replace):"
    $profile | ConvertTo-Json -Depth 100
    return
}
$backup = "$SettingsPath.herdr-$([guid]::NewGuid().ToString('N')).bak"
$temp = "$SettingsPath.herdr-$([guid]::NewGuid().ToString('N')).tmp"
try {
    [IO.File]::WriteAllText($temp, $updated + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($SettingsPath)) -cne [Convert]::ToBase64String($originalBytes)) {
        throw 'Settings changed during edit; retry after closing the Settings editor.'
    }
    # Same-volume atomic replace saves the exact original bytes in a unique backup.
    [IO.File]::Replace($temp, $SettingsPath, $backup)
    Write-Output "Updated Herdr admin profile. Backup: $backup"
} finally {
    if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
}
