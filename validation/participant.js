import { Voice, ScreenCapture } from "./participant-audio.js";
const $ = (s) => document.querySelector(s),
  all = (s) => document.querySelectorAll(s);
const show = (s, visible = true) => $(s).classList.toggle("hidden", !visible);
const text = (s, v) => ($(s).textContent = v);
const preview = new URLSearchParams(location.search).get("preview") === "1";
const base = "/join/" + encodeURIComponent(location.hash.slice(1));
const data = {
  key: Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"),
  events: [],
  steps: [],
  answers: [],
  seconds: 0,
};
const log = (value) => {
  if (data.events.length < 50) data.events.push(value);
};
let plan,
  stage = "intro",
  started,
  interval,
  q = "",
  waiting = false,
  paused = false,
  clip,
  completed = false,
  spoken = true,
  questionId = 0;
async function request(path = "", body) {
  const options = {
    signal: AbortSignal.timeout(path === "submit-video" ? 120000 : 70000),
  };
  if (body) {
    options.method = "POST";
    if (body instanceof FormData || ArrayBuffer.isView(body))
      options.body = body;
    else {
      options.body = JSON.stringify(body);
      options.headers = { "Content-Type": "application/json" };
    }
  }
  const r = await fetch(base + (path ? "/" + path : ""), options);
  if (r.ok && path === "speech") return r.arrayBuffer();
  const result = await r.json().catch(() => ({}));
  if (!r.ok)
    throw Error(
      typeof result.detail === "string"
        ? result.detail
        : "暂时无法处理，请稍后重试。",
    );
  return result;
}
const capture = new ScreenCapture((active) => {
  $("#recordState").disabled = !active;
  $(".rec-state").classList.toggle("ended", !active);
  text(
    "#recLabel",
    active ? "停止录屏" : stage === "experience" ? "体验中" : "体验用时",
  );
});
const voice = new Voice({
  request,
  change: render,
  level: (v) => {
    volume = Math.min(1, v);
  },
  ready: () =>
    stage === "interview" && !paused && !waiting && q && !$("#answer").value,
  caption: (v) => text("#heardText", v),
  onAnswer: reply,
});
function setStage(s) {
  document.body.dataset.stage = s;
  const label = {
    experience: "查看体验任务",
    interview: "返回访谈",
    thanks: "查看完成情况",
  }[s];
  $("#railMain").title = label;
  $("#railMain").setAttribute("aria-label", label);
  text("#railMain span", label);
  $("#railMain i").innerHTML = pixels(
    { experience: "house", interview: "conversation", thanks: "check" }[s],
    20,
  );
  show("#recordState");

  $("#voiceDefault").disabled = s !== "experience";
  $("#cameraDefault").disabled = s !== "experience" || !cameraAvailable;
  text(
    "#voicePrefNote",
    s === "interview"
      ? "访谈中可直接使用摄像头和麦克风按钮。"
      : s === "thanks"
        ? "本次访谈已结束。"
        : "",
  );
  $("#settings [data-close]").textContent =
    s === "experience" ? "保存设置" : "返回";
  window.scrollTo(0, 0);

  stage = s;
  all(".step").forEach((b) => {
    const current = b.dataset.step === s;
    b.classList.toggle("active", current);
    b.disabled =
      s === "thanks" ||
      (b.dataset.step === "thanks" && !data.answers.length) ||
      (current && !paused);
    b.setAttribute("aria-current", current ? "step" : "false");
  });
  show("#intro", false);
  show("#session");
  show("#dock", s === "experience" && plan.url);
  show("#toInterview", s === "experience");
  show("#interviewPanel", s === "interview" && !paused);
  show("#reopenInterview", s === "interview" && paused);
  show("#thanks", s === "thanks");
  $("#targetFrame").inert = s === "thanks";
  if (s === "interview") $("#helpButton span").textContent = "对话记录";
  if (s === "thanks") $("#helpButton span").textContent = "测试说明";
  $("#helpButton").setAttribute(
    "aria-label",
    $("#helpButton span").textContent,
  );
  $("#helpButton").title = $("#helpButton span").textContent;
  syncOrb();
}
async function intro() {
  if (!location.hash) throw Error("请通过邀请方提供的完整体验链接进入。");
  plan = await request();
  voice.tts = plan.tts;
  voice.base = base;
  document.title = plan.name + " · 体验研究";
  all(".product").forEach((el) => (el.textContent = plan.name));
  all(".assignment").forEach((el) => (el.textContent = plan.task));
  const nienie = /^nienie/i.test(plan.name);
  text("#shortName", nienie ? "Nienie" : plan.name);
  text(
    "#description",
    nienie && /nienie-workshop/i.test(plan.url)
      ? "你将体验 Nienie Studio 的在线解压玩具创作功能，然后和 AI 访谈员聊聊你喜欢什么、哪里还不够好。没有标准答案。"
      : "你将体验 " +
          plan.name +
          "。" +
          (plan.value ? plan.value.replace(/[。！]+$/, "") + "。" : "") +
          "然后和 AI 访谈员聊聊你喜欢什么、哪里还不够好。没有标准答案。",
  );
  text(
    "#productIntro",
    nienie
      ? "请像平时一样使用 Nienie Studio。你可以选择玩具、修改外观和手感参数，也可以查看工厂定制说明。之后的访谈会询问你的真实体验。"
      : plan.value,
  );
  text(
    "#visitorStatus",
    preview
      ? "当前为预览，问答会调用真实访谈服务。提交不会保存到项目，也不会计入样本。"
      : "你正在通过研究方的邀请参加本次体验。",
  );
  if (preview) {
    document.body.classList.add("preview");
    text(".preview-label", "预览 · 不计样本");
    text("#brand", "体验研究");
    text("#introNote", "进入后会先看到录制说明，再决定是否继续。");
    text("#privacy", "预览不会保存反馈、录屏或邮箱。");
    text("#submit", "完成预览");
  }
  if (plan.reward > 0) {
    show("#reward");
    text("#reward strong", "体验激励 ¥" + plan.reward);
  }
  if (!navigator.mediaDevices?.getDisplayMedia || !window.MediaRecorder) {
    show("#captureChoice", false);
    text("#captureNote", "当前浏览器无法录屏，仍可正常参与。");
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode)
    $("#useMic").checked = false;
  if (!cameraAvailable) {
    $("#useCamera").checked = $("#cameraDefault").checked = false;
    $("#useCamera").disabled = $("#cameraDefault").disabled = true;
    $("#cameraToggle").hidden = true;
    text(
      "#cameraInfo",
      "当前浏览器无法打开摄像头。你可以在测试网站旁继续访谈。",
    );
  }
  $("#enterTest").disabled = false;
  $("#railMain").disabled = false;
  $("#voiceDefault").checked = $("#useMic").checked;
  if (!$("#useMic").checked)
    text("#voicePrefNote", "当前浏览器不支持语音输入，可以直接打字回答。");
}
initLayout();
intro().catch((e) => {
  text("#description", e.message);
  text("#introNote", "可联系邀请方核对链接和开放时间。");
  show("#enterTest", false);
  show(".intro-facts", false);
});
const toyKeys = new Set();
all(".keyboard-toy span").forEach((key, i) => {
  key.onclick = () => {
    key.classList.add("press");
    setTimeout(() => key.classList.remove("press"), 180);
    toyKeys.add(i);
    const progress = $("#toyProgress");
    progress.classList.toggle("complete", toyKeys.size === 4);
    progress.textContent = toyKeys.size === 4
      ? "4 个图案已点亮 · 准备开始探索"
      : `试按小键盘 · 点亮 ${toyKeys.size} / 4`;
    text(
      ".bubble-two span",
      ["花开啦！", "叮！一颗星", "软软的云", "收到喜欢！"][i],
    );
  };
  key.onkeydown = (e) => {
    if ([" ", "Enter"].includes(e.key)) {
      e.preventDefault();
      key.click();
    }
  };
});
$("#enterTest").onclick = () => $("#consentModal").showModal();
$("#cancelConsent").onclick = () => $("#consentModal").close();
$("#helpButton").onclick = () => {
  openInfo(stage === "interview" ? "history" : "helpModal");
};
$("#closeHelp").onclick = $("#helpOkay").onclick = () =>
  $("#helpModal").close();
