"""Chosen Blender objects as ripple makers and reflectors.

Ripples depend on everything that happened before, so this module records where
the objects are at each frame, runs the solver from the first frame, and keeps
checkpoints. Any frame can be opened: missing frames are worked out first.

Simplifications: an object's shape is read once (no deforming meshes), it moves
in a straight line between frames, and it meets the wind wave height at its centre.
"""
from dataclasses import dataclass, field
import math

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np

from . import liquid, ripples, settings

MAX_POINTS = 30_000      # sample points per object
MAX_SUBSTEPS = 32        # solver steps per frame
CHECKPOINTS = 40         # stored states over the frame range
MIN_CHECKPOINT_GAP = 10  # frames

busy = False             # True while the timeline is being scanned


# ----------------------------------------------------------- picking objects

def _changed(group, _context):
    from . import surface
    for scene in group.id_data.users_scene:
        surface.refresh(scene)


class RealisticWater_object(bpy.types.PropertyGroup):
    makes_ripples: bpy.props.BoolProperty(
        name="Makes ripples", default=False, update=_changed,
        description="Rings when it drops in, a wake when it moves, small ripples when it bobs")
    reflects_ripples: bpy.props.BoolProperty(
        name="Reflects ripples", default=False, update=_changed,
        description="Ripples bounce off this object while Reflect from objects is on")
    strength: bpy.props.FloatProperty(
        name="Object strength (x)", default=1.0, min=0, max=5, update=_changed,
        description="Ripple height of this object. 1 follows the water it displaces")
    splashes: bpy.props.BoolProperty(
        name="Splashes", default=False,
        description="Throws up liquid in the liquid box. Simulate the liquid again after changing this")


def chosen(scene):
    """The scene's water objects, in a fixed order."""
    return sorted((o for o in scene.objects if o.type == "MESH"
                   and (o.realistic_water.makes_ripples or o.realistic_water.reflects_ripples)), key=lambda o: o.name)


# -------------------------------------------------------------- object shape

@dataclass
class Shape:
    """An object filled with small volumes, in its own coordinates."""
    points: np.ndarray    # (n, 4), homogeneous
    volume: np.ndarray    # m3 each, at the size the object had when sampled
    spacing: float        # m, vertical
    scale: float          # determinant of the matrix when sampled


def _sample_shape(obj, depsgraph, matrix, finest):
    """Fill the mesh with columns, using upward rays. An open top is treated as closed."""
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    faces = [tuple(p.vertices) for p in mesh.polygons]
    evaluated.to_mesh_clear()
    if not faces:
        return None
    world = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    low, extent = world.min(axis=0), np.ptp(world, axis=0)
    if extent.min() < 1e-6:
        return None  # a flat sheet displaces no water
    step = max(min(finest, extent.min() / 10), (extent.prod() / MAX_POINTS) ** (1 / 3))
    count = np.maximum(np.ceil(extent / step), 1).astype(int)
    gap = extent / count
    aside = (1e-3, 1.6e-3, 0)  # so that rays do not run exactly along mesh edges
    centre = [low[a] + (np.arange(count[a]) + 0.5 + aside[a]) * gap[a] for a in range(3)]
    tree = BVHTree.FromPolygons([Vector(v) for v in world], faces)
    up, start, top = Vector((0, 0, 1)), low[2] - 1.0, low[2] + extent[2]
    points, volumes = [], []
    for x in centre[0]:
        for y in centre[1]:
            hits, z = [], start
            while (hit := tree.ray_cast(Vector((x, y, z)), up)[0]) is not None:
                if not hits or hit.z - hits[-1] > 1e-5:
                    hits.append(hit.z)
                z = hit.z + 1e-4
            if len(hits) % 2:
                hits.append(top)
            filled = np.zeros(count[2])
            for a, b in zip(hits[::2], hits[1::2]):
                filled += np.clip(np.minimum(centre[2] + gap[2] / 2, b) - np.maximum(centre[2] - gap[2] / 2, a), 0, None)
            used = filled > 0
            if used.any():
                points.append(np.stack([np.full(used.sum(), x), np.full(used.sum(), y), centre[2][used],
                                        np.ones(used.sum())], axis=1))
                volumes.append(filled[used] * gap[0] * gap[1])
    if not points:
        return None
    local = np.concatenate(points) @ np.linalg.inv(matrix).T
    return Shape(local, np.concatenate(volumes), gap[2], abs(np.linalg.det(matrix)))


