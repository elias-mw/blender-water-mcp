# Blender Water MCP

[![Tests](https://github.com/elias-mw/blender-water-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/elias-mw/blender-water-mcp/actions/workflows/tests.yml)
[![Licence: GPL-3.0-or-later](https://img.shields.io/badge/licence-GPL--3.0--or--later-blue)](LICENSE)

An MCP server and Blender plugin that let AI agents create, simulate and render water with real units and published wave formulas.

![Blender render of a breezy lake: choppy green water in front of a shore with pine trees, under a partly cloudy sky](docs/images/breezy_lake.jpg)

Ask your agent for a lake in a 12 m/s wind, a boat with a wake or water pouring into a pool. The server runs Blender in the background, changes the scene and sends back a picture. You can also use the plugin on its own, from a panel in Blender.

**[Install](#install)** · **[Quick start](#quick-start)** · **[Connect your client](#connect-your-client)** · **[Tools](#tools)** · **[Examples](examples/README.md)** · **[Accuracy](#accuracy)**

## Features

- **Wind waves** from a calm lake to a stormy ocean, set by wind speed, fetch and depth
- **Ripples and wakes** from any moving object, with reflections from walls and posts
- **Pouring and splashing** in a detailed area a few metres wide, blended into the waves around it
- **97 parameters** with unit, range, default and source, and **10 presets**
- **16 MCP tools** for scenes, parameters, objects, simulations and pictures
- **Separate from your work:** the server uses its own Blender profile and never touches your open window, preferences or add-ons
- **Long jobs** report progress and can be cancelled

## Requirements

- Blender 5.3 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also provides Python 3.11 or newer if you do not have it
- Git

Tested only with Blender 5.3.1 on Arch Linux. Windows and macOS are untested.

## Install

```bash
git clone https://github.com/elias-mw/blender-water-mcp.git
cd blender-water-mcp
uv sync
```

The water plugin is included. The server installs it into its own Blender profile on first use.

If `blender --version` does not work in your terminal, note the full path of the Blender program. You need it below.

## Quick start

Run an example first. It starts the server, calls the same tools an agent would, and writes two pictures to `output/`:

```bash
uv run python examples/01-calm-to-windy-lake/run.py
```

Add `--blender /path/to/blender` if Blender is not found.

Then [connect your client](#connect-your-client) and ask:

> Create a calm lake, show me a picture, then raise the wind to 12 m/s over 20 km of open water and show me the difference.

### Use the plugin in Blender, without an agent

1. Download `realistic_water-0.7.0.zip` from the [latest release](https://github.com/elias-mw/blender-water-mcp/releases/latest). Do not unpack it.
2. In Blender, open **Edit > Preferences > Get Extensions**. In the menu at the top right, choose **Install from Disk** and select the file.
3. In the 3D view, press **N** and open the **Water** tab.
4. Press **Test scene** and choose a preset.

<img src="docs/images/settings_panel.jpg" width="520" alt="Blender window with a rendered sea on the left and the Realistic Water panel on the right, with groups for waves, ripples, pouring, colour and foam">

*The panel in version 0.4.4. Version 0.7.0 has three more settings.*

## Connect your client

Replace `/path/to/blender-water-mcp` with the folder you cloned, and choose any output folder. The server writes only there. If `blender` is not found, use its full path.

On Windows, the Python program is `.venv\Scripts\python.exe` instead of `.venv/bin/python`.

### Claude Desktop

Open **Settings > Developer > Edit Config**, add this to `claude_desktop_config.json`, and restart Claude Desktop:

```json
{
  "mcpServers": {
    "blender-water": {
      "command": "/path/to/blender-water-mcp/.venv/bin/python",
      "args": [
        "/path/to/blender-water-mcp/mcp_server/server.py",
        "--output-dir", "/path/to/output",
        "--blender", "blender"
      ]
    }
  }
}
```

If the file already has an `mcpServers` part, add only the `blender-water` entry to it.

### Claude Code

```bash
claude mcp add --scope user blender-water -- /path/to/blender-water-mcp/.venv/bin/python /path/to/blender-water-mcp/mcp_server/server.py --output-dir /path/to/output --blender blender
```

### Other clients

Clients that read the `mcpServers` format take the same JSON entry as Claude Desktop. For any other client, use the transport `stdio` with the same command and arguments.

## Tools

| Tool | What it does |
|---|---|
| `list_plugins` | Lists plugins, projects and the output folder |
| `water_list_parameters` | Lists all 97 parameters, or one group, with unit, range, default and source |
| `water_list_presets` | Lists presets, their values and whether they need a simulation |
| `water_create` | Creates water in a new test scene or in a copy of a given `.blend` file |
| `water_get_state` | Shows current values, wave height, water objects, simulation and warnings |
| `water_set_parameters` | Changes one or more parameters. If one value is wrong, none is changed |
| `water_apply_preset` | Applies a preset |
| `list_objects` | Lists the objects in a project |
| `water_set_object` | Makes an object cause ripples, reflect them or splash, and can give it a path |
| `water_set_pouring` | Adds or adjusts the pouring source |
| `water_start_simulation` | Starts the liquid simulation as a job and returns at once |
| `job_status` | Shows a job's progress, estimated time left, and result or error |
| `list_jobs` | Lists all jobs since the server started |
| `cancel_job` | Stops a job and removes its unfinished files |
| `render_preview` | Renders one frame to a PNG and returns the picture |
| `save_file` | Saves the project as a `.blend` file with its simulations |

Work that takes longer than 45 seconds returns a job number. The agent then asks `job_status` until the job is finished.

## Presets

| Preset | Shows | Wind | Depth | Needs a simulation |
|---|---|---|---|---|
| `still_water` | Still water | off | unchanged | No |
| `calm_lake` | Calm lake | 1.25 m/s | 6 m | No |
| `breezy_lake` | Breezy lake | 7 m/s | 6 m | No |
| `coastal_sea` | Coastal sea | 11 m/s | 12 m | No |
| `open_ocean` | Open ocean | 13 m/s | 200 m | No |
| `stormy_coast` | Stormy coast | 20 m/s | 12 m | No |
| `stormy_ocean` | Stormy ocean | 28 m/s | 200 m | No |
| `object_drop` | Object dropped into still water | 1.25 m/s | 6 m | Yes |
| `object_wake` | Object moving through water | 1.6 m/s | 6 m | No |
| `pour_pool` | Water poured into a pool | 1.8 m/s | 1.5 m | Yes |

Every value can be changed afterwards. See the [parameter reference](docs/parameters.md).

## Example conversation

This shows which tools fit a request. The wording of an agent's answers will differ.

> **You:** Pour water into a pool and show me how it looks.

```text
water_create            {"project": "pool"}
water_apply_preset      {"project": "pool", "preset": "pour_pool"}
water_start_simulation  {"project": "pool", "quality": "PREVIEW"}
job_status              {"job_id": "..."}        repeated until "finished"
render_preview          {"project": "pool", "file_name": "pool"}
```

> **You:** Use half as much water, and save the file.

```text
water_get_state         {"project": "pool"}
water_set_pouring       {"project": "pool", "flow_rate": 10}
water_start_simulation  {"project": "pool", "quality": "PREVIEW"}
job_status              {"job_id": "..."}
render_preview          {"project": "pool", "file_name": "pool_less_water"}
save_file               {"project": "pool", "file_name": "pool"}
```

Four [runnable examples](examples/README.md) come with their result pictures.

## Gallery

<!-- ANIMATIONS: paste the lines for calm_lake, object_wake, breezy_lake and pour_pool below this comment. Steps: docs/media/README.md -->

| | |
|---|---|
| ![Render of a still lake that reflects pine trees and reeds on the shore](docs/images/calm_lake.jpg) | ![Render of a wooden motorboat leaving a short, faint white wake on blue-green water](docs/images/object_wake.jpg) |
| Calm lake | Boat with wake |
| ![Render of a deep blue sea with a small buoy and a wooded headland on the horizon](docs/images/open_ocean.jpg) | ![Render of a grey sea with whitecaps under an overcast sky, with a small buoy in front](docs/images/stormy_ocean.jpg) |
| Open ocean | Stormy ocean |
| ![Render of a weathered copper-coloured pipe on a stone pillar that pours water into a garden pool](docs/images/pour_pool.jpg) | ![Render of a rusty round buoy dropping into green water, with a wooden dock and pine trees behind it](docs/images/object_drop.jpg) |
| Pouring into a pool | Object dropped into water |

All pictures are Cycles renders of water made by the plugin. They were rendered with Realistic Water 0.7.0, the version in this repository; the three seas used Final quality. The trees, dock, boat and garden in the gallery, and in the picture at the top, belong to separately built scenes that are not part of this repository. With the test scene you get the simpler surroundings shown in the [examples](examples/README.md).

## How it works

```mermaid
flowchart LR
    A[AI agent] <-->|MCP over stdio| S[MCP server]
    S <-->|one job per action| B[Background Blender]
    B --- P[Realistic Water plugin]
    S --> O[(Output folder)]
```

- **Waves** are a sum of many wave components whose heights follow a measured wind-wave spectrum.
- **Ripples** are solved on a grid around the objects and added to the waves.
- **Pouring and splashing** use Blender's own liquid solver. The plugin sets it up and joins the result to the wave surface.

More in [docs/architecture.md](docs/architecture.md).

## Research

The formulas come from published work, and each one names its source in the code. The most important sources are:

- **Waves:** Hasselmann et al. 1973, [JONSWAP](https://pure.mpg.de/rest/items/item_3262854/component/file_3282032/content); Tessendorf 2004, [Simulating Ocean Water](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2004.pdf)
- **Ripples:** Tessendorf 2014, [eWave](https://jtessen.people.clemson.edu/reports/papers_files/ewavealgorithm.pdf)
- **Wakes:** Rabaud and Moisy 2013, [Ship wakes: Kelvin or Mach angle?](https://arxiv.org/abs/1304.2653)
- **Colour:** Pope and Fry 1997, [absorption of pure water](https://omlc.org/spectra/water/data/pope97.txt)
- **Foam:** Callaghan et al. 2008, [whitecap coverage and wind](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2008GL036165)

The full list, with what each paper is used for, is in [docs/research.md](docs/research.md).

## Accuracy

| Group | Checks passed |
|---|---|
| Wind waves | 20 of 20 |
| Ripples and wakes | 24 of 24 |
| Water look | 26 of 26 |
| Join between liquid and waves | 9 of 9 |
| Pouring and splashing | **4 of 9** |

The checks compare the water with the published formulas, not with a real lake or sea. The five failures concern the depth and timing of splash craters and the amount of poured water. **Do not use the plugin to measure how fast a container fills.** All numbers are in [docs/accuracy.md](docs/accuracy.md).

The GitHub workflow runs only the tests that need no Blender. The checks above need Blender and were run by hand.

## Known limits

- **Waves:** depth is one value for the whole surface. Waves do not break, and wind tears off no spray. Wind above 15 m/s goes beyond the measured data, and the plugin says so.
- **Objects:** objects move the water, but water does not move objects. An object that stands still makes no ripples.
- **Liquid:** one box and one pouring source per scene. Final quality can take half an hour or more.
- **Look:** splashes and poured streams still look like a different material from the water around them. Up close, sea foam runs in parallel strands, dense foam is flat white and there are no round bubble holes. Boat wakes are thin and pale. There are no light patterns (caustics) on the floor.
- **Foam at sea:** use Final quality. In Preview the foam is stored too coarsely and looks blocky.
- **Rendering:** made for Cycles. Eevee was not tested. The server renders on the processor only.
- **Scenes:** a new project is always the simple test scene. For anything else, give the server a `.blend` file.

## Add another plugin

The server is built for more than water. A plugin is a folder in `mcp_server/plugins/` with the Blender extension's `.zip` and two Python files. The server finds it by itself. See [docs/architecture.md](docs/architecture.md#add-another-plugin).

## Contributing

Bug reports, corrections to the physics and new plugins are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately, as described in [SECURITY.md](SECURITY.md).

## Licence

[GPL-3.0-or-later](LICENSE), for both the server and the plugin.

Third-party material:

- The server uses the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (MIT). `uv` installs it; it is not included here.
- The surroundings in six gallery pictures and the top picture use models, textures and skies from [Poly Haven](https://polyhaven.com/license) (CC0). Only the finished pictures are included.
- Papers are cited, not copied.
