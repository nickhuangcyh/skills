#!/usr/bin/env python3
"""Taiwan share-buyback event trades: scan, check, size, hold and EV. Stdlib + curl only.

  scan                                   rank every buyback window that is open now
  check CODE                             gates, history and dates for one stock
  plan CODE --capital N [--risk 1]       position size, daily order cap, stop, exit date
  hold CODE --entry-price P --entry-date YYYY-MM-DD [--shares N]
  progress CODE --low SHARES --high SHARES   execution range from MOPS + broker-branch estimates
  ev --option "NAME=prob:ret,prob:ret" [--option ...]   compare choices net of cost
  bracket --stop 8 --target 10 [--p 55]  win rate a coin-flip stock would give this stop/target

Add --json for machine-readable output. Rules and evidence: references/evidence.md
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

MOPS = "https://mopsov.twse.com.tw/mops/web/ajax_t35sc09"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
HOLIDAY = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&date="
TPE = timezone(timedelta(hours=8))
PURPOSE = {"1": "轉讓員工", "2": "股權轉換", "3": "維護公司信用及股東權益"}

# Strategy constants. Every one comes from the backtest in references/evidence.md.
MIN_COVER = 10        # planned shares / 20-day average volume
ON_TIME_DAY = 2       # enter by the 2nd trading day of the window
LATE_DAY = 7          # last day a late, half-size entry is allowed
LATE_MOVE = 3.0       # ... and only if price is still within this % of the day-2 open
STOP = 8.0            # closing loss that triggers the exit, no volume condition
STOP_REAL = 10.4      # average loss actually booked when that stop fired
HOLD_DAYS = 20        # trading days held, entry day included
END_GAP = 8           # be out this many trading days before the window ends
DAILY_SHARE = 0.05    # our share of average daily turnover
BUILD_DAYS = 2        # days allowed to build the position
MIN_ADV = 2_000_000   # TWD a day; thinner than this the spread eats the edge
MIN_HOLD = 5          # not worth the cost if fewer days remain


def die(msg):
    sys.exit(f"error: {msg}")


def curl(url, data=None, tries=3, minimum=0):
    cmd = ["curl", "-sL", "-m", "40", "-A", "Mozilla/5.0", url]
    if data:
        cmd += ["-X", "POST", "--data", data]
    out = b""
    for i in range(tries):
        out = subprocess.run(cmd, capture_output=True).stdout
        if len(out) > minimum:
            return out.decode("utf-8", "replace")
        time.sleep(1 + i)
    return out.decode("utf-8", "replace")


# ---------- MOPS ----------
def roc(d):
    return f"{d.year - 1911}{d:%m%d}"


def _date(s):
    m = re.match(r"(\d+)/(\d+)/(\d+)", s.strip())
    return date(int(m[1]) + 1911, int(m[2]), int(m[3])) if m else None


def _num(s):
    try:
        return float(s.replace(",", "").strip())
    except ValueError:
        return None


def parse_mops(text, market):
    rows = []
    for tr in re.findall(r"<tr class=\s*'(?:even|odd)'.*?</tr>", text, flags=re.S):
        c = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip()
             for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
        if len(c) < 20 or not _date(c[9]) or not _date(c[10]):
            continue
        rows.append(dict(market=market, code=c[1], name=c[2], board=_date(c[3]), purpose=c[4],
                         plan=_num(c[6]), low=_num(c[7]), high=_num(c[8]), start=_date(c[9]), end=_date(c[10]),
                         done=c[11] == "Y", bought=_num(c[13]), exec_pct=_num(c[15]), avg=_num(c[17]),
                         pct_shares=_num(c[18]), reason=c[19]))
    return rows


def fetch_events(d1, d2, markets=("sii", "otc")):
    """Buybacks whose board resolution falls in [d1, d2]."""
    def one(k):
        t = curl(MOPS, f"encodeURIComponent=1&step=1&firstin=1&off=1&TYPEK={k}&d1={roc(d1)}&d2={roc(d2)}&RD=1", minimum=1000)
        rows = parse_mops(t, k)
        if not rows and "查無" not in t:
            die(f"MOPS returned no usable table for {k} {d1}..{d2}; retry later (do not treat this as 'no buybacks')")
        return rows
    with ThreadPoolExecutor(2) as p:
        return [r for rows in p.map(one, markets) for r in rows]


# ---------- prices ----------
def prices(code, market="sii", rng="6mo", adjust=False):
    """Daily bars [(date, open, high, low, close, volume, unadjusted close)], or None if unavailable.

    Always split-adjusted; `adjust` also adds dividends back (for return measurement)."""
    order = [".TW", ".TWO"] if market == "sii" else [".TWO", ".TW"]
    for suf in order:
        try:
            r = json.loads(curl(f"{YAHOO}{code}{suf}?range={rng}&interval=1d", tries=2, minimum=300))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            adj = r["indicators"]["adjclose"][0]["adjclose"] if adjust else q["close"]
            bars = {}
            for t, o, h, l, c, v, ac in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"], adj):
                if None not in (o, h, l, c, v, ac) and o > 0 and c > 0:
                    f = ac / c
                    bars[datetime.fromtimestamp(t, TPE).date()] = (o * f, h * f, l * f, c * f, v, c)
            if bars:
                return [(d, *bars[d]) for d in sorted(bars)]
        except (ValueError, KeyError, TypeError, IndexError):
            continue
    return None


# ---------- calendar ----------
_closed: dict[int, set | None] = {}


def closed_days(year):
    if year not in _closed:
        try:
            data = json.loads(curl(f"{HOLIDAY}{year}0101", tries=2, minimum=50))["data"]
            # rows such as 國曆新年開始交易日 / 農曆春節前最後交易日 are trading days
            _closed[year] = {date.fromisoformat(r[0]) for r in data if not re.search(r"(開始|最後)交易", r[1])} or None
        except (ValueError, KeyError, TypeError):
            _closed[year] = None
    return _closed[year]


def trading_days(a, b):
    out, d = [], a
    while d <= b:
        if d.weekday() < 5 and d not in (closed_days(d.year) or ()):
            out.append(d)
        d += timedelta(days=1)
    return out


def calendar_warning(*years):
    miss = [str(y) for y in sorted(set(years)) if closed_days(y) is None]
    return f"TWSE holiday calendar unavailable for {', '.join(miss)}; dates only skip weekends" if miss else None


NEXT_SESSION = False  # --next-session: plan for tomorrow now, using the live price as a stand-in close


def session_open(today):
    """True while today's bar is still a live quote, not a close."""
    if NEXT_SESSION:
        return False
    now = datetime.now(TPE)
    return today == now.date() and (now.hour, now.minute) < (13, 35) and bool(trading_days(today, today))


