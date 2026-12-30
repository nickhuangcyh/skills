"""SEC EDGAR + Yahoo access and filing parsers, shared by the live tool and the backtest. Stdlib + curl only."""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IDENTITY_FILE = Path.home() / ".config/us-buyback-trader/sec_user_agent"
FTS = "https://efts.sec.gov/LATEST/search-index?"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"

AUTH = " OR ".join(f'"{v} {n} {k} repurchase program"' for v in ("authorized", "approved")
                   for n in ("a new", "a") for k in ("share", "stock"))
QUERIES = {
    "auth": [(AUTH, "8-K"), ('"authorized the repurchase of up to" OR "new share repurchase program" OR "new stock repurchase program"', "8-K"),
             # Wider wording: without these about three in ten announcements were missed.
             ('"share repurchase plan" OR "stock repurchase plan" OR "share buyback program" OR "stock buyback program"', "8-K"),
             ('"share repurchase authorization" OR "stock repurchase authorization"', "8-K"),
             ('"approved an increase" "repurchase program"', "8-K")],
    "asr": [('"entered into an accelerated share repurchase" OR "entered into accelerated share repurchase"', "8-K")],
    "tender": [('"offer to purchase" "odd lots"', "SC TO-I"), ('"modified Dutch auction"', "SC TO-I")],
}
MONTHS = "January February March April May June July August September October November December".split()
DATE = re.compile(rf"({'|'.join(MONTHS)})\s+(\d{{1,2}}),\s+(20\d\d)", re.I)


def die(msg):
    sys.exit(f"error: {msg}")


def identity():
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua and IDENTITY_FILE.exists():
        ua = IDENTITY_FILE.read_text(encoding="utf-8").strip()
    if "@" not in ua:
        die("SEC asks automated clients to say who they are, and no identity is set. Use your own name and email:\n"
            f"  mkdir -p {IDENTITY_FILE.parent} && echo \"Jane Doe jane@example.com\" > {IDENTITY_FILE}\n"
            "or set SEC_USER_AGENT. It is sent to sec.gov only.")
    return ua


_lock, _next = threading.Lock(), [0.0]


def _curl(url, ua, tries=4):
    out, code = b"", 0
    for i in range(tries):
        r = subprocess.run(["curl", "-sL", "--compressed", "-m", "60", "-A", ua, "-w", "\n%{http_code}", url], capture_output=True).stdout
        out, _, c = r.rpartition(b"\n")
        code = int(c or 0)
        if code in (200, 404):
            break
        time.sleep(1.5 * (i + 1))
    return code, out.decode("utf-8", "replace")


def sec(url):
    """GET from sec.gov, at most 7 requests a second (the published limit is 10)."""
    with _lock:
        wait = _next[0] - time.time()
        _next[0] = max(time.time(), _next[0]) + 1 / 7
    if wait > 0:
        time.sleep(wait)
    return _curl(url, identity())


def search(q, forms, d1, d2, cik=None):
    hits, start = [], 0
    while True:
        code, body = sec(FTS + urllib.parse.urlencode({"q": q, "forms": forms, "dateRange": "custom", "startdt": d1, "enddt": d2, "from": start, **({"ciks": f"{cik:010d}"} if cik else {})}))
        try:
            h = json.loads(body)["hits"]
        except (ValueError, KeyError):
            raise RuntimeError(f"EDGAR search failed (HTTP {code}) for {d1}..{d2}")
        hits += h["hits"]
        start += 100
        if start >= h["total"]["value"] or not h["hits"]:
            return hits


