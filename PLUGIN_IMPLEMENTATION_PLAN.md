# План реализации системы плагинов JARVIS

## Состояние Git
- Ветка: `feature/plugin-system-sdk` (переименована из `feat/plugin-system-sdk`, база `af5e363`).
- Этап A закоммичен (ядро `jarvis_plugins/`, скрипт `jarvis`, `platform_adapter.py`, hook в `brain.py`, `tests/test_plugin_core.py`, этот план).
- Этап B закоммичен (постоянный процесс Lua, JSON-RPC жизненный цикл, живые права на syscall, таймауты/аварии, очистка ресурсов, тесты и этот план).
- Намеренно **не закоммичены до Этапа C (GUI)**: `jarvis_ui.py`, `ui/qml/Desktop.qml`, `ui/qml/Main.qml` (в рабочем дереве синхронные вызовы GUI и незавершённая синхронизация QML).
- Пустые каталоги-заготовки (не отслеживаются git): `jarvis_plugins/runtimes/`, `jarvis_plugins/cli_commands/`, `docs/plugins/`, `plugins/examples/`.
- В окружении: системный `lua` — **5.5.1** (не 5.4), Python 3.15.3, Node, Ruby, `git`; `wasmtime`/`wasmer`/`lupa` нет; `PySide6` и `requests` в текущем `python3` не установлены (в `requirements.txt`/`ci-requirements.txt` объявлены); `pytest`/`keyring` не установлены (часть старых `tests/` локально не запускается, `tests/test_android_build_contract.py` падает на локальном `pysidedeploy.spec` независимо от плагинов).

## Что уже реализовано
- `jarvis_plugins/manifest.py` — схема и валидация `manifest.yaml` (id, semver, типы `voice/custom/command`, runtime, права, зависимости, entry).
- `jarvis_plugins/package.py` — сборка/валидация `.jarvis` (ZIP), проверки архива (traversal, размеры, дубликаты, symlinks), безопасная распаковка, `init_plugin_project`.
- `jarvis_plugins/storage.py` — пути данных (`JARVIS_PLUGIN_HOME` для изоляции тестов; Windows `%APPDATA%`, Linux `XDG_DATA_HOME`/`~/.local/share`).
- `jarvis_plugins/runtime_base.py`, `runtime_lua.py`, `runtime_process.py`, `runtime_registry.py` — интерфейс runtime, постоянный Lua-процесс на модуль с JSON-lines RPC и жизненным циклом (`start`/`stop`/`restart`), процессные адаптеры Python/Node/Ruby/WASM.
- `jarvis_plugins/host_api.py` — syscall bridge с проверкой прав (`file.*`, `ui.*`, `voice.speak`, `command.*`, `job.run`, `terminate`, `shutdown`, `event.*`, `storage.*`, `network.get`, `log.write`).
- `jarvis_plugins/manager.py` — установка из `.jarvis`/папки/GitHub/URL, удаление, вкл/выкл, start/stop/restart, запуск событий, права, конфиг, логи.
- `jarvis_plugins/dependencies.py` — GitHub clone по тегу/ветке с кэшем, транзитивный граф, циклы, конфликты версий, подтверждение установки зависимостей.
- `jarvis_plugins/cli.py`, `__main__.py`, скрипт `jarvis` — команды `plugin init/build/validate/run/install/uninstall/list/info/enable/disable/start/stop/logs/search/update/publish` и `runtime list/info/detect/install/uninstall`.
- Частичная интеграция GUI/голоса: `jarvis_ui.py` (слоты/свойства `PluginManager`), `brain.py` (`plugin_manager` + хук `voice`), `ui/qml/Desktop.qml` и `ui/qml/Main.qml` (вкладки модули/интерпретаторы/журнал, drag-drop, импорт).

