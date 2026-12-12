[CmdletBinding()]
param(
    [ValidateSet('Inventory', 'Devices', 'Health', 'Memory', 'Apps', 'LargeFiles', 'Mirror', 'Directory')]
    [string]$Action = 'Devices',
    [ValidatePattern('^[0-9]+:[a-f0-9]{64}$')]
    [string]$Target,
    [ValidateSet('Download', 'DCIM', 'Movies')]
    [string]$Folder = 'Download',
    [string]$DirectoryToken = '/sdcard'
)

$ErrorActionPreference = 'Stop'

function Get-AndroidToolFile($Candidate) {
    if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        $file = Get-Item -LiteralPath $candidate
        # WinGet portable installs can publish a symbolic link on PATH.
        $link = @($file.Target)[0]
        if ($link) {
            if (-not [IO.Path]::IsPathRooted($link)) { $link = Join-Path $file.DirectoryName $link }
            if (-not (Test-Path -LiteralPath $link -PathType Leaf)) { return }
            $file = Get-Item -LiteralPath $link
        }
        return $file.FullName
    }
}

function Get-AndroidUserEnvironment($Name) {
    return [Environment]::GetEnvironmentVariable($Name, 'User')
}

function Resolve-AndroidTool($Name, $OverrideName, $Package, $Fallback) {
    $override = [Environment]::GetEnvironmentVariable($OverrideName, 'Process')
    if (-not $override) { $override = Get-AndroidUserEnvironment $OverrideName }
    if ($override) {
        if ($override -match '^[A-Za-z]:[\\/]') {
            $file = Get-AndroidToolFile $override
            if ($file) { return $file }
        }
        throw "Invalid $OverrideName override"
    }

    if ($env:LOCALAPPDATA) {
        $packageName = $Package + '_Microsoft.Winget.Source_8wekyb3d8bbwe'
        $directory = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages\$packageName"
        if (Test-Path -LiteralPath $directory -PathType Container) {
            $files = @(Get-ChildItem -LiteralPath $directory -Filter $Name -File -Recurse |
                ForEach-Object { Get-AndroidToolFile $_.FullName } | Sort-Object -Unique)
            if ($files.Count -eq 1) { return $files[0] }
            throw "Cannot uniquely resolve $Name in the WinGet package"
        }
    }

    $userPath = Get-AndroidUserEnvironment 'Path'
    foreach ($searchPath in @($userPath, $env:Path)) {
        $files = @(foreach ($entry in ($searchPath -split ';')) {
            $directory = [Environment]::ExpandEnvironmentVariables($entry.Trim().Trim('"'))
            if ($directory -notmatch '^[A-Za-z]:[\\/]') { continue }
            $file = Get-AndroidToolFile (Join-Path $directory $Name)
            if (-not $file) { continue }
            if ($Name -eq 'adb.exe' -and (Test-Path -LiteralPath (Join-Path (Split-Path $file) 'scrcpy.exe'))) {
                continue
            }
            $file
        })
        $files = @($files | Sort-Object -Unique)
        if ($files.Count -gt 1) { throw "Multiple $Name executables on PATH" }
        if ($files.Count -eq 1) { return $files[0] }
    }
    return Get-AndroidToolFile $Fallback
}

function Invoke-AndroidTool($Path, [string[]]$Arguments, [int]$Timeout = 4000) {
    $process = New-Object Diagnostics.Process
    try {
        $process.StartInfo.FileName = $Path
        # The caller supplies fixed arguments or validated numeric transport IDs.
        $process.StartInfo.Arguments = $Arguments -join ' '
        $process.StartInfo.UseShellExecute = $false
        $process.StartInfo.CreateNoWindow = $true
        $process.StartInfo.RedirectStandardOutput = $true
        $process.StartInfo.StandardOutputEncoding = [Text.Encoding]::UTF8
        $process.StartInfo.RedirectStandardError = $true
        [void]$process.Start()
        $output = $process.StandardOutput.ReadToEndAsync()
        $errors = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($Timeout)) {
            if (-not $process.HasExited) { $process.Kill() }
            return @{ State = 'UNKNOWN'; Reason = 'Timeout' }
        }
        # A newly started ADB server can inherit pipe handles.
        if (-not $output.Wait(500) -or -not $errors.Wait(500)) {
            return @{ State = 'UNKNOWN'; Reason = 'Output timed out' }
        }
        if ($process.ExitCode -ne 0) {
            $reason = $errors.Result
            if ($reason -match 'unauthorized') { return @{ State = 'UNAUTHORIZED' } }
            if ($reason -match 'device offline') { return @{ State = 'OFFLINE' } }
            if ($reason -match 'not found|no devices/emulators found') { return @{ State = 'DISCONNECTED' } }
            return @{ State = 'UNKNOWN'; Reason = 'Command failed' }
        }
        return @{ State = 'OK'; Output = $output.Result }
    } catch {
        return @{ State = 'UNKNOWN'; Reason = 'Process unavailable' }
    } finally {
        $process.Dispose()
    }
}

