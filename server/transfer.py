"""Chats as files: Markdown to read, JSON or a ZIP file to bring back."""

from __future__ import annotations

import base64
import binascii
import json
import re
import sqlite3
import time
import zipfile
from collections.abc import Callable, Set
from itertools import zip_longest
from pathlib import Path
from typing import IO, Any

from . import attachments, media, plan, store, tags
from .llm import SAMPLING_KEYS

FORMAT, VERSION = "calharness-chat", 1
CHAT_KEYS = ("title", "system_prompt", "model", "ui_mode", "sampling")
MESSAGE_KEYS = (
    "id",
    "parent_id",
    "role",
    "parts",
    "model",
    "status",
    "error",
    "usage",
    "form_state",
    "selected_child_id",
    "created_at",
)
MESSAGE_LIMIT = 50_000
PLUGIN = re.compile(r"[\w.-]{1,60}")
AGENT_LIMIT = 1000
Scrub = Callable[[str], str]


class BadFile(Exception):
    pass


def load(c: sqlite3.Connection, chat_id: str) -> tuple[dict, list[dict], list[dict]]:
    chat = store.get_chat(c, chat_id)
    return chat, store.list_messages(c, chat_id), store.path_to(c, chat["active_leaf_id"])


def _walk(value: Any, change: Scrub) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_walk(v, change) for v in value]
    if isinstance(value, dict):
        return {change(k): _walk(v, change) for k, v in value.items()}
    return value


def file_name(title: str, extension: str) -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", title)
    return f"{' '.join(name.split())[:80].rstrip('. ') or 'chat'}.{extension}"


# --- export ---------------------------------------------------------------


def _extras(m: dict) -> list[dict]:
    return [
        {
            k: e[k]
            for k in (
                "plugin",
                "source",
                "title",
                "label",
                "note",
                "images",
                "data",
                "seconds",
                "shared",
                "tag",
                "numbers",
                "partial",
                "stopped",
                "from",
            )
            if k in e
        }
        for e in m["extras"] or []
        if tags.usable(e)
    ]


def _read_sources(given: Any, folder: Path) -> list[dict]:
    """The pictures something was made from."""
    fine = (
        [
            p
            for p in given[:8]
            if isinstance(p, dict) and isinstance(p.get("tag"), str) and tags.TAG.fullmatch(f"#{p['tag']}")
        ]
        if isinstance(given, list)
        else []
    )
    return [
        {
            "tag": p["tag"][:100],
            "label": _text(p.get("label"), 200) or "",
            "url": p["url"]
            if isinstance(p.get("url"), str) and media.find(folder, p["url"].removeprefix("/api/media/"))
            else "",
        }
        for p in fine
    ]


def _read_extras(given: Any, folder: Path) -> list[dict] | None:
    out = []
    for e in given if isinstance(given, list) else []:
        if isinstance(e, dict) and isinstance(e.get("images"), list):
            # Both together say which card of the reply it belongs to.
            plugin, card = _text(e.get("plugin")) or "", _text(e.get("source"), 300)
            plugin = plugin if PLUGIN.fullmatch(plugin) else ""
            out.append(
                {
                    "id": store.new_id(),
                    "plugin": plugin,
                    **({"source": card} if plugin and card else {}),
                    "status": "done",
                    "title": _text(e.get("title"), 100) or "",
                    "label": _text(e.get("label"), 100) or "",
                    "note": _text(e.get("note")) or "",
                    "started": 0,
                    "shared": e.get("shared") is not False,
                    "data": {
                        k[:60]: v
                        for k, v in list(e["data"].items())[:30]
                        if type(v) in (int, float) or isinstance(v, str) and len(v) <= 500
                    }
                    if isinstance(e.get("data"), dict)
                    else {},
                    **{k: True for k in ("partial", "stopped") if e.get(k) is True},
                    **({"from": source} if (source := _read_sources(e.get("from"), folder)) else {}),
                    **(
                        {"tag": e["tag"]}
                        if isinstance(e.get("tag"), str) and tags.TAG.fullmatch(f"#{e['tag']}")
                        else {}
                    ),
                    "seconds": e["seconds"] if type(e.get("seconds")) in (int, float) else None,
                    "images": (
                        images := [
                            u
                            for u in e["images"]
                            if isinstance(u, str) and media.find(folder, u.removeprefix("/api/media/"))
                        ]
                    ),
                    **(
                        {"numbers": e["numbers"]}
                        if isinstance(e.get("numbers"), list)
                        and len(e["numbers"]) == len(images)
                        and all(type(n) is int and 0 < n < 1000 for n in e["numbers"])
                        else {}
                    ),
                }
            )
    return out or None


