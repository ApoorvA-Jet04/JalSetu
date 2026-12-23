#include <OneWire.h>
#include <DallasTemperature.h>

// Sensor pins (DO NOT CHANGE)
#define TDS_PIN 32
#define TURBIDITY_PIN 35
#define TEMP_PIN 4

// Device details
const char* DEVICE_ID = "esp32-1";

const float TDS_CALIBRATION_FACTOR = 1.0;
const float TURBIDITY_VOLTAGE_SCALE = 1.0;

// ADC settings
#define ADC_SAMPLES 20

// Temperature sensor
OneWire oneWire(TEMP_PIN);
DallasTemperature tempSensor(&oneWire);

// Calculate TDS in ppm
float computeTdsPpm(float voltage, float tempC) {

  float compensationCoefficient =
      1.0 + 0.02 * (tempC - 25.0);

  float compensationVoltage =
      voltage / compensationCoefficient;

  float tds =
      (133.42 * compensationVoltage *
       compensationVoltage * compensationVoltage
       - 255.86 * compensationVoltage *
       compensationVoltage
       + 857.39 * compensationVoltage) * 0.5;

  if (tds < 0.0) {
    tds = 0.0;
  }

  return tds * TDS_CALIBRATION_FACTOR;
}

// Read average raw ADC value
int readAverageRaw(int pin) {

  unsigned long total = 0;

  for (int i = 0; i < ADC_SAMPLES; i++) {
    total += analogRead(pin);
    delay(5);
  }

  return total / ADC_SAMPLES;
}

// Read average calibrated voltage in volts
float readAverageVoltage(int pin) {

  unsigned long total = 0;

  for (int i = 0; i < ADC_SAMPLES; i++) {
    total += analogReadMilliVolts(pin);
    delay(5);
  }

  return (total / (float)ADC_SAMPLES) / 1000.0;
}

void setup() {

  Serial.begin(115200);

  analogReadResolution(12);

  // Set ADC attenuation for ESP32
  analogSetPinAttenuation(TDS_PIN, ADC_11db);
  analogSetPinAttenuation(TURBIDITY_PIN, ADC_11db);

  pinMode(TDS_PIN, INPUT);
  pinMode(TURBIDITY_PIN, INPUT);

  tempSensor.begin();

  Serial.println("================================");
  Serial.println("          JALSETU 2.0");
  Serial.println("    WATER QUALITY MONITORING");
  Serial.println("================================");

  Serial.println("TDS Sensor: GPIO32");
  Serial.println("Turbidity Sensor: GPIO35");
  Serial.println("Temperature Sensor: GPIO4");

  Serial.println("Sensor initialization completed.");
}

void loop() {

  // 1. Read TDS sensor
  int tdsRaw = readAverageRaw(TDS_PIN);
  float tdsVoltage = readAverageVoltage(TDS_PIN);

  // 2. Read turbidity sensor
  int turbidityRaw = readAverageRaw(TURBIDITY_PIN);
  float turbidityV =
      readAverageVoltage(TURBIDITY_PIN)
      * TURBIDITY_VOLTAGE_SCALE;

  // 3. Read temperature sensor
  tempSensor.requestTemperatures();

  float temperature =
      tempSensor.getTempCByIndex(0);

  bool tempValid =
      temperature != DEVICE_DISCONNECTED_C &&
      !isnan(temperature) &&
      temperature >= -10.0 &&
      temperature <= 85.0;

  // Use 25 C as fallback for TDS compensation
  float tempForTDS = tempValid ? temperature : 25.0;

  // 4. Calculate TDS
  float tdsPpm =
      computeTdsPpm(tdsVoltage, tempForTDS);

  // 5. Display sensor readings
  Serial.println();
  Serial.println("======= WATER QUALITY =======");

  Serial.print("TDS Raw Value: ");
  Serial.println(tdsRaw);

  Serial.print("TDS Voltage: ");
  Serial.print(tdsVoltage, 4);
  Serial.println(" V");

  Serial.print("TDS Value: ");
  Serial.print(tdsPpm, 2);
  Serial.println(" ppm");

  Serial.println("-----------------------------");

  Serial.print("Turbidity Raw Value: ");
  Serial.println(turbidityRaw);

  Serial.print("Turbidity Voltage: ");
  Serial.print(turbidityV, 4);
  Serial.println(" V");

  Serial.println("-----------------------------");

  Serial.print("Temperature: ");

  if (tempValid) {
    Serial.print(temperature, 2);
    Serial.println(" C");
  } else {
    Serial.println("Sensor not detected");
  }

  Serial.println("-----------------------------");

  // 6. JSON output for serial bridge
  Serial.print("JS {\"device_id\":\"");
  Serial.print(DEVICE_ID);

  Serial.print("\",\"tds_raw\":");
  Serial.print(tdsRaw);

  Serial.print(",\"tds_voltage_v\":");
  Serial.print(tdsVoltage, 4);

  Serial.print(",\"tds_ppm\":");
  Serial.print(tdsPpm, 2);

  Serial.print(",\"turbidity_raw\":");
  Serial.print(turbidityRaw);

  Serial.print(",\"turbidity_v\":");
  Serial.print(turbidityV, 4);

  Serial.print(",\"turbidity_ntu\":null");

  Serial.print(",\"temperature_c\":");

  if (tempValid) {
    Serial.print(temperature, 2);
  } else {
    Serial.print("null");
  }

  Serial.println("}");

  Serial.println("=============================");

  delay(1000);
}