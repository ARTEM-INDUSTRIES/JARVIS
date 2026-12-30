"""Platform-specific operations for Jarvis (Linux, Windows, Android).

The agent exposes one set of semantic tools. This module selects the native
implementation for the current OS. Android intentionally has no general shell,
service manager, or package manager access.
"""
from __future__ import annotations

import os
import platform as _platform
import re
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


class UnsupportedPlatformError(RuntimeError):
    pass


def detect_platform() -> str:
    """Return linux, windows, android, or unsupported."""
    if sys.platform == "android" or hasattr(sys, "getandroidapilevel"):
        return "android"
    # python-for-android / embedded Android runtimes expose these markers.
    if os.environ.get("ANDROID_ARGUMENT") and os.environ.get("ANDROID_ROOT"):
        return "android"
    name = _platform.system().lower()
    if name == "windows":
        return "windows"
    if name == "linux":
        return "linux"
    return "unsupported"


def plugin_data_root(app_name: str = "Jarvis") -> Path:
    """Return per-user plugin data root; on Android stays inside app-private storage."""
    override = os.environ.get("JARVIS_PLUGIN_HOME")
    if override:
        return Path(override).expanduser().resolve()
    plat = detect_platform()
    if plat == "windows":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / app_name
    if plat == "android":
        base = Path(os.environ.get("ANDROID_APP_PRIVATE_DIR") or Path.home())
        return base / ".local" / "share" / app_name.lower()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / app_name
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / app_name.lower()


def supports_plugin_subprocesses() -> bool:
    """External plugin processes (Lua, job.run, git, interpreters) are disabled on Android."""
    return detect_platform() != "android" and os.name in {"posix", "nt"}


def ensure_plugin_subprocess_allowed(operation: str = "Запуск внешнего процесса") -> None:
    if not supports_plugin_subprocesses():
        plat = detect_platform()
        raise UnsupportedPlatformError(
            f"{operation} плагинов недоступно на платформе {plat}: shell и внешние процессы отключены."
        )


def find_executable(name: str) -> str | None:
    return shutil.which(name)


def plugin_popen_kwargs(*, isolate: bool = True, memory_limit_mb: int | None = 512,
                        nofile_limit: int | None = 64) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        if isolate:
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return kwargs
    if isolate:
        kwargs["start_new_session"] = True
    if memory_limit_mb or nofile_limit:
        def _limits() -> None:
            try:
                import resource
                if memory_limit_mb:
                    limit = int(memory_limit_mb) * 1024 * 1024
                    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
                if nofile_limit:
                    nofile = int(nofile_limit)
                    resource.setrlimit(resource.RLIMIT_NOFILE, (nofile, nofile))
            except Exception:
                pass
        kwargs["preexec_fn"] = _limits
    return kwargs


def pid_is_running(pid: int) -> bool:
    if pid is None or int(pid) <= 1:
        return False
    pid = int(pid)
    if pid == os.getpid():
        return False
    if os.name == "nt":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # SYNCHRONIZE
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def kill_pid_tree(pid: int, *, timeout: float = 2.0) -> None:
    """Terminate a process group/tree by PID (used to reap orphaned plugin runtimes)."""
    pid = int(pid or 0)
    if pid <= 1 or pid == os.getpid():
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           capture_output=True, timeout=timeout)
        except Exception:
            pass
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except Exception:
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
    deadline = time.monotonic() + max(0.2, float(timeout))
    while time.monotonic() < deadline and pid_is_running(pid):
        time.sleep(0.05)


def kill_process_tree(proc: subprocess.Popen | None, *, timeout: float = 2.0) -> None:
    """Forcefully terminate a process and its children without blocking indefinitely."""
    if proc is None:
        return
    if proc.poll() is None:
        if os.name == "nt":
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    try:
        proc.wait(timeout=timeout)
    except Exception:
        pass


