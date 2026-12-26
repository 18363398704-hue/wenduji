import json, os, csv, datetime
import requests
import yfinance as yf
import pandas as pd

VALUATION = {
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

def safe_float(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None

def fetch_etf(symbol):
    t = yf.Ticker(symbol)
    h1 = t.history(period="1y")
    if h1.empty:
        raise RuntimeError(f"{symbol} 无行情数据")
    closes = h1["Close"].dropna()
    current = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else current
    ma200 = float(closes.tail(200).mean())

    hall = t.history(period="max")
    highs = hall["High"].dropna()
    high_all = float(highs.max()) if not highs.empty else current

    pe_live = None
    try:
        info = t.info
        pe_raw = info.get("trailingPE") or info.get("forwardPE")
        if pe_raw is not None:
            pe_live = round(float(pe_raw), 2)
    except Exception:
        pass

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
        "pe_live": pe_live,
    }

def fetch_index(symbol, fallback):
    try:
        h = yf.Ticker(symbol).history(period="5d")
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
            "Accept": "application/json, text/plain, */*",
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
    if not url: return
    try:
        requests.post(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10)
    except Exception:
        pass

def send_wecom(text):
    url = os.environ.get("WECOM_WEBHOOK")
    if not url: return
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
    path = "data/history.csv"
    rows.sort(key=lambda r: r["date"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        w.writeheader()
        w.writerows(rows)

def build_price_history(years=5):
    end = datetime.datetime.utcnow()
    start = end - datetime.timedelta(days=365 * 10 + 400)
    data = {}
    for sym in ["QQQ", "VOO"]:
        t = yf.Ticker(sym)
        h = t.history(start=start, end=end)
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
    path = "data/price_history.csv"
    recent.to_csv(path, index_label="date")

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
    return path, stats

def main():
    qqq = fetch_etf("QQQ")
    voo = fetch_etf("VOO")
    vix, vix_status = fetch_index("^VIX", 14.8)
    vxn, vxn_status = fetch_index("^VXN", 20.1)
    cnn, cnn_status = fetch_cnn()

    level = classify(vix, vxn, cnn)
    trade_date = qqq["date"]

    rows = load_csv("data/history.csv")
    seed_rows = load_csv("data/valuation_seed.csv")

    for sym, etf in [("QQQ", qqq), ("VOO", voo)]:
        cfg = VALUATION[sym]
        pe_key = f"{sym.lower()}_pe"

        seed_last_pe = None
        for r in reversed(seed_rows):
            v = safe_float(r.get(pe_key))
            if v is not None:
                seed_last_pe = v
                break

        pe_live = etf.get("pe_live")
        if pe_live is not None:
            pe = pe_live
            pe_source = "live"
        elif seed_last_pe is not None:
            pe = seed_last_pe
            pe_source = "seed"
        else:
            pe = cfg["pe"]
            pe_source = "config"

        vals = []
        for r in seed_rows:
            v = safe_float(r.get(pe_key))
            if v is not None:
                vals.append(v)
        for r in rows:
            v = safe_float(r.get(pe_key))
            if v is not None:
                vals.append(v)

        if pe_source in ("live", "seed"):
            vals_with_current = vals + [pe]
        else:
            vals_with_current = vals

        if pe_source in ("live", "seed") and len(vals_with_current) >= 30:
            pct = sum(1 for v in vals_with_current if v < pe) / len(vals_with_current) * 100
            percentile = round(pct, 1)
            percentile_source = "history"
        else:
            percentile = cfg["percentile"]
            percentile_source = "config"

        if percentile_source == "history":
            if percentile < 20: label = "历史低估区间"
            elif percentile < 40: label = "偏低合理区间"
            elif percentile < 60: label = "合理区间"
            elif percentile < 80: label = "偏高区间"
            else: label = "高估区间"
        else:
            label = cfg["label"]

        etf["pe"] = round(pe, 2)
        etf["pe_source"] = pe_source
        etf["percentile"] = percentile
        etf["percentile_source"] = percentile_source
        etf["label"] = label
        etf["history_count"] = len(vals_with_current)

    row = {
        "date": trade_date,
        "qqq_price": qqq["price"],
        "qqq_ma200": qqq["ma200"],
        "qqq_ma_dev": qqq["ma_dev_pct"],
        "qqq_drawdown": qqq["drawdown_pct"],
        "qqq_pe": qqq["pe"] if qqq["pe_source"] == "live" else "",
        "voo_price": voo["price"],
        "voo_ma200": voo["ma200"],
        "voo_ma_dev": voo["ma_dev_pct"],
        "voo_drawdown": voo["drawdown_pct"],
        "voo_pe": voo["pe"] if voo["pe_source"] == "live" else "",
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
        "stats": stats,
        "history_days": len(rows),
    }

    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    cnn_note = "" if cnn_status == "live" else "（兜底）"
    msg = (
        f"📊 美东温度计更新 {trade_date}\n"
        f"CNN：{cnn}{cnn_note} | VIX/VXN：{vix}/{vxn}\n"
        f"档位：{STATE[level]}（{COEFF[level]}倍）\n"
        f"QQQ：${qqq['price']}（{qqq['change_pct']:+.2f}%）回撤 {qqq['drawdown_pct']}% | PE {qqq['pe']}x 分位{qqq['percentile']}%\n"
        f"VOO：${voo['price']}（{voo['change_pct']:+.2f}%）回撤 {voo['drawdown_pct']}% | PE {voo['pe']}x 分位{voo['percentile']}%"
    )
    send_feishu(msg)
    send_wecom(msg)

if __name__ == "__main__":
    main()
