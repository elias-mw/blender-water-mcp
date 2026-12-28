"""Water actions inside Blender. They only call the plugin's callable interface (api.py).

One exception: api.simulate_liquid has no progress report, so simulate() calls the function behind it.
"""
import bpy
from bl_ext.user_default.realistic_water import api, liquid_box

USER_ERRORS = (api.SettingsError, api.LiquidError)


def _simulation():
    info = api.liquid_info()
    info.pop("cache")
    return info


def notes(scene):
    """Warnings worth reading beside a picture. Empty for a scene without this water."""
    info = api.surface_info(scene)
    return info["warnings"] if info["has_surface"] else []


def parameters(ctx):
    return {"items": api.describe_parameters()}


def presets(ctx):
    return {"items": api.list_presets()}


def create(ctx, new):
    if new:
        made = api.create_test_scene()["scene"]
        for scene in list(bpy.data.scenes):
            if scene.name != made:
                bpy.data.scenes.remove(scene)
        bpy.data.orphans_purge(do_recursive=True)
    # From here on the open file is the project's working file, so nothing is stored beside a given source file.
    bpy.ops.wm.save_as_mainfile(filepath=ctx.save_to, compress=True, check_existing=False)
    info = api.create_surface()
    return {"water": info, "objects": sorted(o.name for o in bpy.context.scene.objects)}


def state(ctx):
    spout = [o for o in bpy.context.scene.objects if o.get("realistic_water_role") == "spout_point"]
    return {"settings": api.get_settings(), "water": api.surface_info(), "water_objects": api.list_water_objects(),
            "splashing_objects": [o.name for o in liquid_box.splashers(bpy.context.scene)],
            "pouring_point": [round(v, 4) for v in spout[0].matrix_world.translation] if spout else None,
            "liquid": _simulation()}


def set_values(ctx, values):
    try:
        changed = api.set_settings(values)
    except api.SettingsError as error:      # name the tool that a client can call
        raise api.SettingsError(str(error).replace("describe_parameters()", "water_list_parameters")) from None
    return {"changed": changed, "warnings": api.surface_info()["warnings"]}


def preset(ctx, name):
    api.apply_preset(name)
    needs = api.list_presets()[name]["needs_simulation"]
    return {"preset": name, "needs_simulation": needs and not api.liquid_info()["simulated"],
            "warnings": api.surface_info()["warnings"]}


def set_object(ctx, name, makes_ripples, reflects_ripples, splashes, strength, motion):
    api.set_water_object(name, makes_ripples, reflects_ripples, strength)   # also refuses unsuitable objects
    splashing, hints = api.set_splash_object(name, splashes), []
    obj = bpy.context.scene.objects[name]
    if motion:
        obj.animation_data_clear()
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
        for key in sorted(motion, key=lambda k: k["frame"]):
            obj.location = key["location"]
            obj.keyframe_insert("location", frame=key["frame"])
        bpy.context.scene.frame_set(bpy.context.scene.frame_current)
        api.recalculate_ripples()
        if splashes:                       # the plugin does not notice new motion, so an old simulation would be shown
            api.clear_liquid_cache()
    if (makes_ripples or splashes) and obj.animation_data is None and obj.parent is None and not obj.constraints:
        hints.append(f"'{name}' does not move, so it makes no ripples or splash. Give it a motion.")
    if splashes:
        hints.append("The splash appears after water_start_simulation, and only inside the liquid box.")
    return {"water_objects": api.list_water_objects(), "splashing_objects": splashing, "hints": hints}


def pouring(ctx, location, enabled, centre_box, values):
    api.set_settings({"liquid.enabled": True, "liquid.pour": enabled, **{f"liquid.{k}": v for k, v in values.items()}})
    if location is not None:
        api.place_spout(location)
        if centre_box:
            api.set_settings({"liquid.area_x": location[0], "liquid.area_y": location[1]})
    elif centre_box:
        raise api.SettingsError("centre_box needs a location.")
    now = api.get_settings()
    return {"pouring": {k: now[f"liquid.{k}"] for k in ("pour", "flow_rate", "opening_size", "pour_tilt", "pour_heading",
                                                        "pour_start", "pour_stop", "area_x", "area_y", "area_size")},
            "location": location, "liquid": _simulation()}


def simulate(ctx, quality):
    api.set_settings({"liquid.enabled": True, **({"shared.quality": quality} if quality else {})})
    liquid_box.simulate(bpy.context.scene, report=ctx.progress)
    return _simulation()


ACTIONS = {"parameters": parameters, "presets": presets, "create": create, "state": state, "set": set_values,
           "preset": preset, "object": set_object, "pouring": pouring, "simulate": simulate}
