function candidateCount(d) {
  return d.leads.filter(
    (l) =>
      !l.key.startsWith("sample:") &&
      l.status !== "拒绝联系" &&
      l.eligibility !== "不符合",
  ).length;
}
function recruited(d) {
  return (
    d.recruit_started ??
    Boolean(d.browser || d.capture || d.discovery || d.leads?.length)
  );
}
function recipients(d) {
  if (
    !active(d) ||
    ["starting", "running"].includes(d.outreach?.state) ||
    !d.kit ||
    !recruited(d) ||
    d.browser?.state !== "done"
  )
    return [];
  const captured = d.leads.filter(
    (l) =>
      l.captured &&
      ["抖音", "小红书"].includes(l.platform) &&
      l.status !== "拒绝联系" &&
      l.eligibility !== "不符合",
  );
  if (captured.length < d.plan.count) return [];
  return captured
    .filter(
      (l) =>
        (!l.delivery || l.delivery === "未发送") &&
        ["待复核", "已复核"].includes(l.status),
    )
    .slice(0, d.plan.count);
}
function invitation(d) {
  const external =
    d.public?.startsWith("https://") &&
    !/localhost|127\.0\.0\.1|\[::1\]/.test(d.public);
  return external ? d.kit.dm.trim().replace(/\s+/g," ") + " 体验链接 " + link(d) : d.kit.dm.trim();
}
const omitted = new Set(),
  manuallySelected = new Set();
