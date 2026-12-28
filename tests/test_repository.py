"""The bundled plugin zip, the version numbers, the README's tool table and all local links agree with the files."""
import re
import subprocess
import sys
import tomllib

from test_server import TOOLS


def test_bundled_plugin_matches_its_source(root):
    done = subprocess.run([sys.executable, str(root / "scripts" / "build.py"), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_versions_are_in_the_changelog(root):
    changelog = (root / "CHANGELOG.md").read_text()
    server = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    plugin = tomllib.loads((root / "extension" / "realistic_water" / "blender_manifest.toml").read_text())
    assert f"## {server['version']}" in changelog
    assert f"Realistic Water {plugin['version']}" in changelog
    assert plugin["license"] == [f"SPDX:{server['license']}"]


def test_readme_lists_every_tool(root):
    table = (root / "README.md").read_text().split("\n## Tools", 1)[1].split("\n## ", 1)[0]
    assert set(re.findall(r"^\| `(\w+)`", table, re.M)) == TOOLS


def test_local_links_and_pictures_exist(root):
    pages = [p for pattern in ("*.md", "docs/**/*.md", "examples/**/*.md", ".github/**/*.md") for p in root.glob(pattern)]
    missing = []
    for page in pages:
        text = re.sub(r"```.*?```|<!--.*?-->|`[^`\n]*`", "", page.read_text(), flags=re.S)
        for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
            path = link.split("#")[0]
            if path and "://" not in link and not (page.parent / path).exists():
                missing.append(f"{page.relative_to(root)}: {link}")
    assert len(pages) > 10 and not missing
