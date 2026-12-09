import os
import sqlite3
import importlib
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
import collector

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tap_agro_v2.db")

st.set_page_config(page_title="TAP Agro Global Exim | Auto Command Center", layout="wide")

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
    st.title("TAP Agro Global Exim — Automated Export & Shipment Command Center")
    st.caption(f"Auto-Sync Active (Every 30m) | AED/INR: ₹{aed_inr} | Lane: INNSA -> AEJEA ({v_name}) | Month: {datetime.now().strftime('%B %Y')}")
with top_r:
    if st.button("Force Sync Now"):
        importlib.reload(collector)
        collector.sync_all_rates()
        st.rerun()

df_all = pd.read_sql("""
    SELECT p.*, s.vashi_inr, s.dubai_aed, s.demand_idx, s.supply_idx, s.rival_containers, s.source_note, s.updated_at
    FROM products p JOIN latest_state s ON p.hsn = s.hsn
""", conn)

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Auto Live Matrix (11 HSNs)",
    "2. Auto Glut Shield & Mixed Loads",
    "3. Month-Wise Margin Calendar",
    "4. Shipments on the Way & Dubai Stock"
])

@st.fragment(run_every=1800)
def render_live_matrix(df_src, cur_aed_inr, cur_delay_hrs):
    cat_filter = st.radio(
        "Category Filter",
        ["All (11 HSNs)", "Vegetables (07xx)", "Fruits & Coconut (08xx)", "Spices (09xx)"],
        horizontal=True
    )
    df_view = df_src if cat_filter == "All (11 HSNs)" else df_src[df_src["category"] == cat_filter]

    cur_month = str(datetime.now().month)
    surge = 1.15 if cur_delay_hrs >= 12 else 1.0
    rows = []
    for _, r in df_view.iterrows():
        rivals = int(r["rival_containers"] or 0)
        erosion = 0.035 if r["shelf_days"] >= 30 else 0.075
        glut_f = max(0.65, 1.0 - (rivals * erosion))

        adj_raw = r["vashi_inr"] / (1.0 - r["waste"])
        sea_landed = adj_raw + r["extra_cost"] + r["sea_freight"]
        air_landed = adj_raw + r["extra_cost"] + r["air_freight"]
        eff_aed = round(r["dubai_aed"] * surge * glut_f, 2)
        realized = (eff_aed * cur_aed_inr) + r["rodtep_kg"]

        sea_m = round(realized - sea_landed, 2)
        air_m = round(realized - air_landed, 2)
        cap_lakh = round((sea_landed * r["sea_kg"]) / 100000.0, 2)
        fcl_lakh = round((sea_m * r["sea_kg"]) / 100000.0, 2)
        is_peak = cur_month in str(r["peak_months"]).split(",")

        if rivals >= 3 and r["shelf_days"] < 30:
            auto_sig = f"AUTO GLUT HOLD ({rivals} Rivals)"
        elif cur_delay_hrs >= 12 and air_m >= r["min_margin"]:
            auto_sig = "AIR SURGE BUY"
        elif sea_m >= r["min_margin"]:
            auto_sig = "CONTAINER BUY" if rivals < 3 else "AUTO MIX LOAD"
        elif air_m >= r["min_margin"]:
            auto_sig = "AIR BUY"
        else:
            auto_sig = "HOLD"

        rows.append({
            "Category": r["category"],
            "HSN": r["hsn"],
            "Commodity": r["name"],
            "Season": "PEAK MONTH" if is_peak else "Standard",
            "Rivals Est.": rivals,
            "India (₹/kg)": r["vashi_inr"],
            "Adj. Dubai (AED/kg)": eff_aed,
            "Sea Net (₹/kg)": sea_m,
            "FCL Capital (₹ L)": cap_lakh,
            "FCL Profit (₹ L)": fcl_lakh,
            "Auto Signal": auto_sig
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

with tab1:
    render_live_matrix(df_all, aed_inr, delay_hrs)

with tab2:
    st.subheader("Automated Vessel Glut Shield & Mixed Container Protection")
    st.caption("Rival container counts are auto-estimated from corridor pressure and can also be locked from your CHA's live vessel report.")

    c_l, c_r = st.columns(2)
    with c_l:
        with st.form("cha_lock_form"):
            target = st.selectbox("Commodity", df_all["hsn"] + " - " + df_all["name"])
            t_code = target.split(" - ")[0]
            cur_r = df_all[df_all["hsn"] == t_code].iloc[0]
            lock_rivals = st.number_input("CHA Confirmed Rival Containers on Vessel", min_value=0, max_value=15, value=int(cur_r["rival_containers"] or 0))
            lock_mode = st.checkbox("Lock Manual CHA Count (prevent auto-overwrite on next sync)", value="Manual CHA Lock" in str(cur_r["source_note"]))
            if st.form_submit_button("Save Vessel Load State"):
                note_val = f"Manual CHA Lock ({datetime.now().strftime('%H:%M')})" if lock_mode else f"Auto ({datetime.now().strftime('%H:%M')})"
                conn.execute("UPDATE latest_state SET rival_containers=?, source_note=?, updated_at=? WHERE hsn=?",
                             (lock_rivals, note_val, datetime.now().isoformat(), t_code))
                conn.commit()
                st.success(f"Updated {t_code} rival container count to {lock_rivals}.")
                st.rerun()

    with c_r:
        mix_choice = st.selectbox("Recommended Anti-Glut Mixed Load", [
            "+12°C Hardy Mix (8T Suran + 4T Coconut + 2T Kesar Mango)",
            "+7°C Chill Mix (5.5T Pomegranate + 1.5T Okra + 1T Green Chilli)",
            "Dry Spice FCL Mix (7T Unjha Cumin + 5T Turmeric + 3T Dry Chilli)"
        ])
        legs = (
            [("07149090", 8000), ("08011910", 4000), ("08045026", 2000)] if "+12°C" in mix_choice
            else ([("08109010", 5500), ("07099990", 1500), ("07096010", 1000)] if "+7°C" in mix_choice
                  else [("09093129", 7000), ("09103020", 5000), ("09042110", 3000)])
        )
        m_rows, t_cap, t_prof = [], 0.0, 0.0
        for h_c, w_kg in legs:
            it = df_all[df_all["hsn"] == h_c].iloc[0]
            riv = int(it["rival_containers"] or 0)
            er = 0.035 if it["shelf_days"] >= 30 else 0.075
            gf = max(0.65, 1.0 - (riv * er))
            sc = (it["vashi_inr"] / (1.0 - it["waste"])) + it["extra_cost"] + it["sea_freight"]
            nk = round(((it["dubai_aed"] * gf * aed_inr) + it["rodtep_kg"]) - sc, 2)
            lc = round((sc * w_kg) / 100000.0, 2)
            lp = round((nk * w_kg) / 100000.0, 2)
            t_cap += lc
            t_prof += lp
            m_rows.append({"Commodity": it["name"], "Kg": w_kg, "Net ₹/kg": nk, "Capital ₹L": lc, "Profit ₹L": lp})
        st.dataframe(pd.DataFrame(m_rows), use_container_width=True, hide_index=True)
        st.metric("Protected Mixed Load Net Profit", f"₹{t_prof:.2f} Lakh (Capital: ₹{t_cap:.2f} Lakh)")

with tab3:
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    sel_m = st.selectbox("Dispatch Month", months, index=datetime.now().month - 1)
    m_num = str(months.index(sel_m) + 1)
    c_rows = []
    for _, r in df_all.iterrows():
        peaks = str(r["peak_months"]).split(",")
        is_p = m_num in peaks
        sc = (r["vashi_inr"] / (1.0 - r["waste"])) + r["extra_cost"] + r["sea_freight"]
        bn = ((r["dubai_aed"] * aed_inr) + r["rodtep_kg"]) - sc
        sn = round(bn * (1.20 if is_p else 0.88), 2)
        c_rows.append({
            "Status": "PEAK MARGIN MONTH" if is_p else "Standard",
            "Category": r["category"],
            "Commodity": r["name"],
            "Est. Net ₹/kg": sn,
            "Est. FCL Profit (₹L)": round((sn * r["sea_kg"]) / 100000.0, 2),
            "Peak Months": ", ".join([months[int(x)-1] for x in peaks if x.isdigit()])
        })
    st.dataframe(pd.DataFrame(c_rows).sort_values(by=["Status", "Est. FCL Profit (₹L)"], ascending=[True, False]), use_container_width=True, hide_index=True)

with tab4:
    ship_df = pd.read_sql("SELECT * FROM shipments ORDER BY id DESC", conn)
    in_tr = ship_df[ship_df["status"] == "IN TRANSIT"]["total_kg"].sum() if not ship_df.empty else 0
    unsold_p = ship_df[ship_df["status"] == "AT AL AWEER FLOOR"]["unsold_packs"].sum() if not ship_df.empty else 0
    locked_l = round(ship_df[ship_df["status"].isin(["PACKING / STUFFING", "IN TRANSIT", "JEBEL ALI CUSTOMS", "AT AL AWEER FLOOR"])]["invested_inr"].sum() / 100000.0, 2) if not ship_df.empty else 0.0
    col_aed = round(ship_df["realized_aed"].sum(), 2) if not ship_df.empty else 0.0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Cargo on the Way", f"{in_tr:,.0f} kg")
    k2.metric("Unsold Packs in Dubai", f"{unsold_p:,}")
    k3.metric("Working Capital Active", f"₹{locked_l:.2f} Lakh")
    k4.metric("AED Realized", f"AED {col_aed:,.0f}")

    if not ship_df.empty:
        st.dataframe(ship_df, use_container_width=True, hide_index=True)

    with st.form("auto_ship_log"):
        st.markdown("**Log New Shipment on the Way**")
        s_ref = st.text_input("Shipment Ref", value=f"TAP-{datetime.now().strftime('%m%d')}-01")
        s_cont = st.text_input("Container No. / AWB", value="MSKU7654321 (20ft Reefer)")
        s_mode = st.selectbox("Lane Mode", ["20ft Reefer (+12°C Hardy Mix)", "20ft Reefer (+7°C Chill Mix)", "20ft Dry FCL (Spices)", "Air Cargo (BOM-DXB)"])
        s_prod = st.selectbox("Commodity", df_all["hsn"] + " - " + df_all["name"])
        s_kg = st.number_input("Net Weight (kg)", min_value=50.0, max_value=30000.0, value=14000.0, step=100.0)
        s_packs = st.number_input("Total Packs", min_value=1, max_value=10000, value=1470, step=10)
        s_inv = st.number_input("Invested ₹", min_value=1000.0, max_value=10000000.0, value=820000.0, step=5000.0)
        if st.form_submit_button("Save Shipment"):
            hc, cn = s_prod.split(" - ")[0], s_prod.split(" - ")[1]
            etd_s = datetime.now().strftime("%Y-%m-%d")
            eta_s = (datetime.now() + timedelta(days=1 if "Air" in s_mode else 4)).strftime("%Y-%m-%d")
            conn.execute("""INSERT INTO shipments
                (shipment_ref, container_no, mode, hsn, commodity, total_kg, total_packs, etd, eta, status, sold_packs, unsold_packs, invested_inr, realized_aed, notes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (s_ref, s_cont, s_mode, hc, cn, s_kg, s_packs, etd_s, eta_s, "IN TRANSIT", 0, s_packs, s_inv, 0.0, "Auto-logged"))
            conn.commit()
            st.success("Shipment logged.")
            st.rerun()
