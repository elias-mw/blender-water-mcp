"""Pouring and splashing accuracy checks P1-P5 of docs/research.md on the INSTALLED extension.

    python tests/blender/run.py liquid [stream|flow|volume|crater ...]

They run the solver driver that the plugin itself uses. Results: results/liquid_checks.json
"""
import json
import math
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

from bl_ext.user_default.realistic_water import liquid, liquid_solver

RESULTS = Path(__file__).resolve().parents[2] / "results"
FILE = RESULTS / "liquid_checks.json"
G = 9.81
chosen = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["stream", "flow", "volume", "crater"]
RESULTS.mkdir(exist_ok=True)
rows = json.loads(FILE.read_text()) if FILE.exists() else []


def record(name, test, measured, expected, tolerance, unit, note):
    error = measured / expected - 1
    row = {"check": name, "test": test, "measured": round(float(measured), 4), "expected": expected, "unit": unit,
           "error": f"{100 * error:+.1f}%", "tolerance": f"{100 * tolerance:g}%",
           "result": "PASS" if abs(error) <= tolerance else "FAIL", "note": note}
    rows[:] = [r for r in rows if (r["check"], r["test"]) != (name, test)] + [row]
    print("CHECK", row, flush=True)
    FILE.write_text(json.dumps(sorted(rows, key=lambda r: r["check"]), indent=1))


def box(**values):
    return liquid_solver.Box(folder=tempfile.mkdtemp(), **values)


def section(points, triangles, z):
    """Area and mean centre of the cut through a closed mesh at height z."""
    a, b, c = (points[triangles[:, i]].astype(float) for i in range(3))
    area = 0.0
    for p, q, r in ((a, b, c),):
        tri = np.stack([p, q, r], axis=1)
        over = tri[:, :, 2] > z
        cut = over.any(axis=1) & ~over.all(axis=1)
        for t, o in zip(tri[cut], over[cut]):
            ends = [t[i] + (t[j] - t[i]) * (z - t[i, 2]) / (t[j, 2] - t[i, 2])
                    for i, j in ((0, 1), (1, 2), (2, 0)) if o[i] != o[j]]
            normal = np.cross(t[1] - t[0], t[2] - t[0])[:2]
            edge = ends[1][:2] - ends[0][:2]
            out = np.array([edge[1], -edge[0]])
            if out @ normal < 0:
                ends, out = ends[::-1], -out
            area += 0.5 * (ends[0][0] * ends[1][1] - ends[1][0] * ends[0][1])
    return area


