"""HTTP API and static files."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import html
import json
import logging
import os
import re
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from collections import Counter
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import uvicorn
from sse_starlette import EventSourceResponse
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from . import (
    attachments,
    background_agents,
    background_commands,
    certificate,
    chat_tools,
    compress,
    context,
    efforts,
    files,
    gallery,
    goals,
    invites,
    judge,
    language,
    library,
    library_tags,
    links,
    lmstudio_chat,
    mcp_config,
    media,
    memories,
    memories_api,
    models,
    outbox,
    plan,
    plan_first,
    project,
    public,
    rewriting,
    running,
    seen,
    store,
    tags,
    tasks,
    temporary,
    text_desk,
    transfer,
    undo,
    updates,
    usage,
    users,
    variables,
    visits,
    web_search,
    whole,
    workspaces,
)
from .agent import Agent, Busy
from .cards import Cards, TooMuch
from .config import DEFAULT_SETTINGS, NAME, ROOT, USER_LEVEL, Config, about_start, listening
from .db import Database, unsaved
from .describing import Describer
from .hardware import currency
from .images import Refused, find_image
from .library_api import LibraryApi
from .llm import LLM, SAMPLING_KEYS, LLMError
from .mcp_config import ConfigError
from .monitor import KEPT_ROWS, Monitor
from .pages import NoReply, Pages
from .picture_prompts import PicturePrompts
from .plugins import PICTURE_LIMIT, PluginError, Plugins
from .plugins import TOOLS as PLUGIN_TOOLS
from .prompt import no_images
from .search import search
from .security import CERTIFICATE, LIVE, OwnPages, ToHttps, content_security_policy
from .sources import Sources
from .starter import AGAIN
from .texts import HOW, changes, joined, plain
from .tools import ToolError, size
from .version import about

MAX_BODY = 64 * 1024 * 1024
MAX_IMPORT = 64_000_000  # Of a chat with its pictures. Administrators can go beyond.
MAX_FORM_STATE = 256 * 1024
HIDDEN = ("lmstudio_token", "judge_key")  # The page only learns whether they are set.
PRIVATE = (
    "web_searxng",
    "judge_url",
    "judge_rules",
    "image_folders",
    "model_rules",
    "setting_access",
)  # Only for administrators.
CHOICES = {
    "load_by": ("admins", "everyone"),
    "update_channel": updates.CHANNELS,
    "library_shared": ("ask", "allow", "never"),
    "ui_mode": ("auto", "always", "off"),
    "openui_prompt": ("compact", "full"),
    "send_thoughts": ("all", "reply", "none"),
    "continue_mode": ("auto", "prefill", "instruction"),
    "during_reply": ("step", "after"),
    "approval": ("ask", "auto", "plan"),
    "goal_check": ("model", "checked", "always"),
}
CAPABILITIES = (
    "vision",
    "context_length",
    "efforts",
)  # Of a model, where the model server does not tell them or is wrong.
CONTEXT = (256, 10_000_000)
INSTALL = (  # With the cookie, as the title is only told to who is signed in.
    '<link rel="manifest" href="/app.webmanifest" crossorigin="use-credentials" />'
    '<link rel="apple-touch-icon" href="/icon-full.png" />'
)
SAMPLING_RANGES = {
    "temperature": (0, 2),
    "top_p": (0, 1),
    "repeat_penalty": (0, 2),
    "presence_penalty": (-2, 2),
    "frequency_penalty": (-2, 2),
    "top_k": (0, 1000),
    "max_tokens": (1, 1_000_000),
    "seed": (0, 2**31 - 1),
}
WHOLE = {"top_k", "max_tokens", "seed"}
SAMPLING_TYPES = {"stop": (str, list)}  # The others are numbers.
RANGES = {
    "max_steps": (1, 200),
    "agent_steps": (1, 1000),
    "agents_at_once": (1, 8),
    "goal_turns": (0, 1000),
    "goal_minutes": (0, 10_080),
    "tool_timeout": (1, 3600),
    "tool_result_limit": (1000, 1_000_000),
    "attach_limit": (attachments.START, attachments.TEXT_LIMIT),
    "summary_tokens": (500, 32_000),
    "summary_min": (0, 100_000),
    "monitor_seconds": (1, 10),
    "compact_at": (30, 95),
    "memory_budget": (100, 20_000),
    "answer_limit": (0, 86_400),
    "undo_mb": (1, 1000),
    "library_idle": (1, 1440),
    "library_size_yellow": (1, 100_000),
    "library_size_red": (1, 100_000),
    "library_token_yellow": (1000, 1_000_000_000),
    "library_token_red": (1000, 1_000_000_000),
    "compress_after": (1, 8760),
    "compress_quality": (60, 100),
}


def may_open(who: users.Who, access: Any, body: dict[str, Any]) -> None:
    """What a chat may do on this computer is only for those to change who may use it. Its owner may be the next one to write in it."""
    own = body.get("overrides") if isinstance(body.get("overrides"), dict) else {}
    if (access or "servers" in body or own.keys() & {"approval", "tool_policy"}) and not who.computer:
        raise users.Forbidden(
            "You may not use the files of this computer. The person who runs CalHarness can allow it."
        )


async def body_of(request: Request) -> dict[str, Any]:
    raw = await request.body()
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        raise HTTPException(400, "The request is not valid JSON") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "Expected a JSON object")
    return body


def check_settings(values: dict[str, Any]) -> None:
    """The rules for general settings and for those of a chat."""
    for key in ("language", "language_2"):
        if isinstance(name := values.get(key), str) and name.strip() and not language.NAME.fullmatch(name.strip()):
            raise HTTPException(400, "A language is a name of up to 40 letters, such as Welsh")
    if (effort := values.get("reasoning_effort")) and not (isinstance(effort, str) and efforts.LEVEL.fullmatch(effort)):
        raise HTTPException(400, "reasoning_effort is a level such as high, in small letters")
    for key, allowed in CHOICES.items():
        if key in values and values[key] not in allowed:
            raise HTTPException(400, f"{key} must be one of: {', '.join(allowed)}")
    for key, (low, high) in RANGES.items():
        if key in values and (type(values[key]) is not int or not low <= values[key] <= high):
            raise HTTPException(400, f"{key} must be a whole number from {low} to {high}")


def check_sampling(values: Any) -> None:
    for key, (low, high) in SAMPLING_RANGES.items() if isinstance(values, dict) else ():
        value = values.get(key, low)
        if type(value) not in ((int,) if key in WHOLE else (int, float)) or not low <= value <= high:
            raise HTTPException(400, f"{key} must be a {'whole ' if key in WHOLE else ''}number from {low} to {high}")


def check_chat(body: dict[str, Any]) -> dict[str, Any]:
    if body.get("ui_mode") not in (None, *CHOICES["ui_mode"]):
        raise HTTPException(400, "Unknown UI mode")
    check_sampling(body.get("sampling"))
    if isinstance(own := body.get("overrides"), dict):
        if "plugins" in own:
            raise HTTPException(400, "Plugins are changed on their own")
        check_settings({k: v for k, v in own.items() if v is not None})
    return body


def own_ways(body: dict[str, Any]) -> list[str]:
    """The settings that a chat is given for itself. Taking one away is always fine."""
    own = body.get("overrides") if isinstance(body.get("overrides"), dict) else {}
    return [
        k
        for k, v in {**own, **{k: body.get(k) for k in ("system_prompt", "ui_mode", "sampling")}}.items()
        if v not in (None, {})
    ]


def _row_and_said(body: dict[str, Any]) -> tuple[str, str]:
    """What goes along with a button of a card or page of a plugin."""
    row, said = body.get("row", ""), body.get("said", "")
    if not isinstance(row, str) or not isinstance(said, str) or len(said) > attachments.TEXT_LIMIT:
        raise HTTPException(400, "The text is too long")
    return row, said


def text_of(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(400, f"{key} is required")
    return value


class Api:
    def __init__(self, config: Config):
        self.config, self.started = config, time.time()
        self.db = Database(config.db_path)
        self.llm = LLM()
        self.sources = Sources(self.db, config)
        self.agent = Agent(self.db, self.llm, self.sources, config.media_dir)
        self.describer = Describer(self.agent, config.library_dir, config.media_dir)
        self.llm.before, self.llm.after = self.describer.give_way, self.describer.touch
        self.outbox = outbox.Outbox(
            self.agent,
            lambda c, chat_id, text, files, user: self._compose(
                c, chat_id, text, files, store.get_chat(c, chat_id)["active_leaf_id"], user=user
            ),
        )
        self.background_agents = background_agents.BackgroundAgents(self.agent, self.outbox)
        self.commands = background_commands.BackgroundCommands(self.agent, self.background_agents.watch)
        self.agent.commands = self.sources.builtin[files.ID].commands = self.commands
        self.sources.builtin[chat_tools.ID] = chat_tools.ChatTools(self.agent, self.outbox, self.background_agents)
        self.agent.queue_of, self.agent.after_reply = outbox.shown, self.after_reply
        self.agent.said_meanwhile = self.outbox.give
        self.goals = self.agent.goals = goals.Goals(self.agent)
        self.rewriter = rewriting.Rewriter(self.agent)
        home, lms = config.lm_home, "lms.exe" if sys.platform == "win32" else "lms"
        self.monitor = self.llm.monitor = Monitor(
            home and home / "server-logs", home and home / "bin" / lms, self._loaded_models
        )
        self.updates = updates.Updates(config, lambda: self.db.run(store.get_settings))
        self._restarting: asyncio.Task | None = None  # Waits for the last picture.
        self.plugins = Plugins(self.db, config, self.agent.publish_state)
        self.cards = Cards(
            self.plugins, lambda chat, system, text: self.agent.background.beside(chat, system, text), MAX_FORM_STATE
        )
        self.pages = Pages(self.cards)
        self.plugins.texts = self.sources.texts
        self.monitor.home, self.monitor.plugins, self.monitor.llm = home, self.plugins.monitors, self.llm
        self.agent.plugin_prompts = self.plugins.prompts
        self.plugins.sources = self.sources.builtin
        self.plugins.review, self.plugins.finished = self._review, self.outbox.go_on
        self.prompts = PicturePrompts(self.db, config.media_dir)
        self.compressor = compress.Compressor(
            self.db, config.media_dir, lambda: time.monotonic() - self.describer.last, lambda: bool(self.agent.runs)
        )
        self.updating: set[asyncio.Task] = set()  # Fetches a new version after the setting for it was turned on.
        self.deleting: set[asyncio.Task] = set()  # What waits for the end of a reply.
        self.tasks = tasks.Tasks(self.db, self.agent, self.describer, self.plugins, body_of)
        self.library = LibraryApi(self.db, config, body_of, self.tidy, self.describer)
        self.library.changed = self._tell_chats
        self.library.in_use = self._pictures_in_use
        self.sources.builtin["library"].forget = self.library.forget
        self.workspaces = workspaces.WorkspacesApi(self.db, body_of, self._delete_chat, config.library_dir, self.tidy)
        self.memories = memories_api.MemoriesApi(self.agent, body_of)
        self.models = models.Models(self.agent, body_of)
        self.users = users.Users(
            self.db, body_of, config.port, {"media": config.media_dir, "library": config.library_dir}, config.auto_login
        )
        self.outbox.who = lambda id: self.users.who(id or users.FIRST)
        self.sources.visible = self.pictures_for
        self.secured: certificate.Used | None = None  # With HTTPS. Set at the start.
        self.links = links.Links(
            self.db,
            config,
            self.users,
            body_of,
            self.pictures_for,
            self.folders_of,
            self.scrubber,
            self.tidy,
            self.llm.called,
        )
        self.links.public = self.public = public.Public(self.links, self.index, self.live, self.asset, config.data_dir)
        self.links.proxied = self.proxied = public.Proxied(self.links, self.index, self.live, self.asset, config)
        self.uploads: dict[
            str, set[str]
        ] = {}  # The pictures each user brought since the app started. They may not be in a message yet.
        self.seen: dict[tuple[str, str], tuple[float, str]] = {}
        self.drafts: Counter[str] = Counter()  # Images that were added to a message which is not sent yet.

    # --- files nothing uses any more --------------------------------------

    @asynccontextmanager
    async def tidy(
        self,
        chat_id: str | None = None,
        names: set[str] = frozenset(),
        leaves_nothing: bool = False,
        files_stay: bool = False,
    ):
        """Whatever is taken out of this chat meanwhile, its images are deleted too, unless something else uses them.
        The name of a file comes from its content, so a fork or a second message with the same image shares it."""
        before = await self.db.run(media.names_of_chat, chat_id) if chat_id else set()
        saved = bool(chat_id) and not await self.db.is_unsaved(chat_id)
        files = await self.db.run(library.ids_of_chat, chat_id) if saved and not files_stay else set()
        yield
        started = time.time()
        names = before | names
        if files and (await self.db.run(store.get_settings))["delete_unused_files"]:
            await self._forget_files(files)
        # Nothing of a chat that is not saved may stay behind.
        if not names or not (leaves_nothing or (await self.db.run(store.get_settings))["delete_unused_files"]):
            return
        await asyncio.to_thread(media.remove, self.config.media_dir, names - await self._pictures_in_use(), started)

    async def _pictures_in_use(self) -> set[str]:
        used = set().union(*await self.db.run_both(media.names_in_use))
        used |= media.names_in(json.dumps([run.parts for run in self.agent.runs.values()]))
        return used | {name for name, count in self.drafts.items() if count > 0}

    async def finish_deleting(self) -> None:
        """The files of what was in the list of deleted items, which migration 052 took out of the database."""
        rows = await self.db.run(lambda c: [tuple(r) for r in c.execute("SELECT version, media FROM library_gone")])
        if rows:
            await self.library.forget([v for v, _ in rows if v], {m for _, m in rows if m})
            await self.db.run(lambda c: c.execute("DELETE FROM library_gone").rowcount)

    async def _forget_files(self, ids: set[str]) -> None:
        """Files in the Library that came with a message which is gone now, unless the user or the model did something with them."""
        await asyncio.to_thread(
            library.clean_up,
            self.config.library_dir,
            await self.db.run(lambda c: library.remove(c, library.unwanted(c, ids))),
        )

    # --- status and settings ----------------------------------------------

    async def status(self, request: Request) -> Response:
        settings = await self.db.run(store.get_settings)
        try:
            models = await self.agent.list_models(settings)
            names = {
                id: n for id in {*self.llm.keys, *self.llm.rules} if (n := self.llm.rule(id).get("name"))
            }  # Also of models that a chat used once.
            return JSONResponse(
                {
                    "connected": True,
                    "models": models,
                    "names": names,
                    "error": None,
                    "currency": currency(),
                    "loading": self.models.loading,
                    "server": self.llm.about(),
                    "told": self.monitor.told(),
                }
            )
        except LLMError as error:
            # Only administrators can do something about it, and only they learn the address.
            told = (
                f"{error} The address is {settings['lmstudio_url']}."
                if users.current().admin
                else "The model server is not connected. An administrator has to look at it."
            )
            return JSONResponse({"connected": False, "models": [], "error": told, "currency": currency()})

    async def list_variables(self, request: Request) -> Response:
        """What can stand in a system prompt, with the values for this chat, or for one that starts now."""
        id = request.query_params.get("chat")
        chat = await self.db.run(store.get_chat, id) if id else None
        me = users.current().id  # The database is another thread.
        model = (
            (chat or {}).get("model")
            or (await self.db.run(lambda c: store.settings_for(c, id) if id else store.get_settings(c, me)))[
                "default_model"
            ]
            or next((m["id"] for m in self.agent.models.values() if m["loaded"]), "")
        )
        return JSONResponse(variables.listed(chat, model))

    async def about(self, request: Request) -> Response:
        return JSONResponse(
            {
                **await asyncio.to_thread(about),
                "data": str(self.config.data_dir),
                "started": self.started,
                "can_restart": users.current().admin and callable(getattr(request.app.state, "restart", None)),
            }
        )

    async def certificate(self, request: Request) -> Response:
        """Of the authority a device has to trust, see certificate.py. Everyone who connects is shown it, so it is no secret. The key is one, and stays here."""
        if not self.secured or not self.secured.authority:
            raise HTTPException(404, "Not found")
        return FileResponse(
            self.secured.authority,
            media_type="application/x-x509-ca-cert",
            filename="calharness.crt",
            headers={"Cache-Control": "no-store"},
        )

    async def https(self, request: Request) -> Response:
        u = self.secured
        at = (
            [socket.gethostname().lower(), *in_network(self.config.https_host), *self.config.https_names]
            if self.config.https_host != "127.0.0.1"
            else ["localhost"]
        )
        return JSONResponse(
            {
                "on": bool(u),
                "network": self.config.reached != "127.0.0.1",
                "own": bool(u and not u.authority),
                "fingerprint": u.fingerprint if u else "",
                "addresses": [f"https://{a}:{self.config.https_port}" for a in dict.fromkeys(at)] if u else [],
            }
        )

    async def updates_shown(self, request: Request) -> Response:
        return JSONResponse(self.updates.shown())

    async def updates_look(self, request: Request) -> Response:
        """Everyone may look. Only administrators are told without asking, and only they can do something about it."""
        await self.updates.look()
        if users.current().admin:
            await self.updates.by_itself()
        return JSONResponse(self.updates.shown())

    async def updates_answer(self, request: Request) -> Response:
        self.updates.answer((await body_of(request)).get("answer"))
        return JSONResponse(self.updates.shown())

    async def update(self, request: Request) -> Response:
        """Fetches the new version, and then restarts as `restart` does. The starter puts it in place."""
        version = text_of(await body_of(request), "version")
        await self.updates.fetch(version)
        return await self._again(request, lambda: self.updates.go(version))

    async def restart(self, request: Request) -> Response:
        """Starts the server again with the code as it is now. The starter does it, see starter.py."""
        return await self._again(request, lambda: None)

    async def _again(self, request: Request, first: Callable[[], None]) -> Response:
        """`first` is called once it is certain."""
        again = getattr(request.app.state, "restart", None)
        if not callable(again):
            raise store.Invalid("CalHarness was not started in a way that lets it restart itself.")
        body = await request.json()
        if body.get("wait") is True:  # For the pictures only. Those that are begun meanwhile count too.
            first()
            if not self._restarting:
                self._restarting = asyncio.create_task(self._restart_later(again))
            return JSONResponse({"waiting": len(self.plugins.jobs)}, status_code=202)
        with unsaved():
            temporary_chats = len(await self.db.run(temporary.all_ids))
        lost = {"replies": len(self.agent.runs), "jobs": len(self.plugins.jobs), "temporary": temporary_chats}
        if any(lost.values()) and body.get("force") is not True:
            return JSONResponse({"lost": lost}, status_code=200)
        first()
        # Not before this answer is out.
        return JSONResponse({"restarting": True}, status_code=202, background=BackgroundTask(again))

    async def _restart_later(self, again: Callable[[], Any]) -> None:
        while self.plugins.jobs:
            await asyncio.wait(list(self.plugins.jobs))
        again()

    async def _loaded_models(self) -> list[dict[str, Any]]:
        try:
            return await self.agent.list_models(await self.db.run(store.get_settings), every=True)
        except LLMError:
            return []

    async def monitor_events(self, request: Request) -> Response:
        who = users.current()

        async def stream():
            async for event in self.monitor.subscribe():
                if not self.users.still(who):
                    return
                yield {"data": json.dumps(event, ensure_ascii=False)}

        return EventSourceResponse(stream(), ping=15)

    async def _settings_of(self, who: users.Who) -> dict[str, Any]:
        """As the page of this user gets them. `fixed`: what they cannot change. `usual`: what counts for everyone, where they have something else and are not alone here."""

        def read(c):
            general = store.get_settings(c)
            return general, store.get_settings(c, who.id), store.fixed_for(c, who.id, general)

        general, settings, fixed = await self.db.run(read)
        if who.id != users.FIRST and (own := self.users.rows[who.id]["appearance"]):
            settings["appearance"] = json.loads(own)
        settings |= {
            "fixed": fixed,
            "usual": {k: general[k] for k in USER_LEVEL if general[k] != settings[k] and k not in fixed}
            if len(self.users.rows) > 1
            else {},
        }
        if who.admin:
            return {**settings, **{k: mcp_config.MASK if settings[k] else "" for k in HIDDEN}}
        # Nothing about the computer of someone else. What is hidden does not show in the page, which still works by it, so only its text stays here.
        loads = {} if settings["load_by"] == "everyone" else {"load_options": {}}
        return {
            **settings,
            **loads,
            **{
                k: DEFAULT_SETTINGS[k]
                for k in (*HIDDEN, *PRIVATE, *(["system_prompt"] if fixed.get("system_prompt") == "hidden" else []))
            },
            "lmstudio_url": "",
        }

    async def get_settings(self, request: Request) -> Response:
        return JSONResponse(await self._settings_of(users.current()))

    async def _checked(self, body: dict[str, Any]) -> dict[str, Any]:
        """Settings that were sent, with what is wrong refused."""
        if "lmstudio_url" in body:
            url = str(body["lmstudio_url"]).strip().rstrip("/")
            if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
                raise HTTPException(400, "The address of the model server must start with http:// or https://")
            body["lmstudio_url"] = url
        if type(price := body.get("energy_price")) is int:
            body["energy_price"] = price = float(price)
        if isinstance(price, float) and not 0 <= price <= 1000:
            raise HTTPException(400, "The price must be from 0 to 1,000")
        if not re.fullmatch(r"([A-Z]{3})?", str(body.get("energy_currency", ""))):
            raise HTTPException(400, "A currency is three letters, such as EUR")
        for key in ("title", "public_title"):
            if isinstance(name := body.get(key), str):
                body[key] = name = " ".join(name.split()) or NAME
                if len(name) > 80:
                    raise HTTPException(400, "A title has at most 80 characters")
        check_settings(body)
        for key, value in (body.get("sampling") or {}).items() if isinstance(body.get("sampling"), dict) else ():
            if (
                key not in SAMPLING_KEYS
                or isinstance(value, bool)
                or not isinstance(value, SAMPLING_TYPES.get(key, (int, float)))
            ):
                raise HTTPException(400, f"Not a value for sampling: {key}")
        check_sampling(body.get("sampling"))
        if isinstance(folders := body.get("image_folders"), list):
            for folder in folders:
                if not isinstance(folder, str) or not os.path.isabs(folder):
                    raise HTTPException(400, f"An image folder must be a full path: {folder}")
        if isinstance(limits := body.get("answer_limits"), dict) and not all(
            type(v) is int and 0 <= v <= 86_400 for v in limits.values()
        ):
            raise HTTPException(400, "The time to answer must be a whole number of seconds up to one day")
        if len(json.dumps(body.get("appearance"))) > 200_000:
            raise HTTPException(400, "The appearance settings are too large")
        for key in HIDDEN:
            if body.get(key) == mcp_config.MASK:
                del body[key]  # Left as it was.
        if url := str(body.get("judge_url", "")).strip():
            if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
                raise HTTPException(400, "The address for auto-approve must start with http:// or https://")
            body["judge_url"] = url
            before = (await self.db.run(store.get_settings))["judge_url"]
            if before and urlsplit(before).netloc != urlsplit(url).netloc and "judge_key" not in body:
                body["judge_key"] = ""  # A key is only for the server it was given for.
        if isinstance(engines := body.get("web_engines"), list) and not all(
            e in web_search.ENGINES and e != "searxng" for e in engines
        ):
            raise HTTPException(400, "web_engines names search engines that CalHarness knows")
        if url := str(body.get("web_searxng", "")).strip():
            if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
                raise HTTPException(400, "The address of SearXNG must start with http:// or https://")
            body["web_searxng"] = url
        if type(sure := body.get("judge_threshold")) is int:
            body["judge_threshold"] = sure = float(sure)
        if isinstance(sure, float) and not 0.5 <= sure <= 1:
            raise HTTPException(400, "How sure the judge must be is a number from 0.5 to 1")
        if "setting_access" in body:
            access = body["setting_access"]
            if not isinstance(access, dict) or any(
                k not in USER_LEVEL or v not in ("see", "hidden") for k, v in access.items()
            ):
                raise HTTPException(
                    400, "setting_access says for a setting of the users that they only see it, or that it is hidden"
                )
        if "model_rules" in body:
            rules = body["model_rules"]
            if (
                not isinstance(rules, dict)
                or len(rules) > 5000
                or not all(
                    isinstance(r, dict)
                    and not r.keys() - {"name", "off", "sensitive", *CAPABILITIES}
                    and isinstance(r.get("name", ""), str)
                    and len(r.get("name", "")) <= 100
                    and isinstance(r.get("off", False), bool)
                    and isinstance(r.get("sensitive", False), bool)
                    and (given := r.get("efforts", [])) == efforts.tidy(given)
                    and isinstance(r.get("vision", False), bool)
                    and type(size := r.get("context_length", CONTEXT[0])) is int
                    and CONTEXT[0] <= size <= CONTEXT[1]
                    for r in rules.values()
                )
            ):
                raise HTTPException(
                    400,
                    "model_rules has a name of up to 100 characters for a model, whether it is off, whether it may judge what is sensitive, whether it sees images, its context_length in tokens, and its reasoning levels, such as low and high, in small letters",
                )
            body["model_rules"] = {
                id: kept
                for id, r in rules.items()
                if (
                    kept := {
                        **({"name": n} if (n := " ".join(r.get("name", "").split())) else {}),
                        **({"off": True} if r.get("off") else {}),
                        **({"sensitive": True} if r.get("sensitive") else {}),
                        **{k: r[k] for k in CAPABILITIES if k in r},
                    }
                )
            }
        return body

    async def _keep(self, values: dict[str, Any]) -> None:
        """For everyone."""
        settings = await self.db.run(store.set_settings, values)
        self.llm.token, self.llm.rules, self.monitor.settings = (
            settings["lmstudio_token"],
            settings["model_rules"],
            settings,
        )
        if "model_rules" in values:
            self.agent.models_of = ""  # The next request asks for the models again.
        if "update_channel" in values:
            self.updates.choose(values["update_channel"])
        if values.keys() & {"auto_update", "update_channel"}:
            background = asyncio.create_task(self.updates.by_itself())
            self.updating.add(background)
            background.add_done_callback(self.updating.discard)

    async def patch_settings(self, request: Request) -> Response:
        """What belongs to each user is changed for whoever asks. None takes it back to what counts for everyone. The rest is for administrators."""
        body, who = await body_of(request), users.current()
        own = {k: body.pop(k) for k in USER_LEVEL & body.keys()}
        if unknown := body.keys() - DEFAULT_SETTINGS.keys():
            raise store.Invalid(f"Unknown setting: {min(unknown)}")
        if body.keys() - {"appearance"} and not who.admin:
            raise users.Forbidden("Only the person who runs CalHarness can change this setting.")
        if own.get("approval") is not None and not who.computer:
            raise users.Forbidden(
                "You may not use the files of this computer. The person who runs CalHarness can allow it."
            )
        body = await self._checked(body)
        own = {
            **{k: None for k, v in own.items() if v is None},
            **await self._checked({k: v for k, v in own.items() if v is not None}),
        }
        if "appearance" in body and who.id != users.FIRST:
            if not isinstance(body["appearance"], dict):
                raise HTTPException(400, "Wrong type for appearance")
            await self.users.appearance(who, body.pop("appearance"))

        def work(c):
            store.may_set(c, who.id, own)
            store.set_own(c, who.id, own)

        await self.db.run(work)
        await self._keep(body)
        return JSONResponse(await self._settings_of(who))

    async def admin_settings(self, request: Request) -> Response:
        """What counts for every user who sets nothing, beside what the administrator at hand has, and every model there is."""
        if request.method == "PATCH":
            await self._keep(await self._checked(await body_of(request)))
        who = users.current()
        general, mine = await self.db.run(lambda c: (store.get_settings(c), store.get_settings(c, who.id)))
        try:
            models, error = await self.llm.models(general["lmstudio_url"], every=True), None
        except LLMError as problem:
            models, error = [], str(problem)
        return JSONResponse(
            {
                "settings": {k: general[k] for k in USER_LEVEL},
                "mine": {k: mine[k] for k in USER_LEVEL},
                "access": general["setting_access"],
                "load_by": general["load_by"],
                "models": [
                    {
                        "key": m.get("key") or m["id"],
                        "original": m["original"],
                        "loaded": m["loaded"],
                        "told": m["told"],
                    }
                    for m in {m.get("key") or m["id"]: m for m in models}.values()
                ],
                "rules": general["model_rules"],
                "error": error,
            }
        )

    async def try_judge(self, request: Request) -> Response:
        """A made-up harmless call, to see whether the server for auto-approve answers."""
        settings = await self.db.run(store.get_settings)
        if not settings["judge_url"]:
            raise HTTPException(400, "Give an address first")
        part = {"server": "files", "tool": "write", "input": {"path": "Garden/plan.txt", "text": "Plant roses."}}
        try:
            sure, _ = await self.agent.judge.ask_server(settings, part)
        except judge.Unavailable as error:
            raise HTTPException(400, f"No answer that can be used: {error}.") from None
        return JSONResponse({"sure": sure})

    # --- chats ------------------------------------------------------------

    async def list_chats(self, request: Request) -> Response:
        saved, in_memory = await self.db.run_both(store.list_chats)
        who = users.current()
        chats = await self.db.run(
            lambda c: users.Access(c, who).all([*(chat for chat in in_memory if chat["temporary"] == "chat"), *saved])
        )
        return JSONResponse(
            [
                {
                    **c,
                    "running": c["id"] in self.agent.runs,
                    "needs_answer": bool((waits := self.agent.question(c["id"]))["waits_for"]),
                    **waits,
                }
                for c in chats
            ]
        )

    async def create_chat(self, request: Request) -> Response:
        body = await body_of(request)
        ghost, place, access = body.pop("temporary", False) is True, workspaces.take(body), body.pop("access", {})
        who = users.current()

        def work(c):
            if not any(place.values()):
                place["workspace_id"] = users.Access(c, who).home()
            workspaces.may_put(c, who, place)
            chat = temporary.create(c, body) if ghost else store.create_chat(c, **body)
            c.execute("UPDATE chats SET made_by = ? WHERE id = ?", (who.id, chat["id"]))
            workspaces.put(c, chat["id"], place)
            may_open(who, access, body)
            store.may_set(c, who.id, own_ways(body))
            workspaces.start_access(c, chat["id"])
            workspaces.set_access(c, chat["id"], access)
            return store.get_chat(c, chat["id"])

        check_chat(body)
        with unsaved(ghost):
            return JSONResponse(await self.db.run(work), status_code=201)

    async def ask_aside(self, request: Request) -> Response:
        """A question on the side: a copy of the chat as it is now, in memory. The chat itself is not touched, also while a reply is written."""
        source, body = await self.agent.state(request.path_params["id"]), await body_of(request)
        text, files = await self._written(body)
        chat = source["chat"]
        path = [
            next(m for m in source["messages"] if m["id"] == p["id"])
            for p in await self.db.run(store.path_to, chat["active_leaf_id"])
        ]
        if not path:
            raise store.Invalid("This chat has no messages yet. Ask in the chat itself.")
        with unsaved():
            aside, who = await self.db.run(temporary.aside, chat, path), users.current()
            await self.db.run(
                lambda c: c.execute("UPDATE chats SET made_by = ? WHERE id = ?", (who.id, aside["id"])) and None
            )
            old = (await self.db.run(temporary.asides))[: -temporary.ASIDES]
            for id in old:
                if id not in self.agent.runs:
                    await self._end_chat(id)
            async with self.agent.locks[aside["id"]]:
                await self._begin(
                    await self.db.run(self._compose, aside["id"], text, files, aside["active_leaf_id"], user=who.id)
                )
            return JSONResponse(aside, status_code=201)

    async def keep_chat(self, request: Request) -> Response:
        """Saves a chat that was only in memory."""
        chat_id = request.path_params["id"]
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            if not await self.db.is_unsaved(chat_id):
                raise store.Invalid("This chat is saved already")
            who = users.current()
            await self.db.run(
                lambda c: workspaces.may_put(c, who, {k: store.get_chat(c, chat_id)[k] for k in workspaces.KEYS})
            )
            await self.agent.background.give_up(chat_id)
            self.agent.background.stop(chat_id)
            with unsaved():
                agents = await self.db.run(chat_tools.children, chat_id)
                for id in agents:
                    self.agent.ensure_idle(id)
                await self.db.run(temporary.keep, chat_id)
        with unsaved(False):
            for id in (chat_id, *agents):
                await self.db.run(library.adopt_chat, self.config.library_dir, self.config.media_dir, id)
            await self.agent.publish_state(chat_id)
            return JSONResponse(await self.db.run(store.get_chat, chat_id))

    async def get_chat(self, request: Request) -> Response:
        return JSONResponse(await self.agent.state(request.path_params["id"]))

    async def patch_chat(self, request: Request) -> Response:
        chat_id, body = request.path_params["id"], await body_of(request)
        place, access, who = workspaces.take(body), body.pop("access", {}), users.current()
        check_chat(body)

        def work(c):
            if place:
                workspaces.may_put(c, who, place, chat_id)
            may_open(who, access, body)
            store.may_set(c, who.id, own_ways(body))
            store.update_chat(c, chat_id, body)
            if "approval" in (body.get("overrides") or {}):
                self._agents_too(c, chat_id, body["overrides"]["approval"])
            workspaces.put(c, chat_id, place)
            workspaces.set_access(c, chat_id, access) if access else None
            return store.get_chat(c, chat_id)

        chat = await self.db.run(work)
        await self.agent.publish_state(chat_id)
        return JSONResponse(chat)

    @staticmethod
    def _agents_too(c, chat_id: str, approval: str | None) -> None:
        """What a chat may not change, its agents may not either, also those from before."""
        for agent in chat_tools.children(c, chat_id):
            store.update_chat(c, agent, {"overrides": {"approval": approval}})

    async def accept_plan(self, request: Request) -> Response:
        """Ends "Plan first" in this chat, and starts the turn that carries the plan out."""
        chat_id, body, who = request.path_params["id"], await body_of(request), users.current()
        if (then := body.get("approval", "ask")) not in ("ask", "auto"):
            raise HTTPException(400, "approval must be ask or auto")
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c):
                may_open(who, {}, {"overrides": {"approval": then}})
                chat, settings = store.get_chat(c, chat_id), store.settings_for(c, chat_id)
                last = store.get_message(c, chat["active_leaf_id"]) if chat["active_leaf_id"] else None
                if settings["approval"] != "plan" or chat["parent_id"] or not last or last["role"] != "assistant":
                    raise store.Invalid("There is no plan to accept")
                store.update_chat(c, chat_id, {"overrides": {"approval": then}})
                if store.settings_for(c, chat_id)["approval"] != then:
                    raise store.Invalid("A chat cannot choose this by itself here")
                self._agents_too(c, chat_id, then)
                return self._compose(c, chat_id, "", [], last["id"], user=who.id, accepted=True)

            return await self._begin(await self.db.run(work))

    async def delete_chat(self, request: Request) -> Response:
        """`files`: whether what only this chat has in the Library goes too. Without it, only what came with its messages, as the settings say."""
        id, body = request.path_params["id"], await body_of(request)
        files = body.get("files")
        go = [i["id"] for i in (await self.library.of_chat(id))["go"]] if files is True else []
        shelf = await self.db.run(library.place_of, id) if go else ""
        await self._delete_chat(id, files_stay=files is False)

        def work(c):
            with library.on(c, shelf):
                known = {i["id"] for i in library.listed(c)}  # Some went with the messages.
                return usage.drop(c, [i for i in go if i in known], only_unused=True)

        if go:
            versions, names, _ = await self.db.run(work)
            await self.library.forget(versions, names)
        return JSONResponse({"ok": True})

    async def chat_files(self, request: Request) -> Response:
        return JSONResponse(await self.library.of_chat(request.path_params["id"]))

    async def _delete_chat(self, chat_id: str, files_stay: bool = False) -> None:
        """With its agents and what was asked on the side, and the files that nothing uses any more."""
        await self.agent.stop(chat_id)  # So that it starts no new agent.
        for agent in await self.db.run(chat_tools.children, chat_id):
            await self._end_chat(agent, files_stay)
        await self._end_chat(chat_id, files_stay)
        with unsaved():
            for aside in await self.db.run(temporary.asides, chat_id):
                await self._end_chat(aside)

    async def _end_chat(self, chat_id: str, files_stay: bool = False) -> None:
        gone = await self.db.is_unsaved(chat_id)
        async with self.agent.locks[chat_id]:
            await self.agent.stop(chat_id)
            await self.commands.stop_all(chat_id)
            await self.agent.background.give_up(chat_id)
            self.agent.desks.of.pop(chat_id, None)
            async with self.tidy(chat_id, leaves_nothing=gone, files_stay=files_stay):
                await self.db.run(store.delete_chat, chat_id)
        await self.links.sweep()
        self.agent.publish(chat_id, {"type": "deleted"})

    async def _next_request(self, chat_id: str):
        settings, chat, path = await self.db.run(store.open_branch, chat_id)
        used = next((m["model"] for m in reversed(path) if m["model"]), None)
        if model := chat["model"] or settings["default_model"] or used or "":
            with suppress(LLMError):  # None is loaded, so it stays the one from before.
                model = await self.agent.right_model(settings, path, model)
        request, sections = await self.agent.prepare(settings, chat, path, model)
        # A question is about to follow, so every turn so far is one that may be left out. Empty messages are not sent.
        request.path = [*request.path, {"role": "user", "parts": [], "usage": None}]
        return request, sections, await self.agent.fit(request, []), path

    async def chat_context(self, request: Request) -> Response:
        """What the next request would contain, for the "What the model sees" panel."""
        chat_id = request.path_params["id"]
        asked, sections, left_out, path = await self._next_request(chat_id)
        tools, sent = asked.body.get("tools", []), await self.db.run(store.get_baseline, chat_id)
        # With the addresses the page can show in place of the image data.
        messages = [
            m
            for m in asked.messages(left_out, len(asked.path), (lambda url, side: url) if asked.vision else no_images)
            if m["role"] != "system"
        ]

        def tokens(n: float) -> int:
            return round(n * asked.scale)

        length, answered = asked.context_length, any(m["role"] == "assistant" for m in path)
        return JSONResponse(
            {
                "sections": [
                    {"id": s.id, "title": s.title, "text": s.text, "tokens": tokens(context.estimate_tokens(s.text))}
                    for s in sections
                ],
                "tools": [{**t, "tokens": tokens(size([t]))} for t in tools],
                "tool_tokens": tokens(size(tools)) if tools else 0,
                "messages": [{**m, "tokens": tokens(context.request_tokens([m], []))} for m in messages],
                "message_tokens": tokens(context.request_tokens(messages, [])) if messages else 0,
                "left_out": left_out,
                "last_prompt_tokens": next(
                    (n for m in reversed(path) if (n := (m["usage"] or {}).get("prompt_tokens"))), None
                ),
                "context_length": length,
                "room": context.reply_room(length, asked.body.get("max_tokens")) if length else None,
                # What is no longer as it was sent last. The model reads everything from there again.
                "changed": context.changed_sections(sent, context.fingerprint(sections, tools))
                if sent is not None and answered
                else None,
                "options": {k: v for k, v in asked.body.items() if k != "tools"},
            }
        )

    async def chat_card(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(store.chat_card, request.path_params["id"]))

    async def read_command(self, request: Request) -> Response:
        row = await self.commands.read(request.path_params["id"], request.path_params["command"])
        shown = ("id", "command", "folder", "state", "code", "output", "started_at", "ended_at")
        return JSONResponse({k: row[k] for k in shown}, headers={"Cache-Control": "no-store"})

    async def stop_command(self, request: Request) -> Response:
        row = await self.commands.read(request.path_params["id"], request.path_params["command"])
        return JSONResponse({"stopped": await self.commands.stop(row["id"])})

    async def chat_agents(self, request: Request) -> Response:
        found = await self.db.run(tasks.agents, request.path_params["id"])
        return JSONResponse(
            [
                {**a, "running": a["id"] in self.agent.runs, "needs_answer": bool(self.agent.waits_for(a["id"]))}
                for a in found
            ],
            headers={"Cache-Control": "no-store"},
        )

    async def chat_size(self, request: Request) -> Response:
        """How full the context is, for the meter."""
        asked, sections, left_out, path = await self._next_request(request.path_params["id"])
        tokens = context.request_tokens(asked.history, asked.body.get("tools", [])) * asked.scale
        length, tools = asked.context_length, asked.body.get("tools", [])
        usage = next((m["usage"] for m in reversed(path) if m["usage"]), None) or {}
        return JSONResponse(
            {
                "tokens": round(tokens),
                "context_length": length,
                "left_out": left_out,
                "scale": asked.scale,
                "compact": asked.settings["compact"],
                "groups": context.breakdown(
                    sections,
                    size(tools) if tools else 0,
                    [{"role": "user", "parts": asked.lead(left_out)}, *asked.path[left_out:]],
                    round(tokens),
                    asked.settings["send_thoughts"] == "all",
                    asked.articles,
                ),
                "last": {
                    k: usage.get(k)
                    for k in ("prompt_tokens", "completion_tokens", "tokens_per_second", "time_to_first_token")
                },
                "room": length - context.reply_room(length, asked.body.get("max_tokens")) if length else None,
            }
        )

    # --- search, files in and out -----------------------------------------

    async def search(self, request: Request) -> Response:
        words, where, who = (
            request.query_params.get("q", "")[:200],
            request.query_params.get("workspace", ""),
            users.current(),
        )

        def work(c):
            access = users.Access(c, who)
            return [hit for hit in search(c, words, where) if access.seen(store.get_chat(c, hit["chat_id"]))]

        return JSONResponse(await self.db.run(work))

    async def attach(self, request: Request) -> Response:
        body = await body_of(request)
        part = await asyncio.to_thread(
            attachments.receive, self.config.media_dir, text_of(body, "name"), str(body.get("data") or "")
        )
        part = await asyncio.to_thread(attachments.with_prompt, self.config.media_dir, part)
        self.drafts.update(names := media.names_in(part.get("url") or ""))
        self.uploads.setdefault(users.current().id, set()).update(names)
        return JSONResponse(part, status_code=201)

    async def drop_attachment(self, request: Request) -> Response:
        """The user took an image out of a message before sending it."""
        name = request.path_params["name"]
        if not media.NAME.fullmatch(name):
            raise HTTPException(404, "Not found")
        async with self.tidy(names={name}):
            self._not_draft({name})
        return JSONResponse({"ok": True})

    def _not_draft(self, names: set[str]) -> None:
        for name in names:
            self.drafts[name] -= 1
            if self.drafts[name] <= 0:
                del self.drafts[name]

    async def scrubber(self) -> Callable[[str], str]:
        """Takes secrets out of what leaves the app. A tool may have printed that of a server."""
        token = (await self.db.run(store.get_settings))["lmstudio_token"]
        configs = [c for name, c in self.sources.host.config.items() if not self.sources.host.invalid(name)]
        configs.append({"env": {"token": token}})
        return lambda text: mcp_config.scrub(text, *configs)

    async def _whole(self, chat_id: str) -> dict[str, Any]:
        """A chat with its sub-agents, as a file has it, without the pictures."""
        who = users.current()

        def read(c):
            access = users.Access(c, who)
            return transfer.load(c, chat_id), [
                transfer.load(c, id) for id in chat_tools.children(c, chat_id) if access.seen(store.get_chat(c, id))
            ]

        main, agents = await self.db.run(read)
        chat, messages, _ = main
        for one, its, _ in (main, *agents):
            await self.db.run(library.whole, self.config.library_dir, [p for m in its for p in m["parts"]], one["id"])
        scrub = await self.scrubber()
        return await asyncio.to_thread(transfer.whole, chat, messages, [(a, its) for a, its, _ in agents], scrub)

    async def export_chat(self, request: Request) -> Response:
        chat_id, kind = request.path_params["id"], request.path_params["kind"]
        if kind == "json":
            data = await self._whole(chat_id)
            return self._file(
                await asyncio.to_thread(lambda: transfer.to_json(data, transfer.pictures(data, self.config.media_dir))),
                data["chat"]["title"],
                "json",
                "application/json",
            )
        if kind != "md":
            raise HTTPException(404, "Not found")
        chat, _, path = await self.db.run(transfer.load, chat_id)
        await self.db.run(library.whole, self.config.library_dir, [p for m in path for p in m["parts"]], chat["id"])
        return self._file(
            await asyncio.to_thread(
                transfer.to_markdown,
                chat,
                [{**m, "model": m["model"] and self.llm.called(m["model"])} for m in path],
                await self.scrubber(),
            ),
            chat["title"],
            "md",
            "text/markdown",
        )

    @staticmethod
    def _file(content: Any, title: str, extension: str, kind: str, **headers: str) -> Response:
        headers = {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(transfer.file_name(title, extension))}",
            **headers,
        }
        return (Response if isinstance(content, str) else StreamingResponse)(content, media_type=kind, headers=headers)

    async def show_export(self, request: Request) -> Response:
        """What an export would hold, to choose from: the file without its pictures, and how large those are."""
        data = await self._whole(request.path_params["id"])
        sizes = await asyncio.to_thread(
            lambda: {n: p.stat().st_size for n, p in transfer.pictures(data, self.config.media_dir).items()}
        )
        return JSONResponse({"chat": data, "sizes": sizes}, headers={"Cache-Control": "no-store"})

    async def run_export(self, request: Request) -> Response:
        """The file, without what is named in `left`. With `pack` it is a ZIP file."""
        body = await body_of(request)
        if not isinstance(left := body.get("left", []), list) or not all(isinstance(x, str) for x in left):
            raise HTTPException(400, "left must be a list of names")
        whole = await self._whole(request.path_params["id"])

        def write() -> tuple[Any, str, int]:
            data = transfer.without(whole, set(left))
            files = transfer.pictures(data, self.config.media_dir)
            if body.get("pack") is not True:
                return transfer.to_json(data, files), "json", 0
            out = tempfile.TemporaryFile()  # It can be larger than what should be in memory.
            try:
                transfer.to_zip(data, files, out)
            except BaseException:
                out.close()
                raise
            size = out.tell()
            out.seek(0)
            return out, "zip", size

        made, extension, size = await asyncio.to_thread(write)
        if extension == "json":
            return self._file(made, whole["chat"]["title"], "json", "application/json")

        def read():
            with made:
                while piece := made.read(1 << 20):
                    yield piece

        return self._file(read(), whole["chat"]["title"], "zip", "application/zip", **{"Content-Length": str(size)})

    async def convert_chat(self, request: Request) -> Response:
        """A conversation of LM Studio in the shape of our own export, to choose from before it is imported. Nothing is saved."""
        data = await body_of(request)
        if not lmstudio_chat.is_one(data):
            raise transfer.BadFile("This is not a conversation of LM Studio.")
        chat, missing = await asyncio.to_thread(lmstudio_chat.convert, data, transfer.FORMAT, transfer.VERSION)
        return JSONResponse({"chat": chat, "missing": missing})

    async def bring_picture(self, request: Request) -> Response:
        """One picture of a file that is about to be imported. Large files come in pieces this way. What no chat uses in the end is cleaned up later."""
        body = await body_of(request)
        try:
            picture = base64.b64decode(str(body.get("data") or ""), validate=True)
        except ValueError:
            raise transfer.BadFile("An image in this file is damaged.") from None
        if (kind := media.sniff(picture)) not in media.EXTENSIONS or not (
            url := await asyncio.to_thread(media.save, self.config.media_dir, picture, kind)
        ):
            raise transfer.BadFile("An image in this file is damaged.")
        self.uploads.setdefault(users.current().id, set()).update(names := media.names_in(url))
        return JSONResponse({"name": next(iter(names))}, status_code=201)

    async def import_chat(self, request: Request) -> Response:
        """A chat exported from here, or a conversation of LM Studio. What is named in `left` stays behind."""
        data, who = await body_of(request), users.current()
        left, anyway = data.pop("left", None), data.pop("anyway", False) is True
        if lmstudio_chat.is_one(data):
            data = (await asyncio.to_thread(lmstudio_chat.convert, data, transfer.FORMAT, transfer.VERSION))[0]
        if left:
            if not isinstance(left, list) or not all(isinstance(x, str) for x in left):
                raise HTTPException(400, "left must be a list of names")
            data = await asyncio.to_thread(transfer.without, data, set(left))

        def save(c, read):
            made = transfer.save(c, read)
            workspaces.put(c, made[0], {"workspace_id": users.Access(c, who).home()})
            for id in made:
                library.adopt_chat(c, self.config.library_dir, self.config.media_dir, id)
            return store.get_chat(c, made[0])

        # A file can name pictures that are here without bringing them. Those have to be ones this user may see.
        text = json.dumps(data, ensure_ascii=False)
        named, inside = media.names_in(text), transfer.brought(data)
        apart = sum(found[0].stat().st_size for n in named - inside if (found := media.find(self.config.media_dir, n)))
        if (size := len(text.encode()) + apart) > MAX_IMPORT and not (anyway and who.admin):
            raise HTTPException(
                413,
                f"This chat has {size / 1e6:.0f} MB, and more than {MAX_IMPORT / 1e6:.0f} MB "
                + (
                    "is only imported when you tick “Import anyway”."
                    if who.admin
                    else "can only be imported by an administrator. Leave some pictures out."
                ),
            )
        if hidden := named - inside - await self.pictures_for(named):
            for name in hidden:
                text = text.replace(f"/api/media/{name}", "/api/media/missing")
            data = json.loads(text)
        return JSONResponse(
            await self.db.run(save, await asyncio.to_thread(transfer.read_file, data, self.config.media_dir)),
            status_code=201,
        )

    async def events(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        await self.db.run(store.get_chat, chat_id)

        who = users.current()

        async def stream():
            looked = time.monotonic()
            async for event in self.agent.subscribe(chat_id):
                if not self.users.still(who):  # Signed out, or locked.
                    return
                if time.monotonic() - looked > 2:  # It may not be shared any more, or its workspace was locked.
                    looked = time.monotonic()
                    try:
                        if event["type"] != "deleted":
                            await self.db.run(lambda c: users.Access(c, who).need("chat", chat_id, users.READ))
                    except (users.Locked, store.NotFound):
                        return
                yield {"data": json.dumps(event, ensure_ascii=False)}

        return EventSourceResponse(stream(), ping=15)

    async def suggest_title(self, request: Request) -> Response:
        avoid = (await body_of(request)).get("avoid") or []
        if (
            not isinstance(avoid, list)
            or len(avoid) > 20
            or not all(isinstance(t, str) and len(t) <= 200 for t in avoid)
        ):
            raise HTTPException(400, "avoid must be a short list of titles")
        await self.db.run(store.get_chat, request.path_params["id"])

        async def stream():
            async for event in self.agent.background.suggest_title(request.path_params["id"], avoid):
                yield {"data": json.dumps(event, ensure_ascii=False)}

        return EventSourceResponse(stream(), ping=15)

    async def summarise(self, request: Request) -> Response:
        message_id, part = request.path_params["id"], (await body_of(request)).get("part")
        if part is not None and type(part) is not int:
            raise HTTPException(400, "part is the number of a thought")
        self.agent.ensure_idle(await self._chat_of(message_id))
        await self.agent.background.again(message_id, part)
        return JSONResponse({"ok": True}, status_code=202)

    async def post_process(self, request: Request) -> Response:
        """Makes the title, recap and summaries that an imported chat never got, or stops doing so."""
        chat_id = request.path_params["id"]
        await self.db.run(store.get_chat, chat_id)
        if request.method == "DELETE":
            await self.agent.background.give_up(chat_id)
        else:
            self.agent.ensure_idle(chat_id)
            await self.agent.background.catch_up(chat_id)
        return JSONResponse({"ok": True}, status_code=202)

    # --- compaction -------------------------------------------------------

    async def compact(self, request: Request) -> Response:
        """Replace the older messages by notes now."""
        chat_id = request.path_params["id"]
        self.agent.ensure_idle(chat_id)
        if not await self.agent.background.compact_now(chat_id):
            raise store.Invalid("There is only one question in this chat so far. The newest one always stays as it is.")
        return JSONResponse({"ok": True}, status_code=202)

    async def stop_compact(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        if chat_id in self.agent.compactor.active and chat_id not in self.agent.runs:
            self.agent.background.stop(chat_id)
        return JSONResponse({"ok": True})

    async def edit_compact(self, request: Request) -> Response:
        """The user corrects the notes, or deletes them: then the messages count again, back to the notes before. `?part=`: those inside a reply, at the part with this number."""
        message_id, remove = request.path_params["id"], request.method == "DELETE"
        text = "" if remove else text_of(await body_of(request), "text").strip()
        if not remove and not 0 < len(text) <= 100_000:
            raise HTTPException(400, "The notes cannot be empty")
        chat_id, at = await self._chat_of(message_id), request.query_params.get("part") if remove else None
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c) -> None:
                message = store.get_message(c, message_id)
                notes = message["compact"]
                if at is not None:
                    part = next((p for i, p in enumerate(message["parts"]) if str(i) == at), {})
                    if not part.get("so_far"):
                        raise store.NotFound("There are no notes here")
                    del part["so_far"]
                    store.update_message(c, message_id, parts=message["parts"])
                    return
                if not notes:
                    raise store.NotFound("There are no notes here")
                store.update_message(c, message_id, compact=None if remove else {**notes, "text": text, "edited": True})

            await self.db.run(work)
            self.agent.compactor.failed.pop(chat_id, None)  # When it is too full now, the next message makes new ones.
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def renew_compact(self, request: Request) -> Response:
        """Writes the notes of this chat anew from the messages, where a message they tell of was edited or deleted since."""
        message_id = request.path_params["id"]
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)

            def work(c) -> None:
                path = store.path_to(c, store.get_chat(c, chat_id)["active_leaf_id"])
                noted = [m for m in path if m["compact"]]
                if not noted or noted[-1]["id"] != message_id:
                    raise store.Invalid("Only the newest notes of a chat can be written anew")
                for m in noted:
                    if m["id"] == message_id or m["compact"].get("changed") or m["compact"].get("gone"):
                        store.update_message(c, m["id"], compact=None)

            await self.db.run(work)
            self.agent.compactor.failed.pop(chat_id, None)
        await self.agent.publish_state(chat_id)
        await self.agent.background.compact_now(chat_id)
        return JSONResponse({"ok": True}, status_code=202)

    async def stop(self, request: Request) -> Response:
        return JSONResponse({"stopped": await self.agent.stop(request.path_params["id"])})

    async def send(self, request: Request) -> Response:
        """Add a user message below parent_id (default: the current end) and start a reply. With `queue` it may wait for its turn."""
        chat_id, body = request.path_params["id"], await body_of(request)
        (text, files), who = await self._written(body, chat_id), users.current()
        extra = body.get("context")  # Set when a button in a reply was pressed.
        async with self.agent.locks[chat_id]:
            goes_with = any(p["type"] == "made" for p in files)
            command = body.get("command")
            if command is not None:
                return await self._write(
                    chat_id,
                    text,
                    files,
                    text_of(command if isinstance(command, dict) else {}, "plugin"),
                    text_of(command, "command"),
                    who.id,
                )
            if body.get("queue") is True or goes_with:

                def waits(c):
                    return (
                        outbox.state_of(c, files) == "running"
                        or not store.get_chat(c, chat_id)["queue_paused"]
                        and bool(outbox.listed(c, chat_id))
                    )

                if chat_id in self.agent.runs or await self.db.run(waits):
                    await self.outbox.add(chat_id, text, files)
                    return JSONResponse({"chat_id": chat_id, "queued": True}, status_code=202)
            self.agent.ensure_idle(chat_id)

            def work(c):
                parent = body["parent_id"] if "parent_id" in body else store.get_chat(c, chat_id)["active_leaf_id"]
                return self._compose(
                    c,
                    chat_id,
                    text,
                    files,
                    parent,
                    extra if isinstance(extra, str) else "",
                    store.quote(c, chat_id, body.get("about")),
                    user=who.id,
                )

            return await self._begin(await self.db.run(work))

    async def _write(
        self, chat_id: str, text: str, files: list[dict[str, Any]], plugin: str, command: str, user: str
    ) -> Response:
        """A message such as “/forge:gen a lighthouse”, which a plugin answers with a block at once. No model is asked."""
        self.agent.ensure_idle(chat_id)

        def work(c):  # All or nothing: when the plugin cannot do it, there is no message either.
            reply = self._compose(c, chat_id, text, files, store.get_chat(c, chat_id)["active_leaf_id"], user=user)
            attached = list(tags.attached([store.get_message(c, reply["parent_id"])]))
            block = self.plugins.write(c, chat_id, plugin, command, (text.split(None, 1)[1:] or [""])[0], attached)
            return store.update_message(c, reply["id"], parts=[{"type": "text", "text": block}], status="done")

        message = await self.db.run(work)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"chat_id": chat_id, "message_id": message["id"]}, status_code=201)

    async def add_picture(self, request: Request) -> Response:
        """A picture for a card in this reply. It goes to the question above it, where it gets a number like every attached one."""
        _, files = await self._written({"attachments": [(await body_of(request)).get("picture")]})
        if files[0]["type"] != "image":
            raise HTTPException(400, "Only a picture can be added here.")

        def work(c):
            message = store.get_message(c, request.path_params["id"])
            while message["role"] != "user":
                if not message["parent_id"]:
                    raise HTTPException(400, "There is no message this could belong to.")
                message = store.get_message(c, message["parent_id"])
            chat, added = message["chat_id"], tags.number(c, message["chat_id"], files)
            if not store.get_chat(c, chat)["temporary"]:
                library.adopt(c, self.config.library_dir, self.config.media_dir, added, chat)
            store.update_message(c, message["id"], parts=[*message["parts"], *added])
            return chat, added[0]["tag"]

        chat, tag = await self.db.run(work)
        await self.agent.publish_state(chat)
        return JSONResponse({"tag": tag}, status_code=201)

    async def _written(self, body: dict[str, Any], chat_id: str | None = None) -> tuple[str, list[dict[str, Any]]]:
        """The text and files of a message, checked."""
        given = body.get("attachments") or []
        text = str(body.get("text") or "") if given else text_of(body, "text")
        if not isinstance(given, list) or len(given) > attachments.COUNT_LIMIT:
            raise HTTPException(400, f"A message can hold at most {attachments.COUNT_LIMIT} files")
        made = [
            await self._made_part(chat_id, p)
            for p in given
            if isinstance(p, dict) and p.get("type") == "made" and not p.get("ref")
        ]
        files = [
            *made,
            *(
                attachments.clean(self.config.media_dir, part)
                for part in given
                if not (isinstance(part, dict) and part.get("type") == "made")
            ),
        ]
        if (names := media.shown_in(files)) - await self.pictures_for(names):
            raise attachments.Rejected("An attachment is damaged. Remove it and add it again.")
        self._not_draft(names)
        waits = await self.db.run(tags.waits_for, chat_id, text) if chat_id else []
        return text, [
            *files,
            *(w for w in waits if not any(f["type"] == "made" and f["extra"] == w["extra"] for f in files)),
        ]

    async def _made_part(self, chat_id: str | None, part: dict[str, Any]) -> dict[str, Any]:
        """Something a plugin made in this chat, or is still making."""
        ids = {"type": "made", "message": text_of(part, "message"), "extra": text_of(part, "extra")}

        def work(c):
            found = outbox.result(c, ids)
            if not found or store.get_message(c, ids["message"])["chat_id"] != chat_id:
                raise store.NotFound("This picture is not there any more")
            return {**ids, "name": found["label"][:200], **({"as_is": True} if found.get("partial") else {})}

        return await self.db.run(work)

    def _compose(
        self,
        c,
        chat_id: str,
        text: str,
        files: list[dict[str, Any]],
        parent: str | None,
        extra: str = "",
        about: dict[str, Any] | None = None,
        *,
        user: str,
        accepted: bool = False,
    ) -> dict[str, Any]:
        """Saves a message of the user and the empty reply to it. `accepted`: with it the user accepts the plan above."""
        files = [
            q
            for p in files
            if not p.get("ref")
            for q in (store.attach_extra(c, p["message"], p["extra"]) if p["type"] == "made" else [p])
        ]
        parts = context.turn_context(store.settings_for(c, chat_id), store.path_to(c, parent))
        if news := plan.news(store.path_to(c, parent)):
            parts.append({"type": "context", "text": news[1], "plan_at": news[0], "quiet": True})
        agent = bool(store.get_chat(c, chat_id)["parent_id"])
        parts += (
            [plan_first.accepted()]
            if accepted
            else plan_first.notes(store.settings_for(c, chat_id), store.path_to(c, parent), agent)
        )
        parts += background_agents.take(c, chat_id, parent)
        if extra.strip() or about:
            parts.append(
                {
                    "type": "context",
                    "text": extra.strip() or f"This is about “{about['title']}”:\n{about['text']}",
                    **({"about": about} if about else {}),
                }
            )
        chat = store.get_chat(c, chat_id)
        if chat["temporary"] == "aside" and parent == chat["starts_after"]:
            parts.append({"type": "context", "text": temporary.NOTE, "quiet": True})
        files, named = whole.marked(files, library_tags.parts(c, self.config.library_dir, chat_id, text, user))
        files = [*named, *tags.number(c, chat_id, files)]
        if not chat["temporary"]:
            library.adopt(c, self.config.library_dir, self.config.media_dir, files, chat_id)
            files = library.shortened(c, files, chat_id)
        files = whole.stamp(c, self.config.library_dir, files, chat_id)
        asked = store.add_message(
            c,
            chat_id,
            parent,
            "user",
            [
                *parts,
                *tags.parts(c, chat_id, text),
                *files,
                *([{"type": "text", "text": text}] if text.strip() else []),
            ],
        )
        store.auto_title(
            c,
            chat_id,
            tags.readable(re.sub(r"^/\w+:\w+\s+(?=\S)", "", text), tags.titles([asked]))
            if text.strip()
            else next((f["name"] for f in files if f.get("name")), "Image"),
        )
        return store.add_message(c, chat_id, asked["id"], "assistant", [], status="streaming")

    # --- the queue --------------------------------------------------------

    async def after_reply(self, chat_id: str, status: str) -> bool:
        """What the user has in the queue goes first, then the goal of the chat."""
        if self.commands.of(chat_id) and (await self.db.run(store.get_chat, chat_id))["parent_id"]:
            await self.commands.stop_all(chat_id)  # Nobody would hear of them any more.
        return await self.outbox.after_reply(chat_id, status) or await self.goals.after_reply(chat_id, status)

    async def set_goal(self, request: Request) -> Response:
        chat_id, body, who = request.path_params["id"], await body_of(request), users.current()
        async with self.agent.locks[chat_id]:
            await self.goals.set(
                chat_id,
                body.get("text"),
                lambda c, text: self._compose(
                    c, chat_id, text, [], store.get_chat(c, chat_id)["active_leaf_id"], user=who.id
                ),
            )
        return JSONResponse({"ok": True})

    async def change_goal(self, request: Request) -> Response:
        chat_id, body = request.path_params["id"], await body_of(request)
        if body.get("seen") is True:
            await self.goals.seen(chat_id)
        if isinstance(body.get("paused"), bool):
            await self.goals.pause(chat_id, body["paused"])
        return JSONResponse({"ok": True})

    async def clear_goal(self, request: Request) -> Response:
        await self.goals.clear(request.path_params["id"])
        return JSONResponse({"ok": True})

    async def begin_rewrite(self, request: Request) -> Response:
        """A fork in which something changes all through it. With `count` it only says how many places there are."""
        chat_id, body, who = request.path_params["id"], await body_of(request), users.current()
        asked = self.rewriter.checked(body)
        if body.get("count") is True and asked.get("find"):
            return JSONResponse(await self.db.run(self.rewriter.count, chat_id, asked))

        def work(c):
            chat = store.get_chat(c, chat_id)
            workspaces.may_put(c, who, {k: chat[k] for k in workspaces.KEYS})
            return self.rewriter.begin(c, chat_id, asked)

        fork = await self.db.run(work)
        if fork["rewrite"]["phase"] == "scan":
            await self.rewriter.go(fork["id"])
        return JSONResponse(fork, status_code=201)

    async def get_rewrite(self, request: Request) -> Response:
        return JSONResponse(await self.rewriter.shown(request.path_params["id"]))

    async def change_rewrite(self, request: Request) -> Response:
        chat_id, body = request.path_params["id"], await body_of(request)
        match body.get("action"):
            case "write":
                await self.rewriter.write(
                    chat_id, body.get("rules"), body.get("chosen"), body.get("words"), body.get("plain")
                )
            case "again":
                await self.rewriter.again(chat_id, body.get("n"), body.get("hint"))
            case "tell":
                await self.rewriter.tell(chat_id, body.get("text"))
            case "further":
                await self.rewriter.further(chat_id, body.get("instruction"))
            case "leave":
                await self.rewriter.leave(chat_id, body.get("off"))
            case "word":
                await self.rewriter.word(chat_id, body.get("word"), body.get("on") is True)
            case "go":
                await self.rewriter.go(chat_id)
            case "pause":
                await self.rewriter.stop(chat_id)
            case _:
                raise store.Invalid("action is one of write, again, further, leave, word, tell, go, pause")
        return JSONResponse({"ok": True})

    async def apply_rewrite(self, request: Request) -> Response:
        return JSONResponse(await self.rewriter.apply(request.path_params["id"], (await body_of(request)).get("taken")))

    async def drop_rewrite(self, request: Request) -> Response:
        await self.rewriter.drop(request.path_params["id"])
        return JSONResponse({"ok": True})

    async def change_plan(self, request: Request) -> Response:
        """The whole plan as the user wants it. `from` is the one they had before them."""
        chat_id, body = request.path_params["id"], await body_of(request)

        def work(c):
            path = store.path_to(c, store.get_chat(c, chat_id)["active_leaf_id"])
            if not path:
                raise store.Invalid("Write a message first")
            if run := self.agent.runs.get(chat_id):  # What is being written is saved only now and then.
                path[-1] = {**path[-1], "parts": run.parts} if path[-1]["id"] == run.message_id else path[-1]
            now = plan.standing(path)
            if body.get("from") != (now[0] if now else ""):
                raise store.Invalid("The model has changed the plan just now. Look at it again.")
            call = plan.last_call(path[-1])
            try:
                own = plan.by_user(body.get("steps"), store.now(), call["call_id"] if call else "")
            except ToolError as error:
                raise store.Invalid(str(error)) from None
            store.update_message(c, path[-1]["id"], plan=own)

        await self.db.run(work)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def pause_queue(self, request: Request) -> Response:
        await self.outbox.pause(request.path_params["id"], (await body_of(request)).get("paused") is True)
        return JSONResponse({"ok": True})

    async def change_queued(self, request: Request) -> Response:
        body = await body_of(request)
        text = files = None
        if "text" in body or "attachments" in body:
            text, files = await self._written(body, await self._queued_in(request))
        before, editing = body.get("before"), body.get("editing")
        if not (before is None or isinstance(before, str)) or not (editing is None or isinstance(editing, bool)):
            raise HTTPException(400, "Invalid value")
        async with self.tidy(await self._queued_in(request)):
            await self.outbox.change(request.path_params["id"], text, files, before, "before" in body, editing)
        return JSONResponse({"ok": True})

    async def _queued_in(self, request: Request) -> str | None:
        """The chat of a queued message."""
        row = await self.db.run(
            lambda c: c.execute("SELECT chat_id FROM queue WHERE id = ?", (request.path_params["id"],)).fetchone()
        )
        return row and row["chat_id"]

    async def remove_queued(self, request: Request) -> Response:
        async with self.tidy(await self._queued_in(request)):
            await self.outbox.remove(request.path_params["id"])
        return JSONResponse({"ok": True})

    async def send_queued(self, request: Request) -> Response:
        await self.outbox.send_now(request.path_params["id"])
        return JSONResponse({"ok": True}, status_code=202)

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
                if not parent or store.get_message(c, parent)["role"] != "user":
                    raise store.Invalid(
                        "The message this one answered was deleted, so there is nothing to answer again. Write a new message instead."
                    )
                return store.add_message(
                    c, chat_id, parent, "assistant", [], status="streaming", model=body.get("model")
                )

            return await self._begin(await self.db.run(work))

    def _retagged(
        self, c, chat_id: str, message: dict[str, Any], parts: list[dict[str, Any]], user: str
    ) -> list[dict[str, Any]]:
        """After an edit, what the text names now goes with it. What it named before stays as it was sent."""
        text = "\n".join(p["text"] for p in parts if p["type"] == "text")
        if message["role"] != "user" or text == "\n".join(p["text"] for p in message["parts"] if p["type"] == "text"):
            return parts
        tag_of = lambda p: p.get("tag") if p["type"] == "context" else p.get("named")  # noqa: E731
        now = {f"{m[1]}:{m[2]}" for m in tags.TAG.finditer(text) if m[1] in tags.LIBRARY}
        kept = [p for p in parts if str(tag_of(p)).split(":")[0] not in tags.LIBRARY or tag_of(p) in now]
        had = {tag_of(p) for p in kept}
        new = [p for p in library_tags.parts(c, self.config.library_dir, chat_id, text, user) if tag_of(p) not in had]
        if not store.get_chat(c, chat_id)["temporary"]:
            new = library.shortened(c, new, chat_id)
        return [*new, *kept]

    async def edit(self, request: Request) -> Response:
        message_id, body = request.path_params["id"], await body_of(request)
        texts, regenerate = body.get("texts"), bool(body.get("regenerate"))
        if not isinstance(texts, dict):
            raise HTTPException(400, "texts is required")
        chat_id, who = await self._chat_of(message_id), users.current()
        async with self.agent.locks[chat_id], self.tidy(chat_id):
            self.agent.ensure_idle(chat_id)

            def work(c):
                message = store.get_message(c, message_id)
                parts = self._retagged(c, chat_id, message, store.edit_texts(message, texts), who.id)
                if not regenerate:
                    if parts != message["parts"]:
                        store.mark_notes(c, message_id, "changed")
                    # Undoing an earlier Continue would silently drop this edit.
                    store.update_message(c, message_id, parts=parts, undo=None, suggestions=None, recap=None)
                    return None
                if message["role"] != "user":
                    raise store.Invalid("Only your own messages can be saved and regenerated")
                # The new version is written now, so it gets the facts as they are now.
                above = store.path_to(c, message["parent_id"])
                parts = [p for p in parts if not (p["type"] == "context" and (p.get("at") or p.get("plan_first")))]
                now, agent = store.settings_for(c, chat_id), bool(store.get_chat(c, chat_id)["parent_id"])
                parts = context.turn_context(now, above) + plan_first.notes(now, above, agent) + parts
                user = store.add_message(c, chat_id, message["parent_id"], "user", parts)
                if message["pinned"]:
                    store.update_message(c, user["id"], pinned=True)
                return store.add_message(c, chat_id, user["id"], "assistant", [], status="streaming")

            reply = await self.db.run(work)
            if reply:
                return await self._begin(reply)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def memory(self, request: Request) -> Response:
        """The user writes, changes or takes away what is remembered in this chat."""
        chat_id, number = request.path_params["id"], request.path_params.get("number")
        text = None if request.method == "DELETE" else (await body_of(request)).get("text")
        if number is not None:
            number = int(number) if number.isdecimal() and len(number) < 9 else 0

        def work(c):
            chat = store.get_chat(c, chat_id)
            place = memories.place("chat", chat)
            if not memories.used(c, chat["workspace_id"], [place]):
                raise store.Invalid("Memories of chats are switched off in this workspace")
            if number is None:
                memories.add(c, place, text)
            elif request.method == "DELETE":
                memories.forget(c, place, number)
            else:
                memories.change(c, place, number, {"text": text})
            return memories.of_chat(c, chat_id)

        found = await self.db.run(work)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"memories": found}, status_code=201 if number is None else 200)

    async def pin(self, request: Request) -> Response:
        """A pinned message is always sent as it was. This can be changed at any time, also during a reply, which has its messages already."""
        message_id, pinned = request.path_params["id"], (await body_of(request)).get("pinned")
        if not isinstance(pinned, bool):
            raise HTTPException(400, "pinned must be true or false")
        chat_id = await self._chat_of(message_id)
        await self.db.run(store.update_message, message_id, pinned=pinned)
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def whole_file(self, request: Request) -> Response:
        """One file of a message: whether it goes along in full, whether it is kept through every compaction, and its newest version. Of a picture: whether the model gets its prompt."""
        message_id, body, who = request.path_params["id"], await body_of(request), users.current()
        flags = [body.get(k) for k in ("whole", "keep", "newest")]
        if any(f is not None and not isinstance(f, bool) for f in flags):
            raise HTTPException(400, "whole, keep and newest must be true or false")
        chat_id = await self._chat_of(message_id)
        if "told" in body:
            if not isinstance(body["told"], bool):
                raise HTTPException(400, "told must be true or false")
            await self.db.run(whole.tell_prompt, message_id, text_of(body, "file"), body["told"])
            await self.agent.publish_state(chat_id)
            return JSONResponse({"ok": True})
        await self.db.run(
            whole.change,
            self.config.library_dir,
            message_id,
            text_of(body, "file"),
            who.id,
            flags[0],
            flags[1],
            bool(flags[2]),
        )
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def _tell_chats(self) -> None:
        for chat_id in list(self.agent.subscribers):
            await self.agent.publish_state(chat_id)

    async def form_state(self, request: Request) -> Response:
        """What was typed into a reply's form. Too frequent and too minor to announce to other tabs."""
        body = await body_of(request)
        block, state = body.get("block"), body.get("state")
        if not isinstance(block, str) or not isinstance(state, dict):
            raise HTTPException(400, "block and state are required")
        if len(json.dumps(state)) > MAX_FORM_STATE:
            raise HTTPException(413, "This form holds too much to save")
        await self.db.run(store.save_form_state, request.path_params["id"], block, state)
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

    # --- files the model changed ------------------------------------------

    async def undo_files(self, request: Request) -> Response:
        """Takes back what a call, a reply or a whole part of the chat changed in files, or does it again. With `look` it only says what would happen."""
        id, body = request.path_params["id"], await body_of(request)
        chat_id = await self._chat_of(id)
        async with self.agent.locks[chat_id], self.sources.builtin["files"].changing:
            self.agent.ensure_idle(chat_id)
            rows = await self.db.run(
                undo.chosen, id, body.get("call_id"), body.get("below") is True, body.get("again") is True
            )
            for agent in {r["chat_id"] for r in rows} - {chat_id}:
                self.agent.ensure_idle(agent)
            if not rows:
                raise store.Invalid("Nothing is kept of these changes")
            try:
                told, after = await asyncio.to_thread(undo.go, rows, seen.mark, body.get("look") is True)
            except OSError as error:
                raise store.Invalid(
                    f"The files could not be written: {error.strerror or error}. Nothing was changed."
                ) from None
            if body.get("look") is not True:
                await self.db.run(undo.settle, after)
        await self.agent.publish_state(chat_id)
        return JSONResponse(told)

    async def file_changes(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(undo.used))

    async def forget_changes(self, request: Request) -> Response:
        await self.db.run(undo.forget_all)
        return JSONResponse(await self.db.run(undo.used))

    async def _project(self, chat_id: str, read: bool) -> dict[str, Any]:
        """What the project says in this chat, and whether the file says something else by now."""

        def look(c):
            chat = store.get_chat(c, chat_id)
            return (
                chat,
                project.kept(c, chat_id),
                workspaces.mounts_of(c, chat),
                store.path_to(c, chat["active_leaf_id"]),
                store.settings_for(c, chat_id),
            )

        chat, row, mounts, path, settings = await self.db.run(look)
        found = (
            await asyncio.to_thread(
                project.look,
                mounts,
                chat,
                (self.agent.models.get(chat["model"] or settings["default_model"]) or {}).get("context_length"),
            )
            if users.current().computer
            else None
        )
        if read:
            await self.db.run(project.keep, chat_id, found, next((m["id"] for m in reversed(path) if m["compact"]), ""))
            row = found
        return {
            "on": settings["project_notes"],
            "used": row["shown"] if row else None,
            "there": found["shown"] if found else None,
            "changed": bool(found and (not row or row["mark"] != found["mark"]))
            or bool(row and row["text"] and not found and users.current().computer),
        }

    async def project(self, request: Request) -> Response:
        return JSONResponse(await self._project(request.path_params["id"], False))

    async def read_project(self, request: Request) -> Response:
        chat_id = request.path_params["id"]
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            return JSONResponse(await self._project(chat_id, True))

    async def branch(self, request: Request) -> Response:
        id, who = request.path_params["id"], users.current()

        def work(c):
            chat = store.get_chat(c, store.get_message(c, id)["chat_id"])
            workspaces.may_put(c, who, {k: chat[k] for k in workspaces.KEYS})
            return store.branch_chat(c, id)

        return JSONResponse(await self.db.run(work), status_code=201)

    async def delete_message(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        chat_id = await self._chat_of(message_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            async with self.tidy(chat_id):
                await self.db.run(store.delete_message, message_id, request.query_params.get("below") == "1")
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def approve(self, request: Request) -> Response:
        body = await body_of(request)
        if body.get("decision") not in ("once", "always", "always_chat", "always_server", "deny", "hold"):
            raise HTTPException(400, "Unknown decision")
        args, reason = body.get("args"), body.get("reason", "")
        if args is not None and not isinstance(args, dict):
            raise HTTPException(400, "The arguments must be one JSON object")
        if not isinstance(reason, str) or len(reason) > 2000:
            raise HTTPException(400, "The reason must be text of at most 2,000 characters")
        await self._may_decide(request.path_params["id"], body)
        await self.agent.decide(
            request.path_params["id"],
            text_of(body, "call_id"),
            body["decision"],
            args,
            reason.strip(),
            body.get("answers"),
        )
        return JSONResponse({"ok": True})

    async def recommend(self, request: Request) -> Response:
        """What the model thinks of a call that waits. It decides nothing."""
        await self.agent.recommend(request.path_params["id"], text_of(await body_of(request), "call_id"))
        return JSONResponse({"ok": True})

    async def _may_decide(self, chat_id: str, body: dict[str, Any]) -> None:
        """Anyone who may use the chat can say no, or yes once. What lasts is up to those who may change it, and the computer to those who may use it."""
        who, decision, given = (
            users.current(),
            body["decision"],
            body.get("answers") if isinstance(body.get("answers"), dict) else {},
        )
        if decision in ("deny", "hold"):
            return
        part = next(
            (p for p in getattr(self.agent.runs.get(chat_id), "parts", []) if p.get("call_id") == body.get("call_id")),
            None,
        )
        if part and not who.may_use(part["server"]):
            raise users.Forbidden(
                "You may not allow this, because it uses files or programs of this computer. You can only deny it."
            )
        lasting = given.get("access") if part and (part.get("ask") or {}).get("kind") != "question" else None
        lasting = lasting if isinstance(lasting, list) else [lasting]  # The page sends a list, also for one choice.
        if (decision in ("always", "always_server") or "always" in lasting) and not who.admin:
            raise users.Forbidden("Only the person who runs CalHarness can allow this in every chat.")
        if decision == "always_chat" or "chat" in lasting:
            await self.db.run(lambda c: users.Access(c, who).need("chat", chat_id, users.FULL))

    # --- tool servers -----------------------------------------------------

    async def list_servers(self, request: Request) -> Response:
        found = await self.sources.describe()
        if not (who := users.current()).admin:  # Not how they are started.
            found = {
                **found,
                "file": "",
                "problem": "",
                "servers": [
                    {**s, "config": None, "output": "", "error": ""} for s in found["servers"] if who.may_use(s["id"])
                ],
            }
        return JSONResponse(found)

    async def add_servers(self, request: Request) -> Response:
        """Adds pasted JSON. Refuses names that exist, so nothing is replaced by accident."""
        found = mcp_config.parse(text_of(await body_of(request), "json"))
        return await self._add(found)

    async def _add(self, found: mcp_config.Servers) -> Response:
        if not found:
            raise HTTPException(400, "There are no servers in this text")
        if taken := sorted(set(found) & set(self.sources.host.config)):
            raise HTTPException(400, f"Already there: {', '.join(taken)}. Edit it instead, or use another name.")
        for name, config in found.items():
            mcp_config.check(name, config)
            if config.get("disabled") is True:
                await self.db.run(store.set_server_options, name, {"enabled": False})
        await self.sources.host.save(found)
        return JSONResponse(await self.sources.describe(), status_code=201)

    def _known_server(self, request: Request) -> str:
        name = request.path_params["name"]
        if name not in self.sources.host.config:
            raise HTTPException(404, "There is no server with this name")
        return name

    async def edit_server(self, request: Request) -> Response:
        name = self._known_server(request)
        try:
            config = json.loads(text_of(await body_of(request), "json"))
        except ValueError as error:
            raise HTTPException(400, f"This is not valid JSON: {error}") from error
        await self.sources.host.save({name: config})
        return JSONResponse(await self.sources.describe())

    async def server_options(self, request: Request) -> Response:
        name, body = request.path_params["name"], await body_of(request)
        if name not in self.sources.builtin:
            self._known_server(request)
        kinds = {"enabled": bool, "by_default": bool, "notes": bool, "loading": str}
        if any(type(v) is not kinds.get(k) for k, v in body.items()) or body.get("loading", "auto") not in (
            "auto",
            "always",
            "demand",
        ):
            raise HTTPException(400, "Unknown option")
        await self.db.run(store.set_server_options, name, body)
        await self.sources.host.sync()
        return JSONResponse(await self.sources.describe())

    async def restart_server(self, request: Request) -> Response:
        await self.sources.host.sync({self._known_server(request)})
        return JSONResponse(await self.sources.describe())

    async def delete_server(self, request: Request) -> Response:
        await self.sources.host.save({self._known_server(request): None})
        return JSONResponse(await self.sources.describe())

    async def _lm_studio_servers(self) -> mcp_config.Servers:
        file = mcp_config.lm_studio_file()
        return await asyncio.to_thread(mcp_config.read, file) if file else {}

    async def preview_import(self, request: Request) -> Response:
        out = []
        for name, config in (await self._lm_studio_servers()).items():
            try:
                mcp_config.check(name, config)
                out.append({"name": name, "config": mcp_config.mask(config), "problem": ""})
            except ConfigError as error:
                out.append({"name": name, "config": None, "problem": str(error)})
            if name in self.sources.host.config:
                out[-1]["problem"] = "Already in CalHarness"
        return JSONResponse(out)

    async def run_import(self, request: Request) -> Response:
        names = (await body_of(request)).get("names")
        if not isinstance(names, list) or not names:
            raise HTTPException(400, "Choose at least one server")
        available = await self._lm_studio_servers()
        return await self._add({n: available[n] for n in names if n in available})

    async def set_permission(self, request: Request) -> Response:
        body = await body_of(request)
        """Whether tools may run without asking, or with `limit` how many seconds they wait for the user (null: as in general)."""
        server, policy = text_of(body, "server"), None if "limit" in body else text_of(body, "policy")
        limit = body.get("limit")
        if limit is not None and (type(limit) is not int or not 0 <= limit <= 86_400):
            raise HTTPException(400, "The time to answer must be a whole number of seconds up to one day")
        tools = body["tools"] if "tools" in body else [text_of(body, "tool")]
        if not isinstance(tools, list) or not all(isinstance(t, str) and t for t in tools):
            raise HTTPException(400, "tools must be a list of names")

        def work(c):
            if policy is None:
                names = {f"{server}/{tool}" for tool in tools}
                kept = {k: v for k, v in store.get_settings(c)["answer_limits"].items() if k not in names}
                store.put_value(c, "answer_limits", {**kept, **({} if limit is None else dict.fromkeys(names, limit))})
                return
            for tool in tools:
                store.set_permission(c, server, tool, policy, self.sources.default(server, tool))

        await self.db.run(work)
        return JSONResponse(await self.sources.describe())

    # --- files ------------------------------------------------------------

    # --- plugins ----------------------------------------------------------

    async def _plugins(self, request: Request) -> Response:
        """In general, or with ?chat= as they are in that chat."""
        chat = request.query_params.get("chat")
        return JSONResponse(self.plugins.describe(await self.db.run(store.get_chat, chat) if chat else None))

    async def reload_plugins(self, request: Request) -> Response:
        await self.plugins.sync()
        return await self._plugins(request)

    async def change_plugin(self, request: Request) -> Response:
        id, body = request.path_params["id"], await body_of(request)
        if chat := request.query_params.get("chat"):
            await self.plugins.change_in_chat(id, await self.db.run(store.get_chat, chat), body)
        else:
            await self.plugins.change(id, body)
        return await self._plugins(request)

    # --- the user's own words for plugins and servers ---

    def _telling(self) -> dict[str, tuple[str, str, dict[str, str]]]:
        """Everything that has such texts: (name, kind, texts)."""
        plugins = {
            f"{PLUGIN_TOOLS}{p.id}": (p.name, "plugin", self.plugins.originals(p))
            for p in self.plugins.all.values()
            if p.module
        }
        return {
            **{id: (s.title, "server", self.sources.originals(id)) for id, s in self.sources.host.servers.items()},
            **plugins,
        }

    def _teller(self, request: Request) -> tuple[str, str, str, dict[str, str]]:
        id = request.path_params["source"]
        if not (found := self._telling().get(id)):
            raise store.NotFound("This plugin or server is not on.")
        return id, *found

    async def changed_texts(self, request: Request) -> Response:
        """Where the user has own texts for an original that is another one now."""
        texts = self.sources.texts
        return JSONResponse(
            {
                "changed": [
                    {"source": id, "name": name, "kind": kind, "count": n}
                    for id, (name, kind, originals) in self._telling().items()
                    if (n := texts.changed(id, originals))
                ]
            }
        )

    async def own_texts(self, request: Request) -> Response:
        id, name, kind, originals = self._teller(request)
        return JSONResponse({"source": id, "name": name, "kind": kind, "texts": self.sources.texts.rows(id, originals)})

    async def save_text(self, request: Request) -> Response:
        id, _, _, originals = self._teller(request)
        body = await body_of(request)
        key = text_of(body, "key")
        if body.get("seen") is True:
            if key not in originals:
                raise store.Invalid("The plugin or server has no such text any more")
            await self.sources.texts.seen(id, key, originals[key])
        else:
            await self.sources.texts.save(id, key, originals.get(key), body.get("how"), body.get("text"))
        return await self.own_texts(request)

    async def text_desk(self, request: Request) -> Response:
        """The chat beside these texts. POST says what the window has now, before the model goes on with it. Both answer with the drafts as they are."""
        id, name, kind, originals = self._teller(request)
        if request.method == "GET":
            desk = self.agent.desks.of.get(request.query_params.get("chat") or "")
            if not desk or desk.source != id:
                raise store.NotFound("There is no such chat any more")
            return JSONResponse({"drafts": desk.drafts})
        body, who, chat_id = await body_of(request), users.current(), request.query_params.get("chat")
        if not chat_id:
            raise HTTPException(400, "chat is required")
        try:
            drafts = text_desk.drafts_of(body.get("drafts"), originals)
        except ValueError:
            raise HTTPException(400, "drafts has how and text for each key") from None
        await self.db.run(lambda c: users.Access(c, who).need("chat", chat_id, users.FULL))
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            if not await self.db.is_unsaved(chat_id):
                raise store.Invalid("Only a temporary chat can work on these texts")
            if chat_id not in self.agent.desks.of:
                quiet = {
                    "servers": [],
                    "ui_mode": "off",
                    "system_prompt": text_desk.PROMPT.format(
                        kind="plugin" if kind == "plugin" else "MCP server", name=name
                    ),
                    "overrides": {
                        "suggestions": False,
                        "project_notes": False,
                        "plugins": {p: {"enabled": False} for p in self.plugins.all},
                    },
                }
                await self.db.run(store.update_chat, chat_id, quiet)
            before = self.agent.desks.of.get(chat_id)
            own = {k: o for k, o in self.sources.texts.own.get(id, {}).items() if k in originals}
            saved = {k: {"how": o["how"], "text": o["text"]} for k, o in own.items() if o["how"]}
            bases = {k: o["base"] for k, o in own.items() if o["how"] and plain(o["base"]) != plain(originals[k])}
            desk = text_desk.Desk(
                id, name, originals, saved, drafts, bases, {k: o.get("earlier", []) for k, o in own.items()}
            )
            if (
                before and before.drafts == drafts and before.saved == saved and before.originals == originals
            ):  # Nothing happened but the chat, so that can still be undone, and what was merged stays that.
                desk.history, desk.settled = before.history, before.settled
            self.agent.desks.of[chat_id] = desk
        return JSONResponse({"drafts": drafts})

    async def improve_texts(self, request: Request) -> Response:
        """Suggestions from the difference between the originals and what the window has now. Nothing when there is none."""
        id, name, kind, originals = self._teller(request)
        body = await body_of(request)
        try:
            drafts = text_desk.drafts_of(body.get("drafts"), originals)
        except ValueError:
            raise HTTPException(400, "drafts has how and text for each key") from None
        own = self.sources.texts.own.get(id, {})
        now = {
            k: joined(drafts.get(k) or own.get(k) or {"how": "", "text": ""}, original)
            for k, original in originals.items()
        }
        diffs = {k: changes(original, now[k]) for k, original in originals.items() if now[k] != original}
        diffs |= {
            f"{k}: what an update changed in the original since, which may be missing in the user's text": changes(
                own[k]["base"], originals[k]
            )
            for k in [*diffs]
            if k in own and own[k]["how"] == "replace" and plain(own[k]["base"]) != plain(originals[k])
        }
        if not diffs:
            return JSONResponse({"suggestions": []})
        try:
            return JSONResponse(
                {
                    "suggestions": await self.agent.background.improvements(
                        text_of(body, "model"),
                        "plugin" if kind == "plugin" else "MCP server",
                        name,
                        diffs,
                        list(originals.values()),
                    )
                }
            )
        except TimeoutError:
            raise HTTPException(504, "The model took too long.") from None

    async def compare_text(self, request: Request) -> Response:
        """How a text that is not saved yet differs from the original."""
        id, _, _, originals = self._teller(request)
        body = await body_of(request)
        original, how, text = originals.get(text_of(body, "key")) or "", body.get("how"), body.get("text")
        if how not in ("", *HOW) or not isinstance(text, str):
            raise store.Invalid("how and text are needed")
        return JSONResponse({"changes": changes(original, joined({"how": how, "text": text}, original))})

    async def plugin_choices(self, request: Request) -> Response:
        return JSONResponse(await self.plugins.choices(request.path_params["id"]))

    async def plugin_read(self, request: Request) -> Response:
        try:
            data = base64.b64decode(text_of(await body_of(request), "data"), validate=True)
        except ValueError:
            raise HTTPException(400, "This file did not arrive whole") from None
        return JSONResponse(await self.plugins.read(request.path_params["id"], data))

    async def plugin_progress(self, request: Request) -> Response:
        """How far the jobs of plugins below this message are."""
        return JSONResponse(self.plugins.progress(request.path_params["id"]), headers={"Cache-Control": "no-store"})

    async def made(self, request: Request) -> Response:
        """What plugins made in a chat, or in all chats of a workspace that this user sees."""
        id, who, whole = request.path_params["id"], users.current(), request.url.path.startswith("/api/workspaces/")
        given = request.query_params.get("limit", "60")
        limit = min(max(int(given), 1), 2000) if given.isdecimal() else 60

        def work(c):
            if not whole:
                return store.made(c, [store.get_chat(c, id)], limit)
            access = users.Access(c, who)
            return store.made(
                c, access.all([chat for chat in store.list_chats(c) if chat["workspace_id"] == id]), limit
            )

        found, expected = await self.db.run(work), await self.plugins.expected()
        for one in found["items"]:
            one.update(expected.get(one["id"], {}))
        return JSONResponse(
            {**found, "paused": who.id in self.plugins.lines.paused}, headers={"Cache-Control": "no-store"}
        )

    async def move_made(self, request: Request) -> Response:
        """One that waits goes before another one, to the front ("") or to the end (null)."""
        body = await body_of(request)
        id, before = body.get("id"), body.get("before")
        if not isinstance(id, str) or not isinstance(before, str | None):
            raise HTTPException(400, "id and before name what waits")
        if not self.plugins.lines.move(users.current().id, id, before):
            raise HTTPException(409, "It does not wait any more.")
        await self.db.run(store.put_value, "made_order", self.plugins.lines.order())
        return JSONResponse({"ok": True})

    async def pause_made(self, request: Request) -> Response:
        """What this user has waiting is held back. The one that is being made goes on."""
        on = (await body_of(request)).get("paused")
        if not isinstance(on, bool):
            raise HTTPException(400, "paused must be true or false")
        self.plugins.lines.pause(users.current().id, on)
        await self.db.run(store.put_value, "made_paused", sorted(self.plugins.lines.paused))
        return JSONResponse({"paused": on})

    async def pictures(self, request: Request) -> Response:
        """The same as single pictures for the page that shows them, see gallery.py."""
        id, who, whole = request.path_params["id"], users.current(), request.url.path.startswith("/api/workspaces/")
        words, limit = gallery.asked(request.query_params)

        def work(c):
            chats = (
                users.Access(c, who).all([chat for chat in store.list_chats(c) if chat["workspace_id"] == id])
                if whole
                else [store.get_chat(c, id)]
            )
            return gallery.of_chats(c, chats, words)

        return JSONResponse(
            await asyncio.to_thread(gallery.page, self.config.media_dir, await self.db.run(work), limit),
            headers={"Cache-Control": "no-store"},
        )

    async def share_extra(self, request: Request) -> Response:
        message_id, shared = request.path_params["id"], (await body_of(request)).get("shared")
        if not isinstance(shared, bool):
            raise HTTPException(400, "shared must be true or false")
        await self.db.run(store.share_extra, message_id, request.path_params["extra"], shared)
        await self.agent.publish_state(await self._chat_of(message_id))
        return JSONResponse({"ok": True})

    async def drop_extra(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        await self.db.run(store.drop_extra, message_id, request.path_params["extra"])
        self.tasks.forget_job(request.path_params["extra"])
        await self.agent.publish_state(await self._chat_of(message_id))
        return JSONResponse({"ok": True})

    async def drop_pictures(self, request: Request) -> Response:
        """Deletes one picture that a plugin made, or all from one start, wherever this chat and the Library have it."""
        message_id, name, who = request.path_params["id"], request.path_params["name"], users.current()
        chat_id = await self._chat_of(message_id)

        def work(c):
            gone = store.drop_pictures(c, message_id, request.path_params["extra"], "" if name == "all" else name)
            return gone, [] if store.get_chat(c, chat_id)["temporary"] else library.remove_pictures(
                c, chat_id, gone, who.id if who else ""
            )

        gone, versions = await self.db.run(work)
        self.tasks.forget_job(request.path_params["extra"])
        await asyncio.to_thread(library.clean_up, self.config.library_dir, versions)
        rest = asyncio.create_task(self._delete_files(chat_id, gone))
        self.deleting.add(rest)
        rest.add_done_callback(self.deleting.discard)
        if chat_id not in self.agent.runs:
            await rest
        await self.agent.publish_state(chat_id)
        return JSONResponse({"ok": True})

    async def _delete_files(self, chat_id: str, gone: set[str]) -> None:
        """The files of deleted pictures. A reply that is being written may still read them, and saves its own text at its end, so it is waited for."""
        while True:
            if (run := self.agent.runs.get(chat_id)) and run.task:
                await asyncio.wait([run.task])
            async with self.agent.locks[chat_id]:  # No reply begins meanwhile.
                if chat_id in self.agent.runs:
                    continue
                await self.db.run(store.without_pictures, chat_id, gone)
                async with self.tidy(names={u.removeprefix("/api/media/") for u in gone}, leaves_nothing=True):
                    return

    async def stop_extra(self, request: Request) -> Response:
        self.plugins.stop(request.path_params["id"], request.path_params["extra"])
        return JSONResponse({"ok": True}, status_code=202)

    async def extra_again(self, request: Request) -> Response:
        message_id = request.path_params["id"]
        await self.plugins.again(message_id, request.path_params["extra"])
        await self.outbox.picture_again(await self._chat_of(message_id))
        return JSONResponse({"ok": True}, status_code=202)

    async def _unfinished(self) -> list[dict[str, Any]]:
        """Only in the workspaces of this user, and only those that are open."""
        who = users.current()

        def work(c):
            access = users.Access(c, who)
            return store.unfinished(
                c,
                [
                    chat
                    for chat in store.list_chats(c)
                    if not access.locked(chat["workspace_id"])
                    and access.workspace(chat["workspace_id"]) == users.OWN
                    and access.chat(chat)
                ],
            )

        return await self.db.run(work)

    async def unfinished(self, request: Request) -> Response:
        return JSONResponse({"items": await self._unfinished()}, headers={"Cache-Control": "no-store"})

    async def finish_jobs(self, request: Request) -> Response:
        """What was cut off when CalHarness closed: all of it once more, or not."""
        run = (await body_of(request)).get("run")
        if not isinstance(run, bool):
            raise store.Invalid("run must be true or false")
        begun, problem = 0, ""
        items = await self._unfinished()
        for one in items:
            if run:
                try:
                    await self.plugins.again(one["message"], one["id"])
                    await self.outbox.picture_again(one["chat_id"])
                    begun += 1
                except PluginError as error:  # It stays as it is, and is asked about again.
                    problem = str(error)
            else:
                await self.db.run(store.leave_unfinished, one["message"], one["id"])
        # They begin in the order they had, so when they began says it from now on.
        over = {one["id"] for one in items}
        await self.db.run(
            lambda c: store.put_value(
                c, "made_order", [id for id in store.get_value(c, "made_order", []) if id not in over]
            )
        )
        return JSONResponse({"begun": begun, "problem": problem})

    async def _review(self, chat_id: str, message_id: str, extra_ids: list[str], title: str, question: str) -> None:
        """Lets the model look at what a plugin just made, if the chat still ends there. Otherwise it goes with the next message. What was started together comes together."""

        def work(c):
            if store.get_chat(c, chat_id)["active_leaf_id"] != message_id:
                return None
            made = [e for e in store.get_message(c, message_id)["extras"] or [] if e["id"] in extra_ids]
            about = (
                {
                    "message": message_id,
                    "title": made[0]["label"][:200] + (f" and {len(made) - 1} more" if len(made) > 1 else ""),
                    "text": title,
                }
                if made
                else None
            )  # The pictures themselves are in the message.
            user = store.add_message(
                c,
                chat_id,
                message_id,
                "user",
                [
                    *(p for id in extra_ids for p in store.attach_extra(c, message_id, id)),
                    {"type": "context", "text": question, "title": title, **({"about": about} if about else {})},
                ],
            )
            return store.add_message(c, chat_id, user["id"], "assistant", [], status="streaming")

        # A tool can start something that is finished before the reply that called it.
        while (run := self.agent.runs.get(chat_id)) and run.message_id == message_id:
            await asyncio.sleep(0.2)
        try:
            async with self.agent.locks[chat_id]:
                if chat_id not in self.agent.runs and (reply := await self.db.run(work)):
                    await self._begin(reply)
        except store.NotFound:
            pass  # The chat was deleted meanwhile.

    async def plugin_command(self, request: Request) -> Response:
        """Runs a command of a plugin, which the user picked in the command palette."""
        body = await body_of(request)
        text = body.get("text", "")
        if not isinstance(text, str) or len(text) > attachments.TEXT_LIMIT:
            raise HTTPException(400, "The text is too long")
        await self.plugins.command(request.path_params["id"], text_of(body, "plugin"), text_of(body, "command"), text)
        return JSONResponse({"ok": True}, status_code=202)

    async def run_plugin(self, request: Request) -> Response:
        body = await body_of(request)
        if "of" in body:
            number = body.get("number", 1)
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise HTTPException(400, "number says which picture of the run")
            return JSONResponse(
                await self.plugins.of_picture(
                    request.path_params["id"],
                    text_of(body, "plugin"),
                    text_of(body, "action"),
                    text_of(body, "of"),
                    number,
                ),
                status_code=202,
            )
        if "source" in body:
            data = body.get("data") or {}
            text = text_of(body, "text")
            pictures = body.get("pictures") or []
            if (
                not isinstance(pictures, list)
                or len(pictures) > PICTURE_LIMIT
                or not all(isinstance(p, str) for p in pictures)
            ):
                raise HTTPException(400, f"pictures are the ids of at most {PICTURE_LIMIT} pictures")
            if not isinstance(data, dict) or len(text) + len(json.dumps(data)) > attachments.TEXT_LIMIT:
                raise HTTPException(400, "That is too much, or not of the right kind")
            begun = await self.plugins.component(
                request.path_params["id"],
                text_of(body, "plugin"),
                text_of(body, "action"),
                text,
                text_of(body, "title")[:200],
                text_of(body, "source")[:200],
                data,
                pictures,
            )
            return JSONResponse(begun, status_code=202)
        begun = await self.plugins.start(
            request.path_params["id"], *(text_of(body, k) for k in ("plugin", "action", "label", "text"))
        )
        return JSONResponse(begun, status_code=202)

    async def plugin_think(self, request: Request) -> Response:
        """A component of a plugin asks the model something, beside the chat. When the page no longer waits for it, the model stops too."""
        body = await body_of(request)
        data = body.get("data")
        if not isinstance(data, dict) or len(json.dumps(data)) > attachments.TEXT_LIMIT:
            raise HTTPException(400, "That is too much, or not of the right kind")
        return await self._while_there(
            request,
            self.plugins.think(request.path_params["id"], text_of(body, "plugin"), data, self.agent.background.beside),
        )

    async def _while_there(self, request: Request, doing: Any) -> Response:
        """Stops the work when nobody waits for its answer any more."""
        work = asyncio.create_task(doing)
        try:
            while not (await asyncio.wait({work}, timeout=0.5))[0]:
                if await request.is_disconnected():
                    return Response(status_code=499)
            return JSONResponse(work.result())
        except TimeoutError:
            raise HTTPException(504, "The model took too long.") from None
        finally:
            work.cancel()

    async def panels(self, request: Request) -> Response:
        """The cards of plugins in a reply as data, for programs that cannot run their components."""
        return JSONResponse({"panels": await self.cards.all(request.path_params["id"])})

    async def change_panel(self, request: Request) -> Response:
        body = await body_of(request)
        return JSONResponse(
            await self.cards.change(request.path_params["id"], request.path_params["panel"], body.get("state"))
        )

    async def press_panel(self, request: Request) -> Response:
        body = await body_of(request)
        return await self._pressed(
            request,
            self.cards.press(
                request.path_params["id"], request.path_params["panel"], text_of(body, "action"), *_row_and_said(body)
            ),
        )

    async def _pressed(self, request: Request, doing: Any) -> Response:
        answer = await self._while_there(request, doing)
        if answer.status_code == 200:
            answer.status_code = 202
        return answer

    @staticmethod
    def _which_page(request: Request) -> tuple[str, str, str, str]:
        """(chat or workspace, its id, the plugin, the page)."""
        return "chat" if request.url.path.startswith("/api/chats/") else "workspace", *(
            request.path_params[k] for k in ("id", "plugin", "page")
        )

    async def page_of_plugin(self, request: Request) -> Response:
        """A page a plugin has for a chat or a workspace, as data. The steps below it are in `path`, once for each."""
        return JSONResponse(
            await self.pages.show(*self._which_page(request), request.query_params.getlist("path")),
            headers={"Cache-Control": "no-store"},
        )

    async def change_page(self, request: Request) -> Response:
        body = await body_of(request)
        return JSONResponse(
            await self.pages.change(*self._which_page(request), body.get("path", []), body.get("state"))
        )

    async def press_page(self, request: Request) -> Response:
        body = await body_of(request)
        return await self._pressed(
            request,
            self.pages.press(
                *self._which_page(request), body.get("path", []), text_of(body, "action"), *_row_and_said(body)
            ),
        )

    async def plugin_file(self, request: Request) -> Response:
        plugin = self.plugins.all.get(request.path_params["id"])
        path = plugin.ui_file(request.path_params["file"]) if plugin else None
        if not path:
            raise HTTPException(404, "Not found")
        kind = "text/javascript" if path.suffix == ".js" else "text/css"
        return FileResponse(
            path, media_type=kind, headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
        )

    async def media_file(self, request: Request) -> Response:
        """The picture, or with `/small` at the end one for a grid of them."""
        name = request.path_params["name"]
        found = media.find(self.config.media_dir, name)
        behind = await self._seen_in({name}) if found else {}
        if name not in behind:
            raise HTTPException(404, "Not found")
        # Someone else in the same browser has another cookie, and so does not get it from what the browser kept.
        # One of a workspace with a password is not kept at all: it must be gone when that is locked again.
        keep = (
            {"Cache-Control": "no-store"}
            if behind[name]
            else {"Cache-Control": "private, max-age=31536000, immutable", "Vary": "Cookie"}
        )
        if request.url.path.endswith("/small") and (less := await gallery.small(found[0])):
            return Response(less, media_type="image/webp", headers=keep)
        return FileResponse(found[0], media_type=found[1], headers=keep)

    async def media_about(self, request: Request) -> Response:
        """How large the file is, whether it was compressed, and what it says of how it was made. `may`: whether this user can compress it."""
        name = request.path_params["name"]
        if name not in await self.pictures_for({name}) or not (
            told := await asyncio.to_thread(compress.about, self.config.media_dir, name)
        ):
            raise HTTPException(404, "Not found")
        return JSONResponse(
            {
                **told,
                "may": name.endswith(".png") and not told["compressed"] and await compress.is_theirs(self.db, name),
                "made": await gallery.how_made(media.find(self.config.media_dir, name)[0]),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def compress_picture(self, request: Request) -> Response:
        name = request.path_params["name"]
        if name not in await self.pictures_for({name}):
            raise HTTPException(404, "Not found")
        if not await compress.is_theirs(self.db, name):
            raise HTTPException(
                403, "You cannot compress this picture."
            )  # Not why, or they would learn that someone else has it.
        try:
            before, after = await self.compressor.compress(name)
        except compress.Kept as why:
            raise HTTPException(409, f"It stays a PNG. {why}") from None
        return JSONResponse({"before": before, "size": after, "compressed": True, "may": False})

    async def compress_all(self, request: Request) -> Response:
        """How much could be saved, for administrators. POST does it now, DELETE stops that."""
        if request.method == "POST":
            self.compressor.start_all()
        elif request.method == "DELETE":
            self.compressor.stop_all()
            await asyncio.sleep(0)
        return JSONResponse(await self.compressor.state())

    async def pictures_for(self, names: set[str]) -> set[str]:
        """Those that the user at hand may see: from their own Libraries, from chats they can read, and what they just brought.
        The address alone is not enough."""
        return set(await self._seen_in(names))

    async def _seen_in(self, names: set[str]) -> dict[str, str]:
        """The same, each with the workspace whose password opened it, or "" if it is also to be seen without one."""
        who, at = users.current(), time.monotonic()
        if not names or who is None:
            return {}
        known = {n: self.seen[who.id, n][1] for n in names if at - self.seen.get((who.id, n), (-1e9,))[0] < 20}
        found: dict[str, str] = {}
        if (
            known
        ):  # Where it was seen may have got a password since, may be locked by now, or may be so for this session only.
            access = await self.db.run(lambda c: users.Access(c, who))
            found = {
                n: place if access.workspaces.get(place, {}).get("password") else ""
                for n, place in known.items()
                if not access.locked(place)
            }

        opened: set[str] = set()  # Workspaces that have a password, and are open.

        def look(c, name: str, everywhere: bool) -> tuple[str | None, bool]:
            """The workspace where they may see it, best one without a password, and whether it is somewhere that is locked."""
            access, behind, locked = users.Access(c, who), None, False
            password = lambda place: bool(access.workspaces.get(place, {}).get("password"))  # noqa: E731
            places = (
                [
                    r["workspace_id"]
                    for r in c.execute(
                        "SELECT DISTINCT i.workspace_id FROM library_versions v JOIN library_items i ON i.id = v.item_id WHERE v.media = ?",
                        (name,),
                    )
                ]
                if everywhere
                else []
            )
            for place in places:
                if access.workspace(place) != users.OWN:
                    continue
                if access.locked(place):
                    locked = True
                elif not password(place):
                    return place, locked
                else:
                    opened.add(behind := place)
            checked: dict[str, dict[str, Any] | None] = {}
            for r in c.execute(
                "SELECT chat_id, parts, extras FROM messages WHERE instr(parts, ?1) OR instr(coalesce(extras, ''), ?1)"
                " UNION ALL SELECT chat_id, attachments, NULL FROM queue WHERE instr(attachments, ?1)",
                (name,),
            ):
                if r["chat_id"] not in checked:
                    chat = store.get_chat(c, r["chat_id"])
                    checked[r["chat_id"]] = chat if access.chat(chat) else None
                if (chat := checked[r["chat_id"]]) and name in media.shown_in(
                    json.loads(r["parts"]), json.loads(r["extras"] or "null")
                ):
                    if access.locked(place := chat["workspace_id"]):
                        locked = True
                    elif not password(place):
                        return place, locked
                    else:
                        opened.add(behind := place)
            return behind, locked

        for name in names - found.keys():
            with unsaved(False):
                behind, locked = await self.db.run(look, name, True)
            if behind is None:
                with unsaved():
                    behind, more = await self.db.run(look, name, False)
                locked = locked or more
            if behind is None and not locked and name in self.uploads.get(who.id, ()):  # Not in a message yet.
                found[name] = ""
            elif behind is not None:
                self.seen[who.id, name] = (at, behind)
                found[name] = behind if behind in opened else ""
        return found

    def folders_of(self, c, who: users.Who | None, locked: bool = False) -> list[str]:
        """Those a user may see pictures from. The page does not say which chat it is for. `locked`: also those of workspaces that are."""
        if who is None:
            return []
        access = users.Access(c, who)
        mine = [
            r["path"]
            for r in c.execute("SELECT * FROM mounts")
            if access.workspace(r["workspace_id"])
            and "r" in r["access"]
            and (locked or not access.locked(r["workspace_id"]))
        ]
        for id, folders in (
            store.get_value(c, "chat_folders", {}).items() if who.computer else ()
        ):  # Allowed for one chat of theirs.
            chat = c.execute("SELECT * FROM chats WHERE id = ?", (id,)).fetchone()
            if chat and access.chat(dict(chat)) == users.OWN and (locked or not access.locked(chat["workspace_id"])):
                mine += folders
        return [*(store.get_settings(c)["image_folders"] if who.admin else []), *mine]

    async def local_image(self, request: Request) -> Response:
        folders = await self.db.run(self.folders_of, users.current())
        try:
            path, kind = await asyncio.to_thread(find_image, request.query_params.get("path", ""), folders)
        except Refused as error:
            raise HTTPException(404, str(error)) from error
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, no-cache"})

    # --- static files -----------------------------------------------------

    async def index(self, request: Request) -> Response:
        page = self.config.web_dir / "index.html"
        if not page.exists():
            return HTMLResponse(
                "<h1>The web build is missing</h1><p>Close CalHarness and run start-web.bat or start-web.sh, which build it.</p>",
                500,
            )
        who = users.current()
        settings, title = await self.db.run(
            lambda c: (store.get_settings(c, who.id if who else None), store.title(c, who is not None))
        )
        text = await asyncio.to_thread(page.read_text, "utf-8")
        # A shared chat is not the app, so it cannot be installed.
        app = "" if request.url.path.startswith("/s/") else INSTALL
        return HTMLResponse(
            text.replace("<title>CalHarness</title>", f"{app}<title>{html.escape(title)}</title>", 1),
            headers={
                "Content-Security-Policy": content_security_policy(settings["load_remote_images"]),
                "Cache-Control": "no-cache",
            },
        )

    async def manifest(self, request: Request) -> Response:
        """What a browser needs to install the page as an app. Chrome asks for PNG icons of these two sizes."""
        title = await self.db.run(lambda c: store.title(c, users.current() is not None))
        icon = lambda name, size, use: {  # noqa: E731
            "src": f"/icon-{name}.png",
            "sizes": f"{size}x{size}",
            "type": "image/png",
            "purpose": use,
        }
        return JSONResponse(
            {
                "id": "/",
                "name": title,
                "short_name": title,
                "start_url": "/",
                "scope": "/",
                "display": "standalone",
                "background_color": "#2a1e17",
                "icons": [icon("192", 192, "any"), icon("512", 512, "any"), icon("full", 512, "maskable")],
            },
            headers={"Cache-Control": "no-cache"},
            media_type="application/manifest+json",
        )

    async def live(self, request: Request) -> Response:
        """The empty page that shows the model's own HTML and SVG."""
        return FileResponse(
            ROOT / "server" / "live.html",
            media_type="text/html",
            headers={
                "Content-Security-Policy": LIVE,
                "Cache-Control": "no-cache",
                "X-DNS-Prefetch-Control": "off",
            },
        )

    async def asset(self, request: Request) -> Response:
        root = self.config.web_dir.resolve()
        path: Path = (root / request.path_params["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(404, "Not found")
        cache = "public, max-age=31536000, immutable" if "assets" in path.relative_to(root).parts else "no-cache"
        return FileResponse(path, headers={"Cache-Control": cache})

    def routes(self) -> list[Route]:
        return self.users.guard(
            [
                *self.users.routes(),
                *invites.Invites(self.users).routes(),
                Route("/", self.index),
                Route("/app.webmanifest", self.manifest),
                Route(CERTIFICATE, self.certificate),
                Route("/api/https", self.https),
                Route("/live", self.live),
                Route("/s/{token}", self.links.page(self.index)),
                Route("/view/{chat}/{message}/{block}", self.index),
                *self.links.routes(),
                *self.tasks.routes(),
                Route("/api/status", self.status),
                Route("/api/variables", self.list_variables),
                *self.models.routes(),
                *self.memories.routes(),
                *self.workspaces.routes(),
                Route("/api/settings", self.get_settings),
                Route("/api/admin/settings", self.admin_settings, methods=["GET", "PATCH"]),
                Route("/api/settings", self.patch_settings, methods=["PATCH"]),
                Route("/api/judge/try", self.try_judge, methods=["POST"]),
                Route("/api/chats", self.list_chats),
                Route("/api/chats", self.create_chat, methods=["POST"]),
                Route("/api/chats/import", self.import_chat, methods=["POST"]),
                Route("/api/chats/import/picture", self.bring_picture, methods=["POST"]),
                Route("/api/chats/convert", self.convert_chat, methods=["POST"]),
                Route("/api/chats/{id}", self.get_chat),
                Route("/api/chats/{id}", self.patch_chat, methods=["PATCH"]),
                Route("/api/chats/{id}", self.delete_chat, methods=["DELETE"]),
                Route("/api/chats/{id}/files", self.chat_files),
                Route("/api/chats/{id}/events", self.events),
                Route("/api/chats/{id}/aside", self.ask_aside, methods=["POST"]),
                Route("/api/chats/{id}/keep", self.keep_chat, methods=["POST"]),
                Route("/api/chats/{id}/context", self.chat_context),
                Route("/api/chats/{id}/card", self.chat_card),
                Route("/api/chats/{id}/agents", self.chat_agents),
                Route("/api/chats/{id}/commands/{command}", self.read_command),
                Route("/api/chats/{id}/commands/{command}/stop", self.stop_command, methods=["POST"]),
                Route("/api/chats/{id}/size", self.chat_size),
                Route("/api/chats/{id}/export.{kind}", self.export_chat),
                Route("/api/chats/{id}/export", self.show_export),
                Route("/api/chats/{id}/export", self.run_export, methods=["POST"]),
                Route("/api/search", self.search),
                Route("/api/attachments", self.attach, methods=["POST"]),
                Route("/api/attachments/{name}", self.drop_attachment, methods=["DELETE"]),
                Route("/api/chats/{id}/send", self.send, methods=["POST"]),
                Route("/api/chats/{id}/memories", self.memory, methods=["POST"]),
                Route("/api/chats/{id}/memories/{number}", self.memory, methods=["PATCH", "DELETE"]),
                Route("/api/chats/{id}/suggest-title", self.suggest_title, methods=["POST"]),
                Route("/api/chats/{id}/compact", self.compact, methods=["POST"]),
                Route("/api/chats/{id}/compact", self.stop_compact, methods=["DELETE"]),
                Route("/api/chats/{id}/post-process", self.post_process, methods=["POST", "DELETE"]),
                Route("/api/messages/{id}/pin", self.pin, methods=["PUT"]),
                Route("/api/messages/{id}/whole", self.whole_file, methods=["PUT"]),
                Route("/api/messages/{id}/compact", self.edit_compact, methods=["PATCH", "DELETE"]),
                Route("/api/messages/{id}/compact", self.renew_compact, methods=["POST"]),
                Route("/api/chats/{id}/stop", self.stop, methods=["POST"]),
                Route("/api/chats/{id}/approve", self.approve, methods=["POST"]),
                Route("/api/chats/{id}/recommend", self.recommend, methods=["POST"]),
                Route("/api/servers", self.list_servers),
                Route("/api/servers", self.add_servers, methods=["POST"]),
                Route("/api/servers/import", self.preview_import),
                Route("/api/servers/import", self.run_import, methods=["POST"]),
                Route("/api/servers/{name}", self.edit_server, methods=["PUT"]),
                Route("/api/servers/{name}", self.server_options, methods=["PATCH"]),
                Route("/api/servers/{name}", self.delete_server, methods=["DELETE"]),
                Route("/api/servers/{name}/restart", self.restart_server, methods=["POST"]),
                Route("/api/about", self.about),
                Route("/api/restart", self.restart, methods=["POST"]),
                Route("/api/updates", self.updates_shown),
                Route("/api/updates", self.update, methods=["POST"]),
                Route("/api/updates/look", self.updates_look, methods=["POST"]),
                Route("/api/updates/answer", self.updates_answer, methods=["POST"]),
                Route("/api/permissions", self.set_permission, methods=["PUT"]),
                Route("/api/chats/{id}/command", self.plugin_command, methods=["POST"]),
                Route("/api/chats/{id}/accept", self.accept_plan, methods=["POST"]),
                Route("/api/chats/{id}/goal", self.set_goal, methods=["PUT"]),
                Route("/api/chats/{id}/goal", self.change_goal, methods=["PATCH"]),
                Route("/api/chats/{id}/goal", self.clear_goal, methods=["DELETE"]),
                Route("/api/chats/{id}/rewrite", self.get_rewrite),
                Route("/api/chats/{id}/rewrite", self.begin_rewrite, methods=["POST"]),
                Route("/api/chats/{id}/rewrite", self.change_rewrite, methods=["PATCH"]),
                Route("/api/chats/{id}/rewrite", self.drop_rewrite, methods=["DELETE"]),
                Route("/api/chats/{id}/rewrite/apply", self.apply_rewrite, methods=["POST"]),
                Route("/api/chats/{id}/plan", self.change_plan, methods=["PUT"]),
                Route("/api/chats/{id}/queue", self.pause_queue, methods=["PATCH"]),
                Route("/api/queue/{id}", self.change_queued, methods=["PATCH"]),
                Route("/api/queue/{id}", self.remove_queued, methods=["DELETE"]),
                Route("/api/queue/{id}/send", self.send_queued, methods=["POST"]),
                Route("/api/monitor/events", self.monitor_events),
                Route("/api/plugins", self._plugins),
                Route("/api/texts/{source}/improve", self.improve_texts, methods=["POST"]),
                Route("/api/texts/{source}/desk", self.text_desk, methods=["GET", "POST"]),
                Route("/api/texts", self.changed_texts),
                Route("/api/texts/{source}", self.own_texts),
                Route("/api/texts/{source}", self.save_text, methods=["PUT"]),
                Route("/api/texts/{source}", self.compare_text, methods=["POST"]),
                Route("/api/plugins/reload", self.reload_plugins, methods=["POST"]),
                Route("/api/plugins/{id}", self.change_plugin, methods=["PATCH"]),
                Route("/api/plugins/{id}/ui/{file}", self.plugin_file),
                Route("/api/plugins/{id}/choices", self.plugin_choices),
                Route("/api/plugins/{id}/read", self.plugin_read, methods=["POST"]),
                *(
                    route
                    for of in ("chats", "workspaces")
                    for route in (
                        Route(f"/api/{of}/{{id}}/pages/{{plugin}}/{{page}}", self.page_of_plugin, methods=["GET"]),
                        Route(f"/api/{of}/{{id}}/pages/{{plugin}}/{{page}}", self.change_page, methods=["PATCH"]),
                        Route(f"/api/{of}/{{id}}/pages/{{plugin}}/{{page}}/press", self.press_page, methods=["POST"]),
                    )
                ),
                Route("/api/chats/{id}/made", self.made),
                Route("/api/workspaces/{id}/made", self.made),
                Route("/api/made/move", self.move_made, methods=["POST"]),
                Route("/api/made/pause", self.pause_made, methods=["POST"]),
                Route("/api/chats/{id}/pictures", self.pictures),
                Route("/api/workspaces/{id}/pictures", self.pictures),
                Route("/api/messages/{id}/progress", self.plugin_progress),
                Route("/api/messages/{id}/panels", self.panels, methods=["GET"]),
                Route("/api/messages/{id}/panels/{panel}", self.change_panel, methods=["PATCH"]),
                Route("/api/messages/{id}/panels/{panel}/press", self.press_panel, methods=["POST"]),
                Route("/api/messages/{id}/plugin", self.run_plugin, methods=["POST"]),
                Route("/api/messages/{id}/think", self.plugin_think, methods=["POST"]),
                Route("/api/messages/{id}/pictures", self.add_picture, methods=["POST"]),
                Route("/api/messages/{id}/extras/{extra}/again", self.extra_again, methods=["POST"]),
                Route("/api/unfinished", self.unfinished),
                Route("/api/unfinished", self.finish_jobs, methods=["POST"]),
                Route("/api/messages/{id}/extras/{extra}/stop", self.stop_extra, methods=["POST"]),
                Route("/api/messages/{id}/extras/{extra}", self.share_extra, methods=["PATCH"]),
                Route("/api/messages/{id}/extras/{extra}", self.drop_extra, methods=["DELETE"]),
                Route("/api/messages/{id}/extras/{extra}/pictures/{name}", self.drop_pictures, methods=["DELETE"]),
                Route("/api/media/{name}", self.media_file),
                Route("/api/compress", self.compress_all, methods=["GET", "POST", "DELETE"]),
                Route("/api/media/{name}/file", self.media_about),
                Route("/api/media/{name}/small", self.media_file),
                Route("/api/media/{name}/compress", self.compress_picture, methods=["POST"]),
                Route("/api/messages/{id}", self.edit, methods=["PATCH"]),
                Route("/api/messages/{id}", self.delete_message, methods=["DELETE"]),
                Route("/api/messages/{id}/summarise", self.summarise, methods=["POST"]),
                Route("/api/messages/{id}/form-state", self.form_state, methods=["PUT"]),
                Route("/api/messages/{id}/regenerate", self.regenerate, methods=["POST"]),
                Route("/api/messages/{id}/continue", self.resume, methods=["POST"]),
                Route("/api/messages/{id}/undo-continue", self.undo_continue, methods=["POST"]),
                Route("/api/messages/{id}/activate", self.activate, methods=["POST"]),
                Route("/api/messages/{id}/files", self.undo_files, methods=["POST"]),
                Route("/api/file-changes", self.file_changes),
                Route("/api/file-changes", self.forget_changes, methods=["DELETE"]),
                Route("/api/chats/{id}/project", self.project),
                Route("/api/chats/{id}/project", self.read_project, methods=["POST"]),
                Route("/api/messages/{id}/branch", self.branch, methods=["POST"]),
                Route("/api/local-image", self.local_image),
                *self.library.routes(),
                Route("/{path:path}", self.asset),
            ]
        )


class WhereItLives:
    """Lets the work of a request see the chats in memory, when it is about one of them."""

    ID = re.compile(r"/api/(?:chats|messages|queue)/([0-9a-f]{32})(?:/|$)")

    def __init__(self, app: ASGIApp, db: Database, touch: Callable[[], None]):
        self.app, self.db, self.touch = app, db, touch

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["method"] != "GET":
            self.touch()  # Someone does something.
        found = self.ID.match(scope["path"])
        id = found[1] if found else Request(scope).query_params.get("chat", "")
        with unsaved(bool(id) and await self.db.is_unsaved(id)):
            await self.app(scope, receive, send)
        return None


def first_library(c, config: Config) -> None:
    """Files of messages from before there was a Library. Once: what the user takes out of it later stays out."""
    if not store.get_value(c, "library_filled"):
        library.adopt_chat(c, config.library_dir, config.media_dir)
        store.put_value(c, "library_filled", True)
    if not store.get_value(c, "library_made"):  # The same for pictures from before they were filed.
        library.file_all_made(c, config.library_dir, config.media_dir)
        store.put_value(c, "library_made", True)
    if not store.get_value(c, "library_facts"):  # And how they were made.
        library.note_facts(c)
        store.put_value(c, "library_facts", True)
    if not store.get_value(c, "library_described"):  # And their prompt is no description.
        library.drop_prompts(c)
        store.put_value(c, "library_described", True)
    if not store.get_value(c, "cut_off_marked"):
        store.ask_about_cut_off(c, store.now() - 12 * 3_600_000)
        store.put_value(c, "cut_off_marked", True)


def create_app(config: Config) -> Starlette:
    api = Api(config)

    @asynccontextmanager
    async def lifespan(app: Starlette):
        await api.db.open()
        await api.users.load()
        await api.db.run(store.mark_interrupted)
        await api.db.run(background_commands.mark_interrupted)
        await api.db.run(store.forget_folders)
        await api.db.run(first_library, config)
        api.plugins.lines.paused.update(await api.db.run(store.get_value, "made_paused", []))
        await api.finish_deleting()
        api.monitor.settings = await api.db.run(store.get_settings)
        api.monitor.rows.extend(await api.db.run(store.saved_requests))
        api.monitor.energy = {d.pop("day"): d for d in await api.db.run(store.energy)}
        api.monitor.save_energy = lambda *used: api.db.run(store.add_energy, *used)
        api.monitor.save = lambda row: api.db.run(store.save_request, row, KEPT_ROWS)
        api.llm.token, api.llm.rules = api.monitor.settings["lmstudio_token"], api.monitor.settings["model_rules"]
        if api.monitor.settings["delete_unused_files"]:
            await asyncio.to_thread(media.remove_unused, config.media_dir, await api.db.run(media.names_in_use))
        await api.links.sweep()
        await api.db.run(visits.forget, store.now())
        await api.sources.texts.load()
        await api.sources.host.sync()
        await api.plugins.sync()
        await api.proxied.open(secured)
        await asyncio.to_thread(media.settle, config.media_dir)
        api.describer.start()
        api.compressor.start()
        api.prompts.start()
        api.agent.background.begin()
        try:
            yield
        finally:
            for fetching in api.updating:
                fetching.cancel()
            await api.updates.close()
            await api.public.close()
            await api.proxied.close()
            await api.links.visits.close()
            await api.compressor.close()
            await api.describer.close()
            await api.prompts.close()
            await api.outbox.close()
            await api.background_agents.close()
            await api.commands.stop_all(why="interrupted")
            await api.goals.close()
            await api.rewriter.close()
            await api.agent.shutdown()
            await asyncio.gather(*api.deleting, return_exceptions=True)
            with unsaved():  # The rest goes with the memory. This takes their images away.
                for chat_id in await api.db.run(temporary.all_ids):
                    await api._end_chat(chat_id)
            await api.monitor.close()
            await api.plugins.close()
            await api.sources.host.close()
            await api.llm.close()
            await api.db.close()

    def failure(status: int, text: str = ""):
        async def handle(request: Request, error: Exception) -> Response:
            return JSONResponse({"error": text or str(error)}, status_code=status)

        return handle

    async def http_error(request: Request, error: HTTPException) -> Response:
        return JSONResponse({"error": error.detail}, status_code=error.status_code)

    app = Starlette(
        routes=api.routes(),
        middleware=[
            Middleware(OwnPages),
            Middleware(users.WhoIsThere, users=api.users),
            Middleware(WhereItLives, db=api.db, touch=api.describer.touch),
        ],
        exception_handlers={
            store.NotFound: failure(404),
            store.Invalid: failure(400),
            users.SignIn: failure(401, "Sign in first"),
            users.Forbidden: failure(403),
            users.Locked: failure(423),
            ConfigError: failure(400),
            PluginError: failure(400),
            attachments.Rejected: failure(400),
            transfer.BadFile: failure(400),
            Busy: failure(409),
            NoReply: failure(409),
            TooMuch: failure(413),
            LLMError: failure(502),
            HTTPException: http_error,
        },
        lifespan=lifespan,
        max_body_size=MAX_BODY,
    )
    app.state.api = api
    return app


def in_network(host: str) -> list[str]:
    """The addresses at which other computers find this one."""
    if host != "0.0.0.0":
        return [host]
    try:
        found = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        found = []
    return [a for a in found if not a.startswith(("127.", "169.254."))] or [socket.gethostname()]


def addresses(config: Config) -> list[tuple[str, str]]:
    """Every address the page can be opened at, and from where."""

    def of(scheme: str, host: str, port: int, more: list[str]) -> list[tuple[str, str]]:
        names = (
            []
            if host == "127.0.0.1"
            else in_network(host) + ([socket.gethostname().lower()] if host == "0.0.0.0" else []) + more
        )
        return [(f"{scheme}://{name}:{port}", "your network") for name in dict.fromkeys(names)]

    here = [(f"http://127.0.0.1:{config.port}", "this computer"), (f"http://localhost:{config.port}", "this computer")]
    if config.https:  # Plain HTTP from the network is only sent there.
        here += [
            (f"https://localhost:{config.https_port}", "this computer"),
            *of("https", config.https_host, config.https_port, config.https_names),
        ]
    else:
        here += of("http", config.host, config.port, [])
    return here + (
        [(config.share_address, "shared links only, through your reverse proxy")] if config.share_address else []
    )


def doors(config: Config, shared: str = "", proxied: bool = True) -> list[tuple[str, str, bool]]:
    """What listens where, for the icon beside the clock, and whether the app itself opens there. `shared`: the temporary address from Cloudflare."""
    out = [("This computer", f"http://127.0.0.1:{config.port}", True)]
    if config.host != "127.0.0.1":
        where = "Your network, leads to HTTPS" if config.https else "Your network"
        out += [(where, f"http://{a}:{config.port}", True) for a in in_network(config.host)]
    if config.https:
        out.append(("This computer", f"https://localhost:{config.https_port}", True))
        if config.https_host != "127.0.0.1":
            names = dict.fromkeys(in_network(config.https_host) + config.https_names)
            out += [("Your network", f"https://{a}:{config.https_port}", True) for a in names]
    if config.share_address and proxied:
        scheme = f"http{'s' * config.share_proxy_https}"
        at = in_network(config.share_host)[0]
        out += [
            ("Shared links", config.share_address, False),
            ("Shared links, for your proxy", f"{scheme}://{at}:{config.share_port}", False),
        ]
    if shared:
        out.append(("Shared links, Cloudflare", f"https://{shared}", False))
    return out


def secured(config: Config) -> certificate.Used:
    if config.https_files:
        return certificate.Used(*config.https_files, None)
    # One for both ports. The name of the proxy is not in it: that is a public one, and each device would have to trust CalHarness again.
    hosts = [
        h
        for h in ([config.https_host] if config.https else [])
        + ([config.share_host] if config.share_port and config.share_proxy_https else [])
        if h != "127.0.0.1"
    ]
    addresses = list(dict.fromkeys(a for h in hosts for a in in_network(h)))
    return certificate.ready(config.https_dir, certificate.names("127.0.0.1", addresses, config.https_names))


def at_work(api: Api, config: Config) -> list[str]:
    """What would be lost or cut off if the server ended now, in words for the user."""
    tasks = [*api.agent.background.tasks.values(), *api.rewriter.tasks.values()]
    counted = {
        "reply under way": len(api.agent.runs),
        "picture in the making": len(api.plugins.jobs),
        "command in the background": len(api.commands.jobs),
        "task in the background": sum(not t.done() for t in tasks),
    }
    many = {
        "reply under way": "replies under way",
        "picture in the making": "pictures in the making",
        "command in the background": "commands in the background",
    }
    said = [f"{n} {name if n == 1 else many.get(name, 'tasks in the background')}" for name, n in counted.items() if n]
    if api.public.process or config.share_port:
        said.append("shared links open to the internet")
    return said


class Beside(uvicorn.Server):
    """The listener for HTTPS, in the same program. The other one opens and closes what they share."""

    def capture_signals(self):
        return contextlib.nullcontext()  # Ctrl+C belongs to the main one.


class Server(uvicorn.Server):
    """Opens the browser once the server is really listening."""

    open_url: str | None = None
    url = ""
    users: users.Users | None = None
    again = False  # Whether it ends to be started again.

    https: uvicorn.Server | None = None
    _https: asyncio.Task | None = None
    life: running.Life | None = None
    updates: updates.Updates | None = None
    _watch: asyncio.Task | None = None

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets)
        if self.started and self.https:
            self._https = asyncio.create_task(self.https.serve())
        if self.started:
            self.updates and self.updates.start()
            self.welcome()
        if self.started and self.life:
            self._watch = asyncio.create_task(self.life.watch(self.end))

    def end(self) -> None:
        self.again = self.again or bool(self.life and self.life.again)
        self.should_exit = True

    async def shutdown(self, sockets=None) -> None:
        if self._watch:
            self._watch.cancel()
        if self._https and self.https:
            self.https.should_exit = True
            await asyncio.gather(self._https, return_exceptions=True)
        await super().shutdown(sockets)

    def welcome(self) -> None:
        if self.users and self.users.unclaimed:
            print(
                f"\nThere is no account yet, and nobody gets in without one. Make yours at {self.url}/#setup={self.users.code}\nIf the page asks for the code: {self.users.code}\n",
                flush=True,
            )
            self.open_url = self.open_url and f"{self.url}/#setup={self.users.code}"
        elif self.users and self.users.auto is not None:
            row = self.users.auto_user()
            if row and self.open_url:
                self.open_url = f"{self.url}/#ticket={self.users.new_ticket()}"
                print(f"The page that opens now is signed in as {row['name']} (CALHARNESS_AUTO_LOGIN).", flush=True)
            elif not row and (named := self.users.auto_named()) and not named["auto_login"]:
                print(
                    f"{named['name']} does not allow the auto-login (Settings, Your account), so the page asks for the password.",
                    flush=True,
                )
            elif not row:
                print(
                    f"CALHARNESS_AUTO_LOGIN_USER is {self.users.auto!r}, and there is nobody like that who can sign in, so the page asks.",
                    flush=True,
                )
        if self.open_url:
            webbrowser.open(self.open_url)


def name_window(title: str) -> None:
    """To tell the windows of several servers apart."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(title)
    elif sys.stdout.isatty():
        print(f"\x1b]0;{''.join(c for c in title if c.isprintable())}\x07", end="", flush=True)


def until_closed(server: Server) -> None:
    """The starter closes our input when this program should end, or when it is gone itself. See starter.py."""
    pipe = os.dup(0)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)  # Programs we start must not read from the pipe.
    os.close(empty)

    def wait() -> None:
        while os.read(pipe, 1):
            pass
        server.should_exit = True

    threading.Thread(target=wait, daemon=True, name="starter").start()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    config = Config()
    url = f"http://127.0.0.1:{config.port}"
    open_browser = "--open" in sys.argv[1:]

    def taken(port: int) -> bool:
        with socket.socket() as probe:
            return probe.connect_ex(("127.0.0.1", port)) == 0

    if taken(config.port):
        if running.answers(url):
            running.start(config, ends=False, page=False)  # Whoever starts it here wants it to stay.
            if open_browser:
                webbrowser.open(url)
            return
        sys.exit(
            f"Port {config.port} is used by another program. Set CALHARNESS_PORT in the .env file to a free port and try again."
        )
    if config.https and taken(config.https_port):
        sys.exit(
            f"Port {config.https_port} is used by another program. Set CALHARNESS_HTTPS_PORT in the .env file to a free port and try again."
        )
    if config.share_port and taken(config.share_port):
        sys.exit(
            f"Port {config.share_port} is used by another program. Set CALHARNESS_SHARE_PORT in the .env file to a free port and try again."
        )
    known = about()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # A folder can have letters that this terminal does not know.
    print(f"CalHarness {known['version']} {known['commit']}".rstrip())
    print("\n".join(about_start(config)))
    open_at = addresses(config)
    wide = max(len(address) for address, _ in open_at)
    print("\nOpen CalHarness at\n" + "\n".join(f"  {address:<{wide}}  {where}" for address, where in open_at))
    if config.reached == "127.0.0.1":
        print(
            f"  Only this computer can open it. {'CALHARNESS_HTTPS_HOST=0.0.0.0' if config.https else 'CALHARNESS_HTTPS=1 with CALHARNESS_HTTPS_HOST=0.0.0.0'} in the .env file opens it to your network."
        )
    keys = "--keys" in sys.argv
    if keys:
        print(
            "\n  T       a new window with CalHarness in the terminal\n  B       the page in the browser\n  Ctrl+R  restart"
        )
    print(
        "  Ctrl+C  stop, as does closing this window" if keys else "\nClose this window or press Ctrl+C to stop.",
        flush=True,
    )
    # Two that were started at the same moment both find the port free.
    if not (held := running.lock(config.data_dir)):
        for _ in range(60):
            if running.answers(url):
                print(f"CalHarness is already running at {url}")
                return
            time.sleep(0.5)
        sys.exit(f"Another CalHarness uses the folder {config.data_dir}.")
    inner = create_app(config)
    api = inner.state.api

    async def shown() -> dict[str, Any]:
        with unsaved():
            temporary_chats = len(await api.db.run(temporary.all_ids))
        title = await api.db.run(store.title, True)
        if keys:
            name_window(f"{' '.join(title.split())} · {config.port}")
        return {
            "temporary": temporary_chats,
            "title": title,
            "doors": await asyncio.to_thread(doors, config, api.public.host, bool(api.proxied.door)),
        }

    app = running.Life(
        inner,
        config.data_dir,
        url,
        lambda: at_work(api, config),
        lambda: api.users.code if api.users.unclaimed else "",
        shown,
    )
    server = Server(
        uvicorn.Config(
            ToHttps(app, config.https_port) if config.https else app,
            host=listening(config.host),
            port=config.port,
            proxy_headers=False,
            log_level="warning",
            timeout_graceful_shutdown=2,
            server_header=False,
        )
    )
    server.url, server.users, server.life, server.updates = url, api.users, app, api.updates
    if config.https:
        used = api.secured = secured(config)
        server.https = Beside(
            uvicorn.Config(
                app,
                host=listening(config.https_host),
                port=config.https_port,
                proxy_headers=False,
                ssl_certfile=used.cert,
                ssl_keyfile=used.key,
                log_level="warning",
                timeout_graceful_shutdown=2,
                server_header=False,
                lifespan="off",
            )
        )
        if used.authority:
            from_ = (
                f"http://{in_network(config.host)[0]}:{config.port}"
                if config.host != "127.0.0.1" or config.https_host == "127.0.0.1"
                else f"https://{in_network(config.https_host)[0]}:{config.https_port}"
            )
            print(
                f"{'This is new. ' if used.new else ''}Each device has to trust it once: open {from_}{CERTIFICATE} there{' and go past the warning' if from_.startswith('https') else ''}, or Settings, HTTPS. Its SHA-256 fingerprint is\n{used.fingerprint}",
                flush=True,
            )
    elif config.host != "127.0.0.1":
        print(
            "Your network gets plain HTTP: whoever can listen in on this network can read passwords and chats. Use it only where you trust everyone, or through a VPN, or set CALHARNESS_HTTPS=1.",
            flush=True,
        )
    if config.share_address:
        print(
            f"Your reverse proxy for shared links leads to http{'s' * config.share_proxy_https}://{config.share_host}:{config.share_port}",
            flush=True,
        )
        if config.share_proxy_https and not config.https_files:
            print(
                f"The proxy has to trust {config.https_dir / 'authority.crt'}, or not check the certificate.",
                flush=True,
            )
    server.open_url = url if open_browser else None
    if "--child" in sys.argv:

        def restart() -> None:
            server.again = server.should_exit = True

        inner.state.restart = restart
        api.updates.can_restart = True
        until_closed(server)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    app.over(server.again)
    held.close()
    sys.exit(AGAIN if server.again else 0 if server.started else 1)
