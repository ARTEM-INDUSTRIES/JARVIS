"""Cross-platform authenticated .jvault container (Argon2id + AES-256-GCM).

The original source is never removed. Directories are archived as ZIP streams
before encryption; decrypted content is staged and only published after GCM
authentication succeeds.
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import tempfile
import zipfile
import uuid

import keyring
from pathlib import Path, PurePosixPath

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"JRVLT01\0"
VERSION = 1
SALT_SIZE = 16
NONCE_SIZE = 12
TAG_SIZE = 16
KEY_SIZE = 32
CHUNK_SIZE = 1024 * 1024
ARGON_TIME_COST = 3
ARGON_MEMORY_KIB = 65536
ARGON_PARALLELISM = 2


class VaultError(Exception):
    """Invalid vault, wrong password, or unsafe archive."""


def _derive_key(password: str, salt: bytes, params: dict) -> bytes:
    if not isinstance(password, str) or not password:
        raise ValueError("Пароль не должен быть пустым.")
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=int(params["time_cost"]),
        memory_cost=int(params["memory_kib"]),
        parallelism=int(params["parallelism"]),
        hash_len=KEY_SIZE,
        type=Type.ID,
    )


def _vault_key_dir() -> Path:
    """Return JARVIS-owned key storage inside its workspace."""
    key_dir = Path.home() / "JarvisWorkspace" / ".jarvis_vault_keys"
    key_dir.mkdir(parents=True, exist_ok=True)
    try:
        key_dir.chmod(0o700)
    except OSError:
        pass
    return key_dir


def _store_vault_key(key_id: str, key: bytes) -> None:
    if not key_id.isalnum() or len(key_id) != 32:
        raise VaultError("Некорректный идентификатор ключа.")
    path = _vault_key_dir() / (key_id + ".key")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(key.hex().encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            path.chmod(0o600)
        except OSError:
            pass
    except Exception:
        try:
            path.unlink()
        except OSError:
            pass
        raise


def _load_vault_key(key_id: str) -> bytes:
    if not isinstance(key_id, str) or not key_id.isalnum() or len(key_id) != 32:
        raise VaultError("Некорректный идентификатор ключа хранилища.")
    path = _vault_key_dir() / (key_id + ".key")
    try:
        if path.is_symlink():
            raise VaultError("Файл ключа не должен быть символической ссылкой.")
        key = bytes.fromhex(path.read_text(encoding="ascii").strip())
    except FileNotFoundError as exc:
        raise VaultError("Ключ не найден в ~/JarvisWorkspace/.jarvis_vault_keys. Не удаляйте эту папку и сделайте её резервную копию.") from exc
    except (OSError, UnicodeError, ValueError) as exc:
        raise VaultError("Не удалось прочитать ключ из рабочего пространства Jarvis.") from exc
    if len(key) != KEY_SIZE:
        raise VaultError("Файл ключа повреждён.")
    return key


def _write_encrypted_auto(source: Path, destination: Path, kind: str, original_name: str):
    """Encrypt with a random key stored in JARVIS's workspace."""
    key_id, key = uuid.uuid4().hex, os.urandom(KEY_SIZE)
    _store_vault_key(key_id, key)
    salt, nonce = os.urandom(SALT_SIZE), os.urandom(NONCE_SIZE)
    header = {"version": VERSION, "kind": kind, "name": original_name, "kdf": "workspace-keyfile", "key_id": key_id, "salt": salt.hex(), "cipher": "aes-256-gcm", "nonce": nonce.hex()}
    header_bytes = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    prefix = MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(prefix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            out.write(prefix)
            while chunk := inp.read(CHUNK_SIZE): out.write(encryptor.update(chunk))
            out.write(encryptor.finalize()); out.write(encryptor.tag); out.flush(); os.fsync(out.fileno())
        os.replace(temp_name, destination)
    except Exception:
        try: os.unlink(temp_name)
        except OSError: pass
        try: (_vault_key_dir() / (key_id + ".key")).unlink()
        except OSError: pass
        raise

def encrypt_path_auto(path: str | Path, kind: str) -> Path:
    """Encrypt without a user password, using an OS-managed random key."""
    raw_source = Path(path).expanduser()
    if raw_source.is_symlink(): raise ValueError("Символические ссылки нельзя шифровать напрямую.")
    source = raw_source.resolve(strict=True)
    if kind not in {"file", "folder"}: raise ValueError("Тип объекта должен быть file или folder.")
    if kind == "file" and not source.is_file(): raise ValueError("Выбранный объект не является файлом.")
    if kind == "folder" and not source.is_dir(): raise ValueError("Выбранный объект не является папкой.")
    destination = source.with_name(source.name + ".jvault")
    if destination.exists(): raise FileExistsError(f"Файл хранилища уже существует: {destination}")
    archive_path = None
    try:
        if kind == 'folder':
            fd, archive_path = tempfile.mkstemp(prefix="jarvis-vault-", suffix=".zip", dir=source.parent)
            os.close(fd)
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for item in sorted(source.rglob("*")):
                    if item.is_symlink(): raise VaultError(f"Папка содержит символическую ссылку: {item}")
                    if item.is_file(): archive.write(item, item.relative_to(source).as_posix())
                    elif item.is_dir(): archive.writestr(item.relative_to(source).as_posix().rstrip("/") + "/", b"")
            payload = Path(archive_path)
        else: payload = source
        _write_encrypted_auto(payload, destination, kind, source.name)
        return destination
    finally:
        if archive_path:
            try: os.unlink(archive_path)
            except OSError: pass
def _write_encrypted(source: Path, destination: Path, password: str, kind: str, original_name: str):
    salt, nonce = os.urandom(SALT_SIZE), os.urandom(NONCE_SIZE)
    params = {
        "time_cost": ARGON_TIME_COST,
        "memory_kib": ARGON_MEMORY_KIB,
        "parallelism": ARGON_PARALLELISM,
    }
    header = {
        "version": VERSION,
        "kind": kind,
        "name": original_name,
        "kdf": "argon2id",
        "kdf_params": params,
        "salt": salt.hex(),
        "cipher": "aes-256-gcm",
        "nonce": nonce.hex(),
    }
    header_bytes = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    prefix = MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    key = _derive_key(password, salt, params)
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(prefix)

    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            out.write(prefix)
            while chunk := inp.read(CHUNK_SIZE):
                out.write(encryptor.update(chunk))
            out.write(encryptor.finalize())
            out.write(encryptor.tag)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp_name, destination)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def encrypt_path(path: str | Path, password: str, kind: str) -> Path:
    """Encrypt a file or directory into a sibling .jvault; preserve the source."""
    raw_source = Path(path).expanduser()
    if raw_source.is_symlink():
        raise ValueError("Символические ссылки нельзя шифровать напрямую.")
    source = raw_source.resolve(strict=True)
    if kind not in {"file", "folder"}:
        raise ValueError("Тип объекта должен быть file или folder.")
    if kind == "file" and not source.is_file():
        raise ValueError("Выбранный объект не является файлом.")
    if kind == "folder" and not source.is_dir():
        raise ValueError("Выбранный объект не является папкой.")
    if not password:
        raise ValueError("Пароль не должен быть пустым.")

    destination = source.with_name(source.name + ".jvault")
    if destination.exists():
        raise FileExistsError(f"Файл хранилища уже существует: {destination}")

    archive_path = None
    try:
        if kind == "folder":
            fd, archive_path = tempfile.mkstemp(prefix="jarvis-vault-", suffix=".zip", dir=source.parent)
            os.close(fd)
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for item in sorted(source.rglob("*")):
                    if item.is_symlink():
                        raise VaultError(f"Папка содержит символическую ссылку: {item}")
                    if item.is_file():
                        archive.write(item, item.relative_to(source).as_posix())
                    elif item.is_dir():
                        archive.writestr(item.relative_to(source).as_posix().rstrip("/") + "/", b"")
            payload = Path(archive_path)
        else:
            payload = source
        _write_encrypted(payload, destination, password, kind, source.name)
        return destination
    finally:
        if archive_path:
            try:
                os.unlink(archive_path)
            except OSError:
                pass


