# -*- coding: utf-8 -*-
"""
Singhani Finishers – staff data pages (shared code)

Four Streamlit pages use this file:
    production.py · inward_outward.py · overall_electrical.py · dye_chem.py
Each page shows ONE table section of the daily report, for the month up to the
date picked, using live data from Zoho Creator. No insights – data only.

secrets.toml (same keys as the main dashboard):
    [zoho_creator]
    client_id = "..."
    client_secret = "..."
    refresh_token = "..."
    account_owner = "founder_in0"
    app_name = "data-analytics"
    # optional
    staff_password = "..."      # if set, the page asks for it before showing data
"""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

# ── settings (same rules as the main dashboard) ─────────────────────────────
FACTORY_READINGS_FROM = date(2026, 12, 7)   # Overall: from this date units = Zoho *_Calc fields
LS_MULTIPLIER = 5                            # LS meter units = (next − this) × 5
SOLAR_UNITS_FROM = date(2026, 12, 1)         # Solar field holds the day's units from this date
DRAIN_READINGS_FROM = date(2026, 11, 2)      # Drain water is a meter reading from this date
PARTY_MERGE = {
    "Variety": "Arven Tex Fab /Variety",
    "Arven Tex Fab": "Arven Tex Fab /Variety",
    "Mango Filaments pvt ltd": "Mango Filaments",
    "H.R Polycoats  Pvt. Ltd": "H.R Polycoats",
}

REPORTS = {
    "overall": "Overall_Report",
    "electrical": "Electrical_Report",
    "production": "Production_Entry_Form_Report",
    "io": "Inward_Outward_Report",
}

# Overall form: short key -> Zoho link name
OVERALL_FIELDS = {
    "BH": "Bolier_Hour", "BC": "Bolier_Conv", "BP": "Bolier_Percentage", "BW": "Bolier_Water",
    "DP": "Dyeing_Prod", "DL": "Dyeing_Lot", "DW": "Dyeing_Water", "LR": "Dyeing_LR",
    "TH": "Thermopack_Hour", "TC": "Thermopack_Conv", "TP": "Thermopack_Percentage",
    "SH": "Stenmech_Hours", "SP": "Stenmech_Prod", "SAP": "Stenmech_Avg_Prod",
    "LH": "Lucky_Hours", "LP": "Lucky_Prod", "LAP": "Lucy_Avg_Prod",
    "HH": "Harish_Hours", "HP": "Harish_Prod", "HAP": "Harish_Avg_Prod",
    "CH": "Compressor_Hour", "SuH": "Summersible_Hour",
}
# unit key -> (field before FACTORY_READINGS_FROM = units as entered, Zoho calc field from that date)
OVERALL_UNITS = {
    "BEU": ("Bolier_Electrical_Unit", "Boiler_Elec_Unit"),
    "DA": ("Dyeing_A_Electrical", "Dyeing_A_Unit"),
    "DB": ("Dyeing_B_Electrical_Unit", "Dyeing_B_Unit"),
    "EU": ("Electrical_Unit", "Thermopack_Electrical_Unit"),
    "SU": ("Stenmech_Unit", "Stenmech_Unit_Calc"),
    "LU": ("Lucky_Unit", "Lucy_Unit_Calc"),
    "HU": ("Harish_Unit", "Harish_Unit_Calc"),
    "CU": ("Compressor_Unit", "Compressor_Unit_Calc"),
    "SuU": ("Summersible_Unit", "Summersible_Unit_Calc"),
}
PER_HOUR = [("BEU", "BH", "BEph"), ("EU", "TH", "Eph"), ("SU", "SH", "Sph"), ("LU", "LH", "Lph"),
            ("HU", "HH", "Hph"), ("CU", "CH", "Cph"), ("SuU", "SuH", "Suph")]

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


