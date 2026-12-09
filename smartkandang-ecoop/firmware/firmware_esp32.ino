/*
 * =========================================================================
 * FIRMWARE EDGE NODE IOT - SMARTKANDANG E-COOP (ESP32 - ARDUINO IDE)
 * Fungsi: Akuisisi Sensor Mikroklimat & Microgrid EBT + Kendali Aktuator
 * Library yang dibutuhkan: ArduinoJson (by Benoit Blanchon), DHT sensor library
 * =========================================================================
 */

 #include <WiFi.h>
 #include <HTTPClient.h>
 #include <ArduinoJson.h>
 #include "DHT.h"
 
 // 1. Konfigurasi Jaringan Wi-Fi & Endpoint Server Aplikasi
 const char* WIFI_SSID     = "SmartKandang_WiFi";
 const char* WIFI_PASSWORD = "password12345";
 const char* SERVER_URL    = "http://192.168.1.15:8000/api/telemetry"; // Ganti dengan IP Server / URL Cloud
 
 // 2. Pemetaan Pin GPIO ESP32 (Sensor & Aktuator)
 #define PIN_DHT22       4     // Sensor Suhu & Kelembaban Kandang
 #define DHT_TYPE        DHT22
 #define PIN_MQ135       34    // Sensor Gas Amonia (NH3) Analog
 #define PIN_VOLT_PLTS   35    // Sensor Tegangan Baterai PLTS (SOC)
 #define PIN_PRESS_BIO   32    // Sensor Tekanan Gas Digester Biogas (kPa)
 #define PIN_LOAD_FEED   33    // Sensor Berat Silo Pakan (kg)
 
 #define PIN_FAN_PWM     25    // Output PWM ke Driver MOSFET Kipas Exhaust
 #define PIN_RELAY_ATS   26    // Output Relay Kontaktor ATS (LOW = PLTS, HIGH = BIOGAS)
 #define PIN_BUZZER      27    // Indikator Alarm Kritis
 
 DHT dht(PIN_DHT22, DHT_TYPE);
 
 // Konfigurasi PWM Kipas Exhaust (5 kHz, Resolusi 8-bit: 0-255)
 const int PWM_FREQ = 5000;
 const int PWM_RES  = 8;
 
 void setup() {
   Serial.begin(115200);
   delay(500);
   Serial.println("\n=== Memulai Sistem Edge Node SmartKandang E-Coop ===");
 
   dht.begin();
   pinMode(PIN_RELAY_ATS, OUTPUT);
   pinMode(PIN_BUZZER, OUTPUT);
   digitalWrite(PIN_RELAY_ATS, LOW); // Default sumber utama: PLTS Surya
   digitalWrite(PIN_BUZZER, LOW);
 
   // Inisialisasi kanal PWM untuk kipas exhaust
   ledcAttach(PIN_FAN_PWM, PWM_FREQ, PWM_RES);
   ledcWrite(PIN_FAN_PWM, 90); // Kecepatan awal ~35%
 
   // Koneksi ke Wi-Fi
   WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
   Serial.print("Menghubungkan ke Wi-Fi");
   while (WiFi.status() != WL_CONNECTED) {
     delay(500);
     Serial.print(".");
   }
   Serial.println("\nWi-Fi Terhubung! Alamat IP Node: " + WiFi.localIP().toString());
 }
 
 float readAmmoniaPPM() {
   int rawAdc = analogRead(PIN_MQ135);
   // Kalibrasi linear pembacaan ADC (0-4095) ke rentang 5.0 - 45.0 ppm
   float ppm = 5.0 + ((float)rawAdc / 4095.0) * 40.0;
   return round(ppm * 10.0) / 10.0;
 }
 
 float readBatterySOC() {
   int rawAdc = analogRead(PIN_VOLT_PLTS);
   // Konversi pembacaan pembagi tegangan baterai 12V/24V ke persentase SOC (0-100%)
   float soc = ((float)rawAdc / 4095.0) * 100.0;
   return round(soc * 10.0) / 10.0;
 }
 
 float readBiogasPressure() {
   int rawAdc = analogRead(PIN_PRESS_BIO);
   // Konversi sensor tekanan MPX5100DP ke satuan kPa (10 - 80 kPa)
   float kpa = 10.0 + ((float)rawAdc / 4095.0) * 70.0;
   return round(kpa * 10.0) / 10.0;
 }
 
 float readFeedStockKg() {
   int rawAdc = analogRead(PIN_LOAD_FEED);
   // Konversi sensor berat silo pakan ke kilogram (0 - 250 kg)
   float kg = ((float)rawAdc / 4095.0) * 250.0;
   return round(kg * 10.0) / 10.0;
 }
 
 void loop() {
   if (WiFi.status() == WL_CONNECTED) {
     // 1. Akuisisi Seluruh Data Sensor
     float tempRaw = dht.readTemperature();
     if (isnan(tempRaw)) {
       tempRaw = 27.5; // Nilai aman cadangan jika sensor belum terhubung
     }
     float nh3Raw    = readAmmoniaPPM();
     float socPlts   = readBatterySOC();
     float biogasKpa = readBiogasPressure();
     float feedKg    = readFeedStockKg();
 
     // 2. Bentuk Paket Data JSON untuk Dikirim ke Server Aplikasi
     JsonDocument doc;
     doc["temp_raw"]   = tempRaw;
     doc["nh3_raw"]    = nh3Raw;
     doc["soc_plts"]   = socPlts;
     doc["biogas_kpa"] = biogasKpa;
     doc["feed_kg"]    = feedKg;
 
     String requestBody;
     serializeJson(doc, requestBody);
 
     // 3. Kirim HTTP POST ke Backend FastAPI
     HTTPClient http;
     http.begin(SERVER_URL);
     http.addHeader("Content-Type", "application/json");
 
     int httpResponseCode = http.POST(requestBody);
 
     if (httpResponseCode == 200) {
       String response = http.getString();
       JsonDocument resDoc;
       DeserializationError error = deserializeJson(resDoc, response);
 
       if (!error) {
         int fanSpeedPct        = resDoc["fan_speed_pct"];
         const char* powerSrc   = resDoc["power_source"];
         const char* statusLvl  = resDoc["status_level"];
 
         // 4. Eksekusi Aktuator Berdasarkan Keputusan Otomasi Server
         int pwmDuty = map(fanSpeedPct, 0, 100, 0, 255);
         ledcWrite(PIN_FAN_PWM, pwmDuty);
 
         if (String(powerSrc).indexOf("BIOGAS") >= 0) {
           digitalWrite(PIN_RELAY_ATS, HIGH); // Alihkan kontaktor ke Generator Biogas
         } else {
           digitalWrite(PIN_RELAY_ATS, LOW);  // Pertahankan suplai dari PLTS Surya
         }
 
         if (String(statusLvl) == "KRITIS") {
           digitalWrite(PIN_BUZZER, HIGH);
         } else {
           digitalWrite(PIN_BUZZER, LOW);
         }
 
         Serial.printf("[OK] Suhu: %.1fC | NH3: %.1fppm | Kipas: %d%% | Daya: %s\n",
                       tempRaw, nh3Raw, fanSpeedPct, powerSrc);
       }
     } else {
       Serial.printf("[ERR] Gagal mengirim data ke server. Kode HTTP: %d\n", httpResponseCode);
     }
     http.end();
   } else {
     Serial.println("[WARN] Koneksi Wi-Fi terputus, mencoba menghubungkan ulang...");
     WiFi.reconnect();
   }
 
   delay(5000); // Interval pengiriman data setiap 5 detik
 }