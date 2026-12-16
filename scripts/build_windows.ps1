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
foreach ($Path in @('dist', 'build')) {
    if (Test-Path $Path) { Remove-Item $Path -Recurse -Force }
}

& $Python -m py_compile $Entry agent_tools.py brain.py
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

# onefile-no-compression saves the expensive final payload compression pass.
# Cached extraction makes subsequent launches faster; it does not add sidecar files.
Write-Host 'Compiling the single-file Jarvis.exe with Nuitka...'
& pyside6-deploy -c pysidedeploy.spec --force --mode onefile --keep-deployment-files --verbose
if ($LASTEXITCODE -ne 0) { throw 'pyside6-deploy onefile build failed.' }

$ExeCandidates = @(
    Get-ChildItem -Path @('dist', 'deployment') -Filter 'Jarvis.exe' -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notlike '*\release\*' }
)
if ($ExeCandidates.Count -eq 0) {
    $ExeCandidates = @(Get-ChildItem -Path @('dist', 'deployment') -Filter '*.exe' -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notlike '*\release\*' })
}
if ($ExeCandidates.Count -ne 1) {
    throw "Expected exactly one onefile EXE under dist; found $($ExeCandidates.Count)."
}

$Exe = $ExeCandidates[0]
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
