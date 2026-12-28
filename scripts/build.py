"""Build the plugin zip from extension/ and the server zip from mcp_server/. Needs only Python.

    python scripts/build.py            plugin zip into mcp_server/plugins/water/, both release zips into dist/
    python scripts/build.py --check    only test that the plugin zip in the repository equals its source

The zips are reproducible: the same source always gives the same bytes.
"""
import argparse
import io
from pathlib import Path
import sys
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "extension" / "realistic_water"
BUNDLED = ROOT / "mcp_server" / "plugins" / "water"
SKIP = {"__pycache__", ".venv"}


def packed(files):
    """files: {name in the zip: path on disk}. Stored without compression, whose bytes differ between zlib versions."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in sorted(files):
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.external_attr, entry.create_system = 0o100644 << 16, 3
            archive.writestr(entry, files[name].read_bytes())
    return data.getvalue()


def tree(folder, prefix=""):
    return {prefix + p.relative_to(folder).as_posix(): p for p in folder.rglob("*")
            if p.is_file() and not SKIP & set(p.relative_to(folder).parts)}


def plugin_zip():
    """(file name, content)"""
    version = tomllib.loads((PLUGIN / "blender_manifest.toml").read_text())["version"]
    return f"realistic_water-{version}.zip", packed(tree(PLUGIN) | {"LICENSE": ROOT / "LICENSE"})


def server_zip():
    """(file name, content). Same folder layout as the repository, so the same commands work in both."""
    name = "blender-plugins-mcp-" + tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    files = tree(ROOT / "mcp_server", f"{name}/mcp_server/")
    files |= {f"{name}/{n}": ROOT / n for n in ("pyproject.toml", "uv.lock", "LICENSE")}
    files[f"{name}/README.md"] = ROOT / "mcp_server" / "README.md"
    return f"{name}.zip", packed(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="change nothing; fail if the bundled plugin zip is out of date")
    name, content = plugin_zip()
    target = BUNDLED / name
    if parser.parse_args().check:
        same = target.is_file() and target.read_bytes() == content and len(list(BUNDLED.glob("*.zip"))) == 1
        print("The bundled plugin zip matches extension/." if same else "The bundled plugin zip is out of date. Run: python scripts/build.py")
        return int(not same)
    for old in BUNDLED.glob("*.zip"):
        old.unlink()
    target.write_bytes(content)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for file_name, data in ((name, content), server_zip()):
        (dist / file_name).write_bytes(data)
        print(f"dist/{file_name}  {len(data) / 1000:.0f} kB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
