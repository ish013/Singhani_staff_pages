# Production Entry – one row per lot, as staff entered it in the Zoho form
from common import page_start, show_records, fetch, REPORTS, PARTY_MERGE, _dv, _num, _d, st

# (heading, Zoho field, kind) – change order / names here to match the Zoho report exactly
COLUMNS = [
    ("Production Date", "Production_Date", "date"),
    ("LOT NO", "LOT_NO", "text"),
    ("M.No.", "M_No", "text"),
    ("Party Name", "Party_Name", "text"),
    ("QUALITY", "QUALITY", "text"),
    ("Shade", "Shade_Full", "text"),
    ("Size", "Size", "num2"),
    ("MTRS", "MTRS", "num2"),
    ("Weight", "Weight", "num2"),
    ("MASTER NAME", "MASTER_NAME", "text"),
    ("Business Type", "Business_Type", "text"),
    ("Total Chemical Cost", "Total_Chemical_Cost1", "num2"),
    ("Total Dye Cost", "Total_Dye_Cost", "num2"),
    ("Total Cost", "Total_Cost", "num2"),
    ("Total Chemical %", "Total_Chemical_Percentage", "num2"),
    ("Total Dye %", "Total_Dye_Percentage", "num2"),
    ("Total Cost Amount (₹/kg)", "Total_Cost_Amount", "num2"),
    ("Last Updated", "Last_Updated", "text"),
]
NUMERIC = {k for _, k, kind in COLUMNS if kind.startswith("num")}
TOTALS = ["MTRS", "Weight", "Total_Chemical_Cost1", "Total_Dye_Cost", "Total_Cost"]

rng = page_start("Production Entry", "🏭")
if rng:
    d_from, d_to = rng
    try:
        with st.spinner("Loading from Zoho…"):
            recs = fetch(REPORTS["production"], "Production_Date", d_from, d_to)
    except Exception as e:
        st.error(f"Could not load data from Zoho: {e}")
        st.stop()
    rows = []
    for r in recs:
        row = {}
        for _, k, kind in COLUMNS:
            v = r.get(k)
            if k == "Shade_Full":
                v = v or _dv(r.get("Shade"))
            v = _dv(v)
            row[k] = _num(v) if k in NUMERIC else (v or "")
        rows.append(row)
    # newest date first, then lot number (like the Zoho report)
    rows.sort(key=lambda x: (_d(x["Production_Date"]), str(x["LOT_NO"])), reverse=True)
    title = f"Production Entry – {d_to:%d %b %Y}" if d_from == d_to else f"Production Entry – {d_from:%d %b} to {d_to:%d %b %Y}"
    show_records(title, COLUMNS, rows, TOTALS)
    if st.button("🔄 Refresh data"):
        st.cache_data.clear()
        st.rerun()
