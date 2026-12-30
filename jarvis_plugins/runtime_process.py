from __future__ import annotations

import json
import os
import subprocess
from typing import Any

from platform_adapter import find_executable, run_plugin_command, supports_plugin_subprocesses

from .runtime_base import PluginContext, PluginRuntime, RuntimeResult


def _entry_path(context: PluginContext) -> tuple[Any, str | None]:
    install_root = context.install_dir.resolve()
    entry = (install_root / context.manifest.entry).resolve()
    if not (entry == install_root or install_root in entry.parents) or not entry.is_file():
        return None, f"Entry не найден или выходит за пределы каталога плагина: {context.manifest.entry}"
    return entry, None


class ProcessJsonRuntime(PluginRuntime):
    """Simple process runtime for non-Lua plugins.

    Contract (stdin JSON -> stdout JSON):
      {"event": "load"|"command"|"unload", "payload": {...}, "context": {...}}

    This is intentionally simple and safe-by-default (no host API bridge except context).
    It allows running Python/Node/Ruby scripts until deeper bridges are added.
    External processes are forbidden on Android (platform_adapter guard).
    """

    name = "process"
    command: list[str] = []
    version_args: list[str] = ["--version"]

    def _binary(self) -> str | None:
        if not supports_plugin_subprocesses() or not self.command:
            return None
        return find_executable(self.command[0])

    def is_available(self) -> tuple[bool, str]:
        if not supports_plugin_subprocesses():
            return False, f"{self.name}: внешние процессы отключены на этой платформе (Android/неподдерживаемая ОС)"
        binary = self._binary()
        if not binary:
            return False, f"{self.command[0]} не найден" if self.command else "runtime не настроен"
        try:
            r = run_plugin_command([binary] + self.version_args, timeout=3)
            out = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            return True, (out[0] if out else binary)
        except Exception as exc:
            return False, str(exc)

    def run(self, context: PluginContext, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        if not supports_plugin_subprocesses():
            return RuntimeResult(False, error=f"Runtime {self.name} недоступен: запуск внешних процессов отключён на этой платформе")
        binary = self._binary()
        if not binary:
            return RuntimeResult(False, error=f"Runtime {self.name} не найден")
        entry, entry_err = _entry_path(context)
        if entry_err:
            return RuntimeResult(False, error=entry_err)

        request = {
            "event": event,
            "payload": payload or {},
            "context": {
                "plugin_id": context.plugin_id,
                "name": context.manifest.name,
                "type": context.manifest.type,
                "permissions": sorted(context.permissions),
                "data_dir": str(context.data_dir),
            },
        }
        env = os.environ.copy()
        env["JARVIS_PLUGIN_ID"] = context.plugin_id
        env["JARVIS_PLUGIN_DIR"] = str(context.install_dir)
        env["JARVIS_PLUGIN_DATA_DIR"] = str(context.data_dir)

        cmd = [binary] + self.command[1:] + [str(entry)]
        try:
            proc = run_plugin_command(
                cmd,
                timeout=timeout,
                input_text=json.dumps(request, ensure_ascii=False),
                cwd=context.install_dir,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return RuntimeResult(False, error=f"Таймаут выполнения ({timeout}s); дерево процессов завершено")
        except Exception as exc:
            return RuntimeResult(False, error=str(exc))

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        data: dict[str, Any] = {}
        message = ""
        ok = proc.returncode == 0
        if stdout:
            try:
                parsed = json.loads(stdout)
                if isinstance(parsed, dict):
                    data = parsed
                    ok = bool(parsed.get("ok", ok))
                    message = str(parsed.get("message") or "")
                    if parsed.get("error"):
                        stderr = (stderr + "\n" + str(parsed.get("error"))).strip()
            except Exception:
                message = stdout[:2000]
        if proc.returncode != 0 and not stderr:
            stderr = f"Процесс завершился с кодом {proc.returncode}"
        return RuntimeResult(ok, message=message, output=stdout[:8000], error=stderr[:8000], data=data, exit_code=proc.returncode)


class PythonRuntime(ProcessJsonRuntime):
    name = "python"
    command = ["python3"]
    version_args = ["--version"]


class NodeRuntime(ProcessJsonRuntime):
    name = "node"
    command = ["node"]
    version_args = ["--version"]


class RubyRuntime(ProcessJsonRuntime):
    name = "ruby"
    command = ["ruby"]
    version_args = ["--version"]


class WasmRuntime(PluginRuntime):
    name = "wasm"

    def _runner(self) -> list[str] | None:
        if not supports_plugin_subprocesses():
            return None
        if find_executable("wasmtime"):
            return ["wasmtime"]
        if find_executable("wasmer"):
            return ["wasmer", "run"]
        return None

    def is_available(self) -> tuple[bool, str]:
        if not supports_plugin_subprocesses():
            return False, "WASM внешние процессы отключены на этой платформе"
        runner = self._runner()
        if not runner:
            return False, "Не найден wasmtime/wasmer"
        try:
            r = run_plugin_command(runner[:1] + ["--version"], timeout=3)
            lines = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            return True, (lines[0] if lines else runner[0])
        except Exception as exc:
            return False, str(exc)

    def run(self, context: PluginContext, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        if not supports_plugin_subprocesses():
            return RuntimeResult(False, error="WASM runtime недоступен: запуск внешних процессов отключён на этой платформе")
        runner = self._runner()
        if not runner:
            return RuntimeResult(False, error="WASM runtime не найден (установите wasmtime или wasmer)")
        entry, entry_err = _entry_path(context)
        if entry_err:
            return RuntimeResult(False, error=entry_err)
        # WASM contract: module receives JSON request in stdin and prints JSON response to stdout.
        req = json.dumps({"event": event, "payload": payload or {}, "plugin_id": context.plugin_id}, ensure_ascii=False)
        try:
            proc = run_plugin_command(runner + [str(entry)], input_text=req, timeout=timeout,
                                      cwd=context.install_dir)
        except subprocess.TimeoutExpired:
            return RuntimeResult(False, error=f"Таймаут выполнения ({timeout}s); дерево процессов завершено")
        except Exception as exc:
            return RuntimeResult(False, error=str(exc))
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        ok = proc.returncode == 0
        data = {}
        message = stdout[:2000]
        if stdout:
            try:
                parsed = json.loads(stdout)
                if isinstance(parsed, dict):
                    data = parsed
                    ok = bool(parsed.get("ok", ok))
                    message = str(parsed.get("message") or message)
            except Exception:
                pass
        return RuntimeResult(ok, message=message, output=stdout[:8000], error=stderr[:8000], data=data, exit_code=proc.returncode)
