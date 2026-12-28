"""Links with which somebody makes an account of their own, or gives theirs a new password, so that nobody else ever knows it.

A link has 256 random bits, of which only the hash is kept, so it is shown once. It works once, for 48 hours, and only as long as whoever made it is an
administrator. One that was used, taken back or is over looks the same as one that never was. The key stands behind the # of the address, which no
browser sends, and comes here in the body of a request, so it is in no log.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import store, users
from .store import Conn, Invalid, NotFound

HOURS = 48
MOST = 200  # Open at once.
WAIT = 0.5  # Seconds that a wrong key takes. Nobody guesses 256 bits, and nobody can be kept out by the wrong ones of others.
REGISTERED = 20  # New accounts in an hour, when people can register themselves.
GONE = "This link does not work any more. It was used, taken back, or is older than 48 hours. Ask for a new one."
# Whoever made it can still do so, and whom it is for can still sign in.
OPEN = """SELECT i.*, b.name AS by_name, u.name AS user_name, u.email AS user_email FROM invites i JOIN users b ON b.id = i.by_id AND b.admin AND NOT b.off
    LEFT JOIN users u ON u.id = i.user_id WHERE i.expires_at > ? AND (i.user_id IS NULL OR u.id IS NOT NULL AND NOT u.off)"""


def forget(c: Conn, user: str) -> None:
    """The user is removed, or has a new password."""
    c.execute("DELETE FROM invites WHERE user_id = ?", (user,))


class Invites:
    def __init__(self, people: users.Users):
        self.users, self.db, self.body_of = people, people.db, people.body_of
        self.registered: list[float] = []

    # --- for administrators ---

    async def list(self, request: Request) -> Response:
        def read(c: Conn) -> list[dict[str, Any]]:
            return [dict(r) for r in c.execute(f"{OPEN} ORDER BY i.created_at DESC, i.rowid DESC", (store.now(),))]

        return JSONResponse({"invites": [self._shown(r) for r in await self.db.run(read)]})

    @staticmethod
    def _shown(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": r["id"],
            "user": r["user_id"],
            "name": r["user_name"] or r["name"],
            "email": r["user_email"] or r["email"],
            "admin": bool(r["admin"]),
            "computer": bool(r["admin"] or r["computer"]),
            "by": r["by_name"],
            "expires_at": r["expires_at"],
        }

    async def make(self, request: Request) -> Response:
        body, who, key, id, now = (
            await self.body_of(request),
            users.current(),
            secrets.token_urlsafe(32),
            store.new_id(),
            store.now(),
        )
        user = body.get("user")
        if user is not None and user not in self.users.rows:
            raise NotFound("There is no such user")
        if user == who.id:
            raise Invalid("You change your own password under Your account")
        if any(type(body.get(k, False)) is not bool for k in ("admin", "computer")):
            raise Invalid("admin and computer are true or false")

        def work(c: Conn) -> None:
            c.execute("DELETE FROM invites WHERE expires_at <= ?", (now,))
            name = email = ""
            if user:
                forget(c, user)  # Only the newest counts.
                if self.users.rows[user]["off"]:
                    raise Invalid("This account is switched off. Switch it on first.")
            else:
                name = users._free_name(c, body["name"]) if body.get("name") else ""
                email = users._free_email(c, body["email"]) if body.get("email") else ""
            if c.execute("SELECT count(*) FROM invites").fetchone()[0] >= MOST:
                raise Invalid(f"There are {MOST} open links already. Take some back first.")
            c.execute(
                "INSERT INTO invites(id, key, user_id, name, email, admin, computer, by_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    id,
                    users._key(key),
                    user,
                    name,
                    email,
                    int(not user and body.get("admin") is True),
                    int(not user and body.get("computer") is True),
                    who.id,
                    now,
                    now + HOURS * 3_600_000,
                ),
            )

        await self.db.run(work)
        return JSONResponse({"id": id, "key": key}, status_code=201)

    async def renew(self, request: Request) -> Response:
        """Another key and another 48 hours. The old link is over."""
        key, id, who, now = secrets.token_urlsafe(32), request.path_params["id"], users.current(), store.now()
        if not await self.db.run(
            lambda c: (
                c.execute(
                    "UPDATE invites SET key = ?, by_id = ?, expires_at = ? WHERE id = ?",
                    (users._key(key), who.id, now + HOURS * 3_600_000, id),
                ).rowcount
            )
        ):
            raise NotFound("This link is used or taken back already")
        return JSONResponse({"id": id, "key": key})

    async def take_back(self, request: Request) -> Response:
        await self.db.run(
            lambda c: c.execute("DELETE FROM invites WHERE id = ?", (request.path_params["id"],)) and None
        )
        return await self.list(request)

    # --- for whoever has the link ---

    @staticmethod
    def _open(c: Conn, key: str) -> dict[str, Any] | None:
        row = c.execute(f"{OPEN} AND i.key = ?", (store.now(), key)).fetchone()
        return dict(row) if row else None

    async def _found(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        key = users._key(str(body.get("key") or "")[:100])
        if not (row := await self.db.run(self._open, key)):
            await asyncio.sleep(WAIT)
            raise NotFound(GONE)
        return key, row

    async def look(self, request: Request) -> Response:
        """What the link is for. A POST only so that the key is in no address."""
        _, row = await self._found(await self.body_of(request))
        return JSONResponse(
            {
                "password": bool(row["user_id"]),
                "name": row["user_name"] or row["name"],
                "email": row["user_email"] or row["email"],
                "by": row["by_name"],
                "expires_at": row["expires_at"],
            }
        )

    async def use(self, request: Request) -> Response:
        body = await self.body_of(request)
        key, _ = await self._found(body)
        password = await asyncio.to_thread(users.hashed, body.get("password"), users.ACCOUNT)

        def work(c: Conn) -> tuple[str, bool] | None:
            """In one step, so that two at once do not both get in. If the name or email is taken, the link still works."""
            if not (row := self._open(c, key)):
                return None
            c.execute("DELETE FROM invites WHERE key = ?", (key,))
            if row["user_id"]:
                forget(c, row["user_id"])
                c.execute("UPDATE users SET password = ? WHERE id = ?", (password, row["user_id"]))
                return row["user_id"], False
            id = users.add(c, body.get("name"), body.get("email"), password, bool(row["computer"]))
            c.execute("UPDATE users SET admin = ? WHERE id = ?", (row["admin"], id))
            return id, True

        if not (done := await self.db.run(work)):
            raise NotFound(GONE)
        id, new = done
        if not new:  # Whoever is signed in with the old password is not any more.
            await self.users._end([k for k, user in self.users.sessions.items() if user == id])
            self.users.tries.note(f"user {id}", True)
        return await self._enter(request, id)

    async def register(self, request: Request) -> Response:
        """An ordinary account, as long as an administrator lets people make their own."""
        body = await self.body_of(request)
        if self.users.unclaimed or not await self.db.run(self.may_register):
            raise users.Forbidden("Nobody can register here. Ask whoever runs CalHarness for a link.")
        now = time.monotonic()
        self.registered = [t for t in self.registered if now - t < 3600]
        if len(self.registered) >= REGISTERED:
            raise users.Forbidden("Many accounts were made in the last hour. Try again later.")
        self.registered.append(now)  # Before the first wait, so that many at once count too.
        try:
            password = await asyncio.to_thread(users.hashed, body.get("password"), users.ACCOUNT)
            id = await self.db.run(users.add, body.get("name"), body.get("email"), password, False)
        except BaseException:
            self.registered.remove(now)
            raise
        return await self._enter(request, id)

    @staticmethod
    def may_register(c: Conn) -> bool:
        return store.get_settings(c)["registration"] is True

    async def _enter(self, request: Request, id: str) -> Response:
        if (who := users.current()) and who.key:  # Somebody else was signed in with this browser.
            await self.users._end([who.key])
        await self.users.load()
        return await self.users._open_session(request, id, JSONResponse({"ok": True}, status_code=201))

    def routes(self) -> list[Route]:
        return [
            Route("/api/invites", self.list),
            Route("/api/invites", self.make, methods=["POST"]),
            Route("/api/invites/{id}/renew", self.renew, methods=["POST"]),
            Route("/api/invites/{id}", self.take_back, methods=["DELETE"]),
            Route("/api/invite", self.look, methods=["POST"]),
            Route("/api/invite/use", self.use, methods=["POST"]),
            Route("/api/register", self.register, methods=["POST"]),
        ]
