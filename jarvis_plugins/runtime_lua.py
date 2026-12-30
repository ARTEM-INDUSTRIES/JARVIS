from __future__ import annotations

import atexit
import collections
import itertools
import json
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import weakref
from pathlib import Path
from typing import Any, Callable

from platform_adapter import (
    find_executable,
    kill_pid_tree,
    kill_process_tree,
    pid_is_running,
    plugin_popen_kwargs,
    run_plugin_command,
    supports_plugin_subprocesses,
)

from . import storage
from .runtime_base import PluginContext, PluginRuntime, RuntimeResult


def _clean_json(value: Any, depth: int = 0) -> Any:
    """Keep host->plugin payloads JSON-compliant (no NaN/Inf or non-serializable objects)."""
    if depth > 24:
        return str(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _clean_json(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean_json(v, depth + 1) for v in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


LUA_SHIM = r'''
-- Jarvis Lua sandbox shim.
-- Communicates with host over stdin/stdout using line-delimited JSON.

local json = {}
local os_getenv = os.getenv
local os_exit = os.exit
local raw_loadfile = loadfile
local io_stdin = io.stdin
local io_stdout = io.stdout
local base_load = load
local t_type = type
local t_tostring = tostring
local t_tonumber = tonumber
local t_pairs = pairs
local t_select = select
local t_concat = table.concat
local t_remove = table.remove
local t_sformat = string.format
local t_sbyte = string.byte

local function json_escape(s)
  s = t_tostring(s)
  s = s:gsub('\\', '\\\\')
  s = s:gsub('"', '\\"')
  s = s:gsub('\b', '\\b')
  s = s:gsub('\f', '\\f')
  s = s:gsub('\n', '\\n')
  s = s:gsub('\r', '\\r')
  s = s:gsub('\t', '\\t')
  s = s:gsub('[%z\1-\31]', function(c) return t_sformat('\\u%04x', t_sbyte(c)) end)
  return '"' .. s .. '"'
end

local function encode(v)
  local t = t_type(v)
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
      return '[' .. t_concat(out, ',') .. ']'
    else
      local out = {}
      for k, val in t_pairs(v) do
        if t_type(k) == 'string' or t_type(k) == 'number' then
          out[#out+1] = json_escape(t_tostring(k)) .. ':' .. encode(val)
        end
      end
      return '{' .. t_concat(out, ',') .. '}'
    end
  end
  return json_escape(t_tostring(v))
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

local call_seq = 0
local pending_events = {}
local function rpc_call(method, params)
  call_seq = call_seq + 1
  local call_id = 'c' .. t_tostring(call_seq)
  send({type='call', id=call_id, method=t_tostring(method), params=params or {}})
  while true do
    local msg = recv()
    if not msg then error('Jarvis host disconnected', 0) end
    if msg.type == 'result' then
      if msg.id == nil or msg.id == call_id then return msg.value end
    elseif msg.type == 'error' then
      if msg.id == nil or msg.id == call_id then error(t_tostring(msg.error or 'host error'), 0) end
    elseif msg.type == 'event' or msg.type == 'shutdown' then
      if #pending_events < 100 then pending_events[#pending_events + 1] = msg end
    else
      error('Unexpected host message: ' .. t_tostring(msg.type), 0)
    end
  end
end

-- Sandbox restrictions: this reduces exposed APIs, but is NOT a full security sandbox.
-- Local upvalues above are used by the shim itself and are hidden from plugin code.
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
package.searchpath = nil
debug = nil
package.loaded.debug = nil
load = function(ld, source, _mode, env)
  -- Only text chunks: never load precompiled Lua bytecode.
  return base_load(ld, source, 't', env)
end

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

-- Short, ergonomic SDK facade. Every method delegates to the permission-checked
-- Jarvis bridge above; this facade does not grant capabilities by itself.
local j = {}
function j:voice(text) return jarvis.voice.speak(text) end
function j:show(message, opts) return jarvis.ui.show(message, opts) end
function j:notify(title, message) return jarvis.ui.notify(title, message) end
function j:log(level, message) return jarvis.log.write(level or 'info', message or '') end
function j:command(name, args) return jarvis.command.invoke(name, args) end
function j:storage_get(key, default) return jarvis.storage.get(key, default) end
function j:storage_set(key, value) return jarvis.storage.set(key, value) end
function j:read_file(path) return jarvis.fs.read(path) end
function j:write_file(path, content) return jarvis.fs.write(path, content) end
function j:emit(name, data) return jarvis.events.emit(name, data) end
_G.j = j

-- Redirect plugin print() into structured log messages so stdout stays pure JSON-RPC framing.
_G.print = function(...)
  local n = t_select('#', ...)
  local parts = {}
  for i = 1, n do
    local ok_s, s = pcall(t_tostring, t_select(i, ...))
    parts[i] = ok_s and s or '<unprintable>'
  end
  send({type='log', level='print', message=t_concat(parts, '\t')})
end

-- load entry
local entry = os_getenv('JARVIS_PLUGIN_ENTRY')
local plugin_dir = os_getenv('JARVIS_PLUGIN_DIR')
local hooks = {}
local raw_hooks = os_getenv('JARVIS_PLUGIN_HOOKS')
if raw_hooks and raw_hooks ~= '' then
  local ok_h, decoded_h = pcall(json.decode, raw_hooks)
  if ok_h and t_type(decoded_h) == 'table' then hooks = decoded_h end
end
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
  if t_tostring(err):find('__PLUGIN_TERMINATE__', 1, true) then
    send({type='bye'})
    os_exit(0)
  end
  send({type='fatal', error=t_tostring(err)})
  os_exit(1)
end

send({type='ready'})

-- Persistent event loop: one process serves load -> many events -> unload/shutdown.
local unloaded = false
local function resolve_event_handler(name)
  local configured = hooks[name]
  if t_type(configured) == 'string' and configured ~= '' then
    return _G[configured]
  end
  local camel = name:gsub('_(%w)', function(c) return string.upper(c) end)
  local candidates = {
    'on' .. camel:sub(1,1):upper() .. camel:sub(2),
    'on_' .. name,
  }
  for _, candidate in ipairs(candidates) do
    if t_type(_G[candidate]) == 'function' then return _G[candidate] end
  end
  return nil
end

local function run_load_lifecycle(payload)
  local preload_fn = _G.preload
  local onload_fn = _G.onLoad

  -- New SDK contract: both hooks are mandatory and always run in this order.
  if t_type(preload_fn) == 'function' or t_type(onload_fn) == 'function' then
    if t_type(preload_fn) ~= 'function' then
      error('Lua SDK lifecycle error: required function preload() is missing', 0)
    end
    if t_type(onload_fn) ~= 'function' then
      error('Lua SDK lifecycle error: required function onLoad() is missing', 0)
    end
    local ok_pre, pre_result = pcall(preload_fn)
    if not ok_pre then error('preload() failed: ' .. t_tostring(pre_result), 0) end
    local ok_load, load_result = pcall(onload_fn)
    if not ok_load then error('onLoad() failed: ' .. t_tostring(load_result), 0) end
    return load_result
  end

  -- Backward compatibility for already-created plugins using the old hook.
  local legacy = _G.on_load
  if t_type(legacy) == 'function' then
    return legacy(payload)
  end
  error('Lua SDK lifecycle error: entry must define preload() and onLoad() (legacy on_load is accepted for compatibility)', 0)
end

local function handle_event(msg)
  local name = t_tostring(msg.name or '')
  local payload = msg.payload or {}
  if name == 'unload' then unloaded = true end

  local handler
  if name == 'load' then
    handler = function() return run_load_lifecycle(payload) end
  elseif name == 'unload' then
    handler = _G.onUnload
    if t_type(handler) ~= 'function' then handler = _G.on_unload end
  else
    handler = resolve_event_handler(name)
  end

  if t_type(handler) == 'function' then
    local ok2, res = pcall(handler, payload)
    if ok2 then
      send({type='event_result', id=msg.id, ok=true, value=res})
    elseif t_tostring(res):find('__PLUGIN_TERMINATE__', 1, true) then
      send({type='event_result', id=msg.id, ok=true, value={terminated=true}})
      send({type='bye'})
      os_exit(0)
    else
      send({type='event_result', id=msg.id, ok=false, error=t_tostring(res)})
    end
  else
    send({type='event_result', id=msg.id, ok=true, value=nil, ignored=true})
  end
end

while true do
  local msg = nil
  if #pending_events > 0 then msg = t_remove(pending_events, 1) end
  if not msg then msg = recv() end
  if not msg then break end
  if msg.type == 'event' then
    handle_event(msg)
  elseif msg.type == 'shutdown' then
    local handler = _G.onUnload
    if t_type(handler) ~= 'function' then handler = _G.on_unload end
    if not unloaded and t_type(handler) == 'function' then pcall(handler, {}) end
    unloaded = true
    send({type='bye'})
    break
  end
end
os_exit(0)
'''



class _LuaSession:
    """One live Lua child process serving events over line-delimited JSON-RPC."""

    def __init__(self, context: PluginContext, lua_bin: str,
                 on_exit: Callable[["_LuaSession", str, bool], None]):
        self.context = context
        self.plugin_id = context.plugin_id
        self.lua_bin = lua_bin
        self.on_exit = on_exit

        self.proc: subprocess.Popen | None = None
        self.shim_path: Path | None = None
        self.pid_file: Path = Path(context.data_dir) / "runtime.json"
        self.stdout_q: queue.Queue[str | None] = queue.Queue()
        self.stderr_lines: collections.deque[tuple[int, str]] = collections.deque(maxlen=200)
        self._stderr_seq = 0
        self.stderr_lock = threading.Lock()

        self.write_lock = threading.Lock()
        self.event_lock = threading.Lock()
        self.lock = threading.RLock()
        self._cleanup_lock = threading.Lock()
        self._cleaned = False
        self._exit_notified = False
        self._closed_event = threading.Event()

        self.open_event = threading.Event()
        self.state = "new"  # new|opening|ready|closed|crashed
        self.intentional_stop = False
        self.closed_reason = ""
        self.load_sent = False
        self.load_value: Any = None
        self._ids = itertools.count(1)
        self.t_out: threading.Thread | None = None
        self.t_err: threading.Thread | None = None

    # ---------------- basic state ----------------
    def is_alive(self) -> bool:
        return (
            self.state == "ready"
            and self.proc is not None
            and self.proc.poll() is None
            and not self._closed_event.is_set()
        )

    def mark_exit_notified(self) -> bool:
        with self.lock:
            if self._exit_notified:
                return False
            self._exit_notified = True
            return True

    def _notify_exit(self, reason: str, intentional: bool) -> None:
        try:
            self.on_exit(self, reason, intentional)
        except Exception:
            pass

    def _log(self, level: str, message: str) -> None:
        host = self.context.host_api
        cb = getattr(host, "log_callback", None) if host is not None else None
        if callable(cb):
            try:
                cb(self.plugin_id, level, message)
            except Exception:
                pass

    def _stderr_since(self, seq: int) -> str:
        with self.stderr_lock:
            return "\n".join(line for s, line in self.stderr_lines if s > seq).strip()

    def _stderr_tail(self, limit: int = 8) -> str:
        with self.stderr_lock:
            lines = [line for _, line in self.stderr_lines if line.strip()]
        return "\n".join(lines[-limit:]).strip()

    def send(self, msg: dict[str, Any]) -> bool:
        try:
            payload = json.dumps(_clean_json(msg), ensure_ascii=False, allow_nan=False) + "\n"
        except (TypeError, ValueError):
            return False
        with self.write_lock:
            try:
                if self.proc is None or self.proc.stdin is None:
                    return False
                self.proc.stdin.write(payload)
                self.proc.stdin.flush()
                return True
            except (BrokenPipeError, OSError, ValueError):
                return False

    # ---------------- process lifecycle ----------------
    def open(self, timeout: float) -> tuple[bool, str, str, bool]:
        """Spawn child, load entry and wait for 'ready'. Returns (ok, error, output, terminated)."""
        timeout_val = max(1.0, float(timeout))
        deadline = time.monotonic() + timeout_val
        context = self.context
        install_root = context.install_dir.resolve()
        entry = (install_root / context.manifest.entry).resolve()

        try:
            with tempfile.NamedTemporaryFile("w", suffix=".lua", prefix="jarvis_shim_", delete=False, encoding="utf-8") as f:
                f.write(LUA_SHIM)
                self.shim_path = Path(f.name)
        except OSError as exc:
            return False, f"Не удалось создать временный Lua shim: {exc}", "", False

        env = os.environ.copy()
        env["JARVIS_PLUGIN_ENTRY"] = str(entry)
        env["JARVIS_PLUGIN_DIR"] = str(install_root)
        env["JARVIS_PLUGIN_ID"] = context.plugin_id
        env["JARVIS_PLUGIN_HOOKS"] = json.dumps(context.manifest.hooks or {}, ensure_ascii=False)

        try:
            self.proc = subprocess.Popen(
                [self.lua_bin, str(self.shim_path)],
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
            if self.shim_path:
                self.shim_path.unlink(missing_ok=True)
            return False, f"Не удалось запустить Lua процесс: {exc}", "", False

        self._write_pid_file()

        def read_stdout() -> None:
            try:
                if self.proc is not None and self.proc.stdout is not None:
                    for chunk in self.proc.stdout:
                        self.stdout_q.put(chunk)
            except Exception:
                pass
            finally:
                self.stdout_q.put(None)
                self._on_stdout_eof()

        def read_stderr() -> None:
            try:
                if self.proc is not None and self.proc.stderr is not None:
                    for chunk in self.proc.stderr:
                        text = chunk.rstrip("\r\n")
                        with self.stderr_lock:
                            self._stderr_seq += 1
                            self.stderr_lines.append((self._stderr_seq, text))
                        if text.strip():
                            self._log("stderr", text)
            except Exception:
                pass

        self.t_out = threading.Thread(target=read_stdout, name=f"lua-out-{self.plugin_id}", daemon=True)
        self.t_err = threading.Thread(target=read_stderr, name=f"lua-err-{self.plugin_id}", daemon=True)
        self.t_out.start()
        self.t_err.start()

        output_lines: list[str] = []
        while True:
            now = time.monotonic()
            if now > deadline:
                reason = f"Таймаут инициализации Lua плагина ({timeout_val:g} с)"
                self.kill(reason, intentional=False)
                return False, reason, "\n".join(output_lines), False
            if self._closed_event.is_set() and self.intentional_stop:
                reason = self.closed_reason or "Запуск Lua плагина остановлен"
                self._cleanup_resources()
                self._notify_exit(reason, True)
                return False, reason, "\n".join(output_lines), False

            try:
                line = self.stdout_q.get(timeout=min(0.05, max(0.01, deadline - now)))
            except queue.Empty:
                continue

            if line is None:
                rc = self.proc.poll()
                stderr_tail = self._stderr_tail()
                if self.intentional_stop:
                    self._cleanup_resources()
                    self._notify_exit("", True)
                    return False, self.closed_reason or "Процесс остановлен", "\n".join(output_lines), False
                reason = f"Lua процесс завершился до инициализации (код {rc})"
                if stderr_tail:
                    reason = f"{reason}\n{stderr_tail}"
                self.state = "crashed"
                self.closed_reason = reason
                self._cleanup_resources()
                self._notify_exit(reason, False)
                return False, reason, "\n".join(output_lines), False

            kind, msg = self._handle_line(line, output_lines)
            if kind == "ready":
                if self._closed_event.is_set():
                    continue
                self.state = "ready"
                return True, "", "\n".join(output_lines), False
            if kind == "fatal":
                reason = str((msg or {}).get("error") or "fatal error при загрузке плагина")
                self.state = "crashed"
                self.closed_reason = reason
                self._cleanup_resources()
                self._notify_exit(reason, False)
                return False, reason, "\n".join(output_lines), False
            if kind == "bye":
                self.intentional_stop = True
                self.state = "closed"
                self._cleanup_resources()
                self._notify_exit("", True)
                return False, "", "\n".join(output_lines), True

    def _on_stdout_eof(self) -> None:
        with self.lock:
            if self._cleaned or self._exit_notified:
                return
            if self.intentional_stop or self.state == "closed":
                self.state = "closed"
                return
            rc = self.proc.poll() if self.proc is not None else None
            self.state = "crashed"
            stderr_tail = self._stderr_tail(5)
            reason = f"Lua процесс неожиданно завершился (код {rc})"
            if stderr_tail:
                reason = f"{reason}\n{stderr_tail}"
            self.closed_reason = reason
        self._cleanup_resources()
        self._notify_exit(reason, False)

    def _write_pid_file(self) -> None:
        try:
            if self.proc is None:
                return
            self.pid_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.pid_file.with_suffix(f".{os.getpid()}.{self.proc.pid}.tmp")
            tmp.write_text(json.dumps({
                "pid": self.proc.pid,
                "plugin_id": self.plugin_id,
                "started_at": time.time(),
                "shim": self.shim_path.name if self.shim_path else "",
            }, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.pid_file)
        except Exception:
            pass

    def _remove_pid_file(self) -> None:
        try:
            if not self.pid_file.exists():
                return
            data = json.loads(self.pid_file.read_text(encoding="utf-8"))
            if self.proc is not None and int(data.get("pid") or 0) != self.proc.pid:
                return
            self.pid_file.unlink(missing_ok=True)
        except Exception:
            pass

    def _cleanup_resources(self) -> None:
        # Never called while holding self.lock; idempotent and safe from reader threads.
        with self._cleanup_lock:
            if self._cleaned:
                return
            self._cleaned = True
            self._closed_event.set()
            proc = self.proc
            try:
                if proc is not None and proc.stdin is not None:
                    try:
                        proc.stdin.close()
                    except Exception:
                        pass
            except Exception:
                pass
            if proc is not None:
                kill_process_tree(proc, timeout=1.5)
            for t in (self.t_err, self.t_out):
                if t is not None and t is not threading.current_thread() and t.is_alive():
                    t.join(timeout=0.5)
            for pipe_name in ("stdout", "stderr"):
                pipe = getattr(proc, pipe_name, None) if proc is not None else None
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
            if self.shim_path is not None:
                try:
                    self.shim_path.unlink(missing_ok=True)
                except Exception:
                    pass
            self._remove_pid_file()

    def kill(self, reason: str, *, intentional: bool = False) -> None:
        self.intentional_stop = intentional
        self.closed_reason = reason
        self.state = "closed" if intentional else "crashed"
        self._cleanup_resources()
        self._notify_exit(reason, intentional)

    # ---------------- JSON-RPC / event dispatch ----------------
    def _handle_line(self, line: str, output_lines: list[str]) -> tuple[str, dict[str, Any] | None]:
        stripped = line.strip()
        if not stripped:
            return "other", None
        try:
            msg = json.loads(stripped)
        except json.JSONDecodeError:
            output_lines.append(stripped)
            self._log("info", stripped)
            return "other", None
        if not isinstance(msg, dict):
            output_lines.append(stripped)
            self._log("info", stripped)
            return "other", None

        mtype = msg.get("type")
        if mtype == "call":
            method = str(msg.get("method") or "")
            params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            call_id = msg.get("id")
            host = self.context.host_api
            try:
                value = host.handle_call(self.context, method, params) if host else None
                sent = self.send({"type": "result", "id": call_id, "value": value})
            except Exception as exc:
                sent = self.send({"type": "error", "id": call_id, "error": str(exc)})
            if not sent and not self._closed_event.is_set():
                return "fatal", {"error": "Lua процесс закрыт во время ответа host API"}
            return "other", None
        if mtype == "log":
            level = str(msg.get("level") or "info")
            text = str(msg.get("message") or "")
            if level == "print":
                output_lines.append(text)
                self._log("info", text)
            else:
                output_lines.append(f"[{level}] {text}")
                self._log(level if level in {"debug", "info", "warn", "error"} else "info", text)
            return "other", None
        if mtype in ("ready", "event_result", "fatal", "bye"):
            return str(mtype), msg
        return "other", None

    def _dispatch_locked(self, name: str, payload: dict[str, Any], deadline: float,
                         timeout_val: float) -> tuple[RuntimeResult, bool, bool]:
        """Send one event and wait for its matching event_result. Caller holds event_lock.

        Returns (result, timed_out, self_terminated). Does NOT kill the process itself;
        callers decide lifecycle policy on timeout/crash.
        """
        event_id = f"e{next(self._ids)}"
        output_lines: list[str] = []
        start_err = self._stderr_seq

        def make(ok: bool, error: str = "", value: Any = None, terminated: bool = False) -> RuntimeResult:
            out = "\n".join(output_lines)
            data: dict[str, Any] = {"value": value}
            stderr_text = self._stderr_since(start_err)
            if stderr_text:
                data["stderr"] = stderr_text
            rc = self.proc.returncode if (self.proc is not None and self.proc.returncode is not None) else -1
            return RuntimeResult(ok, message="ok" if ok else "", output=out, error=error,
                                 data=data, exit_code=0 if ok else rc)

        if not self.send({"type": "event", "id": event_id, "name": name, "payload": payload or {}}):
            stderr_tail = self._stderr_tail()
            err = "Не удалось отправить событие плагину (stdin закрыт)"
            if stderr_tail:
                err = f"{err}\n{stderr_tail}"
            return make(False, error=err), False, False

        while True:
            now = time.monotonic()
            if now > deadline:
                return make(False, error=f"Таймаут выполнения события '{name}' ({timeout_val:g} с)"), True, False
            if self._closed_event.is_set():
                if self.intentional_stop:
                    res = make(False, error=self.closed_reason or "Процесс остановлен")
                    res.data["stopped"] = True
                    return res, False, False
                return make(False, error=self.closed_reason or "Lua процесс завершился"), False, False

            try:
                line = self.stdout_q.get(timeout=min(0.05, max(0.01, deadline - now)))
            except queue.Empty:
                continue

            if line is None:
                if self.intentional_stop:
                    res = make(False, error="Процесс остановлен")
                    res.data["stopped"] = True
                    return res, False, False
                rc = self.proc.poll() if self.proc is not None else None
                stderr_tail = self._stderr_tail()
                reason = f"Lua процесс завершился (код {rc}) во время события '{name}'"
                if stderr_tail:
                    reason = f"{reason}\n{stderr_tail}"
                return make(False, error=reason), False, False

            kind, msg = self._handle_line(line, output_lines)
            if kind == "event_result" and msg is not None:
                mid = msg.get("id")
                if mid is not None and str(mid) != event_id:
                    continue
                if msg.get("ok"):
                    val = msg.get("value")
                    is_term = isinstance(val, dict) and bool(val.get("terminated"))
                    return make(True, value=val), False, is_term
                return make(False, error=str(msg.get("error") or "Ошибка выполнения события плагина")), False, False
            if kind == "fatal":
                return make(False, error=str((msg or {}).get("error") or "fatal error")), False, False
            if kind == "bye":
                return make(True, value={"terminated": True}), False, True

    def start_session(self, payload: dict[str, Any] | None, timeout: float) -> RuntimeResult:
        timeout_val = max(0.5, float(timeout))
        deadline = time.monotonic() + timeout_val
        if not self.event_lock.acquire(timeout=timeout_val):
            return RuntimeResult(False, error="Предыдущее событие Lua плагина ещё выполняется (таймаут очереди)", data={"busy": True})
        try:
            if not self.is_alive():
                return RuntimeResult(False, error=self.closed_reason or "Lua процесс не активен")
            if self.load_sent:
                return RuntimeResult(True, message="Плагин уже запущен", output="",
                                     data={"value": self.load_value, "already_running": True, "pid": self.proc.pid},
                                     exit_code=0)
            res, _timed_out, terminated = self._dispatch_locked("load", payload or {"action": "start"}, deadline, timeout_val)
            if self._closed_event.is_set() and self.intentional_stop and res.data.get("stopped"):
                self._cleanup_resources()
                self._notify_exit("", True)
                return res
            if res.ok and not terminated and self.is_alive():
                self.load_sent = True
                self.load_value = res.data.get("value")
                res.message = "Плагин запущен"
                res.data["pid"] = self.proc.pid
                return res
            if terminated:
                self.intentional_stop = True
                self.state = "closed"
                self._cleanup_resources()
                self._notify_exit("", True)
                res.data["terminated"] = True
                res.message = "Плагин завершился при инициализации (terminate)"
                return res
            reason = res.error or "Ошибка инициализации Lua SDK lifecycle"
            self.kill(reason, intentional=False)
            return res
        finally:
            self.event_lock.release()

    def call_event(self, name: str, payload: dict[str, Any], timeout: float, *,
                   ensure_load: bool = True) -> RuntimeResult:
        timeout_val = max(0.5, float(timeout))
        deadline = time.monotonic() + timeout_val
        if not self.event_lock.acquire(timeout=timeout_val):
            return RuntimeResult(False, error="Предыдущее событие Lua плагина ещё выполняется (таймаут очереди)", data={"busy": True})
        try:
            if not self.is_alive():
                reason = self.closed_reason or "Lua процесс не запущен"
                self._cleanup_resources()
                self._notify_exit(reason, self.intentional_stop)
                return RuntimeResult(False, error=reason)

            if ensure_load and not self.load_sent:
                lres, _lt, lterm = self._dispatch_locked("load", {"action": "auto"}, deadline, max(0.5, deadline - time.monotonic()))
                if self._closed_event.is_set() and self.intentional_stop:
                    lres.data["stopped"] = True
                    self._cleanup_resources()
                    self._notify_exit("", True)
                    return lres
                if lterm:
                    self.intentional_stop = True
                    self.state = "closed"
                    self._cleanup_resources()
                    self._notify_exit("", True)
                    lres.data["terminated"] = True
                    lres.message = "Плагин завершился при инициализации lifecycle (terminate)"
                    return lres
                if not lres.ok:
                    self.kill(lres.error or "Ошибка Lua SDK lifecycle", intentional=False)
                    return lres
                self.load_sent = True
                self.load_value = lres.data.get("value")

            res, timed_out, terminated = self._dispatch_locked(name, payload or {}, deadline, timeout_val)
            if self.intentional_stop and (self._closed_event.is_set() or res.data.get("stopped")):
                res.data["stopped"] = True
                self._cleanup_resources()
                self._notify_exit("", True)
                return res
            if timed_out:
                self.kill(res.error or f"Таймаут события '{name}'", intentional=False)
                return res
            if terminated:
                self.intentional_stop = True
                self.state = "closed"
                self._cleanup_resources()
                self._notify_exit("", True)
                res.data["terminated"] = True
                return res
            if not self.is_alive():
                reason = res.error or self.closed_reason or "Lua процесс завершился"
                self.state = "crashed"
                self.closed_reason = reason
                self._cleanup_resources()
                self._notify_exit(reason, False)
            if self.proc is not None:
                res.data.setdefault("pid", self.proc.pid)
            return res
        finally:
            self.event_lock.release()

    def stop(self, timeout: float = 5.0) -> RuntimeResult:
        timeout_val = max(1.0, float(timeout))
        deadline = time.monotonic() + timeout_val
        self.intentional_stop = True
        acquired = self.event_lock.acquire(timeout=min(1.5, timeout_val * 0.4))
        unload_res: RuntimeResult | None = None
        try:
            if acquired and self.proc is not None and self.proc.poll() is None and self.state == "ready" and not self._closed_event.is_set():
                unload_budget = max(0.3, deadline - time.monotonic() - 1.2)
                unload_res, _ut, _ = self._dispatch_locked(
                    "unload", {"action": "stop"}, time.monotonic() + unload_budget, unload_budget
                )
            if self.proc is not None and self.proc.poll() is None and not self._closed_event.is_set():
                self.send({"type": "shutdown"})
                try:
                    self.proc.wait(timeout=max(0.2, min(1.2, deadline - time.monotonic())))
                except Exception:
                    pass
        finally:
            self.state = "closed"
            self._cleanup_resources()
            self._notify_exit("", True)
            if acquired:
                self.event_lock.release()

        unload_ok = unload_res.ok if unload_res is not None else True
        msg = "Плагин остановлен" if unload_ok else "Плагин остановлен принудительно (onUnload/on_unload не завершился штатно)"
        return RuntimeResult(
            True,
            message=msg,
            output=unload_res.output if unload_res is not None else "",
            data={
                "unload_ok": unload_ok,
                "unload_error": (unload_res.error if unload_res is not None and not unload_res.ok else ""),
                "unload_value": (unload_res.data.get("value") if unload_res is not None else None),
            },
            exit_code=0 if unload_ok else 1,
        )


_LIVE_RUNTIMES: "weakref.WeakSet[LuaRuntime]" = weakref.WeakSet()


def _atexit_cleanup() -> None:
    for rt in list(_LIVE_RUNTIMES):
        try:
            rt.kill_all()
        except Exception:
            pass


atexit.register(_atexit_cleanup)


class LuaRuntime(PluginRuntime):
    """Persistent Lua 5.4+ runtime: one child process per running module instance.

    Lifecycle: process spawn -> entry chunk -> preload() -> onLoad() -> many events -> onUnload()/on_unload() (on stop); legacy on_load(payload) is supported.
    This is process isolation with a reduced Lua API surface, NOT a full security sandbox.
    """

    name = "lua"
    is_persistent = True
    logs_live = True

    def __init__(self):
        self._lua_bin: str | None = None
        self._explicit_bin: str | None = None
        self._lua_detail: str = ""
        self._lua_ver: tuple[int, int, int] | None = None
        self._sessions: dict[str, _LuaSession] = {}
        self._sessions_lock = threading.RLock()
        self.exit_callback: Callable[[str, str, bool], Any] | None = None  # (plugin_id, reason, intentional)
        _LIVE_RUNTIMES.add(self)

    def set_callbacks(self, *, exit_callback: Callable[[str, str, bool], Any] | None = None) -> None:
        if exit_callback is not None:
            self.exit_callback = exit_callback

    def set_executable(self, path: str | None) -> None:
        """Select a specific Lua 5.4+ binary for future sessions (None = auto-detect).

        Does not touch already running sessions. Selection is verified by -v probe.
        """
        self._explicit_bin = (str(path).strip() or None) if path is not None else None
        self._lua_bin = None
        self._lua_ver = None
        self._lua_detail = ""

    # ---------------- availability & version ----------------
    def _probe_lua(self, path: str) -> tuple[str, tuple[int, int, int] | None]:
        try:
            r = run_plugin_command([path, "-v"], timeout=3)
        except Exception:
            return "", None
        text = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        first = lines[0] if lines else ""
        m = re.search(r"\bLua\s+(\d+)\.(\d+)(?:\.(\d+))?", first)
        if not m:
            return first, None
        return first, (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))

    def _find_lua(self) -> str | None:
        if not supports_plugin_subprocesses():
            return None
        if self._lua_bin and Path(self._lua_bin).is_file():
            return self._lua_bin
        self._lua_bin = None
        self._lua_ver = None
        self._lua_detail = ""
        if self._explicit_bin:
            exp = self._explicit_bin
            if Path(exp).is_file():
                first, ver = self._probe_lua(exp)
                if ver and ver[0] == 5 and ver[1] >= 4:
                    self._lua_bin = exp
                    self._lua_ver = ver
                    self._lua_detail = f"{first} ({exp})"
                    return exp
        for candidate in ("lua5.4", "lua54", "lua", "lua5.5"):
            path = find_executable(candidate)
            if not path:
                continue
            first, ver = self._probe_lua(path)
            if ver and ver[0] == 5 and ver[1] >= 4:
                self._lua_bin = path
                self._lua_ver = ver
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

    def check_version(self, requirement: str = "") -> tuple[bool, str]:
        """manifest runtime.version for Lua declares the MINIMUM version (5.4 == 5.4+, 5.5 == 5.5+)."""
        if not self._find_lua() or self._lua_ver is None:
            return False, "Lua 5.4+ не найден в системе"
        req_raw = (requirement or "5.4").strip() or "5.4"
        m = re.match(r"^(?:>=\s*)?(\d+)\.(\d+)(?:\.(\d+))?$", req_raw)
        if not m:
            return False, f"Некорректная версия runtime.version для Lua: '{requirement}'"
        req = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
        if self._lua_ver >= req:
            return True, self._lua_detail
        found = f"{self._lua_ver[0]}.{self._lua_ver[1]}.{self._lua_ver[2]}"
        return False, f"Плагину требуется Lua >= {req[0]}.{req[1]}, в системе найдена Lua {found} ({self._lua_bin})"

    def _prepare(self, context: PluginContext) -> str | None:
        if not supports_plugin_subprocesses():
            return "Lua runtime недоступен на этой платформе: запуск внешних процессов отключён"
        lua = self._find_lua()
        if not lua:
            return "Lua 5.4+ не найден в системе"
        ok_ver, ver_msg = self.check_version(context.manifest.runtime_version)
        if not ok_ver:
            return ver_msg
        install_root = context.install_dir.resolve()
        entry = (install_root / context.manifest.entry).resolve()
        if not (entry == install_root or install_root in entry.parents) or not entry.is_file():
            return f"Entry не найден или выходит за пределы каталога плагина: {context.manifest.entry}"
        return None

    # ---------------- session registry ----------------
    def is_running(self, plugin_id: str) -> bool:
        with self._sessions_lock:
            s = self._sessions.get(plugin_id)
            alive = bool(s and s.is_alive())
            if s is not None and not alive and s.state != "opening":
                self._sessions.pop(plugin_id, None)
            return alive

    def _session_ended(self, session: _LuaSession, reason: str, intentional: bool) -> None:
        with self._sessions_lock:
            if self._sessions.get(session.plugin_id) is session:
                self._sessions.pop(session.plugin_id, None)
        if session.mark_exit_notified() and self.exit_callback is not None:
            try:
                self.exit_callback(session.plugin_id, reason, intentional)
            except Exception:
                pass

    def _reap_orphan(self, data_dir: Path, plugin_id: str) -> int:
        """Kill a leftover shim process from a crashed/killed host (verified via /proc cmdline)."""
        pid_file = Path(data_dir) / "runtime.json"
        try:
            if not pid_file.is_file():
                return 0
            data = json.loads(pid_file.read_text(encoding="utf-8"))
            pid = int(data.get("pid") or 0)
        except Exception:
            pid_file.unlink(missing_ok=True)
            return 0
        if pid <= 1 or not pid_is_running(pid):
            pid_file.unlink(missing_ok=True)
            return 0
        with self._sessions_lock:
            own_pids = {s.proc.pid for s in self._sessions.values() if s.proc is not None and s.proc.poll() is None}
        if pid in own_pids or pid == os.getpid():
            return 0
        cmdline_path = Path(f"/proc/{pid}/cmdline")
        try:
            if not cmdline_path.exists():
                return 0
            cmdline = cmdline_path.read_bytes()
        except Exception:
            return 0
        if b"jarvis_shim_" not in cmdline:
            pid_file.unlink(missing_ok=True)
            return 0
        kill_pid_tree(pid, timeout=2.0)
        try:
            if json.loads(pid_file.read_text(encoding="utf-8")).get("pid") == pid:
                pid_file.unlink(missing_ok=True)
        except Exception:
            pass
        return pid

    def _obtain_session(self, context: PluginContext, lua_bin: str, timeout: float) -> tuple[_LuaSession | None, RuntimeResult | None]:
        deadline = time.monotonic() + max(0.5, timeout)
        pid = context.plugin_id
        for _ in range(4):
            existing: _LuaSession | None = None
            with self._sessions_lock:
                s = self._sessions.get(pid)
                if s is not None and s.state == "opening":
                    existing = s
                elif s is not None and s.is_alive():
                    s.context = context
                    return s, None
                elif s is not None:
                    self._sessions.pop(pid, None)
                    stale = s
                else:
                    stale = None

            if existing is not None:
                existing.open_event.wait(timeout=max(0.5, deadline - time.monotonic()))
                continue
            if stale is not None:
                stale._cleanup_resources()
                continue

            self._reap_orphan(Path(context.data_dir), pid)
            sess = _LuaSession(context, lua_bin, on_exit=self._session_ended)
            with self._sessions_lock:
                cur = self._sessions.get(pid)
                if cur is not None:
                    continue
                self._sessions[pid] = sess
            try:
                ok, err_msg, out, term = sess.open(max(0.5, deadline - time.monotonic()))
            except Exception as exc:
                sess.kill(f"Ошибка запуска Lua runtime: {exc}", intentional=False)
                sess.open_event.set()
                return None, RuntimeResult(False, error=f"Ошибка запуска Lua runtime: {exc}")
            finally:
                sess.open_event.set()

            if ok:
                return sess, None
            if term:
                return None, RuntimeResult(True, message="Плагин завершился при инициализации (terminate)",
                                           output=out, data={"terminated": True}, exit_code=0)
            return None, RuntimeResult(False, error=err_msg or "Не удалось инициализировать Lua процесс", output=out)

        return None, RuntimeResult(False, error="Не удалось получить сессию Lua runtime (гонка состояний)")

    # ---------------- public runtime API ----------------
    def start(self, context: PluginContext, *, payload: dict[str, Any] | None = None,
              timeout: float = 30.0) -> RuntimeResult:
        err = self._prepare(context)
        if err:
            return RuntimeResult(False, error=err)
        timeout_val = max(1.0, float(timeout))
        deadline = time.monotonic() + timeout_val
        sess, open_err = self._obtain_session(context, self._lua_bin or "", max(0.5, deadline - time.monotonic()))
        if open_err is not None:
            return open_err
        assert sess is not None
        sess.context = context
        return sess.start_session(payload, max(0.5, deadline - time.monotonic()))

    def run(self, context: PluginContext, *, event: str = "load", payload: dict[str, Any] | None = None,
            timeout: float = 30.0) -> RuntimeResult:
        event = str(event or "load")
        if event == "unload":
            return self.stop(context, timeout=max(0.5, float(timeout)))
        if event == "load":
            return self.start(context, payload=payload, timeout=timeout)

        err = self._prepare(context)
        if err:
            return RuntimeResult(False, error=err)
        timeout_val = max(1.0, float(timeout))
        deadline = time.monotonic() + timeout_val
        sess, open_err = self._obtain_session(context, self._lua_bin or "", max(0.5, deadline - time.monotonic()))
        if open_err is not None:
            return open_err
        assert sess is not None
        sess.context = context
        return sess.call_event(event, payload or {}, max(0.5, deadline - time.monotonic()), ensure_load=True)

    def stop(self, context: PluginContext | str, *, timeout: float = 5.0) -> RuntimeResult:
        if isinstance(context, PluginContext):
            plugin_id = context.plugin_id
            data_dir = Path(context.data_dir)
        else:
            plugin_id = str(context)
            data_dir = storage.plugin_data_dir(plugin_id)
        with self._sessions_lock:
            sess = self._sessions.pop(plugin_id, None)
        if sess is not None:
            return sess.stop(timeout=timeout)
        reaped = self._reap_orphan(data_dir, plugin_id)
        if reaped:
            return RuntimeResult(True, message=f"Остановлен осиротевший Lua процесс (PID {reaped})", data={"was_running": True})
        return RuntimeResult(True, message="Плагин остановлен", data={"was_running": False})

    def restart(self, context: PluginContext, *, payload: dict[str, Any] | None = None,
                timeout: float = 30.0) -> RuntimeResult:
        self.stop(context, timeout=min(5.0, max(1.0, float(timeout))))
        return self.start(context, payload=payload, timeout=timeout)

    def stop_all(self, *, timeout: float = 5.0) -> None:
        with self._sessions_lock:
            ids = list(self._sessions.keys())
        for pid in ids:
            try:
                self.stop(pid, timeout=timeout)
            except Exception:
                pass

    def kill_all(self) -> None:
        with self._sessions_lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for sess in sessions:
            try:
                sess.intentional_stop = True
                sess.state = "closed"
                sess._cleanup_resources()
            except Exception:
                pass