def split_live(bars, today):
    """(finished bars, live price or None, next session to trade in). Rules only ever judge finished closes."""
    bars, live = [b for b in bars if b[0] <= today], None
    if session_open(today):
        if bars and bars[-1][0] == today:
            live = bars.pop()[4]
        return bars, live, today
    return bars, None, trading_days(today + timedelta(days=1), today + timedelta(days=20))[0]


# ---------- trading restrictions ----------
def restricted():
    """({code: reason}, [lists that could not be read]) from the exchanges' disposal and altered-trading lists."""
    def twse_punish(t):
        d = json.loads(t)
        return {str(r[2]): f"處置股 {r[6]}" for r in d["data"]}
    src = [("上市處置", "https://www.twse.com.tw/rwd/zh/announcement/punish?response=json", twse_punish),
           ("上市變更交易", "https://openapi.twse.com.tw/v1/exchangeReport/TWT85U", lambda t: {r["Code"]: "變更交易方法" for r in json.loads(t)}),
           ("上櫃處置", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information",
            lambda t: {r["SecuritiesCompanyCode"]: f"處置股 {r['DispositionPeriod']}" for r in json.loads(t)}),
           ("上櫃變更交易", "https://www.tpex.org.tw/openapi/v1/tpex_cmode", lambda t: {r["SecuritiesCompanyCode"]: "變更交易或管理股票" for r in json.loads(t)})]

    def one(s):
        try:
            return s[2](curl(s[1], tries=2, minimum=1))
        except (ValueError, KeyError, TypeError, IndexError):
            return None
    with ThreadPoolExecutor(4) as p:
        got = list(p.map(one, src))
    out = {}
    for g in reversed(got):
        out.update(g or {})
    return out, [s[0] for s, g in zip(src, got) if g is None]


