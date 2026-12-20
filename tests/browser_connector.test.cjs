// Offline contract tests with minimal public DOM fixtures. No profile or network access.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(
  path.join(__dirname, "../browser-connector/worker.js"),
  "utf8",
);
function fixture(url) {
  let time = 0;
  const env = vm.createContext({
    URL,
    location: new URL(url),
    history: { length: 1 },
    document: { body: { innerText: "" } },
    Date: { now: () => time },
    setTimeout(fn, ms) {
      time += ms;
      fn();
    },
    chrome: { runtime: { onConnect: { addListener() {} } } },
  });
  vm.runInContext(source, env);
  return env;
}
test("red note filters author and binds to requested post", async () => {
  const id = "a".repeat(24);
  const e = fixture("https://www.xiaohongshu.com/explore/" + id);
  e.document.querySelector = () => ({ innerText: "title" });
  const row = (author) => ({
    scrollIntoView() {},
    querySelector: (s) =>
      s.startsWith("a.name")
        ? {
            innerText: "nick",
            origin: e.location.origin,
            pathname: "/user/profile/" + id,
          }
        : { innerText: s === ".author" && author ? "作者" : "text" },
  });
  e.document.querySelectorAll = () => [row(true), row(false)];
  const batch = await e.notePage("test", id);
  assert.equal(batch.comments.length, 1);
  assert.equal(batch.seen, 2);
  assert.equal(batch.comments[0].profile, "/user/profile/" + id);
  assert.equal(await e.notePage("test", "wrong"), null);
});
test("verification screen stops capture", async () => {
  const e = fixture("https://www.xiaohongshu.com/search_result?keyword=x");
  e.document.body.innerText = "请完成安全验证";
  const batch = await e.searchPage(true, "x", 4);
  assert.match(batch.note, /验证/);
  assert.equal(batch.posts.length, 0);
});
function douyin(advance) {
  const e = fixture("https://www.douyin.com/search/test");
  const title = "解压键盘体验";
  const target = {
    innerText: title,
    getClientRects: () => [{}],
    scrollIntoView() {},
    click() {
      e.location.search = "?modal_id=1234567890123456789";
    },
  };
  const comment = {
    innerText: "nick\n...\n我定制了三种键盘\n1周前·上海\n回复",
    scrollIntoView() {
      if (advance) e.location.search = "?modal_id=1234567890123456780";
    },
    querySelectorAll: () => [
      {
        innerText: "nick",
        origin: e.location.origin,
        pathname: "/user/testprofile",
      },
    ],
    querySelector: () => null,
  };
  const player = {
    querySelectorAll: () => [comment],
    querySelector: (s) =>
      s === "video" ? { pause() {} } : { innerText: title },
  };
  e.document.querySelectorAll = () => [target];
  e.document.querySelector = () => player;
  return e.searchPage(false, "test", 4);
}
test("douyin binds public profile and strips location", async () => {
  const p = (await douyin(false)).posts[0];
  assert.equal(p.url, "https://www.douyin.com/video/1234567890123456789");
  assert.equal(p.comments[0].text, "我定制了三种键盘");
  assert.equal(p.comments[0].date, "1周前");
});
test("auto-advance never attributes comments to another video", async () => {
  assert.equal((await douyin(true)).posts.length, 0);
});

test("a single-use relay claim starts a run and only the server can continue it", async () => {
  const uid = "a".repeat(24),
    id = "d".repeat(36);
  const location = new URL(
    "http://127.0.0.1:8788/relay.html#" + "x".repeat(43),
  );
  const handlers = {},
    calls = [],
    sent = [];
  const port = {
    onMessage: {
      addListener(f) {
        handlers.reply = f;
      },
    },
    onDisconnect: {
      addListener(f) {
        handlers.disconnect = f;
      },
    },
    postMessage(payload) {
      sent.push(payload);
    },
    disconnect() {
      handlers.disconnect();
    },
  };
  const document = { querySelector: () => ({}) };
  const window = {};
  let claimed = false;
  const env = vm.createContext({
    location,
    top: window,
    history: { replaceState() {} },
    window,
    document,
    chrome: { runtime: { connect: () => port } },
    setInterval() {
      return 1;
    },
    clearInterval() {},
    fetch: async (url, opt) => {
      if (url === "/api/relay") {
        assert.equal(JSON.parse(opt.body).action, "claim");
        assert.equal(JSON.parse(opt.body).ticket, "x".repeat(43));
        claimed = true;
        return {
          ok: true,
          json: async () => ({
            kind: "browser",
            uid,
            id,
            words: ["解压键盘", "键帽DIY"],
          }),
        };
      }
      calls.push([url, JSON.parse(opt.body)]);
      return {
        ok: true,
        json: async () =>
          calls.length === 2
            ? { next: { word: "键帽手感", round: 2, limit: 3 } }
            : {},
      };
    },
  });
  vm.runInContext(
    fs.readFileSync(
      path.join(__dirname, "../browser-connector/bridge.js"),
      "utf8",
    ),
    env,
  );
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(claimed, true);
  assert.equal(sent.length, 1);
  handlers.reply({ note: "正在检索" });
  handlers.reply({ done: true, posts: [] });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls.length, 2);
  assert.equal(calls[1][0], "/api/tasks/" + uid + "/browser");
  assert.equal(calls[1][1].id, id);
  assert.equal(calls[1][1].done, true);
  assert.equal(sent[0].words[0], "解压键盘");
  assert.equal(sent[0].words.length, 1);
  assert.equal(sent[1].words[0], "键帽手感");
  assert.equal(sent[1].limit, 3);
  handlers.reply({ done: true, posts: [] });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls[2][1].round, 2);
  assert.deepEqual(
    sent.map((x) => x.finish || x.round),
    [1, 2, true],
  );
});

