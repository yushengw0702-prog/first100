const stepNames = {
  start: "开始试玩",
  change: "修改设计",
  save: "保存作品",
  inspect: "查看定制说明",
  export: "导出说明",
  order: "提交订单",
};
const reportNav = {
  overview: "总览",
  behavior: "行为数据",
  replay: "录屏热力图",
  findings: "访谈发现",
  intent: "意向与障碍",
  roadmap: "迭代建议",
  method: "研究说明",
  sources: "原始证据",
};
const jump = (id, label, style = "") => btn("section:" + id, label, style);
const section = (id, title, note, content) =>
  `<section id="rp-${id}" class="rp-section"><div class="rp-title"><h2>${esc(title)}</h2><small>${esc(note)}</small></div>${content}</section>`;
const panel = (title, tag, html) =>
  `<div class="rp-panel"><div class="rp-head"><h3>${esc(title)}</h3><small>${esc(tag)}</small></div>${html}</div>`;
const joinRows = (items, fn) => items.map(fn).join("");
const pct = (n, total) => (total ? Math.round((n / total) * 100) + "%" : "—");
const countRows = (rows, fn) => rows.filter(fn).length;
const idsOf = (refs) => [...new Set(refs.map((ref) => ref.split(":")[0]))];
const refLinks = (ids = []) =>
  `<div class="rp-refs">${joinRows(ids, (id) => btn("ref:" + esc(id), esc(id) + " 原始记录", "soft"))}</div>`;
const rowSteps = (row) =>
  (row.steps || [])
    .map((s) => stepNames[s])
    .filter(Boolean)
    .join(" → ");
