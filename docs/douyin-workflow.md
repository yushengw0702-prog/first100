# 抖音链路工作流（2026-12-19 实测）

把「抖音视频评论采集 → opc-creator-agent 筛选 → coer 的 /leads 线索池」串成一条可重复执行的链路。
姊妹文档：[xiaohongshu-workflow.md](xiaohongshu-workflow.md)。执行记录：`D:\黑客松\opc-creator-agent-2026-12-19\data\douyin_scrape_report.md`、`data/douyin_raw_comments.jsonl`、`runs/douyin-real-20261219-llm-v2\`。

## 0. 一句话结论

**链路已跑通：** 关键词 `保温杯` → 打开 10 条视频（5 条有评论）→ 90 条评论（86 个 user_id，4 条回复，1 条空正文 → 89 条有效）→ 意愿闸门 44 → 真人 44 → 44 个用户（A 42 / B 2）。44 条已在 `tools/coer/server/data/leads_seed.json` 的 `platform=douyin`（`source_run="douyin-real-20261219-llm-v2"`）里，`/leads` 可按平台筛选。

## 1. 前置

- 或通过本项目前端扫码登录（推荐）：打开主网页顶部「抖音扫码登录」或 `/assets/douyin-login.html`，后台无头浏览器生成二维码在前端展示，抖音 App 扫码确认后会话保存到 `runs/douyin-profile/`，采集脚本默认目录即该目录，无需再手动操作浏览器。
- 已登录的 Edge 会话 + web-access CDP 代理（`http://localhost:3456`）；只新建自己的后台 tab，用完关闭。
- `opc-creator-agent` 依赖；`--mode llm` 走 ww 网关：`http://localhost:7863/v1`，用 `scripts/run_llm_via_ww.py` 的 `make_judge()` 适配（Responses API → chat.completions）。
- 采集只读公开视频评论页（无需登录也能看公开评论；本机 Edge 已登录）。

## 2. 工作流

### 1) 选视频

- 在抖音站内搜索关键词（本次 `保温杯`），收集视频链接：`https://www.douyin.com/video/{video_id}`。
- 本次共 10 条：`7710181404495551985` 3条、`7720061048346902267` 9条、`7720270078956293427` 0条、`7710220604309278003` 65条、`7704625881888722239` 11条、`7719739185976968042` 0条、`7719108943741694833` 0条、`7710452308216262129` 0条、`7720048142557653411` 0条、`7719319399484777081` 2条。
- **10 条里 5 条有评论、5 条 0 条**——0 条也记录，别只留成功项。

### 2) 打开视频

- CDP `navigate` 到 `https://www.douyin.com/video/{id}`；等 `location.href` 含该 id 且 `document.readyState === 'complete'`，再多等 ~1.2s 让评论区渲染。
- 评论区滚动容器：`.route-scroll-container`。

### 3) 采集评论

- 评论条目：`[data-e2e="comment-item"]`（主评 + 回复都在里面，DOM 中回复可能在父项内）。
- 每条从 DOM 取：
  | 字段 | 选择器 / 取法 |
  |---|---|
  | comment_id | `el.querySelector('[id^="tooltip_"]').id.replace('tooltip_','')` |
  | content | `.FduGc_lz` 的 innerText |
  | 昵称 | `a[href*="/user/"]` 的 innerText（取有文字的那个） |
  | user_key | 同一个 a 的 href：`.../user/{sec_uid}` → `split('/user/')[1].split('?')[0]` |
  | 时间 + IP | `.VAQA49VP` 的 innerText，按 `·` 切：`4周前` + `浙江` |
  | 点赞 | `.a2ls69qS span` 的 innerText |
  | nested | `el.parentElement.closest('[data-e2e="comment-item"]') !== null` |
- 滚动：`.route-scroll-container.scrollTop = scrollHeight` 并派发 `scroll`；每次等 ~1.8s 再读 DOM，最多 6 轮；**连续 2 轮数量不涨就停**。页面会虚拟化卸载旧评论——每轮把读到的评论按 `comment_id` 累加到 `seen`，不能只读最后 DOM。
- 全局按 `comment_id` 去重；记录 `video_url / video_title`。
- 原始字段（`data/douyin_raw_comments.jsonl`）：`nested, nickname, user_key, content, time_raw, ip, comment_id, likes, video_url, video_title`。

### 4) 转成 opc-creator-agent 输入 CSV

`data/douyin_real_comments.csv`（90 行）列：
`user_id, nickname, content, comment_time, source_url, ip_location, original_comment_id, video_title, is_reply, likes, comment_time_raw`

- `user_id` = **`user_key`（sec_uid）**，`user_id_type="sec_uid"` —— 抖音主页链接 `/user/{sec_uid}` 只认 sec_uid，**不是数字 uid**，两者不能混。
- `comment_time` = 绝对日期（如 `2026-11-21`），`comment_time_raw` = 原文本（`4周前`）；两者都带上。`time_filter` 也能直接解析 `4周前`。
- `is_reply` = `nested` 转 0/1；`likes` = 点赞数。

