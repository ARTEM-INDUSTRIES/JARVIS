from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import platform_adapter
from jarvis_plugins import cli, storage
from jarvis_plugins.dependencies import DependencyResolver
from jarvis_plugins.host_api import JarvisHostAPI, PermissionDenied, validate_public_http_url
from jarvis_plugins.manager import PluginManager
from jarvis_plugins.manifest import ManifestError, load_manifest
from jarvis_plugins.runtime_lua import LuaRuntime


class PluginTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="jarvis-test-plugins-")
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self._env_patch = mock.patch.dict(os.environ, {"JARVIS_PLUGIN_HOME": str(self.home)})
        self._env_patch.start()
        self.mgr = PluginManager()

    def tearDown(self):
        try:
            self.mgr.close()
        finally:
            self._env_patch.stop()
            self._tmp.cleanup()

    def _write_project(self, dirname: str, plugin_id: str, code: str, *,
                       permissions: list[str] | None = None, runtime: str = "lua",
                       extra: dict[str, str] | None = None,
                       lua_version: str = "5.4", hooks: dict[str, str] | None = None) -> Path:
        import yaml

        if runtime == "lua" and not any(
            marker in code for marker in ("function preload(", "function onLoad(", "function on_load(")
        ):
            # Most legacy runtime tests focus on event handlers; give them the new
            # lifecycle contract without changing the behavior under test.
            code = "function preload() end\\nfunction onLoad() end\\n" + code
        proj = self.tmp / dirname
        proj.mkdir(parents=True, exist_ok=True)
        entry = "entry.py" if runtime == "python" else "entry.lua"
        manifest = {
            "name": plugin_id,
            "id": plugin_id,
            "version": "0.1.0",
            "description": "test plugin",
            "author": "tests",
            "type": "custom",
            "runtime": {"name": runtime, "version": lua_version if runtime == "lua" else ""},
            "entry": entry,
            "permissions": permissions or [],
            "dependencies": [],
            "hooks": hooks or {},
        }
        (proj / "manifest.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8")
        (proj / entry).write_text(code, encoding="utf-8")
        for name, content in (extra or {}).items():
            fp = proj / name
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        return proj

    def _context(self, plugin_id: str):
        info = self.mgr.get_plugin(plugin_id)
        self.assertIsNotNone(info)
        manifest = load_manifest(Path(info["install_dir"]) / "manifest.yaml")
        return self.mgr._context_for(manifest)


class CliAndPackageTests(PluginTestBase):
    def test_cli_lifecycle_and_publish(self):
        out = io.StringIO()
        proj = self.tmp / "hello_cli"
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["plugin", "init", str(proj), "--id", "local.hellocli", "--name", "Hello"]), 0)
            self.assertEqual(cli.main(["plugin", "validate", str(proj)]), 0)
            pkg = self.tmp / "hello.jarvis"
            self.assertEqual(cli.main(["plugin", "build", str(proj), "--output", str(pkg)]), 0)
            self.assertEqual(cli.main(["plugin", "validate", str(pkg)]), 0)
            self.assertEqual(cli.main(["plugin", "publish", str(pkg)]), 0)
            self.assertTrue(pkg.with_suffix(".publish.json").is_file())
            self.assertEqual(cli.main(["plugin", "install", str(pkg)]), 0)
            self.assertIsNotNone(self.mgr.get_plugin("local.hellocli"))
            self.assertEqual(cli.main(["plugin", "uninstall", "local.hellocli"]), 0)
        self.assertIsNone(PluginManager().get_plugin("local.hellocli"))

    def test_publish_github_release_uses_platform_runner(self):
        fake_bin = self.tmp / "fake-gh"
        fake_bin.write_text("#!/bin/sh\nprintf 'https://github.com/example/release\\n'\n", encoding="utf-8")
        fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)
        proj = self._write_project("pub_proj", "local.pubtest", "function on_load() return true end")
        out = io.StringIO()
        with mock.patch("jarvis_plugins.cli.find_executable", return_value=str(fake_bin)):
            with contextlib.redirect_stdout(out):
                rc = cli.main(["plugin", "publish", str(proj), "--github-release", "--repo", "owner/repo"])
        self.assertEqual(rc, 0)
        self.assertIn("https://github.com/example/release", out.getvalue())

    def test_cli_manifest_error_exit_code(self):
        proj = self._write_project("bad_proj", "local.bad", "return 1", permissions=["bad.permission"])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = cli.main(["plugin", "validate", str(proj)])
        self.assertEqual(rc, 2)
        self.assertIn("Ошибка:", err.getvalue())


