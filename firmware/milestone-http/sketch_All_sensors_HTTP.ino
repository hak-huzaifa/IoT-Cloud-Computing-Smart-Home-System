#include <WiFi.h>
#include <ArduinoJson.h>
#include <math.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <SPI.h>
#include <HTTPClient.h>
#include <WiFiClient.h>

// WiFi credentials
const char* ssid = "HAK's Kingdom";
const char* password = "helloworld";

// EC2 Instance Configuration
const char* EC2_SERVER = "3.107.237.19";  // Your EC2 public IP
const int EC2_PORT = 3000;
const char* EC2_ENDPOINT = "/api/sensor-data";

// === ESP32: All Sensors Integration ===

// --- IR Sensor + RGB LED ---
#define IR_SENSOR_PIN 21
#define RED_PIN   25
#define GREEN_PIN 26
#define BLUE_PIN  27

// --- LDR + LED ---
#define LDR_PIN 34
#define LED_PIN 2

// --- BME280 Sensor (I2C) ---
#define BME_SDA 33
#define BME_SCL 32

// --- ADXL345 Accelerometer (SPI) ---
#define SPI_MOSI 23
#define SPI_MISO 19
#define SPI_SCK 18
#define ADXL345_CS 5

// ADXL345 Register Addresses
#define ADXL345_REG_DEVID 0x00
#define ADXL345_REG_POWER_CTL 0x2D
#define ADXL345_REG_DATA_FORMAT 0x31
#define ADXL345_REG_DATAX0 0x32
#define ADXL345_REG_DATAX1 0x33
#define ADXL345_REG_DATAY0 0x34
#define ADXL345_REG_DATAY1 0x35
#define ADXL345_REG_DATAZ0 0x36
#define ADXL345_REG_DATAZ1 0x37

// ADXL345 Constants
#define ADXL345_ID 0xE5
#define ADXL345_RANGE_2G 0x00

// Sensor parameters
int lightThreshold = 1000;
float LDR_RESISTANCE = 10000.0;
float VOLTAGE_SUPPLY = 3.3;

// Sensor objects
Adafruit_BME280 bme;
bool adxl345Initialized = false;
float accelRange = 2.0;

// HTTP objects
WiFiClient client;
HTTPClient http;

unsigned long lastSendTime = 0;
#define SEND_INTERVAL 5000  // 5 seconds

// Global variables to track payload statistics
unsigned long totalPayloadSize = 0;
unsigned int payloadCount = 0;
unsigned long totalProcessingTime = 0;

void setup() {
  Serial.begin(115200);

  // Initialize all sensors first
  initializeSensors();

  // Initialize WiFi
  initializeWiFi();
  
  Serial.println("ESP32 All Sensors + HTTP System Started...");
  Serial.println("=== PAYLOAD SIZE TRACKING ACTIVE ===");
}

void initializeSensors() {
  // IR and RGB setup
  pinMode(IR_SENSOR_PIN, INPUT);
  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  // LDR and LED setup
  pinMode(LDR_PIN, INPUT);
  pinMode(LED_PIN, OUTPUT);

  // Initialize BME280 sensor
  Wire.begin(BME_SDA, BME_SCL);
  bool bme_status = bme.begin(0x76);
  if (!bme_status) {
    Serial.println("Could not find BME280 sensor, check wiring!");
  } else {
    Serial.println("BME280 sensor initialized successfully!");
  }

  // Initialize ADXL345
  initializeADXL345();
}

void initializeWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);

  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nConnected to WiFi!");
  Serial.print("IP Address: ");
  Serial.println(WiFi.localIP());
}

// --- ADXL345 SPI Functions ---
void initializeADXL345() {
  // Initialize SPI
  SPI.begin(SPI_SCK, SPI_MISO, SPI_MOSI, ADXL345_CS);
  pinMode(ADXL345_CS, OUTPUT);
  digitalWrite(ADXL345_CS, HIGH);
  
  // Check device ID
  byte deviceId = readRegister(ADXL345_REG_DEVID);
  if (deviceId != ADXL345_ID) {
    Serial.println("Error: ADXL345 not found! Check wiring.");
    adxl345Initialized = false;
    return;
  }
  
  // Set data format range to ±2g
  writeRegister(ADXL345_REG_DATA_FORMAT, ADXL345_RANGE_2G);
  accelRange = 2.0;
  
  // Set measurement mode
  writeRegister(ADXL345_REG_POWER_CTL, 0x08);
  
  adxl345Initialized = true;
  Serial.println("ADXL345 initialized successfully!");
}

