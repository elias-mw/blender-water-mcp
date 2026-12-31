"""The one settings model, shared by the panel, the Python interface and the MCP server.

Every parameter is one line in PARAMETERS. Blender properties, range checks,
the panel and the parameter list are all generated from it. A new water part
adds its lines here and nothing else.
"""
from dataclasses import dataclass

import bpy

ROOT = "realistic_water"  # Scene.realistic_water

PARTS = {
    "shared": "Shared",
    "waves": "Wind waves",
    "ripples": "Object ripples and wakes",
    "liquid": "Pouring and splashing",
    "look": "Colour and clarity",
    "foam": "Foam",
}


@dataclass(frozen=True)
class Param:
    part: str
    name: str
    label: str
    default: object
    low: float | None = None
    high: float | None = None
    unit: str = ""
    choices: tuple = ()      # (identifier, label, description)
    source: str = ""         # paper, or "artistic" / "technical"
    help: str = ""

    @property
    def key(self):
        return f"{self.part}.{self.name}"

    @property
    def kind(self):
        return "enum" if self.choices else type(self.default).__name__


_JONSWAP = "Hasselmann et al. 1973"
_TESSENDORF = "Tessendorf 2004"

PARAMETERS = [
    # Shared by all three water parts
    Param("shared", "surface_size", "Surface size", 60.0, 1, 5000, "m", source="technical",
          help="Side length of the square water surface"),
    Param("shared", "distant_size", "Distant water", 0.0, 0, 20000, "m", source="technical",
          help="Side length of a coarser sheet around the surface that carries the water to the horizon. "
               "0 or less than the surface size: none"),
    Param("shared", "water_level", "Water level", 0.0, -1000, 1000, "m", source="technical",
          help="Height of the still water surface"),
    Param("shared", "depth", "Water depth", 6.0, 0.05, 5000, "m", source="Bouws et al. 1985",
          help="Depth used by the wave formulas. A sloping floor is treated as flat at this depth"),
    Param("shared", "quality", "Quality", "PREVIEW", choices=(
        ("PREVIEW", "Preview", "Fewer mesh points, for playing with the parameters"),
        ("FINAL", "Final", "Full mesh detail, for rendering")), source="technical",
          help="Switches mesh detail. The large waves stay the same"),
    Param("shared", "preview_resolution", "Preview resolution", 192, 16, 512, "cells", source="technical",
          help="Mesh cells per side in preview quality"),
    Param("shared", "final_resolution", "Final resolution", 640, 32, 2048, "cells", source="technical",
          help="Mesh cells per side in final quality"),
    Param("shared", "time_scale", "Time scale", 1.0, 0, 10, "x", source="artistic",
          help="1 is real time, below 1 is slow motion"),
    Param("shared", "start_frame", "Water start frame", 1, -100000, 1000000, "frame", source="technical",
          help="Frame at which the water clock starts and ripples begin. Independent of the render range"),
    Param("shared", "time_offset", "Time offset", 0.0, -10000, 10000, "s", source="technical",
          help="Water time at the water start frame"),
    Param("shared", "gravity", "Gravity", 9.81, 0.1, 30, "m/s²", source="physical constant",
          help="Gravitational acceleration"),
    Param("shared", "surface_tension", "Surface tension", 0.073, 0, 0.5, "N/m",
          source="Closa, Chepelianskii & Raphaël 2010", help="Matters for ripples shorter than a few centimetres"),
    Param("shared", "density", "Water density", 1000.0, 500, 2000, "kg/m³",
          source="Closa, Chepelianskii & Raphaël 2010", help="Mass of one cubic metre of water"),
    # Wind waves
    Param("waves", "enabled", "Wind waves on", True, source="technical", help="Switch the wind waves on or off"),
    Param("waves", "spectrum", "Spectrum", "JONSWAP", choices=(
        ("JONSWAP", "JONSWAP + depth (TMA)", "Growing wind sea, limited by fetch"),
        ("PIERSON_MOSKOWITZ", "Pierson-Moskowitz", "Fully developed sea; ignores fetch"),
        ("SINGLE", "Single wave", "One regular wave, for tests and teaching")),
          source="Hasselmann et al. 1973; Pierson & Moskowitz 1964", help="How energy is shared between wavelengths"),
    Param("waves", "wind_speed", "Wind speed", 7.0, 0, 40, "m/s", source=_JONSWAP,
          help="Mean wind 10 m above the water. Field data end near 15 m/s"),
    Param("waves", "wind_direction", "Wind direction", 20.0, 0, 360, "°", source="Hasselmann, Dunckel & Ewing 1980",
          help="Direction the waves travel towards, anticlockwise from +X"),
    Param("waves", "fetch", "Fetch", 20.0, 0.05, 2000, "km", source=_JONSWAP,
          help="Distance of open water the wind has blown across"),
    Param("waves", "peak_enhancement", "Peak sharpness (gamma)", 3.3, 1, 7, "", source=_JONSWAP,
          help="Higher values give more regular waves. JONSWAP mean is 3.3"),
    Param("waves", "spreading_model", "Direction spread", "WIND", choices=(
        ("WIND", "From wind and wavelength", "Hasselmann, Dunckel & Ewing 1980, constants second-hand"),
        ("FIXED", "Fixed", "Same spread for all wavelengths")), source="Hasselmann, Dunckel & Ewing 1980",
          help="How far waves fan out around the wind direction"),
    Param("waves", "spreading_exponent", "Spread exponent (s)", 8.0, 0, 100, "",
          source="Hasselmann, Dunckel & Ewing 1980", help="Fixed spread only: high is long-crested, low is confused"),
    Param("waves", "choppiness", "Choppiness", 1.0, 0, 2, "", source=_TESSENDORF,
          help="Sharpens crests by moving points sideways. 1 follows deep-water theory; high values fold"),
    Param("waves", "height_scale", "Height scale", 1.0, 0, 5, "x", source="artistic",
          help="1 is the physical wave height"),
    Param("waves", "seed", "Seed", 1, 0, 1000000, "", source="technical", help="Another number gives another sea"),
    Param("waves", "looping", "Loop animation", False, source=_TESSENDORF,
          help="Repeat seamlessly. Wave periods shift slightly to fit the loop"),
    Param("waves", "loop_duration", "Loop duration", 10.0, 1, 600, "s", source=_TESSENDORF,
          help="Length of one loop. Longer loops change the periods less"),
    Param("waves", "tile_size", "Wave tile size", 0.0, 0, 20000, "m", source="technical",
          help="Distance after which the wave pattern repeats. 0 chooses 12 peak wavelengths"),
    Param("waves", "single_wavelength", "Single wavelength", 10.0, 0.01, 1000, "m", source=_TESSENDORF,
          help="Single wave only: crest to crest"),
    Param("waves", "single_height", "Single wave height", 0.3, 0, 20, "m", source=_TESSENDORF,
          help="Single wave only: trough to crest"),
    # Object ripples and wakes
    Param("ripples", "enabled", "Ripples on", True, source="technical", help="Switch object ripples and wakes on or off"),
    Param("ripples", "strength", "Strength", 1.0, 0, 5, "x", source="artistic",
          help="Height of all ripples. 1 follows the water volume each object displaces"),
    Param("ripples", "damping", "Damping", 0.1, 0, 5, "1/s", source="artistic",
          help="How fast ripples fade. At 0.1 a ripple keeps 37 % of its height after 10 s"),
    Param("ripples", "viscosity", "Water viscosity", 1e-6, 0, 0.01, "m²/s", source="Jeschke & Wojtan 2017",
          help="Natural fading, strongest for the smallest ripples. Water at 20 °C is 0.000001"),
    Param("ripples", "smallest_ripple", "Smallest ripple", 0.1, 0.002, 10, "m", source="technical",
          help="Shorter ripples are left out. The grid needs 4 cells for each ripple, so resolution can set a higher limit"),
    Param("ripples", "use_surface_tension", "Surface tension on", True, source="Tessendorf 2017",
          help="Makes ripples shorter than about 5 cm travel faster. No visible effect on larger ones"),
    Param("ripples", "area_size", "Area covered", 40.0, 0.1, 1000, "m", source="technical",
          help="Side length of the square in which ripples are calculated"),
    Param("ripples", "area_x", "Area centre X", 0.0, -100000, 100000, "m", source="technical",
          help="Centre of the ripple area along world X"),
    Param("ripples", "area_y", "Area centre Y", 0.0, -100000, 100000, "m", source="technical",
          help="Centre of the ripple area along world Y"),
    Param("ripples", "resolution", "Preview ripple resolution", 256, 32, 1024, "cells", source="technical",
          help="Ripple cells per side in preview quality"),
    Param("ripples", "final_resolution", "Final ripple resolution", 640, 32, 2048, "cells", source="technical",
          help="Ripple cells per side in final quality"),
    Param("ripples", "reflect_objects", "Reflect from objects", False, source="Tessendorf 2014",
          help="Ripples bounce off objects marked Reflects ripples"),
    Param("ripples", "reflect_edges", "Reflect from edges", False, source="derived for this plugin",
          help="The edges of the ripple area act as walls, as in a pool. Off: ripples leave the area"),
    Param("ripples", "edge_width", "Absorbing edge", 0.15, 0.02, 0.45, "share of area", source="derived for this plugin",
          help="Width of the zone in which ripples die out before the edge. Not used when the edges reflect"),
    Param("ripples", "pre_roll", "Start earlier", 0.0, 0, 120, "s", source="technical",
          help="Calculate this long before the first frame, so a moving object already has its wake"),
    # Pouring and splashing
    Param("liquid", "enabled", "Liquid on", False, source="technical",
          help="Show pouring and splashing water. It has to be simulated first"),
    Param("liquid", "area_size", "Simulation area", 5.0, 0.2, 20, "m", source="technical",
          help="Side of the square box in which detailed liquid is simulated. A smaller box gives finer water"),
    Param("liquid", "area_x", "Area centre X", 0.0, -100000, 100000, "m", source="technical",
          help="Centre of the liquid box along world X"),
    Param("liquid", "area_y", "Area centre Y", 0.0, -100000, 100000, "m", source="technical",
          help="Centre of the liquid box along world Y"),
    Param("liquid", "area_depth", "Area depth", 1.2, 0.05, 20, "m", source="technical",
          help="How far the box reaches below the water. Never deeper than the water depth"),
    Param("liquid", "area_height", "Area height", 2.0, 0.1, 20, "m", source="technical",
          help="How far the box reaches above the water. The pouring point must lie inside"),
    Param("liquid", "resolution", "Preview liquid resolution", 80, 16, 256, "cells", source="technical",
          help="Solver cells along the longest side of the box in preview quality"),
    Param("liquid", "final_resolution", "Final liquid resolution", 160, 16, 512, "cells", source="technical",
          help="Solver cells along the longest side in final quality. Twice as many take about 10 times as long"),
    Param("liquid", "duration", "Duration", 4.0, 0.1, 60, "s", source="technical",
          help="Length of the simulation from the water start frame"),
    Param("liquid", "pour", "Pour water", True, source="technical", help="Water flows from the pouring point"),
    Param("liquid", "flow_rate", "Flow rate", 30.0, 0.001, 5000, "L/s", source="MIT 18.357 Fluid Jets",
          help="Water poured each second. With the opening it sets the speed. A garden hose gives about 0.3"),
    Param("liquid", "opening_size", "Opening size", 0.2, 0.005, 5, "m", source="MIT 18.357 Fluid Jets",
          help="Diameter of the round opening. It should be at least 4 solver cells wide"),
    Param("liquid", "pour_tilt", "Pour tilt", 0.0, 0, 180, "°", source="technical",
          help="Direction of the stream: 0 straight down, 90 level, 180 straight up"),
    Param("liquid", "pour_heading", "Pour heading", 0.0, 0, 360, "°", source="technical",
          help="Compass direction of a tilted stream, anticlockwise from +X"),
    Param("liquid", "pour_start", "Pour start", 0.0, 0, 60, "s", source="technical",
          help="Seconds after the water start frame at which the pouring starts"),
    Param("liquid", "pour_stop", "Pour stop", 3.0, 0, 60, "s", source="technical",
          help="Seconds after the water start frame at which the pouring stops"),
    Param("liquid", "viscosity", "Liquid viscosity", 1.002e-6, 0, 1, "m²/s", source="Blender manual, water at 20 °C",
          help="Thickness of the liquid. Water is 0.000001, oil about 0.0001, honey about 0.01"),
    Param("liquid", "surface_tension", "Surface tension effect", 1.0, 0, 1000, "x", source="Tessendorf 2017, derived",
          help="Multiplies the shared surface tension for the liquid. It rounds off small detail. 1 is real, and "
               "invisible at cells of centimetres; hundreds give slightly rounder water"),
    Param("liquid", "method", "Solver method", "FLIP", choices=(
        ("FLIP", "FLIP", "Lively splashes, Ferstl et al. 2016"),
        ("APIC", "APIC", "Calmer and more stable, Jiang et al. 2015")), source="Ferstl et al. 2016",
          help="How Blender's solver moves the water"),
    Param("liquid", "flip_ratio", "FLIP share", 0.97, 0, 1, "", source="Ferstl et al. 2016, eq. 1",
          help="Higher is livelier, lower is calmer. The paper uses 0.95. No effect with APIC"),
    Param("liquid", "spray_amount", "Spray amount", 1.0, 0, 10, "x", source="Ihmsen et al. 2012",
          help="Number of spray, foam and bubble particles. 0 switches them off"),
    Param("liquid", "foam_lifetime", "Foam lifetime", 4.3, 0.05, 60, "s", source="Callaghan et al. 2013",
          help="Mean life of spray, foam and bubbles. 4.3 s is the mean decay time of breaking-wave foam at sea"),
    Param("liquid", "droplet_size", "Droplet size", 12.0, 0.5, 200, "mm", source="artistic",
          help="Mean diameter at which spray, foam and bubbles are drawn"),
    Param("liquid", "edge_blend", "Edge blend", 0.7, 0.05, 5, "m", source="Wang et al. 2026",
          help="Width of the band in which the liquid passes into the wave surface"),
    Param("liquid", "makes_ripples", "Splashes make ripples", True, source="Wang et al. 2026",
          help="The liquid moves the ripples around it, so rings leave the box"),
    Param("liquid", "ripple_pull", "Ripple coupling", 10.0, 0, 200, "1/s", source="Wang et al. 2026",
          help="How firmly ripples follow the liquid inside the box"),
    Param("liquid", "fade_out", "Fade out", 1.0, 0, 30, "s", source="artistic",
          help="The liquid settles into the wave surface during the last part of the simulation"),
    Param("liquid", "cache_limit", "Cache limit", 4.0, 0.01, 500, "GB", source="technical",
          help="A simulation stops when the plugin's own files reach this size"),
    # Colour and clarity
    Param("look", "temperature", "Water temperature", 15.0, 1, 30, "°C", source="Quan & Fry 1995",
          help="Sets the refractive index together with the salinity. The effect is small"),
    Param("look", "salinity", "Salinity", 0.0, 0, 35, "g/kg", source="Quan & Fry 1995",
          help="0 is fresh water, 35 the open sea. Sets the refractive index: 1.333 to 1.340"),
    Param("look", "dissolved", "Dissolved matter", 0.1, 0, 20, "1/m", source="Jerlov 1968",
          help="Light absorbed at 440 nm by dissolved plant matter. It takes blue away: 0.02 open sea, 0.3 lake, 5 bog"),
    Param("look", "turbidity", "Turbidity", 0.005, 0, 5, "1/m", source="Lee, Carder & Arnone 2002",
          help="Backscatter by particles at 550 nm. 0.002 clear sea, 0.02 coast, 0.2 muddy"),
    Param("look", "particle_slope", "Particle colour slope", 1.0, 0, 3, "", source="Lee, Carder & Arnone 2002",
          help="0: coarse silt scatters all colours alike. 2: fine particles scatter blue more"),
    Param("look", "absorption", "Absorption strength", 1.0, 0, 20, "x", source="artistic",
          help="Multiplies the measured absorption (Pope & Fry 1997). 1 is physical, higher looks deeper"),
    Param("look", "scattering", "Scattered light", 1.0, 0, 10, "x", source="artistic",
          help="Brightness of the light that comes back out of the water. 1 is physical"),
    Param("look", "crest_glow", "Crest glow", 0.3, 0, 5, "x", source="artistic",
          help="Sunlight shining through sharp wave crests"),
    Param("look", "fine_ripples", "Fine ripples", 1.0, 0, 3, "x", source="Cox & Munk 1954",
          help="Slopes too small for the mesh, as wind makes them. 1 follows the measurements, 0 is smooth"),
    Param("look", "wind_patches", "Wind patches", 0.0, 0, 1, "", source="artistic",
          help="Smooth and rippled areas of some ten metres, as gusts leave them on a lake. 0 is the same everywhere"),
    Param("look", "fine_ripple_size", "Smallest fine ripple", 0.05, 0.005, 2, "m", source="artistic",
          help="Size of the finest ripples drawn"),
    Param("look", "blur_share", "Blurred share", 0.02, 0, 1, "", source="artistic",
          help="Part of the fine ripples drawn as blurred reflection instead of ripples. Raise it for distant water"),
    Param("look", "spray_whiteness", "Spray whiteness", 0.6, 0, 1, "", source="artistic",
          help="0: spray droplets are clear water. 1: white, like a dense mist of drops"),
    # Foam
    Param("foam", "enabled", "Foam on", True, source="technical", help="Switch foam on the water on or off"),
    Param("foam", "coverage", "Whitecap amount", 1.0, 0, 20, "x", source="artistic",
          help="Multiplies the sea area covered by whitecaps at this wind (Callaghan et al. 2008). 1 is physical"),
    Param("foam", "fade_time", "Whitecap fade time", 4.3, 0.2, 60, "s", source="Callaghan 2013",
          help="Time in which a patch of foam shrinks to 37 %. 4.3 s is the mean measured at sea"),
    Param("foam", "brightness", "Foam brightness", 0.55, 0, 1, "", source="Koepke 1984",
          help="Share of light reflected by fresh, dense foam. Measured: 0.55"),
    Param("foam", "wakes", "Foam on steep ripples", 1.0, 0, 5, "x", source="artistic",
          help="White water where ripples and wakes are steeper than breaking waves"),
    Param("foam", "splashes", "Foam around splashes", 1.0, 0, 20, "x", source="artistic",
          help="White water where the simulated foam and bubbles lie"),
    Param("foam", "air", "Air in falling water", 0.6, 0, 1, "", source="artistic",
          help="Whitens and roughens falling water, but only where it is fast and turbulent enough to take in air. 0: always clear"),
    Param("foam", "turbulence", "Turbulence of falling water", 0.04, 0.001, 0.5, "", source="Ervine & Falvey 1987, Cummings & Chanson 1999",
          help="Turbulent speed as a share of the stream's speed. It sets how fast water must fall to take in air: "
               "at 0.04, 6.9 m/s in the air and 0.9 m/s where it lands. A long pipe has about 0.04"),
    Param("foam", "haze", "Bubble haze", 0.5, 0, 1, "", source="artistic",
          help="Pale glow of bubbles in the water below and around foam. It ties the foam to the water. 0 switches it off"),
    Param("foam", "pattern_size", "Pattern size", 1.2, 0.02, 50, "m", source="artistic",
          help="Size of the patches and holes in the foam"),
    Param("foam", "streaks", "Wind streaks", 1.6, 1, 10, "x", source="artistic",
          help="Stretches the foam pattern along the wind"),
    Param("foam", "softness", "Softness", 0.35, 0.01, 2, "", source="artistic",
          help="Low: crisp edges. High: thin, milky foam"),
]


