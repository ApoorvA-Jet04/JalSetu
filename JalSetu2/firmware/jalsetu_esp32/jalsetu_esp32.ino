/*
 * JalSetu2 ESP32 USB Serial Sensor Sketch
 *
 * Fixed pins (do not change — see PROJECT_RULES.md):
 *   TDS sensor:       GPIO34
 *   Turbidity sensor: GPIO35
 *   DS18B20 probe:    GPIO4
 *
 * Required Arduino libraries (Library Manager):
 *   - OneWire (by Paul Stoffregen)
 *   - DallasTemperature (by Miles Burton)
 *
 * Output format (115200 baud):
 *   JS {"device_id":"esp32-1","tds_ppm":215.4,"turbidity_v":2.85,"temperature_c":24.6}
 *
 * Notes:
 *   - "checkpoint" is omitted on purpose so you can switch checkpoints from
 *     the Dashboard without re-flashing the ESP32.
 *   - Turbidity is sent as raw voltage (V), uncalibrated.
 *   - ESP32 ADC pins are 3.3V max. If your turbidity module outputs up to 5V,
 *     use a resistor voltage divider before connecting to GPIO35.
 *   - Debug lines do NOT start with "JS " so tools/serial_bridge.py ignores them.
 */

#include <OneWire.h>
#include <DallasTemperature.h>

// Fixed pin assignments
const int TDS_PIN = 34;
const int TURBIDITY_PIN = 35;
const int ONE_WIRE_BUS = 4;

const char* DEVICE_ID = "esp32-1";
const unsigned long SAMPLE_INTERVAL_MS = 5000;
const float ADC_VREF = 3.3;
const float ADC_MAX = 4095.0;
const int NUM_SAMPLES = 20;

// Change this calibration factor after checking against a known TDS buffer solution.
const float TDS_CALIBRATION_FACTOR = 1.0;

// If you use a voltage divider on the turbidity pin (e.g. 5V -> 3.3V), set its multiplier here.
// Leave at 1.0 when reading the pin voltage directly.
const float TURBIDITY_VOLTAGE_SCALE = 1.0;

OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature tempSensor(&oneWire);

unsigned long lastSendMs = 0;

float readAveragedVoltage(int pin) {
  long sum = 0;
  for (int i = 0; i < NUM_SAMPLES; i++) {
    sum += analogRead(pin);
    delay(10);
  }
  float avgRaw = sum / (float)NUM_SAMPLES;
  return (avgRaw / ADC_MAX) * ADC_VREF;
}

float computeTdsPpm(float tdsVoltage, float tempC) {
  // Temperature compensation formula (reference 25 C)
  float compCoeff = 1.0 + 0.02 * (tempC - 25.0);
  float compVoltage = tdsVoltage / compCoeff;
  float tds = (133.42 * compVoltage * compVoltage * compVoltage
               - 255.86 * compVoltage * compVoltage
               + 857.39 * compVoltage) * 0.5;
  if (tds < 0.0) {
    tds = 0.0;
  }
  return tds * TDS_CALIBRATION_FACTOR;
}

void setup() {
  Serial.begin(115200);
  delay(500);

  analogReadResolution(12);
  tempSensor.begin();

  Serial.println("JalSetu2 ESP32 ready (USB serial 115200 baud)");
  Serial.println("Pins: TDS=GPIO34, Turbidity=GPIO35, DS18B20=GPIO4");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSendMs < SAMPLE_INTERVAL_MS) {
    return;
  }
  lastSendMs = now;

  // Read DS18B20 temperature probe
  tempSensor.requestTemperatures();
  float tempC = tempSensor.getTempCByIndex(0);

  if (tempC == DEVICE_DISCONNECTED_C || isnan(tempC) || tempC < -10.0 || tempC > 85.0) {
    // Debug line (no "JS " prefix) so the bridge ignores invalid sensor reads.
    Serial.print("SKIP: invalid DS18B20 temperature reading: ");
    Serial.println(tempC);
    return;
  }

  float tdsVoltage = readAveragedVoltage(TDS_PIN);
  float tdsPpm = computeTdsPpm(tdsVoltage, tempC);
  float turbidityV = readAveragedVoltage(TURBIDITY_PIN) * TURBIDITY_VOLTAGE_SCALE;

  // Print one valid JSON line with the required "JS " prefix
  Serial.print("JS {\"device_id\":\"");
  Serial.print(DEVICE_ID);
  Serial.print("\",\"tds_ppm\":");
  Serial.print(tdsPpm, 2);
  Serial.print(",\"turbidity_v\":");
  Serial.print(turbidityV, 3);
  Serial.print(",\"temperature_c\":");
  Serial.print(tempC, 2);
  Serial.println("}");
}
