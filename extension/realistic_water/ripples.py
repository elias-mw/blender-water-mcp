"""Ripple and wake physics. NumPy only: no Blender imports, so it can be tested alone.

SI units throughout. Each formula names its source; "derived here" means worked
out for this project (see docs/research.md).

Sources
  [T14]  Tessendorf 2014, eWave: exponential solver, obstruction mask, h source
  [T17]  Tessendorf 2017, Gilligan, eqs. 64-65 (step) and table 1 (dispersion)
  [JW17] Jeschke & Wojtan 2017, Water Wave Packets, eq. 11 (viscous fading)
  [RM13] Rabaud & Moisy 2013, PRL 110, 214503 (wake angle, used by the checks)

Simplifications
  - Linear waves: small slopes, no breaking, flat bottom at the shared depth.
  - An object acts through the water volume it displaces. The momentum of the
    impact, drag, crater and spray are left out.
  - The displaced volume acts as if the water around the object were undisturbed;
    water flowing around the hull is left out.
  - A reflecting object holds the ripple height at zero ([T14] calls its own
    object model simplistic). A crest therefore comes back as a trough.
  - Objects do not reflect or shelter wind waves, and ripples do not bend on them.
"""
from dataclasses import dataclass
import math

import numpy as np

from .waves import dispersion

CELLS_PER_RIPPLE = 4   # shortest ripple the grid may carry, in cells
MODE_MARGIN = 1.5      # wave components kept beyond the smallest ripple


@dataclass(frozen=True)
class RippleInput:
    """Everything that defines the solver. Hashable, so runs can be compared."""
    size: tuple = (30.0, 30.0)       # m
    cells: tuple = (256, 256)
    depth: float = 6.0               # m
    damping: float = 0.1             # 1/s, artistic
    viscosity: float = 1e-6          # m2/s
    smallest_ripple: float = 0.1     # m
    open_edges: bool = True          # False: the edges are walls
    edge_width: float = 0.15         # share of the shorter side, each edge
    gravity: float = 9.81            # m/s2
    surface_tension: float = 0.073   # N/m, 0 = off
    density: float = 1000.0          # kg/m3


