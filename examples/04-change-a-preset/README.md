# Change a preset

Starts from the `open_ocean` preset, then raises the wind to 18 m/s, adds suspended and dissolved matter to the water, and doubles the foam coverage.

**Prompt for an agent**

> Show me an open ocean. Then make the water murkier, with 18 m/s wind and twice the foam coverage.

**Run it**

```bash
uv run python examples/04-change-a-preset/run.py
```

**Tool calls**

```text
water_create          {"project": "ocean", "overwrite": true}
water_apply_preset    {"project": "ocean", "preset": "open_ocean"}
water_set_parameters  {"project": "ocean", "values": {"shared.quality": "FINAL"}}
render_preview        {"project": "ocean", "file_name": "ocean_preset", "resolution_percent": 75, "samples": 64, "overwrite": true}
water_set_parameters  {"project": "ocean", "values": {"waves.wind_speed": 18.0, "look.turbidity": 0.15,
                                                      "look.dissolved": 0.8, "foam.coverage": 2.0}}
render_preview        {"project": "ocean", "file_name": "ocean_changed", "resolution_percent": 75, "samples": 64, "overwrite": true}
```

**Result**

| Preset | Changed |
|---|---|
| ![Render of a blue open sea](ocean_preset.jpg) | ![Render of a greener, choppier sea](ocean_changed.jpg) |

The water turns from blue to green and the surface gets choppier. The foam shows as thin white streaks and stays small at this picture size.

If one value in `water_set_parameters` is out of range, the server names the allowed range and changes nothing. The plugin also warns that wind above 15 m/s goes beyond the measured data.