# ---------- costs ----------
def round_trip(discount=0.6):
    return 0.1425 * discount * 2 + 0.3


def fee(amount, discount, minimum):
    return max(minimum, amount * 0.001425 * discount)


# ---------- analysis ----------
def judge(purpose, cover, adv, day_no, move, close, high, hold_days):
    """Grade an entry. scripts/backtest.py scores this same function, so change rules only here.

    A blocker means no trade. One weakness halves the size; two weaknesses mean no trade."""
    block, weak = [], []
    if cover < MIN_COVER:
        block.append(f"計畫量只有 {cover:.1f} 天均量（門檻 {MIN_COVER}）")
    if day_no > LATE_DAY:
        block.append(f"已是期間第 {day_no} 個交易日，超過第 {LATE_DAY} 日")
    elif day_no > ON_TIME_DAY:
        if abs(move) > LATE_MOVE:
            block.append(f"第 {day_no} 日且價格已變動 {move:+.1f}%（遲進場只接受 ±{LATE_MOVE:.0f}%）")
        else:
            weak.append(f"第 {day_no} 日才進場（價格 {move:+.1f}%）")
    if high and close > high:
        block.append(f"現價高於買回價格上限 {high:g}，公司不能買")
    if hold_days < MIN_HOLD:
        block.append(f"離最晚出場日只剩 {hold_days} 個交易日")
    if purpose != "1":
        block.append(f"目的為「{PURPOSE.get(purpose, purpose)}」，歷史上扣滑價後沒有超額")
    if adv < MIN_ADV:
        weak.append(f"日均成交額僅 {adv / 1e4:,.0f} 萬，價差容易吃掉優勢")
    return ("C" if block or len(weak) > 1 else "B" if weak else "A"), block + weak


def analyse(ev, bars, today, flags=None):
    """Gate one buyback window. `grade`: A full size, B half size, C no trade."""
    bars, live, nxt = split_live(bars, today)
    if len(bars) < 22:
        return None
    pre = [b for b in bars if b[0] <= ev["start"]][-21:]
    if len(pre) < 15:
        return None
    vol20 = sum(b[5] for b in pre) / len(pre)
    adv = sum(b[5] * b[4] for b in pre) / len(pre)
    recent = bars[-20:]
    adv_now = sum(b[5] * b[4] for b in recent) / len(recent)
    last = bars[-1]
    win = trading_days(ev["start"], ev["end"])
    day_no = len([d for d in win if d <= nxt])
    inside = [b for b in bars if b[0] >= ev["start"]]
    ref = inside[1][1] if len(inside) > 1 else None
    move = (last[4] / ref - 1) * 100 if ref else 0.0
    cover = ev["plan"] / vol20 if vol20 else math.inf
    last_exit = win[-1 - END_GAP] if len(win) > END_GAP else win[0]
    entry = max(nxt, ev["start"])
    held = [d for d in win if entry <= d <= last_exit][:HOLD_DAYS]
    grade, why = judge(ev["purpose"], cover, min(adv, adv_now), day_no, move, last[4], ev["high"], len(held))
    if flags and ev["code"] in flags:
        grade, why = "C", [flags[ev["code"]]] + why
    if ev["done"]:
        grade, why = "C", ["公司已申報執行完畢"] + why
    band = [round(ref * (1 + k * LATE_MOVE / 100), 2) for k in (-1, 1)] if ref and day_no > ON_TIME_DAY else None
    return dict(code=ev["code"], name=ev["name"], market=ev["market"], grade=grade, reasons=why, purpose=PURPOSE.get(ev["purpose"], ev["purpose"]),
                board=ev["board"], start=ev["start"], end=ev["end"], plan_lots=ev["plan"] / 1000, price_low=ev["low"], price_high=ev["high"],
                cover_days=round(cover, 1), adv_twd=round(adv), adv_now_twd=round(adv_now), close=round(last[4], 2), price_date=last[0], live=live and round(live, 2), late_entry_band=band,
                next_session=nxt, window_day=day_no, move_pct=round(move, 1),
                exit_by=held[-1] if held else None, hold_days=len(held), window_days_left=len([d for d in win if d >= nxt]))


