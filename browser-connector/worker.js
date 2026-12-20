// Run in the extension's isolated world, in tabs created exclusively for this request.
async function searchPage(red, keyword, limit) {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const all = (root, selector) => Array.from(root.querySelectorAll(selector));
  const root = red ? "https://www.xiaohongshu.com" : "https://www.douyin.com";
  const result = { posts: [], note: "" };
  if (location.origin !== root || !location.pathname.startsWith("/search"))
    return result;
  const blocked = () =>
    /请完成安全验证|访问频次过高|请完成下列验证|登录后查看|登录后可查看|请先登录|拖动滑块/.test(
      document.body?.innerText || "",
    );
  async function until(test, ms = 6000) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (blocked()) throw Error("需要登录或验证，已停止");
      const v = test();
      if (v) return v;
      await wait(300);
    }
    return null;
  }
  try {
    if (red) {
      const selector =
        'a.cover[href*="/search_result/"],a.cover[href*="/explore/"]';
      await until(() => document.querySelector(selector));
      // Use only links present in this result page. Navigation stays in the browser.
      const noteRank = (a) => {
        const lines = (a.parentElement?.innerText || "").trim().split("\n");
        const day = lines.at(-2)?.trim() || "";
        const first = lines[0] || "";
        const likes = lines.at(-1) || "";
        let score = Math.min(
          3,
          Math.log10(
            1 + (parseFloat(likes) || 0) * (likes.includes("万") ? 10000 : 1),
          ),
        );
        if (
          /测评|手感|开箱|对比|避雷|避坑|品控|买的|买了|分享|正版|玩了|推荐|入坑|定制/.test(
            first,
          )
        )
          score += 3;
        if (/工厂|选品|货源|批发|电商|代理|拿货|跨境/.test(first)) score -= 6;
        if (/天前|小时|昨天|今天|分钟/.test(day)) score += 5;
        const m = day.match(/^(?:(\d{4})-)?(\d{2})-(\d{2})$/);
        if (m) {
          const now = new Date();
          const date = new Date(
            Number(m[1] || now.getFullYear()),
            +m[2] - 1,
            +m[3],
          );
          if (!m[1] && date > now) date.setFullYear(date.getFullYear() - 1);
          if ((now - date) / 86400000 <= 90) score += 5;
        }
        return score;
      };
      result.links = [
        ...new Set(
          all(document, selector)
            .filter(
              (a) =>
                a.origin === root &&
                /^\/(?:search_result|explore)\/[a-f0-9]{24}$/.test(a.pathname),
            )
            .sort((a, b) => noteRank(b) - noteRank(a))
            .map((a) => a.href),
        ),
      ].slice(0, limit);
      return result;
    }
    const cards = () =>
      all(
        document,
        '.BjLsdJMi,[data-e2e="search-result-video-item"] [data-e2e="video-desc"]',
      ).filter((el) => el.innerText.trim() && el.getClientRects().length);
    await until(() => cards().length);
    // Prioritize recent review or experience posts within the visible results.
    const rank = (el) => {
      const label =
        el.parentElement?.innerText?.split("·").at(-1)?.trim() || "";
      let score =
        /测评|实测|对比|手感|避坑|开箱|体验|玩了|定制|推荐|分享|评测/.test(
          el.innerText,
        )
          ? 1
          : 0;
      const m = label.match(/^(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日/);
      if (m) {
        const now = new Date();
        const date = new Date(
          Number(m[1] || now.getFullYear()),
          +m[2] - 1,
          +m[3],
        );
        if (!m[1] && date > now) date.setFullYear(date.getFullYear() - 1);
        if ((now - date) / 86400000 <= 90) score += 3;
      } else if (/昨天|今天|小时前|天前|周前/.test(label)) score += 3;
      return score;
    };
    const titles = [
      ...new Set(
        cards()
          .sort((a, b) => rank(b) - rank(a))
          .map((e) => e.innerText.trim()),
      ),
    ].slice(0, limit);
    const active = () =>
      document.querySelector('[data-e2e="feed-active-video"]');
    const modal = () => new URL(location.href).searchParams.get("modal_id");
    for (const title of titles) {
      const target = cards().find((t) => t.innerText.trim() === title);
      if (!target || modal()) break;
      target.scrollIntoView({ block: "center" });
      target.click();
      const player = await until(
        () => modal() && active()?.querySelector("video") && active(),
      );
      if (!player) break;
      await until(
        () => player.querySelector('[data-e2e="video-desc"]')?.innerText,
        2500,
      );
      const id = modal();
      player.querySelector("video").pause();
      const desc =
        player.querySelector('[data-e2e="video-desc"]')?.innerText || "";
      if (/^\d{12,24}$/.test(id) && desc.includes(title.slice(0, 8))) {
        const selector = '[data-e2e="comment-item"]';
        if (!player.querySelector('[data-e2e="comment-list"]'))
          player.querySelector('[data-e2e="feed-comment-icon"]')?.click();
        if (await until(() => player.querySelector(selector))) {
          for (let i = 0; i < 3; i++) {
            const items = all(player, selector);
            const last = items.at(-1);
            if (!last || items.length >= 50) break;
            last.scrollIntoView({ block: "end" });
            for (
              let node = last.parentElement;
              node && node !== player;
              node = node.parentElement
            ) {
              if (
                node.scrollHeight > node.clientHeight &&
                /auto|scroll/.test(getComputedStyle(node).overflowY)
              ) {
                node.scrollTop = node.scrollHeight;
                break;
              }
            }
            if (
              !(await until(
                () => all(player, selector).length > items.length,
                1700,
              ))
            )
              break;
          }
          // Auto-play may advance even when a site ignores pause. Never misattribute comments.
          if (active() !== player || id !== modal()) break;
          const items = all(player, selector).slice(0, 50);
          const comments = items
            .map((p) => {
              const a = all(p, 'a[href*="/user/"]').find(
                (a) => a.innerText.trim() && a.origin === root,
              );
              const lines = p.innerText
                .split("\n")
                .map((t) => t.trim())
                .filter(Boolean);
              const stamp = lines.findIndex((t) =>
                /^(?:刚刚|昨天|今天|前天|\d+个?(?:年|月|周|天|小时|分钟|秒)前|\d{1,4}[-年]\d+)/.test(
                  t,
                ),
              );
              const start = lines.indexOf("...");
              const body =
                p.querySelector(".LvAtyU_f")?.innerText ||
                (start >= 0 && stamp > start
                  ? lines.slice(start + 1, stamp).join("\n")
                  : "");
              return {
                name: a?.innerText,
                profile: a?.pathname,
                text: body.replace(/\n作者赞过$/, "").slice(0, 300),
                date: (
                  p.querySelector(".GOkWHE6S")?.innerText ||
                  lines[stamp] ||
                  ""
                ).split("·")[0],
                author: lines.slice(0, Math.max(start, 2)).includes("作者"),
              };
            })
            .filter((c) => !c.author && c.profile && c.text && c.date);
          result.posts.push({
            platform: "抖音",
            keyword,
            title: desc,
            url: root + "/video/" + id,
            seen: items.length,
            comments,
          });
        }
      }
      if (id !== modal() || title === titles.at(-1)) break;
      // Prefer the viewer's own dismiss action. Background tabs may lack a prior history entry.
      const close =
        player
          .closest?.("[role=dialog]")
          ?.querySelector('[aria-label="关闭"]') ||
        document.querySelector('[data-e2e="feed-close"]');
      if (close) close.click();
      else
        document.dispatchEvent(
          new KeyboardEvent("keydown", {
            key: "Escape",
            code: "Escape",
            keyCode: 27,
            bubbles: true,
          }),
        );
      if (await until(() => !modal() && cards().length, 1800)) continue;
      if (history.length < 2 || id !== modal()) break;
      history.back();
      if (!(await until(() => !modal() && !active() && cards().length, 3500)))
        break;
    }
  } catch (e) {
    result.note = blocked() ? "需要登录或验证，已停止" : "页面结构变化，已停止";
  }
  return result;
}

