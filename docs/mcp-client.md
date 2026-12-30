# JARVIS MCP Client

JARVIS acts only as an MCP client. It connects to third-party MCP servers; it does not expose an MCP server endpoint.

## Supported transports

- STDIO for local MCP processes.
- Streamable HTTP for remote MCP endpoints.

The implementation uses the official MCP Python SDK (package mcp). It does not implement JSON-RPC or MCP transports itself.

## Dedicated per-user MCP configuration

MCP connections are stored separately from the application's shared \`config.yaml\`. JARVIS never writes MCP server entries to the repository's \`config.yaml\`, and the MCP manager does not download or modify that file.

On first MCP use, JARVIS creates a private, MCP-only \`mcp.yaml\` file:

- Linux: \`~/.config/jarvis/mcp.yaml\` (or \`$XDG_CONFIG_HOME/jarvis/mcp.yaml\`)
- Windows: \`%APPDATA%/Jarvis/mcp.yaml\`
- macOS: \`~/Library/Application Support/Jarvis/mcp.yaml\`

The file is created locally with owner-only permissions on POSIX systems. It is not downloaded from GitHub and is not overwritten if it already exists. To use a different path, set \`JARVIS_MCP_CONFIG\`. The legacy \`JARVIS_CONFIG\` variable is intentionally not used for MCP, so the application's \`--config\` path cannot redirect MCP writes into the repository.

Example:

    servers:
      filesystem:
        enabled: false
        transport: stdio
        command: npx
        args:
          - -y
          - "@modelcontextprotocol/server-filesystem"
          - "/home/user/JarvisWorkspace"
        env: {}
      remote_docs:
        enabled: false
        transport: streamable_http
        url: "https://example.com/mcp"
        headers:
          Authorization: "Bearer \${MCP_REMOTE_TOKEN}"

Set \`enabled: true\` only for servers you trust and want JARVIS to connect to automatically. STDIO launches the configured executable as a subprocess without invoking a shell. On Android, STDIO is disabled; remote Streamable HTTP remains available.

Use environment variables for secrets. For example, set \`MCP_REMOTE_TOKEN\` in the environment before launching JARVIS. The desktop UI can also store an HTTP token in the operating system keyring; the token itself is not written to \`mcp.yaml\`. Do not commit credentials to YAML files.

Remote plain HTTP endpoints are rejected by default. Use HTTPS, or explicitly set \`allow_insecure_http: true\` for a trusted development endpoint. Localhost HTTP is allowed.

Legacy files using an \`mcp:\` / \`servers:\` section remain readable if explicitly passed to the MCP manager, but new UI changes are written only to the dedicated \`mcp.yaml\`.

## Agent integration and approvals

Tools from connected MCP servers are added to the Ollama tool list with namespaced names:

    mcp__SERVER_ID__TOOL_NAME

JARVIS asks for explicit user confirmation before every MCP tool invocation. A tool is not executed until the user confirms with the existing approval phrase. Tool results are returned to the model as untrusted external content.

Resources and prompts are available through the MCPManager API for future UI and agent workflows. They are not automatically injected into the model context.

## Python API

    from jarvis_mcp import get_mcp_manager

    manager = get_mcp_manager()
    print(manager.server_statuses())
    print(manager.list_resources("filesystem"))
    print(manager.list_prompts("filesystem"))

The manager keeps sessions alive on its own asyncio thread and closes them during application shutdown.

## Limitations

- OAuth authorization flows and interactive elicitation are not exposed in the JARVIS UI yet.
- MCP server definitions are managed in the desktop Settings → MCP Servers panel or in the user's private \`mcp.yaml\`.
- A server must be enabled in the personal configuration before automatic connection.
- Every tool call requires confirmation; per-tool trust policies are not configurable yet.
- MCP Apps and sampling are not exposed to the agent.