function included(d, l) {
  return d.outreach
    ? manuallySelected.has(d.id + ":" + l.key)
    : !omitted.has(d.id + ":" + l.key);
}
function stageAction(d, tab) {
  if (!active(d)) return "";
  if (tab === 1 && !recruited(d)) {
    const ready =
      d.promos &&
      d.kit?.dm &&
      !d.jobs.length &&
      !["promo", "media"].includes(d.failed?.kind);
    return btn("start-recruit", "开始招募", "primary", ready ? "" : "disabled");
  }
  if (tab === 2 && recipients(d).length)
    return btn(
      "start-outreach",
      "开始建联",
      "primary",
      d.public_pending || d.jobs.length || !recipients(d).some((l) => included(d, l))
        ? "disabled"
        : "",
    );
  return "";
}
function contactPanel(d) {
  const o = d.outreach;
  const report = o
    ? "<article><h3>建联进度 · 完整邀请 " +
      o.sent +
      " / " +
      o.keys.length +
      "</h3><p>" +
      esc(
        o.note ||
          (["running", "starting"].includes(o.state)
            ? "页问正在逐人核对会话，请勿重复发送。"
            : "已停止发送，请查看名单中的逐人回执。"),
      ) +
      "</p></article>"
    : "";
  const rows = recipients(d);
  if (!rows.length) return report;
  return (
    report +
    '<article class="invite-preview"><h3>待发送邀请 · 已选 <span id="chosen">' +
    rows.filter((l) => included(d, l)).length +
    "</span> 位</h3>" +
    '<div class="row tools">' +
    btn("select-none", "清空选择", "soft") +
    btn("select-all", "全选", "soft") +
    btn("jump", "查看名单 ↑", "soft push") +
    '</div><div class="wb-review">' +
    rows.map(l =>
      `<label><input type="checkbox" data-review-key="${esc(l.key)}" ${included(d,l) ? "checked" : ""}>${esc(l.platform + " · " + l.name)}</label>`
    ).join("") +
    "</div>" +
    "<p>" +
    esc(invitation(d)) +
    "</p>" +
    (d.public_pending
      ? "<small>正在连接公网体验入口。链接就绪后，请核对邀请再开始建联。</small>"
      : invitation(d) === d.kit.dm.trim()
      ? "<small>尚未配置公网体验地址，邀请只发文案，不附本机链接。</small>"
      : "") +
    "<small>尚未发送。点击「开始建联」后，页问会用登录账号向勾选的用户逐一发送私信。平台不支持时会跳过。</small>" +
    '<button type="button" data-wb-scroll="wb-top" class="soft">返回顶部 ↑</button></article>'
  );
}
function suggestedWords(d, p) {
  if (d.browser?.words) return d.browser.words.join("，");
  const used = new Set((d.prior_browser?.rounds || []).map((r) => r.word));
  if (used.size)
    return (
      p.keywords
        .split(/[,，、]/)
        .filter((w) => !used.has(w))
        .join("，") || p.keywords
    );
  return d.capture?.keywords.slice(0, 3).join("，") || p.keywords;
}
function priorCandidates(d) {
  if (!d.prior_candidates?.length) return "";
  return (
    '<details class="imports"><summary>关联较弱的历史线索 · ' +
    d.prior_candidates.length +
    " 位（不计入候选）</summary>" +
    d.prior_candidates
      .map(
        (l) =>
          "<p>" +
          esc(l.platform) +
          " · " +
          esc(l.name) +
          '　<a target="_blank" rel="noreferrer" href="' +
          href(l.url) +
          '">原帖 ↗</a></p><small>' +
          esc(l.text) +
          "</small>",
      )
      .join("") +
    "</details>"
  );
}
// The extension reports directly to the local task. Manual import is a separate fallback.
function capturePanel(d, p) {
  const c = d.capture;
  const busy = Boolean(d.jobs.length) || browserRunning(d);
  const b = d.browser;
  const label = browserRunning(d)
    ? "页问正在后台执行，进度自动同步"
    : b?.state === "done"
      ? "页问检索已结束"
      : "使用页问的登录状态检索公开评论";
  const qualified = d.leads.filter(
    (l) =>
      l.captured && l.eligibility === "已确认符合" && l.status === "已回复",
  ).length;
  return (
    '<article class="capture"><h3>小红书与抖音 · 浏览器评论</h3>' +
    "<small>" +
    esc(label) +
    "</small>" +
    (b ? "<p>" + esc(browserNote(d)) + "</p>" : "") +
    (b?.adaptive ? roundPanel(b, p) : "") +
    (c
      ? "<strong>本任务已积累 " +
        d.leads.filter(
          (l) =>
            l.captured && l.status !== "拒绝联系" && l.eligibility !== "不符合",
        ).length +
        " 位评论候选 · 已确认符合 " +
        qualified +
        " / " +
        p.count +
        " 位</strong><br>"
      : "") +
    (c
      ? "<small>" +
        (b && c.run !== b.id ? "上次结果 · " : "") +
        (c.source === "browser" ? "自动采集 · " : "导入批次 · ") +
        esc(c.at) +
        "　" +
        esc(c.keywords.join("、")) +
        '</small><div class="channels">' +
        Object.entries(c.channels)
          .map(
            ([platform, s]) =>
              "<div><b>" +
              esc(platform) +
              "</b><small>" +
              s.posts +
              " 个作品 · " +
              s.seen +
              " 条评论 · " +
              s.valid +
              " 条有效文本</small><span>" +
              s.matched +
              " 位入选</span></div>",
          )
          .join("") +
        "</div><strong>该批入选 " +
        c.keys.length +
        " 位 · 新增 " +
        c.new +
        " 位</strong><p>有效文本涉及 " +
        c.accounts +
        " 个平台账号，" +
        c.matched +
        " 个有可核对的相关评论。跨平台可能同人，评论日期不代表使用日期。</p>" +
        (c.keys.length || browserRunning(d)
          ? ""
          : "<p>本批未找到足够证据。可换一个品类词，或搜索同类产品的使用体验和测评。</p>") +
        sourceMix(d) +
        "<small>须本人确认　" +
        esc(p.audience) +
        "<br>排除　" +
        esc(p.exclude) +
        "</small>"
      : "") +
    captureHistory(d) +
    priorCandidates(d) +
    (active(d) &&
    (!b?.adaptive ||
      d.leads.filter(
        (l) =>
          l.captured && l.status !== "拒绝联系" && l.eligibility !== "不符合",
      ).length < p.count)
      ? (browserRunning(d)
          ? ""
          : '<div class="row searchline"><input aria-label="双平台检索词" id="browser-word" maxlength="100" value="' +
            esc(suggestedWords(d, p)) +
            '">' +
            btn("browser", "继续补检", "primary", busy ? "disabled" : "") +
            "</div><small>每次最多 6 轮，按结果自动换词。达到人数后停止，不会自动发私信。</small>") +
        '<details id="bridge-setup" class="imports"><summary>手动导入采集批次</summary>' +
        "<p>在已登录两个平台的 Chromium 浏览器中加载项目下的 browser-connector 文件夹，刷新本页。仅在点击开始招募后，连接器才会读取作品与评论。</p>" +
        "<small>也可粘贴采集器返回的 JSON 数组。筛选时作品标题和评论正文发送给 DeepSeek，主页与昵称仅在本地关联。</small>" +
        '<textarea aria-label="评论采集批次" id="capture-data" rows="3" placeholder="粘贴浏览器采集的 JSON 数组"></textarea>' +
        btn("capture", "核对原话并筛选", "primary", busy ? "disabled" : "") +
        "</details>"
      : "") +
    "</article>"
  );
}

