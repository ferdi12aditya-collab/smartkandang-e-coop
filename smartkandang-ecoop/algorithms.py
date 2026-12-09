from collections import deque

class SmartKandangEngine:
    def __init__(self):
        # Buffer untuk Moving Average Filter (N = 5 sampel terakhir)
        self.temp_buffer = deque(maxlen=5)
        self.nh3_buffer = deque(maxlen=5)
        
        # Variabel akumulasi untuk Food Safety Score & Ekonomi
        self.total_samples = 0
        self.safe_samples = 0
        self.total_kwh_saved = 0.0
        self.auto_po_triggered = False

    def moving_average(self, buffer: deque, new_val: float) -> float:
        buffer.append(new_val)
        return round(sum(buffer) / len(buffer), 2)

    def process_telemetry(self, raw_data: dict) -> dict:
        # 1. SIGNAL CONDITIONING (Meredam noise pembacaan sensor)
        temp_f = self.moving_average(self.temp_buffer, raw_data["temp_raw"])
        nh3_f = self.moving_average(self.nh3_buffer, raw_data["nh3_raw"])
        soc = raw_data["soc_plts"]
        biogas = raw_data["biogas_kpa"]
        feed = raw_data["feed_kg"]

        # 2. PILAR ENERGI TERBARUKAN: Hybrid Power Routing
        if soc > 30.0:
            power_source = "PLTS (Solar Utama)"
            power_saving_mode = False
            self.total_kwh_saved += 0.05  # Simulasi penghematan per interval
        elif biogas > 20.0:
            power_source = "BIOGAS Generator"
            power_saving_mode = False
            self.total_kwh_saved += 0.04
        else:
            power_source = "PLN Backup (Hemat Daya)"
            power_saving_mode = True

        # 3. PILAR KEAMANAN PANGAN: Kendali Iklim Adaptif
        heater_on = False
        if nh3_f > 25.0 or temp_f > 32.0:
            # Kondisi Kritis: Prioritas keselamatan ternak mengabaikan mode hemat daya
            fan_speed = 100
            status_level = "KRITIS"
            reason = f"Bahaya! NH3 ({nh3_f} ppm) atau Suhu ({temp_f}°C) melewati batas aman."
        elif nh3_f >= 15.0 or temp_f >= 29.0:
            # Kondisi Waspada: Sesuaikan kecepatan kipas dengan ketersediaan energi
            fan_speed = 30 if power_saving_mode else 50
            status_level = "WASPADA"
            reason = f"Iklim meningkat. Kipas {fan_speed}% ({'Mode Hemat' if power_saving_mode else 'Normal'})."
        elif temp_f < 24.0:
            fan_speed = 0
            heater_on = True
            status_level = "DINGIN"
            reason = f"Suhu rendah ({temp_f}°C). Lampu pemanas diaktifkan."
        else:
            fan_speed = 20 if not power_saving_mode else 0
            status_level = "AMAN"
            reason = "Parameter mikroklimat kandang optimal."

        # 4. PERHITUNGAN FOOD SAFETY INDEX (0 - 100%)
        self.total_samples += 1
        if nh3_f < 20.0 and (24.0 <= temp_f <= 30.5):
            self.safe_samples += 1
        food_safety_score = round((self.safe_samples / self.total_samples) * 100, 1)

        # 5. PILAR EKONOMI DIGITAL: Kalkulasi HPP Dinamis (Asumsi 1.000 ekor ayam, target panen 1.800 kg)
        biaya_bibit = 7500000        # Rp 7.500 x 1000 ekor
        biaya_pakan_terpakai = (500.0 - feed) * 8500  # Rp 8.500/kg pakan
        biaya_listrik_pln = max(0, 1500000 - (self.total_kwh_saved * 1444)) # Tarif dasar listrik Rp 1.444/kWh
        estimasi_panen_kg = 1800.0
        
        hpp_per_kg = round((biaya_bibit + biaya_pakan_terpakai + biaya_listrik_pln) / estimasi_panen_kg, 0)

        # Cek Trigger Auto-PO Pakan jika stok < 75 kg (15% dari 500 kg)
        trigger_po = False
        if feed < 75.0 and not self.auto_po_triggered:
            trigger_po = True
            self.auto_po_triggered = True
        elif feed >= 100.0:
            self.auto_po_triggered = False

        return {
            "temp_raw": raw_data["temp_raw"],
            "temp_filtered": temp_f,
            "nh3_raw": raw_data["nh3_raw"],
            "nh3_filtered": nh3_f,
            "soc_plts": soc,
            "biogas_kpa": biogas,
            "feed_kg": feed,
            "fan_speed_pct": fan_speed,
            "heater_on": heater_on,
            "power_source": power_source,
            "status_level": status_level,
            "decision_reason": reason,
            "food_safety_score": food_safety_score,
            "hpp_per_kg": hpp_per_kg,
            "kwh_saved": round(self.total_kwh_saved, 2),
            "trigger_po": trigger_po
        }