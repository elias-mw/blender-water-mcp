# Parameters

The plugin has 97 parameters. Set them in the **Water** tab in Blender, with the MCP tool `water_set_parameters`, or in Python:

```python
from bl_ext.user_default.realistic_water import api
api.set_settings({"waves.wind_speed": 9, "shared.depth": 20})
```

The last column names the paper behind a parameter. *Artistic* marks a control for the look that is not a measured quantity. *Technical* marks settings such as resolution or position. The full references are in [research.md](research.md).

### Shared (13)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `shared.surface_size` | m | 1 to 5000 | 60 | Side length of the square water surface | Technical |
| `shared.distant_size` | m | 0 to 20000 | 0 | Side length of a coarser sheet around the surface that carries the water to the horizon. 0 or less than the surface size: none | Technical |
| `shared.water_level` | m | -1000 to 1000 | 0 | Height of the still water surface | Technical |
| `shared.depth` | m | 0.05 to 5000 | 6 | Depth used by the wave formulas. A sloping floor is treated as flat at this depth | Bouws et al. 1985 |
| `shared.quality` | – | PREVIEW, FINAL | PREVIEW | Switches mesh detail. The large waves stay the same | Technical |
| `shared.preview_resolution` | cells | 16 to 512 | 192 | Mesh cells per side in preview quality | Technical |
| `shared.final_resolution` | cells | 32 to 2048 | 640 | Mesh cells per side in final quality | Technical |
| `shared.time_scale` | x | 0 to 10 | 1 | 1 is real time, below 1 is slow motion | Artistic |
| `shared.start_frame` | frame | -100000 to 1000000 | 1 | Frame at which the water clock starts and ripples begin. Independent of the render range | Technical |
| `shared.time_offset` | s | -10000 to 10000 | 0 | Water time at the water start frame | Technical |
| `shared.gravity` | m/s² | 0.1 to 30 | 9.81 | Gravitational acceleration | physical constant |
| `shared.surface_tension` | N/m | 0 to 0.5 | 0.073 | Matters for ripples shorter than a few centimetres | Closa, Chepelianskii & Raphaël 2010 |
| `shared.density` | kg/m³ | 500 to 2000 | 1000 | Mass of one cubic metre of water | Closa, Chepelianskii & Raphaël 2010 |

### Wind waves (16)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `waves.enabled` | – | on, off | on | Switch the wind waves on or off | Technical |
| `waves.spectrum` | – | JONSWAP, PIERSON_MOSKOWITZ, SINGLE | JONSWAP | How energy is shared between wavelengths | Hasselmann et al. 1973; Pierson & Moskowitz 1964 |
| `waves.wind_speed` | m/s | 0 to 40 | 7 | Mean wind 10 m above the water. Field data end near 15 m/s | Hasselmann et al. 1973 |
| `waves.wind_direction` | ° | 0 to 360 | 20 | Direction the waves travel towards, anticlockwise from +X | Hasselmann, Dunckel & Ewing 1980 |
| `waves.fetch` | km | 0.05 to 2000 | 20 | Distance of open water the wind has blown across | Hasselmann et al. 1973 |
| `waves.peak_enhancement` | – | 1 to 7 | 3.3 | Higher values give more regular waves. JONSWAP mean is 3.3 | Hasselmann et al. 1973 |
| `waves.spreading_model` | – | WIND, FIXED | WIND | How far waves fan out around the wind direction | Hasselmann, Dunckel & Ewing 1980 |
| `waves.spreading_exponent` | – | 0 to 100 | 8 | Fixed spread only: high is long-crested, low is confused | Hasselmann, Dunckel & Ewing 1980 |
| `waves.choppiness` | – | 0 to 2 | 1 | Sharpens crests by moving points sideways. 1 follows deep-water theory; high values fold | Tessendorf 2004 |
| `waves.height_scale` | x | 0 to 5 | 1 | 1 is the physical wave height | Artistic |
| `waves.seed` | – | 0 to 1000000 | 1 | Another number gives another sea | Technical |
| `waves.looping` | – | on, off | off | Repeat seamlessly. Wave periods shift slightly to fit the loop | Tessendorf 2004 |
| `waves.loop_duration` | s | 1 to 600 | 10 | Length of one loop. Longer loops change the periods less | Tessendorf 2004 |
| `waves.tile_size` | m | 0 to 20000 | 0 | Distance after which the wave pattern repeats. 0 chooses 12 peak wavelengths | Technical |
| `waves.single_wavelength` | m | 0.01 to 1000 | 10 | Single wave only: crest to crest | Tessendorf 2004 |
| `waves.single_height` | m | 0 to 20 | 0.3 | Single wave only: trough to crest | Tessendorf 2004 |

