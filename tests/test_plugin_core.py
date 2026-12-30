from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import tempfile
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
        self._env_patch.stop()
        self._tmp.cleanup()

    def _write_project(self, dirname: str, plugin_id: str, code: str, *,
                       permissions: list[str] | None = None, runtime: str = "lua",
                       extra: dict[str, str] | None = None) -> Path:
        import yaml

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
            "runtime": {"name": runtime, "version": "5.4" if runtime == "lua" else ""},
            "entry": entry,
            "permissions": permissions or [],
            "dependencies": [],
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


if __name__ == "__main__":
    unittest.main()