def filings(kind, d1, d2, cik=None):
    """Candidate documents: original filings only, one dict per document."""
    out = {}
    for q, forms in QUERIES[kind]:
        for h in search(q, forms, d1, d2, cik):
            s = h["_source"]
            ft = s["file_type"].upper()
            if s["form"] not in ("8-K", "SC TO-I"):
                continue
            if kind == "tender" and not (re.search(r"\(?A\)?\(?1\)?\(?(A|I)\)?$", ft.replace(" ", "")) and ft.startswith("EX")):
                continue
            if kind != "tender" and not (ft == "8-K" or ft.startswith("EX-99")):
                continue
            if kind == "tender" and (s.get("sics") or [""])[0] in ("", "6726"):
                continue  # closed-end funds and BDCs buying back at NAV
            name = s["display_names"][0]
            t = re.search(r"\(([A-Z0-9.,\- ]+)\)\s+\(CIK", name)
            adsh, f = h["_id"].split(":", 1)
            filer = int(s["ciks"][0])
            out[h["_id"]] = {
                "kind": kind, "cik": filer, "name": name.split("  (")[0], "ticker": t[1].split(",")[0].strip() if t else None,
                "filed": s["file_date"], "type": ft, "sic": (s.get("sics") or [""])[0], "items": s.get("items") or [],
                "url": f"https://www.sec.gov/Archives/edgar/data/{filer}/{adsh.replace('-', '')}/{f}"}
    return list(out.values())


def text_of(url, limit=150_000):
    code, body = sec(url)
    if code != 200:
        raise RuntimeError(f"HTTP {code} for {url}")
    body = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1>", " ", body)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body)).replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", body).strip()[:limit]


# ---------- parsers ----------
MONEY = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)\s*(million|billion|MM|M\b|B\b)?", re.I)
SHARES = re.compile(r"(?<![\d$,.])(?<!\$ )([\d,]+(?:\.\d+)?)\s*(million\s+)?(?:additional\s+)?(?:shares|of its (?:outstanding )?(?:common )?shares)", re.I)
BUY = r"(?:share|stock|unit|common stock|equity|securities)\s+(?:repurchase|buy\s?-?back)"
ACT = r"(?:authoriz|approv|announc|adopt|increas|expan|new\b)"
HEAD = re.compile(rf"{ACT}[^.]{{0,160}}{BUY}|{BUY}[^.]{{0,100}}{ACT}|{ACT}[^.]{{0,80}}repurchase (?:of )?up to", re.I)


def money(s):
    best = None
    for m in MONEY.finditer(s):
        v = float(m[1].replace(",", "") or 0)
        u = (m[2] or "").lower()
        v *= 1e9 if u in ("billion", "b") else 1e6 if u else 1
        if v >= 1e6:
            best = max(best or 0, v)
    return best


def share_count(s):
    best = None
    for m in SHARES.finditer(s):
        v = float(m[1].replace(",", "") or 0) * (1e6 if m[2] else 1)
        if v >= 1e5:
            best = max(best or 0, v)
    return best


def dates(s):
    out = []
    for m in DATE.finditer(s):
        try:
            out.append(date(int(m[3]), MONTHS.index(m[1].title()) + 1, int(m[2])))
        except ValueError:
            pass
    return out


WHEN = re.compile(rf"\b({'|'.join(MONTHS)})\s+(?:(\d{{1,2}}),\s+|of\s+)?(20\d\d)")


def stale(t, m, filed, days):
    """The date written closest before (or inside) the matched phrase is older than `days`, or it says previously announced."""
    lead = t[max(0, m.start() - 220):m.end()]
    when = [w for w in WHEN.finditer(lead)]
    if when:
        w = when[-1]
        try:
            d = date(int(w[3]), MONTHS.index(w[1]) + 1, int(w[2] or 28))
        except ValueError:
            return False
        if d < filed - timedelta(days=days):
            return True
    near = t[max(0, m.start() - 80):m.end() + 120]
    return bool(re.search(r"previously[- ](?:announced|authorized|approved)|remaining (?:under|authoriz)|\b(?:executed|completed|repurchased) (?:approximately )?\$", near, re.I)
                and not re.search(r"\bnew\b|increas|additional", near, re.I))


AMT = r"\$\s?[\d,]+(?:\.\d+)?\s*(?:million|billion|MM|M\b|B\b)?"


