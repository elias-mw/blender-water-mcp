"""The callable interface. The panel uses it, and an MCP server can use it unchanged.

    from bl_ext.user_default.realistic_water import api
    api.create_test_scene()
    api.set_settings({"waves.wind_speed": 12, "shared.depth": 20})

Every function takes and returns plain JSON types, uses SI units (fetch in km,
angles in degrees) and works on the given scene, or the current one. Wrong
names or values raise settings.SettingsError and change nothing.
"""
import bpy
import numpy as np

from . import liquid_box, ripple_objects, settings, surface, test_scene, waves
from .liquid_box import LiquidError  # noqa: F401  (part of the interface)
from .settings import SettingsError  # noqa: F401  (part of the interface)


def _scene(scene):
    if isinstance(scene, str):
        if scene not in bpy.data.scenes:
            raise SettingsError(f"There is no scene named '{scene}'.")
        return bpy.data.scenes[scene]
    return scene or bpy.context.scene


def describe_parameters(part=None):
    """All parameters with unit, range, default, choices and source."""
    if part is not None and part not in settings.PARTS:
        raise SettingsError(f"Unknown part '{part}'. Use one of {list(settings.PARTS)}.")
    return [{"key": p.key, "label": p.label, "type": p.kind, "unit": p.unit, "default": p.default,
             "min": p.low, "max": p.high, "choices": [c[0] for c in p.choices],
             "source": p.source, "artistic": p.source == "artistic", "group": settings.GROUPS[settings.GROUP_OF[p.key]][0],
             "description": p.help}
            for p in settings.PARAMETERS if part in (None, p.part)]


def get_settings(scene=None):
    """Current value of every parameter, as {"part.name": value}."""
    scene = _scene(scene)
    return {key: settings.read(scene, key) for key in settings.BY_KEY}


def set_settings(values, scene=None):
    """Change parameters. All are checked before any is written."""
    scene = _scene(scene)
    changed = settings.write(scene, values)
    surface.refresh(scene)
    return changed


def reset_settings(scene=None):
    """Put every parameter back to its default."""
    return set_settings({p.key: p.default for p in settings.PARAMETERS}, scene)


def list_presets():
    """Presets with their label, the values they set, and whether simulate_liquid() is needed afterwards."""
    return {name: {"label": label, "values": dict(values), "needs_simulation": values["liquid.enabled"]}
            for name, (label, values) in settings.PRESETS.items()}


def apply_preset(name, scene=None):
    """Apply a preset by its identifier. In the plugin's test scene it also sets objects, sky, camera and extent.

    Presets with liquid show it after simulate_liquid(); see list_presets().
    """
    scene = _scene(scene)
    if name not in settings.PRESETS:
        raise SettingsError(f"Unknown preset '{name}'. Use one of {list(settings.PRESETS)}.")
    values = {**settings.PRESETS[name][1], **test_scene.arrange(scene, name)}
    return set_settings(values, scene)


def create_surface(scene=None):
    """Add the water surface to the scene, or refresh the one it has."""
    scene = _scene(scene)
    surface.create(scene)
    return surface_info(scene)


def remove_surface(scene=None):
    """Delete the water surface. Returns whether there was one."""
    scene = _scene(scene)
    obj, distance = surface.find(scene), surface.by_role(scene, "distance")
    if obj is None:
        return False
    for old in filter(None, (obj, distance)):
        bpy.data.meshes.remove(old.data)
    return True


