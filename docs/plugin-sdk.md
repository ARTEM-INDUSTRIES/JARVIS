# Jarvis Module SDK (initial CLI)

Packages use the \`.jarvis\` extension and ZIP container format. A package contains a root \`manifest.yaml\`, its Lua entry file, and optional \`assets/\` and \`scripts/\` directories.

\`\`\`yaml
name: "Example module"
version: "1.0.0"
entry: "entry.lua"
type: "custom"
dependencies: []
\`\`\`

Supported types: \`voice\`, \`custom\`, \`command\`. Dependencies are metadata entries containing a GitHub repository and pinned tag or commit:

\`\`\`yaml
dependencies:
  - repository: "https://github.com/example/library"
    version: "v1.2.0"
\`\`\`

## CLI

\`\`\`sh
jarvis plugin init ./example-module --name "Example module" --type custom
jarvis plugin build ./example-module -o ./dist/example.jarvis
jarvis plugin run ./example-module
\`\`\`

The initial Go implementation provides project scaffolding, manifest validation, package creation, and safe archive inspection. The \`run\` command intentionally refuses execution because the current Go migration prototype does not expose the application's syscall API or a supported Lua host bridge.

GUI drag-and-drop installation, dependency downloading, Lua execution, syscall bridging, and Modules-menu integration remain unimplemented. Dependencies are metadata only and are never downloaded or executed automatically. Treat module archives as untrusted input.
