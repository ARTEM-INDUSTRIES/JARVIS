# Contributing to JARVIS

Before making changes, read the root-level \`AGENTS.md\` and \`CONTRIBUTING.md\`. These files contain the project's required contribution rules.

## Setting Up the Environment

On Linux:

~~~bash
git clone https://github.com/ARTEM-INDUSTRIES/JARVIS.git
cd JARVIS
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r desktop-build-requirements.txt
~~~

On Windows PowerShell:

~~~powershell
git clone https://github.com/ARTEM-INDUSTRIES/JARVIS.git
Set-Location JARVIS
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r desktop-build-requirements.txt
~~~

Release code must remain compatible with Python 3.11.

## Running the Application

The main launch command for the desktop application is:

~~~bash
python jarvis_ui.py
~~~

Make sure the project's virtual environment is active.

## Checks

Run checks relevant to the files you changed. For example, check Python syntax with:

~~~bash
python -m compileall -q .
~~~

Use the actual test commands defined by the project and CI. Do not report tests as passing if they were not run. If a target platform is unavailable, state that explicitly.

For QML changes, verify that the interface loads and test the affected flows. For platform-specific changes, test each affected operating system where possible.

## Branches and Commits

Use short branch names with one of these prefixes:

- \`feature/\` — new functionality;
- \`fix/\` — bug fixes;
- \`improve/\` — improvements;
- \`docs/\` — documentation;
- \`refactor/\` — code restructuring;
- \`test/\` — tests;
- \`ci/\` — CI/CD.

Commit messages should be specific and preferably follow the format \`type(scope): short description\`. Add the required trailer from \`AGENTS.md\` at the end of the commit message.

## Change Requirements

- Keep each pull request focused on one task.
- Do not add dependencies without a clear need.
- Handle expected errors explicitly.
- Do not block the GUI thread with long-running operations.
- Keep platform-specific code in \`platform_adapter.py\`.
- Do not broaden file permissions or system access without approval.
- Do not add hidden microphone recording, data collection, or undisclosed network requests.
- Never commit secrets or personal file paths.
- Do not modify \`backups/\` or \`.backups/\`.

## Pull Requests

Pull request titles must follow \`CONTRIBUTING.md\`. The description must contain these three sections in this exact order:

~~~markdown
## 1. What was added?

## 2. Why is it needed?

## 3. How was it tested?
~~~

In the testing section, list only checks that were actually performed and clearly state what was not tested.
