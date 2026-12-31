"""Plugins: folders with a plugin.json and a plugin.py. How to write one is in docs/PLUGINS.md.

A plugin claims labels of code blocks and offers buttons on them. It can also tell the model about itself.
Its code runs inside the server with the user's rights, so nothing is imported before the user turns it on,
and plugins are only ever read from disk, never fetched.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import importlib.util
import json
import logging
import re
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import library, media, pictures, programs, store, tags, times, users
from .asking import Ask, Call, Control
from .config import ROOT, Config
from .db import Database
from .line import Lines, Place
from .panels import Action, Element, Field, Page, PageView, Panel, Pressed, View  # noqa: F401  Plugins take them from here.
from .prompt import TOOL_SIDE
from .texts import Texts, of_tools
from .tools import Tool, ToolError, ToolResult

log = logging.getLogger("calharness")
UI_FILE = re.compile(r"[A-Za-z0-9_-]+\.(js|css)")
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
TYPES = {
    "text": str,
    "long": str,
    "url": str,
    "number": (int, float),
    "switch": bool,
    "choice": str,
    "names": list,
    "list": list,
}
TOOLS = "plugin-"  # Before the id of a plugin that has tools for the model.
LIST_LIMIT = 200  # Entries of a list, and names in one.
JOB_LIMIT = 60  # Minutes, for a plugin without a setting "give_up".
PICTURE_LIMIT = 8  # That one job works with.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`\n]*\n(.*?)^ {0,3}\1[`~]*[ \t]*$", re.M | re.S)


class PluginError(Exception):
    """A problem to show the user as it is written."""


class Stopped(PluginError):
    """The user stopped it, and there is nothing to show."""


@dataclass
class Block:
    label: str
    text: str


@dataclass
class Picture:
    """A picture of the chat that a job works with."""

    tag: str  # Its id, such as "forge:fox-snow-2" or "img:3".
    label: str
    data: bytes


@dataclass
class Job:
    """What a plugin gets when a button is pressed or a command is picked."""

    action: str  # The id of the button or the command.
    block: Block  # For a command, its text is what the user typed and it has no label.
    after: list[Block]  # The plugin's other blocks that follow, up to the next one with the same label.
    settings: dict[str, Any]
    data: dict[str, Any] = field(
        default_factory=dict
    )  # What a component of the plugin sent along. Check it, since it comes from the page.
    saved: dict[str, Any] = field(
        default_factory=dict
    )  # What the plugin's `prepare` gave for this job. It is kept until the job is done, so that one that was cut off can run again as it was.
    pictures: list[Picture] = field(
        default_factory=list
    )  # Those that were named for it, in that order. Found and checked by the server.
    of: dict[str, Any] | None = (
        None  # The picture whose button was pressed, see "pictures" of ui: {"data": the facts about it, "number": which of its run}. `block` and `data` are those it was made with. `prepare` works out what changes.
    )
    stopping: asyncio.Event = field(
        default_factory=asyncio.Event
    )  # Set when the user wants it to stop. Only for plugins with "stop": true. Others are cut off.
    many: int = 1  # How many pictures it is going to be. `prepare` can say it, so that they get numbers in a row.
    tell: Callable[..., None] = lambda *_, **__: (
        None
    )  # tell(share=0.4, note="Step 12 of 30", picture="data:image/jpeg;base64,...") while it runs.


@dataclass
class Result:
    note: str = ""  # Shown to the user.
    images: list[tuple[bytes, str]] = field(default_factory=list)  # (data, media type).
    data: dict[str, str | int | float] = field(default_factory=dict)  # Facts about it, by the name to show.
    sheet: tuple[bytes, str] | None = (
        None  # One picture with all of them on it. Only the user sees it, and it is not counted.
    )


@dataclass
class Wish:
    """What a plugin's `ask` and `tool` get when the model calls one of its tools."""

    tool: str
    args: dict[str, Any]  # As the model wrote them. Check them.
    settings: dict[str, Any]
    made: list[
        dict[str, Any]
    ]  # What this plugin made in this chat so far, oldest first: title, label, data, images, message.
    answers: dict[str, Any] = field(default_factory=dict)  # What the user chose, by the id of the control.
    running: list[dict[str, Any]] = field(
        default_factory=list
    )  # What it is making right now, as in `made` but without images.
    named: set[str] = field(
        default_factory=set
    )  # The pictures that the message being answered names or brings along, by their tags. Then the user means exactly these. What was made or started since that message has `since` in `made` and `running`.
    waited: list[dict[str, Any]] = field(
        default_factory=list
    )  # After a `Reply(wait=…)`: what came of those, also what failed (`status`, `note`).
    pictures: list[dict[str, Any]] = field(
        default_factory=list
    )  # Every picture of this chat, oldest first: tag, label, url. Also those the user attached. `made` is what the Library knows of how it was made, where it does: prompt, data.


@dataclass
class Start:
    """Something to start for the model, as a button would."""

    action: str  # One of `ui.actions`.
    text: str
    title: str
    source: str = ""  # The name the component gives to `Made`.
    data: dict[str, Any] = field(default_factory=dict)
    pictures: list[str] = field(default_factory=list)  # Ids of pictures it works with, see `Job.pictures`.


@dataclass
class Reply:
    """What comes of a tool call."""

    text: str  # For the model. With `start`, {id} in it becomes the id of what was started. With several, {id1} is that of the first.
    show: tuple[str, str] | None = (
        None  # (label, text) of a block that the page shows below the call, as if the model had written it.
    )
    start: Start | list[Start] | None = (
        None  # Several are started one after another. With the same `press` in their data they are reviewed together, see PLUGINS.md.
    )
    wait: list[str] = field(
        default_factory=list
    )  # `id` of results in `Wish.running` to wait for. Then `tool` is called again with a new `Wish`, and its next answer counts.
    pictures: list[str] = field(default_factory=list)  # Ids of pictures of this chat that the model gets to see.
    keep: dict[str, Any] = field(
        default_factory=dict
    )  # Settings the user chose in the question. They are saved where the control "access" says: "chat" or "always". See `lasting`.


def lasting(again: str, chat: str, always: str) -> Control:
    """A control for `ask`: whether the user is asked the next time too. Its id is known to the app, which checks who may choose what."""
    everywhere = (who := users.current()) is not None and who.admin
    return Control(
        "access",
        "choice",
        "Next time",
        [
            {"value": "again", "label": again},
            {"value": "chat", "label": chat},
            *([{"value": "always", "label": always}] if everywhere else []),
        ],
        default="again",
    )


@dataclass
class Look:
    """What a plugin's `monitor` gets, about every two seconds while the monitor is open."""

    settings: dict[str, Any]
    table: programs.Table  # Every process at this moment.

    def program(
        self, name: str, *, folder: str = "", names: tuple[str, ...] = (), port: int | None = None
    ) -> programs.Program:
        """A program with everything it started, found by its folder, the names of its files or the port it answers at."""
        return programs.Program(name, self.table.find(folder=folder, names=names, port=port))


@dataclass
class Reading:
    """What `monitor` gives back. Everything is optional."""

    programs: list[programs.Program] = field(default_factory=list)  # Each gets a line with its graphics memory and RAM.
    data: dict[str, str | int | float] = field(default_factory=dict)  # Other numbers, by the name to show.
    note: str = ""


