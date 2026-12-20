const $ = (s) => document.querySelector(s),
  app = $("#app"),
  ic = pixels;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const states = {
  incomplete: "待补充",
  planning: "分析中",
  draft: "待确认",
  active: "收集中",
  paused: "已暂停",
  closed: "已结束",
};
// The first three steps prepare a study. Execution actions keep their existing
// 1-based IDs, shared with capture.js and report.js.
const workflow = [
  ["input", "用户输入"],
  ["product", "确认产品信息"],
  ["personas", "确认画像报告"],
  ["promos", "宣传素材"],
  ["recruit", "用户招募"],
  ["experience", "体验与访谈"],
  ["report", "研究报告"],
  ["memory", "知识库"],
];
const execution = workflow.slice(3);
const preparing = d => ["draft", "planning", "incomplete"].includes(d.status);
function taskStep(d, panel) {
  if (preparing(d)) return panel === "personas" && d.plan ? 3 : 2;
  if (panel === "plan") return 4;
  if (["example", "heatmap"].includes(panel)) return 7;
  const step = workflow.findIndex(([key]) => key === panel) + 1;
  return step || (d.status === "closed" || d.report ? 7 : d.results.length ? 6 : recruited(d) ? 5 : 4);
}
const wave = () =>
  '<svg width="28" height="24" viewBox="0 0 29 25" fill="currentColor">' +
  [1, 3, 5, 7, 5, 3, 3, 1]
    .map((n, i) =>
      Array.from(
        { length: n },
        (_, y) =>
          '<circle cx="' +
          (2 + 3.5 * i) +
          '" cy="' +
          (12.5 + (y - (n - 1) / 2) * 3.5) +
          '" r="1.4"/>',
      ).join(""),
    )
    .join("") +
  "</svg>";
const globe = () =>
  '<div class="r-globe" aria-hidden="true"><canvas></canvas>' +
  [0, 1, 2]
    .map(
      (i) =>
        '<div class="r-satellite r-sat' +
        i +
        '">' +
        recruitmentPortrait(i) +
        "</div>",
    )
    .join("") +
  "</div>";
const btn = (a, t, c = "", extra = "") =>
  '<button type="button" class="' +
  c +
  '" data-a="' +
  a +
  '" ' +
  extra +
  ">" +
  t +
  "</button>";
let timer,
  epoch = 0,
  menu = false,
  list = [],
  task,
  tab = 0,
  selected = [],
  parent = "",
  dirty = false,
  model = "",
  loading = false;
