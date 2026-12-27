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

def sf(v):
    try:
        return None if v in (None, "") else float(v)
    except Exception:
        return None

def retry(fn, n=3, d=2, lb=""):
    last = None
    for i in range(n):
        try:
            return fn()
        except Exception as e:
            last = e
            if i < n - 1:
                time.sleep(d * (i + 1))
    raise RuntimeError(f"{lb} failed: {last}")

def clean_tz(df):
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df

def hist_safe(t, **kw):
    def _do():
        h = t.history(**kw)
        if h is None or h.empty:
            raise RuntimeError("empty")
        return clean_tz(h)
    return retry(_do, 3, 2, "yf")

def hom_series(data):
    raw = []
    if isinstance(data, list):
        raw = data
    elif isinstance(data, dict):
        raw = data.get("forward") or data.get("trailing") or data.get("history") or data.get("series") or data.get("values") or data.get("data") or []
    out = []
    if isinstance(raw, dict):
        for d, v in raw.items():
            val = sf(v)
            if d and val is not None:
                out.append((str(d), val))
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                d = it.get("date") or it.get("d") or it.get("x")
                v = sf(it.get("value") or it.get("pe") or it.get("v") or it.get("y"))
                if d and v is not None:
                    out.append((str(d), v))
            elif isinstance(it, (list, tuple)) and len(it) >= 2:
                v = sf(it[1])
                if it[0] and v is not None:
                    out.append((str(it[0]), v))
    out.sort(key=lambda x: x[0])
    return out

def fetch_hom(sym):
    url = HOM_ENDPOINTS.get(sym)
    if not url:
        return None
    try:
        data = retry(lambda: requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"}).json(), 3, 2, f"HOM {sym}")
        cur = data.get("current", {}) if isinstance(data, dict) else {}
        pe = cur.get("forward") or cur.get("trailing") or (data.get("current_pe") if isinstance(data, dict) else None)
        hist = hom_series(data)
        if pe is None and hist:
            pe = hist[-1][1]
        if pe is None or len(hist) < 20:
            return None
        pe = round(float(pe), 2)
        cut = (datetime.datetime.utcnow() - datetime.timedelta(days=3650)).strftime("%Y-%m-%d")
        recent = [(d, v) for d, v in hist if d >= cut] or hist[-500:]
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
            "median_10y": round(float(pd.Series(vals).median()), 2), "max_10y": round(max(vals), 2),
            "series": [{"date": d, "pe": round(v, 2)} for d, v in series],
        }
    except Exception as e:
        print("[WARN] HOM", sym, e)
        return None

def fetch_ttm(t):
    try:
        v = (t.info or {}).get("trailingPE")
        if v is not None:
            return round(float(v), 2), "live"
    except Exception:
        pass
    return None, "unavailable"

def fetch_etf(sym, prev_ttm=None):
    t = yf.Ticker(sym)
    h1 = hist_safe(t, period="1y")
    c = h1["Close"].dropna()
    cur = float(c.iloc[-1])
    prev = float(c.iloc[-2]) if len(c) > 1 else cur
    ma200 = float(c.tail(200).mean())
    hall = hist_safe(t, period="max")
    hi = hall["High"].dropna()
    high_all = float(hi.max()) if not hi.empty else cur
    ttm, src = fetch_ttm(t)
    if ttm is None and prev_ttm is not None:
        ttm, src = prev_ttm, "cache"
    return {
        "symbol": sym, "date": h1.index[-1].strftime("%Y-%m-%d"),
        "price": round(cur, 2), "change_pct": round((cur - prev) / prev * 100, 2) if prev else 0,
        "ma200": round(ma200, 2), "ma_dev_pct": round((cur - ma200) / ma200 * 100, 2) if ma200 else 0,
        "high_all": round(high_all, 2), "drawdown_pct": round((cur - high_all) / high_all * 100, 2) if high_all else 0,
        "pe_ttm": ttm, "pe_ttm_source": src,
    }

def fetch_idx(sym, fb):
    try:
        c = clean_tz(yf.Ticker(sym).history(period="5d"))["Close"].dropna()
        return round(float(c.iloc[-1]), 1), "live"
    except Exception:
        return fb, "fallback"

def fetch_cnn(fb=54, prev_cnn=None):
    urls = [
        "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
        "https://api.allorigins.win/raw?url=https%3A%2F%2Fproduction.dataviz.cnn.io%2Findex%2Fearandgreed%2Fgraphdata",
    ]
    hd = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://edition.cnn.com/markets/fear-and-greed",
    }
    for u in urls:
        try:
            r = requests.get(u, headers=hd, timeout=15)
            r.raise_for_status()
            d = r.json()
            return round(float(d["fear_and_greed"]["score"]), 1), "live"
        except Exception as e:
            print("[WARN] CNN fail:", e)
    if prev_cnn is not None:
        return prev_cnn, "cache"
    return fb, "fallback"

