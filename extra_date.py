import os, csv, re, json, datetime
import requests
import yfinance as yf
import pandas as pd

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def history_safe(symbol, start):
    h = yf.Ticker(symbol).history(start=start)
    if h is None or h.empty:
        raise RuntimeError(f"{symbol} empty")
    return clean_tz(h)

def load_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def save_csv(path, fields, rows):
    os.makedirs("data", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)

def fetch_voo_monthly_pe():
    """抓 multpl.com 标普500 TTM PE 月度表，取近10年"""
    try:
        url = "https://www.multpl.com/s-p-500-pe-ratio/table/by-month"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        html = r.text
        rows = re.findall(r"<tr[^>]*>.*?<td[^>]*>(.*?)</td>.*?<td[^>]*>(.*?)</td>.*?</tr>", html, re.S)
        out = []
        min_year = datetime.datetime.utcnow().year - 10
        for d_raw, v_raw in rows:
            d_txt = re.sub(r"<[^>]+>", "", d_raw).strip()
            v_txt = re.sub(r"<[^>]+>", "", v_raw).strip().replace(",", "")
            m = re.search(r"([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})", d_txt)
            if not m:
                continue
            try:
                dt = datetime.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y")
            except Exception:
                continue
            if dt.year < min_year:
                continue
            try:
                val = float(v_txt)
            except Exception:
                continue
            out.append((dt.strftime("%Y-%m-%d"), round(val, 2)))
        out.sort(key=lambda x: x[0])
        return out
    except Exception as e:
        print("[WARN] multpl fetch failed:", e)
        return []

def build_pe_ttm_history():
    old = load_csv("data/pe_ttm_history.csv")
    by = {}
    for r in old:
        d = r.get("date")
        if d:
            by[d] = {
                "date": d,
                "qqq_pe_ttm": r.get("qqq_pe_ttm", ""),
                "voo_pe_ttm": r.get("voo_pe_ttm", ""),
                "qqq_source": r.get("qqq_source", ""),
                "voo_source": r.get("voo_source", ""),
            }

    existing_backfill = sum(1 for r in by.values() if r.get("voo_source") == "monthly_backfill")
    if existing_backfill < 60:
        monthly = fetch_voo_monthly_pe()
        for d, v in monthly:
            if d not in by:
                by[d] = {"date": d, "qqq_pe_ttm": "", "voo_pe_ttm": str(v), "qqq_source": "", "voo_source": "monthly_backfill"}
            elif by[d].get("voo_source") != "live_daily":
                by[d]["voo_pe_ttm"] = str(v)
                by[d]["voo_source"] = "monthly_backfill"

    if os.path.exists("data/data.json"):
        try:
            with open("data/data.json", encoding="utf-8") as f:
                dj = json.load(f)
            td = dj.get("trade_date")
            if td:
                row = by.get(td, {"date": td, "qqq_pe_ttm": "", "voo_pe_ttm": "", "qqq_source": "", "voo_source": ""})
                q = (dj.get("qqq") or {}).get("pe_ttm")
                v = (dj.get("voo") or {}).get("pe_ttm")
                qsrc = (dj.get("qqq") or {}).get("pe_ttm_source", "")
                vsrc = (dj.get("voo") or {}).get("pe_ttm_source", "")
                if q is not None:
                    row["qqq_pe_ttm"] = str(q)
                    row["qqq_source"] = "live_daily" if qsrc == "live" else qsrc
                if v is not None:
                    row["voo_pe_ttm"] = str(v)
                    row["voo_source"] = "live_daily" if vsrc == "live" else vsrc
                by[td] = row
        except Exception as e:
            print("[WARN] merge data.json failed:", e)

    cutoff = (datetime.datetime.utcnow() - datetime.timedelta(days=365 * 10 + 60)).strftime("%Y-%m-%d")
    rows = [r for d, r in by.items() if d >= cutoff]
    rows.sort(key=lambda x: x["date"])
    save_csv("data/pe_ttm_history.csv", ["date", "qqq_pe_ttm", "voo_pe_ttm", "qqq_source", "voo_source"], rows)

def build_vix_history():
    try:
        h = history_safe("^VIX", "2016-01-01")
        c = h["Close"].dropna()
        rows = [{"date": idx.strftime("%Y-%m-%d"), "vix": round(float(v), 2)} for idx, v in c.items()]
        save_csv("data/vix_history.csv", ["date", "vix"], rows)
    except Exception as e:
        print("[WARN] vix_history failed:", e)

def build_macro_history():
    try:
        h = history_safe("^TNX", "2016-01-01")
        c = h["Close"].dropna()
        rows = [{"date": idx.strftime("%Y-%m-%d"), "tnx": round(float(v), 2)} for idx, v in c.items()]
        save_csv("data/macro_history.csv", ["date", "tnx"], rows)
    except Exception as e:
        print("[WARN] macro_history failed:", e)

if __name__ == "__main__":
    try:
        build_pe_ttm_history()
    except Exception as e:
        print("pe_ttm_history 失败，已跳过:", e)
    try:
        build_vix_history()
    except Exception as e:
        print("vix_history 失败，已跳过:", e)
    try:
        build_macro_history()
    except Exception as e:
        print("macro_history 失败，已跳过:", e)
