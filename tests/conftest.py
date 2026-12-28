"""Load the plugin's NumPy-only modules without Blender. The package's own __init__ needs bpy, so it is skipped."""
import importlib
from pathlib import Path
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parent.parent
package = types.ModuleType("realistic_water")
package.__path__ = [str(ROOT / "extension" / "realistic_water")]
sys.modules["realistic_water"] = package


@pytest.fixture(scope="session")
def root():
    return ROOT


def _module(name):
    @pytest.fixture(scope="session", name=name)
    def load():
        return importlib.import_module(f"realistic_water.{name}")
    return load


waves, ripples, foam, optics = map(_module, ("waves", "ripples", "foam", "optics"))
