"""What is around the chat: how the pages about settings, models, tools, plugins, sub-agents, tasks, links and files are reached, and the two small ones about the account and this CalHarness."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from textual import work

from .chat import clean, one_line
from .client import Failed
from .commands import Command
from .forms import Form
from .inside import Inside
from .memories import Memories
from .pages import Folder, Item
from .places import WorkspacePage, at_least, tree
from .settings import SECTIONS, Section, Settings
from .sharing import START, TEXT_MOST, Export, Import, Links, People, moment, read_chat
from .tools import NEXT, Models, PluginPage, Tools
from .windows import Choose, Line, Write
from .working import Agents, Tasks


class Account(Form):
    """One's own account, and where one is signed in."""

    EVERY = 1e9

    def __init__(self, place: str):
        super().__init__("Your account", place)
        self.sessions: list[dict[str, Any]] = []

    async def fetch(self) -> None:
        self.app.me = (await self.get("/me"))["user"]  # type: ignore[attr-defined]
        self.sessions = (await self.get("/sessions"))["sessions"]

    async def save(self, f: dict[str, Any], value: Any) -> bool:
        app: Any = self.app
        if await app.ask("PATCH", f"/users/{app.me['id']}", {f["name"]: value}) is None:
            return False
        app.me = {**app.me, f["name"]: value}
        return True

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        me = app.me
        out: list[dict[str, Any]] = [
            {"kind": "text", "name": "name", "label": "Your name", "value": me["name"], "limit": 60},
            {
                "kind": "text",
                "name": "email",
                "label": "Your email",
                "value": me.get("email") or "",
                "limit": 200,
                "placeholder": "To sign in with",
            },
            {
                "kind": "text",
                "name": "nickname",
                "label": "Nickname for the model",
                "value": me.get("nickname") or "",
                "limit": 60,
                "placeholder": "None",
                "hint": "What the model calls you in place of your name.",
            },
            {
                "kind": "switch",
                "name": "tell_name",
                "label": "Give my name to the model",
                "value": bool(me.get("tell_name")),
                "hint": f"In your chats it reads: “The user's {'nickname' if me.get('nickname') else 'name'} is {me.get('nickname') or me['name']}.”"
                if me.get("tell_name")
                else "Your nickname, or your name when there is no nickname. Never both.",
            },
            {
                "kind": "switch",
                "name": "auto_login",
                "label": "Allow auto-login",
                "value": me.get("auto_login") is not False,
                "hint": "CALHARNESS_AUTO_LOGIN in the .env file can sign you in when CalHarness starts. Without this it always asks for your password. Only you can change it.",
            },
            {
                "kind": "button",
                "id": "password",
                "label": "Change your password…",
                "key": "p",
                "run": lambda: app.run_worker(self.password()),
            },
            {"kind": "heading", "text": "Where you are signed in"},
        ]
        for s in self.sessions:
            used = "just now" if time.time() * 1000 - s["used_at"] < 3_600_000 else moment(s["used_at"])
            out.append(
                {
                    "kind": "link",
                    "name": s["id"],
                    "label": (s["browser"] or "A browser") + (" (here)" if s["here"] else ""),
                    "value": f"since {moment(s['created_at'])}, last used {used}",
                    "does": "sign out",
                    "run": lambda s=s: (
                        app.sign_out()
                        if s["here"]
                        else self.act("DELETE", f"/sessions/{s['id']}", said="Signed out there")
                    ),
                }
            )
        if len(self.sessions) > 1:
            out.append(
                {
                    "kind": "button",
                    "id": "others",
                    "label": "Sign out everywhere else",
                    "key": "e",
                    "run": lambda: self.act("DELETE", "/sessions/others", said="Signed out everywhere else"),
                }
            )
        return out

    async def password(self) -> None:
        app: Any = self.app
        current = (
            await app.push_screen_wait(Line("The password you have now", secret=True))
            if app.me.get("has_password")
            else ""
        )
        if current is None or not (new := await app.push_screen_wait(Line("Your new password", secret=True))):
            return
        if (
            await app.push_screen_wait(
                Line(
                    "The new password once more",
                    secret=True,
                    check=lambda said: "" if said == new else "It is not the same.",
                )
            )
            is not None
        ):
            await app.ask(
                "PATCH", f"/users/{app.me['id']}", {"current": current, "password": new}, "Your password is changed"
            )
            self.load(quiet=True)


