"""The liquid box in the scene: simulate it, keep it on disk, show it, join it to the waves.

Simulating is a separate step (api.simulate_liquid or the panel button). Afterwards any
frame can be opened. The box has its own small cache; Blender's solver files are deleted.
"""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import time

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

from . import aeration, foam, liquid, liquid_solver, settings

FOLDER = "water_cache"                       # beside the .blend file
MARK = "realistic_water_cache.json"          # only folders holding this file are ever deleted
BOX = "water_box"                            # vertex attribute read by the seam in the material
SEAM = "Water_Seam"
APART = 0.0002                               # m by which the liquid lies above the waves; rays slip through two equal sheets
OVERLAP = 0.003                              # m by which both sheets reach over the edge, so no flat ray slips between them
AIR_HEIGHT = 0.15                            # m above the still level from which splashes count as full of air
FALLING = 0.06                               # m above the still level from which water counts as falling, not floating
MAP_CELLS = 64                               # height map per side, for the ripples
# Settings that act when the liquid is shown, so they need no new simulation.
SHOWN_LATER = {"liquid.enabled", "liquid.edge_blend", "liquid.makes_ripples", "liquid.ripple_pull", "liquid.fade_out",
               "liquid.surface_tension", "liquid.droplet_size", "liquid.cache_limit"}


class LiquidError(RuntimeError):
    """The simulation could not start or had to stop."""


# -------------------------------------------------------------------- cache

def cache_root():
    """The plugin's own folder: beside the saved file, or in Blender's temporary folder."""
    home = Path(bpy.path.abspath("//")) if bpy.data.filepath else Path(bpy.app.tempdir)
    return home / FOLDER


def _own_folders():
    root = cache_root()
    if not root.is_dir():
        return []
    return [p for p in sorted(root.iterdir()) if p.is_dir() and not p.is_symlink() and (p / MARK).is_file()]


def _size(folder):
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def cache_info():
    folders = [{"name": p.name, "megabytes": round(_size(p) / 1e6, 2)} for p in _own_folders()]
    return {"folder": str(cache_root()), "simulations": folders,
            "megabytes": round(sum(f["megabytes"] for f in folders), 2)}


def clear_cache():
    """Delete the plugin's own simulations, and nothing else. Returns the megabytes freed."""
    freed = cache_info()["megabytes"]
    for folder in _own_folders():
        shutil.rmtree(folder)
    root = cache_root()
    if root.is_dir() and not any(root.iterdir()):
        root.rmdir()
    _open.clear()
    return freed


# ------------------------------------------------------------- what is simulated

def splashers(scene):
    return sorted((o for o in scene.objects if o.type == "MESH" and o.realistic_water.splashes), key=lambda o: o.name)


def frame_count(scene):
    fps = scene.render.fps / scene.render.fps_base
    return max(2, round(settings.read(scene, "liquid.duration") * fps) + 1)


def _identity(scene):
    """Everything that shapes the simulation. Object motion is read when simulating, not here."""
    from . import surface
    values = {p.key: settings.read(scene, p.key) for p in settings.PARAMETERS
              if p.part == "liquid" and p.key not in SHOWN_LATER}
    final = settings.read(scene, "shared.quality") == "FINAL"
    cells = values.pop("liquid.final_resolution"), values.pop("liquid.resolution")
    values["cells"] = cells[0] if final else cells[1]
    for key in ("shared.gravity", "shared.depth", "shared.time_scale", "shared.start_frame", "shared.water_level"):
        values[key] = settings.read(scene, key)
    values["fps"] = scene.render.fps / scene.render.fps_base
    spout = surface.by_role(scene, "spout_point")
    values["spout"] = [round(v, 5) for v in spout.location] if spout and values["liquid.pour"] else None
    values["bodies"] = [o.name for o in splashers(scene)]
    return values


def _folder(scene):
    values = _identity(scene)
    key = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:10]
    name = re.sub(r"[^A-Za-z0-9]+", "_", scene.name)
    return cache_root() / f"{name}-{settings.read(scene, 'shared.quality').lower()}-{key}"


