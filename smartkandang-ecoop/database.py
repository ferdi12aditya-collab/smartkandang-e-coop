import sqlite3
from datetime import datetime

DB_NAME = "smartkandang.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Tabel 1: Log Telemetri & Keputusan Aktuator
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS telemetry_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            temp_raw REAL,
            temp_filtered REAL,
            nh3_raw REAL,
            nh3_filtered REAL,
            soc_plts REAL,
            biogas_kpa REAL,
            feed_kg REAL,
            fan_speed_pct INTEGER,
            heater_on BOOLEAN,
            power_source TEXT,
            status_level TEXT,
            decision_reason TEXT,
            food_safety_score REAL,
            hpp_per_kg REAL
        )
    ''')
    
    # Tabel 2: Transaksi Otomatis (Auto-PO Pakan & Panen)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            tx_type TEXT,
            description TEXT,
            amount_rp REAL,
            status TEXT
        )
    ''')
    
    conn.commit()
    conn.close()

def insert_log(data: dict):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO telemetry_logs (
            timestamp, temp_raw, temp_filtered, nh3_raw, nh3_filtered,
            soc_plts, biogas_kpa, feed_kg, fan_speed_pct, heater_on,
            power_source, status_level, decision_reason, food_safety_score, hpp_per_kg
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        data["temp_raw"], data["temp_filtered"],
        data["nh3_raw"], data["nh3_filtered"],
        data["soc_plts"], data["biogas_kpa"], data["feed_kg"],
        data["fan_speed_pct"], data["heater_on"],
        data["power_source"], data["status_level"],
        data["decision_reason"], data["food_safety_score"], data["hpp_per_kg"]
    ))
    conn.commit()
    conn.close()

def insert_transaction(tx_type: str, description: str, amount_rp: float):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO transactions (timestamp, tx_type, description, amount_rp, status)
        VALUES (?, ?, ?, ?, ?)
    ''', (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tx_type, description, amount_rp, "AUTO_GENERATED"))
    conn.commit()
    conn.close()