## Что реально проверено запуском
1. `init_plugin_project` → `build_package` → `validate_package` — прошло.
2. `python3 jarvis plugin --help` и `python3 jarvis runtime list` — работают (обнаружены Lua 5.5.1, Python, Node, Ruby; WASM отмечен отсутствующим).
3. Сквозной smoke Lua (с `JARVIS_PLUGIN_HOME` во временной папке): install → grant permissions → start (`load`) → run (`command`) → stop (`unload`) → uninstall — прошло, `ui.show`/`log`/`storage` через bridge вызывались.
4. **Этап A**:
   - `python3 -m py_compile` для `platform_adapter.py`, `brain.py`, `jarvis_plugins/*.py` — OK.
   - `python3 -m unittest tests.test_plugin_core -v` — **9/9 OK** (~1.3 с).
   - Дополнительный расширенный smoke-скрипт вне репозитория — **55/55 проверок OK**: CLI `init/validate/build/publish/install/uninstall/run` и `--help`, `publish --github-release` (с тестовым бинарём `gh`), Lua `require` локального модуля и RPC `jarvis.job.run`, `print` в stdout и `terminate()`, отсутствие `.jarvis_lua_shim.lua` в каталоге плагина и временных shim-файлов после завершения, Python `ProcessJsonRuntime` через `platform_adapter`, `job.run` с деревом дочерних процессов по таймауту (осиротевший `sleep` не остаётся), симуляция Android (`detect_platform -> "android"`) для `job.run`/Lua/Python/git/зависимостей.
5. **Этап B**:
   - `python3 -m py_compile` для `platform_adapter.py` и `jarvis_plugins/*.py` — OK.
   - `python3 -m unittest tests.test_plugin_core -v` — **17/17 OK** (~9 с), после тестов `pgrep -a lua` пуст.
   - Внешняя проверка реального Lua-модуля (скрипт вне репозитория, отдельные процессы Python):
     - штатный шаблон через `./jarvis plugin init/validate/build/run` (`--keep-installed`) — работает, `command` возвращает результат в stdout;
     - один процесс на модуль: `on_load` 1 раз на процесс, Lua-состояние (`local counter`) сохраняется между `command`/`voice`/`custom` событиями, `pid` не меняется; параллельные вызовы в одном процессе сериализуются без перекрёстных ответов (8 потоков → счётчик 3..10 в одном PID), разные плагины исполняются параллельно;
     - `start` идемпотентен (`already_running`, тот же `pid`), `stop` вызывает `on_unload` один раз и завершает реальный процесс (`pid_is_running == False`, `status="stopped"`), повторный `stop` процесс не создаёт; `restart` и повторный запуск после `stop` поднимают новый процесс с новым `pid` и чистым состоянием; `jarvis.terminate()` в хендлере и на верхнем уровне корректно останавливает плагин (`status="stopped"`);
     - права проверяются на каждом syscall и пересчитываются на лету: отзыв/возврат `ui.show` и невыданный `job.run` через `set_granted_permissions` сразу влияют на живой процесс без рестарта;
     - таймаут зависшего события и зависшего `on_unload` убивает дерево процессов, `stop` при этом успешен; `kill -9` процесса Lua между событиями и во время события детектируется (фоновый поток чтения stdout / обрыв ответа), статус становится `error`, следующий `run` сам поднимает новый процесс и выполняется;
     - `print` идёт в JSON-сообщение `log` (stdout остаётся чистым протоколом) и в `plugin.log`, stderr собирается потоком-читателем и попадает в `plugin.log` и `data["stderr"]`; control chars (`\x00`, `\b`, `\f`) не ломают JSON; байткод через `load` заблокирован (`mode='t'`), `package.searchpath` и `debug` недоступны; временные `jarvis_shim_*.lua` и `runtime.json` удаляются после остановки;
     - отдельный процесс-хост убит через `SIGKILL` (`kill -9`) во время зависшего Lua-обработчика: осиротевший крутящийся Lua-процесс пережил хост, но был найден по `runtime.json` + проверке `/proc/<pid>/cmdline` (`jarvis_shim_`) и убит через `platform_adapter.kill_pid_tree` при следующем `stop`/`start`; при обычном выходе Python-процесса без явного `close()` дочерние Lua-процессы убираются через `atexit`; CLI `plugin run` закрывает созданные им сессии в `finally`.
