import os
import sqlite3
import importlib
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
import collector

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tap_agro_v2.db")

st.set_page_config(page_title="TAP Agro Global Exim | Command Center", layout="wide")

def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=20, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    collector.init_db(conn)
    return conn

conn = get_conn()

prod_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
hist_count = conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0]
if prod_count < 11 or hist_count == 0:
    importlib.reload(collector)
    collector.sync_all_rates()

fx_row = conn.execute("SELECT rate, updated_at FROM fx_state WHERE pair='AED_INR'").fetchone()
aed_inr = float(fx_row[0]) if fx_row else 25.32

v_row = conn.execute("SELECT vessel_name, eta_days, delay_hours, reefers_est, status FROM vessel_state WHERE lane='INNSA-AEJEA'").fetchone()
v_name, eta_days, delay_hrs, reefers_est, v_status = v_row if v_row else ("JNPT-Jebel Ali Express", 3.8, 4, 18, "NORMAL")

top_l, top_r = st.columns([4, 1])
with top_l:
    st.title("TAP Agro Global Exim — Export Arbitrage & Vessel Glut Control Tower")
    st.caption(f"Live AED/INR: ₹{aed_inr} | Lane: INNSA -> AEJEA ({v_name}) | Delay: {delay_hrs}h | Active Month: {datetime.now().strftime('%B %Y')}")
with top_r:
    if st.button("Sync Live Rates Now"):
        importlib.reload(collector)
        collector.sync_all_rates()
        st.rerun()

df_all = pd.read_sql("""
    SELECT p.*, s.vashi_inr, s.dubai_aed, s.demand_idx, s.supply_idx, s.rival_containers, s.source_note, s.updated_at
    FROM products p JOIN latest_state s ON p.hsn = s.hsn
""", conn)

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Live 11-HSN Arbitrage Matrix",
    "2. Vessel Glut Shield & Mixed Container",
    "3. Month-Wise Peak Margin Planner",
    "4. Shipments on the Way & Dubai Stock",
    "5. CHA & Export Compliance Checklist"
])

# --- TAB 1: LIVE 11-HSN ARBITRAGE MATRIX ---
with tab1:
    cat_filter = st.radio(
        "Filter Portfolio",
        ["All (11 HSNs)", "Vegetables (07xx)", "Fruits & Coconut (08xx)", "Spices (09xx)"],
        horizontal=True
    )
    df_view = df_all if cat_filter == "All (11 HSNs)" else df_all[df_all["category"] == cat_filter]

    cur_month = str(datetime.now().month)
    surge = 1.15 if delay_hrs >= 12 else 1.0
    matrix_rows = []
    for _, r in df_view.iterrows():
        rivals = int(r["rival_containers"] or 0)
        # Each rival container on the same vessel erodes spot floor price (~7% for short-life, ~3.5% for hardy/spices)
        erosion_rate = 0.035 if r["shelf_days"] >= 30 else 0.075
        glut_factor = max(0.65, 1.0 - (rivals * erosion_rate))

        adj_raw = r["vashi_inr"] / (1.0 - r["waste"])
        sea_landed = adj_raw + r["extra_cost"] + r["sea_freight"]
        air_landed = adj_raw + r["extra_cost"] + r["air_freight"]
        eff_dubai_aed = round(r["dubai_aed"] * surge * glut_factor, 2)
        realized = (eff_dubai_aed * aed_inr) + r["rodtep_kg"]

        sea_m = round(realized - sea_landed, 2)
        air_m = round(realized - air_landed, 2)
        cap_lakh = round((sea_landed * r["sea_kg"]) / 100000.0, 2)
        fcl_lakh = round((sea_m * r["sea_kg"]) / 100000.0, 2)
        is_peak = cur_month in str(r["peak_months"]).split(",")

        if rivals >= 3 and r["shelf_days"] < 30:
            signal = f"GLUT WARNING ({rivals} Rivals) - DELAY/MIX"
        elif delay_hrs >= 12 and air_m >= r["min_margin"]:
            signal = "AIR SURGE BUY"
        elif sea_m >= r["min_margin"]:
            signal = "CONTAINER BUY" if rivals < 3 else "BUFFER HOLD / MIX LOAD"
        elif air_m >= r["min_margin"]:
            signal = "AIR BUY"
        else:
            signal = "HOLD"

        matrix_rows.append({
            "Category": r["category"],
            "HSN": r["hsn"],
            "Commodity": r["name"],
            "Season": "PEAK MONTH" if is_peak else "Standard",
            "Rivals on Ship": rivals,
            "India Bulk (₹/kg)": r["vashi_inr"],
            "Adj. Dubai (AED/kg)": eff_dubai_aed,
            "Sea C&F (₹/kg)": round(sea_landed, 2),
            "Sea Net + RoDTEP (₹/kg)": sea_m,
            "FCL Capital (₹ L)": cap_lakh,
            "FCL Profit (₹ L)": fcl_lakh,
            "Signal": signal
        })
    st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

