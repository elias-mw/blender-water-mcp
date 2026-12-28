from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from client import run  # noqa: E402


async def pour_into_pool(call):
    """Simulate water pouring into a pool in preview quality, then render it."""
    await call("water_create", project="pour", overwrite=True)
    await call("water_apply_preset", project="pour", preset="pour_pool")
    done = await call("water_start_simulation", project="pour", quality="PREVIEW")
    print(f"  {done['frames']} frames in {done['seconds']:.0f} s, {done['megabytes']:.0f} MB")
    await call("render_preview", project="pour", file_name="pour_into_pool", resolution_percent=75, samples=64, overwrite=True)


run(pour_into_pool)
