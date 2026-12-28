"""Start the real server and talk to it with the MCP client. Blender is not started, so this covers only the
connection, the tool list, input checks and the message shown when Blender is missing."""
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parent.parent / "mcp_server"
sys.path.insert(0, str(SERVER))
from hub import heartbeat  # noqa: E402

TOOLS = {"list_plugins", "list_objects", "job_status", "list_jobs", "cancel_job", "render_preview", "save_file",
         "water_list_parameters", "water_list_presets", "water_create", "water_get_state", "water_set_parameters",
         "water_apply_preset", "water_set_object", "water_set_pouring", "water_start_simulation"}


def test_server_without_blender(tmp_path):
    async def talk():
        heartbeat.start()
        server = StdioServerParameters(command=sys.executable, args=[
            str(SERVER / "server.py"), "--output-dir", str(tmp_path), "--blender", str(tmp_path / "no-blender")])
        async with stdio_client(server) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == TOOLS
            assert all(t.description for t in tools)

            async def call(name, **arguments):
                answer = await client.call_tool(name, arguments)
                return answer.isError, " ".join(c.text for c in answer.content if c.type == "text")

            failed, text = await call("list_plugins")
            assert not failed and json.loads(text)["plugins"][0]["name"] == "water"
            for name, arguments, words in (
                    ("water_get_state", {"project": "nothing"}, "no project"),
                    ("water_create", {"project": "../outside"}, "not allowed"),
                    ("water_create", {"project": "a", "source_blend": "relative.blend"}, "full path"),
                    ("job_status", {"job_id": "x"}, "no job"),
                    ("water_list_presets", {}, "could not be started")):
                failed, text = await call(name, **arguments)
                assert failed and words in text, text

    asyncio.run(asyncio.wait_for(talk(), 60))
    assert {p.name for p in tmp_path.iterdir()} == {".blender-mcp"}
