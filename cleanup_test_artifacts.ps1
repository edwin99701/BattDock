param([switch]$Execute, [string]$PythonExe)

$ErrorActionPreference = 'Stop'
if (!$PythonExe) {
    $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    $PythonExe = if (Test-Path -LiteralPath $candidate) { $candidate } else { 'python' }
}
$arguments = @('cleanup')
if ($Execute) { $arguments += '--execute' }
& $PythonExe -X utf8 (Join-Path $PSScriptRoot 'test_artifacts.py') @arguments
exit $LASTEXITCODE