@dataclass
class Simulation:
    folder: Path
    info: dict

    def frame(self, number):
        """Arrays of one frame, counted from 0."""
        if number not in self._frames():
            self._frames().clear()
            with np.load(self.folder / f"frame_{number:05}.npz") as data:
                self._frames()[number] = {k: data[k] for k in data.files}
        return self._frames()[number]

    def _frames(self):
        return self.__dict__.setdefault("_loaded", {})

    def maps(self):
        """Pool height on a regular grid for every frame, in m above the rest level."""
        if "_maps" not in self.__dict__:
            self._maps = np.load(self.folder / "heights.npy")
        return self._maps


_open = {}   # folder -> Simulation


def current(scene):
    """The finished simulation that fits the present settings, or None."""
    if not settings.read(scene, "liquid.enabled"):
        return None
    folder = _folder(scene)
    mark = folder / MARK
    if not mark.is_file():
        return None
    if str(folder) not in _open:
        info = json.loads(mark.read_text())
        if not info.get("frames"):
            return None
        _open.clear()
        _open[str(folder)] = Simulation(folder, info)
    return _open[str(folder)]


def strength_at(scene, sim, frame):
    """0 outside the simulated time, 1 inside it, fading out at the end."""
    number, last = frame - sim.info["start_frame"], sim.info["frames"] - 1
    if not 0 <= number <= last:
        return 0.0
    fade = settings.read(scene, "liquid.fade_out") * sim.info["fps"]
    return float(liquid.ramp((last - number) / fade)) if fade > 0 else 1.0


# ---------------------------------------------------------------- simulating

def _box(scene, folder, tracks, shapes):
    from . import surface
    get = lambda name: settings.read(scene, f"liquid.{name}")
    values, fps = _identity(scene), scene.render.fps / scene.render.fps_base
    centre = np.array([get("area_x"), get("area_y"), settings.read(scene, "shared.water_level")])
    frames, spout = frame_count(scene), None
    if get("pour"):
        point = surface.by_role(scene, "spout_point")
        if point is None:
            raise LiquidError("There is no pouring point. Add one with place_spout().")
        for layer in scene.view_layers:   # the point may have been moved just now
            layer.update()
        place = np.array(point.matrix_world.translation) - centre
        if max(abs(place[:2])) > get("area_size") / 2 or not -get("area_depth") < place[2] < get("area_height"):
            raise LiquidError("The pouring point lies outside the liquid box. Move it, or move or enlarge the box.")
        spout = (tuple(place), tuple(liquid.direction(get("pour_tilt"), get("pour_heading"))), get("opening_size"),
                 liquid.outlet_speed(get("flow_rate") / 1000, get("opening_size")),
                 1 + round(get("pour_start") * fps), 1 + round(get("pour_stop") * fps))
        if spout[5] <= spout[4]:
            spout = None
    move = np.eye(4)
    move[:3, 3] = -centre
    bodies = tuple((v, f, [move @ m for m in t]) for (v, f), t in zip(shapes, tracks))
    return liquid_solver.Box(
        folder=str(folder), size=get("area_size"), depth=min(get("area_depth"), settings.read(scene, "shared.depth")),
        height=get("area_height"), cells=values["cells"], frames=frames, fps=fps,
        gravity=settings.read(scene, "shared.gravity"), time_scale=max(settings.read(scene, "shared.time_scale"), 1e-4),
        viscosity=get("viscosity"), flip_ratio=get("flip_ratio"),
        method=get("method"), spray=get("spray_amount"), foam_lifetime=get("foam_lifetime"), spout=spout, bodies=bodies)


def _motion(scene, objects, start, frames):
    """World matrices of the objects at every simulated frame, and their shapes."""
    from . import ripple_objects
    if not objects:
        return [], []
    tracks = {}
    ripple_objects._scan(scene, objects, tracks, range(start, start + frames))
    shapes, graph = [], scene.view_layers[0].depsgraph
    for obj in objects:
        found = obj.evaluated_get(graph)
        mesh = found.to_mesh()
        shapes.append(([tuple(v.co) for v in mesh.vertices], [tuple(p.vertices) for p in mesh.polygons]))
        found.to_mesh_clear()
    return [[tracks[f][i] for f in range(start, start + frames)] for i in range(len(objects))], shapes


