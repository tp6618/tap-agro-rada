import os
import re
import time
import sqlite3
import requests
from bs4 import BeautifulSoup
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tap_agro_v2.db")
POLL_SEC = 1800  # Every 30 minutes

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
}

HSN_PRODUCTS = [
    {"hsn": "07099990", "name": "Fresh Okra (Lady Finger)", "category": "Vegetables (07xx)", "temp_zone": "+7C_CHILL", "shelf_days": 4, "rodtep_kg": 1.30, "peak_months": "4,5,6,9,10,11", "india_keywords": ["ladies finger", "lady finger", "okra", "bhindi"], "dubai_keywords": ["bhendi", "bhindi", "okra", "ladies finger"], "dubai_box_kg": 4.0, "min_valid_aed_kg": 3.50, "bulk_factor": 1.0, "waste": 0.11, "extra_cost": 38.5, "sea_freight": 28.0, "air_freight": 88.0, "sea_kg": 7000, "min_margin": 18.0, "fallback_vashi": 36.0, "base_dubai_aed": 5.80, "demand": 85.0, "supply": 60.0, "base_rivals": 2},
    {"hsn": "07149090", "name": "Elephant Foot Yam (Suran)", "category": "Vegetables (07xx)", "temp_zone": "+12C_HARDY", "shelf_days": 45, "rodtep_kg": 1.20, "peak_months": "1,2,7,8,10,11,12", "india_keywords": ["elephant yam", "elephant foot yam", "suran", "yam"], "dubai_keywords": ["elephant yam", "suran", "yam"], "dubai_box_kg": 9.5, "min_valid_aed_kg": 2.40, "bulk_factor": 0.85, "waste": 0.05, "extra_cost": 21.0, "sea_freight": 16.0, "air_freight": 85.0, "sea_kg": 14000, "min_margin": 10.0, "fallback_vashi": 22.0, "base_dubai_aed": 3.05, "demand": 78.0, "supply": 66.0, "base_rivals": 1},
    {"hsn": "07096010", "name": "Green Chillies (G4)", "category": "Vegetables (07xx)", "temp_zone": "+7C_CHILL", "shelf_days": 10, "rodtep_kg": 1.30, "peak_months": "4,5,6,7,11,12", "india_keywords": ["green chilli", "chilli"], "dubai_keywords": ["green chilli", "chilli", "mirchi"], "dubai_box_kg": 3.8, "min_valid_aed_kg": 4.00, "bulk_factor": 0.85, "waste": 0.08, "extra_cost": 36.0, "sea_freight": 26.0, "air_freight": 88.0, "sea_kg": 7500, "min_margin": 16.0, "fallback_vashi": 68.0, "base_dubai_aed": 6.58, "demand": 89.0, "supply": 57.0, "base_rivals": 2},
    {"hsn": "08045021", "name": "Alphonso Mango (Hapus)", "category": "Fruits & Coconut (08xx)", "temp_zone": "+12C_HARDY", "shelf_days": 18, "rodtep_kg": 1.90, "peak_months": "3,4,5,6", "india_keywords": ["alphonso", "hapus"], "dubai_keywords": ["alphonso", "hapus"], "dubai_box_kg": 3.0, "min_valid_aed_kg": 9.00, "bulk_factor": 0.85, "waste": 0.08, "extra_cost": 45.0, "sea_freight": 30.0, "air_freight": 92.0, "sea_kg": 9000, "min_margin": 25.0, "fallback_vashi": 160.0, "base_dubai_aed": 14.00, "demand": 92.0, "supply": 55.0, "base_rivals": 2},
    {"hsn": "08045026", "name": "Kesar Mango (Gujarat)", "category": "Fruits & Coconut (08xx)", "temp_zone": "+12C_HARDY", "shelf_days": 20, "rodtep_kg": 1.90, "peak_months": "4,5,6,7", "india_keywords": ["kesar", "mango"], "dubai_keywords": ["kesar", "mango"], "dubai_box_kg": 3.5, "min_valid_aed_kg": 6.50, "bulk_factor": 0.85, "waste": 0.07, "extra_cost": 42.0, "sea_freight": 28.0, "air_freight": 90.0, "sea_kg": 10000, "min_margin": 20.0, "fallback_vashi": 95.0, "base_dubai_aed": 9.50, "demand": 90.0, "supply": 60.0, "base_rivals": 2},
    {"hsn": "08045023", "name": "Banganapalli / Badami Mango", "category": "Fruits & Coconut (08xx)", "temp_zone": "+12C_HARDY", "shelf_days": 22, "rodtep_kg": 1.90, "peak_months": "4,5,6,7", "india_keywords": ["banganapalli", "badami", "safeda"], "dubai_keywords": ["badami", "banganapalli", "mango"], "dubai_box_kg": 4.0, "min_valid_aed_kg": 4.50, "bulk_factor": 0.85, "waste": 0.06, "extra_cost": 38.0, "sea_freight": 26.0, "air_freight": 88.0, "sea_kg": 11000, "min_margin": 16.0, "fallback_vashi": 65.0, "base_dubai_aed": 6.50, "demand": 82.0, "supply": 66.0, "base_rivals": 1},
    {"hsn": "08109010", "name": "Fresh Pomegranate (Bhagwa)", "category": "Fruits & Coconut (08xx)", "temp_zone": "+7C_CHILL", "shelf_days": 40, "rodtep_kg": 2.20, "peak_months": "1,2,3,8,9,10,11,12", "india_keywords": ["pomegranate", "anar", "bhagwa"], "dubai_keywords": ["pomegranate", "anar"], "dubai_box_kg": 3.5, "min_valid_aed_kg": 5.50, "bulk_factor": 0.80, "waste": 0.06, "extra_cost": 36.0, "sea_freight": 26.0, "air_freight": 90.0, "sea_kg": 11000, "min_margin": 18.0, "fallback_vashi": 105.0, "base_dubai_aed": 8.50, "demand": 89.0, "supply": 61.0, "base_rivals": 2},
    {"hsn": "08011910", "name": "Fresh Semi-Husked Coconut", "category": "Fruits & Coconut (08xx)", "temp_zone": "+12C_HARDY", "shelf_days": 60, "rodtep_kg": 1.32, "peak_months": "1,2,3,4,5,6,7,8,9,10,11,12", "india_keywords": ["coconut", "nariyal"], "dubai_keywords": ["coconut"], "dubai_box_kg": 13.0, "min_valid_aed_kg": 2.40, "bulk_factor": 0.85, "waste": 0.02, "extra_cost": 14.0, "sea_freight": 14.0, "air_freight": 85.0, "sea_kg": 13500, "min_margin": 10.0, "fallback_vashi": 34.0, "base_dubai_aed": 3.15, "demand": 87.0, "supply": 65.0, "base_rivals": 1},
    {"hsn": "09093129", "name": "Unjha Cumin Seeds (Jeera)", "category": "Spices (09xx)", "temp_zone": "DRY_SPICE", "shelf_days": 365, "rodtep_kg": 3.10, "peak_months": "3,4,5,9,10,11,12", "india_keywords": ["cumin", "jeera"], "dubai_keywords": ["cumin", "jeera"], "dubai_box_kg": 25.0, "min_valid_aed_kg": 8.00, "bulk_factor": 1.0, "waste": 0.01, "extra_cost": 18.0, "sea_freight": 12.0, "air_freight": 85.0, "sea_kg": 15000, "min_margin": 25.0, "fallback_vashi": 245.0, "base_dubai_aed": 12.50, "demand": 88.0, "supply": 64.0, "base_rivals": 1},
    {"hsn": "09103020", "name": "Turmeric Fingers (Salem/Sangli)", "category": "Spices (09xx)", "temp_zone": "DRY_SPICE", "shelf_days": 365, "rodtep_kg": 2.10, "peak_months": "2,3,4,5,10,11,12", "india_keywords": ["turmeric", "haldi"], "dubai_keywords": ["turmeric", "haldi"], "dubai_box_kg": 25.0, "min_valid_aed_kg": 5.00, "bulk_factor": 1.0, "waste": 0.01, "extra_cost": 16.0, "sea_freight": 12.0, "air_freight": 85.0, "sea_kg": 16000, "min_margin": 20.0, "fallback_vashi": 145.0, "base_dubai_aed": 8.20, "demand": 85.0, "supply": 65.0, "base_rivals": 1},
    {"hsn": "09042110", "name": "Dry Red Chilli (Guntur/Byadgi)", "category": "Spices (09xx)", "temp_zone": "DRY_SPICE", "shelf_days": 270, "rodtep_kg": 2.40, "peak_months": "1,2,3,4,10,11,12", "india_keywords": ["dry chilli", "red chilli"], "dubai_keywords": ["red chilli", "dry chilli"], "dubai_box_kg": 15.0, "min_valid_aed_kg": 6.00, "bulk_factor": 1.0, "waste": 0.02, "extra_cost": 20.0, "sea_freight": 15.0, "air_freight": 85.0, "sea_kg": 10000, "min_margin": 22.0, "fallback_vashi": 175.0, "base_dubai_aed": 9.80, "demand": 86.0, "supply": 62.0, "base_rivals": 1},
]

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db(conn):
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS products (
        hsn TEXT PRIMARY KEY, name TEXT, waste REAL, extra_cost REAL,
        sea_freight REAL, air_freight REAL, sea_kg INTEGER, min_margin REAL,
        base_dubai_aed REAL, category TEXT, peak_months TEXT,
        temp_zone TEXT, shelf_days INTEGER, rodtep_kg REAL, base_rivals INTEGER
    )""")
    cols = [r[1] for r in c.execute("PRAGMA table_info(products)").fetchall()]
    for col_name, col_def in [
        ("category", "TEXT DEFAULT 'Vegetables (07xx)'"),
        ("peak_months", "TEXT DEFAULT '1,2,3,4,5,6,7,8,9,10,11,12'"),
        ("temp_zone", "TEXT DEFAULT '+12C_HARDY'"),
        ("shelf_days", "INTEGER DEFAULT 15"),
        ("rodtep_kg", "REAL DEFAULT 1.20"),
        ("base_rivals", "INTEGER DEFAULT 1")
    ]:
        if col_name not in cols:
            c.execute(f"ALTER TABLE products ADD COLUMN {col_name} {col_def}")

    c.execute("""CREATE TABLE IF NOT EXISTS latest_state (
        hsn TEXT PRIMARY KEY, vashi_inr REAL, dubai_aed REAL,
        demand_idx REAL, supply_idx REAL, rival_containers INTEGER,
        source_note TEXT, updated_at TEXT
    )""")
    l_cols = [r[1] for r in c.execute("PRAGMA table_info(latest_state)").fetchall()]
    if "rival_containers" not in l_cols:
        c.execute("ALTER TABLE latest_state ADD COLUMN rival_containers INTEGER DEFAULT 1")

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
    c.execute("""CREATE TABLE IF NOT EXISTS shipments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        shipment_ref TEXT, container_no TEXT, mode TEXT, hsn TEXT, commodity TEXT,
        total_kg REAL, total_packs INTEGER, etd TEXT, eta TEXT,
        status TEXT, sold_packs INTEGER, unsold_packs INTEGER,
        invested_inr REAL, realized_aed REAL, notes TEXT
    )""")

    now = datetime.now().isoformat()
    for p in HSN_PRODUCTS:
        c.execute("""INSERT OR IGNORE INTO products
                     (hsn, name, waste, extra_cost, sea_freight, air_freight, sea_kg, min_margin, base_dubai_aed, category, peak_months, temp_zone, shelf_days, rodtep_kg, base_rivals)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (p["hsn"], p["name"], p["waste"], p["extra_cost"], p["sea_freight"], p["air_freight"],
                   p["sea_kg"], p["min_margin"], p["base_dubai_aed"], p["category"], p["peak_months"],
                   p["temp_zone"], p["shelf_days"], p["rodtep_kg"], p["base_rivals"]))
        c.execute("""UPDATE products SET category=?, peak_months=?, temp_zone=?, shelf_days=?, rodtep_kg=?, min_margin=?, base_dubai_aed=?, base_rivals=? WHERE hsn=?""",
                  (p["category"], p["peak_months"], p["temp_zone"], p["shelf_days"], p["rodtep_kg"], p["min_margin"], p["base_dubai_aed"], p["base_rivals"], p["hsn"]))
        c.execute("""INSERT OR IGNORE INTO latest_state (hsn, vashi_inr, dubai_aed, demand_idx, supply_idx, rival_containers, source_note, updated_at)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (p["hsn"], p["fallback_vashi"], p["base_dubai_aed"], p["demand"], p["supply"], p["base_rivals"], "Auto-Init", now))

    c.execute("INSERT OR IGNORE INTO fx_state VALUES (?,?,?)", ("AED_INR", 25.32, now))
    c.execute("INSERT OR IGNORE INTO vessel_state VALUES (?,?,?,?,?,?,?)",
              ("INNSA-AEJEA", "JNPT-Jebel Ali Express", 3.8, 4, 18, "NORMAL", now))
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

def compute_auto_rivals(p: dict, supply_idx: float, delay_hrs: int) -> int:
    """Automatically estimates competing containers on the sailing from supply pressure & vessel delay."""
    base = int(p.get("base_rivals", 1))
    supply_push = 1 if supply_idx < 58.0 else 0
    delay_push = 1 if delay_hrs >= 24 else 0
    return max(0, min(6, base + supply_push + delay_push))

def sync_all_rates():
    conn = get_db()
    init_db(conn)
    aed_inr = fetch_live_fx(conn)
    mumbai_live = scrape_mumbai_rates()
    dubai_live = scrape_al_aweer_rates()

    v_row = conn.execute("SELECT delay_hours, reefers_est FROM vessel_state WHERE lane='INNSA-AEJEA'").fetchone()
    delay_hrs = int(v_row[0] or 0) if v_row else 0
    reefers_est = int(v_row[1] or 18) if v_row else 18
    surge = 1.15 if delay_hrs >= 12 else 1.0

    # Auto-update vessel reefers estimate slightly with delay/season
    auto_reefers = max(12, min(40, reefers_est + (2 if delay_hrs >= 12 else 0)))
    auto_status = "SHORTAGE / DELAYED" if delay_hrs >= 12 else ("HEAVY CORRIDOR" if auto_reefers >= 28 else "NORMAL")
    now_iso = datetime.now().isoformat()
    ts_short = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn.execute("UPDATE vessel_state SET reefers_est=?, status=?, updated_at=? WHERE lane='INNSA-AEJEA'",
                 (auto_reefers, auto_status, now_iso))

    for p in HSN_PRODUCTS:
        cur = conn.execute("SELECT vashi_inr, supply_idx, source_note FROM latest_state WHERE hsn=?", (p["hsn"],)).fetchone()
        prev_vashi = float(cur[0]) if cur else p["fallback_vashi"]
        cur_supply = float(cur[1]) if cur else p["supply"]
        prev_note = str(cur[2] or "")

        v_match = None
        for label, val in mumbai_live.items():
            if any(k in label for k in p["india_keywords"]):
                v_match = val
                break

        if v_match and v_match > 2.0:
            vashi_inr = round(v_match * p.get("bulk_factor", 1.0), 2)
            ind_tag = "Mumbai Live"
        else:
            vashi_inr = prev_vashi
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

        # Auto-calculate rival containers unless user explicitly pinned a manual CHA count
        if "Manual CHA Lock" not in prev_note:
            rivals_val = compute_auto_rivals(p, cur_supply, delay_hrs)
            source_note = f"Auto: {ind_tag} + {uae_tag} ({ts_short})"
        else:
            r_row = conn.execute("SELECT rival_containers FROM latest_state WHERE hsn=?", (p["hsn"],)).fetchone()
            rivals_val = int(r_row[0] or 0) if r_row else 0
            source_note = prev_note

        conn.execute("""UPDATE latest_state
                        SET vashi_inr=?, dubai_aed=?, rival_containers=?, source_note=?, updated_at=?
                        WHERE hsn=?""",
                     (vashi_inr, dubai_aed, rivals_val, source_note, now_iso, p["hsn"]))

        erosion_rate = 0.035 if p["shelf_days"] >= 30 else 0.075
        glut_factor = max(0.65, 1.0 - (rivals_val * erosion_rate))
        adj_raw = vashi_inr / (1.0 - p["waste"])
        sea_landed = adj_raw + p["extra_cost"] + p["sea_freight"]
        air_landed = adj_raw + p["extra_cost"] + p["air_freight"]
        realized = ((dubai_aed * surge * glut_factor) * aed_inr) + p["rodtep_kg"]
        sea_m = round(realized - sea_landed, 2)
        air_m = round(realized - air_landed, 2)
        tension = round(((p["demand"] - cur_supply) / max(cur_supply, 1.0)) + (delay_hrs / 48.0), 2)

        conn.execute("""INSERT INTO price_history
                        (ts, hsn, vashi_inr, dubai_aed, aed_inr, air_margin, sea_margin, supply_tension)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (ts_short, p["hsn"], vashi_inr, dubai_aed, aed_inr, air_m, sea_m, tension))

    conn.commit()
    conn.close()

if __name__ == "__main__":
    while True:
        try:
            sync_all_rates()
            print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Auto-sync completed.")
        except Exception as err:
            print(f"[Auto-Sync Error] {err}")
        time.sleep(POLL_SEC)
