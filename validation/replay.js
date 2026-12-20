const replayView = (() => {
  const states = new Map(),
    demoCache = new Map();
  const time = (t) =>
    `${String(Math.floor(t / 60)).padStart(2, "0")}:${(t % 60).toFixed(1).padStart(4, "0")}`;
  const source = (p) =>
    p.source === "site"
      ? "网站上报"
      : p.source === "demo"
        ? "演示脚本"
        : p.review === "confirm"
          ? "人工确认"
          : p.review === "reject"
            ? "已排除"
            : "画面推测";
  const verified = (p) => p.source || p.review === "confirm";
  const button = (cmd, label, attrs = "") =>
    `<button type="button" data-replay="${cmd}" ${attrs}>${label}</button>`;
  const clips = (d) => d.results.filter((r) => r.recording);
  const readyClip = (d) => clips(d).find((row) => d.replays?.[row.id]?.heat?.length);
  function preview(d) {
    const row = readyClip(d);
    if (!row) return "";
    return jump("replay", `<canvas width="400" height="250" aria-hidden="true"></canvas><span>查看录屏热力图 ${ic("next", 14)}</span>`, "rv-preview");
  }
  // Skip the sharing prompt, loading screen and post-test interview.
  function previewTime(row, replay) {
    const windows = row?.video_windows || [];
    let longest = 0, position = replay.duration / 2;
    windows.forEach(({ t, visible }, i) => {
      if (!visible) return;
      const end = Math.min(windows[i + 1]?.t ?? replay.duration, replay.duration);
      if (end - t > longest) {
        longest = end - t;
        position = t + longest / 2;
      }
    });
    return position;
  }
  function render(d, example) {
    const rows = clips(d),
      available = d.promos?.recording;
    const empty = example
      ? "此任务暂无产品演示录屏。"
      : "本轮还没有授权录屏。参与者可在体验前选择录屏，核对反馈后随回答提交。";
    return section(
      "replay",
      "录屏与按键热力图",
      example
        ? "演示实录 · 与模拟访谈分开统计"
        : `${rows.length} / ${d.results.length} 人提交录屏`,
      `<div class="rp-panel replay" id="video-report">${(!example && !rows.length) || (example && !available) ? `<p>${empty}</p>${available ? button("demo", "查看 Agent 操作实录与热力图 " + ic("next", 15), 'class="soft"') : ""}` : ""}<div class="rv-content"></div></div>`,
    );
  }
  function refLinksForVideo(refs) {
    return (refs || [])
      .filter((ref) => /^P\d+:v\d+$/.test(ref))
      .map((ref) => {
        const [pid, i] = ref.split(":v");
        return button(
          "open:" + pid + ":" + (+i - 1),
          `${pid} · 回看录屏片段 ${i}`,
          'class="soft"',
        );
      })
      .join("");
  }
  function names(points) {
    const groups = new Map();
    for (const p of points) {
      if (p.review === "reject") continue;
      const g = groups.get(p.label) || { n: 0, known: 0, first: p.idx };
      g.n++;
      if (verified(p)) g.known++;
      groups.set(p.label, g);
    }
    return [...groups].sort((a, b) => b[1].n - a[1].n);
  }
  function draw(canvas, r, mode, points) {
    const w = canvas.width,
      h = canvas.height,
      c = canvas.getContext("2d");
    c.clearRect(0, 0, w, h);
    if (mode === "raw") return;
    const vals = mode === "heat" ? r.heat : points.map(() => 1);
    const max = Math.max(0, ...vals);
    if (!max) return;
    const [cols, rows] = r.grid;
    if (mode === "heat") c.fillStyle = "#10101036";
    else c.fillStyle = "#1010101a";
    c.fillRect(0, 0, w, h);
    const layer = document.createElement("canvas");
    layer.width = w;
    layer.height = h;
    const ctx = layer.getContext("2d", { willReadFrequently: true });
    vals.forEach((v, i) => {
      if (!v) return;
      const x = (mode === "heat" ? ((i % cols) + 0.5) / cols : points[i].x) * w;
      const y =
        (mode === "heat" ? (Math.floor(i / cols) + 0.5) / rows : points[i].y) *
        h;
      const radius =
        mode === "heat"
          ? Math.max(w / cols, h / rows) * 1.8
          : Math.max(w, h) * 0.072;
      const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
      g.addColorStop(
        0,
        `rgba(0,0,0,${mode === "heat" ? Math.sqrt(v / max) * 0.7 : 0.76})`,
      );
      g.addColorStop(1, "transparent");
      ctx.fillStyle = g;
      ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    });
    const pixels = ctx.getImageData(0, 0, w, h),
      a = pixels.data;
    for (let i = 0; i < a.length; i += 4) {
      const z = a[i + 3] / 255;
      a[i] = 255;
      a[i + 1] = Math.min(230, Math.max(36, 320 - 330 * z));
      a[i + 2] = 16;
      a[i + 3] = Math.min(210, z * 305);
    }
    ctx.putImageData(pixels, 0, 0);
    c.drawImage(layer, 0, 0);
  }
  function mount(d, example) {
    const host = $("#video-report");
    if (!host) return;
    const box = host.querySelector(".rv-content");
    const rows = clips(d);
    const key = d.id + (example ? "/example" : "");
    const state = states.get(key) || {
      pid: example ? "demo" : (readyClip(d) || rows[0])?.id,
      mode: example ? "keys" : "heat",
      selected: -1,
    };
    if (!example && rows.length && !rows.some((x) => x.id === state.pid)) {
      state.pid = (readyClip(d) || rows[0]).id;
      state.selected = -1;
    }
    if (
      !rows.length &&
      location.hash.endsWith("/heatmap") &&
      d.promos?.recording
    )
      state.pid = "demo";
    states.set(key, state);
    let video, r, points, seek;
    async function load(pid, idx = -1) {
      const demo = pid === "demo";
      const row = rows.find((x) => x.id === pid);
      if ((!row && !demo) || (demo && !d.promos?.recording)) return;
      if (demo)
        host.querySelector('[data-replay="demo"]')?.setAttribute("hidden", "");
      state.pid = pid;
      state.selected = idx;
      let url;
      video?.pause();
      if (demo) {
        const batch = d.promos.batch;
        url = `/files/${d.id}/promos/${batch}/capture.mp4`;
        box.innerHTML = "<p>正在分析 Agent 的产品实录…</p>";
        try {
          if (!demoCache.has(url))
            demoCache.set(
              url,
              await api(`/api/tasks/${d.id}/replay-demo/${batch}`),
            );
          if (!host.isConnected || state.pid !== pid) return;
          r = demoCache.get(url);
        } catch {
          box.innerHTML = "<p>暂时无法读取演示实录。</p>";
          return;
        }
      } else {
        url = `/api/tasks/${d.id}/recordings/${row.recording}`;
        r = d.replays?.[pid];
      }
      const switcher = demo
        ? `<div class="rv-notice">Agent 产品演示 · 按键位置来自脚本记录，时间为片段内估计值。仅展示分析效果，不计入研究样本。</div>`
        : `<div class="rv-switch"><label>受访者 <select aria-label="切换受访者录屏">${rows.map((x) => `<option ${x === row ? "selected" : ""}>${esc(x.id)}</option>`).join("")}</select></label><small>任务自述${esc(row.outcome)} · ${row.answers.length} 条回答</small>${btn("ref:" + pid, "核对访谈原文", "soft")}</div>`;
      const previewCanvas = $(".rv-preview canvas");
      const thumbnail = previewCanvas?.parentElement;
      if (thumbnail) thumbnail.hidden = !r || !!r.error;
      if (!r || r.error) {
        box.innerHTML =
          switcher +
          `<p>${esc(r?.error || (d.jobs.length ? "正在提取录屏线索…" : "点击重新分析，生成热力图。"))}</p><video src="${esc(url)}" controls preload="metadata"></video>`;
        return;
      }
      const indexed = r.points.map((p, idx) => ({ ...p, idx }));
      points = indexed.filter((p) => p.review !== "reject");
      const ordered = [...indexed].sort((a, b) => a.t - b.t);
      const peakRate = Math.max(...r.activity);
      const known = points.filter(verified),
        groups = names(points);
      const stats = [
        ["已分析", `${r.coverage} 秒`],
        [demo ? "脚本按键" : "已核实操作", `${known.length} 次`],
        [
          demo ? "匹配到局部变化" : "待核实线索",
          demo
            ? `${known.filter((x) => x.matched).length} / ${known.length}`
            : `${points.length - known.length} 处`,
        ],
        ["最长低变化", `${r.quiet} 秒`],
      ];
      const allKnown = rows.flatMap((x) =>
        (d.replays?.[x.id]?.points || [])
          .filter(verified)
          .map((p) => ({ ...p, pid: x.id })),
      );
      const summary = names(allKnown);
      box.innerHTML =
        switcher +
        `<div class="rv-stats">${stats.map(([a, b]) => `<div><small>${a}</small><strong>${b}</strong></div>`).join("")}</div>
   <div class="rv-toolbar"><div>${[
     ["heat", "画面热力图"],
     ["keys", "按键热力图"],
     ["raw", "原片"],
   ]
     .map(([m, title]) => button("mode:" + m, title))
     .join("")}</div><small>低 <span class="rv-scale"></span> 高</small></div>
   <div class="rv-grid"><div class="rv-player">
    <div class="rv-screen"><div class="rv-media"><video muted playsinline preload="auto" src="${esc(url)}"></video><canvas aria-label="本段录屏的空间热力图"></canvas><div class="rv-marks"></div></div></div>
    <div class="rv-transport">${button("play", "播放")}<output>00:00.0</output><input type="range" aria-label="回放时间" min="0" step=".05" value="0" max="${r.duration}"><span>${time(r.duration)}</span></div>
    <div class="rv-timeline" aria-label="视频变化时间轴"></div><small>画面变化强度 · 每格 0.5 秒，点选回放</small>
   </div><div class="rv-side"><strong>操作时间线</strong><div class="rv-events">${ordered.map((p) => button("seek:" + p.idx, `<span>${time(p.t)}</span><span>${esc(p.label)}<small>${source(p)}</small></span>`)).join("") || "<p>未检测到明显的局部操作。可切换到画面变化核对。</p>"}</div></div></div>
   <div class="rv-review"></div>
   ${demo ? "" : button("mark", "在当前画面补标按键", 'class="soft rv-add"')}
   <div class="rv-insights">${button("time:" + r.activity.indexOf(peakRate) / 2, "变化峰值 " + peakRate + "% · " + time(r.activity.indexOf(peakRate) / 2))}
   <span>疑似滚动 ${r.scrolls?.length || 0} 段</span>${(r.scrolls || []).map((x) => button("time:" + x.t, x.label + " " + time(x.t))).join("")}</div>
   <small class="rv-note"></small>
   ${r.truncated ? "<small>仅展示前 120 处有效线索。</small>" : ""}
   ${groups.length ? `<h3>${demo ? "演示按键分布" : "按键与区域分布"}</h3><div class="rv-rank">${groups.map(([name, g]) => button("seek:" + g.first, `<span>${esc(name)}</span><span class="rv-meter"><span style="width:${(100 * g.n) / groups[0][1].n}%"></span></span><b>${g.n} 次</b><small>${demo ? "脚本记录" : "已核实 " + g.known}</small>`)).join("")}</div>` : ""}
   ${!demo && summary.length ? `<h3>本轮已核实操作</h3>${summary.map(([name, g]) => `<p>${esc(name)}　${g.n} 次 · ${new Set(allKnown.filter((p) => p.label === name).map((p) => p.pid)).size} 人</p>`).join("")}` : ""}
   ${!demo && d.review_changed ? `<div class="rv-notice">标注已修改。重新分析可让 Agent 结合标注与访谈更新报告。${btn("report", "重新分析", "primary", d.jobs.length ? "disabled" : "")}</div>` : ""}`;
      const find = (s) => box.querySelector(s);
      video = find("video");
      const canvas = find("canvas"),
        media = find(".rv-media");
      const timeline = find(".rv-timeline");
      const peak = Math.max(0.01, ...r.activity);
      timeline.innerHTML = r.activity
        .map((v, i) =>
          button(
            "time:" + i / 2,
            "",
            `title="${time(i / 2)} · ${v}% 像素变化" aria-label="回看 ${time(i / 2)}" style="--level:${Math.sqrt(v / peak)}"`,
          ),
        )
        .join("");
      function paint() {
        if (!video.videoWidth) return;
        const ratio = video.videoWidth / video.videoHeight;
        media.style.width = `min(100%, ${ratio * 430}px)`;
        canvas.width = 700;
        canvas.height = Math.min(1600, Math.round(700 / ratio));
        draw(canvas, r, state.mode, points);
        find(".rv-marks").innerHTML =
          state.mode !== "keys"
            ? ""
            : points
                .map((p, i) =>
                  button(
                    "seek:" + p.idx,
                    i + 1,
                    `title="${esc(p.label)} · ${time(p.t)}" aria-label="热点 ${i + 1} ${esc(p.label)}" style="left:${100 * p.x}%;top:${100 * p.y}%"`,
                  ),
                )
                .join("");
        box
          .querySelectorAll("[data-replay^='mode:']")
          .forEach((b) =>
            b.setAttribute(
              "aria-pressed",
              b.dataset.replay === "mode:" + state.mode,
            ),
          );
        find(".rv-note").textContent =
          state.mode === "heat"
            ? "颜色越深，整段视频中该位置的局部像素变化越频繁。已过滤大范围切换。动画和滚动也会产生变化。"
            : state.mode === "keys"
              ? "热点按整段录屏的位置叠加。选择标记核对当时画面。推测可能包含悬停和动画，滚动后同一位置可能对应不同控件。"
              : "原始录屏 · 低变化仅表示画面较稳定，不能推断用户是否犹豫。";
        select(state.selected, false);
      }
      function select(i, move = true) {
        state.selected = i;
        const p = indexed[i];
        box
          .querySelectorAll("[data-replay^='seek:']")
          .forEach((b) =>
            b.setAttribute("aria-pressed", b.dataset.replay === "seek:" + i),
          );
        const el = find(".rv-events [aria-pressed=true]");
        if (el) el.parentElement.scrollTop = el.offsetTop - 10;
        const review = find(".rv-review");
        if (!p) {
          review.innerHTML = "";
          return;
        }
        if (move) {
          video.pause();
          video.currentTime = p.t;
        }
        review.innerHTML = `<strong>${time(p.t)}　${esc(p.label)}</strong><small>${source(p)} · 横向 ${Math.round(100 * p.x)}%　纵向 ${Math.round(100 * p.y)}%</small>
    ${demo || p.source ? "" : `<div><input maxlength="48" value="${esc(p.label)}" aria-label="校正按键名称">${button("confirm", "确认操作", 'class="primary"')}${button(p.review && !p.manual ? "reset" : "reject", p.manual ? "移除标记" : p.review ? "撤销标注" : "排除", 'class="soft"')}</div>`}`;
      }
      seek = select;
      if (!demo)
        video.onclick = (e) => {
          if (!media.classList.contains("marking")) return;
          video.pause();
          const rect = video.getBoundingClientRect();
          const x = (e.clientX - rect.left) / rect.width,
            y = (e.clientY - rect.top) / rect.height;
          const t = video.currentTime;
          const review = find(".rv-review");
          review.innerHTML = `<strong>${time(t)}　横向 ${Math.round(x * 100)}% · 纵向 ${Math.round(y * 100)}%</strong><div><input aria-label="补标按键名称" maxlength="48" placeholder="输入确认的按钮名称">${button("add", "保存标注", 'class="primary"')}${button("cancel", "取消", 'class="soft"')}</div>`;
          box.mark = { x, y, t };
          find(".rv-marks").innerHTML =
            `<span class="rv-cross" style="left:${100 * x}%;top:${100 * y}%"></span>`;
          review.querySelector("input").focus();
        };
      find("input[type=range]").oninput = (e) => {
        video.currentTime = +e.target.value;
      };
      video.ontimeupdate = () => {
        find("output").textContent = time(video.currentTime);
        find("input[type=range]").value = video.currentTime;
        timeline.style.setProperty(
          "--pos",
          (100 * video.currentTime) / r.duration + "%",
        );
      };
      video.onplay = () => (find('[data-replay="play"]').textContent = "暂停");
      video.onpause = () => (find('[data-replay="play"]').textContent = "播放");
      video.onerror = () =>
        (find(".rv-note").textContent =
          "浏览器无法回放此格式，请在原始记录中下载录屏。");
      if (previewCanvas) draw(previewCanvas, r, "heat", points);
      const player = video;
      video.onloadedmetadata = () => {
        if (video !== player || !host.isConnected) return;
        paint();
        if (previewCanvas) {
          video.addEventListener("seeked", () => {
            if (video !== player || !host.isConnected) return;
            previewCanvas.height = Math.round(400 * video.videoHeight / video.videoWidth);
            draw(previewCanvas, r, "heat", points);
            const ctx = previewCanvas.getContext("2d");
            ctx.globalCompositeOperation = "destination-over";
            ctx.drawImage(video, 0, 0, previewCanvas.width, previewCanvas.height);
            ctx.globalCompositeOperation = "source-over";
          }, { once: true });
        }
        video.currentTime = indexed[idx]?.t ?? previewTime(row, r);
      };
      box.paint = paint;
    }
    host.onchange = (e) => {
      if (e.target.tagName === "SELECT") load(e.target.value);
    };
    host.onclick = async (e) => {
      const b = e.target.closest("[data-replay]");
      if (!b) return;
      const [cmd, value] = b.dataset.replay.split(":");
      try {
        if (cmd === "demo") return load("demo");
        const media = box.querySelector(".rv-media");
        if (cmd === "add") {
          const text = box.querySelector(".rv-review input").value.trim();
          if (!text) return toast("请填写确认的按键名称");
          state.mode = "keys";
          state.selected = r.points.length;
          return await act("review-point", {
            ...box.mark,
            pid: state.pid,
            review: "add",
            text,
          });
        }
        if (media?.classList.contains("marking")) {
          media.classList.remove("marking");
          state.mode = "keys";
          box.paint();
          if (cmd === "mark" || cmd === "cancel") return;
        }
        if (cmd === "mark") {
          video.pause();
          state.mode = "raw";
          state.selected = -1;
          box.paint();
          media.classList.add("marking");
          box.querySelector(".rv-review").innerHTML =
            "请点击视频中的按键位置，再填写名称。" +
            button("cancel", "取消", 'class="soft"');
          return;
        }
        if (cmd === "mode") {
          state.mode = value;
          box.paint();
        }
        if (cmd === "play") {
          if (video.paused) await video.play();
          else video.pause();
        }
        if (cmd === "seek") seek(+value);
        if (cmd === "time") {
          video.pause();
          video.currentTime = +value;
        }
        if (["confirm", "reject", "reset"].includes(cmd)) {
          const text = box.querySelector(".rv-review input").value.trim();
          await act("review-point", {
            pid: state.pid,
            idx: state.selected,
            review: cmd,
            text,
          });
        }
      } catch (err) {
        toast(err.message);
      }
    };
    host.openPoint = (pid, i) => {
      state.mode = "keys";
      load(pid, i);
      host.scrollIntoView({ block: "start" });
    };
    if (state.pid) load(state.pid, state.selected);
  }
  return { render, mount, refLinksForVideo, preview };
})();
