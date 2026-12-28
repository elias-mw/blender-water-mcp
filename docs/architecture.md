# Architecture

The repository has two parts. Each works without the other.

- **The plugin**, `extension/realistic_water/`, is an ordinary Blender extension with a panel and a Python interface.
- **The server**, `mcp_server/`, lets an AI agent use the plugin through a Blender that runs in the background.

## What happens in a call

```mermaid
sequenceDiagram
    participant A as AI agent
    participant S as MCP server
    participant B as Background Blender
    A->>S: water_set_parameters
    S->>S: check names and types
    S->>B: start Blender with the project's file
    B->>B: check ranges, change the water
    B-->>S: new working file and result
    S->>S: replace the old working file
    S-->>A: result, or a job number after 45 s
```

Every action starts its own Blender and ends it again. The new file replaces the old one only when the action succeeded, so a failed or cancelled action leaves the project as it was.

## Server files

| File | Task |
|---|---|
| `mcp_server/server.py` | Entry point |
| `mcp_server/hub/app.py` | Command line and the tools every plugin shares |
| `mcp_server/hub/runner.py` | Projects on disk, and Blender runs as jobs that can be watched and cancelled |
| `mcp_server/hub/blender_worker.py`, `blender_side.py` | Run inside Blender and carry out one action |
| `mcp_server/hub/plugin.py` | What a plugin provides, and how plugins are found |
| `mcp_server/hub/heartbeat.py` | Keeps the server responsive in sandboxes that block local sockets |
| `mcp_server/plugins/water/tools.py` | The water tools an agent sees |
| `mcp_server/plugins/water/blender_side.py` | The same tools inside Blender |

## Plugin files

| File | Task |
|---|---|
| `waves.py` | Wind-wave spectrum and surface. NumPy only |
| `ripples.py` | Ripple solver. NumPy only |
| `foam.py`, `optics.py` | Whitecaps and optical constants. NumPy only |
| `surface.py` | The water mesh in Blender |
| `ripple_objects.py` | Objects that make or reflect ripples |
| `liquid_solver.py`, `liquid.py`, `liquid_box.py` | Pouring and splashing with Blender's liquid solver, joined to the waves |
| `look.py` | The water material |
| `settings.py`, `panel.py` | Parameters, presets and the panel |
| `test_scene.py` | The simple test scene |
| `api.py` | Python interface, used by the server too |

## Rules the server follows

- It writes only to the output folder. Projects and its own Blender profile are in the hidden folder `.blender-mcp` there.
- It never uses your open Blender window, your preferences or your add-ons.
- It replaces an existing file or project only when `overwrite` is true. A given `.blend` file is only read.
- No tool runs code. Scripts stored in a given `.blend` file are not run either.
- A call that takes longer than 45 s hands back a job number. Change this with `--wait`.
- At most two Blender jobs run at once, and one per project.
- Starting a simulation removes the project's previous one in the same quality, even if you then cancel.
- Jobs end when the server stops. Projects stay.

## Add another plugin

Create `mcp_server/plugins/<name>/` with the plugin's `.zip` and two files. The server finds the folder by itself.

`tools.py` runs in the server. It defines `PLUGIN` and `register(mcp, hub)`:

```python
from pathlib import Path
from hub.plugin import Plugin

FOLDER = Path(__file__).resolve().parent
PLUGIN = Plugin(name="smoke", title="My Smoke", folder=FOLDER, extension_zip=FOLDER / "my_smoke-1.0.0.zip")


def register(mcp, hub):
    @mcp.tool()
    async def smoke_create(project: str) -> dict:
        """Create smoke in a new project."""
        return await hub.call("smoke", "create", {}, project=project)
```

`blender_side.py` runs inside Blender. It defines `ACTIONS`, a dictionary from action name to function, and `USER_ERRORS`, the exception types whose message is meant for the user. Start from `mcp_server/plugins/water/`, which uses every feature, and read `mcp_server/hub/plugin.py`.
