// Each node points to the actual output. Navigation never starts a job.
function journey(title, steps) {
  return `<nav class="wb-path" aria-label="${title}">
    <div><strong>${ic("stars", 18)}${title}</strong><small>${steps.filter((s) => s.done).length} / ${steps.length} 已完成</small></div>
    <div class="wb-steps">${steps
      .map(
        ({ id, name, detail, done, busy }) =>
          `<button type="button" data-wb-scroll="${id}" class="${done ? "ready" : busy ? "busy" : ""}">
        <span aria-hidden="true">${done ? "✓" : ""}</span><strong>${name}</strong>
        <small>${esc(detail)}</small></button>`,
      )
      .join("")}</div>
  </nav>`;
}
function wbWaiting(title, detail, busy = false) {
  return `<div class="wb-wait ${busy ? "busy" : ""}" role="status">${ic("stars", 30)}<strong>${esc(title)}</strong><small>${esc(detail)}</small></div>`;
}
function wbHeading(title, sub, aside = "") {
  return `<div class="wb-head"><div><h2>${title}</h2><small>${esc(sub)}</small></div>${aside}</div>`;
}
function kitText(d, k) {
  if (k === "dm") return invitation(d);
  return (
    d.kit[k] +
    (d.public && invitation(d).includes(link(d)) ? "\n体验链接 " + link(d) : "")
  );
}
function media(d) {
  const films = d.promos?.films || [];
  const render = d.jobs.some((j) => ["media", "promo"].includes(j.kind));
  const writing = d.jobs.some((j) => j.kind === "media");
  const changed =
    d.promos &&
    Object.entries(d.promo_product || {}).some(([k, v]) => d.plan[k] !== v);
  const ready =
    films.length > 0 && !changed && !render && d.failed?.kind !== "promo";
  const copy = !!d.kit?.dm;
  const url = "/participant.html?preview=1#" + encodeURIComponent(d.token);
  const intro = journey(
    render
      ? "正在准备测试素材"
      : ready && copy && active(d) && !d.public_pending
        ? "测试素材已就绪"
        : "测试准备",
    [
      {
        id: "films",
        name: "短视频与宣传图",
        detail: render
          ? "正在制作"
          : changed
            ? "待更新"
            : films.length
              ? `${films.length} 条视频 · 1 张宣传图`
              : "等待制作",
        done: ready,
        busy: render,
      },
      {
        id: "messages",
        name: "打招呼文案",
        detail: copy
          ? d.kit.group
            ? "私信与社群邀请"
            : "一对一邀请"
          : writing
            ? "正在撰写"
            : "等待生成",
        done: copy,
        busy: writing,
      },
      {
        id: "trial",
        name: "产品体验链接",
        detail: active(d)
          ? d.public_pending ? "正在连接公网" : d.public
            ? "可分享体验页"
            : "仅限本机体验"
          : "已停止收集",
        done: active(d) && !d.public_pending,
        busy: active(d) && d.public_pending,
      },
    ],
  );
  const messages = copy
    ? ["dm", "group"]
        .filter((k) => d.kit[k])
        .map(
          (k) => `<article class="wb-message">
      <div class="row"><strong>${k === "dm" ? "一对一邀请" : "社群招募"}</strong>
      ${btn("copy:" + k, "复制文案", "soft push", d.public_pending ? "disabled" : "")}</div>
      <p>${esc(kitText(d, k))}</p></article>`,
        )
        .join("")
    : wbWaiting(
        writing ? "正在整理邀请文案" : "暂无邀请文案",
        "生成后可在这里复制文案",
        writing,
      );
  return `<div class="wb">${intro}
    <section id="films">${wbHeading("短视频与宣传图", d.kit?.intro || d.plan.value, films.length ? `<small>共 ${films.length + 1} 份素材</small>` : "")}
    ${gallery(d)}${!films.length ? wbWaiting(render ? "正在制作产品宣传片" : "等待制作宣传片", render ? "网页录制、剪辑与配乐完成后，成片将在这里显示。" : "成片生成后，可预览并下载视频与宣传图。", render) : ""}</section>
    <section id="messages">${wbHeading("打招呼文案", copy && kitText(d, "dm").includes(link(d)) ? "文案已附上本轮体验链接" : "分享前请确认受访者可以访问体验地址")}${messages}</section>
    <section id="trial">${wbHeading("产品体验链接", "受访者将依次完成产品体验、AI 访谈和反馈提交")}
    ${
      active(d)
        ? `<article class="wb-trial"><div class="wb-address">${d.public_pending
          ? "<p role='status'>正在连接公网体验入口，就绪后会自动显示链接。</p>"
          : `<div class="row"><input aria-label="产品体验链接" readonly value="${esc(link(d))}">
      ${btn("copy:link", "复制链接", "primary")}<a target="_blank" rel="noopener noreferrer" href="${esc(link(d))}">打开体验页 ↗</a></div>
      <small>${d.public ? "正式链接提交后计入样本。" : "当前为本机地址，其他设备无法访问。"}</small>`}</div>
      <div class="wb-subbar"><strong>受访者预览 · 不计样本</strong><a target="_blank" rel="noopener" href="${url}">新窗口预览 ↗</a></div>
      <iframe loading="lazy" title="受访者体验预览（不计样本）" src="${url}" referrerpolicy="no-referrer"></iframe>
      <small>预览会调用真实访谈服务。若网站限制嵌入，可在新窗口查看。</small></article>`
        : wbWaiting("体验入口已关闭", "本轮已停止接收反馈。")
    }</section>
    ${
      recruited(d)
        ? btn("tab:2", "进入用户招募 " + ic("next", 16), "primary")
        : active(d)
          ? "<small>确认视频与文案后，点击右上角「开始招募」检索候选人。检索不会发送私信。</small>"
          : ""
    }</div>`;
}
// Incoming responses update the task revision. Keep an in-progress interview
// mounted when the participant URL and the preview section haven't changed.
function updateAroundPreview(pane, markup) {
  const trial = pane.querySelector("#trial");
  if (!trial?.querySelector("iframe")) return false;
  const next = document.createElement("template");
  next.innerHTML = markup;
  const updated = next.content.querySelector("#trial");
  if (
    trial.querySelector("iframe").getAttribute("src") !==
      updated?.querySelector("iframe")?.getAttribute("src")
  )
    return false;
  for (const selector of [
    ".meta",
    ".heading",
    ".wb-path",
    "#films",
    "#messages",
    ".wb-address",
  ]) {
    pane
      .querySelector(selector)
      .replaceWith(next.content.querySelector(selector));
  }
  trial.nextElementSibling?.remove();
  if (updated.nextElementSibling) trial.after(updated.nextElementSibling);
  return true;
}
function posterCard(d, root) {
  return `<section class="wb-poster"><button type="button" data-large aria-label="预览主题宣传图"><canvas width="1080" height="1440" data-cover="${esc(d.preview ? `/files/${d.id}/preview.png` : root + d.promos.films[0].stem + ".jpg")}"></canvas></button>
    <strong>主题宣传图</strong><p>图文封面 · 3:4</p>
    <div class="row"><button type="button" data-png>下载 PNG ↓</button></div></section>`;
}
function paintPoster(canvas, d) {
  const ctx = canvas.getContext("2d"),
    image = new Image();
  function draw(photo) {
    ctx.fillStyle = "#ffce19";
    ctx.fillRect(0, 0, 1080, 1440);
    ctx.fillStyle = "#141414";
    ctx.font = "bold 42px sans-serif";
    ctx.fillText(d.plan.name, 64, 106, 945);
    ctx.fillRect(64, 150, 952, 4);
    ctx.font = "bold 94px sans-serif";
    ctx.fillText(d.promos.films[0].hook || d.plan.name, 56, 303, 956);
    ctx.font = "44px sans-serif";
    ctx.fillText("邀请你来体验", 64, 393);
    ctx.save();
    ctx.translate(540, 855);
    ctx.rotate(-0.055);
    ctx.fillStyle = "#161616";
    ctx.fillRect(-437, -352, 910, 744);
    ctx.fillStyle = "#fff";
    ctx.fillRect(-455, -370, 910, 744);
    if (photo) {
      const scale = Math.max(876 / image.width, 710 / image.height);
      ctx.beginPath();
      ctx.rect(-438, -353, 876, 710);
      ctx.clip();
      ctx.drawImage(
        image,
        (-image.width * scale) / 2,
        (-image.height * scale) / 2,
        image.width * scale,
        image.height * scale,
      );
    } else {
      ctx.fillStyle = "#151515";
      for (let i = 0; i < 12; i++) {
        ctx.rotate(Math.PI / 6);
        ctx.fillRect(-24, 65, 48, 225);
      }
    }
    ctx.restore();
    ctx.fillStyle = "#111";
    ctx.font = "bold 40px sans-serif";
    ctx.fillText(d.kit?.intro || d.plan.value || "分享你的体验", 64, 1360, 945);
  }
  draw(false);
  image.onload = () => draw(true);
  image.src = canvas.dataset.cover;
}
function enlargeAsset(card) {
  const dialog = document.createElement("dialog");
  dialog.className = "wb-viewer";
  const title = card.querySelector("strong").textContent;
  dialog.setAttribute("aria-label", title);
  const video = card.querySelector("video");
  dialog.innerHTML = `<div><strong>${esc(title)}</strong><button type="button" aria-label="关闭预览">✕</button></div>`;
  if (video) {
    video.pause();
    const player = video.cloneNode();
    player.controls = true;
    player.currentTime = video.currentTime;
    dialog.append(player);
  } else {
    const img = new Image();
    img.src = card.querySelector("canvas").toDataURL();
    img.alt = title;
    dialog.append(img);
  }
  dialog.querySelector("button").onclick = () => dialog.close();
  dialog.onclose = () => {
    const player = dialog.querySelector("video");
    if (player) {
      player.pause();
      if (video.isConnected) video.currentTime = player.currentTime;
    }
    dialog.remove();
  };
  document.body.append(dialog);
  dialog.showModal();
  dialog
    .querySelector("video")
    ?.play()
    .catch(() => {});
}