# --- TAB 2: VESSEL GLUT SHIELD & MIXED CONTAINER BUILDER ---
with tab2:
    st.subheader("Rival Vessel Load Check & Mixed-Container Risk Shield")
    st.info("Before stuffing a container, check with your JNPT CHA or Dubai clearing agent how many rival containers of the same crop are booked on your vessel. Log those numbers below to test arrival price impact.")

    c_left, c_right = st.columns([1, 1])
    with c_left:
        st.markdown("**1. Log Rival Containers on Upcoming Vessel**")
        with st.form("rival_form"):
            r_target = st.selectbox("Select Commodity to Check", df_all["hsn"] + " - " + df_all["name"], key="riv_sel")
            r_code = r_target.split(" - ")[0]
            r_cur = df_all[df_all["hsn"] == r_code].iloc[0]
            riv_in = st.number_input("Rival Containers of Same Crop on This Vessel", min_value=0, max_value=15, value=int(r_cur["rival_containers"] or 0), step=1)
            v_price_in = st.number_input("India Bulk Procurement (₹/kg)", min_value=1.0, max_value=2000.0, value=float(r_cur["vashi_inr"]), step=1.0)
            d_price_in = st.number_input("Current Al Aweer Spot Rate (AED/kg)", min_value=0.5, max_value=200.0, value=float(r_cur["dubai_aed"]), step=0.1)
            if st.form_submit_button("Update Vessel Competition & Recalculate"):
                conn.execute("""UPDATE latest_state
                                SET rival_containers=?, vashi_inr=?, dubai_aed=?, source_note='CHA Vessel Check', updated_at=?
                                WHERE hsn=?""",
                             (riv_in, v_price_in, d_price_in, datetime.now().isoformat(), r_code))
                conn.commit()
                st.success(f"Updated rival vessel count for {r_code}.")
                st.rerun()

    with c_right:
        st.markdown("**2. Compatible-Temperature Mixed Container Simulator (Anti-Glut Load)**")
        mix_preset = st.selectbox("Choose Safe Mixed-Container Preset", [
            "+12°C Hardy Mix (8,000 kg Suran + 4,000 kg Coconut + 2,000 kg Kesar Mango)",
            "+7°C Chill Mix (5,500 kg Pomegranate + 1,500 kg Okra + 1,000 kg Green Chilli)",
            "Dry Spice FCL Mix (7,000 kg Unjha Cumin + 5,000 kg Turmeric + 3,000 kg Dry Chilli)"
        ])
        if "+12°C" in mix_preset:
            legs = [("07149090", 8000), ("08011910", 4000), ("08045026", 2000)]
        elif "+7°C" in mix_preset:
            legs = [("08109010", 5500), ("07099990", 1500), ("07096010", 1000)]
        else:
            legs = [("09093129", 7000), ("09103020", 5000), ("09042110", 3000)]

        mix_rows = []
        tot_cap, tot_prof = 0.0, 0.0
        for h_code, wt in legs:
            item = df_all[df_all["hsn"] == h_code].iloc[0]
            rivals = int(item["rival_containers"] or 0)
            erosion = 0.035 if item["shelf_days"] >= 30 else 0.075
            glut_f = max(0.65, 1.0 - (rivals * erosion))
            sea_c = (item["vashi_inr"] / (1.0 - item["waste"])) + item["extra_cost"] + item["sea_freight"]
            real_inr = (item["dubai_aed"] * glut_f * aed_inr) + item["rodtep_kg"]
            net_kg = round(real_inr - sea_c, 2)
            leg_cap = round((sea_c * wt) / 100000.0, 2)
            leg_prof = round((net_kg * wt) / 100000.0, 2)
            tot_cap += leg_cap
            tot_prof += leg_prof
            mix_rows.append({
                "Commodity": item["name"],
                "Load (kg)": wt,
                "Rivals": rivals,
                "Net Margin (₹/kg)": net_kg,
                "Capital (₹ L)": leg_cap,
                "Est. Profit (₹ L)": leg_prof
            })
        st.dataframe(pd.DataFrame(mix_rows), use_container_width=True, hide_index=True)
        m1, m2 = st.columns(2)
        m1.metric("Total Mixed Container Capital", f"₹{tot_cap:.2f} Lakh")
        m2.metric("Total Mixed Container Net Profit", f"₹{tot_prof:.2f} Lakh")

