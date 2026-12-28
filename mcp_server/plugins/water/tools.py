"""The MCP tools of the Realistic Water plugin."""
import json
from pathlib import Path
import shutil
from typing import Annotated, Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from hub.plugin import Plugin
from hub.runner import check_name

FOLDER = Path(__file__).resolve().parent
CACHE, MARK = "water_cache", "realistic_water_cache.json"


def remove_unfinished(project):
    """Delete simulations that were stopped before they were complete. Finished ones and foreign folders stay."""
    for mark in (project / CACHE).glob(f"*/{MARK}"):
        try:
            complete = json.loads(mark.read_text()).get("frames")
        except ValueError:
            complete = False
        if not complete and not mark.parent.is_symlink():
            shutil.rmtree(mark.parent)


PLUGIN = Plugin(name="water", title="Realistic Water", folder=FOLDER,
                extension_zip=max(FOLDER.glob("realistic_water-*.zip")), clean_up=remove_unfinished, saved_folders=(CACHE,))

Project = Annotated[str, Field(description="Project name, as given to water_create")]
Part = Literal["shared", "waves", "ripples", "liquid", "look", "foam"]
Place = Annotated[list[float], Field(min_length=3, max_length=3, description="[x, y, z] in metres")]


class Key(BaseModel):
    frame: Annotated[int, Field(ge=-100000, le=1000000)]
    location: Place


def register(mcp, hub):
    known = {}   # lists that depend only on the installed plugin

    async def fixed(action):
        if action not in known:
            answer = await hub.call("water", action)
            if "items" not in answer:
                return answer      # still running: a job
            known[action] = answer
        return known[action]

    async def act(project, action, **arguments):
        hub.project(project)
        return await hub.call("water", action, arguments, project=project)

    @mcp.tool()
    async def water_list_parameters(part: Annotated[Part | None, Field(description="Only this group")] = None) -> dict:
        """All water parameters with key, unit, range or choices, default, source paper and explanation."""
        answer = await fixed("parameters")
        if "items" not in answer:
            return answer
        return {"parameters": [p for p in answer["items"] if part in (None, p["key"].split(".")[0])]}

    @mcp.tool()
    async def water_list_presets() -> dict:
        """The presets, the values each one sets, and whether it needs a liquid simulation afterwards."""
        answer = await fixed("presets")
        return {"presets": answer["items"]} if "items" in answer else answer

    @mcp.tool()
    async def water_create(
            project: Annotated[str, Field(description="Name for the new project: letters, digits, '-' and '_'")],
            source_blend: Annotated[str | None, Field(description="Full path of an existing .blend to add water to. It is "
                                                      "only read, never changed. Left out: a new simple test scene with a "
                                                      "ball, a boat, a spout, a camera and light")] = None,
            overwrite: Annotated[bool, Field(description="Replace an existing project of this name")] = False) -> dict:
        """Create water in a new scene, or in a working copy of a given .blend file."""
        check_name(project, "Project")
        if project in hub.projects() and not overwrite:
            raise ToolError(f"Project '{project}' already exists. Choose another name, or set overwrite to true to replace it.")
        source = None
        if source_blend is not None:
            source = Path(source_blend).expanduser()
            if not source.is_absolute() or source.suffix != ".blend" or not source.is_file():
                raise ToolError(f"source_blend must be the full path of an existing .blend file, not '{source_blend}'.")

        def after(result):   # simulations of a replaced project do not fit the new one
            shutil.rmtree(hub.state / "projects" / project / CACHE, ignore_errors=True)
            return {"project": project, **result}

        return await hub.call("water", "create", {"new": source is None}, project=project,
                              open_file=source or "", after=after)

    @mcp.tool()
    async def water_get_state(project: Project) -> dict:
        """Current values, wave height, water objects, pouring point, liquid simulation and warnings."""
        hub.project(project)
        return await hub.call("water", "state", project=project, save=False)

    @mcp.tool()
    async def water_set_parameters(
            project: Project,
            values: Annotated[dict[str, bool | int | float | str],
                              Field(description='For example {"waves.wind_speed": 9, "shared.depth": 20}', min_length=1)]) -> dict:
        """Change water parameters. All are checked first; if one is wrong, none is changed."""
        return await act(project, "set", values=values)

    @mcp.tool()
    async def water_apply_preset(project: Project, preset: Annotated[str, Field(description="Identifier from water_list_presets")]) -> dict:
        """Apply a preset. In the test scene it also sets the objects, sky and camera."""
        return await act(project, "preset", name=preset)

    @mcp.tool()
    async def water_set_object(
            project: Project,
            object_name: Annotated[str, Field(description="Name of a mesh object, see list_objects")],
            makes_ripples: Annotated[bool, Field(description="Its movement makes ripples and a wake")] = True,
            reflects_ripples: Annotated[bool, Field(description="Ripples bounce off it")] = False,
            splashes: Annotated[bool, Field(description="It throws up liquid inside the liquid box (needs a simulation)")] = False,
            strength: Annotated[float, Field(ge=0, le=5, description="1 follows the displaced water")] = 1.0,
            motion: Annotated[list[Key] | None, Field(min_length=2, max_length=500, description="Optional path: the object "
                              "moves in straight lines between these places. Replaces all animation of the object")] = None) -> dict:
        """Choose an object that makes ripples, reflects them or splashes. A still object makes no ripples: give it a motion.

        Each call sets all four switches of the object, so repeat those that should stay on."""
        return await act(project, "object", name=object_name, makes_ripples=makes_ripples, reflects_ripples=reflects_ripples,
                         splashes=splashes, strength=strength, motion=[k.model_dump() for k in motion] if motion else None)

    @mcp.tool()
    async def water_set_pouring(
            project: Project,
            location: Annotated[Place | None, Field(description="Opening of the spout, [x, y, z] in metres")] = None,
            flow_rate: Annotated[float | None, Field(description="L/s")] = None,
            opening_size: Annotated[float | None, Field(description="Diameter in m")] = None,
            tilt: Annotated[float | None, Field(description="Degrees, 0 is straight down")] = None,
            heading: Annotated[float | None, Field(description="Degrees, direction of a tilted stream")] = None,
            start: Annotated[float | None, Field(description="Seconds after the water starts")] = None,
            stop: Annotated[float | None, Field(description="Seconds after the water starts")] = None,
            enabled: bool = True,
            centre_box: Annotated[bool, Field(description="Move the liquid box so that it is centred on the spout")] = False) -> dict:
        """Add a pouring source or adjust it. Only the given values change. Needs water_start_simulation to be seen."""
        return await act(project, "pouring", location=location, enabled=enabled, centre_box=centre_box,
                         values={k: v for k, v in {"flow_rate": flow_rate, "opening_size": opening_size, "pour_tilt": tilt,
                                                   "pour_heading": heading, "pour_start": start, "pour_stop": stop}.items() if v is not None})

    @mcp.tool()
    async def water_start_simulation(
            project: Project,
            quality: Annotated[Literal["PREVIEW", "FINAL"] | None, Field(description="Left out: the project's quality. "
                               "Final can take half an hour or more")] = None) -> dict:
        """Start simulating pouring and splashing as a job and return at once. Follow it with job_status, stop it with cancel_job."""
        hub.project(project)
        job = await hub.start("water", "simulate", {"quality": quality}, project=project)
        return job.describe()
