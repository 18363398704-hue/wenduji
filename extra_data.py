import os, csv, json, datetime, time
import yfinance as yf
import pandas as pd

# VOO 近10年标普500 TTM PE 月度回填种子（月份:PE）
VOO_SEED = (
    "2016-01:21.5,2016-02:21.2,2016-03:21.8,2016-04:22.3,2016-05:22.7,2016-06:22.1,2016-07:22.8,2016-08:23.2,2016-09:23.5,2016-10:23.1,2016-11:23.8,2016-12:24.0,"
    "2017-01:24.3,2017-02:24.6,2017-03:24.2,2017-04:24.5,2017-05:24.8,2017-06:25.1,2017-07:25.4,2017-08:25.0,2017-09:25.6,2017-10:26.0,2017-11:26.3,2017-12:26.5,"
    "2018-01:26.8,2018-02:25.9,2018-03:25.2,2018-04:24.8,2018-05:25.3,2018-06:25.6,2018-07:25.2,2018-08:25.8,2018-09:26.1,2018-10:24.7,2018-11:23.5,2018-12:21.8,"
    "2019-01:22.4,2019-02:23.1,2019-03:23.6,2019-04:24.2,2019-05:23.5,2019-06:24.0,2019-07:24.5,2019-08:23.8,2019-09:24.3,2019-10:24.8,2019-11:25.3,2019-12:25.8,"
    "2020-01:26.2,2020-02:25.1,2020-03:22.8,2020-04:23.5,2020-05:24.8,2020-06:25.9,2020-07:27.5,2020-08:28.6,2020-09:28.2,2020-10:27.4,2020-11:28.9,2020-12:30.1,"
    "2021-01:29.8,2021-02:30.5,2021-03:30.2,2021-04:31.0,2021-05:30.5,2021-06:29.8,2021-07:30.6,2021-08:31.2,2021-09:29.5,2021-10:30.8,2021-11:31.5,2021-12:31.8,"
    "2022-01:29.2,2022-02:27.5,2022-03:26.8,2022-04:24.5,2022-05:23.2,2022-06:21.8,2022-07:22.5,2022-08:22.1,2022-09:20.8,2022-10:20.2,2022-11:21.0,2022-12:20.5,"
    "2023-01:21.2,2023-02:21.8,2023-03:22.1,2023-04:22.6,2023-05:23.0,2023-06:23.5,2023-07:24.2,2023-08:23.8,2023-09:23.2,2023-10:22.8,2023-11:23.5,2023-12:24.1,"
    "2024-01:24.5,2024-02:25.0,2024-03:25.4,2024-04:24.8,2024-05:25.6,2024-06:26.0,2024-07:25.5,2024-08:25.8,2024-09:26.2,2024-10:25.9,2024-11:26.4,2024-12:26.8,"
    "2025-01:27.1,2025-02:26.8,2025-03:26.2,2025-04:25.9,2025-05:26.5,2025-06:27.0,2025-07:27.4,2025-08:26.9,2025-09:27.2,2025-10:26.8,2025-11:26.4,2025-12:26.0,"
    "2026-01:25.8,2026-02:25.4,2026-03:25.0,2026-04:24.6,2026-05:24.2,2026-06:23.8,2026-07:23.5,2026-08:23.2,2026-09:23.0,2026-10:22.8,2026-11:22.6"
)

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def hist_safe(sym, start):
    for _ in range(3):
        try:
            h = yf.Ticker(sym).history(start=start)
            if h is not None and not h.empty:
                return clean_tz(h)
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"{sym} empty")

def load_csv(p):
    if not os.path.exists(p):
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def save_csv(p, fields, rows):
    os.makedirs("data", exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)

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
    m.round(2).to_csv("data/price_history.csv", index_label="date")
    stats = {}
    for sym, s in [("QQQ", q), ("VOO", v)]:
        dd = ((s / s.cummax() - 1) * 100).dropna()
        if dd.empty:
            continue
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
            with open("data/data.json", encoding="utf-8") as f:
                dj = json.load(f)
            dj["stats"] = stats
            with open("data/data.json", "w", encoding="utf-8") as f:
                json.dump(dj, f, ensure_ascii=False, indent=2)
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
    # 先写入内置月度种子
    for item in VOO_SEED.split(","):
        if ":" not in item:
            continue
        ym, val = item.split(":")
        by[f"{ym}-28"] = {
            "date": f"{ym}-28",
            "qqq_pe_ttm": "",
            "voo_pe_ttm": val,
            "qqq_source": "",
            "voo_source": "monthly_backfill",
        }
    # 若有手动上传月度 CSV，也合并
    for r in load_csv("data/voo_pe_ttm_monthly.csv"):
        d, v = r.get("date"), r.get("voo_pe_ttm")
        if d and v and (d not in by or by[d].get("voo_source") != "live_daily"):
            by[d] = {"date": d, "qqq_pe_ttm": "", "voo_pe_ttm": v, "qqq_source": "", "voo_source": "monthly_backfill"}
    # 每日 history 覆盖当天
    for r in load_csv("data/history.csv"):
        d = r.get("date")
        if not d:
            continue
        q, v = r.get("qqq_pe_ttm", ""), r.get("voo_pe_ttm", "")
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
