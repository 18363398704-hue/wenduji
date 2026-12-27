import os, csv, json, datetime, time
import yfinance as yf
import pandas as pd

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def hist_safe(sym, start):
    for i in range(3):
        try:
            h = yf.Ticker(sym).history(start=start)
            if h is not None and not h.empty:
                return clean_tz(h)
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"{sym} empty")

def load_csv(p):
    if not os.path.exists(p): return []
    with open(p, newline="", encoding="utf-8") as f: return list(csv.DictReader(f))

def save_csv(p, fields, rows):
    os.makedirs("data", exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader(); w.writerows(rows)

def build_price_history():
    start = datetime.datetime(1999, 1, 1)
    end = datetime.datetime.utcnow() + datetime.timedelta(days=1)
    q = hist_safe("QQQ", start)["Close"].dropna()
    v = hist_safe("VOO", start)["Close"].dropna()
    if not v.empty and v.index[0] > pd.Timestamp(start):
        try:
            spy = hist_safe("SPY", start)["Close"].dropna()
            spy = spy[spy.index < v.index[0]]
            if not spy.empty:
                ratio = float(v.iloc[0]) / float(spy.iloc[-1])
                v = pd.concat([spy * ratio, v])
                v = v[~v.index.duplicated(keep="last")].sort_index()
        except Exception as e:
            print("SPY proxy warn:", e)
    dfs = []
    for sym, s in [("QQQ", q), ("VOO", v)]:
        ma = s.rolling(200).mean()
        dd = (s / s.cummax() - 1) * 100
        dfs.append(pd.DataFrame({
            f"{sym.lower()}_close": s,
            f"{sym.lower()}_ma200": ma,
            f"{sym.lower()}_drawdown": dd,
        }))
    m = dfs[0].join(dfs[1], how="outer").sort_index()
    m.index = m.index.strftime("%Y-%m-%d")
    os.makedirs("data", exist_ok=True)
    m.round(2).to_csv("data/price_history.csv", index_label="date")
    stats = {}
    for sym, s in [("QQQ", q), ("VOO", v)]:
        dd = ((s / s.cummax() - 1) * 100).dropna()
        if dd.empty: continue
        last = dd.index[-1]
        d1 = dd[dd.index >= last - pd.Timedelta(days=365)]
        d10 = dd[dd.index >= last - pd.Timedelta(days=3650)]
        stats[sym] = {
            "current_drawdown": round(float(dd.iloc[-1]), 2),
            "max_drawdown_10y": round(float(d10.min()), 2) if not d10.empty else None,
            "avg_drawdown_10y": round(float(d10.mean()), 2) if not d10.empty else None,
            "pct_days_below_10": round(float((d10 <= -10).mean() * 100), 1) if not d10.empty else None,
            "max_drawdown_1y": round(float(d1.min()), 2) if not d1.empty else None,
            "max_drawdown_all": round(float(dd.min()), 2),
        }
    if stats and os.path.exists("data/data.json"):
        try:
            with open("data/data.json", encoding="utf-8") as f: dj = json.load(f)
            dj["stats"] = stats
            with open("data/data.json", "w", encoding="utf-8") as f: json.dump(dj, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print("stats merge warn:", e)

def build_vix_history():
    c = hist_safe("^VIX", "2016-01-01")["Close"].dropna()
    rows = [{"date": i.strftime("%Y-%m-%d"), "vix": round(float(v), 2)} for i, v in c.items()]
    save_csv("data/vix_history.csv", ["date", "vix"], rows)

def build_macro_history():
    c = hist_safe("^TNX", "2016-01-01")["Close"].dropna()
    rows = [{"date": i.strftime("%Y-%m-%d"), "tnx": round(float(v), 2)} for i, v in c.items()]
    save_csv("data/macro_history.csv", ["date", "tnx"], rows)

def build_pe_ttm_history():
    by = {}
    for r in load_csv("data/pe_ttm_history.csv"):
        d = r.get("date")
        if d:
            by[d] = {
                "date": d,
                "qqq_pe_ttm": r.get("qqq_pe_ttm", ""),
                "voo_pe_ttm": r.get("voo_pe_ttm", ""),
                "qqq_source": r.get("qqq_source", ""),
                "voo_source": r.get("voo_source", ""),
            }
    for r in load_csv("data/voo_pe_ttm_monthly.csv"):
        d = r.get("date")
        v = r.get("voo_pe_ttm")
        if d and v and d not in by:
            by[d] = {"date": d, "qqq_pe_ttm": "", "voo_pe_ttm": v, "qqq_source": "", "voo_source": "monthly_backfill"}
        elif d and v and by[d].get("voo_source") != "live_daily":
            by[d]["voo_pe_ttm"] = v
            by[d]["voo_source"] = "monthly_backfill"
    for r in load_csv("data/history.csv"):
        d = r.get("date")
        if not d: continue
        q = r.get("qqq_pe_ttm", "")
        v = r.get("voo_pe_ttm", "")
        if q or v:
            row = by.get(d, {"date": d, "qqq_pe_ttm": "", "voo_pe_ttm": "", "qqq_source": "", "voo_source": ""})
            if q:
                row["qqq_pe_ttm"] = q
                row["qqq_source"] = "live_daily"
            if v:
                row["voo_pe_ttm"] = v
                row["voo_source"] = "live_daily"
            by[d] = row
    cutoff = (datetime.datetime.utcnow() - datetime.timedelta(days=3660)).strftime("%Y-%m-%d")
    rows = sorted([r for d, r in by.items() if d >= cutoff], key=lambda x: x["date"])
    save_csv("data/pe_ttm_history.csv", ["date", "qqq_pe_ttm", "voo_pe_ttm", "qqq_source", "voo_source"], rows)

if __name__ == "__main__":
    for fn in [build_price_history, build_vix_history, build_macro_history, build_pe_ttm_history]:
        try:
            fn()
        except Exception as e:
            print(fn.__name__, "failed:", e)