OLD = re.compile(r"since (?:the )?inception|\b(?:existing|prior|previous|remaining|expired|terminat\w+|completed|replac\w+)\b", re.I)
COUNT = re.compile(r"(?<![\d$,.])(?<!\$ )(\d[\d,]*(?:\.\d+)?)\s*(million\s+)?(?:additional\s+)?(?:shares|of (?:its|the)\b[^.$]{0,60}?shares|(?:class \w )?common (?:shares|stock))", re.I)
PCT = re.compile(r"(\d{1,2}(?:\.\d+)?)\s?(?:%|percent)[^.$]{0,60}?(?:outstanding|common|shares)", re.I)


def program_size(t, m):
    """(dollars, shares, fraction) of the program. The first size stated after the announcement wording wins;
    sentences about an older program are skipped, because they often carry larger numbers."""
    text = t[max(0, m.start() - 100):m.end() + 1500]
    for part in re.split(r"(?<=[a-z\)])\.\s+(?=[A-Z])", text):
        if OLD.search(part) and not re.search(r"\bnew\b|increas|additional|authoriz\w+ and approv|up to", part, re.I):
            continue
        cue = re.search(rf"{BUY}|(?:repurchase|purchase|buy\s?-?back|acquire)", part, re.I)
        if not cue:
            continue
        zone = part[max(0, cue.start() - 90):]
        zone = re.sub(r"\$\s?0?\.\d+", " ", zone)   # par value
        found = []
        for k in re.finditer(AMT, zone, re.I):
            if (v := money(k[0])) and not re.match(r"\s*(?:per share|in (?:revenue|cash|sales))", zone[k.end():]):
                found.append((k.start(), "usd", v))
                break
        for k in COUNT.finditer(zone):
            v = float(k[1].replace(",", "")) * (1e6 if k[2] else 1)
            if v >= 2e4:
                found.append((k.start(), "shares", v))
                break
        for k in PCT.finditer(zone):
            if 0 < float(k[1]) <= 50:
                found.append((k.start(), "pct", float(k[1]) / 100))
                break
        if found:
            first = min(found)[0]
            got = {n: v for p, n, v in found if p - first < 260}
            return got.get("usd"), got.get("shares"), got.get("pct")
    return None, None, None


def parse_auth(t, filed, ftype):
    """A new authorization is one the document leads with, not one an earnings release mentions in passing."""
    body = t
    if ftype == "8-K":
        i = re.search(r"Item\s+(?:7\.01|8\.01)", t)
        if not i:
            return None
        body = t[i.start():]
    for m in HEAD.finditer(body[:3000 if ftype == "8-K" else 2500]):
        near = body[max(0, m.start() - 150):m.end() + 350]
        if stale(body, m, filed, 30) or re.search(r"\b(?:notes|debentures|preferred stock|bond) repurchase", near, re.I):
            continue
        usd, n, pct = program_size(body, m)
        return {"amount": usd, "shares": n, "pct": pct, "quote": near[:400]}
    return None


def parse_asr(t, filed, ftype):
    for m in re.finditer(r"enter(?:ed|ing) into (?:an? |separate |two )?(?:\S+ ){0,6}?accelerated (?:share|stock) repurchase", t, re.I):
        near = t[max(0, m.start() - 250):m.end() + 500]
        if stale(t, m, filed, 10):
            continue
        if ftype != "8-K" and m.start() > 6000:
            continue  # buried in an earnings release: usually an update on an old ASR
        return {"amount": money(near), "shares": None, "quote": near[:400]}
    return None


def parse_tender(t, filed, ftype=None):
    head = t[:6000]
    if not re.search(r"(?:common stock|ordinary shares|common shares|class a|depositary shares)", head, re.I) or not re.search(r"for cash|in cash", head, re.I):
        return None
    if re.search(r"(?:options? to purchase|warrants?|notes due|net asset value|preferred stock) ", head[:900], re.I):
        return None
    P = r"\$\s?(\d[\d,]*\.?\d*)"
    lo = hi = None
    if m := re.search(rf"not (?:greater|more|higher) than {P}.{{0,60}}?(?:nor|or|and not) less than {P}", head, re.I):
        hi, lo = m[1], m[2]
    elif m := re.search(rf"not less than {P}.{{0,60}}?(?:nor|or|and not) (?:greater|more|higher) than {P}", head, re.I):
        lo, hi = m[1], m[2]
    elif m := re.search(rf"(?:purchase price|price) (?:of|equal to) {P} per", head, re.I):
        lo = hi = m[1]
    if not lo:
        return None
    lo, hi = (float(x.replace(",", "").rstrip(".")) for x in (lo, hi))
    end = [d for d in dates(head) if filed + timedelta(days=15) <= d <= filed + timedelta(days=90)]
    return {"low": lo, "high": hi, "expiry": str(end[0]) if end else None, "amount": money(re.sub(r"par value[^,;]*", "", head[:2500])),
            "shares": share_count(head[:2500]), "odd_lot": bool(re.search(r"odd lot", t, re.I)),
            "withhold30": bool(re.search(r"withh.{0,300}?\b30%|\b30%.{0,300}?withh", t, re.I)), "quote": head[:400]}


