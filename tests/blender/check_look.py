"""Checks on the water look, measured in rendered pictures of the INSTALLED extension.

    python tests/blender/run.py look [HIP|CPU] [optics foam seam parameters presets]

Results: results/look_checks.json
"""
import json
import math
from pathlib import Path
import sys

import bpy
import numpy as np

from bl_ext.user_default.realistic_water import api, foam, liquid_box, look, optics, settings, surface

FILE = Path(__file__).resolve().parents[2] / "results" / "look_checks.json"
arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DEVICE = arguments.pop(0) if arguments and arguments[0] in ("CPU", "HIP") else "CPU"
FILE.parent.mkdir(exist_ok=True)
rows = json.loads(FILE.read_text()) if FILE.exists() else []


def record(name, test, passed, measured, expected="", tolerance=""):
    row = {"check": name, "test": test, "result": "PASS" if passed else "FAIL", "measured": measured,
           "expected": expected, "tolerance": tolerance}
    rows[:] = [r for r in rows if (r["check"], r["test"]) != (name, test)] + [row]
    print("CHECK", row["result"], name, test + ":", measured, "| expected", expected, tolerance, flush=True)


def fresh(preset="still_water", **values):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    old = list(bpy.data.scenes)
    scene = bpy.data.scenes[api.create_test_scene()["scene"]]
    for other in old:
        bpy.data.scenes.remove(other)
    bpy.context.window.scene = scene
    api.apply_preset(preset)
    api.set_settings(values)
    scene.cycles.samples, scene.cycles.use_denoising = 32, False
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 240, 136, 100
    scene.render.image_settings.file_format = "OPEN_EXR"
    if DEVICE != "CPU":
        chosen = bpy.context.preferences.addons["cycles"].preferences
        chosen.compute_device_type = DEVICE
        chosen.refresh_devices()
        for d in chosen.devices:
            d.use = d.type == DEVICE
        scene.cycles.device = "GPU"
    return scene


def picture(scene):
    """Linear light, (rows, columns, 3)."""
    path = Path(bpy.app.tempdir) / "look_check.exr"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path), check_existing=False)
    pixels = np.array(image.pixels[:], np.float64).reshape(image.size[1], image.size[0], -1)[:, :, :3]
    bpy.data.images.remove(image)
    return pixels


def emitter(obj, strength):
    material = bpy.data.materials.new("test_emitter")
    tree = look._Tree(material)
    tree.add("OutputMaterial", tree.add("Emission", (1, 1, 1), strength).outputs[0])
    obj.data.materials.clear()
    obj.data.materials.append(material)


def laboratory(sky, floor, **values):
    """Flat water, level glowing floor, uniform sky, no lamp, camera without perspective."""
    scene = fresh("still_water", **{"ripples.enabled": False, "foam.enabled": False, "look.crest_glow": 0.0, **values})
    for obj in scene.objects:
        if obj.type == "MESH" and obj.get(surface.ROLE) not in ("surface", "floor"):
            obj.hide_render = True
        if obj.type == "LIGHT":
            obj.hide_render = True
        if obj.get(surface.ROLE) == "floor":
            obj.rotation_euler = (0, 0, 0)
            emitter(obj, floor)
    world = scene.world = bpy.data.worlds.new("uniform")
    if world.node_tree is None:
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = sky
    scene.camera.data.type, scene.camera.data.ortho_scale = "ORTHO", 1.0
    return scene


def look_down(scene, angle):
    """Camera at this angle from the vertical, aimed at the middle."""
    a = math.radians(angle)
    scene.camera.rotation_euler = (a, 0, 0)
    scene.camera.location = (0, -8 * math.sin(a), 8 * math.cos(a))


