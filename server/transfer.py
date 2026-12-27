"""Chats as files: Markdown to read, JSON to bring back."""

from __future__ import annotations

import base64
import binascii
import json
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import attachments, media, plan, store, tags
from .llm import SAMPLING_KEYS

FORMAT, VERSION = "calharness-chat", 1
CHAT_KEYS = ("title", "system_prompt", "model", "ui_mode", "sampling")
MESSAGE_KEYS = ("id", "parent_id", "role", "parts", "model", "status", "error", "usage", "form_state", "selected_child_id", "created_at")
MESSAGE_LIMIT = 50_000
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

def _pictures(parts: list[dict]) -> list[str]:
    return [u for p in parts for u in ([p["url"]] if p["type"] == "image" else p.get("images", []))]


def _extras(m: dict) -> list[dict]:
    return [{k: e[k] for k in ("title", "label", "note", "images", "data", "seconds", "shared", "tag", "numbers", "partial", "stopped", "from") if k in e} for e in m["extras"] or [] if tags.usable(e)]


def _read_sources(given: Any, folder: Path) -> list[dict]:
    """The pictures something was made from."""
    fine = [p for p in given[:8] if isinstance(p, dict) and isinstance(p.get("tag"), str) and tags.TAG.fullmatch(f"#{p['tag']}")] if isinstance(given, list) else []
    return [{"tag": p["tag"][:100], "label": _text(p.get("label"), 200) or "", "url": p["url"] if isinstance(p.get("url"), str) and media.find(folder, p["url"].removeprefix("/api/media/")) else ""} for p in fine]


def _read_extras(given: Any, folder: Path) -> list[dict] | None:
    out = []
    for e in given if isinstance(given, list) else []:
        if isinstance(e, dict) and isinstance(e.get("images"), list):
            out.append({
                "id": store.new_id(), "plugin": "", "status": "done", "title": _text(e.get("title"), 100) or "", "label": _text(e.get("label"), 100) or "",
                "note": _text(e.get("note")) or "", "started": 0, "shared": e.get("shared") is not False,
                "data": {k[:60]: v for k, v in list(e["data"].items())[:30] if type(v) in (int, float) or isinstance(v, str) and len(v) <= 500} if isinstance(e.get("data"), dict) else {},
                **{k: True for k in ("partial", "stopped") if e.get(k) is True},
                **({"from": source} if (source := _read_sources(e.get("from"), folder)) else {}),
                **({"tag": e["tag"]} if isinstance(e.get("tag"), str) and tags.TAG.fullmatch(f"#{e['tag']}") else {}),
                "seconds": e["seconds"] if type(e.get("seconds")) in (int, float) else None,
                "images": (images := [u for u in e["images"] if isinstance(u, str) and media.find(folder, u.removeprefix("/api/media/"))]),
                **({"numbers": e["numbers"]} if isinstance(e.get("numbers"), list) and len(e["numbers"]) == len(images) and all(type(n) is int and 0 < n < 1000 for n in e["numbers"]) else {}),
            })
    return out or None


def _read_compact(given: Any) -> dict | None:
    if not isinstance(given, dict) or not (text := (_text(given.get("text"), 100_000) or "").strip()):
        return None
    numbers = {k: given[k] if type(given.get(k)) is int and given[k] >= 0 else 0 for k in ("at", "messages", "before", "after", "seconds")}
    return {"text": text, "model": _text(given.get("model")) or "", "auto": given.get("auto") is True, "edited": given.get("edited") is True, "thought": _text(given.get("thought"), 200_000) or "", **numbers}


def to_json(chat: dict, messages: list[dict], folder: Path, scrub: Scrub) -> str:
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
        if m["pinned"]:
            row["pinned"] = True
        rows.append(row)
    files = {}
    for url in {u for m in rows for u in [*_pictures(m["parts"]), *(u for e in m.get("extras", []) for u in [*e["images"], *(p["url"] for p in e.get("from", []) if p.get("url"))])]}:
        if found := media.find(folder, url.removeprefix("/api/media/")):
            files[found[0].name] = base64.b64encode(found[0].read_bytes()).decode()
    body = _walk({"chat": {k: chat[k] for k in CHAT_KEYS}, "active": chat["active_leaf_id"], "messages": rows}, scrub)
    return json.dumps({"format": FORMAT, "version": VERSION, **body, "media": files}, ensure_ascii=False, indent=1)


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
                out.append(f"*Tool: {p.get('tool') or p['name']}*\n\n{fenced(json.dumps(p.get('input', p['args']), indent=2, ensure_ascii=False), 'json')}")
                if p.get("result"):
                    out.append(fenced(p["result"]))
        if m["compact"]:
            notes = tags.readable(m["compact"]["text"].strip(), names)
            out.append("---\n\n**The chat was compacted here.** From this point the model had these notes in place of the messages above:\n\n" + "\n".join(f"> {line}".rstrip() for line in notes.split("\n")) + "\n\n---")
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


