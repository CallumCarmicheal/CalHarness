"""The doors for shared links besides the ordinary one: a temporary address from Cloudflare, and a port that a reverse proxy of the user's own leads to.
Each is a listener of its own with routes for those links and nothing else, so what is not shared cannot be asked for there."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx2
import uvicorn
from starlette.applications import Starlette
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import store, users
from .security import secure

log = logging.getLogger(__name__)
ADDRESS = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
WAIT = 45  # Seconds until Cloudflare has to have given an address. Without the time of the download.
NAMED = 25  # Seconds for its name to be known. Whoever asks a name server too early is told no, and many remember that for half an hour.
HERE = "This works for others. Only this computer cannot find it, often because of the name server of a VPN. Use the link above here."
GONE = "There is nothing at this address. The link may have been taken back, or its time is over."
LOOK_AGAIN = 60  # How often it is checked whether the links are still there.


class NotOpen(HTTPException):
    def __init__(self, text: str):
        super().__init__(502, text)


class Door(uvicorn.Server):
    """Another listener in the same program."""

    def __init__(self, app: ASGIApp, port: int = 0, host: str = "127.0.0.1", used=None):
        files = {"ssl_certfile": used.cert, "ssl_keyfile": used.key} if used else {}
        super().__init__(
            uvicorn.Config(
                app,
                **files,
                log_level="warning",
                lifespan="off",
                server_header=False,
                proxy_headers=False,
                limit_concurrency=200,
                timeout_graceful_shutdown=1,
            )
        )
        self.socket = socket.socket()
        try:
            self.socket.bind((host, port))
        except OSError:
            self.socket.close()
            raise
        self.port: int = self.socket.getsockname()[1]
        self.task: asyncio.Task | None = None

    def capture_signals(self):
        return contextlib.nullcontext()  # Ctrl+C belongs to the main one.

    async def open(self) -> None:
        self.task = asyncio.create_task(self.serve([self.socket]))
        while not self.started and not self.task.done():
            await asyncio.sleep(0.01)

    async def close(self) -> None:
        self.should_exit = True
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)
        self.socket.close()


def _headers(headers: MutableHeaders) -> None:
    headers["X-Content-Type-Options"] = "nosniff"
    headers["Referrer-Policy"] = "no-referrer"
    headers["Cross-Origin-Resource-Policy"] = "same-origin"
    headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")


class OnlyShared:
    """For the listener of shared links. Nobody is signed in there, whatever cookies they send."""

    def __init__(self, app: ASGIApp, host: Callable[[], str], https: bool = True):
        self.app, self.host, self.https = app, host, https
        self.told = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if scope["type"] != "http":
            return None
        headers, host = Headers(scope=scope), self.host()
        problem = 0
        if not host or headers.get("host", "").lower() != host:
            problem = 421
            if host and not self.told:
                self.told = True
                log.warning(
                    "Somebody asked for shared links as %r, and they are only given out as %r. A reverse proxy has to pass on the Host header, see .env.example.",
                    headers.get("host", "")[:100],
                    host,
                )
        elif scope["method"] not in ("GET", "HEAD") and (
            headers.get("origin", "").lower() != f"http{'s' * self.https}://{host}"
            or headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
        ):
            problem = 403

        async def guarded(message: Message) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                _headers(out)
                out["X-Robots-Tag"] = "noindex, nofollow"
                if self.https:
                    secure(out)
            await send(message)

        with users.acting(
            None
        ):  # The listener was started by a request of its owner, whose name must not stay on what comes in here.
            await (JSONResponse({"error": "Not here"}, status_code=problem) if problem else self.app)(
                scope, receive, guarded
            )
        return None


def only_shared(
    links, page, live, asset, is_open: Callable[[str], Awaitable[bool]], host: Callable[[], str], https: bool = True
) -> OnlyShared:
    """The app of such a listener. `is_open` says which links it gives out."""

    def of(work) -> Callable:
        async def handle(request: Request) -> Response:
            if not await is_open(request.path_params["token"]):
                raise store.NotFound(GONE)
            return await work(request)

        return handle

    async def failed(request: Request, error: Exception) -> Response:
        status = (
            error.status_code
            if isinstance(error, HTTPException)
            else 404
            if isinstance(error, store.NotFound)
            else 403
            if isinstance(error, users.Forbidden)
            else 400
        )
        return JSONResponse(
            {"error": error.detail if isinstance(error, HTTPException) else str(error)}, status_code=status
        )

    at = "/api/s/{token}"
    inner = Starlette(
        routes=[
            Route("/s/{token}", of(links.page(page))),
            Route("/assets/{path:path}", _assets(asset)),
            Route("/icon.svg", _icon(asset)),
            Route("/live", live),  # The empty frame for what the model drew itself.
            Route(at, of(links.show)),
            Route(at, of(links.enter), methods=["POST"]),
            Route(f"{at}/media/{{name}}", of(links.media)),
            Route(f"{at}/picture/{{at}}", of(links.picture)),
            Route(f"{at}/sealed/{{name}}", of(links.sealed)),
            Route(f"{at}/file", of(links.download)),
        ],
        exception_handlers={
            store.NotFound: failed,
            store.Invalid: failed,
            users.Forbidden: failed,
            HTTPException: failed,
        },
        max_body_size=10_000,
    )
    inner.state.outside = True
    return OnlyShared(inner, host, https)


def _assets(asset) -> Callable:
    async def handle(request: Request) -> Response:
        if not re.fullmatch(
            r"[\w-]+(\.[\w-]+)+", request.path_params["path"]
        ):  # A name, and nothing that leads elsewhere.
            raise HTTPException(404, "Not found")
        request.path_params["path"] = f"assets/{request.path_params['path']}"
        return await asset(request)

    return handle


def _icon(asset) -> Callable:
    async def handle(request: Request) -> Response:
        request.path_params["path"] = "icon.svg"
        return await asset(request)

    return handle


def program() -> str | None:
    """cloudflared, if it is on this computer: the user's own, or what was fetched earlier."""
    if found := shutil.which("cloudflared"):
        return found
    try:
        from pycloudflared.util import get_info

        path = get_info().executable
    except (ImportError, RuntimeError):
        return None
    return path if os.path.isfile(f"{path}.whole") else None  # Without it the download was cut off.