byte readRegister(byte regAddress) {
  digitalWrite(ADXL345_CS, LOW);
  SPI.transfer(regAddress | 0x80);
  byte data = SPI.transfer(0x00);
  digitalWrite(ADXL345_CS, HIGH);
  return data;
}

void writeRegister(byte regAddress, byte value) {
  digitalWrite(ADXL345_CS, LOW);
  SPI.transfer(regAddress & 0x7F);
  SPI.transfer(value);
  digitalWrite(ADXL345_CS, HIGH);
}

int readAccelData(byte regAddress) {
  int data = (readRegister(regAddress + 1) << 8) | readRegister(regAddress);
  return data;
}

// --- Helper: Set RGB color using PWM ---
void setColor(int r, int g, int b) {
  analogWrite(RED_PIN, r);
  analogWrite(GREEN_PIN, g);
  analogWrite(BLUE_PIN, b);
}

// ==================== SENSOR FORMULAS ====================

// --- FORMULA 1: LDR to Lux Conversion ---
float calculateLux(int ldrValue) {
  float voltage = ldrValue * (VOLTAGE_SUPPLY / 4095.0);
  float ldrResistance = (VOLTAGE_SUPPLY - voltage) * LDR_RESISTANCE / voltage;
  if (ldrResistance <= 0) ldrResistance = 1;
  float lux = 500.0 / (ldrResistance / 1000.0);
  return lux;
}

// --- FORMULA 2: IR Sensor Proximity Index ---
float calculateProximityIndex(int irValue, int previousValue) {
  float proximityIndex;
  
  if (irValue == LOW) {
    proximityIndex = 100.0;
  } else {
    proximityIndex = 0.0;
  }
  
  static int detectionCount = 0;
  if (irValue == LOW) {
    detectionCount++;
  } else {
    detectionCount = 0;
  }
  
  float stabilityFactor = min(detectionCount * 5.0, 50.0);
  proximityIndex += stabilityFactor;
  
  return proximityIndex;
}

// --- FORMULA 3: Light Intensity to Brightness Level ---
String calculateBrightnessLevel(float lux) {
  if (lux > 300) return "Very Bright";
  else if (lux > 100) return "Bright";
  else if (lux > 30) return "Medium";
  else if (lux > 10) return "Dim";
  else return "Very Dark";
}

// --- FORMULA 4: Temperature to Comfort Level ---
String calculateComfortLevel(float temperature, float humidity) {
  if (temperature < 10) {
    return "Very Cold";
  } else if (temperature < 18) {
    return "Cool";
  } else if (temperature < 24) {
    if (humidity > 70) return "Warm-Humid";
    else if (humidity < 30) return "Warm-Dry";
    else return "Comfortable";
  } else if (temperature < 30) {
    if (humidity > 70) return "Hot-Humid";
    else if (humidity < 30) return "Hot-Dry";
    else return "Warm";
  } else {
    return "Very Hot";
  }
}

// --- FORMULA 5: Calculate Heat Index ---
float calculateHeatIndex(float temperature, float humidity) {
  if (temperature < 27 || humidity < 40) {
    return temperature;
  }
  
  float T = temperature;
  float R = humidity;
  float heatIndex = 0.5 * (T + 61.0 + ((T - 68.0) * 1.2) + (R * 0.094));
  
  if (heatIndex > 79) {
    heatIndex = -42.379 + 2.04901523 * T + 10.14333127 * R 
                - 0.22475541 * T * R - 6.83783 * pow(10, -3) * T * T 
                - 5.481717 * pow(10, -2) * R * R 
                + 1.22874 * pow(10, -3) * T * T * R 
                + 8.5282 * pow(10, -4) * T * R * R 
                - 1.99 * pow(10, -6) * T * T * R * R;
  }
  
  return heatIndex;
}

// --- FORMULA 6: Calculate Dew Point ---
float calculateDewPoint(float temperature, float humidity) {
  float a = 17.27;
  float b = 237.7;
  float alpha = ((a * temperature) / (b + temperature)) + log(humidity / 100.0);
  float dewPoint = (b * alpha) / (a - alpha);
  return dewPoint;
}

// --- FORMULA 7: Acceleration to Movement Detection ---
String detectMovement(float ax, float ay, float az, float magnitude) {
  float movementThreshold = 1.2;
  if (magnitude > movementThreshold) {
    return "Moving";
  } else {
    return "Stationary";
  }
}

