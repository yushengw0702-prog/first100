"""Exercise the connector against a fully intercepted, offline Douyin DOM."""

from pathlib import Path

import pytest
from playwright.sync_api import Error, sync_playwright

WORKER = (Path(__file__).parents[1] / "browser-connector/worker.js").read_text()
INVITE = WORKER[
    WORKER.index("async function invitationPage") : WORKER.index(
        "function contactChannel"
    )
]
PROFILE = "https://www.douyin.com/user/fixture-only"
HTML = """<meta charset="utf-8">
<div data-e2e="user-detail">
 <div data-e2e="user-info"><h1>测试用户</h1></div>
 <div data-e2e="live-avatar"><img width="112" height="112" src="https://cdn.invalid/profile-unique-token~large"></div>
 <button id="entry">私信</button>
</div>
<div data-e2e="im-dialog" id="box" hidden>
 <input placeholder="搜索">
 <div data-e2e="conversation-item" id="row">
   <div class="conversationConversationItemtitle">测试用户</div>
   <span class="commonIMAvataravatarContainer"><img width="35" height="35" src="https://cdn.invalid/profile-unique-token~small"></span>
 </div>
</div>
<template id="chat">
 <div class="StackLayoutpagespageRoot">
  <div class="StackLayoutStackTitleBartitleBar">
   <div class="StackLayoutStackChatHeadertitle">测试用户</div>
   <svg class="StackLayoutStackChatHeadertitleIcon"></svg>
   <span class="commonIMAvataravatarContainer"><img width="26" height="26" src="https://cdn.invalid/profile-unique-token~small"></span>
  </div>
  <div data-e2e="msg-input"><textarea></textarea><button id="deliver"><span>发送</span></button></div>
 </div>
</template>
<script>
let clock = 0;
window.stats = {entries:0, rows:0, sends:0};
Date.now=()=>clock;
window.setTimeout=(fn,ms)=>{clock+=ms;microtask();queueMicrotask(fn)};
const openChat=()=>box.append(chat.content.cloneNode(true));
entry.onclick=()=>{if(++stats.entries===2)box.hidden=false};
row.onclick=()=>{stats.rows++};
function microtask(){
 if(stats.rows===1 && !box.querySelector('textarea') && clock>=12000)openChat();
}
box.oninput=e=>{
 const input=e.target;
 const next=input.cloneNode();
 next.value=input.value;
 input.replaceWith(next);
 if(window.switchUser)box.querySelector('[class$=ChatHeadertitle]').innerText='其他人';
};
box.onclick=e=>{
 if(!e.target.closest('#deliver'))return;
 stats.sends++;
 const message=box.querySelector('textarea').value;
 box.querySelector('.StackLayoutpagespageRoot').remove();
 openChat();
 if(!window.noEcho)box.querySelector('.StackLayoutpagespageRoot').append(message);
};
</script>
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        try:
            chrome = playwright.chromium.launch(channel="chrome", headless=True)
        except Error as exc:
            if "not found" in str(exc) or "doesn't exist" in str(exc):
                pytest.skip("Chrome is required for connector DOM tests")
            raise
        yield chrome
        chrome.close()


@pytest.fixture
def chat(browser):
    page = browser.new_page()
    page.route(
        "**/*",
        lambda r: (
            r.fulfill(body=HTML, content_type="text/html")
            if r.request.url == PROFILE
            else r.abort()
        ),
    )
    page.goto(PROFILE)
    page.evaluate("window.invite = " + INVITE + "; void 0")
    yield page
    page.close()


def run(page, send=False):
    return page.evaluate(
        "send=>invite({profile:location.href,name:'测试用户',message:'离线邀请'},send)",
        send,
    )


def test_list_only_then_slow_editor_and_remounted_echo(chat):
    assert run(chat) == {"ready": True}
    assert chat.evaluate("stats") == {"entries": 2, "rows": 1, "sends": 0}
    assert run(chat, True)["sent"]
    assert "相同邀请" in run(chat)["note"]
    assert chat.evaluate("stats.sends") == 1


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("row.after(row.cloneNode(true))", "同名"),
        (
            "row.querySelector('img').src='https://cdn.invalid/other-user-avatar'",
            "头像",
        ),
        ("document.body.append('请完成安全验证')", "验证"),
    ],
)
def test_never_open_ambiguous_or_blocked_conversation(chat, change, reason):
    chat.evaluate(change)
    assert reason in run(chat)["note"]
    assert chat.evaluate("stats.rows + stats.sends") == 0


def test_editor_with_draft_or_changed_recipient(chat):
    assert run(chat)["ready"]
    chat.evaluate("box.querySelector('textarea').value='已有内容'")
    assert "草稿" in run(chat, True)["note"]
    chat.evaluate("box.querySelector('textarea').value='';window.switchUser=true")
    assert not run(chat, True).get("sent")
    assert chat.evaluate("stats.sends") == 0


def test_no_echo_never_resends(chat):
    assert run(chat)["ready"]
    chat.evaluate("window.noEcho=true")
    assert "未确认消息回显" in run(chat, True)["note"]
    assert chat.evaluate("stats.sends") == 1


def test_profile_image_emoji_must_match_chat_emoji(chat):
    chat.evaluate("""()=>{
        document.querySelector('h1').innerHTML+=' <img alt="🍀">';
        row.querySelector('[class$=Itemtitle]').innerText+='🍀';
        document.querySelector('template').content.querySelector('[class$=ChatHeadertitle]').innerText+='🍀';
    }""")
    assert run(chat)["ready"]
    chat.evaluate(
        "box.querySelector('[class$=ChatHeadertitle]').innerText='测试用户🌱'"
    )
    assert not run(chat, True).get("sent")
    assert chat.evaluate("stats.sends") == 0
