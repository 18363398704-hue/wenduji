import json, os, datetime, requests
import yfinance as yf

VALUATION = {
    "QQQ": {"pe": 19.45, "percentile": 20, "label": "历史低估区间"},
    "VOO": {"pe": 18.08, "percentile": 44, "label": "偏低合理区间"},
}

STATE = ["极度贪婪", "正常市场", "轻度恐慌", "明显恐慌", "高度恐慌", "极端恐慌"]
COEFF = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]

def fetch_etf(symbol):
    t = yf.Ticker(symbol)
    h1 = t.history(period="1y")
    hall = t.history(period="max")
    closes = h1["Close"].dropna()
    current = float(closes.iloc[-1])
    prev = float(closes.iloc[-2]) if len(closes) > 1 else current
    ma200 = float(closes.tail(200).mean())
    high_all = float(hall["High"].dropna().max())
    return {
        "symbol": symbol,
        "price": round(current, 2),
        "change_pct": round((current - prev) / prev * 100, 2),
        "ma200": round(ma200, 2),
        "ma_dev_pct": round((current - ma200) / ma200 * 100, 2),
        "high_all": round(high_all, 2),
        "drawdown_pct": round((current - high_all) / high_all * 100, 2),
        **VALUATION.get(symbol, {})
    }

def fetch_index(symbol, fallback):
    try:
        h = yf.Ticker(symbol).history(period="5d")
        c = h["Close"].dropna()
        return round(float(c.iloc[-1]), 1)
    except Exception:
        return fallback

def fetch_cnn(fallback=54):
    try:
        url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return round(float(r.json()["fear_and_greed"]["score"]), 1)
    except Exception:
        return fallback

def classify(vix, vxn, cnn):
    def lv_vix(v): return 0 if v < 12 else 1 if v < 20 else 2 if v < 25 else 3 if v < 30 else 4 if v < 40 else 5
    def lv_vxn(v): return 0 if v < 18 else 1 if v < 25 else 2 if v < 30 else 3 if v < 40 else 4 if v < 50 else 5
    def lv_cnn(v): return 0 if v >= 75 else 1 if v >= 45 else 2 if v >= 25 else 3 if v >= 15 else 4 if v >= 5 else 5
    return max(lv_vix(vix), lv_vxn(vxn), lv_cnn(cnn))

def send_feishu(text):
    url = os.environ.get("FEISHU_WEBHOOK")
    if not url: return
    requests.post(url, json={"msg_type": "text", "content": {"text": text}}, timeout=10)

def send_wecom(text):
    url = os.environ.get("WECOM_WEBHOOK")
    if not url: return
    requests.post(url, json={"msgtype": "markdown", "markdown": {"content": text}}, timeout=10)

def main():
    qqq = fetch_etf("QQQ")
    voo = fetch_etf("VOO")
    vix = fetch_index("^VIX", 14.8)
    vxn = fetch_index("^VXN", 20.1)
    cnn = fetch_cnn()

    level = classify(vix, vxn, cnn)
    data = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "cnn": cnn,
        "vix": vix,
        "vxn": vxn,
        "level": level,
        "state": STATE[level],
        "coefficient": COEFF[level],
        "qqq": qqq,
        "voo": voo,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    msg = (
        f"📊 美东温度计更新\n"
        f"CNN恐慌贪婪：{cnn}\n"
        f"VIX / VXN：{vix} / {vxn}\n"
        f"当前档位：{STATE[level]}（观察系数 {COEFF[level]}倍）\n"
        f"QQQ：${qqq['price']}（{qqq['change_pct']:+.2f}%）| 年线偏离 {qqq['ma_dev_pct']:.2f}% | 回撤 {qqq['drawdown_pct']:.2f}%\n"
        f"VOO：${voo['price']}（{voo['change_pct']:+.2f}%）| 年线偏离 {voo['ma_dev_pct']:.2f}% | 回撤 {voo['drawdown_pct']:.2f}%"
    )

    if True:
        send_feishu(msg)
        send_wecom(msg)

if __name__ == "__main__":
    main()