def _keys(part, *names):
    return [f"{part}.{name}" for name in names]


# How the panel sorts the parameters. The keys above stay as they are.
GROUPS = {
    "waves": ("Waves", _keys("waves", "enabled", "spectrum", "peak_enhancement", "spreading_model", "spreading_exponent",
                             "choppiness", "height_scale", "seed", "tile_size", "single_wavelength", "single_height")),
    "wind": ("Wind", _keys("waves", "wind_speed", "wind_direction", "fetch")),
    "depth": ("Depth", _keys("shared", "depth", "water_level", "surface_size", "distant_size", "gravity", "density", "surface_tension")),
    "ripples": ("Ripples and wakes", _keys(
        "ripples", "enabled", "strength", "damping", "viscosity", "smallest_ripple", "use_surface_tension", "area_size",
        "area_x", "area_y", "reflect_objects", "reflect_edges", "edge_width")),
    "pouring": ("Pouring", _keys("liquid", "pour", "flow_rate", "opening_size", "pour_tilt", "pour_heading", "pour_start",
                                 "pour_stop", "viscosity", "surface_tension")),
    "splashes": ("Splashes and spray", _keys(
        "liquid", "enabled", "area_size", "area_x", "area_y", "area_depth", "area_height", "method", "flip_ratio",
        "spray_amount", "foam_lifetime", "droplet_size", "edge_blend", "makes_ripples", "ripple_pull")
        + ["look.spray_whiteness"]),
    "colour": ("Colour and clarity", _keys(
        "look", "temperature", "salinity", "dissolved", "turbidity", "particle_slope", "absorption", "scattering",
        "crest_glow", "fine_ripples", "wind_patches", "fine_ripple_size", "blur_share")),
    "foam": ("Foam", _keys("foam", "enabled", "coverage", "fade_time", "brightness", "wakes", "splashes", "air", "turbulence", "haze", "pattern_size",
                           "streaks", "softness")),
    "animation": ("Animation", _keys("shared", "time_scale", "start_frame", "time_offset")
                  + _keys("waves", "looping", "loop_duration") + ["ripples.pre_roll"]
                  + _keys("liquid", "duration", "fade_out")),
    "quality": ("Quality", _keys("shared", "quality", "preview_resolution", "final_resolution")
                + _keys("ripples", "resolution", "final_resolution")
                + _keys("liquid", "resolution", "final_resolution", "cache_limit")),
}
GROUP_OF = {key: group for group, (_, keys) in GROUPS.items() for key in keys}

