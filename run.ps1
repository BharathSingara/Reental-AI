param(
    [ValidateSet('stub', 'ollama')][string]$Provider = 'stub',
    [string]$Model = 'gemma4:e2b'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$runtimePython = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if ($pythonCommand -and $pythonCommand.Source -notlike '*Microsoft\WindowsApps\*') {
    $pythonPath = $pythonCommand.Source
} elseif (Test-Path -LiteralPath $runtimePython) {
    $pythonPath = $runtimePython
} else {
    throw 'Install Python 3.10 or newer and make python available on PATH.'
}
$businessProcess = Start-Process -FilePath $pythonPath -ArgumentList 'mock/business_api.py' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
try {
    & $pythonPath app.py --provider $Provider --model $Model
} finally {
    if (-not $businessProcess.HasExited) { Stop-Process -Id $businessProcess.Id }
}
