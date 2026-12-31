# Accuracy

The wave and ripple checks all pass. Pouring and splashing are weaker: 5 of their 9 accuracy checks fail.

The limits in these tables are this project's own choices, not published ones. The checks show that the water follows the formulas in the papers. They do not compare it with a real lake or sea.

The checks were run on 30 December 2026 with Realistic Water 0.7.0, Blender 5.3.1 and Arch Linux. The nine pouring and splashing checks are the exception: they were last run on 26 December 2026 with 0.5.5, and the solver has not changed since.

| Group | Passed | Where to run it |
|---|---|---|
| Wind waves | 20 of 20 | `tests/blender/run.py waves` |
| Ripples and wakes | 24 of 24 | `tests/blender/run.py ripples` |
| Water look | 26 of 26 | `tests/blender/run.py look` |
| Join between liquid and waves | 9 of 9 | `tests/blender/run.py liquid_box` |
| Pouring and splashing | **4 of 9** | `tests/blender/run.py liquid` |

A further 11 installation checks passed. They needed a prepared scene file and are not part of this repository.

## Waves and ripples

| Check | Measured | Expected | Limit | Result |
|---|---|---|---|---|
| Wave height, 10 m/s wind, 100 km fetch, deep | 2.005 m | 2.01 m | ±5% | Pass |
| Same wind, 10 m deep | 1.597 m | 1.60 m | ±5% | Pass |
| Fully developed sea, 15 m/s | 5.031 m | 5.05 m | ±5% | Pass |
| Period of a 10 m wave, deep | 2.531 s | 2.531 s | ±0.5% | Pass |
| Period of a 50 m wave, 5 m deep | 7.583 s | 7.583 s | ±0.5% | Pass |
| Speed of a 1 m ripple, deep | 1.2497 m/s | 1.2497 m/s | ±0.1% | Pass |
| Speed of a 17 mm ripple | 0.2313 m/s | 0.2313 m/s | ±0.1% | Pass |
| Wake half-angle at 1 m/s | 18.02° | 19.47° | ±1.5° | Pass, only just |
| Wake half-angle at 4 m/s | 5.52° | 5.7° | ±1° | Pass |

JONSWAP's own growth law gives 1.62 m for the first row. `water_get_state` reports both values.

## Pouring and splashing

| Check | Measured | Expected | Error | Limit | Result |
|---|---|---|---|---|---|
| Stream speed 0.5 m below the opening | 3.319 m/s | 3.288 m/s | +0.9% | ±5% | Pass |
| Stream radius 0.5 m below, relative to the opening | 0.599 | 0.551 | +8.8% | ±10% | Pass, fine grid only |
| Water kept 5 s after a splash | 97.5% | 100% | −2.5% | ±5% | Pass |
| Largest crater depth | 0.282 m | 0.226 m | +24.8% | ±20% | **Fail** |
| Time to the largest crater | 0.191 s | 0.120 s | +59% | ±25% | **Fail** |
| Water leaving the opening, Preview | 39.3 L/s | 31.4 L/s | +25% | ±15% | **Fail** |
| Water leaving the opening, Final | 34.2 L/s | 31.4 L/s | +8.9% | ±15% | Pass |
| Water gained by the pool, Preview | 48.7 L/s | 31.4 L/s | +55% | ±15% | **Fail** |
| Water gained by the pool, Final | 63.4 L/s | 31.4 L/s | +102% | ±15% | **Fail** |

**Do not use the plugin to measure how fast a container fills.** Blender's solver creates extra water where a stream hits a pool. The plugin hides this by holding the pool level.

## Look

| Check | Measured | Expected | Limit | Result |
|---|---|---|---|---|
| Refractive index, pure water, 20 °C | 1.33301 | 1.333 | ±0.0005 | Pass |
| Foam cover at 10 m/s wind | 1.027% | 0.795% | ±30% | Pass, only just |
| Foam cover at 15 m/s wind | 3.020% | 2.360% | ±30% | Pass, only just |
| Foam cover at 20 m/s wind | 6.381% | 5.118% | ±30% | Pass |
| Picture with and without the liquid box, breezy | 9.9% | 0% | below 10% | Pass, only just |

## Time and disk use

A liquid simulation of the test scene: 97 frames (4 s), a box of 5 × 5 m, one stream and one falling ball. Measured on the processor of a computer that was also doing other work.

|  | Preview | Final |
|---|---|---|
| Cell size | 6.2 cm | 3.1 cm |
| Time | 94 s | 1,348 s |
| Disk use, finished | 53 MB | 167 MB |
| Disk use, highest while running | 259 MB | 442 MB |

## Run the checks yourself

Without Blender, in about a minute:

```bash
uv sync --group dev
uv run --group dev pytest
```

This covers the wave, ripple, foam and optics formulas, the server's connection and input checks, and the repository itself. The GitHub workflow runs the same tests. It does not run Blender.

With Blender:

```bash
uv run python tests/blender/run.py waves
```

Replace `waves` with `ripples`, `look`, `liquid_box` or `liquid`. Each check uses a new temporary Blender profile and writes `results/<name>_checks.json`. The `liquid` check ends with an error code, because of the failures above.
