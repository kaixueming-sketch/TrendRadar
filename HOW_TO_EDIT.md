# 🗞️ AI & 财经每日早中晚简报 · 快速修改指南

- **简报网页地址**：[https://kaishawn983.github.io/TrendRadar/](https://kaishawn983.github.io/TrendRadar/)
- **自动更新时间**：北京时间每天 **08:30 / 12:30 / 20:30**（自动抓取 + DeepSeek 整合 + 刷新网页）

---

## ⚡ 10 秒临时修改抓取内容

想临时加新话题、新公司、新关键词或新 RSS，直接点下面对应链接 → 点右上角 **铅笔图标（Edit）** → 改完点 **Commit changes** 保存即可：

| 想改什么 | 直达编辑入口 | 怎么改最快 |
|---|---|---|
| **临时追新话题（最推荐）** | [编辑 `config/search_queries.txt`](https://github.com/kaishawn983/TrendRadar/edit/main/config/search_queries.txt) | 拉到最底部空一行，写 `[主题名]` + 一句大白话（如 `英伟达最新财报动态`），DeepSeek 会自动全网搜最新结果 |
| **增删热榜关键词** | [编辑 `config/frequency_words.txt`](https://github.com/kaishawn983/TrendRadar/edit/main/config/frequency_words.txt) | 在 `[AI 与大模型]` 或 `[财经与市场]` 下面直接加一行词 |
| **增删 RSS 源 / 热榜平台 / 显示区块** | [编辑 `config/config.yaml`](https://github.com/kaishawn983/TrendRadar/edit/main/config/config.yaml) | 新增 RSS 源时，记得把它的 `id` 也加到 `display.standalone.rss_feeds` 里 |
| **调整 AI 整理口吻/结构** | [编辑 `config/ai_analysis_prompt.txt`](https://github.com/kaishawn983/TrendRadar/edit/main/config/ai_analysis_prompt.txt) | 修改提示词说明（保留底部 JSON 字段名不变） |

---

## 🔄 改完立刻刷新网页（不等定时）

1. 打开 [**Actions → Get Hot News**](https://github.com/kaishawn983/TrendRadar/actions/workflows/crawler.yml)
2. 点击右侧 **`Run workflow`** → 绿色 **`Run workflow`** 按钮
3. 等约 1–2 分钟跑完，刷新 [简报网页](https://kaishawn983.github.io/TrendRadar/) 即可看到最新一期。

---

## 🔑 首次使用 & 维护提示

1. **配置 DeepSeek API Key（只需一次）**：
   打开 [仓库 Secrets 设置](https://github.com/kaishawn983/TrendRadar/settings/secrets/actions) → 点 **`New repository secret`**：
   - **Name**：`AI_API_KEY`
   - **Secret**：填入你的 DeepSeek API Key（AI 整理和联网搜索会自动共用这一个 Key）
2. **关于 7 天 Check In**：
   TrendRadar 官方工作流自带每 7 天一次的防闲置检查；如果超过 7 天停跑了，去 Actions 里点一次 **`Check In`** → **`Run workflow`** 即可继续。