def optical():
    n = optics.refractive_index(20.0, 0.0)
    record("O1", "Refractive index of pure water, 20 °C, 589 nm", abs(n - 1.3330) < 5e-4, round(n, 5), 1.3330, "±0.0005")
    scene = laboratory(1.0, 0.0, **{"look.scattering": 0.0})
    n = optics.refractive_index(settings.read(scene, "look.temperature"), settings.read(scene, "look.salinity"))
    for angle in (0, 40, 60, 75, 85):
        look_down(scene, angle)
        seen, right = float(picture(scene).mean()), optics.reflectance(math.cos(math.radians(angle)), n)
        record("O2", f"Rendered reflection at {angle}°", abs(seen / right - 1) < 0.05, round(seen, 4), round(right, 4), "±5%")
    light = {}
    for depth in (1.0, 5.0):
        scene = laboratory(0.0, 1.0, **{"look.scattering": 0.0, "shared.depth": depth, "look.dissolved": 0.1})
        look_down(scene, 0)
        light[depth] = picture(scene).mean((0, 1))
    k = optics.attenuation(*optics.coefficients(0.1, settings.read(scene, "look.turbidity"),
                                                settings.read(scene, "look.particle_slope")))
    for channel, colour in enumerate(("red", "green", "blue")):
        seen = -math.log(light[5.0][channel] / light[1.0][channel]) / 4
        record("O3", f"Rendered attenuation, {colour}", abs(seen / k[channel] - 1) < 0.05, round(seen, 4), round(k[channel], 4),
               "1/m, ±5%")
    scene = laboratory(1.0, 0.0, **{"shared.depth": 400.0, "look.turbidity": 0.05, "look.dissolved": 0.1})
    look_down(scene, 0)
    seen = picture(scene).mean((0, 1))
    deep = optics.deep_colour(*optics.coefficients(0.1, 0.05, settings.read(scene, "look.particle_slope")))
    f = optics.reflectance(1.0, n)
    for channel, colour in enumerate(("red", "green", "blue")):
        right = f + (1 - f) * deep[channel]
        record("O4", f"Rendered colour of deep water, {colour}", abs(seen[channel] / right - 1) < 0.05,
               round(float(seen[channel]), 4), round(right, 4), "±5%")


def whitecaps(winds="3,10,15,20"):
    """`foam=15` measures only that wind speed, so several can run side by side."""
    for wind in map(float, winds.split(",")):
        scene = fresh("open_ocean", **{"waves.wind_speed": wind, "foam.coverage": 1.0, "shared.quality": "FINAL"})   # 1 is the measured cover
        mesh, shares = surface.find(scene).data, []
        for frame in range(40, 40 + 24 * 400, 400):   # single moments scatter widely, so average 24
            api.set_frame(frame)
            values = np.empty(len(mesh.vertices), np.float32)
            mesh.attributes[look.FOAM].data.foreach_get("value", values)
            shares.append(float(values.mean()))
        seen, right = float(np.mean(shares)), foam.coverage(wind)
        record("O5", f"Foam cover at {wind:g} m/s wind", abs(seen - right) <= 0.3 * right, f"{100 * seen:.3f} %",
               f"{100 * right:.3f} %", "±30%")


def edge():
    """The same water drawn with and without the liquid box, before anything has moved in it."""
    scene = fresh("still_water", **{
        "liquid.enabled": True, "liquid.resolution": 48, "liquid.duration": 0.3, "liquid.pour_start": 0.2,
        "liquid.pour_stop": 0.3, "liquid.fade_out": 0.0, "liquid.area_x": 0.0, "liquid.area_y": -6.0, "liquid.pour": True})
    api.place_spout([0, -6, 1.3])
    api.set_water_object("Water_Boat", makes_ripples=False)
    api.set_water_object("Water_Ball", makes_ripples=False)
    api.set_splash_object("Water_Ball", False)
    api.simulate_liquid()
    sea = {k: v for k, v in api.list_presets()["breezy_lake"]["values"].items() if not k.startswith("liquid.")}
    for name, values in (("still water", {}), ("breezy waves", {**sea, "waves.wind_speed": 5.0})):
        api.set_settings(values)
        if not api.liquid_info()["simulated"]:
            api.simulate_liquid()
        api.set_frame(3)
        scene.camera.location, scene.camera.rotation_euler = (0, -15, 5), (math.radians(60), 0, 0)
        scene.cycles.samples = 256
        api.set_settings({"liquid.enabled": True})
        shown = not surface.by_role(scene, "liquid").hide_render
        with_box, hole = picture(scene), liquid_box.hole(scene)
        api.set_settings({"liquid.enabled": False})
        without = picture(scene)
        apart = np.abs(with_box - without).mean(2) / without.mean()
        far = float(np.percentile(apart, 99))
        record("O6", f"Picture with and without the liquid box, {name}", shown and far < 0.1,
               f"mean {100 * apart.mean():.2f} %, 99th percentile {100 * far:.1f} %", "0 %", "99th percentile below 10%")
        # Along the edge, a line would show as a brightness step between the last strip outside and the first inside.
        # Where each pixel meets the still water level tells which strip it belongs to.
        signed = (with_box - without).mean(2) / without.mean()
        ground = on_water(scene, signed.shape)
        x0, y0, half = hole
        dx, dy = ground[..., 0] - x0, ground[..., 1] - y0
        # The square is where one sheet takes over from the other, the circle is where the heights start to differ.
        for line, reach in (("the edge of the liquid box", np.maximum(np.abs(dx), np.abs(dy)) - half),
                            ("the circle where liquid joins waves", np.hypot(dx, dy) - half)):
            inside, outside = signed[(reach < 0) & (reach > -0.25)], signed[(reach > 0) & (reach < 0.25)]
            step = abs(float(inside.mean() - outside.mean()))
            record("O6", f"Brightness step along {line}, {name}", shown and step < 0.02,
                   f"{100 * step:.2f} % of the mean brightness, {len(inside)} and {len(outside)} pixels", "0 %", "below 2%")
        if name == "still water":
            fine_line(scene, hole)
        api.set_settings({"liquid.enabled": True})
    same = surface.find(scene).data.materials[0] == surface.by_role(scene, "liquid").data.materials[0]
    record("O7", "Surface and liquid use one and the same material", same, str(same), "True")


