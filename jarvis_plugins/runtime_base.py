from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .manifest import PluginManifest


@dataclass
class PluginContext:
    plugin_id: str
    manifest: PluginManifest
    install_dir: Path
    data_dir: Path
    permissions: set[str]
    config: dict[str, Any] = field(default_factory=dict)
    host_api: Any = None  # JarvisHostAPI


@dataclass
class RuntimeResult:
    ok: bool
    message: str = ""
    output: str = ""
    error: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    exit_code: int | None = None


class PluginRuntime:
    name = "base"
    is_persistent = False
    logs_live = False

    def is_available(self) -> tuple[bool, str]:
        raise NotImplementedError

    def is_running(self, plugin_id: str) -> bool:
        return False

    def run(self, context: PluginContext, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        raise NotImplementedError

    def start(self, context: PluginContext, *, payload: dict[str, Any] | None = None,
              timeout: float = 30.0) -> RuntimeResult:
        return self.run(context, event="load", payload=payload, timeout=timeout)

    def stop(self, context: PluginContext | str, *, timeout: float = 5.0) -> RuntimeResult:
        return RuntimeResult(True, message="Остановлен")

    def restart(self, context: PluginContext, *, payload: dict[str, Any] | None = None,
                timeout: float = 30.0) -> RuntimeResult:
        self.stop(context, timeout=min(5.0, timeout))
        return self.start(context, payload=payload, timeout=timeout)

    def stop_all(self, *, timeout: float = 5.0) -> None:
        return None

    def kill_all(self) -> None:
        return None


class RunningPlugin:
    def __init__(self, plugin_id: str, manifest: PluginManifest, runtime: PluginRuntime, context: PluginContext):
        self.plugin_id = plugin_id
        self.manifest = manifest
        self.runtime = runtime
        self.context = context
        self.started_at = time.time()
        self.status = "starting"  # starting|running|stopped|error
        self.last_error = ""
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.output_lines: list[str] = []
        self.max_output_lines = 500

    def add_output(self, line: str) -> None:
        line = str(line).rstrip("\n")
        if not line:
            return
        self.output_lines.append(line)
        if len(self.output_lines) > self.max_output_lines:
            del self.output_lines[: len(self.output_lines) - self.max_output_lines]