function toast(s) {
  clearTimeout(timer);
  $("#toast").hidden = false;
  $("#toast").textContent = s;
  timer = setTimeout(() => ($("#toast").hidden = true), 3800);
}
async function api(path, body) {
  const opts =
    body instanceof FormData
      ? { method: "POST", body }
      : body
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-First100-Action": "1" },
            body: JSON.stringify(body),
          }
        : {};
  const r = await fetch(path, opts);
  if (r.status === 401) {
    location.href = "/login.html?next=" + encodeURIComponent(location.pathname + location.hash);
    throw Error("请先登录");
  }
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : "操作未完成，请检查输入或重新尝试",
    );
  }
  return r.json();
}
function href(url) {
  try {
    const u = new URL(url);
    return ["http:", "https:"].includes(u.protocol) ? esc(u.href) : "";
  } catch {
    return "";
  }
}
function logo() {
  return '<div class="logo"><svg viewBox="0 0 32 32" width="30" height="30"><rect width="32" height="32" rx="5" fill="#151515"/><path d="M8 7H24M8 11V26M12 15H20" stroke="white" stroke-width="3.2" stroke-linecap="round" stroke-dasharray=".01 3.99"/><circle cx="24" cy="24" r="3" fill="#ffc700"/></svg>First100</div>';
}
const head = (d) => esc(d.plan?.name || d.title || "新验证任务");
function nav() {
  return (
    '<aside class="' +
    (menu ? "open" : "") +
    '"><div class="brand">' +
    btn("home", logo()) +
    btn("menu", ic("panelClose", 18), "icon", 'title="切换侧栏"') +
    "</div>" +
    btn("home", ic("add") + "新建任务", "new") +
    btn("tasks", ic("work", 18) + "全部任务", "navitem") +
    btn("memory", ic("form", 18) + "产品知识库", "navitem") +
    '<small class="recent">最近任务</small><div class="recents">' +
    (list
      .map((d) =>
        btn(
          "t:" + d.id,
          '<i class="' + d.status + '"></i><span>' + head(d) + "</span>",
          "navitem",
        ),
      )
      .join("") || "<small>创建后会保存在这里</small>") +
    '</div><div class="bottom">' +
    wave() +
    "<div>First100 Agent<small>" +
    esc(model) +
    "</small></div></div></aside>"
  );
}
function startPage(view) {
  const source = list.find((x) => x.id === parent);
  if(view==="home"){
    recruitment.mount(source);
    if(location.hash==="#home/flow") recruitment.example();
    return;
  }
  const all =
    view === "memory" ? list.filter((d) => d.report || d.decision) : list;
  const home =
      '<section class="catalog"><h1>' +
      (view === "memory" ? "产品知识库" : "全部任务") +
      '</h1><input class="search" placeholder="搜索产品、假设或研究结论" aria-label="搜索" id="search">' +
      (all
        .map(
          (d) =>
            '<article data-search="' +
            esc(JSON.stringify(d)) +
            '"><div class="row"><h3>' +
            head(d) +
            "</h3><small>" +
            esc(d.plan?.version || d.version) +
            " · " +
            (active(d) && !recruited(d) ? "待招募" : states[d.status]) +
            " · " +
            d.n +
            " 份反馈</small>" +
            btn("t:" + d.id, ic("next"), "push", 'aria-label="打开任务"') +
            "</div><p>" +
            esc(d.report?.title || d.plan?.goal || "正在分析") +
            "</p>" +
            (view === "memory"
              ? "<p>" +
                esc(d.decision || d.report?.decision) +
                "</p>" +
                btn("again:" + d.id, "基于本轮复测", "soft")
              : "") +
            "</article>",
        )
        .join("") ||
        empty(
          view === "memory"
            ? "完成第一轮后，证据与迭代决策会出现在这里。"
            : "还没有验证任务。",
          "home",
          "新建任务",
        )) +
      "</section>";
  app.innerHTML =
    '<div class="shell landing">' +
    nav() +
    '<main class="dots"><div class="mini">' +
    btn("menu", ic("more"), "icon") +
    logo() +
    "</div>" +
    home +
    "</main></div>";
  if ($("#search"))
    $("#search").oninput = (e) =>
      document
        .querySelectorAll("article")
        .forEach(
          (el) =>
            (el.hidden = !el.dataset.search
              .toLowerCase()
              .includes(e.target.value.toLowerCase())),
        );
}
function empty(msg, a, t) {
  return (
    '<div class="empty">' +
    ic("focus", 32) +
    "<p>" +
    esc(msg) +
    "</p>" +
    (a ? btn(a, t, "primary") : "") +
    "</div>"
  );
}
function go(dest) {
  menu = false;
  if (location.hash === "#" + dest) route();
  else location.hash = dest;
}
async function route() {
  const seq = ++epoch;
  recruitment.leave();
  tab = 0;
  const [view, id, panel] = location.hash.slice(1).split("/");
  selected = [];
  dirty = false;
  task = null;
  parent = view === "again" ? id : "";
  const catalog = await api("/api/tasks");
  if (epoch !== seq) return;
  list = catalog.tasks;
  model = catalog.model;
  if (view !== "task")
    return startPage(["tasks", "memory"].includes(view) ? view : "home");
  const d = await api("/api/tasks/" + id);
  if (epoch !== seq) return;
  task = d;
  const step = taskStep(d, panel);
  if (panel === "plan" || (preparing(d) && panel && panel !== workflow[step - 1][0]))
    history.replaceState(null, "", "#task/" + id + "/" + workflow[step - 1][0]);
  tab = step > 3 ? step - 3 : 0;
  recruitment.mount(null, step);
  if (tab) refresh(true);
  if (panel === "heatmap") $("#rp-replay")?.scrollIntoView();
}

