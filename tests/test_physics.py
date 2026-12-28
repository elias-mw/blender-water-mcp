"""The wave, ripple, foam and optics formulas against numbers worked out from the papers. No Blender needed.

Expected values are written here as numbers and never taken from the plugin. The checks on the real Blender mesh,
and the liquid checks, are in tests/blender/.
"""
import math

import numpy as np
import pytest

DEEP = 1000.0


@pytest.mark.parametrize("change, expected", [
    ({"wind_speed": 10.0, "depth": 5000.0}, 2.01),
    ({"wind_speed": 10.0, "depth": 10.0}, 1.60),
    ({"wind_speed": 15.0, "depth": 5000.0, "spectrum": "PIERSON_MOSKOWITZ", "surface_size": 2400.0}, 5.05),
], ids=["JONSWAP deep", "JONSWAP 10 m deep", "fully developed"])
def test_significant_wave_height(waves, change, expected):
    values = {"fetch": 100_000.0, "surface_size": 700.0, **change}
    heights = []
    for seed in range(1, 21):
        w = waves.WaveInput(seed=seed, cell_size=values["surface_size"] / 256, **values)
        x = np.linspace(-0.5, 0.5, 257) * w.surface_size
        heights.append(4 * waves.WaveField(w).grid(x, x, 0.0)[0].std())
    assert np.mean(heights) == pytest.approx(expected, rel=0.05)


@pytest.mark.parametrize("length, depth, period", [(10.0, 5000.0, 2.531), (100.0, 5000.0, 8.003), (50.0, 5.0, 7.583)])
def test_wave_period(waves, length, depth, period):
    omega = float(waves.dispersion(np.array(2 * math.pi / length), waves.WaveInput(depth=depth)))
    assert 2 * math.pi / omega == pytest.approx(period, rel=0.005)


def test_direction_spread_sums_to_one(waves):
    w = waves.WaveInput(wind_speed=10, fetch=1e5)
    theta = np.linspace(-math.pi, math.pi, 20001)
    for ratio in (0.7, 1.0, 2.0, 5.0):
        spread = waves.spreading(np.full_like(theta, ratio * waves.peak_frequency(w)), theta, w)
        assert np.trapezoid(spread, theta) == pytest.approx(1, abs=1e-3)


def test_loop_closes(waves):
    field = waves.WaveField(waves.WaveInput(loop_duration=10.0))
    x = np.linspace(-30, 30, 65)
    first, half, last = (field.grid(x, x, t)[0] for t in (0.0, 5.0, 10.0))
    assert np.abs(last - first).max() < 1e-3 < np.abs(half - first).max()


def solver(ripples, size, cells, **values):
    return ripples.RippleSolver(ripples.RippleInput(size=size, cells=cells, **{
        "damping": 0.0, "viscosity": 0.0, "open_edges": False, "depth": DEEP, "smallest_ripple": 1e-6, **values}))


@pytest.mark.parametrize("length, depth, speed", [
    (1.0, DEEP, 1.2497), (1.0, 0.1, 0.9326), (0.1, DEEP, 0.4009), (0.01714, DEEP, 0.2313)])
def test_ripple_speed_and_height(ripples, length, depth, speed):
    """Time a standing wave. Its speed is wavelength / period, and without damping it keeps its height."""
    s = solver(ripples, (4 * length, length), (64, 16), depth=depth)
    x = (np.arange(64) + 0.5) * length / 16
    s.h = s.to_components(np.repeat(0.01 * length * np.cos(2 * math.pi * x / length)[:, None], 16, axis=1))
    dt = length / speed / 37.3       # not a whole fraction of the period
    z = []
    for _ in range(390):
        z.append(s.height()[0, 0])
        s.step(dt)
    z, t = np.array(z), dt * np.arange(390)
    up = np.flatnonzero((z[:-1] < 0) & (z[1:] >= 0))
    crossing = t[up] - z[up] * dt / (z[up + 1] - z[up])
    assert length / np.diff(crossing).mean() == pytest.approx(speed, rel=0.001)
    assert np.abs(z[-38:]).max() / np.abs(z[:38]).max() == pytest.approx(1, abs=0.001)


@pytest.mark.parametrize("length, phase, ratio", [(1.0, 1.2497, 0.500), (0.005, 0.3154, 1.42)], ids=["gravity", "surface tension"])
def test_ripple_group_speed(ripples, length, phase, ratio):
    """A wave packet moves at the group speed: half the crest speed in deep water, 1.42 times it for 5 mm ripples."""
    s = solver(ripples, (120 * length, length), (960, 8))
    x = (np.arange(960) + 0.5) * length / 8
    k, centre = 2 * math.pi / length, 40 * length
    packet = 1e-3 * length * np.exp(-((x - centre) / (10 * length)) ** 2 / 2)

    def grid(values):
        return s.to_components(np.repeat(values[:, None], 8, axis=1))

    def place():
        energy = s.height()[:, 0] ** 2
        return float((x * energy).sum() / energy.sum())

    s.h = grid(packet * np.cos(k * (x - centre)))
    s.phi = s.phi_from_h * grid(packet * np.sin(k * (x - centre)))   # makes the packet travel towards +x
    first, duration = place(), 30 * length / (ratio * phase)
    for _ in range(200):
        s.step(duration / 200)
    assert (place() - first) / duration / phase == pytest.approx(ratio, rel=0.01)


def test_wake_angle(ripples):
    """A slow boat makes the Kelvin wake, whose highest crests lie 19.47 degrees from the track."""
    speed, size, cells, step, width = 1.0, (16.0, 8.0), (500, 250), 0.02, 0.408
    s = solver(ripples, size, cells, open_edges=True, edge_width=0.1)
    x, y = ((np.arange(n) + 0.5) * v / n for n, v in zip(cells, size))
    across = np.exp(-2 * math.pi ** 2 * (y - 4) ** 2 / width ** 2)
    for n in range(650):
        along = np.exp(-2 * math.pi ** 2 * (x - 1.5 - (n + 0.5) * step) ** 2 / width ** 2)
        s.step(step / speed, pressure_head=s.to_components(0.01 * np.outer(along, across)))
        if n % 10 == 9:
            s.absorb(10 * step / speed)
    height, head, wave = s.height(), 14.5, 2 * math.pi * speed ** 2 / 9.81
    distance, offset = [], []
    for d in np.arange(3.0, 9.0, wave / 4):
        near = np.abs(head - x - d) < wave / 2
        i, j = np.unravel_index(np.argmax(height[near]), height[near].shape)
        distance.append(head - x[near][i])
        offset.append(abs(y[j] - 4))
    distance, offset = np.array(distance), np.array(offset)
    angle = math.degrees(math.atan((distance * offset).sum() / (distance ** 2).sum()))
    assert angle == pytest.approx(19.47, abs=1.5)


@pytest.mark.parametrize("wind, percent", [(3.0, 0.0), (10.0, 0.795), (15.0, 2.360), (20.0, 5.118)])
def test_whitecap_coverage(foam, wind, percent):
    assert 100 * foam.coverage(wind) == pytest.approx(percent, abs=0.001)


def test_refractive_index(optics):
    assert optics.refractive_index(20, 0) == pytest.approx(1.333, abs=0.0005)