# --- TAB 3: MONTH-WISE MARGIN PLANNER ---
with tab3:
    st.subheader("12-Month Export Margin & Harvest Calendar (India -> Dubai)")
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    sel_month_name = st.selectbox("Select Target Dispatch Month", month_names, index=datetime.now().month - 1)
    sel_m_num = str(month_names.index(sel_month_name) + 1)

    cal_rows = []
    for _, r in df_all.iterrows():
        peaks = str(r["peak_months"]).split(",")
        in_peak = sel_m_num in peaks
        sea_landed = (r["vashi_inr"] / (1.0 - r["waste"])) + r["extra_cost"] + r["sea_freight"]
        base_net = ((r["dubai_aed"] * aed_inr) + r["rodtep_kg"]) - sea_landed
        seasonal_net = round(base_net * (1.20 if in_peak else 0.88), 2)
        fcl_profit = round((seasonal_net * r["sea_kg"]) / 100000.0, 2)
        peak_labels = ", ".join([month_names[int(m)-1] for m in peaks if m.isdigit()])
        cal_rows.append({
            "Priority": "PEAK MARGIN MONTH" if in_peak else "Standard Window",
            "Category": r["category"],
            "Commodity": r["name"],
            "Temp Zone": r["temp_zone"],
            "Est. Net Margin (₹/kg)": seasonal_net,
            "Est. FCL Profit (₹ Lakh)": fcl_profit,
            "Best Months": peak_labels
        })
    cal_df = pd.DataFrame(cal_rows).sort_values(by=["Priority", "Est. FCL Profit (₹ Lakh)"], ascending=[True, False])
    st.dataframe(cal_df, use_container_width=True, hide_index=True)