@unittest.skipUnless(LuaRuntime().is_available()[0], "Lua 5.4+ не установлен в системе")
class LuaCoreTests(PluginTestBase):
    def test_sandbox_permissions_and_local_require(self):
        code = r'''
local helper = require("helper")
function on_load() return helper.twice(21) end
function on_command(input)
  local ok_fs = pcall(function() return jarvis.fs.read("note.txt") end)
  return {
    debug_nil = debug == nil, io_nil = io == nil,
    os_exec_nil = os.execute == nil, os_getenv_nil = os.getenv == nil,
    loadfile_nil = loadfile == nil, loadlib_nil = package.loadlib == nil,
    twice = helper.twice(21), ok_fs = ok_fs,
  }
end
'''
        proj = self._write_project(
            "sandbox", "test.sandbox", code,
            permissions=["file.read", "ui.show"],
            extra={"helper.lua": "local M={}; function M.twice(x) return x*2 end; return M"},
        )
        pkg = self.mgr.build(proj, self.tmp / "sandbox.jarvis")
        self.mgr.install(str(pkg), grant_permissions=False)
        self.mgr.set_granted_permissions("test.sandbox", ["ui.show", "network.http", "job.run"])
        self.assertEqual(self.mgr.get_plugin("test.sandbox")["granted_permissions"], ["ui.show"])

        data_dir = storage.plugin_data_dir("test.sandbox")
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "note.txt").write_text("secret-note", encoding="utf-8")

        r_load = self.mgr.run("test.sandbox", event="load")
        self.assertTrue(r_load.ok, r_load.error)
        self.assertEqual(r_load.data["value"], 42)

        r_cmd = self.mgr.run("test.sandbox", event="command")
        self.assertTrue(r_cmd.ok, r_cmd.error)
        val = r_cmd.data["value"]
        self.assertTrue(all(val[k] for k in ("debug_nil", "io_nil", "os_exec_nil", "os_getenv_nil", "loadfile_nil", "loadlib_nil")))
        self.assertEqual(val["twice"], 42)
        self.assertFalse(val["ok_fs"])

        self.mgr.set_granted_permissions("test.sandbox", ["file.read"])
        r_cmd2 = self.mgr.run("test.sandbox", event="command")
        self.assertTrue(r_cmd2.ok, r_cmd2.error)
        self.assertTrue(r_cmd2.data["value"]["ok_fs"])

        host = self.mgr.host_api
        ctx = self._context("test.sandbox")
        outside = data_dir.parent / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        link = data_dir / "link.txt"
        link.symlink_to(outside)
        for bad in ("../outside.txt", str(data_dir / "note.txt"), "link.txt", "assets/../manifest.yaml", "a\x00b"):
            with self.assertRaises(PermissionError, msg=bad):
                host.handle_call(ctx, "file.read", {"path": bad})

        self.assertTrue(self.mgr.stop("test.sandbox").ok)
        self.assertEqual(self.mgr.get_plugin("test.sandbox")["status"], "stopped")
        self.assertTrue(self.mgr.uninstall("test.sandbox"))

    def test_timeout_kills_hung_event(self):
        proj = self._write_project("hang", "test.hang", "function on_command() while true do end end")
        self.mgr.install(str(proj), grant_permissions=True)
        t0 = time.monotonic()
        res = self.mgr.run("test.hang", event="command", timeout=1.2)
        elapsed = time.monotonic() - t0
        self.assertFalse(res.ok)
        self.assertIn("Таймаут", res.error)
        self.assertLess(elapsed, 8.0)

    def test_process_json_runtime_python(self):
        code = "import json,sys; req=json.loads(sys.stdin.read()); print(json.dumps({'ok':True,'value':req['payload'].get('x')}))\n"
        proj = self._write_project("pyplug", "test.pyplug", code, runtime="python")
        self.mgr.install(str(proj), grant_permissions=False)
        res = self.mgr.run("test.pyplug", event="command", payload={"x": 7})
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.data["value"], 7)