def _read_header(stream):
    magic = stream.read(len(MAGIC))
    if magic != MAGIC:
        raise VaultError("Это не файл Jarvis Vault или версия формата не поддерживается.")
    raw_len = stream.read(4)
    if len(raw_len) != 4:
        raise VaultError("Повреждён заголовок хранилища.")
    header_len = struct.unpack(">I", raw_len)[0]
    if header_len < 2 or header_len > 16384:
        raise VaultError("Недопустимый размер заголовка.")
    header_bytes = stream.read(header_len)
    if len(header_bytes) != header_len:
        raise VaultError("Заголовок хранилища обрезан.")
    try:
        header = json.loads(header_bytes.decode("utf-8"))
        if header["version"] != VERSION or header["kdf"] not in {"argon2id", "os-keyring", "workspace-keyfile"} or header["cipher"] != "aes-256-gcm":
            raise ValueError
        salt, nonce = bytes.fromhex(header["salt"]), bytes.fromhex(header["nonce"])
        if len(salt) != SALT_SIZE or len(nonce) != NONCE_SIZE:
            raise ValueError
        if header["kind"] not in {"file", "folder"}:
            raise ValueError
        return header, MAGIC + raw_len + header_bytes, salt, nonce
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        raise VaultError("Некорректные метаданные хранилища.") from exc