# -------------------------------------------------------------- simulation

@dataclass
class Run:
    objects_key: tuple = ()
    solver_key: tuple = ()
    tracks: dict = field(default_factory=dict)   # frame -> one 4x4 matrix per object
    solver: ripples.RippleSolver = None
    shapes: list = None
    states: dict = field(default_factory=dict)   # frame -> (h, phi)
    frame: int = None                            # frame the solver stands at
    grids: tuple = None                          # (height, vertical speed) at that frame
    unsure: int = None                           # frame read outside playback: a pose without a keyframe is lost later


_runs = {}  # scene session_uid -> Run


def solver_input(scene):
    """Translate the settings into the units of ripples.py."""
    shared, r = settings.root(scene).shared, settings.root(scene).ripples
    cells = r.final_resolution if shared.quality == "FINAL" else r.resolution
    return ripples.RippleInput(
        size=(r.area_size,) * 2, cells=(cells,) * 2, depth=shared.depth, damping=r.damping, viscosity=r.viscosity,
        smallest_ripple=r.smallest_ripple, open_edges=not r.reflect_edges, edge_width=r.edge_width,
        gravity=shared.gravity, surface_tension=shared.surface_tension if r.use_surface_tension else 0.0,
        density=shared.density)


def heights(scene, x, y, wind, depsgraph=None, box=None):
    """Ripple height (m) and vertical speed (m/s) at world x, y, or None when there are none.

    wind: (key, function (frame, x, y) -> wind wave height in m) or (None, None).
    box: what liquid_box.ripple_target gives, or None when no liquid is simulated.
    """
    r = settings.root(scene).ripples
    objects = chosen(scene)
    if not r.enabled or not (any(o.realistic_water.makes_ripples for o in objects) or box and box["pull"]):
        return None
    run = _simulate(scene, objects, wind, depsgraph, box)
    if run is None:
        return None
    cell = run.solver.cell
    u = (x - r.area_x + r.area_size / 2) / cell[0] - 0.5
    v = (y - r.area_y + r.area_size / 2) / cell[1] - 0.5
    return tuple(r.strength * ripples.sample_cubic(grid, u, v) for grid in run.grids)


def first_frame(scene):
    fps = scene.render.fps / scene.render.fps_base
    return settings.root(scene).shared.start_frame - round(settings.root(scene).ripples.pre_roll * fps)


def _simulate(scene, objects, wind, depsgraph, box):
    """Bring the scene's run to the current frame and return it."""
    start, frame = first_frame(scene), scene.frame_current
    if frame < start:
        return None
    playing = depsgraph is not None
    depsgraph = depsgraph or _depsgraph(scene)  # first, because its update may reset the run
    run = _runs.setdefault(scene.session_uid, Run())
    if run.unsure not in (None, frame):
        old = run.tracks.pop(run.unsure)
        _scan(scene, objects, run.tracks, [run.unsure])
        if old.shape != run.tracks[run.unsure].shape or not np.allclose(old, run.tracks[run.unsure], atol=1e-5):
            run.objects_key = None  # start again below
        run.unsure = None
    key = tuple((o.session_uid, o.realistic_water.makes_ripples, o.realistic_water.reflects_ripples,
                 o.realistic_water.strength) for o in objects)
    here = _matrices(objects, depsgraph) if scene.frame_subframe == 0 else None
    if run.objects_key != key or (here is not None and frame in run.tracks
                                  and not np.allclose(run.tracks[frame], here, atol=1e-5)):
        run = _runs[scene.session_uid] = Run(objects_key=key)
    if here is not None:
        run.tracks[frame] = here
        run.unsure = None if playing else frame
    missing = [f for f in range(start, frame + 1) if f not in run.tracks]
    if missing:
        _scan(scene, objects, run.tracks, missing)

    shared, r = settings.root(scene).shared, settings.root(scene).ripples
    dt = shared.time_scale * scene.render.fps_base / scene.render.fps
    r_input = solver_input(scene)
    solver_key = (r_input, start, dt, r.area_x, r.area_y, shared.water_level, r.reflect_objects, wind[0],
                  box and box["key"])
    if run.solver_key != solver_key:
        run.solver_key, run.solver = solver_key, ripples.RippleSolver(r_input)
        run.shapes = [_sample_shape(o, depsgraph, run.tracks[start][i], run.solver.smallest / 2)
                      for i, o in enumerate(objects)]
        run.states, run.frame = {start: (run.solver.h, run.solver.phi)}, start
        run.grids = None
    if run.frame != frame:
        _advance(scene, objects, run, frame, dt, wind[1], box)
        run.grids = None
    if run.grids is None:
        run.grids = run.solver.height(), run.solver.vertical_speed()
    return run


