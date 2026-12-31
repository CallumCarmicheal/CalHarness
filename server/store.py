"""Chats, the message tree and settings. Plain functions that take a connection."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from collections.abc import Iterable
from typing import Any

from . import project, prompt, tags
from .config import CHAT_LEVEL, DEFAULT_SETTINGS, USER_LEVEL

Conn = sqlite3.Connection
MEMORY_SWITCHES = ("memory_inherit", "memory_contribute")  # Of a mount, a folder and a chat, see memories.py.
CHAT_FIELDS = {"title", "system_prompt", "model", "ui_mode", "sampling", "pinned", "servers", "overrides"} | {
    *MEMORY_SWITCHES
}
JSON_FIELDS = {"parts", "usage", "form_state", "undo", "extras", "suggestions", "compact", "plan"}


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Fixed(Invalid):
    """An administrator keeps this setting for everyone."""


def now() -> int:
    return int(time.time() * 1000)


def new_id() -> str:
    return uuid.uuid4().hex


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


# --- settings -------------------------------------------------------------


def get_settings(c: Conn, user: str | None = None) -> dict[str, Any]:
    """Of the server, or as they are for this user."""
    stored = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM settings")}
    settings = {k: stored.get(k, v) for k, v in DEFAULT_SETTINGS.items()}
    if user:
        fixed = fixed_for(c, user, settings)
        settings |= {k: v for k, v in own_settings(c, user).items() if k in USER_LEVEL and k not in fixed}
    return settings


def title(c: Conn, signed_in: bool) -> str:
    """What this server is called. Its own name is only for those who signed in, unless both are the same."""
    settings = get_settings(c)
    return settings["title" if signed_in or settings["titles_linked"] else "public_title"]


def own_settings(c: Conn, user: str) -> dict[str, Any]:
    return {
        r["key"]: json.loads(r["value"])
        for r in c.execute("SELECT key, value FROM user_settings WHERE user_id = ?", (user,))
    }


def fixed_for(c: Conn, user: str, settings: dict[str, Any] | None = None) -> dict[str, str]:
    """The settings an administrator keeps for this user: whether they "see" them, or not ("hidden")."""
    row = c.execute("SELECT admin FROM users WHERE id = ?", (user,)).fetchone()
    access = settings["setting_access"] if settings else get_value(c, "setting_access", {})
    return {} if row and row["admin"] else {k: v for k, v in access.items() if k in USER_LEVEL}


def owner_of_chat(c: Conn, chat: dict[str, Any]) -> str:
    row = c.execute("SELECT user_id FROM workspaces WHERE id = ?", (chat["workspace_id"],)).fetchone()
    return row["user_id"] if row else ""


def may_set(c: Conn, user: str, keys: Iterable[str]) -> None:
    """For what counts in a chat or a place, and is a setting of the user as well."""
    if fixed := sorted(set(keys) & fixed_for(c, user).keys()):
        raise Fixed(f"An administrator set this for everyone: {', '.join(fixed)}")


def set_own(c: Conn, user: str, values: dict[str, Any]) -> None:
    """None goes back to what counts for everyone."""
    for key, value in values.items():
        if key not in USER_LEVEL:
            raise Invalid(f"Unknown setting: {key}")
        if value is None:
            c.execute("DELETE FROM user_settings WHERE user_id = ? AND key = ?", (user, key))
            continue
        if type(value) is not type(DEFAULT_SETTINGS[key]):
            raise Invalid(f"Wrong type for setting: {key}")
        c.execute(
            "INSERT OR REPLACE INTO user_settings(user_id, key, value) VALUES (?, ?, ?)",
            (user, key, json.dumps(value, ensure_ascii=False)),
        )


def folders_above(c: Conn, id: str | None) -> list[dict[str, Any]]:
    """The folder and those around it, from the inside out. Empty when it is gone, which can happen to a chat in memory."""
    out: list[dict[str, Any]] = []
    while id and len(out) < 50 and (row := c.execute("SELECT * FROM folders WHERE id = ?", (id,)).fetchone()):
        out.append(dict(row))
        id = row["parent_id"]
    return out


def settings_for(c: Conn, chat_id: str) -> dict[str, Any]:
    """The settings as they count in one chat: those of the user whose workspace it is in, whoever writes. `fixed`: what a chat cannot do its own way."""
    chat = get_chat(c, chat_id)
    owner = owner_of_chat(c, chat)
    settings = get_settings(c, owner)
    fixed = fixed_for(c, owner, settings)
    mount, workspace = (
        c.execute(f"SELECT system_prompt FROM {table} WHERE id = ?", (id,)).fetchall()
        for table, id in (("mounts", chat["mount_id"]), ("workspaces", chat["workspace_id"]))
    )
    for place in (*folders_above(c, chat["folder_id"]), *mount, *workspace):  # The nearest one that has a prompt.
        if place["system_prompt"] is not None and "system_prompt" not in fixed:
            settings["system_prompt"] = place["system_prompt"]
            break
    if chat["usual"].get("model"):
        settings["default_model"] = chat["usual"]["model"]
    settings = {**settings, **{k: v for k, v in chat["overrides"].items() if k in CHAT_LEVEL and k not in fixed}}
    return {
        **settings,
        "sampling": {**settings["sampling"], **({} if "sampling" in fixed else chat["sampling"])},
        "fixed": fixed,
    }


def as_allowed(chat: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    """The chat without what it cannot do its own way."""
    return {**chat, **{k: None for k in ("system_prompt", "ui_mode") if k in settings.get("fixed", {})}}


def set_settings(c: Conn, values: dict[str, Any]) -> dict[str, Any]:
    for key, value in values.items():
        if key not in DEFAULT_SETTINGS:
            raise Invalid(f"Unknown setting: {key}")
        if type(value) is not type(DEFAULT_SETTINGS[key]):
            raise Invalid(f"Wrong type for setting: {key}")
        put_value(c, key, value)
    return get_settings(c)


def get_value(c: Conn, key: str, default: Any = None) -> Any:
    row = c.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def put_value(c: Conn, key: str, value: Any) -> None:
    c.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, _dump(value)),
    )


# --- folders --------------------------------------------------------------


def image_folders(c: Conn, chat_id: str | None = None) -> list[str]:
    """Those allowed in general and those the user allowed in this chat, or in any chat."""
    own = get_value(c, "chat_folders", {})
    # Mounts are allowed to the chats that may read in them.
    row = c.execute("SELECT workspace_id, access FROM chats WHERE id = ?", (chat_id,)).fetchone() if chat_id else None
    may = json.loads(row["access"]) if row else {}
    mounts = {
        m["id"]: m
        for m in c.execute(
            "SELECT * FROM mounts WHERE ?1 IS NULL OR workspace_id = ?1", (row["workspace_id"] if row else None,)
        )
    }
    mine = (
        [
            mounts[id]["path"] if id in mounts else id
            for id, flags in may.items()
            if "r" in flags and (id in mounts or os.path.isabs(id))
        ]
        if row
        else [m["path"] for m in mounts.values() if "r" in m["access"]]
    )
    return list(
        dict.fromkeys(
            [
                *get_settings(c)["image_folders"],
                *mine,
                *(own.get(chat_id, []) if chat_id is not None else [f for some in own.values() for f in some]),
            ]
        )
    )


def allow_folders(c: Conn, chat_id: str, folders: list[str]) -> None:
    """For one chat, or for good when none is named."""
    if chat_id:
        own = get_value(c, "chat_folders", {})
        put_value(c, "chat_folders", {**own, chat_id: list(dict.fromkeys([*own.get(chat_id, []), *folders]))})
    else:
        put_value(c, "image_folders", list(dict.fromkeys([*get_settings(c)["image_folders"], *folders])))


def forget_folders(c: Conn) -> None:
    """Of chats that are gone. One in memory cannot clean up after itself when the app is ended by force."""
    own = get_value(c, "chat_folders", {})
    if left := own.keys() - {r["id"] for r in c.execute("SELECT id FROM chats")}:
        put_value(c, "chat_folders", {k: v for k, v in own.items() if k not in left})


# --- tool sources ---------------------------------------------------------


def server_options(c: Conn) -> dict[str, dict[str, Any]]:
    return get_value(c, "server_options", {})


def set_server_options(c: Conn, server: str, changes: dict[str, Any]) -> None:
    options = server_options(c)
    put_value(c, "server_options", {**options, server: {**options.get(server, {}), **changes}})


def forget_server(c: Conn, server: str) -> None:
    """Its permissions go too: a later server with the same name could be something else."""
    options = server_options(c)
    options.pop(server, None)
    put_value(c, "server_options", options)
    c.execute("DELETE FROM settings WHERE key = ?", (f"server_known:{server}",))
    c.execute("DELETE FROM tool_permissions WHERE server = ?", (server,))


def permissions(c: Conn) -> dict[tuple[str, str], str]:
    return {(r["server"], r["tool"]): r["policy"] for r in c.execute("SELECT * FROM tool_permissions")}


def set_permission(c: Conn, server: str, tool: str, policy: str, default: str = "ask") -> None:
    """Turning a tool off with "deny" remembers what it was. "on" brings that back."""
    if policy not in ("ask", "allow", "deny", "on"):
        raise Invalid("Unknown permission")
    row = c.execute(
        "SELECT policy, before FROM tool_permissions WHERE server = ? AND tool = ?", (server, tool)
    ).fetchone()
    now, before = (row["policy"], row["before"]) if row else (default, default)
    if policy == "on":
        policy = before if now == "deny" else now
    elif policy == "deny" and now != "deny":
        before = now
    c.execute(
        "INSERT OR REPLACE INTO tool_permissions(server, tool, policy, before) VALUES (?, ?, ?, ?)",
        (server, tool, policy, before),
    )


# --- chats ----------------------------------------------------------------


def _chat(row: sqlite3.Row) -> dict[str, Any]:
    chat = dict(row)
    chat["sampling"] = json.loads(chat["sampling"])
    chat["access"] = json.loads(chat["access"])
    chat["overrides"] = json.loads(chat["overrides"])
    if old := chat["overrides"].pop("tools_off", None):  # From before a chat could also say "ask" or "allow".
        chat["overrides"]["tool_policy"] = {server: dict.fromkeys(tools, "deny") for server, tools in old.items()}
    chat["pinned"] = bool(chat["pinned"])
    chat["title_auto"] = bool(chat["title_auto"])
    chat.update({key: bool(chat[key]) for key in MEMORY_SWITCHES})
    chat["servers"] = json.loads(chat["servers"]) if chat["servers"] else None
    chat["goal"] = json.loads(chat["goal"]) if chat["goal"] else None
    chat["rewrite"] = json.loads(chat["rewrite"]) if chat["rewrite"] else None
    chat.setdefault("temporary", "")  # Only chats in memory have this column, see db.py.
    del chat["baseline"]
    return chat


def list_chats(c: Conn) -> list[dict[str, Any]]:
    under = owners(c)
    rows = c.execute("SELECT * FROM chats ORDER BY pinned DESC, updated_at DESC, rowid DESC")
    return [{**_chat(r), **({"under": under[r["id"]]} if r["id"] in under else {})} for r in rows]


def owners(c: Conn) -> dict[str, str]:
    """The agent that asked, for each question of an agent to another chat. All agents of a chat have that chat as `parent_id`, also these,
    so that moving, sharing and deleting only have one level. Who asked stands in the question."""
    return {
        r["id"]: r["owner"]
        for r in c.execute(
            """SELECT a.id, a.parent_id, json_extract(p.value, '$.from.chat') AS owner
               FROM chats a
               JOIN messages m ON m.id = (SELECT id FROM messages WHERE chat_id = a.id ORDER BY seq LIMIT 1)
               JOIN json_each(m.parts) p
               WHERE a.asks IS NOT NULL AND a.parent_id IS NOT NULL AND json_extract(p.value, '$.from.kind') = 'agent'"""
        )
        if r["owner"] and r["owner"] != r["parent_id"]
    }


def chat_card(c: Conn, chat_id: str) -> dict[str, Any]:
    """What the chat list shows when pointing at a chat. Reads no more than a few messages of a long chat."""
    message_id, count = get_chat(c, chat_id)["active_leaf_id"], 0
    card: dict[str, Any] = {"recap": None, "text": "", "model": None, "tokens": None}
    while message_id and count < 6:
        m = get_message(c, message_id)
        count, message_id = count + 1, m["parent_id"]
        if count == 1:
            card["recap"] = m["recap"]
        if not card["text"]:
            text = " ".join(" ".join(p["text"] for p in m["parts"] if p["type"] == "text").split())
            # The code of a visual reply says nothing to a reader.
            card["text"] = "" if "```openui" in text else text[:240]
        usage = m["usage"] or {}
        if card["tokens"] is None and usage.get("prompt_tokens"):
            card.update(tokens=usage["prompt_tokens"] + (usage.get("completion_tokens") or 0), model=m["model"])
    return card


def get_chat(c: Conn, chat_id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    if not row:
        raise NotFound("Chat not found")
    return {**_chat(row), "usual": usual_in(c, row["workspace_id"])}


def usual_in(c: Conn, workspace: str) -> dict[str, Any]:
    """What a workspace sets for its chats, see migration 033."""
    row = c.execute("SELECT defaults FROM workspaces WHERE id = ?", (workspace,)).fetchone()
    return json.loads(row["defaults"]) if row and row["defaults"] else {}


def create_chat(c: Conn, **fields: Any) -> dict[str, Any]:
    chat_id, t = new_id(), now()
    c.execute("INSERT INTO chats(id, created_at, updated_at) VALUES (?, ?, ?)", (chat_id, t, t))
    return update_chat(c, chat_id, fields) if fields else get_chat(c, chat_id)


def update_chat(c: Conn, chat_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    get_chat(c, chat_id)
    for key, value in fields.items():
        if key not in CHAT_FIELDS:
            raise Invalid(f"Unknown chat field: {key}")
        if key == "sampling":
            if not isinstance(value, dict):
                raise Invalid("sampling must be an object")
            value = _dump(value)
        elif key == "overrides":
            value = _dump(_overrides(get_chat(c, chat_id)["overrides"], value))
        elif key == "servers":
            if value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
                raise Invalid("servers must be a list of names")
            value = None if value is None else _dump(value)
        elif key == "pinned":
            value = int(bool(value))
        elif key in MEMORY_SWITCHES:
            if not isinstance(value, bool):
                raise Invalid(f"{key} must be true or false")
        elif key == "title":
            value = str(value).strip()
            if not value:
                raise Invalid("The title cannot be empty")
            c.execute("UPDATE chats SET title_auto = 0 WHERE id = ?", (chat_id,))
        elif value is not None and not isinstance(value, str):
            raise Invalid(f"{key} must be text")
        c.execute(f"UPDATE chats SET {key} = ? WHERE id = ?", (value, chat_id))
    return get_chat(c, chat_id)


def _overrides(old: dict[str, Any], changes: Any) -> dict[str, Any]:
    """None takes a setting back to the general one. "plugins" and "knowledge_off" are replaced as a whole,
    "tool_policy" tool by tool, because two choices can be made faster than the page hears of the first."""
    if not isinstance(changes, dict):
        raise Invalid("overrides must be an object")
    for key, value in changes.items():
        if key == "plugins":
            fits = value is None or isinstance(value, dict)
        elif key == "tool_policy":  # Server -> tool -> what counts in this chat, in place of the general choice.
            fits = value is None or (
                isinstance(value, dict)
                and all(
                    isinstance(v, dict) and all(p in ("ask", "allow", "deny", None) for p in v.values())
                    for v in value.values()
                )
            )
        elif key == "knowledge_off":  # Folders of the Library that are a Knowledge Base, but not for this chat.
            fits = value is None or (isinstance(value, list) and all(isinstance(v, str) for v in value))
        elif key in CHAT_LEVEL:
            fits = value is None or type(value) is type(DEFAULT_SETTINGS[key])
        else:
            raise Invalid(f"This is not a setting of a chat: {key}")
        if not fits:
            raise Invalid(f"Wrong type for setting: {key}")
    if given := changes.get("tool_policy"):
        now = old.get("tool_policy", {})
        merged = {s: {t: p for t, p in {**now.get(s, {}), **given.get(s, {})}.items() if p} for s in {**now, **given}}
        changes = {**changes, "tool_policy": {s: tools for s, tools in merged.items() if tools} or None}
    return {k: v for k, v in {**old, **changes}.items() if v is not None}


def get_baseline(c: Conn, chat_id: str) -> dict[str, str] | None:
    row = c.execute("SELECT baseline FROM chats WHERE id = ?", (chat_id,)).fetchone()
    return json.loads(row["baseline"]) if row and row["baseline"] else None


def swap_baseline(c: Conn, chat_id: str, new: dict[str, str]) -> dict[str, str] | None:
    """Remember which prompt sections are being sent. Returns the ones sent last time."""
    row = c.execute("SELECT baseline FROM chats WHERE id = ?", (chat_id,)).fetchone()
    if not row:
        raise NotFound("Chat not found")
    old = json.loads(row["baseline"]) if row["baseline"] else None
    if old != new:
        c.execute("UPDATE chats SET baseline = ? WHERE id = ?", (_dump(new), chat_id))
    return old


def delete_chat(c: Conn, chat_id: str) -> None:
    get_chat(c, chat_id)
    c.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    c.execute("DELETE FROM links WHERE kind = 'chat' AND target = ?", (chat_id,))
    if chat_id in (own := get_value(c, "chat_folders", {})):
        put_value(c, "chat_folders", {k: v for k, v in own.items() if k != chat_id})


def touch_chat(c: Conn, chat_id: str) -> None:
    c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now(), chat_id))


def short_title(text: str) -> str:
    title = " ".join(text.split())
    return title if len(title) <= 60 else title[:60].rsplit(" ", 1)[0] + "…"


def auto_title(c: Conn, chat_id: str, text: str) -> None:
    if title := short_title(text):
        c.execute("UPDATE chats SET title = ?, title_auto = 2 WHERE id = ? AND title_auto = 1", (title, chat_id))


def wants_title(c: Conn, chat_id: str) -> bool:
    """title_auto: 1 has no title yet, 2 is named after the first message, 0 was named by the user or the model."""
    row = c.execute("SELECT title_auto FROM chats WHERE id = ?", (chat_id,)).fetchone()
    return bool(row) and row["title_auto"] == 2


def smart_title(c: Conn, chat_id: str, title: str) -> None:
    c.execute("UPDATE chats SET title = ?, title_auto = 0 WHERE id = ? AND title_auto = 2", (title, chat_id))


# --- messages -------------------------------------------------------------


def _message(row: sqlite3.Row) -> dict[str, Any]:
    message = dict(row)
    for key in JSON_FIELDS:
        message[key] = json.loads(message[key]) if message[key] else None
    message["pinned"] = bool(message["pinned"])
    return message


def get_message(c: Conn, message_id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        raise NotFound("Message not found")
    return _message(row)


def list_messages(c: Conn, chat_id: str) -> list[dict[str, Any]]:
    return [_message(r) for r in c.execute("SELECT * FROM messages WHERE chat_id = ? ORDER BY seq", (chat_id,))]


def add_message(
    c: Conn,
    chat_id: str,
    parent_id: str | None,
    role: str,
    parts: list[dict],
    *,
    status: str = "done",
    model: str | None = None,
    activate: bool = True,
) -> dict[str, Any]:
    if parent_id is not None and get_message(c, parent_id)["chat_id"] != chat_id:
        raise Invalid("The parent message belongs to another chat")
    message_id, t = new_id(), now()
    c.execute(
        "INSERT INTO messages(id, chat_id, parent_id, role, parts, status, model, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (message_id, chat_id, parent_id, role, _dump(parts), status, model, t, t),
    )
    if activate:
        set_active_leaf(c, chat_id, message_id)
    touch_chat(c, chat_id)
    return get_message(c, message_id)


def insert_message(c: Conn, message: dict[str, Any]) -> None:
    """A whole message as it was, for importing."""
    row = {k: _dump(v) if k in JSON_FIELDS and v is not None else v for k, v in message.items()}
    row["updated_at"] = row["created_at"]
    c.execute(f"INSERT INTO messages({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def update_message(c: Conn, message_id: str, **fields: Any) -> dict[str, Any]:
    allowed = JSON_FIELDS | {"status", "error", "model", "recap", "pinned"}
    for key, value in fields.items():
        if key not in allowed:
            raise Invalid(f"Unknown message field: {key}")
        if key in JSON_FIELDS and value is not None:
            value = _dump(value)
        c.execute(f"UPDATE messages SET {key} = ? WHERE id = ?", (value, message_id))
    c.execute("UPDATE messages SET updated_at = ? WHERE id = ?", (now(), message_id))
    return get_message(c, message_id)


def put_extra(c: Conn, message_id: str, extra: dict[str, Any]) -> str:
    """Adds what a plugin made, or replaces it by id. Gives back the name it has in this chat."""
    message = get_message(c, message_id)
    extras = message["extras"] or []
    known = next((e for e in extras if e["id"] == extra["id"]), None)
    extra = {
        **extra,
        "tag": extra.get("tag") or (known or {}).get("tag") or tags.new(c, message["chat_id"], extra, extras),
    }
    if (
        known and known["status"] == "running" != extra["status"] and "wanted" in known
    ):  # The user chose while it was being made.
        extra["wanted"] = known["wanted"]
        if not extra.get("partial"):
            extra["shared"] = known["shared"]
    if known and known["status"] == "running" and extra["images"]:
        extra = tags.fitted(c, message["chat_id"], extra, tags.many_of(known))
    update_message(
        c, message_id, extras=[extra if e["id"] == extra["id"] else e for e in extras] if known else [*extras, extra]
    )
    return extra["tag"]


def attach_extra(c: Conn, message_id: str, extra_id: str) -> list[dict[str, Any]]:
    """The pictures a plugin made, as parts of a message of the user. The first one says how they were made."""
    try:
        extra = next(
            (
                e
                for e in get_message(c, message_id)["extras"] or []
                if e["id"] == extra_id and tags.usable(e) and e["images"]
            ),
            None,
        )
    except NotFound:
        extra = None
    if not extra:
        return []
    put_extra(c, message_id, {**extra, "shared": True, "attached": True})
    made = {"message": message_id, "extra": extra_id}
    return [
        {
            "type": "image",
            "url": url,
            "name": extra["label"][:200],
            "id": new_id()[:12],
            "made": made,
            "tag": tags.of_images(extra)[i],
            **({"about": prompt.about(extra)} if not i else {}),
        }
        for i, url in enumerate(extra["images"])
    ]


def share_extra(c: Conn, message_id: str, extra_id: str, shared: bool) -> None:
    """Whether the model gets to see what a plugin made. While it is still being made, that counts from when it is finished."""
    extra = next(
        (
            e
            for e in get_message(c, message_id)["extras"] or []
            if e["id"] == extra_id and (tags.usable(e) or e["status"] == "running")
        ),
        None,
    )
    if not extra:
        raise NotFound("This result is not there")
    put_extra(c, message_id, {**extra, "shared": shared, "wanted": shared})


def give_wanted(c: Conn, message: dict[str, Any], has: set[str]) -> list[dict[str, Any]]:
    """Pictures that the user wants the model to see and that a running reply does not have yet, as parts of that reply.
    `has` are the ids of those that came with its question."""
    out = []
    for m in [*path_to(c, message["parent_id"]), get_message(c, message["id"])]:
        for e in m["extras"] or []:
            if (
                e.get("wanted")
                and e.get("shared")
                and e["status"] == "done"
                and e["images"]
                and not e.get("attached")
                and e["id"] not in has
            ):
                out += [{**p, "given": True} for p in attach_extra(c, m["id"], e["id"])]
    return out


def drop_extra(c: Conn, message_id: str, extra_id: str) -> None:
    """Takes away what went wrong. What was made stays."""
    extras = get_message(c, message_id)["extras"] or []
    if not any(e["id"] == extra_id and e["status"] == "error" and not e.get("partial") for e in extras):
        raise NotFound("There is no failed result to take away")
    update_message(c, message_id, extras=[e for e in extras if e["id"] != extra_id] or None)


def drop_pictures(c: Conn, message_id: str, extra_id: str, name: str = "") -> set[str]:
    """Deletes a picture that a plugin made, or all from one start: from its reply, and from every message of this chat it went with.
    Returns the addresses, for the Library and the files."""
    message = get_message(c, message_id)
    extra = next((e for e in message["extras"] or [] if e["id"] == extra_id and tags.usable(e)), None)
    gone = {u for u in extra["images"] if not name or u == f"/api/media/{name}"} if extra else set()
    if not gone:
        raise NotFound("This picture is not there any more")
    numbers = tags.numbers_of(extra)
    left = [(u, n) for u, n in zip(extra["images"], numbers, strict=True) if u not in gone]
    new = {
        **{k: v for k, v in extra.items() if k != "sheet"},
        "images": [u for u, _ in left],
        "numbers": [n for _, n in left],
    }
    gone |= {extra["sheet"]} if extra.get("sheet") else set()  # It shows the deleted one as well.
    update_message(
        c,
        message_id,
        extras=[new if e["id"] == extra_id else e for e in message["extras"] if left or e["id"] != extra_id] or None,
    )
    for row in c.execute(
        "SELECT id, extras FROM messages WHERE chat_id = ? AND instr(extras, '\"from\"')", (message["chat_id"],)
    ).fetchall():
        was = json.loads(row["extras"]) or []  # What was made from it stays, and only knows its name.
        now_ = [
            {**e, "from": [{**p, "url": ""} if p.get("url") in gone else p for p in e["from"]]} if e.get("from") else e
            for e in was
        ]
        if now_ != was:
            update_message(c, row["id"], extras=now_)
    without_pictures(c, message["chat_id"], gone)
    for row in c.execute("SELECT id, text, attachments FROM queue WHERE chat_id = ?", (message["chat_id"],)).fetchall():
        was = json.loads(row["attachments"])
        kept = [p for p in was if p.get("url") not in gone and (left or p.get("extra") != extra_id)]
        if kept != was:
            if row["text"].strip() or any(p["type"] != "context" for p in kept):
                c.execute("UPDATE queue SET attachments = ? WHERE id = ?", (_dump(kept), row["id"]))
            else:
                c.execute("DELETE FROM queue WHERE id = ?", (row["id"],))
    return gone


def without_pictures(c: Conn, chat_id: str, gone: set[str]) -> None:
    """Takes deleted pictures out of the text of every message of a chat. In its place stands that one was deleted."""
    for row in c.execute("SELECT id, parts, undo FROM messages WHERE chat_id = ?", (chat_id,)).fetchall():
        for key in ("parts", "undo"):
            if not row[key] or not any(u in row[key] for u in gone):
                continue
            was = json.loads(row[key])
            now_ = (
                prompt.without_pictures(was, gone)
                if key == "parts"
                else {**was, "parts": prompt.without_pictures(was["parts"], gone)}
            )
            if now_ != was:
                update_message(c, row["id"], **{key: now_})


def put_summary(c: Conn, message_id: str, index: int, seen: dict[str, Any], found: dict[str, Any]) -> bool:
    """Adds a summary to one step, unless the reply changed while the summary was made."""
    message = get_message(c, message_id)
    parts, same = message["parts"], ("type", "text", "call_id")
    if message["status"] == "streaming" or index >= len(parts) or any(parts[index].get(k) != seen.get(k) for k in same):
        return False
    parts[index].update(found)
    update_message(c, message_id, parts=parts)
    return True


def drop_summaries(c: Conn, message_id: str, only: int | None = None) -> None:
    """All of a reply, or that of one thought."""
    parts = get_message(c, message_id)["parts"]
    if only is not None and not (
        0 <= only < len(parts) and parts[only]["type"] == "reasoning" and parts[only]["text"].strip()
    ):
        raise Invalid("There is no such thought in this reply")
    gone = ("summary", "worked") if only is None else ("summary",)
    update_message(
        c,
        message_id,
        parts=[{k: v for k, v in p.items() if k not in gone} if only in (None, i) else p for i, p in enumerate(parts)],
    )


def ask_about_cut_off(c: Conn, since: int) -> None:
    """Once, for what a version cut off that did not mark it yet. Older ones than this were seen long ago."""
    for row in c.execute(
        "SELECT id, extras FROM messages WHERE extras LIKE '%CalHarness closed before this finished.%'"
    ).fetchall():
        extras = json.loads(row["extras"]) or []
        for e in extras:
            if (
                e["status"] == "error"
                and e.get("again")
                and e["note"] == "CalHarness closed before this finished."
                and (e.get("started") or 0) >= since
            ):
                e["closed"] = True
        c.execute("UPDATE messages SET extras = ? WHERE id = ?", (_dump(extras), row["id"]))


def unfinished(c: Conn, chats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What was cut off in these chats when CalHarness closed, as long as nobody decided about it. In the order the user gave them, then oldest first."""
    named = {chat["id"]: chat["title"] for chat in chats}
    rows = c.execute("SELECT id, chat_id, extras FROM messages WHERE extras LIKE '%\"closed\"%'").fetchall()
    found = [
        {
            "message": r["id"],
            "chat_id": r["chat_id"],
            "chat_title": named[r["chat_id"]],
            "id": e["id"],
            "label": e["label"],
            "started": e.get("started") or 0,
        }
        for r in rows
        if r["chat_id"] in named
        for e in json.loads(r["extras"]) or []
        if e.get("closed") and e["status"] == "error" and e.get("again")
    ]
    order = {id: n for n, id in enumerate(get_value(c, "made_order", []))}
    return sorted(found, key=lambda e: (order.get(e["id"], len(order)), e["started"]))


