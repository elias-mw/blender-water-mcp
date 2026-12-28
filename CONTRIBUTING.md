# Contributing

Bug reports, corrections to the physics and new plugins are welcome. For a larger change, open an issue first so that we can agree on the direction.

## Set up

```bash
git clone https://github.com/elias-mw/blender-water-mcp.git
cd blender-water-mcp
uv sync --group dev
```

## Before you open a pull request

```bash
uv run --group dev ruff check .
uv run --group dev pytest
```

After a change in `extension/`, rebuild the plugin zip that the server installs, and commit it:

```bash
uv run python scripts/build.py
```

After a change to the server or the plugin, also run the client test. It needs Blender 5.3 or newer. The first folder must be new or empty.

```bash
uv run python mcp_server/tests/run_client.py output/test output/report
```

The accuracy checks in Blender are described in [docs/accuracy.md](docs/accuracy.md#run-the-checks-yourself). Run the group your change touches.

## Rules for the code

- Use SI units, and write the unit in the parameter's description.
- Name the paper beside each formula, and add it to [docs/research.md](docs/research.md).
- Write expected values in tests as numbers from the source. Do not compute them with the code under test.
- Report failed checks. Do not widen a limit to make a check pass.
- Keep `waves.py`, `ripples.py`, `foam.py` and `optics.py` free of Blender imports, so they can be tested without it.
- No tool may run code sent by an agent.

## Licence

Contributions are published under GPL-3.0-or-later, like the rest of the project.
