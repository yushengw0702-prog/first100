(() => {
  "use strict";

  const STORAGE = {
    thread: "opc_thread_id",
    chat: "opc_chat",
    apiKey: "opc_api_key",
    model: "opc_model",
    baseUrl: "opc_base_url",
    imageApiKey: "opc_image_api_key",
    imageModel: "opc_image_model",
    imageBaseUrl: "opc_image_base_url",
    searchApiKey: "opc_search_api_key",
    searchModel: "opc_search_model",
    searchBaseUrl: "opc_search_base_url",
  };

  const TOOL_LABELS = {
    list_project_files: "浏览项目文件",
    read_project_file: "读取项目文件",
    run_comment_screening: "运行评论筛选",
    get_run_summary: "读取运行摘要",
    list_review_queue: "检查复核队列",
    generate_outreach_drafts: "生成私信草稿",
    compute_reply_feedback: "统计回复率",
    generate_promo_image: "生成宣传图",
    generate_user_personas: "生成用户画像",
    social_search: "平台关键词检索",
    generate_launch_media: "生成海报与宣传视频",
    search_social_users: "拉取关键词用户信息",
    inspect_product_url: "打开产品网址试用",
    record_product_demo: "录制产品演示",
    write_project_file: "写入项目文件",
    publish_launch_kit: "发布公开素材页",
  };

  const FALLBACK_SUGGESTIONS = [
    {
      label: "筛选样例评论",
      prompt: "请用 offline 模式筛选 data/sample_comments.csv，然后总结漏斗、分档和 A 档用户。",
    },
    {
      label: "生成用户画像",
      prompt: "请根据 runs/demo 的用户数据生成 3 个用户画像，并说明这是探索性假设；样本不足时要标注。",
    },
    {
      label: "演示平台检索",
      prompt:
        "请用 social_search 对 data/social_search_demo.csv 里「通勤咖啡」「办公室咖啡」的抖音和小红书演示数据做检索总结；明确说明这是导入的演示数据，不是实时平台检索。",
    },
    {
      label: "实时检索抖音/小红书",
      prompt:
        "请用 social_search 联网搜索抖音和小红书上关于「通勤咖啡」的公开作品，每个平台最多 3 条，给出标题、链接和摘要；说明这是公开网页检索结果，需要人工核验。",
    },
    {
      label: "生成样例宣传图",
      prompt:
        "请用 data/sample_product.png 生成宣传图：产品名 MELLOW 修护面霜，产品信息：轻盈不黏腻的日常修护面霜，主打屏障修护与长效保湿，适合换季干燥时使用，品牌 MELLOW，风格 editorial。",
    },
    {
      label: "生成海报与宣传视频",
      prompt:
        "请用 data/sample_product.png 生成产品海报和 30 秒宣传视频：产品名 MELLOW 修护面霜，产品信息：轻盈不黏腻的日常修护面霜，主打屏障修护与长效保湿，适合换季干燥时使用，品牌 MELLOW，语言 zh-CN，风格 editorial，行动号召「了解修护方案」。",
    },
    {
      label: "拉取关键词用户信息",
      prompt:
        "请用 search_social_users 检索关键词「通勤咖啡」在抖音和小红书下的用户信息，每平台最多 3 条作品，联网补全公开主页；汇总昵称、粉丝数、匹配关键词和代表作品，并说明这是公开检索结果、需要人工核验。",
    },
    {
      label: "生成草稿（示例品牌）",
      prompt:
        "请为 runs/demo-outreach 中已通过复核的候选生成私信草稿：使用 config/brand.example.json 和 offline 模式，告诉我输出位置，不要发送。",
    },
  ];

  const state = {
    config: null,
    backendAvailable: false,
    serverKeyAvailable: false,
    threadId: null,
    turns: [],
    busy: false,
    pendingAttachments: [],
    uploadingCount: 0,
  };

  const nodes = {};

  function $(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function storageGet(key, storage) {
    try {
      return storage.getItem(key) || "";
    } catch (_error) {
      return "";
    }
  }

  function storageSet(key, value, storage) {
    try {
      if (value) storage.setItem(key, value);
      else storage.removeItem(key);
    } catch (_error) {
      // Storage can be unavailable in private mode; the app still works for this tab.
    }
  }

  function newId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID().replace(/-/g, "");
    }
    return "t" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }

  function getThreadId() {
    let threadId = storageGet(STORAGE.thread, sessionStorage);
    if (!threadId) {
      threadId = newId();
      storageSet(STORAGE.thread, threadId, sessionStorage);
    }
    return threadId;
  }

  function scrollToBottom(instant) {
    if (!nodes.chat) return;
    window.requestAnimationFrame(() => {
      nodes.chat.scrollTo({
        top: nodes.chat.scrollHeight,
        behavior: instant ? "auto" : "smooth",
      });
    });
  }

  function isNearBottom() {
    if (!nodes.chat) return true;
    return nodes.chat.scrollHeight - nodes.chat.scrollTop - nodes.chat.clientHeight < 180;
  }

  function resizeInput() {
    const input = nodes.messageInput;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 180) + "px";
  }

  // ---------------------------------------------------------------------
  // Header / sidebar state
  // ---------------------------------------------------------------------

  function updateApiBadge() {
    const typedKey = nodes.apiKeyInput ? nodes.apiKeyInput.value.trim() : "";
    if (!state.backendAvailable) {
      nodes.apiBadge.textContent = "后端未连接";
      nodes.apiBadge.className = "api-badge warn";
      nodes.sidebarStatusText.textContent = "无法连接本机后端";
      nodes.sidebarStatusDot.classList.add("warn");
      return;
    }
    if (typedKey) {
      nodes.apiBadge.textContent = "我的 API";
      nodes.apiBadge.className = "api-badge user";
      nodes.sidebarStatusText.textContent = "当前使用你填写的 API Key";
      nodes.sidebarStatusDot.classList.remove("warn");
    } else if (state.serverKeyAvailable) {
      nodes.apiBadge.textContent = "服务器 API";
      nodes.apiBadge.className = "api-badge server";
      nodes.sidebarStatusText.textContent = "当前使用服务器提供的 API";
      nodes.sidebarStatusDot.classList.remove("warn");
    } else {
      nodes.apiBadge.textContent = "需要 API Key";
      nodes.apiBadge.className = "api-badge warn";
      nodes.sidebarStatusText.textContent = "尚未配置 API Key";
      nodes.sidebarStatusDot.classList.add("warn");
    }
  }

  function updateSendState() {
    if (!nodes.sendBtn) return;
    const blocked = state.busy || state.uploadingCount > 0;
    nodes.sendBtn.disabled = blocked;
    nodes.newChatBtn.disabled = blocked;
    nodes.attachBtn.disabled = blocked || state.pendingAttachments.length >= 4;
    nodes.sendLabel.textContent = state.busy ? "处理中" : "发送";
    document.querySelectorAll(".suggestion").forEach((button) => {
      button.disabled = blocked;
    });
  }

  function setBusy(busy) {
    state.busy = Boolean(busy);
    updateSendState();
  }

  let toastTimer = null;

  function showToast(message) {
    if (!nodes.toast) return;
    nodes.toast.textContent = String(message || "");
    nodes.toast.hidden = false;
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      nodes.toast.hidden = true;
    }, 3600);
  }

  function openSidebar() {
    nodes.sidebar.classList.add("open");
    nodes.sidebarBackdrop.hidden = false;
    nodes.menuBtn.setAttribute("aria-expanded", "true");
  }

  function closeSidebar() {
    nodes.sidebar.classList.remove("open");
    nodes.sidebarBackdrop.hidden = true;
    nodes.menuBtn.setAttribute("aria-expanded", "false");
  }

  // ---------------------------------------------------------------------
  // Uploaded product images
  // ---------------------------------------------------------------------

  function renderAttachmentPreview() {
    if (!nodes.attachmentPreview) return;
    nodes.attachmentPreview.replaceChildren();
    if (!state.pendingAttachments.length) {
      nodes.attachmentPreview.hidden = true;
      return;
    }
    nodes.attachmentPreview.hidden = false;
    for (const item of state.pendingAttachments) {
      const chip = el("div", "attachment-chip");
      chip.title = item.name || "图片";
      if (item.url) {
        const image = document.createElement("img");
        image.src = item.url;
        image.alt = item.name || "上传的产品图";
        image.loading = "lazy";
        chip.appendChild(image);
      } else {
        chip.appendChild(el("div", "attachment-loading", "上传中…"));
      }
      const remove = el("button", "remove-attachment", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", "移除图片");
      remove.addEventListener("click", () => {
        state.pendingAttachments = state.pendingAttachments.filter((entry) => entry.id !== item.id);
        renderAttachmentPreview();
        updateSendState();
      });
      chip.appendChild(remove);
      nodes.attachmentPreview.appendChild(chip);
    }
  }

  async function uploadImageFile(file) {
    const form = new FormData();
    form.append("file", file, file.name);
    const response = await fetch("/api/upload", { method: "POST", body: form });
    let data = null;
    try {
      data = await response.json();
    } catch (_error) {
      data = null;
    }
    if (!response.ok) {
      throw new Error(formatErrorDetail(data && data.detail) || `上传失败（${response.status}）`);
    }
    return data;
  }

  function handleFiles(fileList) {
    if (state.busy || state.uploadingCount > 0) return;
    const files = Array.from(fileList || []);
    const allowed = new Set(["image/png", "image/jpeg", "image/webp"]);
    for (const file of files) {
      if (state.pendingAttachments.length >= 4) {
        showToast("最多上传 4 张图片。");
        break;
      }
      if (!allowed.has(file.type)) {
        showToast(`不支持的文件类型：${file.name}`);
        continue;
      }
      if (file.size > 8 * 1024 * 1024) {
        showToast(`图片超过 8 MB：${file.name}`);
        continue;
      }
      const item = { id: newId(), name: file.name, path: null, url: null, uploading: true };
      state.pendingAttachments.push(item);
      state.uploadingCount += 1;
      renderAttachmentPreview();
      updateSendState();
      uploadImageFile(file)
        .then((data) => {
          item.path = data.path;
          item.url = data.url;
          item.name = data.name || file.name;
          item.uploading = false;
        })
        .catch((error) => {
          state.pendingAttachments = state.pendingAttachments.filter((entry) => entry.id !== item.id);
          showToast(error.message || "图片上传失败。");
        })
        .finally(() => {
          state.uploadingCount = Math.max(0, state.uploadingCount - 1);
          renderAttachmentPreview();
          updateSendState();
        });
    }
    if (nodes.fileInput) nodes.fileInput.value = "";
  }

  // ---------------------------------------------------------------------
  // Settings
  // ---------------------------------------------------------------------

  function setSettingsError(message) {
    if (!message) {
      nodes.settingsError.hidden = true;
      nodes.settingsError.textContent = "";
      return;
    }
    nodes.settingsError.hidden = false;
    nodes.settingsError.textContent = message;
  }

  function refreshModalDefaults() {
    const config = state.config;
    if (!config) {
      nodes.modalDefaults.textContent = "服务器配置尚未读取。";
      return;
    }
    const model = config.default_model || "未设置";
    const baseUrl = config.default_base_url || "默认地址";
    const keyState = state.serverKeyAvailable ? "已配置" : "未配置";
    const required = config.user_api_key_required ? "（本服务要求用户自己提供 API Key）" : "";
    const imageModel = config.default_image_model || "沿用通用";
    const imageBaseUrl = config.default_image_base_url || "沿用通用";
    const imageKeyState = config.image_api_key_configured ? "已配置（专用）" : "未配置（沿用通用）";
    const searchModel = config.default_search_model || "沿用通用";
    const searchBaseUrl = config.default_search_base_url || "沿用通用";
    const searchKeyState = config.search_api_key_configured ? "已配置（专用）" : "未配置（沿用通用）";
    nodes.modalDefaults.textContent = [
      `通用：默认模型 ${model} · 默认 Base URL ${baseUrl} · 服务器 API Key：${keyState}${required}`,
      `生图：默认模型 ${imageModel} · 默认 Base URL ${imageBaseUrl} · API Key：${imageKeyState}`,
      `信息抓取：默认模型 ${searchModel} · 默认 Base URL ${searchBaseUrl} · API Key：${searchKeyState}`,
    ].join("\n");
  }

  function openSettings(errorMessage) {
    syncSettingsInputs();
    refreshModalDefaults();
    setSettingsError(errorMessage || "");
    nodes.settingsModal.hidden = false;
    window.setTimeout(() => {
      const target = !nodes.apiKeyInput.value && !state.serverKeyAvailable ? nodes.apiKeyInput : nodes.modelInput;
      if (target) target.focus();
    }, 30);
  }

  function closeSettings() {
    nodes.settingsModal.hidden = true;
    setSettingsError("");
    syncSettingsInputs();
    updateApiBadge();
  }

  function saveSettings() {
    const apiKey = nodes.apiKeyInput.value.trim();
    const model = nodes.modelInput.value.trim();
    const baseUrl = nodes.baseUrlInput.value.trim();
    const serverModel = state.config && state.config.default_model;
    if (!apiKey && !state.serverKeyAvailable) {
      setSettingsError("当前服务器没有提供默认 API Key，请填写你的 API Key。");
      nodes.apiKeyInput.focus();
      return;
    }
    if (!model && !serverModel) {
      setSettingsError("请填写模型名，例如 gpt-5.4-mini。");
      nodes.modelInput.focus();
      return;
    }
    storageSet(STORAGE.apiKey, apiKey, sessionStorage);
    storageSet(STORAGE.model, model, localStorage);
    storageSet(STORAGE.baseUrl, baseUrl, localStorage);
    storageSet(STORAGE.imageApiKey, nodes.imageApiKeyInput.value.trim(), sessionStorage);
    storageSet(STORAGE.imageModel, nodes.imageModelInput.value.trim(), localStorage);
    storageSet(STORAGE.imageBaseUrl, nodes.imageBaseUrlInput.value.trim(), localStorage);
    storageSet(STORAGE.searchApiKey, nodes.searchApiKeyInput.value.trim(), sessionStorage);
    storageSet(STORAGE.searchModel, nodes.searchModelInput.value.trim(), localStorage);
    storageSet(STORAGE.searchBaseUrl, nodes.searchBaseUrlInput.value.trim(), localStorage);
    closeSettings();
    updateApiBadge();
  }

  // ---------------------------------------------------------------------
  // Initial config / lists
  // ---------------------------------------------------------------------

  function renderSuggestions(suggestions) {
    nodes.suggestionList.replaceChildren();
    const list = Array.isArray(suggestions) && suggestions.length ? suggestions : FALLBACK_SUGGESTIONS;
    for (const item of list) {
      if (!item || !item.label || !item.prompt) continue;
      const button = el("button", "suggestion");
      button.type = "button";
      button.textContent = item.label;
      button.title = item.prompt;
      button.disabled = state.busy;
      button.addEventListener("click", () => {
        if (state.busy) return;
        closeSidebar();
        nodes.messageInput.value = item.prompt;
        resizeInput();
        sendMessage(item.prompt);
      });
      nodes.suggestionList.appendChild(button);
    }
  }

  function renderTools(tools) {
    nodes.toolList.replaceChildren();
    if (!Array.isArray(tools) || !tools.length) return;
    for (const item of tools) {
      if (!item || !item.name) continue;
      const li = el("li", "tool-item");
      const dot = el("span", "tool-dot");
      const label = el("span", null, TOOL_LABELS[item.name] || item.name);
      if (item.description) li.title = item.description;
      li.append(dot, label);
      nodes.toolList.appendChild(li);
    }
  }

  function syncSettingsInputs() {
    const config = state.config || {};
    nodes.apiKeyInput.value = storageGet(STORAGE.apiKey, sessionStorage);
    nodes.modelInput.value = storageGet(STORAGE.model, localStorage) || config.default_model || "";
    nodes.baseUrlInput.value = storageGet(STORAGE.baseUrl, localStorage) || config.default_base_url || "";
    nodes.imageApiKeyInput.value = storageGet(STORAGE.imageApiKey, sessionStorage);
    nodes.imageModelInput.value = storageGet(STORAGE.imageModel, localStorage) || config.default_image_model || "";
    nodes.imageBaseUrlInput.value =
      storageGet(STORAGE.imageBaseUrl, localStorage) || config.default_image_base_url || "";
    nodes.searchApiKeyInput.value = storageGet(STORAGE.searchApiKey, sessionStorage);
    nodes.searchModelInput.value = storageGet(STORAGE.searchModel, localStorage) || config.default_search_model || "";
    nodes.searchBaseUrlInput.value =
      storageGet(STORAGE.searchBaseUrl, localStorage) || config.default_search_base_url || "";
    nodes.apiKeyInput.placeholder = state.serverKeyAvailable
      ? "留空则使用服务器提供的 API"
      : "请输入你的 API Key";
    nodes.modelInput.placeholder = config.default_model
      ? `留空则使用服务器默认：${config.default_model}`
      : "例如 gpt-5.4-mini";
    nodes.baseUrlInput.placeholder = config.default_base_url
      ? `留空则使用服务器默认：${config.default_base_url}`
      : "例如 https://api.example.com/v1";
    nodes.imageApiKeyInput.placeholder = config.image_api_key_configured
      ? "留空则使用服务器生图专用 API Key"
      : "留空则沿用通用 API Key";
    nodes.imageModelInput.placeholder = config.default_image_model
      ? `留空则使用服务器生图默认：${config.default_image_model}`
      : "留空则沿用通用模型";
    nodes.imageBaseUrlInput.placeholder = config.default_image_base_url
      ? `留空则使用服务器生图默认：${config.default_image_base_url}`
      : "留空则沿用通用 Base URL";
    nodes.searchApiKeyInput.placeholder = config.search_api_key_configured
      ? "留空则使用服务器信息抓取专用 API Key"
      : "留空则沿用通用 API Key";
    nodes.searchModelInput.placeholder = config.default_search_model
      ? `留空则使用服务器信息抓取默认：${config.default_search_model}`
      : "留空则沿用通用模型";
    nodes.searchBaseUrlInput.placeholder = config.default_search_base_url
      ? `留空则使用服务器信息抓取默认：${config.default_search_base_url}`
      : "留空则沿用通用 Base URL";
  }

  async function loadConfig() {
    try {
      const response = await fetch("/api/config", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`配置请求失败（${response.status}）`);
      const config = await response.json();
      state.config = config;
      state.backendAvailable = true;
      state.serverKeyAvailable = Boolean(config.server_api_key_configured) && !config.user_api_key_required;
      renderTools(config.tools || []);
      renderSuggestions(config.suggestions || []);
      syncSettingsInputs();
      refreshModalDefaults();
      updateApiBadge();
    } catch (_error) {
      state.backendAvailable = false;
      renderSuggestions(FALLBACK_SUGGESTIONS);
      renderTools([]);
      syncSettingsInputs();
      updateApiBadge();
    }
  }

  // ---------------------------------------------------------------------
  // Rendering turns
  // ---------------------------------------------------------------------

  function appendFormattedMessage(container, text) {
    function appendInlineText(parent, value) {
      const pattern =
        /<((?:https?:\/\/)[^>\s]+)>|((?:https?:\/\/|\/(?:published|media)\/)[^\s<>]+)/g;
      let lastIndex = 0;
      let match;
      while ((match = pattern.exec(value))) {
        if (match.index > lastIndex) {
          parent.appendChild(document.createTextNode(value.slice(lastIndex, match.index)));
        }
        let url = match[1] || match[2];
        let trailing = "";
        if (!match[1]) {
          const trimmed = url.match(/^(.*?)([.,;:!?)\]}，。；：！？）】》]+)$/);
          if (trimmed) {
            url = trimmed[1];
            trailing = trimmed[2];
          }
        }
        const link = document.createElement("a");
        link.className = "message-link";
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = url;
        parent.appendChild(link);
        if (trailing) parent.appendChild(document.createTextNode(trailing));
        lastIndex = match.index + match[0].length;
      }
      if (lastIndex < value.length) {
        parent.appendChild(document.createTextNode(value.slice(lastIndex)));
      }
    }

    const parts = String(text).split("```");
    parts.forEach((part, index) => {
      if (index % 2 === 1) {
        const code = part.replace(/^[A-Za-z0-9_-]+\n/, "").replace(/\n$/, "");
        container.appendChild(el("pre", "message-code", code));
      } else {
        const normalized = part.replace(/^#{1,6}\s+(.+)$/gm, "**$1**");
        const segments = normalized.split("`");
        segments.forEach((segment, segmentIndex) => {
          if (!segment) return;
          if (segmentIndex % 2 === 1) {
            container.appendChild(el("code", null, segment));
          } else {
            const strongParts = segment.split("**");
            strongParts.forEach((strongPart, strongIndex) => {
              if (!strongPart) return;
              if (strongIndex % 2 === 1) {
                const strong = el("strong");
                appendInlineText(strong, strongPart);
                container.appendChild(strong);
              } else {
                appendInlineText(container, strongPart);
              }
            });
          }
        });
      }
    });
  }

  function appendImages(container, items, galleryClass, linkClass, scrollOnLoad) {
    const imageUrl = /\.(png|jpe?g|webp|gif)(\?.*)?$/i;
    const videoUrl = /\.(mp4|webm|mov)(\?.*)?$/i;
    const valid = (items || [])
      .map((item) => (typeof item === "string" ? { url: item, name: "素材" } : item))
      .filter((item) => item && item.url && (imageUrl.test(item.url) || videoUrl.test(item.url)));
    if (!valid.length) return;
    const gallery = el("div", galleryClass);
    for (const item of valid) {
      if (videoUrl.test(item.url)) {
        const wrap = el("div", "media-video-wrap");
        if (linkClass) wrap.classList.add(linkClass);
        const video = document.createElement("video");
        video.src = item.url;
        video.controls = true;
        video.playsInline = true;
        video.preload = "metadata";
        video.title = item.name || "宣传视频";
        video.addEventListener("loadedmetadata", () => {
          if (scrollOnLoad || isNearBottom()) scrollToBottom(true);
        });
        wrap.appendChild(video);
        const open = el("a", "media-video-link", "打开视频");
        open.href = item.url;
        open.target = "_blank";
        open.rel = "noopener";
        wrap.appendChild(open);
        gallery.appendChild(wrap);
        continue;
      }
      const link = document.createElement("a");
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.title = item.name || "打开图片";
      if (linkClass) link.className = linkClass;
      const image = document.createElement("img");
      image.src = item.url;
      image.alt = item.name || "图片";
      image.loading = "lazy";
      image.addEventListener("load", () => {
        if (scrollOnLoad || isNearBottom()) scrollToBottom(true);
      });
      link.appendChild(image);
      gallery.appendChild(link);
    }
    container.appendChild(gallery);
  }

  function makeMessageRow(role, text, extraClass, attachments) {
    const row = el("div", `message-row ${role}`);
    const avatar = el("div", `avatar ${role === "user" ? "user" : ""}`, role === "user" ? "你" : "AI");
    const bubble = el("div", `bubble${extraClass ? " " + extraClass : ""}`);
    if (role === "assistant" && !extraClass) {
      appendFormattedMessage(bubble, text);
    } else {
      bubble.textContent = text;
    }
    if (role === "user" && attachments && attachments.length) {
      appendImages(bubble, attachments, "message-gallery", null, true);
    }
    row.append(avatar, bubble);
    return row;
  }

  function appendUserTurn(message, attachments) {
    const turn = el("div", "turn");
    turn.appendChild(makeMessageRow("user", message, null, attachments));
    nodes.messages.appendChild(turn);
    return turn;
  }

  function appendAssistantTurn(events, reply, media) {
    const turn = el("div", "turn");
    const toolPanels = new Map();
    let hasAssistantContent = false;

    for (const event of events || []) {
      if (event.kind === "assistant") {
        if (event.content && String(event.content).trim()) {
          turn.appendChild(makeMessageRow("assistant", String(event.content)));
          hasAssistantContent = true;
        }
        if (Array.isArray(event.tool_calls) && event.tool_calls.length) {
          const panel = makeToolPanel(event.tool_calls, toolPanels);
          turn.appendChild(panel);
        }
      } else if (event.kind === "tool") {
        appendToolResult(event, toolPanels, turn);
      }
    }

    if (!hasAssistantContent && reply) {
      turn.appendChild(makeMessageRow("assistant", String(reply)));
      hasAssistantContent = true;
    }
    if (media && media.length) {
      appendImages(turn, media, "media-gallery", "media-item", true);
    }
    if (!turn.children.length) return null;
    nodes.messages.appendChild(turn);
    return turn;
  }

  function makeToolPanel(toolCalls, toolPanels) {
    const panel = el("div", "tool-panel");
    const head = el("div", "tool-panel-head");
    head.textContent = `工具调用 · ${toolCalls.length}`;
    panel.appendChild(head);
    for (const call of toolCalls) {
      if (!call || !call.name) continue;
      const details = el("details", "tool-call");
      const summary = el("summary");
      const label = TOOL_LABELS[call.name] || call.name;
      const name = el("span", "tool-name", label);
      const args = call.args || {};
      const argsText = JSON.stringify(args);
      const short = argsText.length > 72 ? argsText.slice(0, 69) + "…" : argsText;
      const argsShort = el("span", "tool-args-short", short);
      argsShort.title = argsText;
      summary.title = `${call.name} ${argsText}`;
      summary.append(name, argsShort);
      details.appendChild(summary);
      details.appendChild(el("div", "tool-result-label", "参数"));
      details.appendChild(el("pre", null, JSON.stringify(args, null, 2)));
      const key = call.id || `${call.name}-${Math.random().toString(36).slice(2)}`;
      toolPanels.set(key, details);
      panel.appendChild(details);
    }
    return panel;
  }

  function appendToolResult(event, toolPanels, turn) {
    const key = event.tool_call_id;
    let details = key ? toolPanels.get(key) : null;
    if (!details) {
      const panel = el("div", "tool-panel");
      panel.appendChild(el("div", "tool-panel-head", "工具结果"));
      details = el("details", "tool-call");
      const summary = el("summary");
      summary.appendChild(el("span", "tool-name", event.name || "tool"));
      details.appendChild(summary);
      panel.appendChild(details);
      turn.appendChild(panel);
      if (key) toolPanels.set(key, details);
    }
    const content = String(event.content || "");
    details.appendChild(el("div", "tool-result-label", "结果"));
    details.appendChild(el("pre", null, content));
    if (/\b(error|exception)\b|错误|失败|异常/i.test(content)) {
      details.open = true;
    }
  }

  function appendErrorTurn(message) {
    const turn = el("div", "turn");
    turn.appendChild(makeMessageRow("assistant", message, "error"));
    nodes.messages.appendChild(turn);
    return turn;
  }

  function showWelcome() {
    nodes.welcome.hidden = false;
    nodes.chat.scrollTo({ top: 0, behavior: "auto" });
  }

  function hideWelcome() {
    nodes.welcome.hidden = true;
  }

  function renderStoredTurns() {
    for (const turn of state.turns) {
      if (!turn || typeof turn.message !== "string") continue;
      appendUserTurn(turn.message, turn.attachments || []);
      if (turn.error) {
        appendErrorTurn(String(turn.error));
      } else if (turn.response) {
        appendAssistantTurn(
          turn.response.events || [],
          String(turn.response.reply || ""),
          turn.response.media || []
        );
      }
    }
    if (state.turns.length) hideWelcome();
  }

  function saveTurns() {
    const compact = state.turns.slice(-12).map((turn) => {
      const base = { message: turn.message };
      if (turn.attachments && turn.attachments.length) {
        base.attachments = turn.attachments.map((item) => ({ url: item.url, name: item.name }));
      }
      if (turn.error) {
        base.error = String(turn.error).slice(0, 1500);
      }
      if (turn.response) {
        base.response = {
          reply: String(turn.response.reply || ""),
          media: Array.isArray(turn.response.media) ? turn.response.media : [],
          events: (turn.response.events || []).map((event) => {
            if (event && event.kind === "tool") {
              return { ...event, content: String(event.content || "").slice(0, 1500) };
            }
            return event;
          }),
        };
      }
      return base;
    });
    storageSet(STORAGE.chat, JSON.stringify(compact), sessionStorage);
  }

  function restoreTurns() {
    const raw = storageGet(STORAGE.chat, sessionStorage);
    if (!raw) return;
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        state.turns = parsed.filter((turn) => turn && typeof turn.message === "string");
      }
    } catch (_error) {
      state.turns = [];
      storageSet(STORAGE.chat, "", sessionStorage);
    }
  }

  // ---------------------------------------------------------------------
  // Chat requests
  // ---------------------------------------------------------------------

  function shortenToolArgs(args) {
    const text = JSON.stringify(args || {});
    return text.length > 110 ? text.slice(0, 107) + "…" : text;
  }

  function createProgressTurn() {
    const turn = el("div", "turn progress-row");
    const row = el("div", "message-row assistant");
    const avatar = el("div", "avatar", "AI");
    const bubble = el("div", "bubble progress-bubble");
    const head = el("div", "progress-head");
    const dots = el("span", "typing-dots");
    dots.append(el("span"), el("span"), el("span"));
    const text = el("span", "typing-text", "正在处理… 0s");
    head.append(dots, text);
    const stage = el("div", "progress-stage", "正在连接…");
    const meta = el("div", "progress-meta", "已用时 0s");
    const timeline = el("div", "progress-timeline");
    bubble.append(head, stage, meta, timeline);
    row.append(avatar, bubble);
    turn.appendChild(row);
    nodes.messages.appendChild(turn);
    scrollToBottom();

    const startedAt = Date.now();
    let lastActivity = startedAt;
    let step = 0;
    const stepItems = new Map();
    const timer = window.setInterval(() => {
      const seconds = Math.floor((Date.now() - startedAt) / 1000);
      const ago = Math.floor((Date.now() - lastActivity) / 1000);
      text.textContent = `正在处理… ${seconds}s`;
      meta.textContent = `第 ${step} 步 · 已用时 ${seconds}s · 最近活动 ${ago}s 前`;
    }, 1000);

    function touch() {
      lastActivity = Date.now();
    }

    function addToolCall(call) {
      if (!call || !call.name) return;
      const item = el("div", "live-step");
      item.dataset.state = "running";
      if (call.id) item.dataset.callId = String(call.id);
      const icon = el("span", "live-step-icon", "…");
      const body = el("div", "live-step-body");
      const title = el("div", "live-step-title");
      title.append("准备调用 ", el("strong", null, TOOL_LABELS[call.name] || call.name));
      const args = el("div", "live-step-args", shortenToolArgs(call.args));
      args.title = JSON.stringify(call.args || {}, null, 2);
      body.append(title, args);
      item.append(icon, body);
      timeline.appendChild(item);
      if (call.id) stepItems.set(String(call.id), item);
      scrollToBottom();
    }

    function addToolResult(event) {
      const key = event.tool_call_id ? String(event.tool_call_id) : "";
      let item = key ? stepItems.get(key) : null;
      if (!item) {
        item = el("div", "live-step");
        item.dataset.state = "running";
        const icon = el("span", "live-step-icon", "…");
        const body = el("div", "live-step-body");
        body.append(el("div", "live-step-title", TOOL_LABELS[event.name] || event.name || "工具"));
        item.append(icon, body);
        timeline.appendChild(item);
      }
      item.dataset.state = "done";
      const icon = item.querySelector(".live-step-icon");
      if (icon) icon.textContent = "✓";
      const title = item.querySelector(".live-step-title");
      if (title) {
        title.replaceChildren("已完成 ", el("strong", null, TOOL_LABELS[event.name] || event.name || "工具"));
      }
      const details = document.createElement("details");
      details.className = "live-step-details";
      const summary = document.createElement("summary");
      summary.textContent = "查看返回结果";
      const pre = document.createElement("pre");
      pre.textContent = String(event.content || "").slice(0, 6000);
      details.append(summary, pre);
      (item.querySelector(".live-step-body") || item).appendChild(details);
      scrollToBottom();
    }

    function addEvent(event, eventStep) {
      if (!event) return;
      if (Number.isFinite(Number(eventStep))) step = Math.max(step, Number(eventStep));
      touch();
      if (event.kind === "assistant") {
        const content = String(event.content || "").trim();
        if (content) {
          const note = el("div", "progress-note");
          appendFormattedMessage(note, content.slice(0, 1500));
          timeline.appendChild(note);
          scrollToBottom();
        }
        for (const call of event.tool_calls || []) addToolCall(call);
      } else if (event.kind === "tool") {
        addToolResult(event);
      }
    }

    return {
      setStage(label, stepValue) {
        if (Number.isFinite(Number(stepValue))) step = Math.max(step, Number(stepValue));
        if (label) stage.textContent = String(label);
        touch();
      },
      addEvent,
      heartbeat() {
        touch();
      },
      stop() {
        window.clearInterval(timer);
        turn.remove();
      },
    };
  }

  async function readChatStream(httpResponse, onItem) {
    if (!httpResponse.body || typeof httpResponse.body.getReader !== "function") {
      throw new Error("当前浏览器不支持流式响应。");
    }
    const reader = httpResponse.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const emit = (line) => {
      const text = line.trim();
      if (text) onItem(JSON.parse(text));
    };
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf("\n");
      while (newline >= 0) {
        emit(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        newline = buffer.indexOf("\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) emit(buffer);
  }

  function formatErrorDetail(detail) {
    if (!detail) return "";
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => (item && (item.msg || item.message)) || JSON.stringify(item))
        .join("；");
    }
    return JSON.stringify(detail);
  }

  async function sendMessage(rawText) {
    if (state.busy) return;
    if (state.uploadingCount > 0) {
      showToast("图片还在上传，请稍候。");
      return;
    }
    const text = String(rawText || "").trim();
    if (!text) return;
    if (!state.backendAvailable) {
      openSettings("无法连接本机后端，请确认网站服务正在运行。");
      return;
    }

    const apiKey = nodes.apiKeyInput.value.trim();
    const imageApiKey = nodes.imageApiKeyInput.value.trim();
    const imageModel = nodes.imageModelInput.value.trim();
    const imageBaseUrl = nodes.imageBaseUrlInput.value.trim();
    const searchApiKey = nodes.searchApiKeyInput.value.trim();
    const searchModel = nodes.searchModelInput.value.trim();
    const searchBaseUrl = nodes.searchBaseUrlInput.value.trim();
    if (!apiKey && !state.serverKeyAvailable) {
      openSettings("还没有可用的 API Key。请填写你的 API Key 后再试。");
      return;
    }
    const serverModel = state.config && state.config.default_model;
    if (!nodes.modelInput.value.trim() && !serverModel) {
      openSettings("还没有指定模型。请填写模型名后再试。");
      return;
    }

    const attachments = state.pendingAttachments
      .filter((item) => item.path)
      .map((item) => ({ path: item.path, url: item.url, name: item.name }));
    const payload = {
      message: text,
      thread_id: state.threadId,
    };
    if (attachments.length) payload.attachments = attachments.map((item) => item.path);
    if (apiKey) payload.api_key = apiKey;
    if (nodes.modelInput.value.trim()) payload.model = nodes.modelInput.value.trim();
    if (nodes.baseUrlInput.value.trim()) payload.base_url = nodes.baseUrlInput.value.trim();
    if (imageApiKey) payload.image_api_key = imageApiKey;
    if (imageModel) payload.image_model = imageModel;
    if (imageBaseUrl) payload.image_base_url = imageBaseUrl;
    if (searchApiKey) payload.search_api_key = searchApiKey;
    if (searchModel) payload.search_model = searchModel;
    if (searchBaseUrl) payload.search_base_url = searchBaseUrl;

    hideWelcome();
    nodes.messageInput.value = "";
    resizeInput();
    appendUserTurn(text, attachments);
    state.pendingAttachments = [];
    renderAttachmentPreview();
    const progress = createProgressTurn();
    setBusy(true);
    closeSidebar();

    let response = null;
    let errorMessage = "";
    try {
      const httpResponse = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
        body: JSON.stringify(payload),
      });
      if (!httpResponse.ok) {
        let data = null;
        try {
          data = await httpResponse.json();
        } catch (_error) {
          data = null;
        }
        const detail = data && data.detail;
        throw new Error(formatErrorDetail(detail) || `请求失败（${httpResponse.status}）`);
      }
      await readChatStream(httpResponse, (item) => {
        if (!item || typeof item !== "object") return;
        if (item.type === "start") {
          progress.setStage("已连接，正在思考…");
        } else if (item.type === "stage") {
          progress.setStage(item.label, item.step);
        } else if (item.type === "event") {
          progress.addEvent(item.event, item.step);
        } else if (item.type === "heartbeat") {
          progress.heartbeat();
        } else if (item.type === "done") {
          const result = item.result || {};
          response = {
            reply: String(result.reply || ""),
            events: Array.isArray(result.events) ? result.events : [],
            media: Array.isArray(result.media) ? result.media : [],
          };
        } else if (item.type === "error") {
          throw new Error(String(item.detail || "助理运行失败。"));
        }
      });
      if (!response) {
        throw new Error("连接中断，未收到助理的最终结果，请重试。");
      }
    } catch (error) {
      errorMessage = error && error.message ? error.message : "请求失败。";
    } finally {
      progress.stop();
      setBusy(false);
    }

    if (response) {
      state.turns.push({ message: text, attachments, response });
      appendAssistantTurn(response.events, response.reply, response.media);
    } else {
      state.turns.push({ message: text, attachments, error: errorMessage });
      appendErrorTurn(errorMessage || "请求失败。");
    }
    saveTurns();
    scrollToBottom();
  }

  function newChat() {
    if (state.busy || state.uploadingCount > 0) return;
    if (
      state.turns.length &&
      !window.confirm("开始新会话？当前页面的对话记录将被清空。")
    ) {
      return;
    }
    state.threadId = newId();
    storageSet(STORAGE.thread, state.threadId, sessionStorage);
    storageSet(STORAGE.chat, "", sessionStorage);
    state.turns = [];
    state.pendingAttachments = [];
    nodes.messages.replaceChildren();
    renderAttachmentPreview();
    showWelcome();
    closeSidebar();
    closeSettings();
    setBusy(false);
    nodes.messageInput.focus();
  }

  // ---------------------------------------------------------------------
  // Wiring
  // ---------------------------------------------------------------------

  function cacheNodes() {
    nodes.sidebar = $("sidebar");
    nodes.sidebarBackdrop = $("sidebar-backdrop");
    nodes.menuBtn = $("menu-btn");
    nodes.newChatBtn = $("new-chat-btn");
    nodes.suggestionList = $("suggestion-list");
    nodes.toolList = $("tool-list");
    nodes.messages = $("messages");
    nodes.welcome = $("welcome");
    nodes.chat = $("chat");
    nodes.composer = $("composer");
    nodes.messageInput = $("message-input");
    nodes.sendBtn = $("send-btn");
    nodes.sendLabel = nodes.sendBtn ? nodes.sendBtn.querySelector(".send-label") : null;
    nodes.attachBtn = $("attach-btn");
    nodes.fileInput = $("file-input");
    nodes.attachmentPreview = $("attachment-preview");
    nodes.toast = $("toast");
    nodes.settingsBtn = $("settings-btn");
    nodes.settingsModal = $("settings-modal");
    nodes.settingsCloseBtn = $("settings-close-btn");
    nodes.settingsCancelBtn = $("settings-cancel-btn");
    nodes.settingsSaveBtn = $("settings-save-btn");
    nodes.apiKeyInput = $("api-key-input");
    nodes.modelInput = $("model-input");
    nodes.baseUrlInput = $("base-url-input");
    nodes.imageApiKeyInput = $("image-api-key-input");
    nodes.imageModelInput = $("image-model-input");
    nodes.imageBaseUrlInput = $("image-base-url-input");
    nodes.searchApiKeyInput = $("search-api-key-input");
    nodes.searchModelInput = $("search-model-input");
    nodes.searchBaseUrlInput = $("search-base-url-input");
    nodes.modalDefaults = $("modal-defaults");
    nodes.settingsError = $("settings-error");
    nodes.apiBadge = $("api-badge");
    nodes.sidebarStatusText = $("sidebar-status-text");
    nodes.sidebarStatusDot = $("sidebar-status-dot");
  }

  function wireEvents() {
    nodes.composer.addEventListener("submit", (event) => {
      event.preventDefault();
      if (state.busy || state.uploadingCount > 0) return;
      sendMessage(nodes.messageInput.value);
    });

    nodes.messageInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        if (!state.busy && state.uploadingCount === 0) sendMessage(nodes.messageInput.value);
      }
    });
    nodes.messageInput.addEventListener("input", resizeInput);
    nodes.attachBtn.addEventListener("click", () => nodes.fileInput.click());
    nodes.fileInput.addEventListener("change", () => handleFiles(nodes.fileInput.files));

    nodes.newChatBtn.addEventListener("click", newChat);
    nodes.menuBtn.addEventListener("click", () => {
      if (nodes.sidebar.classList.contains("open")) closeSidebar();
      else openSidebar();
    });
    nodes.sidebarBackdrop.addEventListener("click", closeSidebar);
    nodes.sidebar.addEventListener("click", (event) => {
      if (event.target.closest(".suggestion") || event.target.closest("#new-chat-btn")) {
        closeSidebar();
      }
    });

    nodes.settingsBtn.addEventListener("click", () => openSettings(""));
    nodes.settingsCloseBtn.addEventListener("click", closeSettings);
    nodes.settingsCancelBtn.addEventListener("click", closeSettings);
    nodes.settingsSaveBtn.addEventListener("click", saveSettings);
    nodes.settingsModal.addEventListener("click", (event) => {
      if (event.target === nodes.settingsModal) closeSettings();
    });
    nodes.apiKeyInput.addEventListener("input", updateApiBadge);

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!nodes.settingsModal.hidden) {
        closeSettings();
      } else if (nodes.sidebar.classList.contains("open")) {
        closeSidebar();
      }
    });

    nodes.apiBadge.addEventListener("click", () => openSettings(""));
    nodes.apiBadge.style.cursor = "pointer";
    nodes.apiBadge.title = "打开 API 设置";
  }

  async function init() {
    cacheNodes();
    state.threadId = getThreadId();
    restoreTurns();
    renderStoredTurns();
    wireEvents();
    nodes.sendBtn.disabled = true;
    nodes.newChatBtn.disabled = true;
    nodes.attachBtn.disabled = true;
    syncSettingsInputs();
    resizeInput();
    await loadConfig();
    syncSettingsInputs();
    refreshModalDefaults();
    updateApiBadge();
    setBusy(false);
    if (state.turns.length) {
      hideWelcome();
      scrollToBottom(true);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