async function importCapture() {
  let posts;
  try {
    posts = JSON.parse($("#capture-data").value);
  } catch {
    throw Error("请粘贴完整的 JSON 评论数组");
  }
  await act("capture", { posts });
}

function browserRunning(d) {
  const b = d.browser;
  return (
    b &&
    ["starting", "running"].includes(b.state) &&
    Date.now() - b.stamp * 1000 < (b.state === "starting" ? 45000 : 180000)
  );
}
function browserNote(d) {
  const b = d.browser;
  if (["starting", "running"].includes(b.state) && !browserRunning(d))
    return "未收到连接器响应，请确认登录、刷新后重新检索。";
  return b.note;
}
function captureHistory(d) {
  if (!d.capture_history?.length) return "";
  return (
    '<details class="imports"><summary>历史评论筛选 · ' +
    d.capture_history.length +
    " 批</summary>" +
    d.capture_history
      .slice()
      .reverse()
      .map(
        (c) =>
          "<p>" +
          esc(c.at) +
          " · " +
          (c.source === "browser" ? "自动采集" : "导入批次") +
          " · " +
          esc(c.keywords.join("、")) +
          "</p><small>" +
          Object.entries(c.channels)
            .map(([k, s]) => esc(k) + " " + s.seen + " 条评论")
            .join("　") +
          " · " +
          c.keys.length +
          " 位入选</small>",
      )
      .join("") +
    "</details>"
  );
}

function sourceMix(d) {
  if (!d.capture.keys.length) return "";
  const counts = new Map();
  for (const l of d.leads) {
    if (d.capture.keys.includes(l.key) && l.post) {
      const k = l.keyword + " · " + l.post.split("\n")[0].slice(0, 28);
      counts.set(l.url, {
        label: k,
        count: (counts.get(l.url)?.count || 0) + 1,
      });
    }
  }
  return (
    '<details class="imports"><summary>入选来源 · ' +
    counts.size +
    " 个作品</summary>" +
    [...counts.values()]
      .map(
        ({ label: k, count: n }) =>
          "<small>" + esc(k) + "　" + n + " 位</small>",
      )
      .join("") +
    "</details>"
  );
}
function eligibilityInfo(l, i, d) {
  if (!l.captured || l.status === "拒绝联系") return "";
  const source =
    l.platform === "小红书"
      ? ' <a target="_blank" rel="noreferrer" href="https://www.xiaohongshu.com/search_result?keyword=' +
        encodeURIComponent(l.post.slice(0, 32)) +
        '">按标题查找 ↗</a>'
      : "";
  const summary = l.eligibility || "待本人核验";
  return (
    "<small>" +
    esc(l.post) +
    " · 采集于 " +
    esc(l.captured) +
    source +
    "</small>" +
    '<details class="imports"><summary>入组资格 · ' +
    esc(summary) +
    "</summary><small>受访者须符合　" +
    esc(d.plan.audience) +
    "<br>排除　" +
    esc(d.plan.exclude) +
    "</small>" +
    (active(d) && l.status === "已回复"
      ? '<p>根据本人回复记录结果。没有明确答复的条件保持待核验。</p><div class="row tools">' +
        btn("qualify:" + i, "全部条件已确认", "soft") +
        btn("disqualify:" + i, "不符合", "soft") +
        btn("unverify:" + i, "待核验", "soft") +
        "</div>"
      : "<small>在跟进状态中记录「已回复」后，可根据对方答复登记资格。</small>") +
    "</details>"
  );
}

function roundPanel(b, p) {
  return (
    '<div class="channels"><strong>自动招募 · ' +
    b.count +
    " / " +
    p.count +
    " 位相关候选</strong>" +
    b.rounds
      .map(
        (r, i) =>
          "<div><b>第 " +
          (i + 1) +
          " 轮</b><small>" +
          esc(r.word) +
          "　" +
          Object.entries(r.channels)
            .map(([name, c]) => esc(name) + " " + c.seen + " 条")
            .join(" · ") +
          "</small><span>新增 " +
          r.added +
          " 位</span></div>",
      )
      .join("") +
    "</div>"
  );
}
