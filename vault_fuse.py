"""FUSE adapter for writable in-memory JARVIS vaults (Linux, FUSE 2)."""
from __future__ import annotations

import errno
import os
import stat
import threading
from pathlib import Path

from fuse import FUSE, FuseOSError, Operations


class VaultFuseOperations(Operations):
    def __init__(self, session):
        self.session = session
        self.tree = session.tree
        self._lock = threading.RLock()
        self._next_handle = 1
        self._handles = {}

    def _handle(self, path, kind):
        with self._lock:
            handle = self._next_handle
            self._next_handle += 1
            self._handles[handle] = (path, kind)
        self.session.opened()
        return handle

    def _release(self, handle, kind):
        with self._lock:
            entry = self._handles.pop(handle, None)
        if entry is not None:
            self.session.closed_handle()

    def getattr(self, path, fh=None):
        key = path.lstrip("/")
        try:
            if self.tree.is_dir(key):
                return {"st_mode": stat.S_IFDIR | 0o700, "st_nlink": 2,
                        "st_size": 0, "st_ctime": 0, "st_mtime": 0, "st_atime": 0}
            size = self.tree.file_size(key)
            return {"st_mode": stat.S_IFREG | 0o600, "st_nlink": 1,
                    "st_size": size, "st_ctime": 0, "st_mtime": 0, "st_atime": 0}
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)
        except Exception as exc:
            raise FuseOSError(errno.EIO) from exc

    def readdir(self, path, fh):
        try:
            return [".", "..", *self.tree.listdir(path.lstrip("/"))]
        except Exception as exc:
            raise FuseOSError(errno.ENOTDIR) from exc

    def opendir(self, path):
        key = path.lstrip("/")
        if not self.tree.is_dir(key):
            raise FuseOSError(errno.ENOTDIR)
        return self._handle(key, "dir")

    def releasedir(self, path, fh):
        self._release(fh, "dir")
        return 0

    def open(self, path, flags):
        key = path.lstrip("/")
        if self.tree.is_dir(key):
            raise FuseOSError(errno.EISDIR)
        if not self.tree.exists(key):
            if flags & os.O_CREAT:
                parent = str(Path(key).parent)
                if parent != "." and not self.tree.is_dir(parent):
                    raise FuseOSError(errno.ENOENT)
                self.tree.write(key, b"", truncate=True)
            else:
                raise FuseOSError(errno.ENOENT)
        return self._handle(key, "file")

    def create(self, path, mode, fi=None):
        key = path.lstrip("/")
        if self.tree.exists(key):
            raise FuseOSError(errno.EEXIST)
        try:
            self.tree.write(key, b"", truncate=True)
            return self._handle(key, "file")
        except Exception as exc:
            raise FuseOSError(errno.EIO) from exc

    def read(self, path, size, offset, fh):
        try:
            with self._lock:
                entry = self._handles.get(fh)
            if entry is None:
                raise FuseOSError(errno.EBADF)
            return self.tree.read(entry[0])[offset:offset + size]
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)

    def write(self, path, data, offset, fh):
        try:
            with self._lock:
                entry = self._handles.get(fh)
            if entry is None:
                raise FuseOSError(errno.EBADF)
            self.tree.write(entry[0], data, offset=offset)
            return len(data)
        except Exception as exc:
            raise FuseOSError(errno.EIO) from exc

    def truncate(self, path, length, fh=None):
        try:
            self.tree.truncate(path.lstrip("/"), length)
            return 0
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)
        except Exception as exc:
            raise FuseOSError(errno.EIO) from exc

    def unlink(self, path):
        try:
            self.tree.unlink(path.lstrip("/"))
            return 0
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)

    def mkdir(self, path, mode):
        try:
            self.tree.mkdir(path.lstrip("/"))
            return 0
        except FileExistsError:
            raise FuseOSError(errno.EEXIST)
        except Exception as exc:
            raise FuseOSError(errno.ENOENT) from exc

    def rmdir(self, path):
        try:
            self.tree.rmdir(path.lstrip("/"))
            return 0
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)
        except Exception as exc:
            raise FuseOSError(errno.ENOTEMPTY) from exc

    def rename(self, old, new):
        try:
            self.tree.rename(old.lstrip("/"), new.lstrip("/"))
            return 0
        except FileNotFoundError:
            raise FuseOSError(errno.ENOENT)
        except FileExistsError:
            raise FuseOSError(errno.EEXIST)
        except Exception as exc:
            raise FuseOSError(errno.EIO) from exc

    def release(self, path, fh):
        self._release(fh, "file")
        return 0

    def flush(self, path, fh):
        return 0

    def fsync(self, path, datasync, fh):
        return 0


class VaultFuseMount:
    """Owns the FUSE worker thread and safely unmounts on session lock."""
    def __init__(self, session, mountpoint: str | Path):
        self.session = session
        self.mountpoint = Path(mountpoint).expanduser().resolve()
        self.mountpoint.mkdir(parents=True, exist_ok=True)
        if any(self.mountpoint.iterdir()):
            raise RuntimeError(f"Точка монтирования не пуста: {self.mountpoint}")
        self.operations = VaultFuseOperations(session)
        self._thread = None
        self._error = None
        self._ready = threading.Event()

    def start(self, timeout: float = 10.0):
        def run():
            try:
                FUSE(self.operations, str(self.mountpoint), foreground=True,
                     allow_other=False, ro=False, nothreads=False,
                     fsname="jarvis-vault")
            except Exception as exc:
                self._error = exc
            finally:
                self._ready.set()

        self._thread = threading.Thread(target=run, name="JarvisVaultFUSE", daemon=True)
        self._thread.start()
        import time
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if os.path.ismount(self.mountpoint):
                return
            if self._error:
                raise RuntimeError(f"Не удалось смонтировать хранилище: {self._error}") from self._error
            time.sleep(0.1)
        raise TimeoutError("FUSE не подтвердил монтирование за отведённое время.")

    def unmount(self):
        if not os.path.ismount(self.mountpoint):
            return
        import shutil
        import subprocess
        command = shutil.which("fusermount3") or shutil.which("fusermount")
        if not command:
            raise RuntimeError("Не найдена команда fusermount3/fusermount.")
        result = subprocess.run([command, "-u", str(self.mountpoint)],
                                capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Не удалось отключить FUSE.")
        if self._thread:
            self._thread.join(timeout=3)
            if self._thread.is_alive():
                raise RuntimeError("FUSE-процесс не завершился после размонтирования.")