### Object ripples and wakes (15)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `ripples.enabled` | – | on, off | on | Switch object ripples and wakes on or off | Technical |
| `ripples.strength` | x | 0 to 5 | 1 | Height of all ripples. 1 follows the water volume each object displaces | Artistic |
| `ripples.damping` | 1/s | 0 to 5 | 0.1 | How fast ripples fade. At 0.1 a ripple keeps 37 % of its height after 10 s | Artistic |
| `ripples.viscosity` | m²/s | 0 to 0.01 | 1e-06 | Natural fading, strongest for the smallest ripples. Water at 20 °C is 0.000001 | Jeschke & Wojtan 2017 |
| `ripples.smallest_ripple` | m | 0.002 to 10 | 0.1 | Shorter ripples are left out. The grid needs 4 cells for each ripple, so resolution can set a higher limit | Technical |
| `ripples.use_surface_tension` | – | on, off | on | Makes ripples shorter than about 5 cm travel faster. No visible effect on larger ones | Tessendorf 2017 |
| `ripples.area_size` | m | 0.1 to 1000 | 40 | Side length of the square in which ripples are calculated | Technical |
| `ripples.area_x` | m | -100000 to 100000 | 0 | Centre of the ripple area along world X | Technical |
| `ripples.area_y` | m | -100000 to 100000 | 0 | Centre of the ripple area along world Y | Technical |
| `ripples.resolution` | cells | 32 to 1024 | 256 | Ripple cells per side in preview quality | Technical |
| `ripples.final_resolution` | cells | 32 to 2048 | 640 | Ripple cells per side in final quality | Technical |
| `ripples.reflect_objects` | – | on, off | off | Ripples bounce off objects marked Reflects ripples | Tessendorf 2014 |
| `ripples.reflect_edges` | – | on, off | off | The edges of the ripple area act as walls, as in a pool. Off: ripples leave the area | derived for this plugin |
| `ripples.edge_width` | share of area | 0.02 to 0.45 | 0.15 | Width of the zone in which ripples die out before the edge. Not used when the edges reflect | derived for this plugin |
| `ripples.pre_roll` | s | 0 to 120 | 0 | Calculate this long before the first frame, so a moving object already has its wake | Technical |

