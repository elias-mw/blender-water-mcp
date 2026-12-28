"""Drives Blender's built-in liquid solver (Mantaflow) from physical inputs.

The solver runs in a temporary scene of its own, which is deleted afterwards. The
person's scene never gets a fluid domain. Each frame comes back as NumPy arrays.

Measured in this project: the solver works in metres, seconds and m/s when the
scene uses its default units, and it takes gravity from the domain in m/s2.
"""
from dataclasses import dataclass
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
import numpy as np

from . import liquid

LIFE_PER_SECOND = 2.5   # the solver counts particle life in units of 0.4 s (0.1 x 25 frames per second)
STEPS = (2, 8)          # fewest and most solver steps per frame


@dataclass
class Box:
    """One liquid simulation. Lengths in m, z = 0 is the still water level."""
    folder: str
    size: float
    depth: float
    height: float
    cells: int                    # along the longest side
    frames: int
    fps: float
    gravity: float = 9.81
    time_scale: float = 1.0
    viscosity: float = 1.002e-6   # m2/s
    flip_ratio: float = 0.97      # [F16] eq. 1 uses 0.95, Blender 0.97
    method: str = "FLIP"
    spray: float = 0.0            # 0 = no spray, foam and bubbles
    foam_lifetime: float = 4.3    # s
    pool: bool = True
    spout: tuple = None           # (place, direction, opening, speed, first frame, last frame)
    bodies: tuple = ()            # ((vertices, faces, one 4x4 matrix per frame), ...)
    drops: tuple = ()             # ((place, radius, velocity), ...): balls of water, for the tests

    @property
    def cell(self):
        return max(self.size, self.depth + self.height) / self.cells


def _mesh(scene, name, vertices, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(map(float, v)) for v in vertices], [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def _block(scene, name, low, high):
    corners = [(x, y, z) for z in (low[2], high[2]) for x, y in
               ((low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1]))]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
    return _mesh(scene, name, corners, faces)


def _fluid(obj, kind):
    modifier = obj.modifiers.new("Fluid", "FLUID")
    modifier.fluid_type = kind
    return {"DOMAIN": "domain_settings", "FLOW": "flow_settings", "EFFECTOR": "effector_settings"}[kind], modifier


def _settings(obj, kind):
    name, modifier = _fluid(obj, kind)
    return getattr(modifier, name)


def _liquid_source(obj, behaviour, velocity=None):
    flow = _settings(obj, "FLOW")
    flow.flow_type, flow.flow_behavior = "LIQUID", behaviour
    flow.surface_distance = 0.0  # cells around the mesh
    if velocity is not None:
        flow.use_initial_velocity = True
        flow.velocity_factor = 0.0
        flow.velocity_coord = tuple(map(float, velocity))
    return flow


def _build(scene, box):
    half, cell = box.size / 2, box.cell
    domain = _block(scene, "domain", (-half, -half, -box.depth), (half, half, box.height))
    d = _settings(domain, "DOMAIN")
    d.domain_type = "LIQUID"
    d.resolution_max = box.cells
    d.cache_directory = box.folder
    d.cache_type = "REPLAY"
    d.cache_frame_start, d.cache_frame_end = 1, box.frames
    d.time_scale = box.time_scale
    d.use_adaptive_timesteps = True
    d.timesteps_min, d.timesteps_max = STEPS
    d.cfl_condition = 2.0                                      # the manual: lower is more accurate for fast flow
    d.simulation_method = box.method                           # FLIP: [F16]; APIC: Jiang et al. 2015
    d.flip_ratio = box.flip_ratio                              # [F16] eq. 1
    d.particle_band_width = 3.0                                # [F16]: 3 cells
    d.particle_radius = 0.7                                    # Blender's 1.0 gains far more water in splashes (measured)
    # Walls on all sides but the top. Waves in the box therefore bounce off its walls.
    for side in ("front", "back", "left", "right", "bottom"):
        setattr(d, f"use_collision_border_{side}", True)
    d.use_collision_border_top = False
    d.use_mesh = True
    d.mesh_scale = 2 if box.cells <= 96 else 1
    d.mesh_particle_radius = 1.0                               # Blender's 2.0 draws streams about a cell too wide (measured)
    # d.surface_tension is left alone: it has no effect in Blender 5.3.1 (tests/probe_tension.py).
    # liquid.round_off does that job when the liquid is shown.
    if box.viscosity > 0:
        d.use_diffusion = True
        exponent = math.ceil(-math.log10(box.viscosity))       # viscosity = base x 10^-exponent, base 1 to 10
        d.viscosity_exponent = max(exponent, 0)
        d.viscosity_base = box.viscosity * 10 ** max(exponent, 0)
    if box.spray > 0:                                          # [I12], with the thresholds of the paper
        d.sndparticle_potential_min_energy, d.sndparticle_potential_max_energy = 5.0, 50.0  # Blender: 1 and 5
        d.sndparticle_potential_min_wavecrest, d.sndparticle_potential_max_wavecrest = 2.0, 8.0
        d.sndparticle_potential_min_trappedair, d.sndparticle_potential_max_trappedair = 5.0, 20.0
        d.use_spray_particles = d.use_foam_particles = d.use_bubble_particles = True
        d.sndparticle_sampling_wavecrest = round(100 * box.spray)
        d.sndparticle_sampling_trappedair = round(20 * box.spray)
        d.sndparticle_life_min = 0.5 * box.foam_lifetime * LIFE_PER_SECOND
        d.sndparticle_life_max = 1.5 * box.foam_lifetime * LIFE_PER_SECOND

    if box.pool:
        out = half + 2 * cell
        _liquid_source(_block(scene, "pool", (-out, -out, -box.depth - 2 * cell), (out, out, 0)), "GEOMETRY")
    for place, radius, velocity in box.drops:
        _liquid_source(_ball(scene, place, radius), "GEOMETRY", velocity)
    if box.spout:
        place, towards, opening, speed, first, last = box.spout
        # The solver also fills cells that the nozzle only touches, so too much water would leave it.
        # The nozzle is made smaller by a share of a cell, measured with tests/probe_inflow.py.
        # Under 4 cells across, the stream can only jump between whole cells: 0.2 is the better choice.
        radius = max(opening / 2 - (0.4 if opening >= 3.99 * cell else 0.2) * cell, 0.5 * cell)
        nozzle = _cylinder(scene, place, towards, radius, 3 * cell)
        flow = _liquid_source(nozzle, "INFLOW", np.asarray(towards) * speed)
        path = 'modifiers["Fluid"].flow_settings.use_inflow'
        for frame, on in ((1, first <= 1), (max(first, 1), True), (last, False)):
            flow.use_inflow = on
            nozzle.keyframe_insert(path, frame=frame)
    for vertices, faces, matrices in box.bodies:
        body = _mesh(scene, "body", vertices, faces)
        body.rotation_mode = "QUATERNION"
        for frame, matrix in enumerate(matrices, start=1):
            body.matrix_basis = Matrix(matrix)
            for channel in ("location", "rotation_quaternion", "scale"):
                body.keyframe_insert(channel, frame=frame)
        effector = _settings(body, "EFFECTOR")
        effector.effector_type = "COLLISION"
        effector.subframes = 3
    return domain, d


