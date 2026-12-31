"""The water surface object: one mesh that adds up all water parts at a given time."""
from functools import lru_cache
import math

import bpy
from bpy.app.handlers import persistent
import numpy as np

from . import foam, liquid_box, look, ripple_objects, settings, waves

ROLE = "realistic_water_role"  # custom property that marks the plugin's own objects
STRETCH = "water_stretch"  # vertex attribute: 1 flat, 0 sharp crest, below 0 folded


def water_time(scene):
    """Shared clock of all water parts, in seconds. Includes subframes."""
    return time_at(scene, scene.frame_current_final)


def time_at(scene, frame):
    fps = scene.render.fps / scene.render.fps_base
    shared = settings.root(scene).shared
    seconds = (frame - shared.start_frame) / fps
    return shared.time_offset + seconds * shared.time_scale


def resolution(scene):
    shared = settings.root(scene).shared
    return shared.final_resolution if shared.quality == "FINAL" else shared.preview_resolution


def wave_input(scene):
    """Translate the settings into the units of waves.py."""
    shared, w = settings.root(scene).shared, settings.root(scene).waves
    return waves.WaveInput(
        spectrum=w.spectrum, wind_speed=w.wind_speed, wind_direction=w.wind_direction,
        fetch=w.fetch * 1000.0, depth=shared.depth, peak_enhancement=w.peak_enhancement,
        spreading_model=w.spreading_model, spreading_exponent=w.spreading_exponent,
        height_scale=w.height_scale, seed=w.seed,
        loop_duration=w.loop_duration if w.looping else 0.0,
        single_wavelength=w.single_wavelength, single_height=w.single_height,
        tile_size=w.tile_size, surface_size=shared.surface_size,
        cell_size=shared.surface_size / resolution(scene),
        gravity=shared.gravity, surface_tension=shared.surface_tension, density=shared.density)


@lru_cache(maxsize=4)
def wave_field(w):
    return waves.WaveField(w)


# Each layer: (scene, x, y, t) -> (height, shift_x, shift_y) on the grid, in m,
# or None when it is off. x and y are world coordinates along the two axes.
def _wind_wave_layer(scene, x, y, t, widths=None):
    part = settings.root(scene).waves
    if not part.enabled:
        return None
    return wave_field(wave_input(scene)).grid(x, y, t, part.choppiness, widths)


LAYERS = [_wind_wave_layer]


# These come on top, after the wind waves have moved the points sideways:
# (scene, x, y, depsgraph) -> height in m at world x, y (any shape), or None.
def _ripple_layer(scene, x, y, depsgraph):
    result = ripple_objects.heights(scene, x, y, wind_for_objects(scene), depsgraph, liquid_box.ripple_target(scene))
    return None if result is None else result[0]


TOP_LAYERS = [_ripple_layer]


def wind_for_objects(scene):
    """A key and a function (frame, x, y) -> wind-wave height above the still level at world x, y."""
    part = settings.root(scene).waves
    if not part.enabled:
        return None, None
    w, chop = wave_input(scene), part.choppiness
    shared = settings.root(scene).shared
    key = (w, chop, shared.time_offset)

    def height(frame, x, y):
        t, field = time_at(scene, frame), wave_field(w)
        rest_x, rest_y = x, y
        if chop:  # find the water that is now at x, y
            for _ in range(3):
                _, sx, sy = field.points(rest_x, rest_y, t, chop)
                rest_x, rest_y = x - sx, y - sy
        return field.points(rest_x, rest_y, t)[0]
    return key, height


def by_role(scene, role):
    """The scene's object with this role: surface, floor, drop_point or spout_point."""
    return next((o for o in scene.objects if o.get(ROLE) == role), None)


def find(scene):
    return by_role(scene, "surface")


