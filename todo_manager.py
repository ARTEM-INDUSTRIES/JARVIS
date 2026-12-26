"""Persistent local To-Do list and voice command parsing for JARVIS."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path

from rapidfuzz import fuzz, process

log = logging.getLogger("buddy.todo")


class TodoManager:
    """Small JSON-backed task store shared by voice commands and the UI."""

    @staticmethod
    def default_path() -> Path:
        """Return the shared per-user task file path on desktop and in the remote API."""
        if sys.platform.startswith("win"):
            root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        elif sys.platform == "darwin":
            root = Path.home() / "Library" / "Application Support"
        else:
            root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        return root / "Jarvis" / "tasks.json"

    def __init__(self, path: Path | None = None):
        self.path = Path(path or self.default_path()).expanduser()
        self._lock = threading.RLock()
        self._tasks: list[dict] = []
        self._pending_add_until = 0.0
        self._load()

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(str(value).casefold().split()).strip(" .,!?;:")

    def _load(self):
        with self._lock:
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return
            except (OSError, json.JSONDecodeError) as exc:
                # Keep the original file untouched so malformed user data can be recovered.
                log.error("Не удалось прочитать To-Do файл %s: %s", self.path, exc)
                return
            if not isinstance(payload, list):
                log.error("Некорректный формат To-Do файла: ожидался список")
                return
            tasks = []
            for item in payload:
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title", "")).strip()
                if not title:
                    continue
                tasks.append({
                    "id": str(item.get("id") or uuid.uuid4().hex),
                    "title": title,
                    "completed": bool(item.get("completed", False)),
                })
            self._tasks = tasks

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self._tasks, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def list_tasks(self) -> list[dict]:
        with self._lock:
            self._load()
            return [dict(task) for task in self._tasks]

    def add_task(self, title: str) -> dict:
        title = " ".join(str(title).split()).strip(" .,!?;:")
        if not title:
            raise ValueError("Название задачи не может быть пустым.")
        if len(title) > 200:
            raise ValueError("Название задачи слишком длинное (максимум 200 символов).")
        with self._lock:
            self._load()
            task = {"id": uuid.uuid4().hex, "title": title, "completed": False}
            self._tasks.append(task)
            self._save()
            return dict(task)

    def _find(self, title: str):
        """Find a task safely: exact/unique substring first, then conservative fuzzy match."""
        wanted = self._normalize(title)
        if not wanted:
            return None

        normalized = [(task, self._normalize(task["title"])) for task in self._tasks]
        exact = [task for task, candidate in normalized if candidate == wanted]
        if exact:
            # An exact title is still ambiguous when a longer title also
            # contains it (e.g. "Сделать видео" vs "Сделать видео для YouTube").
            if len(exact) != 1 or any(candidate != wanted and wanted in candidate
                                       for _, candidate in normalized):
                return None
            return exact[0]

        partial = [task for task, candidate in normalized if wanted in candidate]
        if len(partial) == 1:
            return partial[0]
        if len(partial) > 1:
            return None

        # Fuzzy matching is only useful for reasonably descriptive titles.
        # Keep a high threshold and require a clear lead to avoid deleting or
        # completing the wrong task when two titles are similar.
        if len(wanted) < 6 or not normalized:
            return None
        choices = {candidate: task for task, candidate in normalized}
        matches = process.extract(
            wanted,
            list(choices),
            scorer=fuzz.WRatio,
            limit=2,
            score_cutoff=88,
        )
        if not matches:
            return None
        if len(matches) > 1 and matches[0][1] - matches[1][1] < 8:
            return None
        return choices[matches[0][0]]

    def remove_task(self, title: str) -> bool:
        with self._lock:
            self._load()
            task = self._find(title)
            if task is None:
                return False
            self._tasks.remove(task)
            self._save()
            return True

    def set_completed(self, title: str, completed: bool) -> bool:
        with self._lock:
            self._load()
            task = self._find(title)
            if task is None:
                return False
            task["completed"] = bool(completed)
            self._save()
            return True

    def set_completed_by_id(self, task_id: str, completed: bool) -> bool:
        with self._lock:
            self._load()
            task = next((item for item in self._tasks if item["id"] == str(task_id)), None)
            if task is None:
                return False
            task["completed"] = bool(completed)
            self._save()
            return True

    def remove_by_id(self, task_id: str) -> bool:
        with self._lock:
            self._load()
            task = next((item for item in self._tasks if item["id"] == str(task_id)), None)
            if task is None:
                return False
            self._tasks.remove(task)
            self._save()
            return True

    def summary(self) -> str:
        tasks = self.list_tasks()
        if not tasks:
            return "Ваш список задач пока пуст."
        parts = [f"У вас в списке {len(tasks)} задач."]
        for task in tasks:
            state = "выполнено" if task["completed"] else "не выполнено"
            parts.append(f"{task['title']} — {state}.")
        return " ".join(parts)

    def handle_voice(self, phrase: str):
        """Return (handled, response, should_open_list) for natural To-Do voice phrases."""
        # Keep a display-preserving copy for task titles; use case-folded text
        # only for intent matching so names such as "CS" and "JARVIS" survive.
        raw_text = str(phrase).strip()
        raw_text = re.sub(
            r"^(?:(?:(?:hey|эй)[, ]+)?(?:jarvis|джарвис|жарвис)[,:\s—-]+)+",
            "", raw_text, flags=re.IGNORECASE,
        )
        text = self._normalize(raw_text)
        if not text:
            return False, "", False

        todo_name = r"(?:список задач|задачи|to[- ]?do(?:\s+list)?|todo(?:\s+list)?|ту\s*ду(?:\s*лист)?|туду(?:лист)?)"
        action = r"(?:добавь|создай|запиши)"

        # Exact requests to open the list (including "добавь список задач")
        # are kept separate from add requests that also contain a task title.
        show_patterns = (
            r"(?:что у меня|покажи|открой|прочитай|зачитай|выведи|отобрази).*?" + todo_name,
            r"^(?:(?:открой|покажи|выведи|отобрази|запусти|добавь)\s+(?:мне\s+)?(?:мой\s+)?)?" + todo_name + r"$",
            r"(?:что у меня в|покажи мне).*?(?:задачах|списке задач)",
        )
        if any(re.search(pattern, text) for pattern in show_patterns):
            self._pending_add_until = 0.0
            return True, self.summary(), True

        # A bare add request starts a short-lived follow-up state. The next
        # spoken phrase can then supply the title without involving the LLM.
        if re.fullmatch(action + r"(?:\s+мне)?\s+задачу", text):
            self._pending_add_until = time.monotonic() + 25.0
            return True, "Какую задачу добавить?", True
        if re.fullmatch(action + r"\s+(?:в\s+)?" + r"(?:мой\s+)?" + todo_name, text):
            self._pending_add_until = time.monotonic() + 25.0
            return True, "Какую задачу добавить в список?", True

        add_patterns = (
            # "Добавь задачу сделать видео"
            r"^" + action + r"\s+(?:мне\s+)?(?:пожалуйста\s+)?задачу\s*[:,-]?\s+(.+)$",
            # "Добавь в список задач сделать видео", "Добавь ту ду сделать видео"
            r"^" + action + r"\s+(?:мне\s+)?(?:пожалуйста\s+)?(?:в\s+)?(?:мой\s+)?" + todo_name + r"\s+(?:задачу\s+)?(.+)$",
            # "Добавь сделать видео в список задач"
            r"^" + action + r"\s+(?:мне\s+)?(.+?)\s+в\s+(?:мой\s+)?" + todo_name + r"$",
        )
        # A colon-delimited command is an explicit title boundary, so retain
        # the user's capitalization ("CS", "JARVIS", etc.). Other voice
        # variants keep the historical case-folded transcription behavior.
        explicit = re.match(
            r"^" + action + r"\s+(?:мне\s+)?(?:пожалуйста\s+)?задачу\s*:\s*(.+)$",
            raw_text, re.IGNORECASE,
        )
        title = explicit.group(1) if explicit else next(
            (match.group(1) for pattern in add_patterns
             if (match := re.match(pattern, text))), None
        )
        if title:
            self._pending_add_until = 0.0
            try:
                task = self.add_task(title)
            except ValueError as exc:
                return True, str(exc), True
            return True, f"Добавил задачу: {task['title']}.", True

        # If the previous turn explicitly asked for a task title, consume this
        # short follow-up locally. Never send it to the general-purpose LLM.
        if self._pending_add_until and time.monotonic() <= self._pending_add_until:
            if re.fullmatch(r"(?:отмена|отмени|не надо|забудь|cancel)", text):
                self._pending_add_until = 0.0
                return True, "Хорошо, не добавляю задачу.", False
            if not re.match(r"^(?:что|почему|зачем|когда|где|сколько|погода|открой|покажи|удали|убери|отмени|отметь)\b", text):
                self._pending_add_until = 0.0
                try:
                    task = self.add_task(raw_text)
                except ValueError as exc:
                    return True, str(exc), True
                return True, f"Добавил задачу: {task['title']}.", True
        elif self._pending_add_until:
            self._pending_add_until = 0.0

        match = re.match(r"^(?:(?:jarvis|джарвис)\s+)?(?:убери|удали)\s+задачу\s*[:,-]?\s*(.+)$", text)
        if match:
            title = match.group(1)
            task = self._find(title)
            if task is not None and self.remove_task(task["title"]):
                return True, f"Удалил задачу: {task['title']}.", True
            return True, f"Не нашёл однозначно задачу: {title}.", True

        # "Отмени задачу" means undo completion; it does not delete the task.
        match = re.match(r"^(?:(?:jarvis|джарвис)\s+)?(?:отмени|сними)\s+(?:выполнение\s+)?задач[уы]\s*[:,-]?\s*(.+)$", text)
        if match:
            title = match.group(1)
            task = self._find(title)
            if task is not None and self.set_completed(task["title"], False):
                return True, f"Снял отметку о выполнении задачи: {task['title']}.", True
            return True, f"Не нашёл однозначно задачу: {title}.", True

        match = re.match(r"^(?:(?:jarvis|джарвис)\s+)?(?:отметь|пометь)\s+задачу\s*[:,-]?\s*(.+?)\s+(?:как\s+)?выполненн(?:ой|ую|а|о)$", text)
        if not match:
            match = re.match(r"^(?:(?:jarvis|джарвис)\s+)?выполни\s+задачу\s*[:,-]?\s*(.+)$", text)
        if match:
            title = match.group(1)
            task = self._find(title)
            if task is not None and self.set_completed(task["title"], True):
                return True, f"Отметил задачу выполненной: {task['title']}.", True
            return True, f"Не нашёл однозначно задачу: {title}.", True

        return False, "", False
