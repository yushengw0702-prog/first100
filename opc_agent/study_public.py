"""Keep a participant-only Quick Tunnel alive for this local workspace."""

import asyncio
import logging
import os
import re
import shutil
import socket
import sys
from contextlib import asynccontextmanager

import httpx

from .config import PROJECT_ROOT

LOG = logging.getLogger("uvicorn.error")
BIN = PROJECT_ROOT / "runs" / "participant-public" / "cloudflared"
ORIGIN = "http://127.0.0.1:8789"
URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com(?=\s|$)")


@asynccontextmanager
async def child(*args, **kwargs):
    proc = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, **kwargs
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), 5)
            except TimeoutError:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass


async def reachable(origin):
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=origin != ORIGIN) as client:
            page = await client.get(origin + "/participant.html")
            return page.status_code == 200 and 'src="participant.js"' in page.text
    except httpx.HTTPError:
        return False


async def read_address(stream, address):
    # Drain stderr continuously. Don't log request paths or invitation tokens.
    async for line in stream:
        match = URL.search(line.decode(errors="replace"))
        if match and not address.done():
            address.set_result(match.group())
    if not address.done():
        address.set_exception(
            RuntimeError("cloudflared exited before assigning an address")
        )


class PublicAccess:
    def __init__(self, configured):
        self.auto = configured == "auto" and not os.environ.get("STUDY_DIR")
        self.url = "" if configured == "auto" else configured

    def status(self):
        return {"public": self.url, "public_pending": self.auto and not self.url}

    @asynccontextmanager
    async def manage(self):
        if not self.auto:
            yield
            return
        worker = asyncio.create_task(self.run())
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            self.url = ""

    async def run(self):
        while True:
            try:
                # Never attach a public tunnel to an unrelated listener. Retain
                # the socket even when the participant worker is being restarted.
                with socket.create_server(("127.0.0.1", 8789)) as sock:
                    sock.setblocking(False)
                    await self.serve(sock)
            except (OSError, RuntimeError, ValueError) as exc:
                LOG.warning("受访服务启动失败，10 秒后重试 (%s)", exc)
                await asyncio.sleep(10)

    async def serve(self, sock):
        fd = sock.fileno()
        async with child(
            sys.executable,
            "-m",
            "uvicorn",
            "opc_agent.study_participant:app",
            "--fd",
            str(fd),
            "--no-access-log",
            pass_fds=(fd,),
            cwd=PROJECT_ROOT,
            env={**os.environ, "STUDY_BACKEND": "http://127.0.0.1:8788"},
        ) as relay:
            for _ in range(30):
                if relay.returncode is not None:
                    raise RuntimeError("受访进程已退出")
                await asyncio.sleep(0.2)
                if await reachable(ORIGIN):
                    break
            else:
                raise RuntimeError("本机受访页面未就绪")
            while relay.returncode is None:
                try:
                    await self.tunnel(relay)
                except (OSError, RuntimeError, ValueError) as exc:
                    LOG.warning("公网通道中断，正在重连 (%s)", exc)
                finally:
                    self.url = ""
                if relay.returncode is None:
                    await asyncio.sleep(10)

    async def tunnel(self, relay):
        binary = BIN if BIN.is_file() else shutil.which("cloudflared")
        if not binary:
            raise FileNotFoundError("请安装 cloudflared")
        async with child(
            binary,
            "tunnel",
            "--no-autoupdate",
            "--protocol",
            "http2",
            "--url",
            ORIGIN,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env={
                k: v
                for k, v in os.environ.items()
                if k
                in {
                    "PATH",
                    "HOME",
                    "TMPDIR",
                    "LANG",
                    "HTTPS_PROXY",
                    "HTTP_PROXY",
                    "NO_PROXY",
                }
            },
        ) as tunnel:
            address = asyncio.get_running_loop().create_future()
            reader = asyncio.create_task(read_address(tunnel.stderr, address))
            try:
                origin = await asyncio.wait_for(address, 45)
                failures = 0
                while relay.returncode is None and tunnel.returncode is None:
                    if await reachable(origin):
                        if not self.url:
                            LOG.info("公网受访入口已就绪 %s", origin)
                        self.url = origin
                        failures = 0
                    else:
                        failures += 1
                        if failures >= 3:
                            self.url = ""
                        if failures >= 30:
                            raise RuntimeError("公网受访页面持续不可达")
                    # Check process exits frequently, but probe a healthy URL only once per minute.
                    for _ in range(60 if not failures else 4):
                        await asyncio.sleep(1)
                        if (
                            relay.returncode is not None
                            or tunnel.returncode is not None
                        ):
                            raise RuntimeError("受访进程或隧道已退出")
            finally:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
