// First100 intake views adapted from qianduan-2. Task state and actions live in recruit.js.
function createRecruitment() {
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const notify = toast;
  const audienceTiers = ["核心受众", "次级受众", "潜在受众"];
  displayIcons.openProfile = [
    "........",
    "..######",
    "......##",
    ".....#.#",
    "....#..#",
    "...#...#",
    "..#....#",
    ".#......",
  ];

  function recruitmentShare(product, index) {
    const total = product.groups.reduce((sum, g) => sum + Number(g.count), 0);
    return total ? Math.round((product.groups[index].count / total) * 100) : 0;
  }

  function recruitmentTerms(product) {
    const {
      focus,
      days,
      region,
      benefit,
      benefitDetail,
      claim,
      bindCard,
      renew,
    } = product;
    // Older saved plans may predate the two billing questions.
    const offer = [
      benefit,
      benefitDetail,
      claim,
      typeof bindCard === "boolean" && (bindCard ? "需要绑卡" : "无需绑卡"),
      typeof renew === "boolean" && (renew ? "自动续费" : "不自动续费"),
    ]
      .filter(Boolean)
      .join(" · ");
    const item = (key, value) =>
      `<div><dt>${intakeLabels[key]}</dt><dd>${esc(value || "待确认")}</dd></div>`;
    return `<section class="r-card r-terms" aria-labelledby="rTermsTitle">
    <h2 id="rTermsTitle">${pixels("gift", 16)}测试方案与权益</h2>
    <dl>
      ${item("focus", focus)}
      ${item("days", days && days + " 天")}
      ${item("region", region)}
      ${item("benefit", offer)}
    </dl>
  </section>`;
  }

  function toolFrequency(frequency) {
    const level = ["低频", "中频", "高频"].indexOf(frequency) + 1;
    if (!level) return '<span class="r-frequency r-pending">待确认</span>';
    const bars = [2, 4, 6]
      .map(
        (n, x) =>
          `<g opacity="${x < level ? 1 : 0.19}">${Array.from(
            { length: n },
            (_, y) =>
              `<circle cx="${2 + 5 * x}" cy="${14 - 2.55 * y}" r="1.12"/>`,
          ).join("")}</g>`,
      )
      .join("");
    return `<span class="r-frequency"><svg width="15" height="16" viewBox="0 0 15 16" fill="currentColor" aria-hidden="true">${bars}</svg>${esc(frequency)}</span>`;
  }

  function recruitmentTable(product, goal) {
    const facts = (profile, fields) =>
      fields
        .map(
          ([label, key]) =>
            `<div class="r-field"><span>${label}</span><span>${esc(profile[key])}</span></div>`,
        )
        .join("");
    const rows = product.groups
      .map((group, i) => {
        const profile = recruitmentProfile(product, goal, i),
          share = recruitmentShare(product, i);
        const summary = profile.summary || profile;
        return `<tr class="r-profile r-group-${i + 1}">
      <th scope="row">
        <div class="r-segment">
          ${recruitmentPortrait(i)}
          <div class="r-role"><b>P${i + 1}</b><strong>${esc(summary.name || group.name)}</strong><span>${audienceTiers[i]}</span></div>
          <div class="r-facts">${facts(summary, [
            ["筛选", "screen"],
            ["验证", "focus"],
          ])}</div>
        </div>
      </th>
      <td class="r-allocation">
        <div><span class="r-quota">${esc(group.count)} 人</span><span class="r-share">${share}%</span></div>
        <div class="r-track" aria-hidden="true"><i style="width:${share}%"></i></div>
      </td>
      <td>${toolFrequency(profile.frequency)}</td>
      <td><button type="button" class="r-open-profile" data-r="profile:${i}" aria-label="查看${esc(group.name)}画像" aria-haspopup="dialog">画像${pixels("openProfile", 14)}</button></td>
    </tr>
    <tr class="r-extra" hidden><td colspan="4"><div class="r-profile-notes">
      ${facts(profile, [
        ["使用场景", "scene"],
        ["核心痛点", "pain"],
        ["体验任务", "task"],
        ["筛选问题", "question"],
      ])}
    </div></td></tr>`;
      })
      .join("");
    return `<div class="r-audience" id="rAudience">
    <table aria-label="共创者画像报告">
      <colgroup><col><col><col><col></colgroup>
      <thead><tr><th scope="col">目标受众</th><th scope="col"><div class="r-amount-label"><span>建议人数</span><span>占比</span></div></th><th scope="col">工具使用频率</th><th scope="col" aria-label="画像"></th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
  </div>`;
  }

  function showRecruitmentPersona(product, goal, i, onSave) {
    const group = product.groups[i];
    if (!group) return;
    const profile = recruitmentProfile(product, goal, i);
    const field = (symbol, label, html) =>
      `<div><dt>${pixels(symbol, 16)}${label}</dt><dd>${html}</dd></div>`;
    const tools = profile.tools.length
      ? `<div class="r-tags">${profile.tools.map((tool) => `<span>${esc(tool)}</span>`).join("")}</div>`
      : "待确认";
    popup(
      esc(group.name),
      `
    <div class="r-persona-meta"><b>P${i + 1}</b>${audienceTiers[i]}<span>${esc(group.count)} 个名额 · ${recruitmentShare(product, i)}%</span></div>
    <form class="r-profile-form" autocomplete="off">
    <dl class="r-persona-fields">
      ${field("person", "用户身份", esc(profile.role))}
      ${field("people", "使用场景", esc(profile.scene))}
      ${field("conversation", "核心痛点", esc(profile.pain))}
      ${field("cube", "常用工具", tools)}
      ${field("repeat", "工具使用频率", toolFrequency(profile.frequency))}
      ${field("form", "筛选条件", esc(profile.screen))}
      ${field("focus", "验证重点", esc(profile.focus))}
    </dl>
    <div class="r-persona-why">
      <h3>${pixels("stars", 17)}推荐理由<span>${esc(goal)}</span></h3>
      <p>${esc(profile.reason)}</p>
    </div>
    <div class="r-controls">
      <small>${esc(product.name)} · 建议画像</small>
      ${onSave ? `<button type="button" class="r-btn r-revise" aria-label="修改画像" title="修改画像">${pixels("pen", 15)}<span>修改画像</span></button>` : ""}
      <button type="button" class="r-return-plan r-btn r-primary" data-r="close">${pixels("prev", 15)}返回画像报告</button>
    </div></form>`,
      `r-dialog r-persona-dialog r-group-${i + 1}`,
    );
    const pop = $("#pop"),
      header = pop.querySelector(".pophead");
    header.insertAdjacentHTML("afterbegin", recruitmentPortrait(i));
    header.append(pop.querySelector(".r-persona-meta"));
    header.querySelector(".close").innerHTML = pixels("close", 14);
    pop.scrollTop = 0;
    if (!onSave) return;
    const edit = pop.querySelector(".r-revise");
    edit.onclick = () => {
      const form = pop.querySelector(".r-profile-form");
      const keys = [
        "role",
        "scene",
        "pain",
        "tools",
        "frequency",
        "screen",
        "focus",
      ];
      const values = { ...profile, tools: profile.tools.join("、") };
      form.querySelectorAll(".r-persona-fields dd").forEach((cell, index) => {
        const key = keys[index];
        if (!key) return;
        const label = cell.previousElementSibling.textContent;
        if (key === "frequency") {
          const options = ["待确认", "高频", "中频", "低频"].map(
            (f) =>
              `<option${values[key] === f ? " selected" : ""}>${f}</option>`,
          );
          cell.innerHTML = `<select name="frequency" aria-label="${label}">${options.join("")}</select>`;
        } else {
          const value = values[key] === "待确认" ? "" : values[key];
          cell.innerHTML = `<input name="${key}" aria-label="${label}" value="${esc(value)}" maxlength="150"
          placeholder="${key === "tools" ? "用顿号分隔常用工具" : "待确认"}">`;
        }
      });
      form.querySelector(".r-controls").innerHTML = `
      <button type="button" class="r-btn r-cancel-profile">取消</button>
      <button type="submit" class="r-btn r-primary">${pixels("check", 16)}保存</button>`;
      form.querySelector(".r-cancel-profile").onclick = () =>
        showRecruitmentPersona(product, goal, i, onSave);
      form.onsubmit = (e) => {
        e.preventDefault();
        const changes = {};
        for (const key of keys) {
          const value = form.elements.namedItem(key).value.trim();
          if (value === values[key]) continue;
          changes[key] =
            key === "tools"
              ? [...new Set(split(value))].join("、")
              : value || "待确认";
        }
        closepop();
        if (Object.keys(changes).length) onSave(changes);
      };
      form.elements.namedItem("role").focus();
    };
  }
  function matchesLogoFormat(type, signature) {
    if (type === "image/png") return signature.startsWith("\x89PNG\r\n\x1a\n");
    if (type === "image/jpeg") return signature.startsWith("\xff\xd8\xff");
    return (
      type === "image/webp" &&
      signature.startsWith("RIFF") &&
      signature.endsWith("WEBP")
    );
  }

  function validRecruitmentLogo(src) {
    if (typeof src !== "string" || src.length > 256 * 1024) return false;
    const match = src.match(
      /^data:(image\/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]+={0,2})$/,
    );
    if (!match || match[2].length % 4 || match[2].length < 20) return false;
    return matchesLogoFormat(match[1], atob(match[2].slice(0, 16)));
  }

  function recruitmentLogo({ name = "", logo } = {}) {
    const brand = name.trim();
    let art;
    if (validRecruitmentLogo(logo)) {
      art = `<img alt="" src="${esc(logo)}" draggable="false" style="display:block;width:100%;height:100%;object-fit:contain;border-radius:20%">`;
    } else {
      const glyph = /^flownote$/i.test(brand)
        ? [8, 8, 2, 2, 6, 6, 2, 2, 2, 2]
            .map((n, y) =>
              Array.from(
                { length: n },
                (_, x) =>
                  `<circle cx="${14 + 4 * x}" cy="${10 + 4 * y}" r="1.78"/>`,
              ).join(""),
            )
            .join("") + '<circle cx="41" cy="42" r="4.8" fill="#ffc700"/>'
        : `<text x="28" y="29" text-anchor="middle" dominant-baseline="central"
          font-family="Helvetica Neue,PingFang SC,sans-serif" font-size="32" font-weight="600">${esc([...brand][0]?.toUpperCase() || "?")}</text>`;
      art = `<svg width="100%" height="100%" viewBox="0 0 56 56" fill="#fff">
      <rect width="56" height="56" rx="12" fill="#101010"/>${glyph}</svg>`;
    }
    return `<span class="r-logo" aria-hidden="true">${art}</span>`;
  }

  async function readRecruitmentLogo(file, maxSize = 192) {
    const signature = String.fromCharCode(
      ...new Uint8Array(await file.slice(0, 12).arrayBuffer()),
    );
    if (
      !matchesLogoFormat(file.type, signature) ||
      file.size > 5 * 1024 * 1024
    ) {
      throw new Error("请选择 5 MB 以内的 PNG、JPG 或 WebP 图片");
    }
    try {
      const image = await createImageBitmap(file);
      const canvas = document.createElement("canvas");
      try {
        const scale = Math.min(
          1,
          maxSize / Math.max(image.width, image.height),
        );
        canvas.width = Math.max(1, Math.round(image.width * scale));
        canvas.height = Math.max(1, Math.round(image.height * scale));
        const ctx = canvas.getContext("2d");
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      } finally {
        image.close();
      }
      const png = canvas.toDataURL("image/png");
      if (png.length <= 48000) return png;
      for (const quality of [0.92, 0.78, 0.58, 0.4]) {
        const src = canvas.toDataURL("image/webp", quality);
        if (validRecruitmentLogo(src)) return src;
      }
    } catch {
      /* Keep the previous preview if this image cannot be decoded. */
    }
    throw new Error("无法读取这张图片，请重新选择");
  }
  function createRecruitmentSidebar({
    newPlan,
    research,
    tour,
    refreshChannels,
  }) {
    Object.assign(displayIcons, {
      panel: [
        ".#########.",
        "#..#......#",
        "#..#......#",
        "#..#..#...#",
        "#..#...#..#",
        "#..#....#.#",
        "#..#...#..#",
        "#..#..#...#",
        "#..#......#",
        "#..#......#",
        ".#########.",
      ],
      panelClose: [
        ".#########.",
        "#..#......#",
        "#..#......#",
        "#..#....#.#",
        "#..#...#..#",
        "#..#..#...#",
        "#..#...#..#",
        "#..#....#.#",
        "#..#......#",
        "#..#......#",
        ".#########.",
      ],
      house: [
        ".....#.....",
        "....#.#....",
        "...#...#...",
        "..#.....#..",
        ".#.......#.",
        "##.......##",
        ".#.......#.",
        ".#..###..#.",
        ".#..#.#..#.",
        ".#..#.#..#.",
        ".####.####.",
      ],
      plug: [
        "...#...#...",
        "...#...#...",
        "...#...#...",
        ".#########.",
        "..#.....#..",
        "..#.....#..",
        "..#.....#..",
        "...#...#...",
        "....###....",
        ".....#.....",
        ".....#.....",
      ],
      gear: [
        "....###....",
        "..#.#.#.#..",
        ".#.#...#.#.",
        "..#..#..#..",
        "##..#.#..##",
        "#..#...#..#",
        "##..#.#..##",
        "..#..#..#..",
        ".#.#...#.#.",
        "..#.#.#.#..",
        "....###....",
      ],
      gift: [
        "..##...##..",
        ".#..#.#..#.",
        ".#...#...#.",
        "###########",
        "#....#....#",
        "###########",
        ".#...#...#.",
        ".#...#...#.",
        ".#...#...#.",
        ".#...#...#.",
        ".#########.",
      ],
    });
    const desktop = matchMedia("(min-width:1260px)");
    const mobile = matchMedia("(max-width:800px)");
    const key = "first100.study.sidebar.v1";
    const channels = ["小红书", "抖音"];
    const prefs = { enter: true, expanded: true, channels };
    try {
      Object.assign(prefs, JSON.parse(localStorage.getItem(key)));
    } catch {}
    prefs.channels = channels.filter(
      (c) => Array.isArray(prefs.channels) && prefs.channels.includes(c),
    );
    if (!prefs.channels.length) prefs.channels = channels;
    let expanded = desktop.matches && prefs.expanded;
    function save() {
      try {
        localStorage.setItem(key, JSON.stringify(prefs));
      } catch {
        notify("设置仅在本次会话生效。");
      }
    }
    function toggleButton(kind) {
      const title = expanded ? "收起侧栏" : "展开侧栏";
      return `<button type="button" class="r-rail-toggle ${kind}" data-side="toggle" aria-label="${title}" aria-controls="rSidebar" aria-expanded="${expanded}">${pixels("panel", 20)}${pixels("panelClose", 20)}</button>`;
    }
    function item(id, label, icon, sub = "") {
      return `<button type="button" class="r-side-item" data-side="${id}" aria-label="${esc(label)}">
      ${icon}<span class="r-side-label">${esc(label)}${sub ? `<small>${sub}</small>` : ""}</span>
      ${id === "feedback" || id === "tour" ? pixels("next", 14) : ""}
    </button>`;
    }
    function rail() {
      const name = "本机用户";
      const avatar = `<span class="r-side-avatar">${name ? esc([...name][0]) : pixels("person", 15)}</span>`;
      return `<aside id="rSidebar" class="r-rail${expanded ? " is-open" : ""}" aria-label="工作区侧栏">
      <div class="r-rail-head">
        <button type="button" class="c-brand" data-r="new" aria-label="返回首页">First100</button>
        ${toggleButton("r-rail-fold")}
      </div>
      <div class="r-rail-body">
        <nav class="r-side-main" aria-label="工作区">
          ${item("new", "新建招募", pixels("add", 20))}
          ${item("tasks", "我的研究", pixels("house", 20))}
          ${item("memory", "产品知识库", pixels("form", 19))}
          ${item("integrations", "渠道集成", pixels("plug", 20))}
          ${item("settings", "设置", pixels("gear", 20))}
        </nav>
        <div class="r-side-bottom">
          ${item("feedback", "分享反馈", pixels("gift", 19))}
          ${item("tour", "产品导览", pixels("stars", 20), "FlowNote 示例")}
        </div>
        <div class="r-side-user">${item("account", name || "访客", avatar)}</div>
      </div>
    </aside><div class="r-side-shade" data-side="dismiss" aria-hidden="true"></div>`;
    }
    // A narrow window uses a temporary drawer. Leave both panes mounted so a
    // toggle keeps the draft, selected fields and scroll positions intact.
    function sync(focus = false) {
      const rail = $("#rSidebar");
      if (!rail) return;
      rail.classList.toggle("is-open", expanded);
      const overlay = expanded && !desktop.matches;
      $(".r-top").inert = $(".r-stage").inert = overlay;
      for (const button of $$('[data-side="toggle"]')) {
        button.setAttribute("aria-expanded", String(expanded));
        button.setAttribute("aria-label", expanded ? "收起侧栏" : "展开侧栏");
      }
      if (focus)
        $(
          mobile.matches && !expanded ? ".r-mobile-toggle" : ".r-rail-fold",
        ).focus({ preventScroll: true });
    }
    function toggle(open) {
      expanded = open;
      sync(true);
    }
    function dialog(title, html) {
      popup(title, html, "r-dialog r-side-dialog");
      const pop = $("#pop");
      pop.addEventListener("close", () =>
        pop.querySelectorAll("video").forEach((v) => v.pause()),
      );
      pop.scrollTop = 0;
      pop.querySelector(".close").innerHTML = pixels("close", 14);
      return pop;
    }
    function preferences(integrations) {
      const check = (value, label, selected) =>
        `<label class="r-pref">${label}<input type="checkbox" name="${value}" ${selected ? "checked" : ""}></label>`;
      const choices = integrations
        ? `<p>选择报告中的推荐渠道。要用自己的账号检索小红书和抖音，请先在浏览器安装 First100 连接器并登录对应平台。</p>
           <p><a href="/browser-connector.zip" download>下载浏览器连接器</a> · 解压后在 Chrome 扩展管理页启用开发者模式，选择「加载已解压的扩展程序」。安装一次后，工作台会在你点击开始招募或开始建联时打开任务页。</p>
           ${channels.map((c) => check(c, c, prefs.channels.includes(c))).join("")}`
        : check("expanded", "桌面端默认展开侧栏", prefs.expanded) +
          check("enter", "按 Enter 发送消息", prefs.enter);
      const pop = dialog(
        integrations ? "渠道集成" : "设置",
        `<form>${choices}
      <div class="r-controls"><small role="status"></small><button class="r-btn r-primary" type="submit">保存</button></div>
    </form>`,
      );
      pop.querySelector("form").onsubmit = (e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        if (integrations) {
          const chosen = channels.filter((c) => data.has(c));
          if (!chosen.length) {
            pop.querySelector("small").textContent = "请至少选择一个渠道。";
            return;
          }
          prefs.channels = chosen;
          refreshChannels();
        } else {
          const changed = prefs.expanded !== data.has("expanded");
          prefs.expanded = data.has("expanded");
          prefs.enter = data.has("enter");
          if (changed && desktop.matches) {
            expanded = prefs.expanded;
            sync();
          }
        }
        closepop();
        save();
      };
    }
    function feedback() {
      const pop = dialog(
        "分享反馈",
        `<textarea rows="4" maxlength="1000" aria-label="反馈内容" placeholder="希望我们改进什么？"></textarea>
      <div class="r-controls"><small role="status">复制后可自行分享。</small><button class="r-btn r-primary" disabled>复制反馈</button></div>`,
      );
      const field = pop.querySelector("textarea"),
        copy = pop.querySelector(".r-primary"),
        status = pop.querySelector("small");
      field.oninput = () => {
        copy.disabled = !field.value.trim();
        status.textContent = "复制后可自行分享。";
      };
      copy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(field.value.trim());
          status.textContent = "反馈已复制。";
        } catch {
          field.select();
          status.textContent = "请手动复制选中的内容。";
        }
      };
      field.focus();
    }
    function profile() {
      dialog(
        "本机工作台",
        `<p>研究任务和草稿保存在这台 Mac 上。</p><p>First100 Agent · ${esc(model)}</p><div class="r-controls">${primary("tasks", "我的研究")}</div>`,
      );
    }
    function init() {
      const actions = {
        new: newPlan,
        tasks: research,
        memory: () => navigate("memory"),
        integrations: () => preferences(true),
        settings: () => preferences(false),
        tour,
        feedback,
        account: profile,
      };
      document.addEventListener("click", (e) => {
        const button = e.target.closest("[data-side]");
        if (!button) return;
        const name = button.dataset.side;
        if (name === "toggle") return toggle(!expanded);
        if (!desktop.matches && expanded) toggle(false);
        actions[name]?.();
      });
      document.addEventListener("keydown", (e) => {
        if (
          e.key === "Escape" &&
          expanded &&
          $("#rSidebar") &&
          !$("dialog[open]")
        ) {
          e.preventDefault();
          toggle(false);
        }
      });
      desktop.addEventListener("change", () => {
        expanded = desktop.matches && prefs.expanded;
        sync();
      });
    }
    return {
      rail,
      menu: () => toggleButton("r-mobile-toggle"),
      sync,
      init,
      prefs,
    };
  }

  function recruitmentExampleCover() {
    const mark = [8, 8, 2, 2, 6, 6, 2, 2, 2, 2]
      .map((n, y) =>
        Array.from(
          { length: n },
          (_, x) => `<circle cx="${14 + 4 * x}" cy="${10 + 4 * y}" r="1.78"/>`,
        ).join(""),
      )
      .join("");
    const peaks = [
      0, 0, 1, 3, 6, 4, 2, 1, 3, 7, 10, 8, 4, 7, 6, 2, 1, 3, 5, 3, 1, 1, 2, 5,
      8, 6, 4, 2, 1, 0, 0,
    ];
    const wave = peaks
      .map((height, i) => {
        const x = 25 + i * 12;
        return `<path stroke="${i >= 18 && i <= 25 ? "#ffc700" : i > 25 ? "#b7b7b7" : "#151515"}" d="M${x} ${144 - height * 8}v${height * 16 || 0.1}"/>`;
      })
      .join("");
    const art = `<svg xmlns="http://www.w3.org/2000/svg" width="720" height="288" viewBox="0 0 720 288">
    <defs>
      <pattern id="grid" patternUnits="userSpaceOnUse" x="13" y="0" width="24" height="24">
        <circle cx="12" cy="12" r="1.6" fill="#dadad7"/>
      </pattern>
      <linearGradient id="paper" x2="0.15" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#fafafa"/></linearGradient>
    </defs>
    <rect width="720" height="288" fill="#f7f7f5"/>
    <rect width="720" height="288" fill="url(#grid)"/>
    <g stroke-linecap="round" stroke-width="8">${wave}</g>
    <path d="M235 53v182" stroke="#1b1b1b" stroke-width="2"/>
    <circle cx="235" cy="53" r="10" fill="#ffc700" stroke="#101010" stroke-width="3"/>
    <rect x="440" y="46" width="235" height="194" rx="20" transform="rotate(10 557 143)" fill="#181818"/>
    <rect x="420" y="47" width="241" height="196" rx="20" transform="rotate(3 540 145)" fill="#ffc700"/>
    <g transform="translate(400 51) rotate(-6 120 98)">
      <rect y="6" width="240" height="196" rx="19" fill="#201c1124"/>
      <rect width="240" height="196" rx="19" fill="url(#paper)" stroke="#dadad7" stroke-width="2"/>
      <g transform="translate(23 21) scale(.82)" fill="white">
        <rect width="56" height="56" rx="12" fill="#101010"/>${mark}
        <circle cx="41" cy="42" r="4.8" fill="#ffc700"/>
      </g>
      <text x="81" y="55" font-family="Helvetica Neue,Arial,sans-serif" font-weight="600" font-size="30" letter-spacing="-1" fill="#101010">FlowNote</text>
      <path d="M24 84H216" stroke="#dededb" stroke-width="2"/>
      <path d="M20 119h125v23H20z" fill="#ffdc58"/>
      <g stroke="#191919" stroke-width="8" stroke-linecap="round">
        <path d="M29 105h78m19 0h75 M29 131h48m20 0h39 M29 157h60"/>
        <path d="M110 157h63" stroke="#c5c5c3"/>
      </g>
    </g>
  </svg>`;
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(art);
  }
  const intakeLabels = {
    logo: "产品 Logo",
    cover: "产品主视觉",
    name: "产品名称",
    category: "产品类别",
    url: "产品网址",
    summary: "产品简介",
    features: "核心功能",
    scenes: "使用场景",
    goal: "验证目标",
    focus: "体验重点",
    days: "测试周期",
    region: "渠道分发",
    benefit: "共创权益",
    benefitDetail: "权益内容",
    claim: "领取方式",
    bindCard: "需要绑卡",
    renew: "自动续费",
  };
  function intakeUpdate(state, changes) {
    const d = state.product;
    for (const [key, val] of Object.entries(changes)) {
      if (!Object.hasOwn(intakeLabels, key)) continue;
      const text = String(val ?? "").trim();
      if (key === "goal") changeGoal(text);
      else if (key === "days") d.days = Number(text);
      else if (key === "features")
        d.features = [
          ...new Set(
            text
              .split(/[、，,;；\n]/)
              .map((v) => v.trim())
              .filter(Boolean),
          ),
        ];
      else if (key === "bindCard" || key === "renew")
        d[key] = typeof val === "boolean" ? val : undefined;
      else d[key] = text;
    }
  }
  function intakeView(state, goals) {
    const d = state.product,
      missing = intakeMissing(state);
    const heading = (
      icon,
      title,
      key,
    ) => `<div class="ri-heading"><h2>${pixels(icon, 18)}${title}</h2>
    <button type="button" data-edit="${key}" title="编辑${title}" aria-label="编辑${title}">${pixels("pen", 14)}</button></div>`;
    const label = (key) => `<span class="ri-label">${intakeLabels[key]}</span>`;
    function control(
      key,
      {
        list,
        lines,
        type = "text",
        placeholder = "待补充",
        display = d[key],
      } = {},
    ) {
      if (state.done) placeholder = "待确认";
      const attrs = `name="${key}" aria-label="${intakeLabels[key]}"`;
      if (list) {
        const choices = [
          ...new Set(
            [...list, display].filter((v) => v !== undefined && v !== ""),
          ),
        ];
        return `<span class="ri-picker"><select ${attrs}>
        ${display === undefined || display === "" || key === "bindCard" || key === "renew" ? `<option value="" ${display == null || display === "" ? "selected" : ""}>${placeholder}</option>` : ""}
        ${choices.map((v) => `<option value="${esc(v)}" ${v === display ? "selected" : ""}>${typeof v === "boolean" ? (v ? "是" : "否") : esc(v)}</option>`).join("")}
      </select>${pixels("down", 12)}</span>`;
      }
      if (lines)
        return `<textarea ${attrs} rows="${lines}" placeholder="${placeholder}" maxlength="6000">${esc(display)}</textarea>`;
      return `<input ${attrs} type="${type}" placeholder="${placeholder}" value="${esc(display)}" ${type === "number" ? 'min="1" step="1"' : type === "url" ? 'maxlength="2000"' : 'maxlength="100"'}>`;
    }
    const field = (key, value, showLabel = true) =>
      `<label class="ri-field ${missing.includes(key) ? "ri-empty" : ""}" data-field="${key}">${showLabel ? label(key) : ""}${value}</label>`;
    function imageField(key) {
      const logo = key === "logo",
        src = d.cover || (d.exampleArt ? recruitmentExampleCover() : "");
      const art = logo
        ? recruitmentLogo({ ...d, name: d.exampleArt ? "FlowNote" : d.name })
        : `<img alt="产品主视觉" src="${esc(src)}">`;
      const empty = logo ? !d.name && !d.logo : !src;
      if (state.done && empty)
        return `<span class="ri-media ri-empty">暂无图片</span>`;
      const hint =
        (state.done ? "" : empty ? "上传" : "替换") + intakeLabels[key];
      return `<button type="button" data-field="${key}" class="ri-media ${empty ? "ri-empty" : ""}" aria-label="${hint}" title="${hint}">
      ${empty ? pixels("upload", 16) + (logo ? "" : hint) : art}
    </button><input name="${key}" type="file" accept="image/png,image/jpeg,image/webp" hidden>`;
    }
    return `<div class="r-intake">
    <div class="ri-title"><h1>确认产品信息</h1><output aria-live="polite"></output></div>
    <div class="ri-cards">
      <section class="r-intake-card ri-brand">
        ${heading("cube", "产品基础信息", "name")}
        <div class="ri-id">${imageField("logo")}
          <div>${field("name", control("name", { placeholder: "产品名称" }), false)}
          ${field("category", control("category", { placeholder: "产品类别" }), false)}</div>
        </div>
        ${field("url", pixels("link", 14) + control("url", { type: "url", placeholder: "填写产品网址" }), false)}
        ${field("summary", control("summary", { lines: 2 }))}
        <div class="ri-hero">${label("cover")}${imageField("cover")}</div>
      </section>
      <section class="r-intake-card ri-use">
        ${heading("focus", "产品功能与验证", "features")}
        <div class="ri-field" data-field="features">${label("features")}
          <button type="button" class="ri-tags" data-edit="features" aria-label="编辑核心功能"></button>
          ${control("features", { lines: 2, display: d.features.join("、"), placeholder: "用顿号分隔多项功能" })}
        </div>
        ${field("scenes", control("scenes", { lines: 1 }))}
        ${field("goal", control("goal", { list: goals, display: state.goal, placeholder: "选择验证目标" }))}
        ${field("focus", control("focus", { list: ["完整体验", ...d.features] }))}
      </section>
      <section class="r-intake-card ri-offer">
        ${heading("gift", "测试方案与权益", "days")}
        ${field("days", `<span class="ri-days">${control("days", { type: "number" })}天</span>`)}
        ${["region", "benefit", "benefitDetail", "claim"].map((k) => field(k, control(k))).join("")}
        ${["bindCard", "renew"].map((k) => field(k, control(k, { list: [true, false], placeholder: "请选择" }))).join("")}
      </section>
    </div>
    <div class="ri-footer">
      <span class="ri-note">${btn("edit-plan", "研究设置 · " + plan.count + " 人", "form", "r-inline")}</span>${btn("save", "保存草稿", "", "r-inline")}
      <button type="button" class="r-btn r-primary" data-r="confirm-info"></button>
    </div>
  </div>`;
  }
  function bindIntake(state, onEdited, onError) {
    const root = $(".r-intake");
    const input = (k) => root.querySelector(`[name="${k}"]`);
    const total = Object.keys(intakeLabels).length;
    const features = input("features"),
      tags = root.querySelector(".ri-tags");
    function paintTags() {
      tags.innerHTML =
        state.product.features.map((f) => `<span>${esc(f)}</span>`).join("") ||
        (state.done ? "待确认" : "添加核心功能");
      tags.hidden = false;
      features.hidden = true;
    }
    function status() {
      const missing = intakeMissing(state);
      root.querySelector("output").textContent =
        `已填写 ${total - missing.length} / ${total}`;
      root.querySelector('[data-r="confirm-info"]').innerHTML =
        "确认并生成画像报告" + pixels("next", 16);
      root
        .querySelectorAll("[data-field]")
        .forEach((el) =>
          el.classList.toggle("ri-empty", missing.includes(el.dataset.field)),
        );
    }
    function focus(key) {
      const el = input(key);
      if (el.type === "file") return el.click();
      if (el === features) {
        features.hidden = false;
        tags.hidden = true;
      }
      el.focus();
      if (el.matches("input,textarea")) el.select();
      if (el.matches("select") && typeof el.showPicker === "function") {
        try {
          el.showPicker();
        } catch {
          /* Keyboard navigation still works. */
        }
      }
    }
    async function replaceImage(key, file) {
      if (!file) return;
      const button = root.querySelector(`[data-field="${key}"]`);
      button.disabled = true;
      try {
        const src = await readRecruitmentLogo(
          file,
          key === "cover" ? 800 : 192,
        );
        if (!root.isConnected) return;
        intakeUpdate(state, { [key]: src });
        button.innerHTML =
          key === "logo"
            ? recruitmentLogo(state.product)
            : `<img alt="产品主视觉" src="${esc(src)}">`;
        button.title = "替换" + intakeLabels[key];
        button.setAttribute("aria-label", button.title);
        status();
        onEdited(key);
      } catch (e) {
        if (root.isConnected) onError(e.message);
      } finally {
        button.disabled = false;
      }
    }
    if (state.done) {
      paintTags();
      root.querySelector("output").textContent = "已确认";
      root.querySelectorAll(".ri-heading button").forEach((el) => el.remove());
      root
        .querySelectorAll("input,textarea")
        .forEach((el) => (el.readOnly = true));
      root
        .querySelectorAll("button,select")
        .forEach((el) => (el.disabled = true));
      root
        .querySelectorAll(".ri-media")
        .forEach((el) => el.removeAttribute("title"));
      root.querySelector(".ri-footer").innerHTML = primary(
        "step:3",
        "查看画像报告",
      );
      return;
    }
    root.onclick = (e) => {
      const b = e.target.closest("[data-edit],.ri-media");
      if (b) focus(b.dataset.edit || b.dataset.field);
    };
    root.oninput = ({ target: el }) => {
      if (!el.name || el.type === "file") return;
      const value = ["bindCard", "renew"].includes(el.name)
        ? el.value === ""
          ? undefined
          : el.value === "true"
        : el.value;
      intakeUpdate(state, { [el.name]: value });
      status();
      onEdited(el.name);
    };
    root.onchange = ({ target: el }) => {
      if (el.type === "file") {
        replaceImage(el.name, el.files[0]);
        el.value = "";
        return;
      }
      if (el.name === "features") {
        const d = state.product,
          select = input("focus");
        const choices = ["完整体验", ...d.features];
        if (!choices.includes(d.focus)) d.focus = "完整体验";
        select.replaceChildren(
          ...choices.map((v) => new Option(v, v, false, v === d.focus)),
        );
      }
      onEdited(el.name);
    };
    root.onkeydown = (e) => {
      if (
        e.key === "Enter" &&
        !e.isComposing &&
        e.target.matches("input,textarea") &&
        !e.shiftKey
      )
        e.target.blur();
    };
    features.onblur = paintTags;
    paintTags();
    status();
    const composer = $("#rWrite");
    if (composer) {
      const receive = (file) => {
        const key = ["cover", "logo"].find((k) =>
          intakeMissing(state).includes(k),
        );
        if (key) replaceImage(key, file);
        else onError("请点击右侧的 Logo 或产品主视觉来替换图片。");
      };
      composer.ondragover = (e) => {
        if (e.dataTransfer.types.includes("Files")) e.preventDefault();
      };
      composer.ondrop = (e) => {
        if (e.dataTransfer.files.length) {
          e.preventDefault();
          receive(e.dataTransfer.files[0]);
        }
      };
      composer.onpaste = (e) => {
        if (e.clipboardData.files.length) {
          e.preventDefault();
          receive(e.clipboardData.files[0]);
        }
      };
    }
    return focus;
  }
  function createRecruitmentVoice({ onText, onStatus }) {
    let session = null;
    const errors = {
      "not-allowed": "未获麦克风权限，请允许访问或改用文字输入。",
      "service-not-allowed": "语音服务不可用，请改用文字输入。",
      "audio-capture": "无法使用麦克风，请检查设备或改用文字输入。",
      "language-not-supported": "当前浏览器不支持中文识别，请改用文字输入。",
      network: "语音识别连接失败，请检查网络或改用文字输入。",
      "no-speech": "没有听到声音，请重试或改用文字输入。",
    };
    function finish(current, code, abort = false) {
      if (session !== current) return;
      session = null;
      const { recognizer } = current;
      recognizer.onstart =
        recognizer.onresult =
        recognizer.onerror =
        recognizer.onend =
          null;
      if (abort) {
        try {
          recognizer.abort();
        } catch {
          /* Already disconnected. */
        }
      }
      if (code)
        onStatus(
          "error",
          errors[code] || "语音识别中断，请重试或改用文字输入。",
        );
      else onStatus("idle", "");
    }
    function start() {
      if (session) return;
      const Recognition =
        typeof window !== "undefined" &&
        (window.SpeechRecognition || window.webkitSpeechRecognition);
      if (!Recognition) {
        onStatus("error", "当前浏览器不支持语音识别，请改用文字输入。");
        return;
      }
      let recognizer;
      try {
        recognizer = new Recognition();
        recognizer.lang = "zh-CN";
        recognizer.continuous = true;
        recognizer.interimResults = true;
      } catch {
        onStatus("error", errors["service-not-allowed"]);
        return;
      }
      const current = { recognizer, text: "", stopping: false };
      session = current;
      recognizer.onstart = () => {
        if (session === current && !current.stopping) onStatus("listening", "");
      };
      recognizer.onresult = (event) => {
        if (session !== current) return;
        // Results already include earlier final segments and the latest interim tail.
        const text = Array.from(event.results, (r) => r[0]?.transcript || "")
          .join("")
          .trim();
        if (!text || text === current.text) return;
        current.text = text;
        onText(text);
      };
      recognizer.onerror = (event) => finish(current, event.error || "unknown");
      recognizer.onend = () => finish(current, current.text ? "" : "no-speech");
      onStatus("starting", "");
      if (session !== current || current.stopping) return;
      try {
        recognizer.start();
      } catch (err) {
        const denied =
          err.name === "NotAllowedError" || err.name === "SecurityError";
        finish(current, denied ? "not-allowed" : "service-not-allowed", true);
      }
    }
    function stop() {
      const current = session;
      if (!current || current.stopping) return;
      current.stopping = true;
      onStatus("stopping", "");
      if (session !== current) return;
      // Keep listening for the final result until the browser raises end.
      try {
        current.recognizer.stop();
      } catch {
        finish(current, current.text ? "" : "no-speech", true);
      }
    }
    function cancel() {
      if (session) finish(session, "", true);
    }
    return { start, stop, cancel, active: () => session !== null };
  }

  // Desktop welcome graphic. The grid lies on a tilted sphere, with a moving
  // relief and varying ink density. The back of the orbit is hidden by the mesh.
  function recruitmentOrb(canvas) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const { PI, sin, cos, sqrt } = Math,
      turn = 2 * PI;
    const style = getComputedStyle(canvas);
    const paper = style.getPropertyValue("--r-chat").trim() || "#fbfbfb";
    const ink = "#161616",
      accent = style.getPropertyValue("--c-yellow").trim() || "#ffc700";
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame,
      previous = 0,
      clock = 0,
      drawnWidth = 0,
      disposed = false;
    const bands = 102,
      columns = 198;
    const rings = Array.from({ length: bands }, (_, i) => {
      const a = ((i + 0.5) * PI) / bands;
      return [sin(a), cos(a)];
    });
    const meridians = Array.from({ length: columns }, (_, i) => [
      cos((turn * i) / columns),
      sin((turn * i) / columns),
    ]);
    const orbitAngle = -0.416,
      major = 207,
      minor = 52;
    const markers = [
      [-0.8, -0.32, 4.25],
      [0.32, -0.26, 5.3],
      [0.06, 0.53, 3.8],
    ];
    function dot(x, y, r, color, border, width) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, turn);
      if (color) {
        ctx.fillStyle = color;
        ctx.fill();
      }
      if (border) {
        ctx.strokeStyle = border;
        ctx.lineWidth = width;
        ctx.stroke();
      }
    }
    function orbit(front, t) {
      ctx.save();
      ctx.rotate(orbitAngle);
      ctx.beginPath();
      ctx.ellipse(0, 0, major, minor, 0, front ? 0 : PI, front ? PI : turn);
      if (front) {
        ctx.strokeStyle = paper;
        ctx.lineWidth = 2.6;
        ctx.stroke();
      }
      ctx.strokeStyle = front ? "#868686" : "#aaa";
      ctx.lineWidth = 0.75;
      ctx.stroke();
      if (!front) dot(major * cos(-0.36), minor * sin(-0.36), 2.6, ink);
      const a = 3.08 + (t * turn) / 14;
      if (sin(a) > 0 === front)
        dot(major * cos(a), minor * sin(a), 5.8, accent, paper, 1.4);
      ctx.restore();
    }
    function draw(t) {
      ctx.setTransform(canvas.width / 438, 0, 0, canvas.height / 340, 0, 0);
      ctx.clearRect(0, 0, 438, 340);
      ctx.save();
      ctx.translate(219, 320);
      ctx.scale(1, 0.1);
      const shadow = ctx.createRadialGradient(0, 0, 0, 0, 0, 132);
      shadow.addColorStop(0, "#11111121");
      shadow.addColorStop(1, "#11111100");
      ctx.fillStyle = shadow;
      ctx.fillRect(-132, -132, 264, 264);
      ctx.restore();
      ctx.translate(219, 163);
      orbit(false, t);

      const tilt = 0.37 + 0.075 * sin(t * 0.31),
        depth = 0.5 + 0.055 * sin(t * 0.5);
      const axis = sqrt(1 - depth * depth),
        tx = sin(tilt),
        ty = cos(tilt);
      const phase = t * 0.115,
        cp = cos(phase),
        sp = sin(phase);
      const ripple = t * 0.7;
      function radius(x, y, z) {
        return (
          139 +
          4.7 * sin(4 * x + 3 * y + ripple) * cos(3 * y - 2 * z - 0.45 * t) +
          3.4 * sin(5 * y - 3 * z + 0.52 * t) * cos(3 * x + 0.24 * t)
        );
      }
      // Match the orbit mask to the changing silhouette at the horizon.
      ctx.beginPath();
      for (const [x, y] of meridians) {
        const r = radius(x, y, 0);
        ctx.lineTo(x * r, y * r);
      }
      ctx.closePath();
      ctx.fillStyle = paper;
      ctx.fill();

      ctx.fillStyle = ink;
      ctx.beginPath();
      for (const [s, c] of rings) {
        const radial = s * cp,
          side = s * sp,
          base = c * depth;
        for (const [u, v] of meridians) {
          const a = radial * u - side * v,
            b = side * u + radial * v;
          const z = base + axis * b;
          if (z < 0) continue;
          const h = c * axis - b * depth;
          const x = ty * a + tx * h,
            y = ty * h - tx * a,
            r = radius(x, y, z);
          const wave = sin(
            7 * x +
              11 * y +
              4 * z +
              1.8 * sin(4 * x - 2 * y + t * 0.47) -
              ripple,
          );
          const tone =
            0.5 + 0.36 * wave + 0.14 * sin(9 * y - 4 * z + 5 * x + t * 0.58);
          const size =
            (0.47 + tone * 0.99) * (0.66 + 0.34 * sqrt(z)) * (0.69 + 0.31 * s);
          ctx.moveTo(x * r + size, y * r);
          ctx.arc(x * r, y * r, size, 0, turn);
        }
      }
      ctx.fill();
      markers.forEach(([x, y, r], i) => {
        const a = t * 0.55 + i * 2;
        x += 0.047 * sin(a);
        y += 0.035 * sin(a * 1.1);
        const distance = radius(x, y, sqrt(1 - x * x - y * y));
        const pulse = 0.5 + 0.5 * sin(t * 2.3 + i * 1.6);
        dot(
          x * distance,
          y * distance,
          r + 2.5 + 2.6 * pulse,
          null,
          accent,
          0.5,
        );
        dot(x * distance, y * distance, r, accent, paper, 1.7);
      });
      orbit(true, t);
    }

    function resize() {
      const ratio = Math.min(2.5, Math.max(2, window.devicePixelRatio || 1));
      const width = Math.round(canvas.clientWidth * ratio);
      if (!width || disposed || drawnWidth === width) return;
      drawnWidth = width;
      canvas.width = width;
      canvas.height = Math.round((width * 340) / 438);
      draw(clock);
    }
    function tick(time) {
      if (disposed || motion.matches || document.hidden) return;
      if (!previous) previous = time;
      const dt = time - previous;
      if (dt >= 32) {
        previous = time;
        clock += Math.min(dt, 100) / 1000;
        draw(clock);
      }
      frame = requestAnimationFrame(tick);
    }
    function sync() {
      cancelAnimationFrame(frame);
      previous = 0;
      if (!motion.matches && !document.hidden)
        frame = requestAnimationFrame(tick);
    }
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    motion.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);
    resize();
    sync();
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      motion.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", sync);
    };
  }

  // The orb and the smaller follow-up control use the same speech session.
  displayIcons.mic = [
    "......###......",
    ".....#...#.....",
    "....#.....#....",
    "....#.....#....",
    "....#.....#....",
    ".#..#.....#..#.",
    ".#..#.....#..#.",
    ".#...#...#...#.",
    "..#...###...#..",
    "..#.........#..",
    "...##.....##...",
    ".....#####.....",
    ".......#.......",
    ".......#.......",
    "....#######....",
  ];

  const recruitmentVoiceInvite = "欢迎与我直接对话";
  function recruitmentVoiceButton(small = false) {
    const mic = `<span class="rv-mic" aria-hidden="true">${pixels("mic", small ? 21 : 25)}<i></i></span>`;
    return `<button type="button" class="${small ? "rv-mini" : "rv-start"}" data-r="voice" aria-label="开始语音对话" aria-pressed="false">
    ${
      small
        ? mic
        : `<span class="rv-orb"><canvas width="876" height="680" aria-hidden="true"></canvas>${mic}</span>
      <span class="rv-invite">${recruitmentVoiceInvite}</span>`
    }
  </button>`;
  }

  function recruitmentStartPanel(intro, ask, composer) {
    return `<section class="r-talk rv-panel" aria-label="介绍你的产品">
    <div class="rv-body">
      <div class="rv-greeting"><p>${intro}</p><h1>${ask}</h1></div>
      ${recruitmentVoiceButton()}
      ${composer}
    </div>
  </section>`;
  }
  const stages = workflow.map(([, label]) => label);
  const chapters = stages.map((stage, i) => `0${i + 1}　${stage}`);
  const goals = [
    "需求验证",
    "易用性",
    "核心功能",
    "持续使用",
    "付费意愿",
    "竞品对比",
    "查找 Bug",
    "交给 AI 推荐",
  ];
  const goalIcons = [
    "focus",
    "cursor",
    "cube",
    "repeat",
    "coin",
    "compare",
    "bug",
    "stars",
  ];
  const methods = ["粘贴产品链接", "上传产品资料", "直接描述产品"];
  const checks = ["识别产品类型", "提取核心功能", "分析潜在使用场景"];
  const introduction = (brand, end) =>
    `你好，我是 ${brand}，<span>你的首批用户招募助手${end}</span>`;
  const intro = introduction("First100", "。");
  const welcome = introduction("<mark>First100</mark>", "");
  const scope = "我可以帮你分析产品、找到目标用户，并制定共创招募计划。";
  const ask = "快来和我分享你的产品吧";
  const desktopInput = matchMedia("(min-width:801px)");
  const startTip = () => "粘贴链接、上传资料或描述产品，任选一种即可。";
  const question = "你希望通过这次招募，重点验证什么？";
  const hint = "如果产品还处于早期阶段，我建议优先验证用户是否真的需要它。";
  const planIntro = "我为你准备了三组共创者画像。";
  const px = pixels;
  const wave = `<svg class="r-wave" viewBox="0 0 36 28" width="36" height="28" fill="currentColor" aria-hidden="true">${[1, 3, 5, 3, 7, 5, 3, 1, 3].map((h, x) => `<g>${Array.from({ length: h }, (_, i) => `<circle cx="${2 + x * 4}" cy="${14 + 4 * i - 2 * (h - 1)}" r="1.48"/>`).join("")}</g>`).join("")}</svg>`;
  const userLine = (txt) =>
    `<div class="r-user"><span>${esc(txt)}</span><i aria-label="用户">${px("person", 16)}</i></div>`;
  const btn = (act, label, ic = "", kind = "") =>
    `<button type="button" class="r-btn ${kind}" data-r="${act}">${ic ? px(ic) : ""}${label}</button>`;
  const tool = (act, label, ic, size = 17) =>
    `<button type="button" class="r-icon" data-r="${act}" aria-label="${esc(label)}" title="${esc(label)}">${px(ic, size)}</button>`;
  const primary = (act, label) =>
    btn(act, label + px("next", 18), "", "r-primary");
  const tags = (arr) => arr.map((s) => `<span>${esc(s)}</span>`).join("");
  function syncProductTitle() {
    const label = state.product?.name?.trim() || "新建招募";
    const title = $(".r-assistant-name");
    title.textContent = title.title = label;
    document.title = `${stages[state.step - 1]} · ${label}`;
  }
  function bar() {
    const { step, done, product } = state;
    return `<header class="r-top">
      <div class="r-top-start">${sidebar.menu()}<button type="button" class="r-home" data-r="new" title="返回首页" aria-label="返回首页"><span class="r-assistant">${wave}<span class="r-assistant-name"></span></span></button></div>
      <nav id="tabs" aria-label="研究进度">${stages
        .map((label, i) => {
          const n = i + 1;
          const enabled =
            done ||
            n === 1 ||
            (n === 2 && product) ||
            (n === 3 && state.infoConfirmed);
          return `<button type="button" data-r="step:${n}" aria-label="0${n} ${label}" title="${chapters[i]}" ${step === n ? 'aria-current="step"' : ""} ${enabled ? "" : "disabled"}><b>0${n}</b><span>${label}</span></button>`;
        })
        .join("")}</nav>
      <div class="r-tools">FIRST100</div>
    </header>`;
  }
  function showCurrent() {
    const nav = $("#tabs"),
      current = nav?.querySelector("[aria-current]");
    if (!current) return;
    if (matchMedia("(max-width:1030px)").matches) {
      const slots = Math.min(
        stages.length,
        Math.max(2, Math.floor(nav.clientWidth / 98)),
      );
      nav.style.setProperty("--slots", slots);
      const first = Math.max(0, state.step - 1 - Math.floor((slots - 1) / 2));
      nav.scrollLeft = (first * nav.clientWidth) / slots;
    } else {
      const center =
        current.getBoundingClientRect().left + current.offsetWidth / 2;
      nav.scrollLeft +=
        center - nav.getBoundingClientRect().left - nav.clientWidth / 2;
    }
  }
  function selectStage(step) {
    state.step = step;
    state.done = !preparing(task);
    if (step < 4 || !$("#pane")) return render();
    $("#tabs [aria-current]")?.removeAttribute("aria-current");
    $(`#tabs [data-r="step:${step}"]`).setAttribute("aria-current", "step");
    syncProductTitle();
    showCurrent();
    $("#pane").setAttribute("aria-label", stages[step - 1]);
    const prev = $("#rWrite .r-inline");
    prev.dataset.r = "step:" + (step - 1);
  }
  function talk() {
    if (!task && desktopInput.matches)
      return recruitmentStartPanel(
        welcome,
        state.retest ? "继续验证 " + esc(state.retest) : ask,
        composer(),
      );
    return `<section class="r-talk" aria-label="招募对话">
      <div class="r-stream">
        <div class="r-scroll" tabindex="0" role="log" aria-label="对话记录" aria-live="polite" aria-relevant="additions">
          <div class="r-history">${thread()}</div>
        </div>
        <button class="r-latest" data-r="latest" hidden>${px("up", 14)}回到最新</button>
      </div>
      ${composer()}
    </section>`;
  }
  function bindThread(targetStep) {
    const el = $(".r-scroll"),
      jump = $(".r-latest"),
      body = $(".r-history");
    let pinned = true;
    function update() {
      pinned = el.scrollHeight - el.clientHeight - el.scrollTop < 12;
      jump.hidden = pinned;
      el.classList.toggle("r-earlier", el.scrollTop > 4);
    }
    function latest() {
      el.scrollTop = el.scrollHeight;
      update();
    }
    jump.onclick = latest;
    el.onscroll = update;
    scrollObserver = new ResizeObserver(() => {
      if (pinned) latest();
      else update();
    });
    scrollObserver.observe(el);
    scrollObserver.observe(body);
    const earlier =
      targetStep &&
      [...body.querySelectorAll(`[data-turn="${targetStep}"]`)].pop();
    if (earlier) {
      el.scrollTop =
        earlier.getBoundingClientRect().top -
        el.getBoundingClientRect().top -
        20;
      update();
    } else latest();
  }
  function productHeading() {
    const { product: d, step, done } = state;
    const showInfo =
      state.briefOpen?.[step] ??
      (step === 3 &&
        matchMedia("(min-width:1071px) and (min-height:700px)").matches);
    return `<div class="r-identity">
      ${recruitmentLogo(d)}
      <div class="r-brand-copy">
        <h1>${esc(d.name)}</h1>
        <p>${esc(d.category)}</p>
      </div>
      <button type="button" class="r-brief" aria-expanded="${showInfo}" aria-controls="rProductInfo">产品信息${px("down", 14)}</button>
      ${done ? "" : `<button class="r-edit-info" type="button" data-r="edit-product" aria-label="修改信息" title="修改产品信息与 Logo">${px("pen", 15)}<span>修改信息</span></button>`}
      <div class="r-product-info" id="rProductInfo" ${showInfo ? "" : "hidden"}>
        <dl class="r-product">
          <dt>${px("form", 16)}<span>产品简介</span></dt><dd>${esc(d.summary)}</dd>
          <dt>${px("cube", 16)}<span>核心功能</span></dt><dd class="r-tags">${tags(d.features)}</dd>
          <dt>${px("people", 16)}<span>使用场景</span></dt><dd>${esc(d.scenes)}</dd>
        </dl>
        ${channelSuggestions()}
      </div>
    </div>`;
  }
  function goalOptions(selected) {
    return `<div class="r-goals">${goals.map((g, i) => `<button type="button" data-r="goal:${i}" aria-pressed="${selected === g}">${px(goalIcons[i], 18)}<span>${g}</span>${px("next", 15)}</button>`).join("")}</div>`;
  }
  function goalView() {
    const label = activeGoal();
    const ix = goals.indexOf(label);
    const title = `${px(goalIcons[ix] || "focus", 18)}${esc(label)}`;
    if (state.done) return `<span class="r-read-goal">${title}</span>`;
    return `<details class="r-goal-pick">
      <summary aria-label="验证目标 · ${esc(label)}" title="切换验证目标">${title}${px("down", 14)}</summary>
      <section>
        <h3>${question}</h3><p>${hint}</p>
        ${goalOptions(state.goal)}
      </section>
    </details>`;
  }
  function planView() {
    const { product: d, done } = state;
    return `<section class="r-card r-plan">
      <div class="r-plan-title">
        <h2>共创者画像报告</h2>${goalView()}<p>${meta(d)}</p>
      </div>
      ${recruitmentTable(d, activeGoal())}
      <div class="r-controls">
        <button type="button" class="r-btn" data-r="people" aria-expanded="false" aria-controls="rAudience">${px("people")}查看详细画像</button>
        ${done ? `<div class="r-status">${px("check")}画像已确认</div>` + primary("step:4", "查看宣传素材") : btn("quota", "调整名额", "sliders") + btn("edit-plan", "修改方案", "pen") + primary("confirm-report", "确认画像报告")}
      </div>
    </section>`;
  }
  function toggleProfiles() {
    const button = $('[data-r="people"]');
    const expand = button.getAttribute("aria-expanded") !== "true";
    $$("#rAudience .r-extra").forEach((row) => (row.hidden = !expand));
    button.setAttribute("aria-expanded", String(expand));
    button.innerHTML =
      px("people") + (expand ? "收起详细画像" : "查看详细画像");
    if (expand) $("#rAudience").scrollIntoView({ block: "start" });
  }
  function openPersona(index) {
    const { product, done } = state,
      goal = activeGoal();
    showRecruitmentPersona(
      product,
      goal,
      index,
      done
        ? null
        : (changes) => {
            Object.assign(product.groups[index], changes);
            dirty = true;
            const expanded =
              $('[data-r="people"]').getAttribute("aria-expanded") === "true";
            $("#rAudience").outerHTML = recruitmentTable(product, goal);
            if (expanded)
              $$("#rAudience .r-extra").forEach((row) => (row.hidden = false));
            $(`[data-r="profile:${index}"]`).focus({ preventScroll: true });
          },
    );
  }

  const pop = $("#pop");
  pop.addEventListener("close", () =>
    pop.querySelectorAll("video").forEach((v) => v.pause()),
  );
  function closepop() {
    pop.close();
  }
  function popup(title, content, style = "r-dialog") {
    pop.className = style;
    pop.innerHTML = `<div class="pophead"><h2 id="popname">${title}</h2><button type="button" class="close" data-r="close" aria-label="关闭对话框">${px("close", 14)}</button></div>${content}`;
    if (!pop.open) pop.showModal();
    pop.scrollTop = 0;
  }
  const navigate = (key) => {
    closepop();
    clicks(key).catch((e) => toast(e.message));
  };
  const sidebar = createRecruitmentSidebar({
    newPlan: () => navigate("home"),
    research: () => navigate("tasks"),
    tour: () =>
      popup(
        "产品导览",
        `<ol class="r-tour">${stages
          .map(
            (s, i) =>
              `<li><b>0${i + 1}</b><div>${s}<small>${[startTip(), "核对产品、主视觉、验证目标和体验权益。", "核对三组画像、筛选条件和名额。", "预览宣传片、邀请文案和体验链接。", "手动启动招募，核对候选人后再建联。", "跟踪体验进度，查看访谈回答。", "核对证据和研究结论。", "保存决策，发起下一轮验证。"][i]}</small></div></li>`,
          )
          .join(
            "",
          )}</ol><div class="r-controls">${primary("fill", "体验 FlowNote 示例")}</div>`,
      ),
    refreshChannels: () => {
      if ($(".r-channels")) $(".r-channels").outerHTML = channelSuggestions();
    },
  });
  sidebar.init();
  function channelSuggestions() {
    const icons = {
      小红书: `<path fill="#ff2442" d="M0 0h64v64H0z"/><text x="32" y="39" text-anchor="middle" fill="white" font-size="19" font-weight="700">小红书</text>`,
      抖音: `<rect width="64" height="64" fill="#111"/><g fill="none" stroke-width="7"><path id="music" d="M49 25Q35 24 35 11V41a10 10 0 1 1-9-10" stroke="#25f4ee"/><use href="#music" transform="translate(3 3)" stroke="#fe2c55"/><path d="M50 26Q36 25 36 12V42a10 10 0 1 1-9-10" stroke="white"/></g>`,
    };
    const channels = sidebar.prefs.channels;
    return `<aside class="r-channels"><div id="rChannelTitle">${px("stars", 16)}推荐渠道</div><ul style="--channel-count:${channels.length}">${channels.map((c) => `<li class="r-channel"><svg viewBox="0 0 64 64" aria-hidden="true">${icons[c]}</svg><span>${esc(c)}</span></li>`).join("")}</ul></aside>`;
  }

  let state,
    plan,
    disposeGlobe,
    scrollObserver,
    prefix,
    mounted = false;
  const activeGoal = () =>
    state.goal === "交给 AI 推荐" ? state.recommended : state.goal;
  function changeGoal(goal) {
    const label = goal === "交给 AI 推荐" ? state.recommended : goal;
    if (label !== activeGoal()) {
      const focus = state.product.focus || "完整体验";
      const topic = focus === "完整体验" ? state.product.name : focus;
      const questions = [
        "用户在什么情况下需要" + topic + "？",
        "首次使用者能否独立完成" + topic + "的关键操作？",
        topic + "能否帮助用户完成预期任务？",
        "用户完成首次体验后，是否愿意再次使用" + topic + "？",
        "用户愿意为" + topic + "付费吗？",
        "与现有方案相比，用户如何评价" + topic + "？",
        "体验" + topic + "时哪些问题会阻碍任务完成？",
      ];
      const aspects = [
        "实际需求",
        "操作阻力",
        "任务完成度",
        "再次使用意愿",
        "付费条件",
        "替代方案",
        "异常与阻断",
      ];
      const idx = goals.indexOf(label);
      plan.goal =
        label === state.recommended
          ? state.initialQuestion
          : questions[idx] || plan.goal;
      state.product.groups.forEach(
        (g, i) =>
          (g.focus =
            label === state.recommended
              ? state.initialFocus[i]
              : [
                  aspects[idx],
                  "使用场景与" + aspects[idx],
                  "首次体验与" + aspects[idx],
                ][i]),
      );
    }
    state.goal = goal;
  }
  const meta = (d) =>
    [plan.count + " 人", d.days && d.days + " 天", d.region]
      .filter(Boolean)
      .map(esc)
      .join(" · ");
  const split = (s) =>
    s
      .split(/[、，,；;\n]/)
      .map((v) => v.trim())
      .filter(Boolean);
  function intakeMissing({ product, goal }) {
    return Object.keys(intakeLabels).filter((k) => {
      if (k === "goal") return !goal;
      if (k === "logo" || k === "cover")
        return !product[k] && !product.exampleArt;
      if (k === "bindCard" || k === "renew")
        return typeof product[k] !== "boolean";
      return !product[k] || !String(product[k]).trim();
    });
  }
  function distribute(n) {
    const a = Math.round(n * 0.5),
      b = Math.round(n * 0.3);
    return [a, b, n - a - b];
  }
  function loadPlan(d) {
    plan = structuredClone(d.plan);
    const x = plan.intake || {};
    state.goal =
      x.objective || goals.find((g) => plan.goal.includes(g)) || "需求验证";
    const counts = distribute(plan.count);
    const hasQuotas =
      x.groups?.length === 3 &&
      x.groups.every((g) => Number.isInteger(g.count)) &&
      x.groups.reduce((n, g) => n + g.count, 0) === plan.count;
    // Older studies only have a single screening criterion. Segment it by familiarity.
    const groups = ["同类产品常用者", "偶尔使用者", "初次体验者"].map(
      (name, i) => {
        const g = x.groups?.[i];
        return {
          name,
          role: plan.audience,
          screen: ["每周使用同类产品", "偶尔使用同类产品", "尚未用过同类产品"][
            i
          ],
          focus: [plan.goal, "完成任务的阻力", "首次上手难度"][i],
          frequency: ["高频", "中频", "低频"][i],
          scene: x.scenes || plan.task,
          pain: "待访谈验证",
          tools: "",
          question: "你最近一次如何完成这项任务？",
          reason: [
            "对比现有解决方案",
            "了解低频使用的原因",
            "观察首次操作能否独立完成",
          ][i],
          ...g,
          count: hasQuotas ? g.count : counts[i],
        };
      },
    );
    state.recommended = state.goal === "交给 AI 推荐" ? "需求验证" : state.goal;
    state.initialQuestion = plan.goal;
    state.initialFocus = groups.map((g) => g.focus);
    state.product = {
      ...x,
      name: plan.name,
      url: plan.url,
      summary: plan.value,
      features: x.features
        ? split(x.features)
        : plan.path
            .split(/→|->|\n/)
            .map((s) => s.trim())
            .filter(Boolean),
      scenes: x.scenes || plan.task,
      focus: x.focus || "完整体验",
      days: x.days || "",
      groups,
      bindCard: x.bindCard ?? undefined,
      renew: x.renew ?? undefined,
      logo: d.art?.logo,
      cover:
        d.art?.cover || (d.preview ? "/files/" + d.id + "/preview.png" : ""),
      exampleArt: !d.preview && /^flownote$/i.test(plan.name),
    };
  }
  function recruitmentProfile(d, goal, i) {
    const group = d.groups[i];
    return {
      ...group,
      tools: split(group.tools || ""),
      task: plan.task,
      focus: group.focus,
    };
  }
  function payload() {
    const d = state.product;
    if ($(".ri-media:disabled")) throw Error("正在处理图片，请稍候");
    if (!d.name || !d.summary) throw Error("请保留产品名称和简介");
    if (d.url && !href(d.url)) throw Error("请检查产品网址，或留空");
    if (d.days && (!Number.isSafeInteger(d.days) || d.days < 1))
      throw Error("测试周期请填写正整数");
    const art = {};
    for (const key of ["cover", "logo"])
      if (validRecruitmentLogo(d[key])) art[key] = d[key];
    const intake = {
      objective: activeGoal(),
      features: d.features.join("、"),
      days: d.days || null,
      groups: d.groups,
    };
    for (const key of [
      "category",
      "scenes",
      "focus",
      "region",
      "benefit",
      "benefitDetail",
      "claim",
      "bindCard",
      "renew",
    ])
      intake[key] = d[key];
    return { ...plan, name: d.name, value: d.summary, url: d.url, intake, art };
  }
  function fail(msg) {
    const alert = $(".r-error");
    if (pop.open) {
      const output = pop.querySelector("output");
      if (output) {
        output.textContent = msg;
        output.scrollIntoView({ block: "nearest" });
        return;
      }
    }
    if (!alert) return toast(msg);
    alert.textContent = msg;
    alert.hidden = false;
  }
  const voice = createRecruitmentVoice({
    onText(text) {
      const field = $("#rText");
      if (!field) return;
      field.value = (prefix + text).slice(0, field.maxLength);
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.scrollTop = field.scrollHeight;
    },
    onStatus(status, message) {
      const live = ["starting", "listening", "stopping"].includes(status);
      const label =
        {
          starting: "正在连接麦克风",
          listening: "正在听，点击结束",
          stopping: "正在整理语音",
        }[status] || "开始语音对话";
      for (const b of $$('[data-r="voice"]')) {
        b.dataset.status = status;
        b.setAttribute("aria-pressed", live);
        b.setAttribute("aria-label", label);
      }
      if ($(".rv-invite"))
        $(".rv-invite").textContent = live ? label : recruitmentVoiceInvite;
      if ($(".r-send")) $(".r-send").disabled = live || loading;
      if (message) fail(message);
    },
  });
  const formats = ".pdf,.md,.txt,.png,.jpg,.jpeg,.webp,.mp4,.mov,.webm";
  function composer() {
    const { step, method } = state,
      first = !task;
    const shortcuts = first
      ? `<div class="r-methods">${methods.map((m, i) => `<button type="button" data-r="method:${i}" aria-pressed="${method === i}">${px(["link", "upload", "pen"][i])}${m}</button>`).join("")}</div>`
      : "";
    const link =
      first && (method !== 0 || state.description)
        ? `<label class="rv-url">产品链接<input id="rProductURL" inputmode="url" spellcheck="false" placeholder="https://（可选）" value="${esc(state.url)}"></label>`
        : "";
    const upload =
      first && (method === 1 || selected.length)
        ? `<div class="r-file">
 ${selected.map((f, i) => `<div>${px("form")}<span>${esc(f.name)}</span>${tool("remove:" + i, "移除资料", "close", 12)}</div>`).join("")}
 ${selected.length < 5 ? btn("pick-file", selected.length ? "继续添加" : "选择文件", "add") : ""}
 <small>支持 PDF、TXT、Markdown、图片和视频，最多 5 份，每份 32 MB</small></div>`
        : "";
    const lead = first
      ? `<button type="button" class="r-sample" data-r="fill">${px("stars", 15)}FlowNote 示例</button>
 <div class="rv-models"><span title="当前模型" class="model-label">${esc(model)}</span>
 <label class="r-input-goal"><select id="initialGoal" aria-label="验证目标"><option value="">验证目标</option>${goals.map((g) => `<option ${state.inputGoal === g ? "selected" : ""}>${g}</option>`).join("")}</select>${px("down", 13)}</label>
 <label class="start-count"><input type="number" id="count" aria-label="测试人数" min="1" max="100" value="${esc(state.count)}" required> 人</label></div>`
      : step === 1
        ? btn("step:2", "产品信息", "next", "r-inline")
        : btn("step:" + (step - 1), "上一步", "prev", "r-inline");
    const placeholder = first
      ? ["https://", "补充产品描述…", "描述你的产品…"][method]
      : state.done
        ? "补充想法，或向 Agent 提问…"
        : step === 2
          ? "补充或修改产品信息…"
          : "调整画像、名额或验证目标…";
    return `<form class="r-write" id="rWrite">${shortcuts}
 <div class="r-input">${link}${upload}
 <textarea id="rText" aria-label="${first ? methods[method] : "发送消息"}" placeholder="${link && method === 0 ? "补充产品描述…" : placeholder}" rows="2" maxlength="${first ? 12000 : 6000}">${esc(first ? (link ? state.description : state.url) : state.message)}</textarea>
 <div class="r-input-foot">${lead}
 <button type="button" class="rv-input-mic" data-r="voice" aria-label="开始语音对话" aria-pressed="false"><svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="8" y="2.5" width="8" height="12" rx="4"/><path d="M4.5 12a7.6 7.6 0 0 0 15 0M12 18.5v3"/></svg></button>
 <button type="submit" class="r-send" aria-label="发送" title="发送">${px("up", 18)}</button></div></div>
 ${first ? `<input hidden id="rFile" type="file" multiple accept="${formats}">` : ""}
 <div class="r-error" role="alert" hidden></div></form>`;
  }
  function addFiles(files) {
    const next = [...selected, ...files];
    if (next.length > 5) return fail("最多上传 5 份资料");
    if (
      next.some(
        (f) =>
          f.size > 32 * 1024 * 1024 ||
          !formats
            .split(",")
            .includes("." + f.name.split(".").pop().toLowerCase()),
      )
    )
      return fail("请检查文件类型，每份资料需在 32 MB 以内");
    selected = next;
    state.method = 1;
    replaceComposer();
  }
  function replaceComposer() {
    voice.cancel();
    $("#rWrite").outerHTML = composer();
    bindInput();
    if ($(".r-file")) $(".r-send").scrollIntoView({ block: "nearest" });
  }
  function bindInput() {
    const form = $("#rWrite");
    form.oninput = ({ target: t }) => {
      if (t.id === "rText")
        state[task ? "message" : $("#rProductURL") ? "description" : "url"] =
          t.value;
      if (t.id === "rProductURL") state.url = t.value;
      if (t.id === "initialGoal") state.inputGoal = t.value;
      if (t.id === "count") state.count = t.value;
      $(".r-error").hidden = true;
    };
    form.onkeydown = (e) => {
      if (
        e.key === "Enter" &&
        e.target.id === "rText" &&
        !e.shiftKey &&
        !e.isComposing &&
        sidebar.prefs.enter
      ) {
        e.preventDefault();
        form.requestSubmit();
      }
    };
    form.onsubmit = (e) => {
      e.stopPropagation();
      e.preventDefault();
      run(send);
    };
    if (task) return;
    $("#rFile").onchange = (e) => addFiles(e.target.files);
    form.ondragover = (e) => e.preventDefault();
    form.ondrop = (e) => {
      e.preventDefault();
      if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
    };
    form.onpaste = (e) => {
      if (e.clipboardData.files.length) {
        e.preventDefault();
        addFiles(e.clipboardData.files);
      }
    };
  }
  function thread() {
    const speech = (content, cls = "") =>
      `<article class="r-speech ${cls}"><div class="r-bot" aria-label="招募助手">${wave}</div><div>${content}</div></article>`;
    const greeting = speech(
      `<p>${intro}</p>${!desktopInput.matches ? "<p>" + scope + "</p>" : ""}<h3>${ask}</h3>`,
      "r-speech-welcome",
    );
    if (!task) return greeting;
    const lines = [greeting];
    let analyzed = false;
    for (const e of task.log) {
      if (e.role === "user") {
        lines.push(userLine(e.text));
        continue;
      }
      if (e.role === "tool") {
        lines.push(
          speech(
            `<div class="r-checks"><div>${px("check", 14)}${esc(e.text)}</div></div>`,
          ),
        );
        continue;
      }
      if (plan && !analyzed) {
        analyzed = true;
        lines.push(
          speech(
            `<div class="r-checks">${checks.map((t) => `<div>${px("check", 14)}${t}</div>`).join("")}</div><p>${esc(plan.value)}</p>`,
          ),
        );
      }
      lines.push(speech(`<p>${esc(e.text)}</p>`));
    }
    if (!task.jobs.length && browserRunning(task))
      lines.push(speech("<p>页问正在后台检索与筛选…</p>"));
    if (task.jobs.length)
      lines.push(
        speech(
          `<p>${{ plan: "正在分析产品…", promo: "正在制作三条宣传片…", chat: "正在处理你的请求…", media: "正在准备招募素材…", report: "正在评估证据…", strategy: "正在评估招募反馈…", capture: "正在核对浏览器评论与入组条件…", discover: "正在检索公开渠道，核对候选人…", screen: "正在筛选候选人…" }[task.jobs[0].kind] || "正在处理…"}</p>`,
        ),
      );
    else if (task.failed) lines.push(btn("retry", "重试上一步", "repeat"));
    if (!state.done && plan && state.step === 3)
      lines.push(
        speech(
          `<p>${planIntro}</p><p>本轮要回答的问题</p><h3>${esc(plan.goal)}</h3><p>确认画像报告后将准备宣传素材。点击「开始招募」才会检索候选人。</p>`,
          "r-current",
        ),
      );
    else if (!state.done && plan)
      lines.push(
        speech(
          "<p>产品信息已整理好。可直接生成画像报告，待确认的权益可留空。</p>",
          "r-current",
        ),
      );
    if (plan)
      lines.push(
        `<div class="r-actions">${btn("advice", "下一步建议")}${btn("evidence", "证据缺口")}${!state.done && task.promos ? btn("preview", "预览宣传片", "next") : ""}</div>`,
      );
    return lines.join("");
  }
  function editor(quota) {
    const groups = state.product.groups;
    function field(k) {
      const num = ["count", "budget", "reward"].includes(k);
      return `<label>${names[k]}${num ? `<input type="number" min="${k === "count" ? 1 : 0}" max="${k === "count" ? 100 : k === "reward" ? 100000 : 1000000}" value="${plan[k]}" name="${k}" required>` : `<textarea name="${k}" rows="${k === "version" ? 1 : 2}" required>${esc(plan[k])}</textarea>`}</label>`;
    }
    const quotas = groups
      .map(
        (g, i) =>
          `<label class="re-quota">${esc(g.name)}<input name="q${i}" type="number" value="${g.count}" min="0" max="100" required></label>`,
      )
      .join("");
    popup(
      quota ? "调整名额" : "修改研究设置",
      `<form class="r-edit">
 ${quota ? quotas : field("goal") + field("version") + field("count")}
 <div class="re-pair">${field("reward")}${field("budget")}</div>
 <output></output>
 ${quota ? "" : ["audience", "exclude", "channel", "keywords", "path", "hypotheses", "task", "questions", "criteria"].map(field).join("")}
 <div class="re-actions">${btn("close", "取消")}<button class="r-btn r-primary">应用修改</button></div></form>`,
    );
    const f = pop.querySelector("form");
    const count = () =>
      quota
        ? groups.reduce(
            (sum, _, i) => sum + Number(f.elements["q" + i].value),
            0,
          )
        : Number(f.elements.count.value);
    f.oninput = () => {
      f.querySelector("output").textContent =
        `共 ${count()} 人 · 预计激励 ¥${count() * Number(f.elements.reward.value)}，满额自动停止`;
    };
    f.oninput();
    f.onsubmit = (e) => {
      e.preventDefault();
      const n = count();
      if (n < 1 || n > 100) {
        f.querySelector("output").textContent = "总人数需在 1 到 100 人之间";
        return;
      }
      const counts = distribute(n);
      const changes = {};
      for (const [k, v] of new FormData(f)) {
        if (!Object.hasOwn(names, k)) continue;
        if (!v.trim()) {
          f.elements[k].focus();
          return;
        }
        changes[k] = ["count", "reward", "budget"].includes(k)
          ? Number(v)
          : v.trim();
      }
      if (quota || n !== plan.count)
        groups.forEach(
          (g, i) =>
            (g.count = quota ? Number(f.elements["q" + i].value) : counts[i]),
        );
      plan = { ...plan, ...changes, count: n };
      dirty = true;
      closepop();
      render();
    };
  }
  function summary() {
    return `<section class="r-card study-details">${state.done ? "" : `<div class="r-actions">${btn("edit-plan", "研究设置", "pen")}${btn("save", "保存草稿", "form")}</div>`}<dl>${["goal", "audience", "exclude", "keywords", "channel", "task", "questions", "hypotheses", "criteria", "path", "version", "url"].map((k) => `<div><dt>${names[k]}</dt><dd>${esc(plan[k])}</dd></div>`).join("")}<div><dt>招募预算</dt><dd>每人 ¥${plan.reward} · 总预算 ¥${plan.budget}</dd></div></dl></section>`;
  }
  function pending() {
    const busy = task.jobs.length;
    return `<div class="pending">${globe()}<h1>${busy ? "正在分析产品" : task.failed ? "产品分析中断" : "再介绍一下你的产品"}</h1><p>${busy ? "正在整理产品路径、目标用户和验证假设。" : "请在对话中补充产品说明或可访问的链接。"}</p>${!busy && task.failed ? primary("retry", "重新分析") : ""}</div>`;
  }
  let navObserver;
  function stop() {
    voice.cancel();
    disposeGlobe?.();
    disposeGlobe = null;
    scrollObserver?.disconnect();
    navObserver?.disconnect();
  }
  function styles(on) {
    $("#intakeStyle").media = on ? "all" : "not all";
    for (const c of ["isCommunity", "isAgent"])
      document.body.classList.toggle(c, on);
  }
  function leave() {
    if (!mounted) return;
    stop();
    closepop();
    styles(false);
    mounted = false;
    document.title = "First100 · 产品验证工作台";
  }
  function render() {
    stop();
    const step = state.step;
    const workspace = step >= 4;
    let content = "";
    if (!task) content = desktopInput.matches ? "" : globe();
    else if (step === 1)
      content = `<section class="r-card study-original"><h1>用户输入</h1><p>${esc(task.original || task.log.find((e) => e.role === "user")?.text || plan.url)}</p><div class="r-controls">${primary("step:2", "查看产品信息")}</div></section>`;
    else if (!plan) content = pending();
    else if (step === 2) content = intakeView(state, goals);
    else if (step === 3)
      content =
        productHeading() +
        planView() +
        recruitmentTerms(state.product) +
        summary();
    const output = workspace
      ? `<section id="pane" tabindex="0" aria-label="${stages[step - 1]}"></section>`
      : content
        ? `<section class="r-output" aria-label="${stages[step - 1]}" tabindex="0"><div class="r-sheet">${content}</div></section>`
        : "";
    app.innerHTML =
      sidebar.rail() +
      bar() +
      `<main class="r-stage ${workspace ? "workspace" : task && step === 1 ? "r-original" : "r-step" + step}${state.done ? " is-confirmed" : ""}">${talk()}${output}</main>`;
    navObserver = new ResizeObserver(showCurrent);
    navObserver.observe($("#tabs"));
    showCurrent();
    sidebar.sync();
    syncProductTitle();
    if ($(".r-scroll")) bindThread();
    if ($(".rv-orb canvas")) disposeGlobe = recruitmentOrb($(".rv-orb canvas"));
    if ($(".r-globe canvas"))
      disposeGlobe = audienceGlobe($(".r-globe canvas"));
    bindInput();
    if ($(".r-intake"))
      bindIntake(
        state,
        (key) => {
          dirty = true;
          if (key === "name") syncProductTitle();
        },
        fail,
      );
    if ($(".r-brief"))
      $(".r-brief").onclick = () => {
        const open = $("#rProductInfo").hidden;
        $(".r-brief").setAttribute("aria-expanded", open);
        $("#rProductInfo").hidden = !open;
        state.briefOpen = { 3: open };
      };
  }
  function mount(source, step = 1) {
    mounted = true;
    styles(true);
    state = {
      done: task && !preparing(task),
      retest: source?.plan?.name,
      step,
      infoConfirmed: step >= 3,
      method: source ? 2 : 0,
      url: source?.plan?.url || "",
      count: task?.count || 10,
      inputGoal: "",
      message: "",
      description: source
        ? [
            source.plan?.name,
            "希望复测 " +
              (source.decision || source.report?.decision || source.plan?.goal),
          ]
            .filter(Boolean)
            .join("\n")
        : "",
    };
    plan = null;
    if (task?.plan) loadPlan(task);
    render();
  }
  function update() {
    if (!mounted) return;
    if (
      !state.done &&
      !dirty &&
      task.plan &&
      JSON.stringify(plan) !== JSON.stringify(task.plan)
    ) {
      loadPlan(task);
      render();
      return;
    }
    const flow = $(".r-scroll");
    const near = flow.scrollHeight - flow.scrollTop - flow.clientHeight < 60;
    $(".r-history").innerHTML = thread();
    if (near) flow.scrollTop = flow.scrollHeight;
    if (!plan && !task.jobs.length) render();
  }
  async function run(fn) {
    if (loading) return;
    loading = true;
    const form = $("#rWrite");
    if (form) form.querySelector(".r-send").disabled = true;
    try {
      await fn();
    } catch (e) {
      fail(e.message);
    } finally {
      loading = false;
      if ($(".r-send")) $(".r-send").disabled = voice.active();
    }
  }
  async function save(confirmPlan = false) {
    if (!task?.plan || state.done) return;
    const current = task.id;
    const body = payload();
    if (confirmPlan && body.reward * body.count > body.budget) {
      editor(true);
      throw Error("预算不足，请调整激励或总预算");
    }
    const res = await api(
      "/api/tasks/" + current + (confirmPlan ? "/confirm" : "/save"),
      body,
    );
    if (current !== task?.id) return;
    dirty = false;
    task = res;
    loadPlan(res);
    if (confirmPlan) setStage(4);
  }
  async function next() {
    if (!plan) return;
    await save();
    if (!mounted || !task) return;
    state.infoConfirmed = true;
    setStage(3);
  }
  async function send() {
    if (voice.active()) return voice.stop();
    if (!task) {
      const body = new FormData();
      let url = state.url.trim();
      if (/^(?:[a-z0-9-]+\.)+[a-z]{2,}(?:\/\S*)?$/i.test(url))
        url = "https://" + url;
      if (!url && !state.description.trim() && !selected.length)
        throw Error("请粘贴产品链接、上传资料或直接描述产品");
      const text = [
        url,
        state.description.trim(),
        state.inputGoal && "验证目标为" + state.inputGoal,
      ]
        .filter(Boolean)
        .join("\n");
      if (text.length > 12000) throw Error("请将产品介绍缩短到 12000 字以内");
      body.set("text", text);
      body.set("parent", parent);
      body.set("count", state.count);
      for (const file of selected) body.append("files", file);
      const seq = epoch;
      const res = await api("/api/tasks", body);
      if (seq === epoch) go("task/" + res.id);
      return;
    }
    const text = state.message.trim();
    if (!text) return;
    if (
      plan &&
      !state.done &&
      state.step === 2 &&
      /^(确认并)?生成(画像)?报告[。！!]*$/.test(text)
    ) {
      state.message = "";
      return next();
    }
    if (task.jobs.length)
      throw Error("Agent 正在执行任务，可直接编辑右侧信息，稍后再发送。");
    if (dirty) {
      if (state.done) await clicks("decision");
      else await save();
    }
    state.message = "";
    $("#rText").value = "";
    try {
      await act("chat", { text });
    } catch (e) {
      state.message = text;
      $("#rText").value = text;
      throw e;
    }
  }
  async function action(key, v) {
    switch (key) {
      case "close":
        return closepop();
      case "new":
        return navigate("home");
      case "tasks":
        return navigate("tasks");
      case "step":
        if (+v === state.step) return;
        if (state.done) {
          if (dirty) await clicks("decision");
          return setStage(+v);
        }
        if (+v === 1) return navigate("home");
        if (+v === 3) return next();
        return setStage(2);
      case "method":
        state.method = +v;
        replaceComposer();
        return (
          (state.method === 0 && $("#rProductURL")) ||
          $("#rText")
        ).focus();
      case "pick-file":
        return $("#rFile").click();
      case "remove":
        selected.splice(+v, 1);
        return replaceComposer();
      case "fill":
        closepop();
        if (task) {
          if (!dirty || confirm("离开会丢弃未保存的修改。继续吗？"))
            go("home/flow");
          return;
        }
        state.method = 2;
        state.url = "";
        state.inputGoal = "易用性";
        state.description =
          "FlowNote 是一款把网页内容整理成知识卡片的笔记工具。我想知道，第一次使用的学生能否独立收藏一段资料，并在之后找到它。";
        replaceComposer();
        return $("#rText").focus();
      case "voice":
        if (voice.active()) return voice.stop();
        if (!task && state.method === 0) {
          state.method = 2;
          replaceComposer();
        }
        prefix = $("#rText").value;
        prefix += prefix ? " " : "";
        $(".r-error").hidden = true;
        return voice.start();
      case "confirm-info":
        return next();
      case "edit-product":
        return action("step", 2);
      case "save":
        await save();
        toast("草稿已保存");
        return;
      case "people":
        return toggleProfiles();
      case "profile":
        return openPersona(+v);
      case "edit-plan":
        return editor(false);
      case "quota":
        return editor(true);
      case "goal":
        changeGoal(goals[v]);
        dirty = true;
        return render();
      case "confirm-report":
        return save(true);
      case "retry":
        return act("retry");
      case "preview":
        return popup(
          "宣传片预览",
          `<div class="study-gallery">${gallery(task, true)}</div>`,
          "r-dialog preview-dialog",
        );
      case "advice":
      case "evidence":
        state.message =
          key === "advice" ? "下一步应该做什么？" : "目前还缺少哪些证据？";
        $("#rText").value = state.message;
        return send();
    }
  }
  document.addEventListener("click", (e) => {
    const control = e.target.closest("[data-r]");
    if (mounted && control && !control.disabled)
      run(() => action(...control.dataset.r.split(":")));
  });
  desktopInput.addEventListener("change", () => {
    if (mounted && !task) render();
  });
  return {
    mount,
    update,
    leave,
    selectStage,
    ask: (text) => {
      state.message = text;
      $("#rText").value = text;
      return run(send);
    },
    example: () => action("fill"),
  };
}
