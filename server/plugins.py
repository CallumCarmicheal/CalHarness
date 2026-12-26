"""Plugins: folders with a plugin.json and a plugin.py. How to write one is in docs/PLUGINS.md.

A plugin claims labels of code blocks and offers buttons on them. It can also tell the model about itself.
Its code runs inside the server with the user's rights, so nothing is imported before the user turns it on,
and plugins are only ever read from disk, never fetched.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import media, store
from .config import ROOT, Config
from .db import Database

log = logging.getLogger("calharness")
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
TYPES = {"text": str, "long": str, "number": (int, float), "switch": bool, "choice": str}
JOB_LIMIT = 60 * 60  # Seconds. A queue can be long.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`\n]*\n(.*?)^ {0,3}\1[`~]*[ \t]*$", re.M | re.S)


class PluginError(Exception):
    """A problem to show the user as it is written."""


@dataclass
class Block:
    label: str
    text: str


@dataclass
class Job:
    """What a plugin gets when a button is pressed."""

    action: str
    block: Block
    after: list[Block]  # The plugin's other blocks that follow, up to the next one with the same label.
    settings: dict[str, Any]


@dataclass
class Result:
    note: str = ""  # Shown to the user.
    images: list[tuple[bytes, str]] = field(default_factory=list)  # (data, media type). Shown, and seen by the model.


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
        for s in manifest.get("settings", []):
            if s.get("type") not in TYPES or not isinstance(s["key"], str) or not isinstance(s["label"], str):
                raise PluginError("each setting needs a key, a label and a known type")
            if not isinstance(s["default"], TYPES[s["type"]]):
                raise PluginError(f"the default of {s['key']} has the wrong type")
        for b in manifest.get("blocks", []):
            if not b["labels"] or not all(isinstance(x, str) for x in b["labels"]):
                raise PluginError("each block needs labels")
            for a in b.get("actions", []):
                if not isinstance(a["id"], str) or not isinstance(a["label"], str):
                    raise PluginError("each action needs an id and a label")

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
            if not callable(getattr(module, "run", None)):
                raise PluginError("plugin.py has no run function")
            self.module = module
        except Exception as error:  # Any code can be in there.
            log.warning("Plugin %s could not start: %r", self.id, error)
            self.error = f"It could not start: {error}"

    def values(self, saved: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for s in self.manifest.get("settings", []):
            value = saved.get(s["key"], s["default"])
            ok = isinstance(value, TYPES[s["type"]]) and (s["type"] == "switch" or not isinstance(value, bool))
            if s["type"] == "choice":
                ok = ok and value in s["options"]
            out[s["key"]] = value if ok else s["default"]
        return out

    def labels(self) -> set[str]:
        return {x.lower() for b in self.manifest.get("blocks", []) for x in b["labels"]}

    def action(self, label: str, id: str) -> dict[str, Any] | None:
        for b in self.manifest.get("blocks", []):
            if label.lower() in (x.lower() for x in b["labels"]):
                return next((a for a in b.get("actions", []) if a["id"] == id), None)
        return None


def blocks_in(text: str) -> list[Block]:
    return [Block(m[2], m[3].strip("\n")) for m in FENCE.finditer(text)]


def find_blocks(plugin: Plugin, message: dict[str, Any], label: str, text: str) -> tuple[Block, list[Block]]:
    """The pressed block as it stands in the saved message, and the plugin's blocks after it."""
    labels = plugin.labels()
    mine = [b for p in message["parts"] if p["type"] == "text" for b in blocks_in(p["text"]) if b.label.lower() in labels]
    for i, block in enumerate(mine):
        if block.label == label and block.text.strip() == text.strip():
            after = mine[i + 1:]
            end = next((n for n, b in enumerate(after) if b.label.lower() == label.lower()), len(after))
            return block, after[:end]
    raise PluginError("This block is no longer in the message.")


