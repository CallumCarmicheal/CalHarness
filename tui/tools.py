"""What the model works with: the models themselves, the tool servers with their tools, and the plugins with their settings. As ServersView.tsx, ChatServers.tsx, ModelsDialog.tsx and PluginsView.tsx of the page."""

from __future__ import annotations

import base64
import json
import re
import secrets
import shlex
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from .acting import counted
from .chat import clean, one_line
from .commands import Command
from .forms import Form
from .windows import Line, Palette, Write

STATUS = {
    "ready": "Ready",
    "starting": "Starting…",
    "retrying": "Trying again",
    "failed": "Failed",
    "stopped": "Stopped",
    "off": "Off",
    "invalid": "Not valid",
}
BAD = ("retrying", "failed", "invalid")
POLICY = {"ask": "Ask first", "allow": "Always allow", "deny": "Off"}
EXAMPLE = 'uvx mcp-server-fetch\n\nor https://example.com/mcp\n\nor { "mcpServers": { … } }'
LAUNCHERS = {
    "npx",
    "uvx",
    "uv",
    "run",
    "tool",
    "node",
    "bun",
    "bunx",
    "deno",
    "python",
    "python3",
    "py",
    "pnpm",
    "dlx",
    "docker",
    "cmd",
}


# --- what people have at hand, as the JSON of a tool server. As serverText.ts. ---


def _plain(name: str) -> str:
    return re.sub(
        r"^-+|-+$", "", re.sub(r"[^a-z0-9_-]+", "-", re.sub(r"\.(exe|cmd|bat|py|js|mjs|ts)$", "", name.lower()))
    )


def _short(name: str) -> str:
    return (
        re.sub(r"(?<=.)-(mcp-server|mcp|server)$", "", re.sub(r"^(mcp-server|server|mcp)-(?=.)", "", _plain(name)))
        or "server"
    )


def server_from(text: str) -> tuple[str, dict[str, Any]] | None:
    """The name and the configuration, from an address or a command. None when the text is JSON already, or empty."""
    line = text.strip()
    if not line or line.startswith("{") or re.match(r'"[^"]*"\s*:', line):
        return None
    if re.fullmatch(r"https?://\S+", line):
        url = urlsplit(line)
        parts = [p for p in url.path.split("/") if p and not re.fullmatch(r"mcp|sse|v\d+|api", p)]
        return _short(parts[-1] if parts else re.sub(r"^(www|mcp|api)\.", "", url.hostname or "").split(".")[0]), {
            "url": line
        }
    lexer = shlex.shlex(re.sub(r"\\?\r?\n", " ", line), posix=True, punctuation_chars=False)
    # A backslash stays one, for paths on Windows.
    lexer.whitespace_split, lexer.escape, lexer.commenters = True, "", ""
    try:
        words = list(lexer)
    except ValueError:
        words = line.split()
    env: dict[str, str] = {}
    while len(words) > 1 and (found := re.fullmatch(r"([A-Za-z_]\w*)=(.*)", words[0], re.S)):
        env[found[1]] = found[2]
        words.pop(0)

    def base(w):
        return re.sub(r"(?<=.)@.*$", "", re.split(r"[\\/]", w)[-1])

    called = next((w for w in words if not w.startswith("-") and _plain(base(w)) not in LAUNCHERS), words[0])
    return _short(base(called)), {
        "command": words[0],
        **({"args": words[1:]} if len(words) > 1 else {}),
        **({"env": env} if env else {}),
    }


# --- the models ---


class Models(Form):
    """Loads and unloads models, where the model server can do that. Nothing here happens by itself."""

    EVERY = 3.0

    def __init__(self, place: str):
        super().__init__("Models", place)
        self.status: dict[str, Any] = {}
        self.at_work: tuple[str, float] | None = None

    async def fetch(self) -> None:
        self.status = await self.get("/status")
        self.app._take_status(self.status)  # type: ignore[attr-defined]

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        s, models = self.status, self.status.get("models") or []
        if not s:
            return []
        server = s.get("server") or {}
        name, loading = server.get("name") or "The model server", s.get("loading")
        out: list[dict[str, Any]] = [
            {"kind": "facts", "facts": {"Model server": name, "Address": app.settings.get("lmstudio_url") or "Not set"}}
        ]
        if not s.get("connected") or not models:
            return [
                *out,
                {
                    "kind": "text",
                    "text": clean(s.get("error") or f"{name} is not reachable, or has no models."),
                    "tone": "bad",
                },
            ]
        may = "load" in server.get("features", []) and any(m.get("key") for m in models)
        no = "" if may else f"Models cannot be loaded or unloaded from here with {name}."
        if may and app.settings.get("load_by") == "admins" and not app.me.get("admin"):
            no = "Only an administrator loads and unloads models here."
        busy = "Another one is being loaded or unloaded." if loading or self.at_work else ""
        if no:
            out.append({"kind": "text", "text": no, "tone": "muted"})

        def facts(m):
            return "  ·  ".join(
                filter(
                    None,
                    [
                        m.get("quantization"),
                        f"{m['size'] / 1e9:.1f} GB" if m.get("size") else "",
                        "sees images" if m.get("vision") else "",
                    ],
                )
            )

        loaded = [
            (m, i) for m in models if m.get("loaded") for i in m.get("instances") or [{"id": m["id"], "config": {}}]
        ]
        out.append({"kind": "heading", "text": "Loaded"})
        for m, i in loaded:
            context = i["config"].get("context_length")
            gone = self.at_work and self.at_work[0] == i["id"]
            out.append(
                {
                    "kind": "link",
                    "name": f"on {i['id']}",
                    "label": m["name"],
                    "value": "Unloading…"
                    if gone
                    else "  ·  ".join(
                        filter(None, [facts(m), f"context {context:,}" if isinstance(context, int) else ""])
                    ),
                    "hint": i["id"],
                    "sign": (app.signs["done"], "$good"),
                    "does": "unload",
                    "off": no or busy,
                    "run": lambda m=m, i=i: app.sure(
                        f"Unload {one_line(m['name'], 60)}?",
                        "Whoever uses it has to wait until it is loaded again.",
                        "Unload it",
                        lambda: self.go_on(i["id"], "/models/unload", {"id": i["id"]}, f"{m['name']} is unloaded"),
                    ),
                }
            )
        if not loaded:
            out.append({"kind": "text", "text": "None", "tone": "muted"})
        if any(not m.get("loaded") for m in models):
            out.append({"kind": "heading", "text": "Not loaded"})
        for m in models:
            if m.get("loaded"):
                continue
            since = (loading or {}).get("since")
            now = (
                f"Loading for {max(0, round(time.time() - (since / 1000 if since and since > 1e11 else since or time.time())))} s"
                if loading and loading["key"] == m.get("key")
                else ""
            )
            out.append(
                {
                    "kind": "link",
                    "name": f"off {m['id']}",
                    "label": m["name"],
                    "value": now or facts(m),
                    "hint": m.get("key") or m["id"],
                    "does": "load",
                    "off": no or busy,
                    "run": lambda m=m: app.go(
                        Loading(
                            self.place,
                            m,
                            server,
                            [i["id"] for _, i in loaded],
                            ", ".join(m["name"] for m, _ in loaded),
                            self,
                        )
                    ),
                }
            )
        return out

    def go_on(self, key: str, path: str, body: dict[str, Any], said: str) -> None:
        """Takes a while, and the page can be used or left meanwhile."""
        self.at_work = (key, time.time())

        async def go() -> None:
            try:
                await self.app.ask("POST", path, body, said, 900)  # type: ignore[attr-defined]
            finally:
                self.at_work = None
            if self.is_attached:
                self.load(quiet=True)

        self.app.run_worker(go())
        self.run_worker(self.draw())