BY_KEY = {p.key: p for p in PARAMETERS}
assert sorted(GROUP_OF) == sorted(BY_KEY), "every parameter needs exactly one group"

# A preset describes the water completely: what it does not name goes back to the BASE value. Mesh, seed and time
# are never changed. In the plugin's test scene, test_scene.arrange() also sets objects, sky, camera and extent.
_NEUTRAL = ("waves.spectrum", "waves.choppiness", "waves.height_scale", "waves.peak_enhancement",
            "waves.spreading_model", "waves.spreading_exponent", "ripples.enabled", "ripples.strength", "ripples.reflect_edges",
            "liquid.enabled", "liquid.pour", "liquid.flow_rate", "liquid.opening_size", "liquid.pour_tilt", "liquid.pour_heading",
            "liquid.pour_start", "liquid.pour_stop", "liquid.viscosity", "liquid.area_depth", "liquid.area_height",
            "liquid.edge_blend", "liquid.droplet_size", "liquid.surface_tension")
BASE = {p.key: p.default for p in PARAMETERS if p.part in ("look", "foam") or p.key in _NEUTRAL}
_LAKE = {"look.temperature": 15.0, "look.salinity": 0.0, "look.dissolved": 0.12, "look.turbidity": 0.008}
_SEA = {"look.temperature": 15.0, "look.salinity": 35.0, "look.dissolved": 0.02, "look.turbidity": 0.003,
        "look.particle_slope": 1.5}
