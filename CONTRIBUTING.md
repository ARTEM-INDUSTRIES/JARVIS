# Contributing to JARVIS

Thank you for your interest in contributing to JARVIS! These guidelines help keep changes understandable, reviewable, and safe.

By participating, you agree to communicate respectfully and focus discussion on the code and the problem being solved.

## 1. Before you start

- Search existing issues and pull requests before starting substantial work.
- For a large feature or architectural change, open an issue or discussion first so the approach can be agreed on.
- Keep each pull request focused on one problem or one coherent feature.
- Do not include unrelated formatting changes, generated build output, or temporary files.

## 2. Branch names

Create a short, descriptive branch from the current `main` branch. Use lowercase words separated by hyphens.

| Branch prefix | Use |
| --- | --- |
| `feature/` | New functionality |
| `fix/` | Bug fixes |
| `improve/` | Improvements to existing behavior or performance |
| `docs/` | Documentation-only changes |
| `refactor/` | Internal restructuring without intended behavior changes |
| `test/` | Tests and test infrastructure |
| `ci/` | CI/CD and GitHub Actions changes |

Examples:

```text
feature/voice-settings
fix/windows-archive-layout
improve/startup-performance
docs/installation-guide
refactor/platform-adapter
test/android-build-checks
ci/release-workflow
```

Avoid vague names such as `updates`, `stuff`, or `my-branch`.

## 3. Code conventions

- Prefer clear, readable code over clever or overly compact implementations.
- Keep functions and classes focused on one responsibility.
- Use descriptive names for variables, functions, classes, and files.
- Follow the existing style and conventions of the language and surrounding code.
- Avoid unnecessary dependencies. Explain why a new dependency is needed.
- Handle expected errors explicitly; do not silently swallow exceptions.
- Do not claim an operation succeeded unless its result has been checked.
- Keep platform-specific code in the appropriate platform-specific module.
- Preserve compatibility across supported platforms when changing shared code.

### Comments and documentation

Code comments and docstrings are **optional**; contributors are not required to comment every function, class, or block of code.

Add comments or docstrings when they genuinely help explain non-obvious logic, important decisions, constraints, or public interfaces. Avoid comments that merely repeat what the code already makes clear. Prefer readable code over unnecessary comments.

### Python

- Use Python 3.11-compatible syntax for code that participates in the release build.
- Prefer the standard library when it is sufficient.
- Keep imports organized and remove unused imports.
- Use `pathlib` for filesystem paths where practical.
- Avoid hard-coded machine-specific paths.
- Avoid broad `except Exception` blocks unless there is a clear boundary where the exception is logged and handled safely.
- Keep long-running or blocking work off the GUI thread.
- Communicate with the Qt interface through the established signals and threading patterns.

### QML and interface

- Keep UI components consistent with the existing JARVIS design.
- Use clear object and property names.
- Avoid putting business logic in QML when it belongs in Python.
- Check that UI changes remain usable at supported desktop and mobile sizes.
- Ensure controls have meaningful labels and accessible interaction states.

### Platform-specific behavior

- Check platform capabilities instead of assuming that a command or service exists.
- Do not invoke Linux-only commands on Windows or desktop shell commands on Android.
- Keep Android permissions and filesystem access as narrow as possible.
- Provide a clear unsupported-platform response instead of silently attempting an unavailable operation.

### Security and user data

- Never commit passwords, API keys, access tokens, private URLs, personal data, or local configuration containing secrets.
- Do not weaken file-access restrictions or command validation without a clear security rationale.
- Treat web pages, downloaded files, and model-generated commands as untrusted.
- Destructive file operations and system changes must be explicit and carefully guarded.
- Do not add hidden microphone recording, background data collection, or undisclosed network requests.
- Do not ask users to disable antivirus or operating-system security protections to run a build.

## 4. Pull request titles

Every pull request **must** have a specific title that follows this format:

```text
<type>(<scope>): <short description>
```

The scope is optional. Keep the type and scope lowercase, and make the description short and specific.

Use one of these types:

| Type | When to use it | Example |
| --- | --- | --- |
| `feat` | Add a new feature | `feat(agent): add voice commands` |
| `fix` | Fix a bug | `fix(audio): prevent duplicate wake-word triggers` |
| `improve` | Improve existing behavior or usability | `improve(ui): simplify settings layout` |
| `perf` | Improve performance or resource usage | `perf(startup): reduce initialization time` |
| `docs` | Documentation changes | `docs: update installation guide` |
| `refactor` | Internal restructuring without intended behavior changes | `refactor(audio): isolate input backend` |
| `test` | Add or update tests | `test(api): cover device discovery` |
| `build` | Build system or dependency changes | `build: update deployment dependencies` |
| `ci` | CI/CD workflow changes | `ci: validate release artifacts` |
| `chore` | Maintenance that does not fit another type | `chore: update ignore rules` |

For a new feature, use `feat:` in the pull request title. The word `feature` is used as a branch prefix (for example, `feature/voice-settings`), not as the pull request title type.

Avoid generic titles such as `Update files`, `Changes`, or `Fixes`.

Commit messages should use the same format where practical:

```text
<type>(<scope>): <short description>
```

### Release-note categories

The automated release-note generator uses these prefixes:

- `feat:` → **Added**
- `fix:` → **Fixed**
- `improve:` and `perf:` → **Improved**

Other types are not included in those three user-facing sections. Keep this mapping in sync with the release workflow if it changes.

## 5. Pull request description

Every pull request description **must** contain the following three headings, in this order. Fill in each section with specific information:

```markdown
## 1. What was added?

Describe the new functionality, changes, or files.

## 2. Why is it needed?

Explain the problem being solved or the reason for the change.

## 3. How was it tested?

List the checks, commands, and tests you ran, and their results.
Mention anything that was not tested.
```

These three sections are required for every pull request. Do not leave a section empty; write `Not applicable` and explain briefly when a section genuinely does not apply.

Screenshots or a short video showing a working feature are **optional**, not a requirement. They are welcome when they make a UI change or new behavior easier to understand. Add them to the relevant section of the pull request description.

## 6. Tests and validation

Before opening a pull request:

1. Run the tests relevant to the code you changed.
2. Run Python syntax checks for modified Python modules.
3. Check QML files when changing the interface.
4. Verify platform-specific behavior where practical.
5. Update documentation and configuration examples if behavior changed.
6. Review the final diff and remove temporary files, local build output, and secrets.

In section **3. How was it tested?**, state what you actually ran and the result. Do not claim that a platform was tested if you only inspected the code or ran tests on a different platform. Clearly list untested platforms and checks.

The repository's GitHub Actions workflows also validate and build the supported release targets. A green CI run is required before merging changes that affect the release pipeline.

## 7. Conduct

- Be respectful, patient, and constructive.
- Critique code and ideas, not people.
- Explain disagreements with technical reasoning.
- Accept that maintainers may request changes or decline a contribution.
- Do not spam issues, pull requests, discussions, or maintainers.
- Do not publish another person's private information or credentials.
- Report security issues privately to the repository maintainer rather than posting exploitable details in a public issue.

## 8. Questions

For bugs and feature requests, use the repository's GitHub Issues. For broader design discussions, use GitHub Discussions if enabled.

Thank you for helping improve JARVIS!
