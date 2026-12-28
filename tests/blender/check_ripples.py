"""Ripple and wake checks on the INSTALLED extension.

    python tests/blender/run.py ripples

R1-R4 follow docs/research.md and run the plugin's solver directly. R5 and the
S checks run through Blender objects and the water mesh. Expected values are
written here as numbers. Results: results/ripple_checks.json
"""
import json
import math
from pathlib import Path
import sys
import time

import bpy
import numpy as np

from bl_ext.user_default.realistic_water import api, ripples, settings, surface

RESULTS = Path(__file__).resolve().parents[2] / "results"
DEEP = 1000.0
rows = []


def record(name, test, measured, expected, tolerance, unit="", note="", absolute=False):
    """Tolerance is relative (0.05 = 5 %) unless absolute."""
    error = measured - expected if absolute else measured / expected - 1
    rows.append({"check": name, "test": test, "measured": measured, "expected": expected, "unit": unit,
                 "error": f"{error:+.2f} {unit}" if absolute else f"{100 * error:+.3f}%",
                 "tolerance": f"{tolerance:g} {unit}" if absolute else f"{100 * tolerance:g}%",
                 "result": "PASS" if abs(error) <= tolerance else "FAIL", "note": note})
    show(rows[-1])


def require(name, test, passed, detail):
    rows.append({"check": name, "test": test, "measured": detail, "result": "PASS" if passed else "FAIL"})
    show(rows[-1])


def show(row):
    text = f"measured {row['measured']:.5g} {row['unit']}, expected {row['expected']} {row['unit']}, error {row['error']} " \
           f"(limit {row['tolerance']}); {row['note']}" if "expected" in row else row["measured"]
    print("CHECK", f"{time.process_time():.0f}s", row["result"], row["check"], row["test"] + ":", text, flush=True)


def solver(size, cells, **values):
    return ripples.RippleSolver(ripples.RippleInput(
        size=size, cells=cells, **{"damping": 0.0, "viscosity": 0.0, "open_edges": False, "depth": DEEP,
                                   "smallest_ripple": 1e-6, **values}))


# ----------------------------------------------------------- accuracy checks

def speed_and_fading():
    """R1, R2: time the crest of a standing wave; its speed is wavelength / period."""
    for length, depth, expected in ((1.0, DEEP, 1.2497), (1.0, 0.1, 0.9326), (0.1, DEEP, 0.4009), (0.01714, DEEP, 0.2313)):
        s = solver((4 * length, length), (64, 16), depth=depth)          # 16 cells per wave
        x = (np.arange(64) + 0.5) * length / 16
        s.h = s.to_components(np.repeat(0.01 * length * np.cos(2 * math.pi * x / length)[:, None], 16, axis=1))
        dt = length / expected / 37.3                                    # not a whole fraction of the period
        t, z = [], []
        for n in range(37 * 10 + 20):
            t.append(n * dt)
            z.append(s.height()[0, 0])
            s.step(dt)
        t, z = np.array(t), np.array(z)
        up = np.flatnonzero((z[:-1] < 0) & (z[1:] >= 0))
        crossing = t[up] - z[up] * dt / (z[up + 1] - z[up])
        label = f"{1000 * length:g} mm" if length < 0.1 else f"{length:g} m"
        where = "deep" if depth == DEEP else f"{depth:g} m deep"
        record("R1", f"Speed of a {label} ripple, {where}", length / float(np.diff(crossing).mean()), expected, 0.001,
               "m/s", f"{len(crossing) - 1} periods, 16 cells per wave")
        size = np.abs(z)
        record("R2", f"Height kept, {label}, {where}", float(size[-38:].max() / size[:38].max()), 1.0, 0.001, "",
               "largest height in the last period / in the first, fading off")