def _stale(notes: dict[str, Any]) -> int:
    gone, changed = notes.get("gone"), notes.get("changed")
    return (gone if type(gone) is int and gone > 0 else 0) + (len(changed) if isinstance(changed, list) else 0)


def _read_compact(given: Any) -> dict | None:
    if not isinstance(given, dict) or not (text := (_text(given.get("text"), 100_000) or "").strip()):
        return None
    numbers = {
        k: given[k] if type(given.get(k)) is int and given[k] >= 0 else 0
        for k in ("at", "messages", "before", "after", "seconds")
    }
    return {
        "text": text,
        "model": _text(given.get("model")) or "",
        "auto": given.get("auto") is True,
        "edited": given.get("edited") is True,
        "thought": _text(given.get("thought"), 200_000) or "",
        **numbers,
        # The messages have other ids here, so an edited one only makes the notes out of date.
        **({"gone": stale} if (stale := _stale(given)) else {}),
    }


def _rows(messages: list[dict]) -> list[dict]:
    rows = []
    for m in messages:
        row = {k: m[k] for k in MESSAGE_KEYS}
        if row["status"] == "streaming":
            row["status"] = "stopped"
        row["parts"] = store.settle(row["parts"])
        if extras := _extras(m):
            row["extras"] = extras
        if m["compact"]:
            row["compact"] = m["compact"]
        if m["plan"]:
            row["plan"] = m["plan"]
        if m["pinned"]:
            row["pinned"] = True
        rows.append(row)
    return rows


def whole(chat: dict, messages: list[dict], agents: list[tuple[dict, list[dict]]], scrub: Scrub) -> dict[str, Any]:
    """A chat with its sub-agents, as it is written to a file. The pictures are only named."""

    def one(c, all_):
        return {
            "id": c["id"],
            "chat": {k: c[k] for k in CHAT_KEYS},
            "active": c["active_leaf_id"],
            "messages": _rows(all_),
        }

    body = _walk({**one(chat, messages), **({"agents": [one(*a) for a in agents]} if agents else {})}, scrub)
    return {"format": FORMAT, "version": VERSION, **body}


def pictures(data: dict[str, Any], folder: Path) -> dict[str, Path]:
    """The files of all pictures that belong to these messages."""
    names = {
        n
        for one in [data, *data.get("agents", [])]
        for m in one["messages"]
        for n in media.shown_in(m["parts"], m.get("extras"))
    }
    return {n: found[0] for n in sorted(names) if (found := media.find(folder, n))}


def _own_names(data: dict[str, Any], files: dict[str, Path]) -> tuple[dict[str, Any], dict[str, Path]]:
    """In a file, a picture that was made a JPG has the name of that, since whoever reads the file goes by what is in it."""
    new = {n: media.name_of(p.read_bytes(), "image/jpeg") for n, p in files.items() if media.is_smaller(p)}
    if not new:
        return data, files
    text = json.dumps(data, ensure_ascii=False)
    for old, name in new.items():
        text = text.replace(f"/api/media/{old}", f"/api/media/{name}")
    return json.loads(text), {new.get(n, n): p for n, p in files.items()}


def to_json(data: dict[str, Any], files: dict[str, Path]) -> str:
    """One file of text, with the pictures as Base64."""
    data, files = _own_names(data, files)
    return json.dumps(
        {**data, "media": {n: base64.b64encode(p.read_bytes()).decode() for n, p in files.items()}},
        ensure_ascii=False,
        indent=1,
    )


def to_zip(data: dict[str, Any], files: dict[str, Path], out: IO[bytes]) -> None:
    """`chat.json`, and the pictures as they are in `media/`. Those are compressed already, all but bitmaps."""
    data, files = _own_names(data, files)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("chat.json", json.dumps(data, ensure_ascii=False, indent=1))
        for name, path in files.items():
            z.write(path, f"media/{name}", zipfile.ZIP_DEFLATED if path.suffix == ".bmp" else zipfile.ZIP_STORED)


