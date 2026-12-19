param([Parameter(ValueFromRemainingArguments=$true)][string[]]$JarvisArgs)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (!(Test-Path $Python)) { throw "Jarvis environment is missing. Run install.ps1 first." }
Set-Location $Root
& $Python (Join-Path $Root 'buddy.py') @JarvisArgs
exit $LASTEXITCODE
