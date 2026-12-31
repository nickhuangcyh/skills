#!/usr/bin/env python3
"""US share-buyback events: what was announced and why it is not a reason to buy. Stdlib + curl only. Rules: rules.py, evidence: references/evidence.md

  scan [--days 5]                         new authorizations, ASRs and tender offers
  check TICKER [--days 120]               latest buyback events of one company, with the reasons
  hold TICKER --entry-price P --entry-date YYYY-MM-DD [--shares N]
  log add TICKER --entry-price P --entry-date D --shares N [--paper]
  log close TICKER --exit-price P --exit-date D
  log                                     trade record and what it says so far

Add --json for machine-readable output.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics as st
import sys
import time
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import edgar
from edgar import die
from rules import HOLD, MAX_SIZE, STOP, Series, classify, features, tradable

NY = ZoneInfo("America/New_York")
CACHE = Path.home() / ".cache/us-buyback-trader"
LOG = edgar.IDENTITY_FILE.parent / "trades.csv"
FIELDS = ["ticker", "paper", "entry_date", "entry_price", "shares", "exit_date", "exit_price"]
KIND = {"auth": "買回授權", "fallen": "大跌後大額授權", "asr": "加速買回 ASR", "tender": "要約收購"}
TRIAL = 30


# ---------- calendar ----------
def holidays(y):
    def nth(m, wd, n):
        d = date(y, m, 1)
        return d + timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
    a, b, c = y % 19, y // 100, y % 100   # Easter, for Good Friday
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    easter = date(y, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)
    memorial = date(y, 5, 31) - timedelta(days=date(y, 5, 31).weekday())
    out = {nth(1, 0, 3), nth(2, 0, 3), easter - timedelta(days=2), memorial, nth(9, 0, 1), nth(11, 3, 4)}
    fixed = [date(y, 1, 1), date(y, 7, 4), date(y, 12, 25)] + ([date(y, 6, 19)] if y >= 2022 else [])
    for d in fixed:
        if d.weekday() == 6:
            out.add(d + timedelta(days=1))
        elif d.weekday() == 5:
            if d.month != 1:   # a Saturday New Year's Day is not observed on Friday
                out.add(d - timedelta(days=1))
        else:
            out.add(d)
    return out


def is_session(d):
    return d.weekday() < 5 and d not in holidays(d.year)


def sessions_after(d, n):
    """The next n sessions strictly after d."""
    out = []
    while len(out) < n:
        d += timedelta(days=1)
        if is_session(d):
            out.append(d)
    return out


def clock(now=None):
    """(today in New York, last finished session, next session whose open is still ahead)."""
    now = now or datetime.now(NY)
    d = now.date()
    done = d if is_session(d) and (now.hour, now.minute) >= (16, 15) else None
    if not done:
        done = d - timedelta(days=1)
        while not is_session(done):
            done -= timedelta(days=1)
    nxt = d if is_session(d) and (now.hour, now.minute) < (9, 30) else sessions_after(d, 1)[0]
    return d, done, nxt


# ---------- data ----------
def disk(name, make, hours=20):
    p = CACHE / name
    if p.exists() and time.time() - p.stat().st_mtime < hours * 3600:
        return json.loads(p.read_text(encoding="utf-8"))
    v = json.loads(json.dumps(make()))
    if v:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(v), encoding="utf-8")
    return v


def share_frames(filed_dates):
    need = set()
    for f in filed_dates:
        d = f - timedelta(days=60)
        y, q = d.year, (d.month - 1) // 3 + 1
        for _ in range(4):
            q -= 1
            if q == 0:
                y, q = y - 1, 4
            need.add((y, q))
    fr = {}
    for y, q in sorted(need):
        fr["cover", y, q] = disk(f"cover{y}{q}.json", lambda: {c: r["val"] for c, r in edgar.frame("EntityCommonStockSharesOutstanding", "shares", f"CY{y}Q{q}I", "dei").items()})
        fr["dil", y, q] = disk(f"dil{y}{q}.json", lambda: {c: r["val"] for c, r in edgar.frame("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", f"CY{y}Q{q}").items()})
    if not any(v for (t, _, _), v in fr.items() if t == "cover"):
        die("share counts could not be read from SEC, so sizes cannot be judged. Try again later.")
    return fr


def series(ticker, done, first=None):
    start = first and first - timedelta(days=150)   # room for the 60-session look-back
    rows = [b for b in edgar.bars(ticker, start) if b["date"] <= done]
    return Series([[str(b["date"]), b["open"], b["close"], b["raw"], b["turnover"]] for b in rows]) if len(rows) > 21 else None


def judge(e, s, fr):
    """Describe one event. Every class is C: none showed an edge that held up on unseen filings."""
    filed = date.fromisoformat(e["filed"])
    r = {k: e.get(k) for k in ("ticker", "name", "filed", "amount", "url", "low", "high", "expiry", "withhold30", "odd_lot")}
    r.update(grade="C")
    why = []
    if e["kind"] == "tender":
        why.append("要約類回測區間跨過 0，2023 年後為負")
        if e.get("withhold30"):
            why.append("文件載明非美國人應賣可能按總價款預扣 30% 稅")
    i = bisect_right(s.d, filed) - 1 if s else -1
    if i < 21 or (filed - s.d[i]).days > 6:
        return {**r, "kind": e["kind"], "why": why + ["沒有可用股價，無法評級"]}
    f = features(e, s, i, fr)
    kind = classify(e, f)
    r.update(kind=kind, cap=f["cap"], amount=f["amount"], size_pct=f["size"] and round(f["size"] * 100, 1), prior60_pct=None if f["prior"] is None else round(f["prior"] * 100, 1),
             price=round(s.raw[-1], 2), price_date=s.d[-1], adv=round(s.adv[-1]))
    if kind == "asr":
        why.append("ASR 回測沒有超額報酬")
    elif kind == "auth":
        if f["size"] is None:
            why.append("金額或市值未取得，無法判斷規模")
        elif f["size"] > MAX_SIZE:
            why.append("授權金額大於市值，資料可能有誤，請看原文")
        why.append("一般授權回測沒有超額報酬")
    elif kind == "fallen":
        why.append("大跌後大額授權原本看似有效，換成沒看過的案件後平均超額 −0.75%")
    if not tradable(s, i, f):
        why.append("股價、成交額或市值太小")
    return {**r, "why": why}


def collect(d1, d2, cik=None, kinds=("auth", "asr", "tender")):
    out, bad = [], []
    for k in kinds:
        try:
            ev, b = edgar.events(k, str(d1), str(d2), cik=cik)
        except RuntimeError as x:
            die(f"{x}. This is a data failure, not a day without buybacks.")
        out += ev
        bad += b
    return out, bad


def graded(evs, done):
    if not evs:
        return []
    names = {int(k): v for k, v in disk("tickers.json", edgar.tickers).items()}
    for e in evs:
        e["ticker"] = names.get(e["cik"]) or e["ticker"]
    fr = share_frames({date.fromisoformat(e["filed"]) for e in evs})
    with ThreadPoolExecutor(6) as ex:
        first = min(date.fromisoformat(e["filed"]) for e in evs)
        ss = dict(ex.map(lambda t: (t, series(t, done, min(first, done - timedelta(days=60)))), {e["ticker"] for e in evs if e["ticker"]}))
    return [judge(e, ss.get(e["ticker"]), fr) for e in evs]


def usd(v):
    return "未取得" if not v else f"${v / 1e9:.2f}B" if v >= 1e9 else f"${v / 1e6:.0f}M"


def pct(v):
    return "未取得" if v is None else f"{v}%"


def head(done, bad):
    print(f"紐約時間 {datetime.now(NY):%Y-%m-%d %H:%M}，最近收盤日 {done}（股價來源可能晚一天更新）")
    if bad:
        print(f"警告：{len(bad)} 份文件抓取失敗，清單可能不完整")


# ---------- commands ----------
def cmd_scan(a):
    today, done, nxt = clock()
    evs, bad = collect(today - timedelta(days=a.days), today)
    rs = sorted(graded(evs, done), key=lambda r: -(r.get("size_pct") or 0))
    if a.json:
        return dict(asof=done, failed_documents=len(bad), events=rs)
    head(done, bad)
    print(f"{a.days} 天內 {len(rs)} 件，全部 C 級：沒有任何類型通過回測，不構成買進理由")
    for r in rs[:a.show]:
        print(f"{r['ticker'] or '—':6} {r['name'][:26]:26} {KIND[r['kind']]} {r['filed']} {usd(r['amount']):>8} "
              f"占市值 {pct(r.get('size_pct'))} 前60日 {pct(r.get('prior60_pct'))} | {'；'.join(r['why'])}")
    if len(rs) > a.show:
        print(f"（另有 {len(rs) - a.show} 件未列出，用 --show 增加）")


def lookup(ticker, days):
    ticker = ticker.upper()
    today, done, nxt = clock()
    names = disk("tickers.json", edgar.tickers)
    code, body = (0, "") if ticker in names.values() else edgar.sec("https://www.sec.gov/files/company_tickers.json")
    cik = next((int(k) for k, v in names.items() if v == ticker), None)
    if cik is None and code == 200:
        cik = next((r["cik_str"] for r in json.loads(body).values() if r["ticker"] == ticker), None)
    if cik is None:
        die(f"{ticker} is not in SEC's ticker list (Taiwan stocks: use tw-buyback-trader)")
    evs, bad = collect(today - timedelta(days=days), today, cik)
    rs = graded(evs, done)
    for r in rs:
        r["ticker"] = ticker
    return sorted(rs, key=lambda r: r["filed"], reverse=True), done, bad


def cmd_check(a):
    rs, done, bad = lookup(a.ticker, a.days)
    if a.json:
        return dict(asof=done, failed_documents=len(bad), events=rs)
    head(done, bad)
    if not rs:
        print(f"{a.ticker.upper()}：{a.days} 天內沒有找到新的買回公告（只查 8-K 與要約文件，外國公司的 6-K 不在範圍）")
    for r in rs:
        print(f"\nC 級  {r['name']}  {KIND[r['kind']]}  公告 {r['filed']}")
        print(f"  金額 {usd(r['amount'])}  市值 {usd(r.get('cap'))}  占比 {pct(r.get('size_pct'))}  公告前 60 日 {pct(r.get('prior60_pct'))}  現價 {r.get('price') or '未取得'}（{r.get('price_date') or '—'}）")
        if r["low"]:
            print(f"  要約價 {r['low']}–{r['high']}  截止 {r['expiry'] or '未取得'}{'  有 odd lot 優先條款' if r['odd_lot'] else ''}")
        print(f"  理由 {'；'.join(r['why'])}\n  原文 {r['url']}")


def cmd_hold(a):
    today, done, nxt = clock()
    s = series(a.ticker.upper(), done)
    if not s:
        die(f"no prices for {a.ticker.upper()}")
    i = bisect_left(s.d, a.entry_date)
    if i >= len(s.d):
        die("no finished close since the entry date yet; run again after the US close")
    if s.d[i] != a.entry_date:
        die(f"{a.entry_date} was not a US session; use the US trade date, which can be one day before the Taiwan date")
    basis = s.c[i] * a.entry_price / s.raw[i]   # entry price on the split- and dividend-adjusted scale
    breach = next((s.d[k] for k in range(i, len(s.d)) if s.c[k] <= basis * (1 - STOP / 100)), None)
    exit_on = sessions_after(a.entry_date, HOLD - 1)[-1]
    gain = (s.c[-1] / basis - 1) * 100
    if breach:
        act, why = "出場", f"{breach} 收盤已跌破停損（−{STOP:.0f}%）"
    elif nxt > exit_on:
        act, why = "出場", f"已過出場日 {exit_on}"
    elif nxt == exit_on:
        act, why = "出場", f"{exit_on} 就是出場日，當天收盤前賣"
    else:
        act, why = "續抱", f"未觸停損，未到出場日 {exit_on}"
    out = dict(ticker=a.ticker.upper(), action=act, reason=why, act_on=nxt if act == "出場" else None, close=round(s.raw[-1], 2), price_date=s.d[-1],
               gain_pct=round(gain, 2), stop_price_today=round(basis * (1 - STOP / 100) * s.raw[-1] / s.c[-1], 2), exit_on=exit_on, sessions_held=len(s.d) - i,
               pnl_usd=round(a.shares * a.entry_price * gain / 100, 2) if a.shares else None,
               note=None if abs(a.entry_price / s.raw[i] - 1) < .15 else f"成本和 {s.d[i]} 收盤 {s.raw[i]:.2f} 差很多，請核對日期與價格")
    if a.json:
        return out
    for k, v in out.items():
        print(f"{k:17} {v}")


def read_log():
    return list(csv.DictReader(LOG.open(encoding="utf-8"))) if LOG.exists() else []


def write_log(rows):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def cmd_log(a):
    rows = read_log()
    if a.what in ("add", "close") and not a.ticker:
        die("log add/close needs a ticker")
    if a.what == "add":
        if not (a.entry_price and a.entry_date and a.shares):
            die("log add needs --entry-price, --entry-date and --shares")
        rows.append(dict(ticker=a.ticker.upper(), paper="1" if a.paper else "", entry_date=str(a.entry_date), entry_price=a.entry_price, shares=a.shares, exit_date="", exit_price=""))
        write_log(rows)
    elif a.what == "close":
        if not (a.exit_price and a.exit_date):
            die("log close needs --exit-price and --exit-date")
        r = next((r for r in rows if r["ticker"] == a.ticker.upper() and not r["exit_date"]), None)
        if not r:
            die(f"no open logged trade in {a.ticker.upper()}")
        r.update(exit_date=str(a.exit_date), exit_price=a.exit_price)
        write_log(rows)
    closed = [r for r in rows if r["exit_date"]]
    ex = []
    if closed:
        first = min(date.fromisoformat(r["entry_date"]) for r in closed)
        b = {x["date"]: x for x in edgar.bars("IWM", first - timedelta(days=5))}
        for r in closed:
            x, y = b.get(date.fromisoformat(r["entry_date"])), b.get(date.fromisoformat(r["exit_date"]))
            if x and y:
                ex.append((float(r["exit_price"]) / float(r["entry_price"]) - 1) * 100 - a.cost - (y["close"] / x["open"] - 1) * 100)
    out = dict(file=str(LOG), open=len(rows) - len(closed), closed=len(closed), needed=TRIAL, mean_excess_vs_iwm_pct=round(sum(ex) / len(ex), 2) if ex else None)
    if len(ex) < TRIAL:
        out["verdict"] = f"樣本不足，還差 {TRIAL - len(ex)} 筆；不要依目前平均下結論"
    else:
        m, se = sum(ex) / len(ex), st.stdev(ex) / len(ex) ** .5
        out["verdict"] = "平均超額 ≤ 0：這個做法沒有優勢" if m <= 0 else "95% 區間下限 > 0：值得用新案件再驗證一次" if m - 2 * se > 0 else "平均為正，但仍可能是運氣"
    if a.json:
        return {**out, "trades": rows}
    for r in rows:
        print("  ".join(str(r[k]) for k in FIELDS))
    for k, v in out.items():
        print(f"{k:23} {v}")


def positive(x):
    v = float(x)
    if v <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return v


def main():
    c = argparse.ArgumentParser(add_help=False)
    c.add_argument("--json", action="store_true")
    c.add_argument("--cost", type=float, default=0.5, help="round-trip cost in %%")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("scan", parents=[c]); x.add_argument("--days", type=int, default=5); x.add_argument("--show", type=int, default=8); x.set_defaults(f=cmd_scan)
    x = s.add_parser("check", parents=[c]); x.add_argument("ticker"); x.add_argument("--days", type=int, default=120); x.set_defaults(f=cmd_check)
    x = s.add_parser("hold", parents=[c]); x.add_argument("ticker"); x.add_argument("--entry-price", type=positive, required=True)
    x.add_argument("--entry-date", type=date.fromisoformat, required=True); x.add_argument("--shares", type=positive); x.set_defaults(f=cmd_hold)
    x = s.add_parser("log", parents=[c]); x.add_argument("what", nargs="?", choices=("list", "add", "close"), default="list"); x.add_argument("ticker", nargs="?")
    for n, t in (("--entry-price", positive), ("--entry-date", date.fromisoformat), ("--shares", positive), ("--exit-price", positive), ("--exit-date", date.fromisoformat)):
        x.add_argument(n, type=t)
    x.add_argument("--paper", action="store_true"); x.set_defaults(f=cmd_log)
    a = p.parse_args()
    r = a.f(a)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