6. Не проверено: GUI (`PySide6` отсутствует), `brain.py` вживую (проверен только контракт ленивого автозапуска `event="voice"`, аналогичный вызову из `_try_plugin_voice`), Node/Ruby/WASM плагины, реальный GitHub clone/зависимости, `network.get` (нет `requests`), `Mobile.qml`, упаковка AppImage/Windows, запуск на Windows/macOS.

## Этап A — статус (выполнен)
- `cli.py`: убран падучий `subprocess.run` в `publish` (теперь `run_plugin_command` + `TimeoutExpired`), `gh` через `find_executable`, `main` ловит `UnsupportedPlatformError` (код 2).
- Lua shim и `runtime_lua.py`:
  - `debug` (`_G` и `package.loaded`), `io`, `os.execute`/`os.exit`/`os.getenv`/`os.remove`/`os.rename`/`os.tmpname`/`os.setlocale`, `loadfile`/`dofile` и `package.loadlib` недоступны плагину; `package.cpath = ''`, `package.path` только каталог плагина; C-ссылки `io.stdin`/`io.stdout`/`os.getenv`/`os.exit`/`loadfile` сохранены в локальных upvalue shim **до** очистки.
  - Чтение stdout через поток-читатель + `queue.Queue` (неблокирующее ожидание с `time.monotonic()` deadline), stderr собирается отдельно и **не** считается ошибкой при `ok=true`.
  - Таймауты инициализации и события, гарантированное завершение группы/дерева процессов (`kill_process_tree`) и закрытие pipe в `finally`, `send` устойчив к `BrokenPipeError`; принудительное завершение после успешного `event_result` не считается ошибкой; `on_unload` не вызывается дважды; `stop` ограничен таймаутом 5 с.
  - Shim пишется во временный файл (`tempfile`) и удаляется в `finally`, в каталоге плагина артефактов не остаётся; `entry` проверяется на вхождение в каталог плагина; версия интерпретатора проверяется регуляркой `Lua X.Y` (5.4+, без LuaJIT/5.1–5.3).
- Права и syscall bridge:
  - `manager.set_granted_permissions`/`_context_for`/`list_installed` ограничивают права пересечением `manifest.permissions & PERMISSIONS`.
  - `_safe_read_path`/`_safe_data_path` блокируют `..`, абсолютные пути, NUL, выход через symlink и `assets/..`; `network.get`/`_download_file` используют `validate_public_http_url` (без localhost/приватных IP и редиректов при скачивании); `shutdown` требует `shutdown_confirm_callback`; опциональные callback-и (`command_invoke`, `shutdown_confirm`, `event_publish`) вынесены в `PluginManager.__init__` (по умолчанию безопасный запрет).
- Платформенные операции в `platform_adapter.py`: `plugin_data_root` (`storage.data_root` делегирует туда), `supports_plugin_subprocesses`/`ensure_plugin_subprocess_allowed`, `find_executable`, `plugin_popen_kwargs`, `kill_process_tree` (POSIX `killpg SIGKILL`, Windows `taskkill /F /T`), `run_plugin_command` (без shell, `encoding='utf-8'`, kill дерева при таймауте). Все внешние процессы (`job.run`, Lua, Python/Node/Ruby/WASM runtime, `git` в `manager.py` и `dependencies.py`, `gh` в `publish`) идут через `platform_adapter` и запрещены на Android.

