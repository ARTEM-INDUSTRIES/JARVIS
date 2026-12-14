$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Root

$Python = (Get-Command python -ErrorAction Stop).Source
Write-Host "=== JARVIS Windows / PyInstaller build ==="

$Required = @(
    'buddy.py',
    'jarvis_ui.py',
    'brain.py',
    'agent_tools.py',
    'config.yaml',
    'ui/qml/Desktop.qml',
    'JARVIS.spec'
)
foreach ($File in $Required) {
    if (!(Test-Path $File)) {
        throw "Required JARVIS file missing: $File"
    }
}

Write-Host "Cleaning previous build..."
foreach ($Path in @('dist', 'build')) {
    if (Test-Path $Path) {
        Remove-Item $Path -Recurse -Force
    }
}

& $Python -m py_compile buddy.py jarvis_ui.py brain.py weather.py eyes.py agent_tools.py platform_adapter.py todo_manager.py
if ($LASTEXITCODE -ne 0) {
    throw 'Python syntax validation failed.'
}

Write-Host "Building onedir application with PyInstaller..."
& $Python -m PyInstaller --clean --noconfirm --distpath dist --workpath build JARVIS.spec
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller build failed.'
}

$AppDir = Join-Path $Root 'dist/Jarvis'
$Exe = Join-Path $AppDir 'Jarvis.exe'
if (!(Test-Path $Exe)) {
    throw "PyInstaller did not produce $Exe"
}
foreach ($File in @('_internal/config.yaml', '_internal/ui/qml/Desktop.qml')) {
    if (!(Test-Path (Join-Path $AppDir $File))) {
        throw "Packaged runtime file missing: $File"
    }
}

$env:QT_QPA_PLATFORM = 'offscreen'
& $Exe --config (Join-Path $AppDir '_internal/config.yaml') --demo --check-qml
if ($LASTEXITCODE -ne 0) {
    throw 'Packaged Windows QML smoke test failed.'
}
Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue

$ReleaseDir = Join-Path $Root 'dist/release'
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
$Zip = Join-Path $ReleaseDir 'Jarvis-Windows-x64.zip'
if (Test-Path $Zip) {
    Remove-Item $Zip -Force
}

Compress-Archive -Path $AppDir -DestinationPath $Zip -CompressionLevel Optimal

$Listing = @(tar -tf $Zip)
if ($LASTEXITCODE -ne 0) {
    throw 'ZIP integrity check failed.'
}
if (!($Listing -contains 'Jarvis/Jarvis.exe')) {
    throw 'Jarvis.exe is missing from the release archive.'
}
if (!($Listing -contains 'Jarvis/_internal/config.yaml')) {
    throw 'config.yaml is missing from the release archive.'
}
if (!($Listing -contains 'Jarvis/_internal/ui/qml/Desktop.qml')) {
    throw 'Desktop.qml is missing from the release archive.'
}

Write-Host "[OK] Windows package created: $Zip"
Write-Host "Archive contains $($Listing.Count) files."
