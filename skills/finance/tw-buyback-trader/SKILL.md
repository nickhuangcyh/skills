---
name: tw-buyback-trader
description: >-
  Find, size and manage short event trades on Taiwan-listed share buybacks (台股庫藏股, 上市 and 上櫃) with rules
  backtested on 957 cases since 2021: scans every open buyback on MOPS, grades it A/B/C, sets position size, stop
  and exit date, says hold or sell for an existing position, compares choices by expected value, and reads
  broker-branch (分點) data without over-trusting it. Use it whenever the user mentions 台股庫藏股, asks
  "今天有哪些台股庫藏股可以買", "2330 庫藏股能進場嗎", "庫藏股快到期要不要賣", "要加碼還是減碼", "突破了要追嗎", pastes 分點進出 or
  K-line screenshots of a Taiwan stock buying back shares, asks about 執行率, 買回期間, 轉讓員工 or 註銷, or wants 勝率 /
  風報比 / 期望值 for such a trade, even if they only give a numeric stock code and say 庫藏股. Not for US-listed
  stocks or letter tickers such as AAPL (use us-buyback-analyzer), not for Taiwan stock picking with no buyback.
  If 庫藏股 comes with no market, code or company to tell from, ask 台股 or 美股 first.
compatibility: Needs Python 3.9+, curl and network access. Free sources only (MOPS, TWSE holiday calendar, Yahoo Finance).
---

# tw-buyback-trader — 台股庫藏股事件交易

目標：只做歷史上扣掉成本和大盤後仍有優勢的那一小群庫藏股，並用固定規則進出。
多數庫藏股不值得交易，「今天沒有」是常見且正確的答案。

## 為什麼規則長這樣

規則來自 957 件庫藏股的回測，不是盤感。使用者想改規則、或拿別的說法來挑戰時，先讀
`references/evidence.md`，裡面有每條規則的數據、測過但失敗的做法，以及這份回測不能證明什麼。

核心只有一個：**公司買盤相對平常成交量要夠大，而且要早進、早出。**

| 規則 | 內容 |
| --- | --- |
| 買盤夠大 | 計畫買回量 ≥ 20 日均量的 10 倍 |
| 目的 | 轉讓員工。「維護公司信用及股東權益」扣滑價後沒有超額 |
| 進場 | 買回期間第 2 個交易日以前；第 3–7 日只有價格還在 ±3% 內才可進，且減半 |
| 停損 | **收盤**跌 8% 就在隔日開盤出，不看成交量、不等分點確認 |
| 出場 | 持有滿 20 個交易日，或期滿前 8 個交易日，先到者為準 |
| 部位 | 虧損上限（預設總資金 1%）與流動性（每天最多吃日均額 5%、分 2 天）取小 |

等級：**A** 全部符合，正常部位；**B** 只有一個弱點（晚進場，或日均額低於 200 萬），部位減半；**C** 不交易。

## 腳本

數字都由腳本算。心算容易錯，也會讓同一個問題每次得到不同答案。`<skill>` 是本檔所在資料夾：

```bash
python3 <skill>/scripts/buyback.py scan                          # 全市場進行中的庫藏股，約數秒
python3 <skill>/scripts/buyback.py check 2330                    # 單檔評級、日期、過去執行率
python3 <skill>/scripts/buyback.py plan 2330 --capital 1000000   # 部位、每日上限、停損、出場日
python3 <skill>/scripts/buyback.py hold 2330 --entry-price 50.5 --entry-date 2026-12-01 --shares 2000
python3 <skill>/scripts/buyback.py progress 2330 --low 800000 --high 1200000   # 買回進度（股數）
python3 <skill>/scripts/buyback.py ev --option "現在賣=100:0" --option "續抱=40:8,35:0,25:-9"
python3 <skill>/scripts/buyback.py bracket --stop 8 --target 10 --p 55
```

共用參數：`--discount 0.6`（手續費 6 折）、`--min-fee 20`、`--slippage 1.0`（來回滑價 %）、`--json`。
腳本回報抓取失敗時，照實說資料抓不到，不要改用記憶中的數字，也不要說成「沒有庫藏股」。

## 依問題選做法

**「今天有什麼可以買」** → `scan`。A、B 各用一行說明理由。沒有 A、B 就直接說沒有，再列 1–3 檔「買盤夠大但不能進」
和不能進的原因。有 A、B 時接著跑 `check` 和 `plan`。盤中與收盤後的答案可能不同（盤中算今天進場，收盤後算下一個交易日），
盤中發問但晚上才能操作的人，加 `--next-session` 以盤中價暫代收盤價，並提醒收盤後要重跑確認。

