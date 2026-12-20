"""抖音扫码登录会话（后台无头浏览器 + 前端展示二维码）。

流程：后端用 Playwright 持久化浏览器（默认无头）打开抖音首页登录入口，
把二维码画面截图保存到 runs/media/douyin-login/ 并通过 /media 暴露；
前端页面展示该图片供用户用抖音 App 扫码；后端轮询登录 cookie，
确认登录后关闭浏览器并保存会话到 runs/douyin-profile/。
之后 scripts/collect_douyin_comments.py 用同一 user-data-dir 即可复用登录态，
无需用户再操作浏览器窗口，也不需要提供账号密码。

边界：不绕过验证码/短信校验；无头被拦截或找不到二维码时返回 error 状态，
可设置 DOUYIN_LOGIN_HEADLESS=false 改走有头浏览器重试。
二维码截图只保存在本机 runs/ 下（已被 .gitignore 覆盖），不入仓。
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import PROJECT_ROOT

DOUYIN_HOME_URL = "https://www.douyin.com/"
STRONG_LOGIN_COOKIES = {"sessionid", "sid_tt"}
LOGIN_COOKIE_NAMES = {"sessionid", "sessionid_ss", "sid_tt", "uid_tt", "sid_guard"}

FIND_QR_RECT_JS = """
() => {
  const candidates = [];
  const nodes = document.querySelectorAll('canvas, img');
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (rect.width >= 80 && rect.height >= 80 && rect.width <= 600 && rect.height <= 600) {
      const style = window.getComputedStyle(el);
      if (style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity || 1) > 0) {
        candidates.push({ x: rect.x, y: rect.y, width: rect.width, height: rect.height, area: rect.width * rect.height });
      }
    }
  }
  if (!candidates.length) return null;
  candidates.sort((a, b) => b.area - a.area);
  const best = candidates[0];
  return { x: best.x, y: best.y, width: best.width, height: best.height };
}
"""


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip())
    except (TypeError, ValueError):
        return default


def resolve_profile_dir(explicit: str | Path | None = None) -> Path:
    if explicit:
        return Path(explicit)
    configured = os.getenv("DOUYIN_PROFILE_DIR", "").strip()
    return Path(configured) if configured else PROJECT_ROOT / "runs" / "douyin-profile"


def resolve_media_dir(explicit: str | Path | None = None) -> Path:
    if explicit:
        return Path(explicit)
    return PROJECT_ROOT / "runs" / "media" / "douyin-login"


def is_logged_in_cookies(cookies: list[dict[str, Any]] | None) -> bool:
    names = {
        str(item.get("name") or "")
        for item in (cookies or [])
        if isinstance(item, dict) and str(item.get("value") or "")
    }
    return bool(names & STRONG_LOGIN_COOKIES)


BLOCKER_MARKERS = (
    "请完成下列验证",
    "按住左边按钮拖动",
    "完成上方拼图",
    "拖动滑块完成验证",
    "安全验证",
)


def has_blocker_markers(text: str) -> bool:
    """页面是否出现滑块/安全验证拦截（无头环境常见，二维码尚未出现）。"""
    content = str(text or "")
    return any(marker in content for marker in BLOCKER_MARKERS)


class PlaywrightDouyinDriver:
    """真实驱动：一条持久化浏览器会话对应一次扫码登录。"""

    def __init__(self) -> None:
        self._playwright = None
        self._context = None
        self._page = None

    async def open_login(self, *, profile_dir: Path, headless: bool, executable_path: str = "") -> str:
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        launch_kwargs: dict[str, Any] = {
            "user_data_dir": str(profile_dir),
            "headless": headless,
            "viewport": {"width": 1280, "height": 800},
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        executable = (
            executable_path
            or os.getenv("DOUYIN_BROWSER_EXECUTABLE", "").strip()
            or os.getenv("PLAYWRIGHT_BROWSER_EXECUTABLE", "").strip()
        )
        if executable:
            launch_kwargs["executable_path"] = executable

        last_error: Exception | None = None
        self._context = None
        for channel in ("msedge", None):
            try:
                kwargs = dict(launch_kwargs)
                if channel:
                    kwargs["channel"] = channel
                self._context = await self._playwright.chromium.launch_persistent_context(**kwargs)
                break
            except Exception as exc:
                last_error = exc
                self._context = None
        if self._context is None:
            raise RuntimeError(f"浏览器启动失败：{type(last_error).__name__}: {last_error}")

        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()
        await self._page.goto(DOUYIN_HOME_URL, wait_until="domcontentloaded", timeout=60000)
        await self._page.wait_for_timeout(2200)
        if await self.is_logged_in():
            return "logged_in"
        await self._click_login_entry()
        await self._page.wait_for_timeout(1800)
        return "waiting"

    async def _click_login_entry(self) -> None:
        if self._page is None:
            return
        selectors = [
            "button:has-text('登录')",
            "a:has-text('登录')",
            "[data-e2e='login-entrance']",
            "text=登录",
        ]
        for selector in selectors:
            try:
                locator = self._page.locator(selector).first
                if await locator.is_visible(timeout=800):
                    await locator.click(timeout=3000)
                    return
            except Exception:
                continue

    async def capture_qr(self, out_path: Path) -> bool:
        if self._page is None:
            return False
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            rect = await self._page.evaluate(FIND_QR_RECT_JS)
        except Exception:
            rect = None
        try:
            if isinstance(rect, dict) and float(rect.get("width") or 0) >= 80:
                pad = 10
                clip = {
                    "x": max(0.0, float(rect["x"]) - pad),
                    "y": max(0.0, float(rect["y"]) - pad),
                    "width": float(rect["width"]) + pad * 2,
                    "height": float(rect["height"]) + pad * 2,
                }
                await self._page.screenshot(path=str(out_path), clip=clip)
            else:
                await self._page.screenshot(path=str(out_path))
        except Exception:
            return False
        return out_path.is_file() and out_path.stat().st_size > 0

    async def refresh_qr(self, out_path: Path) -> bool:
        if self._page is None:
            return False
        try:
            await self._page.reload(wait_until="domcontentloaded", timeout=60000)
            await self._page.wait_for_timeout(1800)
            if not await self.is_logged_in():
                await self._click_login_entry()
                await self._page.wait_for_timeout(1500)
        except Exception:
            pass
        return await self.capture_qr(out_path)

    async def is_logged_in(self) -> bool:
        if self._context is None:
            return False
        try:
            cookies = await self._context.cookies(["https://www.douyin.com"])
        except Exception:
            return False
        return is_logged_in_cookies(cookies)

    async def detect_blocker(self) -> bool:
        if self._page is None:
            return False
        texts: list[str] = []
        try:
            texts.append(await self._page.content())
        except Exception:
            pass
        try:
            texts.append(await self._page.inner_text("body"))
        except Exception:
            pass
        # 验证框常在子框架中，主文档文本里看不到“请完成下列验证”等字样。
        try:
            for frame in list(self._page.frames):
                try:
                    texts.append(await frame.content())
                except Exception:
                    continue
        except Exception:
            pass
        return has_blocker_markers("\n".join(texts))

    async def close(self) -> None:
        try:
            if self._context is not None:
                await self._context.close()
        except Exception:
            pass
        self._context = None
        self._page = None
        try:
            if self._playwright is not None:
                await self._playwright.stop()
        except Exception:
            pass
        self._playwright = None


@dataclass
class _SessionState:
    state: str = "idle"
    message: str = "尚未开始扫码登录。"


class DouyinLoginManager:
    """管理单条扫码登录会话；同一时刻只跑一个浏览器会话。"""

    def __init__(
        self,
        *,
        profile_dir: str | Path | None = None,
        media_dir: str | Path | None = None,
        driver_factory: Callable[[], Any] | None = None,
        qr_ttl_seconds: float | None = None,
        session_timeout_seconds: float | None = None,
        poll_seconds: float = 2.0,
        max_refreshes: int = 2,
    ) -> None:
        self.profile_dir = resolve_profile_dir(profile_dir)
        self.media_dir = resolve_media_dir(media_dir)
        self._driver_factory = driver_factory or PlaywrightDouyinDriver
        self._qr_ttl = qr_ttl_seconds if qr_ttl_seconds is not None else _env_float("DOUYIN_LOGIN_QR_TTL_SECONDS", 150.0)
        self._session_timeout = (
            session_timeout_seconds
            if session_timeout_seconds is not None
            else _env_float("DOUYIN_LOGIN_TIMEOUT_SECONDS", 300.0)
        )
        self._poll_seconds = max(0.05, float(poll_seconds))
        self._max_refreshes = max(0, int(max_refreshes))
        self._task: asyncio.Task | None = None
        self._state = _SessionState()
        self._qr_url: str | None = None
        self._qr_path: Path | None = None
        self._expires_at: float | None = None
        self._updated_at: float | None = None

    # ---------- 状态快照 ----------
    def _set_state(self, state: str, message: str) -> None:
        self._state = _SessionState(state=state, message=message)
        self._updated_at = time.time()

    def snapshot(self) -> dict[str, Any]:
        try:
            profile_rel = self.profile_dir.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            profile_rel = self.profile_dir.name
        return {
            "state": self._state.state,
            "message": self._state.message,
            "qr_url": self._qr_url,
            "logged_in": self._state.state == "logged_in",
            "running": bool(self._task and not self._task.done()),
            "expires_at": (
                datetime.fromtimestamp(self._expires_at, tz=timezone.utc).isoformat() if self._expires_at else None
            ),
            "updated_at": (
                datetime.fromtimestamp(self._updated_at, tz=timezone.utc).isoformat() if self._updated_at else None
            ),
            "profile_dir": profile_rel,
            "media_dir": "media/douyin-login",
        }

    async def status(self) -> dict[str, Any]:
        return self.snapshot()

    # ---------- 会话控制 ----------
    async def start(self, *, headless: bool | None = None, force: bool = False) -> dict[str, Any]:
        if self._task and not self._task.done() and not force:
            return self.snapshot()
        if self._state.state == "logged_in" and not force:
            return self.snapshot()
        await self._stop_task()
        use_headless = _env_bool("DOUYIN_LOGIN_HEADLESS", True) if headless is None else bool(headless)
        self._set_state("starting", "正在后台打开抖音登录页……")
        self._task = asyncio.create_task(self._run(use_headless))
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            if self._state.state in {"waiting_scan", "logged_in", "error", "expired"}:
                break
            if self._task.done():
                break
            await asyncio.sleep(0.1)
        return self.snapshot()

    async def refresh(self) -> dict[str, Any]:
        if self._state.state == "logged_in" and self._task and self._task.done():
            return self.snapshot()
        return await self.start(force=True)

    async def stop(self) -> dict[str, Any]:
        await self._stop_task()
        if self._state.state not in {"logged_in", "error"}:
            self._set_state("stopped", "登录会话已停止。")
            self._qr_url = None
            self._expires_at = None
        return self.snapshot()

    async def _stop_task(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._task = None

    # ---------- 会话主循环 ----------
    async def _capture_to_new_qr(self, driver: Any, *, refreshed: bool) -> bool:
        self.media_dir.mkdir(parents=True, exist_ok=True)
        filename = f"qr-{int(time.time() * 1000)}.png"
        path = self.media_dir / filename
        if refreshed:
            ok = await driver.refresh_qr(path)
        else:
            ok = await driver.capture_qr(path)
        if not ok or not path.is_file():
            return False
        self._qr_path = path
        self._qr_url = f"/media/douyin-login/{filename}"
        self._expires_at = time.time() + self._qr_ttl
        return True

    async def _run(self, headless: bool) -> None:
        driver = self._driver_factory()
        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            result = await driver.open_login(
                profile_dir=self.profile_dir, headless=headless, executable_path=""
            )
            if result == "logged_in" or await driver.is_logged_in():
                self._qr_url = None
                self._expires_at = None
                self._set_state("logged_in", "已登录抖音，会话已保存到本地浏览器目录，采集脚本可直接复用。")
                return
            if await driver.detect_blocker():
                self._set_state(
                    "error",
                    "抖音在登录前要求先完成滑块安全验证（无头浏览器常见），未能获取登录二维码。"
                    "请在服务端 .env 设置 DOUYIN_LOGIN_HEADLESS=false 后重启服务，"
                    "在弹出的浏览器窗口完成验证后再回前端扫码；或稍后重试。",
                )
                return
            if not await self._capture_to_new_qr(driver, refreshed=False):
                self._set_state(
                    "error",
                    "未能在登录页定位到二维码（可能被无头环境拦截或页面结构变化）。"
                    "请确认网络可达，或把服务端 DOUYIN_LOGIN_HEADLESS=false 后重试。",
                )
                return
            if await driver.detect_blocker():
                # 截图之后才弹出验证框时，刚截到的不是二维码，删除并明确报错。
                if self._qr_path is not None:
                    self._qr_path.unlink(missing_ok=True)
                self._qr_url = None
                self._expires_at = None
                self._set_state(
                    "error",
                    "抖音在登录前要求先完成滑块安全验证（无头浏览器常见），未能获取登录二维码。"
                    "请在服务端 .env 设置 DOUYIN_LOGIN_HEADLESS=false 后重启服务，"
                    "在弹出的浏览器窗口完成验证后再回前端扫码；或稍后重试。",
                )
                return
            self._set_state("waiting_scan", "请使用抖音 App 扫描二维码登录；扫码后请在手机上确认。")
            deadline = time.monotonic() + self._session_timeout
            refreshes = 0
            while time.monotonic() < deadline:
                await asyncio.sleep(self._poll_seconds)
                if await driver.is_logged_in():
                    self._qr_url = None
                    self._expires_at = None
                    self._set_state(
                        "logged_in", "已登录抖音，会话已保存到本地浏览器目录，采集脚本可直接复用。"
                    )
                    return
                if self._expires_at is not None and time.time() > self._expires_at:
                    if refreshes < self._max_refreshes:
                        refreshes += 1
                        if await self._capture_to_new_qr(driver, refreshed=True):
                            self._set_state("waiting_scan", "二维码已过期，已刷新；请重新扫码。")
                            continue
                    self._expires_at = None
                    self._set_state("expired", "二维码多次过期仍未扫码，本次登录已结束；点「开始扫码登录」可重新获取。")
                    return
            self._expires_at = None
            self._set_state("expired", "扫码等待超时，本次登录已结束；点「开始扫码登录」可重新获取。")
        except asyncio.CancelledError:
            self._set_state("stopped", "登录会话已停止。")
            raise
        except Exception as exc:
            self._qr_url = None
            self._expires_at = None
            self._set_state(
                "error",
                f"登录会话启动失败（{type(exc).__name__}: {str(exc)[:300]}）。请检查网络与浏览器可用性，"
                "或把 DOUYIN_LOGIN_HEADLESS=false 后重试。",
            )
        finally:
            try:
                await driver.close()
            except Exception:
                pass
