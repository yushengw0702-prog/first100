"""抖音扫码登录（前端展示二维码、后台无头浏览器）测试。

用假驱动模拟浏览器会话：不联网、不启动真实浏览器、不使用真实账号。
真实扫码登录只能在部署机上用抖音 App 扫码实测。
"""

from __future__ import annotations

import asyncio

from opc_agent.douyin_login import DouyinLoginManager, has_blocker_markers, is_logged_in_cookies


class FakeDriver:
    def __init__(self, *, logged_in_after: int | None = None, fail_capture: bool = False, blocked: bool = False, blocked_on_check: int | None = None) -> None:
        self.logged_in_after = logged_in_after
        self.fail_capture = fail_capture
        self.blocked = blocked
        self.blocked_on_check = blocked_on_check
        self.blocker_calls = 0
        self.poll_count = 0
        self.closed = False
        self.opened_with: dict | None = None

    async def open_login(self, *, profile_dir, headless, executable_path=""):
        self.opened_with = {"profile_dir": str(profile_dir), "headless": headless}
        return "logged_in" if self.logged_in_after == 0 else "waiting"

    async def capture_qr(self, out_path) -> bool:
        if self.fail_capture:
            return False
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake-qr-png")
        return True

    async def refresh_qr(self, out_path) -> bool:
        return await self.capture_qr(out_path)

    async def detect_blocker(self) -> bool:
        self.blocker_calls += 1
        if self.blocked_on_check is not None:
            return self.blocker_calls >= self.blocked_on_check
        return self.blocked

    async def is_logged_in(self) -> bool:
        self.poll_count += 1
        return self.logged_in_after is not None and self.poll_count >= self.logged_in_after

    async def close(self) -> None:
        self.closed = True


def make_manager(tmp_path, driver: FakeDriver, **overrides) -> DouyinLoginManager:
    kwargs = {
        "profile_dir": tmp_path / "profile",
        "media_dir": tmp_path / "media" / "douyin-login",
        "driver_factory": lambda: driver,
        "qr_ttl_seconds": 60,
        "session_timeout_seconds": 5,
        "poll_seconds": 0.01,
        "max_refreshes": 1,
    }
    kwargs.update(overrides)
    return DouyinLoginManager(**kwargs)


def test_cookie_detection():
    assert is_logged_in_cookies([{"name": "sessionid", "value": "abc"}]) is True
    assert is_logged_in_cookies([{"name": "sid_tt", "value": "abc"}]) is True
    assert is_logged_in_cookies([{"name": "uid_tt", "value": "abc"}]) is False
    assert is_logged_in_cookies([{"name": "sessionid", "value": ""}]) is False
    assert is_logged_in_cookies([]) is False
    assert is_logged_in_cookies(None) is False


def test_manager_idle_snapshot(tmp_path):
    manager = make_manager(tmp_path, FakeDriver())
    snap = manager.snapshot()
    assert snap["state"] == "idle"
    assert snap["qr_url"] is None
    assert snap["logged_in"] is False
    assert snap["running"] is False


def test_manager_waiting_then_logged_in(tmp_path):
    async def scenario():
        driver = FakeDriver(logged_in_after=3)
        manager = make_manager(tmp_path, driver)
        snap = await manager.start(headless=True)
        assert snap["state"] == "waiting_scan"
        assert snap["qr_url"] and snap["qr_url"].startswith("/media/douyin-login/")
        qr_file = tmp_path / "media" / "douyin-login" / snap["qr_url"].rsplit("/", 1)[-1]
        assert qr_file.is_file()
        for _ in range(100):
            snap = await manager.status()
            if snap["state"] == "logged_in":
                break
            await asyncio.sleep(0.02)
        assert snap["state"] == "logged_in"
        assert snap["logged_in"] is True
        assert snap["qr_url"] is None
        assert driver.closed is True

    asyncio.run(scenario())


def test_manager_already_logged_in(tmp_path):
    async def scenario():
        driver = FakeDriver(logged_in_after=0)
        manager = make_manager(tmp_path, driver)
        snap = await manager.start(headless=True)
        assert snap["state"] == "logged_in"
        assert snap["qr_url"] is None

    asyncio.run(scenario())


def test_manager_capture_failure_is_error_state(tmp_path):
    async def scenario():
        driver = FakeDriver(fail_capture=True)
        manager = make_manager(tmp_path, driver)
        snap = await manager.start(headless=True)
        assert snap["state"] == "error"
        assert "未能在登录页定位到二维码" in snap["message"]

    asyncio.run(scenario())


def test_manager_qr_expiry_refreshes_then_expires(tmp_path):
    async def scenario():
        driver = FakeDriver(logged_in_after=None)
        manager = make_manager(tmp_path, driver, qr_ttl_seconds=0.05, session_timeout_seconds=5)
        snap = await manager.start(headless=True)
        assert snap["state"] == "waiting_scan"
        for _ in range(200):
            snap = await manager.status()
            if snap["state"] == "expired":
                break
            await asyncio.sleep(0.02)
        assert snap["state"] == "expired"
        assert driver.closed is True

    asyncio.run(scenario())


def test_blocker_markers_detection():
    assert has_blocker_markers("<div>请完成下列验证后继续</div>") is True
    assert has_blocker_markers("按住左边按钮拖动完成上方拼图") is True
    assert has_blocker_markers("<div>扫码登录</div>") is False
    assert has_blocker_markers("") is False


def test_manager_blocker_page_is_error_not_waiting(tmp_path):
    async def scenario():
        driver = FakeDriver(blocked=True)
        manager = make_manager(tmp_path, driver)
        snap = await manager.start(headless=True)
        assert snap["state"] == "error"
        assert "滑块安全验证" in snap["message"]
        assert snap["qr_url"] is None

    asyncio.run(scenario())


def test_manager_late_blocker_after_capture_is_error(tmp_path):
    async def scenario():
        driver = FakeDriver(blocked_on_check=2)
        manager = make_manager(tmp_path, driver)
        snap = await manager.start(headless=True)
        assert snap["state"] == "error"
        assert snap["qr_url"] is None
        assert not list((tmp_path / "media" / "douyin-login").glob("*.png"))

    asyncio.run(scenario())


def test_webapp_douyin_login_endpoints(tmp_path):
    from fastapi.testclient import TestClient

    from opc_agent.webapp import create_app

    driver = FakeDriver(logged_in_after=None)
    manager = make_manager(tmp_path, driver)
    app = create_app(douyin_login_manager=manager)
    client = TestClient(app)
    try:
        config = client.get("/api/config")
        assert config.status_code == 200
        assert config.json()["douyin_login"]["profile_dir"] == "runs/douyin-profile"

        idle = client.get("/api/douyin/login/status")
        assert idle.status_code == 200
        assert idle.json()["state"] == "idle"

        started = client.post("/api/douyin/login/start", json={})
        assert started.status_code == 200
        body = started.json()
        assert body["state"] == "waiting_scan"
        assert body["qr_url"].startswith("/media/douyin-login/")

        qr = client.get(body["qr_url"])
        assert qr.status_code == 200
        assert qr.content[:4] == b"fake"

        stopped = client.post("/api/douyin/login/stop")
        assert stopped.status_code == 200
        assert stopped.json()["state"] == "stopped"
    finally:
        client.close()
