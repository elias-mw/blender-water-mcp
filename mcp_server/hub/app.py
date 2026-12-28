"""Command line, and the tools that every plugin shares."""
import argparse
from contextlib import asynccontextmanager
import os
from typing import Annotated

from mcp.server.fastmcp import FastMCP, Image
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from . import heartbeat, plugin as plugins
from .runner import Hub

Project = Annotated[str, Field(description="Project name, as given when it was created")]
Place = Annotated[list[float], Field(min_length=3, max_length=3)]
PICTURE_LIMIT = 3_000_000   # bytes; larger pictures are named but not sent


def build(output, blender, wait):
    found = plugins.find()
    hub = Hub(output, blender, [p for p, _ in found], wait)

    @asynccontextmanager
    async def life(_):
        heartbeat.start()
        try:
            yield
        finally:
            await hub.close()

    mcp = FastMCP("blender-plugins", lifespan=life, log_level="WARNING", instructions=(
        "Creates scenes with Blender plugins in a background Blender. Work happens in named projects; nothing appears "
        "as a file until render_preview or save_file. Long work becomes a job: ask job_status until its state is "
        "finished. Files go only to " + str(hub.output) + "."))

    @mcp.tool()
    async def list_plugins() -> dict:
        """The Blender plugins this server offers, the existing projects and the output folder."""
        return {"plugins": [{"name": p.name, "title": p.title, "extension": p.extension_zip.name} for p in hub.plugins.values()],
                "projects": hub.projects(), "output_folder": str(hub.output)}

    @mcp.tool()
    async def list_objects(project: Project) -> dict:
        """The objects in a project, with type, place in metres and whether they are animated."""
        hub.project(project)
        return await hub.call(None, "objects", project=project, save=False)

    @mcp.tool()
    async def job_status(job_id: str) -> dict:
        """State of a job: running, finished, failed or cancelled, with progress, estimated time left and result."""
        return hub.job(job_id).describe()

    @mcp.tool()
    async def list_jobs() -> list[dict]:
        """All jobs since the server started, without their results."""
        return [{k: v for k, v in j.describe().items() if k != "result"} for j in hub.jobs.values()]

    @mcp.tool()
    async def cancel_job(job_id: str) -> dict:
        """Stop a running job. The project keeps the state it had before; an unfinished simulation is deleted."""
        job = hub.job(job_id)
        await hub.cancel(job)
        return job.describe()

    @mcp.tool(structured_output=False)
    async def render_preview(
            project: Project,
            file_name: Annotated[str, Field(description="Name of the picture without folder and ending")],
            frame: Annotated[int | None, Field(description="Frame to show. Left out: the preset's best frame, or the current one",
                                               ge=-100000, le=1000000)] = None,
            resolution_percent: Annotated[int, Field(ge=5, le=100)] = 50,
            samples: Annotated[int, Field(ge=1, le=512, description="More samples give less noise and take longer")] = 32,
            camera_at: Annotated[Place | None, Field(description="[x, y, z] in metres to look from, for this picture only. Needs "
                                                     "look_at. Left out: the scene's camera")] = None,
            look_at: Annotated[Place | None, Field(description="[x, y, z] in metres to look at, together with camera_at")] = None,
            overwrite: Annotated[bool, Field(description="Replace an existing picture of this name")] = False):
        """Render one frame to a PNG in the output folder and return it. Uses Cycles on the processor."""
        hub.project(project)
        if (camera_at is None) != (look_at is None):
            raise ToolError("Give both camera_at and look_at, or neither.")
        path = hub.picture_path(file_name, overwrite)
        holder = {}

        def after(result):
            hub.deliver(holder["folder"] / "image.png", path, overwrite)
            return {"picture": str(path), **result}

        job = await hub.start(None, "render", {"frame": frame, "percent": resolution_percent, "samples": samples,
                                              "camera_at": camera_at, "look_at": look_at},
                              project=project, save=False, after=after)
        holder["folder"] = job.folder
        answer = await hub.finish(job)
        if "picture" in answer and path.stat().st_size <= PICTURE_LIMIT:
            return [answer, Image(path=path)]
        return answer

    @mcp.tool()
    async def save_file(
            project: Project,
            file_name: Annotated[str, Field(description="Name without folder and ending. Makes <output>/<name>/<name>.blend")],
            overwrite: Annotated[bool, Field(description="Replace an existing file of this name")] = False) -> dict:
        """Save the project as a .blend file in its own folder, with the stored simulations it needs beside it."""
        folder = hub.project(project)
        path = hub.scene_path(file_name, overwrite)
        path.parent.mkdir(exist_ok=True)
        part = path.with_name(".saving.blend")   # same folder, so that relative paths inside the file are right

        def after(result):
            hub.deliver(part, path, overwrite)
            megabytes = hub.copy_saved_folders(folder, path.parent)
            return {"file": str(path), "file_megabytes": round(path.stat().st_size / 1e6, 1),
                    "simulation_megabytes": megabytes, **result}

        return await hub.call(None, "save", {"path": str(part)}, project=project, save=False, after=after)

    for _, register in found:
        register(mcp, hub)
    return mcp


def main():
    parser = argparse.ArgumentParser(description="MCP server for Blender plugins (stdio)")
    parser.add_argument("--output-dir", default=os.environ.get("BLENDER_MCP_OUTPUT"),
                        help="the only folder the server writes to (or set BLENDER_MCP_OUTPUT)")
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"), help="path of the Blender program")
    parser.add_argument("--wait", type=float, default=45, help="seconds a call waits before it hands back a job")
    chosen = parser.parse_args()
    if not chosen.output_dir:
        parser.error("--output-dir is needed: the only folder the server writes to")
    build(chosen.output_dir, chosen.blender, chosen.wait).run()