def run_plugin_command(argv: list[str] | tuple[str, ...], *, timeout: float = 30.0,
                       input_text: str | None = None, cwd: str | Path | None = None,
                       env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run a process without shell; on timeout kill the whole process tree before reaping."""
    ensure_plugin_subprocess_allowed()
    if not isinstance(argv, (list, tuple)) or not argv:
        raise ValueError("Команда должна быть непустым списком аргументов")
    cmd = [str(arg) for arg in argv]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        **plugin_popen_kwargs(isolate=True, memory_limit_mb=None, nofile_limit=None),
    )
    try:
        out, err = proc.communicate(input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc, timeout=2.0)
        try:
            out, err = proc.communicate(timeout=2.0)
        except Exception:
            out, err = "", ""
        raise subprocess.TimeoutExpired(cmd, timeout, output=out or "", stderr=err or "") from None
    return subprocess.CompletedProcess(cmd, proc.returncode, out or "", err or "")


def _quote_ps(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


class PlatformAdapter:
    def __init__(self, system: str | None = None):
        self.system = (system or detect_platform()).lower()

    @property
    def supports_shell(self) -> bool:
        return self.system in {"linux", "windows"}

    @property
    def supports_service_control(self) -> bool:
        return self.system in {"linux", "windows"}

    @property
    def package_manager(self) -> str | None:
        if self.system == "windows":
            return "winget" if shutil.which("winget") else None
        if self.system == "linux":
            for name in ("pacman", "apt-get", "dnf", "zypper"):
                if shutil.which(name):
                    return name
        return None

    def capabilities(self) -> dict:
        if self.system == "android":
            return {
                "platform": "android",
                "shell": False,
                "service_control": False,
                "package_manager": False,
                "files": "app-private storage and user-selected documents only",
                "web_search": True,
                "note": "For computer system tasks, connect to the Jarvis Core running on the PC.",
            }
        if self.system == "windows":
            return {
                "platform": "windows",
                "shell": "PowerShell",
                "service_control": "Windows Services (permissions apply)",
                "package_manager": self.package_manager or "unavailable",
                "files": "JarvisWorkspace and configured project directory",
                "web_search": True,
            }
        if self.system == "linux":
            return {
                "platform": "linux",
                "shell": "Bash (or sh fallback)",
                "service_control": "systemd user services",
                "package_manager": self.package_manager or "unavailable",
                "files": "JarvisWorkspace and configured project directory",
                "web_search": True,
            }
        return {
            "platform": self.system,
            "shell": False,
            "service_control": False,
            "package_manager": False,
            "files": "available workspace only",
            "web_search": True,
            "note": "This platform is not currently supported by Jarvis system tools.",
        }

    def system_instructions(self) -> str:
        caps = self.capabilities()
        if self.system == "android":
            return (
                "ТЕКУЩАЯ ПЛАТФОРМА: ANDROID. Доступны файловые операции только в хранилище "
                "приложения и через явно выбранные пользователем документы, а также Web Search. "
                "НЕ вызывай bash/run_command, service_control или package_manager: на Android "
                "они недоступны. Для управления компьютером попроси подключиться к Jarvis Core "
                "на ПК. Не предлагай root, adb shell или обход песочницы."
            )
        if self.system == "windows":
            return (
                "ТЕКУЩАЯ ПЛАТФОРМА: WINDOWS. Команды выполняются в PowerShell, не в Bash. "
                "Для списка файлов предпочитай list_files; если нужна команда, используй "
                "Get-ChildItem или dir. Для служб используй service_control (Windows Services), "
                "для пакетов — package_manager (winget, если установлен). Не используй systemctl, "
                "pacman, apt или sudo. Изменения системных служб и установка/удаление пакетов "
                "требуют отдельного подтверждения."
            )
        if self.system == "linux":
            return (
                "ТЕКУЩАЯ ПЛАТФОРМА: LINUX. Команды выполняются в Bash. Для списка файлов "
                "предпочитай list_files; для команд используй ls, а не dir. Для служб используй "
                "service_control (systemd user services), для пакетов — package_manager "
                "(обнаруженный менеджер, например pacman на Arch). Не используй PowerShell, "
                "Get-Service или winget. Изменения системных служб и установка/удаление "
                "пакетов требуют отдельного подтверждения."
            )
        return "Текущая платформа не поддерживается системными инструментами Jarvis."

    def open_browser_tab(self, url: str) -> bool:
        """Open a validated HTTP(S) URL in the default desktop browser."""
        if self.system not in {"linux", "windows"}:
            raise UnsupportedPlatformError(
                f"Открытие браузера не поддерживается на платформе {self.system}."
            )
        parsed = urlsplit(str(url or "").strip())
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or any(ord(char) < 32 or char.isspace() for char in str(url))
        ):
            raise ValueError("Разрешены только корректные HTTP(S)-адреса без логина и пароля.")
        return bool(webbrowser.open_new_tab(parsed.geturl()))

    def normalize_command(self, command: str) -> str:
        """Translate common directory/file aliases to the native shell."""
        command = str(command or "").strip()
        if not command:
            return command
        if self.system == "linux":
            # dir is a GNU coreutils command, but `ls` is Jarvis' canonical listing command.
            if re.match(r"^dir(?=\s|$)", command, flags=re.IGNORECASE):
                return re.sub(r"^dir(?=\s|$)", "ls", command, count=1, flags=re.IGNORECASE)
            return command
        if self.system == "windows":
            # Convert familiar Unix aliases into PowerShell-native commands.
            match = re.fullmatch(r"(?:ls|dir)(?:\s+(.*))?", command, flags=re.IGNORECASE)
            if match:
                tail = (match.group(1) or "").strip()
                tokens = tail.split() if tail else []
                force = any(t in {"-a", "-A", "-la", "-al", "-all", "/a"} for t in tokens)
                paths = [t for t in tokens if not t.startswith("-") and t.lower() != "/a"]
                cmd = "Get-ChildItem"
                if force:
                    cmd += " -Force"
                if paths:
                    cmd += " -LiteralPath " + _quote_ps(" ".join(paths))
                return cmd
            if re.fullmatch(r"pwd", command, re.IGNORECASE):
                return "(Get-Location).Path"
            if re.match(r"^cat\s+", command, re.IGNORECASE):
                path = command.split(None, 1)[1]
                return "Get-Content -LiteralPath " + _quote_ps(path) + " -Raw"
            if re.fullmatch(r"clear", command, re.IGNORECASE):
                return "Clear-Host"
            return command
        return command

    def shell_argv(self, command: str) -> list[str]:
        if self.system == "windows":
            powershell = shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"
            return [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
        if self.system == "linux":
            bash = shutil.which("bash")
            if bash:
                return [bash, "-lc", command]
            sh = shutil.which("sh")
            if sh:
                return [sh, "-lc", command]
        if self.system == "android":
            raise UnsupportedPlatformError("На Android произвольный shell отключён.")
        raise UnsupportedPlatformError(f"Shell не поддерживается на платформе {self.system}.")

    def is_safe_readonly_command(self, command: str) -> bool:
        """Small allowlist for commands that do not modify system state."""
        command = self.normalize_command(command)
        if not command or re.search(r"[;&|<>`\n\r]", command):
            return False
        lowered = command.strip().lower()
        if self.system == "windows":
            # PowerShell commands and common CMD aliases.
            allowed = (
                r"^(get-childitem|dir|ls)(\s+[^;&|<>`]*)?$",
                r"^\(get-location\)\.path$",
                r"^get-location$|^pwd$",
                r"^get-date$|^date$",
                r"^whoami(\.exe)?$",
                r"^hostname(\.exe)?$",
                r"^get-service(\s+-name\s+['\"\w.*? -]+)?$",
                r"^get-process(\s+['\"\w.-]+)?$",
                r"^get-content\s+-literalpath\s+['\"].+['\"](\s+-raw)?$",
                r"^systeminfo(\.exe)?$",
                r"^ipconfig(\.exe)?(\s+/all)?$",
            )
            return any(re.fullmatch(p, lowered, re.IGNORECASE) for p in allowed)
        if self.system == "linux":
            try:
                import shlex
                parts = shlex.split(command)
            except ValueError:
                return False
            if not parts:
                return False
            first = parts[0]
            simple = {"pwd", "whoami", "uname", "date", "uptime", "free", "df", "hostname", "nproc"}
            if first in simple and len(parts) == 1:
                return True
            if first == "ls":
                return all(not x.startswith("/") and ".." not in Path(x).parts for x in parts[1:])
            if first in {"cat", "head", "tail"} and len(parts) >= 2:
                try:
                    for raw in parts[1:]:
                        if raw.startswith("-"):
                            continue
                        resolve = Path(raw).expanduser().resolve()
                        home_roots = [Path.home() / "JarvisWorkspace", Path.home() / "desktop-ai-buddy"]
                        if not any(resolve == root.resolve() or resolve.is_relative_to(root.resolve()) for root in home_roots if root.exists()):
                            return False
                    return True
                except (OSError, ValueError):
                    return False
            # Only harmless flags: options like --output=FILE or -c key=value can
            # write files or run external commands and must require approval.
            safe_git_flags = {"-s", "--short", "--porcelain", "--oneline", "--stat", "--name-only"}
            if (first == "git" and len(parts) > 1 and parts[1] in {
                "status", "diff", "log", "branch", "show", "rev-parse", "ls-files"
            } and all(not part.startswith("-") or part in safe_git_flags for part in parts[2:])
              and all("=" not in part for part in parts[2:])):
                return True
            if parts[:2] in (["pacman", "-Q"], ["yay", "-Q"]):
                return True
            if parts[:2] == ["systemctl", "--user"] and len(parts) >= 3 and parts[2] in {
                "status", "is-active", "show", "list-units"
            }:
                return True
        return False


PLATFORM = PlatformAdapter()