const names = {
  name: "产品名称",
  version: "产品版本",
  url: "体验网址",
  goal: "本轮要回答的问题",
  value: "产品价值",
  path: "核心路径",
  audience: "目标用户",
  exclude: "排除条件",
  hypotheses: "待验证假设",
  task: "发给参与者的体验任务",
  questions: "访谈提纲",
  criteria: "证据标准与停止条件",
  channel: "招募渠道",
  keywords: "场景关键词",
  count: "测试人数",
  reward: "每人激励（元）",
  budget: "总预算（元）",
};
function refresh(reset = false) {
  recruitment.update();
  if (!tab || !$("#pane")) return;
  const d = task, p = d.plan;
  if (dirty && !reset) return;
  const pane = $("#pane"),
    top = pane.scrollTop;
  let control = ["active", "paused"].includes(d.status)
    ? btn(
        d.status === "paused" ? "resume" : "pause",
        d.status === "paused" ? "继续收集" : "暂停",
        "soft",
      ) + btn("finish", "结束本轮", "soft")
    : "";
  const playing = !reset && tab === 1 &&
    Array.from(pane.querySelectorAll(".promo-grid video")).find(v => !v.paused);
  const playback = playing && [playing.src, playing.currentTime, playing.volume, playing.muted];
  const reportOpen = tab === 4 && p;
  const expandedLeads = new Set(!reset && tab===2 ?
    [...pane.querySelectorAll("details[data-lead][open]")].map(el=>el.dataset.lead) : []);
  const selectedFinding = !reset && reportOpen ? [...pane.querySelectorAll(".rp-finding")].findIndex(x => x.getAttribute("aria-pressed")==="true") : -1;
  const opened = !reset && reportOpen ? [...pane.querySelectorAll("details[open]")].map(x=>x.id) : [];
  pane.onscroll = null;
  const markup =
    '<div class="paper' + (reportOpen ? ' report-paper' : '') + '"><div class="row meta"><strong>' +
    head(d) +
    '</strong><span><i class="' +
    d.status +
    '"></i>' +
    (active(d) && !recruited(d) ? "待招募" : states[d.status]) +
    '</span><div class="push row">' +
    (reportOpen && isExample() ? "" : control + stageAction(d, tab)) +
    "</div></div>" +
    (reportOpen ? report(d) : '<div class="row heading"><h1>' +
        execution[tab - 1][1] +
        "</h1><small>" +
        esc(p.version) +
        (tab === 2 ? "　候选 " + candidateCount(d) + " / " + p.count : "") +
        "　体验回传 " +
        d.results.length +
        " / " +
        p.count +
        " 人</small></div>" +
        [media, recruit, experience, report, memory][tab - 1](d, p)
    ) +
    "</div>";
  if (reset || tab !== 1 || !updateAroundPreview(pane, markup)) pane.innerHTML = markup;
  if (tab===1 || tab===2) mountWorkbench(d, expandedLeads);
  if (playback) {
    const v = Array.from(pane.querySelectorAll(".promo-grid video")).find(el => el.src === playback[0]);
    if (v) {
      [,v.currentTime,v.volume,v.muted] = playback;
      v.play().catch(() => {});
    }
  }
  if (reportOpen) {
    opened.forEach(id => { if (document.getElementById(id)) document.getElementById(id).open = true; });
    if (selectedFinding > 0 && selectedFinding < pane.querySelectorAll(".rp-finding").length) showFinding(selectedFinding,false);
    mountReport(d,pane);
  }
  pane.scrollTop = reset ? 0 : top;
}
const link = (d) =>
  d.public ? d.public + "/i/" + d.token : location.origin + "/participant.html#" + d.token;
