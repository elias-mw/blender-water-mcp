# Pour into a pool

Water pours from a spout into a pool. This needs a liquid simulation, which the server runs as a job.

**Prompt for an agent**

> Pour water into a pool. Simulate it in preview quality and show me a picture when it is finished.

**Run it**

```bash
uv run python examples/03-pour-into-pool/run.py
```

**Tool calls**

```text
water_create            {"project": "pour", "overwrite": true}
water_apply_preset      {"project": "pour", "preset": "pour_pool"}
water_start_simulation  {"project": "pour", "quality": "PREVIEW"}
job_status              {"job_id": "..."}        repeated until "finished"
render_preview          {"project": "pour", "file_name": "pour_into_pool", "resolution_percent": 75, "samples": 64, "overwrite": true}
```

**Result**

![Render of water pouring from a spout into a tiled pool](pour_into_pool.jpg)

This is Preview quality. `"quality": "FINAL"` uses cells half as wide and takes far longer. The amount of poured water is not accurate; see [Accuracy](../../docs/accuracy.md#pouring-and-splashing).