def leave_unfinished(c: Conn, message_id: str, extra_id: str) -> None:
    """It is not asked about any more. Its own button still makes it."""
    extras = get_message(c, message_id)["extras"] or []
    update_message(
        c,
        message_id,
        extras=[{k: v for k, v in e.items() if k != "closed"} if e["id"] == extra_id else e for e in extras],
    )


def made(c: Conn, chats: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    """What plugins made in these chats, newest first. All that is still being made or waits, and up to `limit` of the rest, so that a long queue hides nothing."""
    found = []
    for chat in chats:
        for row in c.execute("SELECT id, extras FROM messages WHERE chat_id = ? AND extras IS NOT NULL", (chat["id"],)):
            found += [
                {**e, "message": row["id"], "chat_id": chat["id"], "chat_title": chat["title"]}
                for e in json.loads(row["extras"]) or []
            ]
    found.sort(key=lambda e: e.get("started") or 0, reverse=True)
    over = [e for e in found if e["status"] != "running"]
    return {"items": [*(e for e in found if e["status"] == "running"), *over[:limit]], "more": len(over) > limit}


def settle_extras(extras: list[dict] | None, closed: bool = False) -> list[dict] | None:
    """`closed`: the user is asked once whether they are to be finished."""
    note = "CalHarness closed before this finished."
    return [
        {**e, "status": "error", "note": note, **({"closed": True} if closed else {})}
        if e["status"] == "running"
        else e
        for e in extras or []
    ] or None


def save_form_state(c: Conn, message_id: str, block: str, state: dict[str, Any]) -> None:
    saved = get_message(c, message_id)["form_state"] or {}
    c.execute("UPDATE messages SET form_state = ? WHERE id = ?", (_dump({**saved, block: state}), message_id))


def path_to(c: Conn, message_id: str | None) -> list[dict[str, Any]]:
    """Messages from the root down to message_id."""
    if message_id is None:
        return []
    rows = c.execute(
        """WITH RECURSIVE up(id, depth) AS (
               SELECT ?, 0
               UNION ALL
               SELECT m.parent_id, up.depth + 1 FROM messages m JOIN up ON m.id = up.id WHERE m.parent_id IS NOT NULL
           )
           SELECT m.* FROM messages m JOIN up ON m.id = up.id ORDER BY up.depth DESC""",
        (message_id,),
    )
    return [_message(r) for r in rows]


def open_branch(c: Conn, chat_id: str) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """What a request to the model starts from: the settings that count in a chat, the chat, and the messages of the branch that is open."""
    chat = get_chat(c, chat_id)
    return settings_for(c, chat_id), chat, path_to(c, chat["active_leaf_id"])


def set_active_leaf(c: Conn, chat_id: str, leaf_id: str | None) -> None:
    """Make leaf_id current and remember, at each level above it, which child was in view."""
    c.execute("UPDATE chats SET active_leaf_id = ? WHERE id = ?", (leaf_id, chat_id))
    path = path_to(c, leaf_id)
    for parent, child in zip(path, path[1:]):
        c.execute("UPDATE messages SET selected_child_id = ? WHERE id = ?", (child["id"], parent["id"]))


def last_position_below(c: Conn, message_id: str) -> str:
    """Follow the last viewed branch down to a leaf, or the newest child where none was viewed."""
    current = message_id
    while True:
        row = c.execute(
            """SELECT child.id FROM messages child JOIN messages parent ON child.parent_id = parent.id
               WHERE parent.id = ? ORDER BY (child.id = parent.selected_child_id) DESC, child.seq DESC LIMIT 1""",
            (current,),
        ).fetchone()
        if not row:
            return current
        current = row["id"]


def activate(c: Conn, message_id: str) -> str:
    """Switch to this version and everything below it. Returns the chat id."""
    message = get_message(c, message_id)
    set_active_leaf(c, message["chat_id"], last_position_below(c, message_id))
    return message["chat_id"]


def settle(parts: list[dict]) -> list[dict]:
    """Closes tool calls that were waiting or running when a reply ended."""
    return [
        {**p, "status": "cancelled", "result": "This call was stopped before it finished."}
        if p["type"] == "tool" and p["status"] in ("waiting", "approval", "running")
        else p
        for p in parts
    ]


def quote(c: Conn, chat_id: str, about: Any) -> dict[str, str] | None:
    """The card in an earlier message that a new one is about, with the last picture made from it."""
    if not isinstance(about, dict):
        return None
    given = {
        k: about[k].strip()[:most]
        for k, most in (("message", 64), ("title", 200), ("text", 400), ("source", 300), ("card", 300))
        if isinstance(about.get(k), str)
    }
    if not given.get("message") or not given.get("title"):
        raise Invalid("What the message is about needs a message and a title")
    message = get_message(c, given["message"])
    if message["chat_id"] != chat_id:
        raise Invalid("What the message is about belongs to another chat")
    made = [
        url
        for e in message["extras"] or []
        if given.get("source") and e.get("source") == given["source"] and tags.usable(e)
        for url in e["images"]
    ]
    return {"text": "", **given, **({"image": made[-1]} if made else {})}


def relinked(parts: list[dict], ids: dict[str, str]) -> list[dict]:
    """Parts that point at other messages, in a copy where those have new ids."""
    return [
        {
            **p,
            **{
                k: {**p[k], "message": ids.get(p[k]["message"], p[k]["message"])}
                for k in ("about", "made")
                if isinstance(p.get(k), dict) and "message" in p[k]
            },
        }
        for p in parts
    ]


def edit_texts(message: dict[str, Any], texts: dict[str, str | None]) -> list[dict]:
    """New texts by number of the part. "3:args" is what tool call 3 was called with. None takes a thought or tool call away."""
    parts, gone = [dict(p) for p in message["parts"]], set()
    for index, text in texts.items():
        number, _, what = str(index).partition(":")
        if not isinstance(text, str | None) or not number.isdigit() or what not in ("", "args"):
            raise Invalid("Edits must map a part number to text")
        i = int(number)
        if text is None:
            if i >= len(parts) or parts[i]["type"] not in ("reasoning", "tool") or what:
                raise Invalid("Only thoughts and tool calls can be taken away")
            gone.add(i)
        elif what:
            if i >= len(parts) or parts[i]["type"] != "tool":
                raise Invalid("This part has no arguments")
            _edit_args(parts[i], text)
            continue
        if text is None:
            continue
        if i == len(parts):
            parts.append({"type": "text", "text": text})
        elif i < len(parts) and parts[i]["type"] == "text":
            parts[i]["text"] = text
        elif i < len(parts) and parts[i]["type"] == "reasoning":
            if text != parts[i]["text"]:
                parts[i].pop("summary", None)
            parts[i]["text"] = text
        elif i < len(parts) and parts[i]["type"] == "tool" and "result" in parts[i]:
            part = parts[i]
            if text == part["result"]:
                continue
            original = part.pop("original", part["result"])
            part["result"] = text
            part.pop("full_length", None)
            if text != original:
                part["original"] = original
        else:
            raise Invalid("Only text, thoughts and tool calls can be edited")
    return [p for i, p in enumerate(parts) if i not in gone]


def _edit_args(part: dict[str, Any], text: str) -> None:
    """The call as the model will remember it. Nothing runs again."""
    try:
        args = json.loads(text)
    except ValueError:
        args = None
    if not isinstance(args, dict):
        raise Invalid(
            f'What {part.get("tool") or part["name"]} was called with must be a JSON object, such as {{"name": "value"}}'
        )
    if args == part.get("input", part.get("args")):
        return
    if part["name"] == "use_tool" and "input" in part:
        part["args"] = {**part["args"], "arguments": args}
    else:
        part["args"] = args
    if "input" in part:
        part["input"] = args
    part.pop("changed", None)
    part.pop("raw", None)


def _lift(c: Conn, message: dict[str, Any]) -> bool:
    """Hangs what is below a message onto the one above it, with all versions. False when nothing is below."""
    id, parent_id = message["id"], message["parent_id"]
    below = [
        r["id"]
        for r in c.execute(
            "SELECT id FROM messages WHERE parent_id = ? ORDER BY (id = (SELECT selected_child_id FROM messages WHERE id = ?)) DESC, seq DESC",
            (id, id),
        )
    ]
    if not below:
        return False
    alone = (
        c.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ? AND parent_id IS ?", (message["chat_id"], parent_id)
        ).fetchone()[0]
        == 1
    )
    if (
        message["compact"] and alone
    ):  # The notes stand for what is before, so the reply before this one keeps them. Other versions never had them.
        above = next((m for m in reversed(path_to(c, parent_id)) if m["role"] == "assistant"), None)
        if above and not above["compact"]:
            update_message(c, above["id"], compact=message["compact"])
    c.execute("UPDATE messages SET parent_id = ? WHERE parent_id = ?", (parent_id, id))
    c.execute(
        "UPDATE messages SET selected_child_id = ? WHERE id = ? AND selected_child_id = ?", (below[0], parent_id, id)
    )
    if get_chat(c, message["chat_id"]).get("starts_after") == id:  # Only chats that are not saved have this.
        c.execute("UPDATE chats SET starts_after = ? WHERE id = ?", (parent_id, message["chat_id"]))
    return True


