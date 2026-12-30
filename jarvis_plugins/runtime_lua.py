from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from platform_adapter import (
    find_executable,
    kill_process_tree,
    plugin_popen_kwargs,
    run_plugin_command,
    supports_plugin_subprocesses,
)

from .runtime_base import PluginContext, PluginRuntime, RuntimeResult


LUA_SHIM = r'''
-- Jarvis Lua sandbox shim.
-- Communicates with host over stdin/stdout using line-delimited JSON.

local json = {}
local os_getenv = os.getenv
local os_exit = os.exit
local raw_loadfile = loadfile
local io_stdin = io.stdin
local io_stdout = io.stdout

local function json_escape(s)
  s = tostring(s)
  s = s:gsub('\\', '\\\\')
  s = s:gsub('"', '\\"')
  s = s:gsub('\n', '\\n')
  s = s:gsub('\r', '\\r')
  s = s:gsub('\t', '\\t')
  return '"' .. s .. '"'
end

local function encode(v)
  local t = type(v)
  if t == 'nil' then return 'null' end
  if t == 'boolean' then return v and 'true' or 'false' end
  if t == 'number' then
    if v ~= v or v == math.huge or v == -math.huge then return 'null' end
    return tostring(v)
  end
  if t == 'string' then return json_escape(v) end
  if t == 'table' then
    -- array?
    local isArray = true
    local n = 0
    for k, _ in pairs(v) do
      n = n + 1
      if type(k) ~= 'number' or k < 1 or math.floor(k) ~= k then isArray = false break end
    end
    if isArray then
      local maxn = 0
      for k,_ in pairs(v) do if k > maxn then maxn = k end end
      if maxn ~= n then isArray = false end
    end
    if isArray then
      local out = {}
      for i=1,#v do out[#out+1] = encode(v[i]) end
      return '[' .. table.concat(out, ',') .. ']'
    else
      local out = {}
      for k, val in pairs(v) do
        if type(k) == 'string' or type(k) == 'number' then
          out[#out+1] = json_escape(tostring(k)) .. ':' .. encode(val)
        end
      end
      return '{' .. table.concat(out, ',') .. '}'
    end
  end
  return json_escape(tostring(v))
end

local function decode_err(msg) return nil, msg end

local function skip_ws(s, i)
  while i <= #s do
    local c = s:sub(i,i)
    if c == ' ' or c == '\n' or c == '\r' or c == '\t' then i = i + 1 else break end
  end
  return i
end

local parse_value

local function parse_string(s, i)
  i = i + 1
  local out = {}
  while i <= #s do
    local c = s:sub(i,i)
    if c == '"' then return table.concat(out), i + 1 end
    if c == '\\' then
      local n = s:sub(i+1,i+1)
      if n == '"' or n == '\\' or n == '/' then out[#out+1] = n; i = i + 2
      elseif n == 'n' then out[#out+1] = '\n'; i = i + 2
      elseif n == 'r' then out[#out+1] = '\r'; i = i + 2
      elseif n == 't' then out[#out+1] = '\t'; i = i + 2
      elseif n == 'u' then
        local hex = s:sub(i+2, i+5)
        if not hex:match('^[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]$') then return decode_err('bad unicode escape') end
        local cp = tonumber(hex, 16)
        if cp < 0x80 then out[#out+1] = string.char(cp)
        elseif cp < 0x800 then
          out[#out+1] = string.char(0xC0 + math.floor(cp/64), 0x80 + (cp % 64))
        else
          out[#out+1] = string.char(0xE0 + math.floor(cp/4096), 0x80 + (math.floor(cp/64) % 64), 0x80 + (cp % 64))
        end
        i = i + 6
      else return decode_err('bad escape') end
    else
      out[#out+1] = c; i = i + 1
    end
  end
  return decode_err('unterminated string')
end

local function parse_number(s, i)
  local j = i
  if s:sub(j,j) == '-' then j = j + 1 end
  while j <= #s and s:sub(j,j):match('[0-9]') do j = j + 1 end
  if j <= #s and s:sub(j,j) == '.' then j = j + 1; while j <= #s and s:sub(j,j):match('[0-9]') do j = j + 1 end end
  if j <= #s and s:sub(j,j):match('[eE]') then
    j = j + 1
    if j <= #s and s:sub(j,j):match('[%+%-]') then j = j + 1 end
    while j <= #s and s:sub(j,j):match('[0-9]') do j = j + 1 end
  end
  local num = tonumber(s:sub(i, j-1))
  if num == nil then return decode_err('bad number') end
  return num, j
end

local function parse_array(s, i)
  local arr = {}
  i = skip_ws(s, i + 1)
  if s:sub(i,i) == ']' then return arr, i + 1 end
  while true do
    local v; v, i = parse_value(s, i)
    if i == nil then return nil, v end
    arr[#arr+1] = v
    i = skip_ws(s, i)
    local c = s:sub(i,i)
    if c == ',' then i = skip_ws(s, i + 1)
    elseif c == ']' then return arr, i + 1
    else return decode_err('bad array') end
  end
end

local function parse_object(s, i)
  local obj = {}
  i = skip_ws(s, i + 1)
  if s:sub(i,i) == '}' then return obj, i + 1 end
  while true do
    if s:sub(i,i) ~= '"' then return decode_err('expected string key') end
    local k; k, i = parse_string(s, i)
    if i == nil then return nil, k end
    i = skip_ws(s, i)
    if s:sub(i,i) ~= ':' then return decode_err('expected colon') end
    i = skip_ws(s, i + 1)
    local v; v, i = parse_value(s, i)
    if i == nil then return nil, v end
    obj[k] = v
    i = skip_ws(s, i)
    local c = s:sub(i,i)
    if c == ',' then i = skip_ws(s, i + 1)
    elseif c == '}' then return obj, i + 1
    else return decode_err('bad object') end
  end
end

parse_value = function(s, i)
  i = skip_ws(s, i)
  local c = s:sub(i,i)
  if c == '"' then return parse_string(s, i) end
  if c == '{' then return parse_object(s, i) end
  if c == '[' then return parse_array(s, i) end
  if c == '-' or c:match('[0-9]') then return parse_number(s, i) end
  if s:sub(i, i+3) == 'true' then return true, i + 4 end
  if s:sub(i, i+4) == 'false' then return false, i + 5 end
  if s:sub(i, i+3) == 'null' then return nil, i + 4 end
  return decode_err('unexpected char: ' .. tostring(c))
end

function json.decode(s)
  local v, i = parse_value(s, 1)
  if i == nil then return nil, v end
  return v
end

function json.encode(v) return encode(v) end

local function send(msg)
  io_stdout:write(json.encode(msg) .. "\n")
  io_stdout:flush()
end

local function recv()
  local line = io_stdin:read("*l")
  if not line then return nil end
  local obj, err = json.decode(line)
  if obj == nil and err then return {type='error', error=err} end
  return obj
end

local function rpc_call(method, params)
  send({type='call', method=method, params=params or {}})
  while true do
    local msg = recv()
    if not msg then error("Jarvis host disconnected") end
    if msg.type == 'result' then
      return msg.value
    elseif msg.type == 'error' then
      error(tostring(msg.error or 'host error'))
    elseif msg.type == 'event' then
      -- ignore unsolicited events in sync mode
    else
      error("Unexpected host message: " .. tostring(msg.type))
    end
  end
end

-- Sandbox: remove dangerous globals (local os_getenv/os_exit/raw_loadfile/io_* captured above)
os.execute = nil
os.exit = nil
os.remove = nil
os.rename = nil
os.tmpname = nil
os.getenv = nil
os.setlocale = nil
io = nil
loadfile = nil
dofile = nil
package.loadlib = nil
package.cpath = ''
debug = nil
package.loaded.debug = nil

local jarvis = {}
jarvis._ctx = {}

jarvis.log = {}
jarvis.log.write = function(level, msg)
  rpc_call('log.write', {level=tostring(level), message=tostring(msg)})
end
jarvis.log.info = function(msg) jarvis.log.write('info', msg) end
jarvis.log.warn = function(msg) jarvis.log.write('warn', msg) end
jarvis.log.error = function(msg) jarvis.log.write('error', msg) end
jarvis.log.debug = function(msg) jarvis.log.write('debug', msg) end

jarvis.ui = {}
function jarvis.ui.show(message, opts)
  return rpc_call('ui.show', {message=tostring(message), opts=opts or {}})
end
function jarvis.ui.notify(title, message)
  return rpc_call('ui.notify', {title=tostring(title or ''), message=tostring(message or '')})
end

jarvis.voice = {}
function jarvis.voice.speak(text)
  return rpc_call('voice.speak', {text=tostring(text or '')})
end

jarvis.command = {}
function jarvis.command.register(name, description)
  return rpc_call('command.register', {name=tostring(name), description=tostring(description or '')})
end
function jarvis.command.invoke(name, args)
  return rpc_call('command.invoke', {command=tostring(name or ''), args=tostring(args or '')})
end

jarvis.job = {}
function jarvis.job.run(command, timeout)
  return rpc_call('job.run', {command=command, timeout=tonumber(timeout) or 30})
end

function jarvis.terminate(reason)
  error('__PLUGIN_TERMINATE__: ' .. tostring(reason or ''), 0)
end

function jarvis.shutdown()
  return rpc_call('shutdown', {})
end

jarvis.storage = {}
function jarvis.storage.get(key, default)
  return rpc_call('storage.get', {key=tostring(key), default=default})
end
function jarvis.storage.set(key, value)
  return rpc_call('storage.set', {key=tostring(key), value=value})
end

jarvis.fs = {}
function jarvis.fs.read(path)
  return rpc_call('file.read', {path=tostring(path)})
end
function jarvis.fs.write(path, content)
  return rpc_call('file.write', {path=tostring(path), content=tostring(content)})
end
function jarvis.fs.list(path)
  return rpc_call('file.list', {path=tostring(path or '.')})
end

jarvis.events = {}
function jarvis.events.emit(name, data)
  return rpc_call('event.emit', {name=tostring(name), data=data or {}})
end
function jarvis.events.subscribe(name)
  return rpc_call('event.subscribe', {name=tostring(name or '')})
end

function jarvis.panel(spec)
  return rpc_call('ui.panel', {panel=spec or {}})
end

jarvis.network = {}
function jarvis.network.get(url, headers)
  return rpc_call('network.get', {url=tostring(url), headers=headers or {}})
end

function jarvis.sleep(ms)
  rpc_call('runtime.sleep', {ms=tonumber(ms) or 0})
end

_G.jarvis = jarvis

-- load entry
local entry = os_getenv('JARVIS_PLUGIN_ENTRY')
local plugin_dir = os_getenv('JARVIS_PLUGIN_DIR')
if plugin_dir then
  package.path = plugin_dir .. '/?.lua;' .. plugin_dir .. '/?/init.lua'
else
  package.path = ''
end

local ok, err = pcall(function()
  if not entry then error('JARVIS_PLUGIN_ENTRY not set') end
  local chunk, load_err = raw_loadfile(entry)
  if not chunk then error(load_err) end
  chunk()
end)

if not ok then
  if tostring(err):find('__PLUGIN_TERMINATE__', 1, true) then
    send({type='bye'})
    os_exit(0)
  end
  send({type='fatal', error=tostring(err)})
  os_exit(1)
end

send({type='ready'})

-- event loop
local unloaded = false
while true do
  local msg = recv()
  if not msg then break end
  if msg.type == 'event' then
    local name = msg.name
    local payload = msg.payload or {}
    local handler = nil
    if name == 'load' then handler = _G.on_load
    elseif name == 'command' then handler = _G.on_command
    elseif name == 'unload' then handler = _G.on_unload; unloaded = true
    elseif name == 'voice' then handler = _G.on_voice
    elseif name == 'tick' then handler = _G.on_tick
    else handler = _G['on_' .. tostring(name)] end

    if type(handler) == 'function' then
      local ok2, res = pcall(handler, payload)
      if ok2 then
        send({type='event_result', id=msg.id, ok=true, value=res})
      elseif tostring(res):find('__PLUGIN_TERMINATE__', 1, true) then
        send({type='event_result', id=msg.id, ok=true, value={terminated=true}})
      else
        send({type='event_result', id=msg.id, ok=false, error=tostring(res)})
      end
    else
      send({type='event_result', id=msg.id, ok=true, value=nil, ignored=true})
    end
  elseif msg.type == 'shutdown' then
    local handler = _G.on_unload
    if not unloaded and type(handler) == 'function' then pcall(handler, {}) end
    send({type='bye'})
    break
  end
end
'''