PARSE = {"auth": parse_auth, "asr": parse_asr, "tender": parse_tender}


def events(kind, d1, d2, cache=None, cik=None):
    """Parsed, de-duplicated events. Returns (events, failures)."""
    docs, bad = filings(kind, d1, d2, cik), []

    def one(d):
        p = cache and Path(cache) / (re.sub(r"\W", "_", d["url"][-90:]) + ".txt")
        try:
            if p and p.exists():
                t = p.read_text(encoding="utf-8")
            else:
                t = text_of(d["url"])
                if p:
                    p.write_text(t, encoding="utf-8")
        except RuntimeError as e:
            bad.append(str(e))
            return None
        r = PARSE[kind](t, date.fromisoformat(d["filed"]), d["type"])
        return {**d, **r} if r else None

    with ThreadPoolExecutor(14) as ex:
        got = [e for e in ex.map(one, docs) if e]
    return dedupe(got), bad


def dedupe(got, days=60):
    out, last = [], {}
    for e in sorted(got, key=lambda e: (e["filed"], -(e.get("amount") or 0))):
        k, d = (e["kind"], e["cik"]), date.fromisoformat(e["filed"])
        if k in last and (d - last[k]).days < days:
            continue
        last[k] = d
        out.append(e)
    return out


# ---------- market data ----------
def frame(concept, unit, period, tax="us-gaap"):
    code, body = sec(f"https://data.sec.gov/api/xbrl/frames/{tax}/{concept}/{unit}/{period}.json")
    return {r["cik"]: r for r in json.loads(body)["data"]} if code == 200 else {}


def tickers():
    code, body = sec("https://www.sec.gov/files/company_tickers.json")
    if code != 200:
        raise RuntimeError(f"ticker list: HTTP {code}")
    out = {}
    for r in json.loads(body).values():
        out.setdefault(r["cik_str"], r["ticker"])
    return out


def bars(ticker, start=None, rng="2y"):
    """Daily bars. open/close are dividend and split adjusted; raw is the price actually quoted that day."""
    q = f"period1={int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())}&period2={int(time.time())}" if start else f"range={rng}"
    code, body = _curl(f"{YAHOO}{urllib.parse.quote(ticker.replace('.', '-'))}?{q}&interval=1d&events=div,splits", "Mozilla/5.0", 3)
    try:
        r = json.loads(body)["chart"]["result"][0]
        qt, adj = r["indicators"]["quote"][0], r["indicators"]["adjclose"][0]["adjclose"]
        splits = [(datetime.fromtimestamp(int(k), timezone.utc).date(), v["numerator"] / v["denominator"]) for k, v in r.get("events", {}).get("splits", {}).items()]
        off = r["meta"].get("gmtoffset", -18000)
    except (ValueError, KeyError, TypeError, IndexError, ZeroDivisionError):
        return []
    out = []
    for i, ts in enumerate(r["timestamp"]):
        o, c, v, a = qt["open"][i], qt["close"][i], qt["volume"][i], adj[i]
        if not o or not c or not a:
            continue
        d = datetime.fromtimestamp(ts + off, timezone.utc).date()
        f = 1.0
        for sd, k in splits:
            if sd > d:
                f *= k
        out.append({"date": d, "open": o * a / c, "close": a, "raw": c * f, "turnover": c * (v or 0)})
    return out