def fine_line(scene, hole):
    """A line of a few millimetres along the edge, seen from close by at a flat angle. Wide strips average it away."""
    x0, y0, half = hole
    scene.camera.location, scene.camera.rotation_euler = (x0, y0 - half - 1.5, 0.35), (math.radians(77), 0, 0)
    api.set_settings({"liquid.enabled": False})
    without = picture(scene).mean(2)
    out = y0 - half - on_water(scene, without.shape)[..., 1]     # m outside the front edge
    line, beside = np.abs(out) < 0.012, (np.abs(out) > 0.03) & (np.abs(out) < 0.15)
    api.set_settings({"liquid.enabled": True})
    # The limit in the seam's nodes that hides a sheet from rays which have only just left the other one.
    rule = next(n for n in surface.find(scene).data.materials[0].node_tree.nodes
                if n.type == "MATH" and n.operation == "LESS_THAN" and n.inputs[0].links
                and n.inputs[0].links[0].from_socket.name == "Ray Length")
    steps, limit = [], rule.inputs[1].default_value
    for value in (limit, 0.0):
        rule.inputs[1].default_value = value
        signed = (picture(scene).mean(2) - without) / without[beside].mean()
        steps.append(abs(float(signed[line].mean() - signed[beside].mean())))
    rule.inputs[1].default_value = limit
    record("O6", "Thin line along the front edge of the liquid box, seen from 1.5 m",
           line.sum() > 50 and steps[0] < 0.02 and steps[1] > 2 * steps[0],
           f"{100 * steps[0]:.2f} % of the brightness beside it, {line.sum()} pixels; {100 * steps[1]:.2f} % with the seam's rule off",
           "0 %", "below 2%, and more with the rule off")


def on_water(scene, shape):
    """World x, y where the line of sight through each pixel meets the still water level."""
    camera, (h, w) = scene.camera, shape
    a, b, c, _ = (np.array(v) for v in camera.data.view_frame(scene=scene)) # right top, right bottom, left bottom, left top
    u, v = (np.arange(w) + 0.5) / w, (np.arange(h) + 0.5) / h            # picture rows count from the bottom
    rays = c + u[None, :, None] * (b - c) + v[:, None, None] * (a - b)
    turn, place = np.array(camera.matrix_world.to_3x3()), np.array(camera.matrix_world.translation)
    rays = rays @ turn.T
    down = np.where(rays[..., 2] < -1e-6, rays[..., 2], np.nan)
    return place[:2] - rays[..., :2] * (place[2] / down)[..., None]