def _tool(p: dict, folder: Path) -> dict[str, Any]:
    if not all(isinstance(p.get(k), str) for k in ("call_id", "name")) or not isinstance(p.get("args"), dict):
        raise BadFile("A tool call in this file is damaged.")
    out = {
        "type": "tool", "call_id": p["call_id"][:100], "name": p["name"][:100], "args": p["args"],
        "step": p["step"] if type(p.get("step")) is int else 1,
        "status": p["status"] if p.get("status") in ("done", "error", "denied", "cancelled") else "cancelled",
        "result": p["result"] if isinstance(p.get("result"), str) else "This call did not finish.",
    }
    for key, kind in (("server", str), ("tool", str), ("original", str), ("raw", str), ("input", dict), ("full_length", int), ("changed", bool)):
        if type(p.get(key)) is kind:
            out[key] = p[key]
    if isinstance(p.get("seconds"), (int, float)):
        out["seconds"] = p["seconds"]
    if out.get("server") == plan.ID and (kept := plan.clean(p.get("data"))):
        out["data"] = kept
    out.update(_summaries(p))
    if isinstance(p.get("images"), list):
        out["images"] = [u for u in p["images"] if isinstance(u, str) and media.find(folder, u.removeprefix("/api/media/"))]
    return out


def _about(about: Any) -> dict[str, Any]:
    """The card a message is about. Its picture stays behind, as an address from outside is not to be trusted."""
    if not isinstance(about, dict) or not all(isinstance(about.get(k), str) for k in ("message", "title", "text")):
        return {}
    return {"about": {"message": about["message"][:64], "title": about["title"][:200], "text": about["text"][:400], **({"card": about["card"][:300]} if isinstance(about.get("card"), str) else {})}}


def _library_tag(tag: Any) -> bool:
    return isinstance(tag, str) and len(tag) < 80 and tag.startswith(("lib:", "kb:")) and bool(tags.TAG.fullmatch(f"#{tag}"))


def _named(p: dict[str, Any], folder: Path) -> dict[str, Any]:
    """The pictures a message names, as far as they came along."""
    images, ids = p.get("images"), p.get("ids")
    if _library_tag(tag := p.get("tag")) and isinstance(p.get("about"), dict):
        return {"tag": tag}
    if not isinstance(p.get("tag"), str) or not isinstance(p.get("about"), dict) or not isinstance(images, list) or not isinstance(ids, list):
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
        return {"type": "text", "text": p["text"]}
    if role == "assistant" and kind == "reasoning" and isinstance(p.get("text"), str):
        return {"type": "reasoning", "text": p["text"], **({"seconds": p["seconds"]} if isinstance(p.get("seconds"), (int, float)) else {}), **_summaries(p)}
    if role == "assistant" and kind == "tool":
        return _tool(p, folder)
    if role == "user" and kind == "context" and isinstance(p.get("text"), str):
        return {"type": "context", "text": p["text"], **({"at": p["at"]} if isinstance(p.get("at"), (int, float)) else {}), **{k: True for k in ("quiet", "gone") if p.get(k) is True}, **_about(p.get("about")), **_named(p, folder)}
    if role == "user" and kind == "image":
        try:
            own = p["tag"] if isinstance(p.get("tag"), str) and re.fullmatch(rf"{tags.IMAGE}:\d{{1,6}}", p["tag"]) else None
            return {**attachments.clean(folder, p), **({"named": p["named"]} if _library_tag(p.get("named")) else {"tag": own} if own else {})}
        except attachments.Rejected:
            return {"type": "text", "text": f"[Image missing from the file: {_text(p.get('name'), 200) or 'unnamed'}]"}
    if role == "user" and kind == "file":
        return {**attachments.clean(folder, p), **({"named": p["named"]} if _library_tag(p.get("named")) else {})}
    raise BadFile("This file holds a kind of message this version does not know.")


