# JalSetu2 Synthetic Water Quality Dataset Documentation

> **IMPORTANT:** Every record in this directory has `source = "simulated"`.
> These files are **demonstration data only** and must never be represented as
> actual ESP32 hardware measurements or uploaded to the production Firebase device path.

## Overview
- **Date range (UTC):** `2026-11-23T00:00:00+00:00` to `2026-12-22T22:00:00+00:00` (30 days)
- **Sampling interval:** Every 2 hours
- **Total records:** 1775
- **Deterministic seed:** `42`
- **Checkpoints:** `water_source`, `tanker`, `underground_sump`, `overhead_tank`, `building_outlet`

## Records per Checkpoint
| Checkpoint | Records | Labeled Anomalies | TDS Avg (ppm) | Turbidity Avg (V) | Temp Avg (°C) |
|---|---:|---:|---:|---:|---:|
| `water_source` | 360 | 0 | 187.32 | 3.471 | 21.97 |
| `tanker` | 344 | 58 | 336.0 | 2.877 | 25.91 |
| `underground_sump` | 360 | 104 | 376.58 | 2.679 | 23.38 |
| `overhead_tank` | 351 | 104 | 424.48 | 2.47 | 27.88 |
| `building_outlet` | 360 | 104 | 460.92 | 2.319 | 26.4 |

## Scenarios Included
| Scenario | Days (0-indexed) | Records | Description |
|---|---|---:|---|
| `normal` | 0–9 | 600 | Stable baseline water-quality readings with mild diurnal temperature variation and natural sensor noise. |
| `gradual_deterioration` | 10–16 | 420 | Progressive TDS increase and turbidity voltage drop across downstream storage stages (tanker -> building_outlet). |
| `sudden_deterioration` | 17–19 | 180 | Abrupt contamination-like disturbance (sharp TDS rise and turbidity voltage drop) starting at tanker and propagating downstream. |
| `recovery` | 20–23 | 240 | Gradual return toward baseline following a simulated maintenance/cleaning and flushing event. |
| `sensor_failure` | 24–25 | 95 | Simulated device disconnection and missing readings (dropped records) on tanker and overhead_tank. |
| `checkpoint_comparison` | 26–29 | 240 | Steady operation highlighting distinct baseline quality profiles across all five checkpoints. |

## Key Assumptions & Limitations
- **No fabricated NTU calibration:** `turbidity_ntu` is intentionally `null` because no calibrated voltage-to-NTU curve exists for the hardware module.
- **Lower turbidity voltage = cloudier water:** Following typical analog turbidity module behavior.
- **Chronological train/test split:** Days 0–9 (`normal`) serve as the clean baseline training split for Isolation Forest; Days 10–29 are used for out-of-time evaluation to prevent data leakage.
- **Synthetic evaluation ≠ real-world accuracy:** Metrics computed on these simulated scenarios verify pipeline behavior only, not field sensor performance.