function Start-AndroidServer($Path, [int]$Timeout = 8000) {
    # A redirected start leaks inheritable handles, including the caller's
    # stdout pipe, into the long-lived server. Herdr exec then never sees EOF.
    # ShellExecute creates the client without inheriting handles.
    try {
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $Path
        $start.Arguments = 'start-server'
        $start.UseShellExecute = $true
        $start.WindowStyle = 'Hidden'
        $process = [Diagnostics.Process]::Start($start)
        try {
            if (-not $process.WaitForExit($Timeout)) { return @{ State = 'UNKNOWN'; Reason = 'ADB server start timed out' } }
            if ($process.ExitCode -ne 0) { return @{ State = 'UNKNOWN'; Reason = 'ADB server start failed' } }
            return @{ State = 'OK' }
        } finally { $process.Dispose() }
    } catch { return @{ State = 'UNKNOWN'; Reason = 'ADB server start failed' } }
}

function Get-AndroidDevices($Output) {
    $lines = @($Output -split '\r?\n' | Where-Object { $_.Trim() })
    if ($lines.Count -eq 0 -or $lines[0].Trim() -ne 'List of devices attached') {
        return @{ State = 'UNKNOWN'; Devices = @() }
    }
    $devices = @(
        foreach ($line in ($lines | Select-Object -Skip 1)) {
            if ($line -notmatch '^(\S+)\s+(\S+)(?:\s|$)') {
                @{ State = 'UNKNOWN' }
                continue
            }
            $serial = $Matches[1]
            $state = switch ($Matches[2]) {
                device { 'CONNECTED' }
                unauthorized { 'UNAUTHORIZED' }
                offline { 'OFFLINE' }
                default { 'UNKNOWN' }
            }
            $connection = if ($line -match '(?:^|\s)usb:\S+') { 'USB' }
                elseif ($serial -match '\._adb-tls-connect\._tcp\.?$') { 'Wi-Fi' }
                elseif ($serial -match '^(?:[^:]+|\[[^\]]+\]):\d+$') { 'TCP' }
                else { 'Unknown' }
            $entry = @{ State = $state; Serial = $serial; Connection = $connection }
            if ($line -match '(?:^|\s)transport_id:([0-9]+)(?:\s|$)') {
                $entry.Transport = $Matches[1]
                $sha = [Security.Cryptography.SHA256]::Create()
                try {
                    $digest = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($serial))
                    $entry.Target = $entry.Transport + ':' + ([BitConverter]::ToString($digest) -replace '-', '').ToLowerInvariant()
                } finally { $sha.Dispose() }
            }
            if ($line -match '(?:^|\s)model:([A-Za-z0-9_.-]{1,80})(?:\s|$)') { $entry.Model = $Matches[1] }
            if ($state -eq 'CONNECTED' -and -not $entry.Target) { $entry.State = 'UNKNOWN' }
            $entry
        }
    )
    $state = if ($devices.Count -eq 0) { 'DISCONNECTED' }
        elseif ($devices.Count -eq 1) { $devices[0].State }
        elseif ($devices.State -contains 'CONNECTED') { 'CONNECTED' }
        elseif (@($devices.State | Sort-Object -Unique).Count -eq 1) { $devices[0].State }
        else { 'UNKNOWN' }
    return @{ State = $state; Devices = $devices }
}

