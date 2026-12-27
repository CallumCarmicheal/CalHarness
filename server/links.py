"""Links that show a chat or a file of the Library to others. Made and taken back by the owner only.

A chat is shown as it was when the link was made or updated. A link to something that was deleted, or that is over, is answered like one that never was."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import chat_tools, copies, library, media, pdf, seal, store, transfer, users
from .images import Refused, find_image
from .store import Invalid, NotFound

Conn = sqlite3.Connection
ACCESS = ("open", "login")  # Each with or without a password.
GONE = "There is nothing at this address. The link may have been taken back, or its time is over."
DAY = 86_400_000


class Links:
    def __init__(self, db, config, people: users.Users, body_of: Callable[[Request], Awaitable[dict[str, Any]]], pictures_for, folders_of, scrubber, tidy):
        self.db, self.config, self.users, self.body_of = db, config, people, body_of
        self.pictures_for, self.folders_of, self.scrubber, self.tidy = pictures_for, folders_of, scrubber, tidy
        self.public = None  # The temporary addresses, see public.py. Set by the app.
        self.opened: dict[str, dict[str, tuple[int, bytes]]] = {}  # Link -> the hash of the cookie of each who gave its password, until when that counts, and the key if the link is encrypted. Kept nowhere else.

    # --- what is shown ---

    async def copy(self, chat_id: str, options: dict[str, Any]) -> dict[str, Any]:
        """Of a chat the user at hand may read, with the pictures they may see."""
        who = users.current()
        chat, messages, path = await self.db.run(transfer.load, chat_id)
        # They belong to the chat, so whoever may read it may read them.
        agents = [await self.db.run(transfer.load, id) for id in await self.db.run(chat_tools.children, chat_id)] if options["agents"] else []
        if options["raw"]:
            for of, all_, its in [(chat, messages, path), *agents]:
                await self.db.run(library.whole, self.config.library_dir, [p for m in [*all_, *its] for p in m["parts"]], of["id"])
        scrub = await self.scrubber()
        copy = await asyncio.to_thread(copies.make, chat, messages, path, options, scrub, agents)
        copy["media"] = sorted(await self.pictures_for(set(copy["media"])))
        copy["pictures"] = await asyncio.to_thread(copies.allowed, copy["pictures"], await self.db.run(self.folders_of, who))
        return copy

    async def look(self, user: str, chat: str) -> Any:
        """The colours and fonts of whoever shares it, as they have them where the chat is. Their own CSS stays theirs."""
        there = await self.db.run(lambda c: c.execute("SELECT l.appearance FROM workspace_looks l JOIN chats c ON c.workspace_id = l.workspace_id WHERE l.user_id = ? AND c.id = ?", (user, chat)).fetchone())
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
            return JSONResponse({"copy": {"kind": "chat", **await self.copy(id, copies.options(body.get("options"))), "given": {}, "look": await self.look(who.id, id)}}, headers={"Cache-Control": "no-store"})
        template = self.config.web_dir / "copy.html"
        if not template.is_file():
            raise HTTPException(500, "The web build is missing its page for copies. Run pnpm build in web/.")
        copy = await self.copy(id, copies.options(body.get("options")))
        settings, folders, look = await self.db.run(store.get_settings), await self.db.run(self.folders_of, who), await self.look(who.id, id)
        page = await asyncio.to_thread(lambda: copies.to_html(template.read_text("utf-8"), copy, self.config.media_dir, folders, look, settings["load_remote_images"]))
        if kind == "pdf":
            try:
                data, type_ = await pdf.of(page), "application/pdf"
            except pdf.NoBrowser as error:
                raise HTTPException(501, str(error))
        else:
            data, type_ = page.encode(), "text/html"
        name = transfer.file_name(copy["title"], kind)
        return Response(data, media_type=type_, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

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
        row = c.execute("SELECT path, workspace_id FROM library_items WHERE id = ? AND deleted_at IS NULL", (target,)).fetchone()
        if not row or users.Access(c, who).workspace(row["workspace_id"]) != users.OWN:
            raise NotFound("There is no such file in the Library")
        users.Access(c, who).need("workspace", row["workspace_id"], users.OWN)
        return row["path"]

    @staticmethod
    def _has(row: sqlite3.Row) -> dict[str, int]:
        """How much is in it. An encrypted copy cannot be asked, so that was written down."""
        data = json.loads(row["about"] or row["data"] or "{}")
        return {k: v if isinstance(v := data.get(k, 0), int) else len(v) for k in ("messages", "agents")}

    async def _kept(self, chat_id: str, options: dict[str, Any], lock: dict[str, Any] | None) -> dict[str, Any]:
        """A new copy, as it goes into the database."""
        copy = await self.copy(chat_id, options)
        text = json.dumps(copy, ensure_ascii=False)
        about = {"messages": len(copy["messages"]), "agents": len(copy["agents"]), "media": [f"/api/media/{n}" for n in sorted(media.names_in(text) | set(copy["media"]))]}
        return {"options": json.dumps(options), "data": await asyncio.to_thread(seal.close, lock, text) if lock else text,
                "seal": json.dumps(lock) if lock else None, "about": json.dumps(about) if lock else None}

    async def _lock(self, body: dict[str, Any], kind: str, before: sqlite3.Row | None) -> dict[str, Any] | None:
        """The lock for the copy, if it is to be encrypted. A new password makes a new one."""
        if not body.get("sealed", bool(before and before["seal"])) or body.get("password", "") is None:
            return None
        if kind != "chat":
            raise Invalid("Only a shared chat can be encrypted. A file is always shown as it is now.")
        if body.get("password") is None:
            if before and before["seal"]:
                return json.loads(before["seal"])
            raise Invalid("Choose a password for it as well. The copy is encrypted with that.")
        if len(str(body["password"])) < seal.LEAST:
            raise Invalid(f"A password to encrypt with needs at least {seal.LEAST} characters")
        return await asyncio.to_thread(seal.make, body["password"])

    def _listed(self, c: Conn, who: users.Who, kind: str | None = None, target: str | None = None) -> list[dict[str, Any]]:
        rows = c.execute("SELECT l.*, coalesce(ch.title, i.path) AS name, coalesce(ch.workspace_id, i.workspace_id) AS place FROM links l LEFT JOIN chats ch ON l.kind = 'chat' AND ch.id = l.target"
                         " LEFT JOIN library_items i ON l.kind = 'file' AND i.id = l.target AND i.deleted_at IS NULL"
                         " WHERE l.user_id = ?1 AND (?2 IS NULL OR l.kind = ?2 AND l.target = ?3) ORDER BY l.created_at DESC", (who.id, kind, target))
        access = users.Access(c, who)
        return [{**{k: r[k] for k in ("token", "kind", "target", "access", "created_at", "updated_at", "expires_at")}, "name": f"Something in “{access.workspaces[r['place']]['name']}”, which is locked" if access.locked(r["place"]) else r["name"], "locked": bool(r["password"]), "public": (address := self.public.address(r["token"])), "trouble": self.public.trouble if address else "", "options": json.loads(r["options"]),
                 "sealed": bool(r["seal"]), "agents": (has := self._has(r))["agents"], "over": bool(r["expires_at"] and r["expires_at"] < store.now()), "messages": has["messages"]} for r in rows]

    async def list(self, request: Request) -> Response:
        q = request.query_params
        return JSONResponse({"links": await self.db.run(self._listed, users.current(), q.get("kind"), q.get("target"))})

    async def _fields(self, body: dict[str, Any], before: sqlite3.Row | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        access = body.get("access", before["access"] if before else "open")
        if access not in ACCESS:
            raise Invalid(f"access is one of {', '.join(ACCESS)}")
        out["access"] = access
        if body.get("password") is not None:
            out["password"] = await asyncio.to_thread(users.hashed, body["password"], 4)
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
        fields = await self._fields(body, None)
        lock = await self._lock(body, kind, None)
        data = await self._kept(target, options, lock) if kind == "chat" else {"options": json.dumps(options)}
        now = store.now()
        row = {"token": secrets.token_urlsafe(18), "kind": kind, "target": target, "user_id": who.id, **data, "created_at": now, "updated_at": now, **fields}
        await self.db.run(lambda c: c.execute(f"INSERT INTO links({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values())) and None)
        return JSONResponse({"token": row["token"], "links": await self.db.run(self._listed, who, kind, target)}, status_code=201)

    async def _own(self, request: Request) -> sqlite3.Row:
        token = request.path_params["token"]
        row = await self.db.run(lambda c: c.execute("SELECT * FROM links WHERE token = ?", (token,)).fetchone())
        if not row or row["user_id"] != users.current().id:
            raise NotFound("There is no such link")
        return row

    async def change(self, request: Request) -> Response:
        row, body, who = await self._own(request), await self.body_of(request), users.current()
        fields = await self._fields(body, row)
        lock = await self._lock(body, row["kind"], row)
        relocked = lock != (json.loads(row["seal"]) if row["seal"] else None)  # Then it has to be a new copy: nobody here can read the old one.
        if row["kind"] == "chat" and (relocked or "options" in body or body.get("update") is True):
            await self.db.run(self._need, who, "chat", row["target"])
            options = copies.options(body.get("options", {"notes": False, **json.loads(row["options"])}))  # A link from before notes could be shown keeps them out.
            fields |= {**await self._kept(row["target"], options, lock), "updated_at": store.now()}
        async with self.tidy(names=media.names_in(row["about"] or row["data"] or "")):
            await self.db.run(lambda c: c.execute(f"UPDATE links SET {', '.join(f'{k} = ?' for k in fields)} WHERE token = ?", (*fields.values(), row["token"])) and None)
        if fields["access"] == "login":
            await self.public.remove(row["token"])
        if "password" in fields:  # Whoever knew the old one is asked again.
            self.opened.pop(row["token"], None)
        return JSONResponse({"links": await self.db.run(self._listed, who, row["kind"], row["target"])})

    async def remove(self, request: Request) -> Response:
        row = await self._own(request)
        async with self.tidy(names=media.names_in(row["about"] or row["data"] or "")):
            await self.db.run(lambda c: c.execute("DELETE FROM links WHERE token = ?", (row["token"],)) and None)
        self.opened.pop(row["token"], None)
        await self.public.remove(row["token"])
        return JSONResponse({"links": await self.db.run(self._listed, users.current(), row["kind"], row["target"])})

    async def publish(self, request: Request) -> Response:
        """Gives one link a temporary address that opens from anywhere, or takes that away. `again` makes a new address."""
        row, body = await self._own(request), await self.body_of(request)
        if type(body.get("on")) is not bool:
            raise Invalid("on is true or false")
        if body["on"]:
            if row["access"] == "login":
                raise Invalid("Nobody can sign in at the temporary address. Let anyone with the link open it. It can still have a password.")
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
        self.opened = {t: left for t, all_ in self.opened.items() if (left := {k: kept for k, kept in all_.items() if kept[0] > store.now()})}

    # --- for whoever has the address ---

    def _cookie(self, token: str) -> str:
        return f"{self.users.cookie}_{token[:10].replace('-', '_')}"

    async def _there(self, token: str) -> dict[str, Any]:
        def read(c: Conn) -> dict[str, Any] | None:
            row = c.execute("SELECT * FROM links WHERE token = ?", (token,)).fetchone()
            if not row or row["expires_at"] and row["expires_at"] < store.now():
                return None
            if row["kind"] == "file":
                item = c.execute("SELECT * FROM library_items WHERE id = ? AND deleted_at IS NULL", (row["target"],)).fetchone()
                if not item or library.owner_of(c, item["workspace_id"]) != row["user_id"]:
                    return None
                return {**row, "item": library.within(c, item["workspace_id"], library.find, row["target"])}
            return dict(row)

        if not (found := await self.db.run(read)):
            raise NotFound(GONE)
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
        return "" if self._given(link, request)[0] > store.now() else "password"

    def _given(self, link: dict[str, Any], request: Request) -> tuple[int, bytes]:
        return self.opened.get(link["token"], {}).get(users._key(request.cookies.get(self._cookie(link["token"]), "")), (0, b""))

    async def _read(self, link: dict[str, Any], request: Request) -> dict[str, Any]:
        """The copy of a chat, after `_wants`."""
        if not link["seal"]:
            return json.loads(link["data"] or '{"media": [], "pictures": []}')
        try:
            return json.loads(await asyncio.to_thread(seal.open, self._given(link, request)[1], link["data"]))
        except (seal.Closed, ValueError):
            raise NotFound(GONE)

    async def _open(self, request: Request) -> dict[str, Any]:
        link = await self._there(request.path_params["token"])
        if self._wants(link, request):
            raise NotFound(GONE)
        return link

    async def show(self, request: Request) -> Response:
        link = await self._there(request.path_params["token"])
        if wants := self._wants(link, request):
            return JSONResponse({"wants": wants}, headers={"Cache-Control": "no-store"})  # Not even what it is about.
        at = f"/api/s/{link['token']}"
        if link["kind"] == "file":
            item, picture = link["item"], link["item"]["kind"] == "image"
            shown = {"kind": "file", "title": item["path"].rsplit("/", 1)[-1], "at": item["updated_at"], "given": {}, "image": f"{at}/file" if picture else None,
                     "text": None if picture else await asyncio.to_thread(library.read, self.config.library_dir, item["version"])}
        else:
            data = await self._read(link, request)
            given = {f"/api/media/{n}": f"{at}/media/{n}" for n in data.pop("media")} | {copies.plain(p): f"{at}/picture/{i}" for i, p in enumerate(data.pop("pictures"))}
            shown = {"kind": "chat", **data, "given": given}
        return JSONResponse({"copy": {**shown, "look": await self.look(link["user_id"], link["target"])}}, headers={"Cache-Control": "no-store"})

    async def enter(self, request: Request) -> Response:
        """Takes the password."""
        link, body = await self._there(request.path_params["token"]), await self.body_of(request)
        token, response = link["token"], JSONResponse({"ok": True})
        if self._wants(link, request) == "login":  # Only those who may open it can try passwords.
            raise NotFound(GONE)
        if not link["password"]:
            return response
        await self.users._verify(f"link {token}", body.get("password"), link["password"])
        opens = b""
        if link["seal"]:
            try:
                opens = await asyncio.to_thread(seal.key, json.loads(link["seal"]), body["password"])
            except seal.Closed:
                raise NotFound(GONE)
        now, key = store.now(), secrets.token_urlsafe(24)
        self._forget()
        self.opened.setdefault(token, {})[users._key(key)] = (now + DAY, opens)  # A day for each visitor, however long the link itself is there.
        asyncio.get_running_loop().call_later(DAY / 1000 + 1, self._forget)
        response.set_cookie(self._cookie(token), key, max_age=DAY // 1000, httponly=True, samesite="strict", path=f"/api/s/{token}")
        return response

    async def media(self, request: Request) -> Response:
        link, name = await self._open(request), request.path_params["name"]
        found = media.find(self.config.media_dir, name) if name in (await self._read(link, request))["media"] else None
        if not found:
            raise NotFound("Not found")
        return FileResponse(found[0], media_type=found[1], headers={"Cache-Control": "private, no-cache"})

    async def picture(self, request: Request) -> Response:
        """A picture of this computer that the chat names, by its number. No path comes from outside."""
        link, at = await self._open(request), request.path_params["at"]
        named = (await self._read(link, request))["pictures"]
        if not at.isdigit() or int(at) >= len(named):
            raise NotFound("Not found")
        folders = await self.db.run(self.folders_of, self.users.who(link["user_id"]), True)  # They chose to share it, and nobody gives the password of the workspace here
        try:
            path, kind = await asyncio.to_thread(find_image, copies.real(named[int(at)]), folders)
        except Refused:
            raise NotFound("This picture is not there any more")
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, no-cache"})

    async def download(self, request: Request) -> Response:
        link = await self._open(request)
        if link["kind"] != "file":
            raise NotFound("Not found")
        item = link["item"]
        name = {"Content-Disposition": f"{'inline' if item['kind'] == 'image' else 'attachment'}; filename*=UTF-8''{quote(item['path'].rsplit('/', 1)[-1])}", "Cache-Control": "private, no-cache"}
        if item["kind"] == "image":
            if not (found := media.find(self.config.media_dir, item["url"].removeprefix("/api/media/"))):
                raise NotFound("Not found")
            return FileResponse(found[0], media_type=found[1], headers=name)
        return Response(await asyncio.to_thread(library.read, self.config.library_dir, item["version"]), media_type="text/plain", headers=name)

    def routes(self) -> list[Route]:
        return [
            Route("/api/links", self.list), Route("/api/links", self.add, methods=["POST"]),
            Route("/api/links/{token}", self.change, methods=["PATCH"]), Route("/api/links/{token}", self.remove, methods=["DELETE"]),
            Route("/api/links/{token}/public", self.publish, methods=["POST"]),
            Route("/api/chats/{id}/copy.{kind}", self.file, methods=["POST"]),
            Route("/api/s/{token}", self.show), Route("/api/s/{token}", self.enter, methods=["POST"]),
            Route("/api/s/{token}/media/{name}", self.media), Route("/api/s/{token}/picture/{at}", self.picture), Route("/api/s/{token}/file", self.download),
        ]