function reportArt() {
  return `<div class="rp-art" aria-hidden="true"><div class="rp-orbit"></div><div class="rp-keys">${joinRows(["stars", "focus", "gift", "cube"], (key) => `<div>${ic(key, 34)}</div>`)}</div>${ic("stars", 24)}${ic("stars", 16)}</div>`;
}
function overview(d, r, example) {
  const { results: rows, plan: p } = d,
    n = rows.length;
  const complete = countRows(rows, (x) => x.outcome === "完成"),
    again = countRows(rows, (x) => x.again);
  const cards = example
    ? r.cards
    : [
        [
          "任务完成",
          complete,
          "自述完成体验任务",
          `${countRows(rows, (x) => x.outcome === "部分完成")} 人部分完成，${countRows(rows, (x) => x.outcome === "未完成")} 人未完成。`,
          "查看行为数据",
        ],
        [
          "访谈反馈",
          countRows(rows, (x) => x.answers.length),
          "提交了访谈回答",
          `共 ${rows.reduce((n, x) => n + x.answers.length, 0)} 条回答，${countRows(rows, (x) => x.recording)} 份授权录屏。`,
          "查看访谈发现",
        ],
        [
          "复测意向",
          again,
          "同意参加下一轮复测",
          `${countRows(rows, (x) => x.again && x.contact)} 人留下复测联系方式。`,
          "查看意向与障碍",
        ],
      ];
  const destinations = ["behavior", example ? "pref" : "findings", "intent"];
  if (!example) {
    const tracked = rows.filter((x) => x.steps?.length);
    if (tracked.length) {
      cards[0] = [
        "创作兴趣",
        countRows(rows, (x) => x.steps?.includes("change")),
        "记录到修改设计",
        `站内事件覆盖 ${tracked.length} / ${n} 人，按人去重。`,
        "查看行为漏斗",
      ];
      cards[2] = [
        "定制行动",
        countRows(rows, (x) => x.steps?.includes("export")),
        "记录到导出说明",
        `${again} 人同意复测，导出不代表付款。`,
        "查看主要障碍",
      ];
    }
    const first = r.preferences
      ?.slice()
      .sort((a, b) => b.ids.length - a.ids.length)[0];
    if (first) {
      cards[1] = [
        "用户偏好",
        first.ids.length,
        "首选" + first.label,
        "仅计入访谈中明确表达的单一首选。",
        "查看偏好分布",
      ];
      destinations[1] = "pref";
    }
  }
  const prev = d.previous?.summary;
  return `<section id="rp-overview" class="rp-section">
 <div class="rp-hero"><div><small>${example ? "第一轮产品验证　·　10 位受访者　·　2026.12" : `${esc(p.version)}　·　已回传 ${n} / ${p.count} 人　·　${esc(r.generated || rows.at(-1)?.at || "收集中")}`}</small>
 <h2>${esc(r.title || "已收到反馈，等待分析").replace(/^(.{4,16}，)(.{5,15})$/, "$1<br>$2")}</h2><p>${esc(example ? r.desc : p.goal)}</p>
 <div class="rp-actions">${jump("findings", "查看关键发现 " + ic("down", 15), "primary")}${jump("method", "了解数据口径")}</div></div>
 ${(!example && replayView.preview(d)) || reportArt()}${example ? '<span class="rp-caption">最受欢迎 · 解压键盘</span>' : ""}</div>
 <div class="rp-title"><h2>这轮研究告诉我们什么</h2><small>${example ? "结合用户做了什么和说了什么，区分兴趣与购买意愿。" : "仅描述已提交反馈的参与者"}</small></div>
 <div class="rp-cards">${joinRows(
   cards,
   ([label, x, title, note, link], i) => `<div>
 <div class="rp-label">${ic(["focus", "conversation", "repeat"][i], 18)}${esc(label)}</div>
 <div class="rp-value">${x}<span> / ${example ? 10 : n}</span></div>
 <strong>${esc(title)}</strong><p>${esc(note)}</p>
 ${jump(destinations[i], esc(link) + " " + ic("next", 13))}</div>`,
 )}</div>
 ${!example && prev ? panel("与上一轮对照", "任务和样本可能不同，比例变化不能证明因果", `<p>${esc(d.previous.plan.version)} → ${esc(p.version)}　自述完成 ${prev.complete}/${prev.n} → ${complete}/${n}　同意复测 ${prev.again}/${prev.n} → ${again}/${n}</p><p>${esc(d.previous.decision)}</p>${btn("t:" + d.parent, "回看上一轮", "soft")}`) : ""}
 </section>`;
}
function reportBars(items, n) {
  return joinRows(
    items,
    ({ label, n: value, ids }) =>
      `<div class="rp-bar"><div><span>${esc(label)}</span><b>${value ?? ids.length} 人</b></div><div class="rp-track"><div style="width:${pct(value ?? ids.length, n)}"></div></div>${ids ? refLinks(ids) : ""}</div>`,
  );
}
function behavior(d, r, example) {
  const rows = d.results,
    n = example ? 10 : rows.length,
    tracked = rows.filter((x) => x.steps?.length);
  const product = example || tracked.length > 0;
  let funnel = r.funnel;
  if (!example) {
    if (product) {
      // Each row counts people who reached all previous stages in order.
      let paths = tracked.map((x) => x.steps);
      funnel = [
        ["有站内记录", paths.length],
        ...Object.entries(stepNames).map(([key, label]) => {
          paths = paths
            .filter((path) => path.includes(key))
            .map((path) => path.slice(path.indexOf(key) + 1));
          return [label, paths.length];
        }),
      ];
    } else {
      const entered = rows.filter((x) =>
        x.events.some((e) => ["进入嵌入体验页", "查看体验任务"].includes(e)),
      );
      const interviewed = entered.filter((x) =>
        x.events.includes("结束体验，进入访谈"),
      );
      const answered = interviewed.filter((x) => x.answers.length);
      funnel = [
        ["已提交反馈", n],
        ["记录体验入口", entered.length],
        ["转入访谈", interviewed.length],
        ["回答问题", answered.length],
        ["同意复测", countRows(answered, (x) => x.again)],
      ];
    }
  }
  const base = funnel[0][1];
  const note = example
    ? r.funnelNote
    : product
      ? `按已上报步骤依次去重，覆盖 ${base} / ${n} 人。缺少步骤不代表放弃。`
      : "仅统计已回传样本的外层记录。站内试玩、修改、保存、查看定制与导出步骤均未采集。";
  const pref = r.preferences || [];
  const details = example
    ? r.prefNote
    : pref.length
      ? "按访谈中明确表达的第一选择去重。多项并列或未回答者不计入分布。"
      : "尚无可明确归类的首选。可在后续访谈询问最想保留的功能及原因。";
  const conversion = joinRows(funnel, ([label, value], idx) => {
    if (idx < (example ? 2 : 1)) return "";
    const [before, denom] = funnel[example && idx === 2 ? 0 : idx - 1];
    return `<div><small>${esc(r.conversion?.[idx - 2] || before + " → " + label)}</small><b>${pct(value, denom)}</b><small>${value} / ${denom} 人</small></div>`;
  });
  return section(
    "behavior",
    example ? "从试玩到定制，哪里掉队了？" : "从体验到访谈，哪些步骤有记录？",
    example
      ? "10 位受访者的模拟站内事件，按人去重"
      : "仅统计本轮回传记录，按参与者去重",
    `
 <div class="rp-pair">${panel("关键行为漏斗", product ? "站内事件" : "外层记录", `<div class="rp-funnel">${joinRows(funnel, ([label, x]) => `<div><span>${esc(label)}</span><div class="rp-track"><div style="width:${pct(x, base)}"></div></div><b>${x} / ${base}</b></div>`)}</div><p>${esc(note)}</p>`)}
 <div id="rp-pref">${panel(example ? "最想保留的玩具造型" : "用户首选与偏好", "访谈 · 单选", reportBars(pref, n) + `<p>${esc(details)}</p>`)}</div></div><div class="rp-rates">${conversion}</div>`,
  );
}

