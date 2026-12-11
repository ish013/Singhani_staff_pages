# -*- coding: utf-8 -*-
"""Production Entry – one row per lot, as staff entered it in the Zoho form.
Self-contained: needs only template.html (for the styles) and .streamlit/secrets.toml."""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

PARTY_MERGE = {}
REPORTS = {"production": "Production_Entry_Form_Report"}

TEMPLATE = Path(__file__).with_name("template.html")


# ── Zoho helpers ────────────────────────────────────────────────────────────
def _cfg():
    return st.secrets["zoho_creator"]


@st.cache_data(ttl=3000, show_spinner=False)
def _token():
    c = _cfg()
    r = requests.post("https://accounts.zoho.in/oauth/v2/token", params={
        "refresh_token": c["refresh_token"], "client_id": c["client_id"],
        "client_secret": c["client_secret"], "grant_type": "refresh_token"}, timeout=15)
    r.raise_for_status()
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(f"Zoho token error: {data}")
    return data["access_token"]


def _dv(v):
    if isinstance(v, dict):
        return v.get("zc_display_value") or v.get("display_value") or ""
    return v


def _num(x):
    try:
        return float(re.sub(r"[^0-9.\-]", "", str(x)) or 0)
    except Exception:
        return 0.0


def _blank_or_num(x):
    """'' -> None (not calculated yet), otherwise a number."""
    return None if x in ("", None) else _num(x)


def _zdate(d):
    return d.strftime("%d-%b-%Y")


@st.cache_data(ttl=600, show_spinner=False)
def fetch(report, date_field, d_from, d_to):
    """All records of a report with date_field between d_from and d_to (dates)."""
    c = _cfg()
    url = f"https://creator.zoho.in/api/v2/{c.get('account_owner', 'founder_in0')}/{c.get('app_name', 'data-analytics')}/report/{report}"
    headers = {"Authorization": f"Zoho-oauthtoken {_token()}"}
    crit = f'({date_field} >= "{_zdate(d_from)}" && {date_field} <= "{_zdate(d_to)}")'
    out, start = [], 0
    while True:
        r = requests.get(url, headers=headers, timeout=25,
                         params={"from": start, "limit": 200, "criteria": crit})
        if r.status_code != 200:
            if r.status_code == 404 or '"code":3100' in r.text:   # no records in range
                break
            raise RuntimeError(f"{report}: HTTP {r.status_code} {r.text[:200]}")
        recs = r.json().get("data", [])
        out.extend(recs)
        if len(recs) < 200:
            break
        start += 200
    return out


def _d(s):
    return datetime.strptime(s, "%d-%b-%Y").date()


def _check_password():
    pw = _cfg().get("staff_password")
    if not pw or st.session_state.get("ok"):
        return True
    x = st.text_input("Password", type="password")
    if x == pw:
        st.session_state["ok"] = True
        st.rerun()
    elif x:
        st.error("Wrong password")
    return False



import html as _html


