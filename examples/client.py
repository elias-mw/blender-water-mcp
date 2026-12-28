"""A small MCP client shared by the examples. It starts the server, prints every call and waits for long jobs."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parent.parent / "mcp_server"
sys.path.insert(0, str(SERVER))
from hub import heartbeat  # noqa: E402


@asynccontextmanager
async def connect(output, blender):
    """Gives call(tool, **arguments), which returns the tool's answer as a dictionary."""
    heartbeat.start()
    server = StdioServerParameters(command=sys.executable, args=[
        str(SERVER / "server.py"), "--output-dir", str(output), "--blender", blender])
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def ask(tool, arguments):
            answer = await client.call_tool(tool, arguments)
            text = next((c.text for c in answer.content if c.type == "text"), "{}")
            if answer.isError:
                raise SystemExit(f"{tool} failed: {text}")
            return json.loads(text)

        async def call(tool, **arguments):
            print(f"{tool}({json.dumps(arguments)})", flush=True)
            data = await ask(tool, arguments)
            while data.get("state") == "running":      # long work comes back as a job
                await asyncio.sleep(2)
                data = await ask("job_status", {"job_id": data["job_id"]})
                if data["state"] == "finished":
                    data = data["result"]
                elif data["state"] != "running":
                    raise SystemExit(f"{tool} {data['state']}: {data.get('error', '')}")
            for word in ("picture", "warnings", "notes"):
                if data.get(word):
                    print(f"  {word}: {data[word]}", flush=True)
            return data

        yield call


def run(example):
    """Run an example's async function example(call) with the options --output-dir and --blender."""
    parser = argparse.ArgumentParser(description=example.__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("output"), help="where projects and pictures go (default: ./output)")
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"), help="the Blender program (default: blender)")
    chosen = parser.parse_args()

    async def main():
        async with connect(chosen.output_dir.resolve(), chosen.blender) as call:
            await example(call)

    asyncio.run(main())
