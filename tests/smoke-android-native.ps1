$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../config/windows/android/Android.ps1')

function Assert-Equal($Actual, $Expected) {
    if ($Actual -cne $Expected) { throw "Expected $Expected, got $Actual" }
}

Assert-Equal (Get-AndroidDevices "List of devices attached`r`n`r`n").State 'DISCONNECTED'
Assert-Equal (Get-AndroidDevices 'garbage').State 'UNKNOWN'
Assert-Equal (Get-AndroidDevices "List of devices attached`n?").State 'UNKNOWN'
Assert-Equal (Get-AndroidDevices "List of devices attached`nSYNTH unauthorized transport_id:2").State 'UNAUTHORIZED'
Assert-Equal (Get-AndroidDevices "List of devices attached`nSYNTH offline transport_id:2").State 'OFFLINE'
Assert-Equal (Get-AndroidDevices "List of devices attached`nSYNTH device").State 'UNKNOWN'

$sample = @'
WSK_MODEL=Fixture
WSK_ANDROID=16
WSK_API=36
WSK_WIFI=0
WSK_BATTERY
Current Battery Service state:
  status: 5
  level: 23
  temperature: 199

Historical events:
  level: 97
  temperature: 511
  status: 2
WSK_STORAGE
/dev/block/test 100000 40000 60000 40% /data/user/0
'@
$health = Get-AndroidHealth $sample
Assert-Equal $health.BatteryPercent 23
Assert-Equal $health.BatteryState 'Full'
Assert-Equal (Get-AndroidHealth ($sample -replace '/data/user/0', '/data')).StorageFreeKiB 60000
Assert-Equal (Get-AndroidHealth ($sample -replace '/data/user/0', '/data/user/10')).ContainsKey('StorageFreeKiB') $false
Assert-Equal (Get-AndroidHealth ($sample -replace '  status: 5', '')).ContainsKey('BatteryState') $false
Assert-Equal $health.BatteryC 19.9
Assert-Equal $health.StorageFreeKiB 60000
Assert-Equal $health.WifiEnabled $false
Assert-Equal (Get-AndroidHealth ($sample -replace '  level: 23', '')).ContainsKey('BatteryPercent') $false

$windowsPowerShell = Join-Path $PSHOME 'powershell.exe'
$child = if (Test-Path $windowsPowerShell) { $windowsPowerShell } else { Join-Path $PSHOME 'pwsh.exe' }
$timeout = Invoke-AndroidTool $child @('-NoProfile', '-Command', 'Start-Sleep -Seconds 20') 100
Assert-Equal $timeout.State 'UNKNOWN'
Assert-Equal $timeout.Reason 'Timeout'
$failedMirror = Start-AndroidMirror (Join-Path $PSHOME 'missing-scrcpy.exe') 'synthetic-adb.exe' 'SYNTH'
Assert-Equal $failedMirror.State 'UNKNOWN'

