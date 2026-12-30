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

    def test_runtime_commands_are_registered(self) -> None:
        args = build_parser().parse_args(["runtime", "list"])
        self.assertEqual(args.command, "runtime")
        self.assertEqual(args.runtime_cmd, "list")
        self.assertTrue(callable(args.func))


if __name__ == "__main__":
    unittest.main()