$("#recordState").onclick = () => capture.stop();
function tick() {
  data.seconds = Math.min(86400, Math.floor((Date.now() - started) / 1000));
  text(
    "#timer",
    [Math.floor(data.seconds / 60), data.seconds % 60]
      .map((x) => String(x).padStart(2, "0"))
      .join(":"),
  );
}
$("#acceptConsent").onclick = async () => {
  const dialog = $("#consentModal");
  $("#acceptConsent").disabled = true;
  if ($("#capture").checked) {
    try {
      await capture.start();
    } catch (e) {
      text("#captureNote", e.message);
      $("#acceptConsent").disabled = false;
      return;
    }
    if (!dialog.open) {
      capture.stop();
      $("#acceptConsent").disabled = false;
      return;
    }
  }
  dialog.close();
  setStage("experience");
  started = Date.now();
  interval = setInterval(tick, 1000);
  log(plan.url ? "进入嵌入体验页" : "查看体验任务");
  if (plan.url) {
    const frame = $("#targetFrame");
    capture.viewport(frame,false);
    const syncViewport = () => capture.viewport(frame,stage==="experience" &&
      !document.hidden && !$("dialog[open]") && $("#loadingSite").classList.contains("hidden") &&
      $("#frameFallback").classList.contains("hidden"));
    new ResizeObserver(syncViewport).observe(frame);
    const change = new MutationObserver(syncViewport);
    all("dialog,#frameFallback,#loadingSite").forEach(el=>change.observe(el,{attributes:true,attributeFilter:["open","class"]}));
    document.addEventListener("visibilitychange",syncViewport);
    show("#loadingSite");
    const slow = setTimeout(() => {
      if (stage === "experience") show("#frameFallback");
    }, 15000);
    frame.onload = () => {
      clearTimeout(slow);
      show("#loadingSite", false);
      show("#frameFallback", false);
    };
    frame.onerror = () => {
      show("#loadingSite", false);
      show("#frameFallback");
    };
    frame.src = plan.url;
    all(".external").forEach((a) => {
      a.href = plan.url;
      a.onclick = () => {
        if (stage === "experience") log("选择在新标签打开");
      };
    });
    $("#keepWaiting").onclick = () => show("#frameFallback", false);
  } else {
    text("#frameFallback h2", "请使用邀请方提供的产品或原型");
    text("#frameFallback p", plan.task);
    show("#frameFallback a", false);
    show("#keepWaiting", false);
    show("#frameFallback");
  }
};
// A cooperating product can report milestones without sharing DOM or input text.
window.addEventListener("message", (event) => {
  if (stage !== "experience" || !plan?.url ||
      event.source !== $("#targetFrame").contentWindow ||
      event.origin !== new URL(plan.url).origin ||
      !["first100:step","first100:button"].includes(event.data?.type)) return;
  const step = event.data.step;
  if (!["start","change","save","inspect","export","order"].includes(step)) return;
  if (event.data.type==="first100:button") capture.button(step,event.data.x,event.data.y);
  else if (data.steps.length<50) data.steps.push(step);
});
$("#toInterview").onclick = () => {
  if (stage === "interview") resume();
  else $("#outcome").showModal();
};
$("#back").onclick = () => $("#outcome").close();
all("#choices button").forEach(
  (b) =>
    (b.onclick = () => {
      data.outcome = b.textContent;
      all("#choices button").forEach((x) =>
        x.setAttribute("aria-pressed", x === b),
      );
      $("#startInterview").disabled = false;
    }),
);
// This video-only stream stays in the preview element. Display capture ends before it starts.
const cameraAvailable = !!navigator.mediaDevices?.getUserMedia;
const selfView = $("#selfView");
let cameraRequest = 0;
let cameraState = "off";
let cameraSize = "large";
function setCameraSize(size) {
  cameraSize = size;
  const large = cameraState === "on" && size === "large";
  const compact = cameraState === "on" && size === "compact";
  $("#session").classList.toggle("with-camera", large);
  $("#session").classList.toggle("camera-compact", compact);
  $(".site-frame-wrap").inert = large;
  const button = $("#minimizeInterview");
  button.textContent = compact ? "⤢" : "−";
  button.title = large
    ? "缩小为摄像头访谈窗口"
    : compact
      ? "放大摄像头访谈"
      : "最小化访谈并暂停麦克风";
  button.setAttribute("aria-label", button.title);
}
function cameraLayout(state, message = "") {
  cameraState = state;
  const active = state === "on";
  const toggle = $("#cameraToggle");
  if (!active) cameraSize = "large";
  setCameraSize(cameraSize);
  selfView.hidden = !active;
  $("#interviewPanel").scrollTop = 0;
  toggle.setAttribute("aria-pressed", String(active));
  text(
    "#cameraToggle span",
    active ? "关闭摄像头" : state === "pending" ? "取消开启" : "开启摄像头",
  );
  text("#interviewMode", active ? "仅自己可见" : "与 AI 访谈员对话");
  text("#cameraNote", message);
  $("#cameraNote").hidden = !message;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) syncOrb();
}
function releaseCamera(message = "") {
  cameraRequest++;
  selfView.srcObject?.getTracks().forEach((track) => track.stop());
  selfView.srcObject = null;
  cameraLayout("off", message);
}
async function enableCamera() {
  if (
    !cameraAvailable ||
    stage !== "interview" ||
    paused ||
    document.hidden ||
    cameraState !== "off"
  )
    return;
  const requestId = ++cameraRequest;
  cameraLayout("pending", "正在开启摄像头，请允许浏览器访问。");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: { ideal: "user" },
        width: { ideal: 1280 },
        height: { ideal: 720 },
      },
    });
    if (requestId !== cameraRequest) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    const [track] = stream.getVideoTracks();
    selfView.srcObject = stream;
    if (!track || track.readyState === "ended") throw Error();
    track.onended = () => {
      if (requestId !== cameraRequest) return;
      $("#useCamera").checked = false;
      releaseCamera("摄像头已断开，可重新开启或继续访谈。");
    };
    selfView.muted = true;
    selfView.hidden = false;
    await selfView.play();
    if (requestId === cameraRequest) cameraLayout("on");
  } catch (error) {
    if (requestId !== cameraRequest) return;
    $("#useCamera").checked = false;
    releaseCamera(
      error.name === "NotAllowedError"
        ? "未获摄像头权限。可直接继续访谈，或在浏览器中允许后重试。"
        : "摄像头暂不可用。请检查设备或继续访谈。",
    );
  }
}
$("#cameraToggle").onclick = () => {
  const turnOn = cameraState === "off";
  $("#useCamera").checked = turnOn;
  if (turnOn) enableCamera();
  else releaseCamera();
};
$("#startInterview").onclick = () => {
  $("#outcome").close();
  clearInterval(interval);
  tick();
  capture.stop();
  text("#recLabel", "体验用时");
  log("结束体验，进入访谈");
  setStage("interview");
  spoken = $("#useMic").checked;
  if ($("#useCamera").checked) enableCamera();
  if (spoken) voice.listen();
  next();
};
function render() {
  if (stage !== "interview") return;
  const live = !!voice.stream;
  const pending = waiting || voice.decoding;
  const enabled = !!q && !pending;
  const mic = $("#micButton");
  mic.classList.toggle("active", !live);
  mic.title = live ? "关闭麦克风" : voice.opening ? "取消连接" : "打开麦克风";
  mic.setAttribute("aria-label", mic.title);
  show("#slash", !live);
  $("#interruptButton").disabled = !voice.speaking;
  $("#replay").disabled = pending || voice.speaking;
  $("#replay").title = q ? "重听问题" : "重试";
  $("#replay").setAttribute("aria-label", $("#replay").title);
  $("#answer").disabled = !enabled;
  $("#send").disabled = !enabled;
  $("#finishInterview").disabled =
    !data.answers.length || voice.decoding || voice.talking;
  $('[data-step="thanks"]').disabled = $("#finishInterview").disabled;
  text("#turn", "已答 " + data.answers.length + " 题");
  const typing = $("#answer").value.length > 0;
  const status = waiting
    ? "正在整理问题"
    : voice.decoding
      ? "正在转写"
      : voice.speaking
        ? "AI 正在说话"
        : voice.opening
          ? "等待麦克风授权"
          : live && !typing
            ? "正在听你说"
            : "文字访谈";
  text("#voiceStatus", status);
  text(
    "#voiceSubstatus",
    waiting
      ? data.answers.length
        ? `已记下 ${data.answers.length} 条真实发现 · 准备下一问`
        : "正在结合你的体验准备第一问"
      : voice.speaking
        ? "可以直接打断或点击暂停"
        : live && !typing
          ? "停顿约一秒后自动发送"
          : "点击麦克风可切换到语音",
  );
  $("#voiceOrb").className =
    "voice-orb " +
    (voice.speaking ? "speaking" : live && !pending ? "listening" : "");
  text(
    "#voiceHint",
    voice.error ||
      (live
        ? "说话时可打断 AI · 单次最多 30 秒"
        : "麦克风已关闭 · 可打字回答或重听问题"),
  );
}
async function next() {
  const id = ++questionId;
  q = "";
  waiting = true;
  text("#currentQuestion", "");
  text("#questionSource", "实时字幕");
  $(".voice-question").scrollTop = 0;
  render();
  try {
    const result = await request("question", data);
    if (id !== questionId) return;
    q = result.q;
    waiting = false;
    if (!q) return finish();
    text("#currentQuestion", q);
    text(
      "#questionSource",
      {
        plan: "访谈开场",
        deepseek: "DeepSeek 追问",
        probe: "研究员补充",
        fallback: "AI 暂不可用 · 备用问题",
      }[result.source] + " · 实时字幕",
    );
    render();
    if (!paused && spoken) voice.read(q);
  } catch (e) {
    if (id !== questionId) return;
    waiting = false;
    voice.mute();
    text("#currentQuestion", e.message);
    text("#voiceStatus", "提问失败");
    $("#replay").disabled = false;
    $("#replay").title = "重试";
    text("#voiceHint", "点击 ↻ 重试，已有回答会保留。");
  }
}
function reply(answer, mode) {
  const a = answer.trim();
  if (!a || !q || waiting || paused) return;
  voice.silence();
  voice.reset();
  data.answers.push({ q, a, mode });
  text("#heardText", a);
  $("#answer").value = "";
  next();
}
$("#answerForm").onsubmit = (e) => {
  e.preventDefault();
  reply($("#answer").value, "文字");
};
$("#answer").oninput = () => {
  if (voice.stream || voice.opening) voice.mute();
  voice.silence();
  spoken = false;
};
$("#answer").onkeydown = (e) => {
  if (e.key === "Enter" && !e.isComposing && !e.shiftKey) {
    e.preventDefault();
    $("#answerForm").requestSubmit();
  }
};
$("#micButton").onclick = () => {
  if (voice.stream || voice.opening) {
    voice.mute();
    spoken = false;
  } else if ($("#answer").value.trim())
    text("#voiceHint", "请先发送或清空文字回答。");
  else {
    spoken = true;
    $("#answer").value = "";
    voice.listen();
  }
};
$("#interruptButton").onclick = () => voice.silence();
$("#replay").onclick = () => (q ? voice.read(q) : next());
function minimize(returnToProduct = false) {
  paused = true;
  if (cameraState === "pending") $("#useCamera").checked = false;
  releaseCamera();
  text(
    "#resumeText",
    $("#useCamera").checked ? "继续访谈并开启摄像头" : "继续访谈",
  );
  voice.close();
  setStage("interview");
  if (returnToProduct === true) {
    show("#dock", !!plan.url);
    all(".step").forEach((b) => {
      const active = b.dataset.step === "experience";
      b.classList.toggle("active", active);
      b.setAttribute("aria-current", active ? "step" : "false");
    });
  }
}
function resume() {
  paused = false;
  setStage("interview");
  if ($("#useCamera").checked) enableCamera();
  if (spoken) voice.listen();
  if (q && spoken) voice.read(q);
  render();
}
$("#minimizeInterview").onclick = () => {
  if (cameraState === "on")
    setCameraSize(cameraSize === "large" ? "compact" : "large");
  else minimize();
};
$("#reopenInterview").onclick = resume;
$('[data-step="experience"]').onclick = () => minimize(true);
$('[data-step="interview"]').onclick = () =>
  stage === "experience" ? $("#toInterview").click() : resume();
