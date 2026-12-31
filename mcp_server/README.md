# Blender plugins MCP server

This server lets AI agents use Blender plugins through a Blender that runs in the background. Version 1.1.0 contains one plugin, Realistic Water 0.7.0.

The full guide, with pictures and examples, is at <https://github.com/elias-mw/blender-water-mcp>.

## Start

You need [uv](https://docs.astral.sh/uv/), Python 3.11 or newer, and Blender 5.3 or newer. In the folder that contains `pyproject.toml`:

```bash
uv sync
uv run python mcp_server/server.py --output-dir output
```

The server speaks MCP over standard input and output, so your MCP client normally starts it for you. This entry works in clients that read the `mcpServers` format:

```json
{
  "mcpServers": {
    "blender-water": {
      "command": "/path/to/folder/.venv/bin/python",
      "args": [
        "/path/to/folder/mcp_server/server.py",
        "--output-dir", "/path/to/output",
        "--blender", "/path/to/blender"
      ]
    }
  }
}
```

| Option | Meaning |
|---|---|
| `--output-dir` | The only folder the server writes to. Or set `BLENDER_MCP_OUTPUT` |
| `--blender` | The Blender program. Default `blender`. Or set `BLENDER_BIN` |
| `--wait` | Seconds a call waits before it hands back a job number. Default 45 |

## Test

This runs the whole workflow with a real MCP client and Blender. The first folder must be new or empty.

```bash
uv run python mcp_server/tests/run_client.py output/test output/report
```

## Add a plugin

Create `plugins/<name>/` with the plugin's `.zip` and two files:

- `tools.py` describes the tools an agent can call.
- `blender_side.py` carries them out inside Blender.

The server finds the folder by itself. See `hub/plugin.py` for the details and `plugins/water/` for an example.

## Licence

GPL-3.0-or-later. See `LICENSE`.
