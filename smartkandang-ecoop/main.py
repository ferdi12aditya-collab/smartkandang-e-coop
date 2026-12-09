import sqlite3
import random
import io
import csv
from datetime import datetime
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

app = FastAPI(title="SmartKandang E-Coop Operational System")
templates = Jinja2Templates(directory="templates")
DB_NAME = "smartkandang.db"

# State Kontrol Manual (Override untuk perawatan kandang)
OVERRIDE_STATE = {
    "mode": "AUTO",          # "AUTO" atau "MANUAL"
    "fan_speed_pct": None,
    "power_source": None
}

class TelemetryInput(BaseModel):
    temp_raw: float
    nh3_raw: float
    soc_plts: float
    biogas_kpa: float
    feed_kg: float

class ManualControlInput(BaseModel):
    mode: str
    fan_speed_pct: int = 35
    power_source: str = "PLTS SURYA UTAMA"

class FeedRefillInput(BaseModel):
    added_kg: float

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS telemetry_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            temp_raw REAL,
            nh3_raw REAL,
            temp_filtered REAL,
            nh3_filtered REAL,
            soc_plts REAL,
            biogas_kpa REAL,
            feed_kg REAL,
            fan_speed_pct INTEGER,
            power_source TEXT,
            status_level TEXT,
            food_safety_score INTEGER,
            kwh_saved REAL,
            hpp_per_kg INTEGER,
            decision_reason TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS automation_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            tx_type TEXT,
            description TEXT
        )
    ''')
    conn.commit()

    c.execute("SELECT COUNT(*) FROM telemetry_logs")
    if c.fetchone()[0] == 0:
        conn.close()
        process_telemetry(TelemetryInput(
            temp_raw=27.5, nh3_raw=10.2, soc_plts=82.0, biogas_kpa=48.0, feed_kg=180.0
        ))
    else:
        conn.close()

def log_transaction(conn, tx_type: str, description: str):
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT INTO automation_transactions (timestamp, tx_type, description) VALUES (?, ?, ?)",
              (now, tx_type, description))

def process_telemetry(data: TelemetryInput) -> dict:
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # 1. Moving Average Filter (N=5)
    c.execute("SELECT temp_raw, nh3_raw, kwh_saved FROM telemetry_logs ORDER BY id DESC LIMIT 4")
    rows = c.fetchall()

    temps = [r[0] for r in rows] + [data.temp_raw]
    nh3s = [r[1] for r in rows] + [data.nh3_raw]
    prev_kwh = rows[0][2] if rows else 12.40

    temp_filtered = round(sum(temps) / len(temps), 1)
    nh3_filtered = round(sum(nh3s) / len(nh3s), 1)

    # 2. Evaluasi Status Mikroklimat
    if nh3_filtered >= 25.0 or temp_filtered >= 32.0:
        auto_fan = 100
        status_level = "KRITIS"
        reason = f"Peringatan! Suhu {temp_filtered}°C / NH₃ {nh3_filtered} ppm melebihi ambang aman."
        log_transaction(conn, "ALERT MIKROKLIMAT", reason)
    elif nh3_filtered >= 18.0 or temp_filtered >= 30.0:
        auto_fan = 65
        status_level = "WASPADA"
        reason = f"Kadar amonia meningkat ({nh3_filtered} ppm). Ventilasi disesuaikan ke 65%."
    elif temp_filtered < 24.0:
        auto_fan = 20
        status_level = "DINGIN"
        reason = f"Suhu rendah ({temp_filtered}°C). Kipas diturunkan ke 20% menjaga kehangatan."
    else:
        auto_fan = 35
        status_level = "AMAN"
        reason = f"Mikroklimat stabil (Suhu {temp_filtered}°C, NH₃ {nh3_filtered} ppm)."

    # 3. Evaluasi Sumber Daya Microgrid
    if data.soc_plts < 20.0:
        auto_power = "GENERATOR BIOGAS"
    else:
        auto_power = "PLTS SURYA UTAMA"

    # Terapkan Mode Manual jika operator mengaktifkan Override
    if OVERRIDE_STATE["mode"] == "MANUAL":
        fan_speed = OVERRIDE_STATE["fan_speed_pct"]
        power_source = OVERRIDE_STATE["power_source"]
        reason = f"[MODE MANUAL AKTIF] Kipas dikunci {fan_speed}% • Sumber daya: {power_source}."
    else:
        fan_speed = auto_fan
        power_source = auto_power
        if power_source == "GENERATOR BIOGAS":
            reason += " Baterai PLTS < 20%, dialihkan otomatis ke Biogas."

    if data.feed_kg < 75.0:
        log_transaction(conn, "PERINGATAN PAKAN", f"Stok silo tersisa {data.feed_kg} kg. Segera lakukan pengisian ulang.")

    penalty = max(0, (nh3_filtered - 12.0) * 2.2) + max(0, (temp_filtered - 29.0) * 3.5)
    food_safety_score = int(max(45, min(100, round(100 - penalty))))
    kwh_saved = round(prev_kwh + 0.08, 2)
    hpp_per_kg = max(16500, int(19200 - (kwh_saved * 15)))

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute('''
        INSERT INTO telemetry_logs (
            timestamp, temp_raw, nh3_raw, temp_filtered, nh3_filtered,
            soc_plts, biogas_kpa, feed_kg, fan_speed_pct, power_source,
            status_level, food_safety_score, kwh_saved, hpp_per_kg, decision_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        now, data.temp_raw, data.nh3_raw, temp_filtered, nh3_filtered,
        data.soc_plts, data.biogas_kpa, data.feed_kg, fan_speed, power_source,
        status_level, food_safety_score, kwh_saved, hpp_per_kg, reason
    ))
    conn.commit()
    conn.close()

    return {
        "control_mode": OVERRIDE_STATE["mode"],
        "temp_filtered": temp_filtered,
        "nh3_filtered": nh3_filtered,
        "soc_plts": data.soc_plts,
        "biogas_kpa": data.biogas_kpa,
        "feed_kg": data.feed_kg,
        "fan_speed_pct": fan_speed,
        "power_source": power_source,
        "status_level": status_level,
        "food_safety_score": food_safety_score,
        "kwh_saved": kwh_saved,
        "hpp_per_kg": hpp_per_kg,
        "decision_reason": reason
    }