$('[data-step="thanks"]').onclick = $("#finishInterview").onclick = finish;
async function finish() {
  if (!data.answers.length || stage === "thanks" || voice.decoding) return;
  if ($("#answer").value.trim() && q)
    data.answers.push({ q, a: $("#answer").value.trim(), mode: "文字" });
  ++questionId;
  releaseCamera();
  voice.close();
  setStage("thanks");
  text(".thanks-kicker", "第二站已完成 · 核对后提交");
  $("#targetFrame").src = "about:blank";
  text("#recLabel", "已结束");
  text(
    "#review summary",
    data.outcome +
      " · 体验 " +
      data.seconds +
      " 秒 · 核对 " +
      data.answers.length +
      " 条回答",
  );
  for (const item of data.answers) {
    const label = document.createElement("label");
    label.textContent = item.q;
    const edit = document.createElement("textarea");
    edit.rows = 2;
    edit.maxLength = 2000;
    edit.value = item.a;
    edit.oninput = () => {
      item.a = edit.value;
      if (item.mode === "语音") item.mode = "语音校订";
    };
    label.append(edit);
    $("#transcript").append(label);
  }
  $("#submit").disabled = $("#skipEmail").disabled = true;
  clip = await capture.stop();
  $("#submit").disabled = $("#skipEmail").disabled = false;
  if (clip?.size && !completed) {
    $("#clip video").src = URL.createObjectURL(clip);
    show("#clip");
  }
}
function updateContact() {
  const again = $("#again").checked;
  show("#onlyRetest", again);
  if (!again) $("#retestOnly").checked = false;
  const only = $("#retestOnly").checked;
  const input = $("#emailInput");
  input.type = only ? "text" : "email";
  input.placeholder = only ? "邮箱、微信或其他联系方式" : "name@example.com";
  text("#emailLabel", only ? "复测联系方式（可选）" : "邮箱（可选）");
  text("#skipEmail", only ? "不留联系方式，直接完成" : "不留邮箱，直接完成");
}
$("#again").onchange = $("#retestOnly").onchange = updateContact;
let submitting = false;
async function submit(skip) {
  if (submitting || completed) return;
  if (data.answers.some((item) => !item.a.trim())) {
    $("#review").open = true;
    text("#emailMessage", "请补全空白回答。");
    return;
  }
  submitting = true;
  $("#emailForm").inert = true;
  $("#submit").disabled = $("#skipEmail").disabled = true;
  text("#emailMessage", "正在提交，请不要关闭本页…");
  try {
    const payload = {
      ...data,
      again: $("#again").checked,
      contact: skip ? "" : $("#emailInput").value.trim(),
    };
    payload.updates = !!payload.contact && !$("#retestOnly").checked;
    if (!preview) {
      if (clip?.size && $("#attach").checked) {
        const form = new FormData();
        payload.video_windows = capture.windows;
        payload.video_buttons = capture.buttons;
        form.append("data", JSON.stringify(payload));
        form.append("video", clip, "experience");
        await request("submit-video", form);
      } else await request("submit", payload);
    }
    completed = true;
    document.body.classList.add("journey-complete");
    text("#emailMessage", "");
    show("#emailForm", false);
    show("#skipEmail", false);
    $("#clip video").pause();
    if (clip?.size) URL.revokeObjectURL($("#clip video").src);
    clip = null;
    text(".thanks-kicker", preview ? "三站完成 · 预览已完成" : "三站完成 · 体验已完成");
    text(
      "#confirmation",
      preview
        ? "本次预览未提交反馈，也未占用名额。"
        : "反馈已收到！谢谢你抽出时间，现在可以关闭页面了。",
    );
    text("#privacy", "First100　·　用户体验研究");
  } catch (e) {
    text("#emailMessage", e.message + " 回答已保留在当前页，请稍后重试。");
  } finally {
    submitting = false;
    $("#emailForm").inert = false;
    $("#submit").disabled = $("#skipEmail").disabled = false;
  }
}
$("#emailForm").onsubmit = (e) => {
  e.preventDefault();
  submit(false);
};
$("#skipEmail").onclick = () => submit(true);
window.addEventListener("pagehide", () => {
  capture.stop();
  releaseCamera();
  voice.close();
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && stage === "interview" && !paused) minimize();
});