def fetch_vix_term():
    try:
        vix = round(float(clean_tz(yf.Ticker("^VIX").history(period="5d"))["Close"].dropna().iloc[-1]), 2)
        v3 = None
        for s in ["^VIX3M", "VIX3M", "^VXV"]:
            try:
                v3 = round(float(clean_tz(yf.Ticker(s).history(period="5d"))["Close"].dropna().iloc[-1]), 2)
                break
            except Exception:
                pass
        if v3 is None:
            return {"vix": vix, "vix3m": None, "spread": None, "state": "数据缺失", "code": "unavailable", "interpretation": "VIX3M暂不可用"}
        sp = round(v3 - vix, 2)
        if sp > 0:
            return {"vix": vix, "vix3m": v3, "spread": sp, "state": "Contango（常态）", "code": "contango", "interpretation": "VIX3M > VIX：短期恐慌低于中期，对冲成本适中偏低。"}
        if sp < 0:
            return {"vix": vix, "vix3m": v3, "spread": sp, "state": "Backwardation（恐慌）", "code": "backwardation", "interpretation": "VIX3M < VIX：短期恐慌升温，对冲成本偏高。"}
        return {"vix": vix, "vix3m": v3, "spread": sp, "state": "平水", "code": "flat", "interpretation": "期限结构持平。"}
    except Exception:
        return {"vix": None, "vix3m": None, "spread": None, "state": "数据缺失", "code": "unavailable", "interpretation": "暂不可用"}

def fetch_macro():
    out = {"tnx": {"current": None, "change_30d_bp": None, "date": None, "source": "unavailable"}, "fomc": {"next_date": None, "days_until": None}}
    try:
        c = clean_tz(yf.Ticker("^TNX").history(period="6mo"))["Close"].dropna()
        cur = float(c.iloc[-1])
        last = c.index[-1]
        ps = c[c.index <= last - pd.Timedelta(days=30)]
        prev = float(ps.iloc[-1]) if not ps.empty else float(c.iloc[0])
        out["tnx"] = {"current": round(cur, 2), "change_30d_bp": round((cur - prev) * 100, 1), "date": last.strftime("%Y-%m-%d"), "source": "live"}
    except Exception:
        pass
    today = datetime.datetime.utcnow().date()
    fut = [d for d in FOMC_DATES if d >= today.strftime("%Y-%m-%d")]
    if fut:
        nxt = fut[0]
        out["fomc"] = {"next_date": nxt, "days_until": (datetime.date.fromisoformat(nxt) - today).days}
    return out

def classify(vix, vxn, cnn):
    def lv_v(v): return 0 if v < 12 else 1 if v < 20 else 2 if v < 25 else 3 if v < 30 else 4 if v < 40 else 5
    def lv_x(v): return 0 if v < 18 else 1 if v < 25 else 2 if v < 30 else 3 if v < 40 else 4 if v < 50 else 5
    def lv_c(v): return 0 if v >= 75 else 1 if v >= 45 else 2 if v >= 25 else 3 if v >= 15 else 4 if v >= 5 else 5
    return max(lv_v(vix), lv_x(vxn), lv_c(cnn))

def send_wecom(t):
    u = os.environ.get("WECOM_WEBHOOK")
    if u:
        try:
            requests.post(u, json={"msgtype": "markdown", "markdown": {"content": t}}, timeout=10)
        except Exception:
            pass

def send_feishu(t):
    u = os.environ.get("FEISHU_WEBHOOK")
    if u:
        try:
            requests.post(u, json={"msg_type": "text", "content": {"text": t}}, timeout=10)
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

def save_weekly(df, years=5):
    os.makedirs("data", exist_ok=True)
    cut = pd.Timestamp(datetime.datetime.utcnow() - datetime.timedelta(days=365 * years))
    d = df[df.index >= cut].copy()
    pd.DataFrame({
        "date": d.index.strftime("%Y-%m-%d"),
        "close": d["Close"].round(2).values,
        "ma20": d["MA20"].round(2).values,
        "ma30": d["MA30"].round(2).values,
    }).to_csv("data/qqq_weekly.csv", index=False)

