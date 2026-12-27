import json, os, csv, time, datetime
import requests
import yfinance as yf
import pandas as pd

VALUATION_FALLBACK = {
    "QQQ": {"pe": 19.45, "percentile": 20, "label": "历史低估区间"},
    "VOO": {"pe": 18.08, "percentile": 44, "label": "偏低合理区间"},
}
STATE = ["极度贪婪", "正常市场", "轻度恐慌", "明显恐慌", "高度恐慌", "极端恐慌"]
COEFF = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]

HISTORY_FIELDS = [
    "date",
    "qqq_price", "qqq_ma200", "qqq_ma_dev", "qqq_drawdown", "qqq_pe", "qqq_pe_ttm",
    "voo_price", "voo_ma200", "voo_ma_dev", "voo_drawdown", "voo_pe", "voo_pe_ttm",
    "vix", "vxn", "cnn", "level", "state", "coefficient"
]
SIGNAL_FIELDS = ["date", "type", "price", "ma20", "ma30", "detail"]

HOM_ENDPOINTS = {
    "VOO": "https://historyofmarket.com/api/sp500/forward-pe.json",
    "QQQ": "https://historyofmarket.com/api/ndx/forward-pe.json",
}

FOMC_DATES = [
    "2025-01-29","2025-03-19","2025-05-07","2025-06-18","2025-07-30","2025-09-17","2025-10-29","2025-12-10",
    "2026-01-28","2026-03-18","2026-04-29","2026-06-17","2026-07-29","2026-09-16","2026-10-28","2026-12-09",
    "2027-01-27","2027-03-17","2027-04-28","2027-06-16","2027-07-28","2027-09-22","2027-10-27","2027-12-08",
]

def safe_float(v):
    try:
        return None if v in (None, "") else float(v)
    except Exception:
        return None

def retry(fn, retries=3, delay=2, label=""):
    last = None
    for i in range(retries):
        try:
            return fn()
        except Exception as e:
            last = e
            if i < retries - 1:
                time.sleep(delay * (i + 1))
    raise RuntimeError(f"{label} retry fail: {last}")

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def history_safe(ticker, **kwargs):
    def _do():
        h = ticker.history(**kwargs)
        if h is None or h.empty:
            raise RuntimeError("empty history")
        return clean_tz(h)
    return retry(_do, 3, 2, "yfinance")

def extract_hom_series(data):
    raw = []
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        raw = data.get("forward") or data.get("trailing") or data.get("history") or data.get("series") or data.get("values") or data.get("data") or []
    out = []
    if isinstance(raw, dict):
        for d, v in raw.items():
            val = safe_float(v)
            if d and val is not None:
                out.append((str(d), val))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                d = item.get("date") or item.get("d") or item.get("x")
                v = safe_float(item.get("value") or item.get("pe") or item.get("v") or item.get("y"))
                if d and v is not None:
                    out.append((str(d), v))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                v = safe_float(item[1])
                if item[0] and v is not None:
                    out.append((str(item[0]), v))
    out.sort(key=lambda x: x[0])
    return out

