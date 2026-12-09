function Resolve-TunnelPowerShell {
    param([string]$Path, [string]$PowerShellHome = $PSHOME)

    $standard = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'
    $alias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\pwsh.exe'
    $candidates = if ($PSBoundParameters.ContainsKey('Path')) {
        $Path
    } elseif ((Join-Path $PowerShellHome 'pwsh.exe') -eq $standard) {
        $standard, $alias
    } else {
        $alias, $standard
    }

    # Only persist known stable entry points. MSIX package directories can
    # disappear on update, even while the PowerShell installer session is open.
    $PSNativeCommandUseErrorActionPreference = $false
    foreach ($candidate in $candidates) {
        if ($candidate -notin @($standard, $alias) -or
            !(Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        try {
            $probe = & $candidate -NoLogo -NoProfile -NonInteractive -Command 'if ($PSVersionTable.PSVersion -ge [version]"7.4" -and [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -eq "X64") { "WSK-PowerShell"; exit 0 }; exit 1'
            if ($LASTEXITCODE -eq 0 -and $probe -ceq 'WSK-PowerShell') { return $candidate }
        } catch {
            # An enabled-looking Store alias can fail to launch.
            continue
        }
    }
    throw 'A working Windows x64 PowerShell 7.4+ is required at the current user Store alias or the standard Program Files\PowerShell\7 path. Stage a new release if runtime.json records an obsolete path.'
}