// The same dot grid, faces and display icons as the First100 workspace.
function initLayout() {
  Object.assign(displayIcons, {
    clock: [
      "...#####...",
      "..#.....#..",
      ".#.......#.",
      "#....#....#",
      "#....#....#",
      "#....#....#",
      "#.....#...#",
      "#......#..#",
      ".#.......#.",
      "..#.....#..",
      "...#####...",
    ],
    steps: [
      "..#.......#",
      "..#.......#",
      "..#..###..#",
      "..#..#.#..#",
      "###..#.#..#",
      "#.#..#.#..#",
      "#.####.####",
      "#.........#",
      "###########",
    ],
  });
  const wave =
    '<svg viewBox="0 0 36 28" fill="currentColor" aria-hidden="true">' +
    [1, 3, 5, 3, 7, 5, 3, 3, 1]
      .map(
        (n, i) =>
          "<g>" +
          Array.from(
            { length: n },
            (_, j) =>
              '<circle cx="' +
              (2 + i * 4) +
              '" cy="' +
              (14 + (j - (n - 1) / 2) * 4) +
              '" r="1.48"/>',
          ).join("") +
          "</g>",
      )
      .join("") +
    "</svg>";
  all("[data-icon]").forEach((el) => {
    const name = el.dataset.icon;
    el.innerHTML =
      name === "wave" ? wave : pixels(name, el.closest("#rail") ? 20 : 17);
  });
  all("[data-face]").forEach(
    (el) => (el.innerHTML = recruitmentPortrait(+el.dataset.face)),
  );
  all(".keyboard-toy span").forEach((el, i) => (el.innerHTML = keyArt(i)));
  $(".thanks-flower").innerHTML = keyArt(3);
  all(".modal-close").forEach((b) => (b.innerHTML = pixels("close", 15)));
  $("#toggleRail").onclick = () => {
    const open = $("#rail").classList.toggle("expanded");
    $("#toggleRail").setAttribute("aria-expanded", String(open));
    $("#toggleRail").setAttribute("aria-label", open ? "收起侧栏" : "展开侧栏");
    $("#toggleRail i").innerHTML = pixels(open ? "panelClose" : "panel", 20);
  };
  document.addEventListener("pointerdown", (e) => {
    if (!e.target.closest("#rail") && $("#rail").classList.contains("expanded"))
      $("#toggleRail").click();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("#rail").classList.contains("expanded"))
      $("#toggleRail").click();
  });
  $("#railMain").onclick = () => {
    if ($("#rail").classList.contains("expanded")) $("#toggleRail").click();
    if (stage === "intro") $("#enterTest").click();
    else if (stage === "experience") openInfo("helpModal");
    else if (stage === "interview") {
      if (paused) resume();
      $("#answer").focus();
    } else $(".thanks-overlay").scrollTop = 0;
  };
  all("[data-dialog]").forEach(
    (el) => (el.onclick = () => openInfo(el.dataset.dialog)),
  );
  all("[data-close],.modal-close").forEach(
    (el) => (el.onclick = () => el.closest("dialog").close()),
  );
  $("#settings [data-close]").onclick = () => {
    if (!$("#cameraDefault").disabled)
      $("#useCamera").checked = $("#cameraDefault").checked;
    if (!$("#voiceDefault").disabled)
      $("#useMic").checked = $("#voiceDefault").checked;
    $("#settings").close();
  };
}
function openInfo(id) {
  if ($("#rail").classList.contains("expanded")) $("#toggleRail").click();
  if (stage === "interview" && !paused) minimize();
  if (id === "settings") $("#voiceDefault").checked = $("#useMic").checked;
  if (id === "settings") $("#cameraDefault").checked = $("#useCamera").checked;
  if (id === "history") {
    const list = $("#historyList");
    list.replaceChildren();
    const output = (heading, line) => {
      const block = document.createElement("section"),
        label = document.createElement("b"),
        copy = document.createElement("p");
      label.textContent = heading;
      copy.textContent = line;
      block.append(label, copy);
      list.append(block);
    };
    data.answers.forEach(({ q, a }) => {
      output("AI 访谈员", q);
      output("你", a);
    });
    if (stage === "interview" && q) output("AI 访谈员", q);
    if (!list.childElementCount)
      output(
        "还没有访谈记录",
        "完成产品体验后，可以用语音或文字与 AI 交流。这里会显示本次访谈的问答。",
      );
  }
  $("#" + id).showModal();
}
function keyArt(index) {
  // Build each key legend as a field of circular dots with a soft sampled edge.
  const star = Array.from({ length: 10 }, (_, i) => {
    const t = (Math.PI * i) / 5,
      r = i % 2 ? 5.6 : 12.8;
    return [r * Math.sin(t), -r * Math.cos(t)];
  });
  const inside = (x, y) => {
    switch (index) {
      case 0:
        return (
          Math.hypot(x, y) > 2.3 &&
          Array.from({ length: 5 }, (_, i) =>
            Math.hypot(
              x - 7 * Math.sin((i * 2 * Math.PI) / 5),
              y + 7 * Math.cos((i * 2 * Math.PI) / 5),
            ),
          ).some((d) => d < 4.65)
        );
      case 1:
        return star.reduce((inShape, [x1, y1], i) => {
          const [x2, y2] = star[(i + 1) % 10];
          return y1 > y !== y2 > y &&
            x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1
            ? !inShape
            : inShape;
        }, false);
      case 2:
        return (
          Math.hypot(x + 7, y - 2) < 5.3 ||
          Math.hypot(x - 0.4, y + 1.6) < 6.9 ||
          Math.hypot(x - 7.4, y - 2.7) < 4.65 ||
          (y > 0 && y < 7.3 && Math.abs(x) < 7.3)
        );
      default: {
        const a = x / 10.05,
          b = -(y - 1) / 9.8;
        return (a * a + b * b - 1) ** 3 - a * a * b * b * b <= 0;
      }
    }
  };
  let art =
    '<svg viewBox="-14 -14 28 28" aria-hidden="true" fill="currentColor">';
  for (let x = -13; x <= 13; x++)
    for (let y = -13; y <= 13; y++) {
      const count = [
        [-0.26, -0.26],
        [0.26, 0.26],
        [0.26, -0.26],
        [-0.26, 0.26],
      ].filter(([a, b]) => inside(x + a, y + b)).length;
      if (count)
        art +=
          '<circle cx="' +
          x +
          '" cy="' +
          y +
          '" r="' +
          (0.13 + count * 0.076) +
          '"/>';
    }
  return art + "</svg>";
}
let volume = 0,
  orbFrame;