HINDERED = {
    "off": "Updating from here is turned off (CALHARNESS_DISABLE_UPDATES in the file .env). Whoever hosts this CalHarness can update it by hand.",
    "source": "This CalHarness runs from its source code: git pull gets the new version.",
    "start": "This CalHarness cannot restart itself, so it has to be updated by hand.",
}


class About(Form):
    """Which version runs, and where it can be reached."""

    EVERY = 1e9

    def __init__(self, place: str):
        super().__init__("About CalHarness", place)
        self.about: dict[str, Any] = {}
        self.https: dict[str, Any] = {}
        self.updates: dict[str, Any] = {}  # Others than administrators only have it once they looked.

    async def fetch(self) -> None:
        self.about, self.https = await self.get("/about"), await self.get("/https")
        app: Any = self.app
        if app.me.get("admin"):
            self.updates = await self.get("/updates")

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        a, h = self.about, self.https
        if not a:
            return []
        started = a["started"] * (1 if a["started"] > 1e11 else 1000)
        lines = {
            "Version": a["version"],
            "Commit": f"{a['commit']}{', changed since' if a['changed'] else ''}" if a.get("commit") else "",
            "Date": (a.get("date") or "").replace("T", " ").rstrip("Z"),
            "Python": a["python"],
            "Runs since": moment(started),
            "Your data": a.get("data") or "",
            "Address": app.client.address,
        }
        out: list[dict[str, Any]] = [{"kind": "text", "text": f"{k}: {v}"} for k, v in lines.items() if v]
        out += self.about_updates(bool(app.me.get("admin")))
        out.append({"kind": "heading", "text": "HTTPS"})
        if h["on"]:
            out += [{"kind": "text", "text": address} for address in h["addresses"]]
            if h.get("fingerprint") and not h["own"]:
                out.append(
                    {"kind": "text", "text": f"Fingerprint of its certificate: {h['fingerprint']}", "tone": "muted"}
                )
            out.append(
                {
                    "kind": "text",
                    "text": "Each device has to trust its certificate once. How is on the page in the browser, under Settings, HTTPS.",
                    "tone": "muted",
                }
            )
        else:
            out.append(
                {
                    "kind": "text",
                    "text": (
                        "Others in your network reach CalHarness without encryption."
                        if h["network"]
                        else "Only this computer reaches CalHarness now."
                    )
                    + " Set CALHARNESS_HTTPS=1 in the file .env and restart: then your network reaches it with HTTPS only.",
                    "tone": "muted",
                }
            )
        if a.get("can_restart") and app.me.get("admin"):
            out.append(
                {
                    "kind": "button",
                    "id": "restart",
                    "label": "Restart CalHarness…",
                    "key": "r",
                    "hint": "Starts it again with the files as they are now, for example after an update",
                    "run": lambda: app.run_worker(self.restart()),
                }
            )
        return out

    def about_updates(self, admin: bool) -> list[dict[str, Any]]:
        app: Any = self.app
        u = self.updates
        newer = u.get("newer")
        said = [u["error"]] if u.get("error") else []
        if newer:
            said.append(f"CalHarness {newer['version']} is out. You have {u['version']}. {newer['page']}")
            if u["ready"] == newer["version"]:
                said.append("The new version is put in place at the next start.")
            if not admin:
                said.append("Whoever runs this CalHarness can update it.")
            elif u["hindered"]:
                said.append(HINDERED[u["hindered"]])
        elif u.get("looked") and not u["error"]:
            said.append("There is no newer version.")
        if failed := u.get("failed"):
            said.append(
                f"CalHarness {failed['version']} could not be put in place, so the version before is back. {failed['why']}."
            )
        out: list[dict[str, Any]] = [{"kind": "heading", "text": "Updates"}]
        out += [{"kind": "text", "text": text} for text in said]
        if newer and admin and not u["hindered"]:
            out.append(
                {
                    "kind": "button",
                    "id": "update",
                    "label": f"Update to {newer['version']}…",
                    "key": "u",
                    "hint": "Fetches it from GitHub and restarts CalHarness. Nothing of yours is changed",
                    "run": lambda: app.run_worker(self.restart(version=newer["version"])),
                }
            )
        if newer and admin:
            out.append(
                {
                    "kind": "button",
                    "id": "ignore",
                    "label": "Tell me of this version again" if u["ignored"] else "Ignore this version",
                    "key": "i",
                    "hint": "" if u["ignored"] else "You are told again when there is a newer one",
                    "run": lambda: app.run_worker(self.answer("show" if u["ignored"] else "ignore")),
                }
            )
        out.append(
            {
                "kind": "button",
                "id": "look",
                "label": "Look for a newer version",
                "key": "l",
                "hint": "Asks GitHub",
                "run": lambda: app.run_worker(self.look()),
            }
        )
        return out

    async def answer(self, said: str) -> None:
        app: Any = self.app
        if await app.ask("POST", "/updates/answer", {"answer": said}):
            self.load(quiet=True)

    async def look(self) -> None:
        app: Any = self.app
        if got := await app.ask("POST", "/updates/look"):
            self.updates = got
            self.load(quiet=True)

    async def restart(self, force: bool = False, version: str = "") -> None:
        """With a version, that one is put in place meanwhile."""
        app: Any = self.app
        if (
            not force
            and await app.push_screen_wait(
                Choose(
                    f"Update to CalHarness {version}?" if version else "Restart CalHarness?",
                    ("It is fetched from GitHub, and CalHarness restarts. " if version else "")
                    + "For everyone who uses it. You are asked again if that cuts something off.",
                    [("no", "Leave it"), ("yes", "Update it" if version else "Restart it")],
                )
            )
            != "yes"
        ):
            return
        more = {"version": version} if version else {}
        if (
            got := await app.ask("POST", "/updates" if version else "/restart", {"force": force, **more}, wait=600)
        ) is None:
            return
        if lost := got.get("lost"):
            words = ", ".join(
                f"{lost[k]} {name}"
                for k, name in (
                    ("replies", "replies that are being written"),
                    ("jobs", "pictures or other jobs that are running"),
                    ("temporary", "temporary chats"),
                )
                if lost.get(k)
            )
            if (
                await app.push_screen_wait(
                    Choose(
                        "Restart it anyway?",
                        f"This cuts off or ends: {words}.",
                        [("no", "Leave it"), ("yes", "Restart it anyway")],
                    )
                )
                == "yes"
            ):
                await self.restart(True, version)
            return
        app.tell(f"CalHarness {'updates' if version else 'restarts'}. The terminal connects again by itself.")


