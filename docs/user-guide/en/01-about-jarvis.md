# What Is JARVIS?

**JARVIS** is a personal voice-enabled AI assistant with a graphical interface. The project brings together a language model, speech recognition, text-to-speech, and tools for carrying out practical tasks.

The goal of JARVIS is to make interacting with a computer and information more natural: users can speak to the assistant or use its interface, ask questions, and request supported actions.

## Why JARVIS Exists

JARVIS is being developed as a personal assistant for everyday tasks. It can:
- answer questions and hold conversations;
- accept voice commands;
- search for information on the web;
- work with files within permitted locations;
- perform supported system operations on desktop platforms;
- speak its responses;
- work with a task list and other connected features.

The available actions depend on the operating system, configuration, installed components, and selected language model.

## Main Features

### Voice Interaction

JARVIS supports wake-word detection, speech recognition, and spoken responses. Voice interaction requires a working microphone and audio output device, as well as the necessary voice models.

### Language Model

JARVIS uses a language model through Ollama to generate responses. If the selected model supports tool calling, it can request available JARVIS tools when needed.

### Tools

Depending on the platform, the assistant can use web search, file operations, and a limited set of system actions. The presence of a tool does not mean every action is allowed: restrictions and checks still apply.

### User Interface

The desktop interface is built with PySide6 and QML. Users interact with the assistant and manage available settings through this interface.

### Additional Features

The repository also contains or is developing a task list, weather information, a morning briefing, YAML-based commands, and service integrations. The exact feature set depends on the project version.

## How It Works

A typical voice interaction follows this simplified flow:

1. The microphone captures audio.
2. The wake-word detector recognizes that the user is addressing the assistant.
3. Speech recognition converts the audio into text.
4. The language model generates a response and may request a tool when necessary.
5. JARVIS displays the response and, if voice output is enabled, speaks it.

The actual sequence may vary depending on the command and configuration.

## Supported Platforms

| Platform | Purpose |
|---|---|
| Linux x86_64 | Desktop application |
| Windows x64 | Desktop application |
| Android ARM64 | Mobile client with limited system-level capabilities |

The Android client does not provide unrestricted access to the system shell, desktop services, or package managers.

## Local Operation and Internet Access

The language model runs locally through Ollama. This does not mean every feature works offline: web search, resource downloads, and requests to external APIs require an internet connection.

## Security

JARVIS can interact with files and perform some system operations. Keep the following in mind:

- file tools are restricted to permitted working locations;
- available actions depend on the operating system;
- system changes may require confirmation or operating-system permissions;
- web pages and model responses should be treated as untrusted data;
- create backups before experimenting.

Do not run the application with elevated privileges unless there is a specific reason. Do not approve unfamiliar commands just because the language model suggested them.

## Next Step

Continue to [Installing JARVIS](02-installation.md).
