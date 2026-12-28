from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from client import run  # noqa: E402


async def calm_to_windy_lake(call):
    """The same lake and camera, first calm and then in a 12 m/s wind."""
    await call("water_create", project="lake", overwrite=True)
    await call("water_apply_preset", project="lake", preset="calm_lake")
    await call("render_preview", project="lake", file_name="lake_calm", resolution_percent=75, samples=64, overwrite=True)
    await call("water_set_parameters", project="lake", values={"waves.wind_speed": 12.0, "waves.fetch": 20.0})
    await call("render_preview", project="lake", file_name="lake_windy", resolution_percent=75, samples=64, overwrite=True)


run(calm_to_windy_lake)
