"""Where foam lies: whitecaps from folding crests and wind, wakes, splashes. NumPy only.

How whitecaps are made (since 0.6.0)
  1. Every piece of water remembers when and how strongly its crest folded [T23]. Pieces of water are named by their
     rest position, so foam rides on the water.
  2. Folding adds foam bit by bit: dose = sum over the past of folding * growth(age) * fade(age). Growth starts at
     zero, so nothing switches on between two frames; the fade is exponential [C13].
  3. A fixed, uneven field makes some stretches of a crest break more than others (ARTISTIC).
  4. amount = 1 - exp(-dose): the share of the surface covered when foam lands at random places.
  5. The same sum with a shorter fade gives the fresh, bright part (stage A of a whitecap, [M88]).
The past is read on a fixed clock. A frame therefore looks the same whichever frame a render starts from.

Sources
  [C08]  Callaghan et al. 2008, coverage against wind, GRL 35(23). Read second-hand in Salisbury 2013, eq. 2
  [T23]  Tessendorf, Reinhardt & Gao 2023, Whitecap Phenomenology (report): foam appears where the smaller
         eigenvalue of the displacement Jacobian falls below a threshold, then fades exponentially
  [C13]  Callaghan 2013, fade time 4.3 s, effective formation time 1.0 s, JGR Atmospheres 118
  [N24]  Nguyen 2024, thesis, University of Washington: at one spot of a breaker in a wave tank the foam reaches
         its maximum within 0.3 to 0.4 s
  [M88]  Monahan 1988, stage A (breaking) and stage B (left-over) whitecaps. Second-hand in Reul & Chapron 2003
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import math

import numpy as np


LOOK_BACK = 3.0        # fade times; older foam is below 5 % and is eased out over the last third
RISE = 0.5             # s; growth (1 - exp(-age / RISE))^2 is at half after 0.6 s and near its top after 1 to 1.5 s [C13].
                       # With the pattern on top, one spot turns white in 0.3 to 0.4 s, as in [N24]
FRESH = 0.4            # fade time of the fresh part, as a share of the whole fade time. ARTISTIC
FILL = 0.10            # s of full folding that leaves dense foam. ARTISTIC
PLACES, MOMENTS = 96, 4        # places along each axis of the tile, and moments, used to find the threshold
RARE = 0.024           # cover below which more moments are read: rare foam needs more looks for the same certainty
SEARCH_CLOCK = 24.0    # 1/s; a sum over the past has the right mean at any step, so the search may take larger ones
WAKE_SPREAD, WAKE_GAIN = 0.25, 1.8   # m; ARTISTIC: reach and strength of the foam around steep ripples
BREAKING_SLOPE = 0.44  # steepness of the highest Stokes wave, pi / 7.1; real waves break above it


def coverage(wind_speed):
    """Share of the sea covered by whitecaps, 0 to 1. [C08]; held constant above its last data at 23.09 m/s."""
    u = min(wind_speed, 23.09)
    if u <= 3.70:
        return 0.0
    percent = 3.18e-3 * (u - 3.70) ** 3 if u <= 10.18 else 4.82e-4 * (u + 1.98) ** 3
    return percent / 100


class _Line:
    """Sums of waves exp(i k x) at evenly spaced places x, for evenly spaced k, by FFT (Bluestein 1970, chirp transform).

    The spacing of the places need not fit the tile of the waves, which a plain FFT would need.
    """

    def __init__(self, k, x0, step, count):
        m, n = np.arange(len(k)), np.arange(count)
        turn = (k[1] - k[0]) * step if len(k) > 1 else 0.0
        self.count, self.length = count, next(size for size in range(count + len(k) - 1, 10 ** 9) if _smooth(size))
        chirp = np.zeros(self.length, complex)
        chirp[:count] = np.exp(-0.5j * turn * n * n)
        chirp[self.length - len(k) + 1:] = np.exp(-0.5j * turn * m[:0:-1] ** 2)
        self.chirp = np.fft.fft(chirp).astype(np.complex64)
        self.before = (np.exp(1j * k * x0) * np.exp(0.5j * turn * m * m)).astype(np.complex64)
        self.after = (np.exp(1j * k[0] * step * n) * np.exp(0.5j * turn * n * n)).astype(np.complex64)

    def __call__(self, waves_by_k):
        """The sum over the last axis."""
        spread = np.fft.fft(waves_by_k * self.before, self.length)
        spread *= self.chirp
        return np.fft.ifft(spread)[..., :self.count] * self.after


def _smooth(size):
    for prime in (2, 3, 5):
        while size % prime == 0:
            size //= prime
    return size == 1


class Folding:
    """Smaller Jacobian eigenvalue of a wave field on a square grid with its low corner at x0, y0, at any time.

    The slopes of the sideways motion are central differences over `cell`, written as factors sin(k cell) / cell on
    each wave, so the places may lie further apart (`step`) than the cell. The sideways motion is taken at
    choppiness 1, whatever is drawn, so foam depends on the waves only.
    """

    def __init__(self, field, x0, y0, step, count, cell):
        self.shape = count, count
        self.parts = []
        for band in field.bands:
            keep = (np.hypot(band.kx[:, None], band.ky[None, :]) < 2 * math.pi / (3 * cell)) & (band.amplitude != 0)   # what this grid can show
            if not keep.any():
                continue
            i, j = (np.arange(line[0], line[-1] + 1) for line in (np.flatnonzero(keep.any(axis=a)) for a in (1, 0)))
            use = np.ix_(i, j)
            ux, uy = (np.broadcast_to(unit, keep.shape)[use] for unit in (band.unit_x, band.unit_y))
            along, across = np.sin(band.kx[i] * cell)[:, None] / cell, np.sin(band.ky[j] * cell)[None, :] / cell
            wave = -(band.amplitude * keep)[use]      # i for the sideways shift times i for its slope
            self.parts.append((_Line(band.kx[i], x0, step, count), _Line(band.ky[j], y0, step, count), band.omega[use],
                               [(wave * slope).astype(np.complex64) for slope in
                                (ux * along, uy * across, 0.5 * (ux * across + uy * along))]))

    def at(self, t):
        jobs = []
        for along, across, omega, slopes in self.parts:
            angle = np.remainder(omega * t, 2 * math.pi).astype(np.float32)
            turn = np.cos(angle) - 1j * np.sin(angle)
            jobs += [(n, along, across, turn * slope) for n, slope in enumerate(slopes)]
        total = [np.zeros(self.shape, np.float32) for _ in range(3)]
        for (n, *_), part in zip(jobs, _pool().map(lambda job: job[1](job[2](job[3]).T).real.T, jobs)):   # y first, then x
            total[n] += part
        xx, yy, shear = total
        return 1 + 0.5 * (xx + yy) - np.sqrt((0.5 * (xx - yy)) ** 2 + shear ** 2)


@lru_cache(maxsize=1)
def _pool():
    return ThreadPoolExecutor(thread_name_prefix="water_foam")   # NumPy releases Python's lock in the transforms


def _kernel(age, fade):
    """Foam left at this age, from 0 up to a peak of 1 and back to 0. Growth [N24], fade [C13]."""
    left = (1 - np.exp(-age / RISE)) ** 2 * np.exp(-age / fade)
    top = math.log(1 + 2 * fade / RISE) * RISE
    end = np.clip((LOOK_BACK * fade - age) / fade, 0, 1)
    return left / ((1 - math.exp(-top / RISE)) ** 2 * math.exp(-top / fade)) * end * end * (3 - 2 * end)


def _strength(value, threshold, soft):
    """0 where the surface does not fold, 1 where it folds fully. The step is softened (made here)."""
    return np.clip((threshold - value) / soft + 0.5, 0, 1)


# ---------------------------------------------------------------- uneven crests

def _lattice(i, j, seed):
    """A fixed random number, 0 to 1, for each pair of whole numbers."""
    h = (i.astype(np.int64) * 374761393 + j.astype(np.int64) * 668265263 + seed * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1103515245) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / 0xFFFFFF


def _noise(x, y, seed):
    """Smooth random field with features one unit wide, on the grid x by y."""
    i, j = np.floor(x), np.floor(y)
    a, b = x - i, y - j
    a, b = (a * a * (3 - 2 * a))[:, None], (b * b * (3 - 2 * b))[None, :]
    p = [[_lattice((i + di)[:, None], (j + dj)[None, :], seed) for dj in (0, 1)] for di in (0, 1)]
    return (1 - a) * ((1 - b) * p[0][0] + b * p[0][1]) + a * ((1 - b) * p[1][0] + b * p[1][1])


def unevenness(x, y, size):
    """How readily the water at rest position x, y foams: 0 to 2, mean near 1. ARTISTIC; size in m."""
    n = 0.6 * _noise(x / size, y / size, 1) + 0.4 * _noise(x / (0.37 * size) + 0.5, y / (0.37 * size) + 0.5, 2)
    n = np.clip((n - 0.27) / 0.42, 0, 1)
    return 1.9 * n * n * (3 - 2 * n)


# ---------------------------------------------------------------- whitecaps

@lru_cache(maxsize=8)
def _threshold(field, cell, fade, target, size):
    """Eigenvalue below which foam appears, so that the mean amount is the target coverage.

    [T23] reads it from the statistics of independent samples. Here neighbouring times are alike, so it is
    searched directly on the history of places spread over the whole tile (derived here).
    """
    random = np.random.default_rng(5)
    step = 1 / SEARCH_CLOCK
    count = math.ceil(LOOK_BACK * fade / step)
    weights = (_kernel(step * np.arange(1, count + 1), fade) * step / FILL).astype(np.float32)
    apart = field.tile_size / PLACES
    folding = Folding(field, 0.0, 0.0, apart, PLACES, cell)
    gain = unevenness(apart * np.arange(PLACES), apart * np.arange(PLACES), size)
    past = [np.stack([folding.at(t - n * step) for n in range(1, count + 1)])
            for t in random.uniform(0, 1e3, min(math.ceil(MOMENTS * max(RARE / target, 1)), 6 * MOMENTS))]
    soft = max(0.2 * float(np.mean([part.std() for part in past])), 1e-9)
    low, high = min(float(part.min()) for part in past) - soft, max(float(part.max()) for part in past) + soft
    for _ in range(14):
        middle = (low + high) / 2
        mean = np.mean([(1 - np.exp(-np.tensordot(weights, _strength(part, middle, soft), 1) * gain)).mean() for part in past])
        low, high = (middle, high) if mean < target else (low, middle)
    return (low + high) / 2, soft


class _Past:
    """Folding of one grid at whole ticks of the clock. Only the few places that fold are kept."""

    def __init__(self, field, x0, y0, cell, cells, clock):
        self.folding = Folding(field, x0, y0, cell, cells, cell)
        self.clock, self.shape = clock, (cells, cells)
        self.seen = {}

    def doses(self, t, threshold, soft, fades):
        """For each fade time the sum over the past of folding * kernel(age), in s."""
        count = math.ceil(LOOK_BACK * max(fades) * self.clock)
        last = math.floor(t * self.clock)
        for n in [n for n in self.seen if not last - count <= n <= last + count]:
            del self.seen[n]
        totals = [np.zeros(self.shape[0] * self.shape[1]) for _ in fades]
        for n in range(last - count, last + 1):
            if n not in self.seen:
                strength = _strength(self.folding.at(n / self.clock), threshold, soft).ravel()
                where = np.flatnonzero(strength)
                self.seen[n] = where.astype(np.int32), strength[where].astype(np.float32)
            where, strength = self.seen[n]
            age = max(t - n / self.clock, 0.0)
            for total, fade in zip(totals, fades):
                weight = float(_kernel(age, fade)) / self.clock if age < LOOK_BACK * fade else 0.0
                if weight:
                    total[where] += weight * strength
        return [total.reshape(self.shape) for total in totals]


@lru_cache(maxsize=2)
def _past(field, x0, y0, cell, cells, clock, _threshold_used):
    return _Past(field, x0, y0, cell, cells, clock)


def enlarge(grid, count):
    """The square grid drawn with `count` points per side, along smooth curves (Catmull-Rom), not below 0."""
    n = len(grid)
    if count == n:
        return grid
    u = np.linspace(0, n - 1, count)
    i = np.minimum(u.astype(int), n - 2)
    f = u - i
    weights = (((2 - f) * f - 1) * f / 2, ((3 * f - 5) * f * f + 2) / 2, ((4 - 3 * f) * f + 1) * f / 2, (f - 1) * f * f / 2)
    for _ in range(2):   # rows, then columns
        grid = sum(w[:, None] * grid[np.clip(i + k - 1, 0, n - 1)] for k, w in enumerate(weights)).T
    return np.maximum(grid, 0)


def whitecaps(field, x0, y0, size, points, cells, t, target, fade, clock, breakup):
    """Amounts of foam and of fresh foam, 0 to 1, on (cells + 1) points per side of a square with its low corner at x0, y0.

    points: grid on which the folding is followed; clock: looks at the past per second; breakup: size in m of the
    stretches into which a crest breaks.
    """
    if target <= 0 or not field.bands:
        return np.zeros((2, cells + 1, cells + 1))
    cell = size / (points - 1)
    threshold, soft = _threshold(field, cell, fade, min(target, 0.95), breakup)
    past = _past(field, x0, y0, cell, points, clock, (threshold, soft))
    axis = size / cells * np.arange(cells + 1)
    gain = unevenness(x0 + axis, y0 + axis, breakup) / FILL
    return np.stack([1 - np.exp(-enlarge(dose, cells + 1) * gain) for dose in past.doses(t, threshold, soft, (fade, FRESH * fade))])


def from_slope(height, cell, amount):
    """ARTISTIC: foam where ripples are steeper than a breaking wave."""
    slope = np.hypot(*np.gradient(height, cell))
    x = np.clip((slope - 0.8 * BREAKING_SLOPE) / BREAKING_SLOPE, 0, 1)
    steep = np.clip(amount * x * x * (3 - 2 * x), 0, 1)
    # Churned water spreads beyond the steep spot, so the amount falls off gently instead of from cell to cell.
    return 1 - np.exp(-WAKE_GAIN * spread_out(steep, cell, WAKE_SPREAD)) if steep.any() else steep


def spread_out(grid, cell, width):
    """Gaussian average of a grid; width: standard deviation in m."""
    n = max(math.ceil(3 * width / cell), 1)
    weights = np.exp(-0.5 * (np.arange(-n, n + 1) * cell / width) ** 2)
    weights /= weights.sum()
    for _ in range(2):   # rows, then columns
        padded = np.pad(grid, ((n, n), (0, 0)))
        grid = sum(w * padded[i:i + len(grid)] for i, w in enumerate(weights)).T
    return grid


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
