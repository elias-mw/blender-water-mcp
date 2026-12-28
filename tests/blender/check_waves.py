"""Wind-wave checks on the mesh made by the INSTALLED extension.

    python tests/blender/run.py waves

Accuracy checks W1-W4 follow docs/research.md. Expected values are written
here as numbers, not computed by the plugin. Results: results/wave_checks.json
"""
import json
import math
from pathlib import Path
import sys
import time

import bpy
import numpy as np

from bl_ext.user_default.realistic_water import api, settings, surface, waves

RESULTS = Path(__file__).resolve().parents[2] / "results"
rows = []


def record(name, test, measured, expected, tolerance, unit="", note=""):
    """Tolerance is relative (0.05 = 5 %)."""
    error = measured / expected - 1
    rows.append({"check": name, "test": test, "measured": measured, "expected": expected, "unit": unit,
                 "error_percent": 100 * error, "tolerance_percent": 100 * tolerance,
                 "result": "PASS" if abs(error) <= tolerance else "FAIL", "note": note})


def require(name, test, passed, detail):
    rows.append({"check": name, "test": test, "measured": detail, "result": "PASS" if passed else "FAIL"})


def heights():
    return api.mesh_arrays()[0][:, 2]


def fresh(**values):
    """Defaults plus the given values; double underscore stands for the dot. Foam only colours the water: off."""
    api.set_settings({p.key: p.default for p in settings.PARAMETERS} | {"foam.enabled": False}
                     | {k.replace("__", "."): v for k, v in values.items()})


# ----------------------------------------------------------- accuracy checks

def mean_height(seeds=20):
    values = []
    for seed in range(1, seeds + 1):
        api.set_settings({"waves.seed": seed})
        values.append(4 * heights().std())
    return float(np.mean(values)), float(np.std(values, ddof=1) / math.sqrt(seeds))


def wave_heights():
    sea = dict(waves__wind_speed=10.0, waves__fetch=100.0, waves__choppiness=0.0,
               shared__surface_size=700.0, shared__preview_resolution=512)
    for name, test, expected, extra in (
            ("W1", "Wave height, 10 m/s, 100 km, deep", 2.01, dict(shared__depth=5000.0)),
            ("W2", "Wave height, same wind, 10 m deep", 1.60, dict(shared__depth=10.0)),
            ("W4", "Fully developed sea, 15 m/s", 5.05,
             dict(shared__depth=5000.0, waves__spectrum="PIERSON_MOSKOWITZ", waves__wind_speed=15.0,
                  shared__surface_size=2400.0))):
        fresh(**{**sea, **extra})
        measured, error = mean_height()
        info = api.surface_info()
        record(name, test, measured, expected, 0.05, "m",
               f"20 seeds, standard error {error:.3f} m, tile {info['wave_tile_m']:.0f} m, "
               f"input spectrum gives {info['expected_height_m']:.3f} m"
               + (f", growth law {info['growth_law_height_m']:.2f} m" if name == "W1" else ""))


def wave_periods():
    for length, depth, expected in ((10.0, 5000.0, 2.531), (100.0, 5000.0, 8.003), (50.0, 5.0, 7.583)):
        fresh(waves__spectrum="SINGLE", waves__single_wavelength=length, waves__choppiness=0.0,
              shared__depth=depth, shared__preview_resolution=16)
        z, t = [], []
        for frame in range(1, int(5 * expected * 24) + 2):
            t.append(api.set_frame(frame))
            z.append(heights()[0])
        z, t = np.array(z), np.array(t)
        up = np.flatnonzero((z[:-1] < 0) & (z[1:] >= 0))
        crossing = t[up] - z[up] * (t[up + 1] - t[up]) / (z[up + 1] - z[up])
        record("W3", f"Period of a {length:g} m wave, " + ("deep" if depth > 1000 else f"{depth:g} m deep"),
               float(np.diff(crossing).mean()), expected, 0.005, "s", f"{len(crossing) - 1} periods timed on one vertex")
    api.set_frame(1)


