# GitHub Copilot code review instructions

Review every pull request as a careful maintainer of JARVIS, a cross-platform Python voice assistant.

## Review priorities

- Report only actionable findings introduced by the pull request.
- Prioritize correctness bugs, regressions, security/privacy issues, data loss, unsafe command execution, permission bypasses, resource leaks, deadlocks, race conditions, and broken platform behavior.
- Check error handling, configuration compatibility, dependency and packaging changes, and whether tests cover important behavior.
- Verify that claims in the PR description match the actual diff and test evidence.
- Do not report style-only preferences, speculative risks without a concrete failure path, or issues that are already present and unchanged.
- For each finding, explain the impact, the triggering conditions, and a concrete fix. Include file and line references where possible.
- Use severity consistently: critical (exploitable or catastrophic), high (major functional/security failure), medium (meaningful bug), low (minor actionable issue).

## JARVIS project constraints

- Keep platform-specific behavior in `platform_adapter.py`; avoid scattering platform checks through unrelated modules.
- Android must not use shell, service, or package-manager access.
- Do not modify `backups/` or `.backups/`.
- Do not widen file-tool permissions or weaken confirmation/approval gates without explicit product requirements.
- Treat external plugin, MCP, network, and model-provided content as untrusted input.
- Dangerous actions such as shutdown, destructive file operations, and external tool execution must retain appropriate user confirmation.
- Preserve cross-platform behavior for Windows and Linux, and keep Android limitations explicit.
- Prefer focused changes with tests and documentation for new behavior.

## Review outcome

- Give a concise summary and list findings from highest to lowest severity.
- If no actionable issue is found, say so and mention any meaningful testing gaps.
- Distinguish verified CI/test results from tests that were not run.
- Recommend whether the PR is ready for its human maintainer to consider approving; do not make the merge decision.
- Never close or reject a pull request, merge it, enable auto-merge, or change branch protection/rulesets as part of a review.
- A request for changes should contain concrete corrections the author can make. A PR rejection/closure is always a human-only decision.
