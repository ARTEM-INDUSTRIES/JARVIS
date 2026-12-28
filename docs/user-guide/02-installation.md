# Установка JARVIS

Здесь описаны требования и установка настольной версии JARVIS из официального репозитория.

> JARVIS находится в активной разработке. Установочные скрипты загружают и запускают код проекта. Используйте только официальный репозиторий: https://github.com/ARTEM-INDUSTRIES/JARVIS

## Поддерживаемые платформы

Целевые платформы проекта: Linux x86_64, Windows x64 и Android ARM64. Эта инструкция относится к настольной установке. Android собирается отдельно и устанавливается из APK.

## Требования

- 64-разрядная поддерживаемая ОС;
- интернет для загрузки исходников, зависимостей и голосовых моделей;
- микрофон и аудиовыход для голосового взаимодействия;
- Ollama и совместимая языковая модель (устанавливаются отдельно).

Версии Python:
- Linux: Python 3.11 или новее;
- Windows: установщик install.ps1 рассчитан на 64-разрядный Python 3.11.

Если в системе несколько версий Python, проверьте, какую версию вызывает команда запуска. Не заменяйте системный Python: установите нужную версию рядом с ним.

## Linux

В терминале выполните:

~~~bash
curl -fsSL https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.sh | bash
~~~

По умолчанию проект устанавливается в ~/Jarvis. Установщик скачивает архив исходников, сохраняет существующий config.yaml, запускает setup.sh, устанавливает Python-зависимости, загружает модели обнаружения ключевой фразы и голоса Piper, затем создаёт ярлык приложения.

На Linux установщик может использовать sudo для установки PortAudio через pacman, apt-get или dnf. Если используется другой пакетный менеджер, установите PortAudio самостоятельно.

Запуск после установки:

~~~bash
~/Jarvis/run.sh
~~~

Чтобы выбрать другой каталог, задайте JARVIS_HOME. Например, если install.sh уже скачан в текущий каталог:

~~~bash
JARVIS_HOME="$HOME/Applications/Jarvis" bash install.sh
~~~

Установщик управляет содержимым каталога установки. Не указывайте каталог с несвязанными важными файлами.

## Windows

Откройте PowerShell и выполните:

~~~powershell
irm https://raw.githubusercontent.com/ARTEM-INDUSTRIES/JARVIS/main/install.ps1 | iex
~~~

Установщик рассчитан на Windows x64 и Python 3.11 x64. Если нужный Python не найден, установите его и повторите установку.

Каталог установки по умолчанию:

~~~text
%LOCALAPPDATA%\Jarvis
~~~

Запуск:

~~~powershell
& "$env:LOCALAPPDATA\Jarvis\run.ps1"
~~~

Не перемещайте отдельные файлы из каталога установки: приложение использует комплект зависимостей и ресурсов.

## Установка из исходного кода

Этот вариант предназначен для разработчиков и тех, кто хочет запускать рабочую копию репозитория.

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

Если PowerShell блокирует активацию окружения, можно вызвать его интерпретатор напрямую:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r desktop-build-requirements.txt
.\.venv\Scripts\python.exe jarvis_ui.py
~~~

## Ollama и языковая модель

Установщик JARVIS не устанавливает Ollama и не загружает языковую модель. Установите Ollama с официального сайта https://ollama.com, затем загрузите рекомендуемую модель:

~~~bash
ollama pull qwen3:8b
~~~

Можно выбрать другую модель, но для полноценной работы инструментов она должна поддерживать вызов функций через Ollama.

## Что делает setup.sh

Linux-скрипт настройки создаёт виртуальное окружение .venv, устанавливает зависимости из requirements.txt, устанавливает openwakeword, загружает модели ключевой фразы и русскую/английскую голосовые модели Piper, проверяет аудиоустройства и наличие Ollama.

## Перед обновлением

1. Закройте JARVIS.
2. Сделайте резервную копию пользовательских данных и конфигурации.
3. Прочитайте заметки к версии.
4. Не удаляйте рабочее пространство JARVIS и хранилище ключей, если не понимаете их назначение.

Установщики сохраняют существующий config.yaml, но не считайте каталог приложения единственным местом хранения пользовательских данных.

## Если установка завершилась ошибкой

Сохраните полный текст ошибки, проверьте версию Python, свободное место и доступность GitHub/серверов загрузки. На Linux отдельно проверьте PortAudio и доступ к аудиоустройствам.

При создании Issue приложите ОС, способ установки и полный текст ошибки. Не публикуйте API-ключи, токены, пароли и личные пути.