class Around(Inside):
    """The part of Terminal that opens these pages."""

    def _begin_around(self: Any) -> None:
        self.shared_options: dict[str, Any] = dict(START)
        self.link_passwords: dict[str, str] = {}  # Of the links made since the start. They are kept nowhere else.

    # --- settings ---

    def open_settings(self: Any, chat: bool = False) -> None:
        self.go_only(Settings(self.workspace_id, self.chat_id if chat and self.chat.info else None))

    def open_section(self: Any, name: str, key: str = "") -> None:
        self.go(Section(self.workspace_id, name, None, key))

    def go_workspace(self: Any) -> None:
        if (w := self.workspace) and not w["locked"]:
            self.go(WorkspacePage(w["id"], w["name"]))

    def open_account(self: Any) -> None:
        self.go(Account(self.workspace_id))

    def open_about(self: Any) -> None:
        self.go(About(self.workspace_id))

    def open_models(self: Any) -> None:
        self.go(Models(self.workspace_id))

    def open_tools(self: Any, chat: str | None = None) -> None:
        self.go(Tools(self.workspace_id, chat))

    def plugin_links(self: Any, plugins: list[dict[str, Any]], chat: str | None, page: Form) -> list[dict[str, Any]]:
        """Each plugin, on or off, with its settings behind it."""

        def turn(p: dict[str, Any], value: bool | None) -> None:
            async def go() -> Any:
                if got := await self.ask(
                    "PATCH", f"/plugins/{p['id']}" + (f"?chat={chat}" if chat else ""), {"enabled": value}, wait=60
                ):
                    page.plugins = got["plugins"]  # type: ignore[attr-defined]
                    if not chat:
                        self.plugins = got["plugins"]
                        self.dirty |= {m["id"] for m in self.chat.path}
                        self.redraw.set()
                return got

            page.at_once(go)

        out = []
        for p in plugins:
            own = p.get("own") or {}
            n = len(own.get("settings") or {}) + ("enabled" in own)
            menu = (
                [Command("general", one_line(p["name"], 60), "As in general", lambda p=p: turn(p, None), keys="G")]
                if chat and "enabled" in own
                else []
            )
            out.append(
                {
                    "kind": "link",
                    "name": f"plugin {p['id']}",
                    "label": p["name"],
                    "switch": p["enabled"],
                    "value": f"{n} of its own" if n and chat else "" if chat else one_line(p["description"], 200),
                    "hint": clean(p["description"]),
                    "tone": "bad" if p["error"] else "",
                    "under": [p["error"]] if p["error"] else [],
                    "turn": lambda p=p: turn(p, not p["enabled"]),
                    "run": lambda p=p: (
                        self.go(PluginPage(self.workspace_id, p, chat))
                        if p["enabled"]
                        else self.tell("Turn it on first, with Space.")
                    ),
                    "menu": menu,
                }
            )
        if not chat:

            async def look() -> Any:
                if got := await self.ask("POST", "/plugins/reload", wait=60):
                    page.plugins = got["plugins"]  # type: ignore[attr-defined]
                return got

            out.append(
                {
                    "kind": "link",
                    "name": "reload",
                    "label": "Look for plugins again",
                    "does": "look",
                    "hint": "A plugin is a program that runs with your rights, so only turn on ones you trust. How to write one is in docs/PLUGINS.md.",
                    "run": lambda: page.at_once(look, lambda: self.tell("These are all there are")),
                }
            )
        return out

    # --- work, links and files ---

    def open_memories(self: Any, place: str = "", start: str = "") -> None:
        """Of the open chat, or of a place in the list of chats."""
        if not start:
            return self.go_only(Memories(self.workspace_id, self.chat_id))
        chat = next((c for c in self.chats if c["id"] == self.chat_id), None)
        self.back_to(0)
        self.go(Memories(place, chat["id"] if chat and chat["workspace_id"] == place else None, start))
        return None

    def open_agents(self: Any) -> None:
        if not self.chat.info:
            return self.tell("Open a chat first.")
        self.show_agents(self.chat.info.get("parent_id") or self.chat_id)
        return None

    def show_agents(self: Any, chat: str) -> None:
        self.go_only(Agents(self.workspace_id, chat))

    def open_tasks(self: Any) -> None:
        self.go_only(Tasks(self.workspace_id))

    def open_links(self: Any) -> None:
        self.go(Links(self.workspace_id))

    def share_chat(self: Any, chat: dict[str, Any] | None = None) -> None:
        c = chat or self.chat.info
        self.go_only(Links(self.workspace_id, "chat", c["id"], c["title"]))

    def share_file(self: Any, id: str, name: str) -> None:
        self.go(Links(self.workspace_id, "file", id, name))

    def export(self: Any) -> None:
        self.go_only(Export(self.workspace_id, self.chat_id, self.chat.info["title"]))

    def open_people(self: Any, kind: str, id: str, name: str) -> None:
        self.go(People(self.workspace_id, kind, id, name))

    def open_file(self: Any, id: str) -> None:
        """A file of the Library."""
        self.back_to(0)
        self.go(Folder(self.workspace_id))
        self.go(Item(self.workspace_id, id, ""))

    async def import_file(self: Any, name: str) -> None:
        """Shows what a file holds, before it becomes a chat."""
        file = Path(name.strip().strip('"')).expanduser()

        def read() -> tuple[dict[str, Any], dict[str, bytes]]:
            if file.stat().st_size > TEXT_MOST:
                raise Failed(f"{file.name} is too large.")
            return read_chat(file.read_bytes(), file.name)

        try:
            chat, pictures = await asyncio.to_thread(read)
            missing, source = [], "CalHarness"
            if "format" not in chat:
                got = await self.client.call("POST", "/chats/convert", chat, 60)
                chat, missing, source = got["chat"], got["missing"], "LM Studio"
        except Failed as error:
            return self.tell(error, bad=True)
        except OSError as error:
            return self.tell(f"This file could not be read: {error.strerror or error}", bad=True)
        self.back_to(0)
        self.go(Import(self.workspace_id, chat, pictures, source, missing))
        return None

    @work(exclusive=True, group="title")
    async def suggest_title(self: Any) -> None:
        """The model finds one, and the user has the last word."""
        id = self.chat_id
        self.tell("The model looks for a title…")
        if (got := await self.ask("POST", f"/chats/{id}/suggest-title", wait=300)) and got.get("title"):
            if name := await self.push_screen_wait(Line("The title of this chat", got["title"])):
                await self.ask("PATCH", f"/chats/{id}", {"title": name}, "Renamed")

    # --- commands ---

    def around_commands(self: Any) -> list[Command]:
        o, group, this, chat, w = self.options, "Actions", "This chat", self.chat.info, self.workspace
        may = bool(w and not w["locked"] and at_least(w["level"], "full"))
        out = [
            Command(
                "settings",
                group,
                "Settings",
                self.open_settings,
                keys=o.key("settings"),
                words="preferences options system prompt sampling temperature plugins account",
                slash=["settings", "config"],
            ),
            Command(
                "tools",
                group,
                "Tools and tool servers",
                lambda: self.go_only(Tools(self.workspace_id)),
                keys=o.key("tools"),
                words="mcp servers permissions",
                slash=["tools", "mcp"],
            ),
            Command(
                "models",
                group,
                "Load and unload models",
                lambda: self.go_only(Models(self.workspace_id)),
                words="llm memory vram context length",
                slash=["models"],
            ),
            Command(
                "tasks",
                group,
                "Tasks",
                self.open_tasks,
                keys=o.key("tasks"),
                words="background work queue running waiting failed",
                slash=["tasks"],
            ),
            Command(
                "links",
                group,
                "Shared links",
                lambda: self.go_only(Links(self.workspace_id)),
                words="public url",
                quiet=True,
                slash=["links"],
            ),
            Command(
                "import",
                group,
                "Import a chat…",
                ask=self.import_file,
                words="open file lm studio json zip",
                placeholder="Path of a file from CalHarness or LM Studio",
                quiet=True,
                slash=["import"],
            ),
            Command(
                "new-workspace",
                group,
                "New workspace…",
                ask=self.new_workspace,
                words="create project",
                placeholder="Its name",
                quiet=True,
            ),
        ]
        if w and not w["locked"]:
            out.append(
                Command(
                    "workspace-settings",
                    group,
                    "Settings of this workspace",
                    self.open_workspace,
                    hint=one_line(w["name"], 40),
                    words="mounts folders password delete rename",
                    slash=["place"],
                )
            )
            if may:
                out.append(
                    Command(
                        "folder",
                        group,
                        "New folder…",
                        ask=lambda name: self.placed(
                            "POST", f"/workspaces/{w['id']}/folders", {"name": name}, "The folder is there"
                        ),
                        words="sort group chats",
                        placeholder="Its name",
                        quiet=True,
                        slash=["folder"],
                    )
                )
                rows = [r for r in tree(w, [], set()) if r[0] == "place"]
                out += [
                    Command(
                        f"place {r[1]['id']}",
                        "Folders",
                        one_line(r[1]["name"], 100),
                        lambda r=r: self.show_place(w, r[1]),
                        hint="Mount" if "path" in r[1] else "Folder",
                        quiet=True,
                    )
                    for r in rows
                ]
            if w["level"] == "own" and self.me.get("computer"):
                out.append(
                    Command(
                        "mount",
                        group,
                        "Add a mount…",
                        lambda: self.add_mount(w),
                        hint="A folder the model can work in",
                        words="files computer directory",
                        quiet=True,
                        slash=["mount"],
                    )
                )
        out.append(
            Command(
                "memories",
                group,
                "Memories",
                self.open_memories,
                words="remember notes forget headline workspace folder chat",
                slash=["memories", "memory"],
            )
        )
        steps = [*self.step_commands("chat"), *self.step_commands("workspace")]
        if len(steps) == 1:
            steps[0].keys = o.key("steps")
        elif steps:
            out.append(
                Command(
                    "steps", group, "Pages of plugins", self.open_steps, keys=o.key("steps"), words="forge saved sets"
                )
            )
        out += steps
        for _, name, about, fields in SECTIONS:
            if name != "Tools" and (
                self.me.get("admin") or not fields or any(f[4].get("only") != "admin" for f in fields)
            ):
                out.append(
                    Command(
                        f"section {name}",
                        "Settings",
                        name,
                        lambda name=name: self.show_section(name),
                        words=clean(about) + " " + " ".join(f[1] for f in fields),
                        quiet=True,
                    )
                )
        if self.me.get("computer"):
            out.append(
                Command(
                    "chat-tools",
                    this,
                    "Tools of this chat" if self.chat_id else "Tools of the new chat",
                    lambda: self.go_only(Tools(self.workspace_id, self.chat_id or NEXT)),
                    words="mcp servers permissions choose",
                    slash=["chat-tools"],
                )
            )
        if not self.chat_id and self.workspace_id:
            out.append(
                Command(
                    "chat-settings",
                    this,
                    "Set up the new chat",
                    self.set_up,
                    hint="Its settings, before its first message",
                    words="system prompt sampling temperature tools access settings",
                    slash=["chat-settings"],
                )
            )
        if chat:
            mine = next((c for c in self.chats if c["id"] == self.chat_id), {})
            own, no = (
                at_least(mine.get("level") or "own", "own"),
                "It moves with the chat it works for" if chat.get("parent_id") else "",
            )
            out += [
                Command(
                    "chat-settings",
                    this,
                    "Settings of this chat",
                    lambda: self.open_settings(True),
                    words="system prompt sampling temperature tools access",
                    quiet=True,
                    slash=["chat-settings"],
                ),
                Command(
                    "agents",
                    this,
                    "Sub-agents",
                    self.open_agents,
                    keys=o.key("agents"),
                    words="helpers children tasks",
                    slash=["agents"],
                ),
                Command(
                    "move",
                    this,
                    "Move this chat…",
                    self.move_chat,
                    words="folder workspace project",
                    quiet=True,
                    off=no,
                    slash=["move"],
                ),
                Command(
                    "system",
                    this,
                    "System prompt of this chat…",
                    self.edit_system,
                    words="instructions",
                    quiet=True,
                    slash=["system"],
                ),
                *(
                    []
                    if chat.get("temporary")
                    else [
                        Command(
                            "share",
                            this,
                            "Share this chat…",
                            self.share_chat,
                            words="link public people export html pdf json zip markdown save file",
                            quiet=True,
                            off="" if own else "Only its owner can share it",
                            slash=["share"],
                        )
                    ]
                ),
                *(
                    [
                        Command(
                            "new-title",
                            this,
                            "A new title from the model…",
                            self.suggest_title,
                            words="rename name",
                            quiet=True,
                        )
                    ]
                    if self.chat.path
                    else []
                ),
            ]
        return out

    def show_section(self: Any, name: str) -> None:
        self.back_to(0)
        self.go(Settings(self.workspace_id))
        self.go(Section(self.workspace_id, name))

    def edit_system(self: Any) -> None:
        """The system prompt of the open chat, at once."""
        id, info = self.chat_id, self.chat.info
        own = info.get("system_prompt")

        def save(got: tuple[str, str] | None) -> None:
            if got and got[1] != own:
                self.do("PATCH", f"/chats/{id}", {"system_prompt": got[1]}, "It counts from your next message")

        self.push_screen(
            Write(
                "System prompt of this chat",
                own if own is not None else self.settings.get("system_prompt") or "",
                [("save", "Save")],
                hint="" if own is not None else "This is the one of your settings. A change counts only for this chat.",
                empty=True,
            ),
            save,
        )
