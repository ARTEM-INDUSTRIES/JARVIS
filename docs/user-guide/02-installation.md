# Installing JARVIS

This guide describes the requirements and installation process for the desktop version of JARVIS from the official repository.

> JARVIS is under active development. Installation scripts download and execute project code. Use the official repository only: https://github.com/ARTEM-INDUSTRIES/JARVIS

## Supported Platforms

The project targets Linux x86_64, Windows x64, and Android ARM64. This guide covers desktop installation. Android is built separately and installed from an APK.

## Requirements

- a supported 64-bit operating system;
- an internet connection to download source code, dependencies, and voice models;
- a microphone and audio output device for voice interaction;
- Ollama and a compatible language model (installed separately).

Python versions:
- Linux: Python 3.11 or newer;
- Windows: the \`install.ps1\` installer targets 64-bit Python 3.11.

If multiple Python versions are installed, check which interpreter your launch command uses. Do not replace the system Python; install the required version alongside it.

## Linux

Run the following command in a terminal:

~~~bash
curl -fsSL https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.sh | bash
~~~

By default, the project is installed to \`~/Jarvis\`. The installer downloads the source archive, preserves an existing \`config.yaml\`, runs \`setup.sh\`, installs Python dependencies, downloads wake-word and Piper voice models, and creates an application launcher.

On Linux, the installer may use \`sudo\` to install PortAudio through \`pacman\`, \`apt-get\`, or \`dnf\`. If your system uses another package manager, install PortAudio manually.

Start JARVIS after installation:

~~~bash
~/Jarvis/run.sh
~~~

To choose another installation directory, set \`JARVIS_HOME\`. For example, if you have already downloaded \`install.sh\` into the current directory:

~~~bash
JARVIS_HOME="$HOME/Applications/Jarvis" bash install.sh
~~~

The installer manages the contents of the installation directory. Do not point it at a directory containing unrelated files you need to keep.

## Windows

Open PowerShell and run:

~~~powershell
irm https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.ps1 | iex
~~~

The installer targets Windows x64 and Python 3.11 x64. If the required Python version is not found, install it and run the installer again.

The default installation directory is:

~~~text
%LOCALAPPDATA%\Jarvis
~~~

Launch JARVIS with:

~~~powershell
& "$env:LOCALAPPDATA\Jarvis\run.ps1"
~~~

Do not move individual files out of the installation directory. The application relies on the dependencies and resources prepared by the installer.

## Installing from Source

This option is intended for developers and users who want to run a working copy of the repository.

### Linux

~~~bash
git clone https://github.com/ARTEM-INDUSTRIES/JARVIS.git
cd JARVIS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r desktop-build-requirements.txt
python jarvis_ui.py
~~~

### Windows PowerShell

~~~powershell
git clone https://github.com/ARTEM-INDUSTRIES/JARVIS.git
Set-Location JARVIS
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r desktop-build-requirements.txt
python jarvis_ui.py
~~~

If PowerShell blocks virtual-environment activation, you can invoke its Python interpreter directly:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r desktop-build-requirements.txt
.\.venv\Scripts\python.exe jarvis_ui.py
~~~

## Ollama and the Language Model

The JARVIS installer does not install Ollama or download a language model. Install Ollama from its official website, https://ollama.com, and then download the recommended model:

~~~bash
ollama pull qwen3:8b
~~~

You can choose another model, but full tool functionality requires a model that supports function calling through Ollama.

## What setup.sh Does

The Linux setup script creates the \`.venv\` virtual environment, installs dependencies from \`requirements.txt\`, installs \`openwakeword\`, downloads wake-word models and Russian/English Piper voice models, checks audio devices, and checks whether Ollama is available.

## Before Updating

1. Close JARVIS.
2. Back up your user data and configuration.
3. Read the release notes for the version you are installing.
4. Do not delete the JARVIS workspace or key storage unless you understand what they contain.

The installers preserve an existing \`config.yaml\`, but do not assume the application directory is the only location where user data is stored.

## If Installation Fails

Save the complete error output. Check your Python version, available disk space, and access to GitHub and model download servers. On Linux, also check PortAudio and access to audio devices.

When opening an issue, include your operating system, installation method, and the complete error message. Do not publish API keys, tokens, passwords, or personal file paths.
