import json, os, csv, datetime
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
    "qqq_price", "qqq_ma200", "qqq_ma_dev", "qqq_drawdown", "qqq_pe",
    "voo_price", "voo_ma200", "voo_ma_dev", "voo_drawdown", "voo_pe",
    "vix", "vxn", "cnn", "level", "state", "coefficient"
]
SIGNAL_FIELDS = ["date", "type", "price", "ma20", "ma30", "detail"]

HOM_ENDPOINTS = {
    "VOO": "https://historyofmarket.com/api/sp500/forward-pe.json",
    "QQQ": "https://historyofmarket.com/api/ndx/forward-pe.json",
}

def safe_float(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def fetch_history_of_market(symbol):
    url = HOM_ENDPOINTS.get(symbol)
    if not url:
        return None
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        data = r.json()

        current = data.get("current", {}) if isinstance(data, dict) else {}
        pe = current.get("forward") or current.get("trailing") or data.get("current_pe")

        history_list = (
            data.get("forward")
            or data.get("trailing")
            or data.get("history")
            or []
        )

        history_clean = []
        if isinstance(history_list, list):
            for item in history_list:
                if isinstance(item, dict):
                    d = item.get("date") or item.get("d")
                    v = safe_float(item.get("value") or item.get("pe") or item.get("v"))
                    if d and v is not None:
                        history_clean.append((str(d), v))

        if pe is None and history_clean:
            pe = history_clean[-1][1]
        if pe is None:
            return None
        pe = round(float(pe), 2)

        if len(history_clean) < 20:
            return None

        history_clean.sort(key=lambda x: x[0])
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

        return {
            "pe": pe,
            "percentile": percentile,
            "label": label,
            "source": "history_of_market",
            "history_count": len(vals),
            "data_start": recent_10y[0][0],
        }
    except Exception as e:
        print(f"[WARN] HOM fetch failed for {symbol}: {e}")
        return None

def fetch_etf(symbol):
    t = yf.Ticker(symbol)
    h1 = clean_tz(t.history(period="1y"))
    if h1.empty:
        raise RuntimeError(f"{symbol} 无行情数据")
    closes = h1["Close"].dropna()
    current = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else current
    ma200 = float(closes.tail(200).mean())

    hall = clean_tz(t.history(period="max"))
    highs = hall["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else current
    last_date = h1.index[-1].strftime("%Y-%m-%d")

    return {
        "symbol": symbol,
        "date": last_date,
        "price": round(current, 2),
        "change_pct": round((current - prev) / prev * 100, 2) if prev else 0.0,
        "ma200": round(ma200, 2),
        "ma_dev_pct": round((current - ma200) / ma200 * 100, 2) if ma200 else 0.0,
        "high_all": round(high_all, 2),
        "drawdown_pct": round((current - high_all) / high_all * 100, 2) if high_all else 0.0,
    }

def fetch_index(symbol, fallback):
    try:
        h = clean_tz(yf.Ticker(symbol).history(period="5d"))
        c = h["Close"].dropna()
        if c.empty:
            raise RuntimeError("empty")
        return round(float(c.iloc[-1]), 1), "live"
    except Exception:
        return fallback, "fallback"

def fetch_cnn(fallback=54):
    try:
        url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Referer": "https://edition.cnn.com/",
        }
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        return round(float(r.json()["fear_and_greed"]["score"]), 1), "live"
    except Exception:
        return fallback, "fallback"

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
    rows.sort(key=lambda r: r["date"])
    with open("data/history.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        w.writeheader()
        w.writerows(rows)

def save_signals(signals):
    os.makedirs("data", exist_ok=True)
    with open("data/qqq_signals.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SIGNAL_FIELDS)
        w.writeheader()
        for s in signals:
            w.writerow(s)

def fetch_qqq_swing():
    t = yf.Ticker("QQQ")
    daily = clean_tz(t.history(period="12y", interval="1d"))
    if daily.empty:
        return None

    weekly = daily.resample("W-FRI").agg({
        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
    }).dropna(subset=["Close"])
    weekly["MA20"] = weekly["Close"].rolling(20).mean()
    weekly["MA30"] = weekly["Close"].rolling(30).mean()
    weekly = weekly.dropna(subset=["MA20", "MA30"])

    if len(weekly) < 35:
        return None

    now_utc = pd.Timestamp(datetime.datetime.utcnow())
    signals = []
    waiting_reentry = False

    for i in range(2, len(weekly)):
        dt_ts = weekly.index[i]
        completed = (dt_ts + pd.Timedelta(hours=22)) <= now_utc
        if not completed:
            continue

        dt = dt_ts.strftime("%Y-%m-%d")
        close = float(weekly["Close"].iloc[i])
        ma20 = float(weekly["MA20"].iloc[i])
        ma30 = float(weekly["MA30"].iloc[i])
        prev_ma20 = float(weekly["MA20"].iloc[i-1])
        prev_ma30 = float(weekly["MA30"].iloc[i-1])

        below = lambda j: (
            float(weekly["Close"].iloc[j]) < float(weekly["MA20"].iloc[j])
            and float(weekly["Close"].iloc[j]) < float(weekly["MA30"].iloc[j])
        )
        cum_drop = 0.0
        c0 = float(weekly["Close"].iloc[i-2])
        if c0:
            cum_drop = (close - c0) / c0 * 100

        callback_met = below(i-2) and below(i-1) and below(i) and cum_drop <= -5.0
        if callback_met:
            signals.append({
                "date": dt,
                "type": "回调触发",
                "price": round(close, 2),
                "ma20": round(ma20, 2),
                "ma30": round(ma30, 2),
                "detail": f"连续3周低于20/30周线，3周累跌 {cum_drop:.2f}%"
            })
            waiting_reentry = True

        cross_up = ma20 > ma30 and prev_ma20 <= prev_ma30
        above_both = close > ma20 and close > ma30
        reentry_met = waiting_reentry and (ma20 > ma30) and above_both

        if reentry_met:
            note = "20周线>30周线且周收盘站上双均线"
            if cross_up:
                note += "（本周金叉）"
            signals.append({
                "date": dt,
                "type": "重新入场",
                "price": round(close, 2),
                "ma20": round(ma20, 2),
                "ma30": round(ma30, 2),
                "detail": note
            })
            waiting_reentry = False

    # 当前已完成周
    completed_weekly = weekly[(weekly.index + pd.Timedelta(hours=22)) <= now_utc]
    if len(completed_weekly) < 3:
        return None

    last_idx = len(completed_weekly) - 1
    w = completed_weekly
    cur_close = float(w["Close"].iloc[last_idx])
    cur_ma20 = float(w["MA20"].iloc[last_idx])
    cur_ma30 = float(w["MA30"].iloc[last_idx])
    cur_date = w.index[last_idx].strftime("%Y-%m-%d")

    below_cur = lambda j: (
        float(w["Close"].iloc[j]) < float(w["MA20"].iloc[j])
        and float(w["Close"].iloc[j]) < float(w["MA30"].iloc[j])
    )
    c1 = float(w["Close"].iloc[last_idx - 2])
    cum_drop_3w = ((cur_close - c1) / c1 * 100) if c1 else 0.0

    w1_ok = below_cur(last_idx - 2)
    w2_ok = below_cur(last_idx - 1)
    w3_ok = below_cur(last_idx)
    trigger_met_now = w1_ok and w2_ok and w3_ok and cum_drop_3w <= -5.0
    ma20_gt_ma30 = cur_ma20 > cur_ma30
    close_above_both = cur_close > cur_ma20 and cur_close > cur_ma30
    reentry_met_now = ma20_gt_ma30 and close_above_both

    if waiting_reentry:
        state = "等待重新入场"
    elif signals and signals[-1]["type"] == "重新入场" and not waiting_reentry:
        state = "已重新入场 / 正常观察"
    elif trigger_met_now:
        state = "回调触发"
    else:
        state = "正常观察"

    hall = clean_tz(t.history(period="max"))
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
            "week1_below": bool(w1_ok),
            "week2_below": bool(w2_ok),
            "week3_below": bool(w3_ok),
            "cum_drop_3w_pct": round(cum_drop_3w, 2),
            "trigger_condition_met": bool(trigger_met_now),
            "ma20_gt_ma30": bool(ma20_gt_ma30),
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
        "signals": signals[-30:]
    }

def build_price_history(years=5):
    end = datetime.datetime.utcnow()
    start = end - datetime.timedelta(days=365 * 10 + 400)
    data = {}
    for sym in ["QQQ", "VOO"]:
        t = yf.Ticker(sym)
        h = clean_tz(t.history(start=start, end=end))
        if h.empty:
            continue
        closes = h["Close"].dropna()
        ma200 = closes.rolling(200).mean()
        cummax = closes.cummax()
        dd = (closes / cummax - 1) * 100
        df = pd.DataFrame({
            f"{sym.lower()}_close": closes,
            f"{sym.lower()}_ma200": ma200,
            f"{sym.lower()}_drawdown": dd,
        })
        data[sym] = df

    if not data:
        return None, {}

    merged = None
    for df in data.values():
        merged = df if merged is None else merged.join(df, how="outer")
    merged = merged.sort_index()
    merged.index = merged.index.strftime("%Y-%m-%d")
    cutoff = (datetime.datetime.utcnow() - datetime.timedelta(days=365 * years)).strftime("%Y-%m-%d")
    recent = merged[merged.index >= cutoff].copy().round(2)
    os.makedirs("data", exist_ok=True)
    recent.to_csv("data/price_history.csv", index_label="date")

    stats = {}
    for sym, df in data.items():
        dd = df[f"{sym.lower()}_drawdown"].dropna()
        if dd.empty:
            continue
        last_date = dd.index[-1]
        one_year_cut = last_date - pd.Timedelta(days=365)
        dd_1y = dd[dd.index >= one_year_cut]
        stats[sym] = {
            "current_drawdown": round(float(dd.iloc[-1]), 2),
            "max_drawdown_10y": round(float(dd.min()), 2),
            "avg_drawdown_10y": round(float(dd.mean()), 2),
            "pct_days_below_10": round(float((dd <= -10).mean() * 100), 1),
            "max_drawdown_1y": round(float(dd_1y.min()), 2) if not dd_1y.empty else None,
        }
    return "data/price_history.csv", stats

def main():
    qqq = fetch_etf("QQQ")
    voo = fetch_etf("VOO")
    vix, vix_status = fetch_index("^VIX", 14.8)
    vxn, vxn_status = fetch_index("^VXN", 20.1)
    cnn, cnn_status = fetch_cnn()
    level = classify(vix, vxn, cnn)
    trade_date = qqq["date"]

    rows = load_csv("data/history.csv")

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
            })
        else:
            cfg = VALUATION_FALLBACK[sym]
            etf.update({
                "pe": cfg["pe"],
                "percentile": cfg["percentile"],
                "label": cfg["label"],
                "pe_source": "config_fallback",
                "percentile_source": "config_fallback",
                "history_count": 0,
            })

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
        "voo_price": voo["price"],
        "voo_ma200": voo["ma200"],
        "voo_ma_dev": voo["ma_dev_pct"],
        "voo_drawdown": voo["drawdown_pct"],
        "voo_pe": voo["pe"] if voo["pe_source"] == "history_of_market" else "",
        "vix": vix,
        "vxn": vxn,
        "cnn": cnn,
        "level": level,
        "state": STATE[level],
        "coefficient": COEFF[level],
    }
    rows = [r for r in rows if r.get("date") != trade_date]
    rows.append(row)
    save_history(rows)

    price_path, stats = build_price_history(years=5)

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
        "qqq_swing": swing,
        "stats": stats,
        "history_days": len(rows),
    }
    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    cnn_note = "" if cnn_status == "live" else "（兜底）"
    swing_note = ""
    if swing:
        swing_note = f"\nQQQ波段：{swing['state']} | 距25%回撤还差 {swing['drawdown_monitor']['gap_to_target_pct_points']} 个百分点"

    msg = (
        f"📊 美东温度计更新 {trade_date}\n"
        f"CNN：{cnn}{cnn_note} | VIX/VXN：{vix}/{vxn}\n"
        f"档位：{STATE[level]}（{COEFF[level]}倍）\n"
        f"QQQ：${qqq['price']}（{qqq['change_pct']:+.2f}%）回撤 {qqq['drawdown_pct']}% | PE {qqq['pe']}x 分位{qqq['percentile']}%\n"
        f"VOO：${voo['price']}（{voo['change_pct']:+.2f}%）回撤 {voo['drawdown_pct']}% | PE {voo['pe']}x 分位{voo['percentile']}%"
        f"{swing_note}"
    )
    send_feishu(msg)
    send_wecom(msg)

if __name__ == "__main__":
    main()