const active = (d) => d.status === "active";
function entry(d) {
  if (active(d) && d.public_pending)
    return "<h3>体验链接</h3><p>正在连接公网体验入口，就绪后会自动显示链接。</p>";
  return (
    "<h3>" +
    ic("link") +
    " 体验链接</h3>" +
    (active(d)
      ? '<div class="row entry"><input readonly value="' +
        esc(link(d)) +
        '">' +
        btn("copy:link", "复制链接", "primary") +
        '<a target="_blank" href="' +
        esc(link(d)) +
        '">打开体验页 ↗</a><a target="_blank" href="/participant.html?preview=1#' +
        esc(d.token) +
        '">预览（不计样本）↗</a></div><small>' +
        (d.public ? "使用独立受访入口。" : "本机地址仅供这台设备使用。") +
        "提交后会计入真实样本。</small>"
      : "<p>当前已停止接收反馈。</p>")
  );
}
function gallery(d, preview = false) {
  const group = d.promos;
  const base = "/files/" + d.id + "/";
  const root = group && base + "promos/" + group.batch + "/";
  const rendering = d.jobs.some(job => job.kind === "promo" || job.kind === "media" && !group);
  const changed = group && Object.entries(d.promo_product || {}).some(([k,v]) => d.plan[k] !== v);
  let html = '<div class="row promo-head"><strong>产品宣传片</strong><small>3 条 × 15 秒 · 竖版 3:4 · 含配乐</small>' +
    (!preview && !d.jobs.length && (active(d) || d.status === "draft")
      ? (group?.recording && !changed
          ? btn("recut","用原录屏重剪","soft push")+btn("promo","重新录制","soft")
          : btn("promo", group ? "重新生成三条" : "生成三条宣传片", "soft push")) : "") + "</div>";
  if (rendering) html += (d.jobs.some(job=>job.recut) ? "<p>正在用原录屏重剪…" : "<p>Agent 正在准备录屏和剪辑…") + (group ? "完成前仍可查看上一版。" : "") + "</p>";
  else if (changed) html += "<p>产品资料已修改，当前显示的是上一版宣传片。</p>";
  else if (d.failed?.kind === "promo") html += "<p>本次制作中断，请重新生成。</p>";
  if (group) {
    html += group.recording
      ? `<div class="recording-source row"><span>● 网页实录 · ${group.clips} 个片段</span><small>${esc(group.recording)}</small><a class="push" download href="${root}capture.mp4">下载录屏 ↓</a></div>`
      : '<small class="recording-source">截图或文字动效 · 未使用网页录屏</small>';
    html += '<div class="promo-grid">' + group.films.map((film, i) => {
      const file = root + film.stem;
      return `<section>
        <div class="promo-player">
          <video playsinline preload="metadata" aria-label="${esc(film.title)}" poster="${file}.jpg" src="${file}.mp4"></video>
          <button type="button" aria-label="播放${esc(film.title)}" data-play>
            <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path d="M5 3L17 10L5 17Z" fill="currentColor"/></svg>
          </button>
        </div>
        <div class="row"><strong><b>0${i+1}</b> ${esc(film.title)}</strong>${preview ? "" : `<button type="button" class="push" data-large aria-label="放大预览${esc(film.title)}">放大 ↗</button>`}</div>
        <p>${esc(film.hook)}</p>
        <div class="row"><a download href="${file}.mp4">MP4 ↓</a><a download href="${file}.srt">字幕 ↓</a><a download href="${file}.jpg">封面 ↓</a></div>
      </section>`;
    }).join("") + (preview || !group.films.length ? "" : posterCard(d,root)) + '</div>' +
      `<div class="row promo-export"><a class="primary" download href="${root}videos.zip">下载全部成片 ↓</a><a download href="${root}project.zip">可编辑工程 ↓</a></div>`;
  }
  if (d.video) html += `<details ${group ? "" : "open"}><summary>原版体验邀请视频</summary>
    <div class="film"><video controls playsinline preload="metadata" src="${base}video.mp4#t=1"></video>
    <div><a download href="${base}video.mp4">下载 MP4 ↓</a>　<a download href="${base}video.srt">字幕 ↓</a></div></div></details>`;
  return html;
}
document.addEventListener("click", e => {
  const play = e.target.closest("[data-play]");
  if (!play) return;
  const video = play.previousElementSibling;
  video.play().catch(() => {
    video.controls = true;
    toast("请使用播放控件重试");
  });
});
document.addEventListener("play", e => {
  if (!e.target.closest(".promo-grid,.film")) return;
  e.target.controls = true;
  document.querySelectorAll(".promo-grid video,.film video").forEach(v => {
    if (v !== e.target) v.pause();
  });
}, true);
document.addEventListener("ended", e => {
  if (e.target.closest(".promo-grid")) {
    e.target.controls = false;
    e.target.load();
  }
}, true);
function recruitSources(d, p) {
  return (
    (d.strategy
      ? "<article><h3>招募调整建议</h3><p>" +
        esc(d.strategy.finding) +
        "</p><p>" +
        esc(d.strategy.next) +
        "</p><blockquote>" +
        esc(d.strategy.dm) +
        "</blockquote>" +
        (active(d) ? btn("adopt", "采用新版邀请", "primary") : "") +
        "</article>"
      : "") +
    capturePanel(d,p) +
    (d.capture ? '<details class="imports"><summary>查看独立公开检索与文件导入</summary>' : "") +
    "<article><h3>寻找 " +
    esc(p.audience) +
    "</h3><p>" +
    esc(p.channel) +
    '</p><h3>独立公开检索 · 不使用登录账号</h3><div class="row searchline"><input id="words" aria-label="检索关键词" maxlength="90" value="' +
    esc(d.discovery?.keywords.join("，") || p.keywords) +
    '">' +
    (active(d)
      ? btn(
          "discover",
          ic("focus") +
            (d.jobs.some((j) => j.kind === "discover")
              ? "检索中…"
              : "搜索候选人"),
          "primary",
          d.jobs.length ? "disabled" : "",
        )
      : "") +
    "</div><small>最多 3 个关键词，用逗号分开。仅检索公开内容，不会自动联系。</small>" +
    (d.discovery
      ? '<div class="channels">' +
        Object.entries(d.discovery.channels)
          .map(
            ([name, c]) =>
              "<div><b>" +
              esc(name) +
              (name === "B站" && !p.channel.includes("B站") ? " · 补充" : "") +
              "</b><small>" +
              esc(c.note) +
              "</small><span>" +
              (c.seen
                ? c.seen + " 个账号 · " + c.matched + " 人初筛匹配"
                : "—") +
              "</span></div>",
          )
          .join("") +
        "</div><small>" +
        esc(d.discovery.at) +
        (d.discovery.done
          ? "　本次新增 " + d.discovery.new + " 人"
          : "　结果陆续返回") +
        "</small>"
      : "<small>独立公开检索仅作补充，默认使用页问检索抖音和小红书。</small>") +
    (d.search_history?.length
      ? '<details class="imports"><summary>历史检索 · ' +
        d.search_history.length +
        "</summary>" +
        d.search_history
          .slice()
          .reverse()
          .map(
            (s) =>
              "<p>" +
              esc(s.at) +
              "　" +
              esc(s.keywords.join("、")) +
              " · 新增 " +
              s.new +
              " 人</p><small>" +
              Object.entries(s.channels)
                .map(
                  ([k, c]) =>
                    esc(k) + " " + (c.seen ? c.matched + " 人" : esc(c.note)),
                )
                .join("　") +
              "</small>",
          )
          .join("") +
        "</details>"
      : "") +
    '<details class="imports"><summary>导入评论或试用历史样例</summary><small>评论文件需包含用户 ID、评论内容和评论时间。仓库样例仅涉及保温杯。</small>' +
    (active(d)
      ? '<div class="row tools"><select id="platform" aria-label="评论来源"><option value="xiaohongshu">小红书</option><option value="douyin">抖音</option></select><input id="comments" type="file" accept=".csv,.tsv,.json,.jsonl" hidden>' +
        btn("import", "导入评论", "primary") +
        btn("coer", "匹配仓库样例（99 条）", "soft") +
        "</div>"
      : "") +
    "</details></article>" + (d.capture ? "</details>" : "")
  );
}
function candidateEvidence(d,l,i) {
  return (
          '<article><div class="row"><b>' +
          (d.capture?.keys.includes(l.key) ? "本轮 " + (d.capture.keys.indexOf(l.key)+1) + "　" : "") +
          (l.platform ? esc(l.platform) + " · " + esc(l.kind) + "　" : "") +
          (l.key.startsWith("sample:") ? "样例 · " : "") +
          esc(l.tier) +
          "　" +
          esc(l.name) +
          "</b><small>" +
          l.score +
          " 分</small>" +
          (href(l.profile)
            ? '<a target="_blank" rel="noreferrer" href="' +
              href(l.profile) +
              '">主页 ↗</a>'
            : "") +
          (href(l.url)
            ? '<a target="_blank" rel="noreferrer" href="' +
              href(l.url) +
              '">原帖 ↗</a>'
            : "") +
          "</div>" +
          (l.delivery ? "<p>" + esc(l.delivery) + "　" + esc(l.delivery_note) + "</p>" : "") +
          eligibilityInfo(l,i,d) +
          (l.keyword
            ? "<small>检索词　" +
              esc(l.keyword) +
              "　" +
              esc(l.date) +
              "</small>"
            : "") +
          "<p>“" +
          (l.quote && l.text.includes(l.quote)
            ? esc(l.text.slice(0, l.text.indexOf(l.quote))) +
              "<mark>" +
              esc(l.quote) +
              "</mark>" +
              esc(l.text.slice(l.text.indexOf(l.quote) + l.quote.length))
            : esc(l.text)) +
          "”</p><small>" +
          (l.captured ? "模型初评 · " : "") + esc(l.reason) +
          '</small><div class="row tools">' +
          (active(d) && l.status !== "拒绝联系"
            ? '<select aria-label="跟进状态" data-key="' +
              i +
              '">' +
              ["待复核", "已复核", "已邀请", "已回复", "拒绝联系"]
                .map(
                  (x) =>
                    "<option " +
                    (x === l.status ? "selected" : "") +
                    (x === "待复核" ? " disabled" : "") +
                    ">" +
                    x +
                    "</option>",
                )
                .join("") +
              "</select>" +
              (l.status === "已复核" && d.kit
                ? btn("copy:dm", "复制邀请", "soft")
                : "")
            : esc(l.status)) +
          "</div></article>"
  );
}