function Merge-AndroidTransports($Adb, $Devices) {
    # USB and wireless transports of one device share a model. Merge them only
    # when each transport reports the same hardware serial; the serial and its
    # digest never leave this process. A model match alone stays separate.
    $candidates = @($Devices | Where-Object { $_.State -eq 'CONNECTED' -and $_.Model } |
        Group-Object { $_.Model } | Where-Object { $_.Count -gt 1 } | ForEach-Object { $_.Group })
    foreach ($device in $candidates) {
        $probe = Invoke-AndroidTool $Adb @('-t', $device.Transport, 'shell', '-T', 'getprop ro.serialno')
        $serial = if ($probe.State -eq 'OK') { $probe.Output.Trim() }
        # Fail closed on missing or generic placeholder serials.
        if ($serial -cmatch '^[A-Za-z0-9]{6,32}$' -and $serial -notmatch '^(?:unknown|null|none|default|serial|0123456789abcdef?)$' -and
                $serial -notmatch '^(.)\1+$') {
            $sha = [Security.Cryptography.SHA256]::Create()
            try { $device.Identity = [Convert]::ToBase64String($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($device.Model + [char]0 + $serial))) }
            finally { $sha.Dispose() }
        }
    }
    $merged = @{}
    $rank = @{ 'USB' = 0; 'Wi-Fi' = 1; 'TCP' = 2; 'Unknown' = 3 }
    $result = @(foreach ($device in $Devices) {
        if (-not $device.Identity) { $device; continue }
        if ($merged.ContainsKey($device.Identity)) { continue }
        $group = @($Devices | Where-Object { $_.Identity -ceq $device.Identity } |
            Sort-Object { $rank[$_.Connection] }, { [int]$_.Transport })
        $primary = $group[0]
        if ($group.Count -gt 1) {
            $primary.Fallback = $group[1].Target
            $primary.Connection = (@($group | ForEach-Object { $_.Connection } | Select-Object -Unique) -join ' + ')
        }
        $merged[$device.Identity] = $true
        $primary
    })
    return $result
}

function Get-AndroidHealth($Output) {
    $health = @{}
    $battery = $false
    foreach ($line in ($Output -split '\r?\n')) {
        switch -Regex ($line) {
            '^WSK_MODEL=(.{1,80})$' { $health.Model = $Matches[1] }
            '^WSK_ANDROID=([\d.]{1,16})$' { $health.Android = $Matches[1] }
            '^WSK_API=(\d{1,4})$' { $health.Api = [int]$Matches[1] }
            '^WSK_WIFI=([01])$' { $health.WifiEnabled = $Matches[1] -eq '1' }
            '^WSK_BATTERY$' { $battery = $false }
            '^Current Battery Service state:\s*$' { $battery = $true; continue }
            '^WSK_STORAGE$' { $battery = $false }
            '^\S|^\s*$' { $battery = $false }
            '^  level:\s*(\d{1,3})\s*$' {
                if ($battery -and -not $health.ContainsKey('BatteryPercent') -and [int]$Matches[1] -le 100) {
                    $health.BatteryPercent = [int]$Matches[1]
                }
            }
            '^  status:\s*([1-5])\s*$' {
                if ($battery -and -not $health.ContainsKey('BatteryState')) {
                    $health.BatteryState = @('Unknown', 'Charging', 'Discharging', 'Not charging', 'Full')[[int]$Matches[1] - 1]
                }
            }
            '^  temperature:\s*(-?\d{1,4})\s*$' {
                if ($battery -and -not $health.ContainsKey('BatteryC')) { $health.BatteryC = [int]$Matches[1] / 10 }
            }
            '^\S+\s+(\d+)\s+\d+\s+(\d+)\s+\d+%\s+/data(?:/user/0)?\s*$' {
                if (-not $battery) {
                    $health.StorageTotalKiB = [long]$Matches[1]
                    $health.StorageFreeKiB = [long]$Matches[2]
                }
            }
        }
    }
    return $health
}

function Start-AndroidMirror($Path, $Adb, $Serial) {
    if ($Serial -notmatch '^[A-Za-z0-9_.:\[\]%-]+$') {
        return @{ State = 'UNKNOWN'; Reason = 'Unsupported mirror target' }
    }
    try {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
            return @{ State = 'UNKNOWN'; Reason = 'Mirror executable unavailable' }
        }
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = Join-Path ([Environment]::SystemDirectory) 'cmd.exe'
        # START dispatches without waiting; redirect before launching so the
        # detached child cannot keep the Core exec output pipes open.
        $start.Arguments = '/d /v:on /s /c "start "" /b "!WSK_MIRROR_EXE!" --serial "!WSK_MIRROR_SERIAL!" --no-control --no-audio --no-clipboard-autosync >NUL 2>&1"'
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.EnvironmentVariables['ADB'] = $Adb
        $start.EnvironmentVariables['WSK_MIRROR_EXE'] = $Path
        $start.EnvironmentVariables['WSK_MIRROR_SERIAL'] = $Serial
        $process = [Diagnostics.Process]::Start($start)
        try {
            if (-not $process.WaitForExit(2500)) {
                if (-not $process.HasExited) { $process.Kill() }
                return @{ State = 'UNKNOWN'; Reason = 'Mirror dispatch timed out' }
            }
            if ($process.ExitCode -ne 0) { return @{ State = 'UNKNOWN'; Reason = 'Mirror launch failed' } }
            return @{ State = 'CONNECTED'; Result = 'Mirror requested' }
        } finally { $process.Dispose() }
    } catch { return @{ State = 'UNKNOWN'; Reason = 'Mirror launch failed' } }
}