init_db()

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.post("/api/telemetry")
async def receive_telemetry(payload: TelemetryInput):
    result = process_telemetry(payload)
    return {"status": "ok", **result}

@app.post("/api/control-override")
async def set_control_override(ctrl: ManualControlInput):
    OVERRIDE_STATE["mode"] = ctrl.mode.upper()
    OVERRIDE_STATE["fan_speed_pct"] = ctrl.fan_speed_pct
    OVERRIDE_STATE["power_source"] = ctrl.power_source

    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 1")
    row = c.fetchone()

    if OVERRIDE_STATE["mode"] == "MANUAL":
        log_transaction(conn, "KONTROL MANUAL", f"Operator mengatur Kipas {ctrl.fan_speed_pct}% & Daya {ctrl.power_source}.")
    else:
        log_transaction(conn, "MODE OTOMATIS", "Sistem dikembalikan ke kendali otomatis berbasis sensor IoT.")
    conn.commit()
    conn.close()

    if row:
        latest = dict(row)
        process_telemetry(TelemetryInput(
            temp_raw=latest["temp_raw"],
            nh3_raw=latest["nh3_raw"],
            soc_plts=latest["soc_plts"],
            biogas_kpa=latest["biogas_kpa"],
            feed_kg=latest["feed_kg"]
        ))
    return {"status": "ok", "override": OVERRIDE_STATE}

