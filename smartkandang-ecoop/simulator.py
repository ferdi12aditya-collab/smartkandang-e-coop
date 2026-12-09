import time
import random
import requests

API_URL = "http://127.0.0.1:8000/api/telemetry"

# Kondisi awal simulasi
feed_stock = 120.0
soc_battery = 75.0
biogas_pressure = 45.0
step = 0

print("Memulai Simulator Node IoT SmartKandang E-Coop...")

while True:
    step += 1
    
    # Simulasi skenario bergantian setiap 15 siklus agar mudah diamati
    if step <= 15:
        scenario = "NORMAL SIANG"
        base_temp, base_nh3 = 28.0, 10.5
        soc_battery = max(40.0, soc_battery - 0.5)
    elif step <= 30:
        scenario = "BAHAYA AMONIA & PANAS"
        base_temp, base_nh3 = 33.5, 28.0
        soc_battery = max(20.0, soc_battery - 2.0)
    else:
        scenario = "MALAM BATERAI KRITIS (BIOGAS AKTIF)"
        base_temp, base_nh3 = 26.5, 13.0
        soc_battery = 18.0
        if step > 45:
            step = 0 # Ulangi siklus

    # Tambahkan noise realistis seperti sensor fisik DHT22 & MQ-135
    temp_noisy = round(base_temp + random.uniform(-0.8, 0.8), 2)
    nh3_noisy = round(base_nh3 + random.uniform(-1.5, 1.5), 2)
    feed_stock = round(max(40.0, feed_stock - 2.5), 1)

    payload = {
        "temp_raw": temp_noisy,
        "nh3_raw": nh3_noisy,
        "soc_plts": round(soc_battery, 1),
        "biogas_kpa": biogas_pressure,
        "feed_kg": feed_stock
    }

    try:
        res = requests.post(API_URL, json=payload).json()
        dec = res["decision"]
        print(f"[{scenario}] Suhu: {dec['temp_filtered']}°C | NH3: {dec['nh3_filtered']} ppm | "
              f"Sumber: {dec['power_source']} | Kipas: {dec['fan_speed_pct']}% | HPP: Rp{dec['hpp_per_kg']}")
    except Exception as e:
        print("Menunggu server FastAPI aktif...", e)

    time.sleep(2)