test("search prioritizes recent user reviews before sales posts", async () => {
  const e = fixture("https://www.xiaohongshu.com/search_result?keyword=test");
  const links = [
    "批发货源\n商家\n昨天\n1000",
    "买了几个手感不同\n昵称\n2天前\n81",
  ].map((text, i) => {
    const origin = e.location.origin,
      pathname = "/search_result/" + String(i).repeat(24);
    return {
      origin,
      pathname,
      href: origin + pathname,
      parentElement: { innerText: text },
    };
  });
  e.document.querySelector = () => links[0];
  e.document.querySelectorAll = () => links;
  const result = await e.searchPage(true, "test", 1);
  assert.equal(result.links.length, 1);
  assert.equal(result.links[0], links[1].href);
});

test("two consecutive Douyin videos retain distinct comments and sources", async () => {
  const e = fixture("https://www.douyin.com/search/test");
  let current = null;
  const targets = ["键帽测评一", "键帽测评二"].map((title, i) => ({
    innerText: title,
    getClientRects: () => [{}],
    scrollIntoView() {},
    click() {
      e.location.search = "?modal_id=12345678912345678" + i;
      const c = {
        innerText: "nick\n...\n我的体验" + i + "\n1周前·上海\n回复",
        scrollIntoView() {},
        querySelectorAll: () => [
          {
            innerText: "nick",
            origin: e.location.origin,
            pathname: "/user/testprofile" + i,
          },
        ],
        querySelector: () => null,
      };
      current = {
        querySelectorAll: () => [c],
        querySelector: (s) =>
          s === "video" ? { pause() {} } : { innerText: title },
      };
    },
  }));
  e.document.querySelectorAll = () => targets;
  e.document.querySelector = (s) =>
    s.includes("feed-close")
      ? {
          click() {
            current = null;
            e.location.search = "";
          },
        }
      : current;
  const result = await e.searchPage(false, "test", 2);
  assert.equal(result.posts.length, 2);
  result.posts.forEach((p, i) => {
    assert.ok(p.url.endsWith("12345678912345678" + i));
    assert.equal(p.comments[0].text, "我的体验" + i);
  });
});

test("study navigation keeps the eight stages in order and resolves old links", () => {
  const app = fs.readFileSync(
    path.join(__dirname, "../validation/app.js"),
    "utf8",
  );
  const env = vm.createContext({});
  vm.runInContext(
    app.slice(app.indexOf("const workflow ="), app.indexOf("const wave =")),
    env,
  );
  const active = { status: "active" };
  [
    "input",
    "product",
    "personas",
    "promos",
    "recruit",
    "experience",
    "report",
    "memory",
  ].forEach((panel, i) => assert.equal(env.taskStep(active, panel), i + 1));
  assert.equal(env.taskStep(active, "plan"), 4);
  assert.equal(env.taskStep(active, "heatmap"), 7);
  const draft = { status: "draft", plan: {} };
  assert.equal(env.taskStep(draft, "plan"), 2);
  assert.equal(env.taskStep(draft, "promos"), 2);
  assert.equal(env.taskStep(draft, "personas"), 3);
});

