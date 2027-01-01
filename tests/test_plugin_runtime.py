from pathlib import Path

import pytest
import yaml

from plugin_runtime import PluginRuntimeManager


def write_plugin(root: Path, permissions=None, entry=None):
    folder = root / "com.example.test"
    (folder / "script").mkdir(parents=True)
    manifest = {
        "id": "com.example.test",
        "name": "Test plugin",
        "version": "1.0.0",
        "api_version": "1",
        "entry": "script/entry.lua",
        "permissions": permissions if permissions is not None else ["commands", "events", "voice", "storage"],
    }
    (folder / "manifest.yaml").write_text(
        yaml.safe_dump(manifest), encoding="utf-8"
    )
    (folder / "script" / "entry.lua").write_text(
        entry or """
J.events.on("startup", function()
    J.log.info("started")
end)
J.commands.register("hello", function(ctx)
    J.voice.say("Hello from plugin")
end)
""",
        encoding="utf-8",
    )
    return folder


def test_lua_plugin_startup_and_voice_command(tmp_path):
    spoken = []
    manager = PluginRuntimeManager(tmp_path, spoken.append)
    write_plugin(tmp_path)

    manager.load_all(force=True)

    assert len(manager.plugins) == 1
    assert manager.dispatch("Jarvis, hello please")
    assert spoken == ["Hello from plugin"]

    manager.shutdown()
    assert manager.plugins == []


def test_russian_plugin_command_is_registered_and_spoken(tmp_path):
    spoken = []
    manager = PluginRuntimeManager(tmp_path, spoken.append)
    write_plugin(
        tmp_path,
        entry='''
J.commands.register("привет", function(ctx)
    J.voice.say("Привет! Это фраза из плагина.")
end)
''',
    )

    assert manager.dispatch("Джарвис, привет")
    assert spoken == ["Привет! Это фраза из плагина."]


def test_command_names_are_case_insensitive_for_unicode(tmp_path):
    spoken = []
    manager = PluginRuntimeManager(tmp_path, spoken.append)
    write_plugin(
        tmp_path,
        entry='''
J.commands.register("ПРИВЕТ", function(ctx)
    J.voice.say("Сработало")
end)
''',
    )

    assert manager.dispatch("Джарвис, привет")
    assert spoken == ["Сработало"]


def test_manifest_permissions_are_enforced(tmp_path):
    spoken = []
    manager = PluginRuntimeManager(tmp_path, spoken.append)
    write_plugin(tmp_path, permissions=["events", "voice"])

    manager.load_all(force=True)

    assert manager.plugins == []
    assert not manager.dispatch("hello")
    assert spoken == []


def test_legacy_sdk_manifest_without_permissions_remains_compatible(tmp_path):
    spoken = []
    manager = PluginRuntimeManager(tmp_path, spoken.append)
    folder = write_plugin(tmp_path)
    manifest_path = folder / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("permissions")
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")

    manager.load_all(force=True)

    assert manager.dispatch("hello")
    assert spoken == ["Hello from plugin"]