def mark_notes(c: Conn, message_id: str, how: str) -> None:
    """Notes at or below this message were written from what it said. `how`: it was "changed", or it is "gone"."""
    rows = c.execute(
        """WITH RECURSIVE down(id) AS (
               SELECT ? UNION ALL SELECT m.id FROM messages m JOIN down ON m.parent_id = down.id
           ) SELECT id FROM messages WHERE compact IS NOT NULL AND id IN (SELECT id FROM down)""",
        (message_id,),
    ).fetchall()
    for row in rows:
        notes = get_message(c, row["id"])["compact"]
        if how == "gone":
            notes["gone"] = notes.get("gone", 0) + 1
        elif message_id not in notes.setdefault("changed", []):
            notes["changed"].append(message_id)
        update_message(c, row["id"], compact=notes)


def delete_message(c: Conn, message_id: str, below: bool = False) -> str:
    """Delete a message, or with `below` all its versions and everything after them. Returns the chat id."""
    if not below:
        mark_notes(c, message_id, "gone")
    message = get_message(c, message_id)
    chat_id, parent_id = message["chat_id"], message["parent_id"]
    if not below and _lift(c, message):
        leaf = get_chat(c, chat_id)["active_leaf_id"]
        c.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        set_active_leaf(c, chat_id, leaf)
        touch_chat(c, chat_id)
        return chat_id
    active = [m["id"] for m in path_to(c, get_chat(c, chat_id)["active_leaf_id"])]
    c.execute(
        """WITH RECURSIVE down(id) AS (
               SELECT id FROM messages WHERE id = ?1 OR (?2 AND chat_id = ?3 AND parent_id IS ?4)
               UNION ALL SELECT m.id FROM messages m JOIN down ON m.parent_id = down.id
           ) DELETE FROM messages WHERE id IN (SELECT id FROM down)""",
        (message_id, below, chat_id, parent_id),
    )
    if not active or not c.execute("SELECT 1 FROM messages WHERE id = ?", (active[-1],)).fetchone():
        # Fall back to the nearest remaining version, otherwise to the message above.
        sibling = c.execute(
            "SELECT id FROM messages WHERE chat_id = ? AND parent_id IS ? ORDER BY ABS(seq - ?) LIMIT 1",
            (chat_id, parent_id, message["seq"]),
        ).fetchone()
        set_active_leaf(c, chat_id, last_position_below(c, sibling["id"]) if sibling else parent_id)
    touch_chat(c, chat_id)
    return chat_id