### 5) 运行筛选

```powershell
cd tools\opc-creator-agent
python -m opc_agent screen --input data\douyin_real_comments.csv `
  --out runs\douyin-real-20261219-llm-v2 `
  --today 2026-12-19 --mode llm --batch-size 50
```

- 通过 ww 网关时用 `scripts/run_llm_via_ww.py` 的 `make_judge()`（`model="global:deepseek-v4.1-flash"`、`base_url="http://localhost:7863/v1"`）。
- **规则版本 `2026-12-19.3`、权重版本 2**：新增「购买意愿」通道（`purchase_intent_score >= 70` 即可进主池，`intent_score` 取「痛点求助分」与「购买意愿分」较高者）；权重 `0.45/0.35/0.20 → 0.50/0.30/0.20`（意愿 0.45→0.50、真人 0.35→0.30、新鲜度 0.20 不变），分档阈值 A75/B60 未动。采集步骤已固化为 `scripts/collect_douyin_comments.py`（按本节选择器与滚动去重逻辑，输出筛选可用 CSV），通道逻辑已补入判定器与数据模型（`purchase_quote` 必须逐字接地）。
- 起因：v1 只有 `has_specific_pain + has_help_ask` 才算意愿，强购买意愿评论（「怎么买」「求链接」「我要这个」）intent_score=0 被漏；v1 只有 7 个用户（A4/B3），v2 44 个用户（A42/B2）。审计见 `runs/intent-audit-2026-12-19.md`。

### 6) 入 MVP（coer 的 /leads）

- `main_list.jsonl` 的 44 条 → `leads_seed.json`（`platform="douyin"`、`user_id_type="sec_uid"`、`sec_uid=user_id_raw=user_key`、`comment_id=original_comment_id`、`post_url/post_title/post_keyword`、`created_at=comment_date`、`digg_count=likes`、`intent_score/real_score/freshness_score/total_score=composite_score/tier/intent_gate/intent_gate_type/reason/source_run`）。
- `meta.runs` 已有 douyin run 的 funnel；`meta.funnel_all` 合计两平台。
- `cd tools/coer/server && npm run seed:leads -- --reset` 重播 SQLite（当前 99 条 = 抖音 44 + 小红书 55，A88 / B11）。

## 3. 实测结果（v2，最终）

| 阶段 | 数量 |
|---|---:|
| 原始评论 | 90 |
| 规范化有效（missing_content 1） | 89 |
| 时间过滤后 | 89 |
| 意愿闸门后（main 44 / backup 3 / drop 42） | 44 |
| 真人分后 | 44 |
| 按人去重后 | 44（A 42 / B 2 / C 0） |

（v1 调整前：89 → 闸门 7 → 真人 7 → 7 个用户，A4/B3 —— 这是没加购买意愿通道时的基线，不是最终值。）

## 4. 踩坑清单

1. **uid ≠ sec_uid**：`a[href*="/user/"]` 的路径段是 sec_uid，`user_id_type` 填 `sec_uid`；别用数字 uid，别合并两者。
2. **虚拟评论列表**：滚动会卸载旧 DOM；每轮立即累积 `comment_id` 去重（`seen`），滚动 6 轮、连续 2 轮不增就停。
3. 10 条视频有 5 条 0 评论 → 保留空项并在报告里写明；不要当抓取失败。
4. 空正文 1 条（「（空）」/纯表情）→ `missing_content`，有效 89。
5. 时间/属地在同一块 `.VAQA49VP`，按 `·` 分隔；`4周前` 等相对时间可由 time_filter 直接解析。
6. **筛选机制**：只认「痛点+求助」会漏购买意愿 → 增加「购买意愿」通道 + 权重 v2（见上）；不要只调权重不改闸门。
7. LLM 判定有随机性（同 prompt 不同温度可到 51 个、A47/B4）→ 固定 run 口径、人工复核 A 档，别直接扩量。
8. 公开评论 ≠ 同意营销；不自动私信，首次接触优先公开回复评论；单账号每日新触达 ≤ 15–20 人。

## 5. 复用检查表

- [ ] video_id 来自 `douyin.com/video/{id}`；视频号/主页链接都可能带 query，取 path 段
- [ ] `user_key` 是 sec_uid；`user_id_type=sec_uid`
- [ ] 滚动 6 轮、连续 2 轮不增才停；按 comment_id 全局去重
- [ ] 记录 `comment_items` 0 的视频；报告写清 10 条→5 条有评论
- [ ] `--today=2026-12-19`（相对时间都相对这一天）
- [ ] 筛选用 `2026-12-19.3` 规则 + weights version 2（购买意愿通道）
- [ ] 入 `leads_seed.json` 后 `npm run seed:leads -- --reset`；`/api/leads/stats` 的 by_platform 含 douyin