def simulate(scene, report=None):
    """Run the solver for the present settings and store the result. Blocks until it is done."""
    from . import ripple_objects, surface
    surface.create(scene)
    folder, limit = _folder(scene), settings.read(scene, "liquid.cache_limit") * 1e9
    if folder.exists() and not (folder / MARK).is_file():
        raise LiquidError(f"'{folder}' exists but was not made by this plugin.")
    shutil.rmtree(folder, ignore_errors=True)
    _open.pop(str(folder), None)
    # One result per scene and quality is kept: older settings of the same scene make room.
    prefix = folder.name.rsplit("-", 1)[0] + "-"
    for old in _own_folders():
        if old.name.startswith(prefix):
            shutil.rmtree(old)
    others = sum(_size(p) for p in _own_folders())
    free = shutil.disk_usage(folder.parent if folder.parent.exists() else Path(folder.anchor)).free
    if others >= limit or free < 1e9:
        raise LiquidError("The liquid cache is full or the disk has less than 1 GB left. Clear the cache or raise the limit.")
    work = folder / "solver"
    work.mkdir(parents=True)
    start = settings.read(scene, "shared.start_frame")
    info = {"made_by": "realistic_water", "scene": scene.name, "settings": _identity(scene), "start_frame": start,
            "frames": 0}
    (folder / MARK).write_text(json.dumps(info))
    began, stored, peak, maps, volumes, counts, drifts, stopped = time.perf_counter(), 0, 0, [], [], [], [], ""
    try:
        tracks, shapes = _motion(scene, splashers(scene), start, frame_count(scene))
        box = _box(scene, work, tracks, shapes)
        half, rest = box.size / 2, None
        for frame, points, tris, spots, kinds, raw in liquid_solver.run(box):
            volumes.append(liquid.volume(points, tris))
            points, tris = liquid.open_surface(points, tris, half, -box.depth, box.cell)
            heights = liquid.height_map(points, tris, half, min(MAP_CELLS, box.cells)) if len(tris) else np.zeros((8, 8))
            if rest is None:
                rest = float(np.median(heights))    # the mesh of the solver lies a fraction of a cell off
            # The solver gains water in splashes, so the pool would rise. Its level is held here:
            # the middle height of the pool counts as still water in every frame.
            level = float(np.median(heights))
            points[:, 2] -= rest + (level - rest) * (1 - liquid.ramp((points[:, 2] - level) / liquid.LIFT_FADE))
            drifts.append(level - rest)
            maps.append(heights - level)
            path = folder / f"frame_{frame - 1:05}.npz"
            np.savez_compressed(path, points=points, tris=tris, spots=spots, kinds=kinds)
            counts.append(len(spots))
            stored += path.stat().st_size
            peak = max(peak, stored + raw)
            if report:
                report(frame, box.frames)
            if others + stored + raw > limit:
                stopped = f"Stopped at frame {frame} of {box.frames}: the cache limit is reached."
                break
        np.save(folder / "heights.npy", np.array(maps, dtype=np.float32))
        info.update({
            "frames": len(maps), "wanted_frames": box.frames, "fps": box.fps, "cell_m": box.cell, "size": box.size,
            "depth": box.depth, "height": box.height, "centre": [settings.read(scene, "liquid.area_x"),
                                                               settings.read(scene, "liquid.area_y")],
            "bodies": [o.name for o in splashers(scene)],
            "seconds": round(time.perf_counter() - began, 1), "megabytes": round(stored / 1e6, 1),
            "peak_megabytes": round(peak / 1e6, 1), "first_volume_m3": volumes[0], "last_volume_m3": volumes[-1],
            "most_particles": max(counts), "level_drift_removed_m": round(max(drifts, key=abs), 4), "outlet_speed_m_s": box.spout[3] if box.spout else 0.0, "stopped": stopped})
        shutil.rmtree(work)
        (folder / MARK).write_text(json.dumps(info))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    ripple_objects.reset(scene)
    surface.refresh(scene)
    return info


def warnings(scene):
    notes = []
    if not settings.read(scene, "liquid.enabled"):
        return notes
    get = lambda name: settings.read(scene, f"liquid.{name}")
    final = settings.read(scene, "shared.quality") == "FINAL"
    cell = max(get("area_size"), min(get("area_depth"), settings.read(scene, "shared.depth")) + get("area_height")) / (
        get("final_resolution") if final else get("resolution"))
    if get("pour") and get("opening_size") < 3.99 * cell:
        notes.append(f"The opening is under 4 cells wide ({cell * 100:.1f} cm each), so the flow can be about a quarter "
                     "off, or worse below 3 cells. Raise the resolution or make the box smaller.")
    sim = current(scene)
    if sim is None:
        notes.append("The liquid is not simulated for these settings and this quality.")
    elif sim.info["stopped"]:
        notes.append(sim.info["stopped"])
    return notes