class Plugins:
    def __init__(self, db: Database, config: Config, publish: Any):
        self.db, self.config, self._publish = db, config, publish
        self.all: dict[str, Plugin] = {}
        self.saved: dict[str, dict[str, Any]] = {}  # id -> {"enabled": bool, "settings": {...}}
        self.jobs: set[asyncio.Task] = set()

    # --- list and settings ------------------------------------------------

    async def sync(self) -> None:
        """Reads the folders again. Plugins that are on are loaded again, so an edited one takes effect."""
        self.saved = await self.db.run(store.get_value, "plugins", {})
        await asyncio.to_thread(self._scan)

    def _scan(self) -> None:
        found: dict[str, Plugin] = {}
        for base, bundled in ((ROOT / "plugins", True), (self.config.data_dir / "plugins", False)):
            for folder in sorted(base.iterdir()) if base.is_dir() else []:
                if ID.fullmatch(folder.name) and (folder / "plugin.json").is_file():
                    found[folder.name] = Plugin(folder, bundled)
        for plugin in found.values():
            if self.enabled(plugin.id) and not plugin.error:
                plugin.load()
        self.all = found

    def enabled(self, id: str) -> bool:
        return bool(self.saved.get(id, {}).get("enabled"))

    def _ready(self) -> list[Plugin]:
        return [p for id, p in sorted(self.all.items()) if self.enabled(id) and p.module]

    def prompts(self) -> str:
        """For the fixed start of the prompt."""
        return "\n\n".join(p.manifest["prompt"].strip() for p in self._ready() if isinstance(p.manifest.get("prompt"), str))

    def describe(self) -> dict[str, Any]:
        return {
            "folder": str(self.config.data_dir / "plugins"),
            "plugins": [{
                "id": p.id, "name": p.name, "description": str(p.manifest.get("description", "")), "bundled": p.bundled,
                "enabled": self.enabled(p.id), "ready": self.enabled(p.id) and p.module is not None, "error": p.error,
                "settings": p.manifest.get("settings", []), "values": p.values(self.saved.get(p.id, {}).get("settings", {})),
                "blocks": p.manifest.get("blocks", []),
            } for p in self.all.values()],
        }

    async def change(self, id: str, body: dict[str, Any]) -> None:
        plugin = self.all.get(id)
        if not plugin:
            raise store.NotFound("Plugin not found")
        mine = {**self.saved.get(id, {})}
        if isinstance(body.get("settings"), dict):
            asked = {k: v for k, v in body["settings"].items() if k in {s["key"] for s in plugin.manifest.get("settings", [])}}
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

    # --- buttons ----------------------------------------------------------

    async def start(self, message_id: str, plugin_id: str, action_id: str, label: str, text: str) -> None:
        plugin = self.all.get(plugin_id)
        action = plugin.action(label, action_id) if plugin else None
        if not action or not self.enabled(plugin_id) or not plugin.module:
            raise PluginError("This plugin is not ready.")
        message = await self.db.run(store.get_message, message_id)
        block, after = find_blocks(plugin, message, label, text)
        job = Job(action_id, block, after, plugin.values(self.saved.get(plugin_id, {}).get("settings", {})))
        extra = {
            "id": store.new_id(), "plugin": plugin_id, "title": action.get("running") or plugin.name, "label": label,
            "status": "running", "note": "", "images": [], "started": store.now(),
        }
        await self._save(message, extra)
        task = asyncio.create_task(self._work(plugin, job, message, extra))
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)

    async def _save(self, message: dict[str, Any], extra: dict[str, Any]) -> None:
        try:
            await self.db.run(store.put_extra, message["id"], extra)
            await self._publish(message["chat_id"])
        except store.NotFound:
            pass  # The message was deleted meanwhile.

    async def _work(self, plugin: Plugin, job: Job, message: dict[str, Any], extra: dict[str, Any]) -> None:
        try:
            async with asyncio.timeout(JOB_LIMIT):
                result = await plugin.module.run(job)
            images = [await asyncio.to_thread(media.save, self.config.media_dir, data, media.sniff(data) or kind) for data, kind in result.images]
            extra = {**extra, "status": "done", "title": plugin.name, "note": result.note, "images": [url for url in images if url]}
        except asyncio.CancelledError:
            extra = {**extra, "status": "error", "title": plugin.name, "note": "CalHarness closed before this finished."}
        except TimeoutError:
            extra = {**extra, "status": "error", "title": plugin.name, "note": "This took more than an hour, so CalHarness stopped waiting."}
        except PluginError as error:
            extra = {**extra, "status": "error", "title": plugin.name, "note": str(error)}
        except Exception as error:
            log.exception("Plugin %s failed", plugin.id)
            extra = {**extra, "status": "error", "title": plugin.name, "note": f"The plugin failed: {type(error).__name__}"}
        await self._save(message, extra)

    async def close(self) -> None:
        for task in list(self.jobs):
            task.cancel()
        if self.jobs:
            await asyncio.wait(self.jobs)
