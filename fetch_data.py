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

# 静态 FOMC 决议日（取每次会议最后一天，覆盖 2025-2027）
FOMC_DATES = [
    "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18",
    "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
    "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-16",
    "2027-07-28", "2027-09-22", "2027-10-27", "2027-12-08",
]

def safe_float(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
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
    raise RuntimeError(f"{label} 重试失败: {last}")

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
    return retry(_do, retries=3, delay=2, label="yfinance history")

def extract_hom_series(data):
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        raw = (
            data.get("forward")
            or data.get("trailing")
            or data.get("history")
            or data.get("series")
            or data.get("values")
            or data.get("data")
            or []
        )
    else:
        raw = []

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
        data = retry(_do, retries=3, delay=2, label=f"HOM {symbol}")

        current = data.get("current", {}) if isinstance(data, dict) else {}
        pe = current.get("forward") or current.get("trailing") or (
            data.get("current_pe") if isinstance(data, dict) else None
        )
        history_clean = extract_hom_series(data)

        if pe is None and history_clean:
            pe = history_clean[-1][1]
        if pe is None or len(history_clean) < 20:
            return None
        pe = round(float(pe), 2)

        cutoff = (datetime.datetime.utcnow() - datetime.timedelta(days=365 * 10)).strftime("%Y-%m-%d")
        recent_10y = [(d, v) for d, v in history_clean if d >= cutoff]
        if len(recent_10y) < 20:
            recent_10y = history_clean[-500:]

        vals = [v for _, v in recent_10y]
        pct = sum(1 for v in vals if v < pe) / len(vals) * 100
        percentile = round(pct, 1)

        if percentile < 20:
            label = "历史低估区间"
        elif percentile < 40:
            label = "偏低合理区间"
        elif percentile < 60:
            label = "合理区间"
        elif percentile < 80:
            label = "偏高区间"
        else:
            label = "高估区间"

        series = recent_10y
        if len(series) > 500:
            step = max(1, len(series) // 500)
            series = series[::step]
            if series[-1][0] != recent_10y[-1][0]:
                series.append(recent_10y[-1])

        return {
            "pe": pe,
            "percentile": percentile,
            "label": label,
            "source": "history_of_market",
            "history_count": len(vals),
            "data_start": recent_10y[0][0],
            "min_10y": round(min(vals), 2),
            "median_10y": round(float(pd.Series(vals).median()), 2),
            "max_10y": round(max(vals), 2),
            "series": [{"date": d, "pe": round(v, 2)} for d, v in series],
        }
    except Exception as e:
        print(f"[WARN] HOM fetch failed for {symbol}: {e}")
        return None

def fetch_ttm_pe(ticker_obj):
    try:
        info = ticker_obj.info or {}
        v = info.get("trailingPE")
        if v is not None:
            return round(float(v), 2), "live"
    except Exception as e:
        print(f"[WARN] trailingPE failed: {e}")
    return None, "unavailable"

def fetch_etf(symbol, prev_pe_ttm=None):
    t = yf.Ticker(symbol)
    h1 = history_safe(t, period="1y")
    closes = h1["Close"].dropna()
    current = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else current
    ma200 = float(closes.tail(200).mean())

    hall = history_safe(t, period="max")
    highs = hall["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else current
    last_date = h1.index[-1].strftime("%Y-%m-%d")

    pe_ttm, pe_ttm_source = fetch_ttm_pe(t)
    if pe_ttm is None and prev_pe_ttm is not None:
        pe_ttm = prev_pe_ttm
        pe_ttm_source = "cache"

    return {
        "symbol": symbol,
        "date": last_date,
        "price": round(current, 2),
        "change_pct": round((current - prev) / prev * 100, 2) if prev else 0.0,
        "ma200": round(ma200, 2),
        "ma_dev_pct": round((current - ma200) / ma200 * 100, 2) if ma200 else 0.0,
        "high_all": round(high_all, 2),
        "drawdown_pct": round((current - high_all) / high_all * 100, 2) if high_all else 0.0,
        "pe_ttm": pe_ttm,
        "pe_ttm_source": pe_ttm_source,
    }

def fetch_index(symbol, fallback):
    try:
        def _do():
            h = yf.Ticker(symbol).history(period="5d")
            if h is None or h.empty:
                raise RuntimeError("empty")
            c = clean_tz(h)["Close"].dropna()
            if c.empty:
                raise RuntimeError("empty close")
            return round(float(c.iloc[-1]), 1)
        return retry(_do, retries=3, delay=2, label=f"index {symbol}"), "live"
    except Exception:
        return fallback, "fallback"

def fetch_index_series(symbol, start="2016-01-01"):
    try:
        h = history_safe(yf.Ticker(symbol), start=start)
        return h["Close"].dropna()
    except Exception as e:
        print(f"[WARN] series {symbol} failed: {e}")
        return pd.Series(dtype=float)

def fetch_cnn_with_history(fallback=54):
    try:
        def _do():
            url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Referer": "https://edition.cnn.com/",
                "Accept": "application/json, text/plain, */*",
            }
            r = requests.get(url, headers=headers, timeout=15)
            r.raise_for_status()
            return r.json()
        data = retry(_do, retries=3, delay=2, label="CNN")
        score = round(float(data["fear_and_greed"]["score"]), 1)

        hist_raw = data.get("fear_and_greed_historical") or {}
        if isinstance(hist_raw, dict):
            hist_raw = hist_raw.get("data") or []
        hist_vals = []
        for item in hist_raw:
            if not isinstance(item, dict):
                continue
            x = item.get("x") or item.get("date")
            y = safe_float(item.get("y") or item.get("score") or item.get("value"))
            if x is None or y is None:
                continue
            try:
                if isinstance(x, (int, float)):
                    ts = pd.to_datetime(x, unit="ms", utc=True).tz_convert(None)
                else:
                    ts = pd.to_datetime(x, utc=True).tz_convert(None)
                if ts.strftime("%Y-%m-%d") >= "2016-01-01":
                    hist_vals.append(y)
            except Exception:
                continue
        return score, "live", hist_vals
    except Exception:
        return fallback, "fallback", []

def percentile_rank(current, series):
    vals = [float(v) for v in series if v is not None and not pd.isna(v)]
    if not vals or current is None:
        return None, 0
    pct = sum(1 for v in vals if v <= float(current)) / len(vals) * 100
    return round(pct, 1), len(vals)

def fetch_vix_term():
    try:
        vix_h = history_safe(yf.Ticker("^VIX"), period="5d")
        vix = round(float(vix_h["Close"].dropna().iloc[-1]), 2)
        vix3m = None
        for sym in ["^VIX3M", "VIX3M"]:
            try:
                h3 = history_safe(yf.Ticker(sym), period="5d")
                vix3m = round(float(h3["Close"].dropna().iloc[-1]), 2)
                break
            except Exception:
                continue
        if vix3m is None:
            return {
                "vix": vix, "vix3m": None, "spread": None,
                "state": "数据缺失", "code": "unavailable",
                "interpretation": "VIX3M 暂未取到，无法判断期限结构"
            }
        spread = round(vix3m - vix, 2)
        if spread > 0:
            code, state = "contango", "Contango（常态）"
            interp = "VIX3M > VIX：短期波动预期低于中期，市场情绪相对平稳，对冲成本适中偏低。"
        elif spread < 0:
            code, state = "backwardation", "Backwardation（恐慌）"
            interp = "VIX3M < VIX：短期恐慌升温，近月波动高于远月，避险需求强，此时对冲成本偏高。"
        else:
            code, state = "flat", "平水"
            interp = "VIX3M = VIX：期限结构持平。"
        return {
            "vix": vix, "vix3m": vix3m, "spread": spread,
            "state": state, "code": code, "interpretation": interp
        }
    except Exception as e:
        print(f"[WARN] vix_term failed: {e}")
        return {
            "vix": None, "vix3m": None, "spread": None,
            "state": "数据缺失", "code": "unavailable",
            "interpretation": "VIX 期限结构数据暂不可用"
        }

def fetch_macro():
    out = {
        "tnx": {"current": None, "change_30d_bp": None, "date": None, "source": "unavailable"},
        "fomc": {"next_date": None, "days_until": None},
    }
    try:
        h = history_safe(yf.Ticker("^TNX"), period="6mo")
        closes = h["Close"].dropna()
        cur = float(closes.iloc[-1])
        last_date = closes.index[-1]
        cutoff = last_date - pd.Timedelta(days=30)
        prev_series = closes[closes.index <= cutoff]
        prev = float(prev_series.iloc[-1]) if not prev_series.empty else float(closes.iloc[0])
        change_bp = round((cur - prev) * 100, 1)  # ^TNX 是百分数，差值 *100 = bp
        out["tnx"] = {
            "current": round(cur, 2),
            "change_30d_bp": change_bp,
            "date": last_date.strftime("%Y-%m-%d"),
            "source": "live"
        }
    except Exception as e:
        print(f"[WARN] TNX failed: {e}")

    today = datetime.datetime.utcnow().date()
    today_str = today.strftime("%Y-%m-%d")
    future = [d for d in FOMC_DATES if d >= today_str]
    if future:
        nxt = future[0]
        days = (datetime.date.fromisoformat(nxt) - today).days
        out["fomc"] = {"next_date": nxt, "days_until": days}
    return out

def classify(vix, vxn, cnn):
    def lv_vix(v): return 0 if v < 12 else 1 if v < 20 else 2 if v < 25 else 3 if v < 30 else 4 if v < 40 else 5
    def lv_vxn(v): return 0 if v < 18 else 1 if v < 25 else 2 if v < 30 else 3 if v < 40 else 4 if v < 50 else 5
    def lv_cnn(v): return 0 if v >= 75 else 1 if v >= 45 else 2 if v >= 25 else 3 if v >= 15 else 4 if v >= 5 else 5
    return max(lv_vix(vix), lv_vxn(vxn), lv_cnn(cnn))

def send_feishu(text):
    url = os.environ.get("FEISHU_WEBHOOK")
    if not url:
        return
    try:
        requests.post(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10)
    except Exception:
        pass

def send_wecom(text):
    url = os.environ.get("WECOM_WEBHOOK")
    if not url:
        return
    try:
        requests.post(url, json={"msgtype": "markdown", "markdown": {"content": text}}, timeout=10)
    except Exception:
        pass

def load_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def save_history(rows):
    os.makedirs("data", exist_ok=True)
    # 按日期去重：保留最后一条，再按日期升序
    by_date = {}
    for r in rows:
        d = r.get("date")
        if d:
            by_date[d] = r
    cleaned = sorted(by_date.values(), key=lambda r: r["date"])
    if len(cleaned) > 3650:
        cleaned = cleaned[-3650:]
    with open("data/history.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, restval="")
        w.writeheader()
        w.writerows(cleaned)

def save_signals(signals):
    os.makedirs("data", exist_ok=True)
    with open("data/qqq_signals.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SIGNAL_FIELDS)
        w.writeheader()
        for s in signals[-100:]:
            w.writerow(s)

def save_weekly_csv(weekly_df, years=5):
    os.makedirs("data", exist_ok=True)
    cutoff = pd.Timestamp(datetime.datetime.utcnow() - datetime.timedelta(days=365 * years))
    df = weekly_df[weekly_df.index >= cutoff].copy()
    out = pd.DataFrame({
        "date": df.index.strftime("%Y-%m-%d"),
        "close": df["Close"].round(2).values,
        "ma20": df["MA20"].round(2).values,
        "ma30": df["MA30"].round(2).values,
    })
    out.to_csv("data/qqq_weekly.csv", index=False)

def fetch_qqq_swing():
    t = yf.Ticker("QQQ")
    daily = history_safe(t, period="12y", interval="1d")
    weekly = daily.resample("W-FRI").agg({
        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
    }).dropna(subset=["Close"])
    weekly["MA20"] = weekly["Close"].rolling(20).mean()
    weekly["MA30"] = weekly["Close"].rolling(30).mean()
    weekly = weekly.dropna(subset=["MA20", "MA30"])
    if len(weekly) < 35:
        return None

    save_weekly_csv(weekly, years=5)

    now_utc = pd.Timestamp(datetime.datetime.utcnow())
    signals = []
    waiting_reentry = False

    for i in range(2, len(weekly)):
        dt_ts = weekly.index[i]
        if (dt_ts + pd.Timedelta(hours=22)) > now_utc:
            continue
        dt = dt_ts.strftime("%Y-%m-%d")
        close = float(weekly["Close"].iloc[i])
        ma20 = float(weekly["MA20"].iloc[i])
        ma30 = float(weekly["MA30"].iloc[i])

        below20 = lambda j: float(weekly["Close"].iloc[j]) < float(weekly["MA20"].iloc[j])
        c0 = float(weekly["Close"].iloc[i-2])
        chg_3w = (close - c0) / c0 * 100 if c0 else 0.0

        # 回调触发：连续3周低于20周线 + 3周涨跌幅 <= -5%（负=跌）
        if below20(i-2) and below20(i-1) and below20(i) and chg_3w <= -5.0:
            signals.append({
                "date": dt, "type": "回调触发",
                "price": round(close, 2), "ma20": round(ma20, 2), "ma30": round(ma30, 2),
                "detail": f"连续3周低于20周线，3周涨跌 {chg_3w:.2f}%"
            })
            waiting_reentry = True

        # 重新入场：周收盘站上20/30周线
        above_both = close > ma20 and close > ma30
        if waiting_reentry and above_both:
            signals.append({
                "date": dt, "type": "重新入场",
                "price": round(close, 2), "ma20": round(ma20, 2), "ma30": round(ma30, 2),
                "detail": "周收盘站上20/30周线"
            })
            waiting_reentry = False

    completed_weekly = weekly[(weekly.index + pd.Timedelta(hours=22)) <= now_utc]
    if len(completed_weekly) < 3:
        return None

    w = completed_weekly
    last_idx = len(w) - 1
    cur_close = float(w["Close"].iloc[last_idx])
    cur_ma20 = float(w["MA20"].iloc[last_idx])
    cur_ma30 = float(w["MA30"].iloc[last_idx])
    cur_date = w.index[last_idx].strftime("%Y-%m-%d")

    below20_cur = lambda j: float(w["Close"].iloc[j]) < float(w["MA20"].iloc[j])
    c1 = float(w["Close"].iloc[last_idx - 2])
    chg_3w_now = ((cur_close - c1) / c1 * 100) if c1 else 0.0

    w1_ok = below20_cur(last_idx - 2)
    w2_ok = below20_cur(last_idx - 1)
    w3_ok = below20_cur(last_idx)
    trigger_met_now = w1_ok and w2_ok and w3_ok and chg_3w_now <= -5.0
    close_above_both = cur_close > cur_ma20 and cur_close > cur_ma30
    reentry_met_now = close_above_both

    if waiting_reentry:
        state = "等待重新入场"
    elif signals and signals[-1]["type"] == "重新入场" and not waiting_reentry:
        state = "已重新入场 / 正常观察"
    elif trigger_met_now:
        state = "回调触发"
    else:
        state = "正常观察"

    hall = history_safe(t, period="max")
    highs = hall["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else cur_close
    current_price = float(daily["Close"].dropna().iloc[-1])
    current_dd = (current_price - high_all) / high_all * 100 if high_all else 0.0
    target_price = high_all * 0.75
    gap_pts = 25.0 - abs(current_dd)
    further_drop_needed = (target_price - current_price) / current_price * 100 if current_price else 0.0

    return {
        "state": state,
        "current_week_date": cur_date,
        "current_close": round(cur_close, 2),
        "ma20": round(cur_ma20, 2),
        "ma30": round(cur_ma30, 2),
        "checklist": {
            "week1_below_ma20": bool(w1_ok),
            "week2_below_ma20": bool(w2_ok),
            "week3_below_ma20": bool(w3_ok),
            "chg_3w_pct": round(chg_3w_now, 2),
            "trigger_condition_met": bool(trigger_met_now),
            "close_above_ma20_ma30": bool(close_above_both),
            "reentry_condition_met": bool(reentry_met_now),
        },
        "drawdown_monitor": {
            "high_all": round(high_all, 2),
            "current_price": round(current_price, 2),
            "current_drawdown_pct": round(current_dd, 2),
            "target_drawdown_pct": -25.0,
            "target_price": round(target_price, 2),
            "gap_to_target_pct_points": round(gap_pts, 2),
            "further_drop_needed_pct": round(further_drop_needed, 2),
            "reached_target": bool(current_dd <= -25.0),
        },
        "signals": signals[-100:]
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
        print(f"[WARN] VOO history failed: {e}")

    if not voo_close.empty and voo_close.index[0] > pd.Timestamp(start_dt):
        try:
            spy_h = history_safe(yf.Ticker("SPY"), start=start_dt, end=voo_close.index[0])
            spy_close = spy_h["Close"].dropna()
            if not spy_close.empty:
                spy_last = float(spy_close.iloc[-1])
                voo_first = float(voo_close.iloc[0])
                ratio = voo_first / spy_last if spy_last else 1.0
                spy_scaled = spy_close * ratio
                voo_close = pd.concat([spy_scaled, voo_close])
                voo_close = voo_close[~voo_close.index.duplicated(keep="last")].sort_index()
        except Exception as e:
            print(f"[WARN] SPY proxy failed: {e}")

    if voo_close.empty:
        try:
            spy_h = history_safe(yf.Ticker("SPY"), start=start_dt, end=end_dt)
            voo_close = spy_h["Close"].dropna()
        except Exception as e:
            print(f"[WARN] SPY fallback failed: {e}")

    series["VOO"] = voo_close

    dfs = []
    for sym, closes in series.items():
        if closes.empty:
            continue
        ma200 = closes.rolling(200).mean()
        cummax = closes.cummax()
        dd = (closes / cummax - 1) * 100
        df = pd.DataFrame({
            f"{sym.lower()}_close": closes,
            f"{sym.lower()}_ma200": ma200,
            f"{sym.lower()}_drawdown": dd,
        })
        dfs.append(df)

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
        one_year_cut = last_date - pd.Timedelta(days=365)
        ten_year_cut = last_date - pd.Timedelta(days=365 * 10)
        dd_1y = dd[dd.index >= one_year_cut]
        dd_10y = dd[dd.index >= ten_year_cut]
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

    prev_qqq_ttm = (prev_data.get("qqq") or {}).get("pe_ttm")
    prev_voo_ttm = (prev_data.get("voo") or {}).get("pe_ttm")

    qqq = fetch_etf("QQQ", prev_pe_ttm=prev_qqq_ttm)
    voo = fetch_etf("VOO", prev_pe_ttm=prev_voo_ttm)
    vix, vix_status = fetch_index("^VIX", 14.8)
    vxn, vxn_status = fetch_index("^VXN", 20.1)
    cnn, cnn_status, cnn_hist = fetch_cnn_with_history()
    level = classify(vix, vxn, cnn)
    trade_date = qqq["date"]

    vix_term = fetch_vix_term()
    macro = fetch_macro()

    # 情绪历史分位（2016 至今）
    vix_series = fetch_index_series("^VIX", "2016-01-01")
    vxn_series = fetch_index_series("^VXN", "2016-01-01")
    vix_pct, vix_cnt = percentile_rank(vix, vix_series)
    vxn_pct, vxn_cnt = percentile_rank(vxn, vxn_series)
    cnn_pct, cnn_cnt = percentile_rank(cnn, cnn_hist)
    cnn_pct_src = "cnn_api_history" if cnn_cnt >= 30 else "unavailable"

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
                "pe": hom["pe"],
                "percentile": hom["percentile"],
                "label": hom["label"],
                "pe_source": hom["source"],
                "percentile_source": "history_of_market",
                "history_count": hom["history_count"],
                "min_10y": hom["min_10y"],
                "median_10y": hom["median_10y"],
                "max_10y": hom["max_10y"],
            })
            pe_history[sym] = {
                "series": hom["series"],
                "min": hom["min_10y"],
                "median": hom["median_10y"],
                "max": hom["max_10y"],
                "current": hom["pe"],
                "percentile": hom["percentile"],
            }
        else:
            cfg = VALUATION_FALLBACK[sym]
            etf.update({
                "pe": cfg["pe"],
                "percentile": cfg["percentile"],
                "label": cfg["label"],
                "pe_source": "config_fallback",
                "percentile_source": "config_fallback",
                "history_count": 0,
                "min_10y": None,
                "median_10y": None,
                "max_10y": None,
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
        "qqq_price": qqq["price"],
        "qqq_ma200": qqq["ma200"],
        "qqq_ma_dev": qqq["ma_dev_pct"],
        "qqq_drawdown": qqq["drawdown_pct"],
        "qqq_pe": qqq["pe"] if qqq["pe_source"] == "history_of_market" else "",
        "qqq_pe_ttm": qqq.get("pe_ttm") if qqq.get("pe_ttm") is not None else "",
        "voo_price": voo["price"],
        "voo_ma200": voo["ma200"],
        "voo_ma_dev": voo["ma_dev_pct"],
        "voo_drawdown": voo["drawdown_pct"],
        "voo_pe": voo["pe"] if voo["pe_source"] == "history_of_market" else "",
        "voo_pe_ttm": voo.get("pe_ttm") if voo.get("pe_ttm") is not None else "",
        "vix": vix,
        "vxn": vxn,
        "cnn": cnn,
        "level": level,
        "state": STATE[level],
        "coefficient": COEFF[level],
    }
    # 保留历史行，仅替换/追加当前交易日
    rows = [r for r in rows if r.get("date") != trade_date]
    rows.append(row)
    save_history(rows)

    stats = build_price_history()

    key_levels = {}
    if swing:
        dm = swing["drawdown_monitor"]
        key_levels = {
            "ma20_week": swing["ma20"],
            "ma30_week": swing["ma30"],
            "ma200_day": qqq["ma200"],
            "target_25_price": dm["target_price"],
            "gap_to_target_pct_points": dm["gap_to_target_pct_points"],
            "further_drop_needed_pct": dm["further_drop_needed_pct"],
            "current_drawdown_pct": dm["current_drawdown_pct"],
        }

    data = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "trade_date": trade_date,
        "cnn": cnn,
        "cnn_status": cnn_status,
        "vix": vix,
        "vix_status": vix_status,
        "vxn": vxn,
        "vxn_status": vxn_status,
        "level": level,
        "state": STATE[level],
        "coefficient": COEFF[level],
        "qqq": qqq,
        "voo": voo,
        "pe_basis": "指数远期PE（Forward P/E, NTM），非ETF自身TTM PE",
        "percentile_basis": "与PE同口径的10年历史分位",
        "ttm_basis": "VOO/QQQ PE TTM 为ETF底层滚动12个月实际盈利口径，按交易日随收盘自动更新",
        "price_history_note": "1999至今；VOO 2010上市前用SPY按衔接比例换算拼接",
        "data_quality": {"ok": len(quality_issues) == 0, "issues": quality_issues},
        "qqq_swing": swing,
        "key_levels": key_levels,
        "vix_term": vix_term,
        "sentiment_percentiles": {
            "since": "2016-01-01",
            "cnn": {"current": cnn, "percentile": cnn_pct, "count": cnn_cnt, "source": cnn_pct_src},
            "vix": {"current": vix, "percentile": vix_pct, "count": vix_cnt, "source": "yfinance"},
            "vxn": {"current": vxn, "percentile": vxn_pct, "count": vxn_cnt, "source": "yfinance"},
        },
        "macro": macro,
        "stats": stats,
        "history_days": len(rows),
    }
    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    cnn_note = "" if cnn_status == "live" else "（兜底）"
    swing_note = ""
    if swing:
        swing_note = f"\nQQQ波段：{swing['state']} | 距25%回撤还差 {swing['drawdown_monitor']['gap_to_target_pct_points']} 个百分点"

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