class RippleSolver:
    """Height h (m) and velocity potential phi (m2/s) of small waves on a rectangle.

    [T17]:  dh/dt = K phi + S_h,   dphi/dt = -g h + S_phi
    Each wave component is stepped exactly, whatever the time step.

    The components are cosines, computed with an FFT, rather than the FFT's own
    periodic waves (choice made here). The equations per component are the same,
    but the edges become true walls instead of wrapping around. Open water is a
    wall behind an absorbing edge.
    """

    def __init__(self, r: RippleInput):
        self.input = r
        self.cell = tuple(s / n for s, n in zip(r.size, r.cells))
        self.smallest = max(r.smallest_ripple, CELLS_PER_RIPPLE * max(self.cell))
        # Components far beyond the smallest ripple are not stored.
        self.modes = tuple(min(n, int(MODE_MARGIN * 2 * s / self.smallest) + 2) for s, n in zip(r.size, r.cells))
        kx, ky = (math.pi * np.arange(m) / s for m, s in zip(self.modes, r.size))
        k = np.hypot(kx[:, None], ky[None, :])
        self.basis = tuple(_to_cosines(np.eye(n))[:, :m] for n, m in zip(r.cells, self.modes))
        self.k = np.where(k > 0, k, 1.0)
        self.omega = np.where(k > 0, dispersion(self.k, r), 0.0)
        l2 = r.surface_tension / (r.density * r.gravity)
        # The printed coefficients k/w and g/w fit deep water without tension only.
        # Corrected here so that their product is 1 for every depth and tension.
        safe = np.where(k > 0, self.omega, 1.0)
        self.h_from_phi = np.where(k > 0, k * np.tanh(k * r.depth) / safe, 0.0)
        self.phi_from_h = np.where(k > 0, r.gravity * (1 + k * k * l2) / safe, 0.0)
        # Sources fade smoothly around the smallest ripple: half strength there.
        # The mean (k = 0) is left out, so the water level stays where it is.
        self.source_filter = np.where(k > 0, np.exp(-math.log(2) * (k * self.smallest / (2 * math.pi)) ** 4), 0.0)
        # Depths (m) at which displaced volume is collected, finer near the surface.
        first = self.smallest / 8
        count = max(2, math.ceil(math.log2(max(max(r.size), 8 * first) / first)) + 1)
        self.levels = np.concatenate([[0.0], first * 2.0 ** np.arange(count)])
        self._decay = {}
        self.fading = r.damping + 2 * r.viscosity * k * k                       # 1/s, [JW17] eq. 11
        self.edge = self._absorbing_edge() if r.open_edges else None            # 1/s on the grid
        self.h = np.zeros_like(k)
        self.phi = np.zeros_like(k)
        self._step = {}

    def _absorbing_edge(self):
        """Fading rate that grows smoothly towards the edges (derived here).

        Its strength lets a wave as long as the edge zone is wide lose a factor
        of about e^8 on its way in and out.
        """
        r = self.input
        width = max(r.edge_width * min(r.size), 2 * max(self.cell))
        k = np.array(2 * math.pi / width)
        speed = 0.5 * float(dispersion(k, r) / k)
        inside = []
        for size, cells, cell in zip(r.size, r.cells, self.cell):
            x = (np.arange(cells) + 0.5) * cell
            inside.append(np.clip(1 - np.minimum(x, size - x) / width, 0, 1))
        near = np.maximum(inside[0][:, None], inside[1][None, :])
        return 12 * speed / width * near ** 2

    # -------------------------------------------------- grid <-> components

    def to_grid(self, components):
        full = np.zeros((self.input.cells[0], self.modes[1]))
        full[:self.modes[0]] = components
        part = np.zeros(self.input.cells)
        part[:, :self.modes[1]] = _from_cosines(full.T).T
        return _from_cosines(part)

    def to_components(self, grid):
        part = _to_cosines(grid)[:, :self.modes[1]]
        return _to_cosines(part.T)[:, :self.modes[0]].T

    def height(self):
        """h on the cell centres, in m."""
        return self.to_grid(self.h)

    def vertical_speed(self):
        """dh/dt on the cell centres, in m/s: K phi with K = k tanh(k depth)."""
        return self.to_grid(self.h_from_phi * self.omega * self.phi)

    # -------------------------------------------------------------- stepping

    def step(self, dt, volume=None, pressure_head=None):
        """Advance by dt seconds.

        volume: components of the extra displaced water height in m during this step.
        pressure_head: components of p / (density g) in m, pressing on the surface.
        Half of each source acts before the free motion and half after it.
        """
        if dt not in self._step:
            self._step = {dt: (np.cos(self.omega * dt), np.sin(self.omega * dt), np.exp(-self.fading * dt))}
        cos, sin, fade = self._step[dt]
        self._add(dt, volume, pressure_head)
        h = cos * self.h + self.h_from_phi * sin * self.phi                      # [T17] eq. 64, corrected
        phi = cos * self.phi - self.phi_from_h * sin * self.h                    # [T17] eq. 65, corrected
        self.h, self.phi = h * fade, phi * fade
        self._add(dt, volume, pressure_head)

    def _add(self, dt, volume, head):
        if volume is not None:
            self.h = self.h + 0.5 * volume                                       # S_h dt
        if head is not None:
            self.phi = self.phi - 0.5 * dt * self.input.gravity * head           # S_phi = -p / density

    def absorb(self, dt):
        """Let ripples die out near open edges for dt seconds. Once per frame is enough."""
        if self.edge is not None:
            keep = np.exp(-self.edge * dt)
            self.h = self.to_components(self.to_grid(self.h) * keep)
            self.phi = self.to_components(self.to_grid(self.phi) * keep)

    def reflect(self, solid):
        """[T14]'s mask h <- O h with O = 1 - solid. Needed after every step."""
        self.h = self.to_components(self.to_grid(self.h) * (1 - solid))

    # ---------------------------------------------------------------- objects

    def source(self, grid, level=0):
        """Components of a source given on the grid, without ripples that are too small.

        A volume at depth d raises the surface less, the shorter the ripple:

            cosh(k (H - d)) / cosh(k H),   which is exp(-k d) in deep water.

        This is how linear wave motion decays with depth; a source below the
        surface acts on each wave by the same factor (derived here).
        """
        return self.to_components(grid) * self._reach(level)

    def _reach(self, level):
        """Filter for a source at this depth level, by component."""
        if level not in self._decay:
            depth, total = min(self.levels[level], self.input.depth), self.input.depth
            self._decay[level] = self.source_filter * np.exp(-self.k * depth) * (
                1 + np.exp(-2 * self.k * (total - depth))) / (1 + np.exp(-2 * self.k * total))
        return self._decay[level]

    def _add_window(self, total, window, i, j, level):
        """Add the source of a small window of cells at (i, j).

        The same cosine sum as in to_components, written out for few cells.
        Components that a deep source can no longer reach (k d > 9) are skipped.
        """
        depth = self.levels[level]
        mx, my = (m if depth == 0 else min(m, int(9 / depth * s / math.pi) + 2)
                  for m, s in zip(self.modes, self.input.size))
        rows, columns = window.shape
        part = self.basis[0][i:i + rows, :mx].T @ window @ self.basis[1][j:j + columns, :my]
        total[:mx, :my] += part * self._reach(level)[:mx, :my]

    def displaced(self, bodies):
        """Components of the water height displaced by bodies (x, y, z, volume, spacing).

        z is measured from the water surface, x and y from the corner of the area.
        Volumes are shared between fixed depth levels, so that motion stays smooth.
        """
        total = np.zeros_like(self.h)
        for x, y, z, volume, spacing in bodies:
            grids = {}
            volume = volume * np.clip(0.5 - z / spacing, 0, 1)  # the part of each small volume under water
            depth = np.clip(-z, 0, self.levels[-1] * 0.999)
            above = np.searchsorted(self.levels, depth, side="right") - 1
            share = (depth - self.levels[above]) / (self.levels[above + 1] - self.levels[above])
            for level in np.unique(above[volume > 0]):
                here = (above == level) & (volume > 0)
                for target, part in ((level, 1 - share[here]), (level + 1, share[here])):
                    grids.setdefault(int(target), []).append((x[here], y[here], volume[here] * part))
            for level, parts in grids.items():
                window, i, j = self._splat(*(np.concatenate(values) for values in zip(*parts)))
                if window is not None:
                    self._add_window(total, window, i, j, level)
        return total

    def deposit(self, grid, x, y, volume):
        """Add small volumes (m3) at x, y (m from the corner) to a grid of water height (m)."""
        window, i, j = self._splat(x, y, volume)
        if window is not None:
            grid[i:i + window.shape[0], j:j + window.shape[1]] += window

    def _splat(self, x, y, volume):
        """Share each volume between its four nearest cells: (window of heights in m, its first cell)."""
        u, v = x / self.cell[0] - 0.5, y / self.cell[1] - 0.5
        i, j = np.floor(u).astype(int), np.floor(v).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < self.input.cells[0] - 1) & (j < self.input.cells[1] - 1) & (volume > 0)
        if not ok.any():
            return None, 0, 0
        u, v, i, j = u[ok] - i[ok], v[ok] - j[ok], i[ok], j[ok]
        height = volume[ok] / (self.cell[0] * self.cell[1])
        i0, j0 = i.min(), j.min()
        shape = (i.max() - i0 + 2, j.max() - j0 + 2)
        window = np.zeros(shape[0] * shape[1])
        for a, wa in ((0, 1 - u), (1, u)):
            for b, wb in ((0, 1 - v), (1, v)):
                window += np.bincount((i - i0 + a) * shape[1] + (j - j0 + b), height * wa * wb, len(window))
        return window.reshape(shape), i0, j0