class Loading(Form):
    """How a model is loaded."""

    EVERY = 1e9
    FIELDS = [
        ("context_length", "Context length", "More takes more video memory.", 256, 10_000_000, 1024),
        ("eval_batch_size", "Batch size", "Tokens read in one go.", 1, 65_536, 128),
        ("num_experts", "Experts", "Only for models made of experts (MoE).", 1, 1024, 1),
    ]
    SWITCHES = [("flash_attention", "Flash attention"), ("offload_kv_cache_to_gpu", "Keep the cache on the GPU")]

    def __init__(
        self, place: str, model: dict[str, Any], server: dict[str, Any], others: list[str], names: str, back: Models
    ):
        super().__init__(model["name"], place)
        self.model, self.server, self.others, self.names, self.back = model, server, others, names, back
        self.options: dict[str, Any] | None = None
        self.alone = True

    async def fetch(self) -> None:
        if self.options is None:
            self.options = dict((self.app.settings.get("load_options") or {}).get(self.model.get("key")) or {})  # type: ignore[attr-defined]

    def parts(self) -> list[dict[str, Any]]:
        can, options, server = (
            self.server.get("load_options") or [],
            self.options or {},
            self.server.get("name") or "the model server",
        )

        def put(key: str) -> Any:
            async def save(value: Any) -> bool:
                self.options = {k: v for k, v in {**options, key: value}.items() if v is not None}
                return True

            return save

        async def alone(value: bool) -> bool:
            self.alone = value
            return True

        out: list[dict[str, Any]] = []
        most = self.model.get("max_context_length")
        for key, label, hint, low, high, step in self.FIELDS:
            if key in can:
                top = most if key == "context_length" and most else high
                out.append(
                    {
                        "kind": "number",
                        "name": key,
                        "label": label,
                        "value": options.get(key),
                        "placeholder": "The server decides",
                        "min": low,
                        "max": top,
                        "step": step,
                        "whole": True,
                        "begin": min(top, 8192) if key == "context_length" else low,
                        "hint": f"Up to {top:,} tokens. {hint}" if key == "context_length" else hint,
                        "save": put(key),
                    }
                )
        for key, label in self.SWITCHES:
            if key in can:
                value = options.get(key)
                out.append(
                    {
                        "kind": "choice",
                        "name": key,
                        "label": label,
                        "value": "" if value is None else "on" if value else "off",
                        "options": [
                            {"value": "", "label": "The server decides"},
                            {"value": "on", "label": "On"},
                            {"value": "off", "label": "Off"},
                        ],
                        "save": lambda v, key=key: put(key)(None if not v else v == "on"),
                    }
                )
        if not can:
            out.append({"kind": "text", "text": f"It is loaded as it is set up in {server}.", "tone": "muted"})
        if self.others:
            out.append(
                {
                    "kind": "switch",
                    "name": "alone",
                    "label": "Unload first what is loaded",
                    "value": self.alone,
                    "hint": self.names,
                    "save": alone,
                }
            )
        return [
            *out,
            {"kind": "button", "id": "load", "label": "Load it", "key": "l", "main": True, "run": self.start_it},
        ]

    def start_it(self) -> None:
        app: Any = self.app
        self.back.go_on(
            self.model["key"],
            "/models/load",
            {"model": self.model["key"], "options": self.options or {}, "unload": self.others if self.alone else []},
            f"{self.model['name']} is loaded",
        )
        app.tell(f"{one_line(self.model['name'], 60)} is being loaded")
        app.leave(self)


# --- the tool servers ---


NEXT = "next"  # In place of the id of a chat that has not begun.


def with_policy(all: dict[str, dict[str, str]], more: dict[str, dict[str, Any]] | None) -> dict[str, dict[str, str]]:
    """What is allowed for each tool of each server, with some changed. None takes one away, or all of them."""
    out = {} if more is None else {**all, **{s: {**all.get(s, {}), **tools} for s, tools in more.items()}}
    kept = {s: {name: how for name, how in tools.items() if how} for s, tools in out.items()}
    return {s: tools for s, tools in kept.items() if tools}