_ROUGH_SEA = {**_SEA, "look.dissolved": 0.06, "look.turbidity": 0.015, "look.particle_slope": 1.0}
_COAST = {**_SEA, "look.dissolved": 0.25, "look.turbidity": 0.05, "look.particle_slope": 0.8}


# ARTISTIC, chosen by eye: less fine noise, a narrower spread and sharper crests than measured, so that the swell can
# be read; whitecaps cover more than [C08].
_READABLE = {"waves.spreading_model": "FIXED", "waves.choppiness": 1.3, "foam.softness": 0.9}


def _sea_state(wind, fetch, depth, choppiness=1.0):
    return {"waves.enabled": True, "waves.wind_speed": wind, "waves.fetch": fetch, "shared.depth": depth,
            "waves.choppiness": choppiness}


PRESETS = {name: (label, {**BASE, **values}) for name, (label, values) in {
    "still_water": ("Still water", {"waves.enabled": False, **_LAKE}),
    # Cox & Munk measured at sea; a sheltered lake is smoother. 0.12 and the height scale are ARTISTIC.
    # Less wind than 1.25 m/s leaves no visible waves on the coarser mesh of the preview quality.
    "calm_lake": ("Calm lake", {**_sea_state(1.25, 1.0, 6.0, 0.6), **_LAKE, "look.fine_ripples": 0.14, "look.wind_patches": 0.6,
                                "waves.height_scale": 0.6}),
    # ARTISTIC: less fine noise, a narrower spread and sharper crests than measured, so that the crest lines can be read.
    "breezy_lake": ("Breezy lake", {**_sea_state(7.0, 8.0, 6.0, 1.2), **_LAKE, "look.dissolved": 0.2,
                                    "look.turbidity": 0.02, "look.fine_ripples": 0.2, "look.wind_patches": 0.6,
                                    "waves.spreading_model": "FIXED", "waves.spreading_exponent": 12.0}),
    "coastal_sea": ("Coastal sea", {**_sea_state(11.0, 60.0, 12.0), **_COAST}),
    "open_ocean": ("Open ocean", {**_sea_state(13.0, 300.0, 200.0), **_SEA, **_READABLE, "waves.spreading_exponent": 16.0,
                                  "look.fine_ripples": 0.35, "look.crest_glow": 0.8, "foam.coverage": 3.0,
                                  "foam.fade_time": 4.3, "foam.streaks": 2.5, "foam.pattern_size": 0.8}),   # ARTISTIC cover, see stormy_ocean
    "stormy_coast": ("Stormy coast", {**_sea_state(20.0, 150.0, 12.0), **_COAST, "foam.pattern_size": 2.5}),
    # ARTISTIC: fine ripples, glow and foam look keep the big waves readable. 4 times the measured whitecap
    # cover stands for the old foam and streaks of a storm, which [C08] does not count and has no data for at 28 m/s.
    "stormy_ocean": ("Stormy ocean", {**_sea_state(28.0, 300.0, 200.0, 1.05), **_ROUGH_SEA, **_READABLE, "waves.choppiness": 1.25,
                                      "waves.spreading_exponent": 10.0, "look.fine_ripples": 0.45,
                                      "look.crest_glow": 0.8, "foam.pattern_size": 1.6, "foam.streaks": 2.5, "foam.coverage": 4.0,
                                      "foam.fade_time": 4.3}),
    "object_drop": ("Object dropped into still water", {
        # Almost still: waves of a few millimetres, ARTISTIC, break up the mirror image as on a real lake.
        **_sea_state(1.25, 1.0, 6.0, 0.6), "waves.height_scale": 0.25, "look.fine_ripples": 0.1,
        **_LAKE, "liquid.enabled": True, "liquid.pour": False,
        "liquid.surface_tension": 30.0,   # ARTISTIC: rounds off the facets of the solver's mesh, about one cell
        "liquid.area_depth": 1.8, "liquid.area_height": 2.2, "liquid.edge_blend": 1.0, "foam.pattern_size": 0.4, "foam.wakes": 0.0,
        "liquid.spray_amount": 3.0,   # ARTISTIC, like the next line: a splash of this size breaks into many drops
        "foam.air": 0.25, "foam.splashes": 0.1, "look.spray_whiteness": 0.1, "liquid.droplet_size": 5.0}),
    # A light breeze, because a perfect mirror turns the wake into hard bands. Ripple strength 2.5 is ARTISTIC: this
    # slender hull makes gentler waves than a real workboat. Both chosen by eye.
    "object_wake": ("Object moving through water", {
        **_sea_state(1.6, 1.0, 6.0, 0.6), **_LAKE, "waves.height_scale": 0.6,   # ARTISTIC, so the wake stands out
        "look.fine_ripples": 0.1, "ripples.strength": 2.5,
        "look.dissolved": 0.2, "look.turbidity": 0.02, "foam.wakes": 1.0, "foam.pattern_size": 0.5}),
    # A breath of wind, ARTISTIC: without it the pool is a perfect pane of glass and its floor looks dry.
    "pour_pool": ("Water poured into a pool", {
        **_sea_state(1.8, 1.0, 1.5, 0.6), "waves.height_scale": 0.5, "look.fine_ripples": 0.15, "liquid.enabled": True, "liquid.pour": True,
        "ripples.reflect_edges": True, "look.temperature": 26.0, "look.dissolved": 0.0, "look.turbidity": 0.001,
        "liquid.flow_rate": 20.0, "liquid.opening_size": 0.12, "liquid.area_depth": 0.8, "liquid.area_height": 1.2,
        "liquid.pour_tilt": 65.0, "liquid.pour_heading": 0.0, "liquid.spray_amount": 3.0,
        "foam.pattern_size": 0.08, "foam.wakes": 0.0, "foam.air": 0.12, "foam.splashes": 0.0, "foam.haze": 0.0, "look.spray_whiteness": 0.0,   # clear, so it reads as water
        "liquid.surface_tension": 30.0,   # ARTISTIC, as in object_drop
        "liquid.droplet_size": 1.5}),
}.items()}