def fits(s: dict[str, Any], value: Any) -> bool:
    """Whether a setting can have this value."""
    if not isinstance(value, TYPES[s["type"]]) or (s["type"] != "switch" and isinstance(value, bool)):
        return False
    if s["type"] == "choice":
        return value in s["options"]
    if s["type"] == "url":
        return value.startswith(("http://", "https://"))
    if s["type"] == "number":
        return s.get("min", value) <= value <= s.get("max", value) and (not s.get("whole") or value == int(value))
    if s["type"] == "names":
        return len(value) <= LIST_LIMIT and all(
            isinstance(v, str) and v.strip() and re.fullmatch(s.get("pattern", r"[\s\S]*"), v, re.I) for v in value
        )
    if s["type"] in ("text", "long") and len(value) > s.get("limit", len(value)):
        return False
    return s["type"] != "list" or value == entries(s, value)


def entries(s: dict[str, Any], value: list) -> list[dict[str, Any]]:
    """The entries of a list without what does not fit, so that one bad value does not cost the user the rest."""
    fields, out, seen = {f["key"]: f for f in s["fields"]}, [], set()
    for entry in value[:LIST_LIMIT]:
        if (
            not isinstance(entry, dict)
            or not all(
                isinstance(entry.get(k), str) and entry[k].strip() for k in (("id",) if s.get("by") else ("id", "name"))
            )
            or entry["id"] in seen
        ):
            continue
        seen.add(entry["id"])
        entry = {
            k: entries(fields[k], v) if k in fields and fields[k]["type"] == "list" and isinstance(v, list) else v
            for k, v in entry.items()
        }
        out.append(
            {
                k: v
                for k, v in entry.items()
                if k == "id" or (k == "name" and isinstance(v, str)) or (k in fields and fits(fields[k], v))
            }
        )
    return out