function evidenceCard(d, item, example, index) {
  const ids = item.ids || [];
  let quotes = "",
    facts = "";
  if (example) {
    quotes = `<blockquote>${esc(item.quote)}</blockquote><small>${esc(item.speaker)}</small>`;
    facts = joinRows(
      item.facts,
      ([type, txt]) => `<small>${esc(type)}</small><p>${esc(txt)}</p>`,
    );
  } else {
    for (const ref of item.refs || []) {
      const [id, num] = ref.split(":");
      const a = d.results.find((x) => x.id === id)?.answers[num - 1];
      if (a)
        quotes += `<blockquote>${esc(a.a)}</blockquote><small>${esc(id)} · 第 ${+num} 问 · ${esc(a.mode)}</small>`;
    }
    facts = joinRows(
      ids.map((id) => d.results.find((x) => x.id === id)).filter(Boolean),
      (x) =>
        `<small>${esc(x.id)} · 体验 ${x.seconds} 秒 · 自述${esc(x.outcome)}</small><p>${esc(x.events.join(" → "))}</p>${x.steps?.length ? `<p>站内步骤　${esc(rowSteps(x))}</p>` : ""}`,
    );
  }
  return `<div class="rp-evidence" data-evidence="${index}" ${index ? "hidden" : ""}><div class="rp-label">${ic("conversation", 18)}证据卡片 · ${esc(item.topic || "研究假设")}</div>
 <h3>${esc(item.claim)}</h3><div class="rp-print-only">${esc(item.count || item.ids.length + " / " + d.results.length + " 人有相关记录")}<p>${esc(item.reason)}</p></div>${quotes || "<small>本项仅引用体验记录，未选取直接引语。</small>"}
 <div class="rp-facts">${facts}</div><div class="rp-refs">${replayView.refLinksForVideo(item.refs)}</div>${refLinks(ids)}
 <p>${esc(item.note || item.limit || "原报告仅引用受访者编号，重新分析后可定位到回答。")}</p></div>`;
}
function findings(d, r, example) {
  const items = r.findings || [];
  return section(
    "findings",
    "用户为什么继续，为什么停下",
    "选择一条发现，核对引文、行为和解释边界",
    items.length
      ? `<div class="rp-pair rp-proof"><div>${joinRows(items, (x, i) => `<button type="button" class="rp-finding" data-a="finding:${i}" aria-pressed="${!i}"><span class="rp-label">${ic(["focus", "cube", "conversation", "coin"][i % 4], 17)}${esc(x.topic || "假设与证据")}</span><strong>${esc(x.claim)}</strong><span>${esc(x.reason)}</span><span class="rp-foot">${esc(x.count || x.ids.length + " / " + r.n + " 人有相关记录")}<b>查看证据 ↗</b></span></button>`)}</div><div class="rp-stack" aria-live="polite">${joinRows(items, (x, i) => evidenceCard(d, x, example, i))}</div></div>`
      : "<p>等待分析。可先在原始证据中查看逐人访谈。</p>",
  );
}
function intent(d, r, example) {
  const rows = d.results,
    interest = idsOf(r.interest || []);
  const line = (label, type, ids) => [
    ids.length ? ids.length + " 人" : "待核实",
    label,
    type,
    ids,
  ];
  const rung = example
    ? r.intent
    : [
        line("表达进一步使用或定制兴趣", "访谈表达", interest),
        ...["inspect", "export", "order"].map((key) => {
          const ids = rows
            .filter((x) => x.steps?.includes(key))
            .map((x) => x.id);
          return [
            ids.length ? ids.length + " 人" : "未采集",
            stepNames[key],
            "站内事件",
            ids,
          ];
        }),
        [
          countRows(rows, (x) => x.again) + " 人",
          "同意后续复测",
          "单独授权",
          rows.filter((x) => x.again).map((x) => x.id),
        ],
      ];
  return section(
    "intent",
    example
      ? "“想做成实物”离下单还有多远？"
      : "用户表达了什么，又采取了哪些行动？",
    "各项独立统计，复测意愿不代表购买意愿",
    `<div class="rp-pair">
 ${panel(
   "意向与行动",
   example ? "模拟数据" : "按人去重",
   joinRows(
     rung,
     ([n, label, type, ids]) =>
       `<div class="rp-rung"><b>${esc(n)}</b><span>${esc(label)}</span><small>${esc(type)}</small>${ids?.length ? refLinks(ids) : ""}</div>`,
   ),
 )}
 ${panel("停止继续的原因", "访谈编码 · 多选", (r.barriers?.length ? reportBars(r.barriers, example ? 7 : rows.length) : "<p>现有回答尚未明确具体阻碍。</p>") + `<p>${example ? "以 7 名表达兴趣的受访者为基数。" : "以本轮回传人数为基数。"}同一人可提到多个原因，人数不能相加。</p>`)}</div>`,
  );
}
function decisions(d, r) {
  const activeNow = active(d),
    stale = r.n !== d.results.length || d.review_changed;
  const disabled = d.jobs.length || stale ? "disabled" : "";
  const action = {
    continue: "建议继续收集",
    clarify: "建议补充追问",
    stop: "建议结束本轮",
  }[r.action];
  const probe = r.probe;
  return `<div class="rp-next">${panel(
    d.status === "closed" ? "本轮已结束" : action || "下一步",
    d.results.length + " / " + d.plan.count + " 份反馈",
    `
 <p>${esc(r.why)}</p><strong>仍需验证</strong><p>${esc(r.unknown)}</p>
 ${d.probe ? `<p>已加入后续访谈　${esc(d.probe)}</p>` : ""}
 ${activeNow && probe && d.probe !== probe ? `<label>补充追问 · 确认后在答完第三题时提问<textarea id="rp-probe" rows="2" maxlength="500">${esc(probe)}</textarea></label>${btn("apply-probe", "加入后续访谈", "primary", disabled)}` : ""}
 <div class="rp-actions">${activeNow ? btn("tab:2", "继续招募", "soft") + btn("pause", "暂停收集", "soft") : d.status === "paused" ? btn("resume", "继续收集", "soft") : ""}${btn("ask:请根据本轮原始证据和停止条件，说明最需要补充验证什么，并列出反例。", "请 Agent 核对证据", "soft")}</div>`,
  )}
 ${panel(
   "迭代决策",
   "保存后可在知识库追溯",
   `<p>${esc(r.decision)}</p><textarea id="rp-decision" aria-label="本轮迭代决策" rows="4" maxlength="6000" placeholder="选择上方建议，或填写准备改什么、为什么、如何复测">${esc(d.decision)}</textarea>
 <div class="rp-actions">${btn("save-report", "保存到知识库", "primary", d.jobs.length ? "disabled" : "")}${btn("tab:5", "查看知识库", "soft")}${btn("retest-report", "保存并发起复测", "soft", d.jobs.length ? "disabled" : "")}</div>`,
 )}
 </div>`;
}
function roadmap(d, r, example) {
  const items = r.recommendations || [];
  return section(
    "roadmap",
    "从证据到迭代计划",
    "按阻碍和实施成本排序，先验证再扩大投入",
    joinRows(
      items,
      (
        x,
        i,
      ) => `<div class="rp-rec"><div><b>${["优先做", "接着做", "随后做"][i] || "备选"}</b><span>${String(i + 1).padStart(2, "0")}</span></div>
 <div><h3>${esc(x.title)}</h3><p>${esc(x.change)}</p><small>依据　${esc(x.basis)}</small>${refLinks(x.ids)}</div>
 <div><strong>验证指标</strong>${joinRows(x.metrics, (m) => `<p>${esc(m)}</p>`)}${example ? "" : btn("adopt-rec:" + i, "写入决策草稿", "soft")}</div></div>`,
    ) + (!example && r.title ? decisions(d, r) : ""),
  );
}
function method(d, r, example) {
  const rows = d.results,
    p = d.plan;
  const metrics = example
    ? r.method
    : [
        [
          rows.length,
          "位受访者",
          `计划 ${p.count} 人，外层体验平均 ${Math.round(rows.reduce((sum, x) => sum + x.seconds, 0) / rows.length)} 秒。任务结果由参与者自述。`,
        ],
        [
          2 +
            Number(rows.some((x) => x.steps?.length)) +
            Number(rows.some((x) => x.recording)),
          "类证据",
          "体验记录与访谈回答" +
            (rows.some((x) => x.steps?.length) ? "、站内步骤" : "") +
            (rows.some((x) => x.recording)
              ? "、授权录屏（位置线索须回看核实）"
              : "") +
            "。",
        ],
        [
          1,
          "个边界",
          "只描述已回传的小样本。缺失事件无法证明用户未操作，访谈意向也无法验证实际付款。",
        ],
      ];
  return section(
    "method",
    "如何阅读这份报告",
    example ? "示例中的人数、事件与引述均为模拟" : "AI 解释需对照原始证据复核",
    `<div class="rp-cards">${joinRows(metrics, ([n, label, txt]) => `<div><div class="rp-value">${n}</div><strong>${esc(label)}</strong><p>${esc(txt)}</p></div>`)}</div>` +
      (example
        ? ""
        : panel(
            "验证任务书",
            p.version,
            joinRows(
              ["goal", "task", "audience", "hypotheses", "criteria"],
              (k) => `<strong>${esc(names[k])}</strong><p>${esc(p[k])}</p>`,
            ),
          )),
  );
}

