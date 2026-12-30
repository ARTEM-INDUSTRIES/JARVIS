# JARVIS MCP Client

JARVIS acts only as an MCP client. It connects to third-party MCP servers; it does not expose an MCP server endpoint.

## Supported transports

- STDIO for local MCP processes.
- Streamable HTTP for remote MCP endpoints.

The implementation uses the official MCP Python SDK (package mcp). It does not implement JSON-RPC or MCP transports itself.

## Configuration

Add servers to the mcp.servers section of your local config.yaml:

    mcp:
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
            Authorization: "Bearer ${MCP_REMOTE_TOKEN}"

Set enabled: true only for servers you trust and want JARVIS to connect to automatically. STDIO launches the configured executable as a subprocess without invoking a shell. On Android, STDIO is disabled; remote Streamable HTTP remains available.

Use environment variables for secrets. For example, set MCP_REMOTE_TOKEN in the environment before launching JARVIS. Do not commit credentials to config.yaml.

Remote plain HTTP endpoints are rejected by default. Use HTTPS, or explicitly set allow_insecure_http: true for a trusted development endpoint. Localhost HTTP is allowed.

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
- Server configuration is currently edited in config.yaml.
- A server must be enabled in configuration before automatic connection.
- Every tool call requires confirmation; per-tool trust policies are not configurable yet.
- MCP Apps and sampling are not exposed to the agent.
