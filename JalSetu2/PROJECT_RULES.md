# PROJECT_RULES.md

These rules govern everything built in **JalSetu2**.

## 1. Tech Stack & No-Cloud Rule
- **Frontend:** React + TypeScript + Vite, plain CSS.
- **Backend:** Python FastAPI + SQLite (via SQLAlchemy).
- **Forbidden:** No Firebase, paid APIs, cloud services, or third-party API keys.

## 2. Data Integrity & Labeling
- Never create fake readings that look real.
- Any test or simulated data **must** carry `source="test"` or `source="simulated"`.
- Test/simulated data **must** show a visible badge in the UI.
- Test/simulated data **must** be excluded from AI training and from the sensor connection status.

## 3. Transport & ESP32 Verification
- **Transport:** USB serial is the transport for now. Wi-Fi/HTTP is optional later.
- The serial bridge (`tools/serial_bridge.py`) must **never invent or modify readings**.
- Never claim the ESP32 integration works until a real reading has been received and displayed on the dashboard.
- Always show the evidence (actual received payload / timestamp / dashboard output).

## 4. Water-Quality Wording
- Never write that water is **"safe"**, **"unsafe"**, or **"contaminated"**.
- Use only these status phrases:
  - `"within configured limits"`
  - `"watch"`
  - `"outside configured limits; inspect and arrange a lab test"`

## 5. Testing Honesty
- Never claim tests passed unless you actually ran them and show the real output.

## 6. Fixed ESP32 Pins
- Never change the ESP32 pin assignments:
  - **TDS:** `GPIO34`
  - **Turbidity:** `GPIO35`
  - **DS18B20:** `GPIO4`

## 7. Simplicity & Scope
- Keep files small and focused.
- Explain each file in `README.md` in simple words.
- No login in this version (local network only).
