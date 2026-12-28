"""Keeps other web pages away from a server that can start programs."""

from __future__ import annotations

import re
import secrets

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send


def content_security_policy(remote_images: bool) -> str:
    images = "'self' data: blob:" + (" https: http:" if remote_images else "")
    return "; ".join(
        [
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
        ]
    )


# For what the model wrote itself. Without an origin it cannot reach the chats, and it may load nothing, from here or elsewhere. That it cannot
# be led to another address, with something of the chat in it, is up to the policy of the page around it: frames may only show this app.
LIVE = "; ".join(
    [
        "sandbox allow-scripts",
        "default-src 'none'",
        "script-src 'unsafe-inline'",
        "style-src 'unsafe-inline'",
        "img-src data: blob:",
        "font-src data:",
        "media-src data: blob:",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'self'",
    ]
)


def secure(headers: MutableHeaders) -> None:
    """Cookies that were given over HTTPS are only sent over HTTPS."""
    given = headers.getlist("set-cookie")
    if given:
        del headers["set-cookie"]
        for cookie in given:
            headers.append("set-cookie", cookie if "secure" in cookie.lower().split("; ") else f"{cookie}; Secure")


class OwnPages:
    """Only pages of CalHarness itself can use it: checks Origin and content type on every state change.
    The name it was called by does not matter: this computer, its network, or a tunnel or proxy. Nobody gets in without a session, and browsers send
    its cookie only to the name that it was given for, so a foreign name that leads here (DNS rebinding) brings none."""

    def __init__(self, app: ASGIApp):
        self.app = app
        self.run = secrets.token_hex(6)  # A page that sees another one was loaded before a restart.

    @staticmethod
    def _problem(method: str, headers: Headers) -> tuple[int, str] | None:
        host = headers.get("host", "").lower()
        if headers.get("sec-fetch-site") == "cross-site" and headers.get("sec-fetch-mode") != "navigate":
            return 403, "Cross-site request refused"
        if method not in ("GET", "HEAD"):
            if headers.get("origin", "").lower() not in (
                f"http://{host}",
                f"https://{host}",
            ):  # Which of the two only a proxy in front of it knows.
                return (
                    403,
                    f"This page is at {headers.get('origin') or 'an unknown address'}, but the request was for {host or 'none'}. A proxy in front of CalHarness has to pass on the Host header.",
                )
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
        problem = self._problem(scope["method"], Headers(scope=scope))
        if problem:
            await JSONResponse({"error": problem[1]}, status_code=problem[0])(scope, receive, send)
            return

        origin = Headers(scope=scope).get("origin", "").lower()
        # At this computer's own address the same browser also comes over HTTP, where it would not replace a cookie that is `Secure`.
        over_https = origin.startswith("https://") and not re.match(r"https://(127\.0\.0\.1|localhost)(:|$)", origin)

        async def guarded(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                if over_https:
                    secure(headers)
                headers["X-CalHarness-Run"] = self.run
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            await send(message)

        await self.app(scope, receive, guarded)


class ToHttps:
    """With HTTPS, whoever comes over plain HTTP from the network is sent there. This computer still gets in, and so does a tunnel that runs on it.
    What counts is the address of ours that was reached, not what the request says about itself."""

    def __init__(self, app: ASGIApp, port: int):
        self.app, self.port = app, port

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        reached = (scope.get("server") or ("",))[0]
        if (
            scope["type"] != "http"
            or scope["scheme"] == "https"
            or reached.startswith("127.")
            or scope["path"] == CERTIFICATE
        ):
            return await self.app(scope, receive, send)
        host = Headers(scope=scope).get("host", "")
        name = host.rsplit(":", 1)[0] if re.fullmatch(r"[\w.-]+(:\d+)?", host) else reached
        query = f"?{scope['query_string'].decode('latin-1')}" if scope["query_string"] else ""
        await RedirectResponse(
            f"https://{name}:{self.port}{scope['raw_path'].decode('latin-1').split('?')[0]}{query}", 307
        )(scope, receive, send)
        return None


CERTIFICATE = "/calharness.crt"