def _ball(scene, place, radius, rings=16):
    points, faces, n = [], [], 2 * rings
    for i in range(1, rings):
        for j in range(n):
            a, b = math.pi * i / rings, 2 * math.pi * j / n
            points.append((math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a)))
    top, low = len(points), len(points) + 1
    points += [(0, 0, 1), (0, 0, -1)]
    for i in range(rings - 2):
        for j in range(n):
            k = (j + 1) % n
            faces.append((i * n + j, (i + 1) * n + j, (i + 1) * n + k, i * n + k))
    last = (rings - 2) * n
    faces += [(top, j, (j + 1) % n) for j in range(n)] + [(low, last + (j + 1) % n, last + j) for j in range(n)]
    return _mesh(scene, "drop", np.array(points) * radius + np.array(place), faces)


def _cylinder(scene, place, towards, radius, length, n=32):
    """Closed cylinder whose outlet is at place."""
    turn = Vector((0, 0, 1)).rotation_difference(Vector(tuple(map(float, towards)))).to_matrix()
    points = [turn @ Vector((radius * math.cos(2 * math.pi * i / n), radius * math.sin(2 * math.pi * i / n), z))
              + Vector(tuple(map(float, place))) for z in (-length, 0) for i in range(n)]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
    return _mesh(scene, "nozzle", points, faces)


def run(box):
    """Simulate, giving (frame, points, triangles, particles, kinds, bytes on disk) for each frame.

    Solver files older than two frames are deleted on the way, because every frame needs only
    the one before it. The folder must belong to the plugin.
    """
    scene = bpy.data.scenes.new("Water liquid solver (temporary)")
    known = {kind: set(getattr(bpy.data, kind)) for kind in ("objects", "meshes", "actions", "particles")}
    try:
        base = max(1, round(box.fps))
        scene.render.fps, scene.render.fps_base = base, base / box.fps
        scene.frame_start, scene.frame_end = 1, box.frames
        scene.gravity = (0, 0, -box.gravity)
        domain, settings = _build(scene, box)
        folder, written = Path(box.folder), []
        for frame in range(1, box.frames + 1):
            scene.frame_set(frame)
            found = domain.evaluated_get(scene.view_layers[0].depsgraph)
            points, triangles = _read_mesh(found)
            spots, kinds = _read_particles(found)
            now = [p for p in folder.rglob("*") if p.is_file()]
            size = sum(p.stat().st_size for p in now)
            old = set(now)
            if len(written) >= 2:
                for path in written.pop(0):
                    if path.name != "config" and path.exists() and _numbered(path):
                        path.unlink()
                        old.discard(path)
            written.append([p for p in old if not any(p in group for group in written)])
            yield frame, points, triangles, spots, kinds, size
    finally:
        bpy.data.scenes.remove(scene)
        for kind, before in known.items():
            data = getattr(bpy.data, kind)
            for item in set(data) - before:
                data.remove(item)


def _numbered(path):
    return path.stem[-4:].isdigit()


def _read_mesh(found):
    mesh = found.to_mesh()
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    mesh.calc_loop_triangles()
    triangles = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    found.to_mesh_clear()
    return points.reshape(-1, 3), triangles.reshape(-1, 3)


def _read_particles(found):
    spots, kinds = [], []
    for system in found.particle_systems:
        if system.name in liquid.KINDS and len(system.particles):
            place = np.empty(len(system.particles) * 3, np.float32)
            system.particles.foreach_get("location", place)
            spots.append(place.reshape(-1, 3))
            kinds.append(np.full(len(system.particles), liquid.KINDS.index(system.name), np.uint8))
    if not spots:
        return np.zeros((0, 3), np.float32), np.zeros(0, np.uint8)
    return np.concatenate(spots), np.concatenate(kinds)
