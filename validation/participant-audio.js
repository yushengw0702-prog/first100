// One channel, 16 kHz PCM. A short rolling buffer preserves initial consonants.
function pcm(frames, rate) {
  const ratio = rate / 16000;
  const samples = new Int16Array(Math.floor((frames.length * 1024) / ratio));
  for (let i = 0; i < samples.length; i++) {
    const index = Math.floor(i * ratio);
    samples[i] = Math.max(
      -32768,
      Math.min(32767, Math.round(32767 * frames[index >> 10][index % 1024])),
    );
  }
  return samples;
}
const stop = (stream) => stream?.getTracks().forEach((t) => t.stop());

export class Voice {
  constructor(callbacks) {
    Object.assign(this, callbacks);
    this.micId = this.speechId = this.turnId = 0;
    this.reset();
  }
  unlock() {
    if (!window.AudioContext) return;
    this.ctx ??= new AudioContext();
    this.ctx.resume().catch(() => {});
  }
  reset() {
    this.turnId++;
    this.frames = [];
    this.talking = false;
    this.voiced = this.silent = this.partialAt = 0;
    this.partial = false;
  }
  mute() {
    this.micId++;
    this.reset();
    stop(this.stream);
    this.stream = null;
    this.source?.disconnect();
    this.input?.disconnect();
    if (this.input) this.input.port.onmessage = null;
    this.input = null;
    this.opening = false;
    this.decoding = false;
    this.change();
  }
  async listen() {
    this.unlock();
    const id = ++this.micId;
    this.opening = true;
    this.error = "";
    this.change();
    try {
      if (!this.ctx?.audioWorklet || !navigator.mediaDevices?.getUserMedia)
        throw Error();
      this.module ??= this.ctx.audioWorklet.addModule("participant-input.js");
      await this.module;
      if (id !== this.micId) return;
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
      if (id !== this.micId) {
        stop(stream);
        return;
      }
      this.stream = stream;
      this.source = this.ctx.createMediaStreamSource(stream);
      this.input = new AudioWorkletNode(this.ctx, "microphone-input");
      this.source.connect(this.input).connect(this.ctx.destination);
      this.input.port.onmessage = (e) => this.process(e.data);
      stream.getAudioTracks()[0].onended = () => {
        if (id === this.micId) {
          this.error = "麦克风已断开，可重新开启或打字回答。";
          this.mute();
        }
      };
      this.opening = false;
      this.change();
    } catch {
      if (id !== this.micId) return;
      this.error = "麦克风不可用，请检查权限或直接打字回答。";
      this.mute();
    }
  }
  silence() {
    this.speechId++;
    this.streamAbort?.abort();
    this.streamAbort = null;
    if (this.mediaAudio) {
      this.mediaAudio.onended = null;
      this.mediaAudio.pause();
      this.mediaAudio.removeAttribute("src");
      this.mediaAudio.load();
      this.mediaAudio = null;
    }
    if (this.mediaUrl) URL.revokeObjectURL(this.mediaUrl);
    this.mediaUrl = null;
    if (this.player) {
      this.player.onended = null;
      this.player.stop();
      this.player = null;
    }
    if (this.utterance) {
      speechSynthesis.cancel();
      this.utterance = null;
    }
    this.speaking = false;
    this.level(0);
    this.change();
  }
  close() {
    this.mute();
    this.silence();
    this.ctx?.close().catch(() => {});
    this.ctx = null;
    this.module = null;
  }
  async read(text) {
    this.silence();
    this.reset();
    this.unlock();
    const id = this.speechId;
    this.speaking = true;
    this.change();
    const end = () => {
      if (id === this.speechId) {
        this.player = null;
        this.utterance = null;
        this.speaking = false;
        this.level(0);
        this.change();
      }
    };
    try {
      if (this.tts === "qwen") {
        await this.streamSpeech(text, id, end);
        return;
      }
      const buf = await this.request("speech", { text });
      if (id !== this.speechId) return;
      const audio = await this.ctx.decodeAudioData(buf);
      if (id !== this.speechId) return;
      if (this.ctx.state !== "running") throw Error();
      const player = this.ctx.createBufferSource();
      const analyser = this.ctx.createAnalyser();
      analyser.fftSize = 512;
      const wave = new Float32Array(512);
      player.buffer = audio;
      player.connect(analyser).connect(this.ctx.destination);
      player.onended = end;
      player.start();
      this.player = player;
      const meter = () => {
        if (this.player !== player) return;
        analyser.getFloatTimeDomainData(wave);
        this.level(Math.max(...wave) * 3);
        requestAnimationFrame(meter);
      };
      meter();
    } catch {
      if (id !== this.speechId) return;
      if (!window.speechSynthesis) {
        end();
        return;
      }
      const u = (this.utterance = new SpeechSynthesisUtterance(text));
      u.lang = "zh-CN";
      u.onend = u.onerror = end;
      speechSynthesis.speak(u);
    }
  }
  async streamSpeech(text, id, end) {
    if (!window.MediaSource?.isTypeSupported("audio/mpeg"))
      throw Error("浏览器不支持流式语音");
    const controller = (this.streamAbort = new AbortController());
    const response = await fetch(this.base + "/speech-stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      signal: controller.signal,
    });
    if (!response.ok || !response.body) throw Error("语音服务暂不可用");
    if (id !== this.speechId) return;
    const media = new MediaSource();
    const audio = (this.mediaAudio = new Audio());
    audio.preload = "auto";
    audio.onended = end;
    audio.src = this.mediaUrl = URL.createObjectURL(media);
    const ready = new Promise((resolve, reject) => {
      media.addEventListener("sourceopen", resolve, { once: true });
      media.addEventListener("sourceclose", () => reject(Error("播放中断")), {
        once: true,
      });
    });
    const analyser = this.ctx.createAnalyser();
    const source = this.ctx.createMediaElementSource(audio);
    source.connect(analyser).connect(this.ctx.destination);
    analyser.fftSize = 256;
    const levels = new Float32Array(256);
    const meter = () => {
      if (this.mediaAudio !== audio) return;
      analyser.getFloatTimeDomainData(levels);
      let peak = 0;
      for (const value of levels) peak = Math.max(peak, Math.abs(value));
      this.level(peak * 3);
      requestAnimationFrame(meter);
    };
    meter();
    await ready;
    if (id !== this.speechId) return;
    const buffer = media.addSourceBuffer("audio/mpeg");
    const reader = response.body.getReader();
    let started = false;
    while (true) {
      const { value, done } = await reader.read();
      if (done || id !== this.speechId) break;
      if (!value?.length) continue;
      buffer.appendBuffer(value);
      await new Promise((resolve) =>
        buffer.addEventListener("updateend", resolve, { once: true }),
      );
      if (!started) {
        started = true;
        await audio.play();
      }
    }
    if (!started) throw Error("没有收到语音");
    if (id === this.speechId && media.readyState === "open")
      media.endOfStream();
  }
  process(frame) {
    if (!this.stream || !this.ready() || this.decoding) return;
    const ms = 1024000 / this.ctx.sampleRate;
    let energy = 0;
    for (const v of frame) energy += v * v;
    const volume = Math.sqrt(energy / frame.length);
    if (!this.speaking) this.level(volume * 8);
    const loud = volume > (this.speaking ? 0.043 : 0.014);
    this.frames.push(frame);
    if (!this.talking) {
      if (this.frames.length * ms > 370) this.frames.shift();
      this.voiced = loud ? this.voiced + ms : Math.max(0, this.voiced - ms);
      if (this.voiced < (this.speaking ? 180 : 95)) return;
      this.talking = true;
      this.error = "";
      if (this.speaking) this.silence();
      this.caption("正在听…");
      this.change();
    }
    this.silent = loud ? 0 : this.silent + ms;
    const elapsed = this.frames.length * ms;
    if (this.silent > 1150 || elapsed >= 30000) {
      this.decode(true);
    } else if (
      !this.partial &&
      elapsed - this.partialAt > 2400 &&
      this.silent < 300
    ) {
      this.partialAt = elapsed;
      this.decode(false);
    }
  }
  async decode(final) {
    const id = this.turnId;
    if (final) {
      this.decoding = true;
      this.change();
    } else this.partial = true;
    try {
      const { text } = await this.request(
        "recognize",
        pcm(this.frames, this.ctx.sampleRate),
      );
      if (id !== this.turnId) return;
      if (!final) {
        if (!this.decoding && text) this.caption(text + "…");
        return;
      }
      this.reset();
      this.decoding = false;
      if (text) {
        this.caption(text);
        this.onAnswer(text, "语音");
      } else {
        this.caption("没有听清，请重新说一遍。");
        this.change();
      }
    } catch (err) {
      if (id !== this.turnId || !final) return;
      this.error = err.message;
      this.mute();
    } finally {
      if (id === this.turnId) this.partial = false;
    }
  }
}