USAGE = {
    "prompt_tokens": int, "completion_tokens": int, "estimated": bool, "tokens_per_second": (int, float),
    "finish_reason": str, "prompt_estimate": int,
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


def read_file(data: dict[str, Any], folder: Path) -> tuple[dict, list[dict], str | None]:
    """Checks everything and saves the images. The file can come from anywhere, so nothing is taken on trust."""
    if data.get("format") != FORMAT:
        raise BadFile("This is neither a chat exported from CalHarness nor a conversation of LM Studio.")
    if data.get("version") != VERSION:
        raise BadFile("This chat was exported by a different version of CalHarness.")
    chat, rows, files = data.get("chat"), data.get("messages"), data.get("media", {})
    if not isinstance(chat, dict) or not isinstance(rows, list) or not isinstance(files, dict) or len(rows) > MESSAGE_LIMIT:
        raise BadFile("This file is damaged.")
    for encoded in files.values():
        try:
            picture = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise BadFile("An image in this file is damaged.") from None
        # Saved under the name of its content, so the name in the file does not matter.
        if kind := media.sniff(picture):
            media.save(folder, picture, kind)

    seen: dict[str, str] = {}
    messages = []
    for row in rows:
        ok = isinstance(row, dict) and row.get("role") in ("user", "assistant") and isinstance(row.get("id"), str)
        if not ok or row["id"] in seen or not isinstance(row.get("parts"), list) or row.get("parent_id") not in (None, *seen):
            raise BadFile("The messages in this file do not fit together.")
        seen[row["id"]] = row["role"]
        usage, forms, created = row.get("usage"), row.get("form_state"), row.get("created_at")
        messages.append({
            "id": row["id"], "parent_id": row.get("parent_id"), "role": row["role"],
            "parts": [_part(p, row["role"], folder) for p in row["parts"]],
            "model": _text(row.get("model")), "error": _text(row.get("error"), 2000),
            "status": row["status"] if row.get("status") in ("done", "stopped", "interrupted", "error") else "done",
            "usage": {k: usage[k] for k, kind in USAGE.items() if isinstance(usage.get(k), kind)} if isinstance(usage, dict) else None,
            "extras": _read_extras(row.get("extras"), folder) if row["role"] == "assistant" else None,
            "compact": _read_compact(row.get("compact")) if row["role"] == "assistant" else None,
            "pinned": row.get("pinned") is True,
            "form_state": {k: v for k, v in forms.items() if isinstance(v, dict)} if isinstance(forms, dict) else None,
            "selected_child_id": row.get("selected_child_id"),
            "created_at": created if type(created) is int and 0 < created < 10**14 else int(time.time() * 1000),
        })
    sampling = chat.get("sampling") if isinstance(chat.get("sampling"), dict) else {}
    fields = {
        "unnamed": chat.get("unnamed") is True,
        "title": (_text(chat.get("title")) or "").strip() or "Imported chat",
        "system_prompt": chat["system_prompt"] if isinstance(chat.get("system_prompt"), str) else None,
        "model": _text(chat.get("model")),
        "ui_mode": chat.get("ui_mode") if chat.get("ui_mode") in ("auto", "always", "off") else None,
        "sampling": {k: v for k, v in sampling.items() if k in SAMPLING_KEYS and type(v) in (int, float)},
    }
    return fields, messages, data.get("active") if isinstance(data.get("active"), str) else None


def save(c: sqlite3.Connection, fields: dict, messages: list[dict], active: str | None) -> dict[str, Any]:
    unnamed = fields.pop("unnamed")
    chat = store.create_chat(c, **fields)
    if unnamed:  # As if the title was made from the first message, so the model may still find a better one.
        c.execute("UPDATE chats SET title_auto = 2 WHERE id = ?", (chat["id"],))
    ids = {m["id"]: store.new_id() for m in messages}
    for m in messages:
        store.insert_message(c, {**m, "parts": store.relinked(m["parts"], ids), "id": ids[m["id"]], "chat_id": chat["id"], "parent_id": ids.get(m["parent_id"]),
                                 "selected_child_id": ids.get(m["selected_child_id"]) if isinstance(m["selected_child_id"], str) else None})
    leaf = ids.get(active) or (ids[messages[-1]["id"]] if messages else None)
    c.execute("UPDATE chats SET active_leaf_id = ? WHERE id = ?", (leaf, chat["id"]))
    return store.get_chat(c, chat["id"])
