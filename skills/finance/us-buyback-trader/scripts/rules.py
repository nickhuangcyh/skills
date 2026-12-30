"""The trading rules. The live tool and the backtest both import this file, so they cannot drift apart."""
from __future__ import annotations

import math
from datetime import date, timedelta

MIN_PRICE, MIN_ADV, MIN_CAP = 3.0, 1e6, 1e8   # USD: price, 20-day average turnover, market cap
BIG, FALL = 0.05, -0.15   # authorization / market cap; 60-session return up to the filing date
MAX_SIZE = 1.0            # an "authorization" above the whole market cap is bad data
ENTRY_SESSIONS = 1        # buy at the first open after the filing date; a day later the edge is no longer reliable
HOLD = 20                 # sessions, entry day included
STOP = 12.0               # closing loss that exits at the next open
STOP_REAL = 14.9          # average loss booked when that stop fired in the backtest
B_FACTOR = 0.5            # trial rule: half risk
DAILY_SHARE = 0.01        # our share of average daily turnover


class Series:
    def __init__(self, rows):
        self.d = [date.fromisoformat(r[0]) for r in rows]
        self.o, self.c, self.raw, self.t = ([r[i] for r in rows] for i in (1, 2, 3, 4))
        self.adv, s = [], 0.0
        for i, v in enumerate(self.t):
            s += v - (self.t[i - 20] if i >= 20 else 0)
            self.adv.append(s / min(i + 1, 20))
        # A split shows up as a jump in the quoted price that the adjusted price does not have.
        self.splits = []
        for i in range(1, len(self.d)):
            k = (self.raw[i - 1] / self.raw[i]) / (self.c[i - 1] / self.c[i])
            if k > 1.2 or k < 0.8:
                self.splits.append((self.d[i], k))

    def split_factor(self, after, upto=date.max):
        """New shares per old share from splits in (after, upto]."""
        f = 1.0
        for d, k in self.splits:
            if after < d <= upto:
                f *= k
        return f


def quarter_value(fr, tag, cik, asof, back=0, dated=False):
    """Latest quarterly value that was already public: the period had to end 60+ days before `asof`."""
    d = asof - timedelta(days=60 + 365 * back)
    y, q = d.year, (d.month - 1) // 3 + 1
    for _ in range(4):
        q -= 1
        if q == 0:
            y, q = y - 1, 4
        v = fr.get((tag, y, q), {}).get(str(cik))
        if v:
            return (v, date(y, q * 3, 28)) if dated else v
    return None


def share_count(cover, dil, s, day):
    """Shares on the same split basis as the price quoted on `day`.

    The cover-page count is as of its quarter, so splits since then are applied. SEC's diluted count may have been
    restated for any later split, so the split basis closest to the cover count is used. The cover count can list one
    share class only; then the diluted count, which covers all classes, wins."""
    if cover:
        n, end = cover[0] * s.split_factor(cover[1], day), cover[1]
        if dil:
            basis = [dil, dil / s.split_factor(day), dil * s.split_factor(end, day)]
            dil = min(basis, key=lambda v: abs(math.log(v / n)))
            if n < 0.6 * dil:
                n = dil
    else:
        n = dil
    return n if n and n >= 1e5 else None


def features(e, s, i, fr):
    """Facts known on the evening of session i (the filing date)."""
    f, asof = {}, date.fromisoformat(e["filed"])
    n = share_count(quarter_value(fr, "cover", e["cik"], asof, dated=True), quarter_value(fr, "dil", e["cik"], asof), s, s.d[i])
    dil = quarter_value(fr, "dil", e["cik"], asof)
    f["cap"] = n * s.raw[i] if n else None
    # A program can be capped in dollars, shares and percent at once; the tightest cap binds.
    caps = [e.get("amount"), e["shares"] * s.raw[i] if e.get("shares") else None, e["pct"] * f["cap"] if e.get("pct") and f["cap"] else None]
    amt = min((c for c in caps if c), default=None)
    f["amount"] = amt
    f["size"] = amt / f["cap"] if amt and f["cap"] else None
    f["prior"] = s.c[i] / s.c[i - 60] - 1 if i >= 60 else None
    f["cover_days"] = amt / s.adv[i] if amt and s.adv[i] else None
    old = quarter_value(fr, "dil", e["cik"], asof, 1)
    f["shrink"] = dil / old - 1 if dil and old else None
    y = asof.year - 1 if asof.month >= 4 else asof.year - 2
    bb, ni = (fr.get((t, y), {}).get(str(e["cik"])) for t in ("bb", "ni"))
    f["did_buy"] = bb / f["cap"] if bb is not None and f["cap"] else None
    f["ey"] = ni / f["cap"] if ni is not None and f["cap"] else None
    return f


def tradable(s, i, f):
    return s.raw[i] >= MIN_PRICE and s.adv[i] >= MIN_ADV and (f["cap"] or MIN_CAP) >= MIN_CAP


def classify(e, f):
    """Event class. `fallen` = big authorization after a fall, the only class with a trade plan."""
    if e["kind"] == "auth" and BIG <= (f["size"] or 0) <= MAX_SIZE and (f["prior"] or 0) <= FALL:
        return "fallen"
    return e["kind"]
