import os
import sqlite3
import importlib
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
import collector

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "tap_agro_v2.db")

st.set_page_config(page_title="TAP Agro Global Exim | 8-HSN Live Arbitrage Portal", layout="wide")

def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=20, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    collector.init_db(conn)
    return conn

conn = get_conn()

prod_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
hist_count = conn.execute("SELECT COUNT(*) FROM price_history").fetchone()[0]
if prod_count < 8 or hist_count == 0:
    importlib.reload(collector)
    collector.sync_all_rates()

fx_row = conn.execute("SELECT rate, updated_at FROM fx_state WHERE pair='AED_INR'").fetchone()
aed_inr = float(fx_row[0]) if fx_row else 25.32

v_row = conn.execute("SELECT vessel_name, eta_days, delay_hours, reefers_est, status FROM vessel_state WHERE lane='INNSA-AEJEA'").fetchone()
v_name, eta_days, delay_hrs, reefers_est, v_status = v_row if v_row else ("JNPT-Jebel Ali Express", 3.8, 4, 20, "NORMAL")

top_l, top_r = st.columns([4, 1])
with top_l:
    st.title("TAP Agro Global Exim — Live 8-HSN Arbitrage Portal")
    st.caption(f"Live AED/INR: ₹{aed_inr} | Lane: INNSA -> AEJEA ({v_name}) | Delay: {delay_hrs}h | Reefers: {reefers_est}")
with top_r:
    if st.button("Sync Live Rates Now"):
        importlib.reload(collector)
        collector.sync_all_rates()
        st.rerun()

df_all = pd.read_sql("""
    SELECT p.*, s.vashi_inr, s.dubai_aed, s.demand_idx, s.supply_idx, s.source_note, s.updated_at
    FROM products p JOIN latest_state s ON p.hsn = s.hsn
""", conn)
df_all["Category"] = df_all["hsn"].apply(lambda x: "Fruits & Coconut (08xx)" if str(x).startswith("08") else "Vegetables (07xx)")

tab1, tab2, tab3, tab4 = st.tabs([
    "Live Matrix & Charts",
    "Demand-Supply & 7-Day Forecast",
    "Vessel & Container Radar",
    "Manual Override & HSN Manager"
])

with tab1:
    cat_filter = st.radio("Filter Portfolio", ["All (8 HSNs)", "Vegetables (07xx)", "Fruits & Coconut (08xx)"], horizontal=True)
    if cat_filter == "Vegetables (07xx)":
        df_view = df_all[df_all["Category"] == "Vegetables (07xx)"]
    elif cat_filter == "Fruits & Coconut (08xx)":
        df_view = df_all[df_all["Category"] == "Fruits & Coconut (08xx)"]
    else:
        df_view = df_all

    surge = 1.15 if delay_hrs >= 12 else 1.0
    matrix_rows = []
    for _, r in df_view.iterrows():
        adj_raw = r["vashi_inr"] / (1.0 - r["waste"])
        sea_landed = adj_raw + r["extra_cost"] + r["sea_freight"]
        air_landed = adj_raw + r["extra_cost"] + r["air_freight"]
        realized = (r["dubai_aed"] * surge) * aed_inr
        sea_m = round(realized - sea_landed, 2)
        air_m = round(realized - air_landed, 2)
        cap_lakh = round((sea_landed * r["sea_kg"]) / 100000.0, 2)
        reefer_lakh = round((sea_m * r["sea_kg"]) / 100000.0, 2)
        signal = (
            "AIR SURGE BUY" if (delay_hrs >= 12 and air_m >= r["min_margin"])
            else ("20FT REEFER BUY" if sea_m >= r["min_margin"]
                  else ("AIR BUY" if air_m >= r["min_margin"] else "HOLD"))
        )
        matrix_rows.append({
            "Category": r["Category"],
            "HSN": r["hsn"],
            "Commodity": r["name"],
            "India Bulk (₹/kg)": r["vashi_inr"],
            "Al Aweer (AED/kg)": round(r["dubai_aed"] * surge, 2),
            "Realized (₹/kg)": round(realized, 2),
            "Sea C&F (₹/kg)": round(sea_landed, 2),
            "Sea Net (₹/kg)": sea_m,
            "Air Net (₹/kg)": air_m,
            "20ft Capital (₹ Lakh)": cap_lakh,
            "20ft Profit (₹ Lakh)": reefer_lakh,
            "Signal": signal,
            "Data Feed": r["source_note"]
        })
    st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

    sel_hsn = st.selectbox("Select HSN for Historical Chart", df_all["hsn"] + " - " + df_all["name"])
    code = sel_hsn.split(" - ")[0]
    hist_df = pd.read_sql("SELECT ts, vashi_inr, sea_margin, air_margin FROM price_history WHERE hsn=? ORDER BY id DESC LIMIT 50", conn, params=(code,))
    if not hist_df.empty:
        hist_df = hist_df.iloc[::-1].set_index("ts")
        st.line_chart(hist_df[["vashi_inr", "sea_margin", "air_margin"]])