def create(scene):
    """Return the scene's water surface, making it if needed."""
    obj = find(scene)
    if obj is None:
        obj = bpy.data.objects.new("Water_Surface", bpy.data.meshes.new("Water_Surface"))
        obj[ROLE] = "surface"
        settings.write(scene, {"shared.start_frame": scene.frame_start})
        collection(scene).objects.link(obj)
    if not obj.data.materials:
        obj.data.materials.append(look.material_for(scene))
    # Blender must not redraw the mesh while a render is changing it.
    scene.render.use_lock_interface = True
    refresh(scene)
    return obj


def collection(scene):
    found = next((c for c in scene.collection.children_recursive if ROLE in c), None)
    if found is None:
        found = bpy.data.collections.new("Water")
        found[ROLE] = "collection"
        scene.collection.children.link(found)
    return found


def refresh(scene, depsgraph=None):
    """Rebuild the surface for the scene's current frame. Does nothing without one."""
    obj = find(scene)
    if obj is None or obj.mode == "EDIT" or ripple_objects.busy:
        return
    shared = settings.root(scene).shared
    cells, size = resolution(scene), shared.surface_size
    obj.location.z = shared.water_level
    floor = by_role(scene, "floor")
    if floor:
        floor.location.z = shared.water_level - shared.depth

    axis = np.linspace(-size / 2, size / 2, cells + 1)
    height = np.zeros((cells + 1, cells + 1))
    px, py = np.meshgrid(axis, axis, indexing="ij")
    t = water_time(scene)
    for layer in LAYERS:
        result = layer(scene, axis + obj.location.x, axis + obj.location.y, t)
        if result is not None:
            height, px, py = height + result[0], px + result[1], py + result[2]
    wind = height
    active = settings.root(scene).waves.enabled
    field = wave_field(wave_input(scene)) if active else None
    look.update(scene, field, t)
    white, fresh = _whitecaps(scene, obj, field, t, cells, size)
    wake = np.zeros_like(white)
    for layer in TOP_LAYERS:
        result = layer(scene, px + obj.location.x, py + obj.location.y, depsgraph)
        if result is not None:
            height = height + result
            if settings.root(scene).foam.enabled:
                churned = foam.from_slope(result, size / cells, settings.root(scene).foam.wakes)
                wake = 1 - (1 - wake) * (1 - churned)

    mesh = obj.data
    gap = _hole(scene, obj, axis, px, py)
    if len(mesh.vertices) != (cells + 1) ** 2 or tuple(mesh.get("water_hole", NO_HOLE)) != gap:
        _build_grid(mesh, cells, gap)
    mesh.vertices.foreach_set("co", np.stack([px, py, height], axis=-1).astype(np.float32).ravel())
    stretch = waves.smallest_stretch(px, py, size / cells)
    crest = np.clip(1 - stretch, 0, 1) if active else np.zeros_like(stretch)
    rest = np.meshgrid(axis + obj.location.x, axis + obj.location.y, indexing="ij")
    write_points(mesh, STRETCH, stretch)
    write_points(mesh, look.FOAM, white)
    write_points(mesh, look.FRESH, fresh)
    write_points(mesh, look.WAKE, wake)
    write_points(mesh, look.CREST, crest)
    write_points(mesh, look.REST, np.stack([*rest, np.zeros_like(stretch)], axis=-1))
    box, gap = liquid_box.hole(scene), np.full_like(stretch, -1.0)
    if box:
        edge = box[2] - liquid_box.OVERLAP
        # The liquid's hidden rim lies at the height of this sheet, up to the wall of the box.
        near = np.maximum(np.abs(px + obj.location.x - box[0]), np.abs(py + obj.location.y - box[1]))
        gap[near < liquid_box.current(scene).info["size"] / 2 + 2 * size / cells] = 0.0
        liquid_box.write_box(mesh, np.abs(px + obj.location.x - box[0]).ravel() - edge,
                             np.abs(py + obj.location.y - box[1]).ravel() - edge, 1.0)
        for material in mesh.materials:
            liquid_box.add_seam(material)
    elif liquid_box.BOX in mesh.attributes:
        mesh.attributes.remove(mesh.attributes[liquid_box.BOX])
    write_points(mesh, look.GAP, gap)
    mesh.update()
    liquid_box.show(scene, obj, axis, px, py, wind, height,
                    np.stack([*(1 - (1 - a) * (1 - wake) for a in (white, fresh)), crest, *rest]))
    _show_distance(scene, obj, axis, t, np.stack([white, fresh, crest]))