class SettingsError(ValueError):
    """A parameter name, type or value that the plugin does not accept."""


def check(key, value):
    """Return the value in its proper type, or raise SettingsError with the reason."""
    p = BY_KEY.get(key)
    if p is None:
        raise SettingsError(f"Unknown parameter '{key}'. Call describe_parameters() for the list.")
    if p.kind == "enum":
        allowed = [c[0] for c in p.choices]
        if value not in allowed:
            raise SettingsError(f"{key} must be one of {allowed}, not {value!r}.")
        return value
    if p.kind == "bool":
        if not isinstance(value, bool):
            raise SettingsError(f"{key} must be true or false, not {value!r}.")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (p.kind == "int" and value != int(value)):
        raise SettingsError(f"{key} must be a {'whole ' if p.kind == 'int' else ''}number, not {value!r}.")
    if not p.low <= value <= p.high:
        raise SettingsError(f"{key} must be between {p.low} and {p.high} {p.unit}".rstrip() + f", not {value}.")
    return int(value) if p.kind == "int" else float(value)


def root(scene):
    return getattr(scene, ROOT)


def read(scene, key):
    part, name = key.split(".")
    return getattr(getattr(root(scene), part), name)


def write(scene, values):
    """Check everything first, then write everything, with one surface update at the end."""
    global _paused
    checked = {key: check(key, value) for key, value in values.items()}
    _paused = True
    try:
        for key, value in checked.items():
            part, name = key.split(".")
            setattr(getattr(root(scene), part), name, value)
    finally:
        _paused = False
    return checked