with tab2:
    chosen = st.selectbox("Select HSN for Demand-Supply & 7-Day Forecast", df_all["hsn"] + " - " + df_all["name"], key="ds_sel")
    c_code = chosen.split(" - ")[0]
    row = df_all[df_all["hsn"] == c_code].iloc[0]

    tension = round(((row["demand_idx"] - row["supply_idx"]) / max(row["supply_idx"], 1.0)) + (delay_hrs / 48.0), 2)
    c1, c2, c3 = st.columns(3)
    c1.metric("Dubai Demand Index", f"{row['demand_idx']:.0f} / 100")
    c2.metric("Dubai Supply Index", f"{row['supply_idx']:.0f} / 100")
    c3.metric("Supply Tension Score", f"{tension:+.2f}")

    base_sea_m = round(((row["dubai_aed"] * (1.15 if delay_hrs >= 12 else 1.0)) * aed_inr) - ((row["vashi_inr"] / (1.0 - row["waste"])) + row["extra_cost"] + row["sea_freight"]), 2)
    proj = []
    for d in range(1, 8):
        dt_label = (datetime.now() + timedelta(days=d)).strftime("%d %b")
        drift = round(base_sea_m + (d * 1.4 * tension), 2)
        proj.append({
            "Date": dt_label,
            "Projected Sea Margin (₹/kg)": drift,
            "Projected Supply Index": round(max(20.0, min(100.0, row["supply_idx"] - d * 1.5)), 1)
        })
    proj_df = pd.DataFrame(proj).set_index("Date")
    st.line_chart(proj_df[["Projected Sea Margin (₹/kg)"]])
    st.dataframe(proj_df.reset_index(), use_container_width=True, hide_index=True)

with tab3:
    st.subheader("JNPT (INNSA) -> Jebel Ali (AEJEA) Corridor Status")
    st.write(f"**Active Vessel:** {v_name} | **Transit:** ~{eta_days} days | **Delay:** {delay_hrs}h | **Reefers:** {reefers_est}")
    with st.form("vessel_form"):
        v_name_in = st.text_input("Vessel / Service Name", value=v_name)
        v_delay_in = st.number_input("Delay Hours (0 = On Time, >=12 = Shortage Surge)", min_value=0, max_value=168, value=int(delay_hrs))
        v_reef_in = st.number_input("Estimated Reefer Containers on Route", min_value=0, max_value=200, value=int(reefers_est))
        if st.form_submit_button("Update Vessel Status"):
            v_stat = "SHORTAGE / DELAYED" if v_delay_in >= 12 else "NORMAL"
            conn.execute("UPDATE vessel_state SET vessel_name=?, delay_hours=?, reefers_est=?, status=?, updated_at=? WHERE lane='INNSA-AEJEA'",
                         (v_name_in, v_delay_in, v_reef_in, v_stat, datetime.now().isoformat()))
            conn.commit()
            st.success("Vessel status updated.")
            st.rerun()

with tab4:
    st.subheader("Manual Floor Override (Optional)")
    with st.form("rate_form"):
        target = st.selectbox("Commodity", df_all["hsn"] + " - " + df_all["name"], key="upd_sel")
        t_code = target.split(" - ")[0]
        cur_r = df_all[df_all["hsn"] == t_code].iloc[0]
        v_price = st.number_input("India Bulk Price (₹ / kg)", min_value=1.0, max_value=1000.0, value=float(cur_r["vashi_inr"]), step=1.0)
        d_price = st.number_input("Al Aweer Wholesale Price (AED / kg)", min_value=0.5, max_value=100.0, value=float(cur_r["dubai_aed"]), step=0.1)
        dem_in = st.number_input("Demand Index (1-100)", min_value=1.0, max_value=100.0, value=float(cur_r["demand_idx"]), step=1.0)
        sup_in = st.number_input("Supply Index (1-100)", min_value=1.0, max_value=100.0, value=float(cur_r["supply_idx"]), step=1.0)
        if st.form_submit_button("Save Override"):
            conn.execute("""UPDATE latest_state
                            SET vashi_inr=?, dubai_aed=?, demand_idx=?, supply_idx=?, source_note='Manual Floor Override', updated_at=?
                            WHERE hsn=?""",
                         (v_price, d_price, dem_in, sup_in, datetime.now().isoformat(), t_code))
            conn.commit()
            st.success(f"Updated {t_code}.")
            st.rerun()

    st.divider()
    st.subheader("Add New HSN Product")
    with st.form("new_hsn_form"):
        c1, c2, c3 = st.columns(3)
        nhsn = c1.text_input("8-Digit HSN (e.g., 07031019)")
        nname = c2.text_input("Commodity Name (e.g., Red Onion 55+)")
        nwaste = c3.number_input("Wastage Fraction (e.g., 0.05)", min_value=0.0, max_value=0.6, value=0.05, step=0.01)
        c4, c5, c6 = st.columns(3)
        nextra = c4.number_input("Pack + CHA Cost (₹/kg)", min_value=0.0, max_value=300.0, value=18.0, step=1.0)
        nsea_fr = c5.number_input("Sea Freight (₹/kg)", min_value=0.0, max_value=300.0, value=15.0, step=1.0)
        nbase_aed = c6.number_input("Base Al Aweer Price (AED/kg)", min_value=0.5, max_value=50.0, value=1.8, step=0.1)
        if st.form_submit_button("Add HSN Product"):
            if nhsn.strip() and nname.strip():
                now = datetime.now().isoformat()
                conn.execute("INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,?,?,?,?)",
                             (nhsn.strip(), nname.strip(), nwaste, nextra, nsea_fr, 88.0, 14000, 10.0, nbase_aed))
                conn.execute("INSERT OR IGNORE INTO latest_state VALUES (?,?,?,?,?,?,?,?)",
                             (nhsn.strip(), 22.0, nbase_aed, 78.0, 65.0, "Added via Portal", now))
                conn.commit()
                st.success(f"Added HSN {nhsn.strip()} ({nname.strip()}).")
                st.rerun()
