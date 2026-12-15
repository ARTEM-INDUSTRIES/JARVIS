"""In-memory writable vault session primitives.

The mount adapters (FUSE/WinFsp) use this module as their shared backing store.
Plaintext is held in process memory only; Python cannot guarantee physical RAM
zeroization and the OS may page memory to disk.
"""
from __future__ import annotations

import io
import threading
import time
import zipfile
from pathlib import PurePosixPath


class VaultTreeError(Exception):
    pass


class VaultMemoryTree:
    """Small writable POSIX-like tree backed exclusively by bytearrays."""

    def __init__(self, *, max_bytes: int = 512 * 1024 * 1024):
        self.max_bytes = int(max_bytes)
        self._files: dict[str, bytearray] = {}
        self._dirs: set[str] = {""}
        self._lock = threading.RLock()
        self._closed = False

    @staticmethod
    def _path(path: str) -> str:
        raw = str(path).replace("\\", "/")
        if raw.startswith("/") or "\x00" in raw or (len(raw) >= 2 and raw[1] == ":"):
            raise VaultTreeError("Недопустимый абсолютный путь внутри хранилища.")
        value = raw.rstrip("/")
        if value in {"", "."}:
            return ""
        parsed = PurePosixPath(value)
        if any(p in {"", ".", ".."} for p in parsed.parts):
            if value:
                raise VaultTreeError("Недопустимый путь внутри хранилища.")
        return parsed.as_posix() if value else ""

    @property
    def size(self) -> int:
        with self._lock:
            return sum(len(data) for data in self._files.values())

    def _check_open(self):
        if self._closed:
            raise VaultTreeError("Хранилище уже заблокировано.")

    def _check_capacity(self, delta: int):
        if self.size + delta > self.max_bytes:
            raise VaultTreeError(f"Хранилище превышает лимит памяти ({self.max_bytes} байт).")

    def mkdir(self, path: str):
        with self._lock:
            self._check_open()
            key = self._path(path)
            if not key:
                return
            parent = str(PurePosixPath(key).parent)
            if parent != "." and parent not in self._dirs:
                raise FileNotFoundError(parent)
            if key in self._dirs or key in self._files:
                raise FileExistsError(key)
            self._dirs.add(key)

    def listdir(self, path: str = "") -> list[str]:
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key not in self._dirs:
                raise NotADirectoryError(key)
            prefix = key + "/" if key else ""
            names = set()
            for item in self._dirs | set(self._files):
                if item.startswith(prefix) and item != key:
                    rest = item[len(prefix):]
                    if rest:
                        names.add(rest.split("/", 1)[0])
            return sorted(names)

    def exists(self, path: str) -> bool:
        with self._lock:
            self._check_open()
            key = self._path(path)
            return key in self._dirs or key in self._files

    def is_dir(self, path: str) -> bool:
        with self._lock:
            self._check_open()
            return self._path(path) in self._dirs

    def file_size(self, path: str) -> int:
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key not in self._files:
                raise FileNotFoundError(key)
            return len(self._files[key])

    def truncate(self, path: str, size: int):
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key not in self._files:
                raise FileNotFoundError(key)
            if size < 0:
                raise ValueError("Отрицательный размер файла.")
            old = self._files[key]
            self._check_capacity(max(0, size - len(old)))
            if size < len(old):
                del old[size:]
            elif size > len(old):
                old.extend(b"\\0" * (size - len(old)))

    def read(self, path: str) -> bytes:
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key not in self._files:
                raise FileNotFoundError(key)
            return bytes(self._files[key])

    def write(self, path: str, data: bytes, *, offset: int = 0, truncate: bool = False):
        with self._lock:
            self._check_open()
            key = self._path(path)
            if not key:
                raise IsADirectoryError(key)
            parent = str(PurePosixPath(key).parent)
            if parent != "." and parent not in self._dirs:
                raise FileNotFoundError(parent)
            old = self._files.get(key, bytearray())
            if truncate:
                old = bytearray()
                offset = 0
            if offset < 0:
                raise ValueError("Отрицательное смещение.")
            end = offset + len(data)
            new_len = max(len(old), end)
            self._check_capacity(new_len - len(self._files.get(key, b"")))
            updated = bytearray(old)
            if len(updated) < new_len:
                updated.extend(b"\0" * (new_len - len(updated)))
            updated[offset:end] = data
            self._files[key] = updated

    def unlink(self, path: str):
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key not in self._files:
                raise FileNotFoundError(key)
            data = self._files.pop(key)
            data[:] = b"\0" * len(data)

    def rmdir(self, path: str):
        with self._lock:
            self._check_open()
            key = self._path(path)
            if key == "" or key not in self._dirs:
                raise FileNotFoundError(key)
            if any(p.startswith(key + "/") for p in self._dirs | set(self._files)):
                raise OSError("Папка не пуста.")
            self._dirs.remove(key)

    def rename(self, old: str, new: str):
        with self._lock:
            self._check_open()
            src, dst = self._path(old), self._path(new)
            if src in self._files:
                parent = str(PurePosixPath(dst).parent)
                if parent != "." and parent not in self._dirs:
                    raise FileNotFoundError(parent)
                if dst in self._files or dst in self._dirs:
                    raise FileExistsError(dst)
                self._files[dst] = self._files.pop(src)
                return
            if src not in self._dirs or not src:
                raise FileNotFoundError(src)
            parent = str(PurePosixPath(dst).parent)
            if parent != "." and parent not in self._dirs:
                raise FileNotFoundError(parent)
            if dst.startswith(src + "/") or dst in self._dirs or dst in self._files:
                raise FileExistsError(dst)
            moved_dirs = {p: dst + p[len(src):] for p in self._dirs if p == src or p.startswith(src + "/")}
            moved_files = {p: dst + p[len(src):] for p in self._files if p.startswith(src + "/")}
            self._dirs.difference_update(moved_dirs)
            self._dirs.update(moved_dirs.values())
            for before, after in moved_files.items():
                self._files[after] = self._files.pop(before)

    def to_zip(self) -> bytes:
        with self._lock:
            self._check_open()
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for directory in sorted(self._dirs - {""}):
                    archive.writestr(directory.rstrip("/") + "/", b"")
                for name, data in sorted(self._files.items()):
                    archive.writestr(name, bytes(data))
            result = buffer.getvalue()
            if len(result) > self.max_bytes:
                raise VaultTreeError("Сжатый снимок превышает лимит хранилища.")
            return result

    @classmethod
    def from_zip(cls, payload: bytes, *, max_bytes: int = 512 * 1024 * 1024):
        tree = cls(max_bytes=max_bytes)
        total = 0
        seen = set()
        with zipfile.ZipFile(io.BytesIO(payload), "r") as archive:
            if len(archive.infolist()) > 100000:
                raise VaultTreeError("В хранилище слишком много объектов.")
            for info in archive.infolist():
                name = info.filename.replace("\\", "/").rstrip("/")
                if not name:
                    continue
                path = cls._path(name)
                if path in seen:
                    raise VaultTreeError("Архив содержит повторяющиеся пути.")
                seen.add(path)
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise VaultTreeError("Символические ссылки в хранилище запрещены.")
                if info.is_dir():
                    tree._dirs.add(path)
                    continue
                total += info.file_size
                if total > max_bytes:
                    raise VaultTreeError("Распакованный размер превышает лимит памяти.")
                parent = str(PurePosixPath(path).parent)
                parts = PurePosixPath(path).parts[:-1]
                current = []
                for part in parts:
                    current.append(part)
                    tree._dirs.add("/".join(current))
                tree._files[path] = bytearray(archive.read(info))
        return tree

    def wipe(self):
        with self._lock:
            for data in self._files.values():
                data[:] = b"\0" * len(data)
            self._files.clear()
            self._dirs.clear()
            self._closed = True