def open_events(today, code=None):
    evs = [e for e in fetch_events(today - timedelta(days=80), today) if e["end"] >= today]
    return [e for e in evs if code is None or e["code"] == code]


def warn(today, unread=()):
    w = [calendar_warning(today.year, (today + timedelta(days=62)).year), f"讀不到名單：{'、'.join(unread)}，請另外確認是否為處置股" if unread else None]
    return "；".join(x for x in w if x) or None


def current(code, today):
    evs = open_events(today, code)
    if not evs:
        return None, None
    ev = max(evs, key=lambda e: e["start"] if e["start"] <= today + timedelta(days=5) else date.min)
    return ev, prices(code, ev["market"])


# ---------- commands ----------
def cmd_scan(a):
    evs = open_events(a.today)
    with ThreadPoolExecutor(8) as p:
        lists = p.submit(restricted)
        px = list(p.map(lambda e: prices(e["code"], e["market"]), evs))
        flags, unread = lists.result()
    rows, missing = [], []
    for e, b in zip(evs, px):
        r = analyse(e, b, a.today, flags) if b else None
        rows.append(r) if r else missing.append(e["code"])
    rows.sort(key=lambda r: (r["grade"], -r["cover_days"]))
    out = dict(today=a.today, open_windows=len(evs), grades={g: sum(r["grade"] == g for r in rows) for g in "ABC"},
               no_price=missing, warning=warn(a.today, unread), intraday=session_open(a.today),
               rows=rows if a.all else [r for r in rows if r["grade"] != "C"],
               near_miss=[] if a.all else [r for r in rows if r["grade"] == "C" and r["cover_days"] >= MIN_COVER][:10])
    if a.json:
        return out
    print(f"{a.today}  進行中 {out['open_windows']} 件｜A {out['grades']['A']}  B {out['grades']['B']}  C {out['grades']['C']}" + ("\n盤中執行：評級用前一日收盤，並假設今天進場；13:35 後重跑會改以下一個交易日計算" if out["intraday"] else ""))
    for title, rs in (("可交易", out["rows"]), ("買盤夠大但不能進", out["near_miss"])):
        if rs:
            print(f"\n{title}\n級 代號   名稱       覆蓋天數  日均額(萬)  收盤    第幾日  已漲跌  最晚出場    目的／原因")
        for r in rs:
            print(f"{r['grade']}  {r['code']:6} {r['name'][:6]:8} {r['cover_days']:6.1f}  {r['adv_now_twd'] / 1e4:9,.0f}  {r['close']:7}  {r['window_day']:4}  {r['move_pct']:+6.1f}%  {r['exit_by'] or '-'}  {r['purpose']}{'；' if r['reasons'] else ''}{'；'.join(r['reasons'] if r['grade'] != 'C' else r['reasons'][:2])}")
    if missing:
        print("\n無股價，未評級：", ", ".join(missing))
    if out["warning"]:
        print("警告：", out["warning"])


def cmd_check(a):
    ev, bars = current(a.code, a.today)
    # MOPS only answers date ranges for the whole market, so history is one query per year
    years = [(date(y, 1, 1), min(date(y, 12, 31), a.today)) for y in range(a.today.year - a.years + 1, a.today.year + 1)]
    hist = [e for d1, d2 in years for e in fetch_events(d1, d2) if e["code"] == a.code and e["exec_pct"] is not None]
    flags, unread = restricted()
    r = analyse(ev, bars, a.today, flags) if ev and bars else None
    out = dict(window=r, no_open_window=ev is None, history=[{k: e[k] for k in ("board", "start", "end", "purpose", "plan", "exec_pct", "avg", "pct_shares", "reason")} for e in hist],
               warning=warn(a.today, unread))
    if a.json:
        return out
    if ev is None:
        print(f"{a.code}：目前沒有進行中的庫藏股。")
    elif not r:
        print(f"{a.code}：有進行中的庫藏股，但抓不到足夠股價，無法評級。")
    else:
        for k, v in r.items():
            print(f"{k:16} {'；'.join(map(str, v)) if isinstance(v, list) else v}")
    print(f"\n過去 {a.years} 年執行紀錄：" + ("" if hist else "無"))
    for e in hist:
        print(f"  {e['start']}~{e['end']}  執行率 {e['exec_pct']:.0f}%  均價 {e['avg']}  {PURPOSE.get(e['purpose'], '')}  {e['reason'][:40]}")
    if out["warning"]:
        print("警告：", out["warning"])