# ------------------------------------------------------------------ showing

def ripple_target(scene):
    """What the ripple solver needs: (key, function frame -> (height map, strength), centre, half, blend, pull)."""
    sim = current(scene)
    if sim is None:
        return None
    key = (str(sim.folder), sim.info["seconds"], settings.read(scene, "liquid.makes_ripples"),
           settings.read(scene, "liquid.edge_blend"), settings.read(scene, "liquid.ripple_pull"),
           settings.read(scene, "liquid.fade_out"))

    def at(frame):
        strength = strength_at(scene, sim, frame)
        return (sim.maps()[frame - sim.info["start_frame"]], strength) if strength else (None, 0.0)

    return {"key": key, "at": at, "centre": sim.info["centre"], "half": _half(sim), "size": sim.info["size"],
            "blend": settings.read(scene, "liquid.edge_blend"), "bodies": set(sim.info["bodies"]),
            "pull": settings.read(scene, "liquid.ripple_pull") if settings.read(scene, "liquid.makes_ripples") else 0.0}


def _half(sim):
    """Half the side of the visible box: a few cells inside the solver's walls."""
    return sim.info["size"] / 2 - liquid.SEAM_CELLS * sim.info["cell_m"]


def hole(scene):
    """(centre x, centre y, half side) of the part of the wave surface that the liquid replaces now, or None."""
    sim = current(scene)
    if sim is None or not strength_at(scene, sim, scene.frame_current):
        return None
    return (*sim.info["centre"], _half(sim))


