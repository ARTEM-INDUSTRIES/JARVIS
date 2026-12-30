"""Tests for the plugin GUI service layer and permission-confirmation contracts.

Pure unittest (no PySide6, no requests) so they run in CI and locally with only
PyYAML + Lua. GUI lifecycle wiring in jarvis_ui.py uses this module for every
package preview, permission decision and plugin card.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis_plugins import storage
from jarvis_plugins.manager import PluginManager
from jarvis_plugins.manifest import PERMISSIONS
from jarvis_plugins.package import build_package
from jarvis_plugins.runtime_registry import RuntimeRegistry
from jarvis_plugins import ui_service
from platform_adapter import supports_plugin_subprocesses

import yaml


class BasePluginGuiTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="jarvis-test-gui-")
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "plugin-home"
        self._env = mock.patch.dict(os.environ, {"JARVIS_PLUGIN_HOME": str(self.home)})
        self._env.start()
        self.mgr = PluginManager()

    def tearDown(self):
        try:
            self.mgr.close()
        finally:
            self._env.stop()
            self._tmp.cleanup()

    def _build_jarvis(self, name: str = "demo", plugin_id: str = "test.gui",
                      permissions=None, dependencies=None, code: str | None = None) -> Path:
        proj = self.tmp / name
        proj.mkdir(parents=True, exist_ok=True)
        manifest = {
            "name": name,
            "id": plugin_id,
            "version": "1.2.3",
            "description": "Плагин для тестов GUI",
            "author": "JARVIS Tests",
            "type": "custom",
            "runtime": {"name": "lua", "version": "5.4"},
            "entry": "entry.lua",
            "permissions": permissions if permissions is not None else ["ui.show", "job.run"],
            "dependencies": dependencies or [],
        }
        (proj / "manifest.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8")
        lua_code = code or (
            "function on_load() return {ok=true} end\n"
            "function on_command(input) "
            "local ok, err = pcall(function() return jarvis.ui.show('ping') end); "
            "return {ui_ok=ok, ui_err=tostring(err or '')} end\n"
            "function on_unload() return {ok=true} end\n"
        )
        (proj / "entry.lua").write_text(lua_code, encoding="utf-8")
        out = self.tmp / f"{name}.jarvis"
        return build_package(proj, out)


class NormalizePathTests(unittest.TestCase):
    def test_plain_and_file_url_paths(self):
        self.assertEqual(ui_service.normalize_local_path("/tmp/my pack.jarvis"), "/tmp/my pack.jarvis")
        self.assertEqual(ui_service.normalize_local_path("file:///tmp/my%20pack.jarvis"), "/tmp/my pack.jarvis")
        self.assertEqual(ui_service.normalize_local_path("file://localhost/tmp/a.jarvis"), "/tmp/a.jarvis")

    def test_cyrillic_percent_encoding_and_drop_url_type(self):
        url = "file:///tmp/%D0%9C%D0%BE%D0%B4%D1%83%D0%BB%D1%8C%201.0.jarvis"
        self.assertEqual(ui_service.normalize_local_path(url), "/tmp/Модуль 1.0.jarvis")
        # QUrl-like object exposing toString (as sometimes passed from Python)
        class FakeQUrl:
            def __str__(self):
                return "file:///tmp/a%20b.jarvis"
        self.assertEqual(ui_service.normalize_local_path(FakeQUrl()), "/tmp/a b.jarvis")

    def test_windows_drive_forms(self):
        self.assertEqual(ui_service.normalize_local_path("file:///C:/Users/a/My%20Pack.jarvis"),
                         "C:/Users/a/My Pack.jarvis")
        self.assertEqual(ui_service.normalize_local_path("file:///C|/Plugins/x.jarvis"),
                         "C:/Plugins/x.jarvis")
        self.assertEqual(ui_service.normalize_local_path("C:\\Plugins\\x.jarvis"),
                         "C:\\Plugins\\x.jarvis")

    def test_remote_urls_and_empty_rejected(self):
        for bad in ("https://github.com/a/b/releases/x.jarvis", "http://evil/x.jarvis", "sftp://x/a.jarvis", "", None):
            with self.assertRaises(ValueError):
                ui_service.normalize_local_path(bad)

    def test_extension_and_existence_checked(self):
        with self.assertRaises(ValueError):
            ui_service.check_jarvis_path("")
        with self.assertRaises(ValueError):
            ui_service.check_jarvis_path("/tmp/not-a-package.zip")
        with self.assertRaises(ValueError):
            ui_service.check_jarvis_path("/tmp/definitely-missing-12345.jarvis")


class PermissionCatalogTests(unittest.TestCase):
    def test_all_manifest_permissions_have_human_readable_info(self):
        self.assertEqual(set(PERMISSIONS), set(ui_service.PERMISSION_INFO.keys()))
        details = ui_service.permission_details(sorted(PERMISSIONS), ["ui.show"])
        self.assertEqual(len(details), len(PERMISSIONS))
        for d in details:
            self.assertTrue(d["title"])
            self.assertTrue(d["description"])
            self.assertIn(d["risk"], {"low", "medium", "high"})
            self.assertEqual(d["granted"], d["id"] == "ui.show")

    def test_filter_confirmable_permissions_strictly_limits_to_manifest(self):
        manifest = ["ui.show", "ui.panel"]
        selected = ["ui.show", "job.run", "system.shutdown", "root.all", "ui.show", 123, None]
        self.assertEqual(ui_service.filter_confirmable_permissions(manifest, selected), ["ui.show"])
        self.assertEqual(ui_service.filter_confirmable_permissions(manifest, "ui.show"), [])
        self.assertEqual(ui_service.filter_confirmable_permissions(manifest, None), [])
        self.assertEqual(ui_service.filter_confirmable_permissions(manifest, ["job.run"]), [])


class PackagePreviewTests(BasePluginGuiTest):
    def test_preview_valid_package_without_side_effects(self):
        pkg = self._build_jarvis(dependencies=[{"name": "dep.plugin", "version": ">=1.0.0"}])
        before = self.mgr.list_installed()
        prev = ui_service.inspect_package(pkg, self.mgr)
        self.assertTrue(prev["ok"], prev.get("error"))
        self.assertEqual(prev["id"], "test.gui")
        self.assertEqual(prev["name"], "demo")
        self.assertEqual(prev["version"], "1.2.3")
        self.assertEqual(prev["author"], "JARVIS Tests")
        self.assertEqual(prev["runtime"], "lua")
        self.assertFalse(prev["already_installed"])
        self.assertEqual(prev["granted_permissions"], [])
        self.assertEqual(prev["permissions"], ["ui.show", "job.run"])
        self.assertTrue(all(d["checked"] for d in prev["permission_details"]))
        self.assertEqual(len(prev["dependencies"]), 1)
        self.assertTrue(prev["dependencies"][0]["label"])
        self.assertIn("runtime_available", prev)
        # Preview must not install or write state
        self.assertEqual(self.mgr.list_installed(), before)

    def test_preview_marks_update_and_preselects_granted(self):
        pkg = self._build_jarvis()
        self.mgr.install(str(pkg), grant_permissions=False)
        self.mgr.set_granted_permissions("test.gui", ["ui.show"])
        prev = ui_service.inspect_package(pkg, self.mgr)
        self.assertTrue(prev["ok"])
        self.assertTrue(prev["already_installed"])
        self.assertEqual(prev["installed_version"], "1.2.3")
        checked = {d["id"]: d["checked"] for d in prev["permission_details"]}
        self.assertEqual(checked, {"ui.show": True, "job.run": False})

    def test_preview_corrupted_zip_and_wrong_extension(self):
        bad = self.tmp / "broken.jarvis"
        bad.write_bytes(b"this is definitely not a zip archive")
        prev = ui_service.inspect_package(bad, self.mgr)
        self.assertFalse(prev["ok"])
        self.assertTrue(prev["error"])
        self.assertEqual(self.mgr.list_installed(), [])

        txt = self.tmp / "readme.txt"
        txt.write_text("hello", encoding="utf-8")
        prev2 = ui_service.inspect_package(f"file://{txt}", self.mgr)
        self.assertFalse(prev2["ok"])
        self.assertIn(".jarvis", prev2["error"])

        prev3 = ui_service.inspect_package("https://example.com/plugin.jarvis", self.mgr)
        self.assertFalse(prev3["ok"])
        self.assertIn("URL", prev3["error"])

    def test_preview_zip_slip_rejected(self):
        import zipfile
        evil = self.tmp / "evil.jarvis"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../escape.txt", "pwn")
            zf.writestr("manifest.yaml", "id: evil.mod\nname: evil\nversion: 1.0.0\n")
        prev = ui_service.inspect_package(evil, self.mgr)
        self.assertFalse(prev["ok"])


class CardsAndPromptsTests(BasePluginGuiTest):
    def test_install_default_grants_no_permissions(self):
        pkg = self._build_jarvis()
        # Positional default: even a caller forgetting grant_permissions gets NO rights.
        info = self.mgr.install(str(pkg))
        self.assertEqual(info["granted_permissions"], [])
        self.assertFalse(info["permissions_confirmed"])
        card = ui_service.build_plugin_cards([info], subprocess_supported=True)[0]
        self.assertTrue(card["needs_permission_confirm"])
        self.assertEqual(card["granted_count"], 0)
        self.assertEqual(card["requested_count"], 2)
        self.assertEqual(card["missing_permissions"], ["ui.show", "job.run"])
        self.assertIn("Выданные права (0/2)", card["details_text"])
        self.assertIn("Каталог:", card["details_text"])

    def test_needs_confirmation_and_prompt_payload_lifecycle(self):
        pkg = self._build_jarvis(permissions=["ui.show"])
        self.mgr.install(str(pkg), grant_permissions=False)
        item = self.mgr.get_plugin("test.gui")
        self.assertTrue(ui_service.needs_permission_confirmation(item))
        payload = ui_service.permission_prompt_payload(item, "start")
        self.assertEqual(payload["action"], "start")
        self.assertEqual(payload["pluginId"], "test.gui")
        self.assertEqual(payload["missing"], ["ui.show"])
        self.assertTrue(all(d["checked"] for d in payload["permission_details"]))

        # User explicitly confirms EMPTY list -> confirmed, still no permissions granted.
        self.mgr.set_granted_permissions("test.gui", [])
        item = self.mgr.get_plugin("test.gui")
        self.assertFalse(ui_service.needs_permission_confirmation(item))
        self.assertEqual(item["granted_permissions"], [])
        self.assertTrue(item["permissions_confirmed"])

        payload_save = ui_service.permission_prompt_payload(item, "save")
        self.assertEqual(payload_save["action"], "save")
        self.assertEqual(payload_save["actionTitle"], "сохранения разрешений")

    def test_plugin_without_permissions_needs_no_prompt(self):
        self.assertFalse(ui_service.needs_permission_confirmation({"permissions": [], "permissions_confirmed": False}))

    def test_cards_handle_broken_manifest_entries(self):
        card = ui_service.build_plugin_cards([{
            "id": "broken", "name": "broken", "status": "error", "last_error": "Manifest YAML broken",
        }], subprocess_supported=True)[0]
        self.assertEqual(card["granted_count"], 0)
        self.assertEqual(card["requested_count"], 0)
        self.assertFalse(card["is_running"])
        self.assertEqual(card["status_label"], "Ошибка")

    def test_runtime_cards_respect_platform_limits(self):
        infos = [{
            "name": "lua", "title": "Lua 5.4+", "available": True, "detail": "Lua 5.5",
            "install_hint": "pacman -S lua", "supports_host_api": True,
        }]
        ok_card = ui_service.build_runtime_cards(infos, subprocess_supported=True)[0]
        self.assertTrue(ok_card["available"])
        self.assertEqual(ok_card["status_label"], "ДОСТУПЕН")

        android_card = ui_service.build_runtime_cards(infos, subprocess_supported=False)[0]
        self.assertFalse(android_card["available"])
        self.assertIn("Android", android_card["install_hint"])
        self.assertIn("ОТКЛЮЧЁН", android_card["status_label"])


class SecurityDefaultsAndLuaIntegrationTests(BasePluginGuiTest):
    def _lua_ok(self) -> bool:
        ok, _ = RuntimeRegistry().ensure_available("lua")
        return bool(ok) and supports_plugin_subprocesses()

    def test_legacy_or_missing_state_never_grants_all_permissions(self):
        # Plugin files placed on disk directly (no install(), no state entry)
        pkg = self._build_jarvis()
        self.mgr.install(str(pkg), grant_permissions=False)
        state_file = storage.state_path()
        self.assertTrue(state_file.exists(), f"Expected state file {state_file}")
        data = json.loads(state_file.read_text(encoding="utf-8"))
        # Simulate legacy state entry with no granted_permissions field
        data["plugins"]["test.gui"] = {"enabled": True, "status": "installed"}
        state_file.write_text(json.dumps(data), encoding="utf-8")
        mgr2 = PluginManager()
        try:
            item = mgr2.get_plugin("test.gui")
            self.assertIsNotNone(item)
            self.assertEqual(item["granted_permissions"], [])
            self.assertFalse(item["permissions_confirmed"])
        finally:
            mgr2.close()

        # Simulate installed/ folder with no state record at all
        state_file.write_text(json.dumps({"plugins": {}, "config": {}}), encoding="utf-8")
        mgr3 = PluginManager()
        try:
            item = mgr3.get_plugin("test.gui")
            self.assertIsNotNone(item)
            self.assertEqual(item["granted_permissions"], [])
        finally:
            mgr3.close()

    def test_confirmed_permissions_enforced_live_in_lua(self):
        if not self._lua_ok():
            self.skipTest("Lua runtime недоступен на этой машине")
        pkg = self._build_jarvis(permissions=["ui.show"])
        self.mgr.install(str(pkg), grant_permissions=False)

        # First run WITHOUT confirmation/grant: sandbox blocks ui.show
        r1 = self.mgr.run("test.gui", event="command")
        self.assertTrue(r1.ok, r1.error)
        self.assertFalse(r1.data["value"]["ui_ok"])

        # Even if caller passes extra permissions outside manifest, only manifest ones stick
        allowed = ui_service.filter_confirmable_permissions(
            ["ui.show"], ["ui.show", "job.run", "system.shutdown"]
        )
        self.assertEqual(allowed, ["ui.show"])
        self.mgr.set_granted_permissions("test.gui", allowed)
        r2 = self.mgr.run("test.gui", event="command")
        self.assertTrue(r2.ok, r2.error)
        self.assertTrue(r2.data["value"]["ui_ok"], r2.data)

        # Revoke live: next syscall in the SAME running process must be denied again
        self.mgr.set_granted_permissions("test.gui", [])
        r3 = self.mgr.run("test.gui", event="command")
        self.assertTrue(r3.ok, r3.error)
        self.assertFalse(r3.data["value"]["ui_ok"])
        self.mgr.stop("test.gui")

    def test_install_never_auto_installs_dependencies_without_confirmation(self):
        from jarvis_plugins.dependencies import DependencyConfirmationError
        dep_pkg = self._build_jarvis(name="depproj", plugin_id="dep.mod", permissions=["ui.show"])
        self.mgr.install(str(dep_pkg), grant_permissions=False)

        pkg = self._build_jarvis(name="mainproj", plugin_id="main.mod",
                                 dependencies=[{"name": "dep.mod", "version": ""}])
        prev = ui_service.inspect_package(pkg, self.mgr)
        self.assertTrue(prev["ok"])
        self.assertTrue(prev["has_required_dependencies"])
        self.assertEqual(prev["dependencies"][0]["name"], "dep.mod")

        # Without explicit confirmation install must abort and not touch main.mod.
        with self.assertRaises(DependencyConfirmationError) as ctx:
            self.mgr.install(str(pkg), grant_permissions=False, allow_dependencies=False)
        plan_ids = [d.get("id") for d in ctx.exception.plan]
        self.assertIn("dep.mod", plan_ids)
        self.assertIsNone(self.mgr.get_plugin("main.mod"))

        # Even WITH dependency install confirmation, dependencies never receive automatic rights.
        self.mgr.install(str(pkg), grant_permissions=False, allow_dependencies=True)
        dep_after = self.mgr.get_plugin("dep.mod")
        main_after = self.mgr.get_plugin("main.mod")
        self.assertIsNotNone(main_after)
        self.assertEqual(main_after["granted_permissions"], [])
        self.assertEqual(dep_after["granted_permissions"], [])
        self.assertFalse(dep_after["permissions_confirmed"])

    def test_explicit_grant_on_main_plugin_does_not_grant_dependencies(self):
        dep_pkg = self._build_jarvis(name="depproj2", plugin_id="dep.two", permissions=["ui.show"])
        self.mgr.install(str(dep_pkg), grant_permissions=False)
        pkg = self._build_jarvis(name="mainproj2", plugin_id="main.two", permissions=["ui.show"],
                                 dependencies=[{"name": "dep.two", "version": ""}])
        # Even an explicit grant_permissions=True for the requested package must not spill onto dependencies.
        self.mgr.install(str(pkg), grant_permissions=True, allow_dependencies=True)
        self.assertEqual(self.mgr.get_plugin("main.two")["granted_permissions"], ["ui.show"])
        dep = self.mgr.get_plugin("dep.two")
        self.assertEqual(dep["granted_permissions"], [])
        self.assertFalse(dep["permissions_confirmed"])

    def test_update_never_silently_grants_new_manifest_permissions(self):
        pkg_v1 = self._build_jarvis(name="up1", plugin_id="test.update", permissions=["ui.show"])
        # v1 in v1-named folder, v2 built with higher version
        self.mgr.install(str(pkg_v1), grant_permissions=False)
        self.mgr.set_granted_permissions("test.update", ["ui.show"])
        self.assertTrue(self.mgr.get_plugin("test.update")["permissions_confirmed"])

        v2proj = self.tmp / "up_v2"
        self._build_jarvis(name="up_v2", plugin_id="test.update",
                           permissions=["ui.show", "job.run"])
        # Rewrite version in v2 manifest and rebuild
        import shutil
        mpath = v2proj / "manifest.yaml"
        m = yaml.safe_load(mpath.read_text(encoding="utf-8"))
        m["version"] = "1.2.4"
        mpath.write_text(yaml.safe_dump(m), encoding="utf-8")
        shutil.rmtree(v2proj / "dist", ignore_errors=True)
        from jarvis_plugins.package import build_package as bp
        pkg_v2 = bp(v2proj, self.tmp / "test.update-1.2.4.jarvis")

        updated = self.mgr.install(str(pkg_v2), grant_permissions=False)
        self.assertEqual(updated["version"], "1.2.4")
        self.assertEqual(updated["granted_permissions"], ["ui.show"])
        self.assertTrue(updated["permissions_confirmed"])
        self.assertNotIn("job.run", updated["granted_permissions"])

    def test_unconfirmed_empty_grant_stays_unconfirmed_after_reinstall(self):
        pkg = self._build_jarvis(name="unconf", plugin_id="test.unconf", permissions=["ui.show"])
        self.mgr.install(str(pkg), grant_permissions=False)
        # Explicit denial of all permissions (empty list confirmed) is respected
        self.mgr.set_granted_permissions("test.unconf", [])
        item = self.mgr.get_plugin("test.unconf")
        self.assertTrue(item["permissions_confirmed"])
        self.assertEqual(item["granted_permissions"], [])
        # Reinstall without grant flag preserves explicit confirmation and empty grants
        again = self.mgr.install(str(pkg), grant_permissions=False)
        self.assertTrue(again["permissions_confirmed"])
        self.assertEqual(again["granted_permissions"], [])


if __name__ == "__main__":
    unittest.main()
