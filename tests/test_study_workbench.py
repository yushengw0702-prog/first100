"""Offline regression for live study materials and recipient selection."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error, sync_playwright

WEB = Path(__file__).parents[1] / "validation"


def test_workbench_preview_and_invitation_selection():
    study = {
        "id": "local",
        "token": "demo",
        "status": "active",
        "rev": 1,
        "recruit_started": True,
        "log": [],
        "jobs": [],
        "results": [],
        "browser": {"state": "done", "note": "结束"},
        "plan": {
            "name": "Demo",
            "goal": "试用",
            "count": 2,
            "path": "体验",
            "audience": "测试用户",
            "channel": "小红书",
            "keywords": "测试",
            "task": "打开",
            "version": "v1",
        },
        "kit": {"dm": "私信邀请", "group": "群邀请"},
        "promos": {
            "batch": "fixture",
            "films": [
                {"title": str(i), "stem": str(i), "hook": "体验"} for i in range(3)
            ],
        },
        "leads": [
            {
                "name": f"候选{i}",
                "key": f"u{i}",
                "status": status,
                "captured": "today",
                "platform": "小红书",
                "post": "测试",
                "text": "试用",
                "score": 85,
            }
            for i, status in enumerate(["待复核", "已复核", "拒绝联系"])
        ],
    }
    writes = []
    errors = []

    def handle(route):
        url = urlsplit(route.request.url)
        if route.request.method != "GET":
            writes.append(url.path)
            return route.abort()
        if url.path == "/api/tasks":
            return route.fulfill(json={"tasks": []})
        if url.path == "/api/tasks/local":
            return route.fulfill(json=study)
        if url.path == "/participant.html":
            return route.fulfill(content_type="text/html", body='<input id="draft">')
        asset = WEB / (url.path.lstrip("/") or "index.html")
        if asset.parent == WEB and asset.is_file():
            return route.fulfill(path=asset)
        return route.fulfill(status=404)

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Error as exc:
            if "not found" in str(exc) or "doesn't exist" in str(exc):
                pytest.skip("Local Chrome is required")
            raise
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("**/*", handle)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto("http://localhost/#task/local/promos")
        page.locator("#films").wait_for()
        assert page.locator(".promo-grid > section").count() == 4
        page.locator(".wb-poster [data-large]").click()
        page.keyboard.press("Escape")
        page.locator(".wb-viewer").wait_for(state="hidden")
        page.locator("[data-wb-scroll=trial]").click()
        assert (
            page.locator(".wb-trial iframe")
            .get_attribute("src")
            .endswith("?preview=1#demo")
        )
        draft = page.frame_locator(".wb-trial iframe").locator("#draft")
        draft.fill("unfinished")
        study.update(public_pending=True, public="")
        page.locator(".wb-address [role=status]").wait_for()
        assert not page.locator('[data-a="copy:link"]').count()
        study.update(public_pending=False, public="https://example.org")
        page.locator('.wb-address input[value="https://example.org/i/demo"]').wait_for()
        page.evaluate("refresh(false)")
        assert draft.input_value() == "unfinished"
        page.locator('[data-a="tab:2"]').click()
        page.locator("#wb-all").wait_for()
        assert page.locator("[data-invite]").count() == 2
        page.locator("#wb-all").uncheck()
        assert page.locator('[data-a="start-outreach"]').is_disabled()
        page.locator("[data-review-key]").first.check()
        assert page.locator("[data-invite]").first.is_checked()
        assert page.locator("#wb-count").inner_text() == "1"
        page.locator("[data-invite]").last.check()
        assert page.locator("[data-review-key]:checked").count() == 2
        assert page.locator("#chosen").inner_text() == "2"
        study.update(public_pending=True, public="")
        page.locator('[data-a="start-outreach"]:disabled').wait_for()
        assert page.locator("#chosen").inner_text() == "2"
        study.update(public_pending=False, public="https://new.example.org")
        page.locator('[data-a="start-outreach"]:enabled').wait_for()
        assert (
            "https://new.example.org/i/demo"
            in page.locator(".invite-preview").inner_text()
        )
        page.locator(".wb-lead summary.wb-cols").first.click()
        page.evaluate("refresh(false)")
        assert page.locator(".wb-proof article").first.is_visible()
        assert not errors
        assert not writes
        browser.close()
