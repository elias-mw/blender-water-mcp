"""Where foam lies: whitecaps from folding crests and wind, wakes, splashes. NumPy only.

Sources
  [C08]  Callaghan et al. 2008, coverage against wind, GRL 35(23). Read second-hand in Salisbury 2013, eq. 2
  [T23]  Tessendorf, Reinhardt & Gao 2023, Whitecap Phenomenology (report): foam appears where the smaller
         eigenvalue of the displacement Jacobian falls below a threshold, then fades exponentially
  [C13]  Callaghan 2013, fade time 4.3 s, JGR Atmospheres 118
"""
from functools import lru_cache
import math

import numpy as np

from . import waves

LOOK_BACK = 2.5        # fade times; older foam is below 8 %
PATCHES = 4, 10        # places and moments used to find the threshold: preview, final
SEARCH = 160           # points per side of each; the time step is the drawn one, a coarser one gives too much foam
BREAKING_SLOPE = 0.44  # steepness of the highest Stokes wave, pi / 7.1; real waves break above it


def coverage(wind_speed):
    """Share of the sea covered by whitecaps, 0 to 1. [C08]; held constant above its last data at 23.09 m/s."""
    u = min(wind_speed, 23.09)
    if u <= 3.70:
        return 0.0
    percent = 3.18e-3 * (u - 3.70) ** 3 if u <= 10.18 else 4.82e-4 * (u + 1.98) ** 3
    return percent / 100


class Folding:
    """Smaller Jacobian eigenvalue of a wave field on one grid, at any time. Remembers recent times.

    The sideways motion is taken at choppiness 1, whatever is drawn, so foam depends on the waves only.
    """

    def __init__(self, field, x, y, step):
        self.x, self.y, self.step = x, y, step
        self.cell = x[1] - x[0]
        self.seen = {}
        self.parts = []
        for band in field.bands:
            k = np.hypot(band.kx[:, None], band.ky[None, :])
            keep = k < 2 * math.pi / (3 * self.cell)          # what this grid can show
            if (band.amplitude * keep).any():
                self.parts.append((np.exp(1j * np.outer(x, band.kx)).astype(np.complex64),
                                   np.exp(1j * np.outer(y, band.ky)).astype(np.complex64).T,
                                   1j * band.amplitude * keep, band))

    def at(self, t):
        shift = [np.zeros((len(self.x), len(self.y)), np.float32) for _ in range(2)]
        for ex, ey, side, band in self.parts:
            now = side * np.exp(-1j * band.omega * t)
            for total, unit in zip(shift, (band.unit_x, band.unit_y)):
                total += (ex @ (now * unit).astype(np.complex64) @ ey).real
        return waves.smallest_stretch(self.x[:, None] + shift[0], self.y[None, :] + shift[1], self.cell)

    def past(self, t, count):
        """(age, eigenvalue) now and at `count` earlier times on a fixed clock, so playback order does not matter."""
        yield 0.0, self.at(t)
        last = math.floor(t / self.step)
        for n in [n for n in self.seen if not last - count < n <= last + count]:
            del self.seen[n]
        for n in range(last, last - count, -1):
            if n not in self.seen:
                self.seen[n] = self.at(n * self.step).astype(np.float32)
            yield t - n * self.step, self.seen[n]


def _amount(past, threshold, soft, fade):
    """O = 1 where the surface folds, then exp(-age / fade) [T23]. The step is softened a little (made here)."""
    amount = 0.0
    for age, value in past:
        amount = np.maximum(amount, math.exp(-age / fade) * np.clip((threshold - value) / soft + 0.5, 0, 1))
    return amount


@lru_cache(maxsize=8)
def _threshold(field, cell, cells, step, count, fade, target, patches):
    """Eigenvalue below which foam appears, so that the mean amount is the target coverage.

    [T23] reads it from the statistics of independent samples. Here neighbouring times are alike, so it is
    searched directly on a few patches of the same waves (derived here).
    """
    random = np.random.default_rng(5)
    stacks = []
    for _ in range(patches):
        x0, y0 = random.uniform(0, field.tile_size, 2)
        part = Folding(field, x0 + cell * np.arange(cells), y0 + cell * np.arange(cells), step)
        stacks.append([(age, value[::2, ::2].astype(np.float32)) for age, value in part.past(random.uniform(0, 1e3), count)])
    values = np.concatenate([value.ravel()[::97] for stack in stacks for _, value in stack])
    soft = max(0.2 * float(values.std()), 1e-9)
    low, high = float(values.min()) - soft, float(values.max()) + soft
    for _ in range(18):
        middle = (low + high) / 2
        mean = np.mean([_amount(stack, middle, soft, fade).mean() for stack in stacks])
        low, high = (middle, high) if mean < target else (low, middle)
    return (low + high) / 2, soft


@lru_cache(maxsize=2)
def _folding(field, x0, y0, cell, cells, step):
    return Folding(field, x0 + cell * np.arange(cells), y0 + cell * np.arange(cells), step)


def whitecaps(field, x0, y0, size, cells, t, target, fade, steps):
    """Amount of foam, 0 to 1, on (cells, cells) points of a square whose low corner is x0, y0."""
    if target <= 0 or not field.bands:
        return np.zeros((cells, cells))
    cell, step = size / (cells - 1), LOOK_BACK * fade / steps
    # Final quality draws twice as many points per side as preview, so its patches need twice as many to be as wide.
    threshold, soft = _threshold(field, cell, SEARCH * (1 + (steps > 40)), step, steps, fade, min(target, 0.95), PATCHES[steps > 40])
    return _amount(_folding(field, x0, y0, cell, cells, step).past(t, steps), threshold, soft, fade)


def from_slope(height, cell, amount):
    """ARTISTIC: foam where ripples are steeper than a breaking wave."""
    slope = np.hypot(*np.gradient(height, cell))
    x = np.clip((slope - 0.8 * BREAKING_SLOPE) / BREAKING_SLOPE, 0, 1)
    return np.clip(amount * x * x * (3 - 2 * x), 0, 1)


def from_particles(spots, size, radius, amount, cells=64):
    """Share of each grid cell hidden by the solver's foam and bubble particles, spread randomly.

    1 - exp(-n area) is the coverage of n random discs per unit area. The multiplier is ARTISTIC.
    """
    grid = np.zeros((cells, cells))
    if len(spots) and amount > 0:
        i, j = (np.clip(((spots[:, k] / size + 0.5) * cells).astype(int), 0, cells - 1) for k in (0, 1))
        np.add.at(grid, (i, j), 1.0)
        for _ in range(2):   # a particle stands for foam around it
            for axis in (0, 1):
                grid = 0.5 * grid + 0.25 * (np.roll(grid, 1, axis) + np.roll(grid, -1, axis))
    return 1 - np.exp(-amount * grid * math.pi * radius ** 2 / (size / cells) ** 2)