class Tools(Form):
    """Every tool server, in general, for one chat, or with NEXT for the new chat, before its first message."""

    EVERY = 2.0

    def __init__(self, place: str, chat: str | None = None):
        super().__init__("Tools", place)
        self.chat = chat
        self.list: dict[str, Any] = {}

    @property
    def one(self) -> dict[str, Any]:
        app: Any = self.app
        if self.chat == NEXT:
            return {"servers": app.new.get("servers"), "overrides": {"tool_policy": app.new.get("tool_policy")}}
        return app.chat.info if self.chat and app.chat_id == self.chat else {}

    @property
    def servers(self) -> list[dict[str, Any]]:
        return self.list.get("servers") or []

    async def fetch(self) -> None:
        self.list = await self.get("/servers")

    async def give(self, body: dict[str, Any]) -> Any:
        """A change of the chat."""
        app: Any = self.app
        if self.chat == NEXT:  # As chooseTools in App.tsx. They go along with the first message.
            if "servers" in body:
                app.new["servers"] = body["servers"]
            if "tool_policy" in (own := body.get("overrides") or {}):
                app.new["tool_policy"] = with_policy(app.new.get("tool_policy") or {}, own["tool_policy"])
            return app.new
        if (got := await app.ask("PATCH", f"/chats/{self.chat}", body)) and app.chat_id == self.chat:
            app.chat.info = {**app.chat.info, **got}
        return got

    async def change(self, method: str, path: str, body: Any = None, said: str = "") -> Any:
        """A change of the servers, which answers with all of them."""
        if got := await self.app.ask(method, path, body, said, 60):  # type: ignore[attr-defined]
            self.list = got
        return got

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if not self.list:
            return []
        out: list[dict[str, Any]] = []
        if self.list.get("problem"):
            out.append({"kind": "text", "text": self.list["problem"], "tone": "bad"})
        if self.chat:
            return out + self.for_chat()
        may = bool(app.me.get("admin"))
        no = "" if may else "Only an administrator changes this."
        for s in self.servers:
            on, free, tools, bad = (
                sum(t["policy"] != "deny" for t in s["tools"]),
                sum(t["policy"] == "allow" for t in s["tools"]),
                s["tools"],
                s["status"] in BAD,
            )
            value = "  ·  ".join(
                filter(
                    None,
                    [
                        STATUS.get(s["status"], s["status"]) if s["status"] != "ready" else "",
                        f"{on if on == len(tools) else f'{on} of {len(tools)}'} {'tool' if len(tools) == 1 else 'tools'}"
                        if tools
                        else "",
                        f"{free} without asking" if free else "",
                        "" if s["by_default"] or not s["enabled"] else "only where chosen",
                    ],
                )
            )
            out.append(
                {
                    "kind": "link",
                    "name": s["id"],
                    "label": s["title"],
                    "value": value,
                    "switch": s["enabled"],
                    "tone": "bad" if bad else "",
                    "under": [s["error"]] if bad and s["error"] else [],
                    "hint": f"About {s['tokens']:,} tokens in each request" if s.get("tokens") else "",
                    "turn": lambda s=s: (
                        self.at_once(
                            lambda: self.change(
                                "PATCH", f"/servers/{quote(s['id'], safe='')}", {"enabled": not s["enabled"]}
                            )
                        )
                        if may
                        else app.tell(no)
                    ),
                    "run": lambda s=s: app.go(Server(self.place, s["id"], s["title"], self)),
                    "menu": [
                        Command(
                            "everywhere",
                            one_line(s["title"], 60),
                            "Only where chosen" if s["by_default"] else "In every chat",
                            lambda s=s: self.at_once(
                                lambda: self.change(
                                    "PATCH", f"/servers/{quote(s['id'], safe='')}", {"by_default": not s["by_default"]}
                                )
                            ),
                            keys="E",
                            off=no or ("" if s["enabled"] else "It is turned off"),
                        )
                    ],
                }
            )
        out += [
            {
                "kind": "button",
                "id": "add",
                "label": "Add a server…",
                "key": "a",
                "off": no,
                "hint": "From a command, an address or JSON",
                "run": self.add,
            },
            {
                "kind": "button",
                "id": "import",
                "label": "Import from LM Studio…",
                "key": "i",
                "off": no,
                "run": lambda: app.go(FromLmStudio(self.place, self)),
            },
        ]
        if self.list.get("file"):
            out.append(
                {
                    "kind": "text",
                    "text": f"Saved in {self.list['file']}. What one chat may use is under Settings, This chat only.",
                    "tone": "muted",
                }
            )
        return out

    def for_chat(self) -> list[dict[str, Any]]:
        app: Any = self.app
        chosen, policy = self.one.get("servers"), (self.one.get("overrides") or {}).get("tool_policy") or {}
        on = [s for s in self.servers if s["enabled"]]
        now = [s["id"] for s in on if s["by_default"]] if chosen is None else chosen
        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "text": "Which tools the new chat has, from its first message on. In all other chats it stays as it is."
                if self.chat == NEXT
                else "Which tools this chat has. In all other chats it stays as it is.",
                "tone": "muted",
            }
        ]
        for s in on:
            own = len(policy.get(s["id"]) or {})
            has = s["id"] in now

            def turn(s: dict[str, Any] = s, has: bool = has) -> None:
                self.at_once(
                    lambda: self.give({"servers": [i for i in now if i != s["id"]] if has else [*now, s["id"]]})
                )

            out.append(
                {
                    "kind": "link",
                    "name": s["id"],
                    "label": s["title"],
                    "switch": has,
                    "value": f"{own} of its own" if own else "",
                    "turn": turn,
                    "run": lambda s=s: app.go(Server(self.place, s["id"], s["title"], self)),
                    "hint": "Enter shows its tools.",
                }
            )
        if not on:
            out.append({"kind": "text", "text": "No tool server is turned on.", "tone": "muted"})
        if chosen is not None or policy:
            out.append(
                {
                    "kind": "button",
                    "id": "general",
                    "label": "Use the general choice",
                    "key": "g",
                    "hint": "In general: " + (", ".join(s["title"] for s in on if s["by_default"]) or "None"),
                    "run": lambda: self.at_once(
                        lambda: self.give({"servers": None, "overrides": {"tool_policy": None}})
                    ),
                }
            )
        if off := (self.one.get("overrides") or {}).get("knowledge_off"):
            out.append(
                {
                    "kind": "button",
                    "id": "knowledge",
                    "label": "Use all Knowledge Bases again",
                    "key": "k",
                    "hint": "Not used by this chat: " + ", ".join(off),
                    "run": lambda: self.at_once(lambda: self.give({"overrides": {"knowledge_off": None}})),
                }
            )
        return out

    def add(self) -> None:
        def check(text: str) -> str:
            made = server_from(text)
            if made or not text.strip():
                return ""
            try:
                json.loads(text)
            except ValueError:
                try:
                    json.loads("{" + text + "}")
                except ValueError as error:
                    return f"This is no JSON, no address and no command: {error}"
            return ""

        def add(got: tuple[str, str] | None) -> None:
            if not got or not got[1].strip():
                return
            made = server_from(got[1])
            text = json.dumps({"mcpServers": {made[0]: made[1]}}, indent=2) if made else got[1]

            async def go() -> Any:
                return await self.change("POST", "/servers", {"json": text}, f"Added as {made[0]}" if made else "Added")

            self.at_once(go)

        self.app.push_screen(
            Write(
                "Add a server",
                "",
                [("save", "Add")],
                hint=f"Paste a command, an address or JSON:\n\n{EXAMPLE}\n\nIt starts right away and runs with your rights, so only add servers you trust.",
                check=check,
                ending=".json",
            ),
            add,
        )