def parameters(kinds="sea,wake,splash,pour"):
    """Each look and foam parameter alone must change the picture by more than two equal renders differ.

    `parameters=wake,pour` measures only those scenes again and keeps the stored results of the others.
    """
    stored = FILE.parent / "look_parameters.json"
    sea = {"waves.wind_speed": 16.0, "look.crest_glow": 1.0, "look.turbidity": 0.02}
    cases = {   # name: (value, scene)
        "look.temperature": (30.0, "sea"), "look.salinity": (35.0, "sea"), "look.dissolved": (2.0, "sea"),
        "look.turbidity": (0.2, "sea"), "look.particle_slope": (3.0, "sea"), "look.absorption": (4.0, "sea"),
        "look.scattering": (3.0, "sea"), "look.crest_glow": (4.0, "sea"), "look.fine_ripples": (1.0, "sea"), "look.wind_patches": (0.0, "sea"),
        "look.fine_ripple_size": (0.4, "sea"), "look.blur_share": (0.6, "sea"),
        "foam.enabled": (False, "sea"), "foam.coverage": (4.0, "sea"), "foam.fade_time": (15.0, "sea"),
        "foam.brightness": (0.2, "sea"), "foam.pattern_size": (4.0, "sea"), "foam.streaks": (5.0, "sea"),
        "foam.softness": (1.5, "sea"), "foam.haze": (1.0, "sea"), "foam.wakes": (3.0, "wake"),
        "look.spray_whiteness": (0.6, "splash"), "foam.splashes": (10.0, "splash"), "foam.air": (1.0, "pour"), "foam.turbulence": (0.04, "pour")}
    missing = [p.key for p in settings.PARAMETERS if p.part in ("look", "foam") and p.key not in cases]
    found = json.loads(stored.read_text()) if kinds != "sea,wake,splash,pour" else {}
    for kind in kinds.split(","):
        if kind == "sea":
            scene = fresh("breezy_lake", **sea)
        elif kind == "wake":
            # This foam appears only on ripples near breaking, so they are made steep here.
            scene = fresh("object_wake", **{"ripples.strength": 4.0})
        elif kind == "pour":   # air whitens falling water, so the stream must be running in the frame looked at
            scene = fresh("pour_pool", **{"liquid.resolution": 48, "liquid.duration": 3.0, "liquid.fade_out": 0.0,
                                          "foam.turbulence": 0.2})   # rough, so that air enters
            api.simulate_liquid()
        else:
            scene = fresh("object_drop", **{"liquid.resolution": 48, "liquid.duration": 2.4, "liquid.fade_out": 0.0,
                                            "liquid.spray_amount": 3.0})
            api.simulate_liquid()
        # The ball's best frame shows the impact; its droplets fly a little later.
        api.set_frame(scene["best_frame"] + (10 if kind == "splash" else 0))
        base = picture(scene)
        noise = float(np.abs(picture(scene) - base).mean() / base.mean())
        for key, (value, where) in cases.items():
            if where != kind:
                continue
            before = settings.read(scene, key)
            api.set_settings({key: value})
            change = float(np.abs(picture(scene) - base).mean() / base.mean())
            api.set_settings({key: before})
            ok = change > max(5 * noise, 1e-4)
            found[key] = {"from": before, "to": value, "picture_change_percent": round(100 * change, 3), "ok": ok}
            print("  PARAMETER", "ok  " if ok else "WEAK", key, before, "->", value, f"{100 * change:.3f} % (noise {100 * noise:.4f} %)", flush=True)
    stored.write_text(json.dumps(found, indent=1))
    weak = [key for key in cases if not found.get(key, {}).get("ok")]
    record("O8", "Every look and foam parameter changes the picture", not weak and not missing,
           f"{len(cases) - len(weak)} of {len(cases)}; weak: {weak or 'none'}; untested: {missing or 'none'}", f"{len(cases)}")


def presets():
    """Every preset draws, and draws something different from the others."""
    seen = {}
    for name, about in api.list_presets().items():
        scene = fresh(name, **{"liquid.resolution": 40, "liquid.duration": 2.6})
        if about["needs_simulation"]:
            api.simulate_liquid()
        api.set_frame(scene["best_frame"])
        info, height = picture(scene), api.mesh_arrays()[0][:, 2]
        liquid = surface.by_role(scene, "liquid")
        # The mesh must move by far more than rounding. A calm lake moves it by under a millimetre in preview quality,
        # where most of its waves are too short for the mesh and are drawn as fine ripples instead.
        fine = float(info.std()) > 0.01 and np.isfinite(info).all() and (
            name == "still_water" or height.std() > 1e-4 or (liquid and not liquid.hide_render))
        if settings.read(scene, "waves.enabled"):   # and the waves must show in the picture
            api.set_settings({"waves.enabled": False})
            fine = fine and float(np.abs(picture(scene) - info).mean() / info.mean()) > 0.01
        if about["needs_simulation"]:
            fine = fine and liquid is not None and not liquid.hide_render
        seen[name] = (info, bool(fine))
    names = list(seen)
    alike = [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if np.abs(seen[a][0] - seen[b][0]).mean() < 0.01]
    bad = [n for n in names if not seen[n][1]]
    record("O9", "Every preset works in the test scene", not bad and not alike, f"{len(names) - len(bad)} of {len(names)}; "
           f"failed: {bad or 'none'}; alike: {alike or 'none'}", str(len(names)))


PARTS = {"optics": optical, "foam": whitecaps, "seam": edge, "parameters": parameters, "presets": presets}
for part in arguments or PARTS:
    rows.clear()
    name, _, choice = part.partition("=")
    PARTS[name](*([choice] if choice else []))
    # Read again before writing: other parts may have finished in another Blender meanwhile.
    mine = {(r["check"], r["test"]) for r in rows}
    stored = json.loads(FILE.read_text()) if FILE.exists() else []
    rows.extend(r for r in stored if (r["check"], r["test"]) not in mine)
    rows.sort(key=lambda r: (r["check"], r["test"]))
    FILE.write_text(json.dumps(rows, indent=1, ensure_ascii=False))
sys.exit(any(r["result"] == "FAIL" for r in rows))
