# 小红书链路工作流（2026-12-19 实测）

把「小红书搜索 → 笔记评论采集 → opc-creator-agent 筛选 → coer 的 /leads 线索池」串成一条可重复执行的链路。
本文件是 2026-12-19「保温杯」实测后的经验固化；执行记录在 `D:\黑客松\xhs-link-test`（`raw/`、`xhs_comments.csv`、`runs/xiaohongshu-20261219-llm-cn-v3-xhsweights/`；v2 为共用权重基线）。姊妹文档：[douyin-workflow.md](douyin-workflow.md)。

## 0. 一句话结论

**链路已跑通：** 关键词 `保温杯` → 11 篇笔记 → 398 条评论 → 规范化 372 → 时间过滤 336 → 意愿闸门 60 → 按人 55 条（平台专属权重 0.45/0.25/0.30 下 A 46 / B 8 / C 1），已写入 `tools/coer/server/data/leads_seed.json` 的 `platform=xiaohongshu`，`npm run seed:leads -- --reset` 后 `/leads` 可按平台筛选。

## 1. 前置

- 一个已登录小红书的 Edge 会话，可经本机 web-access CDP 代理（`http://localhost:3456`）操作；只新建自己的后台 tab，用完关闭。
- `opc-creator-agent` 依赖（Python 3.12+，`openai>=3.74.1`）。
- LLM 模式走本机 ww 网关：`http://localhost:7863/v1`，用 `scripts/run_llm_via_ww.py` 的 `make_judge()` 适配（Responses API → chat.completions）。
  实测 `global:deepseek-v4.1-flash` 配额用尽（400 code 6004）时，可换 `cn:deepseek-v4.1-flash`（同一模型，另一配额池）。

## 2. 工作流

### 1) 搜索选帖

- 入口：`https://www.xiaohongshu.com/search_result?keyword=<URL编码关键词>&source=web_explore_feed`（页面会补 `type=51`）。
- 取搜索结果卡片：`document.querySelectorAll('section.note-item')`，**只点/取 `a.cover` 的 href**（形如 `/search_result/{note_id}?xsec_token=...&xsec_source=pc_search`）。
- 丢弃 `note_id` 非 24 位十六进制的广告卡（搜索结果里混有广告，`dataset.noteId` 可能是 uuid#timestamp）。
- 搜索结果列表是虚拟列表：DOM 固定 30 张卡，滚动会卸载旧卡。每滚一轮先把 `data-note-id` union 起来（实测首屏 30 → 滚 8 轮累计 157 个 ID），再决定要打开哪些。

### 2) 打开笔记

- 必须走带 `xsec_token` 的搜索链接（`/search_result/{note_id}?xsec_token=...` → 跳到 `/explore/{note_id}?xsec_token=...`）。
- **不要手拼 `/explore/{note_id}`**：缺 `xsec_token` 会 404「当前笔记暂时无法浏览，请打开小红书App扫码查看」（`error_code=300031`）。

### 3) 采集评论

- 评论区根：`#noteContainer .comment-item`；回复项带 `comment-item-sub` 类。
- 评论 id：元素 `id="comment-<24位hex>"`；昵称/用户 id：`a.name` 的文本与 `data-user-id`；正文：`.note-text`；时间：`.date` 的第一个 span 文本；IP 属地：`.location`；点赞：`.like .count`（文本为「赞」时=0）；回复数：`.reply .count`（「回复」时=0）。
- 子回复归属：`el.closest('.parent-comment').querySelector('.comment-item:not(.comment-item-sub)')` → 取其 `id` 为 `parent_comment_id`。
- 先点光 `#noteContainer .show-more`（文字「展开 N 条回复」/「展开更多回复」）：每轮 `.click()` 全部，等 ~0.9s，直到 `show-more` 数量为 0（实测一篇 82 条评论点了 11 次）。
- 再滚 `.note-scroller`：`scrollTop = scrollHeight` 并派发 `scroll` 事件。是否加载完看页面状态：`window.__INITIAL_STATE__.note.noteDetailMap[noteId].comments.hasMore`。实测一篇 63 → 82（到「共 82 条评论」）；但多篇大帖仍 `hasMore=true`（如 354 条只采到 25、530 条只采到 53）。
- **不要用「共 N 条评论」当已采数**：11 篇页面合计写 1243 条，实际 DOM 可采 398 条（32%）。报告中要同时写「页面显示」与「实际采集」。

