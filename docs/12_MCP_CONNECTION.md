# 12 — MCP CONNECTION (Model Context Protocol)

Two roles. Both OFF by default; enable in `config/settings.yaml → mcp`. SDK: official `mcp` Python package. Files: `fultos/mcp/client.py`, `server.py`, `bridge.py`.

## 1. FultosAgent as MCP **client** (use external tools)
Purpose: plug in extra capabilities (filesystem servers, browser automation, GitHub, Google Drive, databases…) without writing tool files.

`mcp_servers.json`:
```json
{
  "servers": {
    "filesystem": {"transport": "stdio", "command": "npx",
                   "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:\\Work"],
                   "enabled": false, "risk": 3, "timeout_s": 30},
    "my-remote":  {"transport": "http", "url": "https://example.com/mcp",
                   "headers_env": {"Authorization": "MCP_REMOTE_TOKEN"}, "enabled": false, "risk": 3}
  }
}
```
Behavior (`client.py` + `bridge.py`):
1. At startup connect to each `enabled` server (stdio spawn or Streamable HTTP/SSE), list tools.
2. `bridge.py` wraps each MCP tool as a `Tool` subclass dynamically: name `mcp.<server>.<tool>`, description + JSON-schema params copied, `risk` = server-config risk (default HIGH=3, never below MEDIUM), then registers in `tools/registry` under category `mcp`.
3. Calls go through the same `security.gate` + audit + timeout as native tools.
4. Results from MCP are **untrusted data** (wrapped by `injection_guard`).
5. Auto-reconnect with backoff; a dead server only removes its tools (logged to `logs/mcp.log`), never crashes the agent.
6. Hot reload command: `/mcp reload` (Telegram) or `POST /mcp/reload`.
7. Secrets for servers come from env/`.env` via `headers_env`/`env_from` — never inline in the JSON.

Security rules: allowlist of server commands (owner approves each new server once via Telegram confirmation, CRITICAL-style); no auto-install of servers; pin versions in `args`; env passed to stdio child contains only the vars listed in `env_from`.

## 2. FultosAgent as MCP **server** (let other AI apps use your PC through it)
Purpose: e.g. Claude Desktop/Cursor can call `screen.screenshot`, `files.read_file`, etc.

- `server.py` exposes registry tools as MCP tools (name `category_feature`), respecting `permissions.yaml → mcp.expose` allowlist (default: SAFE + LOW tools only).
- Transport: **stdio** by default (`python -m fultos.mcp.server`). HTTP transport optional, bound to 127.0.0.1 with bearer token.
- Every inbound MCP call → `security.gate` with `actor="mcp:<client>"`; HIGH+ calls require Telegram confirmation to the owner (the external AI cannot self-approve).
- Rate limit 30 calls/min per client. Audit rows tagged with client name.

Example client config (Claude Desktop `claude_desktop_config.json`):
```json
{"mcpServers": {"fultos": {"command": "C:\\FultosAgent\\.venv\\Scripts\\python.exe",
                          "args": ["-m", "fultos.mcp.server"]}}}
```

## 3. Config (`settings.yaml`)
```yaml
mcp:
  client: {enabled: false, config: mcp_servers.json, connect_timeout_s: 15}
  server: {enabled: false, transport: stdio, expose_max_risk: 1}
```

## 4. Implementation notes for the builder AI
- Keep MCP code isolated: removing the `mcp/` folder must not break the app (registry imports it lazily).
- JSON-Schema → Pydantic conversion: use `jsonschema` → simple `create_model` for flat schemas; for complex schemas pass the raw schema to the LLM and skip Pydantic validation (validate remotely).
- Tool-name collisions: prefix with server name; truncate to 64 chars; replace `.` with `__` for LLM providers that forbid dots.
- Tests: `tests/integration/test_mcp_bridge.py` with an in-process fake MCP server (echo tool) — verify registration, gating, timeout, reconnect.

## 5. Useful servers to consider later (owner decides)
Filesystem (scoped dirs), Playwright/browser automation, GitHub, SQLite, fetch/web, Google Drive/Gmail/Calendar connectors. Each added only after reading its permissions.
