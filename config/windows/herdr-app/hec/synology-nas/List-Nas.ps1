param([Parameter(Mandatory=$true)][string]$RelativePath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
try {
    $cfg = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'local.json') -Raw | ConvertFrom-Json
    $address = [Net.IPAddress]::Parse($cfg.host)
    $octets = $address.GetAddressBytes()
    if ($address.ToString() -cne $cfg.host -or $octets.Count -ne 4 -or -not (
        $octets[0] -eq 10 -or
        ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or
        ($octets[0] -eq 192 -and $octets[1] -eq 168)
    )) { throw 'Invalid endpoint' }
    $parts = @($RelativePath.Split('/'))
    if ($parts.Count -gt 40 -or $parts[0] -notin @($cfg.shares | ForEach-Object {$_.name})) {
        throw 'Unknown share'
    }
    foreach ($part in $parts) {
        if ([string]::IsNullOrWhiteSpace($part) -or $part -in @('.', '..') -or
            $part -match '[\\:*?"<>|\x00-\x1f]' -or $part.EndsWith('.') -or $part.EndsWith(' ')) {
            throw 'Invalid path'
        }
    }
    $path = '\\' + $address.ToString()
    foreach ($part in $parts) {
        $path += '\' + $part
        $info = Get-Item -LiteralPath $path
        if (-not $info.PSIsContainer -or ($info.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Not an ordinary directory'
        }
    }
    $entries = @(Get-ChildItem -LiteralPath $path | Select-Object -First 501 | ForEach-Object {
        $link = [bool]($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
        [pscustomobject]@{
            name = $_.Name
            dir = ([bool]$_.PSIsContainer -and -not $link)
            link = $link
            bytes = if ($_.PSIsContainer -or $link) { $null } else { $_.Length }
            modified = $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm')
        }
    })
    [pscustomobject]@{
        ok = $true
        entries = @($entries | Select-Object -First 500)
        truncated = ($entries.Count -gt 500)
    } | ConvertTo-Json -Depth 4 -Compress
} catch {
    [pscustomobject]@{
        ok = $false
        reason = 'SMB listing unavailable. Check your Windows SMB session and share permissions.'
        entries = @()
    } | ConvertTo-Json -Compress
}
