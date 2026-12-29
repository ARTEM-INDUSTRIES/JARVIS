"""YAML-defined voice commands and background jobs for Jarvis."""
from __future__ import annotations

import logging
import random
import subprocess
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from rapidfuzz import fuzz

from platform_adapter import PlatformAdapter

log = logging.getLogger("buddy.commands")
_ALLOWED_TYPES = {"voice", "terminate", "shutdown", "job", "show", "web", "file"}
_FUZZY_THRESHOLDS = {"voice": 88, "show": 88, "web": 85}
_EXACT_ONLY_TYPES = {"terminate", "shutdown", "job"}
_PLATFORM = PlatformAdapter()
_FUZZY_AMBIGUITY_MARGIN = 3


class CommandManager:
    """Loads user-authored commands from <project>/commands/*.yaml."""

    def __init__(self, directory: Path):
        self.directory = Path(directory) / "commands"
        self._lock = threading.RLock()
        self._jobs: dict[str, subprocess.Popen] = {}
        self.commands = []
        self.reload()

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(str(value).casefold().split()).strip(" .,!?;:")

    def reload(self):
        loaded = []
        if not self.directory.exists():
            self.directory.mkdir(parents=True, exist_ok=True)
        for path in sorted((self.directory.glob("*.yaml"))):
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("корень YAML должен быть объектом")
                name = str(data.get("name", "")).strip()
                kind = str(data.get("type", "")).strip().lower()
                triggers = data.get("triggers")
                if not name or kind not in _ALLOWED_TYPES:
                    raise ValueError("нужны непустое name и type из voice/terminate/shutdown/job/show/web")
                if not isinstance(triggers, list) or not triggers:
                    raise ValueError("triggers должен быть непустым массивом")
                if any(not isinstance(item, str) or not item.strip() for item in triggers):
                    raise ValueError("каждый trigger должен быть непустой строкой")
                data["name"] = name
                data["type"] = kind
                data["triggers"] = [self._normalize(item) for item in triggers]
                if kind == "voice":
                    if not isinstance(data.get("response"), list) or not data["response"]:
                        raise ValueError("для voice поле response должно быть непустым массивом")
                    if any(not isinstance(item, str) or not item.strip() for item in data["response"]):
                        raise ValueError("каждый response должен быть непустой строкой")
                elif kind == "job":
                    command = data.get("command")
                    if not isinstance(command, list) or not command or any(
                        not isinstance(part, (str, int, float)) for part in command
                    ):
                        raise ValueError("для job поле command должно быть массивом аргументов процесса")
                    data["command"] = [str(part) for part in command]
                elif kind == "web":
                    url = data.get("url")
                    if not isinstance(url, str) or not url.strip():
                        raise ValueError("для web поле url обязательно и должно быть непустой строкой")
                    parsed_url = urlsplit(url.strip())
                    if (
                        parsed_url.scheme.lower() not in {"http", "https"}
                        or not parsed_url.hostname
                        or parsed_url.username is not None
                        or parsed_url.password is not None
                        or any(ord(char) < 32 or char.isspace() for char in url)
                    ):
                        raise ValueError("для web поле url должно быть корректным HTTP(S)-адресом без логина и пароля")
                    data["url"] = url.strip()
                elif kind == "show":
                    steps = data.get("steps")
                    allowed_steps = {"weather", "news", "closing"}
                    if not isinstance(steps, list) or not steps or any(
                        step not in allowed_steps for step in steps
                    ):
                        raise ValueError("для show поле steps должно содержать weather/news/closing")
                    data["steps"] = steps
                elif kind == "file":
                    raw = data.get("path")
                    if not isinstance(raw, str) or not raw.strip():
                        raise ValueError("для file поле path обязательно и должно быть непустой строкой")
                    expanded = Path(raw).expanduser()
                    if not (expanded.is_file() or expanded.is_dir()):
                        raise ValueError(f"путь к файловой команде не существует: {raw}")
                    data["path"] = str(expanded)
                loaded.append(data)
            except Exception as exc:
                log.error("Не удалось загрузить команду %s: %s", path, exc)
        self.commands = loaded
        log.info("Загружено YAML-команд: %d", len(loaded))

    @staticmethod
    def _fuzzy_score(trigger: str, phrase: str) -> float:
        """Compare a trigger with nearby word windows, ignoring surrounding speech."""
        trigger_words = trigger.split()
        phrase_words = phrase.split()
        if not trigger_words or not phrase_words:
            return 0.0

        trigger_size = len(trigger_words)
        window_sizes = {
            size for size in (trigger_size - 1, trigger_size, trigger_size + 1)
            if 1 <= size <= len(phrase_words)
        }
        best_score = 0.0
        for size in window_sizes:
            for start in range(len(phrase_words) - size + 1):
                candidate = " ".join(phrase_words[start:start + size])
                best_score = max(best_score, fuzz.ratio(trigger, candidate))
        return best_score

    def _match(self, text: str):
        phrase = self._normalize(text)
        if not phrase:
            return None

        # Exact matching is checked first for every command type.
        for command in self.commands:
            for trigger in command["triggers"]:
                if trigger and trigger in phrase:
                    return command

        # Fuzzy matching is enabled only for non-destructive command types.
        # Jobs and shutdown/terminate actions always require an exact trigger.
        best_by_command = {}
        for command in self.commands:
            threshold = _FUZZY_THRESHOLDS.get(command["type"])
            if threshold is None or command["type"] in _EXACT_ONLY_TYPES:
                continue
            for trigger in command["triggers"]:
                score = self._fuzzy_score(trigger, phrase)
                key = id(command)
                if score >= threshold and (
                    key not in best_by_command or score > best_by_command[key][0]
                ):
                    best_by_command[key] = (score, command)

        candidates = sorted(best_by_command.values(), key=lambda item: item[0], reverse=True)
        if not candidates:
            return None
        best_score, best_command = candidates[0]
        if len(candidates) > 1:
            second_score, second_command = candidates[1]
            if second_command is not best_command and best_score - second_score < _FUZZY_AMBIGUITY_MARGIN:
                log.info(
                    "Ambiguous fuzzy command match (%.1f vs %.1f); using LLM fallback",
                    best_score,
                    second_score,
                )
                return None
        log.info(
            "Fuzzy command match: %s (type %s, score %.1f, threshold %d)",
            best_command["name"],
            best_command["type"],
            best_score,
            _FUZZY_THRESHOLDS[best_command["type"]],
        )
        return best_command

    def _start_job(self, command):
        name = command["name"]
        with self._lock:
            previous = self._jobs.get(name)
            if previous and previous.poll() is None:
                return f"Фоновая задача «{name}» уже работает."
            process = subprocess.Popen(
                command["command"],
                cwd=str(self.directory.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
                start_new_session=True,
            )
            self._jobs[name] = process
        return f"Запустил фоновую задачу «{name}» (PID {process.pid})."

    def terminate_jobs(self):
        stopped = []
        with self._lock:
            jobs = list(self._jobs.items())
            self._jobs.clear()
        for name, process in jobs:
            if process.poll() is None:
                try:
                    process.terminate()
                    stopped.append(name)
                except OSError:
                    log.exception("Не удалось остановить задачу %s", name)
        return stopped

    def dispatch(self, text: str):
        """Return None if unmatched, otherwise {response, shutdown}."""
        command = self._match(text)
        if command is None:
            return None

        kind = command["type"]
        response = ""
        should_shutdown = False
        try:
            if kind == "voice":
                response = random.choice(command["response"])
            elif kind == "job":
                response = self._start_job(command)
            elif kind == "terminate":
                stopped = self.terminate_jobs()
                response = (
                    "Остановил фоновые задачи: " + ", ".join(stopped) + "."
                    if stopped else "Сейчас нет работающих фоновых задач."
                )
            elif kind == "shutdown":
                self.terminate_jobs()
                response = str(command.get("response") or "Завершаю работу JARVIS.")
                should_shutdown = True
            elif kind == "show":
                return {"response": "", "shutdown": False, "show": command}
            elif kind == "web":
                if not _PLATFORM.open_browser_tab(command["url"]):
                    response = "Не удалось открыть браузер. Проверь браузер по умолчанию в настройках системы."
                else:
                    response = f"Открываю страницу: {command['url']}"
            elif kind == "file":
                target = command.get("path", "")
                if sys.platform == "win32":
                    os.startfile(target)
                elif sys.platform == "darwin":
                    subprocess.run(["open", target])
                else:
                    subprocess.run(["xdg-open", target])
                response = "открываю"
        except Exception as exc:
            log.exception("Ошибка команды %s", command["name"])
            response = f"Не удалось выполнить команду «{command['name']}»: {exc}"
        return {"response": response, "shutdown": should_shutdown}
