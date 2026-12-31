#!/usr/bin/env python3
"""Re-run the evidence behind this skill. The first run downloads ~500 MB over 20-40 minutes; later runs read the cache.

  backtest.py --cache DIR                     locked test: one primary hold per event class
  backtest.py --cache DIR --hold 20           the rule found afterwards, since withdrawn (`fallen` line)
  backtest.py --cache DIR --hold 20 --stop 12 --delay 2     with the closing stop, entering a day late
"""
from __future__ import annotations

import argparse
import json
import random
import statistics as st
import sys
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import edgar
from rules import MIN_ADV, MIN_PRICE, Series, classify, features, tradable

KINDS = ("tender", "asr", "auth")
# Locked before any return was computed. `fallen` failed at 120; the 20-session rule found afterwards failed on unseen filings.
PRIMARY = {"tender": None, "asr": 20, "auth": 20, "fallen": 120}   # None = to the offer's expiry
SPLIT = date(2023, 1, 1)


def cached(p, make):
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps(make(), default=str), encoding="utf-8")
    return json.loads(p.read_text(encoding="utf-8"))   # same types on the first run as on later ones


def load(cache, first, last):
    for d in ("docs", "px", "ev", "fr"):
        (cache / d).mkdir(parents=True, exist_ok=True)
    evs, failed = [], 0
    for y in range(first, last + 1):
        for k in KINDS:
            def make():
                e, bad = edgar.events(k, f"{y}-01-01", f"{y}-12-31", cache / "docs")
                print(f"  {y} {k}: {len(e)} events, {len(bad)} documents failed", file=sys.stderr, flush=True)
                return {"events": e, "failed": len(bad)}
            r = cached(cache / "ev" / f"{k}{y}.json", make)
            evs += r["events"]
            failed += r["failed"]
    evs = edgar.dedupe(evs)
    tick = {int(k): v for k, v in cached(cache / "tickers.json", edgar.tickers).items()}
    fr = {}
    for y in range(first - 2, last + 1):
        for q in range(1, 5):
            if date(y, q * 3 - 2, 1) > date.today() - timedelta(days=60):
                continue
            for tag, args in (("cover", ("EntityCommonStockSharesOutstanding", "shares", f"CY{y}Q{q}I", "dei")),
                              ("dil", ("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", f"CY{y}Q{q}"))):
                fr[tag, y, q] = cached(cache / "fr" / f"{tag}{y}{q}.json", lambda: {c: r["val"] for c, r in edgar.frame(*args).items()})
        for tag, c in (("bb", "PaymentsForRepurchaseOfCommonStock"), ("ni", "NetIncomeLoss")):
            fr[tag, y] = cached(cache / "fr" / f"{tag}{y}.json", lambda: {c_: r["val"] for c_, r in edgar.frame(c, "USD", f"CY{y}").items()})
    for e in evs:
        e["ticker"] = e["ticker"] or tick.get(e["cik"])
    names = sorted({e["ticker"] for e in evs if e["ticker"]} | {"RSP", "IWM"})

    def px(t):
        p = cache / "px" / (t.replace("/", "_") + ".json")
        return t, cached(p, lambda: [[str(b["date"]), b["open"], b["close"], b["raw"], b["turnover"]] for b in edgar.bars(t, date(first - 1, 7, 1))])
    with ThreadPoolExecutor(6) as ex:
        prices = dict(ex.map(px, names))
    return evs, fr, prices, failed


