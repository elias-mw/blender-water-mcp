# Changelog

Versions follow [Semantic Versioning](https://semver.org/). The server and each plugin have their own version number.

## 1.0.0 - 2026-12-28

First public release, with Realistic Water 0.5.5.

- MCP server with 16 tools that run in a background Blender with its own profile
- Long simulations and renders as jobs with progress and cancelling
- Realistic Water: wind waves, ripples and wakes from objects, pouring and splashing
- 96 parameters with unit, range and source, and 10 presets
- Four runnable examples
- Tests with and without Blender

Known faults: 5 of 9 accuracy checks for pouring and splashing fail. See [docs/accuracy.md](docs/accuracy.md).