def _without_media(m: dict, left: Set[str]) -> dict:
    """What is left out leaves no address, or it would be found again where the picture is still there."""
    gone = lambda url: isinstance(url, str) and url.removeprefix("/api/media/") in left  # noqa: E731

    def fewer(one: dict, beside: str) -> dict:
        if not any(map(gone, one.get("images") or [])):
            return one
        numbers = one.get(beside) or (tags.numbers_of(one) if beside == "numbers" else [])
        kept = [(u, n) for u, n in zip_longest(one["images"], numbers) if u and not gone(u)]
        return {**one, "images": [u for u, _ in kept], **({beside: [n for _, n in kept]} if numbers else {})}

    parts = [{**p, "url": ""} if p["type"] == "image" and gone(p.get("url")) else fewer(p, "ids") for p in m["parts"]]
    if not m.get("extras"):
        return {**m, "parts": parts}
    extras = [(e, fewer(e, "numbers")) for e in m["extras"]]
    return {
        **m,
        "parts": parts,
        "extras": [
            {
                **e,
                **(
                    {"from": [{**f, "url": ""} if gone(f.get("url")) else f for f in e["from"]]}
                    if e.get("from")
                    else {}
                ),
            }
            for was, e in extras
            if e.get("images") or not was.get("images")
        ],
    }


def _without(one: dict, left: Set[str]) -> dict:
    all_ = {m["id"]: m for m in one["messages"]}
    parts = {
        id: [] if id in left else [p for i, p in enumerate(m["parts"]) if f"{id}/{i}" not in left]
        for id, m in all_.items()
    }
    # One that was empty in the file stays. One that lost everything goes.
    kept = {id for id, m in all_.items() if id not in left and (not m["parts"] or parts[id])}

    def follow(id: str | None, key: str) -> str | None:
        for _ in range(len(all_) + 1):
            if id is None or id not in all_ or id in kept:
                break
            id = all_[id].get(key)
        return id if id in kept else None

    return {
        **one,
        "active": follow(one.get("active"), "parent_id"),
        "messages": [
            _without_media(
                {
                    **m,
                    "parts": parts[id],
                    "parent_id": follow(m.get("parent_id"), "parent_id"),
                    "selected_child_id": follow(m.get("selected_child_id"), "selected_child_id"),
                },
                left,
            )
            for id, m in all_.items()
            if id in kept
        ],
    }


def without(data: dict[str, Any], left: Set[str]) -> dict[str, Any]:
    """Leaves out messages (by id), parts of them (`id/2`), sub-agents (by id) and pictures (by name). What follows a message that is left out joins what came before it.
    `without` in chatFile.ts does the same for the page, all but the pictures."""
    try:
        out = _without(data, left)
        if isinstance(data.get("agents"), list):
            out["agents"] = [
                less for a in data["agents"] if a.get("id") not in left and (less := _without(a, left))["messages"]
            ]
        if isinstance(data.get("media"), dict):
            out["media"] = {n: file for n, file in data["media"].items() if n not in left}
        return out
    except (KeyError, TypeError, AttributeError):
        raise BadFile("This file is damaged.") from None


def fenced(text: str, label: str = "") -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{label}\n{text.rstrip()}\n{fence}"


def to_markdown(chat: dict, path: list[dict], scrub: Scrub) -> str:
    """The version of the chat that is on screen, without reasoning."""
    out, names = [f"# {chat['title']}"], tags.titles(path)
    for m in path:
        out.append("## You" if m["role"] == "user" else f"## {m['model'] or 'Assistant'}")
        for p in m["parts"]:
            if p["type"] == "text" and p["text"].strip():
                out.append(tags.readable(p["text"].strip(), names))
            elif p["type"] == "image":
                out.append(f"*Image: {p.get('name') or 'unnamed'}*")
            elif p["type"] == "file":
                out.append(f"*File: {p['name']}*\n\n{fenced(p['text'])}")
            elif p["type"] == "tool":
                out.append(
                    f"*Tool: {p.get('tool') or p['name']}*\n\n{fenced(json.dumps(p.get('input', p['args']), indent=2, ensure_ascii=False), 'json')}"
                )
                if p.get("result"):
                    out.append(fenced(p["result"]))
        if m["compact"]:
            notes = tags.readable(m["compact"]["text"].strip(), names)
            out.append(
                "---\n\n**The chat was compacted here.** From this point the model had these notes in place of the messages above:\n\n"
                + "\n".join(f"> {line}".rstrip() for line in notes.split("\n"))
                + "\n\n---"
            )
    return scrub("\n\n".join(out)) + "\n"


# --- import ---------------------------------------------------------------


def _text(value: Any, limit: int = 500) -> str | None:
    return value[:limit] if isinstance(value, str) else None