## Этап B — статус (выполнен)
- Постоянный процесс: один `LuaRuntime` на `PluginManager`, словарь живых сессий `_sessions` по `plugin_id` внутри живого процесса-хоста (GUI/`brain.py`). Модульный `atexit` убивает дочерние процессы при выходе интерпретатора; `PluginManager.close()` (и контекстный менеджер) останавливает все сессии штатно, `uninstall`/`set_enabled(False)` останавливают живой процесс до удаления/выключения. CLI (`plugin run/start/stop/restart`) работает в рамках своего процесса и закрывает свои сессии при выходе.
- Жизненный цикл и RPC:
  - `entry chunk → on_load (1 раз на процесс, до первого события, включая ленивый автозапуск на `command`/`voice`) → N событий → on_unload (1 раз при `stop`) → shutdown/bye → выход`. Флаг `unloaded` в shim исключает двойной `on_unload`.
  - JSON-RPC сообщения с уникальными `id`: `{type='call', id, method, params}` ↔ `{type='result'|'error', id, ...}`, события `{type='event', id, name, payload}` ↔ `{type='event_result', id, ok, value|error}`, логи `{type='log', level, message}`, `{type='ready'|'fatal'|'bye'}` и `{type='shutdown'}`. События, пришедшие от хоста во время ожидания syscall, складываются в `pending_events` shim. `print` перенаправлен в `log` (`level='print'`), stdout — чистый JSON-lines.
  - `manager.start/stop/restart/reload` (`reload` = `restart`), `run(event="load")` → `start`, `run(event="unload")` → `stop` без создания нового процесса. CLI: добавлена команда `plugin restart`; `plugin run` выводит `data["value"]`.
  - Потоки чтения stdout/stderr живут всё время жизни процесса (stderr не переполняет pipe и не вешает плагин), `write_lock` для stdin и `event_lock` с таймаутом на события одного плагина; разные плагины выполняются параллельно.
- Таймауты, аварии и осиротевшие процессы:
  - Таймаут события/инициализации, ошибка `on_load`, неожиданный EOF stdout или `fatal` переводят сессию в закрытую, убивают дерево (`kill_process_tree`), удаляют shim и `runtime.json`, удаляют сессию из реестра и один раз сообщают в `PluginManager` (`status="error"`, `last_error`, запись в лог). Следующий `start`/`run` поднимает свежий процесс. `jarvis.terminate()` и явный `stop` считаются штатной остановкой (`status="stopped"`).
  - `stop` при зависшем событии ждёт `event_lock` ограниченное время, затем принудительно закрывает pipe/убивает дерево; зависший `on_unload` прерывается по бюджету таймаута, `stop` возвращает `ok=True` с пояснением принудительной остановки.
  - `runtime.json` (`pid`, `plugin_id`, `started_at`, `shim`) в `data_dir` позволяет следующему процессу-хосту найти осиротевший shim после `SIGKILL` хоста: PID проверяется через `platform_adapter.pid_is_running`, содержимое `/proc/<pid>/cmdline` (`jarvis_shim_`) и отсутствие среди собственных живых сессий, после чего вызывается `platform_adapter.kill_pid_tree`. Удаление `runtime.json` — только при совпадении PID.
- Права при каждом syscall: `JarvisHostAPI.handle_call` вызывает `context_updater` (`PluginManager._refresh_context`) перед каждым методом — `context.permissions` и `context.config` пересчитываются из актуального `_state` (`manifest.permissions & PERMISSIONS` и выданные `granted_permissions`), отзыв права действует мгновенно на уже запущенный процесс. `_save_state` защищён блокировкой и уникальным временным именем файла.
- Версия Lua: `runtime.version` для Lua трактуется как **минимальная** требуемая версия (`"5.4"`/`">=5.4"` — Lua ≥ 5.4, `"5.5"`/`">=5.5"` — Lua ≥ 5.5), сравнение идёт по кортежу `(major, minor, patch)` реального интерпретатора. Валидатор принимает `5.4`/`5.5` (и `>=`), на Lua 5.5.1 шаблон `"5.4"` работает, `LuaRuntime.check_version` возвращает понятную ошибку при слишком старом интерпретаторе.