function Get-AndroidToolVersion($Path, $Prefix) {
    if (-not $Path) { return }
    $version = Invoke-AndroidTool $Path @('--version')
    if ($version.State -eq 'OK' -and $version.Output -match "(?m)^$Prefix ([0-9][0-9A-Za-z.+-]*)") {
        return $Matches[1]
    }
}

function Get-AndroidDirectoryCommand([string]$Token) {
    if ($Token.Length -gt 8192 -or $Token -match '%(?![0-9A-Fa-f]{2})') { return }
    $path = [Uri]::UnescapeDataString($Token)
    if ($path -notmatch '^/sdcard(?:/[^/]+)*$' -or $path -match '[\x00-\x1f\x7f\\]' -or
        $path -match '(?:^|/)\.{1,2}(?:/|$)' -or $path -match '^/sdcard/Android(?:/|$)') { return }

    # Encode the script into a single ASCII-safe ADB argument. Single-quote
    # the path inside the remote script, including embedded apostrophes.
    $quote = "'"
    $escaped = $path.Replace($quote, $quote + '"' + $quote + '"' + $quote)
    $scriptText = @'
base=$(cd -P /sdcard && pwd -P) || exit 1
dir=__WSK_DIRECTORY__
cd -P -- "$dir" || exit 1
current=$(pwd -P) || exit 1
case "$current/" in "$base/"*) ;; *) exit 1 ;; esac
case "$current/" in "$base/Android/"*) exit 1 ;; esac
printf '%s\0' WSK_DIRECTORY
n=0
for item in ./* ./.[!.]* ./..?*; do
    [ -L "$item" ] && continue
    name=${item#./}
    [ "$current" = "$base" ] && [ "$name" = Android ] && continue
    if [ -d "$item" ]; then kind=folder
    elif [ -f "$item" ]; then kind=file
    else continue
    fi
    if [ "$n" -eq 250 ]; then printf '%s\0' WSK_MORE; break; fi
    printf '%s\0%s\0' "$kind" "$name"
    n=$((n + 1))
done
'@
    $body = $scriptText.Replace('__WSK_DIRECTORY__', $quote + $escaped + $quote)
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($body))
    return "printf %s $encoded | base64 -d | sh"
}

function Invoke-Android($Mode, $Selection, $Scope, $Directory = '/sdcard') {
    $sdk = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe' }
    try { $adb = Resolve-AndroidTool 'adb.exe' 'WSK_ANDROID_ADB' 'Google.PlatformTools' $sdk }
    catch { return @{ State = 'UNAVAILABLE'; Reason = $_.Exception.Message } }
    $mirrorProblem = 'scrcpy missing'
    $scrcpy = $null
    try { $scrcpy = Resolve-AndroidTool 'scrcpy.exe' 'WSK_ANDROID_SCRCPY' 'Genymobile.scrcpy' $null }
    catch { $mirrorProblem = $_.Exception.Message }
    if ($Mode -eq 'Inventory') {
        return @{
            Adb = @{ Path = $adb; Version = Get-AndroidToolVersion $adb 'Version' }
            Scrcpy = @{ Path = $scrcpy; Version = Get-AndroidToolVersion $scrcpy 'scrcpy'; Reason = if (-not $scrcpy) { $mirrorProblem } }
        }
    }
    if (-not $adb) { return @{ State = 'UNAVAILABLE'; Reason = 'ADB missing' } }
    if ($env:ADB_SERVER_SOCKET -or $env:ANDROID_ADB_SERVER_ADDRESS -or $env:ANDROID_ADB_SERVER_PORT) {
        return @{ State = 'UNAVAILABLE'; Reason = 'ADB server override is active' }
    }
    $servers = @(Get-Process -Name adb -ErrorAction SilentlyContinue)
    foreach ($server in $servers) {
        if (-not $server.Path -or $server.Path -ne $adb) {
            return @{ State = 'UNAVAILABLE'; Reason = 'A different ADB is running' }
        }
    }
    if ($servers.Count -eq 0) {
        $server = Start-AndroidServer $adb
        if ($server.State -ne 'OK') { return $server }
    }

    $listing = Invoke-AndroidTool $adb @('devices', '-l')
    if ($listing.State -ne 'OK') { return $listing }
    $snapshot = Get-AndroidDevices $listing.Output
    if ($Mode -eq 'Devices') {
        $snapshot.Devices = @(Merge-AndroidTransports $adb $snapshot.Devices | ForEach-Object {
            $row = @{ State = $_.State; Target = $_.Target; Model = $_.Model; Connection = $_.Connection }
            if ($_.Fallback) { $row.Fallback = $_.Fallback }
            $row
        })
        if ($snapshot.Devices.Count -gt 1) {
            $connected = @($snapshot.Devices | Where-Object State -eq 'CONNECTED').Count
            $snapshot.Reason = "$connected of $($snapshot.Devices.Count) devices connected"
        }
        $snapshot.ToolVersions = @{
            Adb = Get-AndroidToolVersion $adb 'Version'
            Scrcpy = Get-AndroidToolVersion $scrcpy 'scrcpy'
        }
        $snapshot.RefreshedAt = [DateTime]::UtcNow.ToString('o')
        return $snapshot
    }
    if ($snapshot.State -eq 'UNKNOWN' -and $snapshot.Devices.Count -eq 0) { return $snapshot }
    if (-not $Selection) { return @{ State = 'UNKNOWN'; Reason = 'Select an explicit target' } }
    $selected = @($snapshot.Devices | Where-Object { $_.Target -eq $Selection })
    if ($selected.Count -ne 1) { return @{ State = 'DISCONNECTED'; Reason = 'Refresh and reselect target' } }
    $device = $selected[0]
    if ($device.State -ne 'CONNECTED') { return @{ State = $device.State } }
    if ($Mode -eq 'Mirror') {
        if (-not $scrcpy) { return @{ State = 'UNAVAILABLE'; Reason = $mirrorProblem } }
        return Start-AndroidMirror $scrcpy $adb $device.Serial
    }

    $command = switch ($Mode) {
        Health {
            'echo WSK_MODEL=$(getprop ro.product.model); echo WSK_ANDROID=$(getprop ro.build.version.release); echo WSK_API=$(getprop ro.build.version.sdk); echo WSK_WIFI=$(settings get global wifi_on); echo WSK_BATTERY; dumpsys battery; echo WSK_STORAGE; df -k /data'
        }
        Directory { Get-AndroidDirectoryCommand $Directory }
        Memory { 'cat /proc/meminfo' }
        Apps { 'pm list packages -3' }
        LargeFiles { "find /sdcard/$Scope -maxdepth 2 -type f -size +104857600c" }
    }
    if (-not $command) { return @{ State = 'UNKNOWN'; Reason = 'Unsupported shared-storage path' } }
    $result = Invoke-AndroidTool $adb @('-t', $device.Transport, 'shell', '-T', $command)
    if ($result.State -ne 'OK') { return $result }
    if ($Mode -eq 'Directory') {
        $fields = $result.Output.Split([char]0)
        if ($fields[0] -cne 'WSK_DIRECTORY') { return @{ State = 'UNKNOWN'; Reason = 'Directory unavailable' } }
        $entries = @(for ($i = 1; $i + 1 -lt $fields.Count; $i += 2) {
            if ($fields[$i] -notin @('folder','file')) { break }
            $name = $fields[$i + 1]
            if ($name -and $name -notmatch '[\x00-\x1f\x7f/\\]' -and $name -notin @('.','..')) {
                @{ Name = $name; Kind = $fields[$i] }
            }
        })
        return @{ State = 'CONNECTED'; Entries = $entries; Truncated = ($fields.Count -ge 3 -and ($fields.Count % 2) -eq 1 -and $fields[$fields.Count - 2] -ceq 'WSK_MORE') }
    }
    $data = @(switch ($Mode) {
        Health { Get-AndroidHealth $result.Output }
        Memory { @($result.Output -split '\r?\n' | Where-Object { $_ -match '^Mem(Total|Available):\s+\d+ kB$' }) }
        Apps { @($result.Output -split '\r?\n' | Where-Object { $_ -match '^package:[\w.]+$' } | Select-Object -First 300) }
        LargeFiles { @($result.Output -split '\r?\n' | Where-Object { $_.StartsWith("/sdcard/$Scope/") } | Select-Object -First 50) }
    })
    if ($Mode -eq 'Health') { $data = $data[0] }
    if (-not $data -and $Mode -in @('Health','Memory')) { return @{ State = 'UNKNOWN'; Reason = 'No health fields available' } }
    return @{ State = 'CONNECTED'; Data = $data }
}

if ($MyInvocation.InvocationName -ne '.') {
    Invoke-Android $Action $Target $Folder $DirectoryToken | ConvertTo-Json -Depth 6 -Compress
}
