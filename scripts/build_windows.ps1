$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root
$Python = (Get-Command python -ErrorAction Stop).Source

Write-Host "=== Jarvis Windows ONEFILE Build ==="

$Required = @('agent_tools.py', 'brain.py', 'config.yaml', 'ui/qml/Desktop.qml')
foreach ($File in $Required) {
    if (!(Test-Path $File)) { throw "Required Jarvis file missing: $File" }
}
if (Test-Path 'jarvis_ui.py') { $Entry = 'jarvis_ui.py' }
elseif (Test-Path 'buddy.py') { $Entry = 'buddy.py' }
else { throw 'Neither jarvis_ui.py nor buddy.py exists.' }

if (!(Get-Command dumpbin -ErrorAction SilentlyContinue)) {
    throw 'dumpbin is not on PATH. Initialize MSVC with ilammy/msvc-dev-cmd.'
}

# Keep the Nuitka build tree between steps in this job; clean only final output.
foreach ($Path in @('dist', 'build', 'deployment')) {
    if (Test-Path $Path) { Remove-Item $Path -Recurse -Force }
}

& $Python -m py_compile $Entry agent_tools.py brain.py plugin_runtime.py
if ($LASTEXITCODE -ne 0) { throw 'Python syntax validation failed.' }

& $Python 'scripts/prepare_deploy_spec.py' $Entry
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare pysidedeploy.spec.' }

Write-Host 'Verifying Nuitka build dependency...'
& $Python -m pip install "nuitka>=4.1.1,<5" ordered-set zstandard
if ($LASTEXITCODE -ne 0) { throw 'Could not install Nuitka build dependencies.' }
& $Python -c "import nuitka, ordered_set, zstandard"
if ($LASTEXITCODE -ne 0) { throw 'Nuitka build dependencies are not importable.' }
& $Python -m nuitka --version
if ($LASTEXITCODE -ne 0) { throw 'Could not verify Nuitka version.' }

# PySide6 deploy copies its generated executable to dist/Jarvis.exe during
# finalize(). The deploy tool does not create this parent directory itself.
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'dist') | Out-Null

# onefile-no-compression saves the expensive final payload compression pass.
# Temporary onefile extraction avoids COMPANY/PRODUCT/VERSION metadata requirements.
Write-Host 'Compiling the single-file Jarvis.exe with Nuitka...'
& pyside6-deploy -c pysidedeploy.spec --force --mode onefile --keep-deployment-files --verbose
if ($LASTEXITCODE -ne 0) { throw 'pyside6-deploy onefile build failed.' }

$ExePath = Join-Path $Root 'deployment/jarvis_ui.exe'
if (!(Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    $OtherExecutables = @(
        Get-ChildItem -Path @('dist', 'deployment') -Filter '*.exe' -File -Recurse -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty FullName
    )
    $Found = if ($OtherExecutables.Count) { $OtherExecutables -join '; ' } else { 'none' }
    throw "Nuitka did not produce the expected onefile executable at '$ExePath'. Other EXE files found: $Found. Check the Nuitka FATAL/ERROR message above."
}
$Exe = Get-Item -LiteralPath $ExePath

if ($Exe.Length -lt 10MB) {
    throw "Jarvis.exe is unexpectedly small ($($Exe.Length) bytes); refusing to publish a likely incomplete onefile."
}
$Headers = & dumpbin /headers $Exe.FullName 2>&1
if ($LASTEXITCODE -ne 0 -or ($Headers -join "`n") -notmatch '14C machine|8664 machine') {
    throw 'The output is not a valid x86/x64 Windows PE executable.'
}

$ReleaseDir = Join-Path $Root 'dist/release'
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
$FinalExe = Join-Path $ReleaseDir 'Jarvis.exe'
Copy-Item -LiteralPath $Exe.FullName -Destination $FinalExe -Force
$Sidecars = @(Get-ChildItem -Path $ReleaseDir -File)
if ($Sidecars.Count -ne 1 -or $Sidecars[0].Name -ne 'Jarvis.exe') {
    throw 'Release output must contain exactly one file: Jarvis.exe.'
}

Write-Host "[OK] Single-file Windows executable: $FinalExe"
Write-Host "Size: $((Get-Item $FinalExe).Length) bytes"