def fetch() -> str:
    """From Cloudflare's own releases on GitHub, about 60 MB."""
    try:
        from pycloudflared import util

        info = util.get_info()
    except ImportError:
        raise NotOpen(
            "The package pycloudflared is missing. Start CalHarness with start-web.bat, or install cloudflared yourself."
        ) from None
    except RuntimeError as error:
        raise NotOpen(f"There is no cloudflared for this computer: {error}") from error
    try:
        path = util.download(info)
        Path(f"{path}.whole").touch()
        return path
    except OSError as error:
        raise NotOpen(f"cloudflared could not be fetched from GitHub: {error}") from error


def tied(pid: int):
    """Lets a program end with this one on Windows, also when this one crashes. The tunnel must not lead to whatever gets the port next. Keep what comes back."""
    if sys.platform != "win32":
        return None
    import win32api
    import win32con
    import win32job

    job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
    process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
    win32job.AssignProcessToJobObject(job, process)
    return job


TIED = """exec 3<&0
"$@" 3<&- </dev/null &
child=$!
trap 'kill $child' TERM
(read -r _ <&3; kill $child) >/dev/null 2>&1 &
watch=$!
exec 3<&-
wait $child
code=$?
kill $watch 2>/dev/null
exit $code"""


def leashed(command: list[str]) -> list[str]:
    """The same as `tied` for the other systems: a shell that ends the program as soon as its input is closed, which the system does when this one is gone."""
    return command if sys.platform == "win32" else ["/bin/sh", "-c", TIED, "sh", *command]


async def named(host: str) -> bool:
    """Whether the internet knows the name. Asked at Cloudflare itself, so that no name server on the way learns a no."""
    async with httpx2.AsyncClient(timeout=5, trust_env=False) as client:
        answer = await client.get(
            "https://cloudflare-dns.com/dns-query",
            params={"name": host, "type": "A"},
            headers={"Accept": "application/dns-json"},
        )
        return bool(answer.json().get("Answer"))


async def found_here(host: str) -> bool:
    try:
        return bool(await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, 443), 8))
    except (OSError, TimeoutError):
        return False