@app.post("/api/refill-feed")
async def refill_feed(payload: FeedRefillInput):
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    latest = dict(row) if row else {"temp_raw": 27.5, "nh3_raw": 10.2, "soc_plts": 82.0, "biogas_kpa": 48.0, "feed_kg": 100.0}

    new_feed = round(min(250.0, latest["feed_kg"] + payload.added_kg), 1)
    log_transaction(conn, "ISI ULANG PAKAN", f"Operator menambahkan +{payload.added_kg} kg pakan ke silo (Total: {new_feed} kg).")
    conn.commit()
    conn.close()

    process_telemetry(TelemetryInput(
        temp_raw=latest["temp_raw"],
        nh3_raw=latest["nh3_raw"],
        soc_plts=latest["soc_plts"],
        biogas_kpa=latest["biogas_kpa"],
        feed_kg=new_feed
    ))
    return {"status": "ok", "feed_kg": new_feed}

@app.get("/api/dashboard")
async def get_dashboard():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 20")
    logs = [dict(row) for row in c.fetchall()][::-1]

    c.execute("SELECT * FROM automation_transactions ORDER BY id DESC LIMIT 15")
    txs = [dict(row) for row in c.fetchall()]
    conn.close()

    latest = logs[-1] if logs else {}
    return {"latest": latest, "history": logs, "transactions": txs, "override": OVERRIDE_STATE}

@app.post("/api/publish-harvest")
async def publish_harvest():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM telemetry_logs ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    latest = dict(row) if row else {"food_safety_score": 98, "kwh_saved": 14.5}

    batch_code = f"SK-2026-{random.randint(1000, 9999)}"
    log_transaction(conn, "SERTIFIKAT QR", f"Sertifikat panen {batch_code} diterbitkan (Skor Mutu: {latest['food_safety_score']}%).")
    conn.commit()
    conn.close()

    return {
        "status": "ok",
        "batch_code": batch_code,
        "food_safety_score": latest["food_safety_score"],
        "kwh_saved": latest["kwh_saved"]
    }

@app.get("/api/export-csv")
async def export_csv():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT timestamp, temp_filtered, nh3_filtered, soc_plts, biogas_kpa, feed_kg, fan_speed_pct, power_source, status_level FROM telemetry_logs ORDER BY id DESC LIMIT 100")
    rows = c.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Waktu", "Suhu_C", "NH3_ppm", "Baterai_PLTS_Pct", "Biogas_kPa", "Pakan_kg", "Kipas_Pct", "Sumber_Daya", "Status"])
    writer.writerows(rows)
    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=laporan_operasional_smartkandang.csv"}
    )
import struct
import zlib
from fastapi import Response

def _buat_ikon_png(ukuran: int) -> bytes:
    tepi = ukuran // 4
    batas = ukuran - tepi
    baris_luar = b"\x00" + (b"\x05\x96\x69" * ukuran)
    baris_tengah = (
        b"\x00"
        + (b"\x05\x96\x69" * tepi)
        + (b"\xff\xff\xff" * (batas - tepi))
        + (b"\x05\x96\x69" * tepi)
    )
    data_mentah = b"".join(
        baris_tengah if tepi <= y < batas else baris_luar for y in range(ukuran)
    )

    def chunk(tipe: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tipe
            + data
            + struct.pack(">I", zlib.crc32(tipe + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", ukuran, ukuran, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(data_mentah))
        + chunk(b"IEND", b"")
    )

@app.get("/icon-192.png")
def pwa_icon_192():
    return Response(content=_buat_ikon_png(192), media_type="image/png")

@app.get("/icon-512.png")
def pwa_icon_512():
    return Response(content=_buat_ikon_png(512), media_type="image/png")

@app.get("/manifest.json")
def pwa_manifest():
    return {
        "name": "SmartKandang E-Coop",
        "short_name": "SmartKandang",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#059669",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }

@app.get("/sw.js")
def pwa_service_worker():
    kode_sw = "self.addEventListener('fetch', function(event) {});"
    return Response(content=kode_sw, media_type="application/javascript")