class Plugin:
    def __init__(self, folder: Path, bundled: bool):
        self.id, self.folder, self.bundled = folder.name, folder, bundled
        self.error, self.module, self.manifest = "", None, {}
        try:
            manifest = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
            self._check(manifest)
            self.manifest = manifest
        except (OSError, ValueError, TypeError, KeyError, AttributeError, PluginError) as error:
            self.error = f"plugin.json is not valid: {error}"

    @staticmethod
    def _check(manifest: dict[str, Any]) -> None:
        if not isinstance(manifest.get("name"), str):
            raise PluginError("it needs a name")
        Plugin._check_settings(manifest.get("settings", []))
        for b in manifest.get("blocks", []):
            if not b["labels"] or not all(isinstance(x, str) for x in b["labels"]):
                raise PluginError("each block needs labels")
            Plugin._check_actions(b.get("actions", []))
        if (ui := manifest.get("ui")) is not None:
            if (
                not UI_FILE.fullmatch(ui["script"])
                or not ui["script"].endswith(".js")
                or not UI_FILE.fullmatch(ui.get("style", "a.css"))
            ):
                raise PluginError("ui needs a script, the name of a .js file in the plugin's folder")
            if not ui["components"] or not all(
                isinstance(n, str) and re.fullmatch(r"[A-Z]\w*", n) for n in ui["components"]
            ):
                raise PluginError("ui needs the names of its components")
            if not isinstance(ui.get("views", []), list) or not all(isinstance(x, str) for x in ui.get("views", [])):
                raise PluginError("views of ui are the labels of the blocks it shows itself")
            if (own := ui.get("picture")) is not None and (
                own["view"] not in ui.get("views", [])
                or not isinstance(own["label"], str)
                or not isinstance(own.get("hint", ""), str)
            ):
                raise PluginError("picture of ui needs a label, and as view one of its views")
            for one in ui.get("pictures", []):
                if (
                    not all(isinstance(one.get(k), str) and one[k] for k in ("id", "label"))
                    or not all(isinstance(one.get(k, ""), str) for k in ("hint", "icon"))
                    or not isinstance(one.get("unless", []), list)
                ):
                    raise PluginError("each of the pictures of ui needs an id and a label")
                if one.get("command") not in [
                    c["id"] for c in manifest.get("commands", []) if c.get("shows")
                ] and one.get("action") not in [a["id"] for a in ui.get("actions", [])]:
                    raise PluginError(
                        "each of the pictures of ui needs a command that shows something, or an action of ui"
                    )
            if not isinstance(ui.get("folding", ""), str):
                raise PluginError("ui.folding is what the blocks are called, as text")
            if not isinstance(ui.get("prompt", ""), str):
                raise PluginError("the prompt of ui must be text")
            Plugin._check_actions(ui.get("actions", []))

        texts = lambda given: isinstance(given, list) and all(isinstance(x, str) and x for x in given)  # noqa: E731
        if (cards := manifest.get("panels")) is not None and not (
            texts(cards.get("labels", []))
            and all(x == x.lower() for x in cards.get("labels", []))
            and texts(cards.get("components", []))
        ):
            raise PluginError("panels has labels of code blocks, in small letters, and maybe the names of components")

        pages = manifest.get("pages", [])
        if (
            not isinstance(pages, list)
            or len({p.get("id") for p in pages}) != len(pages)
            or not all(
                ID.fullmatch(str(p.get("id")))
                and isinstance(p.get("label"), str)
                and p["label"]
                and p.get("of") in ("chat", "workspace")
                for p in pages
            )
        ):
            raise PluginError(
                'each page needs an id of its own in small letters, a label, and as "of" either "chat" or "workspace"'
            )

        for t in manifest.get("tools", []):
            if (
                not all(isinstance(t.get(k), str) and t[k] for k in ("name", "description"))
                or not isinstance(t.get("parameters", {}), dict)
                or not all(isinstance(t.get(k, False), bool) for k in ("free", "looks"))
            ):
                raise PluginError("each tool needs a name and a description, and its parameters are a JSON schema")

        seen = set()
        for cmd in manifest.get("commands", []):
            if not isinstance(cmd["id"], str) or not isinstance(cmd["label"], str) or cmd["id"] in seen:
                raise PluginError("each command needs an id of its own and a label")
            if not all(
                isinstance(cmd.get(k, ""), str) for k in ("hint", "running", "placeholder", "review")
            ) or not all(isinstance(cmd.get(k, False), bool) for k in ("input", "shows", "files")):
                raise PluginError(f"the command {cmd['id']} has a value of the wrong kind")
            seen.add(cmd["id"])

    @staticmethod
    def _check_settings(settings: list[dict[str, Any]], inner: int = 0) -> None:
        for s in settings:
            if s.get("type") not in TYPES or not isinstance(s["key"], str) or not isinstance(s["label"], str):
                raise PluginError("each setting needs a key, a label and a known type")
            if not isinstance(s.get("group", ""), str):
                raise PluginError("the group of a setting must be text")
            if s["type"] == "list":
                if (
                    inner > 1
                    or not isinstance(s.get("fields"), list)
                    or {"id", "name"} & {f.get("key") for f in s["fields"]}
                ):
                    raise PluginError(
                        f"the list {s['key']} needs fields, which are not called id or name. A list in a list has no lists itself"
                    )
                Plugin._check_settings(s["fields"], inner + 1)
                if not isinstance(s.get("summary", []), list) or not all(
                    isinstance(x, str) for x in s.get("summary", [])
                ):
                    raise PluginError(f"summary of {s['key']} must be a list of texts")
                if s.get("by") is not None and s["by"] not in {f["key"] for f in s["fields"]}:
                    raise PluginError(f"by of {s['key']} must name one of its fields")
                if not isinstance(s.get("colours", {}), dict) or not all(
                    isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in s.get("colours", {}).values()
                ):
                    raise PluginError(f"the colours of {s['key']} must be written like #3b82f6")
                choices = {f["key"]: f["options"] for f in s["fields"] if f["type"] == "choice"}
                if not all(
                    key in choices and isinstance(of, dict) and all(isinstance(v, dict) for v in of.values())
                    for key, of in s.get("usual", {}).items()
                ):
                    raise PluginError(f"usual of {s['key']} must name a choice, and the values for each of its options")
                if not all(
                    key in choices and isinstance(of, list)
                    for f in s["fields"]
                    for key, of in f.get("only", {}).items()
                ):
                    raise PluginError(f"only of a field in {s['key']} must name a choice, and a list of its options")
            if not all(type(s.get(k, 1)) is int and s.get(k, 1) > 0 for k in ("limit", "rows")):
                raise PluginError(f"limit and rows of {s['key']} must be whole numbers")
            try:
                re.compile(s.get("pattern", ""))
            except (TypeError, re.error):
                raise PluginError(f"the pattern of {s['key']} is no regular expression") from None
            if s.get("of") and s["of"] not in {o.get("key") for o in settings if o.get("type") == "list"}:
                raise PluginError(f"of {s['key']} must name a list among the settings")
            if not isinstance(s.get("chat", False), bool):
                raise PluginError(f"chat of {s['key']} must be true or false")
            if s["type"] == "choice" and not isinstance(s.get("options"), list):
                raise PluginError(f"{s['key']} needs options")
            if inner and "default" not in s:
                continue  # The fields of a list can be left empty.
            if not isinstance(s["default"], TYPES[s["type"]]):
                raise PluginError(f"the default of {s['key']} has the wrong type")
            if any(
                isinstance(s.get(k, 0), bool) or not isinstance(s.get(k, 0), (int, float))
                for k in ("min", "max", "step")
            ):
                raise PluginError(f"min, max and step of {s['key']} must be numbers")

    @staticmethod
    def _check_actions(actions: list[dict[str, Any]]) -> None:
        for a in actions:
            if not isinstance(a["id"], str) or not isinstance(a["label"], str):
                raise PluginError("each action needs an id and a label")
            if not isinstance(a.get("review", ""), str):
                raise PluginError("the review of an action is what to ask the model, as text")
            if not isinstance(a.get("reviews", ""), str):
                raise PluginError("the reviews of an action is what to ask the model about several at once, as text")
            if a.get("attach", False) not in (True, False, "reference"):
                raise PluginError('attach of an action must be true, false or "reference"')

    def ui_file(self, name: str) -> Path | None:
        """One of the two files the page may load, once the plugin runs."""
        ui = self.manifest.get("ui") or {}
        path = self.folder / name
        return path if self.module and name in (ui.get("script"), ui.get("style")) and path.is_file() else None

    def ui(self) -> dict[str, Any] | None:
        ui = self.manifest.get("ui")
        if not ui:
            return None

        def address(name: str | None) -> str | None:  # A changed file has another address.
            path = self.ui_file(name) if name else None
            return f"/api/plugins/{self.id}/ui/{name}?v={path.stat().st_mtime_ns}" if path else None

        return {
            "script": address(ui["script"]),
            "style": address(ui.get("style")),
            "components": ui["components"],
            "actions": ui.get("actions", []),
            "views": ui.get("views", []),
            "picture": ui.get("picture"),
            "pictures": ui.get("pictures", []),
            "folding": ui.get("folding"),
        }

    @property
    def name(self) -> str:
        return self.manifest.get("name", self.id)

    def load(self) -> None:
        self.error, self.module = "", None
        name = f"calharness_plugin_{self.id.replace('-', '_')}"
        try:
            spec = importlib.util.spec_from_file_location(name, self.folder / "plugin.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            if (
                not callable(getattr(module, "run", None))
                and not callable(getattr(module, "monitor", None))
                and not self.manifest.get("ui")
            ):
                raise PluginError("plugin.py has no run or monitor function")
            self.module = module
        except Exception as error:  # noqa: BLE001 - Any code can be in there.
            log.warning("Plugin %s could not start: %r", self.id, error)
            self.error = f"It could not start: {error}"

    def values(self, saved: dict[str, Any]) -> dict[str, Any]:
        out = {}
        if callable(upgrade := getattr(self.module, "upgrade", None)):
            try:
                saved = upgrade(saved)
            except Exception as error:  # noqa: BLE001 - any code can be in a plugin
                log.warning("Plugin %s could not bring its settings up to date: %r", self.id, error)
        for s in self.manifest.get("settings", []):
            value = saved.get(s["key"], s["default"])
            if s["type"] == "list" and isinstance(value, list):
                value = entries(s, value)
            out[s["key"]] = value if fits(s, value) else s["default"]
        return out

    def suited(self, how: str, given: Any, values: dict[str, Any]) -> Any:
        """What the model is told, as the settings want it. `tools(list, settings)` and `told(prompt, settings)` in plugin.py can change what plugin.json has."""
        change = getattr(self.module, how, None)
        if not callable(change):
            return given
        try:
            return change(copy.deepcopy(given), values)
        except Exception as error:  # noqa: BLE001 - any code can be in a plugin
            log.warning("Plugin %s could not adapt its %s: %r", self.id, how, error)
            return given

    def prompts(self) -> dict[str, str]:
        found = {"prompt": self.manifest.get("prompt"), "ui.prompt": (self.manifest.get("ui") or {}).get("prompt")}
        return {k: v for k, v in found.items() if isinstance(v, str)}

    def labels(self) -> set[str]:
        return {x.lower() for b in self.manifest.get("blocks", []) for x in b["labels"]}

    def action(self, label: str, id: str) -> dict[str, Any] | None:
        for b in self.manifest.get("blocks", []):
            if label.lower() in (x.lower() for x in b["labels"]):
                return next((a for a in b.get("actions", []) if a["id"] == id), None)
        return None


