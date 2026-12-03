$ErrorActionPreference = 'Stop'
$app = $env:HERDR_APP_EXE
if (-not $app) {
    $app = Join-Path $env:LOCALAPPDATA 'Programs\herdr-app\herdr-app.exe'
}

function Invoke-HerdrCommand([string]$Arguments, [int]$TimeoutMs) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $app
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $process = [System.Diagnostics.Process]::Start($info)
    try {
        if (-not $process.WaitForExit($TimeoutMs)) {
            if (-not $process.HasExited) { $process.Kill() }
            return $false
        }
        return $process.ExitCode -eq 0
    } finally {
        $process.Dispose()
    }
}

try {
    if (-not (Test-Path -LiteralPath $app -PathType Leaf)) {
        throw 'Herdr App executable is missing. Set HERDR_APP_EXE to its full path.'
    }
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    if (-not (Invoke-HerdrCommand 'status' 2000)) {
        Start-Process -FilePath $app
    }
    while (($remaining = 30000 - $clock.ElapsedMilliseconds) -gt 0) {
        if (Invoke-HerdrCommand 'do layout.switch --name capacity' ([Math]::Min(2000, $remaining))) {
            exit 0
        }
        $remaining = 30000 - $clock.ElapsedMilliseconds
        if ($remaining -gt 0) { Start-Sleep -Milliseconds ([Math]::Min(500, $remaining)) }
    }
    throw 'Herdr App did not accept Capacity within 30 seconds.'
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
