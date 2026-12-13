"""Owner-gated Supabase Storage and local file/folder encryption services.

This module is deliberately not registered as an LLM tool. A trusted Admin Core
controller must construct the service with its owner-session validator and call
it only after authentication. Secrets are read from the process environment or
a local .env file; never commit real credentials.
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable
from urllib.parse import quote

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from argon2.low_level import Type, hash_secret_raw

try:
    from dotenv import load_dotenv
except ImportError:  # Keep a clear error if optional env loader was not installed.
    load_dotenv = None

MAGIC = b"JARVISENC1"
SALT_BYTES = 16
NONCE_BYTES = 12
KEY_BYTES = 32
MAX_OBJECT_BYTES = 256 * 1024 * 1024
ARGON_TIME_COST = 3
ARGON_MEMORY_KIB = 65536
ARGON_PARALLELISM = 2


class StorageError(RuntimeError):
    """A safe, user-presentable storage or vault error."""


class OwnerAccessRequired(PermissionError):
    """Raised when an owner session is not currently valid."""


def _safe_object_path(value: str) -> str:
    raw = str(value or "").replace("\\", "/").strip("/")
    parts = PurePosixPath(raw).parts
    if not raw or any(p in {"", ".", ".."} for p in parts):
        raise ValueError("Укажи корректный путь внутри хранилища.")
    if any("\x00" in p for p in parts):
        raise ValueError("Недопустимый символ в пути.")
    return "/".join(parts)


class JarvisStorage:
    """Narrow service for Supabase Storage and authenticated local vault ops."""

    def __init__(
        self,
        owner_session_validator: Callable[[], bool],
        *,
        env_file: str | Path | None = None,
        timeout: tuple[float, float] = (5.0, 60.0),
    ):
        if not callable(owner_session_validator):
            raise TypeError("A trusted owner-session validator is required.")
        self._owner_session_validator = owner_session_validator
        self.timeout = timeout
        if load_dotenv is not None:
            load_dotenv(dotenv_path=env_file or Path.cwd() / ".env", override=False)

    def _require_owner(self) -> None:
        try:
            valid = self._owner_session_validator()
        except Exception as exc:
            raise OwnerAccessRequired("Не удалось проверить сессию владельца.") from exc
        if valid is not True:
            raise OwnerAccessRequired("Эта операция доступна только в активной сессии OWNER.")

    def _config(self) -> tuple[str, str]:
        url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        key = os.getenv("SUPABASE_KEY", "").strip()
        if not url or not key:
            raise StorageError(
                "Не настроены SUPABASE_URL и SUPABASE_KEY в локальном .env."
            )
        if not url.startswith("https://"):
            raise StorageError("Для Supabase Storage требуется HTTPS.")
        return url, key

    def _request(self, method: str, endpoint: str, *, extra_headers=None, **kwargs):
        url, key = self._config()
        headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            **(extra_headers or {}),
        }
        try:
            response = requests.request(
                method, f"{url}/storage/v1{endpoint}", headers=headers,
                timeout=self.timeout, **kwargs
            )
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            detail = ""
            if getattr(exc, "response", None) is not None:
                detail = f" HTTP {exc.response.status_code}: {exc.response.text[:300]}"
            raise StorageError(f"Ошибка Supabase Storage.{detail}") from exc

    def list_buckets(self) -> list[dict]:
        self._require_owner()
        response = self._request("GET", "/bucket")
        data = response.json()
        if not isinstance(data, list):
            raise StorageError("Supabase вернул неожиданный список хранилищ.")
        return [{"id": item.get("id"), "name": item.get("name")} for item in data]

    def list_objects(self, bucket: str, folder: str = "") -> list[dict]:
        self._require_owner()
        bucket = _safe_object_path(bucket)
        prefix = str(folder or "").strip("/")
        if prefix:
            prefix = _safe_object_path(prefix)
        response = self._request(
            "POST", f"/object/list/{quote(bucket, safe='')}",
            json={"prefix": prefix, "limit": 100, "offset": 0, "sortBy": {"column": "name", "order": "asc"}},
            extra_headers={"Content-Type": "application/json"},
        )
        data = response.json()
        if not isinstance(data, list):
            raise StorageError("Supabase вернул неожиданный список объектов.")
        return data

    def create_folder(self, bucket: str, folder: str) -> str:
        """Create a folder marker; Storage folders are object-key prefixes."""
        self._require_owner()
        bucket = _safe_object_path(bucket)
        folder = _safe_object_path(folder)
        marker = f"{folder}/.keep"
        self._request(
            "POST", f"/object/{quote(bucket, safe='')}/{quote(marker, safe='/')}",
            data=b"", extra_headers={"Content-Type": "application/octet-stream", "x-upsert": "false"},
        )
        return marker

    def upload_bytes(
        self, bucket: str, object_path: str, content: bytes, *,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload in-memory content without creating a local workspace file."""
        self._require_owner()
        bucket, object_path = _safe_object_path(bucket), _safe_object_path(object_path)
        if not isinstance(content, bytes):
            raise TypeError("Storage content must be bytes.")
        if len(content) > MAX_OBJECT_BYTES:
            raise StorageError("Файл превышает лимит 256 МБ.")
        if not isinstance(content_type, str) or not re.fullmatch(
            r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+", content_type
        ):
            raise ValueError("Недопустимый Content-Type.")
        self._request(
            "POST", f"/object/{quote(bucket, safe='')}/{quote(object_path, safe='/')}",
            data=content,
            extra_headers={"Content-Type": content_type, "x-upsert": "false"},
        )
        return object_path

    def upload_text(self, bucket: str, object_path: str, content: str) -> str:
        if not isinstance(content, str):
            raise TypeError("Text content must be a string.")
        return self.upload_bytes(
            bucket, object_path, content.encode("utf-8"),
            content_type="text/plain; charset=utf-8",
        )

    def upload_file(self, bucket: str, object_path: str, local_path: str | Path) -> str:
        self._require_owner()
        bucket, object_path = _safe_object_path(bucket), _safe_object_path(object_path)
        source = Path(local_path).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise StorageError("Выбранный путь не является обычным файлом.")
        if source.stat().st_size > MAX_OBJECT_BYTES:
            raise StorageError("Файл превышает лимит 256 МБ.")
        with source.open("rb") as stream:
            self._request(
                "POST", f"/object/{quote(bucket, safe='')}/{quote(object_path, safe='/')}",
                data=stream,
                extra_headers={"Content-Type": "application/octet-stream", "x-upsert": "false"},
            )
        return object_path

    def download_file(self, bucket: str, object_path: str, destination: str | Path) -> Path:
        self._require_owner()
        bucket, object_path = _safe_object_path(bucket), _safe_object_path(object_path)
        target = Path(destination).expanduser().resolve()
        if target.exists():
            raise StorageError("Файл назначения уже существует; перезапись запрещена.")
        response = self._request(
            "GET", f"/object/{quote(bucket, safe='')}/{quote(object_path, safe='/')}"
        )
        if len(response.content) > MAX_OBJECT_BYTES:
            raise StorageError("Загруженный объект превышает лимит 256 МБ.")
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(target, response.content)
        return target

    def encrypt_file(self, source: str | Path, password: str, destination: str | Path | None = None) -> Path:
        self._require_owner()
        source = Path(source).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise StorageError("Выбранный путь не является обычным файлом.")
        if not password:
            raise StorageError("Пароль не может быть пустым.")
        if source.stat().st_size > MAX_OBJECT_BYTES:
            raise StorageError("Файл превышает лимит 256 МБ.")
        target = Path(destination).expanduser().resolve() if destination else source.with_name(source.name + ".jvenc")
        if target.exists():
            raise StorageError("Зашифрованный файл уже существует; перезапись запрещена.")
        plaintext = source.read_bytes()
        encrypted = _encrypt_bytes(plaintext, password)
        _atomic_write(target, encrypted)
        # Read-back and authenticate before reporting success; plaintext is retained.
        _decrypt_bytes(target.read_bytes(), password)
        return target

    def decrypt_file(self, source: str | Path, password: str, destination: str | Path | None = None) -> Path:
        self._require_owner()
        source = Path(source).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise StorageError("Зашифрованный файл не найден.")
        target = Path(destination).expanduser().resolve() if destination else (
            source.with_name(source.name[:-6]) if source.name.endswith(".jvenc") else source.with_name(source.name + ".decrypted")
        )
        if target.exists():
            raise StorageError("Файл назначения уже существует; перезапись запрещена.")
        plaintext = _decrypt_bytes(source.read_bytes(), password)
        _atomic_write(target, plaintext)
        return target

    def encrypt_folder(self, source: str | Path, password: str, destination: str | Path | None = None) -> Path:
        self._require_owner()
        folder = Path(source).expanduser().resolve()
        if not folder.is_dir() or folder.is_symlink():
            raise StorageError("Указанная папка не найдена.")
        target = Path(destination).expanduser().resolve() if destination else folder.with_name(folder.name + ".jvenc")
        if target.exists():
            raise StorageError("Результат уже существует; перезапись запрещена.")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in sorted(folder.rglob("*")):
                if item.is_symlink():
                    raise StorageError("Папки с символическими ссылками пока не поддерживаются.")
                if item.is_file():
                    relative = item.relative_to(folder).as_posix()
                    info = zipfile.ZipInfo(relative)
                    info.external_attr = (stat.S_IFREG | 0o600) << 16
                    archive.writestr(info, item.read_bytes())
                elif item.is_dir():
                    relative = item.relative_to(folder).as_posix().rstrip("/") + "/"
                    archive.writestr(relative, b"")
                if buffer.tell() > MAX_OBJECT_BYTES:
                    raise StorageError("Архив папки превышает лимит 256 МБ.")
        encrypted = _encrypt_bytes(buffer.getvalue(), password)
        _atomic_write(target, encrypted)
        _decrypt_bytes(target.read_bytes(), password)  # authenticate read-back
        return target

    def decrypt_folder(self, source: str | Path, password: str, destination: str | Path | None = None) -> Path:
        self._require_owner()
        source = Path(source).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise StorageError("Зашифрованный архив папки не найден.")
        target = Path(destination).expanduser().resolve() if destination else (
            source.with_name(source.name[:-6]) if source.name.endswith(".jvenc") else source.with_name(source.name + ".decrypted")
        )
        if target.exists():
            raise StorageError("Папка назначения уже существует; перезапись запрещена.")
        raw = _decrypt_bytes(source.read_bytes(), password)
        target.mkdir(parents=True, exist_ok=False)
        try:
            with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
                for member in archive.infolist():
                    name = PurePosixPath(member.filename)
                    mode = member.external_attr >> 16
                    if name.is_absolute() or any(part in {"", ".", ".."} for part in name.parts):
                        raise StorageError("Архив содержит небезопасный путь.")
                    if stat.S_ISLNK(mode):
                        raise StorageError("Архив содержит символическую ссылку.")
                    output = (target / Path(*name.parts)).resolve()
                    if target not in output.parents and output != target:
                        raise StorageError("Обнаружен выход за пределы папки назначения.")
                    if member.is_dir():
                        output.mkdir(parents=True, exist_ok=True)
                    else:
                        output.parent.mkdir(parents=True, exist_ok=True)
                        _atomic_write(output, archive.read(member))
        except Exception:
            import shutil
            shutil.rmtree(target, ignore_errors=True)
            raise
        return target