async function notePage(keyword, expected) {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const items = () => Array.from(document.querySelectorAll(".comment-item"));
  const blocked = () =>
    /请完成安全验证|访问频次过高|请完成下列验证|登录后查看|登录后可查看|请先登录|拖动滑块/.test(
      document.body?.innerText || "",
    );
  for (let i = 0; i < 8 && !items().length && !blocked(); i++) await wait(500);
  if (blocked()) return { blocked: true };
  const valid = () =>
    location.origin === "https://www.xiaohongshu.com" &&
    location.pathname.split("/").at(-1) === expected;
  if (!valid() || !items().length) return null;
  for (let i = 0; i < 3; i++) {
    const before = items();
    if (before.length >= 50) break;
    before.at(-1)?.scrollIntoView({ block: "end" });
    for (let j = 0; j < 3 && items().length === before.length; j++)
      await wait(300);
    if (items().length === before.length) break;
  }
  if (!valid()) return null;
  const rows = items().slice(0, 50);
  const comments = rows
    .map((p) => {
      const a = p.querySelector('a.name[href*="/user/profile/"]');
      return {
        name: a?.innerText,
        profile: a?.origin === location.origin ? a.pathname : null,
        text: p.querySelector(".content .note-text")?.innerText.slice(0, 300),
        date: p.querySelector(".date span")?.innerText,
        author: p.querySelector(".author")?.innerText.includes("作者"),
      };
    })
    .filter((c) => !c.author && c.profile && c.text && c.date);
  return {
    platform: "小红书",
    title: document.querySelector("#detail-title")?.innerText || document.title,
    keyword,
    url: location.origin + "/explore/" + expected,
    seen: rows.length,
    comments,
  };
}

