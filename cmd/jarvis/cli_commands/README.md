# JARVIS CLI command adapters

This package is the Go entry-point adapter for the plugin and runtime CLI.

- `plugin.go` handles `jarvis plugin ...`.
- `runtime.go` handles `jarvis runtime ...`.
- `dispatch.go` locates Python and forwards arguments to the existing
  `jarvis_plugins` package. The Python package remains the single source of
  truth for plugin lifecycle, package validation, permissions, and runtimes.

The adapter searches for Python in this order:

1. `JARVIS_PYTHON` when explicitly configured;
2. the repository-local `.venv`;
3. `python3` and then `python` on PATH.

Run `python -m pip install -e .` from the repository root before invoking
plugin commands. Use `JARVIS_PYTHON` to select a specific interpreter when
the desired environment is not discoverable automatically.