function recruit(d, p) {
  const count = candidateCount(d),
    group = recipients(d);
  const running =
    browserRunning(d) ||
    d.jobs.some((j) => ["screen", "discover", "capture"].includes(j.kind));
  const reviewing = d.browser?.reviewing;
  const found = !!(d.capture || d.discovery?.done || d.leads.length);
  const sent = !!d.outreach?.keys?.length;
  const chosen = group.filter((l) => included(d, l)).length;
  const stats = d.capture
    ? [
        [d.capture.accounts, "本批有效账号"],
        [d.capture.matched, "本批相关账号"],
        [count, "累计可跟进"],
      ]
    : [
        [
          d.leads.filter((l) => !l.key.startsWith("sample:")).length,
          "已收录账号",
        ],
        [count, "可跟进候选"],
        [p.count, "目标人数"],
      ];
  const steps = journey(
    running
      ? "正在招募用户"
      : sent
        ? "建联进度"
        : count
          ? "候选名单已生成"
          : "用户招募进度",
    [
      {
        id: "sources",
        name: "寻找用户",
        detail: d.browser || !found ? "小红书 · 抖音" : "公开内容与导入",
        done: found && (!running || reviewing),
        busy: running,
      },
      {
        id: "candidate-list",
        name: "智能筛选",
        detail: running
          ? "正在筛选"
          : found
            ? `${count} 位可跟进`
            : "按内容匹配",
        done: found && !running,
        busy: reviewing,
      },
      {
        id: "contacts",
        name: "确认名单",
        detail: sent
          ? `已提交 ${d.outreach.keys.length} 位`
          : group.length
            ? "核对后开始建联"
            : "等待确认",
        done: sent,
      },
    ],
  );
  const channels = Object.entries(d.capture?.channels || {})
    .map(
      ([name, v]) => `<div><strong>${esc(name)}</strong>
     <span>${v.seen} 条评论</span><meter aria-label="${esc(name)}入选账号" min="0" max="${Math.max(d.capture.accounts, 1)}" value="${v.matched}"></meter><span>${v.matched} 位入选</span></div>`,
    )
    .join("");
  const controls = group.length
    ? `<button type="button" class="soft wb-check" data-wb-scroll="contacts">核对邀请 · 已选 <b id="wb-count">${chosen}</b> 位 ↓</button>`
    : "";
  const rows = new Set(group.map((l) => l.key));
  const intro = !recruited(d) && active(d);
  const panel = contactPanel(d);
  return `<div class="wb">${steps}
    ${
      intro
        ? wbWaiting(
            "核对素材后开始招募",
            "请先到宣传素材页确认视频与文案，再开始检索。",
          ) + btn("tab:1", "查看宣传素材", "primary")
        : `<div class="wb-stats">${stats.map(([n, label]) => `<div><strong>${n}</strong><small>${label}</small></div>`).join("")}</div>
    ${channels ? `<div class="wb-channels">${channels}</div>` : ""}
    ${running ? wbWaiting(reviewing ? "正在筛选候选名单" : "正在寻找合适的用户", d.browser?.note || "检索结果将自动更新", true) : ""}
    <section id="candidate-list">${wbHeading("推荐候选人", "展开查看原评论与匹配依据。分数代表内容相关度，参与意愿需本人确认。", controls)}
      ${
        d.leads.length
          ? `<div class="wb-table" role="group" aria-label="候选名单">
        <div class="wb-cols wb-labels">${group.length ? '<input type="checkbox" id="wb-all" aria-label="全选可建联候选人">' : "<span></span>"}<span>候选人</span><span>平台</span><span>内容匹配度</span><span>跟进状态</span><span></span></div>
        ${d.leads.map((l, i) => candidateRow(d, l, i, rows.has(l.key))).join("")}</div>`
          : !running
            ? wbWaiting(
                "暂无候选人",
                "请在下方检查检索进度、调整关键词或导入评论。",
              )
            : ""
      }
    </section>
    <section id="contacts">${panel || (count && active(d) ? wbWaiting("暂未开放批量建联", "页问检索完成、评论候选达到目标且有可邀请用户时，可勾选建联。其他线索可展开逐条复核。") : "")}</section>
    <section id="sources">${wbHeading("招募渠道与检索记录", p.channel)}${recruitSources(d, p)}</section>`
    }</div>`;
}
function candidateRow(d, l, i, selectable) {
  const check = selectable
    ? `<input type="checkbox" data-invite ${included(d, l) ? "checked" : ""} value="${esc(l.key)}" aria-label="选择${esc(l.name)}">`
    : "<span></span>";
  const score = Math.max(0, Math.min(100, Number(l.score) || 0));
  return `<div class="wb-lead">${check}
    <details data-lead="${esc(l.key)}"><summary class="wb-cols">
      <span class="wb-person"><span class="wb-avatar">${esc(Array.from(l.name || "?")[0])}</span>
      <span><strong>${esc(l.name)}</strong><small>${l.key.startsWith("sample:") ? "样例 · " : ""}${esc(l.quote || l.text || l.kind)}</small></span></span>
      <span class="wb-platform">${esc(l.platform || l.kind || "导入")}</span>
      <span class="wb-score"><strong>${score} 分</strong><meter min="0" max="100" value="${score}"></meter></span>
      <span class="wb-status">${esc(l.delivery || l.status)}</span>${ic("down", 14)}
    </summary><div class="wb-proof">${candidateEvidence(d, l, i)}</div></details></div>`;
}
function setInviteChoice(el, checked) {
  el.checked = checked;
  const key = task.id + ":" + el.value;
  if (checked) {
    omitted.delete(key);
    manuallySelected.add(key);
  } else {
    omitted.add(key);
    manuallySelected.delete(key);
  }
}
function wbSelection() {
  const all = $("#wb-all");
  if (!all) return;
  const rows = document.querySelectorAll("[data-invite]");
  const keys = new Set(
    Array.from(rows)
      .filter((el) => el.checked)
      .map((el) => el.value),
  );
  const n = keys.size;
  document.querySelectorAll("[data-review-key]").forEach((el) => {
    el.checked = keys.has(el.dataset.reviewKey);
  });
  all.checked = !!rows.length && n === rows.length;
  all.indeterminate = n > 0 && n < rows.length;
  $("#wb-count").textContent = n;
  $("#chosen").textContent = n;
  $('[data-a="start-outreach"]').disabled = !n || !!task.jobs.length || !!task.public_pending;
}
function mountWorkbench(d, opened) {
  const canvas = $("#films canvas");
  if (canvas) paintPoster(canvas, d);
  wbSelection();
  document.querySelectorAll(".wb-lead details[data-lead]").forEach((el) => {
    el.open = opened.has(el.dataset.lead);
  });
  const all = $("#wb-all");
  if (all)
    all.onchange = () => clicks(all.checked ? "select-all" : "select-none");
  const wb = $("#pane .wb");
  if (!wb) return;
  wb.querySelectorAll("[data-review-key]").forEach((el) => {
    el.onchange = () => {
      const row = Array.from(wb.querySelectorAll("[data-invite]")).find(
        (r) => r.value === el.dataset.reviewKey,
      );
      if (row) {
        setInviteChoice(row, el.checked);
        wbSelection();
      }
    };
  });
  wb.onclick = (e) => {
    const control = e.target.closest("button");
    if (!control) return;
    if (control.dataset.wbScroll) {
      if (control.dataset.wbScroll === "wb-top")
        return ($("#pane").scrollTop = 0);
      const target = document.getElementById(control.dataset.wbScroll);
      (target?.offsetHeight
        ? target
        : $(".wb-wait") || $("#candidate-list")
      )?.scrollIntoView({ block: "start" });
    }
    if (control.hasAttribute("data-large"))
      enlargeAsset(control.closest("section"));
    if (control.hasAttribute("data-png")) {
      const a = document.createElement("a");
      a.download = d.plan.name + "-宣传图.png";
      a.href = canvas.toDataURL();
      a.click();
    }
  };
}