// --- FORMULA 8: Calculate Tilt/Orientation ---
String calculateOrientation(float ax, float ay, float az) {
  float roll = atan2(ay, az) * 180.0 / PI;
  float pitch = atan2(-ax, sqrt(ay * ay + az * az)) * 180.0 / PI;
  
  if (abs(roll) < 30 && abs(pitch) < 30) return "Level";
  else if (roll > 45) return "Tilted Right";
  else if (roll < -45) return "Tilted Left";
  else if (pitch > 45) return "Tilted Forward";
  else if (pitch < -45) return "Tilted Backward";
  else return "Moderate Tilt";
}

// --- FORMULA 9: Calculate Vibration Intensity ---
float calculateVibrationIntensity(float ax, float ay, float az, float prevAx, float prevAy, float prevAz) {
  float deltaX = abs(ax - prevAx);
  float deltaY = abs(ay - prevAy);
  float deltaZ = abs(az - prevAz);
  float vibration = sqrt(deltaX * deltaX + deltaY * deltaY + deltaZ * deltaZ);
  return vibration * 100;
}

// --- FORMULA 10: Calculate Altitude from Pressure ---
float calculateAltitude(float pressure) {
  float seaLevelPressure = 1013.25;
  float altitude = 44330.0 * (1.0 - pow(pressure / seaLevelPressure, 1.0/5.255));
  return altitude;
}

// ==================== HTTP FUNCTIONS ====================

void sendToEC2() {
  unsigned long processingStart = micros();
  
  // Read all sensors and create JSON document
  String jsonData = readAllSensorsAndCreateJSON();
  
  // Calculate processing time
  unsigned long processingTime = micros() - processingStart;
  totalProcessingTime += processingTime;
  
  // Track payload statistics
  unsigned int payloadSize = jsonData.length();
  totalPayloadSize += payloadSize;
  payloadCount++;
  
  // Send HTTP POST request
  String url = "http://" + String(EC2_SERVER) + ":" + String(EC2_PORT) + String(EC2_ENDPOINT);
  
  http.begin(client, url);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("User-Agent", "ESP32-Sensor-Node");
  
  int httpResponseCode = http.POST(jsonData);
  
  // Print detailed payload information
  Serial.println("=== HTTP DATA TRANSMISSION ===");
  Serial.print("- URL: ");
  Serial.println(url);
  Serial.print("- Payload Size: ");
  Serial.print(payloadSize);
  Serial.println(" bytes");
  Serial.print("- Processing Time: ");
  Serial.print(processingTime);
  Serial.println(" μs");
  Serial.print("- HTTP Response Code: ");
  Serial.println(httpResponseCode);
  
  if (httpResponseCode > 0) {
    String response = http.getString();
    Serial.print("- Server Response: ");
    Serial.println(response);
  } else {
    Serial.print("- Error: ");
    Serial.println(http.errorToString(httpResponseCode));
  }
  
  Serial.print("- Average Payload Size: ");
  Serial.print(totalPayloadSize / payloadCount);
  Serial.println(" bytes");
  Serial.print("- Average Processing Time: ");
  Serial.print(totalProcessingTime / payloadCount);
  Serial.println(" μs");
  Serial.print("- Payload: ");
  Serial.println(jsonData);
  Serial.println("---");
  
  http.end();
}