def _summaries(p: dict) -> dict[str, Any]:
    out: dict[str, Any] = {"summary": _text(p["summary"])} if _text(p.get("summary")) else {}
    worked = p.get("worked")
    if isinstance(worked, dict) and _text(worked.get("text")) and type(worked.get("steps")) is int:
        out["worked"] = {"text": _text(worked["text"]), "steps": worked["steps"]}
    return out


def _so_far(p: dict) -> dict[str, Any]:
    """The notes inside a reply, up to this part."""
    notes = p.get("so_far")
    if not isinstance(notes, dict) or not all(isinstance(notes.get(k), str) and notes[k] for k in ("text", "facts")):
        return {}
    kept = {k: notes[k] for k, kind in (("model", str), ("at", int)) if type(notes.get(k)) is kind}
    if p["type"] == "text":
        kept["from"] = max(0, notes["from"]) if type(notes.get("from")) is int else len(p["text"])
    return {"so_far": {"text": notes["text"], "facts": notes["facts"], **kept}}


def _tool(p: dict, folder: Path) -> dict[str, Any]:
    if not all(isinstance(p.get(k), str) for k in ("call_id", "name")) or not isinstance(p.get("args"), dict):
        raise BadFile("A tool call in this file is damaged.")
    out = {
        "type": "tool",
        "call_id": p["call_id"][:100],
        "name": p["name"][:100],
        "args": p["args"],
        "step": p["step"] if type(p.get("step")) is int else 1,
        "status": p["status"] if p.get("status") in ("done", "error", "denied", "cancelled") else "cancelled",
        "result": p["result"] if isinstance(p.get("result"), str) else "This call did not finish.",
    }
    for key, kind in (
        ("server", str),
        ("tool", str),
        ("original", str),
        ("raw", str),
        ("input", dict),
        ("full_length", int),
        ("changed", bool),
        ("plan_at", int),
    ):
        if type(p.get(key)) is kind:
            out[key] = p[key]
    if isinstance(p.get("seconds"), (int, float)):
        out["seconds"] = p["seconds"]
    out.update(_so_far(p))
    if out.get("server") == plan.ID and (kept := plan.clean(p.get("data"))):
        out["data"] = kept
    elif agent := _agent((p.get("data") or {}).get("chat") if isinstance(p.get("data"), dict) else None, "id"):
        out["data"] = {"chat": {**agent, "agent": True}}
    out.update(_summaries(p))
    if isinstance(p.get("images"), list):
        out["images"] = [
            u for u in p["images"] if isinstance(u, str) and media.find(folder, u.removeprefix("/api/media/"))
        ]
    return out


def _agent(at: Any, key: str) -> dict[str, Any]:
    """The other chat of a call that started a sub-agent, or of its task. `save` puts in the new id, if that chat came along."""
    return (
        {key: at[key], "title": (_text(at.get("title")) or "")}
        if isinstance(at, dict)
        and isinstance(at.get(key), str)
        and (at.get("agent") is True or at.get("kind") == "agent")
        else {}
    )


def _about(about: Any) -> dict[str, Any]:
    """The card a message is about. Its picture stays behind, as an address from outside is not to be trusted."""
    if not isinstance(about, dict) or not all(isinstance(about.get(k), str) for k in ("message", "title", "text")):
        return {}
    return {
        "about": {
            "message": about["message"][:64],
            "title": about["title"][:200],
            "text": about["text"][:400],
            **({"card": about["card"][:300]} if isinstance(about.get("card"), str) else {}),
        }
    }


def _library_tag(tag: Any) -> bool:
    return (
        isinstance(tag, str)
        and len(tag) < 80
        and tag.startswith(("lib:", "kb:"))
        and bool(tags.TAG.fullmatch(f"#{tag}"))
    )


def _named(p: dict[str, Any], folder: Path) -> dict[str, Any]:
    """The pictures a message names, as far as they came along."""
    images, ids = p.get("images"), p.get("ids")
    if _library_tag(tag := p.get("tag")) and isinstance(p.get("about"), dict):
        return {"tag": tag}
    if (
        not isinstance(p.get("tag"), str)
        or not isinstance(p.get("about"), dict)
        or not isinstance(images, list)
        or not isinstance(ids, list)
    ):
        return {}
    kept = []
    for url, tag in zip(images[:64], ids, strict=False):
        try:
            kept.append((attachments.clean(folder, {"type": "image", "url": url})["url"], str(tag)[:100]))
        except attachments.Rejected:
            continue
    return {"tag": p["tag"][:100], "images": [u for u, _ in kept], "ids": [t for _, t in kept]} if kept else {}