const reportDrafts = new Map();
function isExample() {
  return location.hash.endsWith("/example");
}
function report(d) {
  const example = isExample(),
    r = example ? reportExample : d.report || {};
  const busy = d.jobs.some((j) => j.kind === "report");
  const header = `<div class="rp-top"><h1>研究报告</h1><div class="rp-actions">
 ${btn(example ? "tab:4" : "sample-report", example ? "返回本轮报告" : "查看 10 人示例", "soft")}
 ${!example && d.results.length ? btn("report", busy ? "正在分析…" : "重新分析", "soft", d.jobs.length ? "disabled" : "") : ""}
 ${example || d.results.length ? btn("print", "打印 / PDF", "soft") : ""}</div></div>`;
  if (!example && !d.results.length)
    return (
      header +
      empty(
        "还没有体验数据。收到首份反馈后将自动生成报告。",
        "tab:3",
        "查看体验进度",
      )
    );
  return (
    header +
    `<div class="rp ${example ? "rp-demo" : ""}">
 <nav class="rp-nav" aria-label="报告章节">${joinRows(Object.entries(reportNav), ([id, title]) => (example && id === "sources" ? "" : jump(id, title)))}</nav>
 ${example ? `<div class="rp-note">Nienie Studio · 模拟数据与引述，仅供预览，不计入本轮研究。</div>` : d.review_changed || r.n !== d.results.length || busy || d.failed?.kind === "report" ? `<div class="rp-note">${busy ? "正在整理新反馈" : "分析尚未更新，请点击重新分析"}。当前结论基于 ${r.n || 0} 份反馈，原始记录已更新至 ${d.results.length} 份。</div>` : !r.generated ? `<div class="rp-note">历史报告仅保留参与者编号，重新分析后可查看逐条引用和分项建议。</div>` : ""}
 ${overview(d, r, example)}${behavior(d, r, example)}${replayView.render(d,example)}${findings(d, r, example)}${intent(d, r, example)}${roadmap(d, r, example)}${method(d, r, example)}
 ${example ? "" : section("sources", "原始证据", "展开查看逐题问答、体验记录与授权录屏", records(d, true))}
 <div class="rp-end">First100　/　${example ? "Nienie Studio · 10 人模拟示例" : esc(d.plan.name) + " · " + esc(d.plan.version)}${jump("overview", "回到总览 " + ic("up", 14))}</div></div>`
  );
}
function mountReport(d, pane) {
  replayView.mount(d,isExample());
  const navButtons = [...pane.querySelectorAll(".rp-nav button")];
  const sections = navButtons.map((b) => $("#rp-" + b.dataset.a.split(":")[1]));
  const track = () => {
    const y = pane.getBoundingClientRect().top + 95;
    let idx = Math.max(
      0,
      sections.findLastIndex((s) => s.getBoundingClientRect().top <= y),
    );
    if (pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2)
      idx = sections.length - 1;
    navButtons.forEach((b, i) => {
      if (i === idx && b.getAttribute("aria-current") !== "true") {
        b.setAttribute("aria-current", "true");
        const nav = b.parentElement;
        if (
          b.offsetLeft < nav.scrollLeft ||
          b.offsetLeft + b.offsetWidth > nav.scrollLeft + nav.clientWidth
        )
          nav.scrollLeft = b.offsetLeft - 8;
      } else if (i !== idx) b.removeAttribute("aria-current");
    });
  };
  pane.onscroll = track;
  track();
  if (isExample()) return;
  const draft = reportDrafts.get(d.id) || {};
  for (const key of ["probe", "decision"]) {
    const input = $("#rp-" + key);
    if (!input) continue;
    if (draft[key] != null) input.value = draft[key];
    input.oninput = () => {
      draft[key] = input.value;
      reportDrafts.set(d.id, draft);
    };
  }
}
function showFinding(i, scroll = true) {
  document
    .querySelectorAll(".rp-finding")
    .forEach((el, j) => el.setAttribute("aria-pressed", String(j === i)));
  document
    .querySelectorAll("[data-evidence]")
    .forEach((el, j) => (el.hidden = j !== i));
  if (scroll) {
    const stack = $(".rp-stack");
    stack.scrollTop = 0;
    if (stack.offsetWidth > $(".rp-proof").offsetWidth * 0.75)
      stack.scrollIntoView({ block: "start" });
    else if (stack.getBoundingClientRect().top > innerHeight - 180)
      $("#rp-findings").scrollIntoView();
  }
}
async function reportClick(key, v) {
  if (key === "sample-report") {
    history.replaceState(null, "", "#task/" + task.id + "/example");
    refresh(true);
    return;
  }
  if (key === "section") {
    if (!isExample() && (v === "replay" || location.hash.endsWith("/heatmap")))
      history.replaceState(null, "", "#task/" + task.id + (v === "replay" ? "/heatmap" : "/report"));
    if (v === "overview") $("#pane").scrollTop = 0;
    else $("#rp-" + v)?.scrollIntoView({ block: "start" });
    return;
  }
  if (key === "finding") return showFinding(+v);
  if (isExample()) return;
  const draft = reportDrafts.get(task.id) || {};
  if (key === "apply-probe") {
    const text = $("#rp-probe").value.trim();
    if (!text) return toast("请先填写追问");
    delete draft.probe;
    try {
      await act("probe", { text });
    } catch (e) {
      draft.probe = text;
      throw e;
    }
    toast("已加入后续访谈");
    return;
  }
  const input = $("#rp-decision");
  if (key === "adopt-rec") {
    const x = task.report.recommendations[+v];
    const note = [
      x.title,
      x.change,
      "依据　" + x.basis + "（" + x.ids.join("、") + "）",
      "复测指标　" + x.metrics.join("、"),
    ].join("\n");
    if (!input.value.includes(note))
      input.value = [input.value.trim(), note].filter(Boolean).join("\n\n");
    input.oninput();
    input.focus();
    input.scrollIntoView({ block: "center" });
    return;
  }
  const text = input.value.trim();
  if (!text) return toast("请先写入一条迭代决策");
  if (text.length > 6000) return toast("请将决策精简到 6000 字以内");
  const id = task.id;
  await act("decision", { text });
  delete draft.decision;
  if (task?.id !== id) return;
  if (key === "retest-report") go("again/" + id);
  else toast("决策已保存到知识库");
}