String readAllSensorsAndCreateJSON() {
  unsigned long computationStart = micros();
  
  // --- IR Sensor Reading ---
  int irValue = digitalRead(IR_SENSOR_PIN);
  static int previousIRValue = HIGH;
  float proximityIndex = calculateProximityIndex(irValue, previousIRValue);
  String objectStatus = (irValue == LOW) ? "Object Detected" : "No Object";
  
  // Control RGB based on IR sensor
  if (irValue == LOW) {
    setColor(255, 0, 0);
  } else {
    setColor(0, 255, 0);
  }
  previousIRValue = irValue;

  // --- LDR Sensor Reading ---
  int lightValue = analogRead(LDR_PIN);
  float luxValue = calculateLux(lightValue);
  String brightnessLevel = calculateBrightnessLevel(luxValue);
  String lightStatus;
  
  if (lightValue < lightThreshold) {
    digitalWrite(LED_PIN, HIGH);
    lightStatus = "LED ON";
  } else {
    digitalWrite(LED_PIN, LOW);
    lightStatus = "LED OFF";
  }

  // --- BME280 Sensor Reading ---
  float temperature = bme.readTemperature();
  float humidity = bme.readHumidity();
  float pressure = bme.readPressure() / 100.0F;
  float heatIndex = calculateHeatIndex(temperature, humidity);
  float dewPoint = calculateDewPoint(temperature, humidity);
  float altitude = calculateAltitude(pressure);
  String comfortLevel = calculateComfortLevel(temperature, humidity);
  
  String tempStatus = "Normal";
  if (temperature > 35) tempStatus = "Hot";
  else if (temperature < 5) tempStatus = "Cold";

  String humidityStatus = "Normal";
  if (humidity > 80) humidityStatus = "High Humidity";
  else if (humidity < 20) humidityStatus = "Low Humidity";

  // --- ADXL345 Accelerometer Reading ---
  float accelX = 0, accelY = 0, accelZ = 0;
  float accelerationMagnitude = 0;
  String movementStatus = "Unknown";
  String orientationStatus = "Unknown";
  float vibrationIntensity = 0;
  
  static float prevAccelX = 0, prevAccelY = 0, prevAccelZ = 0;
  
  if (adxl345Initialized) {
    int rawX = readAccelData(ADXL345_REG_DATAX0);
    int rawY = readAccelData(ADXL345_REG_DATAY0);
    int rawZ = readAccelData(ADXL345_REG_DATAZ0);
    
    accelX = rawX / 256.0;
    accelY = rawY / 256.0;
    accelZ = rawZ / 256.0;
    
    accelerationMagnitude = sqrt(accelX * accelX + accelY * accelY + accelZ * accelZ);
    
    movementStatus = detectMovement(accelX, accelY, accelZ, accelerationMagnitude);
    orientationStatus = calculateOrientation(accelX, accelY, accelZ);
    vibrationIntensity = calculateVibrationIntensity(accelX, accelY, accelZ, prevAccelX, prevAccelY, prevAccelZ);
    
    prevAccelX = accelX;
    prevAccelY = accelY;
    prevAccelZ = accelZ;
  }

  // Calculate computation time (sensor reading + data processing)
  unsigned long computationTime = micros() - computationStart;

  // Create JSON document with FULL field names
  StaticJsonDocument<1024> doc;
  
  // Device and timestamp
  doc["device_id"] = "esp32_all_sensors";
  doc["timestamp"] = millis();
  
  // IR Sensor Data
  doc["ir_sensor_raw"] = irValue;
  doc["proximity_index"] = proximityIndex;
  doc["object_status"] = objectStatus;
  
  // LDR Sensor Data
  doc["ldr_sensor_raw"] = lightValue;
  doc["light_intensity_lux"] = luxValue;
  doc["brightness_level"] = brightnessLevel;
  doc["light_status"] = lightStatus;
  
  // BME280 Environmental Data
  doc["temperature_c"] = temperature;
  doc["humidity_percent"] = humidity;
  doc["pressure_hpa"] = pressure;
  doc["altitude_m"] = altitude;
  doc["heat_index_c"] = heatIndex;
  doc["dew_point_c"] = dewPoint;
  doc["comfort_level"] = comfortLevel;
  doc["temperature_status"] = tempStatus;
  doc["humidity_status"] = humidityStatus;
  
  // ADXL345 Motion Data
  doc["accelerometer_initialized"] = adxl345Initialized;
  if (adxl345Initialized) {
    doc["accel_x_g"] = accelX;
    doc["accel_y_g"] = accelY;
    doc["accel_z_g"] = accelZ;
    doc["accel_magnitude"] = accelerationMagnitude;
    doc["movement_status"] = movementStatus;
    doc["orientation"] = orientationStatus;
    doc["vibration_intensity"] = vibrationIntensity;
  }
  
  // System Data
  doc["cpu_utilization"] = 1;
  doc["computation_time_micros"] = computationTime;
  doc["wifi_ip"] = WiFi.localIP().toString();
  doc["rssi"] = WiFi.RSSI();

  // Convert to JSON string first to calculate actual payload size
  String jsonOutput;
  serializeJson(doc, jsonOutput);
  
  // Create final document that includes payload size
  StaticJsonDocument<1152> finalDoc;
  
  // Copy all existing fields to the new document
  DeserializationError error = deserializeJson(finalDoc, jsonOutput);
  if (error) {
    Serial.print("JSON deserialization error: ");
    Serial.println(error.c_str());
    return jsonOutput; // Return original if there's an error
  }
  
  // Add the payload size information
  finalDoc["payload_size_bytes"] = jsonOutput.length();
  finalDoc["sequence_number"] = payloadCount;
  
  // Serialize the final JSON with payload size included
  String finalOutput;
  serializeJson(finalDoc, finalOutput);
  
  return finalOutput;
}

void loop() {
  // Check if it's time to send data
  if (millis() - lastSendTime > SEND_INTERVAL) {
    if (WiFi.status() == WL_CONNECTED) {
      sendToEC2();
    } else {
      Serial.println("WiFi disconnected, attempting to reconnect...");
      initializeWiFi();
    }
    lastSendTime = millis();
  }

  // Small delay to prevent overwhelming the system
  delay(100);
}