def branch_chat(c: Conn, message_id: str) -> dict[str, Any]:
    """Copy the path up to this message into a new chat."""
    path = path_to(c, message_id)
    if not path:
        raise NotFound("Message not found")
    source = get_chat(c, path[0]["chat_id"])
    return copy_chat(
        c, source, path, source["title"] if source["title"].endswith("(branch)") else f"{source['title']} (branch)"
    )


def answered(c: Conn, chat: dict[str, Any]) -> list[dict[str, Any]]:
    """What was said in a chat, without a question at its end that has no answer yet."""
    path = path_to(c, chat["active_leaf_id"])
    while path and (path[-1]["role"] == "user" or path[-1]["status"] == "streaming"):
        path.pop()
    return path


def _notes_of_copy(notes: dict[str, Any] | None, ids: dict[str, str]) -> dict[str, Any] | None:
    if not notes or not notes.get("changed"):
        return notes
    return {**notes, "changed": [ids[i] for i in notes["changed"] if i in ids]}


def copy_chat(c: Conn, source: dict[str, Any], path: list[dict[str, Any]], title: str) -> dict[str, Any]:
    chat = create_chat(
        c,
        title=title,
        **{
            k: source[k]
            for k in ("system_prompt", "model", "ui_mode", "sampling", "servers", "overrides", *MEMORY_SWITCHES)
        },
    )
    # It goes on where that one was, and the start of its prompt may hold the day it began.
    c.execute(
        "UPDATE chats SET created_at = ?, workspace_id = ?, mount_id = ?, folder_id = ?, access = ?, asks = ? WHERE id = ?",
        (
            *(source[k] for k in ("created_at", "workspace_id", "mount_id", "folder_id")),
            _dump(source["access"]),
            source.get("asks"),
            chat["id"],
        ),
    )
    parent, ids = None, {}
    for old in path:
        status = "stopped" if old["status"] == "streaming" else old["status"]
        copy = add_message(
            c, chat["id"], parent, old["role"], relinked(settle(old["parts"]), ids), status=status, model=old["model"]
        )
        update_message(
            c,
            copy["id"],
            usage=old["usage"],
            form_state=old["form_state"],
            error=old["error"],
            extras=[e for e in old["extras"] or [] if tags.usable(e)] or None,
            compact=_notes_of_copy(old["compact"], {**ids, old["id"]: copy["id"]}),
            pinned=old["pinned"],
            plan=old["plan"],
        )
        parent = ids[old["id"]] = copy["id"]
    from . import memories  # It builds on this module.

    memories.copy(c, source["id"], chat["id"])
    project.copy(c, source["id"], chat["id"], next((m["id"] for m in reversed(path_to(c, parent)) if m["compact"]), ""))
    return get_chat(c, chat["id"])


