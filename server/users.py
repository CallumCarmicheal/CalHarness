"""Users, signing in, and who may do what.

**No request is trusted for where it comes from**, also not from this computer: each needs the cookie of a session that belongs to a user. Without one there is only what `RULES` calls "open".
It is no protection against someone who can open the files of this Windows account: the database is a plain file.

- Until the first user has a password nobody gets in. Setting it takes the code that CalHarness prints in its window, so that nobody else can be first.
- With CALHARNESS_AUTO_LOGIN the page that opens at the start has a ticket in its address: a secret that gives one browser an ordinary session, once and within 30 seconds.
- A workspace belongs to a user. A workspace, a folder for chats or a single chat can be shared at a level: *read*, *interact* (use the chats that
  are there) or *full*. The highest of all that apply counts. Only the owner can share, set a password for the workspace or remove it.
- `RULES` names every route of the app and what it takes. A route that is missing there keeps the app from starting.
- What touches the computer itself (files, commands, images on it, tool servers) also takes the right `computer`, whatever is shared.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from collections.abc import Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bcrypt
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from . import library, media, store
from .store import Invalid, NotFound

Conn = sqlite3.Connection
FIRST = "first"
READ, INTERACT, FULL, OWN = 1, 2, 3, 4
LEVELS = {"read": READ, "interact": INTERACT, "full": FULL, "own": OWN}
NAMES = {v: k for k, v in LEVELS.items()}
KINDS = ("workspace", "folder", "chat")
SESSION_DAYS = 90
LOOK_LIMIT = 30 * 60_000  # How long an administrator can look at CalHarness as somebody else before it ends by itself.
USED_EVERY, SHORT = 10 * 60_000, 16  # How exactly the last use of a session is kept, and how much of its hash names it.
# Tools that touch nothing but the chats themselves and the Library of the user, see library.open_to. All others take the right `computer`.
HARMLESS = {"user", "plan", "memory", "chats", "library", "knowledge"}


class Forbidden(Exception):
    pass


class Locked(Exception):
    pass


GRACE = 15  # Seconds after the last window went, as it does for a moment when the page loads anew.
SILENT = 300  # Seconds without a word until a window counts as gone. A browser lets one in the background speak only once a minute.


@dataclass
class Presence:
    """Whether somebody is there in a session, as its windows say. Only the server counts, so that a closed browser or a computer that sleeps is away too."""

    active: float = 0.0  # The last key, pointer or touch.
    windows: dict[str, tuple[str | None, float]] = field(
        default_factory=dict
    )  # The workspace each one is in, and when it was heard.
    inside: dict[str, float] = field(default_factory=dict)  # By workspace: when the last window left it.
    open: float = 0.0  # When the last window of all went.

    def hear(self, window: str, workspace: str | None, active: bool, gone: bool) -> str | None:
        """The answer is a workspace that was left on purpose, when no other window is in it."""
        now = time.time()
        for id, (_, heard) in list(self.windows.items()):
            if heard + SILENT < now:
                self._out(id, heard + SILENT)
        place = self.windows.get(window, (None, 0))[0]
        if gone:
            self._out(window, now)
        else:
            self.windows[window] = (workspace, now)
            if place and place != workspace:
                self.inside[place] = now
        if active:
            self.active = now
        return place if not gone and place != workspace and all(p != place for p, _ in self.windows.values()) else None

    def _out(self, window: str, at: float) -> None:
        place, _ = self.windows.pop(window, (None, 0))
        self.open = max(self.open, at)
        if place:
            self.inside[place] = max(self.inside.get(place, 0), at)

    def last(self, workspace: str | None = None) -> float:
        """When a window was open last, or in this workspace."""
        now = time.time()
        return max(
            [
                self.inside.get(workspace, 0) if workspace else self.open,
                *(
                    min(now, heard + SILENT)
                    for place, heard in self.windows.values()
                    if not workspace or place == workspace
                ),
            ]
        )


@dataclass
class Who:
    """The user a request or a reply is for."""

    id: str
    name: str
    admin: bool
    computer: bool
    key: str = ""  # Of the session. Empty for work that no request started.
    unlocked: dict[str, float] = field(default_factory=dict)  # Workspaces whose password was given, and when.
    presence: Presence = field(default_factory=Presence)
    looking: str = ""  # The administrator who looks at CalHarness as this user. Then nothing can be changed.

    def may_use(self, source: str) -> bool:
        return source in HARMLESS or self.computer


_who: ContextVar[Who | None] = ContextVar("who", default=None)


def current() -> Who | None:
    """Tasks inherit it from the request that started them. Nobody, and so nothing but harmless tools, when it is not known."""
    return _who.get()


@contextmanager
def acting(who: Who | None):
    before = _who.set(who)
    try:
        yield
    finally:
        _who.reset(before)


# --- passwords ------------------------------------------------------------


def browser_of(agent: str) -> str:
    """ "Chrome on Windows", as far as a browser says what it is."""
    name = next(
        (
            n
            for mark, n in (
                ("CalHarness-Terminal", "Terminal"),
                ("Edg", "Edge"),
                ("OPR/", "Opera"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if mark in agent
        ),
        "",
    )
    on = next(
        (
            n
            for mark, n in (
                ("Android", "Android"),
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Windows", "Windows"),
                ("Mac OS", "Mac"),
                ("Linux", "Linux"),
            )
            if mark in agent
        ),
        "",
    )
    return f"{name} on {on}" if name and on else name or on


ACCOUNT, ROUNDS = 8, 12  # The fewest characters for an account, and how slow bcrypt is made: about a fifth of a second.


def _bytes(password: str) -> bytes:
    return unicodedata.normalize("NFC", password).encode()


def hashed(password: Any, least: int = 1) -> str:
    """Only this is kept. It cannot be turned back into the password."""
    if not isinstance(password, str) or len(password) < least:
        raise Invalid(f"A password needs at least {least} character{'s' * (least != 1)}")
    if len(_bytes(password)) > 72:  # bcrypt looks at no more than that.
        raise Invalid("This password is too long. bcrypt takes 72 characters, or fewer with accents and emoji.")
    return bcrypt.hashpw(_bytes(password), bcrypt.gensalt(ROUNDS)).decode()


def is_old(kept: str | None) -> bool:
    """From before bcrypt. It is replaced the next time the password is given."""
    return bool(kept) and not kept.startswith("$2")


NOBODY = "$2b$12$dXQGyDqYF4Mjf9F//bmEc.VocJ3qzKOCpjtmKt.2Eyy30YLjTQHum"  # For names that are not there, so that they take as long.


def matches(password: Any, kept: str | None) -> bool:
    if not kept:
        return True
    if not isinstance(password, str) or len(password) > 200:
        return False
    if not is_old(kept):
        given = _bytes(password)
        return len(given) <= 72 and bcrypt.checkpw(given, kept.encode())
    salt, expected = kept.split(":")
    return hmac.compare_digest(
        hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), expected
    )


class Tries:
    """Makes guessing slow: after a few wrong passwords for the same thing, each one takes twice as long to be looked at."""

    FREE, MOST = 5, 300

    def __init__(self) -> None:
        self.wrong: dict[str, tuple[int, float]] = {}

    def check(self, what: str) -> None:
        count, until = self.wrong.get(what, (0, 0.0))
        if (left := until - time.monotonic()) > 0:
            raise Forbidden(f"Too many wrong passwords. Try again in {int(left) + 1} seconds.")

    def note(self, what: str, right: bool) -> None:
        if right:
            self.wrong.pop(what, None)
            return
        count = self.wrong.get(what, (0, 0.0))[0] + 1
        self.wrong[what] = (
            count,
            time.monotonic() + (min(self.MOST, 2 ** (count - self.FREE)) if count >= self.FREE else 0),
        )


# --- who may do what ------------------------------------------------------


class Access:
    """What one user may do, as it is in the database now. The one place that decides it."""

    def __init__(self, c: Conn, who: Who | None):
        self.c, self.who, me = c, who, who.id if who else ""
        self.workspaces = {r["id"]: dict(r) for r in c.execute("SELECT * FROM workspaces")}
        self.folders = {r["id"]: dict(r) for r in c.execute("SELECT * FROM folders")}
        self.shared = {
            (r["kind"], r["target"]): LEVELS[r["level"]]
            for r in c.execute("SELECT kind, target, level FROM shares WHERE user_id = ?", (me,))
        }
        self.me = me

    def locked(self, workspace: str) -> bool:
        w = self.workspaces.get(workspace)
        if not w or not w["password"]:
            return False
        given = self.who.unlocked.get(workspace) if self.who else None
        if given is None or time.time() < given or any(left <= 0 for left, _ in self._left(w, given)):
            return True
        there = self.who.presence
        return (
            bool(w["lock_left"])
            and time.time() - max(given, there.last(workspace)) >= GRACE
            or bool(w["lock_closed"])
            and time.time() - max(given, there.last()) >= GRACE
        )

    def _left(self, w: dict[str, Any], given: float) -> list[tuple[float, str]]:
        """The seconds until it locks, by each of the times that are set."""
        now = time.time()
        return [
            *([(given + w["relock"] * 3600 - now, "time")] if w["relock"] else []),
            *([(max(given, self.who.presence.active) + w["lock_away"] * 60 - now, "away")] if w["lock_away"] else []),
        ]

    def workspace(self, id: str) -> int:
        if id == f"all:{self.me}" and self.me:  # What they have in "All workspaces", see library.ROOT.
            return OWN
        w = self.workspaces.get(id)
        return 0 if not w or not self.me else OWN if w["user_id"] == self.me else self.shared.get(("workspace", id), 0)

    def folder(self, id: str | None) -> int:
        f = self.folders.get(id or "")
        if not f:
            return 0
        best, seen = self.workspace(f["workspace_id"]), set()
        while f and f["id"] not in seen:
            seen.add(f["id"])
            best = max(best, self.shared.get(("folder", f["id"]), 0))
            f = self.folders.get(f["parent_id"] or "")
        return best

    def chat(self, chat: dict[str, Any]) -> int:
        if not self.me:
            return 0
        workspace = self.workspaces.get(chat["workspace_id"])
        if chat.get("temporary"):  # Kept nowhere, and not for anyone who only looks around.
            if self.who.looking:
                return 0
            return OWN if (chat["made_by"] or (workspace or {}).get("user_id")) == self.me else 0
        best = max(
            self.workspace(chat["workspace_id"]),
            self.folder(chat["folder_id"]),
            self.shared.get(("chat", chat["id"]), 0),
        )
        if (
            best < FULL
            and chat["parent_id"]
            and (above := self.c.execute("SELECT * FROM chats WHERE id = ?", (chat["parent_id"],)).fetchone())
        ):
            best = max(best, self.chat(dict(above)))
        return best

    def _named(self, level: int) -> str:
        """The level for the page. Whoever only looks as somebody else sees everything as something to read."""
        return NAMES[min(level, READ) if self.who and self.who.looking else level] if level else ""

    def seen(self, chat: dict[str, Any]) -> dict[str, Any] | None:
        """A chat for the list, or None. A place this user does not see is left out."""
        level = 0 if self.locked(chat["workspace_id"]) else self.chat(chat)
        if not level:
            return None
        whole = self.workspace(chat["workspace_id"])
        return {
            **chat,
            "level": self._named(level),
            "folder_id": chat["folder_id"] if whole or self.folder(chat["folder_id"]) else None,
            "mount_id": chat["mount_id"] if whole else None,
        }

    def all(self, chats: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [shown for chat in chats if (shown := self.seen(chat))]

    def _memory_levels(self, w: dict[str, Any]) -> list[str]:
        from .memories import levels  # It builds on this module.

        return levels(self.c, w["id"])

    def listed(self) -> list[dict[str, Any]]:
        """The workspaces this user has a part in, with only what they may see of them."""
        chats = {
            r["workspace_id"]
            for r in self.c.execute(
                "SELECT workspace_id FROM chats c JOIN shares s ON s.kind = 'chat' AND s.target = c.id WHERE s.user_id = ?",
                (self.me,),
            )
        }
        owners, out = {r["id"]: r["name"] for r in self.c.execute("SELECT id, name FROM users")}, []
        looks = {
            r["workspace_id"]: r["appearance"]
            for r in self.c.execute(
                "SELECT workspace_id, appearance FROM workspace_looks WHERE user_id = ?", (self.me,)
            )
        }
        for w in sorted(
            self.workspaces.values(), key=lambda w: (w["user_id"] != self.me, w["position"], w["created_at"])
        ):
            level = self.workspace(w["id"])
            folders = [f for f in self.folders.values() if f["workspace_id"] == w["id"] and self.folder(f["id"])]
            if not level and not folders and w["id"] not in chats:
                continue
            shown = {
                k: bool(v) if k in ("lock_left", "lock_closed") else v
                for k, v in w.items()
                if k not in ("password", "user_id")
            }
            left = (
                min(self._left(w, self.who.unlocked[w["id"]]), default=None)
                if w["password"] and not self.locked(w["id"])
                else None
            )
            row = {
                **shown,
                "level": self._named(level),
                "owner": None if w["user_id"] == self.me else owners.get(w["user_id"], "?"),
                "has_password": bool(w["password"]),
                "locked": self.locked(w["id"]),
                "mounts": [],
                "folders": [],
                "defaults": json.loads(w["defaults"]) if w["defaults"] else {},
                "look": json.loads(looks[w["id"]]) if w["id"] in looks and not self.locked(w["id"]) else None,
                # For the page, which closes it then by itself. What counts is `locked`.
                "locks_in": max(0, round(left[0])) if left else None,
                "locks_by": left[1] if left else None,
            }
            if row["locked"] or w["user_id"] != self.me:
                del row["shared_library"], row["knowledge_off"]  # Only its owner has a Library there.
            else:
                row["knowledge_off"] = json.loads(w["knowledge_off"] or "[]")
            row["memory_levels"] = [] if row["locked"] else self._memory_levels(w)
            row["memory_on"] = bool(w["memory_on"]) and not row["locked"]
            if row["locked"]:
                row["system_prompt"], row["defaults"] = None, {}
            else:
                ids = {f["id"] for f in folders}
                row["folders"] = [
                    {
                        **f,
                        "level": self._named(self.folder(f["id"])),
                        "parent_id": f["parent_id"] if f["parent_id"] in ids else None,
                        "mount_id": f["mount_id"] if level else None,
                    }
                    for f in sorted(folders, key=lambda f: f["position"])
                ]
                row["mounts"] = (
                    [
                        dict(m)
                        for m in self.c.execute(
                            "SELECT * FROM mounts WHERE workspace_id = ? ORDER BY position", (w["id"],)
                        )
                    ]
                    if level
                    else []
                )
                if level < FULL:
                    row["system_prompt"], row["defaults"] = None, {}
                for place in (*row["mounts"], *row["folders"]):
                    place.update({key: bool(place[key]) for key in store.MEMORY_SWITCHES})
                    if (self.folder(place["id"]) if "level" in place else level) < FULL:
                        place["system_prompt"] = None
            out.append(row)
        return out

    # --- by the id in an address ---

    def of(self, kind: str, id: Any) -> tuple[int, str]:
        """The level for this thing, and the workspace it is in."""
        if kind == "message":
            row = self.c.execute("SELECT chat_id FROM messages WHERE id = ?", (id,)).fetchone()
        elif kind == "queue":
            row = self.c.execute("SELECT chat_id FROM queue WHERE id = ?", (id,)).fetchone()
        else:
            row = None
        if kind in ("message", "queue"):
            return self.of("chat", row["chat_id"]) if row else (0, "")
        if kind == "chat":
            found = self.c.execute("SELECT * FROM chats WHERE id = ?", (id,)).fetchone()
            return (self.chat(dict(found)), found["workspace_id"]) if found else (0, "")
        if kind == "workspace":
            return self.workspace(id), str(id)
        if kind == "folder":
            return self.folder(id), self.folders.get(id, {}).get("workspace_id", "")
        found = self.c.execute("SELECT workspace_id FROM mounts WHERE id = ?", (id,)).fetchone()
        return (self.workspace(found["workspace_id"]), found["workspace_id"]) if found else (0, "")

    def need(self, kind: str, id: Any, level: int, locked: bool = False) -> int:
        """Something that this user may not even see is answered like something that is not there."""
        has, workspace = self.of(kind, id)
        if not has:
            raise NotFound(f"There is no such {'queued message' if kind == 'queue' else kind}")
        if self.locked(workspace) and not locked:
            raise Locked("This workspace has a password. Open it first.")
        if has < level:
            raise Forbidden(
                {
                    INTERACT: "You can only read this.",
                    FULL: "You can use this, but not change it.",
                    OWN: "Only the owner can do this.",
                }[level]
            )
        return has

    def home(self) -> str:
        """Where a new chat goes when no place is named."""
        own = [w for w in self.workspaces.values() if w["user_id"] == self.me]
        if not own:
            raise Forbidden("You have no workspace of your own")
        return min(own, key=lambda w: (w["position"], w["created_at"]))["id"]


# Every route. "library": only the owner of the workspace the item is in, or that ?workspace= names. "open": also without signing in. "user": anyone signed in; what they get is filtered where it is made. "admin" and "computer": see above.
# Otherwise what the id in the address is, and the level it takes.
_C, _M, _Q, _W, _F = (
    "/api/chats/{id}",
    "/api/messages/{id}",
    "/api/queue/{id}",
    "/api/workspaces/{id}",
    "/api/folders/{id}",
)
RULES: dict[tuple[str, str], Any] = {
    ("GET", "/"): "open",
    ("GET", "/app.webmanifest"): "open",
    ("GET", "/live"): "open",
    ("GET", "/{path:path}"): "open",
    ("GET", "/api/me"): "open",
    ("POST", "/api/setup"): "open",  # Only until there is an account, and with the code.
    ("POST", "/api/session/ticket"): "open",  # Only with the ticket of the start.
    ("POST", "/api/invite"): "open",
    ("POST", "/api/invite/use"): "open",
    (
        "POST",
        "/api/register",
    ): "open",  # With the key of an invite, or while an administrator allows it. See invites.py.
    ("GET", "/api/invites"): "admin",
    ("POST", "/api/invites"): "admin",
    ("POST", "/api/invites/{id}/renew"): "admin",
    ("DELETE", "/api/invites/{id}"): "admin",
    ("POST", "/api/session"): "open",
    ("DELETE", "/api/session"): "open",  # Whatever session the cookie names, also a locked one.
    ("POST", "/api/session/lock"): "user",
    ("POST", "/api/session/unlock"): "open",  # With the password of whoever locked it.
    ("POST", "/api/session/park"): "user",
    ("POST", "/api/session/resume"): "open",  # Only with the cookie of that user.
    ("GET", "/api/sessions"): "user",
    ("DELETE", "/api/sessions/{id}"): "user",
    ("GET", "/api/admin"): "admin",
    ("GET", "/api/admin/settings"): "admin",
    ("PATCH", "/api/admin/settings"): "admin",
    ("DELETE", "/api/users/{id}/sessions/{session}"): "admin",
    ("POST", "/api/users/{id}/look"): "admin",
    ("DELETE", "/api/session/look"): "looking",  # The one thing to do while looking as somebody else.
    ("GET", "/api/users"): "user",
    ("POST", "/api/users"): "admin",
    ("PATCH", "/api/users/{id}"): "user",
    ("DELETE", "/api/users/{id}"): "admin",
    ("GET", "/api/shares/{kind}/{id}"): ("", OWN),
    ("PUT", "/api/shares/{kind}/{id}"): ("", OWN),
    ("GET", "/view/{chat}/{message}/{block}"): "open",
    ("GET", "/s/{token}"): "open",
    ("GET", "/calharness.crt"): "open",
    ("GET", "/api/https"): "user",
    ("GET", "/api/s/{token}"): "open",
    ("POST", "/api/s/{token}"): "open",  # What the link needs is asked in links.py.
    ("GET", "/api/s/{token}/media/{name}"): "open",
    ("GET", "/api/s/{token}/picture/{at}"): "open",
    ("GET", "/api/s/{token}/sealed/{name}"): "open",
    ("GET", "/api/s/{token}/file"): "open",
    ("GET", "/api/tasks"): "user",
    ("POST", "/api/tasks"): "user",
    ("GET", f"{_C}/agents"): ("chat", READ),
    ("GET", f"{_C}/commands/{{command}}"): ("chat", READ),
    ("POST", f"{_C}/commands/{{command}}/stop"): ("chat", INTERACT),
    ("GET", "/api/links"): "user",
    ("GET", "/api/links/news"): "user",
    ("GET", "/api/links/{token}/visits"): "user",
    ("POST", "/api/links/{token}/seen"): "user",
    ("POST", "/api/links"): "user",
    ("PATCH", "/api/links/{token}"): "user",
    ("DELETE", "/api/links/{token}"): "user",
    ("POST", "/api/links/{token}/proxy"): "computer",
    ("POST", "/api/links/{token}/public"): "computer",  # It starts a program and opens a way in.
    ("POST", f"{_C}/copy.{{kind}}"): ("chat", READ),
    ("POST", f"{_C}/memories"): ("chat", INTERACT),
    ("PATCH", f"{_C}/memories/{{number}}"): ("chat", INTERACT),
    ("DELETE", f"{_C}/memories/{{number}}"): ("chat", INTERACT),
    ("GET", "/api/status"): "user",
    ("GET", "/api/variables"): "user",
    ("GET", "/api/about"): "user",
    ("POST", "/api/restart"): "admin",
    ("GET", "/api/updates"): "admin",
    ("POST", "/api/updates"): "admin",
    ("POST", "/api/updates/look"): "user",
    ("POST", "/api/updates/answer"): "admin",
    ("GET", "/api/unfinished"): "user",
    ("POST", "/api/unfinished"): "computer",
    ("POST", "/api/models/load"): "user",
    ("POST", "/api/models/unload"): "user",  # See Models._may.
    ("GET", "/api/settings"): "user",
    ("PATCH", "/api/settings"): "user",
    ("POST", "/api/judge/try"): "admin",
    ("GET", "/api/workspaces"): "user",
    ("POST", "/api/workspaces"): "user",
    ("PATCH", _W): ("workspace", FULL),
    ("DELETE", _W): ("workspace", OWN),
    ("GET", f"{_W}/holds"): ("workspace", OWN),
    ("PUT", f"{_W}/password"): ("workspace", OWN),
    ("PUT", f"{_W}/relock"): ("workspace", OWN),
    ("PUT", f"{_W}/autolock"): ("workspace", OWN),
    ("POST", "/api/session/here"): "user",
    # Of someone with only a folder too, so these look at the place itself, see memories_api.py.
    ("GET", f"{_W}/memories"): "user",
    ("POST", f"{_W}/memories"): "user",
    ("GET", f"{_W}/memories/given"): "user",
    ("POST", f"{_W}/memories/tell"): "user",
    ("PATCH", f"{_W}/memories/{{name}}"): "user",
    ("DELETE", f"{_W}/memories/{{name}}"): "user",
    ("GET", f"{_W}/drafts"): ("workspace", READ),
    ("PUT", f"{_W}/drafts"): ("workspace", "locked"),  # What was typed last is kept, also when it just locked.
    ("PUT", f"{_W}/look"): ("workspace", READ),  # Only how it is for oneself.
    ("POST", f"{_W}/unlock"): ("workspace", "locked"),
    ("POST", f"{_W}/lock"): ("workspace", "locked"),
    ("POST", f"{_W}/mounts"): ("workspace", OWN, "computer"),
    ("POST", f"{_W}/folders"): "user",
    ("PATCH", "/api/mounts/{id}"): ("mount", OWN, "computer"),
    ("DELETE", "/api/mounts/{id}"): ("mount", OWN),
    ("POST", "/api/mounts/{id}/open"): ("mount", READ, "computer"),
    ("GET", "/api/browse"): "computer",
    ("PATCH", _F): ("folder", FULL),
    ("DELETE", _F): ("folder", FULL),
    ("GET", "/api/chats"): "user",
    ("POST", "/api/chats"): "user",
    ("POST", "/api/chats/import"): "user",
    ("POST", "/api/chats/import/picture"): "user",
    ("POST", "/api/chats/convert"): "user",
    ("GET", _C): ("chat", READ),
    ("PATCH", _C): ("chat", FULL),
    ("DELETE", _C): ("chat", FULL),
    ("GET", f"{_C}/events"): ("chat", READ),
    ("POST", f"{_C}/aside"): ("chat", INTERACT),
    ("POST", f"{_C}/keep"): ("chat", FULL),
    ("GET", f"{_C}/context"): ("chat", READ),
    ("GET", f"{_C}/card"): ("chat", READ),
    ("GET", f"{_C}/size"): ("chat", READ),
    ("GET", f"{_C}/export.{{kind}}"): ("chat", READ),
    ("GET", f"{_C}/export"): ("chat", READ),
    ("POST", f"{_C}/export"): ("chat", READ),
    ("POST", f"{_C}/send"): ("chat", INTERACT),
    ("POST", f"{_C}/suggest-title"): ("chat", FULL),
    ("POST", f"{_C}/compact"): ("chat", FULL),
    ("DELETE", f"{_C}/compact"): ("chat", FULL),
    ("POST", f"{_C}/post-process"): ("chat", FULL),
    ("DELETE", f"{_C}/post-process"): ("chat", FULL),
    ("POST", f"{_C}/stop"): ("chat", INTERACT),
    ("POST", f"{_C}/approve"): ("chat", INTERACT),
    ("POST", f"{_C}/recommend"): ("chat", INTERACT),
    ("POST", f"{_C}/command"): ("chat", INTERACT, "computer"),
    ("PATCH", f"{_C}/queue"): ("chat", INTERACT),
    ("PUT", f"{_C}/plan"): ("chat", INTERACT),
    ("POST", f"{_C}/accept"): ("chat", FULL),
    ("PUT", f"{_C}/goal"): ("chat", INTERACT),
    ("PATCH", f"{_C}/goal"): ("chat", INTERACT),
    ("DELETE", f"{_C}/goal"): ("chat", INTERACT),
    ("GET", f"{_C}/rewrite"): ("chat", READ),
    ("POST", f"{_C}/rewrite"): ("chat", FULL),
    ("PATCH", f"{_C}/rewrite"): ("chat", FULL),
    ("DELETE", f"{_C}/rewrite"): ("chat", FULL),
    ("POST", f"{_C}/rewrite/apply"): ("chat", FULL),
    ("PATCH", _Q): ("queue", INTERACT),
    ("DELETE", _Q): ("queue", INTERACT),
    ("POST", f"{_Q}/send"): ("queue", INTERACT),
    ("PATCH", _M): ("message", INTERACT),
    ("DELETE", _M): ("message", FULL),
    ("PUT", f"{_M}/pin"): ("message", INTERACT),
    ("PUT", f"{_M}/whole"): ("message", INTERACT),
    ("POST", f"{_M}/compact"): ("message", FULL),
    ("PATCH", f"{_M}/compact"): ("message", FULL),
    ("DELETE", f"{_M}/compact"): ("message", FULL),
    ("POST", f"{_M}/plugin"): ("message", INTERACT, "computer"),
    ("POST", f"{_M}/think"): ("message", INTERACT),
    ("POST", f"{_M}/pictures"): ("message", INTERACT),
    ("POST", f"{_M}/extras/{{extra}}/again"): ("message", INTERACT, "computer"),
    ("POST", f"{_M}/extras/{{extra}}/stop"): ("message", INTERACT, "computer"),
    ("PATCH", f"{_M}/extras/{{extra}}"): ("message", INTERACT),
    ("DELETE", f"{_M}/extras/{{extra}}"): ("message", INTERACT),
    ("DELETE", f"{_M}/extras/{{extra}}/pictures/{{name}}"): ("message", FULL),
    ("POST", f"{_M}/summarise"): ("message", INTERACT),
    ("PUT", f"{_M}/form-state"): ("message", INTERACT),
    ("POST", f"{_M}/regenerate"): ("message", INTERACT),
    ("POST", f"{_M}/continue"): ("message", INTERACT),
    ("POST", f"{_M}/undo-continue"): ("message", INTERACT),
    ("POST", f"{_M}/files"): ("message", FULL, "computer"),
    ("GET", "/api/file-changes"): "admin",
    ("DELETE", "/api/file-changes"): "admin",
    ("GET", f"{_C}/pages/{{plugin}}/{{page}}"): ("chat", READ),
    ("PATCH", f"{_C}/pages/{{plugin}}/{{page}}"): ("chat", INTERACT),
    ("POST", f"{_C}/pages/{{plugin}}/{{page}}/press"): ("chat", INTERACT, "computer"),
    ("GET", f"{_W}/pages/{{plugin}}/{{page}}"): ("workspace", READ),
    ("PATCH", f"{_W}/pages/{{plugin}}/{{page}}"): ("workspace", INTERACT),
    ("POST", f"{_W}/pages/{{plugin}}/{{page}}/press"): ("workspace", INTERACT, "computer"),
    ("GET", f"{_C}/pictures"): ("chat", READ),
    ("GET", f"{_W}/pictures"): "user",
    ("GET", f"{_C}/made"): ("chat", READ),
    ("GET", f"{_W}/made"): "user",  # Only of the chats they see.
    ("POST", "/api/made/move"): "computer",  # Only among their own.
    ("POST", "/api/made/pause"): "computer",
    ("GET", f"{_C}/project"): ("chat", READ),
    ("POST", f"{_C}/project"): ("chat", FULL, "computer"),
    ("POST", f"{_M}/activate"): ("message", INTERACT),
    ("POST", f"{_M}/branch"): ("message", FULL),
    ("GET", "/api/search"): "user",
    ("POST", "/api/attachments"): "user",
    ("DELETE", "/api/attachments/{name}"): "user",
    ("GET", "/api/library/disk/{name}"): "admin",
    ("GET", f"{_C}/files"): ("chat", FULL),
    ("GET", "/api/compress"): "admin",
    ("POST", "/api/compress"): "admin",
    ("DELETE", "/api/compress"): "admin",
    ("GET", "/api/media/{name}/file"): "user",
    (
        "POST",
        "/api/media/{name}/compress",
    ): "user",  # The second only for what is all their own, see compress.is_theirs.
    ("GET", "/api/media/{name}/small"): "user",  # As the next.
    ("GET", "/api/media/{name}"): "user",  # And only what they may see, see pictures_for.
    ("GET", "/api/local-image"): "computer",
    ("GET", "/api/servers"): "user",
    ("POST", "/api/servers"): "admin",
    ("GET", "/api/servers/import"): "admin",
    ("POST", "/api/servers/import"): "admin",
    ("PUT", "/api/servers/{name}"): "admin",
    ("PATCH", "/api/servers/{name}"): "admin",
    ("DELETE", "/api/servers/{name}"): "admin",
    ("POST", "/api/servers/{name}/restart"): "admin",
    ("PUT", "/api/permissions"): "admin",
    ("GET", "/api/monitor/events"): "admin",
    ("GET", "/api/texts"): "admin",
    ("GET", "/api/texts/{source}/desk"): "admin",
    ("POST", "/api/texts/{source}/improve"): "admin",
    ("POST", "/api/texts/{source}/desk"): "admin",
    ("GET", "/api/texts/{source}"): "admin",
    ("PUT", "/api/texts/{source}"): "admin",
    ("POST", "/api/texts/{source}"): "admin",
    ("GET", "/api/plugins"): "user",
    ("POST", "/api/plugins/reload"): "admin",
    ("PATCH", "/api/plugins/{id}"): "admin",
    ("GET", "/api/plugins/{id}/ui/{file}"): "user",
    ("GET", f"{_M}/panels"): ("message", READ),
    ("PATCH", f"{_M}/panels/{{panel}}"): ("message", INTERACT),
    ("POST", f"{_M}/panels/{{panel}}/press"): ("message", INTERACT, "computer"),
    ("GET", "/api/plugins/{id}/choices"): "admin",
    ("POST", "/api/plugins/{id}/read"): "admin",
    ("GET", f"{_M}/progress"): ("message", READ),
    **dict.fromkeys(
        (
            ("GET", "/api/library"),
            ("POST", "/api/library"),
            ("GET", "/api/library/names"),
            ("GET", "/api/library/pictures"),
            ("GET", "/api/library/search"),
            ("GET", "/api/library/uses"),
            ("GET", "/api/library/unused"),
            ("GET", "/api/library/disk"),
            ("POST", "/api/library/disk"),
            ("POST", "/api/library/remove"),
            ("POST", "/api/library/folders"),
            ("PATCH", "/api/library/folders"),
            ("DELETE", "/api/library/folders"),
            ("PUT", "/api/library/knowledge"),
            ("POST", "/api/library/knowledge/suggest"),
            ("PUT", "/api/library/order"),
            ("POST", "/api/library/move"),
            ("POST", "/api/library/copy"),
            ("GET", "/api/library/describing"),
            ("POST", "/api/library/{id}/describe"),
            ("GET", "/api/library/{id}"),
            ("PATCH", "/api/library/{id}"),
            ("DELETE", "/api/library/{id}"),
            ("POST", "/api/library/{id}/attach"),
            ("GET", "/api/library/{id}/file"),
        ),
        "library",
    ),
}


# --- the users themselves -------------------------------------------------


def _name(value: Any) -> str:
    name = " ".join(value.split()) if isinstance(value, str) else ""
    if not 1 <= len(name) <= 60:
        raise Invalid("A name needs 1 to 60 characters")
    return name


def _user(c: Conn, id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM users WHERE id = ?", (id,)).fetchone()
    if not row:
        raise NotFound("There is no such user")
    return dict(row)


def told_name(c: Conn, id: str) -> str:
    """What the model is told about whom it talks to. Nothing unless they want that, and never both names."""
    row = c.execute("SELECT name, nickname, tell_name FROM users WHERE id = ?", (id,)).fetchone()
    if not row or not row["tell_name"]:
        return ""
    return f"The user's nickname is {row['nickname']}." if row["nickname"] else f"The user's name is {row['name']}."


def _free_name(c: Conn, name: Any, but: str = "") -> str:
    name = _name(name)
    if c.execute("SELECT 1 FROM users WHERE name = ? AND id != ?", (name, but)).fetchone():
        raise Invalid("There is a user with this name already")
    return name


def _free_email(c: Conn, email: Any, but: str = "") -> str:
    email = email.strip() if isinstance(email, str) else ""
    if len(email) > 200 or not re.fullmatch(r"[^\s@]+@[^\s@]+", email):
        raise Invalid(
            "Give an email address, such as sam@example.com. It is only used to sign in here, and nothing is sent to it."
        )
    if c.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, but)).fetchone():
        raise Invalid("There is a user with this email already")
    return email


def add(c: Conn, name: Any, email: Any, password: str, computer: bool) -> str:
    id = store.new_id()
    c.execute(
        "INSERT INTO users(id, name, email, password, computer, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (id, _free_name(c, name), _free_email(c, email), password, int(computer), store.now()),
    )
    c.execute(
        "INSERT INTO workspaces(id, name, position, created_at, user_id) VALUES (?, 'Home', (SELECT max(position) + 1 FROM workspaces), ?, ?)",
        (store.new_id(), store.now(), id),
    )
    return id


def _keeps_admin(c: Conn, id: str) -> None:
    """Somebody must be left who can run the app."""
    if (
        _user(c, id)["admin"]
        and not c.execute("SELECT 1 FROM users WHERE admin AND NOT off AND id != ?", (id,)).fetchone()
    ):
        raise Invalid("This is the last administrator. Make somebody else one first.")


def remove(c: Conn, id: str, to: str = FIRST) -> None:
    """No chat is lost: the workspaces go to whoever removes the user."""
    user = _user(c, id)
    if id == FIRST:
        raise Invalid("The first user cannot be removed, only switched off")
    if id == to:
        raise Invalid("Another administrator has to remove you")
    _keeps_admin(c, id)
    library.give_up(
        c,
        id,
        c.execute("SELECT id FROM workspaces WHERE user_id = ? ORDER BY position, created_at", (id,)).fetchone()["id"],
    )
    c.execute(
        "UPDATE workspaces SET user_id = ?, password = NULL, name = name || ' (' || ? || ')' WHERE user_id = ?",
        (to, user["name"], id),
    )
    for table, column in (
        ("shares", "user_id"),
        ("sessions", "user_id"),
        ("links", "user_id"),
        ("looks", "user_id"),
        ("user_settings", "user_id"),
        ("invites", "user_id"),
        ("invites", "by_id"),
        ("users", "id"),
    ):
        c.execute(f"DELETE FROM {table} WHERE {column} = ?", (id,))
    c.execute(
        "DELETE FROM shares WHERE user_id = ? AND kind = 'workspace' AND target IN (SELECT id FROM workspaces WHERE user_id = ?)",
        (to, to),
    )


def looks_at(c: Conn, id: str) -> list[dict[str, Any]]:
    """When an administrator looked at CalHarness as this user. One that was never ended was over when its time was up."""
    return [
        {
            "by": r["by_name"],
            "started_at": r["started_at"],
            "ended_at": r["ended_at"] or (over if (over := r["started_at"] + LOOK_LIMIT) < store.now() else None),
        }
        for r in c.execute("SELECT * FROM looks WHERE user_id = ? ORDER BY started_at DESC LIMIT 50", (id,))
    ]


def usage(c: Conn) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """What each user has, by whose workspace it is in. A picture in two places counts once for each user."""
    rows = [dict(r) for r in c.execute("SELECT * FROM users ORDER BY created_at")]
    used = {
        r["id"]: {"workspaces": 0, "chats": 0, "messages": 0, "files": 0, "sessions": [], "looks": looks_at(c, r["id"])}
        for r in rows
    }
    sizes = {r["id"]: {"text": {"chats": 0, "library": 0}, "names": set()} for r in rows}
    for r in c.execute("SELECT user_id, count(*) AS n FROM workspaces GROUP BY user_id"):
        used[r["user_id"]]["workspaces"] = r["n"]
    for r in c.execute(
        "SELECT w.user_id, count(*) AS n FROM chats c JOIN workspaces w ON w.id = c.workspace_id GROUP BY w.user_id"
    ):
        used[r["user_id"]]["chats"] = r["n"]
    whose = "FROM messages m JOIN chats c ON c.id = m.chat_id JOIN workspaces w ON w.id = c.workspace_id"
    text = "m.parts || coalesce(m.undo, '') || coalesce(m.extras, '')"
    for r in c.execute(
        f"SELECT w.user_id, count(*) AS n, sum(length(CAST({text} AS BLOB))) AS size {whose} GROUP BY w.user_id"
    ):
        used[r["user_id"]]["messages"], sizes[r["user_id"]]["text"]["chats"] = r["n"], r["size"]
    for r in c.execute(f"SELECT w.user_id, {text} AS text {whose} WHERE text LIKE '%/api/media/%'"):
        sizes[r["user_id"]]["names"] |= media.names_in(r["text"])
    shelf = "FROM library_items i JOIN (SELECT id, user_id FROM workspaces UNION ALL SELECT 'all:' || id, id FROM users) w ON w.id = i.workspace_id"
    for r in c.execute(f"SELECT w.user_id, count(*) AS n {shelf} GROUP BY w.user_id"):
        used[r["user_id"]]["files"] = r["n"]
    for r in c.execute(f"SELECT w.user_id, v.media, v.size {shelf} JOIN library_versions v ON v.item_id = i.id"):
        if r["media"]:
            sizes[r["user_id"]]["names"].add(r["media"])
        else:
            sizes[r["user_id"]]["text"]["library"] += r["size"]
    for r in c.execute("SELECT * FROM sessions ORDER BY used_at DESC"):
        if r["user_id"] in used:
            used[r["user_id"]]["sessions"].append(
                {
                    "id": r["key"][:SHORT],
                    "browser": r["browser"],
                    "created_at": r["created_at"],
                    "used_at": r["used_at"],
                }
            )
    return rows, used, sizes


def _sizes(folder: Path) -> tuple[int, dict[str, int]]:
    try:
        with os.scandir(folder) as files:
            each = {media.name_in(Path(f.name)): f.stat().st_size for f in files if f.is_file()}
    except OSError:
        each = {}
    return sum(each.values()), each


def shares_of(c: Conn, kind: str, target: str) -> list[dict[str, Any]]:
    """Every other user, and what they were given here."""
    workspace = (
        target
        if kind == "workspace"
        else c.execute(f"SELECT workspace_id FROM {kind}s WHERE id = ?", (target,)).fetchone()["workspace_id"]
    )
    owner = c.execute("SELECT user_id FROM workspaces WHERE id = ?", (workspace,)).fetchone()["user_id"]
    given = {
        r["user_id"]: r["level"]
        for r in c.execute("SELECT * FROM shares WHERE kind = ? AND target = ?", (kind, target))
    }
    return [
        {"id": r["id"], "name": r["name"], "level": given.get(r["id"])}
        for r in c.execute("SELECT id, name FROM users ORDER BY created_at")
        if r["id"] != owner
    ]


def share(c: Conn, kind: str, target: str, user: Any, level: Any) -> None:
    if user not in {u["id"] for u in shares_of(c, kind, target)}:
        raise NotFound("There is no such user")
    if level is None:
        c.execute("DELETE FROM shares WHERE kind = ? AND target = ? AND user_id = ?", (kind, target, user))
    elif level in ("read", "interact", "full"):
        c.execute(
            "INSERT OR REPLACE INTO shares(kind, target, user_id, level) VALUES (?, ?, ?, ?)",
            (kind, target, user, level),
        )
    else:
        raise Invalid("A level is read, interact or full")


LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # Without those that look alike.
TICKET = 30  # Seconds the browser has to open.


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Users:
    """Knows who is there, and checks each request."""

    def __init__(self, db, body_of, port: int, folders: dict[str, Path] | None = None, auto: str | None = None):
        self.db, self.body_of, self.folders = (
            db,
            body_of,
            folders or {},
        )  # Where the pictures and the Library are, to say how large they are.
        self.cookie = f"calharness_{port}"  # Cookies do not tell ports apart.
        self.rows: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, str] = {}
        self.locked: set[str] = set()  # The sessions that are locked. Their requests are those of nobody.
        self.looks: dict[
            str, dict[str, Any]
        ] = {}  # By session: as whom its administrator looks around. Gone after a restart.
        self.used: dict[str, int] = {}  # When each session was last used, as it is in the database.
        self.unlocked: dict[str, dict[str, float]] = {}
        self.presence: dict[str, Presence] = {}
        self.tries = Tries()
        self.fresh = True  # See new_here.
        self.auto = auto  # Whom the page that opens at the start is signed in as: 1 is the first user, 2 the second, or an id, email or name. None: nobody. Empty: the first user.
        self.ticket = ("", 0.0)  # Its hash, and until when it counts.
        self.code = "-".join(
            "".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3)
        )  # For the first account. Whoever starts CalHarness is told it, see running.py.

    async def load(self) -> None:
        def read(c: Conn):
            c.execute("DELETE FROM sessions WHERE created_at < ?", (store.now() - SESSION_DAYS * 86_400_000,))
            return {r["id"]: dict(r) for r in c.execute("SELECT * FROM users ORDER BY created_at")}, [
                dict(r) for r in c.execute("SELECT * FROM sessions")
            ]

        self.rows, sessions = await self.db.run(read)
        self.sessions, self.used = (
            {r["key"]: r["user_id"] for r in sessions},
            {r["key"]: r["used_at"] for r in sessions},
        )
        self.locked = {r["key"] for r in sessions if r["locked_at"]}
        self.fresh = self.fresh and self.unclaimed

    async def new_here(self) -> bool:
        """Nothing was set or written yet, so the page starts with the welcome."""
        if self.fresh:
            self.fresh = await self.db.run(
                lambda c: (
                    not c.execute(
                        "SELECT 1 FROM settings WHERE key NOT IN ('library_filled', 'library_made', 'library_facts', 'library_described', 'cut_off_marked') AND key NOT LIKE 'server_known:%' UNION ALL SELECT 1 FROM user_settings UNION ALL SELECT 1 FROM chats LIMIT 1"
                    ).fetchone()
                )
            )
        return self.fresh

    @property
    def unclaimed(self) -> bool:
        """Nobody can sign in yet."""
        return len(self.rows) == 1 and not self.rows[FIRST]["password"]

    def auto_user(self) -> dict[str, Any] | None:
        """Whom the start may sign in: not without a password, not when switched off, and not when they do not allow it."""
        row = self.auto_named()
        return row if row and row["password"] and not row["off"] and row["auto_login"] else None

    def auto_named(self) -> dict[str, Any] | None:
        if self.auto is None:
            return None
        if self.auto.isdecimal() and len(self.auto) < 6:
            return next(
                iter([*self.rows.values()][max(int(self.auto), 1) - 1 :]), None
            )  # They are in the order they were added. 0 is the first one too.
        return self.rows.get(self.auto) or self._called(self.auto) if self.auto else self.rows[FIRST]

    def _called(self, login: str) -> dict[str, Any] | None:
        """By the email, or else the name."""
        login = login.strip().lower()[:200]
        return next((r for r in self.rows.values() if login and (r["email"] or "").lower() == login), None) or next(
            (r for r in self.rows.values() if login and r["name"].lower() == login), None
        )

    def who(self, id: str | None, key: str = "") -> Who | None:
        row = self.rows.get(id or "")
        return (
            Who(
                row["id"],
                row["name"],
                bool(row["admin"]),
                bool(row["admin"] or row["computer"]),
                key,
                self.unlocked.setdefault(key, {}),
                self.presence.setdefault(key, Presence()),
            )
            if row
            else None
        )

    def _key_of(self, request: Request) -> str:
        return _key(request.cookies.get(self.cookie, ""))

    def of_request(self, request: Request) -> Who | None:
        key = self._key_of(request)
        if key in self.locked:
            return None
        if key in self.sessions and (look := self._look(key)):
            row = self.rows[look["user"]]
            return Who(
                row["id"], row["name"], False, False, key, {}, looking=look["by"]
            )  # No rights over the app, and what has a password stays closed.
        return self.who(self.sessions.get(key), key)

    def _look(self, key: str) -> dict[str, Any] | None:
        look = self.looks.get(key)
        by = self.rows.get(self.sessions.get(key, ""))
        return (
            look if look and look["until"] > store.now() and look["user"] in self.rows and by and by["admin"] else None
        )

    def still(self, who: Who | None) -> bool:
        """Whether a page that has been open for a while may go on."""
        if who and who.key in self.locked:
            return False
        if who and who.looking:
            return who.key in self.sessions and bool(look := self._look(who.key)) and look["user"] == who.id
        return who is not None and who.id in self.rows and self.sessions.get(who.key) == who.id

    # --- each request ---

    def guard(self, routes: Iterable[Route]) -> list[Route]:
        out = []
        for route in routes:
            methods = set(route.methods or ()) - {"HEAD"}
            if missing := [m for m in methods if (m, route.path) not in RULES]:
                raise RuntimeError(f"server/users.py does not say who may use {', '.join(missing)} {route.path}")
            out.append(Route(route.path, self._checked(route.path, route.endpoint), methods=sorted(methods)))
        return out

    def _checked(self, path: str, endpoint):
        async def handle(request: Request) -> Response:
            await self.check(request, RULES[request.method if request.method != "HEAD" else "GET", path])
            return await endpoint(request)

        return handle

    async def check(self, request: Request, rule: Any) -> None:
        if rule == "open":
            return
        who = current()
        if who is None:
            raise SignIn
        if who.looking:
            if request.method not in ("GET", "HEAD") and rule != "looking":
                raise Forbidden("You are looking at CalHarness as somebody else, so nothing can be changed.")
        elif rule == "looking":
            raise Forbidden("You are here as yourself.")
        elif who.key and store.now() - self.used.get(who.key, 0) > USED_EVERY:
            self.used[who.key] = store.now()
            await self.db.run(self._note_use, who)
        if chat := request.query_params.get("chat"):  # Some routes answer for a chat that is named there.
            await self.db.run(lambda c: Access(c, who).need("chat", chat, READ))
        if rule in ("user", "looking"):
            return
        if rule in ("admin", "computer"):
            if not getattr(who, rule):
                raise Forbidden(
                    "Only the person who runs CalHarness can do this."
                    if rule == "admin"
                    else "You may not use the files and programs of this computer. The person who runs CalHarness can allow it."
                )
            return
        if rule == "library":
            request.state.shelf = await self.db.run(
                self._shelf, who, request.path_params.get("id"), request.query_params.get("workspace")
            )
            return
        kind, level, *more = rule
        if more and not who.computer:
            raise Forbidden(
                "You may not use the programs of this computer. The person who runs CalHarness can allow it."
            )
        kind = kind or request.path_params["kind"]
        if kind not in (*KINDS, "message", "queue", "mount"):
            raise NotFound("Not found")
        await self.db.run(
            lambda c: Access(c, who).need(
                kind, request.path_params["id"], READ if level == "locked" else level, level == "locked"
            )
        )

    @staticmethod
    def _note_use(c: Conn, who: Who) -> None:
        c.execute("UPDATE sessions SET used_at = ? WHERE key = ?", (store.now(), who.key))
        c.execute("UPDATE users SET seen_at = ? WHERE id = ?", (store.now(), who.id))

    @staticmethod
    def _shelf(c: Conn, who: Who, item: str | None, workspace: str | None) -> str:
        """The Library a request is about. Nobody learns whether there is something in that of someone else."""
        access, given = Access(c, who), workspace
        if item is not None:
            row = c.execute("SELECT workspace_id FROM library_items WHERE id = ?", (item,)).fetchone()
            workspace = row["workspace_id"] if row else ""
            if access.workspace(workspace) != OWN:
                raise NotFound(f"There is nothing called {item} in the Library")
            if (
                workspace.startswith("all:")
                and access.workspace(given or "") == OWN
                and not access.locked(given)
                and access.workspaces.get(given, {}).get("shared_library")
            ):
                workspace = given  # So that it can be moved into this one.
        workspace = workspace or access.home()
        access.need("workspace", workspace, OWN)
        return workspace

    # --- routes ---

    def _shown(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "admin": bool(row["admin"]),
            "computer": bool(row["admin"] or row["computer"]),
            "has_password": bool(row["password"]),
        }

    def _whole(self, row: dict[str, Any]) -> dict[str, Any]:
        """The email is for the user and for whoever runs the app."""
        who = current()
        return {**self._shown(row), "email": row["email"] if who and (who.admin or who.id == row["id"]) else None}

    async def me(self, request: Request) -> Response:
        who, key = current(), self._key_of(request)
        locked = self.rows.get(self.sessions.get(key, "")) if key in self.locked else None
        # Who uses this computer is nobody's business before they signed in.
        return JSONResponse(
            {
                "user": {
                    **self._whole(self.rows[who.id]),
                    "auto_login": bool(self.rows[who.id]["auto_login"]),
                    "nickname": self.rows[who.id]["nickname"] or "",
                    "tell_name": bool(self.rows[who.id]["tell_name"]),
                }
                if who
                else None,
                "locked": {"name": locked["name"]} if locked else None,
                "looking": {"by": who.looking, "until": self.looks[who.key]["until"]} if who and who.looking else None,
                "title": await self.db.run(store.title, who is not None),
                "setup": self.unclaimed,
                "new": await self.new_here(),
                "register": not self.unclaimed
                and await self.db.run(lambda c: store.get_settings(c)["registration"] is True),
                "waiting": [] if locked else self._waiting(request),
            }
        )

    async def setup(self, request: Request) -> Response:
        """The first account. The code shows that it is made by whoever runs CalHarness."""
        body = await self.body_of(request)
        if not self.unclaimed:
            raise Forbidden("CalHarness is set up already.")
        self.tries.check("setup")
        right = hmac.compare_digest(
            re.sub(r"[^A-Z0-9]", "", str(body.get("code") or "").upper()).encode(), self.code.replace("-", "").encode()
        )
        self.tries.note("setup", right)
        if not right:
            raise Forbidden(
                'This is not the code, which is another one after each start. "calharness serve" shows it, also while CalHarness runs.'
            )
        password = await asyncio.to_thread(hashed, body.get("password"), ACCOUNT)

        def work(c: Conn) -> None:
            c.execute(
                "UPDATE users SET name = ?, email = ?, password = ? WHERE id = ?",
                (_free_name(c, body.get("name"), FIRST), _free_email(c, body.get("email"), FIRST), password, FIRST),
            )
            store.put_value(c, "set_up", True)

        await self.db.run(work)
        await self.load()
        return await self._open_session(request, FIRST, JSONResponse({"ok": True}, status_code=201))

    async def _open_session(self, request: Request, id: str, response: Response) -> Response:
        token, now, browser = secrets.token_urlsafe(32), store.now(), browser_of(request.headers.get("user-agent", ""))
        await self.db.run(
            lambda c: (
                c.execute(
                    "INSERT INTO sessions(key, user_id, created_at, browser, used_at) VALUES (?, ?, ?, ?, ?)",
                    (_key(token), id, now, browser, now),
                )
                and None
            )
        )
        await self.db.run(lambda c: c.execute("UPDATE users SET seen_at = ? WHERE id = ?", (now, id)) and None)
        self.sessions[_key(token)], self.used[_key(token)] = id, now
        if self._parked(request, id):  # Signed in anew, so the one that waited is not needed any more.
            await self._end([_key(request.cookies[f"{self.cookie}_{id}"])])
            response.delete_cookie(f"{self.cookie}_{id}", path="/")
        self._give(response, self.cookie, token)
        return response

    @staticmethod
    def _give(response: Response, name: str, token: str) -> None:
        response.set_cookie(name, token, max_age=SESSION_DAYS * 86_400, httponly=True, samesite="strict", path="/")

    async def _end(self, keys: list[str]) -> None:
        await self.db.run(lambda c: c.executemany("DELETE FROM sessions WHERE key = ?", [(k,) for k in keys]) and None)
        for key in keys:
            await self._end_look(key)
            self.locked.discard(key)
            for kept in (self.sessions, self.used, self.unlocked, self.presence):
                kept.pop(key, None)

    # Someone can stay signed in while another user has this browser. Their session then waits in a cookie of its own.

    def _parked(self, request: Request, id: str) -> bool:
        token = request.cookies.get(f"{self.cookie}_{id}")
        return bool(token) and self.sessions.get(_key(token)) == id

    def _waiting(self, request: Request) -> list[dict[str, Any]]:
        return [
            {"id": r["id"], "name": r["name"], "login": r["email"] or r["name"]}
            for r in self.rows.values()
            if self._parked(request, r["id"])
        ]

    async def park(self, request: Request) -> Response:
        who, response = current(), JSONResponse({"ok": True})
        self.unlocked.pop(who.key, None)  # Workspaces with a password ask for it again.
        self.presence.pop(who.key, None)
        self._give(response, f"{self.cookie}_{who.id}", request.cookies[self.cookie])
        response.delete_cookie(self.cookie, path="/")
        return response

    async def resume(self, request: Request) -> Response:
        id = str((await self.body_of(request)).get("user") or "")
        if self._key_of(request) in self.locked or not self._parked(request, id):
            raise Forbidden("Sign in again, with the password.")
        response = JSONResponse({"ok": True})
        if (who := current()) and who.key:
            await self._end([who.key])
        self._give(response, self.cookie, request.cookies[f"{self.cookie}_{id}"])
        response.delete_cookie(f"{self.cookie}_{id}", path="/")
        return response

    async def signed_in(self, request: Request) -> Response:
        """Where a user is signed in. The part of the hash that names a session opens nothing."""
        who = current()
        if request.method == "DELETE":
            id = request.path_params["id"]
            await self._end(
                [
                    k
                    for k, user in self.sessions.items()
                    if user == who.id and k != who.key and (id == "others" or k[:SHORT] == id)
                ]
            )
        rows = await self.db.run(
            lambda c: [
                dict(r) for r in c.execute("SELECT * FROM sessions WHERE user_id = ? ORDER BY used_at DESC", (who.id,))
            ]
        )
        return JSONResponse(
            {
                "sessions": [
                    {
                        "id": r["key"][:SHORT],
                        "browser": r["browser"],
                        "created_at": r["created_at"],
                        "used_at": self.used.get(r["key"], r["used_at"]),
                        "here": r["key"] == who.key,
                    }
                    for r in rows
                ],
                "looks": await self.db.run(
                    lambda c: looks_at(c, who.id) if store.get_settings(c)["show_looks"] else []
                ),
            }
        )

    async def _verify(self, what: str, password: Any, kept: str | None) -> None:
        self.tries.check(what)
        right = await asyncio.to_thread(matches, password, kept)
        self.tries.note(what, right)
        if not right:
            raise Forbidden("This is not the password.")

    async def _renew(self, table: str, id: str, password: Any, kept: str | None) -> str | None:
        """A password from before bcrypt is kept as bcrypt from now on."""
        if not is_old(kept) or not isinstance(password, str) or len(_bytes(password)) > 72:
            return kept
        new = await asyncio.to_thread(hashed, password)
        await self.db.run(
            lambda c: (
                c.execute(f"UPDATE {table} SET password = ? WHERE id = ? AND password = ?", (new, id, kept)) and None
            )
        )
        return new

    async def sign_in(self, request: Request) -> Response:
        """With the email, or the name. The answer never tells whether there is such a user."""
        body = await self.body_of(request)
        login = str(body.get("login") or "").strip().lower()[:200]
        row = self._called(login)
        what = f"user {row['id'] if row else login}"
        self.tries.check(what)
        right = (
            await asyncio.to_thread(
                matches, body.get("password"), row["password"] if row and row["password"] else NOBODY
            )
            and row is not None
            and bool(row["password"])
        )
        self.tries.note(what, right)
        if not right:
            raise Forbidden("The email or the password is not right.")
        if row["off"]:
            raise Forbidden("This account is switched off. Whoever runs CalHarness can switch it on again.")
        row["password"] = await self._renew("users", row["id"], body.get("password"), row["password"])
        return await self._open_session(request, row["id"], JSONResponse({"ok": True}))

    def new_ticket(self) -> str:
        """For the one browser that is opened at the start. Only its hash is kept, and only here."""
        token = secrets.token_urlsafe(32)
        self.ticket = (_key(token), time.monotonic() + TICKET)
        return token

    async def use_ticket(self, request: Request) -> Response:
        token = str((await self.body_of(request)).get("ticket") or "")
        kept, until = self.ticket
        row = self.auto_user()
        if (
            self._key_of(request) in self.locked
            or not kept
            or not row
            or time.monotonic() > until
            or not hmac.compare_digest(_key(token), kept)
        ):
            raise Forbidden("Sign in with your password.")
        self.ticket = ("", 0.0)
        return await self._open_session(request, row["id"], JSONResponse({"ok": True}))

    async def sign_out(self, request: Request) -> Response:
        if (key := self._key_of(request)) not in self.sessions:
            raise SignIn
        if (who := current()) and who.looking:
            raise Forbidden("You are looking at CalHarness as somebody else, so nothing can be changed.")
        await self._end([key])
        response = JSONResponse({"ok": True})
        response.delete_cookie(self.cookie, path="/")
        return response

    async def _set_lock(self, key: str, at: int | None) -> None:
        await self.db.run(lambda c: c.execute("UPDATE sessions SET locked_at = ? WHERE key = ?", (at, key)) and None)
        (self.locked.add if at else self.locked.discard)(key)

    async def lock_session(self, _: Request) -> Response:
        """Closes CalHarness in this browser until the password is given. What runs goes on, and other browsers stay open."""
        who = current()
        if not self.rows[who.id]["password"]:
            raise Invalid("Set a password under “Your account” first. There would be nothing to unlock it with.")
        await self._set_lock(who.key, store.now())
        return JSONResponse({"ok": True})

    async def unlock_session(self, request: Request) -> Response:
        key, body = self._key_of(request), await self.body_of(request)
        if key in self.locked:  # Else another tab was first.
            row = self.rows[self.sessions[key]]
            await self._verify(f"user {row['id']}", body.get("password"), row["password"])
            await self._set_lock(key, None)
        elif key not in self.sessions:
            raise SignIn
        return JSONResponse({"ok": True})

    async def list(self, request: Request) -> Response:
        return JSONResponse({"users": [self._whole(r) for r in self.rows.values()]})

    async def add(self, request: Request) -> Response:
        body = await self.body_of(request)
        password = await asyncio.to_thread(hashed, body.get("password"), ACCOUNT)
        id = await self.db.run(add, body.get("name"), body.get("email"), password, body.get("computer") is True)
        await self.load()
        return JSONResponse({"id": id, "users": [self._whole(r) for r in self.rows.values()]}, status_code=201)

    async def change(self, request: Request) -> Response:
        body, id, who = await self.body_of(request), request.path_params["id"], current()
        if id != who.id and not who.admin:
            raise Forbidden("Only the person who runs CalHarness can change another user.")
        row = self.rows.get(id)
        if not row:
            raise NotFound("There is no such user")
        if "computer" in body and not who.admin:
            raise Forbidden("Only the person who runs CalHarness can allow this.")
        if body.keys() & {"admin", "off"} and not who.admin:
            raise Forbidden("Only an administrator can do this.")
        if "auto_login" in body and id != who.id:
            raise Forbidden("Only this user can change that, signed in as themself.")
        if body.keys() & {"nickname", "tell_name"} and id != who.id:
            raise Forbidden("Only this user can say what the model is told about them.")
        if body.get("off") is True and id == who.id:
            raise Invalid("You cannot switch off yourself")
        fields: dict[str, Any] = {}
        if "nickname" in body:
            if not isinstance(body["nickname"], str) or len(nickname := " ".join(body["nickname"].split())) > 60:
                raise Invalid("A nickname is text of up to 60 characters")
            fields["nickname"] = nickname or None
        if "password" in body:
            if id == who.id:
                await self._verify(f"user {id}", body.get("current"), row["password"])
            fields["password"] = await asyncio.to_thread(hashed, body["password"], ACCOUNT)
        for key in ("computer", "admin", "off", "auto_login", "tell_name"):
            if key in body:
                fields[key] = int(body[key] is True)

        def work(c: Conn) -> None:
            if "name" in body:
                fields["name"] = _free_name(c, body["name"], id)
            if "email" in body:
                fields["email"] = _free_email(c, body["email"], id)
            if fields.get("admin") == 0 or fields.get("off"):
                _keeps_admin(c, id)
            for key, value in fields.items():
                c.execute(f"UPDATE users SET {key} = ? WHERE id = ?", (value, id))
            if "password" in fields:  # Whoever is signed in with the old one is not any more.
                c.execute("DELETE FROM sessions WHERE user_id = ? AND key != ?", (id, who.key))
                c.execute("DELETE FROM invites WHERE user_id = ?", (id,))
            if fields.get("off"):
                c.execute("DELETE FROM sessions WHERE user_id = ?", (id,))

        await self.db.run(work)
        await self.load()
        return await self.list(request)

    async def remove(self, request: Request) -> Response:
        await self.db.run(remove, request.path_params["id"], current().id)
        await self.load()
        return await self.list(request)

    # --- the admin center ---

    async def overview(self, request: Request) -> Response:
        """Everything about the users that an administrator needs, but nothing of what they write."""
        rows, used, sizes = await self.db.run(usage)
        whole = {name: await asyncio.to_thread(_sizes, self.folders[name]) for name in ("media", "library")}
        media = whole["media"][1]
        users = [
            {
                **self._whole(r),
                "off": bool(r["off"]),
                "first": r["id"] == FIRST,
                "created_at": r["created_at"],
                "seen_at": max((self.used.get(k, 0) for k, u in self.sessions.items() if u == r["id"]), default=0)
                or r["seen_at"],
                **used[r["id"]],
                "storage": {
                    **sizes[r["id"]]["text"],
                    "pictures": sum(media.get(n, 0) for n in sizes[r["id"]]["names"]),
                },
            }
            for r in rows
        ]
        return JSONResponse(
            {
                "users": users,
                "storage": {
                    "database": await asyncio.to_thread(
                        lambda: sum(
                            f.stat().st_size
                            for f in self.db.path.parent.glob(f"{self.db.path.name}*")
                            if f.name in (self.db.path.name, f"{self.db.path.name}-wal")
                        )
                    ),
                    "pictures": whole["media"][0],
                    "library": whole["library"][0],
                },
            }
        )

    async def end_session(self, request: Request) -> Response:
        id, short, who = request.path_params["id"], request.path_params["session"], current()
        await self._end(
            [
                k
                for k, user in self.sessions.items()
                if user == id and k != who.key and (short == "all" or k[:SHORT] == short)
            ]
        )
        return await self.overview(request)

    async def look(self, request: Request) -> Response:
        """CalHarness as somebody else sees it, only to read. It is written down for both."""
        who, id, body = current(), request.path_params["id"], await self.body_of(request)
        if not (row := self.rows.get(id)) or id == who.id:
            raise NotFound("There is no such user")
        if row["admin"]:
            raise Forbidden("Administrators cannot look at CalHarness as each other.")
        await self._verify(f"user {who.id}", body.get("password"), self.rows[who.id]["password"])
        now = store.now()
        log = await self.db.run(
            lambda c: (
                c.execute(
                    "INSERT INTO looks(user_id, by_id, by_name, started_at) VALUES (?, ?, ?, ?)",
                    (id, who.id, who.name, now),
                ).lastrowid
            )
        )
        self.looks[who.key] = {"user": id, "by": who.name, "until": now + LOOK_LIMIT, "log": log}
        return JSONResponse({"ok": True})

    async def end_look(self, request: Request) -> Response:
        await self._end_look(current().key)
        return JSONResponse({"ok": True})

    async def _end_look(self, key: str) -> None:
        if look := self.looks.pop(key, None):
            await self.db.run(
                lambda c: (
                    c.execute(
                        "UPDATE looks SET ended_at = ? WHERE id = ?", (min(store.now(), look["until"]), look["log"])
                    )
                    and None
                )
            )

    async def shares(self, request: Request) -> Response:
        kind, target = request.path_params["kind"], request.path_params["id"]
        if request.method == "PUT":
            body = await self.body_of(request)
            await self.db.run(share, kind, target, body.get("user"), body.get("level"))
        return JSONResponse({"users": await self.db.run(shares_of, kind, target)})

    async def _password_of(self, workspace: str) -> str | None:
        """The hash of what a workspace is locked with, if it is."""
        find = "SELECT password FROM workspaces WHERE id = ?"
        return (await self.db.run(lambda c: c.execute(find, (workspace,)).fetchone()))["password"]

    async def set_lock(self, request: Request) -> Response:
        body, id = await self.body_of(request), request.path_params["id"]
        kept = await self._password_of(id)
        await self._verify(f"workspace {id}", body.get("current"), kept)
        new = await asyncio.to_thread(hashed, body["password"]) if body.get("password") else None
        await self.db.run(lambda c: c.execute("UPDATE workspaces SET password = ? WHERE id = ?", (new, id)) and None)
        for some in self.unlocked.values():
            some.pop(id, None)
        current().unlocked[id] = time.time()
        # Pictures that were kept before there was a password. Those from now on are not.
        return JSONResponse({"ok": True}, headers={"Clear-Site-Data": '"cache"'})

    async def relock(self, request: Request) -> Response:
        """How long the password counts. It also holds for whoever is in it now, from when they gave it."""
        hours = (await self.body_of(request)).get("hours")
        if hours is not None and (type(hours) is not int or not 1 <= hours <= 8760):
            raise Invalid("hours is a whole number from 1 to 8760, or null")
        await self.db.run(
            lambda c: (
                c.execute("UPDATE workspaces SET relock = ? WHERE id = ?", (hours, request.path_params["id"])) and None
            )
        )
        return JSONResponse({"ok": True})

    async def autolock(self, request: Request) -> Response:
        """When it locks by itself. Counted from now, also for whoever is in it already."""
        body, id = await self.body_of(request), request.path_params["id"]
        away, left, closed = body.get("away"), body.get("left"), body.get("closed")
        if away is not None and (type(away) is not int or not 5 <= away <= 1440):
            raise Invalid("away is a whole number of minutes from 5 to 1440, or null")
        if type(left) is not bool or type(closed) is not bool:
            raise Invalid("left and closed are true or false")
        await self.db.run(self._settle, current())
        for there in self.presence.values():
            there.active = there.open = there.inside[id] = time.time()
        await self.db.run(
            lambda c: (
                c.execute(
                    "UPDATE workspaces SET lock_away = ?, lock_left = ?, lock_closed = ? WHERE id = ?",
                    (away, left, closed, id),
                )
                and None
            )
        )
        return JSONResponse({"ok": True})

    @staticmethod
    def _settle(c: Conn, who: Who) -> None:
        """What is locked by now stays so until the password is given, whoever comes back."""
        access = Access(c, who)
        for id in [id for id in who.unlocked if access.locked(id)]:
            who.unlocked.pop(id, None)

    async def here(self, request: Request) -> Response:
        """A window says where it is and whether somebody is there. The answer is what is open for this session."""
        body, who = await self.body_of(request), current()
        window, place = body.get("window"), body.get("workspace")
        if (
            not isinstance(window, str)
            or not 0 < len(window) <= 40
            or not (place is None or isinstance(place, str) and len(place) <= 40)
        ):
            raise Invalid("window is a short name, and workspace an id or null")
        if len(who.presence.windows) >= 200 and window not in who.presence.windows:
            raise Invalid("Too many windows")
        await self.db.run(self._settle, who)
        left = who.presence.hear(window, place, body.get("active") is True, body.get("gone") is True)

        def settle(c: Conn) -> None:
            if (
                left in who.unlocked
                and c.execute("SELECT 1 FROM workspaces WHERE id = ? AND lock_left", (left,)).fetchone()
            ):
                who.unlocked.pop(left, None)  # At once, as there is no page to wait for that is only loaded anew.
            self._settle(c, who)

        await self.db.run(settle)
        return JSONResponse({"open": sorted(who.unlocked)})

    async def drafts(self, request: Request) -> Response:
        """What this user began to write in the chats of a workspace with a password."""
        id, me = request.path_params["id"], current().id
        if request.method == "GET":
            rows = await self.db.run(
                lambda c: [
                    dict(r)
                    for r in c.execute(
                        "SELECT d.chat_id AS chat, d.text, d.files FROM drafts d LEFT JOIN chats c ON c.id = d.chat_id WHERE d.user_id = ? AND coalesce(c.workspace_id, d.workspace_id) = ?",
                        (me, id),
                    )
                ]
            )
            return JSONResponse({"drafts": [{**r, "files": json.loads(r["files"])} for r in rows]})
        body = await self.body_of(request)
        chat, text, files = body.get("chat"), body.get("text"), body.get("files")
        kept = json.dumps(files, ensure_ascii=False)
        if (
            not (chat is None or isinstance(chat, str))
            or not isinstance(text, str)
            or len(text) > 2_000_000
            or not isinstance(files, list)
            or len(kept) > 200_000
        ):
            raise Invalid("A draft has a text and a list of files")

        def save(c: Conn) -> None:
            c.execute(
                "DELETE FROM drafts WHERE user_id = ? AND (chat_id = ? OR ? IS NULL AND chat_id IS NULL AND workspace_id = ?)",
                (me, chat, chat, id),
            )
            if (text or files) and (
                chat is None
                or c.execute("SELECT 1 FROM chats WHERE id = ? AND workspace_id = ?", (chat, id)).fetchone()
            ):
                c.execute(
                    "INSERT INTO drafts(user_id, workspace_id, chat_id, text, files) VALUES (?, ?, ?, ?, ?)",
                    (me, id, chat, text, kept),
                )

        await self.db.run(save)
        return JSONResponse({"ok": True})

    async def place_look(self, request: Request) -> Response:
        """How one workspace looks for whoever asks, or null for as everywhere else."""
        look, key = (await self.body_of(request)).get("look"), (current().id, request.path_params["id"])
        text = json.dumps(look, ensure_ascii=False)
        if look is not None and not isinstance(look, dict) or len(text) > 200_000:
            raise Invalid("look is the appearance settings, or null")
        if look is None:
            await self.db.run(
                lambda c: c.execute("DELETE FROM workspace_looks WHERE user_id = ? AND workspace_id = ?", key) and None
            )
        else:
            await self.db.run(
                lambda c: (
                    c.execute(
                        "INSERT OR REPLACE INTO workspace_looks(user_id, workspace_id, appearance) VALUES (?, ?, ?)",
                        (*key, text),
                    )
                    and None
                )
            )
        return JSONResponse({"ok": True})

    async def unlock(self, request: Request) -> Response:
        body, id = await self.body_of(request), request.path_params["id"]
        kept = await self._password_of(id)
        await self._verify(f"workspace {id}", body.get("password"), kept)
        await self._renew("workspaces", id, body.get("password"), kept)
        current().unlocked[id] = time.time()
        return JSONResponse({"ok": True})

    async def lock(self, request: Request) -> Response:
        current().unlocked.pop(request.path_params["id"], None)
        return JSONResponse({"ok": True})

    async def appearance(self, who: Who, value: Any) -> None:
        text = None if value is None else json.dumps(value, ensure_ascii=False)
        await self.db.run(lambda c: c.execute("UPDATE users SET appearance = ? WHERE id = ?", (text, who.id)) and None)
        self.rows[who.id]["appearance"] = text

    def routes(self) -> list[Route]:
        return [
            Route("/api/me", self.me),
            Route("/api/setup", self.setup, methods=["POST"]),
            Route("/api/session", self.sign_in, methods=["POST"]),
            Route("/api/session", self.sign_out, methods=["DELETE"]),
            Route("/api/session/ticket", self.use_ticket, methods=["POST"]),
            Route("/api/session/lock", self.lock_session, methods=["POST"]),
            Route("/api/session/unlock", self.unlock_session, methods=["POST"]),
            Route("/api/session/park", self.park, methods=["POST"]),
            Route("/api/session/resume", self.resume, methods=["POST"]),
            Route("/api/sessions", self.signed_in),
            Route("/api/sessions/{id}", self.signed_in, methods=["DELETE"]),
            Route("/api/admin", self.overview),
            Route("/api/users/{id}/sessions/{session}", self.end_session, methods=["DELETE"]),
            Route("/api/users/{id}/look", self.look, methods=["POST"]),
            Route("/api/session/look", self.end_look, methods=["DELETE"]),
            Route("/api/users", self.list),
            Route("/api/users", self.add, methods=["POST"]),
            Route("/api/users/{id}", self.change, methods=["PATCH"]),
            Route("/api/users/{id}", self.remove, methods=["DELETE"]),
            Route("/api/shares/{kind}/{id}", self.shares),
            Route("/api/shares/{kind}/{id}", self.shares, methods=["PUT"]),
            Route("/api/workspaces/{id}/password", self.set_lock, methods=["PUT"]),
            Route("/api/workspaces/{id}/relock", self.relock, methods=["PUT"]),
            Route("/api/workspaces/{id}/autolock", self.autolock, methods=["PUT"]),
            Route("/api/session/here", self.here, methods=["POST"]),
            Route("/api/workspaces/{id}/drafts", self.drafts),
            Route("/api/workspaces/{id}/drafts", self.drafts, methods=["PUT"]),
            Route("/api/workspaces/{id}/look", self.place_look, methods=["PUT"]),
            Route("/api/workspaces/{id}/unlock", self.unlock, methods=["POST"]),
            Route("/api/workspaces/{id}/lock", self.lock, methods=["POST"]),
        ]


class SignIn(Exception):
    pass


class WhoIsThere:
    """Finds out whose request it is. Whether they may do it is checked by `Users.check` for each route."""

    def __init__(self, app: ASGIApp, users: Users):
        self.app, self.users = app, users

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        with acting(self.users.of_request(Request(scope))):
            await self.app(scope, receive, send)
        return None