DISTANT_CELL = 4       # cells of the surface per cell of the distant sheet where they meet
DISTANT_GROWTH = 1.05  # each further cell is this much wider
FOAM_FADES = 12.0      # m, cell width at which 37 % of the foam pattern is left


def _show_distance(scene, water, axis, t, skin):
    """A coarser frame of the same waves around the surface, out to the horizon.

    It uses the same wave formula, so the two sheets meet without a step. Ripples end inside the surface.
    Foam and crest light are those of the surface, mirrored outwards (simplification, made here).
    """
    obj, size = by_role(scene, "distance"), settings.root(scene).shared.distant_size
    if size <= axis[-1] * 2:
        if obj:
            obj.hide_render = obj.hide_viewport = True
        return
    if obj is None:
        obj = bpy.data.objects.new("Water_Distance", bpy.data.meshes.new("Water_Distance"))
        obj[ROLE] = "distance"
        collection(scene).objects.link(obj)
    if not obj.data.materials and water.data.materials:
        obj.data.materials.append(water.data.materials[0])
    obj.hide_render = obj.hide_viewport = False
    obj.location = water.location
    middle = np.unique(np.append(axis[::DISTANT_CELL], axis[-1]))
    outer, step = [axis[-1]], DISTANT_CELL * (axis[1] - axis[0])
    while outer[-1] < size / 2:
        step *= DISTANT_GROWTH
        outer.append(min(outer[-1] + step, size / 2))
    outer = np.array(outer[1:])
    line = np.concatenate([-outer[::-1], middle, outer])
    px, py = np.meshgrid(line, line, indexing="ij")
    # Where the two sheets meet the waves are exact; further out each point averages over its cell.
    cell = np.gradient(line)
    wide = np.where(np.abs(line) > axis[-1], np.sqrt(np.maximum(cell ** 2 - (DISTANT_CELL * (axis[1] - axis[0])) ** 2, 0)), 0)
    height = np.zeros_like(px)
    for layer in LAYERS:
        result = layer(scene, line + obj.location.x, line + obj.location.y, t, (wide, wide))
        if result is not None:
            height, px, py = height + result[0], px + result[1], py + result[2]
    mesh, n = obj.data, len(line)
    gap = (len(outer), n - len(outer) - 1) * 2
    if len(mesh.vertices) != n * n or tuple(mesh.get("water_hole", NO_HOLE)) != gap:
        _build_grid(mesh, n - 1, gap)
    mesh.vertices.foreach_set("co", np.stack([px, py, height], axis=-1).astype(np.float32).ravel())
    width = axis[-1] - axis[0]
    mirrored = np.abs((line - axis[0] + width) % (2 * width) - width)   # distance from the low edge, folded back
    u = mirrored / (axis[1] - axis[0])
    white, fresh, crest = liquid_box.liquid.sample(skin, *np.meshgrid(u, u, indexing="ij"))
    # Cells wider than a foam patch cannot show it; there the foam goes over into its mean.
    keep = np.exp(-np.maximum(*np.meshgrid(wide, wide, indexing="ij")) / FOAM_FADES)
    white, fresh = (mean + (part - mean) * keep for part, mean in ((white, skin[0].mean()), (fresh, skin[1].mean())))
    rest = np.meshgrid(line + obj.location.x, line + obj.location.y, indexing="ij")
    write_points(mesh, look.FOAM, white)
    write_points(mesh, look.FRESH, fresh)
    write_points(mesh, look.CREST, crest)
    write_points(mesh, look.REST, np.stack([*rest, np.zeros_like(height)], axis=-1))
    write_points(mesh, look.GAP, np.full_like(height, -1.0))
    mesh.update()


