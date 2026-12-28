import json, statistics, datetime, time, re, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import yfinance as yf
import verify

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

GOOD = r"\b(wins?|bags?|secures?|order|surges?|jumps?|rall(y|ies)|record|upgrades?|beats?|acqui\w+|expan\w+|approv\w+|dividend|rises?|gains?)\b"
BAD = r"\b(falls?|drops?|plunges?|slumps?|downgrades?|probe|raids?|penalty|fraud|resign\w*|loss|miss(es)?|sebi|tax demand|pledge\w*|declines?|cuts?|weak|crash\w*)\b"
DEAL = r"\b(order|contract|deal|acqui\w+|capex|partnership|joint venture|mou)\b"

def news(name):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f'"{name}" when:90d', "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    try:
        root = ET.fromstring(urllib.request.urlopen(url, timeout=20).read())
    except Exception as e:
        print("news failed:", name, e)
        return None
    items = []
    for i in root.iter("item"):
        title = i.findtext("title", "")
        low = title.lower()
        g, b = bool(re.search(GOOD, low)), bool(re.search(BAD, low))
        items.append({"title": title, "link": i.findtext("link", ""),
                      "date": parsedate_to_datetime(i.findtext("pubDate")).strftime("%Y-%m-%d"),
                      "tone": "Negative" if b else "Positive" if g else "Neutral",
                      "deal": bool(re.search(DEAL, low))})
    return sorted(items, key=lambda x: x["date"], reverse=True)[:25]

def table(df, n):
    if df is None or df.empty: return []
    out = []
    for d in sorted(df.columns, reverse=True)[:n]:
        rec = {"date": str(d.date())}
        for key, label in (("sales", "Total Revenue"), ("operating", "Operating Income"), ("profit", "Net Income")):
            v = df.loc[label, d] if label in df.index else None
            rec[key] = None if v is None or v != v else round(float(v) / 1e7)
        if any(rec[k] is not None for k in ("sales", "operating", "profit")): out.append(rec)
    return out

def reasons(r):
    good, bad = [], []
    def test(v, ok, poor, yes, no):
        if v is None: return
        if v >= ok: good.append(yes.format(v))
        elif v < poor: bad.append(no.format(v))
    test(r["sales"], 12, 5, "Yearly sales grew {:.0f}%", "Weak yearly sales growth: {:.0f}%")
    test(r["profit"], 12, 5, "Yearly profit grew {:.0f}%", "Weak yearly profit growth: {:.0f}%")
    test(r["qprofit"], 12, 0, "Latest quarter profit up {:.0f}% on last year", "Latest quarter profit down: {:.0f}%")
    test(r["roe"], 15, 10, "Return on equity is healthy at {:.0f}%", "Low return on equity: {:.0f}%")
    if r["debt"] is not None:
        (good if r["debt"] <= 0.5 else bad if r["debt"] > 1 else []).append(f"Debt to equity is {r['debt']:.2f}")
    if r["cash"] is not None:
        (good if r["cash"] >= 0.8 else bad).append(f"Operating cash flow is {r['cash']:.2f} times profit")
    if r["pe"] is not None and r["pe"] > 40: bad.append(f"Expensive: P/E is {r['pe']:.0f}, so disappointment can hurt")
    (good if r["price"] > r["d200"] else bad).append("Price is above its 200-day average" if r["price"] > r["d200"] else "Price is below its 200-day average")
    if r["price"] < r["d50"]: bad.append("Price is below its 50-day average")
    if r["qprofit"] is None: bad.append("Latest quarter comparison is missing: check the filing")
    return good, bad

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
    if m["qprofit"] is None and info.get("earningsQuarterlyGrowth") is not None:
        m["qprofit"] = info["earningsQuarterlyGrowth"] * 100  # Yahoo's own year-on-year figure
    # (value, full marks at, zero marks at, weight)
    rules = [("sales",15,0,15), ("profit",18,0,15), ("qprofit",18,0,20), ("roe",18,8,15), ("debt",0.3,1.5,10), ("cash",1,0.4,10)]
    got = have = possible = 0
    for k, full, zero, w in rules:
        if financial and k in ("debt","cash"): continue
        possible += w
        if m[k] is None:
            if k == "qprofit": have += w  # a missing latest quarter earns no marks
            continue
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
    if m["qprofit"] is None and verdict in ("Buy zone", "Wait for a dip"):
        verdict = "Watch"
    clean = lambda v: None if v is None or v != v else round(float(v), 2)
    r = {"symbol": sym, "name": info.get("shortName", sym), "price": clean(price), "d50": clean(d50),
            "d200": clean(d200), "pe": clean(info.get("trailingPE")), "score": score, "verdict": verdict,
            "period": str(row(q, "Net Income").index[0].date()) if row(q, "Net Income") is not None and len(row(q, "Net Income")) else None,
            **{k: clean(v) for k, v in m.items()}}
    r["good"], r["bad"] = reasons(r)
    hi = px.max()
    r.update(about=info.get("longBusinessSummary"), sector=info.get("sector"), industry=info.get("industry"),
             high=clean(hi), low=clean(px.min()),
             insiders=clean((info.get("heldPercentInsiders") or float("nan")) * 100),
             institutions=clean((info.get("heldPercentInstitutions") or float("nan")) * 100),
             quarters=table(q, 6), years=table(inc, 4), news=news(info.get("longName") or sym))
    return r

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
    for r in out:
        peers = [x for x in out if x["sector"] == r["sector"] and x is not r]
        med = lambda k: (lambda v: round(statistics.median(v), 1) if v else None)([x[k] for x in peers if x[k] is not None])
        r["peers"] = {"names": [x["symbol"] for x in peers], "pe": med("pe"), "roe": med("roe")}
    verify.run(out)
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
    json.dump({"updated": now.strftime("%d %b %Y, %H:%M IST"), "stocks": out}, open("data.json", "w"), allow_nan=False, default=str)