# A long-lived fixture must outlive the dispatch response.
$mirrorDir = Join-Path ([IO.Path]::GetTempPath()) ('wsk-mirror-fixture-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $mirrorDir | Out-Null
try {
    $fixture = Join-Path $mirrorDir 'Fixture Mirror.exe'
    $receipt = Join-Path $mirrorDir 'finished.txt'
    Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Threading;
public class FixtureMirror {
    public static void Main(string[] args) {
        Thread.Sleep(3200);
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        File.WriteAllText(Path.Combine(dir, "finished.txt"), args[1] + "|" + Environment.GetEnvironmentVariable("ADB"));
    }
}
'@ -OutputAssembly $fixture -OutputType ConsoleApplication
    $dispatch = Start-AndroidMirror $fixture 'synthetic-adb.exe' 'SYNTH'
    Assert-Equal $dispatch.Result 'Mirror requested'
    Assert-Equal (Test-Path -LiteralPath $receipt) $false
    $deadline = [DateTime]::UtcNow.AddSeconds(8)
    while (-not (Test-Path -LiteralPath $receipt) -and [DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 100
    }
    Assert-Equal (Get-Content -LiteralPath $receipt -Raw) 'SYNTH|synthetic-adb.exe'
} finally {
    Remove-Item -LiteralPath $mirrorDir -Recurse -Force
}

# Exercise actual path resolution against disposable Windows files.
$saved = @{ LocalAppData = $env:LOCALAPPDATA; Path = $env:Path; Override = $env:WSK_ANDROID_ADB }
$root = Join-Path ([IO.Path]::GetTempPath()) ('wsk-tool-fixture-' + [guid]::NewGuid())
function Get-AndroidUserEnvironment($Name) { return $script:userEnvironment[$Name] }
try {
    $env:LOCALAPPDATA = $root
    $env:WSK_ANDROID_ADB = $null
    $sdk = Join-Path $root 'sdk'
    $bundle = Join-Path $root 'bundle'
    $official = Join-Path $root 'Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools'
    New-Item -ItemType Directory -Path $sdk,$bundle,$official -Force | Out-Null
    foreach ($directory in @($sdk,$bundle,$official)) {
        New-Item -ItemType File -Path (Join-Path $directory 'adb.exe') | Out-Null
    }
    New-Item -ItemType File -Path (Join-Path $bundle 'scrcpy.exe') | Out-Null
    $sdkAdb = Join-Path $sdk 'adb.exe'
    $googleAdb = Join-Path $official 'adb.exe'
    $env:Path = "$sdk;$bundle"
    $script:userEnvironment = @{ Path = $bundle }
    Assert-Equal (Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Google.PlatformTools' $null) $googleAdb
    $script:userEnvironment['WSK_ANDROID_ADB'] = $sdkAdb
    Assert-Equal (Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Google.PlatformTools' $null) $sdkAdb
    $env:WSK_ANDROID_ADB = $googleAdb
    Assert-Equal (Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Google.PlatformTools' $null) $googleAdb
    $env:WSK_ANDROID_ADB = $null
    $script:userEnvironment.Remove('WSK_ANDROID_ADB')
    New-Item -ItemType File -Path (Join-Path (Split-Path $official) 'adb.exe') | Out-Null
    $reason = $null
    try { Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Google.PlatformTools' $sdkAdb }
    catch { $reason = $_.Exception.Message }
    Assert-Equal $reason 'Cannot uniquely resolve adb.exe in the WinGet package'
    $script:userEnvironment.Path = "$bundle;$sdk"
    $env:Path = $official
    Assert-Equal (Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Other.Package' $null) $sdkAdb
    $script:userEnvironment.Path = "$sdk;$official"
    $reason = $null
    try { Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Other.Package' $null }
    catch { $reason = $_.Exception.Message }
    Assert-Equal $reason 'Multiple adb.exe executables on PATH'
    $script:userEnvironment.Path = $bundle
    $env:Path = $bundle
    Assert-Equal (Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Other.Package' $null) $null
} finally {
    $env:LOCALAPPDATA = $saved.LocalAppData
    $env:Path = $saved.Path
    $env:WSK_ANDROID_ADB = $saved.Override
    Remove-Item -LiteralPath $root -Recurse -Force
}

# Replace OS boundaries with fixtures for routing and disconnect tests.
function Resolve-AndroidTool($Name, $Override, $Fallback) {
    if (-not $script:missing) { return "C:\synthetic\$Name" }
}
function Get-Process { return }
function Invoke-AndroidTool($Path, $Arguments) {
    if ($Arguments[0] -eq 'devices') { return @{ State='OK'; Output=$script:listing } }
    if ($Arguments[0] -eq '--version') {
        return @{ State='OK'; Output="Android Debug Bridge version 1.0.41`nVersion 37.0.4-fixture`nscrcpy 5.0.1" }
    }
    Assert-Equal ($Arguments[0..2] -join ' ') '-t 11 shell'
    return $script:probe
}
$script:missing = $true
Assert-Equal (Invoke-Android 'Devices').State 'UNAVAILABLE'
$script:missing = $false
$script:listing = "List of devices attached`nSYNTH-A device usb:fixture transport_id:11`nadb-SYNTH-B._adb-tls-connect._tcp offline transport_id:12"
$snapshot = Invoke-Android 'Devices'
Assert-Equal $snapshot.Devices.Count 2
Assert-Equal $snapshot.State 'CONNECTED'
Assert-Equal $snapshot.Reason '1 of 2 devices connected'
Assert-Equal $snapshot.Devices[0].State 'CONNECTED'
Assert-Equal $snapshot.Devices[1].State 'OFFLINE'
Assert-Equal $snapshot.Devices[0].Connection 'USB'
Assert-Equal $snapshot.Devices[1].Connection 'Wi-Fi'
Assert-Equal $snapshot.ToolVersions.Adb '37.0.4-fixture'
Assert-Equal $snapshot.ToolVersions.Scrcpy '5.0.1'
Assert-Equal ([DateTimeOffset]::Parse($snapshot.RefreshedAt)).Offset.TotalSeconds 0
Assert-Equal (($snapshot | ConvertTo-Json -Depth 6) -match 'SYNTH-[AB]') $false
$target = $snapshot.Devices[0].Target
Assert-Equal (Invoke-Android 'Health').Reason 'Select an explicit target'
$script:probe = @{ State='DISCONNECTED' }
Assert-Equal (Invoke-Android 'Health' $target).State 'DISCONNECTED'
$script:probe = @{ State='OK'; Output=$sample }
Assert-Equal (Invoke-Android 'Health' $target).Data.Model 'Fixture'
$script:probe = @{ State='OK'; Output=("WSK_DIRECTORY`0folder`0safe apostrophe'`0file`0example.txt`0WSK_MORE`0") }
$directory = Invoke-Android 'Directory' $target $null '/sdcard/Photos'
Assert-Equal $directory.Entries.Count 2
Assert-Equal $directory.Entries[0].Name "safe apostrophe'"
Assert-Equal $directory.Truncated $true
Assert-Equal (Invoke-Android 'Directory' $target $null '/sdcard/%2e%2e').Reason 'Unsupported shared-storage path'
Assert-Equal (Invoke-Android 'Directory' $target $null '/sdcard/Android/data').Reason 'Unsupported shared-storage path'
$command = Get-AndroidDirectoryCommand "/sdcard/quote%27%3B%24%28id%29"
$body = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(($command -split ' ')[2]))
$expected = @'
dir='/sdcard/quote'"'"';$(id)'
'@
Assert-Equal $body.Contains($expected) $true
$script:probe = @{ State='UNKNOWN'; Reason='Timeout' }
Assert-Equal (Invoke-Android 'Directory' $target $null '/sdcard').Reason 'Timeout'
$script:listing = "List of devices attached`nSYNTH-C device transport_id:11"
Assert-Equal (Invoke-Android 'Health' $target).Reason 'Refresh and reselect target'
Assert-Equal (Invoke-Android 'Directory' $target $null '/sdcard').State 'DISCONNECTED'
$script:listing = 'malformed'
Assert-Equal (Invoke-Android 'Health' $target).State 'UNKNOWN'
'Android synthetic smoke passed'
