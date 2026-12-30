---
name: us-buyback-trader
description: >-
  Find, size and manage short event trades on US-listed share buybacks (美股庫藏股) with rules backtested on 4,125
  SEC filings since 2017: scans EDGAR for new repurchase authorizations, accelerated repurchases (ASR) and tender
  offers, grades each one, gives shares, stop and exit date for the few that qualify, says hold or sell for an
  existing position, and keeps a trade log that decides whether the rule stays. Use it whenever the user mentions
  美股庫藏股 or 美股買回, asks "今天有哪些美股庫藏股可以買", "AAPL 宣布買回能進場嗎", "這檔美股庫藏股要抱多久", "要約收購要不要應賣",
  "buyback scan", "Dutch auction tender", "odd lot tender" or "ASR", even if they only give a US ticker (letters)
  and say 買回 or 庫藏股. Not for Taiwan-listed stocks or numeric codes such as 2330 (use tw-buyback-trader), not for
  stock picking or company valuation with no buyback. If 庫藏股 comes with no market, code or company to tell from,
  ask 台股 or 美股 first.
compatibility: Needs Python 3.9+, curl and network access. Free sources only (SEC EDGAR, Yahoo Finance). SEC requires each user's own name and email.
---

# us-buyback-trader — 美股庫藏股事件交易

目標：分清楚哪些買回公告有交易價值。絕大多數沒有，「今天沒有」是常見且正確的答案。

## 規則與證據強度

| 事件 | 等級 | 原因 |
| --- | --- | --- |
| **大跌後大額授權**：授權 ≥ 市值 5%，且公告前 60 個交易日跌 ≥ 15% | **B 試行** | 抱 20 日平均超額 +2.5%，區間 +0.8～+4.4 |
| 一般授權、ASR、要約收購 | **C** | 事先鎖定的測試都沒過，不給買進計畫 |

B 級交易：公告後**第一個開盤**買；**收盤**跌 12% 就隔日開盤賣；第 20 個交易日收盤前賣。
部位：總資金 1% 的虧損上限減半，再除以 15.4%（停損觸發後的平均虧損加成本），**每筆約占總資金 3.2%**；流動性不足時更少。

**為什麼只是 B**：事先約定的持有期是 120 日，那項測試沒過；20 日是看過結果才發現的。後續檢驗支持它，但事後挑的規則，
真實表現通常比回測差。另有一項獨立檢驗還沒完成（見 `references/evidence.md`）。給 B 級計畫時要說出這一點，讓使用者知道自己是在參與試行。沒有 A 級。

使用者質疑或想改規則時，先讀 `references/evidence.md`。

## 第一次使用：SEC 身分

SEC 要求自動化程式附上使用者自己的名稱和 email。腳本依序讀 `SEC_USER_AGENT` 環境變數和
`~/.config/us-buyback-trader/sec_user_agent`；都沒有就停止並印出設定指令。

這時請使用者自己填，並說明只會送給 sec.gov。不要替他編一個、不要拿對話裡看到的 email 來用，也不要改用瀏覽器身分繞過。

## 腳本

數字都由腳本算。`<skill>` 是本檔所在資料夾：

```bash
python3 <skill>/scripts/buyback.py scan                        # 近 5 天的公告，--days 可調
python3 <skill>/scripts/buyback.py check AAPL                  # 單一公司近 120 天的事件與評級理由
python3 <skill>/scripts/buyback.py plan AAPL --capital 50000   # 股數、停損、出場日（美元）
python3 <skill>/scripts/buyback.py hold AAPL --entry-price 200 --entry-date 2026-12-10 --shares 10
python3 <skill>/scripts/buyback.py log add AAPL --entry-price 200 --entry-date 2026-12-10 --shares 10   # 模擬單加 --paper
python3 <skill>/scripts/buyback.py log close AAPL --exit-price 215 --exit-date 2027-01-08
python3 <skill>/scripts/buyback.py log                         # 試行紀錄與目前結論
```

