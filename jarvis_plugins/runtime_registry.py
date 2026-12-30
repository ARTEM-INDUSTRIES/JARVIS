from __future__ import annotations

from dataclasses import dataclass

from .runtime_base import PluginRuntime
from .runtime_lua import LuaRuntime
from .runtime_process import NodeRuntime, PythonRuntime, RubyRuntime
from .runtime_process import WasmRuntime


@dataclass
class RuntimeInfo:
    name: str
    title: str
    available: bool
    detail: str
    builtin: bool = True
    supports_host_api: bool = False
    install_hint: str = ""


class RuntimeRegistry:
    def __init__(self):
        self._runtimes: dict[str, PluginRuntime] = {
            "lua": LuaRuntime(),
            "python": PythonRuntime(),
            "node": NodeRuntime(),
            "ruby": RubyRuntime(),
            "wasm": WasmRuntime(),
        }
        self._titles = {
            "lua": "Lua 5.4+",
            "python": "Python 3.x",
            "node": "Node.js",
            "ruby": "Ruby 3.x",
            "wasm": "WebAssembly",
        }
        self._hints = {
            "lua": "Установите Lua 5.4+ (5.4 или 5.5) через системный пакетный менеджер (например pacman -S lua).",
            "python": "Установите Python 3.x с python.org или через пакетный менеджер ОС.",
            "node": "Установите Node.js LTS с nodejs.org или через пакетный менеджер ОС.",
            "ruby": "Установите Ruby 3.x с ruby-lang.org или через пакетный менеджер ОС.",
            "wasm": "Установите wasmtime (рекомендуется) или wasmer.",
        }

    def get(self, name: str) -> PluginRuntime | None:
        return self._runtimes.get(name)

    def list(self) -> list[RuntimeInfo]:
        infos: list[RuntimeInfo] = []
        for name, runtime in self._runtimes.items():
            ok, detail = runtime.is_available()
            infos.append(
                RuntimeInfo(
                    name=name,
                    title=self._titles.get(name, name),
                    available=ok,
                    detail=detail,
                    builtin=True,
                    supports_host_api=(name == "lua"),
                    install_hint="" if ok else self._hints.get(name, ""),
                )
            )
        return infos

    def ensure_available(self, name: str) -> tuple[bool, str]:
        runtime = self.get(name)
        if not runtime:
            return False, f"Неизвестный runtime: {name}"
        return runtime.is_available()