class PermissionsAndPlatformTests(PluginTestBase):
    def test_shutdown_requires_confirmation_callback(self):
        ctx = mock.Mock(plugin_id="p", permissions={"system.shutdown"}, install_dir=self.tmp)
        self.assertRaises(PermissionDenied, JarvisHostAPI().handle_call, ctx, "shutdown", {})
        executed = []
        api = JarvisHostAPI(shutdown_confirm_callback=lambda _: True,
                            shutdown_execute_callback=lambda: executed.append(1))
        self.assertTrue(api.handle_call(ctx, "shutdown", {}))
        self.assertEqual(executed, [1])

    def test_ssrf_and_unsafe_urls_blocked(self):
        for url in ("http://localhost/a", "http://127.0.0.1/a", "http://[::1]/a", "file:///etc/passwd", "http://u:p@example.com/"):
            with self.assertRaises(ValueError, msg=url):
                validate_public_http_url(url)
        for bad_git in ("https://evil.com/a/b.git", "file:///tmp/x.git", "git@github.com:a/b.git --upload-pack=x"):
            with self.assertRaises(ManifestError, msg=bad_git):
                self.mgr._install_from_git(bad_git, self.tmp)

    def test_android_blocks_all_subprocess_paths(self):
        with mock.patch.object(platform_adapter, "detect_platform", return_value="android"):
            self.assertFalse(platform_adapter.supports_plugin_subprocesses())
            with self.assertRaises(platform_adapter.UnsupportedPlatformError):
                platform_adapter.run_plugin_command(["true"], timeout=1)
            ctx = mock.Mock(plugin_id="p", permissions={"job.run"})
            with self.assertRaises(platform_adapter.UnsupportedPlatformError):
                self.mgr.host_api.handle_call(ctx, "job.run", {"command": ["id"]})
            self.assertFalse(LuaRuntime().is_available()[0])
            with self.assertRaises(ManifestError):
                self.mgr._install_from_git("https://github.com/owner/repo", self.tmp)
            with self.assertRaises(ManifestError):
                DependencyResolver().fetch_github("https://github.com/owner/repo", "HEAD")


