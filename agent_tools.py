"""Jarvis cross-platform agent tools: files, native commands, web and packages."""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse

import requests

import integrations as integration_client
from platform_adapter import PLATFORM, PlatformAdapter, UnsupportedPlatformError

log = logging.getLogger("buddy.agent")
_LOCK = threading.RLock()
_PENDING: dict[str, dict] = {}
WORKSPACE = Path.home() / "JarvisWorkspace"


def project_root() -> Path:
    configured = os.environ.get("JARVIS_PROJECT_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    conventional = Path.home() / "desktop-ai-buddy"
    if conventional.exists():
        return conventional.resolve()
    # In a source checkout this is the project directory. In a frozen build,
    # keep writable user files in the workspace instead of a read-only bundle.
    module_dir = Path(__file__).resolve().parent
    if not getattr(__import__("sys"), "frozen", False):
        return module_dir
    return WORKSPACE.resolve()


def roots():
    candidates = [WORKSPACE.resolve(), project_root()]
    result = []
    for item in candidates:
        if item not in result:
            result.append(item)
    return result


def resolve_path(raw):
    raw = str(raw or ".").strip()
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = WORKSPACE / p
    p = p.resolve()
    for root in roots():
        if p == root or p.is_relative_to(root):
            return root, p
    raise PermissionError(
        "Файловый доступ разрешён только внутри JarvisWorkspace и каталога проекта Jarvis."
    )


def schema(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    schema("platform_info", "Определить ОС и список реально доступных возможностей Jarvis. Вызывай при вопросах о системных действиях.", {}, []),
    schema("read_file", "Прочитать файл в JarvisWorkspace или каталоге проекта Jarvis.", {"path": {"type": "string"}}, ["path"]),
    schema("write_file", "Создать или полностью записать файл. Обязательно используй эту функцию для создания файлов.", {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    schema("edit_file", "Заменить точный фрагмент существующего файла.", {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}, "replace_all": {"type": "boolean"}}, ["path", "old_text", "new_text"]),
    schema("append_file", "Добавить текст в конец существующего файла.", {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    schema("list_files", "Показать файлы и папки. Используй вместо OS-specific dir/ls.", {"path": {"type": "string"}}, []),
    schema("search_files", "Искать имя файла или текст внутри файлов.", {"query": {"type": "string"}, "path": {"type": "string"}}, ["query"]),
    schema("bash", "Выполнить команду в нативной оболочке этой ОС: PowerShell на Windows или Bash на Linux. На Android системная оболочка недоступна. Для просмотра файлов предпочитай list_files.", {"command": {"type": "string"}}, ["command"]),
    schema("web_search", "Искать сайты и информацию в интернете.", {"query": {"type": "string"}}, ["query"]),
    schema("youtube_search", "Искать видео на YouTube и возвращать названия, каналы, длительность и ссылки.", {"query": {"type": "string"}}, ["query"]),
    schema("web_open", "Открыть публичную веб-страницу и извлечь её текст.", {"url": {"type": "string"}}, ["url"]),
    schema("open_website", "Открыть разрешённый сайт в новой вкладке браузера. Поддерживаются YouTube, YouTube Music, Google, Gmail, Spotify, Яндекс Музыка и VK. Не используй для веб-поиска или произвольных URL.", {"site": {"type": "string"}}, ["site"]),
    schema("service_control", "Посмотреть состояние или управлять службами текущей ОС. Linux: пользовательские systemd services. Windows: Windows Services. На Android недоступно.", {"action": {"type": "string", "enum": ["status", "is-active", "start", "stop", "restart", "enable", "disable"]}, "service": {"type": "string"}}, ["action", "service"]),
    schema("package_manager", "Искать, устанавливать или удалять пакеты через нативный менеджер ОС: pacman/apt/dnf/zypper на Linux, winget на Windows. На Android недоступно.", {"action": {"type": "string", "enum": ["query", "install", "remove"]}, "packages": {"type": "array", "items": {"type": "string"}}}, ["action", "packages"]),
    schema("integrations_status", "Показать настроенные интеграции без раскрытия секретов.", {}, []),
    schema("github_repositories", "Получить репозитории подключённого GitHub-аккаунта. Укажи account из integrations.yaml.", {"account": {"type": "string"}}, ["account"]),
    schema("github_issues", "Найти issues в репозитории GitHub.", {"account": {"type": "string"}, "repository": {"type": "string"}, "query": {"type": "string"}}, ["account", "repository"]),
    schema("trello_boards", "Получить доски подключённого Trello-аккаунта.", {"account": {"type": "string"}}, ["account"]),
    schema("trello_lists", "Получить списки выбранной доски Trello.", {"account": {"type": "string"}, "board_id": {"type": "string"}}, ["account", "board_id"]),
    schema("trello_create_card", "Создать карточку Trello. Перед созданием обязательно запроси явное подтверждение пользователя.", {"account": {"type": "string"}, "list_id": {"type": "string"}, "name": {"type": "string"}, "description": {"type": "string"}}, ["account", "list_id", "name"]),
    schema("email_search", "Найти письма через IMAP SSL. Host и username берутся из аргументов, пароль — из системного хранилища.", {"account": {"type": "string"}, "host": {"type": "string"}, "username": {"type": "string"}, "mailbox": {"type": "string"}, "criteria": {"type": "string"}, "limit": {"type": "integer"}}, ["account", "host", "username"]),

    schema("gmail_search", "Найти письма через Gmail API с OAuth refresh token.", {"account": {"type": "string"}, "query": {"type": "string"}, "limit": {"type": "integer"}}, ["account"]),
    schema("gmail_send", "Отправить письмо через Gmail API. Всегда запроси явное подтверждение перед отправкой.", {"account": {"type": "string"}, "recipient": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["account", "recipient", "subject", "body"]),
    schema("email_send", "Отправить письмо через SMTP SSL. Всегда запроси явное подтверждение перед отправкой.", {"account": {"type": "string"}, "host": {"type": "string"}, "port": {"type": "integer"}, "username": {"type": "string"}, "recipient": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["account", "host", "port", "username", "recipient", "subject", "body"]),
]


WEBSITE_SHORTCUTS = {
    "youtube": ("YouTube", "https://www.youtube.com/"),
    "ютуб": ("YouTube", "https://www.youtube.com/"),
    "ютьюб": ("YouTube", "https://www.youtube.com/"),
    "youtube music": ("YouTube Music", "https://music.youtube.com/"),
    "ютуб музыка": ("YouTube Music", "https://music.youtube.com/"),
    "музыка": ("YouTube Music", "https://music.youtube.com/"),
    "google": ("Google", "https://www.google.com/"),
    "гугл": ("Google", "https://www.google.com/"),
    "gmail": ("Gmail", "https://mail.google.com/"),
    "почта": ("Gmail", "https://mail.google.com/"),
    "spotify": ("Spotify", "https://open.spotify.com/"),
    "спотифай": ("Spotify", "https://open.spotify.com/"),
    "яндекс музыка": ("Яндекс Музыка", "https://music.yandex.ru/"),
    "yandex music": ("Яндекс Музыка", "https://music.yandex.ru/"),
    "вк": ("VK", "https://vk.com/"),
    "vk": ("VK", "https://vk.com/"),
}


def resolve_website_shortcut(site):
    """Resolve spoken site names to a fixed, trusted URL; arbitrary URLs are rejected."""
    key = re.sub(r"\s+", " ", str(site or "").strip().casefold())
    if key not in WEBSITE_SHORTCUTS:
        available = ", ".join(sorted({item[0] for item in WEBSITE_SHORTCUTS.values()}))
        raise ValueError(f"Сайт «{site}» не входит в список быстрых команд. Доступно: {available}.")
    return WEBSITE_SHORTCUTS[key]


def open_website(args, workspace):
    if PLATFORM.system == "android":
        return "Открытие вкладок браузера из JARVIS пока поддерживается только на Linux и Windows."
    site_name, url = resolve_website_shortcut(args.get("site"))
    if not PLATFORM.open_browser_tab(url):
        return "Не удалось открыть браузер. Проверь, что в системе установлен браузер по умолчанию."
    return f"Открываю {site_name} в новой вкладке браузера."


def platform_info(args=None, workspace=None):
    return json.dumps(PLATFORM.capabilities(), ensure_ascii=False, indent=2)


def read_file(args, workspace):
    _, path = resolve_path(args.get("path"))
    if not path.is_file():
        return f"ФАЙЛ НЕ НАЙДЕН: {path}"
    if path.stat().st_size > 1_000_000:
        return "Файл слишком большой для чтения одним запросом."
    return path.read_text(encoding="utf-8", errors="replace")[:24000] or "[Файл пуст]"


def write_file(args, workspace):
    _, path = resolve_path(args.get("path"))
    content = str(args.get("content", ""))
    if len(content.encode("utf-8")) > 1_000_000:
        return "ОШИБКА: размер файла превышает 1 МБ."
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if not path.is_file() or path.read_text(encoding="utf-8") != content:
        return "ОШИБКА: проверка записи не пройдена."
    return f"[OK_WRITE] Файл записан и проверен: {path}; размер {path.stat().st_size} байт."


def edit_file(args, workspace):
    _, path = resolve_path(args.get("path"))
    if not path.is_file():
        return f"ФАЙЛ НЕ НАЙДЕН: {path}"
    old, new = str(args.get("old_text", "")), str(args.get("new_text", ""))
    if not old:
        return "ОШИБКА: исходный текст для замены пуст."
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count == 0:
        return "ОШИБКА: исходный фрагмент не найден. Файл не изменён."
    if count > 1 and not args.get("replace_all", False):
        return f"Найдено {count} совпадения. Уточни фрагмент или явно попроси заменить все."
    updated = text.replace(old, new) if args.get("replace_all", False) else text.replace(old, new, 1)
    path.write_text(updated, encoding="utf-8")
    if path.read_text(encoding="utf-8") != updated:
        return "ОШИБКА: проверка изменения не пройдена."
    return f"[OK_WRITE] Файл изменён и проверен: {path}."


def append_file(args, workspace):
    _, path = resolve_path(args.get("path"))
    content = str(args.get("content", ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(content)
    if not path.read_text(encoding="utf-8").endswith(content):
        return "ОШИБКА: проверка добавления не пройдена."
    return f"[OK_WRITE] Текст добавлен и проверен: {path}."


def list_files(args, workspace):
    _, folder = resolve_path(args.get("path") or ".")
    if not folder.is_dir():
        return f"ПАПКА НЕ НАЙДЕНА: {folder}"
    rows = []
    for item in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
        rows.append(item.name + ("/" if item.is_dir() else ""))
    return "\n".join(rows)[:12000] or "Папка пуста."


def search_files(args, workspace):
    query = str(args.get("query", "")).strip()
    if not query:
        return "Не задан поисковый запрос."
    _, folder = resolve_path(args.get("path") or ".")
    if not folder.is_dir():
        return f"ПАПКА НЕ НАЙДЕНА: {folder}"
    found, scanned = [], 0
    skipped = {".git", ".venv", "__pycache__", "node_modules", ".cache", "dist", "build"}
    for item in folder.rglob("*"):
        if not item.is_file() or any(part in skipped for part in item.parts):
            continue
        scanned += 1
        if scanned > 4000:
            break
        if query.casefold() in item.name.casefold():
            found.append(f"ИМЯ: {item}")
        try:
            if item.stat().st_size > 256_000:
                continue
            lines = item.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(lines, 1):
            if query.casefold() in line.casefold():
                found.append(f"{item}:{number}: {line[:240]}")
                if len(found) >= 60:
                    break
        if len(found) >= 60:
            break
    return "\n".join(found)[:14000] or "Совпадений не найдено."


def safe_public_url(url):
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Разрешены только публичные HTTP/HTTPS сайты.")
    host = parsed.hostname
    if host in ("localhost",) or host.endswith(".local"):
        raise ValueError("Локальные адреса запрещены.")
    try:
        addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for item in addresses:
            if not ipaddress.ip_address(item[4][0]).is_global:
                raise ValueError("Частные и локальные IP-адреса запрещены.")
    except socket.gaierror as exc:
        raise ValueError(f"Не удалось определить адрес сайта: {exc}") from exc
    return parsed.geturl()


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.title = [], []
        self.in_title = False
        self.skip_depth = 0
        self.skip_tags = {"script", "style", "noscript", "svg", "nav", "footer"}

    def handle_starttag(self, tag, attrs):
        if tag in self.skip_tags:
            self.skip_depth += 1
        if tag == "title":
            self.in_title = True
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.skip_tags and self.skip_depth:
            self.skip_depth -= 1
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        if not self.skip_depth:
            self.parts.append(data)


def _ddgs_class():
    try:
        from ddgs import DDGS
    except ImportError as exc:
        raise RuntimeError("Пакет ddgs не установлен. Установи его в окружение Jarvis: python -m pip install -U ddgs") from exc
    return DDGS


def _format_text_results(results):
    rows = []
    for index, item in enumerate(results or [], 1):
        title = item.get("title") or "Без заголовка"
        url = item.get("href") or item.get("url") or ""
        snippet = item.get("body") or item.get("description") or ""
        rows.append(f"{index}. {title}\n{snippet}\nСсылка: {url}")
    return "\n\n".join(rows)


def _ddgs_text_fallback(query, max_results=7):
    DDGS = _ddgs_class()
    failures = []
    for provider in ("duckduckgo", "brave", "mojeek", "startpage", "wikipedia"):
        try:
            with DDGS(timeout=5) as client:
                results = client.text(query, region="ru-ru", safesearch="moderate", max_results=max_results, backend=provider)
            if results:
                log.info("Web search succeeded via DDGS backend=%s", provider)
                return results, provider, failures
            failures.append(f"{provider}: нет результатов")
        except Exception as exc:
            failures.append(f"{provider}: {type(exc).__name__}: {exc}")
            log.warning("DDGS backend %s failed: %s", provider, exc)
    return [], None, failures


def web_search(args, workspace):
    query = str(args.get("query", "")).strip()
    if not query:
        return "Не задан поисковый запрос."
    try:
        results, provider, failures = _ddgs_text_fallback(query, max_results=7)
        formatted = _format_text_results(results)
        if formatted:
            return f"Результаты веб-поиска по запросу: {query}\nПоисковик: {provider}\n\n{formatted}"
        detail = " | ".join(failures[-4:])
        return "Не удалось получить результаты ни от одного доступного поисковика. " + (f"Диагностика: {detail}" if detail else "")
    except Exception as exc:
        log.exception("Web search failed")
        return f"ОШИБКА WEB_SEARCH: {type(exc).__name__}: {exc}"


def youtube_search(args, workspace):
    query = str(args.get("query", "")).strip()
    if not query:
        return "Не задан запрос для поиска видео."
    failures, rows = [], []
    try:
        DDGS = _ddgs_class()
        try:
            with DDGS(timeout=7) as client:
                results = client.videos(query, region="ru-ru", safesearch="moderate", max_results=8, backend="duckduckgo")
        except Exception as exc:
            failures.append(f"video search: {type(exc).__name__}: {exc}")
            results = []
        for index, item in enumerate(results or [], 1):
            url = item.get("content") or item.get("url") or item.get("href") or ""
            rows.append(
                f"{index}. {item.get('title') or 'Видео без названия'}\n"
                f"Канал: {item.get('uploader') or item.get('publisher') or 'Канал не указан'}\n"
                + (f"Длительность: {item.get('duration')}\n" if item.get("duration") else "")
                + (f"Описание: {(item.get('description') or item.get('body') or '')[:500]}\n" if item.get("description") or item.get("body") else "")
                + f"Ссылка: {url}"
            )
        if not rows:
            fallback, provider, text_failures = _ddgs_text_fallback(f"site:youtube.com/watch {query}", max_results=10)
            failures.extend(text_failures)
            for item in fallback or []:
                url = item.get("href") or item.get("url") or ""
                if "youtube.com/watch" in url or "youtu.be/" in url:
                    rows.append(f"{len(rows)+1}. {item.get('title') or 'Видео без названия'}\n{item.get('body') or ''}\nСсылка: {url}")
        if rows:
            return f"Найденные видео по запросу: {query}\n\n" + "\n\n".join(rows)
        url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
        detail = " | ".join(failures[-3:])
        return f"Не удалось получить карточки отдельных видео. Прямая страница результатов YouTube: {url}. " + (f"Диагностика: {detail}" if detail else "")
    except Exception as exc:
        log.exception("YouTube search failed")
        return f"ОШИБКА YOUTUBE_SEARCH: {type(exc).__name__}: {exc}"


def web_open(args, workspace):
    url = str(args.get("url", "")).strip()
    try:
        for _ in range(5):
            url = safe_public_url(url)
            response = requests.get(url, timeout=(8, 20), allow_redirects=False,
                                    headers={"User-Agent": "Mozilla/5.0 JarvisLocalAgent/1.0"})
            if response.is_redirect:
                location = response.headers.get("Location")
                if not location:
                    return "Сайт вернул некорректное перенаправление."
                url = urljoin(url, location)
                continue
            response.raise_for_status()
            if len(response.content) > 3_000_000:
                return "Страница слишком большая."
            if "html" not in response.headers.get("Content-Type", "").lower():
                return f"Страница не HTML. Content-Type: {response.headers.get('Content-Type')}"
            parser = TextExtractor()
            parser.feed(response.text)
            title = " ".join(parser.title).strip()
            text = re.sub(r"[ \t]+\n", "\n", " ".join(parser.parts))
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            return f"Заголовок: {title}\nURL: {response.url}\n\n{text[:16000]}"
        return "Слишком много перенаправлений."
    except Exception as exc:
        log.exception("Web open failed")
        return f"Не удалось открыть страницу: {exc}"


def _contains_elevation(command: str) -> bool:
    patterns = [r"(^|\s)sudo(\s|$)", r"(^|\s)su(\s|$)", r"(^|\s)doas(\s|$)",
                r"(^|\s)pkexec(\s|$)", r"\brunas\b", r"start-process[^\n]*-verb\s+runas"]
    return any(re.search(pattern, command, re.IGNORECASE) for pattern in patterns)


def run_native_command(command, workspace):
    if _contains_elevation(command):
        return "Запуск с повышением прав заблокирован. Jarvis не выполняет sudo, su, runas или обход UAC."
    if not PLATFORM.supports_shell:
        return "На Android произвольное выполнение системных команд отключено. Подключись к Jarvis Core на компьютере для системных задач."
    native = PLATFORM.normalize_command(command)
    argv = PLATFORM.shell_argv(native)
    result = subprocess.run(argv, cwd=str(workspace), capture_output=True, text=True,
                            timeout=180, errors="replace", check=False)
    output = (result.stdout + result.stderr).strip()
    return f"Код завершения: {result.returncode}\n{output[:18000] or '[Нет вывода]'}"


def _run_safe_command(command, workspace):
    if not PLATFORM.supports_shell:
        return "Системная оболочка на этой платформе недоступна."
    try:
        return run_native_command(command, workspace)
    except subprocess.TimeoutExpired:
        return "Команда остановлена: превышено время ожидания (180 секунд)."


def service_action(args):
    if not PLATFORM.supports_service_control:
        return "Управление системными службами недоступно на Android."
    action = str(args.get("action", ""))
    service = str(args.get("service", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@:-]+", service):
        return "Недопустимое имя службы."
    if service.removesuffix(".service").lower() == "jarvis" and action in {"stop", "restart"}:
        return "Нельзя останавливать или перезапускать самого Jarvis голосовой командой: он оборвёт собственный ответ."
    if PLATFORM.system == "linux":
        cmd = ["systemctl", "--user", action, service]
    elif PLATFORM.system == "windows":
        quoted = service.replace("'", "''")
        if action in {"status", "is-active"}:
            ps = f"Get-Service -Name '{quoted}' | Format-List Name,DisplayName,Status,StartType"
        elif action == "start":
            ps = f"Start-Service -Name '{quoted}' -ErrorAction Stop"
        elif action == "stop":
            ps = f"Stop-Service -Name '{quoted}' -ErrorAction Stop"
        elif action == "restart":
            ps = f"Restart-Service -Name '{quoted}' -ErrorAction Stop"
        elif action == "enable":
            ps = f"Set-Service -Name '{quoted}' -StartupType Automatic -ErrorAction Stop"
        elif action == "disable":
            ps = f"Set-Service -Name '{quoted}' -StartupType Disabled -ErrorAction Stop"
        else:
            return "Неизвестное действие Windows Services."
        result = subprocess.run(PLATFORM.shell_argv(ps), capture_output=True, text=True, timeout=60, errors="replace")
        output = (result.stdout + result.stderr).strip()
        return f"Windows Services exit={result.returncode}\n{output or '[Нет вывода]'}"
    else:
        return "Эта платформа не поддерживает управление службами Jarvis."
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, errors="replace")
    output = (result.stdout + result.stderr).strip()
    return f"systemctl exit={result.returncode}\n{output or '[Нет вывода]'}"


def _linux_package_query(manager, packages):
    if manager == "pacman":
        cmd = ["pacman", "-Q", *packages]
    elif manager == "apt-get":
        cmd = ["dpkg-query", "-W", "-f=${binary:Package} ${Version}\\n", *packages]
    elif manager == "dnf":
        cmd = ["rpm", "-q", *packages]
    elif manager == "zypper":
        cmd = ["rpm", "-q", *packages]
    else:
        return "Неизвестный менеджер пакетов Linux."
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60, errors="replace")
    return (result.stdout + result.stderr).strip() or "Пакеты не найдены."


def package_action(args):
    action = str(args.get("action", ""))
    packages = args.get("packages") or []
    if not packages:
        return "Укажи название хотя бы одного пакета."
    if any(not re.fullmatch(r"[A-Za-z0-9@._+-]+", str(item)) for item in packages):
        return "Недопустимое имя пакета."
    manager = PLATFORM.package_manager
    if not manager:
        return "Нативный менеджер пакетов не обнаружен или установка пакетов недоступна на этой платформе."

    if PLATFORM.system == "windows":
        if action == "query":
            cmd = [manager, "list", "--id", *packages]
        elif action == "install":
            cmd = [manager, "install", "--id", packages[0], "--exact", "--accept-package-agreements", "--accept-source-agreements"]
        elif action == "remove":
            cmd = [manager, "uninstall", "--id", packages[0], "--exact", "--accept-source-agreements"]
        else:
            return "Неизвестное действие package_manager."
    elif PLATFORM.system == "linux":
        if action == "query":
            return _linux_package_query(manager, packages)
        if manager == "pacman":
            prefix = ["pkexec", "pacman"]
            op = "-S" if action == "install" else "-R"
            cmd = prefix + [op, "--noconfirm"] + (["--needed"] if action == "install" else []) + packages
        elif manager == "apt-get":
            prefix = ["pkexec", "apt-get"]
            op = "install" if action == "install" else "remove"
            cmd = prefix + [op, "-y", *packages]
        elif manager == "dnf":
            op = "install" if action == "install" else "remove"
            cmd = ["pkexec", "dnf", op, "-y", *packages]
        elif manager == "zypper":
            op = "install" if action == "install" else "remove"
            cmd = ["pkexec", "zypper", "--non-interactive", op, *packages]
        else:
            return "Неизвестный менеджер пакетов Linux."
    else:
        return "Менеджер пакетов недоступен на Android. Используй системный магазин приложений."

    if PLATFORM.system == "linux" and not shutil.which("pkexec"):
        return "pkexec не найден. Установка/удаление через графическое подтверждение прав недоступна."
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=900, errors="replace")
    output = (result.stdout + result.stderr).strip()
    return f"{manager} exit={result.returncode}\n{output[:16000] or '[Нет вывода]'}"


def queue_approval(key, kind, args, description):
    with _LOCK:
        _PENDING[key] = {"kind": kind, "args": args}
    return (
        "[APPROVAL_REQUIRED] Нужно подтверждение пользователя: " + description
        + ". Назови точное действие и дождись ответа «да, подтверждаю». Пока ничего не выполнено."
    )


def execute(name, args, workspace):
    workspace = Path(workspace).expanduser().resolve()
    key = str(workspace)
    args = args if isinstance(args, dict) else {}
    try:
        if name == "integrations_status":
            return json.dumps(integration_client.status(), ensure_ascii=False, indent=2)
        if name == "github_repositories":
            return json.dumps(integration_client.github_repositories(str(args.get("account", ""))), ensure_ascii=False, indent=2)
        if name == "github_issues":
            return json.dumps(integration_client.github_issues(str(args.get("account", "")), str(args.get("repository", "")), str(args.get("query", "is:open"))), ensure_ascii=False, indent=2)
        if name == "trello_boards":
            return json.dumps(integration_client.trello_boards(str(args.get("account", ""))), ensure_ascii=False, indent=2)
        if name == "trello_lists":
            return json.dumps(integration_client.trello_lists(str(args.get("account", "")), str(args.get("board_id", ""))), ensure_ascii=False, indent=2)
        if name == "trello_create_card":
            return queue_approval(key, "integration_action", {"action": name, **args}, f"создать карточку Trello «{args.get('name', '')}»")
        if name == "gmail_search":
            return json.dumps(integration_client.gmail_search(str(args.get("account", "")), str(args.get("query", "is:unread")), int(args.get("limit", 20))), ensure_ascii=False, indent=2)
        if name == "gmail_send":
            return queue_approval(key, "integration_action", {"action": name, **args}, f"отправить письмо Gmail на {args.get('recipient', '')} с темой «{args.get('subject', '')}»")
        if name == "email_search":
            return json.dumps(integration_client.email_search(str(args.get("account", "")), str(args.get("host", "")), str(args.get("username", "")), str(args.get("mailbox", "INBOX")), str(args.get("criteria", "UNSEEN")), int(args.get("limit", 20))), ensure_ascii=False, indent=2)
        if name == "email_send":
            return queue_approval(key, "integration_action", {"action": name, **args}, f"отправить письмо на {args.get('recipient', '')} с темой «{args.get('subject', '')}»")
        if name == "platform_info":
            return platform_info(args, workspace)
        if name == "read_file":
            return read_file(args, workspace)
        if name == "write_file":
            return write_file(args, workspace)
        if name == "edit_file":
            return edit_file(args, workspace)
        if name == "append_file":
            return append_file(args, workspace)
        if name in {"list_files", "list_directory"}:
            return list_files(args, workspace)
        if name == "search_files":
            return search_files(args, workspace)
        if name == "web_search":
            return web_search(args, workspace)
        if name == "youtube_search":
            return youtube_search(args, workspace)
        if name == "web_open":
            return web_open(args, workspace)
        if name == "open_website":
            return open_website(args, workspace)
        if name in {"bash", "run_command"}:
            command = str(args.get("command", "")).strip()
            if not command:
                return "Пустая команда."
            if not PLATFORM.supports_shell:
                return "На Android нет доступа к произвольной системной оболочке. Подключись к Jarvis Core на компьютере."
            if _contains_elevation(command):
                return "Запуск с повышением прав заблокирован. Jarvis не выполняет sudo, su, runas или обход UAC."
            if PLATFORM.is_safe_readonly_command(command):
                return _run_safe_command(command, workspace)
            return queue_approval(key, "command", {"command": command}, f"команду нативной оболочки: {PLATFORM.normalize_command(command)}")
        if name == "service_control":
            if not PLATFORM.supports_service_control:
                return "На Android управление системными службами недоступно."
            action = args.get("action")
            if action not in {"status", "is-active", "start", "stop", "restart", "enable", "disable"}:
                return "Неизвестное действие управления службами."
            if action in {"status", "is-active"}:
                return service_action(args)
            return queue_approval(key, "service_control", args, f"управление службой {args.get('service')}: {action}")
        if name == "package_manager":
            if PLATFORM.system == "android":
                return "На Android установка системных пакетов из агента отключена. Используй Google Play или установку APK через системный интерфейс."
            action = args.get("action")
            if action not in {"query", "install", "remove"}:
                return "Неизвестное действие package_manager."
            if action == "query":
                return package_action(args)
            packages = args.get("packages") or []
            return queue_approval(key, "package_manager", args, f"{'установить' if action == 'install' else 'удалить'} пакеты {', '.join(packages)} через {PLATFORM.package_manager or 'менеджер ОС'}")
        return f"Неизвестный инструмент: {name}"
    except Exception as exc:
        log.exception("Tool failed: %s", name)
        return f"ОШИБКА инструмента {name}: {type(exc).__name__}: {exc}"


YES_RE = re.compile(r"^\s*(да|ага|подтверждаю|разрешаю|выполняй|делай|давай|согласен|согласна)[.!,\s]*(подтверждаю|выполняй|разрешаю)?[.!,\s]*$", re.IGNORECASE)
NO_RE = re.compile(r"^\s*(нет|отмена|отмени|не выполнять|не надо)\s*[.!]*$", re.IGNORECASE)


def _explicit_website_request(text):
    """Recognize direct spoken shortcuts without relying on an LLM tool decision."""
    command = re.sub(r"^\\s*(?:эй\\s+)?(?:джарвис|jarvis)[,!: ]*", "", str(text or "").strip(), flags=re.IGNORECASE)
    match = re.fullmatch(r"(?:открой|запусти|перейди на)\\s+(?:(?:сайт|вкладку|страницу)\\s+)?(.+?)\\s*[.!?]*", command, flags=re.IGNORECASE)
    if not match:
        return None
    site = re.sub(r"\\s+", " ", match.group(1).strip().casefold())
    return site if site in WEBSITE_SHORTCUTS else None


def _explicit_search_request(text):
    text = str(text or "").strip()
    if not text:
        return None
    has_search = bool(re.search(r"\b(найди|найти|поищи|ищи|отыщи|поиск|найди-ка|посмотри)\b", text, re.IGNORECASE))
    has_video = bool(re.search(r"(youtube|ютуб|видео|ролик|клип)", text, re.IGNORECASE))
    has_web = bool(re.search(r"(в интернете|в интернетe|в сети|на сайте|сайт|веб-поиск|web\s*search)", text, re.IGNORECASE))
    if not has_search or not (has_video or has_web):
        return None
    query = re.sub(r"^\s*(эй\s+)?(джарвис[,! ]*)?(найди-ка|найди|найти|поищи|ищи|отыщи|посмотри|поиск)\s*", "", text, flags=re.IGNORECASE)
    query = re.sub(r"\b(в интернете|в интернетe|в сети|на youtube|в youtube|на ютубе|в ютубе)\b", " ", query, flags=re.IGNORECASE)
    query = re.sub(r"\s+", " ", query).strip(" ,.!?") or text
    return ("video" if has_video else "web", query)


def _add_platform_context(history):
    context = PLATFORM.system_instructions()
    for message in history:
        if message.get("role") == "system":
            message["content"] = str(message.get("content", "")) + "\n\n" + context
            return
    history.insert(0, {"role": "system", "content": context})


def agent_chat(messages, llm, workspace):
    history = [dict(message) for message in messages]
    workspace = Path(workspace).expanduser().resolve()
    key = str(workspace)
    latest = next((str(m.get("content", "")).strip() for m in reversed(history) if m.get("role") == "user"), "")

    # Resolve a pending, explicitly approved operation before asking the LLM to narrate it.
    with _LOCK:
        pending = _PENDING.get(key)
    if pending and YES_RE.fullmatch(latest):
        with _LOCK:
            _PENDING.pop(key, None)
        kind, args = pending["kind"], pending["args"]
        if kind == "command":
            result = run_native_command(args["command"], workspace)
        elif kind == "service_control":
            result = service_action(args)
        elif kind == "package_manager":
            result = package_action(args)
        elif kind == "integration_action":
            action = args.pop("action", "")
            if action == "trello_create_card":
                result = json.dumps(integration_client.trello_create_card(str(args.get("account", "")), str(args.get("list_id", "")), str(args.get("name", "")), str(args.get("description", ""))), ensure_ascii=False)
            elif action == "email_send":
                integration_client.email_send(str(args.get("account", "")), str(args.get("host", "")), int(args.get("port", 465)), str(args.get("username", "")), str(args.get("recipient", "")), str(args.get("subject", "")), str(args.get("body", "")))
                result = "Письмо отправлено SMTP-сервером."
            elif action == "gmail_send":
                integration_client.gmail_send(str(args.get("account", "")), str(args.get("recipient", "")), str(args.get("subject", "")), str(args.get("body", "")))
                result = "Письмо отправлено через Gmail API."
            else:
                result = "Неизвестное действие интеграции."
        else:
            result = "Неизвестная ожидающая операция."
        history.append({"role": "user", "content": f"Пользователь подтвердил действие {kind}. Фактический результат:\n{result}\nСообщи результат честно, не повторяй действие."})
    elif pending and NO_RE.fullmatch(latest):
        with _LOCK:
            _PENDING.pop(key, None)
        return "Действие отменено. Команда не выполнялась."
    elif pending:
        with _LOCK:
            _PENDING.pop(key, None)
        history.append({"role": "system", "content": "Предыдущее действие не было подтверждено и отменено. Не выполняй его."})

    # Direct website shortcuts open a fixed allowlisted URL in a browser tab.
    website_request = _explicit_website_request(latest)
    if website_request:
        return open_website({"site": website_request}, workspace)

    # Explicit search phrases always invoke the real search function directly.
    search_request = _explicit_search_request(latest)
    if search_request:
        kind, query = search_request
        result = youtube_search({"query": query}, workspace) if kind == "video" else web_search({"query": query}, workspace)
        if result.startswith("ОШИБКА"):
            return "Не удалось выполнить настоящий поиск. " + result
        return result

    _add_platform_context(history)
    file_action = re.search(r"(созда|запиш|сохран|прочита|откро|измени|редакт|добав|удали|покажи|найди|список)", latest, re.I)
    file_object = re.search(r"(файл|папк|документ|код|текст)", latest, re.I)
    needs_file_tool = bool(file_action and file_object)
    needs_write_tool = bool(re.search(r"(созда|запиш|сохран|измени|редакт|добав|удали)", latest, re.I) and file_object)
    file_tool_called = False
    write_verified = False
    retries = 0

    for turn in range(12):
        payload = {
            "model": llm["model"],
            "messages": history,
            "tools": TOOLS,
            "stream": False,
            "keep_alive": llm.get("keep_alive", "30m"),
            "options": {"temperature": 0.2 if needs_file_tool else float(llm.get("temperature", 0.3))},
            "think": bool(llm.get("think", False)),
        }
        response = requests.post(f"{llm['url']}/api/chat", json=payload, timeout=(8, 300))
        response.raise_for_status()
        message = response.json().get("message") or {}
        calls = message.get("tool_calls") or []
        if not calls:
            answer = str(message.get("content") or "").strip()
            if needs_file_tool and not file_tool_called and retries < 1:
                retries += 1
                history.extend([
                    {"role": "assistant", "content": answer},
                    {"role": "user", "content": "Ты ещё не вызвал файловый инструмент. Выполни действие инструментом сейчас. Не утверждай, что файл изменён без результата инструмента. Если имя не дано, используй jarvis_note.txt в JarvisWorkspace."},
                ])
                continue
            if needs_file_tool and not file_tool_called:
                return "Не удалось вызвать файловый инструмент. Файл не создан и не изменён."
            if needs_write_tool and not write_verified:
                return "Запись не подтверждена файловым инструментом. Не могу утверждать, что файл изменён."
            return answer or "Готово."

        history.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name", "")
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError as exc:
                    history.append({"role": "tool", "tool_name": name, "content": f"ОШИБКА JSON аргументов: {exc}"})
                    continue
            if name in {"read_file", "write_file", "edit_file", "append_file", "list_files", "search_files"}:
                file_tool_called = True
            result = str(execute(name, args, workspace))
            if result.startswith("[OK_WRITE]"):
                write_verified = True
            log.info("Tool %s args=%s result=%s", name, args, result[:500])
            history.append({"role": "tool", "tool_name": name, "content": result})
    return "Достигнут предел шагов агента. Последнее действие не считаю завершённым без проверки."
