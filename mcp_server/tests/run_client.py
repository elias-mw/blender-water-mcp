"""End-to-end test with a real MCP client over stdio. Writes a report as JSON and Markdown.

    uv run python mcp_server/tests/run_client.py OUTPUT_FOLDER REPORT_FOLDER [--blender PATH]

OUTPUT_FOLDER must be new or empty. The server keeps its own Blender profile in it.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time
import zlib

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parent.parent / "server.py"
sys.path.insert(0, str(SERVER.parent))
from hub import heartbeat  # noqa: E402

parser = argparse.ArgumentParser(description="End-to-end test of the server with a real MCP client")
parser.add_argument("output", type=Path, help="new or empty folder")
parser.add_argument("report", type=Path, help="folder for mcp_client_test.json and mcp_client_test.md")
parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
chosen = parser.parse_args()
output, report = chosen.output.resolve(), chosen.report
rows = []


def record(name, good, detail, seconds):
    rows.append({"check": name, "passed": bool(good), "detail": str(detail)[:600], "seconds": round(seconds, 1)})
    print("PASS" if good else "FAIL", f"{seconds:6.1f} s", name, "|", str(detail)[:300], flush=True)


def pixels(path):
    """Channel values 0 to 1 of an 8-bit or 16-bit PNG without interlacing, as (channels, list of rows)."""
    data, place, packed = Path(path).read_bytes(), 8, b""
    while place < len(data):
        size, kind = struct.unpack(">I4s", data[place:place + 8])
        body = data[place + 8:place + 8 + size]
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
        packed += body if kind == b"IDAT" else b""
        place += size + 12
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[colour]
    step, raw = channels * depth // 8, zlib.decompress(packed)
    line, before, rows = width * step, bytearray(width * step), []
    for y in range(height):
        mode, row = raw[y * (line + 1)], bytearray(raw[y * (line + 1) + 1:(y + 1) * (line + 1)])
        for i in range(line):
            a, b, c = row[i - step] if i >= step else 0, before[i], before[i - step] if i >= step else 0
            p = a + b - c
            paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            row[i] = (row[i] + (0, a, b, (a + b) // 2, paeth)[mode]) & 255
        rows.append([v / 255 for v in row[::depth // 8]])    # the high byte is enough here
        before = row
    return channels, rows


def changed_share(one, two):
    (n, a), (_, b) = pixels(one), pixels(two)
    differs = [abs(sum(r[i:i + 3]) - sum(s[i:i + 3])) / 3 > 0.04 for r, s in zip(a, b) for i in range(0, len(r), n)]
    return sum(differs) / len(differs)


async def main():
    heartbeat.start()    # the client needs it in a sandbox too
    output.mkdir(parents=True, exist_ok=True)
    assert not any(output.iterdir()), "the output folder must be empty"
    command = StdioServerParameters(command=sys.executable, args=[str(SERVER), "--output-dir", str(output), "--blender", chosen.blender])
    async with stdio_client(command) as (read, write), ClientSession(read, write) as client:
        async def call(tool, **arguments):
            began = time.time()
            answer = await client.call_tool(tool, arguments)
            texts = [c.text for c in answer.content if c.type == "text"]
            data = answer.structuredContent or (json.loads(texts[0]) if texts and not answer.isError else {})
            while not answer.isError and data.get("state") == "running" and tool not in ("water_start_simulation", "job_status"):
                await asyncio.sleep(2)     # a call that took longer than the wait limit
                state = json.loads((await client.call_tool("job_status", {"job_id": data["job_id"]})).content[0].text)
                if state["state"] != "running":
                    data = state.get("result", state)
            return answer, data, " ".join(texts), time.time() - began

        async def expect(name, tool, test, show=lambda d: d, **arguments):
            answer, data, text, seconds = await call(tool, **arguments)
            try:
                good = not answer.isError and test(data)
            except (KeyError, TypeError) as error:
                good, text = False, f"{error!r} in {text}"
            record(name, good, show(data) if good else text, seconds)
            return data

        async def refuse(name, tool, word, **arguments):
            answer, _, text, seconds = await call(tool, **arguments)
            record(name, answer.isError and word in text, text, seconds)

        async def follow(job_id, until=lambda s: False):
            while True:
                state = (await call("job_status", job_id=job_id))[1]
                if state["state"] != "running" or until(state):
                    return state
                await asyncio.sleep(1)

        start = await client.initialize()
        tools = [t.name for t in (await client.list_tools()).tools]
        wanted = {"water_list_parameters", "water_list_presets", "water_create", "water_set_parameters", "water_set_object", "water_set_pouring",
                  "water_start_simulation", "job_status", "cancel_job", "water_apply_preset", "render_preview", "save_file"}
        record("Connect and find every required action", wanted <= set(tools), f"{start.serverInfo.name}: {len(tools)} tools", 0)
        record("No tool runs code", not any(w in t for t in tools for w in ("code", "exec", "script", "python")), "by name", 0)

        await expect("List plugins", "list_plugins", lambda d: d["plugins"][0]["name"] == "water")
        await expect("List parameters with units and ranges (first call also installs the plugin)", "water_list_parameters",
                     lambda d: len(d["parameters"]) == 96 and all("unit" in p and (p["choices"] or p["type"] == "bool" or p["max"] is not None)
                                                                  for p in d["parameters"]), lambda d: f"{len(d['parameters'])} parameters")
        await expect("List one group", "water_list_parameters", lambda d: len(d["parameters"]) == 28, lambda d: "28 liquid parameters", part="liquid")
        await expect("List presets", "water_list_presets", lambda d: len(d["presets"]) == 10, lambda d: list(d["presets"]))

        await expect("Create water in a new file", "water_create", lambda d: d["water"]["has_surface"], lambda d: d["objects"], project="demo")
        await refuse("An existing project is not replaced", "water_create", "already exists", project="demo")
        values = {"waves.wind_speed": 3.5, "waves.fetch": 2.0, "waves.choppiness": 0.8, "waves.wind_direction": 45.0,
                  "shared.depth": 4.0, "look.turbidity": 0.02, "waves.enabled": True}
        await expect("Change 7 parameters", "water_set_parameters", lambda d: d["changed"] == values, lambda d: d["changed"], project="demo", values=values)
        await expect("The changes are kept", "water_get_state", lambda d: all(abs(d["settings"][k] - v) < 1e-5 for k, v in values.items()),
                     lambda d: f"expected wave height {d['water']['expected_height_m']:.3f} m", project="demo")

        await refuse("Invalid input: value out of range", "water_set_parameters", "between 0 and 40", project="demo",
                     values={"shared.depth": 9.0, "waves.wind_speed": 400})
        await expect("After invalid input nothing has changed", "water_get_state", lambda d: abs(d["settings"]["shared.depth"] - 4) < 1e-6,
                     lambda d: "depth is still 4 m", project="demo")
        await refuse("Invalid input: unknown parameter", "water_set_parameters", "Unknown parameter", project="demo", values={"waves.wnd": 1})
        await refuse("Invalid input: unknown object", "water_set_object", "no mesh object", project="demo", object_name="Nothing")
        await refuse("Invalid input: path in a file name", "save_file", "not allowed", project="demo", file_name="../outside")
        await refuse("Invalid input: unknown project", "render_preview", "no project", project="nope", file_name="x")

        await expect("List objects", "list_objects", lambda d: any(o["name"] == "Water_Block" for o in d["objects"]),
                     lambda d: [o["name"] for o in d["objects"]], project="demo")
        # The grey block stands still in the test scene. Give it a path, so the ripples come from this call.
        await expect("Choose an object and move it", "water_set_object", lambda d: any(o["name"] == "Water_Block" and o["makes_ripples"] for o in d["water_objects"]),
                     lambda d: d["water_objects"], project="demo", object_name="Water_Block",
                     motion=[{"frame": 1, "location": [7, 5, 2.5]}, {"frame": 48, "location": [3, 1, 2.5]}])
        for name in ("Water_Ball", "Water_Boat"):
            await expect(f"Switch off {name}", "water_set_object", lambda d: all(o["name"] != name for o in d["water_objects"]),
                         lambda d: [o["name"] for o in d["water_objects"]], project="demo", object_name=name, makes_ripples=False)
        await call("water_set_parameters", project="demo", values={"waves.enabled": False})
        near = {"camera_at": [-1.0, -7.0, 4.0], "look_at": [3.5, 1.0, 0.0]}
        first = await expect("Render the object's ripples", "render_preview", lambda d: Path(d["picture"]).is_file(),
                             lambda d: {k: d[k] for k in ("frame", "size", "render_seconds")}, project="demo", file_name="mcp_object_ripples", frame=36, **near)
        await call("water_set_parameters", project="demo", values={"ripples.enabled": False})
        second = await expect("Render the same frame without ripples", "render_preview", lambda d: Path(d["picture"]).is_file(),
                              lambda d: "for comparison", project="demo", file_name="mcp_no_ripples", frame=36, **near)
        await call("water_set_parameters", project="demo", values={"ripples.enabled": True})
        share = changed_share(first["picture"], second["picture"]) if first and second else 0
        record("The object's ripples are visible in the pixels", share > 0.005, f"{100 * share:.1f}% of the pixels differ by more than 4% brightness", 0)
        await refuse("Invalid input: half a viewpoint", "render_preview", "both camera_at and look_at", project="demo", file_name="x", camera_at=[0, 0, 5])
        await refuse("An existing picture is not replaced", "render_preview", "already exists", project="demo", file_name="mcp_object_ripples")

        await expect("Add and adjust a pouring source", "water_set_pouring", lambda d: d["pouring"]["flow_rate"] == 25 and d["location"] == [1.0, -4.0, 1.4],
                     lambda d: d["pouring"], project="demo", location=[1.0, -4.0, 1.4], flow_rate=25, opening_size=0.2, start=0, stop=1.0, centre_box=True)
        await call("water_set_parameters", project="demo", values={"liquid.duration": 1.0, "liquid.fade_out": 0.0, "liquid.resolution": 64})
        job = await expect("Start a simulation (returns at once)", "water_start_simulation", lambda d: d["state"] == "running", lambda d: d["job_id"], project="demo")
        await refuse("A busy project refuses changes", "water_set_parameters", "busy", project="demo", values={"waves.seed": 2})
        middle = await follow(job["job_id"], lambda s: s.get("progress", {}).get("done", 0) >= 5)
        record("Progress is reported while it runs", middle["state"] == "running", middle.get("progress"), 0)
        done = await follow(job["job_id"])
        result = done.get("result") or {}
        record("The simulation finishes", done["state"] == "finished" and result.get("simulated"),
               {k: result.get(k) for k in ("frames", "seconds", "megabytes", "peak_megabytes", "cell_m", "warnings")} if result else done, done["seconds"])
        near = {"camera_at": [-1.2, -7.2, 1.7], "look_at": [1.0, -4.0, 0.5]}
        first = await expect("Render the pour", "render_preview", lambda d: Path(d["picture"]).is_file(), lambda d: {k: d[k] for k in ("frame", "notes")},
                             project="demo", file_name="mcp_pour", frame=20, **near)
        await call("water_set_parameters", project="demo", values={"liquid.enabled": False})
        second = await expect("Render the same frame without the pour", "render_preview", lambda d: Path(d["picture"]).is_file(),
                              lambda d: "for comparison", project="demo", file_name="mcp_no_pour", frame=20, **near)
        await call("water_set_parameters", project="demo", values={"liquid.enabled": True})
        share = changed_share(first["picture"], second["picture"]) if first and second else 0
        record("The poured water is visible in the pixels", share > 0.005, f"{100 * share:.1f}% of the pixels differ by more than 4% brightness", 0)

        await call("water_create", project="cancelled")
        job = (await call("water_start_simulation", project="cancelled"))[1]
        await follow(job["job_id"], lambda s: s.get("progress", {}).get("done", 0) >= 3)
        cache = output / ".blender-mcp" / "projects" / "cancelled" / "water_cache"
        before = len(list(cache.glob("*/frame_*.npz")))
        await expect("Cancel a running simulation", "cancel_job", lambda d: d["state"] == "cancelled",
                     lambda d: {k: d.get(k) for k in ("state", "seconds", "progress")}, job_id=job["job_id"])
        record("The unfinished simulation is deleted", before >= 3 and not list(cache.glob("*")), f"{before} frames before, none after", 0)
        await expect("The project still works after cancelling", "water_get_state", lambda d: not d["liquid"]["simulated"], lambda d: d["liquid"], project="cancelled")
        await refuse("A cancelled job cannot be cancelled again", "cancel_job", "already cancelled", job_id=job["job_id"])

        await expect("Save the poured scene with its simulation", "save_file", lambda d: Path(d["file"]).is_file() and d["simulation_megabytes"] > 0,
                     project="demo", file_name="mcp_demo_pour")
        await expect("Apply a preset", "water_apply_preset", lambda d: d["preset"] == "calm_lake", project="demo", preset="calm_lake")
        await refuse("Invalid input: unknown preset", "water_apply_preset", "Unknown preset", project="demo", preset="lava")
        await expect("Render a preview of the preset", "render_preview", lambda d: Path(d["picture"]).is_file(),
                     lambda d: {k: d[k] for k in ("frame", "size", "render_seconds")}, project="demo", file_name="mcp_preset_calm_lake")
        saved = await expect("Save", "save_file", lambda d: Path(d["file"]).is_file(), project="demo", file_name="mcp_demo")
        await refuse("An existing file is not replaced", "save_file", "already exists", project="demo", file_name="mcp_demo")
        await expect("It is replaced when asked", "save_file", lambda d: Path(d["file"]).is_file(), lambda d: "overwrite", project="demo", file_name="mcp_demo", overwrite=True)

        source = Path(saved["file"])
        print_ = hashlib.sha256(source.read_bytes()).hexdigest()
        await expect("Create water in a given .blend file", "water_create", lambda d: d["water"]["has_surface"], lambda d: d["objects"], project="given", source_blend=str(source))
        record("The given file is unchanged", hashlib.sha256(source.read_bytes()).hexdigest() == print_, print_[:16], 0)
        await expect("Choose an object that splashes", "water_set_object", lambda d: d["splashing_objects"] == ["Water_Ball"],
                     lambda d: d["splashing_objects"], project="given", object_name="Water_Ball", splashes=True)
        await expect("List jobs", "list_jobs", lambda d: len(d["result"]) > 20, lambda d: f"{len(d['result'])} jobs")

    report.mkdir(parents=True, exist_ok=True)
    passed = sum(r["passed"] for r in rows)
    (report / "mcp_client_test.json").write_text(json.dumps(rows, indent=1))
    lines = [f"{passed} of {len(rows)} checks passed.", "", "| Check | Result | Time | Detail |", "|---|---|---|---|"]
    lines += [f"| {r['check']} | {'Pass' if r['passed'] else '**Fail**'} | {r['seconds']} s | {r['detail'][:200].replace('|', '/')} |" for r in rows]
    (report / "mcp_client_test.md").write_text("\n".join(lines) + "\n")
    print(lines[0])
    return passed == len(rows)


sys.exit(not asyncio.run(main()))