def group_speed():
    """R3: a wave packet moves at the group speed, its crests at the phase speed."""
    for length, phase, expected in ((1.0, 1.2497, 0.500), (0.005, 0.3154, 1.42)):
        s = solver((120 * length, length), (960, 8))
        x = (np.arange(960) + 0.5) * length / 8
        k = 2 * math.pi / length
        centre = 40 * length
        packet = np.exp(-((x - centre) / (10 * length)) ** 2 / 2)
        grid = lambda values: np.repeat(values[:, None], 8, axis=1)
        s.h = s.to_components(grid(1e-3 * length * packet * np.cos(k * (x - centre))))
        # phi of a wave moving towards +x is its height, a quarter wave later
        s.phi = s.phi_from_h * s.to_components(grid(1e-3 * length * packet * np.sin(k * (x - centre))))
        place = lambda: float((x * s.height()[:, 0] ** 2).sum() / (s.height()[:, 0] ** 2).sum())
        actual_phase = float(ripples.dispersion(np.array(k), s.input)) / k
        first, duration = place(), 30 * length / (expected * phase)
        for _ in range(200):
            s.step(duration / 200)
        record("R3", f"Packet speed / crest speed, {1000 * length:g} mm", (place() - first) / duration / actual_phase,
               expected, 0.01, "", f"packet moved {(place() - first) / length:.1f} wavelengths; crest speed {actual_phase:.4f} m/s")


def wake_angle():
    """R4: pressure patch exp(-2 pi^2 r^2 / L^2) moving in a straight line (Rabaud & Moisy 2013)."""
    size_l = 0.408
    for speed, size, cell, run, window, expected, tolerance, paper in (
            (1.0, (16.0, 8.0), 0.032, 13.0, (3.0, 9.0), 19.47, 1.5, 18.9),
            (4.0, (64.0, 16.0), 0.04, 54.0, (12.0, 40.0), 5.7, 1.0, 5.8)):
        cells = tuple(round(v / cell) for v in size)
        s = solver(size, cells, open_edges=True, edge_width=0.1)
        x, y = ((np.arange(n) + 0.5) * v / n for n, v in zip(cells, size))
        middle, start = size[1] / 2, 1.5
        step = 0.02 * (1 if speed < 2 else 1.6)
        across = np.exp(-2 * math.pi ** 2 * (y - middle) ** 2 / size_l ** 2)
        for n in range(round(run / step)):
            along = np.exp(-2 * math.pi ** 2 * (x - start - (n + 0.5) * step) ** 2 / size_l ** 2)
            s.step(step / speed, pressure_head=s.to_components(0.01 * np.outer(along, across)))
            if n % 10 == 9:
                s.absorb(10 * step / speed)
        h, head = s.height(), start + run
        # Largest height across the track, within one transverse wavelength at each distance.
        wave = 2 * math.pi * speed ** 2 / 9.81
        distance, offset = [], []
        half = np.abs(y - middle)
        for d in np.arange(window[0], window[1], wave / 4):
            near = np.abs(head - x - d) < wave / 2
            i, j = np.unravel_index(np.argmax(h[near]), h[near].shape)
            distance.append(head - x[near][i])
            offset.append(half[j])
        distance, offset = np.array(distance), np.array(offset)
        angle = math.degrees(math.atan((distance * offset).sum() / (distance ** 2).sum()))
        record("R4", f"Wake half-angle at {speed:g} m/s", angle, expected, tolerance, "°",
               f"line through the highest crests {window[0]:g} to {window[1]:g} m behind; paper's own simulation {paper}°", absolute=True)


# ------------------------------------------------- through Blender and the mesh

def fresh(**values):
    """Defaults without wind, plus the given values; double underscore stands for the dot."""
    api.set_settings({p.key: p.default for p in settings.PARAMETERS} | {"waves.enabled": False}
                     | {k.replace("__", "."): v for k, v in values.items()})


def heights():
    return api.mesh_arrays()[0][:, 2]


def side():
    return surface.resolution(bpy.context.scene) + 1


def ball(name, radius, path, last=140):
    """A ball with one key per frame; path(frame) -> x, y, z."""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=radius)
    obj = bpy.context.object
    obj.name = name
    move(obj, path, last=last)
    return obj