class Server(Form):
    """One tool server with its tools, in general or for one chat."""

    def __init__(self, place: str, id: str, title: str, back: Tools):
        super().__init__(title, place)
        self.id_, self.back, self.chat = id, back, back.chat

    EVERY = 2.0

    @property
    def s(self) -> dict[str, Any] | None:
        return next((s for s in self.back.servers if s["id"] == self.id_), None)

    async def fetch(self) -> None:
        await self.back.fetch()
        if not self.s:
            self.app.leave(self)  # type: ignore[attr-defined]

    def allow(self, tools: list[str], policy: str) -> Any:
        return self.back.change("PUT", "/permissions", {"server": self.id_, "tools": tools, "policy": policy})

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if not (s := self.s):
            return []
        tools, path = s["tools"], f"/servers/{quote(s['id'], safe='')}"
        if self.chat:
            own = ((self.back.one.get("overrides") or {}).get("tool_policy") or {}).get(s["id"]) or {}

            def put(name):
                return lambda v: self.back.give({"overrides": {"tool_policy": {s["id"]: {name: v or None}}}})

            return [
                {"kind": "text", "text": "What this chat may do with each tool.", "tone": "muted"},
                *(
                    {
                        "kind": "choice",
                        "name": t["name"],
                        "label": t["name"],
                        "value": own.get(t["name"], ""),
                        "hint": clean(t["description"]),
                        "changed": t["name"] in own,
                        "save": put(t["name"]),
                        **({"reset": lambda t=t: put(t["name"])(None)} if t["name"] in own else {}),
                        "options": [
                            {"value": "", "label": f"As in general: {POLICY[t['policy']].lower()}"},
                            *(
                                {"value": p, "label": name}
                                for p, name in POLICY.items()
                                if p != "allow" or s["id"] != "user"
                            ),
                        ],
                    }
                    for t in tools
                ),
            ]
        no = "" if app.me.get("admin") else "Only an administrator changes this."

        def change(body):
            return self.back.change("PATCH", path, body)

        out: list[dict[str, Any]] = [
            {
                "kind": "facts",
                "facts": {
                    "Now": STATUS.get(s["status"], s["status"]),
                    "Tools": len(tools),
                    **({"Tokens in each request": f"{s['tokens']:,}"} if s.get("tokens") else {}),
                },
            }
        ]
        if s["error"]:
            out.append({"kind": "text", "text": s["error"], "tone": "bad"})
        out += [
            {
                "kind": "switch",
                "name": "enabled",
                "label": "Turned on",
                "value": s["enabled"],
                "off": no,
                "save": lambda v: change({"enabled": v}),
            },
            {
                "kind": "switch",
                "name": "by_default",
                "label": "In every chat",
                "value": s["by_default"],
                "off": no or ("" if s["enabled"] else "It is turned off"),
                "hint": "Off: only in chats where it was chosen. A chat can always choose its own tools.",
                "save": lambda v: change({"by_default": v}),
            },
            {
                "kind": "choice",
                "name": "loading",
                "label": "How the model learns about these tools",
                "value": s["loading"],
                "off": no,
                "options": [
                    {"value": "auto", "label": "Automatic"},
                    {"value": "always", "label": "In full, always"},
                    {"value": "demand", "label": "By name, details on demand"},
                ],
                "hint": "By name takes far less context, but costs an extra step before a tool is used. Automatic does this when tools fill more than a tenth of the context.",
                "save": lambda v: change({"loading": v}),
            },
        ]
        if s.get("notes"):
            out.append(
                {
                    "kind": "switch",
                    "name": "notes",
                    "label": "Give the model this server's notes",
                    "value": s["use_notes"],
                    "off": no,
                    "hint": clean(s["notes"])[:600],
                    "save": lambda v: change({"notes": v}),
                }
            )
        out.append(
            {"kind": "heading", "text": "Tools"}
            if tools
            else {
                "kind": "text",
                "text": "It has no tools yet." if s["enabled"] else "Turn it on to see its tools.",
                "tone": "muted",
            }
        )
        for t in tools:
            out.append(
                {
                    "kind": "choice",
                    "name": t["name"],
                    "label": t["name"],
                    "value": "ask" if s["id"] == "user" and t["policy"] != "deny" else t["policy"],
                    "off": no,
                    "hint": clean(t["description"]),
                    "options": [
                        {"value": p, "label": "On" if s["id"] == "user" and p == "ask" else name}
                        for p, name in POLICY.items()
                        if p != "allow" or s["id"] != "user"
                    ],
                    "save": lambda v, t=t: self.allow([t["name"]], v),
                    "waits": t,
                }
            )
        if len(tools) > 1:
            free = [t["name"] for t in tools if t["policy"] == "allow"]
            every = [t["name"] for t in tools]
            out += [
                {
                    "kind": "button",
                    "id": "on",
                    "label": "All on",
                    "key": "a",
                    "off": no or ("" if any(t["policy"] == "deny" for t in tools) else "They are all on"),
                    "run": lambda: self.at_once(lambda: self.allow(every, "on")),
                },
                {
                    "kind": "button",
                    "id": "off",
                    "label": "All off",
                    "key": "f",
                    "off": no or ("" if any(t["policy"] != "deny" for t in tools) else "They are all off"),
                    "run": lambda: self.at_once(lambda: self.allow(every, "deny")),
                },
                {
                    "kind": "button",
                    "id": "ask",
                    "label": "Always ask",
                    "key": "q",
                    "off": no or ("" if free else "They all ask already"),
                    "run": lambda: self.at_once(lambda: self.allow(free, "ask")),
                },
            ]
        if s["kind"] == "mcp":
            out += [
                {
                    "kind": "button",
                    "id": "config",
                    "label": "Change its configuration…",
                    "key": "c",
                    "off": no,
                    "run": lambda: self.configure(s, path),
                },
                *(
                    [
                        {
                            "kind": "button",
                            "id": "restart",
                            "label": "Restart it",
                            "key": "r",
                            "off": no,
                            "run": lambda: self.at_once(
                                lambda: self.back.change("POST", f"{path}/restart", said="It starts again")
                            ),
                        }
                    ]
                    if s["enabled"] and s["status"] != "invalid"
                    else []
                ),
                {
                    "kind": "button",
                    "id": "remove",
                    "label": "Remove it",
                    "key": "x",
                    "danger": True,
                    "off": no,
                    "warns": "Its configuration and permissions are deleted from CalHarness. This cannot be undone.",
                    "run": lambda: self.at_once(
                        lambda: self.back.change("DELETE", path, said="It is removed"), lambda: app.leave(self)
                    ),
                },
            ]
        if s["output"]:
            out += [
                {"kind": "heading", "text": "What it says", "fold": s["status"] not in BAD},
                {"kind": "text", "text": clean(s["output"])[-4000:], "tone": "muted"},
            ]
        return out

    def commands(self) -> list[Command]:
        """Also how long the chosen tool waits for an answer."""
        out, row = super().commands(), self.chosen_row()
        if row and (t := row.item[1].get("waits")):
            limit = t.get("limit")
            said = "as in general" if limit is None else "for ever" if limit == 0 else f"{limit} s"
            out.insert(
                1,
                Command(
                    "waits",
                    one_line(row.item[1]["label"], 60),
                    f"How long it waits for you: {said}…",
                    lambda: self.wait_for(t),
                    keys="W",
                    off=row.item[1].get("off", ""),
                ),
            )
        return out

    def words(self) -> tuple[str, list[tuple[str, str, str]]]:
        first, words = super().words()
        row = self.chosen_row()
        return first, [
            *words,
            *(
                [("W", "how long it waits", "waits")]
                if row and row.item[1].get("waits") and not row.item[1].get("off")
                else []
            ),
        ]

    def wait_for(self, t: dict[str, Any]) -> None:
        def give(seconds: int | None) -> None:
            self.at_once(
                lambda: self.back.change(
                    "PUT", "/permissions", {"server": self.id_, "tools": [t["name"]], "limit": seconds}
                )
            )

        names = {
            None: "As in general",
            0: "For ever",
            30: "30 seconds",
            60: "1 minute",
            300: "5 minutes",
            900: "15 minutes",
            3600: "1 hour",
        }
        self.app.push_screen(
            Palette(
                [
                    Command(f"w {n}", "", name, lambda n=n: give(n), on=t.get("limit") == n or None)
                    for n, name in names.items()
                ],
                title=f"How long {t['name']} waits for your answer",
            ),
            lambda c: self.app.start(c) if c else None,
        )  # type: ignore[attr-defined]

    def configure(self, s: dict[str, Any], path: str) -> None:
        def check(text: str) -> str:
            try:
                return "" if isinstance(json.loads(text), dict) else "This has to be an object: { … }"
            except ValueError as error:
                return f"This is not valid JSON: {error}"

        self.app.push_screen(
            Write(
                f"Configuration of {one_line(s['title'], 60)}",
                json.dumps(s["config"] or {"command": ""}, indent=2, ensure_ascii=False),
                [("save", "Save and restart")],
                hint="Values shown as •••••• are hidden. Leave them as they are to keep them.",
                check=check,
                ending=".json",
            ),
            lambda got: self.at_once(lambda: self.back.change("PUT", path, {"json": got[1]}, "Saved")) if got else None,
        )