def save_request(c: Conn, row: dict[str, Any], keep: int) -> None:
    """Numbers of one request, for the monitor. Only the newest are kept."""
    c.execute(
        "INSERT OR REPLACE INTO requests(id, ended, data) VALUES (?, ?, ?)", (row["id"], row["ended"], _dump(row))
    )
    c.execute("DELETE FROM requests WHERE id NOT IN (SELECT id FROM requests ORDER BY ended DESC LIMIT ?)", (keep,))


def saved_requests(c: Conn) -> list[dict[str, Any]]:
    return [json.loads(r["data"]) for r in c.execute("SELECT data FROM requests ORDER BY ended")]


def add_energy(c: Conn, day: str, wh: float, tokens: int) -> None:
    c.execute(
        "INSERT INTO energy(day, wh, requests, tokens) VALUES (?, ?, 1, ?) ON CONFLICT(day) DO UPDATE SET"
        " wh = wh + excluded.wh, requests = requests + 1, tokens = tokens + excluded.tokens",
        (day, wh, tokens),
    )


def energy(c: Conn) -> list[dict[str, Any]]:
    return [dict(r) for r in c.execute("SELECT * FROM energy ORDER BY day")]


def origin(c: Conn, message_id: str | None) -> dict[str, Any]:
    """Which chat started the turn this reply belongs to. Empty when it was the user."""
    question = next((m for m in reversed(path_to(c, message_id)) if m["role"] == "user"), None) if message_id else None
    return next((p["from"] for p in (question or {}).get("parts", []) if p["type"] == "context" and p.get("from")), {})