class LuaRuntime(PluginRuntime):
    name = "lua"

    def __init__(self):
        self._lua_bin: str | None = None
        self._lua_detail: str = ""

    def _probe_lua(self, path: str) -> tuple[str, tuple[int, int] | None]:
        try:
            r = run_plugin_command([path, "-v"], timeout=3)
        except Exception:
            return "", None
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        first = lines[0] if lines else ""
        m = re.search(r"\bLua\s+(\d+)\.(\d+)(?:\.\d+)?", first)
        if not m:
            return first, None
        return first, (int(m.group(1)), int(m.group(2)))

    def _find_lua(self) -> str | None:
        if not supports_plugin_subprocesses():
            return None
        if self._lua_bin and Path(self._lua_bin).is_file():
            return self._lua_bin
        self._lua_bin = None
        self._lua_detail = ""
        for candidate in ("lua5.4", "lua54", "lua", "lua5.5"):
            path = find_executable(candidate)
            if not path:
                continue
            first, ver = self._probe_lua(path)
            if ver and ver[0] == 5 and ver[1] >= 4:
                self._lua_bin = path
                self._lua_detail = f"{first} ({path})"
                return path
        return None

    def is_available(self) -> tuple[bool, str]:
        if not supports_plugin_subprocesses():
            return False, "Lua через внешний процесс недоступен на этой платформе (Android/неподдерживаемая ОС)"
        path = self._find_lua()
        if not path:
            return False, "Lua 5.4+ не найден в системе"
        return True, (self._lua_detail or f"{path} ({path})")

    def run(self, context: PluginContext, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        if not supports_plugin_subprocesses():
            return RuntimeResult(False, error="Lua runtime недоступен на этой платформе: запуск внешних процессов отключён")
        lua = self._find_lua()
        if not lua:
            return RuntimeResult(False, error="Lua 5.4+ не найден в системе")

        install_root = context.install_dir.resolve()
        entry = (install_root / context.manifest.entry).resolve()
        if not (entry == install_root or install_root in entry.parents) or not entry.is_file():
            return RuntimeResult(False, error=f"Entry не найден или выходит за пределы каталога плагина: {context.manifest.entry}")

        try:
            with tempfile.NamedTemporaryFile("w", suffix=".lua", prefix="jarvis_shim_", delete=False, encoding="utf-8") as f:
                f.write(LUA_SHIM)
                shim_path = Path(f.name)
        except OSError as exc:
            return RuntimeResult(False, error=f"Не удалось создать временный Lua shim: {exc}")

        env = os.environ.copy()
        env["JARVIS_PLUGIN_ENTRY"] = str(entry)
        env["JARVIS_PLUGIN_DIR"] = str(install_root)
        env["JARVIS_PLUGIN_ID"] = context.plugin_id

        try:
            proc = subprocess.Popen(
                [lua, str(shim_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(install_root),
                env=env,
                **plugin_popen_kwargs(isolate=True, memory_limit_mb=512, nofile_limit=64),
            )
        except OSError as exc:
            shim_path.unlink(missing_ok=True)
            return RuntimeResult(False, error=f"Не удалось запустить Lua процесс: {exc}")

        stdout_q: queue.Queue[str | None] = queue.Queue()
        stderr_lines: list[str] = []
        output_lines: list[str] = []
        error_msgs: list[str] = []
        result_value: Any = None

        def read_stdout() -> None:
            try:
                if proc.stdout is not None:
                    for chunk in proc.stdout:
                        stdout_q.put(chunk)
            except Exception:
                pass
            finally:
                stdout_q.put(None)

        def read_stderr() -> None:
            try:
                if proc.stderr is not None:
                    for chunk in proc.stderr:
                        stderr_lines.append(chunk.rstrip("\r\n"))
            except Exception:
                pass

        t_out = threading.Thread(target=read_stdout, daemon=True)
        t_err = threading.Thread(target=read_stderr, daemon=True)
        t_out.start()
        t_err.start()

        host = context.host_api
        timeout_val = max(1.0, float(timeout))
        deadline = time.monotonic() + timeout_val

        def send(msg: dict[str, Any]) -> bool:
            try:
                if proc.stdin is None:
                    return False
                proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                return True
            except (BrokenPipeError, OSError, ValueError):
                return False

        state = "ready"
        timed_out = False
        got_event_result = False
        self_terminated = False
        graceful_deadline = 0.0

        try:
            while True:
                now = time.monotonic()
                if state != "closing" and now > deadline:
                    timed_out = True
                    label = "инициализации" if state == "ready" else "выполнения события"
                    error_msgs.append(f"Таймаут {label} Lua плагина ({timeout_val:g} с)")
                    break
                if state == "closing" and now > graceful_deadline:
                    break

                try:
                    line = stdout_q.get(timeout=0.1)
                except queue.Empty:
                    continue

                if line is None:
                    if state == "ready" and not self_terminated and not error_msgs:
                        detail = "\n".join(stderr_lines[-10:]).strip() or "Lua процесс завершился до инициализации"
                        error_msgs.append(detail)
                    elif state == "running":
                        detail = "\n".join(stderr_lines[-10:]).strip() or f"Lua процесс завершился (код {proc.returncode}) до ответа на событие"
                        error_msgs.append(detail)
                    break

                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    msg = json.loads(stripped)
                except json.JSONDecodeError:
                    output_lines.append(stripped)
                    continue
                if not isinstance(msg, dict):
                    output_lines.append(stripped)
                    continue

                mtype = msg.get("type")
                if mtype == "call":
                    method = str(msg.get("method") or "")
                    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                    try:
                        value = host.handle_call(context, method, params) if host else None
                        sent = send({"type": "result", "value": value})
                    except Exception as exc:
                        sent = send({"type": "error", "error": str(exc)})
                    if not sent and state != "closing":
                        error_msgs.append("Lua процесс закрыт во время ответа host API")
                        break
                elif mtype == "log":
                    output_lines.append(f"[{msg.get('level', 'info')}] {msg.get('message', '')}")
                elif mtype == "ready" and state == "ready":
                    if not send({"type": "event", "id": "1", "name": event, "payload": payload or {}}):
                        error_msgs.append("Не удалось отправить событие плагину (stdin закрыт)")
                        break
                    state = "running"
                elif mtype == "event_result" and state == "running":
                    got_event_result = True
                    if msg.get("ok"):
                        result_value = msg.get("value")
                    else:
                        error_msgs.append(str(msg.get("error") or "Ошибка выполнения события плагина"))
                    send({"type": "shutdown"})
                    state = "closing"
                    graceful_deadline = time.monotonic() + 1.5
                elif mtype == "fatal":
                    if state != "closing":
                        error_msgs.append(str(msg.get("error") or "fatal error"))
                    break
                elif mtype == "bye":
                    if state == "ready":
                        self_terminated = True
                    break
                else:
                    output_lines.append(stripped)
        finally:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            if not timed_out and (state == "closing" or self_terminated or (got_event_result and not error_msgs)):
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
            kill_process_tree(proc, timeout=2.0)
            for pipe in (proc.stdout, proc.stderr):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
            t_out.join(timeout=0.5)
            t_err.join(timeout=0.5)
            shim_path.unlink(missing_ok=True)

        ok = not error_msgs and not timed_out and (got_event_result or self_terminated)
        stderr_tail = "\n".join(stderr_lines[-30:]).strip()
        error_text = "\n".join(error_msgs).strip()
        if not ok and stderr_tail and stderr_tail not in error_text:
            error_text = (error_text + "\n[stderr]\n" + stderr_tail).strip()
        data = {"value": result_value}
        if stderr_tail:
            data["stderr"] = stderr_tail
        exit_code = 0 if ok else (proc.returncode if proc.returncode is not None else -1)
        return RuntimeResult(
            ok,
            message="ok" if ok else "",
            output="\n".join(output_lines),
            error="" if ok else (error_text or "Неизвестная ошибка Lua runtime"),
            data=data,
            exit_code=exit_code,
        )