// Runs in the isolated world of a fresh profile tab. Refuse ambiguous recipients,
// prefilled editors, unavailable DMs and challenges. Never retry a click.
async function invitationPage(item, send) {
  const clean = (t) => (t || "").replace(/[\s\u200b\ufeff]+/g, "").trim();
  const visible = (e) =>
    e &&
    e.getClientRects().length &&
    getComputedStyle(e).visibility !== "hidden";
  const all = (root, selector) =>
    Array.from(root.querySelectorAll(selector)).filter(visible);
  const blocked = () =>
    /请完成安全验证|访问频次过高|请完成下列验证|请先登录|拖动滑块|发送过于频繁|私信功能受限/.test(
      document.body.innerText,
    );
  const red = item.profile.startsWith(
    "https://www.xiaohongshu.com/user/profile/",
  );
  const profile = () =>
    red
      ? location.origin === "https://www.xiaohongshu.com" &&
        location.pathname === "/chat" &&
        new URL(location.href).searchParams.get("openUid") ===
          item.profile.split("/").pop()
      : location.origin + location.pathname.replace(/\/$/, "") === item.profile;
  const wait = async (test, ms = 7500) => {
    const until = Date.now() + ms;
    do {
      if (blocked() || !profile()) break;
      const result = test();
      if (result) return result;
      await new Promise((r) => setTimeout(r, 250));
    } while (Date.now() < until);
  };
  const failed = (note) =>
    blocked()
      ? { blocked: true, note: "平台要求登录、验证或限制发送，已停止" }
      : { note: profile() ? note : "会话页面已跳转，需核对平台记录" };
  const exact = (node, name) =>
    !!clean(name) && clean(node.innerText) === clean(name);
  if (!profile()) return failed("主页发生跳转，未发送");
  // Douyin renders some nickname emoji as <img alt="…"> on profiles
  // and as Unicode in chat. Reconstruct only the observed complete name.
  const fullName = (node) => {
    const copy = node.cloneNode(true);
    for (const img of copy.querySelectorAll("img[alt]")) {
      if (/\p{Extended_Pictographic}/u.test(img.alt)) img.replaceWith(img.alt);
    }
    return clean(copy.textContent);
  };
  const matchesName = (node) => {
    if (exact(node, item.name)) return true;
    const title = document.querySelector?.('[data-e2e="user-info"] h1');
    if (!title || !exact(title, item.name)) return false;
    return fullName(title) === clean(node.innerText);
  };
  const enabled = (e) =>
    !e.disabled &&
    !e.readOnly &&
    !e.closest?.("[aria-disabled=true],[inert],[aria-hidden=true]");
  const editorSelector =
    'textarea:not([disabled]),[contenteditable="true"],[contenteditable="plaintext-only"]';
  const dialogSelector = '[data-e2e="im-dialog"]';
  const listSelector = '[data-e2e="conversation-item"]';
  const inputSelector = '[data-e2e="msg-input"]';
  const dialogBoxes = () =>
    red
      ? []
      : all(document, dialogSelector).filter((e) =>
          e.matches?.(dialogSelector),
        );
  const titleSelector =
    '[class$="ChatHeadertitle"],[data-e2e="chat-title"],[class*="ChatHeader"] [class*="nickname"]';
  const profilePic = '[data-e2e="user-detail"] [data-e2e="live-avatar"] img';
  const rowTitle =
    '[class$="ConversationItemtitle"],[data-e2e="conversation-title"]';
  // CDN thumbnails can vary by size and signature. Compare the opaque image
  // identifier only within the current page. Never export avatars or chat text.
  const avatarKey = (img) => {
    if (!img || !/^https:\/\//i.test(img.src)) return "";
    const id = new URL(img.src).pathname.split("/").pop().split("~")[0];
    return id.length >= 12 && !/default|placeholder/i.test(id) ? id : "";
  };
  const matchesIdentity = (scope, requireProof) => {
    const links = all(scope, 'a[href*="/user/"]');
    if (links.length)
      return links.every(
        (a) => a.origin + a.pathname.replace(/\/$/, "") === item.profile,
      );
    const pictures = all(document, profilePic).filter(
      (img) => img.width >= 72 && !img.closest(dialogSelector),
    );
    const avatars = all(scope, '[class*="Avatar"] img, img[class*="avatar"]');
    const expected = pictures.length === 1 && avatarKey(pictures[0]);
    const actual = avatars.length === 1 && avatarKey(avatars[0]);
    if (expected && actual) return expected === actual;
    return !requireProof;
  };
  let reason = "私信窗口未加载，已跳过";
  let findEntry, retryAfter;
  if (!send && !red) {
    findEntry = () => {
      const headings = all(document, "h1,h2,span,div,strong");
      const primary = headings.filter((e) =>
        e.matches?.('[data-e2e="user-info"] h1, [data-e2e="user-info"] h1 *'),
      );
      if (
        !(primary.length ? primary : headings).some((e) => exact(e, item.name))
      ) {
        reason = "主页昵称未能核实，已跳过";
        return;
      }
      const targets = all(document, "button,[role=button],a,span,div").filter(
        (e) =>
          enabled(e) &&
          !e.closest?.(dialogSelector) &&
          e.childElementCount < 3 &&
          /^(私信|发私信|发消息)$/.test(clean(e.innerText)),
      );
      const buttons = targets.filter((el) =>
        el.matches?.("button,[role=button]"),
      );
      const choices = buttons.length
        ? buttons
        : targets.filter(
            (el) =>
              !targets.some((other) => other !== el && el.contains(other)),
          );
      reason = choices.length
        ? "主页私信入口不唯一，已跳过"
        : "主页无可用私信入口，已跳过";
      if (choices.length === 1) return choices[0];
    };
    const btn = await wait(findEntry, 12000);
    if (!btn) return failed(reason);
    if (!dialogBoxes().length) {
      btn.click();
      retryAfter = Date.now() + 4500;
    }
    reason = "私信窗口未加载，已跳过";
  }

  // Douyin's compact layout has two stack layers. Only the conversation
  // layer owns both the editor and its title. The list behind it is not proof.
  function stackPanel(boxes) {
    const panes = [];
    if (
      boxes.length !== 1 ||
      all(boxes[0], editorSelector).filter(
        (e) => enabled(e) && e.closest(inputSelector),
      ).length > 1
    ) {
      reason = "出现多个聊天窗口，已跳过";
      return;
    }
    for (const box of boxes) {
      for (const editor of all(box, editorSelector).filter(enabled)) {
        if (!editor.closest(inputSelector)) continue;
        const root =
          editor.closest('[class*="stackLayer"],[class*="pagespageRoot"]') ||
          box;
        const titles = all(root, titleSelector).filter(
          (n) => clean(n.innerText) && !n.closest(listSelector),
        );
        if (titles.length !== 1 || !matchesName(titles[0])) {
          reason = "当前会话标题未匹配收件人，已跳过";
          continue;
        }
        const header =
          titles[0].closest('[class*="TitleBartitleBar"],header') ||
          titles[0].closest('[class*="ChatHeaderinfoContainer"]') ||
          titles[0];
        if (!matchesIdentity(header, true)) {
          reason = "会话头像或主页与候选人不符，已跳过";
          continue;
        }
        panes.push({ editor, root });
      }
    }
    if (panes.length === 1) return panes[0];
    if (panes.length > 1) reason = "出现多个匹配的聊天窗口，已跳过";
  }
  // Other layouts (including Xiaohongshu) keep the title inside the editor panel.
  const panel = () => {
    const boxes = dialogBoxes();
    if (
      boxes.some(
        (b) => b.querySelector(inputSelector) || b.querySelector(listSelector),
      )
    ) {
      return stackPanel(boxes);
    }
    const editors = all(document, editorSelector).filter(enabled);
    for (const editor of editors) {
      for (
        let root = editor.parentElement, n = 0;
        root && n < 18 && root !== document.body;
        root = root.parentElement, n++
      ) {
        if (
          (!red && root.querySelector("h1")) ||
          all(root, "textarea,[contenteditable=true]").length !== 1
        )
          break;
        if (
          !all(root, "header,span,div,a,strong,h2,h3").some((e) =>
            exact(e, item.name),
          )
        )
          continue;
        const identity = all(root, 'a[href*="/user/"]').some(
          (a) => a.origin + a.pathname === item.profile,
        );
        if (
          !identity &&
          !/对方(?:回复或关注|关注或回复)你之前/.test(root.innerText) &&
          !all(
            root,
            '[class*="header"] *,[class*="title"],[class*="name"],[class*="nickname"]',
          ).some((e) => exact(e, item.name))
        )
          continue;
        return { editor, root };
      }
    }
  };
  let listSince,
    opened = false,
    previous;
  const view = await wait(
    () => {
      const match = panel();
      if (match) {
        // Require a stable editor across a render before giving permission.
        if (red || previous === match.editor) return match;
        previous = match.editor;
        return;
      }
      previous = null;
      if (send || red || opened) return;
      const boxes = dialogBoxes();
      if (boxes.length) retryAfter = 0;
      // Hydration can swallow the first profile click. Retry only the entry,
      // only while no dialog or editor has appeared, never the send action.
      if (
        retryAfter &&
        Date.now() >= retryAfter &&
        !all(document, editorSelector).length
      ) {
        retryAfter = 0;
        const entry = findEntry();
        if (entry && !dialogBoxes().length) {
          entry.click();
          reason = "再次打开私信后窗口仍未显示";
        }
        return;
      }
      if (boxes.length !== 1) return;
      const [box] = boxes;
      if (all(box, inputSelector).length || all(box, editorSelector).length)
        return;
      listSince ??= Date.now();
      reason = "仅打开会话列表，未找到该收件人";
      // Allow the site's own auto-open transition to finish first.
      if (Date.now() - listSince < 1500) return;
      const candidates = all(box, listSelector).filter((row) =>
        all(row, rowTitle).some(matchesName),
      );
      if (!candidates.length) return;
      if (candidates.length !== 1) {
        reason = "列表出现多个同名收件人，已跳过";
        return;
      }
      const row = candidates[0];
      if (!enabled(row) || !matchesIdentity(row, true)) {
        reason = "会话列表昵称相符，但未能核对头像或主页";
        return;
      }
      opened = true;
      reason = "已打开匹配会话，输入框未就绪或不可用";
      row.click();
    },
    red ? 7500 : send ? 8000 : 22000,
  );
  if (!view) return failed(reason);
  const { editor } = view;
  const text = (el) => clean(el.value ?? el.innerText);
  const echoed = ({ root, editor }) =>
    clean(root.innerText).includes(clean(item.message)) ||
    all(
      root,
      '[class*="message"],[class*="bubble"],[data-e2e*="message"]',
    ).some(
      (el) =>
        !el.contains(editor) &&
        clean(el.innerText).includes(clean(item.message)),
    );
  if (text(editor) || echoed(view)) return failed("已有草稿或相同邀请，已跳过");
  if (!send) return { ready: true };
  editor.focus();
  if (panel()?.editor !== editor || text(editor) || blocked() || !profile())
    return failed("输入前会话已变化，请核对平台记录");
  if (editor.tagName === "TEXTAREA") {
    Object.getOwnPropertyDescriptor(
      HTMLTextAreaElement.prototype,
      "value",
    ).set.call(editor, item.message);
    editor.dispatchEvent(new Event("input", { bubbles: true }));
  } else {
    if (
      document.activeElement &&
      document.activeElement !== editor &&
      !editor.contains(document.activeElement)
    )
      return failed("未能聚焦聊天输入框，请核对平台记录");
    document.execCommand("insertText", false, item.message);
  }
  // The editor and send control may be remounted after text insertion.
  // Reacquire them, but never insert a second time or retry a send.
  const inserted = Date.now();
  const ready = await wait(() => {
    const current = panel();
    if (!current || text(current.editor) !== clean(item.message)) return;
    const controls = all(current.root, "button,[role=button],span,div").filter(
      (e) =>
        (exact(e, "发送") || e.getAttribute?.("aria-label") === "发送") &&
        !current.editor.contains(e) &&
        !e.contains(current.editor) &&
        (!e.childElementCount || e.matches?.("button,[role=button]")),
    );
    const buttons = controls.filter((e) => e.matches?.("button,[role=button]"));
    const choices = buttons.length ? buttons : controls;
    if (choices.length === 1 && enabled(choices[0]))
      return { ...current, button: choices[0] };
    if (!choices.length && Date.now() - inserted >= 1200) return current;
  }, 5000);
  if (
    !ready ||
    blocked() ||
    !profile() ||
    panel()?.editor !== ready.editor ||
    text(ready.editor) !== clean(item.message)
  )
    return failed("未能核实发送控件或输入内容，请检查草稿");
  if (ready.button) ready.button.click();
  else {
    ready.editor.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        code: "Enter",
        keyCode: 13,
        which: 13,
        bubbles: true,
        cancelable: true,
      }),
    );
  }
  const ok = await wait(
    () => {
      const current = panel();
      if (current && !text(current.editor) && echoed(current)) return current;
    },
    red ? 7500 : 15000,
  );
  if (
    !ok ||
    /失败|无法发送|不能发送|禁止发送|对方.*设置|违规|未送达/.test(
      ok.root.innerText,
    )
  )
    return failed("未确认消息回显，请核对平台记录");
  return { sent: true, note: "已核对会话消息回显" };
}