def mark_interrupted(c: Conn) -> int:
    """After a restart nothing can still be streaming. The saved text is kept."""
    for row in c.execute("SELECT id, parts FROM messages WHERE status = 'streaming'").fetchall():
        c.execute("UPDATE messages SET parts = ? WHERE id = ?", (_dump(settle(json.loads(row["parts"]))), row["id"]))
    for row in c.execute("SELECT id, extras FROM messages WHERE extras LIKE '%\"running\"%'").fetchall():
        c.execute(
            "UPDATE messages SET extras = ? WHERE id = ?",
            (_dump(settle_extras(json.loads(row["extras"]), closed=True)), row["id"]),
        )
    # The user decides whether a queue goes on after a restart.
    c.execute("UPDATE chats SET queue_paused = 'restart' WHERE queue_paused = '' AND id IN (SELECT chat_id FROM queue)")
    # Nor does a goal go on by itself: the app may have been closed to stop it.
    c.execute(
        "UPDATE chats SET goal = json_set(goal, '$.state', 'paused', '$.why', 'restart') WHERE goal IS NOT NULL AND json_extract(goal, '$.state') = 'on'"
    )
    c.execute(
        "UPDATE chats SET rewrite = json_set(rewrite, '$.paused', 'restart') WHERE json_extract(rewrite, '$.phase') IN ('scan', 'work') AND json_extract(rewrite, '$.paused') = ''"
    )
    return c.execute("UPDATE messages SET status = 'interrupted' WHERE status = 'streaming'").rowcount
