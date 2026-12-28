"""Run one of the checks in this folder in a background Blender with its own profile.

    python tests/blender/run.py waves
    python tests/blender/run.py liquid stream flow
    python tests/blender/run.py ripples --blender /path/to/blender

The profile is a new temporary folder with the plugin built from extension/, so your own Blender settings are neither
read nor changed. Results go to results/<name>_checks.json. Some checks take many minutes.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import build  # noqa: E402

CHECKS = sorted(p.stem.removeprefix("check_") for p in HERE.glob("check_*.py"))


def main():
    parser = argparse.ArgumentParser(description="Run a check in a background Blender")
    parser.add_argument("check", choices=CHECKS)
    parser.add_argument("parts", nargs="*", help="only these parts, see the top of the check")
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
    chosen = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="water-check-") as folder:
        environment = {**os.environ, "HOME": folder, "XDG_CONFIG_HOME": folder, "XDG_CACHE_HOME": folder,
                       "BLENDER_USER_RESOURCES": folder, "TMPDIR": folder}
        name, content = build.plugin_zip()
        plugin = Path(folder) / name
        plugin.write_bytes(content)
        subprocess.run([chosen.blender, "--command", "extension", "install-file", "-r", "user_default", "--enable", str(plugin)],
                       env=environment, check=True)
        return subprocess.run([chosen.blender, "--background", "--python-exit-code", "3", "--python",
                               str(HERE / f"check_{chosen.check}.py"), *(["--", *chosen.parts] if chosen.parts else [])],
                              env=environment).returncode


if __name__ == "__main__":
    sys.exit(main())