function contactChannel(port) {
  let current,
    busy = false;
  const clean = async () => {
    const tabId = current?.tabId;
    current = null;
    if (tabId) {
      const tab = await chrome.tabs.get(tabId).catch(() => null);
      if (
        tab &&
        !tab.active &&
        tab.url?.startsWith("https://www.") &&
        (/^https:\/\/www\.(douyin|xiaohongshu)\.com\/user\//.test(tab.url) ||
          tab.url.startsWith("https://www.xiaohongshu.com/chat?openUid="))
      )
        await chrome.tabs.remove(tabId).catch(() => {});
    }
  };
  port.onDisconnect.addListener(clean);
  return async (msg) => {
    if (busy) return;
    const send = msg.contact === "send";
    if (
      send
        ? !current?.ready || msg.key !== current.item.key
        : msg.contact !== "prepare" ||
          current ||
          !/^https:\/\/www\.(douyin\.com\/user\/[\w-]{10,160}|xiaohongshu\.com\/user\/profile\/[a-f0-9]{24})$/i.test(
            msg.item?.profile,
          )
    )
      return;
    busy = true;
    const item = send ? current.item : msg.item;
    const url = item.profile.startsWith(
      "https://www.xiaohongshu.com/user/profile/",
    )
      ? "https://www.xiaohongshu.com/chat?openUid=" +
        item.profile.split("/").pop()
      : item.profile;
    let result;
    try {
      if (!send) {
        const { id } = await chrome.tabs.create({
          url,
          active: false,
        });
        current = { tabId: id, item };
        for (let i = 0; i < 80; i++) {
          const tab = await chrome.tabs.get(id);
          if (tab.status === "complete" && tab.url?.startsWith(url)) break;
          await new Promise((r) => setTimeout(r, 250));
        }
      }
      const tab = await chrome.tabs.get(current.tabId);
      if (tab.active) throw Error("active");
      if (!tab.url?.startsWith(url)) throw Error("jump");
      current.ready = false;
      const [frame] = await chrome.scripting.executeScript({
        target: { tabId: current.tabId },
        func: invitationPage,
        args: [item, send],
      });
      result = frame.result || { note: "页面未响应" };
    } catch (error) {
      const cause =
        error.message === "active"
          ? "私信标签页切到前台"
          : error.message === "jump"
            ? "主页地址发生变化"
            : "页面关闭、重载或脚本中断";
      result = { note: cause + (send ? "，请核对平台记录" : "，尚未发送") };
    }
    if (!send && result.ready && current) {
      current.ready = true;
      busy = false;
      port.postMessage({ contact: "ready", key: item.key });
    } else {
      await clean();
      busy = false;
      port.postMessage({ ...result, contact: "receipt", key: item.key });
    }
  };
}