def fetch_swing():
    t = yf.Ticker("QQQ")
    daily = hist_safe(t, period="12y", interval="1d")
    w = daily.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    w["MA20"] = w["Close"].rolling(20).mean()
    w["MA30"] = w["Close"].rolling(30).mean()
    w = w.dropna(subset=["MA20", "MA30"])
    if len(w) < 35:
        return None
    save_weekly(w, 5)
    now = pd.Timestamp(datetime.datetime.utcnow())
    sig = []
    waiting = False
    for i in range(2, len(w)):
        if (w.index[i] + pd.Timedelta(hours=22)) > now:
            continue
        dt = w.index[i].strftime("%Y-%m-%d")
        c = float(w["Close"].iloc[i])
        m20 = float(w["MA20"].iloc[i])
        m30 = float(w["MA30"].iloc[i])
        b20 = lambda j: float(w["Close"].iloc[j]) < float(w["MA20"].iloc[j])
        c0 = float(w["Close"].iloc[i - 2])
        chg = (c - c0) / c0 * 100 if c0 else 0
        if b20(i - 2) and b20(i - 1) and b20(i) and chg <= -5:
            sig.append({"date": dt, "type": "回调触发", "price": round(c, 2), "ma20": round(m20, 2), "ma30": round(m30, 2), "detail": f"连续3周低于20周线，3周涨跌 {chg:.2f}%"})
            waiting = True
        if waiting and c > m20 and c > m30:
            sig.append({"date": dt, "type": "重新入场", "price": round(c, 2), "ma20": round(m20, 2), "ma30": round(m30, 2), "detail": "周收盘站上20/30周线"})
            waiting = False
    cw = w[(w.index + pd.Timedelta(hours=22)) <= now]
    if len(cw) < 3:
        return None
    li = len(cw) - 1
    c = float(cw["Close"].iloc[li])
    m20 = float(cw["MA20"].iloc[li])
    m30 = float(cw["MA30"].iloc[li])
    b20c = lambda j: float(cw["Close"].iloc[j]) < float(cw["MA20"].iloc[j])
    c1 = float(cw["Close"].iloc[li - 2])
    chg = (c - c1) / c1 * 100 if c1 else 0
    w1, w2, w3 = b20c(li - 2), b20c(li - 1), b20c(li)
    trig = w1 and w2 and w3 and chg <= -5
    above = c > m20 and c > m30
    state = "等待重新入场" if waiting else ("已重新入场 / 正常观察" if sig and sig[-1]["type"] == "重新入场" else ("回调触发" if trig else "正常观察"))
    hi = hist_safe(t, period="max")["High"].dropna()
    high_all = float(hi.max()) if not hi.empty else c
    cur_p = float(daily["Close"].dropna().iloc[-1])
    dd = (cur_p - high_all) / high_all * 100 if high_all else 0
    target = high_all * 0.75
    gap = 25 - abs(dd)
    need = (target - cur_p) / cur_p * 100 if cur_p else 0
    return {
        "state": state,
        "current_week_date": cw.index[li].strftime("%Y-%m-%d"),
        "current_close": round(c, 2),
        "ma20": round(m20, 2),
        "ma30": round(m30, 2),
        "checklist": {
            "week1_below_ma20": bool(w1), "week2_below_ma20": bool(w2), "week3_below_ma20": bool(w3),
            "chg_3w_pct": round(chg, 2), "trigger_condition_met": bool(trig),
            "close_above_ma20_ma30": bool(above), "reentry_condition_met": bool(above),
        },
        "drawdown_monitor": {
            "high_all": round(high_all, 2), "current_price": round(cur_p, 2),
            "current_drawdown_pct": round(dd, 2), "target_drawdown_pct": -25.0,
            "target_price": round(target, 2), "gap_to_target_pct_points": round(gap, 2),
            "further_drop_needed_pct": round(need, 2), "reached_target": bool(dd <= -25.0),
        },
        "signals": sig[-100:],
    }