def _part(p: Any, role: str, folder: Path) -> dict[str, Any]:
    kind = p.get("type") if isinstance(p, dict) else None
    if kind == "text" and isinstance(p.get("text"), str):
        return {"type": "text", "text": p["text"], **(_so_far(p) if role == "assistant" else {})}
    if role == "assistant" and kind == "reasoning" and isinstance(p.get("text"), str):
        return {
            "type": "reasoning",
            "text": p["text"],
            **_so_far(p),
            **({"seconds": p["seconds"]} if isinstance(p.get("seconds"), (int, float)) else {}),
            **_summaries(p),
        }
    if role == "assistant" and kind == "tool":
        return _tool(p, folder)
    if role == "user" and kind == "context" and isinstance(p.get("text"), str):
        return {
            "type": "context",
            "text": p["text"],
            **({"at": p["at"]} if isinstance(p.get("at"), (int, float)) else {}),
            **{k: True for k in ("quiet", "gone") if p.get(k) is True},
            **({"plan_first": p["plan_first"]} if p.get("plan_first") in ("on", "off", "accepted") else {}),
            **_about(p.get("about")),
            **_named(p, folder),
            **({"from": {**task, "kind": "agent", "hops": 1}} if (task := _agent(p.get("from"), "chat")) else {}),
        }
    if role == "user" and kind == "image":
        try:
            own = (
                p["tag"]
                if isinstance(p.get("tag"), str) and re.fullmatch(rf"{tags.IMAGE}:\d{{1,6}}", p["tag"])
                else None
            )
            return {
                **attachments.clean(folder, p),
                **({"named": p["named"]} if _library_tag(p.get("named")) else {"tag": own} if own else {}),
            }
        except attachments.Rejected:
            return {"type": "text", "text": f"[Image missing from the file: {_text(p.get('name'), 200) or 'unnamed'}]"}
    if role == "user" and kind == "file":
        return {**attachments.clean(folder, p), **({"named": p["named"]} if _library_tag(p.get("named")) else {})}
    raise BadFile("This file holds a kind of message this version does not know.")


USAGE = {
    "prompt_tokens": int,
    "completion_tokens": int,
    "estimated": bool,
    "tokens_per_second": (int, float),
    "finish_reason": str,
    "prompt_estimate": int,
}


def brought(data: dict[str, Any]) -> set[str]:
    """The names under which the pictures in a file will be saved."""
    out, files = set(), data.get("media") if isinstance(data, dict) else None
    for encoded in files.values() if isinstance(files, dict) else []:
        try:
            picture = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError, TypeError):
            continue
        if (kind := media.sniff(picture)) in media.EXTENSIONS:
            out.add(media.name_of(picture, kind))
    return out


Read = tuple[str, dict, list[dict], str | None]


def read_file(data: dict[str, Any], folder: Path) -> list[Read]:
    """The chat and then its sub-agents. Checks everything and saves the images. The file can come from anywhere, so nothing is taken on trust."""
    if data.get("format") != FORMAT:
        raise BadFile("This is neither a chat exported from CalHarness nor a conversation of LM Studio.")
    if data.get("version") != VERSION:
        raise BadFile("This chat was exported by a different version of CalHarness.")
    files, agents = data.get("media", {}), data.get("agents", [])
    if (
        not isinstance(files, dict)
        or not isinstance(agents, list)
        or len(agents) > AGENT_LIMIT
        or not all(isinstance(a, dict) for a in agents)
    ):
        raise BadFile("This file is damaged.")
    for encoded in files.values():
        try:
            picture = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise BadFile("An image in this file is damaged.") from None
        # Saved under the name of its content, so the name in the file does not matter.
        if kind := media.sniff(picture):
            media.save(folder, picture, kind)
    return [_read_chat(one, folder) for one in (data, *agents)]