共用參數：`--cost 0.5`（來回成本 %）、`--json`。腳本回報抓取失敗時照實說資料抓不到，不要說成「沒有庫藏股」，也不要用記憶補數字。

## 依問題選做法

**「今天有什麼可以買」** → `scan`。有 B 就打開原文連結，確認真的是**新的普通股買回授權**、金額正確，再跑 `plan`。
解析是自動的，偶爾會把舊計畫的進度當成新公告，這一步不能省。沒有 B 就直接說沒有，再挑 1–3 件說明差在哪個條件，
並說明若有 B 級，使用者的資金每筆約會投入多少。占比接近 5% 或顯示「未取得」、但前 60 日已跌 15% 的，也要打開原文核對規模，
因為解析錯誤會讓該是 B 的變成 C。

**「這檔能不能買」** → `check`。C 級就說不做和原因，不要因為使用者想買而另外湊一套進出場。
B 級再查近期新聞：正在被併購、財報重編、破產疑慮，或同時大量增資，就不做。

**「我有這檔，要續抱還是賣」** → `hold`。需要成本和**美國交易日**的買進日期，沒有就問。
不是照本策略買的部位也能回答，但要說明這套出場規則只在 B 級事件上測過。不加碼攤平。

**「要約要不要應賣」** → `check` 看價格區間與截止日（舊案加 `--days 1000`），再讀原文的稅務段落和 odd lot 條件：
通常是所有帳戶合計不到 100 股，而且要全部應賣。最終價可能落在區間下緣，公司也可能修改或撤回要約。
非美國人應賣時，很多要約會按**總價款**預扣 30%，不是只扣獲利；「不到 100 股優先收購」的好處通常不夠抵。
已持有的人，在截止前於市場賣出通常較單純。各人稅務身分不同，請使用者向券商確認。

**「公司宣布買回，代表看好嗎」** → 授權是上限，不是承諾。過去執行率、股數是否減少、本益比在回測中都沒有改善結果，
可以當背景說明，不能拿來把 C 升成 B。

**「改成這樣會不會更好」** → 先查 `references/evidence.md`，停損、持有期、晚進場、成本都測過了，有答案就直接引用。
沒測過的才用 `scripts/backtest.py`，不要只靠推理。首次要下載約 500 MB、20–40 分鐘，先告知使用者。
只有 2023 年前後兩段都改善才考慮，並說明又多試了一種。

## 試行紀錄

每次使用者說買了或賣了，就提議用 `log` 記下來。滿 30 筆已結束的交易後，依腳本結論決定：平均超額 ≤ 0 就停用；
95% 區間下限 > 0 才考慮升 A；其餘維持 B。不到 30 筆不要因為幾次輸贏改規則。

## 時間

美股收盤後的公告，EDGAR 日期可能是次日。台灣使用者每天早上 11 點後跑 `scan`，當晚開盤前掛單，剛好趕上第一個開盤。
錯過就放棄：晚一天進場，扣停損後的優勢就不可靠了。

## 輸出

繁體中文，先講結論：

1. **一句話決定**：買、不買、續抱或賣，加上最關鍵的理由。
2. **執行表**（B 級才放）：股數、限價參考、買進日、停損、出場日、計畫虧損金額。
3. **依據**：占市值、公告前跌幅、原文連結，以及「B 級試行，20 日規則是事後發現」。
4. **下一個檢查點**：具體日期或價位。

使用者問「能賺多少」時，用**超額 +2.5%** 回答，並一起說勝率 56%、平均賺 12.9%、平均賠 9.0%、最差 5% 至少虧 16%。
用限價單。B 級常在市場急跌時一起出現，同時持有很多檔等於押同一個方向，建議最多 5 檔（這個數字是常識，沒有回測）。
沒給資金時先給評級，再問總資金，不要自己假設金額。結尾附一句「僅供研究，不構成投資建議」。