@unittest.skipUnless(LuaRuntime().is_available()[0], "Lua 5.4+ не установлен в системе")
class LuaPersistentLifecycleTests(PluginTestBase):
    def _lua_runtime(self) -> LuaRuntime:
        return self.mgr.runtime_registry.get("lua")

    def test_sdk_preload_onload_order_camelcase_events_and_j_facade(self):
        code = r'''
local order = {}
function preload()
  order[#order + 1] = "preload"
  j:log("info", "SDK_PRELOAD")
end
function onLoad()
  order[#order + 1] = "onLoad"
  j:log("info", "SDK_ONLOAD")
  return table.concat(order, ",")
end
function onCommand(input)
  order[#order + 1] = "onCommand"
  return table.concat(order, ",")
end
function onUnload()
  j:log("info", "SDK_ONUNLOAD")
end
'''
        proj = self._write_project("sdk", "test.sdk", code)
        self.mgr.install(str(proj), grant_permissions=False)

        started = self.mgr.start("test.sdk")
        self.assertTrue(started.ok, started.error)
        self.assertEqual(started.data["value"], "preload,onLoad")

        command = self.mgr.run("test.sdk", event="command", payload={"input": "hello"})
        self.assertTrue(command.ok, command.error)
        self.assertEqual(command.data["value"], "preload,onLoad,onCommand")

        self.assertTrue(self.mgr.stop("test.sdk").ok)
        logs = "\\n".join(self.mgr.get_logs("test.sdk", limit=200))
        for marker in ("SDK_PRELOAD", "SDK_ONLOAD", "SDK_ONUNLOAD"):
            self.assertIn(marker, logs)

    def test_lua_package_validation_requires_sdk_lifecycle_or_legacy_hook(self):
        from jarvis_plugins.package import build_package, validate_lua_entry_source

        validate_lua_entry_source("function preload() end\\nfunction onLoad() end")
        validate_lua_entry_source("function on_load(ctx) end")  # legacy compatibility
        with self.assertRaises(ManifestError):
            validate_lua_entry_source("function onCommand() end")
        with self.assertRaises(ManifestError):
            validate_lua_entry_source("function preload() end")
        with self.assertRaises(ManifestError):
            validate_lua_entry_source("function onLoad() end")

    def test_persistent_state_single_process_hooks_and_idempotent_lifecycle(self):
        code = r'''
local counter = 0
local loads = 0
function on_load(input)
  loads = loads + 1
  counter = 10
  return {counter=counter, loads=loads}
end
function on_command(input)
  counter = counter + tonumber((input or {}).delta or 1)
  return {counter=counter, loads=loads}
end
function handle_ping(input)
  return {pong=input.value, loads=loads}
end
function on_unload()
  jarvis.log.warn("UNLOAD_MARKER")
end
'''
        proj = self._write_project("life", "test.life", code, hooks={"custom_ping": "handle_ping"})
        self.mgr.install(str(proj), grant_permissions=True)

        s1 = self.mgr.start("test.life")
        self.assertTrue(s1.ok, s1.error)
        self.assertEqual(self.mgr.get_plugin("test.life")["status"], "running")
        pid1 = s1.data["pid"]
        self.assertTrue(platform_adapter.pid_is_running(pid1))

        s2 = self.mgr.start("test.life")
        self.assertTrue(s2.ok)
        self.assertTrue(s2.data.get("already_running"))
        self.assertEqual(s2.data["pid"], pid1)

        for expected in (11, 12):
            r = self.mgr.run("test.life", event="command", payload={"delta": 1})
            self.assertTrue(r.ok, r.error)
            self.assertEqual(r.data["pid"], pid1)
            self.assertEqual(r.data["value"]["counter"], expected)
            self.assertEqual(r.data["value"]["loads"], 1)

        r_hook = self.mgr.run("test.life", event="custom_ping", payload={"value": "мяу 🚀"})
        self.assertTrue(r_hook.ok, r_hook.error)
        self.assertEqual(r_hook.data["value"], {"pong": "мяу 🚀", "loads": 1})
        self.assertEqual(r_hook.data["pid"], pid1)

        # stop is graceful, on_unload runs once, repeated stop does not spawn a new process
        stop1 = self.mgr.stop("test.life")
        self.assertTrue(stop1.ok, stop1.error)
        self.assertFalse(platform_adapter.pid_is_running(pid1))
        self.assertFalse(self._lua_runtime().is_running("test.life"))
        self.assertEqual(self.mgr.get_plugin("test.life")["status"], "stopped")
        logs = [ln for ln in self.mgr.get_logs("test.life", limit=500) if "UNLOAD_MARKER" in ln]
        self.assertEqual(len(logs), 1)

        stop2 = self.mgr.stop("test.life")
        self.assertTrue(stop2.ok)
        self.assertFalse(self._lua_runtime().is_running("test.life"))

        # restart creates a fresh OS process with clean Lua state
        s3 = self.mgr.restart("test.life")
        self.assertTrue(s3.ok, s3.error)
        pid2 = s3.data["pid"]
        self.assertNotEqual(pid1, pid2)
        self.assertEqual(s3.data["value"]["loads"], 1)
        r_after = self.mgr.run("test.life", event="command", payload={"delta": 5})
        self.assertEqual(r_after.data["value"], {"counter": 15, "loads": 1})

        # run(event="unload") also terminates the live process
        ru = self.mgr.run("test.life", event="unload")
        self.assertTrue(ru.ok)
        self.assertFalse(self._lua_runtime().is_running("test.life"))
        self.assertFalse(platform_adapter.pid_is_running(pid2))
        self.assertEqual(self.mgr.get_plugin("test.life")["status"], "stopped")

    def test_lazy_start_runs_on_load_once_and_terminate_stops_process(self):
        code = r'''
local inited = false
local n = 0
function on_load() inited = true; n = 100; return "loaded" end
function on_command(input)
  if input.mode == "quit" then jarvis.terminate("bye") end
  n = n + 1
  return {inited=inited, n=n}
end
'''
        proj = self._write_project("lazy", "test.lazy", code)
        self.mgr.install(str(proj), grant_permissions=True)
        r1 = self.mgr.run("test.lazy", event="command", payload={})
        self.assertTrue(r1.ok, r1.error)
        self.assertEqual(r1.data["value"], {"inited": True, "n": 101})
        pid = r1.data["pid"]
        self.assertEqual(self.mgr.get_plugin("test.lazy")["status"], "running")

        rq = self.mgr.run("test.lazy", event="command", payload={"mode": "quit"})
        self.assertTrue(rq.ok, rq.error)
        self.assertTrue(rq.data.get("terminated"))
        self.assertFalse(self._lua_runtime().is_running("test.lazy"))
        self.assertFalse(platform_adapter.pid_is_running(pid))
        self.assertEqual(self.mgr.get_plugin("test.lazy")["status"], "stopped")

    def test_permissions_checked_on_every_syscall_and_live_revocation(self):
        code = r'''
function on_command(input)
  if input and input.probe_job then
    local ok_j, err_j = pcall(function() return jarvis.job.run({"echo", "j"}) end)
    return {job_ok=ok_j, job_err=tostring(err_j or "")}
  end
  local ok, err = pcall(function() return jarvis.ui.show("ping") end)
  return {allowed=ok, err=tostring(err or "")}
end
'''
        proj = self._write_project("perm", "test.perm", code, permissions=["ui.show", "job.run"])
        self.mgr.install(str(proj), grant_permissions=False)
        self.mgr.set_granted_permissions("test.perm", ["ui.show"])
        self.mgr.start("test.perm")
        pid = self._lua_runtime()._sessions["test.perm"].proc.pid

        r1 = self.mgr.run("test.perm", event="command")
        self.assertTrue(r1.data["value"]["allowed"], r1.data)
        # manifest allows job.run, but it was NOT granted -> denied on live syscall
        rj = self.mgr.run("test.perm", event="command", payload={"probe_job": True})
        self.assertFalse(rj.data["value"]["job_ok"])
        self.assertIn("job.run", rj.data["value"]["job_err"])

        # Revoke ui.show while the process is alive: next syscall must fail immediately.
        self.mgr.set_granted_permissions("test.perm", [])
        r2 = self.mgr.run("test.perm", event="command")
        self.assertFalse(r2.data["value"]["allowed"])
        self.assertIn("не разрешено", r2.data["value"]["err"])
        self.assertEqual(r2.data["pid"], pid)

        # Re-grant without restart: works in the same process again.
        self.mgr.set_granted_permissions("test.perm", ["ui.show", "job.run", "system.shutdown"])
        self.assertEqual(self.mgr.get_plugin("test.perm")["granted_permissions"], ["ui.show", "job.run"])
        r3 = self.mgr.run("test.perm", event="command")
        self.assertTrue(r3.data["value"]["allowed"])
        self.assertEqual(r3.data["pid"], pid)
        self.mgr.stop("test.perm")

    def test_timeout_crash_between_and_during_events_and_recovery(self):
        code = r'''
local boots = 0
function on_load() boots = boots + 1 end
function on_command(input)
  if input and input.hang then while true do end end
  if input and input.spin then local x = 1; while true do x = x + 1 end end
  return {ok=true, boots=boots}
end
'''
        proj = self._write_project("crash", "test.crash", code)
        self.mgr.install(str(proj), grant_permissions=True)

        r_boot = self.mgr.run("test.crash", event="command", payload={})
        self.assertTrue(r_boot.ok, r_boot.error)
        rt = self._lua_runtime()

        # 1) Handler timeout kills process tree and leaves status=error; next event recovers.
        t0 = time.monotonic()
        r_to = self.mgr.run("test.crash", event="command", payload={"hang": True}, timeout=1.0)
        self.assertFalse(r_to.ok)
        self.assertIn("Таймаут", r_to.error)
        self.assertLess(time.monotonic() - t0, 8.0)
        self.assertFalse(rt.is_running("test.crash"))
        self.assertEqual(self.mgr.get_plugin("test.crash")["status"], "error")
        r_rec = self.mgr.run("test.crash", event="command", payload={})
        self.assertTrue(r_rec.ok, r_rec.error)

        # 2) Unexpected SIGKILL between events is detected in background and marked error.
        pid_bg = r_rec.data["pid"]
        os.kill(pid_bg, 9)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if not rt.is_running("test.crash") and self.mgr.get_plugin("test.crash")["status"] == "error":
                break
            time.sleep(0.05)
        self.assertFalse(rt.is_running("test.crash"))
        info = self.mgr.get_plugin("test.crash")
        self.assertEqual(info["status"], "error", info)
        self.assertIn("заверш", info["last_error"])
        r_after_bg = self.mgr.run("test.crash", event="command", payload={})
        self.assertTrue(r_after_bg.ok, r_after_bg.error)
        self.assertNotEqual(r_after_bg.data["pid"], pid_bg)

        # 3) Process killed DURING a busy event aborts the event quickly (before 15s timeout).
        pid_mid = r_after_bg.data["pid"]

        def _kill_soon():
            time.sleep(0.35)
            try:
                os.kill(pid_mid, 9)
            except OSError:
                pass

        t_kill = threading.Timer(0.0, _kill_soon)
        t_kill.start()
        t0 = time.monotonic()
        r_mid = self.mgr.run("test.crash", event="command", payload={"spin": True}, timeout=15.0)
        t_kill.join(timeout=2.0)
        self.assertFalse(r_mid.ok)
        self.assertLess(time.monotonic() - t0, 4.0)
        self.assertFalse(rt.is_running("test.crash"))

    def test_hung_on_unload_is_killed_and_stop_succeeds(self):
        code = "function on_command() return 1 end\nfunction on_unload() while true do end end\n"
        proj = self._write_project("hungun", "test.hungun", code)
        self.mgr.install(str(proj), grant_permissions=True)
        r = self.mgr.run("test.hungun", event="command")
        self.assertTrue(r.ok, r.error)
        pid = r.data["pid"]
        t0 = time.monotonic()
        res = self.mgr.stop("test.hungun", timeout=4.0)
        elapsed = time.monotonic() - t0
        self.assertTrue(res.ok)
        self.assertFalse(platform_adapter.pid_is_running(pid))
        self.assertEqual(self.mgr.get_plugin("test.hungun")["status"], "stopped")
        self.assertLess(elapsed, 6.5)

    def test_stdout_stderr_logging_json_controls_load_t_and_cleanup(self):
        code = r'''
function on_command()
  print("hello-print", 123)
  jarvis.log.info("bridge-info-line")
  if warn then warn("@on"); warn("stderr-warn-line") end
  local dumped = string.dump(function() return 1 end)
  local loaded_bin = load(dumped)
  local loaded_txt = load("return 40 + 2")
  local ctrl = string.char(0, 8, 12, 7) .. "ok\n\"\\"
  return {ctrl=ctrl, bin_blocked=(loaded_bin == nil), txt_val=loaded_txt(),
          sp_nil=(package.searchpath == nil), debug_nil=(debug == nil)}
end
'''
        tmp_root = Path(tempfile.gettempdir())
        shims_before = set(tmp_root.glob("jarvis_shim_*.lua"))
        proj = self._write_project("io", "test.io", code)
        self.mgr.install(str(proj), grant_permissions=True)
        r = self.mgr.run("test.io", event="command")
        self.assertTrue(r.ok, r.error)
        self.assertIn("hello-print\t123", r.output)
        val = r.data["value"]
        self.assertEqual(val["ctrl"], "\x00\x08\x0c\x07ok\n\"\\")
        self.assertTrue(val["bin_blocked"])
        self.assertEqual(val["txt_val"], 42)
        self.assertTrue(val["sp_nil"] and val["debug_nil"])

        # stderr is collected asynchronously by reader thread -> poll briefly
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            joined = "\n".join(self.mgr.get_logs("test.io", limit=500))
            if "stderr-warn-line" in joined and "bridge-info-line" in joined and "hello-print" in joined:
                break
            time.sleep(0.05)
        log_file = storage.plugin_logs_dir("test.io") / "plugin.log"
        disk_log = log_file.read_text(encoding="utf-8")
        for needle in ("hello-print", "bridge-info-line", "stderr-warn-line"):
            self.assertIn(needle, disk_log)
        self.assertNotIn("[stderr]", r.error)
        self.mgr.stop("test.io")
        shims_after = set(tmp_root.glob("jarvis_shim_*.lua"))
        self.assertEqual(shims_before, shims_after)
        self.assertFalse((storage.plugin_data_dir("test.io") / "runtime.json").exists())

    def test_version_check_uninstall_disable_close_and_orphan_reap(self):
        from jarvis_plugins.manifest import parse_manifest

        parse_manifest({"name": "v", "id": "local.vtest", "version": "1.0.0",
                        "runtime": {"name": "lua", "version": ">=5.5"}})
        with self.assertRaises(ManifestError):
            parse_manifest({"name": "v", "id": "local.vtest", "version": "1.0.0",
                            "runtime": {"name": "lua", "version": "5.3"}})

        rt = self._lua_runtime()
        proj = self._write_project("ver", "test.ver", "function on_command() return 1 end", lua_version=">=5.4")
        self.mgr.install(str(proj), grant_permissions=True)
        self.assertTrue(rt.check_version("5.4")[0])

        # Require unavailable Lua version -> clean error, no process spawned
        rt2 = LuaRuntime()
        rt2._lua_bin = "/usr/bin/lua"
        rt2._lua_ver = (5, 4, 3)
        self.assertTrue(rt2.check_version(">=5.4")[0])
        self.assertFalse(rt2.check_version("5.5")[0])
        with mock.patch.object(rt, "check_version", return_value=(False, "Плагину требуется Lua >= 5.9")):
            rv = self.mgr.run("test.ver", event="command")
        self.assertFalse(rv.ok)
        self.assertIn("Lua >= 5.9", rv.error)
        self.assertFalse(rt.is_running("test.ver"))

        # disable stops live process
        self.mgr.start("test.ver")
        self.mgr.set_enabled("test.ver", False)
        self.assertFalse(rt.is_running("test.ver"))
        self.assertEqual(self.mgr.get_plugin("test.ver")["status"], "disabled")

        # uninstall stops live process before deleting files
        self.mgr.start("test.ver")
        self.assertTrue(self.mgr.uninstall("test.ver"))
        self.assertFalse(rt.is_running("test.ver"))

        # orphan pid file cleanup (simulating host crash where child survived)
        orphan_lua = self.tmp / "jarvis_shim_orphan_test.lua"
        orphan_lua.write_text("while true do end\n", encoding="utf-8")
        import subprocess as _sp
        proc = _sp.Popen(["lua", str(orphan_lua)], start_new_session=True,
                         stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        try:
            pid_file = storage.plugin_data_dir("test.orphan") / "runtime.json"
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(json.dumps({"pid": proc.pid, "plugin_id": "test.orphan"}), encoding="utf-8")
            reaped = rt._reap_orphan(storage.plugin_data_dir("test.orphan"), "test.orphan")
            self.assertEqual(reaped, proc.pid)
            proc.wait(timeout=3)
            self.assertFalse(platform_adapter.pid_is_running(proc.pid))
            self.assertFalse(pid_file.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=3)
            orphan_lua.unlink(missing_ok=True)

        # close() stops all running plugins owned by this manager
        proj2 = self._write_project("ver2", "test.ver2", "function on_command() return 1 end")
        self.mgr.install(str(proj2), grant_permissions=True)
        self.mgr.start("test.ver2")
        self.assertTrue(rt.is_running("test.ver2"))
        self.mgr.close()
        self.assertFalse(rt.is_running("test.ver2"))

    def test_cli_run_cleans_up_persistent_session_on_exit(self):
        proj = self._write_project("clirun", "local.clirun", "function on_command(i) return 'got:' .. tostring(i.input) end")
        self.mgr.install(str(proj), grant_permissions=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["plugin", "run", "local.clirun", "--event", "command", "--input", "hi"])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("got:hi", out.getvalue())
        # CLI command manager closed its sessions in finally -> no live runtime for this plugin
        import subprocess as _sp
        check = _sp.run(["pgrep", "-f", "jarvis_shim_"], capture_output=True, text=True)
        self.assertEqual(check.returncode, 1, check.stdout)


if __name__ == "__main__":
    unittest.main()