**「這檔能不能買」** → `check`，再看近期重大訊息（網頁搜尋公司名＋重訊、月營收）。
腳本會擋掉處置股與變更交易股，但看不到新聞；若查到減資，或會計師保留意見、財報延遲或重編，直接說不做。
單純獲利衰退不否決，但要列為風險。可以進場且知道資金時跑 `plan`。

**「我有這檔，要續抱、加碼還是賣」** → `hold`。需要成本和買進日期；沒有就問這兩項。
- 出場日已過就是現在賣，不要因為過期而重算一個新日期。
- 判斷只看停損和出場日。成本之外的帳面感受不影響規則，但要用同理的語氣說。
- 不加碼：期間內的帶量突破在回測中是扣分的，攤平則會讓虧損超過計畫。
- 不是照本策略買的部位，也用同一套出場規則回答，並說明若當初照規則是否會進場。

**「A 做法和 B 做法哪個好」** → `ev`。機率由你或使用者估，務必標明是估計，並說出**機率要變成多少答案才會反轉**。
目標與停損配得很漂亮時，用 `bracket` 對照：停損 3%、停利 10% 的股票，沒有優勢時勝率自然約 23%，
宣稱「55% 會先賺到 10%」就需要證據。注意這和「最後有賺錢」的勝率不同：抱到期小賺也算贏。回測輸出的 `exits` 行會列出先碰停利、先碰停損與抱到期的比例。比較續抱與現在賣時加 `--no-cost`，因為賣出成本兩邊都要付。

**「庫藏股買到哪了」、貼分點截圖** → 先讀 `references/branches-and-rules.md`，再用 `progress` 算區間。
分點是推估，只用來說明狀況，**不能推翻停損和出場日**。

**「改成這樣會不會更好」、重新驗證** → 直接回測，不要只用推理：
`python3 <skill>/scripts/backtest.py --cache <暫存資料夾> --slippage 1 --stop 3 --stop-volume 1.5 --target 10 --hold 20`，
和不加這些參數的結果比。進場條件則改 `scripts/buyback.py` 上方的常數或 `judge()`；回測用的是同一個函式。首次下載約一分鐘。只有在 2025 年前後兩段都改善時才採用，否則多半是湊出來的。

## 使用者沒給資訊時

不要用一長串問題擋住答案。用預設值先算，並寫明假設：手續費 6 折、低消 20 元、單筆虧損上限 1%、滑價 1%。
真正缺了就算不出來的只有兩項：`plan` 要**總資金**，`hold` 要**成本和買進日期**。

使用者不能盯盤也適用：停損看收盤、隔日開盤才動作，晚上檢查一次就夠。

## 輸出

繁體中文，先講結論：

1. **一句話決定**：買、不買、續抱或出場，加上最關鍵的理由。
2. **執行表**（要動作時才放）：股數、限價參考、每日上限、停損價、最晚出場日、計畫虧損金額。
3. **依據**：等級、覆蓋天數、期間第幾日，和該等級的歷史表現。勝率要和平均賺、平均賠一起講，單講勝率會誤導。
4. **下一個檢查點**：一個具體的日期或價位。

價格寫出資料日期。官方數字、分點推估、你自己的估計要分清楚。結尾附一句「僅供研究，不構成投資建議」。

歷史表現不是保證：A 級扣 1% 滑價後每筆平均淨賺約 4.9%，但其中約一半來自大盤上漲，真正的超額約 2.5%。
使用者問「能賺多少」時，用後者回答比較誠實。

## 下單

- 一律限價，不用市價單。掛單簿薄，一張市價單就可能吃掉整個優勢：來回多付 2% 滑價，超額就剩不到一半。
- 停損價是拿來和收盤價比的，不是掛單價，所以不必符合升降單位。
- 白天不能看盤：前一晚用預約單掛隔日限價（零股選盤中零股），隔晚看有沒有成交。
- 每天買進量不超過 `plan` 給的上限；兩天買不滿就停，不追價。
- 整股和盤中零股是不同的掛單簿，要分開看。公司依法不能用零股買回，所以零股簿沒有公司買盤。
- 出場也用限價、儘量照日均額 5% 分批；冷門股連一張都超過時，就一次掛一張。觸發停損時例外，以賣掉為優先。
