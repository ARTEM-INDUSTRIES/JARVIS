# First Launch

This guide walks you through checking the main components after installing JARVIS.

## 1. Check Ollama

Make sure Ollama is installed:

~~~bash
ollama --version
ollama list
~~~

If the recommended model has not been downloaded yet:

~~~bash
ollama pull qwen3:8b
~~~

Ollama must be available at the address configured in JARVIS. The default is \`http://localhost:11434\`.

## 2. Launch the Application

Linux:

~~~bash
~/Jarvis/run.sh
~~~

Windows PowerShell:

~~~powershell
& "$env:LOCALAPPDATA\Jarvis\run.ps1"
~~~

Running from source:

~~~bash
python jarvis_ui.py
~~~

When running from source, activate the project's virtual environment first.

## 3. Check the Interface

The JARVIS window should open. If it does not, check the terminal output, make sure you are running the correct project directory, and verify that dependencies are installed in the same virtual environment used to launch the application.

A message indicating that the QML interface has loaded confirms that the interface was loaded. It does not, by itself, prove that Ollama, the language model, the microphone, or background components are working.

## 4. Check the Language Model

Send a simple text prompt through the interface, if text input is available in your build.

If there is no response:

1. make sure Ollama is running;
2. check that the model appears in the output of \`ollama list\`;
3. verify the model name and Ollama address in JARVIS settings;
4. inspect the application logs;
5. try a direct request:

~~~bash
ollama run qwen3:8b
~~~

Full tool functionality requires function-calling support. Generating ordinary text does not prove that this capability is available.

## 5. Check the Microphone and Audio

Make sure the operating system has a working microphone selected, JARVIS has permission to use it, the correct input and output devices are selected, and the voice models are available.

On Linux, list audio devices with:

~~~bash
python -c "import sounddevice as sd; print(sd.query_devices())"
~~~

If no devices are listed, check PortAudio, PipeWire/PulseAudio, and your user-session permissions.

## 6. Check the Wake Word

Check the selected microphone, wake phrase, and detection threshold. If activation does not work, speak the phrase clearly, check the input level, and make sure another application is not occupying the microphone.

## 7. Configure the Application

The main settings are available through the interface. Depending on the version, you may be able to configure the Ollama model and address, audio devices, speech recognition, voice, wake phrase, and assistant behavior.

The application synchronizes supported settings with \`config.yaml\`. Do not add personal keys or secrets to the repository.

## 8. Start with Safe Actions

Begin with ordinary questions and simple requests. Before performing actions that modify data:

- check which file or resource will be affected;
- read the requested action carefully;
- back up important data;
- do not approve unfamiliar system commands.

Do not run JARVIS as an administrator or with \`sudo\` for normal use.

If something does not work, continue to [Troubleshooting](06-troubleshooting.md).
