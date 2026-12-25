"""HTTP API and static files."""

from __future__ import annotations

import json
import logging
import socket
import sys
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
import uvicorn
from sse_starlette import EventSourceResponse
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from . import store
from .agent import Agent, Busy
from .config import Config
from .db import Database
from .llm import LLMError, LMStudio
from .security import LocalOnly, content_security_policy

MAX_BODY = 64 * 1024 * 1024


async def body_of(request: Request) -> dict[str, Any]:
    raw = await request.body()
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        raise HTTPException(400, "The request is not valid JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object")
    return body


def text_of(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(400, f"{key} is required")
    return value


class Api:
    def __init__(self, config: Config):
        self.config = config
        self.db = Database(config.db_path)
        self.llm = LMStudio()
        self.agent = Agent(self.db, self.llm)

    # --- status and settings ----------------------------------------------

    async def status(self, request: Request) -> Response:
        settings = await self.db.run(store.get_settings)
        try:
            models = await self.llm.models(settings["lmstudio_url"])
            return JSONResponse({"connected": True, "models": models, "error": None})
        except LLMError as error:
            return JSONResponse({"connected": False, "models": [], "error": str(error)})

    async def get_settings(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(store.get_settings))

    async def patch_settings(self, request: Request) -> Response:
        body = await body_of(request)
        if "lmstudio_url" in body:
            url = str(body["lmstudio_url"]).strip().rstrip("/")
            if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
                raise HTTPException(400, "The LM Studio address must start with http:// or https://")
            body["lmstudio_url"] = url
        if body.get("ui_mode", "auto") not in ("auto", "always", "off"):
            raise HTTPException(400, "Unknown UI mode")
        if body.get("continue_mode", "auto") not in ("auto", "prefill", "instruction"):
            raise HTTPException(400, "Unknown Continue mode")
        return JSONResponse(await self.db.run(store.set_settings, body))

    # --- chats ------------------------------------------------------------

    async def list_chats(self, request: Request) -> Response:
        chats = await self.db.run(store.list_chats)
        return JSONResponse([{**c, "running": c["id"] in self.agent.runs} for c in chats])

    async def create_chat(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(store.create_chat, **await body_of(request)), status_code=201)

    async def get_chat(self, request: Request) -> Response:
        return JSONResponse(await self.agent.state(request.path_params["id"]))

    async def patch_chat(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        chat = await self.db.run(store.update_chat, chat_id, await body_of(request))
        await self.agent.publish_state(chat_id)
        return JSONResponse(chat)

    async def delete_chat(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        async with self.agent.locks[chat_id]:
            await self.agent.stop(chat_id)
            await self.db.run(store.delete_chat, chat_id)
        self.agent.publish(chat_id, {"type": "deleted"})
        return JSONResponse({"ok": True})

    async def events(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        await self.db.run(store.get_chat, chat_id)

        async def stream():
            async for event in self.agent.subscribe(chat_id):
                yield {"data": json.dumps(event, ensure_ascii=False)}

        return EventSourceResponse(stream(), ping=15)

    async def stop(self, request: Request) -> Response:
        return JSONResponse({"stopped": await self.agent.stop(request.path_params["id"])})

    async def send(self, request: Request) -> Response:
        """Add a user message below parent_id (default: the current end) and start a reply."""
        chat_id, body = request.path_params["id"], await body_of(request)
        text = text_of(body, "text")
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c):
                chat = store.get_chat(c, chat_id)
                parent = body["parent_id"] if "parent_id" in body else chat["active_leaf_id"]
                user = store.add_message(c, chat_id, parent, "user", [{"type": "text", "text": text}])
                store.auto_title(c, chat_id, text)
                return store.add_message(c, chat_id, user["id"], "assistant", [], status="streaming")

            return await self._begin(await self.db.run(work))

    async def _begin(self, message: dict[str, Any], resume: bool = False) -> Response:
        self.agent.start(message, resume=resume)
        await self.agent.publish_state(message["chat_id"])
        return JSONResponse({"chat_id": message["chat_id"], "message_id": message["id"]}, status_code=202)

    # --- messages ---------------------------------------------------------

    async def _chat_of(self, message_id: str) -> str:
        return (await self.db.run(store.get_message, message_id))["chat_id"]

    async def regenerate(self, request: Request) -> Response:
        """A new version of a reply, or a new reply to a user message."""
        message_id, body = request.path_params["id"], await body_of(request)
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c):
                message = store.get_message(c, message_id)
                parent = message["parent_id"] if message["role"] == "assistant" else message["id"]
                return store.add_message(c, chat_id, parent, "assistant", [], status="streaming", model=body.get("model"))

            return await self._begin(await self.db.run(work))

    async def edit(self, request: Request) -> Response:
        message_id, body = request.path_params["id"], await body_of(request)
        texts, regenerate = body.get("texts"), bool(body.get("regenerate"))
        if not isinstance(texts, dict):
            raise HTTPException(400, "texts is required")
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c):
                message = store.get_message(c, message_id)
                parts = store.edit_texts(message, texts)
                if not regenerate:
                    # Undoing an earlier Continue would silently drop this edit.
                    store.update_message(c, message_id, parts=parts, undo=None)
                    return None
                if message["role"] != "user":
                    raise store.Invalid("Only your own messages can be saved and regenerated")
                user = store.add_message(c, chat_id, message["parent_id"], "user", parts)
                return store.add_message(c, chat_id, user["id"], "assistant", [], status="streaming")

            reply = await self.db.run(work)
            if reply:
                return await self._begin(reply)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def resume(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            message = await self.db.run(store.get_message, message_id)
            if message["role"] != "assistant":
                raise store.Invalid("Only a reply can be continued")

            def work(c):
                if c.execute("SELECT 1 FROM messages WHERE parent_id = ?", (message_id,)).fetchone():
                    raise store.Invalid("Only the last reply can be continued")
                store.update_message(c, message_id, status="streaming", error=None)
                store.set_active_leaf(c, chat_id, message_id)
                store.touch_chat(c, chat_id)

            await self.db.run(work)
            return await self._begin(message, resume=True)

    async def undo_continue(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c):
                undo = store.get_message(c, message_id)["undo"]
                if not undo:
                    raise store.Invalid("There is nothing to undo")
                store.update_message(c, message_id, **undo, undo=None)

            await self.db.run(work)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def activate(self, request: Request) -> Response:
        chat_id = await self.db.run(store.activate, request.path_params["id"])
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def branch(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(store.branch_chat, request.path_params["id"]), status_code=201)

    async def delete_message(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            await self.db.run(store.delete_message, message_id)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    # --- static files -----------------------------------------------------

    async def index(self, request: Request) -> Response:
        page = self.config.web_dir / "index.html"
        if not page.exists():
            return HTMLResponse("<h1>The web build is missing</h1><p>Run <code>pnpm build</code> in web/.</p>", 500)
        settings = await self.db.run(store.get_settings)
        return FileResponse(page, headers={
            "Content-Security-Policy": content_security_policy(settings["load_remote_images"]),
            "Cache-Control": "no-cache",
        })

    async def asset(self, request: Request) -> Response:
        root = self.config.web_dir.resolve()
        path: Path = (root / request.path_params["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(404, "Not found")
        cache = "public, max-age=31536000, immutable" if "assets" in path.relative_to(root).parts else "no-cache"
        return FileResponse(path, headers={"Cache-Control": cache})

    def routes(self) -> list[Route]:
        return [
            Route("/", self.index),
            Route("/api/status", self.status),
            Route("/api/settings", self.get_settings),
            Route("/api/settings", self.patch_settings, methods=["PATCH"]),
            Route("/api/chats", self.list_chats),
            Route("/api/chats", self.create_chat, methods=["POST"]),
            Route("/api/chats/{id}", self.get_chat),
            Route("/api/chats/{id}", self.patch_chat, methods=["PATCH"]),
            Route("/api/chats/{id}", self.delete_chat, methods=["DELETE"]),
            Route("/api/chats/{id}/events", self.events),
            Route("/api/chats/{id}/send", self.send, methods=["POST"]),
            Route("/api/chats/{id}/stop", self.stop, methods=["POST"]),
            Route("/api/messages/{id}", self.edit, methods=["PATCH"]),
            Route("/api/messages/{id}", self.delete_message, methods=["DELETE"]),
            Route("/api/messages/{id}/regenerate", self.regenerate, methods=["POST"]),
            Route("/api/messages/{id}/continue", self.resume, methods=["POST"]),
            Route("/api/messages/{id}/undo-continue", self.undo_continue, methods=["POST"]),
            Route("/api/messages/{id}/activate", self.activate, methods=["POST"]),
            Route("/api/messages/{id}/branch", self.branch, methods=["POST"]),
            Route("/{path:path}", self.asset),
        ]


def create_app(config: Config) -> Starlette:
    api = Api(config)

    @asynccontextmanager
    async def lifespan(app: Starlette):
        await api.db.open()
        await api.db.run(store.mark_interrupted)
        try:
            yield
        finally:
            await api.agent.shutdown()
            await api.llm.close()
            await api.db.close()

    def failure(status: int):
        async def handle(request: Request, error: Exception) -> Response:
            return JSONResponse({"error": str(error)}, status_code=status)
        return handle

    async def http_error(request: Request, error: HTTPException) -> Response:
        return JSONResponse({"error": error.detail}, status_code=error.status_code)

    app = Starlette(
        routes=api.routes(),
        middleware=[Middleware(LocalOnly, port=config.port)],
        exception_handlers={
            store.NotFound: failure(404), store.Invalid: failure(400), Busy: failure(409), HTTPException: http_error,
        },
        lifespan=lifespan,
        max_body_size=MAX_BODY,
    )
    app.state.api = api
    return app


def already_running(url: str) -> bool:
    try:
        return httpx2.get(f"{url}/api/settings", timeout=2, trust_env=False).status_code == 200
    except httpx2.HTTPError:
        return False


class Server(uvicorn.Server):
    """Opens the browser once the server is really listening."""

    open_url: str | None = None

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets)
        if self.started and self.open_url:
            webbrowser.open(self.open_url)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    config = Config()
    url = f"http://{config.host}:{config.port}"
    open_browser = "--open" in sys.argv[1:]
    with socket.socket() as probe:
        taken = probe.connect_ex((config.host, config.port)) == 0
    if taken:
        if already_running(url):
            print(f"CalHarness is already running at {url}")
            if open_browser:
                webbrowser.open(url)
            return
        sys.exit(f"Port {config.port} is used by another program. Set CALHARNESS_PORT to a free port and try again.")
    print(f"CalHarness: {url}   (close this window or press Ctrl+C to stop)", flush=True)
    server = Server(uvicorn.Config(
        create_app(config), host=config.host, port=config.port,
        log_level="warning", timeout_graceful_shutdown=2, server_header=False,
    ))
    server.open_url = url if open_browser else None
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    sys.exit(0 if server.started else 1)
