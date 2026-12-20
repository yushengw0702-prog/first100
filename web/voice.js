(() => {
  "use strict";

  // 语音访谈：独立叠加在原 app.js 之上，不修改原聊天逻辑。
  // 助手回复出现后自动用女声朗读；朗读结束自动开麦克风听回答；
  // 识别出的文字填回输入框并自动发送（发送前加访谈指令前缀，已有捕获监听保证）。
  // 后端 Edge 女声合成不可用时，回退浏览器自带中文女声。

  const STORAGE = {
    enabled: "opc_voice_interview",
    voiceKey: "opc_voice_key",
  };

  const INTERVIEW_PREFIX =
    "（语音访谈模式：你正在用语音向我提问，做产品体验访谈。请像真人访谈员一样：" +
    "一次只问一个具体问题，语言口语化、简短；先简短回应我刚说的，再追问一个具体细节" +
    "（哪一步、当时在做什么、为什么）。不要列长清单，不要用表格，不要一次问多个问题。）\n";

  const FEMALE_HINTS = [
    "xiaoxiao",
    "yaoyao",
    "tingting",
    "xiaoyu",
    "meijia",
    "huihui",
    "yunxia",
    "xiaohan",
    "xiaoyi",
  ];

  const TTS_FETCH_TIMEOUT_MS =
    Number(window.__OPC_TTS_TIMEOUT_MS) > 0 ? Number(window.__OPC_TTS_TIMEOUT_MS) : 15000;

  const state = {
    enabled: false,
    voiceKey: "",
    audio: null,
    speaking: false,
    recognition: null,
    listening: false,
    lastSpokenHash: "",
    speakTimer: null,
    fromRecognition: false,
    userEditing: false,
  };

  const nodes = {};

  function $(id) {
    return document.getElementById(id);
  }

  function storageGet(key) {
    try {
      return localStorage.getItem(key) || "";
    } catch (_error) {
      return "";
    }
  }

  function storageSet(key, value) {
    try {
      if (value) localStorage.setItem(key, value);
      else localStorage.removeItem(key);
    } catch (_error) {
      // 隐私模式下存储不可用时，语音仍可在当前页面工作。
    }
  }

  function setStatus(text) {
    if (nodes.voiceStatus) nodes.voiceStatus.textContent = text;
  }

  function hashText(text) {
    let hash = 5381;
    const value = String(text || "");
    for (let i = 0; i < value.length; i += 1) {
      hash = ((hash << 5) + hash + value.charCodeAt(i)) >>> 0;
    }
    return hash.toString(36) + ":" + value.length;
  }

  // 与后端 opc_agent/voice.py 的清洗保持一致：去掉代码块、链接、Markdown 符号。
  function cleanSpeechText(text) {
    let cleaned = String(text || "");
    cleaned = cleaned.replace(/```[\s\S]*?```/g, " ");
    cleaned = cleaned.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
    cleaned = cleaned.replace(/<https?:\/\/[^>\s]+>|https?:\/\/[^\s<>\]]+/g, " ");
    cleaned = cleaned.replace(/\/(media|published)\/[^\s<>\]]+/g, " ");
    cleaned = cleaned.replace(/`([^`]*)`/g, "$1");
    cleaned = cleaned.replace(/^\s*[>\-*+•#]+\s*/gm, "");
    cleaned = cleaned.replace(/\*\*|__/g, "").replace(/\|/g, "，");
    cleaned = cleaned.replace(/\s+/g, " ").trim();
    return cleaned;
  }

  function pickBrowserFemaleVoice() {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    const chinese = voices.filter((v) => /^zh[-_]/i.test(v.lang || ""));
    const pool = chinese.length ? chinese : voices;
    for (const hint of FEMALE_HINTS) {
      const found = pool.find((v) => (v.name || "").toLowerCase().includes(hint));
      if (found) return found;
    }
    return pool[0] || null;
  }

  function stopSpeaking() {
    if (state.audio) {
      try {
        state.audio.pause();
        state.audio.currentTime = 0;
      } catch (_error) {
        // 忽略暂停失败，继续清理状态。
      }
      state.audio = null;
    }
    if ("speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_error) {
        // 忽略取消失败。
      }
    }
    state.speaking = false;
    if (nodes.voiceStopBtn) nodes.voiceStopBtn.hidden = true;
  }

  function finishSpeaking() {
    const wasSpeaking = state.speaking;
    state.audio = null;
    state.speaking = false;
    if (nodes.voiceStopBtn) nodes.voiceStopBtn.hidden = true;
    if (!wasSpeaking) return;
    if (state.enabled) {
      setStatus("说完了，正在听你回答……");
      window.setTimeout(() => {
        if (state.enabled && !state.speaking) startListening(true);
      }, 350);
    } else {
      setStatus("朗读结束。");
    }
  }

  function waitForVoices(timeoutMs) {
    return new Promise((resolve) => {
      if (!("speechSynthesis" in window)) {
        resolve();
        return;
      }
      if (window.speechSynthesis.getVoices().length) {
        resolve();
        return;
      }
      const timer = window.setTimeout(resolve, timeoutMs);
      const handler = () => {
        window.clearTimeout(timer);
        window.speechSynthesis.removeEventListener("voiceschanged", handler);
        resolve();
      };
      window.speechSynthesis.addEventListener("voiceschanged", handler);
    });
  }

  async function speakWithBrowser(text) {
    if (!("speechSynthesis" in window)) return false;
    // Chrome 刚 cancel 后立即 speak 容易丢一句；声音列表也可能还没加载完。
    await waitForVoices(900);
    await new Promise((resolve) => window.setTimeout(resolve, 60));
    try {
      window.speechSynthesis.resume();
    } catch (_error) {
      // resume 不可用时继续尝试朗读。
    }
    return new Promise((resolve) => {
      const voice = pickBrowserFemaleVoice();
      const utterance = new SpeechSynthesisUtterance(text.slice(0, 1200));
      utterance.lang = "zh-CN";
      if (voice) utterance.voice = voice;
      utterance.rate = 1.03;
      utterance.pitch = 1.05;
      utterance.onend = () => {
        finishSpeaking();
        resolve(true);
      };
      utterance.onerror = () => {
        state.speaking = false;
        if (nodes.voiceStopBtn) nodes.voiceStopBtn.hidden = true;
        resolve(false);
      };
      try {
        window.speechSynthesis.speak(utterance);
      } catch (_error) {
        resolve(false);
      }
    });
  }

  async function speak(text) {
    const cleaned = cleanSpeechText(text);
    if (!cleaned) return;
    stopSpeaking();
    stopListening();
    state.speaking = true;
    if (nodes.voiceStopBtn) nodes.voiceStopBtn.hidden = false;
    setStatus("正在用女声提问……");

    try {
      const payload = { text: cleaned };
      if (state.voiceKey) payload.voice = state.voiceKey;
      const controller =
        typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = controller
        ? window.setTimeout(() => {
            try {
              controller.abort();
            } catch (_error) {
              // 忽略中止失败。
            }
          }, TTS_FETCH_TIMEOUT_MS)
        : null;
      let response;
      try {
        response = await fetch("/api/voice/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify(payload),
          signal: controller ? controller.signal : undefined,
        });
      } finally {
        if (timer) window.clearTimeout(timer);
      }
      if (response.ok) {
        const data = await response.json();
        if (data && data.url) {
          const audio = new Audio(data.url);
          state.audio = audio;
          audio.onended = finishSpeaking;
          audio.onerror = () => {
            state.audio = null;
            speakWithBrowser(cleaned).then((done) => {
              if (!done) setStatus("朗读失败，请直接看文字回复。");
            });
          };
          await audio.play();
          return;
        }
      }
    } catch (_error) {
      // 后端合成不可用时回退到浏览器语音，不打断对话。
    }
    const done = await speakWithBrowser(cleaned);
    if (!done && state.speaking) {
      state.speaking = false;
      if (nodes.voiceStopBtn) nodes.voiceStopBtn.hidden = true;
      setStatus("朗读失败，请直接看文字回复。");
    }
  }

  function recognitionCtor() {
    return window.SpeechRecognition || window.webkitSpeechRecognition || null;
  }

  function updateMicButton() {
    if (!nodes.voiceMicBtn) return;
    nodes.voiceMicBtn.classList.toggle("recording", state.listening);
    nodes.voiceMicBtn.classList.toggle("active", state.enabled && !state.listening);
    nodes.voiceMicBtn.setAttribute("aria-pressed", state.listening ? "true" : "false");
    nodes.voiceMicBtn.title = state.listening ? "停止录音" : "开口回答（语音输入）";
  }

  function stopListening() {
    if (state.recognition) {
      try {
        state.recognition.abort();
      } catch (_error) {
        try {
          state.recognition.stop();
        } catch (_ignored) {
          // 忽略停止失败。
        }
      }
      state.recognition = null;
    }
    state.listening = false;
    updateMicButton();
  }

  function withInterviewPrefix(text) {
    const value = String(text || "").trim();
    if (!state.enabled || !value) return text;
    if (value.startsWith("（语音访谈模式")) return text;
    return INTERVIEW_PREFIX + value;
  }

  function setInputFromRecognition(value) {
    state.fromRecognition = true;
    try {
      nodes.messageInput.value = value;
      nodes.messageInput.dispatchEvent(new Event("input", { bubbles: true }));
    } finally {
      state.fromRecognition = false;
    }
  }

  function submitWithText(text) {
    if (!nodes.messageInput || !nodes.composer) return;
    state.userEditing = false;
    nodes.messageInput.value = withInterviewPrefix(text);
    nodes.composer.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  }

  function startListening(autoSend) {
    const Ctor = recognitionCtor();
    if (!Ctor) {
      setStatus("这个浏览器不支持语音识别，请打字回答，或换 Chrome/Edge。");
      return;
    }
    if (state.speaking) stopSpeaking();
    stopListening();

    const recognition = new Ctor();
    recognition.lang = "zh-CN";
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;
    state.recognition = recognition;
    state.listening = true;
    state.userEditing = Boolean(
      nodes.messageInput && nodes.messageInput.value.trim() && !state.fromRecognition
    );
    updateMicButton();
    setStatus("正在听，请直接说话回答……");

    let receivedFinal = false;
    recognition.onresult = (event) => {
      let interim = "";
      let finalText = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const transcript = result[0] ? result[0].transcript : "";
        if (result.isFinal) finalText += transcript;
        else interim += transcript;
      }
      finalText = finalText.trim();
      if (finalText) {
        receivedFinal = true;
        if (autoSend && nodes.messageInput && !state.userEditing) {
          submitWithText(finalText);
          setStatus("已把你的回答发给助手，等待它继续提问……");
        } else if (nodes.messageInput && !state.userEditing) {
          setInputFromRecognition(finalText);
          setStatus("已转成文字，确认后点发送，或继续修改。");
        } else if (nodes.messageInput) {
          setStatus("识别到语音，但你正在打字，已保留输入框里的文字。");
        }
      } else if (interim && nodes.messageInput && !state.userEditing) {
        setInputFromRecognition(interim);
      }
    };
    recognition.onerror = (event) => {
      const code = event && event.error ? event.error : "";
      if (code === "not-allowed" || code === "service-not-allowed") {
        setStatus("麦克风权限被拒绝，请在浏览器地址栏允许麦克风后再试，或打字回答。");
      } else if (code === "no-speech") {
        setStatus("没有听到声音。再点一次麦克风，或打字回答。");
      } else if (code !== "aborted") {
        setStatus("识别出错（" + code + "），请打字回答。");
      }
      if (!receivedFinal) {
        state.listening = false;
        updateMicButton();
      }
    };
    recognition.onend = () => {
      state.recognition = null;
      state.listening = false;
      updateMicButton();
      if (state.enabled && !receivedFinal && !state.speaking && nodes.voiceStatus.textContent.startsWith("正在听")) {
        setStatus("录音结束。想继续回答就点麦克风，或打字发送。");
      }
    };

    try {
      recognition.start();
    } catch (_error) {
      state.listening = false;
      state.recognition = null;
      updateMicButton();
      setStatus("麦克风启动失败，请打字回答。");
    }
  }

  function lastAssistantText() {
    if (!nodes.messages) return "";
    const bubbles = nodes.messages.querySelectorAll(".message-row.assistant .bubble:not(.error):not(.typing-bubble)");
    if (!bubbles.length) return "";
    return (bubbles[bubbles.length - 1].textContent || "").trim();
  }

  function scheduleSpeakLatest() {
    if (state.speakTimer) window.clearTimeout(state.speakTimer);
    state.speakTimer = window.setTimeout(() => {
      state.speakTimer = null;
      if (!state.enabled) return;
      const text = lastAssistantText();
      if (!text) return;
      const key = hashText(text);
      if (key === state.lastSpokenHash) return;
      state.lastSpokenHash = key;
      speak(text).catch(() => {
        // 朗读失败不能影响文字对话，状态在 speak 内部清理。
      });
    }, 700);
  }

  async function loadVoiceConfig() {
    try {
      const response = await fetch("/api/config", { headers: { Accept: "application/json" } });
      if (!response.ok) return;
      const config = await response.json();
      const voice = config && config.voice ? config.voice : null;
      if (!voice || !Array.isArray(voice.voices) || !nodes.voiceSelect) return;
      nodes.voiceSelect.replaceChildren();
      for (const item of voice.voices) {
        const option = document.createElement("option");
        option.value = item.key;
        option.textContent = item.label;
        nodes.voiceSelect.appendChild(option);
      }
      const stored = storageGet(STORAGE.voiceKey);
      const initial = stored && voice.voices.some((v) => v.key === stored) ? stored : voice.default_voice || "";
      if (initial) nodes.voiceSelect.value = initial;
      state.voiceKey = nodes.voiceSelect.value || "";
      if (!voice.available) {
        setStatus(
          voice.provider === "doubao"
            ? "豆包凭据未配置完整，开启后将用浏览器中文女声朗读。"
            : "后端女声未安装 edge-tts，开启后将用浏览器中文女声朗读。"
        );
      } else if (!state.enabled) {
        setStatus("女声已就绪（" + (nodes.voiceSelect.selectedOptions[0]?.textContent || "") + "），勾选语音访谈即可开口对话。");
      }
    } catch (_error) {
      // 配置读取失败时保持默认选项，浏览器回退仍可用。
    }
  }

  function updatePlaceholder() {
    if (!nodes.messageInput) return;
    nodes.messageInput.placeholder = state.enabled
      ? "打字回答也可以，或点麦克风开口……（语音访谈已开）"
      : "告诉助理要做什么；也可以先上传产品图……";
  }

  function setEnabled(enabled) {
    state.enabled = Boolean(enabled);
    storageSet(STORAGE.enabled, state.enabled ? "1" : "");
    if (nodes.voiceToggle) nodes.voiceToggle.checked = state.enabled;
    updatePlaceholder();
    if (!state.enabled) {
      stopSpeaking();
      stopListening();
      if (state.speakTimer) {
        window.clearTimeout(state.speakTimer);
        state.speakTimer = null;
      }
      setStatus("语音访谈已关闭，助手只用文字回复。");
    } else {
      state.lastSpokenHash = hashText(lastAssistantText());
      setStatus("语音访谈开：助手会出声提问，你可以开口回答，也可以直接在输入框打字发送。");
    }
    updateMicButton();
  }

  function wireVoice() {
    nodes.voiceBar = $("voice-bar");
    nodes.voiceToggle = $("voice-toggle");
    nodes.voiceSelect = $("voice-select");
    nodes.voiceStatus = $("voice-status");
    nodes.voiceStopBtn = $("voice-stop-btn");
    nodes.voiceMicBtn = $("voice-mic-btn");
    nodes.messages = $("messages");
    nodes.composer = $("composer");
    nodes.messageInput = $("message-input");
    nodes.sendBtn = $("send-btn");

    if (!nodes.voiceToggle || !nodes.voiceMicBtn || !nodes.messageInput) return;

    state.enabled = storageGet(STORAGE.enabled) === "1";
    state.voiceKey = storageGet(STORAGE.voiceKey);
    nodes.voiceToggle.checked = state.enabled;
    updatePlaceholder();

    if (!recognitionCtor()) {
      nodes.voiceMicBtn.disabled = true;
      nodes.voiceMicBtn.title = "这个浏览器不支持语音识别，请打字回答";
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.getVoices();
      window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices();
    }

    nodes.voiceToggle.addEventListener("change", () => setEnabled(nodes.voiceToggle.checked));
    if (nodes.voiceSelect) {
      nodes.voiceSelect.addEventListener("change", () => {
        state.voiceKey = nodes.voiceSelect.value || "";
        storageSet(STORAGE.voiceKey, state.voiceKey);
        stopSpeaking();
        setStatus("已切换音色：" + (nodes.voiceSelect.selectedOptions[0]?.textContent || state.voiceKey));
      });
    }
    if (nodes.voiceStopBtn) {
      nodes.voiceStopBtn.addEventListener("click", () => {
        stopSpeaking();
        setStatus("已停止朗读，你可以打字或点麦克风回答。");
      });
    }
    nodes.voiceMicBtn.addEventListener("click", () => {
      if (state.listening) {
        stopListening();
        setStatus("录音已停止。");
        return;
      }
      if (state.speaking) stopSpeaking();
      startListening(false);
    });

    // 手打接管：开始打字就停录音，识别结果不再覆盖正在输入的文字。
    nodes.messageInput.addEventListener("input", () => {
      if (state.fromRecognition) return;
      state.userEditing = true;
      if (state.listening) {
        stopListening();
        setStatus("已切换为打字输入，写好后点发送。");
      }
    });

    // 捕获阶段先于 app.js 的 submit 处理：访谈开启时给手动发送也加上访谈指令。
    document.addEventListener(
      "submit",
      (event) => {
        try {
          if (event.target !== nodes.composer) return;
          stopSpeaking();
          stopListening();
          state.userEditing = false;
          if (!state.enabled || !nodes.messageInput) return;
          const value = nodes.messageInput.value;
          if (value && !value.startsWith("（语音访谈模式")) {
            nodes.messageInput.value = withInterviewPrefix(value);
          }
        } catch (_error) {
          // 语音逻辑出错也不能阻止发送，文字通道保持可用。
        }
      },
      true
    );

    if (nodes.messages) {
      const existing = lastAssistantText();
      if (existing) state.lastSpokenHash = hashText(existing);
      const observer = new MutationObserver(() => scheduleSpeakLatest());
      observer.observe(nodes.messages, { childList: true, subtree: true });
    }

    updateMicButton();
    loadVoiceConfig();
  }

  document.addEventListener("DOMContentLoaded", () => {
    try {
      wireVoice();
    } catch (_error) {
      // 语音初始化失败也不能影响原有文字聊天。
    }
  });
})();
