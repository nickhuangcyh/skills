# 📈 Finance — 投資研究

投資研究與資料分析相關的 skills。

## 涵蓋範圍

- 財報與基本面分析
- 個股、產業研究報告
- 總體經濟數據整理
- 技術指標與回測
- 投資組合追蹤與再平衡

## Skills

| Skill | 說明 |
| --- | --- |
| [`us-buyback-trader`](us-buyback-trader) | 掃描 SEC EDGAR 的美股庫藏股，用 2017 年以來的回測說明為什麼不構成買進理由（沒有任何類型通過檢驗，所以不給買進計畫）；說明要約條款與非美國人 30% 預扣稅，並可記錄模擬單；附回測腳本 |
| [`tw-buyback-trader`](tw-buyback-trader) | 掃描公開資訊觀測站的台股庫藏股，用 957 件歷史案例回測過的規則評級，算出部位、停損與出場日，並以期望值而非勝率比較做法；附回測腳本 |

## 安裝

```bash
npx skills add nickhuangcyh/skills --skill <skill-name>
```

> ⚠️ **免責聲明**：本分類的 skills 僅供研究與學習用途，產出內容不構成任何投資建議。投資有風險，請自行判斷並承擔責任。