chrome.runtime.onConnect.addListener((port) => {
  if (
    port.name !== "first100" ||
    !["http://127.0.0.1:8788/relay.html", "https://first100-agent-yushengw0702.onrender.com/relay.html"].includes(port.sender?.url?.split("#")[0]) ||
    port.sender.frameId !== 0
  )
    return;
  let live = true,
    started = false,
    step = 0;
  const blockedSites = new Set(),
    visited = new Set();
  port.onDisconnect.addListener(() => {
    live = false;
  });
  const contact = contactChannel(port);
  port.onMessage.addListener(async (msg) => {
    if (msg.finish) {
      const id = port.sender.tab.id;
      const tab = await chrome.tabs.get(id).catch(() => null);
      if (["http://127.0.0.1:8788/relay.html", "https://first100-agent-yushengw0702.onrender.com/relay.html"].includes(tab?.url))
        await chrome.tabs.remove(id);
      else port.disconnect();
      return;
    }
    if (msg.contact) return contact(msg);
    const { words, round = 1, limit = 2 } = msg;
    if (
      started ||
      round !== step + 1 ||
      round > 6 ||
      !Number.isInteger(limit) ||
      limit < 1 ||
      limit > 4 ||
      !Array.isArray(words) ||
      !words.length ||
      words.length > 1 ||
      words.some(
        (word) => typeof word !== "string" || !word.trim() || word.length > 32,
      )
    )
      return;
    started = true;
    step = round;
    const progress = (note) => {
      if (live) port.postMessage({ note });
    };
    async function visit(url, func, args) {
      const { id } = await chrome.tabs.create({ url, active: false });
      await chrome.tabs.update(id, { muted: true }).catch(() => {});
      const origin = new URL(url).origin;
      try {
        for (let i = 0; live && i < 100; i++) {
          const tab = await chrome.tabs.get(id);
          if (tab.status === "complete" && tab.url?.startsWith(origin + "/")) {
            const [frame] = await chrome.scripting.executeScript({
              target: { tabId: id },
              func,
              args,
            });
            return frame.result;
          }
          await new Promise((resolve) => setTimeout(resolve, 200));
        }
        throw Error("timeout");
      } finally {
        const tab = await chrome.tabs.get(id).catch(() => null);
        if (tab?.url?.startsWith(origin + "/") && !tab.active)
          await chrome.tabs.remove(id).catch(() => {});
      }
    }
    const word = words[0];
    async function channel(red) {
      const name = red ? "小红书" : "抖音",
        posts = [];
      if (!live || blockedSites.has(name))
        return { posts, note: name + " 暂停访问" };
      progress("正在检索" + name + " · " + word);
      let note = "";
      try {
        const url =
          (red
            ? "https://www.xiaohongshu.com/search_result?keyword="
            : "https://www.douyin.com/search/") +
          encodeURIComponent(word) +
          (red ? "&source=web_explore_feed" : "");
        const page = await visit(url, searchPage, [red, word, limit]);
        if (page.note?.includes("验证")) blockedSites.add(name);
        note = page.note || "";
        for (const link of page.links || []) {
          if (!live || blockedSites.has(name)) break;
          const u = new URL(link),
            id = u.pathname.split("/").pop();
          if (u.origin !== "https://www.xiaohongshu.com" || visited.has(id))
            continue;
          const item = await visit(link, notePage, [word, id]).catch(
            () => null,
          );
          if (item?.blocked) {
            blockedSites.add(name);
            note = "需要登录或验证";
            break;
          }
          if (item) {
            visited.add(id);
            posts.push(item);
          }
        }
        for (const p of page.posts) {
          if (!visited.has(p.url)) {
            posts.push(p);
            visited.add(p.url);
          }
        }
      } catch {
        note = "页面未就绪或已关闭";
      }
      const summary =
        name +
        " · " +
        word +
        " · " +
        posts.length +
        " 个作品，" +
        posts.reduce((n, p) => n + p.seen, 0) +
        " 条评论 " +
        note;
      progress(summary);
      return { posts, note: summary };
    }
    const out = await Promise.all([channel(false), channel(true)]);
    started = false;
    if (live)
      port.postMessage({
        done: true,
        posts: out.flatMap((v) => v.posts),
        note: out.map((v) => v.note).join(" · "),
        blocked: [...blockedSites],
      });
  });
});
