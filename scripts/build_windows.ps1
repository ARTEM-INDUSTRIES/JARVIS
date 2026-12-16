$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

$Python = (Get-Command python -ErrorAction Stop).Source

Write-Host "=== Jarvis Windows Standalone Build ==="

# 1. Check required source files
$Required = @(
    'agent_tools.py',
    'brain.py',
    'config.yaml',
    'ui/qml/Desktop.qml'
)
foreach ($File in $Required) {
    if (!(Test-Path $File)) {
        throw "Required Jarvis file missing: $File"
    }
}

if (Test-Path 'jarvis_ui.py') {
    $Entry = 'jarvis_ui.py'
}
elseif (Test-Path 'buddy.py') {
    $Entry = 'buddy.py'
}
else {
    throw 'Neither jarvis_ui.py nor buddy.py exists.'
}

if (!(Get-Command dumpbin -ErrorAction SilentlyContinue)) {
    throw 'dumpbin is not on PATH. Initialize MSVC with ilammy/msvc-dev-cmd.'
}

# 2. Clean previous build output
Write-Host "Cleaning previous build..."
foreach ($Path in @('dist', 'build')) {
    if (Test-Path $Path) {
        Remove-Item $Path -Recurse -Force
    }
}

# 3. Validate Python
& $Python -m py_compile $Entry agent_tools.py brain.py
if ($LASTEXITCODE -ne 0) {
    throw 'Python syntax validation failed.'
}

# 4. Generate the PySide deployment spec
& $Python 'scripts/prepare_deploy_spec.py' $Entry
if ($LASTEXITCODE -ne 0) {
    throw 'Could not prepare pysidedeploy.spec.'
}

# 5. Verify Nuitka in the exact interpreter used by pyside6-deploy
Write-Host "Verifying Nuitka build dependency..."
& $Python -m pip install "nuitka>=2.4,<3" ordered-set zstandard
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install Nuitka build dependencies.'
}
& $Python -c "import nuitka, ordered_set, zstandard"
if ($LASTEXITCODE -ne 0) {
    throw 'Nuitka is not importable by the Python interpreter used for the build.'
}

# 6. Build a standalone directory, not a self-extracting onefile executable.
# This avoids onefile bootstrap/packing and gives us a diagnosable app folder.
$env:NUITKA_CACHE_DIR = Join-Path $env:RUNNER_TEMP 'nuitka-cache'
New-Item -ItemType Directory -Force -Path $env:NUITKA_CACHE_DIR | Out-Null
Write-Host "Building Jarvis in standalone mode..."
& pyside6-deploy -c pysidedeploy.spec --force --mode standalone --keep-deployment-files --verbose
if ($LASTEXITCODE -ne 0) {
    throw 'pyside6-deploy standalone build failed.'
}

# 7. Locate the standalone executable. Nuitka normally places it in Jarvis.dist.
$ExeCandidates = @(
    Get-ChildItem -Path 'dist' -Filter 'Jarvis.exe' -File -Recurse |
        Where-Object { $_.FullName -notlike '*\release\*' }
)
if ($ExeCandidates.Count -eq 0) {
    $ExeCandidates = @(
        Get-ChildItem -Path 'dist' -Filter '*.exe' -File -Recurse |
            Where-Object { $_.FullName -notlike '*\release\*' }
    )
}
if ($ExeCandidates.Count -ne 1) {
    throw "Expected exactly one application EXE under dist; found $($ExeCandidates.Count)."
}

$Exe = $ExeCandidates[0]
$StandaloneDir = $Exe.DirectoryName
Write-Host "Standalone executable: $($Exe.FullName)"
Write-Host "Standalone directory: $StandaloneDir"

# 8. Validate that this is a complete standalone distribution, not just an EXE.
$Dlls = @(Get-ChildItem -Path $StandaloneDir -Filter '*.dll' -File -Recurse)
if ($Dlls.Count -eq 0) {
    throw 'Standalone distribution contains no DLLs; refusing to package an incomplete EXE.'
}

# 9. Copy the ENTIRE standalone directory, preserving DLLs and bundled resources.
$ReleaseDir = Join-Path $Root 'dist/release'
$AppDir = Join-Path $ReleaseDir 'Jarvis'
if (Test-Path $ReleaseDir) {
    Remove-Item $ReleaseDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item -Path (Join-Path $StandaloneDir '*') -Destination $AppDir -Recurse -Force

if (!(Test-Path (Join-Path $AppDir 'Jarvis.exe'))) {
    throw 'Jarvis.exe is missing from the staged application directory.'
}
if (!(Test-Path (Join-Path $AppDir 'config.yaml'))) {
    throw 'config.yaml is missing from the standalone package.'
}
if (!(Test-Path (Join-Path $AppDir 'ui/qml/Desktop.qml'))) {
    throw 'Desktop QML is missing from the standalone package.'
}
if (@(Get-ChildItem -Path $AppDir -Filter '*.dll' -File -Recurse).Count -eq 0) {
    throw 'No runtime DLLs found in the staged application directory.'
}

# 10. Create and verify the distributable ZIP.
$Zip = Join-Path $ReleaseDir 'Jarvis-Windows-x64.zip'
Compress-Archive -Path $AppDir -DestinationPath $Zip -CompressionLevel Optimal

$Listing = @(tar -tf $Zip)
if ($LASTEXITCODE -ne 0) {
    throw 'ZIP integrity check failed.'
}
if (!($Listing -contains 'Jarvis/Jarvis.exe')) {
    throw 'Jarvis.exe is missing from the expected archive folder.'
}
if (!($Listing -contains 'Jarvis/config.yaml')) {
    throw 'config.yaml is missing from the expected archive folder.'
}
if (!($Listing | Where-Object { $_ -match '^Jarvis/.*\.dll$' })) {
    throw 'No runtime DLLs found in the ZIP archive.'
}

Write-Host ""
Write-Host "[OK] Windows standalone package created:"
Write-Host $Zip
Write-Host "Files in package: $($Listing.Count)"
