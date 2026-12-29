"""Links that show a chat or a file of the Library to others. Made and taken back by the owner only.

A chat is shown as it was when the link was made or updated. A link to something that was deleted, or that is over, is answered like one that never was."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import re
import secrets
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import chat_tools, copies, library, media, pdf, seal, store, transfer, users, visits
from .images import Refused, find_image, size_of
from .store import Invalid, NotFound

Conn = sqlite3.Connection
ACCESS = ("open", "login")  # Each with or without a password.
OLD = "This link is from before the browser opened encrypted chats. Whoever made it has to make a new one."
GONE = "There is nothing at this address. The link may have been taken back, or its time is over."
DAY = 86_400_000


class Over(NotFound):
    """It was there, but its time has ended. Answered like one that never was."""

    owner = ""


class Links:
    def __init__(
        self,
        db,
        config,
        people: users.Users,
        body_of: Callable[[Request], Awaitable[dict[str, Any]]],
        pictures_for,
        folders_of,
        scrubber,
        tidy,
        called: Callable[[str], str] = str,
    ):
        self.db, self.config, self.users, self.body_of = db, config, people, body_of
        self.pictures_for, self.folders_of, self.scrubber, self.tidy = pictures_for, folders_of, scrubber, tidy
        self.called = called  # The name of a model.
        self.proxied = None  # The port for a proxy of the user's own, also there.
        self.public = None  # The temporary addresses, see public.py. Set by the app.
        self.opened: dict[
            str, dict[str, int]
        ] = {}  # Link -> the hash of the cookie of each who gave its password, and until when that counts. Kept nowhere else.
        self.visits = visits.Visits(db, people)
        self.making = 0  # How many links are being written. Their locked pictures are there before the link is.

    # --- what is shown ---

    async def copy(self, chat_id: str, options: dict[str, Any]) -> dict[str, Any]:
        """Of a chat the user at hand may read, with the pictures they may see."""
        who = users.current()
        chat, messages, path = await self.db.run(transfer.load, chat_id)
        # They belong to the chat, so whoever may read it may read them.
        agents = (
            [await self.db.run(transfer.load, agent) for agent in await self.db.run(chat_tools.children, chat_id)]
            if options["agents"]
            else []
        )
        if options["raw"]:
            for of, all_, its in [(chat, messages, path), *agents]:
                await self.db.run(
                    library.whole, self.config.library_dir, [p for m in [*all_, *its] for p in m["parts"]], of["id"]
                )
        for m in {
            id(m): m
            for all_, its in [(messages, path), *((a[1], a[2]) for a in agents)]
            for m in [*all_, *its]
            if m["model"]
        }.values():
            m["model"] = self.called(m["model"])
        scrub = await self.scrubber()
        copy = await asyncio.to_thread(copies.make, chat, messages, path, options, scrub, agents)
        copy["media"] = sorted(await self.pictures_for(set(copy["media"])))
        copy["pictures"] = await asyncio.to_thread(
            copies.allowed, copy["pictures"], await self.db.run(self.folders_of, who)
        )
        return copy

    async def look(self, user: str, chat: str) -> Any:
        """The colours and fonts of whoever shares it, as they have them where the chat is. Their own CSS stays theirs."""
        there = await self.db.run(
            lambda c: c.execute(
                "SELECT l.appearance FROM workspace_looks l JOIN chats c ON c.workspace_id = l.workspace_id WHERE l.user_id = ? AND c.id = ?",
                (user, chat),
            ).fetchone()
        )
        own = there["appearance"] if there else self.users.rows.get(user, {}).get("appearance")
        look = json.loads(own) if own else (await self.db.run(store.get_settings))["appearance"]
        return {k: v for k, v in (look or {}).items() if k not in ("css", "colours")}

    async def file(self, request: Request) -> Response:
        """The chat as one HTML file, or as a PDF."""
        kind, id = request.path_params["kind"], request.path_params["id"]
        if kind not in ("html", "pdf", "json"):
            raise HTTPException(404, "Not found")
        body, who = await self.body_of(request), users.current()
        if kind == "json":  # For the preview in the page, which has the pictures already.
            return JSONResponse(
                {
                    "copy": {
                        "kind": "chat",
                        **await self.copy(id, copies.options(body.get("options"))),
                        "given": {},
                        "look": await self.look(who.id, id),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
        template = self.config.web_dir / "copy.html"
        if not template.is_file():
            raise HTTPException(
                500,
                "The web build is missing its page for copies. Start CalHarness with start-web.bat or start-web.sh, which build it.",
            )
        copy = await self.copy(id, copies.options(body.get("options")))
        settings, folders, look = (
            await self.db.run(store.get_settings, who.id),
            await self.db.run(self.folders_of, who),
            await self.look(who.id, id),
        )
        page = await asyncio.to_thread(
            lambda: copies.to_html(
                template.read_text("utf-8"), copy, self.config.media_dir, folders, look, settings["load_remote_images"]
            )
        )
        if kind == "pdf":
            try:
                data, type_ = await pdf.of(page), "application/pdf"
            except pdf.NoBrowser as error:
                raise HTTPException(501, str(error)) from error
        else:
            data, type_ = page.encode(), "text/html"
        name = transfer.file_name(copy["title"], kind)
        return Response(
            data, media_type=type_, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
        )

    # --- for the owner ---

    @staticmethod
    def _need(c: Conn, who: users.Who, kind: str, target: str) -> str:
        """That it is theirs to show. Its name."""
        if kind == "chat":
            access = users.Access(c, who)
            access.need("chat", target, users.OWN)
            chat = store.get_chat(c, target)
            if chat.get("temporary"):
                raise Invalid("This chat is not saved. Keep it first.")
            return chat["title"]
        if kind != "file":
            raise Invalid("A link is to a chat or to a file")
        row = c.execute("SELECT path, workspace_id FROM library_items WHERE id = ?", (target,)).fetchone()
        if not row or users.Access(c, who).workspace(row["workspace_id"]) != users.OWN:
            raise NotFound("There is no such file in the Library")
        users.Access(c, who).need("workspace", row["workspace_id"], users.OWN)
        return row["path"]

    @staticmethod
    def _has(row: sqlite3.Row) -> dict[str, int]:
        """How much is in it. An encrypted copy cannot be asked, so that was written down."""
        data = json.loads(row["about"] or row["data"] or "{}")
        return {k: v if isinstance(v := data.get(k, 0), int) else len(v) for k in ("messages", "agents", "size")}

    async def _kept(self, chat_id: str, options: dict[str, Any], lock: dict[str, Any] | None) -> dict[str, Any]:
        """A new copy, as it goes into the database."""
        copy = await self.copy(chat_id, options)
        if not lock:
            return {
                "options": json.dumps(options),
                "data": json.dumps(copy, ensure_ascii=False),
                "seal": None,
                "about": None,
            }
        given, size = await asyncio.to_thread(
            self._locked,
            lock,
            copy.pop("media"),
            copy.pop("pictures"),
            await self.db.run(self.folders_of, users.current()),
        )
        about = {
            "messages": len(copy["messages"]),
            "agents": len(copy["agents"]),
            "files": [g["name"] for g in given.values()],
            "size": size,
        }
        text = json.dumps({"kind": "chat", **copy, "given": given}, ensure_ascii=False)
        return {
            "options": json.dumps(options),
            "data": base64.b64encode(await asyncio.to_thread(seal.close, lock, text.encode())).decode(),
            "seal": json.dumps(lock),
            "about": json.dumps(about),
        }

    def _locked(
        self, lock: dict[str, Any], names: list[str], paths: list[str], folders: list[str]
    ) -> tuple[dict[str, dict[str, Any]], int]:
        """Each picture as a locked file of its own: where the chat has it -> what the page needs to fetch and show it. And how large they are together."""

        def all_():
            for name in names:
                if found := media.find(self.config.media_dir, name):
                    yield f"/api/media/{name}", found
            for path in paths:
                try:
                    yield copies.plain(path), find_image(copies.real(path), folders)
                except Refused:
                    pass

        given, size = {}, 0
        self.config.shared_dir.mkdir(parents=True, exist_ok=True)
        for at, (path, kind) in all_():
            try:
                box = seal.close(lock, path.read_bytes())
            except OSError:
                continue
            name = secrets.token_hex(12)
            (self.config.shared_dir / name).write_bytes(box)
            width, height = size_of(path)
            given[at], size = {"name": name, "type": kind, "width": width, "height": height}, size + len(box)
        return given, size

    @contextlib.asynccontextmanager
    async def _swept(self):
        """Locked pictures that no link has any more are deleted afterwards."""
        self.making += 1
        try:
            yield
        finally:
            self.making -= 1
            await self.sweep()

    async def sweep(self) -> None:
        folder: Path = self.config.shared_dir
        there = {p.name for p in folder.iterdir()} if not self.making and folder.is_dir() else set()
        if not there:
            return
        used = await self.db.run(
            lambda c: {
                n
                for r in c.execute("SELECT about FROM links WHERE about IS NOT NULL")
                for n in json.loads(r["about"]).get("files", [])
            }
        )
        for name in there - used:
            await asyncio.to_thread((folder / name).unlink, True)

    async def _lock(
        self, body: dict[str, Any], kind: str, before: sqlite3.Row | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        """The lock for the copy, if it is to be encrypted, and the proof of a new password. A new password makes a new lock."""
        sealed = bool(before and before["seal"])
        if not body.get("sealed", sealed) or body.get("password", "") is None:
            if sealed and "password" not in body:
                raise Invalid("Give it a password again, or none. The one it has cannot be read here.")
            return None, None
        if kind != "chat":
            raise Invalid("Only a shared chat can be encrypted. A file is always shown as it is now.")
        if body.get("password") is None:
            if sealed:
                if (lock := json.loads(before["seal"])).get("v") != seal.VERSION:
                    raise Invalid(OLD)
                return lock, None
            raise Invalid("Choose a password for it as well. The copy is encrypted with that.")
        if len(str(body["password"])) < seal.LEAST:
            raise Invalid(f"A password to encrypt with needs at least {seal.LEAST} characters")
        return await asyncio.to_thread(seal.make, body["password"])

    def _listed(
        self, c: Conn, who: users.Who, kind: str | None = None, target: str | None = None
    ) -> list[dict[str, Any]]:
        rows = c.execute(
            "SELECT l.*, (SELECT sum(count) FROM link_days d WHERE d.token = l.token AND d.kind = 'open') AS opened, (SELECT max(last_at) FROM link_visits v WHERE v.token = l.token AND v.kind = 'open') AS opened_at, coalesce(ch.title, i.path) AS name, coalesce(ch.workspace_id, i.workspace_id) AS place FROM links l LEFT JOIN chats ch ON l.kind = 'chat' AND ch.id = l.target"
            " LEFT JOIN library_items i ON l.kind = 'file' AND i.id = l.target"
            " WHERE l.user_id = ?1 AND (?2 IS NULL OR l.kind = ?2 AND l.target = ?3) ORDER BY l.created_at DESC",
            (who.id, kind, target),
        )
        access = users.Access(c, who)
        return [
            {
                **{k: r[k] for k in ("token", "kind", "target", "access", "created_at", "updated_at", "expires_at")},
                "name": f"Something in “{access.workspaces[r['place']]['name']}”, which is locked"
                if access.locked(r["place"])
                else r["name"],
                "locked": bool(r["password"]),
                "opened": r["opened"] or 0,
                "opened_at": r["opened_at"],
                "tell": bool(r["tell"]),
                "public": (address := self.public.address(r["token"])),
                "trouble": self.public.trouble if address else "",
                "at_proxy": f"{self.proxied.address}/s/{r['token']}" if self.proxied.address and r["proxied"] else None,
                "options": json.loads(r["options"]),
                "sealed": bool(r["seal"]),
                "agents": (has := self._has(r))["agents"],
                "over": bool(r["expires_at"] and r["expires_at"] < store.now()),
                "messages": has["messages"],
                "size": has["size"],
            }
            for r in rows
        ]

    async def list(self, request: Request) -> Response:
        q = request.query_params
        return JSONResponse(
            {
                "links": await self.db.run(self._listed, users.current(), q.get("kind"), q.get("target")),
                "proxy": self.proxied.address if users.current().computer else None,
            }
        )

    async def _fields(self, body: dict[str, Any], before: sqlite3.Row | None, proof: str | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        access = body.get("access", before["access"] if before else "open")
        if access not in ACCESS:
            raise Invalid(f"access is one of {', '.join(ACCESS)}")
        out["access"] = access
        if "tell" in body:
            if type(body["tell"]) is not bool:
                raise Invalid("tell is true or false")
            out["tell"] = body["tell"]
        if body.get("password") is not None:
            out["password"] = await asyncio.to_thread(users.hashed, proof or body["password"], 4)
        elif "password" in body or not before:  # Left out, it stays as it is.
            out["password"] = None
        if "days" in body:
            days = body["days"]
            if days is not None and (type(days) is not int or not 1 <= days <= 3650):
                raise Invalid("days is a whole number from 1 to 3650, or null")
            out["expires_at"] = store.now() + days * DAY if days else None
        elif "until" in body:  # An exact time, in milliseconds since 1970 as everywhere.
            until, now = body["until"], store.now()
            if until is not None and (type(until) is not int or not now < until <= now + 3650 * DAY):
                raise Invalid("until is a time in the future, at most ten years away, or null")
            out["expires_at"] = until
        return out

    async def add(self, request: Request) -> Response:
        body, who = await self.body_of(request), users.current()
        kind, target = body.get("kind"), str(body.get("target"))
        await self.db.run(self._need, who, kind, target)
        options = copies.options(body.get("options"))
        lock, proof = await self._lock(body, kind, None)
        fields = await self._fields(body, None, proof)
        async with self._swept():
            return await self._add(who, kind, target, options, fields, lock)

    async def _add(
        self,
        who: users.Who,
        kind: str,
        target: str,
        options: dict[str, Any],
        fields: dict[str, Any],
        lock: dict[str, Any] | None,
    ) -> Response:
        data = await self._kept(target, options, lock) if kind == "chat" else {"options": json.dumps(options)}
        now = store.now()
        row = {
            "token": secrets.token_urlsafe(18),
            "kind": kind,
            "target": target,
            "user_id": who.id,
            **data,
            "created_at": now,
            "updated_at": now,
            **fields,
        }
        await self.db.run(
            lambda c: (
                c.execute(
                    f"INSERT INTO links({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values())
                )
                and None
            )
        )
        return JSONResponse(
            {"token": row["token"], "links": await self.db.run(self._listed, who, kind, target)}, status_code=201
        )

    async def _own(self, request: Request) -> sqlite3.Row:
        token = request.path_params["token"]
        row = await self.db.run(lambda c: c.execute("SELECT * FROM links WHERE token = ?", (token,)).fetchone())
        if not row or row["user_id"] != users.current().id:
            raise NotFound("There is no such link")
        return row

    async def change(self, request: Request) -> Response:
        row, body = await self._own(request), await self.body_of(request)
        async with self._swept():
            return await self._change(row, body, users.current())

    async def _change(self, row: sqlite3.Row, body: dict[str, Any], who: users.Who) -> Response:
        lock, proof = await self._lock(body, row["kind"], row)
        fields = await self._fields(body, row, proof)
        relocked = lock != (
            json.loads(row["seal"]) if row["seal"] else None
        )  # Then it has to be a new copy: nobody here can read the old one.
        if row["kind"] == "chat" and (relocked or "options" in body or body.get("update") is True):
            await self.db.run(self._need, who, "chat", row["target"])
            options = copies.options(
                body.get("options", {"notes": False, **json.loads(row["options"])})
            )  # A link from before notes could be shown keeps them out.
            fields |= {**await self._kept(row["target"], options, lock), "updated_at": store.now()}
        async with self.tidy(names=media.names_in(row["about"] or row["data"] or "")):
            await self.db.run(
                lambda c: (
                    c.execute(
                        f"UPDATE links SET {', '.join(f'{k} = ?' for k in fields)} WHERE token = ?",
                        (*fields.values(), row["token"]),
                    )
                    and None
                )
            )
        if fields["access"] == "login":
            await self.public.remove(row["token"])
            await self._proxy(row["token"], False)
        if "password" in fields:  # Whoever knew the old one is asked again.
            self.opened.pop(row["token"], None)
        return JSONResponse({"links": await self.db.run(self._listed, who, row["kind"], row["target"])})

    async def remove(self, request: Request) -> Response:
        row = await self._own(request)
        async with self.tidy(names=media.names_in(row["about"] or row["data"] or "")):
            await self.db.run(lambda c: c.execute("DELETE FROM links WHERE token = ?", (row["token"],)) and None)
        await self.sweep()
        self.opened.pop(row["token"], None)
        await self.public.remove(row["token"])
        return JSONResponse({"links": await self.db.run(self._listed, users.current(), row["kind"], row["target"])})

    async def news(self, request: Request) -> Response:
        return JSONResponse({"news": await self.db.run(self.visits.news, users.current())})

    async def visited(self, request: Request) -> Response:
        row = await self._own(request)
        return JSONResponse(await self.db.run(self.visits.of, row["token"]))

    async def seen(self, request: Request) -> Response:
        """Its owner has looked at the visits."""
        row = await self._own(request)
        now = store.now()
        await self.visits.write()  # Or one that is written next would count as looked at.
        await self.db.run(
            lambda c: c.execute("UPDATE links SET seen_at = ? WHERE token = ?", (now, row["token"])) and None
        )
        return JSONResponse({"news": await self.db.run(self.visits.news, users.current())})

    async def _proxy(self, token: str, on: bool) -> None:
        await self.db.run(lambda c: c.execute("UPDATE links SET proxied = ? WHERE token = ?", (on, token)) and None)

    async def at_proxy(self, request: Request) -> Response:
        """Opens one link at the domain of the user's own reverse proxy, or closes it there."""
        row, body = await self._own(request), await self.body_of(request)
        if type(body.get("on")) is not bool:
            raise Invalid("on is true or false")
        if body["on"]:
            if not self.proxied.address:
                raise Invalid("No reverse proxy is set up. See CALHARNESS_SHARE_PORT in .env.example.")
            if row["access"] == "login":
                raise Invalid(
                    "Nobody can sign in at the public address. Let anyone with the link open it. It can still have a password."
                )
        else:
            self.opened.pop(row["token"], None)
        await self._proxy(row["token"], body["on"])
        return JSONResponse({"links": await self.db.run(self._listed, users.current(), row["kind"], row["target"])})

    async def publish(self, request: Request) -> Response:
        """Gives one link a temporary address that opens from anywhere, or takes that away. `again` makes a new address."""
        row, body = await self._own(request), await self.body_of(request)
        if type(body.get("on")) is not bool:
            raise Invalid("on is true or false")
        if body["on"]:
            if row["access"] == "login":
                raise Invalid(
                    "Nobody can sign in at the temporary address. Let anyone with the link open it. It can still have a password."
                )
            await self._there(row["token"])
            if body.get("again") is True and self.public.address(row["token"]):
                await self.public.again()
            else:
                await self.public.add(row["token"])
        else:
            await self.public.remove(row["token"])
            self.opened.pop(row["token"], None)  # Whoever got in while it was open to everyone.
        return JSONResponse({"links": await self.db.run(self._listed, users.current(), row["kind"], row["target"])})

    def _forget(self) -> None:
        """Those whose day is over."""
        self.opened = {
            t: left
            for t, all_ in self.opened.items()
            if (left := {k: kept for k, kept in all_.items() if kept > store.now()})
        }

    # --- for whoever has the address ---

    def _cookie(self, token: str) -> str:
        return f"{self.users.cookie}_{token[:10].replace('-', '_')}"

    async def _there(self, token: str) -> dict[str, Any]:
        def read(c: Conn) -> dict[str, Any] | None:
            row = c.execute("SELECT * FROM links WHERE token = ?", (token,)).fetchone()
            if not row:
                return None
            if row["expires_at"] and row["expires_at"] < store.now():
                return {"over": row["user_id"]}
            if row["kind"] == "file":
                item = c.execute("SELECT * FROM library_items WHERE id = ?", (row["target"],)).fetchone()
                if not item or library.owner_of(c, item["workspace_id"]) != row["user_id"]:
                    return None
                return {**row, "item": library.within(c, item["workspace_id"], library.find, row["target"])}
            return dict(row)

        if not (found := await self.db.run(read)):
            raise NotFound(GONE)
        if "over" in found:
            over = Over(GONE)
            over.owner = found["over"]
            raise over
        return found

    def _wants(self, link: dict[str, Any], request: Request) -> str:
        """What is missing before it opens. Empty when nothing is. Its owner needs nothing, except for what is encrypted."""
        who = users.current()
        if who and who.id == link["user_id"] and not link["seal"]:
            return ""
        if link["access"] == "login" and not who:
            return "login"
        if not link["password"]:
            return ""
        return (
            ""
            if self.opened.get(link["token"], {}).get(
                users._key(request.cookies.get(self._cookie(link["token"]), "")), 0
            )
            > store.now()
            else "password"
        )

    @staticmethod
    def _read(link: dict[str, Any]) -> dict[str, Any]:
        """The copy of a chat, after `_wants`. One that is encrypted is not read here."""
        return json.loads(not link["seal"] and link["data"] or '{"media": [], "pictures": []}')

    async def _open(self, request: Request) -> dict[str, Any]:
        link = await self._there(request.path_params["token"])
        if self._wants(link, request):
            raise NotFound(GONE)
        return link

    def page(self, index) -> Callable[[Request], Awaitable[Response]]:
        """The page of a link, which asks for what is in it by itself. A program that makes a card for a message gets no further than this."""

        async def handle(request: Request) -> Response:
            if self.visits.is_card(request):
                self.visits.note(request, request.path_params["token"], None, "preview")
            return await index(request)

        return handle

    async def show(self, request: Request) -> Response:
        try:
            link = await self._there(request.path_params["token"])
        except Over as over:
            self.visits.note(request, request.path_params["token"], over.owner, "over")
            raise
        if wants := self._wants(link, request):
            lock = json.loads(link["seal"]) if link["seal"] and wants == "password" else {}
            if lock and lock.get("v") != seal.VERSION:
                raise NotFound(OLD)
            return JSONResponse(
                {"wants": wants, **({"lock": {k: lock[k] for k in ("salt", "cost")}} if lock else {})},
                headers={"Cache-Control": "no-store"},
            )  # Not even what it is about.
        self.visits.note(request, link["token"], link["user_id"], "open")
        if link["seal"]:
            lock = {k: v for k, v in json.loads(link["seal"]).items() if k in ("salt", "cost", "private")}
            return JSONResponse(
                {
                    "sealed": {
                        "lock": lock,
                        "data": link["data"],
                        "look": await self.look(link["user_id"], link["target"]),
                    }
                },
                headers={"Cache-Control": "no-store"},
            )
        at = f"/api/s/{link['token']}"
        if link["kind"] == "file":
            item, picture = link["item"], link["item"]["kind"] == "image"
            shown = {
                "kind": "file",
                "title": item["path"].rsplit("/", 1)[-1],
                "at": item["updated_at"],
                "given": {},
                "image": f"{at}/file" if picture else None,
                "text": None
                if picture
                else await asyncio.to_thread(library.read, self.config.library_dir, item["version"]),
            }
        else:
            data = self._read(link)
            given = {f"/api/media/{n}": f"{at}/media/{n}" for n in data.pop("media")} | {
                copies.plain(p): f"{at}/picture/{i}" for i, p in enumerate(data.pop("pictures"))
            }
            shown = {"kind": "chat", **data, "given": given}
        return JSONResponse(
            {"copy": {**shown, "look": await self.look(link["user_id"], link["target"])}},
            headers={"Cache-Control": "no-store"},
        )

    async def enter(self, request: Request) -> Response:
        """Takes the password, or for an encrypted link the proof that the browser made from it."""
        link, body = await self._there(request.path_params["token"]), await self.body_of(request)
        token, response = link["token"], JSONResponse({"ok": True})
        if self._wants(link, request) == "login":  # Only those who may open it can try passwords.
            raise NotFound(GONE)
        if not link["password"]:
            return response
        try:
            await self.users._verify(f"link {token}", body.get("password"), link["password"])
        except users.Forbidden:
            self.visits.note(request, token, link["user_id"], "wrong")
            raise
        now, key = store.now(), secrets.token_urlsafe(24)
        self._forget()
        self.opened.setdefault(token, {})[users._key(key)] = (
            now + DAY
        )  # A day for each visitor, however long the link itself is there.
        asyncio.get_running_loop().call_later(DAY / 1000 + 1, self._forget)
        response.set_cookie(
            self._cookie(token), key, max_age=DAY // 1000, httponly=True, samesite="strict", path=f"/api/s/{token}"
        )
        return response

    async def media(self, request: Request) -> Response:
        link, name = await self._open(request), request.path_params["name"]
        found = media.find(self.config.media_dir, name) if name in self._read(link)["media"] else None
        if not found:
            raise NotFound("Not found")
        return FileResponse(found[0], media_type=found[1], headers={"Cache-Control": "private, no-cache"})

    async def sealed(self, request: Request) -> Response:
        """A picture of an encrypted link, as locked as it is kept."""
        link, name = await self._open(request), request.path_params["name"]
        path = self.config.shared_dir / name
        if (
            name not in json.loads(link["about"] or "{}").get("files", [])
            or not re.fullmatch(r"[0-9a-f]+", name)
            or not path.is_file()
        ):
            raise NotFound("Not found")
        return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": "private, no-cache"})

    async def picture(self, request: Request) -> Response:
        """A picture of this computer that the chat names, by its number. No path comes from outside."""
        link, at = await self._open(request), request.path_params["at"]
        named = self._read(link)["pictures"]
        if not at.isdigit() or int(at) >= len(named):
            raise NotFound("Not found")
        folders = await self.db.run(
            self.folders_of, self.users.who(link["user_id"]), True
        )  # They chose to share it, and nobody gives the password of the workspace here
        try:
            path, kind = await asyncio.to_thread(find_image, copies.real(named[int(at)]), folders)
        except Refused:
            raise NotFound("This picture is not there any more") from None
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, no-cache"})

    async def download(self, request: Request) -> Response:
        link = await self._open(request)
        if link["kind"] != "file":
            raise NotFound("Not found")
        item = link["item"]
        if request.headers.get("sec-fetch-dest") != "image":  # The page shows a picture with the same address.
            self.visits.note(request, link["token"], link["user_id"], "download")

        def named(name):
            return {
                "Content-Disposition": f"{'inline' if item['kind'] == 'image' else 'attachment'}; filename*=UTF-8''{quote(name)}",
                "Cache-Control": "private, no-cache",
            }

        name = named(own := item["path"].rsplit("/", 1)[-1])
        if item["kind"] == "image":
            if not (found := media.find(self.config.media_dir, item["url"].removeprefix("/api/media/"))):
                raise NotFound("Not found")
            name = named(media.saved_as(own, found[0]))
            return FileResponse(found[0], media_type=found[1], headers=name)
        return Response(
            await asyncio.to_thread(library.read, self.config.library_dir, item["version"]),
            media_type="text/plain",
            headers=name,
        )

    def routes(self) -> list[Route]:
        return [
            Route("/api/links", self.list),
            Route("/api/links", self.add, methods=["POST"]),
            Route("/api/links/news", self.news),
            Route("/api/links/{token}/visits", self.visited),
            Route("/api/links/{token}/seen", self.seen, methods=["POST"]),
            Route("/api/links/{token}", self.change, methods=["PATCH"]),
            Route("/api/links/{token}", self.remove, methods=["DELETE"]),
            Route("/api/links/{token}/public", self.publish, methods=["POST"]),
            Route("/api/links/{token}/proxy", self.at_proxy, methods=["POST"]),
            Route("/api/chats/{id}/copy.{kind}", self.file, methods=["POST"]),
            Route("/api/s/{token}", self.show),
            Route("/api/s/{token}", self.enter, methods=["POST"]),
            Route("/api/s/{token}/media/{name}", self.media),
            Route("/api/s/{token}/picture/{at}", self.picture),
            Route("/api/s/{token}/sealed/{name}", self.sealed),
            Route("/api/s/{token}/file", self.download),
        ]