function records(d, anonymized = false) {
  return d.results
    .map(
      (r) =>
        '<details id="' +
        r.id +
        '"><summary>' +
        r.id +
        "　" +
        r.outcome +
        "　" +
        r.seconds +
        " 秒　" +
        esc(r.at) +
        "</summary><p>外层记录 · " +
        r.events.map(esc).join(" → ") +
        "</p>" +
        (r.steps?.length ? "<p>站内步骤 · " + esc(rowSteps(r)) + "</p>" : "") +
        (r.recording
          ? '<video controls preload="none" style="width:100%;max-height:360px" src="/api/tasks/' +
            esc(d.id) +
            "/recordings/" +
            esc(r.recording) +
            '"></video>'
          : "") +
        r.answers
          .map(
            (a,i) =>
              "<small>第 " + (i+1) + " 问 · " +
              esc(a.q) +
              (a.mode ? " · " + esc(a.mode) : "") +
              "</small><blockquote>" +
              esc(a.a) +
              "</blockquote>",
          )
          .join("") +
        "<small>" +
        (r.again ? "同意复测" : "未同意复测") +
        (r.updates ? " · 愿接收产品更新" : "") +
        (!anonymized && r.contact ? " · " + esc(r.contact) : "") +
        "</small></details>",
    )
    .join("");
}
function metrics(d) {
  const data = [
    ["已回传", d.results.length],
    ["自述完成", d.results.filter((x) => x.outcome === "完成").length],
    ["愿意复测", d.results.filter((x) => x.again).length],
  ];
  return (
    '<div class="metrics">' +
    data
      .map(([k, n]) => "<div><small>" + k + "</small><b>" + n + "</b></div>")
      .join("") +
    "</div>"
  );
}
function experience(d, p) {
  return (
    metrics(d) +
    entry(d) +
    "<article><h3>体验任务</h3><p>" +
    esc(p.task) +
    "</p><small>记录体验时长、页面打开方式、自述完成情况、访谈原话和复测意愿。授权录屏可生成画面变化与疑似按键热力图。可在报告中回看和核实。</small></article><h3>访谈记录</h3>" +
    records(d) +
    (d.results.length
      ? btn("tab:4", "查看报告", "primary")
      : "<p>等待首位参与者提交反馈。</p>")
  );
}
function memory(d, p) {
  return (
    "<article><h3>" +
    head(d) +
    " · " +
    esc(p.version) +
    "</h3><p>" +
    esc(p.hypotheses) +
    "</p><small>" +
    d.results.length +
    " 份反馈　" +
    d.results.filter((r) => r.again).length +
    " 人同意复测</small></article>" +
    (d.previous
      ? "<article><h3>上一轮 · " +
        esc(d.previous.plan?.version) +
        "</h3><p>" +
        esc(d.previous.report?.title) +
        "</p><p>" +
        esc(d.previous.decision) +
        "</p>" +
        btn("t:" + d.parent, "回看上一轮", "soft") +
        "</article>"
      : "") +
    (d.report
      ? "<h3>本轮发现</h3><p>" +
        esc(d.report.title) +
        "</p><p>" +
        esc(d.report.decision) +
        "</p>" +
        btn("tab:4", "查看证据", "soft")
      : "") +
    (d.decisions?.length ? "<details><summary>决策记录 · "+d.decisions.length+" 条</summary>"+
      d.decisions.slice().reverse().map(x=>"<small>"+esc(x.at)+" · "+x.n+" 份反馈 · "+esc(x.title)+"</small><p>"+esc(x.text)+"</p>").join("")+"</details>" : "") +
    '<h3>迭代决策</h3><textarea rows="4" id="decision" placeholder="记录准备修改的功能、依据和下一轮要验证的问题…">' +
    esc(d.decision) +
    '</textarea><div class="tools row">' +
    btn("decision", "保存到知识库", "primary") +
    btn("again:" + d.id, "发起下一轮复测", "soft") +
    "</div>"
  );
}
async function act(a, body = {}, next) {
  const id = task.id;
  const d = await api("/api/tasks/" + id + "/" + a, body);
  if (task?.id !== id) return;
  if (d.relay_url) {
    location.href = d.relay_url;
    return;
  }
  task = d;
  dirty = false;
  if (next != null) return setStage(next + 3);
  refresh();
}
function setStage(step) {
  tab = Math.max(0, step - 3);
  history.replaceState(null, "", "#task/" + task.id + "/" + workflow[step - 1][0]);
  recruitment.selectStage(step);
  if (tab) refresh(true);
}
async function clicks(a) {
  const [key, v] = a.split(":");
  if (["home", "tasks", "memory", "again", "t"].includes(key)) {
    if (dirty && !confirm("离开会丢弃未保存的修改。继续吗？")) return;
    go(key === "t" ? "task/" + v : key === "again" ? "again/" + v : key);
    return;
  }
  if (key === "menu") {
    menu = !menu;
    $("aside").classList.toggle("open", menu);
    $(".shell").classList.toggle("smallnav", menu);
    return;
  }
  if (["section","finding","adopt-rec","save-report","retest-report","apply-probe","sample-report"].includes(key))
    return reportClick(key,v);
  if (key === "tab" && execution[+v - 1]) {
    if (dirty) await clicks("decision");
    return setStage(+v + 3);
  }
  if (key === "ask") return recruitment.ask(v);
  if (
    key === "finish" &&
    !confirm("结束后将停止接收反馈，保留本轮记录。确定结束吗？")
  )
    return;
  if (task?.public_pending && ["copy","start-outreach"].includes(key))
    return toast("公网体验入口正在连接，请稍后再试");
  if (key === "copy") {
    await navigator.clipboard.writeText(
      v === "link" ? link(task) : kitText(task,v),
    );
    toast("已复制");
    return;
  }
  if (key === "jump")
    return $("#candidate-list").scrollIntoView({ block: "start" });
  if (["qualify","disqualify","unverify"].includes(key))
    return act("eligibility",{key:task.leads[+v].key,text:({qualify:"已确认符合",disqualify:"不符合",unverify:"待本人核验"})[key]});
  if (key === "capture") return importCapture();
  if (key === "start-recruit" || key === "browser") {
    return act("start-recruit", {rev:task.rev,keywords:$("#browser-word")?.value}, 2);
  }
  if (key === "select-none" || key === "select-all") {
    for (const el of document.querySelectorAll("[data-invite]")) {
      setInviteChoice(el,key==="select-all");
    }
    return wbSelection();
  }
  if (key === "start-outreach") {
    const keys = Array.from(document.querySelectorAll("[data-invite]:checked"), el => el.value);
    if (!keys.length) return toast("请选择收件人");
    manuallySelected.clear();
    return act("start-outreach", {keys,rev:task.rev,message:invitation(task)}, 2);
  }
  if (key === "discover")
    return act("discover", { text: $("#words").value.trim() });
  if (key === "import") return $("#comments").click();
  if (key === "coer") {
    const data = new FormData();
    return act("screen", data);
  }
  if (key === "decision") {
    const text = $("#decision").value.trim();
    if (!text) return toast("请先填写决策");
    await act("decision", { text });
    if (reportDrafts.has(task.id)) delete reportDrafts.get(task.id).decision;
    toast("已保存");
    return;
  }
  if (key === "print") {
    const closed = [...document.querySelectorAll("#pane details:not([open])")];
    closed.forEach(el => el.open = true);
    window.addEventListener("afterprint",()=>closed.forEach(el=>el.open=false),{once:true});
    if ($("#rp-decision")) $("#rp-decision").parentElement.dataset.print = $("#rp-decision").value;
    window.print();
    return;
  }
  if (key === "ref") {
    const el = $("#" + v);
    el.open = true;
    el.scrollIntoView({ behavior: "smooth" });
    return;
  }
  await act(key);
}
app.onclick = (e) => {
  const replayRef=e.target.closest('[data-replay^="open:"]');
  if(replayRef) {
    const [,pid,i]=replayRef.dataset.replay.split(":");
    return $("#video-report")?.openPoint(pid,+i);
  }
  const b = e.target.closest("[data-a]");
  if (b && ["start-recruit","browser","start-outreach"].includes(b.dataset.a)) {
    if (!e.isTrusted || b.disabled) return;
    b.disabled=true;
    clicks(b.dataset.a).catch(err=>toast(err.message)).finally(()=>{b.disabled=false;});
  } else if (b) clicks(b.dataset.a).catch((err) => toast(err.message));
  else if (menu && !e.target.closest("aside")) clicks("menu");
};
app.onchange = (e) => {
  const el = e.target;
  if (el.hasAttribute("data-invite")) {
    setInviteChoice(el,el.checked);
    wbSelection();
    return;
  }
  if (el.id === "comments" && el.files.length) {
    const f = new FormData();
    f.append("file", el.files[0]);
    f.append("platform", $("#platform").value);
    act("screen", f).catch((err) => toast(err.message));
  }
  if (el.dataset.key != null)
    act("lead", { key: task.leads[+el.dataset.key].key, text: el.value }).catch(
      (err) => toast(err.message),
    );
};
app.oninput = (e) => {
  if (e.target.id === "decision") dirty = true;
};
let polling = false;
setInterval(async () => {
  if (!task || polling) return;
  polling = true;
  try {
    const d = await api("/api/tasks/" + task.id);
    if (d.id !== task?.id || d.rev < task.rev) return;
    // Tunnel rotation does not change the study revision.
    if (d.rev > task.rev || d.public !== task.public || d.public_pending !== task.public_pending) {
      if (preparing(task) && !preparing(d)) {
        dirty = false;
        go("task/" + d.id + (recruited(d) ? "/recruit" : "/promos"));
        return;
      }
      task = d;
      refresh();
    }
  } catch {
    toast("正在尝试重新连接工作台");
  } finally {
    polling = false;
  }
}, 1500);
const recruitment=createRecruitment();
window.onhashchange = () => route().catch((e) => toast(e.message));
window.onhashchange();