# ------------------------------------------------------------ software checks

def matches_fft():
    """The matrix sum must equal Tessendorf's FFT form (eqs. 36, 42, 43)."""
    field = waves.WaveField(waves.WaveInput(wind_speed=10, fetch=1e5, surface_size=100, cell_size=5.0))
    band, n, t = field.bands[0], waves.MODES, 3.7
    x = np.arange(n) * field.tile_size / n
    a = np.fft.ifftshift(band.amplitude) / 2
    omega = np.fft.ifftshift(band.omega)
    mirrored = np.conj(np.roll(a[::-1, ::-1], 1, (0, 1)))
    spectrum = a * np.exp(-1j * omega * t) + mirrored * np.exp(1j * omega * t)
    fft = (np.fft.ifft2(spectrum) * n * n).real
    ours = field.grid(x, x, t)[0] - (waves.WaveField.grid(_without_first(field), x, x, t)[0])
    error = float(np.abs(fft - ours).max() / fft.std())
    require("S1", "Same surface as Tessendorf's FFT sum", error < 1e-3, f"largest difference {error:.1e} of the standard deviation")


def _without_first(field):
    rest = object.__new__(waves.WaveField)
    rest.bands = field.bands[1:]
    return rest


def spreading_is_normalised():
    w = waves.WaveInput(wind_speed=10, fetch=1e5)
    theta = np.linspace(-math.pi, math.pi, 20001)
    totals = [np.trapezoid(waves.spreading(np.full_like(theta, r * waves.peak_frequency(w)), theta, w), theta)
              for r in (0.7, 1.0, 2.0, 5.0)]
    require("S2", "Direction spread sums to 1", max(abs(v - 1) for v in totals) < 1e-3, f"{min(totals):.5f} to {max(totals):.5f}")


def travels_downwind():
    fresh(waves__wind_direction=0.0, waves__choppiness=0.0)
    side = surface.resolution(bpy.context.scene) + 1
    before = heights().reshape(side, side)
    api.set_frame(2)
    after = heights().reshape(side, side)
    api.set_frame(1)
    flux = -float(((after - before)[1:-1] * (before[2:] - before[:-2])).mean())
    require("S3", "Waves travel with the wind", flux > 0, f"mean -dh/dt dh/dx is {'positive' if flux > 0 else 'negative'}")


def choppiness_sharpens():
    """A choppy crest is narrower than its trough, so less than half the plan area lies above the still level."""
    shares = {}
    for chop in (0.0, 1.0):
        fresh(waves__spectrum="SINGLE", waves__single_height=1.0, waves__wind_direction=0.0, waves__choppiness=chop)
        side = surface.resolution(bpy.context.scene) + 1
        co = api.mesh_arrays()[0].reshape(side, side, 3)[:, 0]
        x = np.linspace(-20, 20, 8001)
        shares[chop] = float((np.interp(x, co[:, 0], co[:, 2]) > 0).mean())
    require("S4", "Choppiness narrows crests", shares[1.0] < shares[0.0] - 0.05,
            f"share of area above still water {shares[0.0]:.3f} without, {shares[1.0]:.3f} with")


def loops():
    fresh(waves__looping=True, waves__loop_duration=10.0)
    first = api.mesh_arrays()[0]
    api.set_frame(1 + 240)
    seam = float(np.abs(api.mesh_arrays()[0] - first).max())
    api.set_frame(1 + 120)
    middle = float(np.abs(api.mesh_arrays()[0] - first).max())
    api.set_frame(1)
    require("S5", "10 s loop closes", seam < 1e-3 < middle, f"largest change {seam:.1e} m after one loop, {middle:.2f} m at half")


def quality_keeps_waves():
    fresh(waves__wind_speed=12.0, waves__fetch=60.0, shared__preview_resolution=128, shared__final_resolution=256)
    coarse = heights().reshape(129, 129)
    api.set_settings({"shared.quality": "FINAL"})
    fine = heights().reshape(257, 257)[::2, ::2]
    likeness = float(np.corrcoef(coarse.ravel(), fine.ravel())[0, 1])
    require("S6", "Preview and final show the same waves", likeness > 0.99, f"correlation {likeness:.4f}")