def _depsgraph(scene):
    """The scene's evaluated state, with edits made by scripts taken in."""
    layer = scene.view_layers[0]
    layer.update()
    return layer.depsgraph


def _matrices(objects, depsgraph):
    return np.array([o.evaluated_get(depsgraph).matrix_world for o in objects]).reshape(-1, 4, 4)   # also without objects


def _scan(scene, objects, tracks, frames):
    """Visit frames to record the objects, then return to the current frame."""
    global busy
    frame, subframe = scene.frame_current, scene.frame_subframe
    busy = True
    try:
        for f in frames:
            scene.frame_set(f)
            tracks[f] = _matrices(objects, scene.view_layers[0].depsgraph)
        scene.frame_set(frame, subframe=subframe)
    finally:
        busy = False


def _advance(scene, objects, run, target, dt, wind_height, box):
    """Run the solver from the nearest stored state to the target frame."""
    solver = run.solver
    if run.frame is None or run.frame > target or any(run.frame < f <= target for f in run.states):
        run.frame = max(f for f in run.states if f <= target)
        solver.h, solver.phi = run.states[run.frame]
    gap = max(MIN_CHECKPOINT_GAP, (scene.frame_end - scene.frame_start) // CHECKPOINTS + 1)
    r, level = settings.root(scene).ripples, settings.root(scene).shared.water_level
    corner = np.array([r.area_x - r.area_size / 2, r.area_y - r.area_size / 2])
    everyone = [i for i, o in enumerate(objects) if o.realistic_water.makes_ripples and run.shapes[i]]

    def makers_at(frame):
        """Objects in the liquid box stir the ripples through the liquid, not a second time by themselves."""
        if not (box and box["pull"] and box["at"](frame)[1]):
            return everyone
        return [i for i in everyone if objects[i].name not in box["bodies"]]

    makers = makers_at(run.frame if run.frame is not None else target)
    if box and box["pull"]:
        x, y = (corner[a] + (np.arange(solver.input.cells[a]) + 0.5) * solver.cell[a] - box["centre"][a] for a in (0, 1))
        near = [np.flatnonzero(np.abs(v) < box["half"]) for v in (x, y)]
        window = np.ix_(*near)
        gx, gy = np.meshgrid(x[near[0]], y[near[1]], indexing="ij")
        distance = liquid.inside(gx, gy, box["half"])

    def follow_liquid(frame):
        """Pull the ripples inside the box towards the simulated water."""
        heights, share = box["at"](frame)
        if not share or not gx.size:
            return
        cells = heights.shape[0]
        u, v = ((g + box["size"] / 2) / box["size"] * cells - 0.5 for g in (gx, gy))
        # The strength setting multiplies ripples when they are shown, so it is taken out here.
        aim = liquid.sample(heights, u, v) / max(r.strength, 1e-6)
        change = np.zeros(solver.input.cells)
        change[window] = liquid.pull(solver.height()[window], aim, distance, min(box["blend"], box["half"]),
                                     box["pull"] * share, dt)
        solver.h = solver.h + solver.source(change)
    walls = [i for i, o in enumerate(objects)
             if r.reflect_objects and o.realistic_water.reflects_ripples and run.shapes[i]]

    def pose(frame):
        """Object matrices with z measured from the local water surface."""
        matrices = run.tracks[frame].copy()
        matrices[:, 2, 3] -= level
        if wind_height:
            matrices[:, 2, 3] -= wind_height(frame, matrices[:, 0, 3], matrices[:, 1, 3])
        return matrices

    def displaced(matrices):
        """Components of the water height that all ripple makers displace."""
        bodies = []
        for i in makers:
            shape = run.shapes[i]
            x, y, z = (shape.points @ matrices[i][:3].T).T
            size = abs(np.linalg.det(matrices[i])) / shape.scale * objects[i].realistic_water.strength
            bodies.append((x - corner[0], y - corner[1], z, shape.volume * size, shape.spacing))
        return solver.displaced(bodies)

    def solid(matrices):
        """Share of each cell filled by reflecting objects just below the surface, smoothed."""
        grid = np.zeros(solver.input.cells)
        for i in walls:
            shape = run.shapes[i]
            x, y, z = (shape.points @ matrices[i][:3].T).T
            band = 2 * shape.spacing
            solver.deposit(grid, x - corner[0], y - corner[1], shape.volume / band * ((z < 0) & (z >= -band)))
        return np.clip(solver.to_grid(solver.source(grid)), 0, 1)

    if run.frame == target:
        return
    omega = float(ripples.dispersion(2 * math.pi / solver.smallest, solver.input))
    before = pose(run.frame)
    shown = displaced(before)
    wall, wall_pose = None, None
    for frame in range(run.frame, target):
        after = pose(frame + 1)
        if makers_at(frame + 1) != makers:
            makers = makers_at(frame + 1)
            shown = displaced(before)  # start from where they are, without a jump
        # Small steps: an object may cross a quarter of the smallest ripple per step.
        travel = max((np.linalg.norm(after[i, :3, 3] - before[i, :3, 3]) for i in makers + walls), default=0.0)
        steps = max(1, math.ceil(travel / (solver.smallest / 4)), math.ceil(omega * dt / (0.5 if walls else 1.0)))
        steps = min(steps, MAX_SUBSTEPS)
        still = np.allclose(before[makers], after[makers], atol=1e-7)
        for n in range(1, steps + 1):
            now = before + (after - before) * n / steps
            change = None
            if not still:
                new = displaced(now)
                change, shown = new - shown, new
            solver.step(dt / steps, volume=change)
            if walls:
                poses = now[walls]
                if wall_pose is None or not np.allclose(poses, wall_pose, atol=1e-4):
                    wall, wall_pose = solid(now), poses
                solver.reflect(wall)
        solver.absorb(dt)
        if box and box["pull"]:
            follow_liquid(frame + 1)
        before = after
        if (frame + 1 - first_frame(scene)) % gap == 0:
            run.states[frame + 1] = solver.h, solver.phi
    run.frame = target


def info(scene):
    """Facts about the current run for surface_info."""
    run = _runs.get(scene.session_uid)
    if run is None or run.solver is None:
        return {}
    notes = [f"'{o.name}' has no volume, so it makes no ripples."
             for o, shape in zip(chosen(scene), run.shapes) if shape is None]
    if run.solver.smallest > settings.root(scene).ripples.smallest_ripple * 1.001:
        notes.append(f"The ripple grid is too coarse for the chosen smallest ripple; it carries {run.solver.smallest:.3g} m.")
    strength = settings.root(scene).ripples.strength
    slope = strength * float(np.hypot(*np.gradient(run.grids[0], *run.solver.cell)).max())
    if slope > 0.44:  # Stokes limit: steeper waves break
        notes.append(f"Ripples are up to {slope:.2f} steep; real ones break above about 0.44. "
                     "Lower the strength or raise the smallest ripple.")
    return {"smallest_ripple_m": run.solver.smallest, "warnings": notes, "steepest_ripple_slope": slope,
            "ripple_highest_m": float(run.grids[0].max()) * settings.root(scene).ripples.strength,
            "ripple_lowest_m": float(run.grids[0].min()) * settings.root(scene).ripples.strength}


def reset(scene=None):
    """Forget recorded motion and states, of one scene or all."""
    if scene is None:
        _runs.clear()
    else:
        _runs.pop(scene.session_uid, None)


@persistent
def _on_edit(scene, depsgraph):
    """Edited keyframes or meshes make the recorded motion out of date."""
    if busy or scene.session_uid not in _runs:
        return
    water = {o.name for o in chosen(scene)}
    for update in depsgraph.updates:
        if isinstance(update.id, bpy.types.Action) or (
                isinstance(update.id, bpy.types.Object) and update.is_updated_geometry and update.id.name in water):
            reset(scene)
            return


@persistent
def _on_load(_path):
    reset()


def register():
    bpy.utils.register_class(RealisticWater_object)
    bpy.types.Object.realistic_water = bpy.props.PointerProperty(type=RealisticWater_object)
    bpy.app.handlers.depsgraph_update_post.append(_on_edit)
    bpy.app.handlers.load_pre.append(_on_load)


def unregister():
    bpy.app.handlers.depsgraph_update_post.remove(_on_edit)
    bpy.app.handlers.load_pre.remove(_on_load)
    del bpy.types.Object.realistic_water
    bpy.utils.unregister_class(RealisticWater_object)
    reset()
