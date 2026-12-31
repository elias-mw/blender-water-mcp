# Changelog

Versions follow [Semantic Versioning](https://semver.org/). The server and each plugin have their own version number.

## 1.1.0 - 2026-12-31

With Realistic Water 0.7.0.

- **Sea foam no longer comes in solid blocks.** It builds up over several frames, stays on the water and dissolves through holes. Use Final quality; Preview still stores foam coarsely.
- **A slow poured stream is clear water.** Foam now needs trapped air, following two published limits. The new setting `foam.turbulence` makes a pour rougher, so that it takes in air sooner.
- **Boat wakes** no longer break into hard-edged pieces. They are now thin and pale; raise `foam.wakes` for more white water.
- 97 parameters instead of 96
- New pictures in the gallery and the examples

Changes to expect in existing files:

- Seas show less white water than before at the same `foam.coverage`.
- Files saved with an older version get the new foam when opened. This replaces changes made by hand to the plugin's water material. To keep them, first add a custom property `water_keep_nodes` = 1 to that material.

Known faults: foam still looks artificial up close, and 5 of 9 accuracy checks for pouring and splashing fail. See [docs/accuracy.md](docs/accuracy.md).

## 1.0.0 - 2026-12-28

First public release, with Realistic Water 0.5.5.

- MCP server with 16 tools that run in a background Blender with its own profile
- Long simulations and renders as jobs with progress and cancelling
- Realistic Water: wind waves, ripples and wakes from objects, pouring and splashing
- 96 parameters with unit, range and source, and 10 presets
- Four runnable examples
- Tests with and without Blender

Known faults: 5 of 9 accuracy checks for pouring and splashing fail. See [docs/accuracy.md](docs/accuracy.md).
