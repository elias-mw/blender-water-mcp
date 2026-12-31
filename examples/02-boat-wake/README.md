# Boat wake

A boat crosses calm water and draws a wake. The `object_wake` preset sets the boat's path and the camera. The example then makes the wake 1.5 times as strong as the displaced water would, adds more white water (`foam.wakes`) and switches to Final quality, so that it reads well in the picture.

**Prompt for an agent**

> Show me a boat with a wake on calm water, and make the wake a little stronger and whiter than normal. Use final quality.

**Run it**

```bash
uv run python examples/02-boat-wake/run.py
```

**Tool calls**

```text
water_create          {"project": "wake", "overwrite": true}
water_apply_preset    {"project": "wake", "preset": "object_wake"}
water_set_object      {"project": "wake", "object_name": "Water_Boat", "makes_ripples": true, "strength": 1.5}
water_set_parameters  {"project": "wake", "values": {"shared.quality": "FINAL", "foam.wakes": 3.0}}
render_preview        {"project": "wake", "file_name": "boat_wake", "resolution_percent": 75, "samples": 64, "overwrite": true}
```

**Result**

![Render of a simple boat with a wake on calm water](boat_wake.jpg)

## Your own path

An object that stands still makes no ripples. `water_set_object` can give it a path, with places in metres:

```text
water_set_object    {"project": "wake", "object_name": "Water_Boat", "makes_ripples": true,
                     "motion": [{"frame": 1, "location": [-9.0, 0.0, 0.1]}, {"frame": 120, "location": [6.0, 0.0, 0.1]}]}
```

For other objects, call `list_objects` to see their names. Wind hides ripples: above about 4 m/s they are hardly visible.