## Границы изоляции (честно: это НЕ полноценная защитная песочница)
- Lua-модуль исполняется в **отдельном дочернем процессе** в собственной process group (POSIX `start_new_session`, Windows `CREATE_NEW_PROCESS_GROUP`) с урезанным API Lua и контролируемым JSON-RPC bridge, где каждый syscall проверяет выданные права.
- Что ограничено: POSIX `RLIMIT_AS` = 512 МБ и `RLIMIT_NOFILE` = 64 на дочерний процесс (не действует на Windows), убийство группы/дерева по таймауту, удалены `debug`, `io`, `package.loadlib`/`cpath`/`searchpath`, часть `os`, `loadfile`/`dofile`, `load` только для текста (`mode='t'`, без байткода), `package.path` ограничен каталогом плагина; файловые пути bridge ограничены корнем плагина и его `data_dir`, URL — публичными HTTP(S) без приватных IP.
- Чего НЕТ (не заявлять как защиту от злонамеренного нативного/системного кода):
  - нет изоляции уровня ядра: ни seccomp, ни AppArmor/SELinux, ни изолированного mount namespace / chroot для ФС, ни отдельного пользователя ОС — процесс запускается с правами пользователя, запустившего JARVIS;
  - Lua-процесс технически является процессом ОС под UID пользователя: ограничения shim (`io=nil` и т.п.) удерживают Lua-код, но не являются security boundary от эксплойта в самом интерпретаторе Lua или от кода, получившего доступ к памяти процесса;
  - таймаут события проверяется циклом хоста между сообщениями протокола, а не прерывает Lua-инструкцию изнутри: зависший `while true do end` без syscall будет замечен по таймауту ожидания ответа и процесс будет убит, но **долгий синхронный syscall на стороне хоста** (`job.run` до 300 с, `network.get` до ~20 с, `runtime.sleep` до 5 с) завершается по своему собственному внутреннему таймауту;
  - постоянный процесс существует только внутри живого процесса-хоста JARVIS (GUI/`brain.py` или текущего CLI-процесса); отдельный daemon/systemd-сервис не создаётся.

## Известные проблемы, которые нужно закрыть на следующих этапах
- **Этап C (GUI)**: `install/start/stop/run` в `jarvis_ui.py` синхронны в GUI-потоке (нарушение `CONTRIBUTING.md`); нужны потоки/сигналы Qt, предпросмотр пакета/прав/зависимостей и подтверждение разрешений до установки, выбор отдельных прав, restart, импорт `.jarvis`, синхронизация `Desktop.qml`, `Main.qml`, `Mobile.qml`; проверка QML (на машине нет `PySide6`).
- **Этап D (runtime и зависимости)**: `runtime install/uninstall` пока только подсказки (без автоустановки пакетов без подтверждения); `search/update` ограничены; `brain._try_plugin_voice` вызывает подряд все включённые плагины (нужна адресация по командам/триггерам); нет проверки SHA256 релизных ассетов; сквозная установка GitHub-зависимостей с подтверждением не проверена сетевым тестом.
- **Этап E (примеры, тесты, документация, сборка)**: расширить `tests/` (dependencies, archive bombs/ZIP-slip), добавить 5 примеров в `plugins/examples/`, документацию `docs/plugins/`, включить `jarvis_plugins` и `pyyaml` в `scripts/build_appimage.sh` и Windows-сборку/спеки, удалить пустые заготовки `jarvis_plugins/runtimes/` и `jarvis_plugins/cli_commands/` или наполнить их.

## Порядок работы (строго по одному этапу, с проверкой и коммитом)

### Этап 1. `.jarvis` формат и CLI
- Файлы: `jarvis_plugins/manifest.py`, `package.py`, `storage.py`, `cli.py`, `jarvis`, `__main__.py`, `platform_adapter.py` (пути/ОС), `requirements*.txt`/`desktop-build-requirements.txt` (PyYAML при необходимости).
- Сделать: исправить `import subprocess` и ошибки шаблона; привести коды выхода и `--json`; проверить `init/build/validate/run/install/uninstall/list/info`; переименовать ветку в `feature/plugin-system-sdk`.
- Проверка: точечные unittest в `tests/test_plugin_manifest_package.py` + `tests/test_plugin_cli.py` (временный `JARVIS_PLUGIN_HOME`), коммит.

### Этап 2. Lua runtime и syscall bridge
- Файлы: `jarvis_plugins/runtime_base.py`, `runtime_lua.py`, `host_api.py`, `runtime_process.py`, `platform_adapter.py`.
- Сделать: убрать `debug` и ограничить `package`/`require` каталогом плагина; исправить таймауты без блокирующего `readline` (selectors/reader-thread + очередь), graceful stop и kill process group; честная проверка версии Lua; реальные syscall для `file/show/ui/voice/command/job/terminate/shutdown/event/storage/network` по матрице прав; документирование контракта Python/Node/Ruby/WASM адаптеров без ложных обещаний изоляции.
- Проверка: `tests/test_plugin_runtime_lua.py`, `tests/test_plugin_permissions.py` (реальный `lua`, запреты без прав, traversal/symlink, SSRF localhost, таймаут), коммит.