class FromLmStudio(Form):
    """The servers that LM Studio has."""

    EVERY = 1e9

    def __init__(self, place: str, back: Tools):
        super().__init__("Import from LM Studio", place)
        self.back = back
        self.found: list[dict[str, Any]] | None = None
        self.names: set[str] = set()

    async def fetch(self) -> None:
        self.found = await self.get("/servers/import")

    def parts(self) -> list[dict[str, Any]]:
        if self.found is None:
            return []
        if not self.found:
            return [{"kind": "text", "text": "No servers were found in LM Studio.", "tone": "muted"}]

        def pick(name: str) -> Any:
            async def save(on: bool) -> bool:
                self.names = self.names | {name} if on else self.names - {name}
                return True

            return save

        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "text": "Each server is a program or address that runs with your rights. Choose the ones to copy. LM Studio's own list is not changed.",
                "tone": "muted",
            }
        ]
        for f in self.found:
            out += [
                {
                    "kind": "switch",
                    "name": f["name"],
                    "label": f["name"],
                    "value": f["name"] in self.names,
                    "off": f["problem"],
                    "problem": f["problem"],
                    "save": pick(f["name"]),
                },
                *(
                    [{"kind": "text", "text": json.dumps(f["config"], ensure_ascii=False, indent=1), "tone": "muted"}]
                    if f["config"]
                    else []
                ),
            ]
        n = len(self.names)
        return [
            *out,
            {
                "kind": "button",
                "id": "add",
                "label": f"Add {counted(n, 'server')}" if n else "Add them",
                "key": "a",
                "main": True,
                "off": "" if n else "Choose one first",
                "run": lambda: self.at_once(
                    lambda: self.back.change("POST", "/servers/import", {"names": sorted(self.names)}, "Added"),
                    lambda: self.app.leave(self),
                ),
            },
        ]  # type: ignore[attr-defined]