# --- TAB 4: SHIPMENTS ON THE WAY & DUBAI FLOOR INVENTORY ---
with tab4:
    st.subheader("Live Shipments on the Way & Dubai Cash-and-Carry Stock")
    ship_df = pd.read_sql("SELECT * FROM shipments ORDER BY id DESC", conn)

    in_transit_kg = ship_df[ship_df["status"] == "IN TRANSIT"]["total_kg"].sum() if not ship_df.empty else 0
    dubai_unsold_packs = ship_df[ship_df["status"] == "AT AL AWEER FLOOR"]["unsold_packs"].sum() if not ship_df.empty else 0
    active_cap_lakh = round((ship_df[ship_df["status"].isin(["PACKING / STUFFING", "IN TRANSIT", "JEBEL ALI CUSTOMS", "AT AL AWEER FLOOR"])]["invested_inr"].sum() / 100000.0), 2) if not ship_df.empty else 0.0
    total_realized_aed = round(ship_df["realized_aed"].sum(), 2) if not ship_df.empty else 0.0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Cargo on the Way (In Transit)", f"{in_transit_kg:,.0f} kg")
    k2.metric("Unsold Packs at Dubai Floor", f"{dubai_unsold_packs:,} packs")
    k3.metric("Active Capital Deployed", f"₹{active_cap_lakh:.2f} Lakh")
    k4.metric("Total AED Collected", f"AED {total_realized_aed:,.0f}")

    if not ship_df.empty:
        st.dataframe(ship_df, use_container_width=True, hide_index=True)
    else:
        st.info("No active shipments logged yet. Add your first container or air shipment below.")

    col_add, col_upd = st.columns(2)
    with col_add:
        st.markdown("**Log New Shipment (Packing / Sailed)**")
        with st.form("add_ship_form"):
            s_ref = st.text_input("Invoice / Shipment Ref", value=f"TAP-{datetime.now().strftime('%m%d')}-01")
            s_cont = st.text_input("Container No. / AWB", value="MSKU1234567 (20ft Reefer)")
            s_mode = st.selectbox("Mode", ["20ft Reefer (+12°C Hardy Mix)", "20ft Reefer (+7°C Chill Mix)", "20ft Dry FCL (Spices)", "Air Cargo (BOM-DXB)"])
            s_prod = st.selectbox("Primary Commodity", df_all["hsn"] + " - " + df_all["name"])
            s_kg = st.number_input("Net Weight (kg)", min_value=50.0, max_value=30000.0, value=14000.0, step=100.0)
            s_packs = st.number_input("Total Cartons / Bags", min_value=1, max_value=10000, value=1470, step=10)
            s_inv = st.number_input("Total Invested Cost (₹ INR)", min_value=1000.0, max_value=10000000.0, value=820000.0, step=5000.0)
            s_etd = st.text_input("ETD Date (India)", value=datetime.now().strftime("%Y-%m-%d"))
            s_eta = st.text_input("ETA Date (Dubai)", value=(datetime.now() + timedelta(days=4)).strftime("%Y-%m-%d"))
            if st.form_submit_button("Log Shipment"):
                h_code, c_name = s_prod.split(" - ")[0], s_prod.split(" - ")[1]
                conn.execute("""INSERT INTO shipments
                    (shipment_ref, container_no, mode, hsn, commodity, total_kg, total_packs, etd, eta, status, sold_packs, unsold_packs, invested_inr, realized_aed, notes)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (s_ref, s_cont, s_mode, h_code, c_name, s_kg, s_packs, s_etd, s_eta, "IN TRANSIT", 0, s_packs, s_inv, 0.0, "Sailed from JNPT"))
                conn.commit()
                st.success(f"Logged {s_ref}.")
                st.rerun()

    with col_upd:
        st.markdown("**Update Shipment & Dubai Cash-and-Carry Sales**")
        if not ship_df.empty:
            with st.form("upd_ship_form"):
                sel_ship = st.selectbox("Select Shipment", ship_df["id"].astype(str) + " | " + ship_df["shipment_ref"] + " (" + ship_df["commodity"] + ")")
                sid = int(sel_ship.split(" | ")[0])
                s_row = ship_df[ship_df["id"] == sid].iloc[0]
                statuses = ["PACKING / STUFFING", "IN TRANSIT", "JEBEL ALI CUSTOMS", "AT AL AWEER FLOOR", "SETTLED & CLOSED"]
                idx = statuses.index(s_row["status"]) if s_row["status"] in statuses else 1
                new_stat = st.selectbox("Status", statuses, index=idx)
                sold_p = st.number_input("Packs Sold in Dubai", min_value=0, max_value=int(s_row["total_packs"]), value=int(s_row["sold_packs"]))
                real_aed = st.number_input("Cash Collected in Dubai (AED)", min_value=0.0, max_value=1000000.0, value=float(s_row["realized_aed"]), step=500.0)
                note_in = st.text_input("Floor Notes", value=str(s_row["notes"]))
                if st.form_submit_button("Save Floor Update"):
                    unsold_p = max(0, int(s_row["total_packs"]) - int(sold_p))
                    conn.execute("""UPDATE shipments
                                    SET status=?, sold_packs=?, unsold_packs=?, realized_aed=?, notes=?
                                    WHERE id=?""",
                                 (new_stat, sold_p, unsold_p, real_aed, note_in, sid))
                    conn.commit()
                    st.success("Updated shipment & floor inventory.")
                    st.rerun()

# --- TAB 5: CHA & EXPORT COMPLIANCE CHECKLIST ---
with tab5:
    st.subheader("Pre-Shipment & CHA Document Control Checklist")
    st.checkbox("1. CHA Vessel Glut Check Completed (Confirmed <3 rival containers of same crop on vessel)")
    st.checkbox("2. NABL Lab MRL Pesticide / Aflatoxin Report Passed & Uploaded")
    st.checkbox("3. Bilingual Arabic + English Labels Printed on All Cartons/Bags (UAE.S GSO 9:2013)")
    st.checkbox("4. Commercial Invoice, Packing List & Zero-Rated GST LUT Invoice Verified")
    st.checkbox("5. CHA Draft Shipping Bill Checked: HSN Code, AD Code & 'RODTEPY' Flag Selected")
    st.checkbox("6. Phytosanitary Certificate (PQMS) & CEPA Certificate of Origin (DGFT e-COO) Issued")
    st.checkbox("7. Full Scanned PDF Set Sent to Dubai Relative 48 Hours Before Jebel Ali ETA for ZAD Clearance")
    st.checkbox("8. 2 USB Temperature Data Loggers Placed Inside Reefer & RFID e-Seal Photo Logged")
