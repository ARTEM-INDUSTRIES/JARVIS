# YAML Command Reference

JARVIS loads user-defined commands from the `commands/` directory at startup.
Each command is stored in a separate `.yaml` file. After editing a command,
restart JARVIS to load the changes.

This reference documents the command types and fields currently supported by
`command_manager.py`. It does not list removed or planned features.

## Common fields

Every command must define:

| Field | Type | Description |
|---|---|---|
| `name` | string | Non-empty command name. |
| `type` | string | One of the supported types listed below. |
| `triggers` | list of strings | One or more non-empty phrases that activate the command. |

## Supported command types

### `voice`

Selects and returns a random response.

Required field:

- `response`: a non-empty list of non-empty strings.

Example:

```yaml
name: greeting
type: voice
triggers:
  - hello jarvis
  - good morning
response:
  - Hello!
  - Good morning!
```

### `show`

Requests a sequence of built-in presentation steps. The `steps` field must be
a non-empty list containing only `weather`, `news`, and/or `closing`.

Example:

```yaml
name: morning_show
type: show
triggers:
  - start the morning show
steps:
  - weather
  - news
  - closing
closing: "Have a great day!"
```

Weather and news data use the application's existing configuration and
integrations.

### `web`

Opens an HTTP or HTTPS URL in the default browser.

Required field:

- `url`: a valid HTTP(S) URL. URLs containing embedded usernames or passwords
  are rejected.

Example:

```yaml
name: open_docs
type: web
triggers:
  - open the documentation
url: https://example.com/docs
```

### `file`

Opens an existing local file or directory using the operating system's
configured application.

Required field:

- `path`: a path to an existing file or directory. A leading `~` is expanded
  to the current user's home directory.

Example:

```yaml
name: open_workspace
type: file
triggers:
  - open my workspace
path: ~/JarvisWorkspace
```

### `job`

Starts a background process. The process is launched directly, without a shell.

Required field:

- `command`: a non-empty list of process arguments. Each item must be a
  string or number; values are converted to strings.

Example:

```yaml
name: start_worker
type: job
triggers:
  - start the worker
command:
  - python
  - worker.py
```

Only add job commands that you trust. They run with the permissions of the
current user. Do not put shell syntax such as pipes or redirections in the
argument list.

### `terminate`

Stops background processes previously started by JARVIS `job` commands.

Example:

```yaml
name: stop_jobs
type: terminate
triggers:
  - stop background jobs
```

This type does not accept a process command; it acts on jobs tracked by the
current JARVIS process.

### `shutdown`

Terminates the JARVIS application and first stops its tracked background jobs.
It does not shut down the computer.

Optional field:

- `response`: a string spoken before the application exits.

Example:

```yaml
name: exit_jarvis
type: shutdown
triggers:
  - quit jarvis
response: "Goodbye."
```

## Trigger matching

JARVIS checks exact trigger matches first. A trigger can match a phrase even
when additional words appear before or after it.

Fuzzy matching is also available for:

| Type | Similarity threshold |
|---|---:|
| `voice` | 88 |
| `show` | 88 |
| `web` | 85 |

Fuzzy matching compares nearby word windows and avoids selecting a command
when the two best candidates are too close in score.

The `job`, `terminate`, and `shutdown` types require exact trigger matches.
This reduces accidental process launches and application exits.

## Validation and loading

- The YAML root must be an object.
- `name` must be non-empty.
- `type` must be one of: `voice`, `terminate`, `shutdown`, `job`,
  `show`, `web`, or `file`.
- `triggers` must be a non-empty list of non-empty strings.
- Invalid command files are logged and skipped; other valid commands can still
  load.
- JARVIS currently loads files matching `commands/*.yaml` at startup.
- Restart JARVIS after changing command files.

