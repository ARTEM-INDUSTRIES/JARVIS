
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

$Python = (Get-Command python -ErrorAction Stop).Source

Write-Host "=== Jarvis Windows Build ==="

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

if (Test-Path 'dist') {
    Remove-Item 'dist' -Recurse -Force
}

if (Test-Path 'build') {
    Remove-Item 'build' -Recurse -Force
}

# 3. Validate Python
& $Python -m py_compile $Entry agent_tools.py brain.py
if ($LASTEXITCODE -ne 0) {
    throw 'Python syntax validation failed.'
}

# 4. Prepare deployment specification
& $Python 'scripts/prepare_deploy_spec.py' $Entry
if ($LASTEXITCODE -ne 0) {
    throw 'Could not prepare pysidedeploy.spec.'
}

# 5. Ensure Nuitka is installed into the exact interpreter used by pyside6-deploy.
# pyside6-deploy invokes this interpreter with "-m nuitka"; relying on an
# indirect/transitive install caused Windows release builds to fail at runtime.
Write-Host "Verifying Nuitka build dependency..."
& $Python -m pip install "nuitka>=2.4,<3" ordered-set zstandard
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install Nuitka build dependencies.'
}
& $Python -c "import nuitka, ordered_set, zstandard"
if ($LASTEXITCODE -ne 0) {
    throw 'Nuitka is not importable by the Python interpreter used for the build.'
}

# 6. Build single-file application
Write-Host "Building Jarvis in onefile mode..."

& pyside6-deploy -c pysidedeploy.spec --force --mode onefile --keep-deployment-files --verbose

if ($LASTEXITCODE -ne 0) {
    throw 'pyside6-deploy onefile build failed.'
}

# 7. Find the newly built executable
$ExeCandidates = @(
    Get-ChildItem -Path 'dist' -Filter 'Jarvis.exe' -File -Recurse
)

if ($ExeCandidates.Count -eq 0) {
    $ExeCandidates = @(
        Get-ChildItem -Path 'dist' -Filter '*.exe' -File -Recurse
    )
}

if ($ExeCandidates.Count -eq 0) {
    throw 'No executable was produced under dist/.'
}

if ($ExeCandidates.Count -gt 1) {
    throw 'Multiple EXE files found. Please check the deployment output.'
}

$Exe = $ExeCandidates[0]

Write-Host "Selected executable: $($Exe.FullName)"

# 8. Create clean release directory
$ReleaseDir = Join-Path $Root 'dist/release'
$AppDir = Join-Path $ReleaseDir 'Jarvis'

New-Item -ItemType Directory -Force -Path $AppDir | Out-Null

# Copy ONLY the executable
Copy-Item -Path $Exe.FullName -Destination (Join-Path $AppDir 'Jarvis.exe')

# 9. Create ZIP with a Jarvis folder
$Zip = Join-Path $ReleaseDir 'Jarvis-Windows-x64.zip'

if (Test-Path $Zip) {
    Remove-Item $Zip -Force
}

Compress-Archive `
    -Path $AppDir `
    -DestinationPath $Zip `
    -CompressionLevel Optimal

# 10. Verify archive structure
$Listing = @(tar -tf $Zip)

if ($LASTEXITCODE -ne 0) {
    throw 'ZIP integrity check failed.'
}

if (!($Listing -contains 'Jarvis/Jarvis.exe')) {
    throw 'Jarvis.exe is missing from the expected archive folder.'
}

if ($Listing.Count -ne 1) {
    throw "Unexpected files found in archive: $($Listing -join ', ')"
}

Write-Host ""
Write-Host "[OK] Windows package created:"
Write-Host $Zip
Write-Host ""
Write-Host "Archive contents:"
$Listing | ForEach-Object { Write-Host "  $_" }
