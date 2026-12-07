import os
import re
import time
import sqlite3
import requests
from bs4 import BeautifulSoup
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tap_agro_v2.db")
POLL_SEC = 1800

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
}

HSN_PRODUCTS = [
    {"hsn": "07099990", "name": "Fresh Okra (Lady Finger)", "india_keywords": ["ladies finger", "lady finger", "okra", "bhindi"], "dubai_keywords": ["bhendi", "bhindi", "okra", "ladies finger"], "dubai_box_kg": 4.0, "min_valid_aed_kg": 3.50, "bulk_factor": 1.0, "waste": 0.11, "extra_cost": 38.5, "sea_freight": 28.0, "air_freight": 88.0, "sea_kg": 7000, "min_margin": 18.0, "fallback_vashi": 36.0, "base_dubai_aed": 5.80, "demand": 85.0, "supply": 60.0},
    {"hsn": "07149090", "name": "Elephant Foot Yam (Suran)", "india_keywords": ["elephant yam", "elephant foot yam", "suran", "yam"], "dubai_keywords": ["elephant yam", "suran", "yam"], "dubai_box_kg": 9.5, "min_valid_aed_kg": 2.40, "bulk_factor": 0.85, "waste": 0.05, "extra_cost": 21.0, "sea_freight": 16.0, "air_freight": 85.0, "sea_kg": 14000, "min_margin": 10.0, "fallback_vashi": 23.0, "base_dubai_aed": 2.95, "demand": 78.0, "supply": 66.0},
    {"hsn": "07096010", "name": "Green Chillies (G4)", "india_keywords": ["green chilli", "chilli"], "dubai_keywords": ["green chilli", "chilli", "mirchi"], "dubai_box_kg": 3.8, "min_valid_aed_kg": 4.00, "bulk_factor": 0.85, "waste": 0.08, "extra_cost": 36.0, "sea_freight": 26.0, "air_freight": 88.0, "sea_kg": 7500, "min_margin": 16.0, "fallback_vashi": 68.0, "base_dubai_aed": 6.58, "demand": 89.0, "supply": 57.0},
    {"hsn": "08045021", "name": "Alphonso Mango (Hapus)", "india_keywords": ["alphonso", "hapus"], "dubai_keywords": ["alphonso", "hapus"], "dubai_box_kg": 3.0, "min_valid_aed_kg": 9.00, "bulk_factor": 0.85, "waste": 0.08, "extra_cost": 45.0, "sea_freight": 30.0, "air_freight": 92.0, "sea_kg": 9000, "min_margin": 25.0, "fallback_vashi": 160.0, "base_dubai_aed": 14.00, "demand": 92.0, "supply": 55.0},
    {"hsn": "08045026", "name": "Kesar Mango (Gujarat)", "india_keywords": ["kesar", "mango"], "dubai_keywords": ["kesar", "mango"], "dubai_box_kg": 3.5, "min_valid_aed_kg": 6.50, "bulk_factor": 0.85, "waste": 0.07, "extra_cost": 42.0, "sea_freight": 28.0, "air_freight": 90.0, "sea_kg": 10000, "min_margin": 20.0, "fallback_vashi": 95.0, "base_dubai_aed": 9.50, "demand": 90.0, "supply": 60.0},
    {"hsn": "08045023", "name": "Banganapalli / Badami Mango", "india_keywords": ["banganapalli", "badami", "safeda"], "dubai_keywords": ["badami", "banganapalli", "mango"], "dubai_box_kg": 4.0, "min_valid_aed_kg": 4.50, "bulk_factor": 0.85, "waste": 0.06, "extra_cost": 38.0, "sea_freight": 26.0, "air_freight": 88.0, "sea_kg": 11000, "min_margin": 16.0, "fallback_vashi": 65.0, "base_dubai_aed": 6.50, "demand": 82.0, "supply": 66.0},
    {"hsn": "08109010", "name": "Fresh Pomegranate (Bhagwa)", "india_keywords": ["pomegranate", "anar", "bhagwa"], "dubai_keywords": ["pomegranate", "anar"], "dubai_box_kg": 3.5, "min_valid_aed_kg": 5.50, "bulk_factor": 0.80, "waste": 0.06, "extra_cost": 36.0, "sea_freight": 26.0, "air_freight": 90.0, "sea_kg": 11000, "min_margin": 18.0, "fallback_vashi": 105.0, "base_dubai_aed": 8.50, "demand": 89.0, "supply": 61.0},
    {"hsn": "08011910", "name": "Fresh Semi-Husked Coconut", "india_keywords": ["coconut", "nariyal"], "dubai_keywords": ["coconut"], "dubai_box_kg": 13.0, "min_valid_aed_kg": 2.40, "bulk_factor": 0.85, "waste": 0.02, "extra_cost": 14.0, "sea_freight": 14.0, "air_freight": 85.0, "sea_kg": 13500, "min_margin": 10.0, "fallback_vashi": 34.0, "base_dubai_aed": 3.15, "demand": 87.0, "supply": 65.0},
]

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db(conn):
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS products (
        hsn TEXT PRIMARY KEY, name TEXT, waste REAL, extra_cost REAL,
        sea_freight REAL, air_freight REAL, sea_kg INTEGER, min_margin REAL, base_dubai_aed REAL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS latest_state (
        hsn TEXT PRIMARY KEY, vashi_inr REAL, dubai_aed REAL,
        demand_idx REAL, supply_idx REAL, source_note TEXT, updated_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS price_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT, hsn TEXT, vashi_inr REAL, dubai_aed REAL,
        aed_inr REAL, air_margin REAL, sea_margin REAL, supply_tension REAL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS fx_state (
        pair TEXT PRIMARY KEY, rate REAL, updated_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS vessel_state (
        lane TEXT PRIMARY KEY, vessel_name TEXT, eta_days REAL,
        delay_hours INTEGER, reefers_est INTEGER, status TEXT, updated_at TEXT
    )""")

    now = datetime.now().isoformat()
    for p in HSN_PRODUCTS:
        c.execute("INSERT OR IGNORE INTO products VALUES (?,?,?,?,?,?,?,?,?)",
                  (p["hsn"], p["name"], p["waste"], p["extra_cost"], p["sea_freight"], p["air_freight"], p["sea_kg"], p["min_margin"], p["base_dubai_aed"]))
        c.execute("INSERT OR IGNORE INTO latest_state VALUES (?,?,?,?,?,?,?)",
                  (p["hsn"], p["fallback_vashi"], p["base_dubai_aed"], p["demand"], p["supply"], "Cloud Auto-Init", now))

    c.execute("INSERT OR IGNORE INTO fx_state VALUES (?,?,?)", ("AED_INR", 25.32, now))
    c.execute("INSERT OR IGNORE INTO vessel_state VALUES (?,?,?,?,?,?,?)",
              ("INNSA-AEJEA", "JNPT-Jebel Ali Express", 3.8, 4, 20, "NORMAL", now))
    conn.commit()

def fetch_live_fx(conn) -> float:
    rate = 25.32
    for url in ["https://open.er-api.com/v6/latest/AED", "https://api.frankfurter.app/latest?from=AED&to=INR"]:
        try:
            r = requests.get(url, timeout=8).json()
            val = r.get("rates", {}).get("INR")
            if val:
                rate = round(float(val), 2)
                break
        except Exception:
            continue
    conn.execute("INSERT OR REPLACE INTO fx_state VALUES (?,?,?)", ("AED_INR", rate, datetime.now().isoformat()))
    conn.commit()
    return rate

def scrape_mumbai_rates() -> dict:
    scraped = {}
    try:
        resp = requests.get("https://vegetablemarketprice.com/market/mumbai/today", headers=HEADERS, timeout=12)
        soup = BeautifulSoup(resp.text, "html.parser")
        for row in soup.select("table tr"):
            cols = [td.get_text(" ", strip=True) for td in row.find_all(["td", "th"])]
            if len(cols) >= 2:
                veg = cols[0].lower()
                m = re.search(r"(\d+(?:\.\d+)?)", cols[1].replace(",", ""))
                if m:
                    scraped[veg] = float(m.group(1))
    except Exception:
        pass
    return scraped

def scrape_al_aweer_rates() -> dict:
    dubai_scraped = {}
    try:
        resp = requests.get("https://harvestgoldvf.com/al-aweer-market-prices/", headers=HEADERS, timeout=12)
        soup = BeautifulSoup(resp.text, "html.parser")
        for tr in soup.select("table tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if len(cols) >= 5 and cols[1].lower() == "india":
                prod = cols[0].lower()
                pack_txt = cols[2].lower()
                aed_pack_m = re.search(r"(\d+(?:\.\d+)?)", cols[3])
                aed_kg_m = re.search(r"(\d+(?:\.\d+)?)", cols[4])
                if aed_kg_m:
                    dubai_scraped[prod] = float(aed_kg_m.group(1))
                elif aed_pack_m:
                    pack_val = float(aed_pack_m.group(1))
                    if "25 nuts" in pack_txt:
                        dubai_scraped[prod] = round(pack_val / 13.0, 2)
                    elif "green chill" in prod:
                        dubai_scraped[prod] = round(pack_val / 3.8, 2)
                    elif "pomegranate" in prod:
                        dubai_scraped[prod] = round(pack_val / 3.5, 2)
    except Exception:
        pass

    try:
        resp = requests.get("https://ecomglobaltrade.com/liverates.aspx", headers=HEADERS, timeout=12)
        soup = BeautifulSoup(resp.text, "html.parser")
        for tr in soup.select("table tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if len(cols) >= 7 and cols[1].lower() == "india":
                prod = cols[3].lower()
                wt_m = re.search(r"(\d+(?:\.\d+)?)", cols[4])
                pr_m = re.search(r"(\d+(?:\.\d+)?)", cols[6])
                if wt_m and pr_m and float(wt_m.group(1)) > 0 and prod not in dubai_scraped:
                    dubai_scraped[prod] = round(float(pr_m.group(1)) / float(wt_m.group(1)), 2)
    except Exception:
        pass
    return dubai_scraped

def sync_all_rates():
    conn = get_db()
    init_db(conn)
    aed_inr = fetch_live_fx(conn)
    mumbai_live = scrape_mumbai_rates()
    dubai_live = scrape_al_aweer_rates()

    v_row = conn.execute("SELECT delay_hours FROM vessel_state WHERE lane='INNSA-AEJEA'").fetchone()
    delay_hrs = int(v_row[0] or 0) if v_row else 0
    surge = 1.15 if delay_hrs >= 12 else 1.0

    now_iso = datetime.now().isoformat()
    ts_short = datetime.now().strftime("%Y-%m-%d %H:%M")

    for p in HSN_PRODUCTS:
        v_match = None
        for label, val in mumbai_live.items():
            if any(k in label for k in p["india_keywords"]):
                v_match = val
                break

        if v_match and v_match > 2.0:
            vashi_inr = round(v_match * p.get("bulk_factor", 1.0), 2)
            ind_tag = "Mumbai Live"
        else:
            cur = conn.execute("SELECT vashi_inr FROM latest_state WHERE hsn=?", (p["hsn"],)).fetchone()
            vashi_inr = float(cur[0]) if cur else p["fallback_vashi"]
            ind_tag = "Bulk Benchmark"

        d_match = None
        for label, val in dubai_live.items():
            if any(k in label for k in p["dubai_keywords"]):
                d_match = val if val <= 16.0 else round(val / p["dubai_box_kg"], 2)
                break

        if d_match and p["min_valid_aed_kg"] <= d_match <= 25.0:
            dubai_aed = d_match
            uae_tag = "Al Aweer Live"
        else:
            ratio = vashi_inr / p["fallback_vashi"]
            dubai_aed = round(p["base_dubai_aed"] * (0.65 + 0.35 * ratio), 2)
            uae_tag = "Al Aweer Calibrated"

        source_note = f"{ind_tag} + {uae_tag} ({ts_short})"
        conn.execute("""UPDATE latest_state
                        SET vashi_inr=?, dubai_aed=?, source_note=?, updated_at=?
                        WHERE hsn=?""",
                     (vashi_inr, dubai_aed, source_note, now_iso, p["hsn"]))

        adj_raw = vashi_inr / (1.0 - p["waste"])
        sea_landed = adj_raw + p["extra_cost"] + p["sea_freight"]
        air_landed = adj_raw + p["extra_cost"] + p["air_freight"]
        realized = (dubai_aed * surge) * aed_inr
        sea_m = round(realized - sea_landed, 2)
        air_m = round(realized - air_landed, 2)
        tension = round(((p["demand"] - p["supply"]) / max(p["supply"], 1.0)) + (delay_hrs / 48.0), 2)

        conn.execute("""INSERT INTO price_history
                        (ts, hsn, vashi_inr, dubai_aed, aed_inr, air_margin, sea_margin, supply_tension)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (ts_short, p["hsn"], vashi_inr, dubai_aed, aed_inr, air_m, sea_m, tension))

    conn.commit()
    conn.close()
