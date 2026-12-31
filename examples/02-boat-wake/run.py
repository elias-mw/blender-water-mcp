from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from client import run  # noqa: E402


async def boat_wake(call):
    """A boat crosses calm water and draws a wake, slightly stronger than in nature so that it reads well."""
    await call("water_create", project="wake", overwrite=True)
    await call("water_apply_preset", project="wake", preset="object_wake")
    await call("water_set_object", project="wake", object_name="Water_Boat", makes_ripples=True, strength=1.5)
    await call("water_set_parameters", project="wake", values={"shared.quality": "FINAL", "foam.wakes": 3.0})
    await call("render_preview", project="wake", file_name="boat_wake", resolution_percent=75, samples=64, overwrite=True)


run(boat_wake)