def stream():
    """P1, P2: water leaves a 0.12 m opening at 1 m/s and falls. Speed from the stream's front and from its narrowing."""
    # The floor is 1.4 m below the spout, so splash from it cannot reach the place measured.
    fps, opening, cells, top = 96, 0.12, 288, 1.42   # 192 cells gave a radius ratio of 0.617, +12%
    b = box(size=0.5, depth=0.0, height=1.5, cells=cells, frames=56, fps=fps, pool=False,
            spout=((0, 0, top), (0, 0, -1), opening, 1.0, 1, 1000))
    front, last, steady = [], None, []
    for frame, points, triangles, *_ in liquid_solver.run(b):
        if len(points):
            front.append(((frame - 1) / fps, float(points[:, 2].min())))
            if points[:, 2].min() > top - 0.82:
                last = points, triangles
        if frame >= 44:  # the narrowing law is for a steady stream, not for its passing front
            steady.append((points, triangles))
    front = np.array(front)
    # Free fall from the outlet: the front passes 0.5 m below it at U = sqrt(U0^2 + 2 g z).
    here = np.abs(front[:, 1] - (top - 0.5)) < 0.09
    speed = -np.polyfit(front[here, 0], front[here, 1], 1)[0]
    print("FRONT", np.round(front, 3).tolist())
    record("P1", "Falling-stream speed 0.5 m below the spout", speed, 3.288, 0.05, "m/s",
           f"speed of the stream's front, {here.sum()} frames, {opening / b.cell:.0f} cells wide")
    radius = {}
    for z in (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        radius[z] = float(np.mean([math.sqrt(abs(section(*s, top - z)) / math.pi) for s in steady]))
    print("RADIUS", {z: round(r, 4) for z, r in radius.items()}, "opening", opening / 2)
    early = [math.sqrt(abs(section(*last, top - z)) / math.pi) for z in (0.0, 0.5)]
    record("P2", "Stream radius 0.5 m below / at the spout", radius[0.5] / radius[0.0], 0.551, 0.10, "",
           f"radius {1000 * radius[0.0]:.1f} mm at the spout, {1000 * radius[0.5]:.1f} mm below, "
           f"mean of {len(steady)} frames of the steady stream; {early[1] / early[0]:.3f} just after the front has passed")


def flow():
    """P6, P7: does the chosen flow rate leave the spout, and does the pool gain just that? Added in this phase."""
    fps, opening, rate = 48, 0.2, 0.0314
    for cell, name in ((0.0625, "preview"), (0.03125, "final")):
        spout = lambda z: ((0, 0, z), (0, 0, -1), opening, liquid.outlet_speed(rate, opening), 1, 1000)
        air = box(size=1.0, depth=0.0, height=2.5, cells=round(2.5 / cell), frames=24, fps=fps, pool=False, spout=spout(2.3))
        v = [liquid.volume(p, t) if len(t) else 0.0 for _, p, t, *_ in liquid_solver.run(air)]
        record("P6", f"Water leaving the spout, {name} cell size", 1000 * np.polyfit(np.arange(8, 24) / fps, v[8:24], 1)[0],
               1000 * rate, 0.15, "L/s", f"mesh volume of the stream in the air; opening {opening / cell:.1f} cells wide")
        pool = box(size=2.0, depth=0.5, height=1.2, cells=round(2 / cell), frames=61, fps=24, spout=spout(1.0))
        v = [liquid.volume(p, t) for _, p, t, *_ in liquid_solver.run(pool)]
        record("P7", f"Water gained by the pool, {name} cell size", 1000 * (v[-1] - v[12]) / 2, 1000 * rate, 0.15, "L/s",
               "mesh volume over 2 s; the plugin holds the shown pool level, so it does not rise")


def volume():
    """P3: a water ball falls into a closed box; mesh volume after 5 s."""
    b = box(size=1.0, depth=0.4, height=0.8, cells=80, frames=24 * 5 + 10, fps=24, drops=(((0, 0, 0.45), 0.12, (0, 0, -2)),))
    volumes = [liquid.volume(p, t) for _, p, t, *_ in liquid_solver.run(b)]
    print("VOLUME", np.round(volumes[::8], 4).tolist())
    record("P3", "Volume kept 5 s after a splash", 100 * volumes[-1] / volumes[0], 100.0, 0.05, "%",
           f"{1000 * volumes[0]:.0f} L at the start")


def crater():
    """P4, P5: a water ball of 0.05 m radius at 14 m/s into deep water, Fr = 400."""
    fps, radius, speed = 240, 0.05, 14.0
    b = box(size=1.0, depth=0.6, height=0.4, cells=96, frames=50, fps=fps,
            drops=(((0, 0, 0.12), radius, (0, 0, -speed)),))
    depths, volumes = [], []
    for _, points, triangles, *_ in liquid_solver.run(b):
        x, y, z = points.T
        middle = np.hypot(x, y) < 0.03
        # lowest upward surface near the axis that is not the bottom of the box
        body = middle & (z > -b.depth + 3 * b.cell)
        depths.append(-float(z[body].min()) if body.any() else 0.0)
        a, bb, c = (points[triangles[:, i]] for i in range(3))
        volumes.append(liquid.volume(points, triangles))
    depths = np.array(depths)
    t = np.arange(len(depths)) / fps
    print("DEPTH", np.round(depths, 3).tolist())
    touch = 0.12 - radius
    begin = touch / speed
    best = int(np.argmax(depths))
    record("P4", "Largest crater depth", depths[best], 0.226, 0.20, "m",
           f"depth below the still level; ball {2 * radius / b.cell:.0f} cells wide")
    record("P5", "Time to the largest crater", t[best] - begin, 0.120, 0.25, "s", "from first touch, 240 frames per second")


for name in chosen:
    began = time.time()
    globals()[name]()
    print("TOOK", name, round(time.time() - began, 1), "s", flush=True)
rows.sort(key=lambda r: r["check"])
RESULTS.mkdir(exist_ok=True)
FILE.write_text(json.dumps(rows, indent=1))