def page_start(title, icon):
    """Page header + password + date controls. Returns (date_from, date_to) or None."""
    st.set_page_config(page_title=f"Singhani – {title}", page_icon=icon, layout="wide")
    st.markdown("""<style>
      #MainMenu, footer, header {visibility:hidden}
      .block-container {padding:0.8rem 0.6rem 0.5rem; max-width:1500px}
      div[data-testid="stDateInput"] {max-width:260px}
    </style>""", unsafe_allow_html=True)
    st.markdown(f"<div style='font-size:1.25rem;font-weight:800;color:#111827'>{icon} Singhani Finishers – {title}</div>",
                unsafe_allow_html=True)
    if not _check_password():
        return None
    today = (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()
    c1, c2 = st.columns([1, 2])
    with c1:
        sel = st.date_input("Date", value=today - timedelta(days=1), max_value=today, format="DD/MM/YYYY")
    with c2:
        mode = st.radio("Show", ["Only this date", "1st of month to this date"], horizontal=True)
    d_from = sel if mode == "Only this date" else sel.replace(day=1)
    return d_from, sel


def show_records(title, columns, rows, total_cols=(), height=None):
    """columns: list of (heading, key, kind) – kind: 'text' | 'num0' | 'num2' | 'date'
    rows: list of dicts. A search box filters rows on the page."""
    css = TEMPLATE.read_text(encoding="utf-8")
    css = css[css.index("<style>"):css.index("</style>") + 8]
    payload = json.dumps({"cols": columns, "rows": rows, "tot": list(total_cols), "title": title})
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{css}
<style>
 .wrap{{padding:4px 2px}}
 .bar{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:0 0 10px}}
 .bar input{{flex:1 1 220px;padding:9px 12px;border:1px solid #d1d5db;border-radius:10px;font-size:.9rem}}
 .bar .cnt{{font-size:.8rem;color:#6b7280;font-weight:600}}
 .rec td{{font-size:12px}} .rec th{{font-size:11.5px}}
 .rec td.t{{text-align:left;font-family:inherit}}
 .rec td:nth-child(2),.rec th:nth-child(2){{position:sticky;left:42px;z-index:2}}
 .rec td:nth-child(2){{background:#fff;font-weight:700}}
 .rec tr:nth-child(even) td:nth-child(2){{background:#f8faff}}
 .rec th:nth-child(2),.rec tr.tot td:nth-child(2){{background:#1e3a5f}}
 .rec td:first-child,.rec th:first-child{{min-width:42px;max-width:42px}}
</style></head><body><div class="wrap">
<div class="band">{_html.escape(title)}</div>
<div class="bar"><input id="q" placeholder="Search lot, party, quality, shade, machine…"><span class="cnt" id="cnt"></span></div>
<div id="box"></div><a class="dl" id="dl" download="{re.sub(r'[^A-Za-z0-9]+', '_', title)}.csv" href="#">⬇️ Download as Excel</a>
</div><script>
const P={payload};
const fmt=(k,v)=>{{ if(v===null||v===undefined||v==='') return '';
  if(k==='num0') return Number(v).toLocaleString('en-IN',{{maximumFractionDigits:0}});
  if(k==='num2') return Number(v).toLocaleString('en-IN',{{minimumFractionDigits:2,maximumFractionDigits:2}});
  return String(v); }};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
function draw(){{
  const q=document.getElementById('q').value.trim().toLowerCase();
  const R=P.rows.filter(r=>!q||P.cols.some(c=>String(r[c[1]]??'').toLowerCase().includes(q)));
  let h='<tr><th>#</th>'+P.cols.map(c=>`<th>${{esc(c[0])}}</th>`).join('')+'</tr>';
  R.forEach((r,i)=>{{ h+=`<tr><td>${{i+1}}</td>`+P.cols.map(c=>`<td class="${{c[2]==='text'||c[2]==='date'?'t':''}}">${{esc(fmt(c[2],r[c[1]]))}}</td>`).join('')+'</tr>'; }});
  if(P.tot.length&&R.length) h+='<tr class="tot"><td></td>'+P.cols.map((c,i)=>i===0?`<td class="t">Total</td>`:`<td>${{P.tot.includes(c[1])?fmt(c[2],R.reduce((s,r)=>s+(Number(r[c[1]])||0),0)):''}}</td>`).join('')+'</tr>';
  document.getElementById('box').innerHTML=R.length?`<div class="tw rec"><table id="tb">${{h}}</table></div>`:'<div class="note warn">No entries for this date.</div>';
  document.getElementById('cnt').textContent=R.length+' entries';
  const csv=[['#'].concat(P.cols.map(c=>c[0]))].concat(R.map((r,i)=>[i+1].concat(P.cols.map(c=>r[c[1]]??''))))
     .map(a=>a.map(x=>'"'+String(x).replace(/"/g,'""')+'"').join(',')).join('\\r\\n');
  document.getElementById('dl').href='data:text/csv;charset=utf-8,'+encodeURIComponent('\\ufeff'+csv);
}}
document.getElementById('q').oninput=draw; draw();
</script></body></html>"""
    components.html(page, height=height or min(260 + 38 * max(len(rows), 1), 4000), scrolling=True)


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