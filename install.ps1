$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$InstallerArgs = @($args)
$PreRelease = $false
foreach ($Argument in $InstallerArgs) {
    if ($Argument -eq '--pre-release' -or $Argument -eq '-PreRelease') {
        $PreRelease = $true
    } elseif ($Argument -eq '-h' -or $Argument -eq '--help') {
        Write-Host 'Usage: .\install.ps1 [--pre-release]'
        exit 0
    } else {
        throw "Unknown option: $Argument. Usage: .\install.ps1 [--pre-release]"
    }
}
$Repo = 'https://github.com/ARTEM-INDUSTRIES/JARVIS'
$InstallDir = if ($env:JARVIS_HOME) { [IO.Path]::GetFullPath($env:JARVIS_HOME) } else { Join-Path $env:LOCALAPPDATA 'Jarvis' }
$ParentDir = Split-Path -Parent $InstallDir
$TempDir = Join-Path $env:TEMP ("JarvisInstall-" + [guid]::NewGuid().ToString('N'))
$ZipPath = Join-Path $TempDir 'jarvis.zip'
$SourceDir = Join-Path $TempDir 'source'
$OldDir = "$InstallDir.previous"
$HadOldInstall = $false
$NewInstallPlaced = $false
$PythonCommand = $null
$PythonPrefixArgs = @()

function Write-Step([string]$Message) {
    Write-Host ([Environment]::NewLine + '==> ' + $Message) -ForegroundColor Cyan
}

function Invoke-Download([string]$Uri, [string]$Destination) {
    $LastError = $null
    for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
        try {
            Invoke-WebRequest -Uri $Uri -OutFile $Destination -UseBasicParsing
            if (!(Test-Path -LiteralPath $Destination -PathType Leaf)) {
                throw "Download did not create $Destination"
            }
            return
        }
        catch {
            $LastError = $_
            Remove-Item -LiteralPath $Destination -Force -ErrorAction SilentlyContinue
            if ($Attempt -lt 3) { Start-Sleep -Seconds (2 * $Attempt) }
        }
    }
    throw "Download failed after 3 attempts: $Uri. $LastError"
}

