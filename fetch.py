import json, datetime, time
import yfinance as yf

# Stocks to check. Add or remove NSE symbols here. This is a starting list, not a recommendation.
STOCKS = """RELIANCE TCS INFY HDFCBANK ICICIBANK SBIN BHARTIARTL LT ITC HINDUNILVR
SUNPHARMA MARUTI M&M TITAN ASIANPAINT BAJFINANCE HCLTECH NTPC POWERGRID ULTRACEMCO
TRENT BEL HAL SIEMENS ABB CUMMINSIND POLYCAB DIXON PERSISTENT COFORGE
DIVISLAB CIPLA APOLLOHOSP PIDILITIND HAVELLS KEI SOLARINDS APARINDS CDSL BSE""".split()

def row(df, *names):
    """Values newest first, as a date-indexed series."""
    for n in names:
        if df is not None and n in df.index:
            return df.loc[n].dropna().sort_index(ascending=False)
    return None

def growth(s, days=365):
    if s is None or len(s) < 2: return None
    for d, v in s.iloc[1:].items():
        if abs((s.index[0] - d).days - days) < 45 and v > 0:
            return (s.iloc[0] / v - 1) * 100
    return None

def check(sym):
    t = yf.Ticker(sym + ".NS")
    px = t.history(period="1y")["Close"].dropna()
    if len(px) < 200: return None
    info, inc, q, bs, cf = t.info, t.income_stmt, t.quarterly_income_stmt, t.balance_sheet, t.cashflow
    price, d50, d200 = px.iloc[-1], px.tail(50).mean(), px.tail(200).mean()
    financial = info.get("sector") == "Financial Services"
    profit = row(inc, "Net Income")
    equity = row(bs, "Stockholders Equity")
    debt = row(bs, "Total Debt")
    cash = row(cf, "Operating Cash Flow")
    m = {
        "sales": growth(row(inc, "Total Revenue")),
        "profit": growth(profit),
        "qprofit": growth(row(q, "Net Income")),
        "roe": profit.iloc[0] / equity.iloc[0] * 100 if profit is not None and equity is not None and len(profit) and len(equity) and equity.iloc[0] > 0 else None,
        "debt": None if financial or debt is None or equity is None or not len(debt) or not len(equity) or equity.iloc[0] <= 0 else debt.iloc[0] / equity.iloc[0],
        "cash": None if financial or cash is None or profit is None or not len(cash) or not len(profit) or profit.iloc[0] <= 0 else cash.iloc[0] / profit.iloc[0],
    }
    # (value, full marks at, zero marks at, weight)
    rules = [("sales",15,0,15), ("profit",18,0,15), ("qprofit",18,0,20), ("roe",18,8,15), ("debt",0.3,1.5,10), ("cash",1,0.4,10)]
    got = have = possible = 0
    for k, full, zero, w in rules:
        if financial and k in ("debt","cash"): continue
        possible += w
        if m[k] is None: continue
        have += w
        got += w * min(1, max(0, (m[k] - zero) / (full - zero)))
    possible += 15; have += 15
    got += 15 if price > d200 else 0
    score = round(got / have * 100)
    if have / possible < 0.7: verdict = "Not enough data"
    elif score < 50 or price < d200: verdict = "Avoid for now"
    elif score < 70: verdict = "Watch"
    elif price > d50 * 1.08: verdict = "Wait for a dip"
    else: verdict = "Buy zone"
    clean = lambda v: None if v is None or v != v else round(float(v), 2)
    return {"symbol": sym, "name": info.get("shortName", sym), "price": clean(price), "d50": clean(d50),
            "d200": clean(d200), "pe": clean(info.get("trailingPE")), "score": score, "verdict": verdict,
            "period": str(row(q, "Net Income").index[0].date()) if row(q, "Net Income") is not None and len(row(q, "Net Income")) else None,
            **{k: clean(v) for k, v in m.items()}}

if __name__ == "__main__":
    out = []
    for s in STOCKS:
        try:
            r = check(s)
            if r: out.append(r)
        except Exception as e:
            print(s, "failed:", e)
        time.sleep(1)
    if len(out) < len(STOCKS) / 2:
        raise SystemExit("Too many failures; keeping the old data")
    out.sort(key=lambda r: -r["score"])
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
    json.dump({"updated": now.strftime("%d %b %Y, %H:%M IST"), "stocks": out}, open("data.json", "w"), allow_nan=False, default=str)