class Public:
    """The temporary address. One tunnel for all links that are open to the outside, and only those can be reached through it.
    Nothing of it is kept: once CalHarness ends, so do the addresses."""

    def __init__(self, links, page, live, asset, data_dir: Path):
        self.links, self.data_dir = links, data_dir
        self.tokens: set[str] = set()
        self.host = ""
        self.lock = asyncio.Lock()
        self.door: Door | None = None
        self.process: asyncio.subprocess.Process | None = None
        self.tasks: list[asyncio.Task] = []
        self.job = None
        self.command: Callable[[], list[str]] | None = None  # Another program in the tests.
        self.named, self.found_here = named, found_here
        self.trouble = ""  # What is the matter with the address on this computer.

        self.app = only_shared(links, page, live, asset, self._is_open, lambda: self.host)

    async def _is_open(self, token: str) -> bool:
        return token in self.tokens

    def address(self, token: str) -> str | None:
        return f"https://{self.host}/s/{token}" if self.host and token in self.tokens else None

    async def add(self, token: str) -> None:
        async with self.lock:
            if not self.host:
                await self._start()
            self.tokens.add(token)

    async def again(self) -> None:
        """A new tunnel, and so a new address for every link that is open."""
        async with self.lock:
            tokens = set(self.tokens)
            await self._start()
            self.tokens = tokens

    async def _wait_for_name(self) -> None:
        end = asyncio.get_running_loop().time() + NAMED
        while asyncio.get_running_loop().time() < end:
            try:
                if await self.named(self.host):
                    break
            except (httpx2.HTTPError, ValueError):
                break  # It cannot be asked from here, which says nothing about the address.
            await asyncio.sleep(1)
        self.trouble = "" if await self.found_here(self.host) else HERE

    async def remove(self, token: str) -> None:
        async with self.lock:
            self.tokens.discard(token)
            if not self.tokens:
                await self._stop()

    async def close(self) -> None:
        async with self.lock:
            await self._stop()

    async def _start(self) -> None:
        await self._stop()
        command = self.command() if self.command else [program() or await asyncio.to_thread(fetch)]
        # An empty one of our own: with the settings of a tunnel the user runs, cloudflared would not give a temporary address, or serve theirs.
        empty = self.data_dir / "cloudflared-empty.yml"
        empty.write_text("# Empty on purpose, see server/public.py.\n{}\n", "utf-8")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("TUNNEL_", "NO_AUTOUPDATE"))}
        more = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        try:
            self.door = Door(self.app)
            await self.door.open()
            self.process = process = await asyncio.create_subprocess_exec(
                *leashed(
                    [
                        *command,
                        "tunnel",
                        "--config",
                        str(empty),
                        "--no-autoupdate",
                        "--url",
                        f"http://127.0.0.1:{self.door.port}",
                    ]
                ),
                stdin=subprocess.DEVNULL if sys.platform == "win32" else subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
                **more,
            )
            self.job = tied(process.pid)
            known: asyncio.Future[str] = asyncio.get_running_loop().create_future()
            self.tasks = [asyncio.create_task(self._read(process, known)), asyncio.create_task(self._watch())]
            self.host = (await asyncio.wait_for(known, WAIT)).removeprefix("https://")
            await self._wait_for_name()
        except BaseException as error:
            await self._stop()
            if isinstance(error, TimeoutError):
                raise NotOpen("Cloudflare gave no address in time. Try it again in a moment.") from error
            if isinstance(error, OSError):
                raise NotOpen(f"cloudflared could not be started: {error}") from error
            raise

    async def _read(self, process: asyncio.subprocess.Process, known: asyncio.Future[str]) -> None:
        """Reads to the end, or cloudflared would stop once nobody takes what it writes."""
        address, last = "", ""
        while line := await self._line(process):
            if not address and (found := ADDRESS.search(line)):
                address = found[0]
                asyncio.get_running_loop().call_later(
                    10, lambda found=address: known.done() or known.set_result(found)
                )  # If it says it in other words than below.
            if " ERR " in line:
                last = line.split(" ERR ", 1)[1].strip()[:300]
            if address and "Registered tunnel connection" in line and not known.done():
                known.set_result(address)
        await process.wait()
        if not known.done():
            known.set_exception(NotOpen("Cloudflare opened no tunnel" + (f": {last}" if last else ".")))
        elif self.process is process:  # It ended by itself, so the addresses are dead.
            log.warning(
                "The tunnel to Cloudflare ended. Shared links are not reachable from outside any more. %s", last
            )
            self.host = ""
            self.tokens.clear()

    @staticmethod
    async def _line(process: asyncio.subprocess.Process) -> str:
        try:
            return (await process.stderr.readline()).decode("utf-8", "replace")
        except ValueError:
            return "\n"  # Longer than the buffer.

    async def _watch(self) -> None:
        """Ends the tunnel once no link needs it, such as when their time is over."""
        while True:
            await asyncio.sleep(LOOK_AGAIN)
            if self.trouble and self.host and await self.found_here(self.host):
                self.trouble = ""
            for token in [*self.tokens]:
                try:
                    await self.links._there(token)
                except store.NotFound:
                    self.tokens.discard(token)
            if self.host and not self.tokens and not self.lock.locked():
                asyncio.create_task(self.close())
                return

    async def _stop(self) -> None:
        process, door, tasks, self.process, self.door, self.tasks, self.host = (
            self.process,
            self.door,
            self.tasks,
            None,
            None,
            [],
            "",
        )
        self.trouble = ""
        self.tokens.clear()
        if process and process.returncode is None:
            if process.stdin:
                process.stdin.close()
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if door:
            await door.close()


class Proxied:
    """The port for a reverse proxy of the user's own. Which links are open there is kept with them, so it stays after a restart."""

    def __init__(self, links, page, live, asset, config):
        self.links, self.config = links, config
        self.door: Door | None = None
        self.app = only_shared(links, page, live, asset, self._is_open, lambda: config.share_domain, config.share_https)

    async def _is_open(self, token: str) -> bool:
        return await self.links.db.run(
            lambda c: (
                c.execute("SELECT 1 FROM links WHERE token = ? AND proxied AND access = 'open'", (token,)).fetchone()
                is not None
            )
        )

    async def open(self, secured: Callable) -> None:
        """`secured` gives the certificate, for when the way from the proxy to here is HTTPS too."""
        if not self.config.share_address:
            return
        used = await asyncio.to_thread(secured, self.config) if self.config.share_proxy_https else None
        try:
            self.door = Door(self.app, self.config.share_port, self.config.share_host, used)
        except OSError as error:  # The rest works without it.
            log.error(
                "Shared links cannot be opened at %s: port %s could not be used (%s)",
                self.config.share_address,
                self.config.share_port,
                error,
            )
            return
        await self.door.open()

    async def close(self) -> None:
        if self.door:
            await self.door.close()
            self.door = None

    @property
    def address(self) -> str | None:
        return self.config.share_address if self.door else None