def pressed_of(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """`press` in the data of a job: {"id": …, "of": how many were started with it}. It can come from the page, so it is checked."""
    given = (data or {}).get("press")
    ok = (
        isinstance(given, dict)
        and isinstance(given.get("id"), str)
        and re.fullmatch(r"[\w-]{4,40}", given["id"])
        and type(given.get("of")) is int
        and 1 < given["of"] <= 64
    )
    return {"id": given["id"], "of": given["of"]} if ok else None


def blocks_in(text: str) -> list[Block]:
    return [Block(m[2], m[3].strip("\n")) for m in FENCE.finditer(text)]


def find_blocks(plugin: Plugin, message: dict[str, Any], label: str, text: str) -> tuple[Block, list[Block]]:
    """The pressed block as it stands in the saved message, and the plugin's blocks after it."""
    labels = plugin.labels()
    mine = [
        b for p in message["parts"] if p["type"] == "text" for b in blocks_in(p["text"]) if b.label.lower() in labels
    ]
    for i, block in enumerate(mine):
        if block.label == label and block.text.strip() == text.strip():
            after = mine[i + 1 :]
            end = next((n for n, b in enumerate(after) if b.label.lower() == label.lower()), len(after))
            return block, after[:end]
    raise PluginError("This block is no longer in the message.")


class PluginTools:
    """The tools one plugin gives to the model. They run where the plugin is on."""

    patient = True  # A tool may wait for a picture, which takes as long as the program behind it. The user can stop the reply.

    def __init__(self, plugins: Plugins, plugin: Plugin, on: bool = True, chat: dict[str, Any] | None = None):
        self.id, self.title = TOOLS + plugin.id, plugin.name
        self.plugins, self.plugin, self.on, self.chat = plugins, plugin, on, chat

    async def in_chat(self, chat: dict[str, Any]) -> PluginTools:
        return PluginTools(self.plugins, self.plugin, self.plugins.ready(self.plugin, chat), chat)

    def tools(self) -> list[Tool]:
        given = (
            self.plugin.suited(
                "tools", self.plugin.manifest.get("tools", []), self.plugins.values(self.plugin, self.chat)
            )
            if self.on
            else []
        )
        return [
            Tool(
                self.id,
                t["name"],
                t["description"],
                t.get("parameters") or {},
                needs_vision=t.get("vision") is True,
                free=t.get("free") is True,
                looks=t.get("looks") is True,
            )
            for t in given
        ]

    def notes(self) -> str:
        return ""

    def read(
        self, c, chat_id: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        """The chat, what this plugin made in it and is making, and all its pictures."""
        chat = store.get_chat(c, chat_id)
        path, seen = store.path_to(c, chat["active_leaf_id"]), {}
        for m in path:
            for tag, e in tags.attached([m]).items():
                seen[tag] = {"tag": tag, "label": e["label"], "url": e["images"][0]}
            for e in m.get("extras") or []:
                if e.get("tag") and tags.usable(e):
                    seen |= {
                        tag: {"tag": tag, "label": e["label"], "url": url}
                        for tag, url in zip(tags.of_images(e), e["images"], strict=True)
                    }
        kept = library.made_of(c, chat_id, [p["url"] for p in seen.values()])
        seen = {tag: {**p, "made": kept[p["url"]]} if p["url"] in kept else p for tag, p in seen.items()}
        asked = max((n for n, m in enumerate(path) if m["role"] == "user"), default=-1)
        mine = [
            {
                **e,
                "message": m["id"],
                "ids": tags.of_images(e) if e.get("tag") else [],
                **({"since": True} if n > asked else {}),
            }
            for n, m in enumerate(path)
            for e in m.get("extras") or []
            if e["plugin"] == self.plugin.id
        ]
        return chat, *([e for e in mine if e["status"] == of] for of in ("done", "running")), list(seen.values())

    def named(self, c, chat_id: str) -> set[str]:
        """The pictures in the message that is being answered."""
        asked = next(
            (
                m
                for m in reversed(store.path_to(c, store.get_chat(c, chat_id)["active_leaf_id"]))
                if m["role"] == "user"
            ),
            {"parts": []},
        )
        return {
            tag
            for p in asked["parts"]
            for tag in (p.get("ids") or [p.get("named") or p.get("tag")])
            if p["type"] in ("context", "image") and tag
        }

    async def _wish(self, call: Call) -> tuple[Wish, dict[str, Any]]:
        chat, made, running, pictures = await self.plugins.db.run(self.read, call.chat_id)
        if not self.plugins.ready(self.plugin, chat):
            raise ToolError("This plugin is off in this chat.")
        return Wish(
            call.tool,
            call.args,
            self.plugins.values(self.plugin, chat),
            made,
            call.answers,
            running,
            named=await self.plugins.db.run(self.named, call.chat_id),
            pictures=pictures,
        ), chat

    async def ask(self, call: Call) -> Ask | None:
        ask = getattr(self.plugin.module, "ask", None)
        try:
            return ask((await self._wish(call))[0]) if callable(ask) else None
        except PluginError as error:
            raise ToolError(str(error)) from None

    async def run(self, call: Call) -> ToolResult:
        if not callable(tool := getattr(self.plugin.module, "tool", None)):
            raise ToolError("This plugin has no tool function.")
        wish, chat = await self._wish(call)
        try:
            while (reply := tool(wish)).wait:
                ids = [e["id"] for e in wish.running if e["id"] in reply.wait]
                for id in ids:
                    if event := self.plugins.ended.get(id):
                        await event.wait()
                wish, chat = await self._wish(call)
                was = await self.plugins.db.run(
                    lambda c, chat_id=chat["id"], ids=ids: [
                        e
                        for m in store.path_to(c, store.get_chat(c, chat_id)["active_leaf_id"])
                        for e in m.get("extras") or []
                        if e["id"] in ids
                    ]
                )
                wish.waited, wish.running = was, [e for e in wish.running if e["id"] not in ids]
            place = f"tool-{call.call_id}"  # The page names the block so too.
            text = reply.text
            for n, start in enumerate(
                reply.start if isinstance(reply.start, list) else [reply.start] if reply.start else [], 1
            ):
                begun = await self.plugins.begin_for_tool(
                    self.plugin, start, wish.settings, call.message_id, f"{place}/{start.source}" if reply.show else ""
                )
                text = (text.replace("{id}", f"#{begun['tag']}") if n == 1 else text).replace(
                    f"{{id{n}}}", f"#{begun['tag']}"
                )
        except PluginError as error:
            raise ToolError(str(error)) from None
        where = (call.answers.get("access") or [""])[0]
        if reply.keep and where in ("chat", "always"):
            await self.plugins.change_in_chat(
                self.plugin.id, chat, {"settings": reply.keep if where == "chat" else dict.fromkeys(reply.keep)}
            )
            if where == "always":
                await self.plugins.change(self.plugin.id, {"settings": reply.keep})
        if reply.pictures:
            return await self._look(call, reply)
        return ToolResult(
            text, data={"show": {"id": place, "label": reply.show[0], "text": reply.show[1]}} if reply.show else None
        )

    async def _look(self, call: Call, reply: Reply) -> ToolResult:
        try:
            given = await self.plugins._named(call.chat_id, reply.pictures)
            shown = await asyncio.to_thread(
                lambda: [pictures.scaled(p.data, TOOL_SIDE) for p in self.plugins._open(given)]
            )
        except (PluginError, pictures.Unreadable) as error:
            raise ToolError(str(error)) from None
        return ToolResult(reply.text, shown, captioned=True)


class Plugins:
    def __init__(self, db: Database, config: Config, publish: Any):
        self.db, self.config, self._publish = db, config, publish
        self.review: Callable[[str, str, list[str], str, str], Awaitable[None]] | None = (
            None  # Set by the app: (chat, message, results, name of the button, what to ask).
        )
        self.lists: dict[str, dict[str, list[str]]] = {}  # What `choices` of each plugin said last.
        self.presses: dict[str, int] = {}  # How many of one press were begun so far, by its id.
        self.finished: Callable[[str], Awaitable[Any]] | None = (
            None  # Set by the app: a message of this chat may have waited for it.
        )
        self.texts = Texts(db)  # The app puts the one here that the tools have.
        self.sources: dict[str, Any] = {}  # Set by the app: where the tools for the model are listed.
        self.all: dict[str, Plugin] = {}
        self.saved: dict[str, dict[str, Any]] = {}  # id -> {"enabled": bool, "settings": {...}}
        self.jobs: set[asyncio.Task] = set()
        self.lines = Lines()
        self.ended: dict[
            str, asyncio.Event
        ] = {}  # Of each result that is being made. It is set when the result is saved.
        self.stops: dict[str, tuple[str, Callable[[], None]]] = {}  # Result -> (message, how to stop it).
        self.over: Callable[..., None] = lambda *_: None  # Told of what is finished. Set by the app.
        self.running: dict[
            str, tuple[str, dict[str, Any]]
        ] = {}  # Result -> (message, how far it is). Only in memory: it changes every second.

    # --- list and settings ------------------------------------------------

    async def sync(self) -> None:
        """Reads the folders again. Plugins that are on are loaded again, so an edited one takes effect."""

        def read(c):
            return store.get_value(c, "plugins", {}), {
                id for chat in store.list_chats(c) for id, own in self._own(chat).items() if own.get("enabled")
            }

        (self.saved, in_chats), (_, in_memory) = await self.db.run_both(read)
        await asyncio.to_thread(self._scan, in_chats | in_memory)

    def _scan(self, in_chats: set[str]) -> None:
        found: dict[str, Plugin] = {}
        for base, bundled in ((ROOT / "plugins", True), (self.config.data_dir / "plugins", False)):
            for folder in sorted(base.iterdir()) if base.is_dir() else []:
                if ID.fullmatch(folder.name) and folder.name not in tags.TAKEN and (folder / "plugin.json").is_file():
                    found[folder.name] = Plugin(folder, bundled)
        for plugin in found.values():
            if (self.enabled(plugin.id) or plugin.id in in_chats) and not plugin.error:
                plugin.load()
        self.all = found
        self._offer()

    def _offer(self) -> None:
        for id in [id for id in self.sources if id.startswith(TOOLS)]:
            del self.sources[id]
        for plugin in self.all.values():
            if plugin.module and plugin.manifest.get("tools"):
                self.sources[TOOLS + plugin.id] = PluginTools(self, plugin)

    @staticmethod
    def _own(chat: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        """What a chat sets for itself: id -> {"enabled"?: bool, "settings"?: {...}}."""
        return (chat or {}).get("overrides", {}).get("plugins", {})

    def enabled(self, id: str, chat: dict[str, Any] | None = None) -> bool:
        return bool({**self.saved.get(id, {}), **self._own(chat).get(id, {})}.get("enabled"))

    def ready(self, plugin: Plugin, chat: dict[str, Any] | None = None) -> bool:
        return self.enabled(plugin.id, chat) and plugin.module is not None

    def values(self, plugin: Plugin, chat: dict[str, Any] | None = None) -> dict[str, Any]:
        # Of its workspace only which one of a list is used, such as a preset. Never an address, whoever wrote it there.
        listed = {s["key"] for s in plugin.manifest.get("settings", []) if s.get("of") and s["type"] == "text"}
        usual = {
            k: v for k, v in (chat or {}).get("usual", {}).get("plugins", {}).get(plugin.id, {}).items() if k in listed
        }
        return plugin.values(
            {
                **self.saved.get(plugin.id, {}).get("settings", {}),
                **usual,
                **self._own(chat).get(plugin.id, {}).get("settings", {}),
            }
        )

    def prompts(self, chat: dict[str, Any] | None = None, visual: bool = False) -> str:
        """For the fixed start of the prompt. A plugin with components has another text for chats that can show them."""

        def text(p: Plugin) -> Any:
            key = "ui.prompt" if visual and (p.manifest.get("ui") or {}).get("prompt") else "prompt"
            found = p.prompts().get(key)
            return found if found is None else self.texts.of(TOOLS + p.id, key, found)

        ready = [p for _, p in sorted(self.all.items()) if self.ready(p, chat)]
        return "\n\n".join(
            p.suited("told", text(p), self.values(p, chat)).strip() for p in ready if isinstance(text(p), str)
        )

    def originals(self, p: Plugin) -> dict[str, str]:
        """What a plugin tells the model with the general settings, before the user's own words."""
        return {**p.prompts(), **of_tools(PluginTools(self, p).tools())}

    def monitors(self) -> list[tuple[str, str, Callable[[Look], Reading | None], dict[str, Any]]]:
        """(id, name, function, settings) of the plugins that measure something. Settings of single chats do not count here."""
        return [
            (p.id, p.name, p.module.monitor, self.values(p))
            for _, p in sorted(self.all.items())
            if self.ready(p) and callable(getattr(p.module, "monitor", None))
        ]

    def describe(self, chat: dict[str, Any] | None = None) -> dict[str, Any]:
        """The general settings, or how they are in one chat. `own` is what that chat changes."""
        return {
            "folder": str(self.config.data_dir / "plugins"),
            "plugins": [
                {
                    "id": p.id,
                    "name": p.name,
                    "description": str(p.manifest.get("description", "")),
                    "bundled": p.bundled,
                    "enabled": self.enabled(p.id, chat),
                    "ready": self.ready(p, chat),
                    "error": p.error,
                    "settings": p.manifest.get("settings", []),
                    "values": self.values(p, chat),
                    "own": self._own(chat).get(p.id, {}),
                    "blocks": p.manifest.get("blocks", []),
                    "panels": p.manifest.get("panels"),
                    "pages": p.manifest.get("pages", []),
                    "tools": [t["name"] for t in p.manifest.get("tools", [])],
                    "commands": p.manifest.get("commands", []),
                    "ui": p.ui(),
                    "texts": self.texts.state(TOOLS + p.id, self.originals(p))
                    if p.module
                    else {"own": 0, "changed": 0},
                    "overview": p.manifest.get("overview") is True,
                }
                for p in self.all.values()
            ],
        }

    async def change_in_chat(self, id: str, chat: dict[str, Any], body: dict[str, Any]) -> None:
        """Like change, for one chat. None takes a value back to the general one."""
        plugin = self.all.get(id)
        if not plugin:
            raise store.NotFound("Plugin not found")
        mine = {**self._own(chat).get(id, {})}
        if "settings" in body:
            given = body["settings"]
            settings = {**mine.get("settings", {}), **given} if isinstance(given, dict) else {}
            known = {s["key"] for s in plugin.manifest.get("settings", [])}
            mine["settings"] = {k: v for k, v in settings.items() if v is not None and k in known}
            checked = plugin.values(mine["settings"])
            if any(checked[k] != v for k, v in mine["settings"].items()):
                raise store.Invalid("A setting has a value of the wrong kind")
        if "enabled" in body:
            mine["enabled"] = body["enabled"] if isinstance(body["enabled"], bool) else None
        mine = {k: v for k, v in mine.items() if v not in (None, {})}
        own = {k: v for k, v in {**self._own(chat), id: mine}.items() if v}
        await self.db.run(store.update_chat, chat["id"], {"overrides": {"plugins": own or None}})
        if mine.get("enabled") and not plugin.module and plugin.manifest:
            await asyncio.to_thread(plugin.load)
            self._offer()
        await self._publish(chat["id"])

    async def change(self, id: str, body: dict[str, Any]) -> None:
        plugin = self.all.get(id)
        if not plugin:
            raise store.NotFound("Plugin not found")
        mine = {**self.saved.get(id, {})}
        if isinstance(body.get("settings"), dict):
            asked = {
                k: v
                for k, v in body["settings"].items()
                if k in {s["key"] for s in plugin.manifest.get("settings", []) if not s.get("chat")}
            }
            if (
                body.get("fit") is True
            ):  # From a file, maybe of another version: what does not fit stays out, and the rest comes in.
                known = {s["key"]: s for s in plugin.manifest.get("settings", [])}
                asked = {
                    k: entries(known[k], v) if known[k]["type"] == "list" and isinstance(v, list) else v
                    for k, v in asked.items()
                }
                asked = {k: v for k, v in asked.items() if fits(known[k], v)}
            checked = plugin.values({**mine.get("settings", {}), **asked})
            if any(checked[k] != v for k, v in asked.items()):
                raise store.Invalid("A setting has a value of the wrong kind")
            mine["settings"] = checked
        if isinstance(body.get("enabled"), bool):
            mine["enabled"] = body["enabled"]
        saved = {**self.saved, id: mine}
        await self.db.run(store.put_value, "plugins", saved)
        self.saved = saved
        if self.enabled(id) and not plugin.module and plugin.manifest:
            await asyncio.to_thread(plugin.load)
            self._offer()

    async def choices(self, id: str) -> dict[str, Any]:
        """Names to offer in the settings, such as the models a program has. `note` says why there are none."""
        plugin = self.all.get(id)
        ask = getattr(plugin.module, "choices", None) if plugin and self.ready(plugin) else None
        if not callable(ask):
            return {"lists": {}, "note": ""}
        try:
            async with asyncio.timeout(15):
                self.lists[id] = await ask(self.values(plugin))
                return {"lists": self.lists[id], "note": ""}
        except PluginError as error:
            return {"lists": {}, "note": str(error)}
        except Exception as error:  # noqa: BLE001 - any code can be in a plugin
            log.warning("Plugin %s could not name its choices: %r", id, error)
            return {"lists": {}, "note": f"The plugin could not say what there is: {type(error).__name__}"}

    async def read(self, id: str, data: bytes) -> dict[str, Any]:
        """A new entry for a list of the plugin, read from a file of the user."""
        plugin = self.all.get(id)
        reader = getattr(plugin.module, "read", None) if plugin and self.ready(plugin) else None
        if not callable(reader):
            raise PluginError("This plugin reads no files.")
        return await asyncio.to_thread(reader, data)

    async def think(
        self, message_id: str, plugin_id: str, data: dict[str, Any], beside: Callable[[str, str, str], Awaitable[str]]
    ) -> dict[str, Any]:
        """What a component wants the model to work out, beside the chat. The plugin words the question and reads the answer."""

        def read(c):
            return store.get_chat(c, store.get_message(c, message_id)["chat_id"])

        plugin, chat = self.all.get(plugin_id), await self.db.run(read)
        work = getattr(plugin.module, "think", None) if plugin and self.ready(plugin, chat) else None
        if not callable(work):
            raise PluginError("This plugin is not ready.")
        return await work(data, self.values(plugin, chat), lambda system, text: beside(chat["id"], system, text))

    def progress(self, message_id: str) -> dict[str, Any]:
        return {
            id: told if (n := self.lines.before(id)) is None else {**told, "note": self._waits(n)}
            for id, (message, told) in self.running.items()
            if message == message_id
        }

    def _waits(self, before: int) -> str:
        if (who := users.current()) and who.id in self.lines.paused:
            return "Paused"
        return f"Waiting, {before} before it" if before else "Waiting"

    async def expected(self) -> dict[str, dict[str, Any]]:
        """Of all that is being made or waits: its turn, what one like it usually takes, and when it is expected to be over."""

        kinds = {
            (line, p.profile)
            for line in {*self.lines.at, *self.lines.waiting}
            for p in (self.lines.at.get(line), *self.lines.waiting.get(line, []))
            if p and p.profile
        }
        usual = await self.db.run(lambda c: {kind: times.usual(c, *kind) for kind in kinds}) if kinds else {}
        out: dict[str, dict[str, Any]] = {}
        for line in {*self.lines.at, *self.lines.waiting}:
            now, ends = time.monotonic(), 0.0  # Seconds from now. None once one comes that nothing is known of.
            for turn, p in enumerate([self.lines.at.get(line), *self.lines.waiting.get(line, [])]):
                if not p:
                    continue
                held, takes = bool(turn) and p.who in self.lines.paused, usual.get((line, p.profile))
                if takes:
                    takes = {**takes, **{k: takes[k] * p.rounds for k in ("avg", "min", "max")}}
                if not held:
                    left = takes and max(takes["avg"] - (0 if turn else now - p.began), 0)
                    ends = None if ends is None or left is None else ends + left
                out[p.id] = {
                    "turn": turn,
                    "takes": takes,
                    "ends": None if held or ends is None else store.now() + round(ends * 1000),
                }
        return out

    def _profile(self, plugin: Plugin, job: Job) -> tuple[str, int]:
        """What decides how long it takes, as a hash. A plugin without `profile` gets no estimates."""
        if not callable(of := getattr(plugin.module, "profile", None)):
            return "", 1
        try:
            what, rounds = of(job)
        except Exception:  # `run` says what is wrong with it.
            log.info("Plugin %s could not say what a job is like", plugin.id, exc_info=True)
            return "", 1
        return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()[:16], max(1, int(rounds))

    def stop(self, message_id: str, extra_id: str) -> None:
        """Stops something that runs. When it is over already, nothing happens."""
        message, stop = self.stops.get(extra_id, ("", None))
        if stop and message == message_id:
            stop()

    # --- buttons ----------------------------------------------------------

    async def _place(self, message_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """A message and the chat it is in."""

        def read(c):
            message = store.get_message(c, message_id)
            return message, store.get_chat(c, message["chat_id"])

        return await self.db.run(read)

    async def start(self, message_id: str, plugin_id: str, action_id: str, label: str, text: str) -> dict[str, Any]:
        plugin = self.all.get(plugin_id)
        action = plugin.action(label, action_id) if plugin else None
        message, chat = await self._place(message_id)
        if not action or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        block, after = find_blocks(plugin, message, label, text)
        return await self._begin(plugin, action, Job(action_id, block, after, self.values(plugin, chat)), message)

    async def again(self, message_id: str, extra_id: str) -> None:
        """Runs something that was cut off once more, exactly as it was. The result keeps its place, and messages that wait for it get it."""
        message, chat = await self._place(message_id)
        extra = next((e for e in message["extras"] or [] if e["id"] == extra_id), None)
        # How far it got stays, and this becomes another picture. But a message that waits for this one gets the finished one.
        waited = await self.db.run(
            lambda c: bool(c.execute("SELECT 1 FROM queue WHERE instr(attachments, ?)", (extra_id,)).fetchone())
        )
        at = "" if (extra or {}).get("partial") and not waited else extra_id
        plugin, old = self.all.get(extra["plugin"]) if extra else None, (extra or {}).get("again")
        if not extra or extra["status"] != "error" or not old:
            raise PluginError("There is nothing to run again.")
        if not plugin or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        block, *after = (Block(**b) for b in old["blocks"])
        job = Job(
            old["job"], block, after, self.values(plugin, chat), old["data"], old["saved"], many=old.get("many", 1)
        )
        if job.saved and callable(renew := getattr(plugin.module, "prepare_again", None)):
            job.saved = renew(job)
        await self._begin(plugin, old["action"], job, message, extra.get("source", ""), at, extra.get("from") or [])

    async def component(
        self,
        message_id: str,
        plugin_id: str,
        action_id: str,
        text: str,
        title: str,
        source: str,
        data: dict[str, Any],
        pictures: list[str] | None = None,
    ) -> dict[str, Any]:
        """A button in one of the plugin's own components. The user may have changed the text there, so it need not stand in the message."""
        plugin = self.all.get(plugin_id)
        action = next(
            (
                a
                for a in ((plugin.manifest.get("ui") or {}).get("actions", []) if plugin else [])
                if a["id"] == action_id
            ),
            None,
        )
        message, chat = await self._place(message_id)
        if not action or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        if message["role"] != "assistant" or message["status"] == "streaming":
            raise PluginError("This works when the reply is finished.")
        return await self._begin(
            plugin,
            action,
            Job(action_id, Block(title, text), [], self.values(plugin, chat), data),
            message,
            source,
            given=await self._named(message["chat_id"], pictures or []),
        )

    async def of_picture(
        self, message_id: str, plugin_id: str, action_id: str, extra_id: str, number: int
    ) -> dict[str, Any]:
        """A button at one of the pictures the plugin made. It starts from what that one was made with, whatever its card says by now."""
        plugin = self.all.get(plugin_id)
        ui = (plugin.manifest.get("ui") or {}) if plugin else {}
        action = next(
            (
                a
                for a in ui.get("actions", [])
                if a["id"] == action_id and any(p.get("action") == action_id for p in ui.get("pictures", []))
            ),
            None,
        )
        message, chat = await self._place(message_id)
        if not action or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        extra = next((e for e in message["extras"] or [] if e["id"] == extra_id and e["plugin"] == plugin_id), None)
        if not extra or extra["status"] != "done" or not extra.get("job"):
            raise PluginError("How this picture was made is not known any more.")
        old = extra["job"]
        job = Job(
            action_id,
            Block(extra["label"], old["text"]),
            [],
            self.values(plugin, chat),
            {k: v for k, v in (old.get("data") or {}).items() if k != "press"},
            of={
                "data": extra.get("data") or {},
                "number": max(1, number - tags.numbers_of({**extra, "numbers": None})[0] + 1) if extra["images"] else 1,
            },
        )
        return await self._begin(plugin, action, job, message, extra.get("source", ""))

    async def begin_for_tool(
        self, plugin: Plugin, start: Start, settings: dict[str, Any], message_id: str, source: str
    ) -> dict[str, Any]:
        """What a tool of the plugin starts hangs below the reply that called it, which is still being written."""
        action = next(
            (a for a in (plugin.manifest.get("ui") or {}).get("actions", []) if a["id"] == start.action), None
        )
        if not action or not ((who := users.current()) and who.computer):
            raise PluginError("This cannot be started here.")
        message = await self.db.run(store.get_message, message_id)
        return await self._begin(
            plugin,
            action,
            Job(start.action, Block(start.title, start.text), [], settings, start.data),
            message,
            source,
            given=await self._named(message["chat_id"], start.pictures),
        )

    async def _named(self, chat_id: str, names: list[str]) -> list[dict[str, str]]:
        try:
            return await self.db.run(tags.pictures, chat_id, names[:PICTURE_LIMIT]) if names else []
        except tags.Unknown as error:
            raise PluginError(str(error)) from None

    def _open(self, given: list[dict[str, str]]) -> list[Picture]:
        """The pictures themselves. Only their names and addresses are kept with the result, so it can run again."""
        out = []
        for one in given:
            found = (
                media.find(self.config.media_dir, one["url"].removeprefix("/api/media/")) if one.get("url") else None
            )
            if not found:
                raise PluginError(f"#{one['tag']} was deleted, so this cannot be made from it.")
            out.append(Picture(one["tag"], one["label"], found[0].read_bytes()))
        return out

    def write(self, c, chat_id: str, plugin_id: str, command_id: str, text: str, attached: list[str]) -> str:
        """The block a command with `shows` puts into the chat, as if the model had written it. The user goes on with its buttons."""
        plugin = self.all.get(plugin_id)
        command = (
            next((x for x in plugin.manifest.get("commands", []) if x["id"] == command_id and x.get("shows")), None)
            if plugin
            else None
        )
        write = getattr(plugin.module, "write", None) if plugin else None
        chat, made, running, pictures = PluginTools(self, plugin).read(c, chat_id) if plugin else ({}, [], [], [])
        if not command or not callable(write) or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        label, block = write(
            Wish(
                command_id,
                {"text": text, "attached": attached},
                self.values(plugin, chat),
                made,
                running=running,
                pictures=pictures,
            )
        )
        return f"```{label}\n{block.replace('```', '')}\n```"

    async def command(self, chat_id: str, plugin_id: str, command_id: str, text: str) -> None:
        """Like a button, but picked in the command palette. What it makes goes below the last reply."""
        plugin = self.all.get(plugin_id)
        command = (
            next((c for c in plugin.manifest.get("commands", []) if c["id"] == command_id), None) if plugin else None
        )

        def read(c):
            chat = store.get_chat(c, chat_id)
            return chat, store.get_message(c, chat["active_leaf_id"]) if chat["active_leaf_id"] else None

        chat, message = await self.db.run(read)
        if not command or not self.ready(plugin, chat):
            raise PluginError("This plugin is not ready.")
        if command.get("input") and not text.strip():
            raise PluginError("This command needs a text.")
        if not message or message["role"] != "assistant" or message["status"] == "streaming":
            raise PluginError("The result goes below a finished reply, and this chat does not end with one.")
        await self._begin(plugin, command, Job(command_id, Block("", text), [], self.values(plugin, chat)), message)

    async def _begin(
        self,
        plugin: Plugin,
        action: dict[str, Any],
        job: Job,
        message: dict[str, Any],
        source: str = "",
        extra_id: str = "",
        given: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Says which result it will be, and whether the user wants to write a message to go with it."""
        if given:
            job.pictures = await asyncio.to_thread(self._open, given)
        if not job.saved and callable(prepare := getattr(plugin.module, "prepare", None)):
            try:
                job.saved = prepare(job)
            except Exception as error:  # `run` will meet the same problem, and says it where it belongs.
                if job.of:
                    raise (
                        error
                        if isinstance(error, PluginError)
                        else PluginError("This cannot be made from this picture.")
                    ) from error
                log.info("Plugin %s could not prepare a job: %r", plugin.id, error)
        pressed = pressed_of(job.data)
        if pressed:  # One that runs again is the last of them that is missing.
            self.presses[pressed["id"]] = pressed["of"] if extra_id else self.presses.get(pressed["id"], 0) + 1
        extra = {
            "id": extra_id or store.new_id(),
            "plugin": plugin.id,
            "title": action.get("running") or plugin.name,
            "label": job.block.label or (job.block.text.strip()[:80] if action.get("input") else "") or action["label"],
            "status": "running",
            "note": "",
            "images": [],
            "data": {},
            "shared": bool(action.get("review")),
            "started": store.now(),
            **(
                {"named": str(job.data["id"])[:60]} if (job.data or {}).get("id") else {}
            ),  # What its id in the chat starts with.
            **({"from": given} if given else {}),  # The pictures it is made from.
            **({"press": pressed} if pressed else {}),  # Those with the same one were started together.
            **({"source": source} if source else {}),  # The component that asked for it.
            # Where in the Library it goes. Kept with it, as a temporary chat gets there later.
            **({"folder": to} if isinstance(to := job.settings.get("library_folder"), str) and to.strip() else {}),
            "again": {
                "action": action,
                "job": job.action,
                "blocks": [asdict(b) for b in (job.block, *job.after)],
                "data": job.data,
                "saved": job.saved,
                "many": job.many,
            },
        }
        extra["tag"] = await self._save(message, extra)
        self.ended[extra["id"]] = asyncio.Event()
        task = asyncio.create_task(self._work(plugin, job, message, extra, action))
        task.add_done_callback(lambda _: self._end(extra["id"]))

        def stop() -> None:
            asked = job.stopping.is_set()
            job.stopping.set()
            if not asked and plugin.manifest.get("stop") is not True:
                task.cancel()

        self.stops[extra["id"]] = (message["id"], stop)
        task.add_done_callback(lambda _: self.stops.pop(extra["id"], None))
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return {"extra": extra["id"], "tag": extra["tag"], "attach": action.get("attach", False)}

    async def _all_of(self, message_id: str, pressed: dict[str, Any]) -> list[str]:
        """What was made with one press, once the last of it is over. What the model has already is left out."""
        try:
            mine = [
                e
                for e in (await self.db.run(store.get_message, message_id))["extras"] or []
                if e.get("press") == pressed
            ]
        except store.NotFound:
            return []
        if self.presses.get(pressed["id"], 0) < pressed["of"] or any(e["status"] == "running" for e in mine):
            return []
        self.presses.pop(pressed["id"], None)
        return [e["id"] for e in mine if e["status"] == "done" and not e.get("attached")]

    def _end(self, id: str) -> None:
        if event := self.ended.pop(id, None):
            event.set()

    async def _save(self, message: dict[str, Any], extra: dict[str, Any]) -> str | None:
        try:
            tag = await self.db.run(store.put_extra, message["id"], extra)
            await self._publish(message["chat_id"])
            return tag
        except store.NotFound:
            return None  # The message was deleted meanwhile.

    async def _last(self, told: dict[str, Any]) -> dict[str, Any]:
        """How far a picture got when it was stopped or failed. It counts as a picture that is marked as not finished, and the model only gets it when the user names, attaches or shows it."""
        head, _, data = str(told.get("picture") or "").partition(",")
        if not head.startswith("data:image/") or not head.endswith(";base64"):
            return {}
        try:
            raw = base64.b64decode(data, validate=True)
            url = (kind := media.sniff(raw)) and await asyncio.to_thread(media.save, self.config.media_dir, raw, kind)
        except (ValueError, OSError):
            return {}
        return {"images": [url], "partial": True, "shared": False, "data": dict(told.get("data") or {})} if url else {}

    async def _work(
        self, plugin: Plugin, job: Job, message: dict[str, Any], extra: dict[str, Any], action: dict[str, Any]
    ) -> None:
        closing = False
        minutes = job.settings.get("give_up", JOB_LIMIT)  # 0 waits for as long as it takes.
        limit = None
        told: dict[str, Any] = {}
        place = Place(extra["id"], who.id if (who := users.current()) else "", *self._profile(plugin, job))
        line = plugin.id if plugin.manifest.get("one_at_a_time") is True else extra["id"]
        self.running[extra["id"]] = (message["id"], told)

        def tell(queued: bool = False, **news: Any) -> None:
            if queued:  # The program is busy with something else, which does not count as time for this.
                place.began = time.monotonic()
            told.update({k: v for k, v in news.items() if v is not None})

        job.tell = tell
        try:
            async with self.lines.turn(line, place, job.stopping) as mine:
                if not mine:
                    raise Stopped()
                async with asyncio.timeout(minutes * 60 or None) as limit:
                    if not callable(getattr(plugin.module, "run", None)):
                        raise PluginError("This plugin has no run function.")
                    result = await plugin.module.run(job)
                took = time.monotonic() - place.began
            if place.profile and result.images and not job.stopping.is_set():
                await self.db.run(times.note, plugin.id, place.profile, took / place.rounds)
            images = [
                await asyncio.to_thread(media.save, self.config.media_dir, data, media.sniff(data) or kind)
                for data, kind in result.images
            ]
            sheet = result.sheet and await asyncio.to_thread(
                media.save, self.config.media_dir, result.sheet[0], media.sniff(result.sheet[0]) or result.sheet[1]
            )
            extra = {
                **extra,
                "status": "done",
                "title": plugin.name,
                "note": result.note,
                "images": [url for url in images if url],
                **({"sheet": sheet} if sheet else {}),
                "data": dict(result.data),
                "again": None,
                "job": {"text": job.block.text, "data": job.data},
                "seconds": round(took, 1),
            }
        except asyncio.CancelledError:
            stopped = job.stopping.is_set()
            closing = not stopped
            extra = {
                **extra,
                "status": "error",
                "title": plugin.name,
                "note": "Stopped." if stopped else "CalHarness closed before this finished.",
                **({"stopped": True, **await self._last(told)} if stopped else {"closed": True}),
            }
        except Stopped as error:
            extra = {
                **extra,
                "status": "error",
                "title": plugin.name,
                "note": str(error) or "Stopped.",
                "stopped": True,
                **await self._last(told),
            }
        except TimeoutError:
            extra = {
                **extra,
                "status": "error",
                "title": plugin.name,
                "note": f"This took more than {minutes:g} minutes, so CalHarness stopped waiting. The settings of the plugin say how long it waits."
                if limit and limit.expired() and "give_up" in job.settings
                else "This took too long, so CalHarness stopped waiting.",
                **await self._last(told),
            }
        except PluginError as error:
            extra = {**extra, "status": "error", "title": plugin.name, "note": str(error), **await self._last(told)}
        except Exception as error:
            log.exception("Plugin %s failed", plugin.id)
            extra = {
                **extra,
                "status": "error",
                "title": plugin.name,
                "note": f"The plugin failed: {type(error).__name__}",
                **await self._last(told),
            }
        finally:
            self.running.pop(extra["id"], None)
            self.over(message["chat_id"], message["id"], extra)
        saved = await self._save(message, extra)
        self._end(extra["id"])  # Before a review, which may wait for the very reply that waits for this.
        if saved and tags.usable(extra) and extra["images"]:
            try:
                await self.db.run(
                    library.file_made,
                    self.config.library_dir,
                    self.config.media_dir,
                    message["chat_id"],
                    extra,
                    job.block.text,
                )
            except Exception:  # The picture is with its reply all the same.
                log.exception("Could not put a picture in the Library")
        if action.get("review") and self.review and extra.get("press") and not closing:
            if ready := await self._all_of(message["id"], extra["press"]):
                await self.review(
                    message["chat_id"], message["id"], ready, action["label"], action.get("reviews") or action["review"]
                )
        elif action.get("review") and extra["status"] == "done" and self.review and not job.stopping.is_set():
            await self.review(message["chat_id"], message["id"], [extra["id"]], action["label"], action["review"])
        if self.finished and not closing:
            try:
                await self.finished(message["chat_id"])
            except store.NotFound:
                pass  # The chat was deleted meanwhile.

    async def close(self) -> None:
        for task in list(self.jobs):
            task.cancel()
        if self.jobs:
            await asyncio.wait(self.jobs)