class VaultSession:
    """Locks after the final open handle closes and the grace period expires."""

    def __init__(self, tree: VaultMemoryTree, save_callback, lock_callback=None,
                 *, grace_seconds: float = 300.0, retry_seconds: float = 30.0):
        self.tree = tree
        self.save_callback = save_callback
        self.lock_callback = lock_callback or (lambda: None)
        self.grace_seconds = float(grace_seconds)
        self.retry_seconds = float(retry_seconds)
        self._handles = 0
        self._deadline = None
        self._closed = False
        self._locking = False
        self._condition = threading.Condition()
        self._thread = threading.Thread(target=self._timer, name="JarvisVaultLock", daemon=True)
        self._thread.start()

    @property
    def open_handles(self):
        with self._condition:
            return self._handles

    def opened(self):
        with self._condition:
            if self._closed or self._locking:
                raise VaultTreeError("Хранилище блокируется или уже заблокировано.")
            self._handles += 1
            self._deadline = None
            self._condition.notify_all()

    def touched(self):
        with self._condition:
            if self._closed:
                raise VaultTreeError("Хранилище заблокировано.")
            if self._handles == 0:
                self._deadline = time.monotonic() + self.grace_seconds
                self._condition.notify_all()

    def closed_handle(self):
        with self._condition:
            if self._closed:
                return
            self._handles = max(0, self._handles - 1)
            if self._handles == 0:
                self._deadline = time.monotonic() + self.grace_seconds
            self._condition.notify_all()

    def lock_now(self):
        with self._condition:
            if self._closed or self._locking:
                return
            if self._handles:
                raise VaultTreeError("Нельзя заблокировать: файлы ещё открыты.")
            self._locking = True
            self._deadline = None
        try:
            snapshot = self.tree.to_zip()
            self.save_callback(snapshot)
            # Unmount first; if that fails, keep the working tree in memory.
            self.lock_callback()
            self.tree.wipe()
            with self._condition:
                self._closed = True
                self._locking = False
                self._condition.notify_all()
        except Exception:
            with self._condition:
                self._locking = False
                self._condition.notify_all()
            raise

    def _timer(self):
        while True:
            with self._condition:
                while not self._closed and self._deadline is None:
                    self._condition.wait()
                if self._closed:
                    return
                remaining = self._deadline - time.monotonic()
                if remaining > 0:
                    self._condition.wait(remaining)
                    continue
                if self._handles:
                    self._deadline = None
                    continue
            try:
                self.lock_now()
            except Exception:
                # A failed atomic save must never wipe the in-memory working copy.
                with self._condition:
                    if not self._closed:
                        self._deadline = time.monotonic() + self.retry_seconds
                        self._condition.notify_all()

    def close(self):
        with self._condition:
            self._closed = True
            self._deadline = None
            self._condition.notify_all()
        self._thread.join(timeout=1.0)