def _read_chat(data: dict[str, Any], folder: Path) -> Read:
    chat, rows = data.get("chat"), data.get("messages")
    if not isinstance(chat, dict) or not isinstance(rows, list) or len(rows) > MESSAGE_LIMIT:
        raise BadFile("This file is damaged.")
    seen: dict[str, str] = {}
    messages = []
    for row in rows:
        ok = isinstance(row, dict) and row.get("role") in ("user", "assistant") and isinstance(row.get("id"), str)
        if (
            not ok
            or row["id"] in seen
            or not isinstance(row.get("parts"), list)
            or row.get("parent_id") not in (None, *seen)
        ):
            raise BadFile("The messages in this file do not fit together.")
        seen[row["id"]] = row["role"]
        usage, forms, created = row.get("usage"), row.get("form_state"), row.get("created_at")
        messages.append(
            {
                "id": row["id"],
                "parent_id": row.get("parent_id"),
                "role": row["role"],
                "parts": [_part(p, row["role"], folder) for p in row["parts"]],
                "model": _text(row.get("model")),
                "error": _text(row.get("error"), 2000),
                "status": row["status"] if row.get("status") in ("done", "stopped", "interrupted", "error") else "done",
                "usage": {k: usage[k] for k, kind in USAGE.items() if isinstance(usage.get(k), kind)}
                if isinstance(usage, dict)
                else None,
                "extras": _read_extras(row.get("extras"), folder) if row["role"] == "assistant" else None,
                "compact": _read_compact(row.get("compact")) if row["role"] == "assistant" else None,
                "pinned": row.get("pinned") is True,
                "plan": plan.kept(row.get("plan")),
                "form_state": {k: v for k, v in forms.items() if isinstance(v, dict)}
                if isinstance(forms, dict)
                else None,
                "selected_child_id": row.get("selected_child_id"),
                "created_at": created if type(created) is int and 0 < created < 10**14 else int(time.time() * 1000),
            }
        )
    sampling = chat.get("sampling") if isinstance(chat.get("sampling"), dict) else {}
    fields = {
        "unnamed": chat.get("unnamed") is True,
        "title": (_text(chat.get("title")) or "").strip() or "Imported chat",
        "system_prompt": chat["system_prompt"] if isinstance(chat.get("system_prompt"), str) else None,
        "model": _text(chat.get("model")),
        "ui_mode": chat.get("ui_mode") if chat.get("ui_mode") in ("auto", "always", "off") else None,
        "sampling": {k: v for k, v in sampling.items() if k in SAMPLING_KEYS and type(v) in (int, float)},
    }
    return (
        data["id"] if isinstance(data.get("id"), str) else "",
        fields,
        messages,
        data.get("active") if isinstance(data.get("active"), str) else None,
    )


def _rejoined(parts: list[dict], chats: dict[str, str]) -> list[dict]:
    """Parts that name another chat of the same file, with its new id. What names any other chat loses that."""
    out = []
    for p in parts:
        if p["type"] == "tool" and (at := (p.get("data") or {}).get("chat")):
            p = (
                {**p, "data": {"chat": {**at, "id": chats[at["id"]]}}}
                if at["id"] in chats
                else {k: v for k, v in p.items() if k != "data"}
            )
        elif p["type"] == "context" and (at := p.get("from")):
            p = (
                {**p, "from": {**at, "chat": chats[at["chat"]]}}
                if at["chat"] in chats
                else {k: v for k, v in p.items() if k != "from"}
            )
        out.append(p)
    return out


def save(c: sqlite3.Connection, read: list[Read]) -> list[str]:
    """The new ids of the chat and of its sub-agents."""
    chats, made = {}, []
    for old, fields, _, _ in read:
        unnamed = fields.pop("unnamed")
        chat = store.create_chat(c, **fields)
        if unnamed:  # As if the title was made from the first message, so the model may still find a better one.
            c.execute("UPDATE chats SET title_auto = 2 WHERE id = ?", (chat["id"],))
        if made:
            c.execute("UPDATE chats SET parent_id = ? WHERE id = ?", (made[0], chat["id"]))
        made.append(chat["id"])
        chats[old] = chat["id"]
    chats.pop("", None)
    for id, (_, _, messages, active) in zip(made, read, strict=True):
        ids = {m["id"]: store.new_id() for m in messages}
        for m in messages:
            store.insert_message(
                c,
                {
                    **m,
                    "parts": _rejoined(store.relinked(m["parts"], ids), chats),
                    "id": ids[m["id"]],
                    "chat_id": id,
                    "parent_id": ids.get(m["parent_id"]),
                    "selected_child_id": ids.get(m["selected_child_id"])
                    if isinstance(m["selected_child_id"], str)
                    else None,
                },
            )
        leaf = ids.get(active) or (ids[messages[-1]["id"]] if messages else None)
        c.execute("UPDATE chats SET active_leaf_id = ? WHERE id = ?", (leaf, id))
    return made