def set_water_object(name, makes_ripples=True, reflects_ripples=False, strength=1.0, scene=None):
    """Choose a mesh object that makes ripples, reflects them, or both. Both off: no longer a water object."""
    scene = _scene(scene)
    obj = scene.objects.get(name)
    if obj is None or obj.type != "MESH":
        raise SettingsError(f"There is no mesh object named '{name}' in scene '{scene.name}'.")
    if surface.ROLE in obj and obj[surface.ROLE] in ("surface", "distance", "floor", "liquid"):
        raise SettingsError(f"'{name}' is the water surface or the floor and cannot be a water object.")
    if not isinstance(makes_ripples, bool) or not isinstance(reflects_ripples, bool):
        raise SettingsError("makes_ripples and reflects_ripples must be true or false.")
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not 0 <= strength <= 5:
        raise SettingsError(f"strength must be a number between 0 and 5, not {strength!r}.")
    group = obj.realistic_water
    group.makes_ripples, group.reflects_ripples, group.strength = makes_ripples, reflects_ripples, strength
    surface.refresh(scene)
    return list_water_objects(scene)


def list_water_objects(scene=None):
    """The objects that make or reflect ripples."""
    return [{"name": o.name, "makes_ripples": o.realistic_water.makes_ripples,
             "reflects_ripples": o.realistic_water.reflects_ripples, "strength": o.realistic_water.strength}
            for o in ripple_objects.chosen(_scene(scene))]


def recalculate_ripples(scene=None):
    """Forget the recorded object motion and calculate again up to the current frame."""
    scene = _scene(scene)
    ripple_objects.reset(scene)
    surface.refresh(scene)
    return surface_info(scene)


def place_spout(location, scene=None):
    """Put the pouring point at [x, y, z] in world metres, making it if needed. Direction and flow are settings."""
    scene = _scene(scene)
    place = np.asarray(location, dtype=float)
    if place.shape != (3,) or not np.isfinite(place).all():
        raise SettingsError(f"location must be three numbers [x, y, z] in metres, not {location!r}.")
    spout = surface.by_role(scene, "spout_point")
    if spout is None:
        spout = bpy.data.objects.new("Water_SpoutPoint", None)
        spout[surface.ROLE] = "spout_point"
        surface.collection(scene).objects.link(spout)
    spout.location = place
    surface.refresh(scene)
    return {"name": spout.name, "location": [float(v) for v in place]}


def set_splash_object(name, splashes=True, scene=None):
    """Choose a mesh object that throws up liquid inside the liquid box. Its own motion comes from keyframes."""
    scene = _scene(scene)
    obj = scene.objects.get(name)
    if obj is None or obj.type != "MESH" or obj.get(surface.ROLE) in ("surface", "distance", "floor", "liquid"):
        raise SettingsError(f"There is no mesh object named '{name}' in scene '{scene.name}' that can splash.")
    if not isinstance(splashes, bool):
        raise SettingsError("splashes must be true or false.")
    obj.realistic_water.splashes = splashes
    surface.refresh(scene)
    return [o.name for o in liquid_box.splashers(scene)]


def simulate_liquid(scene=None):
    """Simulate pouring and splashing for the present settings and quality. Blocks until done.

    Uses Blender's built-in liquid solver. Raises LiquidError when it cannot run.
    """
    scene = _scene(scene)
    if not settings.read(scene, "liquid.enabled"):
        settings.write(scene, {"liquid.enabled": True})
    liquid_box.simulate(scene)
    return liquid_info(scene)


def liquid_info(scene=None):
    """Is the liquid simulated for these settings, and what did it cost? Also the cache and warnings."""
    scene = _scene(scene)
    sim = liquid_box.current(scene)
    info = {"simulated": sim is not None, "cache": liquid_box.cache_info(), "warnings": liquid_box.warnings(scene)}
    if sim:
        info.update({k: v for k, v in sim.info.items() if k not in ("made_by", "settings")})
        info["last_frame"] = sim.info["start_frame"] + sim.info["frames"] - 1
    return info


def clear_liquid_cache(scene=None):
    """Delete all liquid simulations this plugin stored beside the file. Returns the megabytes freed."""
    freed = liquid_box.clear_cache()
    surface.refresh(_scene(scene))
    return freed


def create_test_scene():
    """Make a new scene: still water, sloping floor, post, block, a dropped ball, a moving boat and a spout."""
    scene = test_scene.create()
    return {"scene": scene.name, "objects": sorted(o.name for o in scene.objects)}