test("persona confirmation opens materials without dispatching search, invitation waits for quota", async () => {
  const actions = [],
    routes = [];
  const env = vm.createContext({
    task: { id: "study", plan: {} },
    state: { done: false },
    dirty: true,
    payload: () => ({ keywords: "头像", count: 1, reward: 0, budget: 0 }),
    api: async (path, body) => {
      actions.push([path, body]);
      return { id: "study", status: "active" };
    },
    loadPlan: () => {},
    history: { replaceState: (_, __, dest) => routes.push(dest) },
    recruitment: { selectStage: (step) => assert.equal(step, 4) },
    refresh: (reset) => assert.equal(reset, true),
    tab: 0,
    active: () => true,
    btn: (action, title, cls, extra) => action + extra,
  });
  const src = (file) =>
    fs.readFileSync(path.join(__dirname, "../validation/", file), "utf8");
  const app = src("app.js");
  vm.runInContext(
    app.slice(app.indexOf("const workflow ="), app.indexOf("const wave =")),
    env,
  );
  vm.runInContext(
    app.slice(
      app.indexOf("function setStage("),
      app.indexOf("async function clicks("),
    ),
    env,
  );
  const recruit = src("recruit.js");
  vm.runInContext(src("capture.js"), env);
  vm.runInContext(
    recruit.slice(
      recruit.indexOf("async function save("),
      recruit.indexOf("async function next()"),
    ),
    env,
  );
  await env.save(true);
  assert.equal(actions.length, 1);
  assert.equal(actions[0][0], "/api/tasks/study/confirm");
  assert.equal(actions[0][1].browser, undefined);
  assert.deepEqual(routes, ["#task/study/promos"]);
  assert.equal(env.tab, 1);
  const d = {
    leads: [],
    plan: { count: 1 },
    jobs: [],
    kit: { dm: "hello" },
    recruit_started: false,
  };
  assert.equal(env.stageAction(d, 1), "start-recruitdisabled");
  d.promos = {};
  assert.equal(env.stageAction(d, 1), "start-recruit");
  assert.equal(env.stageAction(d, 2), "");
  d.recruit_started = true;
  d.browser = { state: "running" };
  d.leads.push({ captured: true, platform: "抖音", status: "待复核" });
  assert.equal(env.stageAction(d, 2), "");
  d.browser.state = "done";
  assert.equal(env.stageAction(d, 2), "start-outreach");
  d.leads[0].status = "拒绝联系";
  assert.equal(env.stageAction(d, 2), "");
  assert.equal(env.invitation(d), "hello");
});

test("private message stays unsent without a separate send instruction, matched profile and visible echo", async () => {
  const profile = "https://www.douyin.com/user/testprofile";
  const e = fixture(profile),
    item = { profile, name: "示例收件人", message: "测试邀请" };
  let sent = 0,
    echo = false;
  const element = (innerText = "") => ({
    innerText,
    childElementCount: 0,
    getClientRects: () => [{}],
    contains: () => false,
  });
  const heading = element(item.name),
    msg = element(item.message);
  const open = Object.assign(element("私信"), { click() {} });
  const send = Object.assign(element("发送"), {
    click() {
      sent++;
      editor.innerText = "";
      echo = true;
    },
  });
  const root = Object.assign(element(), {
    isConnected: true,
    querySelector: () => null,
    querySelectorAll(sel) {
      if (sel.startsWith("textarea")) return [editor];
      if (sel.startsWith("a["))
        return [
          Object.assign(element(), {
            origin: e.location.origin,
            pathname: e.location.pathname,
          }),
        ];
      if (sel.startsWith("header")) return [heading];
      if (sel.startsWith("button")) return [send];
      if (sel.includes("bubble")) return echo ? [msg] : [];
      return [];
    },
  });
  const editor = Object.assign(element(), {
    tagName: "DIV",
    focus() {},
    parentElement: root,
  });
  e.document.querySelectorAll = (sel) =>
    sel.startsWith("textarea") ? [editor] : [open, heading];
  e.document.execCommand = (_cmd, _flag, text) => {
    editor.innerText = text;
  };
  e.getComputedStyle = () => ({ visibility: "visible" });
  assert.equal((await e.invitationPage(item, false)).ready, true);
  assert.equal(sent, 0);
  assert.equal(
    (await e.invitationPage({ ...item, profile: profile + "wrong" }, true))
      .sent,
    undefined,
  );
  e.document.body.innerText = "请完成安全验证";
  assert.equal((await e.invitationPage(item, true)).blocked, true);
  assert.equal(sent, 0);
  e.document.body.innerText = "";
  assert.equal((await e.invitationPage(item, true)).sent, true);
  assert.equal(sent, 1);
});

test("an unclaimed or stale relay cannot open a worker port", async () => {
  let connected = false;
  const window = {};
  const env = vm.createContext({
    window,
    top: window,
    location: new URL("http://127.0.0.1:8788/relay.html#" + "t".repeat(43)),
    document: { querySelector: () => ({}) },
    clearInterval() {},
    chrome: {
      runtime: {
        connect() {
          connected = true;
        },
      },
    },
    fetch: async () => ({ ok: false }),
  });
  vm.runInContext(
    fs.readFileSync(
      path.join(__dirname, "../browser-connector/bridge.js"),
      "utf8",
    ),
    env,
  );
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(connected, false);
});
