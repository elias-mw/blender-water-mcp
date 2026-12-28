# Examples

Each example starts the server, calls its tools as an agent would, and prints every call. The pictures here are the unedited results, compressed for the web.

| Example | Shows | Result |
|---|---|---|
| [Calm to windy lake](01-calm-to-windy-lake/README.md) | A preset and two changed parameters | <img src="01-calm-to-windy-lake/lake_windy.jpg" width="260" alt="Render of a lake with waves in front of a wooded hill"> |
| [Boat wake](02-boat-wake/README.md) | A moving object and its wake | <img src="02-boat-wake/boat_wake.jpg" width="260" alt="Render of a simple boat with a wake on calm water"> |
| [Pour into a pool](03-pour-into-pool/README.md) | A liquid simulation as a job | <img src="03-pour-into-pool/pour_into_pool.jpg" width="260" alt="Render of water pouring from a spout into a tiled pool"> |
| [Change a preset](04-change-a-preset/README.md) | An open ocean made murkier and windier | <img src="04-change-a-preset/ocean_changed.jpg" width="260" alt="Render of a greener, choppier sea"> |

## Run one

From the main folder, after [installing](../README.md#install):

```bash
uv run python examples/01-calm-to-windy-lake/run.py
```

| Option | Meaning |
|---|---|
| `--output-dir` | Where projects and pictures go. Default `output` |
| `--blender` | The Blender program. Default `blender` |

Running an example again replaces its own project and pictures. How long it takes depends on your processor; example 3 also simulates 97 frames first.

`client.py` is the small MCP client that all four share.
