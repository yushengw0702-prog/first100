// Only the single-use URL opened by the local server can start a job.
if (
  ["http://127.0.0.1:8788", "https://first100-agent-yushengw0702.onrender.com"].includes(location.origin) &&
  top === window &&
  location.pathname === "/relay.html" &&
  /^#[\w-]{43}$/.test(location.hash)
) {
  runRelay(location.hash.slice(1));
}

async function runRelay(ticket) {
  const say = (text) => {
    document.querySelector("#state").textContent = text;
  };
  const post = async (url, body) => {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-First100-Action": "1",
      },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw Error("expired");
    return res.json();
  };
  const relay = (action, fields = {}) =>
    post("/api/relay", { action, ticket, ...fields });
  let port,
    ping,
    closed = false;
  function close(text) {
    if (closed) return;
    closed = true;
    say(text);
    clearInterval(ping);
    if (port) {
      try {
        port.postMessage({ finish: true });
      } catch {}
    }
  }
  const fail = () => close("任务已中止或连接超时。请在原工作台查看进度。");
  try {
    const job = await relay("claim");
    history.replaceState(null, "", "/relay.html");
    port = chrome.runtime.connect({ name: "first100" });
    port.onDisconnect.addListener(fail);
    ping = setInterval(() => port.postMessage({ ping: true }), 15000);
    const finish = () => close("本次任务已结束，请回原工作台查看结果。");
    let chain = Promise.resolve(),
      round = 1;
    const listen = (fn) =>
      port.onMessage.addListener((payload) => {
        chain = chain.then(() => !closed && fn(payload)).catch(fail);
      });
    if (job.kind === "browser") {
      say("页问正在后台检索抖音和小红书。可回原工作台查看进度。");
      listen(async (payload) => {
        if (payload.contact) return fail();
        const res = await post("/api/tasks/" + job.uid + "/browser", {
          ...payload,
          id: job.id,
          round,
        });
        if (!payload.done) return;
        const next = res.next;
        if (
          !next ||
          round >= 6 ||
          next.round !== round + 1 ||
          !/^[a-zA-Z0-9一-鿿 ]{2,32}$/.test(next.word)
        )
          return finish();
        round++;
        port.postMessage({ words: [next.word], round, limit: next.limit });
      });
      port.postMessage({ words: job.words.slice(0, 1), round, limit: 2 });
    } else if (job.kind === "outreach") {
      say("正在处理已确认的建联名单。可回原工作台查看逐人回执。");
      ticket = job.ticket;
      let item;
      const next = async () => {
        item = await relay("next");
        port.postMessage({ contact: "prepare", item });
      };
      listen(async (payload) => {
        if (payload.key !== item.key) return fail();
        if (payload.contact === "ready") {
          await relay("permit", { key: item.key });
          port.postMessage({ contact: "send", key: item.key });
        } else if (payload.contact === "receipt") {
          const res = await relay("receipt", {
            key: item.key,
            sent: payload.sent === true,
            note: payload.note,
            blocked: payload.blocked === true,
          });
          if (res.done) return finish();
          await next();
        }
      });
      await next();
    } else fail();
  } catch {
    fail();
  }
}
