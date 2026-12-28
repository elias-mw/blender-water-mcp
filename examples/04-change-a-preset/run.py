from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from client import run  # noqa: E402


async def change_a_preset(call):
    """Start from the open ocean preset, then make the water murkier, the wind stronger and the foam coverage double."""
    await call("water_create", project="ocean", overwrite=True)
    await call("water_apply_preset", project="ocean", preset="open_ocean")
    await call("water_set_parameters", project="ocean", values={"shared.quality": "PREVIEW"})
    await call("render_preview", project="ocean", file_name="ocean_preset", resolution_percent=75, samples=64, overwrite=True)
    await call("water_set_parameters", project="ocean", values={
        "waves.wind_speed": 18.0, "look.turbidity": 0.15, "look.dissolved": 0.8, "foam.coverage": 2.0})
    await call("render_preview", project="ocean", file_name="ocean_changed", resolution_percent=75, samples=64, overwrite=True)


run(change_a_preset)
