#!/usr/bin/env python3
"""Re-test the entry grades and exit rules of buyback.py on every MOPS buyback since a start year.

  backtest.py --cache DIR [--from 2021] [--slippage 0]
              [--stop 8] [--stop-volume 1.5] [--target 10] [--hold 20]   try a variant

Stdlib + curl. The first run downloads for a few minutes; later runs reuse DIR (delete it to refresh).
Returns are net of cost. "excess" is measured against an equal-weight average of all stocks in the sample,
because the TAIEX is dominated by one mega-cap. Confidence intervals resample whole months: buybacks cluster
in crashes, so single events are not independent.
"""
import argparse
import json
import random
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import buyback as bb


def load(cache, first):
    cache.mkdir(parents=True, exist_ok=True)
    f, today = cache / "events.json", date.today()
    if f.exists():
        evs = json.loads(f.read_text())
        for e in evs:
            for k in ("board", "start", "end"):
                e[k] = e[k] and date.fromisoformat(e[k])
    else:
        evs, d = [], date(first, 1, 1)
        while d <= today:
            z = min(d + timedelta(days=89), today)
            evs += bb.fetch_events(d, z)
            d = z + timedelta(days=1)
        seen = set()
        evs = [e for e in evs if (k := (e["code"], e["board"], e["start"])) not in seen and not seen.add(k)]
        f.write_text(json.dumps(evs, default=str))

    def one(cm):
        g = cache / f"{cm[0]}.json"
        if not g.exists():
            g.write_text(json.dumps(bb.prices(*cm, rng="10y", adjust=True), default=str))
        b = json.loads(g.read_text())
        return cm[0], b and [(date.fromisoformat(x[0]), *x[1:]) for x in b]
    with ThreadPoolExecutor(8) as p:
        px = dict(p.map(one, {e["code"]: (e["code"], e["market"]) for e in evs}.values()))
    return evs, {c: b for c, b in px.items() if b}


def equal_weight(px, first):
    day = {}
    for b in px.values():
        for x, y in zip(b, b[1:]):
            if y[0].year >= first:
                day.setdefault(y[0], []).append(max(-.11, min(.11, y[4] / x[4] - 1)))
    lvl, out = 1.0, []
    for d in sorted(day):
        lvl *= 1 + sum(day[d]) / len(day[d])
        out.append((d, lvl))
    ds = [d for d, _ in out]
    return lambda d: out[max(0, bisect_right(ds, d) - 1)][1]


def trade(ev, b, bench, delay, slip, stop=bb.STOP, stop_volume=0, target=0, hold=bb.HOLD_DAYS):
    """Enter at the open of window day 2 + delay, leave by the rules in buyback.py."""
    ds = [x[0] for x in b]
    s0 = bisect_left(ds, ev["start"]) + 1
    s, t = s0 + delay, bisect_right(ds, ev["end"])
    if s0 < 25 or t >= len(b) or s >= t or (ds[s0] - ev["start"]).days > 12:
        return None
    pre = b[s0 - 21:s0]
    vol = sum(x[5] for x in pre) / 21
    if not vol:
        return None
    adv = sum(x[5] * x[6] for x in pre) / 21
    last = min(s + hold - 1, t - 1 - bb.END_GAP)
    move = (b[s - 1][4] / b[s0][1] - 1) * 100 if delay else 0.0
    grade, _ = bb.judge(ev["purpose"], ev["plan"] / vol, adv, 2 + delay, move, b[s - 1][6], ev["high"], last - s + 1)
    if last <= s:
        return None
    entry, px, k1, how = b[s][1], b[last][4], last, "time"
    for k in range(s, last):
        hit = stop and b[k][4] <= entry * (1 - stop / 100)
        if hit and stop_volume:
            hit = b[k][5] >= stop_volume * sum(x[5] for x in b[k - 20:k]) / 20
        if hit or (target and b[k][4] >= entry * (1 + target / 100)):
            px, k1, how = b[k + 1][1], k + 1, "stop" if hit else "target"
            break
    r = (px / entry - 1) * 100 - slip
    return dict(grade=grade, month=ev["board"].strftime("%Y-%m"), net=r - bb.round_trip(), how=how,
                excess=r - (bench(ds[k1]) / bench(ds[s - 1]) - 1) * 100)


def report(label, z):
    if len(z) < 15:
        print(f"{label:34} n={len(z)} (too few)")
        return
    w, l = [x["net"] for x in z if x["net"] > 0], [x["net"] for x in z if x["net"] <= 0]
    groups = {}
    for x in z:
        groups.setdefault(x["month"], []).append(x["excess"])
    g, rnd, means = list(groups.values()), random.Random(0), []
    for _ in range(1000):
        pick = [v for _ in g for v in rnd.choice(g)]
        means.append(sum(pick) / len(pick))
    means.sort()
    mean = lambda v: sum(v) / len(v) if v else 0
    net = sorted(x["net"] for x in z)
    print(f"{label:34} n={len(z):4} win={100 * len(w) / len(z):3.0f}% avg +{mean(w):.1f}/{mean(l):.1f} net={mean(net):+.2f}% p5={net[int(len(z) * .05)]:.1f}% "
          f"excess={mean([x['excess'] for x in z]):+.2f}% [{means[25]:+.2f},{means[975]:+.2f}]")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--from", dest="first", type=int, default=2021)
    p.add_argument("--slippage", type=float, default=0.0, help="extra round-trip cost in %%")
    p.add_argument("--stop", type=float, default=bb.STOP, help="closing loss %%, 0 = none")
    p.add_argument("--stop-volume", type=float, default=0, help="only stop when volume is at least this multiple of the 20-day average")
    p.add_argument("--target", type=float, default=0, help="take profit at this closing gain %%, 0 = none")
    p.add_argument("--hold", type=int, default=bb.HOLD_DAYS)
    a = p.parse_args()
    evs, px = load(a.cache, a.first)
    bench = equal_weight(px, a.first)
    print(f"{len(evs)} buybacks, {sum(e['code'] in px for e in evs)} with prices, slippage {a.slippage}%")
    runs = {d: [x for e in evs if e["code"] in px and (x := trade(e, px[e["code"]], bench, d, a.slippage, a.stop, a.stop_volume, a.target, a.hold))] for d in (0, 1, 3, 5)}
    for d, z in runs.items():
        for g in "ABC":
            report(f"window day {2 + d}, grade {g}", [x for x in z if x["grade"] == g])
    ab = [x for x in runs[0] if x["grade"] in "AB"]
    report("day 2 A+B, before 2025", [x for x in ab if x["month"] < "2025"])
    report("day 2 A+B, 2025 on", [x for x in ab if x["month"] >= "2025"])
    for lab, z in (("A", [x for x in ab if x["grade"] == "A"]), ("A+B", ab)):
        part = [(h, [x["net"] for x in z if x["how"] == h]) for h in ("target", "stop", "time")]
        print(f"exits, day 2 {lab}: " + ", ".join(f"{h} {len(v)}/{len(z)} (avg {sum(v) / len(v):+.1f}%)" for h, v in part if v))


if __name__ == "__main__":
    main()