def simulate(evs, fr, prices, hold=None, stop=0.0, cost=0.5, delay=1):
    S = {t: Series(r) for t, r in prices.items() if len(r) > 80}
    cal, bench = S["RSP"].d, {}

    def basket(a, b):
        if (a, b) not in bench:
            v = []
            for t, s in S.items():
                if t in ("RSP", "IWM"):
                    continue
                i = bisect_left(s.d, a)
                j = bisect_right(s.d, b) - 1
                if 0 < i <= j < len(s.d) and s.d[i] == a and s.d[j] == b and s.raw[i - 1] >= MIN_PRICE and s.adv[i - 1] >= MIN_ADV:
                    v.append(s.c[j] / s.o[i] - 1)
            bench[a, b] = sum(v) / len(v) if v else 0.0
        return bench[a, b]

    out, lost = [], {"no_price": 0, "filtered": 0, "unfinished": 0, "no_expiry": 0}
    for e in evs:
        s, filed = S.get(e["ticker"]), date.fromisoformat(e["filed"])
        i = bisect_right(s.d, filed) - 1 if s else -1
        if i < 21 or (filed - s.d[i]).days > 6:
            lost["no_price"] += 1
            continue
        f = features(e, s, i, fr)
        if not tradable(s, i, f):
            lost["filtered"] += 1
            continue
        kind = classify(e, f)
        n = i + delay
        h = hold or PRIMARY[kind]
        if h:
            x = n + h - 1
        else:
            if not e.get("expiry"):
                lost["no_expiry"] += 1
                continue
            x = bisect_left(s.d, date.fromisoformat(e["expiry"])) - 1   # last close before expiry day
        if x >= len(s.d) or x <= n:
            lost["unfinished"] += 1
            continue
        px, end = s.c[x], x
        if stop:
            for k in range(n, x):
                if s.c[k] <= s.o[n] * (1 - stop / 100):
                    px, end = s.o[k + 1], k + 1
                    break
        g = (px / s.o[n] - 1) * 100
        a, b = s.d[n], s.d[end]
        iw = S["IWM"]
        ia, ib = bisect_left(iw.d, a), bisect_left(iw.d, b)
        out.append({**e, **f, "class": kind, "entry": a, "exit": b, "net": g - cost, "ex": g - cost - basket(a, b) * 100,
                    "ex_iwm": g - cost - (iw.c[ib] / iw.o[ia] - 1) * 100, "raw": s.raw[i]})
    return out, lost


def interval(z, key, n=2000):
    """95% interval, resampling whole months because buybacks cluster in sell-offs."""
    m = {}
    for t in z:
        m.setdefault((t["entry"].year, t["entry"].month), []).append(t[key])
    ks, rnd, r = list(m), random.Random(7), []
    agg = {k: (sum(v), len(v)) for k, v in m.items()}
    for _ in range(n):
        p = [agg[rnd.choice(ks)] for _ in ks]
        r.append(sum(a for a, _ in p) / sum(b for _, b in p))
    r.sort()
    return r[int(n * .025)], r[int(n * .975)]


def line(label, z):
    if len(z) < 8:
        return print(f"{label:34} n={len(z):4}  too few")
    mean = lambda k, y=z: sum(t[k] for t in y) / len(y) if y else float("nan")
    a, b = [t for t in z if t["entry"] < SPLIT], [t for t in z if t["entry"] >= SPLIT]
    lo, hi = interval(z, "ex")
    net = sorted(t["net"] for t in z)
    print(f"{label:34} n={len(z):4} win {sum(x > 0 for x in net) / len(z) * 100:3.0f}% net {mean('net'):+5.1f} worst5% {net[int(len(net) * .05)]:+6.1f} | "
          f"excess {mean('ex'):+5.2f} [{lo:+.1f},{hi:+.1f}] med {st.median(t['ex'] for t in z):+5.2f} | 17-22 {mean('ex', a):+5.2f} (n{len(a)}) 23-26 {mean('ex', b):+5.2f} (n{len(b)}) | vsIWM {mean('ex_iwm'):+5.2f}"
          + ("  PASS" if a and b and mean("ex", a) > 0 and mean("ex", b) > 0 and lo > 0 else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--from", dest="first", type=int, default=2017)
    p.add_argument("--to", dest="last", type=int, default=date.today().year)
    p.add_argument("--hold", type=int, help="override every class with this many sessions")
    p.add_argument("--stop", type=float, default=0.0, help="closing loss %% that exits at the next open")
    p.add_argument("--delay", type=int, default=1, help="sessions after the filing date to buy, 1 = next open")
    p.add_argument("--cost", type=float, default=0.5, help="round-trip cost in %%")
    p.add_argument("--first-wording", action="store_true", help="only the search wording of the first sample; use a separate --cache")
    a = p.parse_args()
    if a.first_wording:
        edgar.QUERIES["auth"] = edgar.QUERIES["auth"][:2]
    evs, fr, px, failed = load(a.cache, a.first, a.last)
    z, lost = simulate(evs, fr, px, a.hold, a.stop, a.cost, a.delay)
    print(f"events {len(evs)}, documents failed {failed}, traded {len(z)}, not traded {lost}")
    for k in ("tender", "asr", "fallen", "auth"):
        line(k, [t for t in z if t["class"] == k])


if __name__ == "__main__":
    main()
