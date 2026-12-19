$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Repo = 'https://github.com/ARTEM-INDUSTRIES/JARVIS'
$InstallDir = if ($env:JARVIS_HOME) { $env:JARVIS_HOME } else { Join-Path $env:LOCALAPPDATA 'Jarvis' }
$TempDir = Join-Path $env:TEMP ("JarvisInstall-" + [guid]::NewGuid().ToString('N'))
$ZipPath = Join-Path $TempDir 'jarvis.zip'
$SourceDir = Join-Path $TempDir 'source'
$OldDir = "$InstallDir.previous"
$HadOldInstall = $false
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
try {
    Write-Host 'Downloading Jarvis source archive...' -ForegroundColor Cyan
    Invoke-WebRequest -Uri "$Repo/archive/refs/heads/main.zip" -OutFile $ZipPath
    Expand-Archive -LiteralPath $ZipPath -DestinationPath $TempDir -Force
    $Extracted = Get-ChildItem -LiteralPath $TempDir -Directory | Where-Object { $_.Name -like 'JARVIS-*' } | Select-Object -First 1
    if (!$Extracted) { throw 'Could not find extracted Jarvis source.' }
    Move-Item $Extracted.FullName $SourceDir
    if (Test-Path (Join-Path $InstallDir 'config.yaml')) { Copy-Item (Join-Path $InstallDir 'config.yaml') (Join-Path $SourceDir 'config.yaml') -Force }
    if (Test-Path (Join-Path $InstallDir '.venv')) { Copy-Item (Join-Path $InstallDir '.venv') (Join-Path $SourceDir '.venv') -Recurse -Force }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $InstallDir) | Out-Null
    if (Test-Path $OldDir) { Remove-Item $OldDir -Recurse -Force }
    if (Test-Path $InstallDir) { Move-Item $InstallDir $OldDir; $HadOldInstall = $true }
    Move-Item $SourceDir $InstallDir

    $Py = Get-Command py -ErrorAction SilentlyContinue
    if ($Py) {
        & py -3.11 -m venv (Join-Path $InstallDir '.venv')
        if ($LASTEXITCODE -ne 0) { & py -3 -m venv (Join-Path $InstallDir '.venv') }
    } else { & python -m venv (Join-Path $InstallDir '.venv') }
    $VenvPython = Join-Path $InstallDir '.venv\Scripts\python.exe'
    if (!(Test-Path $VenvPython)) { throw 'Python 3 is required. Install Python 3.11 and retry.' }
    Write-Host 'Installing dependencies, Piper and wake-word model...' -ForegroundColor Cyan
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
    & $VenvPython -m pip install -r (Join-Path $InstallDir 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    & $VenvPython -m pip install 'openwakeword>=0.6'
    if ($LASTEXITCODE -ne 0) {
        & $VenvPython -m pip install --no-deps 'openwakeword>=0.6'
        & $VenvPython -m pip install tqdm scipy scikit-learn
    }
    & $VenvPython -c "import openwakeword.utils as u; u.download_models()"
    if ($LASTEXITCODE -ne 0) { throw 'Wake-word model download failed.' }
    $VoiceDir = Join-Path $InstallDir 'voices'
    New-Item -ItemType Directory -Force -Path $VoiceDir | Out-Null
    $VoiceBase = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/ruslan/medium'
    Invoke-WebRequest "$VoiceBase/ru_RU-ruslan-medium.onnx" -OutFile (Join-Path $VoiceDir 'ru_RU-ruslan-medium.onnx')
    Invoke-WebRequest "$VoiceBase/ru_RU-ruslan-medium.onnx.json" -OutFile (Join-Path $VoiceDir 'ru_RU-ruslan-medium.onnx.json')

    $Shell = New-Object -ComObject WScript.Shell
    $RunScript = Join-Path $InstallDir 'run.ps1'
    $Desktop = [Environment]::GetFolderPath('Desktop')
    $StartMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    New-Item -ItemType Directory -Force -Path $StartMenu | Out-Null
    foreach ($ShortcutPath in @((Join-Path $Desktop 'Jarvis.lnk'),(Join-Path $StartMenu 'Jarvis.lnk'))) {
        $Shortcut = $Shell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = (Get-Command powershell.exe).Source
        $Shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $RunScript + '"'
        $Shortcut.WorkingDirectory = $InstallDir
        $Shortcut.Description = 'Start Jarvis voice assistant'
        $Shortcut.Save()
    }
    if (Test-Path $OldDir) { Remove-Item $OldDir -Recurse -Force }
    Write-Host "Jarvis installed in $InstallDir" -ForegroundColor Green
    Write-Host 'Use the Jarvis shortcut on your desktop or in the Start menu.'
}
catch {
    if ($HadOldInstall -and (Test-Path $OldDir)) {
        if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force }
        Move-Item $OldDir $InstallDir
    }
    throw
}
finally { if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force -ErrorAction SilentlyContinue } }
