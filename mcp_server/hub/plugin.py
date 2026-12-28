"""What a plugin has to provide, and how plugins are found.

A plugin is a folder in plugins/ with two files:

  tools.py         runs in the server. Defines PLUGIN and register(mcp, hub), which adds the MCP tools.
  blender_side.py  runs inside Blender. Defines ACTIONS (name -> function), USER_ERRORS (exception types whose
                   message is meant for the user) and, if useful, notes(scene) with hints shown after a render.

The core never has to change for a new plugin.
"""
from dataclasses import dataclass
import importlib
from pathlib import Path
from typing import Callable

FOLDER = Path(__file__).resolve().parent.parent / "plugins"


@dataclass(frozen=True)
class Plugin:
    name: str                                   # also the prefix of its tools
    title: str
    folder: Path
    extension_zip: Path                         # installed into the server's own Blender profile
    clean_up: Callable[[Path], None] | None = None   # removes unfinished files of a project after a cancelled job
    saved_folders: tuple = ()                   # folders beside the .blend that belong to a saved scene

    @property
    def blender_side(self):
        return self.folder / "blender_side.py"


def find():
    """[(Plugin, register function)] for every folder in plugins/ that has a tools.py."""
    found = []
    for path in sorted(FOLDER.glob("*/tools.py")):
        module = importlib.import_module(f"plugins.{path.parent.name}.tools")
        found.append((module.PLUGIN, module.register))
    return found
