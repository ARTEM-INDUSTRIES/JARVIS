from __future__ import annotations

import unittest

from jarvis_plugins.cli import build_parser


class PluginCliEntrypointTests(unittest.TestCase):
    def test_plugin_commands_are_registered(self) -> None:
        parser = build_parser()
        samples = {
            "init": ["./sample-plugin"],
            "build": ["./sample-plugin"],
            "validate": ["./sample-plugin"],
            "run": ["./sample-plugin"],
            "install": ["./sample.jarvis"],
            "list": [],
            "info": ["demo.plugin"],
        }
        for command, arguments in samples.items():
            with self.subTest(command=command):
                args = parser.parse_args(["plugin", command, *arguments])
                self.assertEqual(args.plugin_cmd, command)
                self.assertTrue(callable(args.func))

    def test_permissions_commands_are_registered(self) -> None:
        parser = build_parser()
        permissions = parser.parse_args(["plugin", "permissions", "demo.plugin"])
        self.assertEqual(permissions.plugin_cmd, "permissions")
        grant = parser.parse_args(["plugin", "grant", "demo.plugin", "voice.speak"])
        self.assertEqual(grant.plugin_cmd, "grant")
        self.assertEqual(grant.permissions, ["voice.speak"])

    def test_install_does_not_grant_permissions_by_default(self) -> None:
        args = build_parser().parse_args(["plugin", "install", "./demo.jarvis"])
        self.assertFalse(args.grant_permissions)
        explicit = build_parser().parse_args(
            ["plugin", "install", "./demo.jarvis", "--grant-permissions"]
        )
        self.assertTrue(explicit.grant_permissions)

    def test_run_requires_explicit_flag_for_noninteractive_grant(self) -> None:
        args = build_parser().parse_args(["plugin", "run", "./demo-plugin"])
        self.assertFalse(args.grant_permissions)


if __name__ == "__main__":
    unittest.main()