### Этап 3. Установка, удаление и управление модулями
- Файлы: `jarvis_plugins/manager.py`, `dependencies.py`, `platform_adapter.py`, интеграция команд в `brain.py`/`command_manager.py` (минимально, без дублирования YAML-команд).
- Сделать: атомарная установка/обновление с откатом при ошибке распаковки, хранение хэша и источника, включённые плагины при старте, отдельные права (`granted_permissions`), выполнение команд плагина в `brain.py` без запуска всех плагинов на каждую фразу подряд, защита Android.
- Проверка: `tests/test_plugin_manager.py` (install/uninstall/update/enable/disable/permissions/logs/state), коммит.

### Этап 4. GUI менеджер модулей
- Файлы: `jarvis_ui.py`, `ui/qml/Desktop.qml`, `ui/qml/Main.qml`, `ui/qml/Mobile.qml`, `platform_adapter.py` (выбор файла/открытие папки, если нужно).
- Сделать: вынести install/start/stop/run в поток (сигналы Qt, без блокировки GUI); предпросмотр `.jarvis` до установки (манифест, права, runtime, зависимости, источник, кнопка подтверждения); чекбоксы выдачи прав; restart, детали, журнал, ошибки; адаптация `Mobile.qml` (без shell на Android).
- Проверка: синтаксис Python, QML lint/загрузка через доступный инструмент (если PySide6 недоступен — явно указать в PR), unit-тест backend-логики без GUI где возможно, коммит.

### Этап 5. Каталог интерпретаторов
- Файлы: `jarvis_plugins/runtime_registry.py`, `runtime_process.py`, `platform_adapter.py`, `jarvis_plugins/cli.py` (`runtime *`), вкладка интерпретаторов в `jarvis_ui.py` + QML.
- Сделать: `runtime list/detect/info` с версиями и путями через `platform_adapter.py`; управляемые варианты установки (без авто-вызова пакетного менеджера без подтверждения; на Android — только информация); диагностика отсутствующего runtime в карточке модуля.
- Проверка: `tests/test_plugin_runtimes.py` + `jarvis runtime detect/info`, коммит.

### Этап 6. Зависимости, безопасность, примеры, тесты, документация и PR
- Файлы: `jarvis_plugins/dependencies.py`, `package.py`, `manifest.py`, `manager.py`, `plugins/examples/*` (5 примеров: hello-world Lua, voice, custom UI, command, file syscall), `tests/test_plugin_dependencies.py`, `tests/test_plugin_security.py`, `docs/plugins/*.md` (Architecture, Manifest, CLI, Runtime, Syscall, Permissions, Dependencies, Developer Guide, Examples), `scripts/build_appimage.sh`, Windows workflow/скрипт сборки (добавить `jarvis_plugins` и PyYAML), `AGENTS.md` не трогать, `backups/` не трогать.
- Проверка: архивные атаки (Zip Slip, symlink, дубликаты, bomb/размер), версии/конфликты/циклы, локальная установка с подтверждением зависимостей, прогон всех `tests/test_plugin_*.py`, `python -m py_compile` изменённых модулей, проверка diff на секреты/временные файлы.
- Git: логические коммиты (`feat:`/`fix:`/`improve:` + `Co-authored-by: opencode-agent[bot] <219766164+opencode-agent[bot]@users.noreply.github.com>` после пустой строки), push ветки в форк/репозиторий по доступному remote, PR в `ARTEM-INDUSTRIES/JARVIS` с заголовком `feat(plugins): ...` и разделами `## 1. What was added?`, `## 2. Why is it needed?`, `## 3. How was it tested?` (только реально выполненные проверки + ограничения).

## Ограничения расхода на следующие этапы
- Читать только конкретные функции перед правкой (`grep`/`read` с offset/limit), не перечитывать QML/ядро целиком.
- Не менять уже работающие `manifest.py`/`package.py` без конкретной ошибки или теста.
- После каждого этапа обновлять чекбокс/статус в этом файле и делать отдельный коммит.