export class ScreenCapture {
  constructor(change) {
    this.change = change;
  }
  async start() {
    try {
      this.stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 10, width: { ideal: 1280 } },
        audio: false,
        preferCurrentTab: true,
      });
      const track = this.stream.getVideoTracks()[0];
      const surface = track.getSettings().displaySurface;
      if (surface && surface !== "browser") throw Error("请选择浏览器标签页");
      const mimeType = [
        "video/webm;codecs=vp8",
        "video/webm",
        "video/mp4",
      ].find((t) => MediaRecorder.isTypeSupported(t));
      const recorder = (this.recorder = new MediaRecorder(this.stream, {
        mimeType,
        videoBitsPerSecond: 500000,
      }));
      const parts = [];
      let size = 0;
      recorder.ondataavailable = (e) => {
        size += e.data.size;
        if (size < 48 * 1024 ** 2) parts.push(e.data);
        if (size > 46 * 1024 ** 2) this.stop();
      };
      recorder.onerror = () => this.stop();
      track.onended = () => this.stop();
      this.startedAt = performance.now();
      this.windows = [];
      this.buttons = [];
      recorder.start(1000);
      this.done = new Promise((resolve) => {
        recorder.onstop = () => {
          stop(this.stream);
          this.change(false);
          resolve(new Blob(parts, { type: mimeType }));
        };
      });
      this.limit = setTimeout(() => this.stop(), 600000);
      this.change(true);
    } catch {
      stop(this.stream);
      throw Error("未开始录屏。请共享本标签页，或取消勾选后继续。");
    }
  }
  seconds() {
    return Math.min(600, Math.max(0, Math.round(performance.now() - this.startedAt)/1000));
  }
  viewport(frame, visible) {
    if (this.recorder?.state !== "recording" || this.windows.length >= 200) return;
    const b = frame.getBoundingClientRect();
    const bounds = [b.left/innerWidth,b.top/innerHeight,b.right/innerWidth,b.bottom/innerHeight]
      .map(x => Math.min(1,Math.max(0,x)));
    const last = this.windows.at(-1);
    if (last && visible === last.visible && last.bounds.every((v,i)=>v===bounds[i])) return;
    this.windows.push({t:this.seconds(),bounds,visible});
  }
  button(step,x,y) {
    const win = this.windows?.at(-1);
    if (this.recorder?.state !== "recording" || !win?.visible || this.buttons.length >= 200 ||
        ![x,y].every(n => Number.isFinite(n) && n>=0 && n<=1)) return;
    const [l,t,r,b] = win.bounds;
    this.buttons.push({step,t:this.seconds(),x:l+x*(r-l),y:t+y*(b-t)});
  }
  stop() {
    clearTimeout(this.limit);
    if (this.recorder?.state === "recording") this.recorder.stop();
    stop(this.stream);
    return this.done;
  }
}
