"""Checks on the liquid box in a scene, with the INSTALLED extension.

    python tests/blender/run.py liquid_box [seam|rings|parameters|cache|cost ...]

Results: results/liquid_box_checks.json
"""
import json
from pathlib import Path
import sys
import time

import bpy
import numpy as np

from bl_ext.user_default.realistic_water import api, liquid_box, settings, surface

FILE = Path(__file__).resolve().parents[2] / "results" / "liquid_box_checks.json"
parts = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["seam", "rings", "parameters", "cache", "cost"]
FILE.parent.mkdir(exist_ok=True)
rows = json.loads(FILE.read_text()) if FILE.exists() else []


def require(name, test, passed, detail):
    row = {"check": name, "test": test, "result": "PASS" if passed else "FAIL", "measured": detail}
    rows[:] = [r for r in rows if (r["check"], r["test"]) != (name, test)] + [row]
    print("CHECK", row["result"], name, test + ":", detail, flush=True)


def points(obj):
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3) + np.array(obj.location, np.float32)


def fresh_scene():
    """The test scene alone in the file, so that its objects have their plain names."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    old = list(bpy.data.scenes)
    scene = bpy.data.scenes[api.create_test_scene()["scene"]]
    for other in old:
        bpy.data.scenes.remove(other)
    bpy.context.window.scene = scene
    return scene


def small_scene(**extra):
    """A 2 m box with a small stream and a ball, coarse and short."""
    scene = fresh_scene()
    api.set_water_object("Water_Boat", makes_ripples=False)
    ball = scene.objects["Water_Ball"]
    ball.animation_data_clear()
    ball.scale = (0.3,) * 3
    for frame, z in ((1, 1.0), (9, 0.0), (14, -0.3), (22, 0.0), (28, -0.05)):
        ball.location = (-0.4, 0, z)
        ball.keyframe_insert("location", frame=frame)
    api.place_spout([0.4, 0, 0.7])
    api.set_settings({"liquid.enabled": True, "liquid.area_size": 2.0, "liquid.area_x": 0.0, "liquid.area_y": 0.0,
                      "liquid.area_depth": 0.6, "liquid.area_height": 1.2, "liquid.resolution": 40,
                      "liquid.final_resolution": 48, "liquid.duration": 1.2, "liquid.flow_rate": 30.0,
                      "liquid.opening_size": 0.2, "liquid.pour_stop": 0.8, "liquid.fade_out": 0.2,
                      "liquid.edge_blend": 0.3, "ripples.area_size": 12.0, "ripples.smallest_ripple": 0.3, **extra})
    return scene


def seam():
    """Height difference between the liquid and the wave surface along the visible edge, at every frame."""
    for preset in ("still_water", "breezy_lake"):
        scene = small_scene()
        sea = api.list_presets()[preset]["values"]   # the small box keeps its own liquid settings
        api.set_settings({k: v for k, v in sea.items() if not k.startswith("liquid.")})
        api.set_settings({"liquid.pour_stop": 1.2, "shared.surface_size": 20.0})
        api.simulate_liquid()
        water, worst = surface.find(scene), 0.0
        half = liquid_box.hole(scene)[2]
        for frame in range(2, 25):
            api.set_frame(frame)
            liquid = surface.by_role(scene, "liquid")
            p = points(liquid)
            near = (np.abs(np.maximum(np.abs(p[:, 0]), np.abs(p[:, 1])) - half) < 0.03) & (np.abs(p[:, 2]) < 0.6)
            graph = scene.view_layers[0].depsgraph
            graph.update()
            seen = water.evaluated_get(graph)
            gaps = []
            for x, y, z in p[near]:
                hit, place, normal, _ = seen.ray_cast((float(x), float(y), 10), (0, 0, -1))
                if hit:
                    gaps.append(abs(place.z - z))
            worst = max(worst, float(np.percentile(gaps, 99)))
        require("L1", f"No step at the edge, {preset}", worst < 0.005, f"{1000 * worst:.2f} mm (99th percentile, worst frame)")


def rings():
    """Splashes must start ripples outside the box, and only then."""
    scene = small_scene()
    api.simulate_liquid()
    result = {}
    for on in (True, False):
        api.set_settings({"liquid.makes_ripples": on})
        api.set_water_object("Water_Ball", makes_ripples=False)
        api.set_frame(1)
        api.set_frame(28)
        p = api.mesh_arrays()[0]
        distance = np.maximum(np.abs(p[:, 0]), np.abs(p[:, 1]))
        result[on] = float(np.abs(p[(distance > 1.0) & (distance < 2.5), 2]).max())
    require("L2", "Splashes start ripples outside the box", result[True] > 0.003 and result[False] < 1e-9,
            f"{1000 * result[True]:.1f} mm outside the box, {1000 * result[False]:.1f} mm with the coupling off")
    api.set_settings({"liquid.makes_ripples": True})
    api.set_frame(200)
    require("L3", "Liquid leaves without a trace after its time", surface.by_role(scene, "liquid").hide_render
            and len(surface.find(scene).data.polygons) == 192 ** 2, "hidden, and the wave surface is whole again")


def signature(scene):
    """Numbers that describe what is shown: heights over time, particles, their size, the water around."""
    sim = liquid_box.current(scene)
    heights = sim.maps()
    counts = [len(sim.frame(n)["spots"]) for n in range(0, len(heights), 4)]
    api.set_frame(1)
    api.set_frame(20)
    cloud, shown = surface.by_role(scene, "spray").data, points(surface.by_role(scene, "liquid"))
    size = np.empty(len(cloud.points), np.float32)
    if len(size):
        cloud.attributes["radius"].data.foreach_get("value", size)
    around = api.mesh_arrays()[0][:, 2]
    api.set_frame(26)
    late = points(surface.by_role(scene, "liquid")) if not surface.by_role(scene, "liquid").hide_render else np.zeros((1, 3))
    tops = [float(sim.frame(n)["points"][:, 2].max()) for n in range(0, len(heights), 3)]
    return {"heights": heights, "counts": np.array(counts, float), "size": np.array([size.mean() if len(size) else 0]),
            "around": around, "shown": np.array([shown[:, 2].std(), late[:, 2].std()]), "tops": np.array(tops),
            "cells": np.array([len(shown)], float), "rough": np.array([roughness(surface.by_role(scene, "liquid"))]), "frames": np.array([len(heights)], float),
            "where": np.array([shown[:, 0].mean(), shown[:, 1].mean(), shown[:, 0].min(), shown[:, 1].min()])}


def roughness(obj):
    """Mean height difference along the mesh edges, in m."""
    ends = np.empty(len(obj.data.edges) * 2, np.int32)
    obj.data.edges.foreach_get("vertices", ends)
    z = points(obj)[:, 2][ends.reshape(-1, 2)]
    return float(np.abs(z[:, 0] - z[:, 1]).mean())


def difference(a, b):
    """Largest relative change over all measures."""
    best = 0.0
    for key in a:
        if a[key].shape != b[key].shape:
            return 9.99, key
        change = float(np.abs(a[key] - b[key]).mean() / (np.abs(a[key]).mean() + 1e-9))
        if change > best:
            best, which = change, key
    return best, which if best else ""


def parameters():
    """Each liquid parameter on its own must change the water by clearly more than two equal runs differ."""
    scene = small_scene(**{"liquid.resolution": 28, "liquid.final_resolution": 32})
    api.simulate_liquid()
    base = signature(scene)
    api.simulate_liquid()
    noise = difference(base, signature(scene))
    changes = {
        "area_size": 2.4, "area_x": 0.1, "area_y": 0.1, "area_depth": 0.4, "area_height": 1.5, "resolution": 36,
        "duration": 1.0, "pour": False, "flow_rate": 15.0, "opening_size": 0.3, "pour_tilt": 40.0, "pour_start": 0.3,
        "pour_stop": 0.4, "viscosity": 0.05, "surface_tension": 300.0, "method": "APIC", "flip_ratio": 0.2,
        "spray_amount": 0.3, "foam_lifetime": 0.2, "droplet_size": 30.0, "edge_blend": 0.6, "makes_ripples": False,
        "ripple_pull": 1.0, "fade_out": 0.8}
    weak = []
    for name, value in changes.items():
        key = f"liquid.{name}"
        before = settings.read(scene, key)
        api.set_frame(1)
        api.set_settings({key: value})
        if liquid_box.current(scene) is None:  # only the latest simulation of a scene is kept
            api.simulate_liquid()
        change, where = difference(base, signature(scene))
        ok = change > max(3 * noise[0], 0.01)
        print("  PARAMETER", "ok  " if ok else "WEAK", key, value, f"change {change:.3f} in {where}", flush=True)
        if not ok:
            weak.append(name)
        api.set_settings({key: before})
    # Those that need a partner.
    api.set_settings({"liquid.pour_tilt": 40.0})
    api.simulate_liquid()
    one = signature(scene)
    api.set_settings({"liquid.pour_heading": 90.0})
    api.simulate_liquid()
    if difference(one, signature(scene))[0] < 0.01:
        weak.append("pour_heading")
    api.set_settings({"liquid.pour_tilt": 0.0, "liquid.pour_heading": 0.0, "shared.quality": "FINAL"})
    api.simulate_liquid()
    one = len(points(surface.by_role(scene, "liquid")))
    api.set_settings({"liquid.final_resolution": 40})
    api.simulate_liquid()
    if len(points(surface.by_role(scene, "liquid"))) == one:
        weak.append("final_resolution")
    api.set_settings({"shared.quality": "PREVIEW", "shared.gravity": 4.0})
    api.simulate_liquid()
    if difference(base, signature(scene))[0] < 0.05:
        weak.append("shared.gravity")
    api.set_settings({"shared.gravity": 9.81, "liquid.enabled": False})
    if not surface.by_role(scene, "liquid").hide_render:
        weak.append("enabled")
    tested = len(changes) + 3  # and heading, final resolution, enabled; the cache limit has its own check
    require("L4", "Every liquid parameter changes the water", not weak,
            f"{tested - len([w for w in weak if '.' not in w])} of {tested}, and gravity; weak: {weak or 'none'}; "
            f"two equal runs differ by {100 * noise[0]:.2f}%")


def cache():
    """The limit stops a run, and clearing deletes only the plugin's own folders."""
    small_scene()
    api.simulate_liquid()
    root = liquid_box.cache_root()
    foreign, loose = root / "my_photos", root / "notes.txt"
    foreign.mkdir()
    (foreign / "photo.txt").write_text("keep")
    loose.write_text("keep")
    before = len(api.liquid_info()["cache"]["simulations"])
    api.clear_liquid_cache()
    left = sorted(p.name for p in root.iterdir())
    require("L5", "Clear cache deletes only its own files", before > 0 and left == ["my_photos", "notes.txt"]
            and (foreign / "photo.txt").read_text() == "keep" and not api.liquid_info()["simulated"],
            f"{before} own simulation(s) gone, left: {left}")
    api.set_settings({"liquid.cache_limit": 0.01, "liquid.resolution": 96})
    info = api.simulate_liquid()
    require("L6", "The size limit stops a simulation", bool(info["stopped"]) and info["megabytes"] <= 10.5, info["stopped"])
    refused = 0
    for call in (lambda: api.set_settings({"liquid.flow_rate": -1}), lambda: api.place_spout([1, 2]),
                 lambda: api.set_splash_object("Nothing"), lambda: api.set_settings({"liquid.method": "SPH"})):
        try:
            call()
        except api.SettingsError:
            refused += 1
    api.place_spout([50, 0, 1])
    try:
        api.simulate_liquid()
    except api.LiquidError:
        refused += 1
    require("L7", "Wrong input is refused with a reason", refused == 5, f"{refused} of 5")
    json.dumps([api.liquid_info(), api.describe_parameters("liquid"), api.surface_info()])
    scenes = [s.name for s in bpy.data.scenes if "temporary" in s.name]
    require("L8", "The solver leaves nothing behind in the file", not scenes and not [
        o.name for o in bpy.data.objects if o.name.startswith(("domain", "nozzle", "pool", "body"))], "no extra scenes or objects")


def cost():
    """Time and disk use of the test scene in both qualities."""
    fresh_scene()
    for quality in ("PREVIEW", "FINAL"):
        api.set_settings({"shared.quality": quality})
        info = api.simulate_liquid()
        api.set_frame(40)
        start = time.perf_counter()
        for frame in range(41, 51):
            api.set_frame(frame)
        shown = (time.perf_counter() - start) / 10
        rows[:] = [r for r in rows if r["test"] != f"Cost, {quality}"] + [{
            "check": "Cost", "test": f"Cost, {quality}", "result": "INFO", "measured": {
                **{k: info[k] for k in ("frames", "seconds", "megabytes", "peak_megabytes", "cell_m", "most_particles")},
                "seconds_per_frame": round(info["seconds"] / info["frames"], 2), "show_seconds_per_frame": round(shown, 2)}}]
        print("COST", rows[-1], flush=True)


for part in parts:
    globals()[part]()
rows.sort(key=lambda r: r["check"])
FILE.write_text(json.dumps(rows, indent=1))
sys.exit(any(r["result"] == "FAIL" for r in rows))