def _decrypt_to_temp(vault: Path, password: str, temp_path: Path, header_out: dict):
    with vault.open("rb") as inp:
        header, prefix, salt, nonce = _read_header(inp)
        header_out.update(header)
        if header["kdf"] == "workspace-keyfile":
            key = _load_vault_key(header.get("key_id"))
        elif header["kdf"] == "os-keyring":
            key_id = header.get("key_id")
            try:
                stored = keyring.get_password("JARVIS Vault", key_id) if isinstance(key_id, str) else None
                key = bytes.fromhex(stored) if stored else b""
            except Exception as exc: raise VaultError("Не удалось получить ключ старого хранилища из системного хранилища учётных данных.") from exc
            if len(key) != KEY_SIZE: raise VaultError("Ключ старого хранилища отсутствует в системном хранилище.")
        else:
            params = header.get("kdf_params") or {}
            time_cost = int(params.get("time_cost", 0)); memory_kib = int(params.get("memory_kib", 0)); parallelism = int(params.get("parallelism", 0))
            if not (1 <= time_cost <= 10 and 8192 <= memory_kib <= 1048576 and 1 <= parallelism <= 16): raise VaultError("Параметры Argon2id в хранилище недопустимы.")
            key = _derive_key(password, salt, params)
        inp.seek(0, os.SEEK_END)
        end = inp.tell()
        ciphertext_start = len(prefix)
        ciphertext_size = end - ciphertext_start - TAG_SIZE
        if ciphertext_size < 0:
            raise VaultError("Зашифрованные данные обрезаны.")
        inp.seek(end - TAG_SIZE)
        tag = inp.read(TAG_SIZE)
        inp.seek(ciphertext_start)
        decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        decryptor.authenticate_additional_data(prefix)
        remaining = ciphertext_size
        with temp_path.open("wb") as out:
            while remaining:
                chunk = inp.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    raise VaultError("Зашифрованные данные обрезаны.")
                remaining -= len(chunk)
                out.write(decryptor.update(chunk))
            try:
                out.write(decryptor.finalize())
            except Exception as exc:
                raise VaultError("Неверный пароль или файл был изменён.") from exc


