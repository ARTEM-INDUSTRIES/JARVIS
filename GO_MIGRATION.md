# Go migration (draft)

This branch starts the Go port without replacing or deleting the working Python application. The existing QML files and YAML configuration remain untouched.

## Current prototype

- Reads existing config.yaml LLM settings and personality.
- Talks to local Ollama /api/chat.
- Persists and lists To-Do entries using the same per-user Jarvis/tasks.json location and JSON field names.
- Includes unit tests for config loading and To-Do persistence.

Run locally:

    go test ./...
    go run ./cmd/jarvis --check
    go run ./cmd/jarvis

The current executable is a text-console prototype, NOT yet a replacement for Jarvis.

## Compatibility contract / remaining migration

| Existing subsystem | Status |
|---|---|
| QML desktop/mobile interface | Not migrated; keep existing QML source unchanged until a compatible Qt/QML host is implemented |
| Wake-word detection (openWakeWord) and wake chime | Not migrated |
| Microphone capture, VAD and device selection | Not migrated |
| Speech recognition (current faster-whisper configuration) | Not migrated |
| Piper TTS and audio playback | Not migrated |
| Ollama chat and conversation history | Initial Go adapter implemented; streaming/tool semantics still need parity |
| YAML voice-command engine and fuzzy matching | Not migrated |
| Agent tools, weather, RSS morning show and workspace actions | Not migrated |
| To-Do JSON persistence | Initial compatible storage implementation; edit/delete/completion/voice intents still need parity |
| Vault (.jvault) | Not migrated; never open or write vaults with this prototype |
| Linux/Windows installers, AppImage and EXE packaging | Not migrated |

## Migration rules

1. Preserve the Python application as the known-good fallback throughout migration.
2. Keep existing QML files and visual layout unchanged unless a separately reviewed UI change is required.
3. Port each subsystem behind an interface and add parity tests against current behavior before switching the default launcher.
4. Preserve the .jvault wire format and prove old/new round-trip compatibility before allowing Go to modify vault data.
5. Do not remove Python dependencies, scripts, installers or CI jobs until the Go implementation passes Linux and Windows end-to-end checks.
6. Only switch the production launcher after voice, UI, agent tools, To-Do and vault parity are demonstrated.

This PR is intentionally a draft migration foundation, not a claim that the full rewrite is complete.