def set_frame(frame, scene=None):
    """Go to a frame and return the water time in seconds."""
    scene = _scene(scene)
    scene.frame_set(int(frame))
    return surface.water_time(scene)


def sample_surface(points, scene=None):
    """Water height, sideways shift and vertical speed at still-water points, ripples included.

    points: [[x, y], ...] in world metres. The water that rests at x, y is now at
    x + shift_x, y + shift_y, z. Used to place objects and to feed the liquid box.
    """
    scene = _scene(scene)
    part = settings.root(scene).waves
    level = settings.root(scene).shared.water_level
    p = np.asarray(points, dtype=float).reshape(-1, 2)
    zero = np.zeros(len(p))
    height, sx, sy, speed = zero, zero, zero, zero
    if part.enabled:
        field = surface.wave_field(surface.wave_input(scene))
        t = surface.water_time(scene)
        height, sx, sy = (zero + v for v in field.points(p[:, 0], p[:, 1], t, part.choppiness))
        speed = zero + field.vertical_speed(p[:, 0], p[:, 1], t)
    ripple = ripple_objects.heights(scene, p[:, 0] + sx, p[:, 1] + sy, surface.wind_for_objects(scene),
                                    box=liquid_box.ripple_target(scene))
    if ripple:
        height, speed = height + ripple[0], speed + ripple[1]
    return [{"x": float(a), "y": float(b), "z": level + float(h), "shift_x": float(u), "shift_y": float(v),
             "vertical_speed": float(s)} for (a, b), h, u, v, s in zip(p, height, sx, sy, speed)]


def surface_info(scene=None):
    """Sea-state numbers: expected from the papers, and measured on the mesh now."""
    scene = _scene(scene)
    w = surface.wave_input(scene)
    active = settings.root(scene).waves.enabled
    info = {
        "scene": scene.name, "time_s": surface.water_time(scene), "has_surface": surface.find(scene) is not None,
        "expected_height_m": waves.expected_height(w) if active else 0.0,
        "warnings": waves.validity_warnings(w) if active else [],
    }
    if active and w.spectrum != "SINGLE" and w.wind_speed > 0:
        peak = waves.peak_frequency(w)
        info["peak_period_s"] = 2 * np.pi / peak
        info["peak_wavelength_m"] = 2 * np.pi / waves.wave_number(peak, w)
        if w.spectrum == "JONSWAP":
            info["growth_law_height_m"] = waves.growth_law_height(w)
    if info["has_surface"]:
        co, stretch = mesh_arrays(scene)
        field = surface.wave_field(w) if active else None
        info.update({
            "vertices": len(co), "lowest_m": float(co[:, 2].min()), "highest_m": float(co[:, 2].max()),
            "patch_height_m": float(4 * co[:, 2].std()),  # this patch, this moment
            "folded_percent": float(100 * (stretch < 0).mean()),
            "wave_tile_m": field.tile_size if field else 0.0,
            "shortest_wave_m": field.shortest_wave if field else 0.0,
        })
        info["water_objects"] = [o["name"] for o in list_water_objects(scene)]
        if info["water_objects"] and settings.root(scene).ripples.enabled:
            found = ripple_objects.info(scene)
            info["warnings"] = info["warnings"] + found.pop("warnings", [])
            info.update(found)
        info["warnings"] = info["warnings"] + liquid_box.warnings(scene)
        if info["folded_percent"] > 0.5:
            info["warnings"].append("The surface folds over itself in places; lower the choppiness.")
    return info


def mesh_arrays(scene=None):
    """Vertex positions (n, 3) and stretch (n,) as NumPy arrays. For tests, not JSON."""
    mesh = surface.find(_scene(scene)).data
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    stretch = np.empty(len(mesh.vertices), dtype=np.float32)
    mesh.attributes[surface.STRETCH].data.foreach_get("value", stretch)
    return co.reshape(-1, 3).astype(float), stretch
