param(
    [Parameter(Mandatory=$true)][string]$Version,
    [ValidateSet('Both','Portable','Setup','None')][string]$Package = 'Both',
    [string]$QaScript,
    [string]$PythonExe,
    [string]$IsccExe
)

$ErrorActionPreference = 'Stop'
if (!$PythonExe) {
    $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    $PythonExe = if (Test-Path -LiteralPath $candidate) { $candidate } else { 'python' }
}
if (!$IsccExe -and $Package -in @('Both','Setup')) {
    $IsccExe = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
        'C:\Program Files\Inno Setup 6\ISCC.exe'
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
$arguments = @('run', $Version, '--package', $Package)
if ($QaScript) { $arguments += @('--qa', (Resolve-Path -LiteralPath $QaScript).ProviderPath) }
if ($IsccExe) { $arguments += @('--iscc', $IsccExe) }
& $PythonExe -X utf8 (Join-Path $PSScriptRoot 'test_artifacts.py') @arguments
exit $LASTEXITCODE