### Pouring and splashing (28)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `liquid.enabled` | – | on, off | off | Show pouring and splashing water. It has to be simulated first | Technical |
| `liquid.area_size` | m | 0.2 to 20 | 5 | Side of the square box in which detailed liquid is simulated. A smaller box gives finer water | Technical |
| `liquid.area_x` | m | -100000 to 100000 | 0 | Centre of the liquid box along world X | Technical |
| `liquid.area_y` | m | -100000 to 100000 | 0 | Centre of the liquid box along world Y | Technical |
| `liquid.area_depth` | m | 0.05 to 20 | 1.2 | How far the box reaches below the water. Never deeper than the water depth | Technical |
| `liquid.area_height` | m | 0.1 to 20 | 2 | How far the box reaches above the water. The pouring point must lie inside | Technical |
| `liquid.resolution` | cells | 16 to 256 | 80 | Solver cells along the longest side of the box in preview quality | Technical |
| `liquid.final_resolution` | cells | 16 to 512 | 160 | Solver cells along the longest side in final quality. Twice as many take about 10 times as long | Technical |
| `liquid.duration` | s | 0.1 to 60 | 4 | Length of the simulation from the water start frame | Technical |
| `liquid.pour` | – | on, off | on | Water flows from the pouring point | Technical |
| `liquid.flow_rate` | L/s | 0.001 to 5000 | 30 | Water poured each second. With the opening it sets the speed. A garden hose gives about 0.3 | MIT 18.357 Fluid Jets |
| `liquid.opening_size` | m | 0.005 to 5 | 0.2 | Diameter of the round opening. It should be at least 4 solver cells wide | MIT 18.357 Fluid Jets |
| `liquid.pour_tilt` | ° | 0 to 180 | 0 | Direction of the stream: 0 straight down, 90 level, 180 straight up | Technical |
| `liquid.pour_heading` | ° | 0 to 360 | 0 | Compass direction of a tilted stream, anticlockwise from +X | Technical |
| `liquid.pour_start` | s | 0 to 60 | 0 | Seconds after the water start frame at which the pouring starts | Technical |
| `liquid.pour_stop` | s | 0 to 60 | 3 | Seconds after the water start frame at which the pouring stops | Technical |
| `liquid.viscosity` | m²/s | 0 to 1 | 1.002e-06 | Thickness of the liquid. Water is 0.000001, oil about 0.0001, honey about 0.01 | Blender manual, water at 20 °C |
| `liquid.surface_tension` | x | 0 to 1000 | 1 | Multiplies the shared surface tension for the liquid. It rounds off small detail. 1 is real, and invisible at cells of centimetres; hundreds give slightly rounder water | Tessendorf 2017, derived |
| `liquid.method` | – | FLIP, APIC | FLIP | How Blender's solver moves the water | Ferstl et al. 2016 |
| `liquid.flip_ratio` | – | 0 to 1 | 0.97 | Higher is livelier, lower is calmer. The paper uses 0.95. No effect with APIC | Ferstl et al. 2016, eq. 1 |
| `liquid.spray_amount` | x | 0 to 10 | 1 | Number of spray, foam and bubble particles. 0 switches them off | Ihmsen et al. 2012 |
| `liquid.foam_lifetime` | s | 0.05 to 60 | 4.3 | Mean life of spray, foam and bubbles. 4.3 s is the mean decay time of breaking-wave foam at sea | Callaghan et al. 2013 |
| `liquid.droplet_size` | mm | 0.5 to 200 | 12 | Mean diameter at which spray, foam and bubbles are drawn | Artistic |
| `liquid.edge_blend` | m | 0.05 to 5 | 0.7 | Width of the band in which the liquid passes into the wave surface | Wang et al. 2026 |
| `liquid.makes_ripples` | – | on, off | on | The liquid moves the ripples around it, so rings leave the box | Wang et al. 2026 |
| `liquid.ripple_pull` | 1/s | 0 to 200 | 10 | How firmly ripples follow the liquid inside the box | Wang et al. 2026 |
| `liquid.fade_out` | s | 0 to 30 | 1 | The liquid settles into the wave surface during the last part of the simulation | Artistic |
| `liquid.cache_limit` | GB | 0.01 to 500 | 4 | A simulation stops when the plugin's own files reach this size | Technical |