def move(obj, path, first=1, last=140):
    obj.animation_data_clear()
    for frame in range(first, last + 1):
        obj.location = path(frame)
        obj.keyframe_insert("location", frame=frame)
    bpy.context.view_layer.update()


def kelvin_on_mesh():
    """R5: crests straight behind a moving object are 2 pi U^2 / g apart (stationary-wave condition c = U)."""
    speed = 2.0
    api.set_frame(1)
    obj = ball("Tester", 0.4, lambda f: (-22 + speed * (f - 1) / 24, 0, 0.1), last=450)
    api.set_water_object("Tester")
    fresh(shared__depth=200.0, shared__preview_resolution=400, ripples__area_size=60.0, ripples__resolution=400, ripples__damping=0.0)
    api.set_frame(1 + 24 * 17)
    n = side()
    line = heights().reshape(n, n)[:, n // 2]
    x = np.linspace(-30, 30, n)
    behind = obj.matrix_world.translation.x - x
    use = (behind > 3) & (behind < 16)
    x, line = x[use], line[use]
    crest = [i for i in range(1, len(line) - 1) if line[i - 1] < line[i] >= line[i + 1]]
    place = [x[i] + 0.5 * (x[1] - x[0]) * (line[i - 1] - line[i + 1]) / (line[i - 1] - 2 * line[i] + line[i + 1]) for i in crest]
    record("R5", "Crest distance behind a ball moving at 2 m/s, on the mesh", float(np.diff(place).mean()), 2.562, 0.05, "m",
           f"{len(place)} crests; expected 2 pi U^2 / g")
    api.set_frame(1)


def drop(f):
    return 0.0, 0.0, 2.0 - 0.12 * min(max(f - 5, 0), 18)       # enters near frame 18, ends at -0.16 m


def software_checks():
    obj = bpy.data.objects["Tester"]
    fresh()
    move(obj, drop)
    api.recalculate_ripples()

    api.set_frame(10)
    quiet = float(np.abs(heights()).max())
    reach = []
    n = side()
    r = np.hypot(*np.meshgrid(*[np.linspace(-30, 30, n)] * 2, indexing="ij")).ravel()
    for frame in (36, 60, 84):
        api.set_frame(frame)
        z = np.abs(heights())
        reach.append(float(r[z > 0.1 * z.max()].max()))
    require("S11", "A drop makes rings that spread", quiet < 1e-9 and reach[0] < reach[1] < reach[2],
            f"largest height before contact {quiet:.1e} m; outer ring at {' / '.join(f'{v:.1f}' for v in reach)} m after 0.8 / 1.8 / 2.8 s")

    api.set_frame(60)
    direct = heights()
    grid = direct.reshape(n, n)
    lop = max(float(np.abs(grid - other).max() / np.abs(grid).max()) for other in (grid[::-1], grid[:, ::-1], grid.T))
    require("S12", "Rings are round", lop < 0.03, f"largest difference between mirrored halves or axes {100 * lop:.2f}% of the height")
    api.set_frame(100)
    api.set_frame(60)
    back = float(np.abs(heights() - direct).max())
    api.recalculate_ripples()
    again = float(np.abs(heights() - direct).max())
    require("S13", "Same water after jumping back or recalculating", max(back, again) < 1e-6, f"{back:.1e} m, {again:.1e} m")

    move(obj, lambda f: (0.0, 0.0, 0.05 * math.sin(2 * math.pi * (f - 1) / 24)))
    api.set_frame(80)
    bob = float(np.abs(heights()).max())
    move(obj, lambda f: (0.0, 0.0, 0.0))
    api.recalculate_ripples()
    still = float(np.abs(heights()).max())
    require("S14", "Bobbing makes small ripples, resting makes none", bob > 0.002 and still < 1e-9, f"{1000 * bob:.0f} mm and {1000 * still:.1f} mm")

    # Displaced water: a slowly lowered ball must push up its own immersed volume.
    s = solver((20.0, 20.0), (200, 200))
    grid = np.zeros((200, 200))
    s.deposit(grid, np.array([10.0]), np.array([10.0]), np.array([1.0]))
    raised = s.to_grid(s.source(grid))
    # The solver keeps the mean level at zero, so measure from the level far away.
    volume = float((raised - raised[:20, :20].mean())[70:130, 70:130].sum() * 0.01)
    require("S15", "Displaced volume is kept", abs(volume - 1) < 0.02, f"1 m3 gives {volume:.3f} m3 of raised water near the object")

    # Ripples on top of wind waves.
    move(obj, drop)
    before = None
    for on in (False, True):
        fresh(waves__enabled=True, waves__wind_speed=6.0, waves__fetch=5.0, ripples__enabled=on)
        api.set_frame(60)
        if on:
            ring = heights() - before
        before = heights()
    require("S16", "Ripples add to wind waves", np.abs(ring).max() > 0.02 and np.abs(ring[r > 25]).max() < 1e-3,
            f"up to {np.abs(ring).max():.2f} m near the drop, {1000 * np.abs(ring[r > 25]).max():.2f} mm far away")
    point = [[3.0, 1.0]]
    a = api.sample_surface(point)[0]
    api.set_frame(61)
    b = api.sample_surface(point)[0]
    require("S17", "sample_surface includes ripples and their speed",
            abs((b["z"] - a["z"]) * 24 - (a["vertical_speed"] + b["vertical_speed"]) / 2) < 0.02,
            f"height change {(b['z'] - a['z']) * 24:+.3f} m/s, reported {(a['vertical_speed'] + b['vertical_speed']) / 2:+.3f} m/s")


def edges_and_reflection():
    """A short ring in a small tank: how much is left once it should have gone, or come back."""
    def left(**values):
        s = ripples.RippleSolver(ripples.RippleInput(size=(20.0, 20.0), cells=(160, 160), damping=0, viscosity=0, **values))
        grid = np.zeros((160, 160))
        s.deposit(grid, np.array([10.0]), np.array([10.0]), np.array([0.5]))
        s.h = s.source(grid)
        start = float((s.h ** 2).sum())
        for _ in range(24 * 25):
            s.step(1 / 24)
            s.absorb(1 / 24)
        return float((s.h ** 2).sum()) / start
    opened, closed = left(open_edges=True), left(open_edges=False)
    require("S18", "Open edges absorb, walls keep the ripples", opened < 0.02 and closed > 0.3,
            f"share of the starting h^2 after 25 s: {100 * opened:.2f}% open, {100 * closed:.0f}% walls")

    obj = bpy.data.objects["Tester"]
    bpy.ops.mesh.primitive_cube_add(location=(5, 0, 0))
    wall = bpy.context.object
    wall.name, wall.scale = "Wall", (0.5, 8, 2)
    bpy.context.view_layer.update()
    api.set_water_object("Wall", makes_ripples=False, reflects_ripples=True)
    move(obj, drop)
    found = {}
    for on in (False, True):
        fresh(ripples__reflect_objects=on, ripples__resolution=320)
        n = side()
        frames = []
        for frame in range(120, 201, 8):  # long enough for ripples to reach the wall and come back
            api.set_frame(frame)
            frames.append(heights().reshape(n, n))
        found[on] = np.array(frames)
    x = np.linspace(-30, 30, n)
    middle = np.abs(x) < 3
    front, back = (x > 1) & (x < 4), (x > 7) & (x < 11)
    behind = [float(found[on][:, back][:, :, middle].std()) for on in (False, True)]
    change = float((found[True] - found[False])[:, front][:, :, middle].std() / found[False][:, front][:, :, middle].std())
    require("S19", "An object blocks and returns ripples when reflection is on", behind[1] < 0.4 * behind[0] and change > 0.3,
            f"ripples behind the wall fall to {100 * behind[1] / behind[0]:.0f}%; in front they change by {100 * change:.0f}%")
    bpy.data.objects.remove(wall)


def every_parameter_works():
    obj = bpy.data.objects["Tester"]
    move(obj, drop)
    small = {"ripples.area_size": 3.0, "ripples.resolution": 300, "ripples.smallest_ripple": 0.01, "shared.surface_size": 3.0,
             "shared.preview_resolution": 300}
    final = {"shared.quality": "FINAL", "shared.final_resolution": 192}
    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
    bpy.context.object.name = "Wall"
    bpy.context.view_layer.update()
    api.set_water_object("Wall", makes_ripples=False, reflects_ripples=True)
    cases = {"enabled": (False, {}), "strength": (2.0, {}), "damping": (1.0, {}), "viscosity": (0.01, {}), "smallest_ripple": (2.0, {}),
             "use_surface_tension": (False, small), "area_size": (15.0, {}), "area_x": (25.0, {}), "area_y": (25.0, {}),
             "resolution": (96, {}), "final_resolution": (128, final), "reflect_objects": (True, {}),
             "reflect_edges": (True, {"ripples.area_size": 12.0}), "edge_width": (0.4, {"ripples.area_size": 12.0}),
             "pre_roll": (2.0, {})}
    changes, dead = {}, []
    for name, (value, setup) in cases.items():
        fresh()
        api.set_settings(setup)
        if name == "use_surface_tension":  # tension matters for centimetre ripples: use a small, fast ball
            obj.scale = (0.05,) * 3
            move(obj, lambda f: (0.0, 0.0, 0.1 - 0.02 * min(max(f - 5, 0), 5)))
            api.recalculate_ripples()
        if name == "pre_roll":  # already moving before the first frame
            move(obj, lambda f: (0.1 * f, 0.0, 0.0), first=-60)
        api.set_frame(12 if name in ("use_surface_tension", "pre_roll") else 90)
        before = heights()
        api.set_settings({"ripples." + name: value})
        after = heights()
        changes[name] = float(np.abs(after - before).max() / max(np.abs(before).max(), np.abs(after).max(), 1e-12))
        if changes[name] < 0.01:
            dead.append(name)
        if name == "use_surface_tension":
            obj.scale = (1, 1, 1)
            move(obj, drop)
            api.recalculate_ripples()
    untested = [p.name for p in settings.PARAMETERS if p.part == "ripples" and p.name not in cases]
    require("S20", "Every ripple parameter changes the water", not dead and not untested,
            "largest change / largest height: " + ", ".join(f"{k} {100 * v:.0f}%" for k, v in changes.items())
            + (f"; no effect: {dead}" if dead else "") + (f"; untested: {untested}" if untested else ""))
    bpy.data.objects.remove(bpy.data.objects["Wall"])


def rejects_bad_input():
    accepted = []
    for arguments in (dict(name="Nothing"), dict(name=surface.find(bpy.context.scene).name), dict(name="Tester", strength=9),
                      dict(name="Tester", makes_ripples="yes")):
        try:
            api.set_water_object(**arguments)
            accepted.append(arguments)
        except api.SettingsError:
            pass
    require("S21", "Wrong water objects are refused", not accepted, f"{4 - len(accepted)} of 4 refused")
    json.dumps([api.list_water_objects(), api.surface_info(), api.describe_parameters("ripples")])


def speed():
    move(bpy.data.objects["Tester"], lambda f: (-8 + 0.1 * f, 0, 0))
    for quality in ("PREVIEW", "FINAL"):
        fresh(shared__quality=quality)
        api.set_frame(2)
        start = time.perf_counter()
        for frame in range(3, 13):
            api.set_frame(frame)
        rows.append({"check": "Speed", "test": f"{quality.title()} quality, one frame, one moving ball, no wind",
                     "measured": f"{(time.perf_counter() - start) / 10:.3f} s", "result": "INFO"})
        show(rows[-1])


bpy.context.scene.render.fps = 24
bpy.context.scene.frame_end = 450
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
speed_and_fading()
group_speed()
wake_angle()
api.create_surface()
for part in (kelvin_on_mesh, software_checks, edges_and_reflection, every_parameter_works, rejects_bad_input, speed):
    part()
RESULTS.mkdir(exist_ok=True)
(RESULTS / "ripple_checks.json").write_text(json.dumps(rows, indent=1))
sys.exit(any(row["result"] == "FAIL" for row in rows))