def _to_cosines(a):
    """Orthonormal cosine transform (DCT-II) of the last axis, from one FFT of the same length."""
    n = a.shape[-1]
    spectrum = np.fft.rfft(np.concatenate([a[..., ::2], a[..., 1::2][..., ::-1]], axis=-1))
    spectrum *= np.exp(-0.5j * math.pi / n * np.arange(spectrum.shape[-1])) * math.sqrt(2 / n)
    out = np.empty(a.shape)
    out[..., :spectrum.shape[-1]] = spectrum.real
    upper = (n - 1) // 2
    out[..., n - upper:] = -spectrum.imag[..., 1:upper + 1][..., ::-1]
    out[..., 0] *= math.sqrt(0.5)
    return out


def _from_cosines(a):
    """Inverse of _to_cosines."""
    n = a.shape[-1]
    half = n // 2 + 1
    spectrum = a[..., :half].astype(complex)
    spectrum[..., 0] *= math.sqrt(2)
    spectrum[..., 1:] -= 1j * a[..., ::-1][..., :half - 1]
    spectrum *= np.exp(0.5j * math.pi / n * np.arange(half)) * math.sqrt(n / 2)
    values = np.fft.irfft(spectrum, n)
    out = np.empty(a.shape)
    out[..., ::2] = values[..., :(n + 1) // 2]
    out[..., 1::2] = values[..., (n + 1) // 2:][..., ::-1]
    return out


def sample_cubic(field, u, v):
    """Catmull-Rom interpolation at fractional cell positions; 0 outside the grid."""
    out = np.zeros(np.shape(u))
    inside = (u >= 0) & (v >= 0) & (u <= field.shape[0] - 1) & (v <= field.shape[1] - 1)
    if not inside.any():
        return out
    padded = np.pad(field, 2, mode="edge")
    u, v = u[inside], v[inside]
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    total = 0.0
    weights_v = _cubic_weights(v - j)
    for a, wa in enumerate(_cubic_weights(u - i)):
        row = 0.0
        for b, wb in enumerate(weights_v):
            row = row + wb * padded[i + a + 1, j + b + 1]
        total = total + wa * row
    out[inside] = total
    return out


def _cubic_weights(t):
    return (0.5 * t * (-1 + t * (2 - t)), 1 + 0.5 * t * t * (3 * t - 5),
            0.5 * t * (1 + t * (4 - 3 * t)), 0.5 * t * t * (t - 1))