def fetch_history_of_market(symbol):
    url = HOM_ENDPOINTS.get(symbol)
    if not url:
        return None
    try:
        def _do():
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            return r.json()
        data = retry(_do, 3, 2, f"HOM {symbol}")
        cur = data.get("current", {}) if isinstance(data, dict) else {}
        pe = cur.get("forward") or cur.get("trailing") or (data.get("current_pe") if isinstance(data, dict) else None)
        hist = extract_hom_series(data)
        if pe is None and hist:
            pe = hist[-1][1]
        if pe is None or len(hist) < 20:
            return None
        pe = round(float(pe), 2)
        cutoff = (datetime.datetime.utcnow() - datetime.timedelta(days=365 * 10)).strftime("%Y-%m-%d")
        recent = [(d, v) for d, v in hist if d >= cutoff]
        if len(recent) < 20:
            recent = hist[-500:]
        vals = [v for _, v in recent]
        pct = round(sum(1 for v in vals if v < pe) / len(vals) * 100, 1)
        label = "历史低估区间" if pct < 20 else "偏低合理区间" if pct < 40 else "合理区间" if pct < 60 else "偏高区间" if pct < 80 else "高估区间"
        series = recent
        if len(series) > 500:
            step = max(1, len(series) // 500)
            series = series[::step]
            if series[-1][0] != recent[-1][0]:
                series.append(recent[-1])
        return {
            "pe": pe, "percentile": pct, "label": label,
            "source": "history_of_market", "history_count": len(vals),
            "data_start": recent[0][0], "min_10y": round(min(vals), 2),
            "median_10y": round(float(pd.Series(vals).median()), 2),
            "max_10y": round(max(vals), 2),
            "series": [{"date": d, "pe": round(v, 2)} for d, v in series],
        }
    except Exception as e:
        print("[WARN] HOM", symbol, e)
        return None

def fetch_ttm(ticker_obj):
    try:
        info = ticker_obj.info or {}
        v = info.get("trailingPE")
        if v is not None:
            return round(float(v), 2), "live"
    except Exception:
        pass
    return None, "unavailable"

def fetch_etf(symbol, prev_ttm=None):
    t = yf.Ticker(symbol)
    h1 = history_safe(t, period="1y")
    closes = h1["Close"].dropna()
    cur = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else cur
    ma200 = float(closes.tail(200).mean())
    hall = history_safe(t, period="max")
    highs = hall["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else cur
    pe_ttm, src = fetch_ttm(t)
    if pe_ttm is None and prev_ttm is not None:
        pe_ttm, src = prev_ttm, "cache"
    return {
        "symbol": symbol,
        "date": h1.index[-1].strftime("%Y-%m-%d"),
        "price": round(cur, 2),
        "change_pct": round((cur - prev) / prev * 100, 2) if prev else 0,
        "ma200": round(ma200, 2),
        "ma_dev_pct": round((cur - ma200) / ma200 * 100, 2) if ma200 else 0,
        "high_all": round(high_all, 2),
        "drawdown_pct": round((cur - high_all) / high_all * 100, 2) if high_all else 0,
        "pe_ttm": pe_ttm,
        "pe_ttm_source": src,
    }

def fetch_index(symbol, fallback):
    try:
        def _do():
            h = yf.Ticker(symbol).history(period="5d")
            if h is None or h.empty:
                raise RuntimeError("empty")
            c = clean_tz(h)["Close"].dropna()
            return round(float(c.iloc[-1]), 1)
        return retry(_do, 3, 2, f"index {symbol}"), "live"
    except Exception:
        return fallback, "fallback"

def fetch_cnn(fallback=54):
    try:
        def _do():
            url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
            headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://edition.cnn.com/"}
            r = requests.get(url, headers=headers, timeout=15)
            r.raise_for_status()
            return round(float(r.json()["fear_and_greed"]["score"]), 1)
        return retry(_do, 3, 2, "CNN"), "live"
    except Exception:
        return fallback, "fallback"

def fetch_vix_term():
    try:
        vix = round(float(clean_tz(yf.Ticker("^VIX").history(period="5d"))["Close"].dropna().iloc[-1]), 2)
        vix3m = None
        for s in ["^VIX3M", "VIX3M", "^VXV"]:
            try:
                vix3m = round(float(clean_tz(yf.Ticker(s).history(period="5d"))["Close"].dropna().iloc[-1]), 2)
                break
            except Exception:
                continue
        if vix3m is None:
            return {"vix": vix, "vix3m": None, "spread": None, "state": "数据缺失", "code": "unavailable", "interpretation": "VIX3M暂不可用"}
        sp = round(vix3m - vix, 2)
        if sp > 0:
            return {"vix": vix, "vix3m": vix3m, "spread": sp, "state": "Contango（常态）", "code": "contango", "interpretation": "VIX3M > VIX：短期恐慌低于中期，对冲成本适中偏低。"}
        if sp < 0:
            return {"vix": vix, "vix3m": vix3m, "spread": sp, "state": "Backwardation（恐慌）", "code": "backwardation", "interpretation": "VIX3M < VIX：短期恐慌升温，对冲成本偏高。"}
        return {"vix": vix, "vix3m": vix3m, "spread": sp, "state": "平水", "code": "flat", "interpretation": "期限结构持平。"}
    except Exception:
        return {"vix": None, "vix3m": None, "spread": None, "state": "数据缺失", "code": "unavailable", "interpretation": "VIX期限结构暂不可用"}

def fetch_macro():
    out = {
        "tnx": {"current": None, "change_30d_bp": None, "date": None, "source": "unavailable"},
        "fomc": {"next_date": None, "days_until": None},
    }
    try:
        c = clean_tz(yf.Ticker("^TNX").history(period="6mo"))["Close"].dropna()
        cur = float(c.iloc[-1])
        last = c.index[-1]
        prev_s = c[c.index <= last - pd.Timedelta(days=30)]
        prev = float(prev_s.iloc[-1]) if not prev_s.empty else float(c.iloc[0])
        out["tnx"] = {"current": round(cur, 2), "change_30d_bp": round((cur - prev) * 100, 1), "date": last.strftime("%Y-%m-%d"), "source": "live"}
    except Exception:
        pass
    today = datetime.datetime.utcnow().date()
    today_s = today.strftime("%Y-%m-%d")
    fut = [d for d in FOMC_DATES if d >= today_s]
    if fut:
        nxt = fut[0]
        out["fomc"] = {"next_date": nxt, "days_until": (datetime.date.fromisoformat(nxt) - today).days}
    return out

def classify(vix, vxn, cnn):
    def lv_v(v): return 0 if v < 12 else 1 if v < 20 else 2 if v < 25 else 3 if v < 30 else 4 if v < 40 else 5
    def lv_x(v): return 0 if v < 18 else 1 if v < 25 else 2 if v < 30 else 3 if v < 40 else 4 if v < 50 else 5
    def lv_c(v): return 0 if v >= 75 else 1 if v >= 45 else 2 if v >= 25 else 3 if v >= 15 else 4 if v >= 5 else 5
    return max(lv_v(vix), lv_x(vxn), lv_c(cnn))

def send_wecom(text):
    url = os.environ.get("WECOM_WEBHOOK")
    if not url:
        return
    try:
        requests.post(url, json={"msgtype": "markdown", "markdown": {"content": text}}, timeout=10)
    except Exception:
        pass

def send_feishu(text):
    url = os.environ.get("FEISHU_WEBHOOK")
    if not url:
        return
    try:
        requests.post(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10)
    except Exception:
        pass

def load_csv(p):
    if not os.path.exists(p):
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def save_history(rows):
    os.makedirs("data", exist_ok=True)
    by = {r["date"]: r for r in rows if r.get("date")}
    clean = sorted(by.values(), key=lambda r: r["date"])[-3650:]
    with open("data/history.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, restval="")
        w.writeheader()
        w.writerows(clean)

def save_signals(sig):
    os.makedirs("data", exist_ok=True)
    with open("data/qqq_signals.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SIGNAL_FIELDS)
        w.writeheader()
        for s in sig[-100:]:
            w.writerow(s)

def save_weekly_csv(df, years=5):
    os.makedirs("data", exist_ok=True)
    cut = pd.Timestamp(datetime.datetime.utcnow() - datetime.timedelta(days=365 * years))
    d = df[df.index >= cut].copy()
    pd.DataFrame({
        "date": d.index.strftime("%Y-%m-%d"),
        "close": d["Close"].round(2).values,
        "ma20": d["MA20"].round(2).values,
        "ma30": d["MA30"].round(2).values,
    }).to_csv("data/qqq_weekly.csv", index=False)

def fetch_qqq_swing():
    t = yf.Ticker("QQQ")
    daily = history_safe(t, period="12y", interval="1d")
    w = daily.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    w["MA20"] = w["Close"].rolling(20).mean()
    w["MA30"] = w["Close"].rolling(30).mean()
    w = w.dropna(subset=["MA20", "MA30"])
    if len(w) < 35:
        return None
    save_weekly_csv(w, 5)
    now = pd.Timestamp(datetime.datetime.utcnow())
    signals = []
    waiting = False
    for i in range(2, len(w)):
        if (w.index[i] + pd.Timedelta(hours=22)) > now:
            continue
        dt = w.index[i].strftime("%Y-%m-%d")
        close = float(w["Close"].iloc[i])
        m20 = float(w["MA20"].iloc[i])
        m30 = float(w["MA30"].iloc[i])
        below = lambda j: float(w["Close"].iloc[j]) < float(w["MA20"].iloc[j])
        c0 = float(w["Close"].iloc[i - 2])
        chg = (close - c0) / c0 * 100 if c0 else 0
        if below(i - 2) and below(i - 1) and below(i) and chg <= -5:
            signals.append({"date": dt, "type": "回调触发", "price": round(close, 2), "ma20": round(m20, 2), "ma30": round(m30, 2), "detail": f"连续3周低于20周线，3周涨跌 {chg:.2f}%"})
            waiting = True
        if waiting and close > m20 and close > m30:
            signals.append({"date": dt, "type": "重新入场", "price": round(close, 2), "ma20": round(m20, 2), "ma30": round(m30, 2), "detail": "周收盘站上20/30周线"})
            waiting = False
    cw = w[(w.index + pd.Timedelta(hours=22)) <= now]
    if len(cw) < 3:
        return None
    li = len(cw) - 1
    close = float(cw["Close"].iloc[li])
    m20 = float(cw["MA20"].iloc[li])
    m30 = float(cw["MA30"].iloc[li])
    belowc = lambda j: float(cw["Close"].iloc[j]) < float(cw["MA20"].iloc[j])
    c1 = float(cw["Close"].iloc[li - 2])
    chg = (close - c1) / c1 * 100 if c1 else 0
    w1, w2, w3 = belowc(li - 2), belowc(li - 1), belowc(li)
    trig = w1 and w2 and w3 and chg <= -5
    above = close > m20 and close > m30
    state = "等待重新入场" if waiting else ("已重新入场 / 正常观察" if signals and signals[-1]["type"] == "重新入场" else ("回调触发" if trig else "正常观察"))
    highs = history_safe(t, period="max")["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else close
    cur_price = float(daily["Close"].dropna().iloc[-1])
    dd = (cur_price - high_all) / high_all * 100 if high_all else 0
    target = high_all * 0.75
    gap = 25 - abs(dd)
    need = (target - cur_price) / cur_price * 100 if cur_price else 0
    return {
        "state": state,
        "current_week_date": cw.index[li].strftime("%Y-%m-%d"),
        "current_close": round(close, 2),
        "ma20": round(m20, 2),
        "ma30": round(m30, 2),
        "checklist": {
            "week1_below_ma20": bool(w1),
            "week2_below_ma20": bool(w2),
            "week3_below_ma20": bool(w3),
            "chg_3w_pct": round(chg, 2),
            "trigger_condition_met": bool(trig),
            "close_above_ma20_ma30": bool(above),
            "reentry_condition_met": bool(above),
        },
        "drawdown_monitor": {
            "high_all": round(high_all, 2),
            "current_price": round(cur_price, 2),
            "current_drawdown_pct": round(dd, 2),
            "target_drawdown_pct": -25.0,
            "target_price": round(target, 2),
            "gap_to_target_pct_points": round(gap, 2),
            "further_drop_needed_pct": round(need, 2),
            "reached_target": bool(dd <= -25.0),
        },
        "signals": signals[-100:],
    }

def build_price_history():
    start_dt = datetime.datetime(1999, 1, 1)
    end_dt = datetime.datetime.utcnow() + datetime.timedelta(days=1)
    series = {}
    qqq_h = history_safe(yf.Ticker("QQQ"), start=start_dt, end=end_dt)
    series["QQQ"] = qqq_h["Close"].dropna()
    voo_close = pd.Series(dtype=float)
    try:
        voo_h = history_safe(yf.Ticker("VOO"), start=start_dt, end=end_dt)
        voo_close = voo_h["Close"].dropna()
    except Exception as e:
        print("[WARN] VOO history", e)
    if not voo_close.empty and voo_close.index[0] > pd.Timestamp(start_dt):
        try:
            spy_h = history_safe(yf.Ticker("SPY"), start=start_dt, end=voo_close.index[0])
            spy_close = spy_h["Close"].dropna()
            if not spy_close.empty:
                ratio = float(voo_close.iloc[0]) / float(spy_close.iloc[-1])
                voo_close = pd.concat([spy_close * ratio, voo_close])
                voo_close = voo_close[~voo_close.index.duplicated(keep="last")].sort_index()
        except Exception as e:
            print("[WARN] SPY proxy", e)
    if voo_close.empty:
        try:
            voo_close = history_safe(yf.Ticker("SPY"), start=start_dt, end=end_dt)["Close"].dropna()
        except Exception:
            pass
    series["VOO"] = voo_close
    dfs = []
    for sym, closes in series.items():
        if closes.empty:
            continue
        ma200 = closes.rolling(200).mean()
        dd = (closes / closes.cummax() - 1) * 100
        dfs.append(pd.DataFrame({f"{sym.lower()}_close": closes, f"{sym.lower()}_ma200": ma200, f"{sym.lower()}_drawdown": dd}))
    if not dfs:
        return {}
    merged = dfs[0]
    for df in dfs[1:]:
        merged = merged.join(df, how="outer")
    merged = merged.sort_index()
    merged.index = merged.index.strftime("%Y-%m-%d")
    os.makedirs("data", exist_ok=True)
    merged.round(2).to_csv("data/price_history.csv", index_label="date")
    stats = {}
    for sym, closes in series.items():
        if closes.empty:
            continue
        dd = ((closes / closes.cummax() - 1) * 100).dropna()
        if dd.empty:
            continue
        last_date = dd.index[-1]
        dd_1y = dd[dd.index >= last_date - pd.Timedelta(days=365)]
        dd_10y = dd[dd.index >= last_date - pd.Timedelta(days=365 * 10)]
        stats[sym] = {
            "current_drawdown": round(float(dd.iloc[-1]), 2),
            "max_drawdown_10y": round(float(dd_10y.min()), 2) if not dd_10y.empty else None,
            "avg_drawdown_10y": round(float(dd_10y.mean()), 2) if not dd_10y.empty else None,
            "pct_days_below_10": round(float((dd_10y <= -10).mean() * 100), 1) if not dd_10y.empty else None,
            "max_drawdown_1y": round(float(dd_1y.min()), 2) if not dd_1y.empty else None,
            "max_drawdown_all": round(float(dd.min()), 2),
        }
    return stats

def main():
    prev_data = {}
    if os.path.exists("data/data.json"):
        try:
            with open("data/data.json", encoding="utf-8") as f:
                prev_data = json.load(f)
        except Exception:
            pass
    qqq = fetch_etf("QQQ", (prev_data.get("qqq") or {}).get("pe_ttm"))
    voo = fetch_etf("VOO", (prev_data.get("voo") or {}).get("pe_ttm"))
    vix, vix_status = fetch_index("^VIX", 14.8)
    vxn, vxn_status = fetch_index("^VXN", 20.1)
    cnn, cnn_status = fetch_cnn()
    level = classify(vix, vxn, cnn)
    trade_date = qqq["date"]
    vix_term = fetch_vix_term()
    macro = fetch_macro()
    rows = load_csv("data/history.csv")
    pe_history = {"QQQ": {}, "VOO": {}}
    quality_issues = []
    if cnn_status != "live":
        quality_issues.append("CNN 恐慌贪婪指数为兜底值")
    if vix_status != "live":
        quality_issues.append("VIX 为兜底值")
    if vxn_status != "live":
        quality_issues.append("VXN 为兜底值")
    for sym, etf in [("QQQ", qqq), ("VOO", voo)]:
        hom = fetch_history_of_market(sym)
        if hom:
            etf.update({
                "pe": hom["pe"], "percentile": hom["percentile"], "label": hom["label"],
                "pe_source": hom["source"], "percentile_source": "history_of_market",
                "history_count": hom["history_count"], "min_10y": hom["min_10y"],
                "median_10y": hom["median_10y"], "max_10y": hom["max_10y"],
            })
            pe_history[sym] = {
                "series": hom["series"], "min": hom["min_10y"], "median": hom["median_10y"],
                "max": hom["max_10y"], "current": hom["pe"], "percentile": hom["percentile"],
            }
        else:
            cfg = VALUATION_FALLBACK[sym]
            etf.update({
                "pe": cfg["pe"], "percentile": cfg["percentile"], "label": cfg["label"],
                "pe_source": "config_fallback", "percentile_source": "config_fallback",
                "history_count": 0, "min_10y": None, "median_10y": None, "max_10y": None,
            })
            quality_issues.append(f"{sym} 远期PE为兜底值")
    os.makedirs("data", exist_ok=True)
    with open("data/pe_history.json", "w", encoding="utf-8") as f:
        json.dump(pe_history, f, ensure_ascii=False, indent=2)
    swing = fetch_qqq_swing()
    if swing:
        save_signals(swing["signals"])
    row = {
        "date": trade_date,
        "qqq_price": qqq["price"], "qqq_ma200": qqq["ma200"],
        "qqq_ma_dev": qqq["ma_dev_pct"], "qqq_drawdown": qqq["drawdown_pct"],
        "qqq_pe": qqq["pe"] if qqq["pe_source"] == "history_of_market" else "",
        "qqq_pe_ttm": qqq.get("pe_ttm") if qqq.get("pe_ttm") is not None else "",
        "voo_price": voo["price"], "voo_ma200": voo["ma200"],
        "voo_ma_dev": voo["ma_dev_pct"], "voo_drawdown": voo["drawdown_pct"],
        "voo_pe": voo["pe"] if voo["pe_source"] == "history_of_market" else "",
        "voo_pe_ttm": voo.get("pe_ttm") if voo.get("pe_ttm") is not None else "",
        "vix": vix, "vxn": vxn, "cnn": cnn,
        "level": level, "state": STATE[level], "coefficient": COEFF[level],
    }
    rows = [r for r in rows if r.get("date") != trade_date]
    rows.append(row)
    save_history(rows)
    stats = build_price_history()
    data = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "trade_date": trade_date,
        "cnn": cnn, "cnn_status": cnn_status,
        "vix": vix, "vix_status": vix_status,
        "vxn": vxn, "vxn_status": vxn_status,
        "level": level, "state": STATE[level], "coefficient": COEFF[level],
        "qqq": qqq, "voo": voo,
        "pe_basis": "指数远期PE（Forward P/E, NTM），非ETF自身TTM PE",
        "percentile_basis": "与PE同口径的10年历史分位",
        "ttm_basis": "VOO TTM：近10年月度回填 + 每日更新；QQQ TTM：每日积累",
        "price_history_note": "1999至今；VOO 2010上市前用SPY按衔接比例换算拼接",
        "data_quality": {"ok": len(quality_issues) == 0, "issues": quality_issues},
        "qqq_swing": swing,
        "vix_term": vix_term,
        "macro": macro,
        "stats": stats,
        "history_days": len(rows),
    }
    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    cnn_note = "" if cnn_status == "live" else "（兜底）"
    swing_note = f"\nQQQ波段：{swing['state']} | 距25%回撤还差 {swing['drawdown_monitor']['gap_to_target_pct_points']} 个百分点" if swing else ""
    voo_ttm_txt = f"{voo['pe_ttm']}x" if voo.get("pe_ttm") is not None else "--"
    qqq_ttm_txt = f"{qqq['pe_ttm']}x" if qqq.get("pe_ttm") is not None else "--"
    prefix = ""
    if quality_issues:
        prefix = "⚠️ 数据异常提醒\n" + "\n".join(f"- {x}" for x in quality_issues) + "\n\n"
        alarm = "⚠️ 美东温度计数据异常（走兜底）\n" + "\n".join(f"- {x}" for x in quality_issues) + "\n请检查 Actions 日志。"
        send_wecom(alarm)
        send_feishu(alarm)
    msg = (
        f"{prefix}📊 美东温度计更新 {trade_date}\n"
        f"CNN：{cnn}{cnn_note} | VIX/VXN：{vix}/{vxn}\n"
        f"VIX期限：{vix_term.get('state')}（价差 {vix_term.get('spread')}）\n"
        f"档位：{STATE[level]}（{COEFF[level]}倍）\n"
        f"QQQ：${qqq['price']}（{qqq['change_pct']:+.2f}%）回撤 {qqq['drawdown_pct']}% | 远期PE {qqq['pe']}x 分位{qqq['percentile']}% | TTM {qqq_ttm_txt}\n"
        f"VOO：${voo['price']}（{voo['change_pct']:+.2f}%）回撤 {voo['drawdown_pct']}% | 远期PE {voo['pe']}x 分位{voo['percentile']}% | TTM {voo_ttm_txt}"
        f"{swing_note}"
    )
    send_feishu(msg)
    send_wecom(msg)

if __name__ == "__main__":
    main()