def show(scene, water, axis, px, py, wind, total, extra):
    """Put this frame's liquid into the scene. The grids describe the wave surface, relative to it.

    extra: foam, fresh foam, crest, and the still-water x and y of each point, which the material needs.
    """
    from . import look, surface
    obj, cloud = surface.by_role(scene, "liquid"), surface.by_role(scene, "spray")
    sim, frame = current(scene), scene.frame_current
    strength = strength_at(scene, sim, frame) if sim else 0.0
    if not strength:
        for old in (obj, cloud):
            if old and not old.hide_render:
                old.hide_render = old.hide_viewport = True
        return
    if obj is None:
        obj = bpy.data.objects.new("Water_Liquid", bpy.data.meshes.new("Water_Liquid"))
        obj[surface.ROLE] = "liquid"
        surface.collection(scene).objects.link(obj)
    if cloud is None:
        cloud = bpy.data.objects.new("Water_Spray", bpy.data.pointclouds.new("Water_Spray"))
        cloud[surface.ROLE] = "spray"
        cloud.data.materials.append(look.material_for(scene, spray=True))
        look.update(scene, surface.wave_field(surface.wave_input(scene)) if settings.read(scene, "waves.enabled") else None,
                    surface.water_time(scene))
        surface.collection(scene).objects.link(cloud)
    if not obj.data.materials and water.data.materials:
        obj.data.materials.append(water.data.materials[0])
    for material in obj.data.materials:
        add_seam(material)
    centre = sim.info["centre"]
    for item in (obj, cloud):
        item.hide_render = item.hide_viewport = False
        item.location = (*centre, water.location.z)

    data = sim.frame(frame - sim.info["start_frame"])
    half, width = _half(sim), min(settings.read(scene, "liquid.edge_blend"), _half(sim))
    shift = np.array(centre) - np.array(water.location[:2])
    moving = liquid.activity(sim.maps()[frame - sim.info["start_frame"]], sim.info["cell_m"])
    below = _surface_reader(axis, px, py, np.stack([wind, total, *_grid_normals(px, py, total), *extra]))

    def place(points):
        """Join points to the waves. Also: is it a splash, how much is the liquid's own, the waves' normals."""
        points = points.astype(float)
        waves, outer, a, b, c, *skin = below(points[:, 0] + shift[0], points[:, 1] + shift[1])
        distance = liquid.inside(points[:, 0], points[:, 1], half)
        u, v = ((points[:, k] / sim.info["size"] + 0.5) * len(moving) - 0.5 for k in (0, 1))
        live, top = liquid.sample(moving, u, v), points[:, 2].copy()
        points[:, 2], splash = liquid.join(points, waves, outer, distance, width, strength, live)
        points[:, 2] += APART
        skin += [top, np.maximum(points[:, 2] - outer, 0.0)]
        own = strength * live * liquid.ramp(distance / width)
        return points, splash, own + (strength - own) * splash, np.stack([a, b, c], axis=1), skin

    tension = settings.read(scene, "liquid.surface_tension") * settings.read(scene, "shared.surface_tension")
    shortest = liquid.capillary_length(tension, settings.read(scene, "shared.density"), 1 / sim.info["fps"])
    points, splash, own, outside, (white, fresh, crest, rest_x, rest_y, top, gap) = place(liquid.round_off(data["points"], data["tris"], shortest))
    mesh, tris = obj.data, data["tris"]
    mesh.clear_geometry()
    mesh.vertices.add(len(points))
    mesh.loops.add(tris.size)
    mesh.polygons.add(len(tris))
    mesh.vertices.foreach_set("co", points.astype(np.float32).ravel())
    mesh.loops.foreach_set("vertex_index", tris.ravel())
    mesh.polygons.foreach_set("loop_start", np.arange(0, tris.size, 3, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.shade_smooth()
    # Equal heights are not enough: light would still show the edge if the slopes differed. So the shading
    # normals pass from the waves' to the liquid's in the same band as the heights.
    normals = np.empty(len(points) * 3, np.float32)
    mesh.vertex_normals.foreach_get("vector", normals)
    normals = own[:, None] * normals.reshape(-1, 3) + (1 - own[:, None]) * outside
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)
    (mesh.attributes.get("custom_normal") or mesh.attributes.new("custom_normal", "FLOAT_VECTOR", "POINT")).data.foreach_set("vector", normals.astype(np.float32).ravel())
    # Splashes above the seam stay visible beyond it, so they count as inside.
    write_box(mesh, np.where(splash > 0.5, -1.0, np.abs(points[:, 0]) - half - OVERLAP),
              np.where(splash > 0.5, -1.0, np.abs(points[:, 1]) - half - OVERLAP), -1.0)
    # The same skin as the waves around it, plus the foam that the solver's particles stand for.
    root = settings.root(scene)
    air = np.zeros(len(points))
    torn, lands = _aerated(scene, sim, data)
    real = _real_particles(scene, sim, data, torn, lands, frame)
    if root.foam.enabled:
        size, floating = sim.info["size"], data["spots"][real & (data["kinds"] > 0)]
        churned = foam.from_particles(floating, size, root.liquid.droplet_size / 2000, root.foam.splashes)
        u, v = ((points[:, k] / size + 0.5) * len(churned) - 0.5 for k in (0, 1))
        churned = liquid.sample(churned, u, v) * own * (1 - splash)
        white, fresh = (1 - (1 - a) * (1 - churned) for a in (white, fresh))
        # ARTISTIC: air in falling water. It starts just above the pool, so the heap where a stream lands is no white disc.
        air = root.foam.air * strength * splash * liquid.ramp(top / AIR_HEIGHT) * torn(top)
    surface.write_points(mesh, look.AIR, air)
    surface.write_points(mesh, look.FOAM, white)
    surface.write_points(mesh, look.FRESH, fresh)
    surface.write_points(mesh, look.CREST, crest)
    surface.write_points(mesh, look.REST, np.stack([rest_x, rest_y, np.zeros_like(rest_x)], axis=-1))
    surface.write_points(mesh, look.GAP, gap)
    mesh.update()

    spots, kinds = data["spots"][real], data["kinds"][real]
    spots = place(spots)[0] if len(spots) else spots
    keep = np.maximum(np.abs(spots[:, 0]), np.abs(spots[:, 1])) < half
    spots, kinds = spots[keep], kinds[keep]
    if strength < 1:  # thin out at the end instead of vanishing at once
        keep = np.random.default_rng(1).random(len(spots)) < strength
        spots, kinds = spots[keep], kinds[keep]
    _write_cloud(cloud.data, spots, kinds, settings.read(scene, "liquid.droplet_size") / 1000)


def _aerated(scene, sim, data):
    """Where water takes in air: a function height -> share for falling water, and the share where a pour lands.

    Speeds follow from free fall: from the pouring point for a pour, else from the highest water in the frame.
    """
    get = lambda key: settings.read(scene, key)
    gravity, rough = get("shared.gravity"), get("foam.turbulence")
    tension, density = get("shared.surface_tension"), get("shared.density")
    pour = sim.info["settings"].get("spout")
    if pour:
        start = liquid.outlet_speed(get("liquid.flow_rate") / 1000, get("liquid.opening_size"))
        high = pour[2] - get("shared.water_level")
    else:
        start, high = 0.0, max(float(data["points"][:, 2].max()), 0.0) if len(data["points"]) else 0.0
    speed = lambda z: np.sqrt(start ** 2 + 2 * gravity * np.maximum(high - z, 0.0))
    limit = aeration.falling_limit(rough, tension, density, gravity)
    lands = 1.0   # an object that hits the water always traps air behind it
    if pour and not sim.info["bodies"]:
        lands = float(aeration.share(speed(0.0), aeration.landing_limit(rough, tension, density, get("liquid.viscosity"))))
    return (lambda z: aeration.share(speed(z), limit)), lands


def _landing_frame(scene, sim):
    """Frame, counted from 0, in which the front of a pour reaches the still level, by free fall."""
    get = lambda key: settings.read(scene, key)
    gravity, fps = get("shared.gravity"), sim.info["fps"]
    down = -liquid.direction(get("liquid.pour_tilt"), get("liquid.pour_heading"))[2] * liquid.outlet_speed(
        get("liquid.flow_rate") / 1000, get("liquid.opening_size"))
    high = max(sim.info["settings"]["spout"][2] - get("shared.water_level"), 0.0)
    fall = (math.sqrt(down ** 2 + 2 * gravity * high) - down) / gravity
    return (get("liquid.pour_start") + fall / max(get("shared.time_scale"), 1e-4)) * fps


def _real_particles(scene, sim, data, torn, lands, frame):
    """Which of the solver's particles can exist. It makes them from speed and curvature alone, also inside a clear stream.

    Foam and bubbles need air: on falling water only where its skin tears, in the pool only if the pour carries air in.
    Drops are thrown up where a pour lands, so there are none before that, unless the skin tears in the air.
    Drops near the falling stream are part of it: a gap of under two cells is not resolved by the solver.
    """
    spots, kinds = data["spots"], data["kinds"]
    if not len(spots):
        return np.zeros(0, bool)
    chance = np.random.default_rng(3).random(len(spots))
    falling, airy = spots[:, 2] > FALLING, torn(spots[:, 2])
    keep = np.where(kinds > 0, chance < np.where(falling, airy, lands), True)
    if sim.info["settings"].get("spout") and not sim.info["bodies"] and frame - sim.info["start_frame"] < _landing_frame(scene, sim):
        keep &= falling & (chance < airy)
    elif sim.info["settings"].get("spout"):
        points, tris = data["points"], data["tris"]
        tris = tris[(points[tris][:, :, 2] > FALLING).all(axis=1)]
        drops = np.flatnonzero(falling & (kinds == 0) & (chance >= airy))
        if len(tris) and len(drops):
            used, tris = np.unique(tris, return_inverse=True)
            stream = BVHTree.FromPolygons(points[used].astype(float).tolist(), tris.reshape(-1, 3).tolist(), all_triangles=True)
            for i in drops:
                keep[i] = stream.find_nearest(spots[i].astype(float).tolist(), 2 * sim.info["cell_m"])[0] is None
    return keep


def _grid_normals(px, py, pz):
    """Normals of the wave surface at its grid points, as three grids."""
    a, b = (np.stack([np.gradient(g, axis=k) for g in (px, py, pz)]) for k in (0, 1))
    normal = np.cross(a, b, axis=0)
    return normal / np.maximum(np.linalg.norm(normal, axis=0), 1e-12)


def _write_cloud(cloud, spots, kinds, size):
    cloud.resize(len(spots))
    if not len(spots):
        cloud.update_tag()
        return
    # ARTISTIC: many small drops and a few large ones, from 0.3 to 3 times the chosen mean; the same for a frame each time.
    radius = 0.5 * size * np.clip(np.random.default_rng(2).lognormal(-0.125, 0.5, len(spots)), 0.3, 3.0)
    for name, kind, field, values in (("position", "FLOAT_VECTOR", "vector", spots),
                                      ("radius", "FLOAT", "value", radius), ("water_kind", "INT", "value", kinds)):
        attribute = cloud.attributes.get(name) or cloud.attributes.new(name, kind, "POINT")
        attribute.data.foreach_set(field, np.asarray(values, np.int32 if kind == "INT" else np.float32).ravel())
    cloud.update_tag()


def _surface_reader(axis, px, py, grids):
    """Heights of the wave surface at any x, y, as its mesh shows them.

    The wind waves move the mesh points sideways, so the point that is now at x, y is searched
    for first, by a few steps of the same iteration that the wave part uses.
    """
    step, low = axis[1] - axis[0], axis[0]
    shifts = np.stack([px - axis[:, None], py - axis[None, :]])
    moved = bool(np.abs(shifts).max() > 1e-9)

    def read(x, y):
        u, v = x, y
        for _ in range(6 if moved else 0):
            sx, sy = liquid.sample(shifts, (u - low) / step, (v - low) / step)
            u, v = x - sx, y - sy
        return liquid.sample(grids, (u - low) / step, (v - low) / step)
    return read


# ----------------------------------------------------------------- the seam

def write_box(mesh, dx, dy, side):
    """Store how far each point is outside the box in x and y (m), and which side is shown."""
    attribute = mesh.attributes.get(BOX) or mesh.attributes.new(BOX, "FLOAT_VECTOR", "POINT")
    values = np.stack([dx, dy, np.full(len(dx), side)], axis=1).astype(np.float32)
    attribute.data.foreach_set("vector", values.ravel())


def add_seam(material):
    """Let a material cut the wave surface and the liquid at exactly the same line.

    Both sheets overlap by a few cells at the same height. The material hides the wave surface
    inside the box and the liquid outside it. It changes nothing on objects without the attribute.
    In the narrow strip where both are shown, a ray that has just met one sheet must not meet the other:
    flat rays slipped under the upper sheet, were mirrored by the lower one and stayed trapped between them,
    which drew a dark line. So a sheet is hidden from a ray that has only just left the other one.
    """
    if material is None or material.node_tree is None:
        return
    tree = material.node_tree
    if SEAM in tree.nodes:
        return
    output = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if output is None or not output.inputs["Surface"].links:
        return
    shader = output.inputs["Surface"].links[0].from_socket
    box, parts = tree.nodes.new("ShaderNodeAttribute"), tree.nodes.new("ShaderNodeSeparateXYZ")
    box.attribute_name = BOX
    most, sided, hidden = (tree.nodes.new("ShaderNodeMath") for _ in range(3))
    most.operation, sided.operation, hidden.operation = "MAXIMUM", "MULTIPLY", "LESS_THAN"
    hidden.inputs[1].default_value = 0.0
    clear, mix = tree.nodes.new("ShaderNodeBsdfTransparent"), tree.nodes.new("ShaderNodeMixShader")
    mix.name = mix.label = SEAM
    # again: inside the strip, and the ray left the other sheet under 2 cm ago.
    path = tree.nodes.new("ShaderNodeLightPath")
    short, strip, again, either = (tree.nodes.new("ShaderNodeMath") for _ in range(4))
    short.operation = strip.operation = "LESS_THAN"
    again.operation, either.operation = "MULTIPLY", "MAXIMUM"
    short.inputs[1].default_value, strip.inputs[1].default_value = 0.02, 2.5 * OVERLAP
    for a, b in ((path.outputs["Ray Length"], short.inputs[0]), (sided.outputs[0], strip.inputs[0]),
                 (short.outputs[0], again.inputs[0]), (strip.outputs[0], again.inputs[1])):
        tree.links.new(a, b)
    for a, b in ((box.outputs["Vector"], parts.inputs[0]), (parts.outputs[0], most.inputs[0]),
                 (parts.outputs[1], most.inputs[1]), (most.outputs[0], sided.inputs[0]),
                 (parts.outputs[2], sided.inputs[1]), (sided.outputs[0], hidden.inputs[0]),
                 (hidden.outputs[0], either.inputs[0]), (again.outputs[0], either.inputs[1]),
                 (either.outputs[0], mix.inputs[0]), (shader, mix.inputs[1]), (clear.outputs[0], mix.inputs[2]),
                 (mix.outputs[0], output.inputs["Surface"])):
        tree.links.new(a, b)