def main():
    prev = {}
    if os.path.exists("data/data.json"):
        try:
            with open("data/data.json", encoding="utf-8") as f:
                prev = json.load(f)
        except Exception:
            pass
    qqq = fetch_etf("QQQ", (prev.get("qqq") or {}).get("pe_ttm"))
    voo = fetch_etf("VOO", (prev.get("voo") or {}).get("pe_ttm"))
    vix, vix_st = fetch_idx("^VIX", 14.8)
    vxn, vxn_st = fetch_idx("^VXN", 20.1)
    cnn, cnn_st = fetch_cnn(54, prev.get("cnn"))
    lv = classify(vix, vxn, cnn)
    td = qqq["date"]
    vterm = fetch_vix_term()
    macro = fetch_macro()
    rows = load_csv("data/history.csv")
    pe_hist = {"QQQ": {}, "VOO": {}}
    issues = []
    if vix_st != "live":
        issues.append("VIX为兜底值")
    if vxn_st != "live":
        issues.append("VXN为兜底值")
    for sym, etf in [("QQQ", qqq), ("VOO", voo)]:
        hom = fetch_hom(sym)
        if hom:
            etf.update({
                "pe": hom["pe"], "percentile": hom["percentile"], "label": hom["label"],
                "pe_source": hom["source"], "percentile_source": "history_of_market",
                "history_count": hom["history_count"], "min_10y": hom["min_10y"],
                "median_10y": hom["median_10y"], "max_10y": hom["max_10y"],
            })
            pe_hist[sym] = {"series": hom["series"], "min": hom["min_10y"], "median": hom["median_10y"], "max": hom["max_10y"], "current": hom["pe"], "percentile": hom["percentile"]}
        else:
            cfg = VALUATION_FALLBACK[sym]
            etf.update({
                "pe": cfg["pe"], "percentile": cfg["percentile"], "label": cfg["label"],
                "pe_source": "config_fallback", "percentile_source": "config_fallback",
                "history_count": 0, "min_10y": None, "median_10y": None, "max_10y": None,
            })
            issues.append(f"{sym}远期PE为兜底值")
    os.makedirs("data", exist_ok=True)
    with open("data/pe_history.json", "w", encoding="utf-8") as f:
        json.dump(pe_hist, f, ensure_ascii=False, indent=2)
    swing = fetch_swing()
    if swing:
        save_signals(swing["signals"])
    row = {
        "date": td,
        "qqq_price": qqq["price"], "qqq_ma200": qqq["ma200"], "qqq_ma_dev": qqq["ma_dev_pct"], "qqq_drawdown": qqq["drawdown_pct"],
        "qqq_pe": qqq["pe"] if qqq["pe_source"] == "history_of_market" else "",
        "qqq_pe_ttm": qqq.get("pe_ttm") if qqq.get("pe_ttm") is not None else "",
        "voo_price": voo["price"], "voo_ma200": voo["ma200"], "voo_ma_dev": voo["ma_dev_pct"], "voo_drawdown": voo["drawdown_pct"],
        "voo_pe": voo["pe"] if voo["pe_source"] == "history_of_market" else "",
        "voo_pe_ttm": voo.get("pe_ttm") if voo.get("pe_ttm") is not None else "",
        "vix": vix, "vxn": vxn, "cnn": cnn,
        "level": lv, "state": STATE[lv], "coefficient": COEFF[lv],
    }
    rows = [r for r in rows if r.get("date") != td]
    rows.append(row)
    save_history(rows)
    data = prev
    data.update({
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "trade_date": td,
        "cnn": cnn, "cnn_status": cnn_st,
        "vix": vix, "vix_status": vix_st,
        "vxn": vxn, "vxn_status": vxn_st,
        "level": lv, "state": STATE[lv], "coefficient": COEFF[lv],
        "qqq": qqq, "voo": voo,
        "pe_basis": "指数远期PE（Forward P/E, NTM），非ETF自身TTM PE",
        "percentile_basis": "与PE同口径的10年历史分位",
        "ttm_basis": "VOO TTM：近10年月度回填 + 每日更新；QQQ TTM：每日积累",
        "price_history_note": "1999至今；VOO 2010上市前用SPY按衔接比例换算拼接",
        "data_quality": {"ok": len(issues) == 0, "issues": issues},
        "qqq_swing": swing,
        "vix_term": vterm,
        "macro": macro,
        "history_days": len(rows),
    })
    with open("data/data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    cnn_note = "" if cnn_st == "live" else "（缓存/兜底）"
    sw_note = f"\nQQQ波段：{swing['state']} | 距25%回撤还差 {swing['drawdown_monitor']['gap_to_target_pct_points']} 个百分点" if swing else ""
    vt_txt = f"{voo['pe_ttm']}x" if voo.get("pe_ttm") is not None else "--"
    qt_txt = f"{qqq['pe_ttm']}x" if qqq.get("pe_ttm") is not None else "--"
    pre = ""
    if issues:
        pre = "⚠️ 数据异常提醒\n" + "\n".join(f"- {x}" for x in issues) + "\n\n"
        send_wecom(pre + "请检查 Actions 日志。")
        send_feishu(pre + "请检查 Actions 日志。")
    msg = (
        f"{pre}📊 美东温度计更新 {td}\n"
        f"CNN：{cnn}{cnn_note} | VIX/VXN：{vix}/{vxn}\n"
        f"VIX期限：{vterm.get('state')}（价差 {vterm.get('spread')}）\n"
        f"档位：{STATE[lv]}（{COEFF[lv]}倍）\n"
        f"QQQ：${qqq['price']}（{qqq['change_pct']:+.2f}%）回撤 {qqq['drawdown_pct']}% | 远期PE {qqq['pe']}x 分位{qqq['percentile']}% | TTM {qt_txt}\n"
        f"VOO：${voo['price']}（{voo['change_pct']:+.2f}%）回撤 {voo['drawdown_pct']}% | 远期PE {voo['pe']}x 分位{voo['percentile']}% | TTM {vt_txt}"
        f"{sw_note}"
    )
    send_feishu(msg)
    send_wecom(msg)

if __name__ == "__main__":
    main()
