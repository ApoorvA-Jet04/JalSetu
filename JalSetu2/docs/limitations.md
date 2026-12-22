# JalSetu2 Limitations

Please keep these limitations in mind when reading or presenting data from JalSetu2:

1. **No login or authentication:**
   This version is intended for a trusted **local network only**. Names such as `reported_by`, `assigned_to`, and `performed_by` are entered as free text.

2. **One probe moves between checkpoints (readings are not simultaneous):**
   Because a single ESP32 sensor setup is moved from `water_source` to `tanker`, `underground_sump`, `overhead_tank`, and `building_outlet`, readings at different checkpoints are taken at different times. WaterPassport always displays the timestamps of both compared readings for this reason.

3. **Turbidity is uncalibrated:**
   The turbidity card and charts show raw sensor voltage (`V`), not calibrated NTU values. Voltage readings are explicitly labelled **`uncalibrated`**.

4. **Thresholds are placeholders:**
   Default watch and inspect limits are labelled **`"placeholder: verify against IS 10500 and your sensor calibration"`**. They are not certified drinking-water standards and must be verified before real-world decisions.

5. **Neutral status wording only:**
   This app does not declare water "safe", "unsafe", or "contaminated". It only reports `"Within configured limits"`, `"Watch"`, or `"Outside configured limits; inspect"` (and `"Significant variation between X and Y; inspect and repeat the reading"` for checkpoint comparisons).

6. **AI anomaly detection is not a contamination test:**
   The Isolation Forest model needs at least `AI_MIN_READINGS` (default `200`) real `esp32` readings per checkpoint before it can train. Every AI alert is labelled `"AI anomaly score: unusual compared with learned normal; not a contamination test"`.

7. **ESP32 hardware integration is not yet verified:**
   The USB serial bridge (`tools/serial_bridge.py`) has unit tests for `parse_line()`, and the backend has API tests, **but no real reading from physical ESP32 hardware has been received and shown on the dashboard yet.**
