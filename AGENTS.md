# JARVIS

Кроссплатформенный голосовой ИИ-ассистент (Python 3.11, PySide6/QML, Ollama).
Платформы: Linux x86_64, Windows x64, Android ARM64.

## Структура
- `jarvis_ui.py`: текущая точка входа GUI
- `buddy.py`: старая точка входа для совместимости
- `brain.py`: диалог и обработка голоса
- `agent_tools.py`: инструменты (файлы, веб, команды, сервисы, пакеты)
- `platform_adapter.py`: всё, что зависит от ОС
- `jarvis_remote_api.py`: удалённый API
- `ui/qml/`: интерфейс
- `android_app/`: приложение Android
- `scripts/`, `.github/workflows/`: проверка, сборка и CI

## Команды
- Зависимости: `python -m pip install -r desktop-build-requirements.txt`
- Запуск: `python jarvis_ui.py`
- Сборка Linux: `bash scripts/build_appimage.sh`
- Сборка Windows: `.\scripts\build_windows.ps1`
- Сборка Android: `bash android_app/build-apk.sh`

## Правила
- Отвечай по-русски.
- Перед изменениями прочитай `CONTRIBUTING.md`.
- Платформенный код держи в `platform_adapter.py`.
- На Android не добавляй доступ к shell, сервисам и пакетным менеджерам.
- Не расширяй права файловых инструментов без явной просьбы.
- Не коммить ключи, токены, пароли и личные пути.
- Не меняй папки `backups/` и `.backups/`.

## Коммиты
- Префиксы: `feat:`, `fix:`, `improve:`, `perf:`.
- После пустой строки в конце сообщения добавляй:

Co-authored-by: opencode-agent[bot] <219766164+opencode-agent[bot]@users.noreply.github.com>