### 4) 转成 opc-creator-agent 输入 CSV

必须列（其余上下文列随带）：

| opc 字段 | 小红书来源 |
|---|---|
| user_id | `a.name[data-user-id]`（24 位 hex，`user_id_type=xhs_user_id`） |
| nickname | `a.name` 文本 |
| content | `.note-text` 文本（空 = 图片评/已删评，会进 `00_invalid_input` 的 `missing_content`） |
| comment_time | `.date` 首 span（`3天前` / `11-17` / `昨天 23:08`） |
| source_url | 笔记 URL（带 xsec_token 的 `location.href`） |
| ip_location | `.location` |
| 附加上下文 | `original_comment_id`、`parent_comment_id`、`is_reply`、`likes`、`post_title`、`search_keyword`、`note_like/note_collect/note_comment` |

**时间格式坑：** 小红书会有「昨天 23:08」这类带时刻后缀的相对时间；`opc_agent/time_filter.py` 已补支持（`relative_raw` 去掉 ` HH:MM` 后按今天/昨天/前天/`N天前` 解析），并加测试。

### 5) 运行筛选（必须带平台专属权重）

```powershell
cd tools\opc-creator-agent
python -m opc_agent screen --input ..\..\xhs-link-test\xhs_comments.csv `
  --out ..\..\xhs-link-test\runs\xiaohongshu-20261219-llm-cn-v3-xhsweights `
  --platform xiaohongshu `
  --today 2026-12-19 --mode llm --batch-size 50