def _encrypt_bytes(plaintext: bytes, password: str) -> bytes:
    salt, nonce = secrets.token_bytes(SALT_BYTES), secrets.token_bytes(NONCE_BYTES)
    key = hash_secret_raw(
        secret=password.encode("utf-8"), salt=salt, time_cost=ARGON_TIME_COST,
        memory_cost=ARGON_MEMORY_KIB, parallelism=ARGON_PARALLELISM,
        hash_len=KEY_BYTES, type=Type.ID,
    )
    header = json.dumps({
        "version": 1, "kdf": "argon2id", "time_cost": ARGON_TIME_COST,
        "memory_kib": ARGON_MEMORY_KIB, "parallelism": ARGON_PARALLELISM,
        "cipher": "aes-256-gcm",
    }, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, MAGIC + header)
    return MAGIC + len(header).to_bytes(2, "big") + header + salt + nonce + ciphertext


def _decrypt_bytes(payload: bytes, password: str) -> bytes:
    if not payload.startswith(MAGIC) or len(payload) < len(MAGIC) + 2 + SALT_BYTES + NONCE_BYTES + 16:
        raise StorageError("Формат зашифрованного файла неизвестен или повреждён.")
    offset = len(MAGIC)
    header_len = int.from_bytes(payload[offset:offset + 2], "big")
    offset += 2
    if header_len > 4096 or len(payload) < offset + header_len + SALT_BYTES + NONCE_BYTES + 16:
        raise StorageError("Заголовок зашифрованного файла повреждён.")
    header_raw = payload[offset:offset + header_len]
    try:
        header = json.loads(header_raw.decode("utf-8"))
        if header.get("version") != 1 or header.get("kdf") != "argon2id" or header.get("cipher") != "aes-256-gcm":
            raise ValueError("unsupported format")
        time_cost = int(header["time_cost"])
        memory_kib = int(header["memory_kib"])
        parallelism = int(header["parallelism"])
        if not (1 <= time_cost <= 10 and 8192 <= memory_kib <= 262144 and 1 <= parallelism <= 8):
            raise ValueError("unsafe KDF parameters")
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise StorageError("Небезопасный или неподдерживаемый заголовок шифрования.") from exc
    offset += header_len
    salt = payload[offset:offset + SALT_BYTES]
    offset += SALT_BYTES
    nonce = payload[offset:offset + NONCE_BYTES]
    offset += NONCE_BYTES
    key = hash_secret_raw(
        secret=password.encode("utf-8"), salt=salt, time_cost=time_cost,
        memory_cost=memory_kib, parallelism=parallelism,
        hash_len=KEY_BYTES, type=Type.ID,
    )
    try:
        return AESGCM(key).decrypt(nonce, payload[offset:], MAGIC + header_raw)
    except Exception as exc:
        raise StorageError("Пароль неверный или файл повреждён.") from exc


def _atomic_write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