function syncOrb() {
  cancelAnimationFrame(orbFrame);
  if (stage !== "interview" || paused) return;
  const ctx = $("#voiceOrb canvas").getContext("2d");
  const motion = matchMedia("(prefers-reduced-motion: no-preference)");
  function paint(t) {
    const energy = motion.matches ? volume : 0;
    const angle = motion.matches ? t / 3700 : 0;
    ctx.clearRect(0, 0, 280, 280);
    for (let latitude = -11; latitude <= 11; latitude++) {
      const a = (latitude * Math.PI) / 24;
      for (let n = 0; n < 44; n++) {
        const lon = (n * Math.PI) / 22 + angle;
        const z = Math.cos(a) * Math.cos(lon);
        if (z < 0) continue;
        const size = 114 + energy * 13 * Math.sin(3 * lon + 4 * a + t / 190);
        const x = size * Math.cos(a) * Math.sin(lon);
        const y = size * Math.sin(a);
        ctx.fillStyle =
          Math.abs(latitude) <= 1 && n % 4 !== 0
            ? "#ffc700"
            : "#f8f8f1";
        ctx.beginPath();
        ctx.arc(
          140 + 0.94 * x + 0.34 * y,
          140 + 0.94 * y - 0.34 * x,
          1.8 + z * (3.2 + energy * 1.6),
          0,
          2 * Math.PI,
        );
        ctx.fill();
      }
    }
    if (motion.matches) orbFrame = requestAnimationFrame(paint);
  }
  paint(performance.now());
}