```

通过 ww 网关时调用 `scripts/run_llm_via_ww.py` 的 `make_judge()`（传入 `model="cn:deepseek-v4.1-flash"`、`base_url="http://localhost:7863/v1"`）。

#### 5.1 平台专属权重（不能与抖音共用）

抖音 v2（`config/weights.json`，0.50 / 0.30 / 0.20）的依据是抖音评论复核，**不能直接套到小红书**。小红书 55 条主清单的因子分布不同：

- `intent_score` 90/92 占 30/55（顶部效应，0.50 的边际区分度低）；
- `real_score` 70–75 占 46/55（SD 7.7，区分度低）；
- `freshness` SD 15.9（11–99，三因子最高，0.20 配权偏小）。

因此新增 `config/weights_xiaohongshu.json`（`--platform xiaohongshu` 会读它，默认 `weights.json` 仍归抖音）：
**0.45 × 意愿 + 0.25 × 真人 + 0.30 × 新鲜度**（tiers 仍 A75/B60；`version=1`）。
用同一批 LLM 结果重算（`--resume` 复用批次，不重调模型）：55 条，**A 46 / B 8 / C 1**（旧共用权重 A46 / B9 / C0）；5 条换档，Top20 还是同一批人，只是更偏重新鲜度。没有回复率数据前这只是合理初值，后续用 `feedback` 校准。

### 6) 入 MVP（coer 的 /leads）

- 取 `main_list.jsonl` 的 55 条，用 `row_index` 回连 `xhs_comments.csv` 的原始行，映射为 `leads_seed.json` 的 lead：
  `platform="xiaohongshu"`、`user_id_type="xhs_user_id"`、`user_id_raw=user_id`、`comment_id=original_comment_id`、`post_url/post_title/post_keyword`、`created_at=comment_date`、`digg_count=likes`、`intent_score/real_score/freshness_score→freshness/total_score=composite_score/tier/intent_gate=intent_gate_type/reason/source_run="xiaohongshu-20261219-llm-cn-v3-xhsweights"`。
  `pain_type=intent_gate_type`，`pain_evidence=purchase_quote or pain_quote`，`willing_to_pay=(intent_gate_type=="购买意愿")`，`pain_intensity/urgency` 按 intent_score（≥85→3/高，≥70→2/中，其余 1/低）。
- 在 `leads_seed.json` 的 `meta.runs` 追加该 run 的 funnel；`meta.funnel_all` = 两平台合计；`display_run` 用于总览文案。
- `cd tools/coer/server && npm run seed:leads -- --reset` 重播 SQLite（112→99 条：抖音 44 + 小红书 55）。
- `GET /api/leads/stats` 新增 `runs` 字段（每平台 run + funnel），`funnel` 现返回 `funnel_all`（全平台合计 488 → ... → 99）。

## 3. 实测结果（v3，平台专属权重）

| 阶段 | 数量 |
|---|---:|
| 原始评论 | 398 |
| 规范化有效（missing_content 26 条） | 372 |
| 时间过滤后（>90天 33、missing_time 3） | 336 |
| 意愿闸门后（main 60 / backup 8） | 60 |
| 真人分后 | 60 |
| 按人去重后 | 55（A 46 / B 8 / C 1） |

逐篇采集（页面 display 共 N 条 vs 实际）：
`6af87b1d` 26/26 · `6ac3499c` 22/42 · `6b1b5e3b` 9/9 · `6b01023e` 10/20 · `6a4c3eb5` 25/354 · `6af04591` 34/39 · `6ae7e8df` 82/82 · `6b0c1cce` 47/47 · `6971c104` 53/530 · `6af29000` 37/41 · `6afbbfb9` 53/53。

**复跑波动（必须写进结论）：** 修复 `昨天 23:08` 前首轮 main 68（A47/B21，after_time 335）；修复后共用权重的 v2 main 55（A46/B9，after_time 336）。同样输入因 LLM 无固定 temperature/seed、且 batch 划分变化而波动；**不要跨 run 比较，不要直接拿单次 A 档全量当名单**，必须人工复核，必要时多 run 取交集。

**权重对比：** 共用抖音权重 v2 → A46/B9/C0；平台专属权重 v3 → A46/B8/C1（同 55 人、5 条换档，Top20 仍同一批人，更偏重新鲜度）。

## 4. 踩坑清单

1. 缺 `xsec_token` 的 `/explore/{id}` 直接 404（300031）→ 只走 `a.cover` 的完整 href。
2. `section.note-item` 里有一个隐藏的 `<a href="/explore/{id}">`（`display:none`）**不能点**，要取 `a.cover`（href 带 xsec_token）。
3. 搜索页虚拟列表：DOM 永远 30 张卡 → 滚动时即时 union `dataset.noteId`。
4. 「共 N 条评论」≠ DOM 可采；以 `window.__INITIAL_STATE__.note.noteDetailMap[noteId].comments` 的 `list.length` / `hasMore` 为准。
5. 空正文 26 条（图片评/已删）→ normalize 的 `missing_content`；`missing_time` 3 条；「昨天 23:08」1 条曾 `unparseable_time`（已修）。
6. 评论 `user_id` 要取 `a.name` 的 `data-user-id`（不是昵称里数字）；`user_id_type` 用 `xhs_user_id`。
7. 搜索卡片混广告，`note_id` 非 24 位 hex 的跳过。
8. LLM 配额：`global:deepseek-v4.1-flash` 用尽（6004）→ 用 `cn:deepseek-v4.1-flash`。
9. **LLM 两次复跑差异大（68 vs 55）** → 固定一次 run 口径 + 人工复核，不要自动扩量。
10. **不能和抖音共用权重**：抖音 0.50/0.30/0.20 是抖音复核的产出；小红书 freshness SD 15.9、real 70–75 占 46/55，故用 `--platform xiaohongshu` 读 `config/weights_xiaohongshu.json`（0.45/0.25/0.30）。

## 5. 复用检查表

- [ ] 搜索 URL 编码了关键词，`section.note-item a.cover` 的 href 带 `xsec_token`
- [ ] 评论 `.comment-item` 总数 vs 页面「共 N 条评论」记录在报告里
- [ ] `show-more` 点到 0 后再滚 `.note-scroller`，检查 `comments.hasMore`
- [ ] CSV 的 `user_id, content, comment_time, source_url, ip_location` 列名能被 normalize 自动映射
- [ ] `--today` 用采集当天（否则相对时间解析会偏）
- [ ] `--platform xiaohongshu`（读专属权重 0.45/0.25/0.30；不要用默认抖音权重）
- [ ] `leads_seed.json` 里 `platform=xiaohongshu`、`source_run` 不混
- [ ] `npm run seed:leads -- --reset` 后 `/api/leads/stats` 的 `by_platform` 有 xiaohongshu；手工抽检 A 档 5 条
