# 💬 Social — 社群貼文

社群平台貼文寫作相關的 skills。每個 skill 都只根據該平台自己公開的說明，不採信網路上流傳的「演算法秘訣」。

## 涵蓋範圍

- Threads、X（Twitter）、Reddit 貼文健檢與改寫
- 從想法引導出貼文草稿（先問只有你知道的經驗與受眾）
- 能推進對話、被更多人看見的回覆與留言
- 主題標籤、社群／subreddit、發文時機與頻率建議
- 自我推廣的分寸與揭露（Reddit）

## Skills

| Skill | 說明 |
| --- | --- |
| [`threads-post-coach`](threads-post-coach) | 依 Meta 官方〈How to Make Your Posts Go Further on Threads〉（2026/12）說明的推薦機制：健檢並改寫草稿、從想法引導出貼文（先問只有你知道的經驗與受眾）、寫能推進對話的回覆（補充細節／親身經驗／不同觀點）；建議一個合適的主題標籤與社群，去掉會讓人略過、隱藏或靜音的寫法，不替你編造經驗 |
| [`x-post-coach`](x-post-coach) | 依 X 開源的 For You 排序程式（xai-org/x-algorithm，含正式權重）與 X 說明中心：回覆、引用、分享的權重遠高於按讚，「沒興趣」、靜音、封鎖、檢舉則重扣分。健檢改寫推文與 thread、寫回覆與引用貼文；檢查 280 字元上限（中文一字算 2）、連結與 hashtag、發文頻率；說清楚 X 的回覆不會被推薦給陌生人 |
| [`reddit-post-coach`](reddit-post-coach) | 依 Reddit 說明中心、Reddiquette、垃圾訊息與自我推廣規範，以及 Reddit Pro 官方〈organic playbook〉：先選對 subreddit、對照版規，下一個發出後無法修改的具體標題，把價值寫在貼文本身，誠實揭露自己的產品；即使你用中文溝通，也用該社群的語言（通常是英文）原生撰寫 |

## 安裝

```bash
npx skills add nickhuangcyh/skills --skill <skill-name>
```

> 💡 沒有任何寫法能保證觸及數字。Meta 自己說 "can't promise that any individual post will reach a particular number of people"，Reddit 的官方 playbook 也說 "timing, quality, relevance, and luck all matter"。這些 skill 做的是讓貼文更容易被對的人看到、也讓他們更想回應。
