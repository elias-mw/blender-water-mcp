# Calm to windy lake

The same lake and camera, first with the `calm_lake` preset and then in a 12 m/s wind that blows over 20 km of open water.

**Prompt for an agent**

> Create a calm lake and show me a picture. Then raise the wind to 12 m/s over 20 km of open water and show me the same view.

**Run it**

```bash
uv run python examples/01-calm-to-windy-lake/run.py
```

**Tool calls**

```text
water_create          {"project": "lake", "overwrite": true}
water_apply_preset    {"project": "lake", "preset": "calm_lake"}
render_preview        {"project": "lake", "file_name": "lake_calm", "resolution_percent": 75, "samples": 64, "overwrite": true}
water_set_parameters  {"project": "lake", "values": {"waves.wind_speed": 12.0, "waves.fetch": 20.0}}
render_preview        {"project": "lake", "file_name": "lake_windy", "resolution_percent": 75, "samples": 64, "overwrite": true}
```

**Result**

| Calm | Windy |
|---|---|
| ![Render of a smooth lake in front of a wooded hill](lake_calm.jpg) | ![Render of the same lake with waves](lake_windy.jpg) |

The height of the waves follows from the wind speed, the distance over which the wind blows (`waves.fetch`, in km) and the depth. All of them are in the [parameter reference](../../docs/parameters.md).