### Colour and clarity (13)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `look.temperature` | °C | 1 to 30 | 15 | Sets the refractive index together with the salinity. The effect is small | Quan & Fry 1995 |
| `look.salinity` | g/kg | 0 to 35 | 0 | 0 is fresh water, 35 the open sea. Sets the refractive index: 1.333 to 1.340 | Quan & Fry 1995 |
| `look.dissolved` | 1/m | 0 to 20 | 0.1 | Light absorbed at 440 nm by dissolved plant matter. It takes blue away: 0.02 open sea, 0.3 lake, 5 bog | Jerlov 1968 |
| `look.turbidity` | 1/m | 0 to 5 | 0.005 | Backscatter by particles at 550 nm. 0.002 clear sea, 0.02 coast, 0.2 muddy | Lee, Carder & Arnone 2002 |
| `look.particle_slope` | – | 0 to 3 | 1 | 0: coarse silt scatters all colours alike. 2: fine particles scatter blue more | Lee, Carder & Arnone 2002 |
| `look.absorption` | x | 0 to 20 | 1 | Multiplies the measured absorption (Pope & Fry 1997). 1 is physical, higher looks deeper | Artistic |
| `look.scattering` | x | 0 to 10 | 1 | Brightness of the light that comes back out of the water. 1 is physical | Artistic |
| `look.crest_glow` | x | 0 to 5 | 0.3 | Sunlight shining through sharp wave crests | Artistic |
| `look.fine_ripples` | x | 0 to 3 | 1 | Slopes too small for the mesh, as wind makes them. 1 follows the measurements, 0 is smooth | Cox & Munk 1954 |
| `look.wind_patches` | – | 0 to 1 | 0 | Smooth and rippled areas of some ten metres, as gusts leave them on a lake. 0 is the same everywhere | Artistic |
| `look.fine_ripple_size` | m | 0.005 to 2 | 0.05 | Size of the finest ripples drawn | Artistic |
| `look.blur_share` | – | 0 to 1 | 0.02 | Part of the fine ripples drawn as blurred reflection instead of ripples. Raise it for distant water | Artistic |
| `look.spray_whiteness` | – | 0 to 1 | 0.6 | 0: spray droplets are clear water. 1: white, like a dense mist of drops | Artistic |

### Foam (12)

| Key | Unit | Range | Default | What it does | Source |
|---|---|---|---|---|---|
| `foam.enabled` | – | on, off | on | Switch foam on the water on or off | Technical |
| `foam.coverage` | x | 0 to 20 | 1 | Multiplies the sea area covered by whitecaps at this wind (Callaghan et al. 2008). 1 is physical | Artistic |
| `foam.fade_time` | s | 0.2 to 60 | 4.3 | Time in which a patch of foam shrinks to 37 %. 4.3 s is the mean measured at sea | Callaghan 2013 |
| `foam.brightness` | – | 0 to 1 | 0.55 | Share of light reflected by fresh, dense foam. Measured: 0.55 | Koepke 1984 |
| `foam.wakes` | x | 0 to 5 | 1 | White water where ripples and wakes are steeper than breaking waves | Artistic |
| `foam.splashes` | x | 0 to 20 | 1 | White water where the simulated foam and bubbles lie | Artistic |
| `foam.air` | – | 0 to 1 | 0.6 | Whitens and roughens falling water, but only where it is fast and turbulent enough to take in air. 0: always clear | Artistic |
| `foam.turbulence` | – | 0.001 to 0.5 | 0.04 | Turbulent speed as a share of the stream's speed. It sets how fast water must fall to take in air: at 0.04, 6.9 m/s in the air and 0.9 m/s where it lands. A long pipe has about 0.04 | Ervine & Falvey 1987, Cummings & Chanson 1999 |
| `foam.haze` | – | 0 to 1 | 0.5 | Pale glow of bubbles in the water below and around foam. It ties the foam to the water. 0 switches it off | Artistic |
| `foam.pattern_size` | m | 0.02 to 50 | 1.2 | Size of the patches and holes in the foam | Artistic |
| `foam.streaks` | x | 1 to 10 | 1.6 | Stretches the foam pattern along the wind | Artistic |
| `foam.softness` | – | 0.01 to 2 | 0.35 | Low: crisp edges. High: thin, milky foam | Artistic |