def sample_matches_mesh():
    fresh()
    size, cells = 60.0, surface.resolution(bpy.context.scene)
    co = api.mesh_arrays()[0]
    index = (cells // 3) * (cells + 1) + cells // 4
    point = [-size / 2 + (cells // 3) * size / cells, -size / 2 + (cells // 4) * size / cells]
    s = api.sample_surface([point])[0]
    error = max(abs(s["z"] - co[index, 2]), abs(point[0] + s["shift_x"] - co[index, 0]), abs(point[1] + s["shift_y"] - co[index, 1]))
    require("S7", "sample_surface agrees with the mesh", error < 1e-4, f"{error:.1e} m")


def settings_change_the_water():
    seen = {}
    for name, values in {
        "wind 2 / 8 / 20 m/s": [dict(waves__wind_speed=v) for v in (2.0, 8.0, 20.0)],
        "depth 1 / 6 / 50 m": [dict(waves__wind_speed=15.0, waves__fetch=100.0, shared__depth=v) for v in (1.0, 6.0, 50.0)],
        "height scale 0.5 / 1 / 2": [dict(waves__height_scale=v) for v in (0.5, 1.0, 2.0)],
    }.items():
        found = []
        for v in values:
            fresh(shared__surface_size=300.0, **v)
            found.append(4 * float(heights().std()))
        seen[name] = found
        require("S8", f"Wave height grows with {name}", found[0] < found[1] < found[2], " / ".join(f"{h:.2f} m" for h in found))
    crests = []
    for chop in (0.0, 0.7, 1.4):
        fresh(waves__wind_speed=20.0, waves__fetch=150.0, shared__depth=12.0, waves__choppiness=chop)
        crests.append(float(np.percentile(api.mesh_arrays()[1], 1)))
    require("S8", "Crests tighten with choppiness 0 / 0.7 / 1.4", crests[0] > crests[1] > crests[2],
            "stretch at the sharpest 1% of points " + " / ".join(f"{c:.2f}" for c in crests))
    # Every parameter must change the mesh.
    base = dict(waves__wind_speed=8.0)
    other = {"wind_speed": 9.0, "wind_direction": 90.0, "fetch": 40.0, "peak_enhancement": 1.0, "spreading_model": "FIXED",
             "choppiness": 0.2, "height_scale": 1.5, "seed": 2, "looping": True, "tile_size": 300.0,
             "enabled": False, "spectrum": "PIERSON_MOSKOWITZ"}
    shared = {"depth": 2.0, "gravity": 3.7, "time_offset": 5.0, "start_frame": 20, "surface_size": 80.0, "water_level": 1.0}
    cases = [({"waves." + k: v}, {}) for k, v in other.items()] + [({"shared." + k: v}, {}) for k, v in shared.items()]
    fixed = {"waves.spreading_model": "FIXED"}
    single = {"waves.spectrum": "SINGLE"}
    looping = {"waves.looping": True}
    cases += [({"waves.spreading_exponent": 40.0}, fixed), ({"waves.single_wavelength": 5.0}, single),
              ({"waves.single_height": 0.6}, single), ({"waves.loop_duration": 4.0}, looping),
              ({"shared.time_scale": 0.5}, {}),
              ({"shared.surface_tension": 0.3}, {**single, "waves.single_wavelength": 0.05, "shared.surface_size": 1.0}),
              ({"shared.density": 500.0}, {**single, "waves.single_wavelength": 0.05, "shared.surface_size": 1.0}),
              ({"shared.quality": "FINAL"}, {}), ({"shared.preview_resolution": 100}, {}),
              ({"shared.final_resolution": 300}, {"shared.quality": "FINAL"})]
    dead = []
    # The distant sheet is an object of its own: it must appear, reach as far as asked, and meet the surface.
    fresh(**base)
    api.set_settings({"shared.distant_size": 2000.0})
    sheet, near = surface.by_role(bpy.context.scene, "distance"), api.mesh_arrays()[0]
    if sheet is None or sheet.hide_render:
        dead.append("shared.distant_size")
    else:
        far = np.array([v.co for v in sheet.data.vertices])
        side = settings.read(bpy.context.scene, "shared.surface_size")
        corner = far[np.argmin(np.hypot(far[:, 0] - near[0, 0], far[:, 1] - near[0, 1]))]
        gap = float(np.linalg.norm(corner - near[0]))
        require("S21", "Distant water reaches the horizon and meets the surface", np.ptp(far[:, 0]) > 1950 and gap < 1e-3,
                f"{np.ptp(far[:, 0]):.0f} m wide around {side:g} m; {1000 * gap:.3f} mm apart at the corner")
    api.set_frame(30)
    for change, setup in cases:
        fresh(**base)
        api.set_settings(setup)
        obj = surface.find(bpy.context.scene)
        before, level = api.mesh_arrays()[0], obj.location.z
        api.set_settings(change)
        after = api.mesh_arrays()[0]
        if len(after) == len(before) and np.abs(after - before).max() < 1e-4 and obj.location.z == level:
            dead.append(next(iter(change)))
    api.set_frame(1)
    tested = {next(iter(c)) for c, _ in cases} | {"shared.distant_size"}
    here = [p.key for p in settings.PARAMETERS if p.part in ("shared", "waves")]  # ripples: check_ripples.py
    untested = [key for key in here if key not in tested]
    require("S9", "Every shared and wind-wave parameter changes the water", not dead and not untested,
            f"{len(tested) - len(dead)} of {len(here)} work; no effect: {dead or 'none'}; untested: {untested or 'none'}")


def rejects_bad_input():
    fresh()
    before = api.get_settings()
    bad = [{"waves.wind_speed": 99}, {"waves.nothing": 1}, {"waves.seed": 1.5}, {"waves.spectrum": "X"},
           {"waves.looping": 1}, {"waves.wind_speed": 3, "waves.fetch": -1}, {"waves.wind_speed": float("nan")}]
    accepted = []
    for values in bad:
        try:
            api.set_settings(values)
            accepted.append(values)
        except api.SettingsError:
            pass
    require("S10", "Wrong names and values are refused, nothing changes", not accepted and api.get_settings() == before,
            f"{len(bad) - len(accepted)} of {len(bad)} refused")
    json.dumps([api.describe_parameters(), api.list_presets(), api.surface_info(), api.get_settings()])


def speed():
    for quality in ("PREVIEW", "FINAL"):
        fresh(shared__quality=quality, foam__enabled=True)
        api.set_frame(2)
        start = time.perf_counter()
        for frame in range(3, 8):
            api.set_frame(frame)
        rows.append({"check": "Speed", "test": f"{quality.title()} quality, one frame",
                     "measured": f"{(time.perf_counter() - start) / 5:.3f} s", "result": "INFO"})
    api.set_frame(1)


bpy.context.scene.render.fps = 24
api.create_surface()
for step in (wave_heights, wave_periods, matches_fft, spreading_is_normalised, travels_downwind, choppiness_sharpens,
             loops, quality_keeps_waves, sample_matches_mesh, settings_change_the_water, rejects_bad_input, speed):
    step()

for row in rows:
    line = f"{row['result']:4} {row['check']:5} {row['test']}: "
    if "expected" in row:
        line += (f"measured {row['measured']:.4g} {row['unit']}, expected {row['expected']} {row['unit']}, "
                 f"error {row['error_percent']:+.2f}% (limit {row['tolerance_percent']:g}%); {row['note']}")
    else:
        line += str(row["measured"])
    print("CHECK", line, flush=True)
RESULTS.mkdir(exist_ok=True)
(RESULTS / "wave_checks.json").write_text(json.dumps(rows, indent=1))
sys.exit(any(row["result"] == "FAIL" for row in rows))
