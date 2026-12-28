"""Pouring and splashing: the formulas around the liquid solver. NumPy only.

The liquid itself is simulated by BLENDER'S BUILT-IN LIQUID SOLVER (Mantaflow),
driven by liquid_solver.py. This module holds what the plugin adds: physical
inputs, height maps, and the join between the liquid box and the wave surface.

Sources:
  [F16]  Ferstl et al. 2016, Narrow Band FLIP for Liquid Simulations (the method Blender uses)
  [I12]  Ihmsen et al. 2012, Unified spray, foam and air bubbles
  [W26]  Wang et al. 2026, Hamiltonian Two-Way Coupling of Nonlinear Waves and 3D Flows, eqs. 33-34
  [SS17] Stomakhin & Selle 2017, Fluxed Animated Boundary Method
  [MIT]  MIT 18.357 lecture notes, Fluid Jets, eq. 11.10
"""
import math

import numpy as np

SEAM_CELLS = 3        # solver cells between the visible edge and the wall of the box
LIFT_FADE = 1.0       # m; wind waves lift liquid at the surface fully, and nothing from here up
SPLASH_LOW, SPLASH_HIGH = 0.15, 0.40  # m; between these heights liquid stops being pulled to the waves
KINDS = ("Spray", "Foam", "Bubbles")


def outlet_speed(flow_rate, opening):
    """Mean speed (m/s) of flow_rate (m3/s) through a round opening (m): U0 = Q / area."""
    return flow_rate / (math.pi * opening ** 2 / 4)


def stream_speed(outlet, fallen, gravity):
    """Speed after falling, U(z) = sqrt(U0^2 + 2 g z). [MIT] eq. 11.10, no friction or tension."""
    return math.sqrt(outlet ** 2 + 2 * gravity * fallen)


def direction(tilt, heading):
    """Unit vector of the stream. tilt: degrees from straight down; heading: degrees from +X."""
    a, b = math.radians(tilt), math.radians(heading)
    return np.array([math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), -math.cos(a)])


def ramp(x):
    """Smooth step from 0 to 1, used as rho in [W26] eq. 33 (the paper's shape was not given)."""
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def volume(co, tris):
    """Volume (m3) inside a closed triangle mesh, by the divergence theorem."""
    a, b, c = (co[tris[:, i]].astype(float) for i in range(3))
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)


def open_surface(co, tris, half, bottom, cell):
    """Drop the faces that lie on the walls and the bottom of the box, and unused points."""
    x, y, z = co.T
    side = np.maximum(np.abs(x), np.abs(y))
    wall = (side > half - 1.5 * cell) | (z < bottom + 1.5 * cell)
    tris = tris[~wall[tris].all(axis=1)]
    used, tris = np.unique(tris, return_inverse=True)
    return co[used], tris.reshape(-1, 3).astype(np.int32)