def write_points(mesh, name, values):
    """Store one number, or one vector, for each point of a mesh."""
    vector = values.ndim > 1 and values.shape[-1] == 3
    attribute = mesh.attributes.get(name) or mesh.attributes.new(name, "FLOAT_VECTOR" if vector else "FLOAT", "POINT")
    attribute.data.foreach_set("vector" if vector else "value", np.asarray(values, np.float32).ravel())


# Mesh cells per cell of the grid on which breaking is followed, and looks at the past per second. A crest runs at
# 10 to 20 m/s; it must not jump over water between two looks, or the foam shows the teeth of a comb.
FOAM_GRID = {"PREVIEW": (1, 24.0), "FINAL": (2, 48.0)}
BREAKUP = 1.6          # ARTISTIC: stretches into which a crest breaks, in pattern sizes


def _whitecaps(scene, obj, field, t, cells, size):
    """Amounts of whitecap foam and of its fresh part at every mesh point."""
    part, w = settings.root(scene).foam, settings.root(scene).waves
    target = foam.coverage(w.wind_speed) * part.coverage
    if not part.enabled or field is None or w.spectrum == "SINGLE" or target <= 0:
        return np.zeros((2, cells + 1, cells + 1))
    coarser, clock = FOAM_GRID[settings.root(scene).shared.quality]
    return foam.whitecaps(field, obj.location.x - size / 2, obj.location.y - size / 2, size, cells // coarser + 1, cells, t,
                          target, part.fade_time, clock, BREAKUP * part.pattern_size)


NO_HOLE = (0, 0, 0, 0)


def _hole(scene, obj, axis, px, py):
    """Grid cells well inside the liquid box: (first, end) along x and y. They get no faces.

    The exact edge is cut by the material (liquid_box.add_seam). A margin allows for the
    sideways motion of the points, so the hole always stays inside the edge.
    """
    box = liquid_box.hole(scene)
    if box is None:
        return NO_HOLE
    cell = axis[1] - axis[0]
    drift = max(np.abs(px - axis[:, None]).max(), np.abs(py - axis[None, :]).max())
    reach = box[2] - cell * (2 + math.ceil(1.25 * drift / cell))  # shading at the edge needs whole neighbours
    if reach <= 0:
        return NO_HOLE
    ends = []
    for centre in (box[0] - obj.location.x, box[1] - obj.location.y):
        first, end = (int(np.searchsorted(axis, centre + s * reach)) for s in (-1, 1))
        ends += [first, max(first, end - 1)]
    return tuple(ends)


def _build_grid(mesh, cells, hole=NO_HOLE):
    n = cells + 1
    keep = np.ones((cells, cells), bool)
    keep[hole[0]:hole[1], hole[2]:hole[3]] = False
    mesh["water_hole"] = hole
    corner = (np.arange(cells)[:, None] * n + np.arange(cells))[keep]
    quads = np.stack([corner, corner + n, corner + n + 1, corner + 1], axis=1).astype(np.int32)
    mesh.clear_geometry()
    mesh.vertices.add(n * n)
    mesh.loops.add(quads.size)
    mesh.polygons.add(len(quads))
    mesh.loops.foreach_set("vertex_index", quads.ravel())
    mesh.polygons.foreach_set("loop_start", np.arange(0, quads.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.shade_smooth()


@persistent
def _on_frame(scene, depsgraph=None):
    refresh(scene, depsgraph)


@persistent
def _on_load(_path):
    for scene in bpy.data.scenes:
        refresh(scene)


def register():
    # "post", so that keyframed settings already have this frame's value.
    bpy.app.handlers.frame_change_post.append(_on_frame)
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    bpy.app.handlers.frame_change_post.remove(_on_frame)
    bpy.app.handlers.load_post.remove(_on_load)
    wave_field.cache_clear()