# ── build the data for one month up to the chosen date ──────────────────────
def build_data(sel: date, need):
    """need: set of parts to load – {'prod','io','overall','cost'}"""
    m0 = sel.replace(day=1)
    days = [m0 + timedelta(i) for i in range((sel - m0).days + 1)]
    keys = [_zdate(d) for d in days]
    D = {"days": keys, "mon": sel.strftime("%b%Y")}

    if need & {"prod", "overall"}:
        fac = {k: {} for k in keys}
        drain = {}
        for r in fetch(REPORTS["overall"], "Date_field", m0, sel + timedelta(10)):
            dd = _d(r["Date_field"]); k = r["Date_field"]
            if r.get("Drain_Water_Reading") not in ("", None):
                v = _num(r["Drain_Water_Reading"])
                if v > 0:
                    drain[dd] = v
            if k not in fac:
                continue
            row = {s: _num(r.get(f)) for s, f in OVERALL_FIELDS.items()}
            for s, (old_f, calc_f) in OVERALL_UNITS.items():
                row[s] = _num(r.get(old_f)) if dd < FACTORY_READINGS_FROM else _blank_or_num(r.get(calc_f))
            fac[k] = row
        for k in keys:
            r = fac[k]
            if not r:
                fac[k] = r = {s: None for s in list(OVERALL_FIELDS) + list(OVERALL_UNITS)}
            for u, h, p in PER_HOUR:
                r[p] = round(r[u] / r[h], 2) if (r.get(u) and r.get(h)) else None
        D["fac"] = fac

    if "overall" in need:
        # Electrical meters: unit = next reading − this reading (blank if negative / no next reading)
        ER = {}
        for r in fetch(REPORTS["electrical"], "Date_field", m0, sel + timedelta(10)):
            ER[_d(r["Date_field"])] = {
                "ls": _num(r.get("LS_Reading")), "em": _num(r.get("LS_ENERGY_METER_Reading")),
                "mdi": _num(r.get("MDI")), "col": _num(r.get("Colony_Reading")),
                "sol": _num(r.get("Solar_Reading"))}

        def diffs(series):          # series: {date: reading}, readings <= 0 ignored
            ds = sorted(d for d, v in series.items() if v and v > 0)
            out = {}
            for a, b in zip(ds, ds[1:]):
                x = series[b] - series[a]
                out[a] = x if x >= 0 else None
            return out

        ls = diffs({d: v["ls"] for d, v in ER.items()})
        em = diffs({d: v["em"] for d, v in ER.items()})
        col = diffs({d: v["col"] for d, v in ER.items()})
        sol = diffs({d: v["sol"] for d, v in ER.items()})
        dw = diffs(drain)
        elec = {}
        for d, k in zip(days, keys):
            e = ER.get(d, {})
            solu = (e.get("sol") or None) if d >= SOLAR_UNITS_FROM else sol.get(d)
            dwu = drain.get(d) if d < DRAIN_READINGS_FROM else dw.get(d)
            lsu = ls.get(d)
            elec[k] = {"lsu": lsu * LS_MULTIPLIER if lsu is not None else None, "emu": em.get(d),
                       "colu": col.get(d), "solu": solu, "dwu": dwu, "mdi": e.get("mdi")}
        D["elec"] = elec

    if need & {"prod", "cost"}:
        lots = []
        for r in fetch(REPORTS["production"], "Production_Date", m0, sel):
            if r["Production_Date"] not in keys:
                continue
            w = _num(r.get("Weight")); c = _num(r.get("Total_Cost"))
            pn = _dv(r.get("Party_Name"))
            lots.append(dict(d=r["Production_Date"], lot=r.get("LOT_NO", ""), party=PARTY_MERGE.get(pn, pn),
                             q=str(_dv(r.get("QUALITY"))).strip(), sh=r.get("Shade_Full") or _dv(r.get("Shade")),
                             m=_dv(r.get("M_No")), bt=r.get("Business_Type", ""), mt=_num(r.get("MTRS")), wt=w,
                             chem=round(_num(r.get("Total_Chemical_Cost1")), 2), dye=round(_num(r.get("Total_Dye_Cost")), 2),
                             cost=round(c, 2), ckg=round(c / w, 2) if w else 0))
        lots.sort(key=lambda x: (keys.index(x["d"]), str(x["m"]), str(x["lot"])))
        D["lots"] = lots

    if "prod" in need:
        ov = {}
        for k in keys:
            L = [x for x in D["lots"] if x["d"] == k]
            f = D["fac"][k]
            ov[k] = {"lot": len(L), "kg": round(sum(x["wt"] for x in L), 1),
                     "sten": [f.get("SP") or 0, f.get("LP") or 0, f.get("HP") or 0]}
        D["ov"] = ov

    if "io" in need:
        io = {k: {} for k in keys}
        for r in fetch(REPORTS["io"], "Date_field", m0, sel):
            k = r["Date_field"]
            if k not in io:
                continue
            p = _dv(r.get("Party_Name")); p = PARTY_MERGE.get(p, p)
            v = io[k].setdefault(p, [0, 0, 0, 0])
            v[0] += _num(r.get("Inward")); v[1] += _num(r.get("Outward"))
            v[2] += _num(r.get("Inward_Meter")); v[3] += _num(r.get("Outward_Meter"))
        D["io"] = {k: {p: [round(x, 1) for x in v] for p, v in ps.items()} for k, ps in io.items()}
    return D


# ── page shell ──────────────────────────────────────────────────────────────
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


def run_page(title, icon, tab, need, height_fn):
    st.set_page_config(page_title=f"Singhani – {title}", page_icon=icon, layout="wide")
    st.markdown("""<style>
      #MainMenu, footer, header {visibility:hidden}
      .block-container {padding:0.8rem 0.6rem 0.5rem; max-width:1400px}
      div[data-testid="stDateInput"] {max-width:260px}
    </style>""", unsafe_allow_html=True)
    st.markdown(f"<div style='font-size:1.25rem;font-weight:800;color:#111827'>{icon} Singhani Finishers – {title}</div>",
                unsafe_allow_html=True)
    if not _check_password():
        return
    yesterday = (datetime.utcnow() + timedelta(hours=5, minutes=30)).date() - timedelta(days=1)
    sel = st.date_input("Date", value=yesterday, max_value=yesterday + timedelta(days=1), format="DD/MM/YYYY")
    st.caption(f"Showing {sel.replace(day=1):%d %b} – {sel:%d %b %Y}")
    try:
        with st.spinner("Loading from Zoho…"):
            D = build_data(sel, need)
    except Exception as e:
        st.error(f"Could not load data from Zoho: {e}")
        return
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", json.dumps(D)).replace("__TAB__", tab)
    components.html(html, height=height_fn(D), scrolling=True)
    if st.button("🔄 Refresh data"):
        st.cache_data.clear()
        st.rerun()


# ════════════════════════════════════════════════════════════════════════════
# RECORD LIST pages – show a Zoho report the way staff see it in Zoho:
# one row per entry, same columns, newest first.
# ════════════════════════════════════════════════════════════════════════════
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
