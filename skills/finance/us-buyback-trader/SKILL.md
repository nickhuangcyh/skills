---
name: us-buyback-trader
description: >-
  Check US-listed share buybacks (美股庫藏股) against a backtest of SEC filings since 2017 and say why the
  announcement is not a reason to buy: scans EDGAR for new repurchase authorizations, accelerated repurchases (ASR)
  and tender offers, sizes each against market cap, explains tender offer terms and the 30% withholding risk for
  non-US holders, gives hold-or-sell discipline for an existing position, and keeps a paper-trade log. No buyback type
  passed its tests, so it gives no buy plans. Use it whenever the user mentions 美股庫藏股 or 美股買回, asks
  "今天有哪些美股庫藏股可以買", "AAPL 宣布買回能進場嗎", "要約收購要不要應賣", "buyback scan", "Dutch auction tender", "odd lot
  tender" or "ASR", even if they only give a US ticker (letters) and say 買回 or 庫藏股. Not for Taiwan-listed stocks
  or numeric codes such as 2330 (use tw-buyback-trader), not for stock picking with no buyback. If 庫藏股 comes with
  no market, code or company to tell from, ask 台股 or 美股 first.
compatibility: Needs Python 3.9+, curl and network access. Free sources only (SEC EDGAR, Yahoo Finance). SEC requires each user's own name and email.
---

# us-buyback-trader — 美股庫藏股查核

目標：告訴使用者公司宣布了什麼、規模多大，以及**為什麼這不構成買進理由**。

## 結論與證據

所有類型都是 **C 級，不給買進計畫、股數或目標價**：

| 事件 | 平均超額（扣成本、減同期樣本股） |
| --- | --- |
| 一般授權，抱 20 日 | +0.2%；沒看過的案件 −0.3% |
| ASR，抱 20 日 | −0.1% |
| 要約收購，截止前在市場賣出 | +1.4%，62 筆，區間 −0.9～+3.4，2023 年後為負 |
| 大跌後大額授權，抱 120 日 | −1.2% |
| 大跌後大額授權，抱 20 日 | 原樣本 +2.5%；**沒看過的案件 −0.75%，規則已撤下** |

說法要準確：這代表**找不到可靠的優勢**，不是「買了一定賠」。使用者說「可是買了有賺」時，說明那多半是大盤給的報酬。
使用者質疑、或提出新條件時，先讀 `references/evidence.md`。

## 第一次使用：SEC 身分

SEC 要求自動化程式附上使用者自己的名稱和 email。腳本依序讀 `SEC_USER_AGENT` 環境變數和
`~/.config/us-buyback-trader/sec_user_agent`；都沒有就停止並印出設定指令。

這時請使用者自己填，並說明只會送給 sec.gov。不要替他編一個、不要拿對話裡看到的 email 來用，也不要改用瀏覽器身分繞過。

## 腳本

`<skill>` 是本檔所在資料夾：

```bash
python3 <skill>/scripts/buyback.py scan                 # 近 5 天的公告，--days 可調
python3 <skill>/scripts/buyback.py check AAPL           # 單一公司近 120 天；舊案加 --days 1000
python3 <skill>/scripts/buyback.py hold AAPL --entry-price 200 --entry-date 2026-12-10 --shares 10
python3 <skill>/scripts/buyback.py log add AAPL --entry-price 200 --entry-date 2026-12-10 --shares 10 --paper
python3 <skill>/scripts/buyback.py log close AAPL --exit-price 215 --exit-date 2027-01-08
python3 <skill>/scripts/buyback.py log
```

共用參數：`--cost 0.5`（來回成本 %）、`--json`。腳本回報抓取失敗時照實說資料抓不到，不要說成「沒有庫藏股」，也不要用記憶補數字。
解析是自動的，引用某件公告的金額前先打開原文核對。

## 依問題選做法

**「今天有什麼可以買」** → 跑 `scan`，先說「沒有，買回公告不是買進理由」，再列 1–3 件規模最大的，各一行說明內容。
不要挑「比較好的幾檔」，也不要自己湊進出場價；那等於繞過回測給建議。

**「這檔宣布買回，能不能買」** → `check`，說明金額、占市值比例、公告前走勢和該類型的回測結果。
如果使用者有其他看好的理由，買回可以當背景資訊，但不該因此加碼。

**「我有這檔，要續抱還是賣」** → `hold`，需要成本和**美國交易日**的買進日期。它用固定紀律判斷：收盤跌 12% 隔日賣，或第 20 個交易日賣。
要說明這只用來限制損失，沒有證據能提高報酬；如果是因為其他理由持有，應該依那個理由決定。

**「要約要不要應賣」** → `check` 看價格區間與截止日，再讀原文的稅務段落和 odd lot 條件：
通常是所有帳戶合計不到 100 股，而且要全部應賣。最終價可能落在區間下緣，公司也可能修改或撤回要約。
非美國人應賣時，很多要約會按**總價款**預扣 30%，不是只扣獲利。已持有的人，在截止前於市場賣出通常較單純。
各人稅務身分不同，請使用者向券商確認。

**「加上某個條件會不會有效」** → 先查 `references/evidence.md`。沒測過的可以用 `scripts/backtest.py`（首次要下載約 1 小時，先告知），
但要提醒：條件試得越多，越容易碰巧找到漂亮的數字。這裡就發生過，所以新條件一定要拿沒用過的案件再測一次才算數。

**想自己試** → 建議用 `log add --paper` 記模擬單，累積 30 筆以上再看。

## 輸出

繁體中文，先講結論：

1. **一句話回答**，加上最關鍵的理由。
2. **公告事實**：類型、金額、占市值、日期、原文連結。
3. **依據**：該類型的回測結果，連同筆數或區間。
4. 要約才需要：截止日、價格區間、預扣稅提醒。

結尾附一句「僅供研究，不構成投資建議」。
