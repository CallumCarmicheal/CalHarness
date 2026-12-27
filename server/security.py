"""Keeps other web pages away from a server that can start programs."""

from __future__ import annotations

import secrets

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


def content_security_policy(remote_images: bool) -> str:
    images = "'self' data: blob:" + (" https: http:" if remote_images else "")
    return "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # OpenUI components set inline styles.
        f"img-src {images}",
        "font-src 'self' data:",
        "connect-src 'self'",
        "frame-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ])


# For what the model wrote itself. Without an origin it cannot reach the chats, and it may load nothing, from here or elsewhere. That it cannot
# be led to another address, with something of the chat in it, is up to the policy of the page around it: frames may only show this app.
LIVE = "; ".join([
    "sandbox allow-scripts", "default-src 'none'", "script-src 'unsafe-inline'", "style-src 'unsafe-inline'", "img-src data: blob:", "font-src data:",
    "media-src data: blob:", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'self'",
])


class LocalOnly:
    """Checks Host on every request, and Origin and content type on every state change."""

    def __init__(self, app: ASGIApp, port: int):
        self.app = app
        self.run = secrets.token_hex(6)  # A page that sees another one was loaded before a restart.
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _problem(self, method: str, headers: Headers, outside: str = "") -> tuple[int, str] | None:
        """`outside` is set by the listener for the user's own tunnel, and by nothing a request says. See public.py."""
        host = headers.get("host", "").lower()
        if host not in ({outside} if outside else self.hosts):
            return 421, "Unexpected Host header"
        if not outside and ("cf-connecting-ip" in headers or "cf-ray" in headers):  # A tunnel that leads to the wrong port would open everything without signing in.
            return 421, "This port is only for this computer. Set CALHARNESS_OUTSIDE in the .env file and lead your tunnel to the port it names."
        if headers.get("sec-fetch-site") == "cross-site" and headers.get("sec-fetch-mode") != "navigate":
            return 403, "Cross-site request refused"
        if method not in ("GET", "HEAD"):
            if headers.get("origin", "").lower() != f"{'https' if outside else 'http'}://{host}":
                return 403, "Cross-origin request refused"
            if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return 415, "Send application/json"
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        problem = self._problem(scope["method"], Headers(scope=scope), scope.get("calharness.outside", ""))
        if problem:
            await JSONResponse({"error": problem[1]}, status_code=problem[0])(scope, receive, send)
            return

        async def guarded(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-CalHarness-Run"] = self.run
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            await send(message)

        await self.app(scope, receive, guarded)