def height_map(co, tris, half, cells):
    """Height (m) of the pool surface on a regular grid, without drops and streams above it.

    Takes the lowest upward-facing point in each cell; empty cells take the mean of their neighbours.
    """
    a, b, c = (co[tris[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=1)
    up = normal[:, 2] > 0.3 * np.maximum(size, 1e-12)
    centre = (a + b + c)[up] / 3
    i, j = (np.clip(((centre[:, k] + half) / (2 * half) * cells).astype(int), 0, cells - 1) for k in (0, 1))
    grid = np.full(cells * cells, np.inf)
    np.minimum.at(grid, i * cells + j, centre[:, 2])
    grid = grid.reshape(cells, cells)
    known = np.isfinite(grid)
    if not known.any():
        return np.zeros((cells, cells), np.float32)
    grid[~known] = 0
    for _ in range(cells):
        if known.all():
            break
        total, count = np.zeros_like(grid), np.zeros_like(grid)
        value, there = np.pad(grid * known, 1), np.pad(known.astype(float), 1)
        for di, dj in ((0, 1), (2, 1), (1, 0), (1, 2)):
            total += value[di:di + cells, dj:dj + cells]
            count += there[di:di + cells, dj:dj + cells]
        new = ~known & (count > 0)
        grid[new] = total[new] / count[new]
        known = known | new
    return grid.astype(np.float32)


def capillary_length(tension, density, time):
    """Wavelength (m) whose capillary wave has this period: omega^2 = tension k^3 / density.

    The surface-tension term of the dispersion relation, Tessendorf 2017.
    """
    return (2 * math.pi * tension * time ** 2 / density) ** (1 / 3)


def round_off(co, tris, length):
    """Smooth away surface detail shorter than length (m), as surface tension does within one frame.

    Derived here: averaging each point with its neighbours damps a wave k by exp(-s h^2 k^2 / 4), with
    h the edge length and s the sum of the step sizes. s is chosen so that k = 2 pi / length falls to 1/e.
    It changes the drawn surface, not the motion. Detail below the mesh size cannot be seen, so then nothing is done.
    """
    if not len(tris):
        return co
    edges = np.concatenate([tris[:, (0, 1)], tris[:, (1, 2)], tris[:, (2, 0)]])
    h = float(np.linalg.norm(co[edges[::7, 0]] - co[edges[::7, 1]], axis=1).mean())
    if length <= h:
        return co
    total = (length / (math.pi * h)) ** 2
    steps = math.ceil(total / 0.5)
    ends, others = np.concatenate([edges[:, 0], edges[:, 1]]), np.concatenate([edges[:, 1], edges[:, 0]])
    count = np.maximum(np.bincount(ends, minlength=len(co)), 1)
    co = co.astype(float)
    for _ in range(steps):
        mean = np.stack([np.bincount(ends, co[others, i], len(co)) for i in range(3)], axis=1) / count[:, None]
        co = co + total / steps * (mean - co)
    return co


def sample(grid, u, v):
    """Bilinear value of a grid (or stack of grids, last axes) at fractional places, held at the edges."""
    n, m = grid.shape[-2:]
    u, v = np.clip(u, 0, n - 1), np.clip(v, 0, m - 1)
    i, j = np.minimum(u.astype(int), n - 2), np.minimum(v.astype(int), m - 2)
    a, b = u - i, v - j
    return ((1 - a) * ((1 - b) * grid[..., i, j] + b * grid[..., i, j + 1])
            + a * ((1 - b) * grid[..., i + 1, j] + b * grid[..., i + 1, j + 1]))


def inside(x, y, half):
    """Distance (m) to the largest circle in the box, positive inside. x, y from its centre.

    The liquid passes into the waves along a circle: the eye finds a square of finer detail at once.
    In the corners of the box the liquid lies exactly on the wave surface.
    """
    return half - np.hypot(x, y)


def activity(grid, cell):
    """0 where the simulated pool is still, 1 where it moves; grid is the height map in m, cell the solver's in m.

    The solver's surface is uneven by a fraction of a cell even at rest. That is noise, not water, so there the
    wave surface is drawn instead. The limits, 0.1 and 0.4 cells, are chosen here.
    """
    most = np.abs(grid)
    for _ in range(3):   # reach a few map cells further, so rings are not cut where they cross the still level
        p = np.pad(most, 1, mode="edge")
        most = np.max([p[1 + i:p.shape[0] - 1 + i, 1 + j:p.shape[1] - 1 + j] for i in (-1, 0, 1) for j in (-1, 0, 1)], axis=0)
    for _ in range(3):
        for axis in (0, 1):
            p = np.pad(most, [(1, 1) if a == axis else (0, 0) for a in (0, 1)], mode="edge")
            low, high = (np.take(p, range(s, s + most.shape[axis]), axis) for s in (0, 2))
            most = 0.5 * most + 0.25 * (low + high)
    return ramp((most / cell - 0.1) / 0.3)


def join(co, waves, outer, distance, width, strength=1.0, live=1.0):
    """Heights of the liquid in the scene, and whether each point belongs to a splash.

    co: liquid points with z from the still level. waves, outer: height at x, y of the wind
    waves alone and of the whole wave surface. At the visible edge the liquid has exactly the
    height of the wave surface, one blend width inside its own height, as in [W26] eqs. 33-34.

    Simplifications (made here): the box is simulated with a level surface, and the wind waves
    are added afterwards; [SS17] would drive the box walls instead, which Blender's solver does
    not offer. High splashes are left as they are, so drops are not pulled down at the edge.
    live: 0 where the simulated pool is still (see activity), so that it shows the wave surface itself.
    """
    z = co[:, 2]
    splash = ramp((z - SPLASH_LOW) / (SPLASH_HIGH - SPLASH_LOW))
    weight = strength * live * ramp(distance / width)
    lift = weight * waves + (1 - weight) * outer
    weight = weight + (strength - weight) * splash
    return lift * (1 - ramp(z / LIFT_FADE)) + weight * z, splash


def pull(height, target, distance, width, rate, dt):
    """Change of the ripple height in dt: eta moves to the liquid height, [W26] eqs. 33-34."""
    sigma = rate * ramp(distance / width)
    return (target - height) * (1 - np.exp(-sigma * dt))
