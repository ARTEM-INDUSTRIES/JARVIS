from __future__ import annotations

import unittest

from jarvis_plugins.cli import build_parser


class PluginCliEntrypointTests(unittest.TestCase):
    def test_plugin_init_is_registered(self) -> None:
        args = build_parser().parse_args(["plugin", "init", "./sample-plugin"])
        self.assertEqual(args.command, "plugin")
        self.assertEqual(args.plugin_cmd, "init")
        self.assertEqual(args.path, "./sample-plugin")
        self.assertTrue(callable(args.func))

    def test_plugin_build_validate_and_run_are_registered(self) -> None:
        parser = build_parser()
        for command in ("build", "validate", "run"):
            with self.subTest(command=command):
                args = parser.parse_args(["plugin", command, "./sample-plugin"])
                self.assertEqual(args.plugin_cmd, command)
                self.assertTrue(callable(args.func))

    def test_permission_management_commands_are_registered(self) -> None:
        parser = build_parser()
        permissions = parser.parse_args(["plugin", "permissions", "demo.plugin"])
        self.assertEqual(permissions.plugin_cmd, "permissions")
        grant = parser.parse_args(["plugin", "grant", "demo.plugin", "voice.speak"])
        self.assertEqual(grant.plugin_cmd, "grant")
        self.assertEqual(grant.permissions, ["voice.speak"])

    def test_permission_grants_are_opt_in(self) -> None:
        parser = build_parser()
        install = parser.parse_args(["plugin", "install", "./demo.jarvis"])
        self.assertFalse(install.grant_permissions)
        install_with_grant = parser.parse_args(
            ["plugin", "install", "./demo.jarvis", "--grant-permissions"]
        )
        self.assertTrue(install_with_grant.grant_permissions)
        run = parser.parse_args(["plugin", "run", "./demo-plugin"])
        self.assertFalse(run.grant_permissions)

    def test_runtime_commands_are_registered(self) -> None:
        args = build_parser().parse_args(["runtime", "list"])
        self.assertEqual(args.command, "runtime")
        self.assertEqual(args.runtime_cmd, "list")
        self.assertTrue(callable(args.func))


if __name__ == "__main__":
    unittest.main()