def _safe_extract(zip_path: Path, target: Path):
    root = target.resolve()
    with zipfile.ZipFile(zip_path, "r") as archive:
        for member in archive.infolist():
            name = member.filename.replace("\\", "/")
            relative = PurePosixPath(name)
            if relative.is_absolute() or any(part in {"..", ""} for part in relative.parts):
                raise VaultError("Архив содержит небезопасный путь.")
            destination = (root / Path(*relative.parts)).resolve()
            if destination != root and root not in destination.parents:
                raise VaultError("Архив пытается записать данные за пределами папки.")
            mode = (member.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise VaultError("Архив содержит символическую ссылку.")
        archive.extractall(root)


def decrypt_vault(vault_path: str | Path, password: str, output_dir: str | Path | None = None) -> Path:
    """Decrypt a .jvault next to itself (or into output_dir), never overwrite data."""
    vault = Path(vault_path).expanduser().resolve(strict=True)
    if not vault.is_file():
        raise ValueError("Хранилище должно быть файлом.")
    if not password:
        raise ValueError("Пароль не должен быть пустым.")

    with vault.open("rb") as stream:
        header, _, _, _ = _read_header(stream)
    name = Path(str(header.get("name", ""))).name
    if not name or name in {".", ".."}:
        raise VaultError("В хранилище указано некорректное имя объекта.")
    base = Path(output_dir).expanduser().resolve() if output_dir else vault.parent
    base.mkdir(parents=True, exist_ok=True)
    destination = base / name
    if destination.exists():
        raise FileExistsError(f"Нельзя перезаписать существующий объект: {destination}")

    fd, temp_name = tempfile.mkstemp(prefix=".jarvis-decrypt-", dir=base)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        verified_header = {}
        _decrypt_to_temp(vault, password, temp_path, verified_header)
        if verified_header["kind"] == "folder":
            staging = Path(tempfile.mkdtemp(prefix=".jarvis-folder-", dir=base))
            try:
                _safe_extract(temp_path, staging)
                os.replace(staging, destination)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        else:
            os.replace(temp_path, destination)
        return destination
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def decrypt_vault_auto(vault_path: str | Path, output_dir: str | Path | None = None) -> Path:
    """Decrypt a vault whose random key is held by the OS credential store."""
    vault = Path(vault_path).expanduser().resolve(strict=True)
    if not vault.is_file(): raise ValueError("Хранилище должно быть файлом.")
    with vault.open("rb") as stream: header, _, _, _ = _read_header(stream)
    if header["kdf"] not in {"os-keyring", "workspace-keyfile"}: raise VaultError("Это старое хранилище с паролем. Для него требуется прежний пароль.")
    name = Path(str(header.get("name", ""))).name
    if not name or name in {".", ".."}: raise VaultError("В хранилище указано некорректное имя объекта.")
    base = Path(output_dir).expanduser().resolve() if output_dir else vault.parent
    base.mkdir(parents=True, exist_ok=True)
    destination = base / name
    if destination.exists(): raise FileExistsError(f"Нельзя перезаписать существующий объект: {destination}")
    fd, temp_name = tempfile.mkstemp(prefix=".jarvis-decrypt-", dir=base); os.close(fd)
    temp_path = Path(temp_name)
    try:
        verified_header = {}
        _decrypt_to_temp(vault, '', temp_path, verified_header)
        if verified_header["kind"] == "folder":
            staging = Path(tempfile.mkdtemp(prefix=".jarvis-folder-", dir=base))
            try: _safe_extract(temp_path, staging); os.replace(staging, destination)
            except Exception: shutil.rmtree(staging, ignore_errors=True); raise
        else: os.replace(temp_path, destination)
        return destination
    finally:
        try: temp_path.unlink()
        except OSError: pass
def write_vault_snapshot(vault_path: str | Path, password: str, payload: bytes,
                         original_name: str, *, max_bytes: int = 512 * 1024 * 1024) -> Path:
    """Atomically replace a folder vault from an in-memory ZIP snapshot.

    Only encrypted bytes are staged on disk; plaintext remains in caller memory.
    """
    if len(payload) > max_bytes:
        raise VaultError("Снимок хранилища превышает настроенный лимит памяти.")
    if not password:
        raise ValueError("Пароль не должен быть пустым.")
    destination = Path(vault_path).expanduser().resolve()
    if destination.suffix.lower() != ".jvault":
        raise ValueError("Файл хранилища должен иметь расширение .jvault.")
    salt, nonce = os.urandom(SALT_SIZE), os.urandom(NONCE_SIZE)
    params = {"time_cost": ARGON_TIME_COST, "memory_kib": ARGON_MEMORY_KIB,
              "parallelism": ARGON_PARALLELISM}
    header = {"version": VERSION, "kind": "folder", "name": Path(original_name).name,
              "kdf": "argon2id", "kdf_params": params, "salt": salt.hex(),
              "cipher": "aes-256-gcm", "nonce": nonce.hex()}
    header_bytes = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    prefix = MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    key = _derive_key(password, salt, params)
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(prefix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp",
                                     dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(prefix)
            out.write(encryptor.update(payload))
            out.write(encryptor.finalize())
            out.write(encryptor.tag)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp_name, destination)
        return destination
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def read_vault_snapshot(vault_path: str | Path, password: str, *,
                        max_bytes: int = 512 * 1024 * 1024) -> tuple[dict, bytes]:
    """Authenticate and load a folder vault snapshot into memory."""
    vault = Path(vault_path).expanduser().resolve(strict=True)
    with vault.open("rb") as stream:
        header, prefix, salt, nonce = _read_header(stream)
        if header["kind"] != "folder":
            raise VaultError("Для монтирования требуется хранилище папки.")
        params = header.get("kdf_params") or {}
        time_cost = int(params.get("time_cost", 0))
        memory_kib = int(params.get("memory_kib", 0))
        parallelism = int(params.get("parallelism", 0))
        if not (1 <= time_cost <= 10 and 8192 <= memory_kib <= 1048576 and 1 <= parallelism <= 16):
            raise VaultError("Параметры Argon2id в хранилище недопустимы.")
        stream.seek(0, os.SEEK_END)
        end = stream.tell()
        size = end - len(prefix) - TAG_SIZE
        if size < 0 or size > max_bytes:
            raise VaultError("Размер хранилища превышает допустимый лимит.")
        stream.seek(end - TAG_SIZE)
        tag = stream.read(TAG_SIZE)
        stream.seek(len(prefix))
        ciphertext = stream.read(size)
        if len(ciphertext) != size:
            raise VaultError("Зашифрованные данные обрезаны.")
    key = _derive_key(password, salt, params)
    decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
    decryptor.authenticate_additional_data(prefix)
    try:
        plaintext = decryptor.update(ciphertext) + decryptor.finalize()
    except Exception as exc:
        raise VaultError("Неверный пароль или файл был изменён.") from exc
    return header, plaintext
