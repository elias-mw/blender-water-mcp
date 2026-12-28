"""Runs inside the background Blender: carries out one named action from a request file and writes the answer.

Only functions listed in a plugin's ACTIONS can be called. No code is ever taken from the request.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import traceback

import bpy

request = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text())
folder, parent = Path(request["folder"]), os.getppid()


def write(name, content):
    part = folder / (name + ".part")
    part.write_text(json.dumps(content))
    os.replace(part, folder / name)


def load(path):
    spec = importlib.util.spec_from_file_location("side_" + Path(path).parent.name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Context:
    folder = folder
    save_to = request["save_to"]

    @staticmethod
    def progress(done, total):
        if os.getppid() != parent:      # the server is gone, so nobody waits for this any more
            sys.exit(4)
        write("progress.json", [done, total])

    @staticmethod
    def notes(scene):
        found = []
        for path in request["note_sides"]:
            found += getattr(load(path), "notes", lambda _: [])(scene)
        return found


bpy.context.preferences.filepaths.save_version = 0      # no .blend1 copies
try:
    side = load(request["side"])
    expected = tuple(side.USER_ERRORS)
    try:
        result = side.ACTIONS[request["action"]](Context, **request["arguments"])
        if request["save_to"]:
            bpy.ops.wm.save_as_mainfile(filepath=request["save_to"], copy=True, compress=True, check_existing=False)
        write("response.json", {"result": result})
    except expected as error:
        write("response.json", {"error": str(error)})
except Exception as error:
    traceback.print_exc()
    write("response.json", {"error": f"Unexpected error in Blender: {type(error).__name__}: {error}"})