# --- the plugins ---


def shown_value(value: Any) -> str:
    return ("On" if value else "Off") if isinstance(value, bool) else one_line(str(value), 80).strip() or "Empty"


def instead(s: dict[str, Any], entry: dict[str, Any], known: dict[str, Any] | None, general: dict[str, Any]) -> Any:
    """What counts where an entry has nothing: what is usual for a choice it made, or else the general setting."""
    for by, of in (known or {}).items():
        if (value := (of.get(str(entry.get(by) or "")) or {}).get(s["key"])) is not None:
            return value
    return general.get(s["general"]) if s.get("general") and general.get(s["general"]) is not None else s.get("default")


def summary(s: dict[str, Any], entry: dict[str, Any], general: dict[str, Any]) -> str:
    """One line about an entry."""
    fields = {f["key"]: f for f in s.get("fields") or []}

    def said(key: str) -> str:
        if not (f := fields.get(key)):
            return ""
        value = entry.get(key, instead(f, entry, s.get("usual"), general))
        return (
            (f["label"] if value is True else "")
            if f["type"] == "switch"
            else str("" if value is None else value).strip()
        )

    out = []
    for part in s.get("summary") or []:
        if all(said(k) for k in re.findall(r"\{(\w+)\}", part)):
            out.append(re.sub(r"\{(\w+)\}", lambda m: said(m[1]), part))
    return "  ·  ".join(out)


def names_in(said: str) -> list[str]:
    """Names that were typed, with commas between them."""
    return list(dict.fromkeys(n for part in said.split(",") if (n := " ".join(part.split()))))


def wrong_names(s: dict[str, Any], said: str) -> str:
    """What is wrong with them, by the pattern of the plugin."""
    bad = [n for n in names_in(said) if not re.fullmatch(s.get("pattern") or ".*", n, re.I)]
    return f"{one_line(bad[0], 40)}: {s.get('wrong') or 'This does not fit here.'}" if bad else ""


