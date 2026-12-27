"""Ids of what plugins made, such as `forge:fox-snow-2`, and `#forge:fox-snow-2` in a message, which means that picture.

An id stays with its result for good, also in branches and exports. The first part is the plugin, so each one has its own names.
"""

from __future__ import annotations

import json
import re
import sqlite3
from itertools import count
from typing import Any

TAG = re.compile(r"(?<![\w/#&])#([a-z][\w-]*):([^\W_][\w-]*)(?:\.(\d{1,3})(?!\w))?")

LIBRARY = ("lib", "kb")  # Kinds of library_tags.py. No plugin can have these.


def titles(messages: list[dict[str, Any]]) -> dict[str, str]:
    """What the messages call the things of the Library they name, by id."""
    return {p["tag"].split(":")[1]: p["about"]["title"] for m in messages for p in m["parts"] if p["type"] == "context" and str(p.get("tag")).startswith(("lib:", "kb:")) and p["about"]["title"]}


def readable(text: str, names: dict[str, str]) -> str:
    """The text with names in place of ids, where nobody can look them up."""
    return TAG.sub(lambda m: f"#{m[1]}:{names[m[2]]}" if m[1] in LIBRARY and m[2] in names else m[0], text)


def usable(extra: dict[str, Any]) -> bool:
    """Whether there is something to show and to name: all of it, or how far it got before it was stopped or failed (`partial`)."""
    return extra["status"] == "done" or bool(extra.get("partial"))


def unfinished(extra: dict[str, Any]) -> str:
    if not extra.get("partial"):
        return ""
    why = "the user stopped it" if extra.get("stopped") else f"it failed ({extra['note']})" if extra.get("note") else "it was stopped"
    return f"This picture is NOT finished: {why} while it was being made, so this is only how far it got. Blur, noise and missing details can come from that."


def facts(extra: dict[str, Any]) -> list[str]:
    out = [f"{k}: {v}" for k, v in (extra.get("data") or {}).items()]
    if extra.get("seconds") is not None:
        out.append(f"Time taken, with waiting: {extra['seconds']} s")
    return out


def _slug(name: str) -> str:
    return re.sub(r"[\W_]+", "-", name.lower()).strip("-")[:40].strip("-") or "picture"


def _all(c: sqlite3.Connection, chat_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Every result in a chat with its message, oldest first."""
    rows = c.execute("SELECT id, extras FROM messages WHERE chat_id = ? AND extras IS NOT NULL ORDER BY seq", (chat_id,))
    return [(r["id"], e) for r in rows for e in json.loads(r["extras"]) or []]


def new(c: sqlite3.Connection, chat_id: str, extra: dict[str, Any]) -> str:
    """The next free id for the name of its prompt."""
    base = f"{extra['plugin']}:{_slug(str(extra.get('named') or extra.get('label') or ''))}"
    taken = {e.get("tag") for _, e in _all(c, chat_id)}
    # One that a message still names stays taken after its picture was deleted, or the text would mean another one.
    named = lambda tag: c.execute("SELECT 1 FROM messages WHERE chat_id = ? AND instr(parts, ?) LIMIT 1", (chat_id, f"#{tag}")).fetchone()  # noqa: E731
    return next(tag for n in count(1) if (tag := f"{base}-{n}") not in taken and not named(tag))


def give(c: sqlite3.Connection, chat_id: str, messages: list[dict[str, Any]]) -> None:
    """Results from before there were ids get theirs."""
    for message in messages:
        if any(e.get("plugin") and e["images"] and not e.get("tag") for e in message["extras"] or []):
            for extra in message["extras"]:
                if extra.get("plugin") and extra["images"] and not extra.get("tag"):
                    extra["tag"] = new(c, chat_id, extra)
                    c.execute("UPDATE messages SET extras = ? WHERE id = ?", (json.dumps(message["extras"], ensure_ascii=False), message["id"]))


def of_images(extra: dict[str, Any]) -> list[str]:
    """The id of each picture. Several from one start are numbered, and keep their number when others are deleted."""
    tag, images = extra.get("tag"), extra["images"]
    if numbers := extra.get("numbers"):
        return [f"{tag}.{n}" if tag else "" for n in numbers]
    return [""] * len(images) if not tag else [tag] if len(images) == 1 else [f"{tag}.{i}" for i in range(1, len(images) + 1)]


def meant(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """The results a text names, once each: the tag, the message, the result and the pictures that are meant."""
    found: dict[str, tuple[str, str | None]] = {}
    for m in TAG.finditer(text):
        found.setdefault(m[0][1:].lower(), (f"{m[1]}:{m[2]}".lower(), m[3]))
    if not found:
        return []
    known = {e["tag"]: (id, e) for id, e in _all(c, chat_id) if e.get("tag")}
    out = []
    for tag, (whole, number) in found.items():
        if whole not in known:
            continue
        message_id, extra = known[whole]
        images = list(zip(of_images(extra), extra["images"], strict=True))
        if number and images:
            images = [i for i in images if i[0] == tag]
            if not images:
                continue
        out.append({"tag": tag, "message": message_id, "extra": extra, "images": images})
    return out


def waits_for(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """Pictures a text names that are still being made. The message waits for them like for attached ones."""
    return [{"type": "made", "ref": True, "message": m["message"], "extra": m["extra"]["id"], "name": m["extra"]["label"][:200]} for m in meant(c, chat_id, text) if m["extra"]["status"] == "running"]


def parts(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """What goes with a message that names pictures. The pictures themselves are only sent where the model has them no more, see prompt.py."""
    return [{
        "type": "context", "text": "\n".join([f"#{m['tag']} means the picture with that id, made from “{m['extra']['label'][:200]}”.", *([unfinished(m["extra"]), *facts(m["extra"])] if m["extra"].get("partial") else [])]), "tag": m["tag"],
        "images": [url for _, url in m["images"]], "ids": [tag for tag, _ in m["images"]],
        "about": {"message": m["message"], "title": m["extra"]["label"][:200], "text": f"#{m['tag']}", "image": m["images"][0][1]},
    } for m in meant(c, chat_id, text) if m["images"]]