try {
    New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

    Write-Step 'Checking Python 3.11 (64-bit)'
    $PyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($PyLauncher) {
        & $PyLauncher.Source -3.11 -c "import struct,sys; assert sys.version_info[:2] == (3,11), sys.version; assert struct.calcsize('P') == 8, '64-bit Python is required'"
        if ($LASTEXITCODE -eq 0) {
            $PythonCommand = $PyLauncher.Source
            $PythonPrefixArgs = @('-3.11')
        }
    }

    if (!$PythonCommand) {
        $PythonExe = Get-Command python -ErrorAction SilentlyContinue
        if ($PythonExe) {
            & $PythonExe.Source -c "import struct,sys; assert sys.version_info[:2] == (3,11), sys.version; assert struct.calcsize('P') == 8, '64-bit Python is required'"
            if ($LASTEXITCODE -eq 0) { $PythonCommand = $PythonExe.Source }
        }
    }

    if (!$PythonCommand) {
        $Winget = Get-Command winget -ErrorAction SilentlyContinue
        if ($Winget) {
            Write-Host 'Python 3.11 was not found. Installing it with Windows Package Manager...' -ForegroundColor Yellow
            & $Winget.Source install --id Python.Python.3.11 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -eq 0) {
                $Candidates = @(
                    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'),
                    (Join-Path $env:ProgramFiles 'Python311\python.exe')
                )
                foreach ($Candidate in $Candidates) {
                    if (Test-Path -LiteralPath $Candidate -PathType Leaf) {
                        & $Candidate -c "import struct,sys; assert sys.version_info[:2] == (3,11); assert struct.calcsize('P') == 8"
                        if ($LASTEXITCODE -eq 0) { $PythonCommand = $Candidate; break }
                    }
                }
            }
        }
    }

    if (!$PythonCommand) {
        throw 'Python 3.11 (64-bit) is required. Install it from https://www.python.org/downloads/ and rerun this installer.'
    }

    if ($PreRelease) {
        Write-Step 'Finding the latest JARVIS pre-release'
        $Releases = Invoke-RestMethod -Uri 'https://api.github.com/repos/ARTEM-INDUSTRIES/JARVIS/releases?per_page=100' -Headers @{
            Accept = 'application/vnd.github+json'
            'X-GitHub-Api-Version' = '2022-11-28'
            'User-Agent' = 'JARVIS-Installer'
        }
        $LatestPreRelease = $Releases |
            Where-Object { $_.prerelease -and !$_.draft } |
            Select-Object -First 1
        if (!$LatestPreRelease -or !$LatestPreRelease.zipball_url) {
            throw 'No published JARVIS pre-release was found.'
        }
        Write-Step "Downloading JARVIS pre-release $($LatestPreRelease.tag_name)"
        Invoke-Download $LatestPreRelease.zipball_url $ZipPath
    } else {
        Write-Step 'Downloading JARVIS source archive (main)'
        Invoke-Download "$Repo/archive/refs/heads/main.zip" $ZipPath
    }
    Expand-Archive -LiteralPath $ZipPath -DestinationPath $TempDir -Force
    $Extracted = Get-ChildItem -LiteralPath $TempDir -Directory |
        Where-Object { $_.Name -like 'JARVIS-*' } |
        Select-Object -First 1
    if (!$Extracted) { throw 'Could not find extracted JARVIS source.' }
    Move-Item -LiteralPath $Extracted.FullName -Destination $SourceDir

    # Preserve configuration only. Windows venvs contain absolute paths and
    # must be recreated after the install directory has been moved.
    if (Test-Path -LiteralPath (Join-Path $InstallDir 'config.yaml')) {
        Copy-Item -LiteralPath (Join-Path $InstallDir 'config.yaml') -Destination (Join-Path $SourceDir 'config.yaml') -Force
    }

    New-Item -ItemType Directory -Force -Path $ParentDir | Out-Null
    if (Test-Path -LiteralPath $OldDir) { Remove-Item -LiteralPath $OldDir -Recurse -Force }
    if (Test-Path -LiteralPath $InstallDir) {
        Move-Item -LiteralPath $InstallDir -Destination $OldDir
        $HadOldInstall = $true
    }
    Move-Item -LiteralPath $SourceDir -Destination $InstallDir
    $NewInstallPlaced = $true

    Write-Step 'Creating a clean Python environment'
    $VenvPath = Join-Path $InstallDir '.venv'
    & $PythonCommand @PythonPrefixArgs -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    $VenvPython = Join-Path $VenvPath 'Scripts\python.exe'
    if (!(Test-Path -LiteralPath $VenvPython -PathType Leaf)) { throw 'Python virtual environment was not created correctly.' }

    Write-Step 'Installing JARVIS Python dependencies'
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
    & $VenvPython -m pip install -r (Join-Path $InstallDir 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the pip output above.' }

    Write-Step 'Installing wake-word detection'
    & $VenvPython -m pip install 'openwakeword>=0.6'
    if ($LASTEXITCODE -ne 0) {
        # The optional TensorFlow Lite runtime is not published for every
        # Windows/Python combination; JARVIS uses openWakeWord's ONNX backend.
        & $VenvPython -m pip install --no-deps 'openwakeword>=0.6'
        if ($LASTEXITCODE -ne 0) { throw 'Could not install openwakeword.' }
        & $VenvPython -m pip install tqdm scipy scikit-learn
        if ($LASTEXITCODE -ne 0) { throw 'Could not install openwakeword dependencies.' }
    }
    & $VenvPython -c "import openwakeword.utils as u; u.download_models()"
    if ($LASTEXITCODE -ne 0) { throw 'Wake-word model download failed.' }

    Write-Step 'Downloading Russian and English Piper voices'
    $VoiceDir = Join-Path $InstallDir 'voices'
    New-Item -ItemType Directory -Force -Path $VoiceDir | Out-Null
    $VoiceModels = @(
        @{ Name = 'Russian Ruslan Medium'; Base = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/ruslan/medium'; File = 'ru_RU-ruslan-medium.onnx' },
        @{ Name = 'English Lessac Medium'; Base = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium'; File = 'en_US-lessac-medium.onnx' }
    )
    foreach ($Voice in $VoiceModels) {
        $ModelPath = Join-Path $VoiceDir $Voice.File
        Invoke-Download "$($Voice.Base)/$($Voice.File)" $ModelPath
        Invoke-Download "$($Voice.Base)/$($Voice.File).json" "$ModelPath.json"
        if ((Get-Item -LiteralPath $ModelPath).Length -lt 1MB) { throw "The $($Voice.Name) Piper model is unexpectedly small." }
    }

    Write-Step 'Validating Python runtime and both Piper voices'
    & $VenvPython -c "import sys, PySide6, sounddevice, numpy, yaml, requests, faster_whisper, onnxruntime; from piper import PiperVoice; [PiperVoice.load(p) for p in sys.argv[1:]]; print('JARVIS runtime and both Piper voices: OK')" (Join-Path $VoiceDir 'ru_RU-ruslan-medium.onnx') (Join-Path $VoiceDir 'en_US-lessac-medium.onnx')
    if ($LASTEXITCODE -ne 0) { throw 'JARVIS runtime validation failed.' }

    Write-Step 'Copying the JARVIS icon from the repository'
    $BrandSvg = Join-Path $InstallDir 'jarvis-icon.svg'
    $BrandPng = Join-Path $InstallDir 'jarvis-icon.png'
    $BrandIco = Join-Path $InstallDir 'jarvis-icon.ico'
    $RepositoryIcon = Join-Path $InstallDir 'docs\jarvis-icon.svg'
    if (!(Test-Path -LiteralPath $RepositoryIcon -PathType Leaf)) {
        throw 'The repository JARVIS icon is missing: docs/jarvis-icon.svg'
    }
    Copy-Item -LiteralPath $RepositoryIcon -Destination $BrandSvg -Force
    $SvgToPng = @'
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
import sys
renderer = QSvgRenderer(sys.argv[1])
if not renderer.isValid():
    raise SystemExit("Invalid JARVIS SVG icon")
image = QImage(512, 512, QImage.Format.Format_ARGB32)
image.fill(0)
painter = QPainter(image)
renderer.render(painter)
painter.end()
if not image.save(sys.argv[2], "PNG"):
    raise SystemExit("Could not render JARVIS SVG icon")
'@
    & $VenvPython -c $SvgToPng $BrandSvg $BrandPng
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $BrandPng -PathType Leaf)) {
        throw 'Could not convert the repository JARVIS SVG icon for the Windows shortcut.'
    }
    Add-Type -AssemblyName System.Drawing
    $BrandBitmap = [System.Drawing.Bitmap]::FromFile($BrandPng)
    try {
        $IconHandle = $BrandBitmap.GetHicon()
        try {
            $BrandIcon = [System.Drawing.Icon]::FromHandle($IconHandle)
            $IconStream = [IO.File]::Open($BrandIco, [IO.FileMode]::Create)
            try { $BrandIcon.Save($IconStream) } finally { $IconStream.Dispose(); $BrandIcon.Dispose() }
        }
        finally {
            if (-not ([System.Management.Automation.PSTypeName]'JarvisIconNative').Type) {
                Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class JarvisIconNative { [DllImport("user32.dll", SetLastError=true)] public static extern bool DestroyIcon(IntPtr hIcon); }'
            }
            [JarvisIconNative]::DestroyIcon($IconHandle) | Out-Null
        }
    }
    finally { $BrandBitmap.Dispose() }
    if (!(Test-Path -LiteralPath $BrandIco -PathType Leaf)) { throw 'Could not create the JARVIS .ico file.' }

    Write-Step 'Creating Start menu and desktop shortcuts'
    $Shell = New-Object -ComObject WScript.Shell
    $RunScript = Join-Path $InstallDir 'run.ps1'
    if (!(Test-Path -LiteralPath $RunScript -PathType Leaf)) { throw 'run.ps1 is missing from the downloaded source.' }
    $PowerShellExe = (Get-Command powershell.exe -ErrorAction Stop).Source
    $Desktop = [Environment]::GetFolderPath('Desktop')
    $StartMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    New-Item -ItemType Directory -Force -Path $StartMenu | Out-Null

    foreach ($ShortcutPath in @((Join-Path $Desktop 'Jarvis.lnk'), (Join-Path $StartMenu 'Jarvis.lnk'))) {
        $Shortcut = $Shell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = $PowerShellExe
        $Shortcut.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $RunScript + '"'
        $Shortcut.WorkingDirectory = $InstallDir
        $Shortcut.Description = 'Start JARVIS voice assistant'
        $Shortcut.IconLocation = $BrandIco + ',0'
        $Shortcut.Save()
    }

    if (Test-Path -LiteralPath $OldDir) { Remove-Item -LiteralPath $OldDir -Recurse -Force }
    Write-Host ''
    Write-Host "JARVIS installed successfully in: $InstallDir" -ForegroundColor Green
    Write-Host 'Launch JARVIS from the Start menu or the desktop shortcut.'
    if (!(Get-Command ollama -ErrorAction SilentlyContinue)) {
        Write-Host 'Ollama is not installed. Install it from https://ollama.com, then run: ollama pull qwen3:8b' -ForegroundColor Yellow
    } else {
        Write-Host 'If the configured model is not installed yet, run: ollama pull qwen3:8b' -ForegroundColor Yellow
    }
}
catch {
    Write-Host ''
    Write-Host "JARVIS installation failed: $($_.Exception.Message)" -ForegroundColor Red
    if ($NewInstallPlaced -and (Test-Path -LiteralPath $InstallDir)) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($HadOldInstall -and (Test-Path -LiteralPath $OldDir)) {
        Move-Item -LiteralPath $OldDir -Destination $InstallDir
        Write-Host 'The previous JARVIS installation has been restored.' -ForegroundColor Yellow
    }
    throw
}
finally {
    if (Test-Path -LiteralPath $TempDir) {
        Remove-Item -LiteralPath $TempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
