# Troubleshooting

This guide covers the first steps for diagnosing common problems. If the issue persists, open a GitHub Issue with environment details and the exact error message.

## The Application Does Not Start

1. Make sure you are launching JARVIS from the correct directory.
2. Verify that the virtual environment exists and dependencies are installed.
3. Check that the launch command uses the same Python interpreter where the dependencies were installed.
4. Save the complete traceback from the terminal.

Check the interpreter:

~~~bash
python --version
python -c "import sys; print(sys.executable)"
~~~

Check the main imports:

~~~bash
python -c "import PySide6, sounddevice, numpy, yaml, requests"
~~~

## The Window Does Not Appear or QML Reports Errors

- Check Qt/QML messages in the terminal.
- Make sure the QML files are present in \`ui/qml/\`.
- If the log contains \`ReferenceError: ... is not defined\`, verify that the Python context property is registered under the same name used in QML.
- If \`Connections\` reports that a handler does not match a signal, compare the handler name with the signal exposed by the object assigned to \`target\`.

A message saying that QML has loaded does not, by itself, confirm that all assistant components have started.

## Ollama or the Model Is Unavailable

Check Ollama:

~~~bash
ollama --version
ollama list
~~~

If the model is missing, download it:

~~~bash
ollama pull qwen3:8b
~~~

Make sure Ollama is available at the address configured in JARVIS (the default is \`http://localhost:11434\`). An alternative model must support tool calling through Ollama.

## JARVIS Does Not Detect the Wake Word

- Check the selected microphone and operating-system permissions.
- Make sure another application is not occupying the microphone.
- Check the input level and detection threshold.
- Verify that the openWakeWord models are available.

On Linux, list audio devices with:

~~~bash
python -c "import sounddevice as sd; print(sd.query_devices())"
~~~

## There Is No Spoken Audio

Check the output device, system volume, availability of Piper voice files, and logs for voice-model loading errors.

## A Tool Is Unavailable

Tool availability depends on the platform, configuration, and process permissions. Some system tools are intentionally unavailable to the Android client. Do not try to bypass these restrictions by running the application with elevated privileges.

## The Installer Fails

Record your operating system and version, Python version, installer command, complete error output, and the step where the failure occurred.

Do not publish API keys, tokens, passwords, secret-file contents, or personal data.

## Reporting a Bug

Open an issue at https://github.com/ARTEM-INDUSTRIES/JARVIS/issues. Include the expected and actual behavior, reproduction steps, project version, and a sanitized error log.
