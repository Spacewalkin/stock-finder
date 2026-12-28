"""Cross-checks Yahoo figures against the public Screener.in company page."""
import re, time, urllib.request

def number(text):
    try: return float(re.sub(r"<[^>]+>|,|\s|&nbsp;|\+", "", text))
    except ValueError: return None

def table(html, section):
    part = re.search(rf'<section id="{section}".*?</table>', html, re.S)
    if not part: return {}
    head = re.search(r"<thead.*?</thead>", part[0], re.S)
    if not head: return {}
    dates = [re.search(r'data-date-key="([\d-]+)"', th) for th in re.findall(r"<th\b.*?</th>", head[0], re.S)[1:]]
    out = {}
    for tr in re.findall(r"<tr\b.*?</tr>", part[0], re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S)
        if len(cells) < 2: continue
        name = re.sub(r"<[^>]+>|&nbsp;|\+", "", cells[0]).strip()
        key = "sales" if name in ("Sales", "Revenue") else "profit" if name == "Net Profit" else None
        if key:
            for d, c in zip(dates, cells[1:]):
                if d: out.setdefault(d[1], {})[key] = number(c)
    return out

def page(symbol):
    for kind in ("consolidated/", ""):
        url = f"https://www.screener.in/company/{urllib.request.quote(symbol)}/{kind}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        time.sleep(3)  # be gentle with the site
        if table(html, "quarters"): return html
    return html

def compare(r, html):
    lines, bad, results = [], 0, 0
    def test(label, ours, theirs, limit):
        nonlocal bad
        if ours is None or not theirs: return False
        ok = abs(ours - theirs) / abs(theirs) <= limit
        bad += not ok
        lines.append(f"{'Matches' if ok else 'MISMATCH'}: {label}. App {ours:,.0f}, Screener {theirs:,.0f}")
        return True
    m = re.search(r'Current Price.*?class="number">([\d,.]+)', html, re.S)
    test("price (₹)", r["price"], number(m[1]) if m else None, 0.03)
    for name, rows, section in (("Quarter", r["quarters"], "quarters"), ("Year", r["years"], "profit-loss")):
        other = table(html, section)
        row = next((x for x in rows if x["date"] in other), None)
        if not row: continue
        for k in ("sales", "profit"):
            results += test(f"{name} to {row['date']} {k} (₹ crore)", row[k], other[row["date"]].get(k), 0.10)
    status = "Mismatch" if bad else "Verified" if results >= 3 else "Not fully checked"
    return {"status": status, "lines": lines}

def run(stocks):
    for r in stocks:
        try:
            r["check"] = compare(r, page(r["symbol"]))
        except Exception as e:
            print("check failed:", r["symbol"], e)
            r["check"] = {"status": "Not fully checked", "lines": ["Screener could not be read"]}
        if r["check"]["status"] != "Verified" and r["verdict"] in ("Buy zone", "Wait for a dip"):
            r["verdict"] = "Watch"