def size(r, capital, risk, daily=DAILY_SHARE, discount=0.6, min_fee=20, slip=1.0):
    loss = STOP_REAL + round_trip(discount) + slip
    by_risk = capital * risk / 100 / (loss / 100) * (0.5 if r["grade"] == "B" else 1)
    liquid = min(r["adv_twd"], r["adv_now_twd"]) * daily
    by_liq = liquid * BUILD_DAYS
    amount = min(by_risk, by_liq, capital)
    shares = int(amount // r["close"])
    amount = shares * r["close"]
    cost = fee(amount, discount, min_fee) * 2 + amount * 0.003
    return dict(shares=shares, amount=round(amount), pct_of_capital=round(amount / capital * 100, 1),
                limited_by="流動性" if by_liq < by_risk else "虧損上限", by_risk=round(by_risk), by_liquidity=round(by_liq),
                daily_cap_twd=round(liquid), daily_cap_shares=int(liquid // r["close"]),
                stop_price=round(r["close"] * (1 - STOP / 100), 2), planned_loss=round(amount * loss / 100), planned_loss_pct=round(loss, 1),
                cost_twd=round(cost), cost_pct=round(cost / amount * 100, 2) if amount else None)


def cmd_plan(a):
    ev, bars = current(a.code, a.today)
    flags, unread = restricted()
    r = analyse(ev, bars, a.today, flags) if ev and bars else None
    if not r:
        die(f"{a.code} has no open buyback window with usable prices")
    s = size(r, a.capital, a.risk, a.daily_share / 100, a.discount, a.min_fee, a.slippage)
    out = dict(warning=warn(a.today, unread), grade=r["grade"], reasons=r["reasons"], trade=r["grade"] != "C", window=r, size=s if r["grade"] != "C" else None)
    if a.json:
        return out
    if r["grade"] == "C":
        print(f"{r['code']} {r['name']}：C 級，不進場。{'；'.join(r['reasons'])}")
        return
    print(f"""{r['code']} {r['name']}  {r['grade']} 級  {'；'.join(r['reasons'])}
買進        {s['shares']:,} 股，約 {s['amount']:,} 元（資金的 {s['pct_of_capital']}%，受限於{s['limited_by']}）
每日上限    {s['daily_cap_shares']:,} 股／{s['daily_cap_twd']:,} 元，最多分 {BUILD_DAYS} 天，限價單
停損        收盤 ≤ 成本 ×{1 - STOP / 100:.2f}（以現價算 {s['stop_price']}），隔日開盤出，不看成交量
出場日      {r['exit_by']}（共 {r['hold_days']} 個交易日）
計畫虧損    {s['planned_loss']:,} 元（{s['planned_loss_pct']}%，含跳空、成本與滑價）
來回成本    {s['cost_twd']:,} 元（{s['cost_pct']}%）
進場日      {r['next_session']}，參考價 {r['close']}（{r['price_date']} {'最新價' if NEXT_SESSION else '收盤'}）{f"，盤中 {r['live']}" if r['live'] else ''}""")
    if r["late_entry_band"]:
        print("價格限制    只在 {} – {} 之間買，超出就放棄".format(*r["late_entry_band"]))
    if s["shares"] < 1000:
        print("零股        不足一張，要走盤中零股，價差通常較大")
    if out["warning"]:
        print("警告：", out["warning"])


def cmd_hold(a):
    evs = [e for e in fetch_events(a.entry_date - timedelta(days=80), a.today) if e["code"] == a.code and e["start"] <= a.today and e["end"] >= a.entry_date]
    ev = max(evs, key=lambda e: e["start"]) if evs else None
    bars = prices(a.code, ev["market"] if ev else "sii", "1y")
    if not bars:
        die(f"no prices for {a.code}")
    bars, live, nxt = split_live(bars, a.today)
    last = bars[-1]
    since = [b for b in bars if b[0] >= a.entry_date]
    if not since:
        die("no finished close since the entry date yet; run again after 13:35")
    gain = (last[4] / a.entry_price - 1) * 100
    stop = a.entry_price * (1 - STOP / 100)
    breach = next((b[0] for b in since if b[4] <= stop), None)
    exit_by = None
    if ev:
        win = trading_days(ev["start"], ev["end"])
        cap = win[-1 - END_GAP] if len(win) > END_GAP else win[0]
        twenty = trading_days(a.entry_date, a.entry_date + timedelta(days=60))[HOLD_DAYS - 1]
        exit_by = min(cap, twenty)
    if breach:
        act, why = "出場", f"{breach} 收盤已跌破停損價 {stop:.2f}"
    elif not ev:
        act, why = "出場", "找不到涵蓋這段持有期的庫藏股，沒有這個策略的續抱理由"
    elif nxt > exit_by:
        act, why = "出場", f"已過最晚出場日 {exit_by}"
    elif nxt == exit_by:
        act, why = "出場", f"{exit_by} 就是最晚出場日，當天收盤前賣出"
    else:
        act, why = "續抱", f"未觸停損，未到 {exit_by}"
    net = gain - round_trip(a.discount)
    adv = sum(b[5] * b[4] for b in bars[-20:]) / len(bars[-20:])
    first, note = since[0], []
    if first[0] == a.entry_date and not first[3] * 0.999 <= a.entry_price <= first[2] * 1.001:
        note.append(f"成本不在 {first[0]} 的成交區間 {first[3]:.2f}–{first[2]:.2f}，請核對日期與價格")
    if a.shares and a.shares * last[4] > adv * DAILY_SHARE:
        note.append(f"部位約為日均成交額的 {a.shares * last[4] / adv * 100:.0f}%，要用限價分批賣；停損時以賣掉為優先")
    out = dict(code=a.code, action=act, reason=why, act_on=nxt if act == "出場" else None, close=round(last[4], 2), price_date=last[0], live=live and round(live, 2),
               note="；".join(note) or None, gain_pct=round(gain, 2), net_pct=round(net, 2),
               stop_price=round(stop, 2), exit_by=exit_by, days_held=len(since), window_end=ev["end"] if ev else None,
               pnl_twd=round(a.shares * a.entry_price * net / 100) if a.shares else None)
    if a.json:
        return out
    for k, v in out.items():
        print(f"{k:12} {v}")


def cmd_progress(a):
    ev, _ = current(a.code, a.today)
    if not ev:
        die(f"{a.code} has no open buyback window")
    if a.low > a.high:
        die("--low must not exceed --high")
    left = trading_days(a.today + timedelta(days=1), ev["end"])
    past = [d for d in trading_days(ev["start"], ev["end"]) if d <= a.today]
    out = dict(code=a.code, plan=ev["plan"], end=ev["end"], days_elapsed=len(past), days_left=len(left))
    for k, b in (("low", a.low), ("high", a.high)):
        pace = b / len(past) if past else 0
        rem = max(0, ev["plan"] - b)
        need = math.ceil(max(0, ev["plan"] * 0.8 - b) / pace) if pace else None
        out[k] = dict(bought=b, exec_pct=round(b / ev["plan"] * 100, 1), pace_per_day=round(pace), needed_per_day=round(rem / len(left)) if left else None,
                      reaches_80pct="已達" if b >= ev["plan"] * 0.8 else str(left[need - 1]) if need and need <= len(left) else "期滿前到不了")
    if a.json:
        return out
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


def cmd_ev(a):
    cost, res = round_trip(a.discount) + a.slippage, []
    for o in a.option:
        name, _, body = o.partition("=")
        try:
            sc = [tuple(float(x) for x in s.split(":")) for s in body.split(",")]
            assert all(len(s) == 2 for s in sc)
        except (ValueError, AssertionError):
            die(f"cannot read option {o!r}; expected NAME=prob:ret,prob:ret")
        if abs(sum(p for p, _ in sc) - 100) > 0.5:
            die(f"probabilities of {name!r} add up to {sum(p for p, _ in sc):g}, not 100")
        c = 0 if a.no_cost else cost
        net = [(p / 100, r - c) for p, r in sc]
        ev = sum(p * r for p, r in net)
        win = sum(p for p, r in net if r > 0)
        w = sum(p * r for p, r in net if r > 0) / win if win else 0
        l = -sum(p * r for p, r in net if r <= 0) / (1 - win) if win < 1 - 1e-9 else 0
        worst = min(r for _, r in net)
        res.append(dict(name=name, ev_pct=round(ev, 2), win_pct=round(win * 100, 1), avg_win=round(w, 2), avg_loss=round(l, 2),
                        breakeven_win_pct=round(l / (w + l) * 100, 1) if w + l else None, worst=round(worst, 2),
                        ev_per_worst=round(ev / -worst, 2) if worst < 0 else None))
    # higher EV per unit of worst loss first; a no-loss option is ranked by EV alone
    # a losing option is only ranked by how little it loses
    res.sort(key=lambda r: (r["ev_pct"] > 0, r["ev_pct"] if r["ev_pct"] <= 0 else math.inf if r["ev_per_worst"] is None else r["ev_per_worst"]), reverse=True)
    if a.json:
        return dict(cost_pct=0 if a.no_cost else round(cost, 3), options=res)
    print(f"每筆扣成本 {0 if a.no_cost else cost:.2f}%")
    for r in res:
        print(f"{r['name']}: EV {r['ev_pct']:+.2f}%  勝率 {r['win_pct']}%（打平需 {r['breakeven_win_pct']}%）  平均賺 {r['avg_win']}% 賠 {r['avg_loss']}%  最差 {r['worst']}%  EV/最差 {r['ev_per_worst']}")


def cmd_bracket(a):
    c = round_trip(a.discount) + a.slippage
    base = a.stop / (a.stop + a.target) * 100
    be = (a.stop + c) / (a.stop + a.target) * 100
    out = dict(stop=a.stop, target=a.target, coin_flip_win_pct=round(base, 1), breakeven_win_pct=round(be, 1),
               claimed_win_pct=a.p, claimed_edge_pts=round(a.p - be, 1) if a.p is not None else None)
    if a.json:
        return out
    print(f"停損 {a.stop}%／停利 {a.target}%：沒有優勢的股票自然勝率約 {base:.1f}%，含成本與滑價打平需 {be:.1f}%" + (f"；你估 {a.p}%，等於宣稱多 {a.p - be:.1f} 個百分點，要拿得出證據" if a.p is not None else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    common.add_argument("--today", type=date.fromisoformat, default=datetime.now(TPE).date(), help="as-of date (default: today in Taipei)")
    common.add_argument("--discount", type=float, default=0.6, help="broker fee multiplier, 0.6 = 6 折")
    common.add_argument("--min-fee", type=float, default=20)
    common.add_argument("--slippage", type=float, default=1.0, help="round-trip slippage %%")
    common.add_argument("--next-session", action="store_true", help="during market hours: plan for the next session, treating the live price as today's close")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("scan", parents=[common]); x.add_argument("--all", action="store_true"); x.set_defaults(f=cmd_scan)
    x = s.add_parser("check", parents=[common]); x.add_argument("code"); x.add_argument("--years", type=int, default=5); x.set_defaults(f=cmd_check)
    x = s.add_parser("plan", parents=[common]); x.add_argument("code"); x.add_argument("--capital", type=float, required=True)
    x.add_argument("--risk", type=float, default=1.0, help="max loss as %% of capital"); x.add_argument("--daily-share", type=float, default=DAILY_SHARE * 100); x.set_defaults(f=cmd_plan)
    x = s.add_parser("hold", parents=[common]); x.add_argument("code"); x.add_argument("--entry-price", type=float, required=True)
    x.add_argument("--entry-date", type=date.fromisoformat, required=True); x.add_argument("--shares", type=int); x.set_defaults(f=cmd_hold)
    x = s.add_parser("progress", parents=[common]); x.add_argument("code"); x.add_argument("--low", type=float, required=True); x.add_argument("--high", type=float, required=True); x.set_defaults(f=cmd_progress)
    x = s.add_parser("ev", parents=[common]); x.add_argument("--option", action="append", required=True); x.add_argument("--no-cost", action="store_true", help="returns are already net"); x.set_defaults(f=cmd_ev)
    x = s.add_parser("bracket", parents=[common]); x.add_argument("--stop", type=float, required=True); x.add_argument("--target", type=float, required=True); x.add_argument("--p", type=float); x.set_defaults(f=cmd_bracket)
    a = p.parse_args()
    global NEXT_SESSION
    NEXT_SESSION = a.next_session
    out = a.f(a)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