_paused = False


def _changed(group, _context):
    if not _paused:
        from . import surface
        surface.refresh(group.id_data)


def _property(p):
    label = p.label + (" *" if p.source == "artistic" else "")   # the panel explains the star
    common = {"name": f"{label} ({p.unit})" if p.unit else label,
              "description": p.help + (". Artistic control" if p.source == "artistic" else ""), "default": p.default, "update": _changed}
    if p.kind == "enum":
        return bpy.props.EnumProperty(items=p.choices, **common)
    if p.kind == "bool":
        return bpy.props.BoolProperty(**common)
    make = bpy.props.IntProperty if p.kind == "int" else bpy.props.FloatProperty
    if p.kind == "float":
        common["precision"] = 6 if 0 < p.default < 0.001 else 3
    return make(min=p.low, max=p.high, **common)


def _group(part):
    properties = {p.name: _property(p) for p in PARAMETERS if p.part == part}
    return type(f"RealisticWater_{part}", (bpy.types.PropertyGroup,), {"__annotations__": properties})


_groups = {part: _group(part) for part in PARTS}
_Root = type("RealisticWater_settings", (bpy.types.PropertyGroup,), {
    "__annotations__": {part: bpy.props.PointerProperty(type=group) for part, group in _groups.items()}})


def register():
    for group in (*_groups.values(), _Root):
        bpy.utils.register_class(group)
    setattr(bpy.types.Scene, ROOT, bpy.props.PointerProperty(type=_Root))


def unregister():
    delattr(bpy.types.Scene, ROOT)
    for group in (_Root, *reversed(_groups.values())):
        bpy.utils.unregister_class(group)