class PluginPage(Form):
    """The settings of one plugin, or an entry of one of its lists."""

    def __init__(
        self,
        place: str,
        plugin: dict[str, Any],
        chat: str | None = None,
        path: tuple[tuple[str, str], ...] = (),
        title: str = "",
    ):
        super().__init__(title or plugin["name"], place)
        self.p, self.chat, self.path = plugin, chat, path
        self.usual: dict[str, Any] = {}
        self.lists: dict[str, list[str]] = {}
        self.note = ""
        self.unfolded = {s.get("group") or "" for s in plugin["settings"]} if chat else set()

    @property
    def query_(self) -> str:
        return f"?chat={self.chat}" if self.chat else ""

    async def fetch(self) -> None:
        def mine(got: dict[str, Any]) -> dict[str, Any] | None:
            return next((p for p in got["plugins"] if p["id"] == self.p["id"]), None)

        if not (p := mine(await self.get("/plugins" + self.query_))):
            return self.app.leave(self)  # type: ignore[attr-defined]
        self.p = p
        if self.chat:
            self.usual = (mine(await self.get("/plugins")) or {}).get("values") or {}
        if (
            p["ready"]
            and not self.lists
            and any(s.get("from") or any(f.get("from") for f in s.get("fields") or []) for s in p["settings"])
        ):
            found = await self.get(f"/plugins/{p['id']}/choices")
            self.lists, self.note = found["lists"] or {"": []}, found["note"] or ""
        return None

    async def change(self, settings: dict[str, Any]) -> Any:
        app: Any = self.app
        if got := await app.ask("PATCH", f"/plugins/{self.p['id']}{self.query_}", {"settings": settings}):
            self.p = next((p for p in got["plugins"] if p["id"] == self.p["id"]), self.p)
            if not self.chat:
                app.plugins = got["plugins"]
        return got

    # --- an entry of a list, which can have lists of its own ---

    def where(self) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """The setting of the list this is an entry of, and the entry."""
        fields, values, s, entry = self.p["settings"], self.p["values"], None, None
        for key, id in self.path:
            s = next((f for f in fields if f["key"] == key), None)
            entry = next((e for e in values.get(key) or [] if e["id"] == id), None) if s else None
            if entry is None:
                return None
            fields, values = s["fields"], entry
        return s, entry  # type: ignore[return-value]

    async def change_list(self, path: tuple[tuple[str, str], ...], key: str, work: Any) -> Any:
        """The list `key` of the entry at `path`, after `work`. All of the first list goes along, as the plugin keeps it."""
        first = path[0][0] if path else key

        def go(values: dict[str, Any], rest: tuple[tuple[str, str], ...]) -> dict[str, Any]:
            if not rest:
                new = work(list(values.get(key) or []))
                return {**values, key: new} if new or not path else {k: v for k, v in values.items() if k != key}
            (at, id), more = rest[0], rest[1:]
            return {**values, at: [go(e, more) if e["id"] == id else e for e in values.get(at) or []]}

        return await self.change({first: go(self.p["values"], path)[first]})

    def put_in_entry(self, key: str, value: Any) -> Any:
        """One field of this entry. None takes it out, so that what is usual counts."""
        *above, (name, id) = self.path

        def work(all: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                ({k: v for k, v in e.items() if k != key} | ({} if value is None else {key: value}))
                if e["id"] == id
                else e
                for e in all
            ]

        return self.change_list(tuple(above), name, work)

    def field_of(self, s: dict[str, Any], entry: dict[str, Any] | None, known: dict[str, Any] | None) -> dict[str, Any]:
        """One setting, or with an entry one of its fields, which may all be empty."""
        values = self.p["values"] if entry is None else entry
        value, key, kind = values.get(s["key"]), s["key"], s["type"]
        usual = None if entry is None else instead(s, entry, known, self.p["values"])
        save: Any = (
            (lambda v: self.change({key: v}))
            if entry is None
            else (lambda v: self.put_in_entry(key, v if v not in ("", [], False) else None))
        )
        offered = self.lists.get(s.get("from") or "") or []
        out: dict[str, Any] = {
            "name": key,
            "label": s["label"],
            "hint": s.get("hint", ""),
            "value": value,
            "save": save,
            "placeholder": str(usual if usual not in (None, "") else s.get("empty") or ""),
        }
        if entry is not None and value is not None:
            out["reset"] = lambda: self.put_in_entry(key, None)
        if kind == "switch":
            out |= {"kind": "switch", "value": value is True}
        elif kind == "number":
            out |= {
                "kind": "number",
                "min": s.get("min"),
                "max": s.get("max"),
                "step": s.get("step"),
                "whole": s.get("whole"),
                **({"usual": usual} if usual is not None else {}),
            }
            if entry is None:
                out["save"] = lambda v: self.change({key: s.get("default") if v is None else v})
            else:
                out["save"] = lambda v: self.put_in_entry(key, v)
        elif kind == "names" and s.get("of"):  # The value has those that are off, so a new one is on.
            all = self.p["values"].get(s["of"]) or []
            out |= {
                "kind": "choices",
                "value": [e["id"] for e in all if e["id"] not in (value or [])],
                "none": "None",
                "all": True,
                "options": [{"value": e["id"], "label": e.get("name") or "Without a name"} for e in all],
                "save": lambda on: save([e["id"] for e in all if e["id"] not in on] or None),
            }
        elif kind == "names" and not s.get("from"):
            out |= {
                "kind": "text",
                "value": ", ".join(value or []),
                "hint": " ".join(t for t in (out["hint"], "Several with commas.") if t),
                "check": lambda said: wrong_names(s, said),
                "save": lambda v: save(names_in(v)),
            }
        elif kind == "names":
            have = value or []
            out |= {
                "kind": "choices",
                "value": have,
                "none": s.get("empty") or "None",
                "options": [{"value": n, "label": n} for n in dict.fromkeys([*have, *offered])],
            }
        elif s.get("of"):
            all = [
                e
                for e in self.p["values"].get(s["of"]) or []
                if not s.get("with") or e.get(s["with"]) is True or e["id"] == value
            ]
            out |= {
                "kind": "choice",
                "value": value or "",
                "options": [
                    {"value": "", "label": s.get("empty") or "None"},
                    *({"value": e["id"], "label": e.get("name") or "Without a name"} for e in all),
                ],
            }
        elif kind == "choice" or offered or s.get("options"):
            names = s.get("options") or offered
            none = (
                []
                if kind == "choice" and entry is None
                else [{"value": "", "label": out["placeholder"] or "Not chosen"}]
            )
            out |= {
                "kind": "choice",
                "value": "" if value is None else str(value),
                "options": [
                    *none,
                    *({"value": n, "label": n} for n in dict.fromkeys([*names, *([str(value)] if value else [])])),
                ],
                **({} if kind == "choice" else {"other": True}),
            }
        else:
            out |= {
                "kind": "long" if kind == "long" else "text",
                "value": "" if value is None else str(value),
                **({"limit": s["limit"]} if s.get("limit") else {}),
            }
        own = (self.p.get("own") or {}).get("settings") or {}
        if self.chat and key in own:
            out |= {
                "changed": True,
                "note": "Only in this chat."
                if s.get("chat")
                else f"Only in this chat. In general: {shown_value(self.usual.get(key))}",
                "reset": lambda: self.change({key: None}),
            }
        return out

    def offer_for(self, f: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any] | None:
        """What the file of this entry has for a field, to be taken over by hand."""
        key = f["key"]
        text = self.app.offers.get(entry["id"], {}).get(key)  # type: ignore[attr-defined]
        if not text or text == entry.get(key):
            return None
        return {
            "kind": "button",
            "id": f"load {key}",
            "label": f.get("load") or "Load what the file has",
            "hint": one_line(text, 200),
            "run": lambda: self.at_once(lambda: self.put_in_entry(key, text)),
        }

    def list_of(
        self, s: dict[str, Any], entries: list[dict[str, Any]], path: tuple[tuple[str, str], ...]
    ) -> list[dict[str, Any]]:
        """The entries of a list, each of which leads to its fields."""
        app: Any = self.app
        what, key = s.get("item") or "entry", s["key"]
        marks = {
            str(self.p["values"].get(x["key"])): x["mark"]
            for x in self.p["settings"]
            if x.get("of") == key and x.get("mark") and self.p["values"].get(x["key"])
        }

        def called(e, i):
            return f"{what.capitalize()} {i + 1}" if s.get("by") else e.get("name") or "Without a name"

        def do(work):
            return self.at_once(lambda: self.change_list(path, key, work))

        def add(start: dict[str, Any]) -> None:
            new = {**start, "id": secrets.token_hex(4)}
            if offers := new.pop("offers", None):  # Not a part of the entry: it is only offered, below its field.
                app.offers[new["id"]] = offers
            if not s.get("by"):
                taken = {e.get("name") for e in entries}
                new["name"] = next(
                    n for i in range(1, 1000) if (n := new["name"] if i == 1 else f"{new['name']} {i}") not in taken
                )
            self.at_once(
                lambda: self.change_list(path, key, lambda all: [*all, new]),
                lambda: app.go(
                    PluginPage(self.place, self.p, None, (*path, (key, new["id"])), called(new, len(entries)))
                ),
            )

        def begin() -> None:
            if s.get("by"):
                return add({})
            app.push_screen(Line(f"Name of the new {what}"), lambda name: add({"name": name}) if name else None)
            return None

        def read(file: str) -> None:
            async def go() -> None:
                try:
                    data = base64.b64encode(Path(file).expanduser().read_bytes()).decode()
                except OSError as error:
                    return app.tell(f"This file could not be read: {error}", bad=True)
                if got := await app.ask("POST", f"/plugins/{self.p['id']}/read", {"data": data}):
                    add({"name": Path(file).stem[:60], **got})
                return None

            app.run_worker(go())

        def move(at: int, by: int) -> Any:
            def work(all: list[dict[str, Any]]) -> list[dict[str, Any]]:
                if 0 <= at + by < len(all):
                    all.insert(at + by, all.pop(at))
                return all

            return lambda: do(work)

        out: list[dict[str, Any]] = [] if s.get("group") == s["label"] else [{"kind": "heading", "text": s["label"]}]
        for i, e in enumerate(entries):
            name = called(e, i)
            out.append(
                {
                    "kind": "link",
                    "name": f"{key}/{e['id']}",
                    "label": name,
                    "value": "  ·  ".join(
                        x for x in (marks.get(e["id"], ""), summary(s, e, self.p["values"])) if x and x != name
                    ),
                    "hint": s.get("hint", ""),
                    "run": lambda e=e, name=name: app.go(
                        PluginPage(self.place, self.p, None, (*path, (key, e["id"])), name)
                    ),
                    "menu": [
                        Command("up", name, "Move it up", move(i, -1), keys="U", off="" if i else "It is the first"),
                        Command(
                            "down",
                            name,
                            "Move it down",
                            move(i, 1),
                            keys="J",
                            off="" if i < len(entries) - 1 else "It is the last",
                        ),
                        Command(
                            "double",
                            name,
                            "A copy of it",
                            lambda e=e: add({k: v for k, v in e.items() if k != "id"}),
                            keys="C",
                        ),
                        Command(
                            "gone",
                            name,
                            "Delete it…",
                            lambda e=e, name=name: app.sure(
                                f"Delete {one_line(name, 60)}?",
                                "This cannot be undone.",
                                "Delete it",
                                lambda: do(lambda all: [x for x in all if x["id"] != e["id"]]),
                            ),
                            keys="X",
                        ),
                    ],
                }
            )
        out.append(
            {
                "kind": "link",
                "name": f"{key} add",
                "label": f"Add {'an' if what[0] in 'aeiou' else 'a'} {what}…",
                "does": "add",
                "hint": s.get("hint", ""),
                "run": begin,
            }
        )
        if s.get("read"):
            out.append(
                {
                    "kind": "link",
                    "name": f"{key} read",
                    "label": f"{s['read']}…",
                    "does": "read a file",
                    "run": lambda: app.push_screen(
                        Line(s["read"], placeholder="Path of the file"),
                        lambda file: read(file.strip('"')) if file else None,
                    ),
                }
            )
        return out

    def parts(self) -> list[dict[str, Any]]:
        p = self.p
        out: list[dict[str, Any]] = []
        if self.path:
            if not (found := self.where()):
                return [{"kind": "text", "text": "It is not there any more.", "tone": "muted"}]
            s, entry = found
            fields = s["fields"]
            if not s.get("by"):
                out.append(
                    {
                        "kind": "text",
                        "name": "name",
                        "label": "Name",
                        "value": entry.get("name") or "",
                        "save": lambda v: self.put_in_entry("name", v.strip() or "Without a name"),
                    }
                )
            seen = [
                f
                for f in fields
                if (not f.get("when") or entry.get(f["when"]) is True)
                and all(str(entry.get(by) or "") in of for by, of in (f.get("only") or {}).items())
            ]
        else:
            s, entry, seen = (
                {},
                None,
                [x for x in p["settings"] if (x["type"] != "list" if self.chat else not x.get("chat"))],
            )
            if p["error"]:
                out.append({"kind": "text", "text": p["error"], "tone": "bad"})
        if self.note:
            out.append({"kind": "text", "text": self.note, "tone": "muted"})
        for group in dict.fromkeys(f.get("group") or "" for f in seen):
            inside = [f for f in seen if (f.get("group") or "") == group]
            if group:
                out.append({"kind": "heading", "text": group, "fold": bool(inside[0].get("fold"))})
            for f in inside:
                if f["type"] == "list":
                    out += self.list_of(f, (entry if entry is not None else p["values"]).get(f["key"]) or [], self.path)
                else:
                    out.append(self.field_of(f, entry, s.get("usual")))
                    if entry is not None and (button := self.offer_for(f, entry)):
                        out.append(button)
        if not seen:
            out.append({"kind": "text", "text": "This plugin has no settings.", "tone": "muted"})
        return out
