"""Wind-wave physics. NumPy only: no Blender imports, so it can be tested alone.

SI units throughout: metres, seconds, rad/m, rad/s, m/s. Angles in degrees at
the interface, radians inside. Each formula names its source; "derived here"
means worked out for this project (see docs/research.md).

Sources
  [H73]  Hasselmann et al. 1973, JONSWAP, Dt. Hydrogr. Z. Suppl. A8(12)
  [PM64] Pierson & Moskowitz 1964, JGR 69(24)
  [B85]  Bouws et al. 1985, TMA spectrum, JGR 90(C1). The closed form of the
         depth factor was read second-hand in the wavespectra documentation.
  [T04]  Tessendorf 2004, Simulating Ocean Water, SIGGRAPH course notes
  [T17]  Tessendorf 2017, Gilligan, table 1 (dispersion with depth and tension)
  [HDE80] Hasselmann, Dunckel & Ewing 1980, JPO 10. Constants are SECOND-HAND:
         README of https://github.com/Chris-Baker/godot-ocean-waves
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
import math

import numpy as np

MODES = 256          # wave components per axis in each band
BAND_EDGE = 120      # highest whole wave number used in a band (below MODES / 2)
BAND_RATIO = 16      # each finer band has a tile this many times smaller
MAX_BANDS = 4
SUBTILES = 1.0, 0.847, 0.716   # each finer band is the sum of three tiles of unlike size, a third of the energy each,
                               # so its pattern does not visibly repeat (made here)
POINTS_PER_WAVE = 3  # shortest wave kept, in mesh cells
PEAKS_PER_TILE = 12  # automatic tile size, in peak wavelengths

# Fully developed limit of the JONSWAP peak frequency (derived here from [PM64]
# eq. 12): dS/dw = 0 gives w_p = (4 * 0.74 / 5)^(1/4) g / U19.5, U19.5 = 1.026 U10.
PM_PEAK = (4 * 0.74 / 5) ** 0.25 / 1.026           # w_p U10 / g
FULL_FETCH = (3.5 / (PM_PEAK / (2 * math.pi))) ** (1 / 0.33)  # dimensionless


@dataclass(frozen=True)
class WaveInput:
    """Everything that defines a sea state. Hashable, so fields can be cached."""
    spectrum: str = "JONSWAP"            # JONSWAP, PIERSON_MOSKOWITZ, SINGLE
    wind_speed: float = 8.0              # m/s at 10 m height
    wind_direction: float = 0.0          # degrees, towards, anticlockwise from +X
    fetch: float = 20_000.0              # m
    depth: float = 6.0                   # m
    peak_enhancement: float = 3.3        # gamma
    spreading_model: str = "WIND"        # WIND, FIXED
    spreading_exponent: float = 8.0      # s, used by FIXED
    height_scale: float = 1.0            # artistic, 1 = physical
    seed: int = 1
    loop_duration: float = 0.0           # s, 0 = free running
    single_wavelength: float = 10.0      # m
    single_height: float = 0.3           # m, trough to crest
    tile_size: float = 0.0               # m, 0 = automatic
    surface_size: float = 60.0           # m
    cell_size: float = 0.25              # m, mesh spacing
    gravity: float = 9.81                # m/s2
    surface_tension: float = 0.073       # N/m
    density: float = 1000.0              # kg/m3


# ---------------------------------------------------------------- dispersion

def dispersion(k, w: WaveInput):
    """w^2 = g k (1 + k^2 l^2) tanh(k h), l^2 = tension / (density g).  [T17] table 1"""
    l2 = w.surface_tension / (w.density * w.gravity)
    return np.sqrt(w.gravity * k * (1 + k * k * l2) * np.tanh(k * w.depth))


def group_speed(k, w: WaveInput):
    """c_g = c/2 [1 + 2kh/sinh 2kh + 2k^2 l^2/(1 + k^2 l^2)].  Rewritten from [T17]"""
    l2 = w.surface_tension / (w.density * w.gravity)
    return 0.5 * dispersion(k, w) / k * (1 + _shoaling(k * w.depth) + 2 * k * k * l2 / (1 + k * k * l2))


def _shoaling(kh):
    """2kh / sinh 2kh, safe for deep water."""
    x = np.minimum(2 * np.asarray(kh, dtype=float), 500.0)
    return x / np.sinh(x)


def wave_number(omega, w: WaveInput):
    """Invert the dispersion relation for one angular frequency (bisection)."""
    low, high = 1e-9, 1e5
    for _ in range(100):
        middle = math.sqrt(low * high)
        low, high = (middle, high) if dispersion(middle, w) < omega else (low, middle)
    return math.sqrt(low * high)


# ------------------------------------------------------------------- spectra

def fetch_number(w: WaveInput):
    """Dimensionless fetch g F / U10^2 [H73], capped at the fully developed sea."""
    return min(w.gravity * w.fetch / w.wind_speed ** 2, FULL_FETCH)


def peak_frequency(w: WaveInput):
    """Angular peak frequency in rad/s."""
    if w.spectrum == "PIERSON_MOSKOWITZ":
        return PM_PEAK * w.gravity / w.wind_speed
    return 2 * math.pi * 3.5 * fetch_number(w) ** -0.33 * w.gravity / w.wind_speed  # [H73] 2.4.3


def spectrum(omega, w: WaveInput):
    """Frequency spectrum S(w) in m^2 s, including the depth factor."""
    omega = np.asarray(omega, dtype=float)
    g = w.gravity
    if w.spectrum == "PIERSON_MOSKOWITZ":
        # [PM64] eq. 12, wind at 19.5 m = 1.026 U10
        omega0 = g / (1.026 * w.wind_speed)
        s = 8.10e-3 * g ** 2 / omega ** 5 * np.exp(-0.74 * (omega0 / omega) ** 4)
    else:
        alpha = 0.076 * fetch_number(w) ** -0.22                       # [H73] 2.4.4
        wp = peak_frequency(w)
        sigma = np.where(omega <= wp, 0.07, 0.09)                      # [H73] 2.4.5
        r = np.exp(-((omega - wp) ** 2) / (2 * sigma ** 2 * wp ** 2))
        s = alpha * g ** 2 / omega ** 5 * np.exp(-1.25 * (wp / omega) ** 4) * w.peak_enhancement ** r
    return s


def depth_factor(k, w: WaveInput):
    """phi = tanh^2(kh) / (1 + 2kh / sinh 2kh), 0 to 1.  [B85], closed form second-hand"""
    return np.tanh(k * w.depth) ** 2 / (1 + _shoaling(k * w.depth))


def spreading(omega, theta, w: WaveInput):
    """Directional share D(w, theta) in 1/rad; its integral over the circle is 1.

    D = Q |cos(theta/2)|^(2s), Q = 2^(2s-1)/pi Gamma(s+1)^2/Gamma(2s+1).
    WIND uses the frequency-dependent s of [HDE80] (constants second-hand).
    """
    if w.spreading_model == "WIND":
        wp = peak_frequency(w)
        ratio = omega / wp
        mu = -2.33 - 1.45 * (w.wind_speed * wp / w.gravity - 1.17)
        s = np.where(ratio <= 1, 6.97 * ratio ** 4.06, 9.77 * np.maximum(ratio, 1) ** mu)
    else:
        s = np.full_like(omega, w.spreading_exponent)
    log_q = (2 * s - 1) * math.log(2) - math.log(math.pi) + 2 * _lgamma(s + 1) - _lgamma(2 * s + 1)
    cosine = np.maximum(np.abs(np.cos(theta / 2)), 1e-12)
    return np.exp(log_q + 2 * s * np.log(cosine))


_lgamma = np.vectorize(math.lgamma, otypes=[float])


def expected_height(w: WaveInput):
    """Significant wave height Hs = 4 sqrt(m0) in m, integrating the input spectrum."""
    if w.spectrum == "SINGLE":
        return w.single_height * w.height_scale
    if w.wind_speed <= 0:
        return 0.0
    kp = wave_number(peak_frequency(w), w)
    k = np.geomspace(kp / 50, kp * 400, 6000)
    s = spectrum(dispersion(k, w), w) * depth_factor(k, w) * group_speed(k, w)
    return 4 * math.sqrt(np.trapezoid(s, k)) * w.height_scale


def growth_law_height(w: WaveInput):
    """Hs from the JONSWAP growth law [H73] 2.4.7, deep water: a second opinion."""
    if w.wind_speed <= 0:
        return 0.0
    return 4 * math.sqrt(1.6e-7 * fetch_number(w)) * w.wind_speed ** 2 / w.gravity


# ------------------------------------------------------------------- surface

@dataclass
class Band:
    kx: np.ndarray          # rad/m, one axis
    ky: np.ndarray
    amplitude: np.ndarray   # complex, m, shape (kx, ky)
    omega: np.ndarray       # rad/s
    unit_x: np.ndarray      # kx / k
    unit_y: np.ndarray


class WaveField:
    """A sea state that can be evaluated exactly at any place and time.

    Height is Tessendorf's sum over wave components ([T04] eqs. 36, 42, 43),
    written one-sided (derived here):

        h(x, t) = Re sum_k A(k) exp(i (k.x - w t)),
        A(k) = (xi_r + i xi_i) sqrt(S(k) dkx dky),
        S(k) = S(w) phi D(w, theta) (1/k) dw/dk

    This is the same surface as eq. 43 with h0 = A / 2. The minus sign makes
    waves travel WITH the wind. The sum is computed as two matrix products
    rather than an FFT, so a small surface can show part of a long wave.
    Bands with ever smaller tiles add detail; they do not overlap in k.
    """

    def __init__(self, w: WaveInput):
        self.input = w
        self.tile_size = 0.0
        self.shortest_wave = 0.0
        self.bands = []
        if w.spectrum == "SINGLE":
            self._add_single_wave()
        elif w.wind_speed > 0:
            self._add_wind_waves()
        if w.loop_duration > 0:
            # Whole number of periods per loop, so the last frame meets the first.
            # Same idea as [T04]'s repeating dispersion, but rounded to nearest.
            step = 2 * math.pi / w.loop_duration
            for band in self.bands:
                band.omega = np.where(band.omega > 0, np.maximum(np.round(band.omega / step), 1) * step, 0)

    def _add_single_wave(self):
        w = self.input
        angle = math.radians(w.wind_direction)
        k = 2 * math.pi / w.single_wavelength
        kx, ky = np.array([k * math.cos(angle)]), np.array([k * math.sin(angle)])
        amplitude = np.array([[0.5 * w.single_height * w.height_scale + 0j]])
        self.bands.append(Band(kx, ky, amplitude, np.array([[dispersion(k, w)]]), kx[:, None] / k, ky[None, :] / k))
        self.tile_size = self.shortest_wave = w.single_wavelength

    def _add_wind_waves(self):
        w = self.input
        peak_length = 2 * math.pi / wave_number(peak_frequency(w), w)
        self.tile_size = w.tile_size or max(w.surface_size, PEAKS_PER_TILE * peak_length)
        self.shortest_wave = POINTS_PER_WAVE * w.cell_size
        k_mesh = 2 * math.pi / self.shortest_wave
        wind = math.radians(w.wind_direction)
        k_low, tile = 0.0, self.tile_size
        for index in range(MAX_BANDS):
            k_high = min(BAND_EDGE * 2 * math.pi / tile, k_mesh)
            shares = SUBTILES if index else (1.0,)
            for part, share in enumerate(shares):
                dk = 2 * math.pi / (tile * share)
                k_axis = dk * np.arange(-MODES // 2, MODES // 2)
                kx, ky = k_axis[:, None], k_axis[None, :]
                k = np.hypot(kx, ky)
                used = (k > k_low) & (k <= k_high)
                safe_k = np.where(k > 0, k, 1.0)
                omega = dispersion(safe_k, w)
                density = np.zeros_like(k)
                ku, wu = safe_k[used], omega[used]
                theta = (np.arctan2(ky, kx) - wind)[used]
                density[used] = (spectrum(wu, w) * depth_factor(ku, w) * spreading(wu, theta, w)
                                 * group_speed(ku, w) / ku) / len(shares)
                # The random numbers depend only on seed, band and part, so preview and
                # final quality show the same waves.
                random = np.random.default_rng((w.seed, index, part) if part else (w.seed, index)).standard_normal((2, MODES, MODES))
                amplitude = (random[0] + 1j * random[1]) * np.sqrt(density) * dk * w.height_scale
                self.bands.append(Band(k_axis, k_axis, amplitude, omega, kx / safe_k, ky / safe_k))
            if k_high >= k_mesh:
                break
            k_low, tile = k_high, tile / BAND_RATIO

    def grid(self, x, y, t, choppiness=0.0, widths=None):
        """Height and sideways shift on the grid x (n,) by y (m,), each (n, m) in m.

        widths: for both axes, the width in m over which each point averages (0 = exact). A coarse mesh
        needs it: waves shorter than its cells would otherwise show up as false long ones.
        """
        return self._evaluate(x, y, t, choppiness, lambda ex, h, ey: (ex @ h @ ey.T).real, widths=widths)

    def points(self, x, y, t, choppiness=0.0):
        """The same at separate points x[i], y[i]."""
        return self._evaluate(x, y, t, choppiness, lambda ex, h, ey: ((ex @ h) * ey).sum(axis=1).real)

    def vertical_speed(self, x, y, t):
        """dh/dt in m/s at separate points."""
        return self._evaluate(x, y, t, 0.0, lambda ex, h, ey: ((ex @ h) * ey).sum(axis=1).real, rate=True)[0]

    @cached_property
    def slope_variance(self):
        """Mean square slope of the waves in this field: sum of |A|^2 k^2 / 2."""
        return float(sum((0.5 * np.abs(b.amplitude) ** 2 * (b.kx[:, None] ** 2 + b.ky[None, :] ** 2)).sum()
                         for b in self.bands))

    def _evaluate(self, x, y, t, choppiness, transform, rate=False, widths=None):
        jobs = []
        for band in self.bands:
            ex = np.exp(1j * np.outer(x, band.kx)).astype(np.complex64)
            ey = np.exp(1j * np.outer(y, band.ky)).astype(np.complex64)
            if widths is not None:   # Gaussian average: a wave of 2 widths keeps 4 %, one of 8 widths 82 %
                ex *= np.exp(-0.32 * np.outer(widths[0], band.kx) ** 2).astype(np.float32)
                ey *= np.exp(-0.32 * np.outer(widths[1], band.ky) ** 2).astype(np.float32)
            now = band.amplitude * np.exp(-1j * band.omega * t)
            if rate:
                now = now * -1j * band.omega
            jobs.append((0, ex, now.astype(np.complex64), ey))
            if choppiness:
                # [T04] eq. 44 with the sign that sharpens crests (derived here)
                side = 1j * choppiness * now
                jobs.append((1, ex, (side * band.unit_x).astype(np.complex64), ey))
                jobs.append((2, ex, (side * band.unit_y).astype(np.complex64), ey))
        total = [0.0, 0.0, 0.0]  # height, shift_x, shift_y
        if jobs:
            with ThreadPoolExecutor() as pool:  # NumPy releases Python's lock in the products
                for (target, *_), part in zip(jobs, pool.map(lambda job: transform(*job[1:]), jobs)):
                    total[target] = total[target] + part
        return tuple(total)


def smallest_stretch(x, y, cell_size):
    """Smaller eigenvalue of the displacement Jacobian on the grid ([T04] eq. 45).

    1 on flat water, near 0 at a sharp crest, below 0 where the surface folds.
    """
    xx, xy = np.gradient(x, cell_size)
    yx, yy = np.gradient(y, cell_size)
    shear = 0.5 * (xy + yx)
    return 0.5 * (xx + yy) - np.sqrt((0.5 * (xx - yy)) ** 2 + shear ** 2)


def validity_warnings(w: WaveInput):
    """Plain-language notes where the input leaves the measured range of the papers."""
    if w.spectrum == "SINGLE":
        steepness = math.pi * w.single_height * w.height_scale / w.single_wavelength
        return ["Single wave is steeper than linear theory allows (ka > 0.3)."] if steepness > 0.3 else []
    if w.wind_speed <= 0:
        return []
    notes = []
    if w.spectrum == "PIERSON_MOSKOWITZ":
        if not 10.29 <= 1.026 * w.wind_speed <= 20.58:
            notes.append("Wind is outside the Pierson-Moskowitz data (10.0 to 20.1 m/s at 10 m height).")
    else:
        raw = w.gravity * w.fetch / w.wind_speed ** 2
        if w.wind_speed > 15:
            notes.append("Wind above 15 m/s goes beyond the JONSWAP field data.")
        if raw > FULL_FETCH:
            notes.append("Fetch exceeds the fully developed sea; waves stop growing at that limit.")
        elif not 1e2 <= raw <= 1e4:
            notes.append("Fetch is outside the JONSWAP field data for this wind.")
    if wave_number(peak_frequency(w), w) * w.depth < math.pi and not 6 <= w.depth <= 42:
        notes.append("Depth affects these waves but is outside the TMA data (6 to 42 m).")
    return notes
