"""What the page does with the Library. Everything here is an act of the user, and about the Library that `users._shelf` found for the request."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import attachments, describing, knowledge, library, library_tags, media, store, users
from .config import Config
from .db import Database

Body = Callable[[Request], Awaitable[dict[str, Any]]]


async def _nobody() -> None:
    pass


class LibraryApi:
    def __init__(self, db: Database, config: Config, body_of: Body, tidy: Callable[..., Any], describer: describing.Describer):
        self.describer = describer
        self.changed: Callable[[], Awaitable[None]] = _nobody  # Set by the app: chats may have this text in full.
        self.db, self.folder, self.media_dir, self.body_of, self.tidy = db, config.library_dir, config.media_dir, body_of, tidy

    async def _on(self, request: Request, work: Callable[..., Any], *args: Any, **more: Any) -> Any:
        def there(c):
            with library.on(c, request.state.shelf):
                return work(c, *args, **more)

        return await self.db.run(there)

    def _titles(self, c, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        titles = {r["id"]: r["title"] for r in c.execute("SELECT id, title FROM chats WHERE id IN (SELECT chat_id FROM library_items)")}
        # What is in "All workspaces" is seen without the password of the workspace it came from, so it does not say where that was.
        shut = {r["id"] for r in c.execute("SELECT c.id FROM chats c JOIN workspaces w ON w.id = c.workspace_id WHERE w.password IS NOT NULL")}
        return [{**i, "chat_id": None, "chat_title": None} if i["chat_id"] in shut and library.in_shared(i["path"]) else {**i, "chat_title": titles.get(i["chat_id"])} for i in items]

    async def all(self, request: Request) -> Response:
        def read(c):
            items = [{**i, "made": {"partial": True} if (i["made"] or {}).get("partial") else None} for i in library.listed(c)]  # The rest is on its own page.
            folders = library.folders(c)
            if c.shared and library.ROOT not in folders:  # Also while it is empty, or nobody could put something there.
                folders.insert(0, library.ROOT)
            return {"items": self._titles(c, items), "deleted": self._titles(c, library.listed(c, deleted=True)), "folders": folders, "knowledge": knowledge.bases(c), "shared": bool(c.shared)}

        return JSONResponse(await self._on(request, read))

    async def names(self, request: Request) -> Response:
        """What can be named in a message, with the id it is kept by."""
        return JSONResponse(await self._on(request, library_tags.names))

    async def find(self, request: Request) -> Response:
        words = request.query_params.get("q", "")[:200].strip()
        if not words:
            raise HTTPException(400, "q is required")
        items = await self._on(request, library.listed)
        found, more = await asyncio.to_thread(library.search, self.folder, items, words, most=200)
        return JSONResponse({"found": [{"id": f["item"]["id"], "places": f["places"], "lines": f["lines"][:3]} for f in found], "more": more})

    async def _shown(self, request: Request, id: str, version: str = "") -> dict[str, Any]:
        def read(c):
            item = library.find(c, id, deleted=None)
            return {**self._titles(c, [item])[0], "history": library.versions(c, item["id"])}

        item = await self._on(request, read)
        wanted = version or item["version"]
        if wanted not in [v["id"] for v in item["history"]]:
            raise store.NotFound("There is no such version")
        return {**item, "text": await asyncio.to_thread(library.read, self.folder, wanted) if item["kind"] == "text" else None}

    async def one(self, request: Request) -> Response:
        return JSONResponse(await self._shown(request, request.path_params["id"], request.query_params.get("version", "")))

    async def download(self, request: Request) -> Response:
        item = await self._shown(request, request.path_params["id"], request.query_params.get("version", ""))
        name = PurePosixPath(item["path"]).name
        # Never shown as a page of this app, whatever is in it.
        headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
        if item["kind"] == "text":
            return Response(item["text"].encode(), media_type="application/octet-stream", headers=headers)
        if not (found := media.find(self.media_dir, item["url"].removeprefix("/api/media/"))):
            raise HTTPException(404, "The file of this image is missing")
        return FileResponse(found[0], media_type="application/octet-stream", headers=headers)

    async def add(self, request: Request) -> Response:
        """An uploaded file (`data`), or a text that was written here (`text`)."""
        body = await self.body_of(request)
        name, folder = str(body.get("name") or ""), library.clean_path(body.get("folder") or "", empty=True)
        if "text" in body:
            path, about = f"{folder}/{name}", str(body.get("about") or "")
            return JSONResponse(await self._on(request, library.add, self.folder, path, text=body["text"], about=about), status_code=201)
        part = await asyncio.to_thread(attachments.receive, self.media_dir, name, str(body.get("data") or ""))
        path = f"{folder}/{part['name']}"
        if part["type"] == "file":
            item = await self._on(request, library.add, self.folder, path, text=part["text"])
        else:
            file = self.media_dir / part["url"].removeprefix("/api/media/")
            item = await self._on(request, library.add, self.folder, path, media=file.name, size=file.stat().st_size)
        return JSONResponse(item, status_code=201)

    async def change(self, request: Request) -> Response:
        id, body = request.path_params["id"], await self.body_of(request)

        def work(c):
            if "text" in body:
                library.write(c, self.folder, id, body["text"], "user")
            if "version" in body:
                library.go_back(c, self.folder, id, str(body["version"]), "user")
            if "about" in body:
                library.describe(c, id, body["about"])
            if "always" in body:
                library.set_always(c, id, body["always"])
            if "path" in body:
                library.move(c, id, body["path"], number=body.get("clash") == "number")

        await self._on(request, work)
        if {"text", "version", "always"} & body.keys():  # Also for how full the context is.
            await self.changed()
        return JSONResponse(await self._shown(request, id))

    async def delete(self, request: Request) -> Response:
        await self._on(request, library.delete, request.path_params["id"])
        return JSONResponse({"ok": True})

    async def restore(self, request: Request) -> Response:
        """One item, or everything that was deleted."""
        body = await self.body_of(request)
        count = await self._on(request, lambda c: len([library.restore(c, body["id"])]) if body.get("id") else library.restore_folder(c))
        return JSONResponse({"restored": count})

    async def remove(self, request: Request) -> Response:
        """Takes deleted items away for good: one, or all of them."""
        body = await self.body_of(request)
        if not body.get("id") and body.get("all") is not True:
            raise HTTPException(400, "Say which item, or all")

        def work(c):
            items = [library.find(c, body["id"], deleted=True)] if body.get("id") else library.listed(c, deleted=True)
            names = {v["media"] for i in items for v in c.execute("SELECT media FROM library_versions WHERE item_id = ? AND media IS NOT NULL", (i["id"],))}
            return library.remove(c, [i["id"] for i in items]), names, len(items)

        gone, names, count = await self._on(request, work)
        await asyncio.to_thread(library.clean_up, self.folder, gone)
        async with self.tidy(names=names):  # An image goes too, unless a message still shows it.
            pass
        return JSONResponse({"removed": count})

    async def folders(self, request: Request) -> Response:
        body = await self.body_of(request)
        path = body.get("path")

        def work(c):
            if request.method == "POST":
                return {"path": library.make_folder(c, path)}
            if request.method == "PATCH":
                to = library.free_folder(c, body.get("to")) if body.get("clash") == "number" else body.get("to")
                return {"path": library.move_folder(c, path, to, merge=body.get("clash") == "merge")}
            return {"deleted": library.delete_folder(c, path)}

        return JSONResponse(await self._on(request, work))

    async def move(self, request: Request) -> Response:
        """An item or a folder goes to the Library of another workspace of this user."""
        body, who = await self.body_of(request), users.current()

        def work(c):
            to = str(body.get("to") or "")
            users.Access(c, who).need("workspace", to, users.OWN)
            return library.transfer(c, to, item=str(body.get("id") or ""), folder=str(body.get("folder") or ""), number=body.get("clash") == "number")

        return JSONResponse({"moved": await self._on(request, work)})

    async def copy(self, request: Request) -> Response:
        """An item or a folder once more, at the path `to`. To and from "All workspaces" too."""
        body = await self.body_of(request)

        def work(c):
            id, folder, to = str(body.get("id") or ""), str(body.get("folder") or ""), body.get("to")
            if not id and body.get("clash") != "merge":
                to = library.free_folder(c, to)
            return library.copy(c, self.folder, to, item=id, folder=folder)

        return JSONResponse({"copied": await self._on(request, work)})

    async def order(self, request: Request) -> Response:
        """The names in a folder from first to last. None: all by name."""
        body = await self.body_of(request)
        if not isinstance(names := body.get("items"), list):
            raise HTTPException(400, "items must be a list")
        return JSONResponse({"items": await self._on(request, library.arrange, str(body.get("folder") or ""), names)})

    async def describing(self, request: Request) -> Response:
        return JSONResponse(await self.describer.state(request.state.shelf))

    async def describe(self, request: Request) -> Response:
        """A new summary of one item, as soon as the model is free."""
        await self.describer.again(request.path_params["id"])
        return JSONResponse({"ok": True})

    async def suggest(self, request: Request) -> Response:
        """What a Knowledge Base is about, written by the model from the list of what is in it. Nothing is saved."""
        body = await self.body_of(request)
        try:
            return JSONResponse({"about": await self.describer.of_folder(request.state.shelf, str(body.get("path") or ""))})
        except TimeoutError:
            raise HTTPException(504, "The model took too long.") from None

    async def mark(self, request: Request) -> Response:
        """Makes a folder a Knowledge Base, or an ordinary folder again."""
        body = await self.body_of(request)
        await self._on(request, knowledge.mark, body.get("path"), body.get("on") is not False, body.get("about"), body.get("listed"))
        return JSONResponse({"ok": True})

    async def attach(self, request: Request) -> Response:
        """The item as a file for a message. It keeps its id, so that both are known to be the same."""
        item = await self._shown(request, request.path_params["id"])
        name = PurePosixPath(item["path"]).name
        part = {"type": "file", "name": name, "text": item["text"]} if item["kind"] == "text" else {"type": "image", "name": name, "url": item["url"]}
        return JSONResponse({**part, "id": item["id"]})

    def routes(self) -> list[Route]:
        return [
            Route("/api/library", self.all),
            Route("/api/library", self.add, methods=["POST"]),
            Route("/api/library/names", self.names),
            Route("/api/library/search", self.find),
            Route("/api/library/restore", self.restore, methods=["POST"]),
            Route("/api/library/remove", self.remove, methods=["POST"]),
            Route("/api/library/folders", self.folders, methods=["POST", "PATCH", "DELETE"]),
            Route("/api/library/knowledge", self.mark, methods=["PUT"]),
            Route("/api/library/knowledge/suggest", self.suggest, methods=["POST"]),
            Route("/api/library/move", self.move, methods=["POST"]),
            Route("/api/library/copy", self.copy, methods=["POST"]),
            Route("/api/library/order", self.order, methods=["PUT"]),
            Route("/api/library/describing", self.describing),
            Route("/api/library/{id}/describe", self.describe, methods=["POST"]),
            Route("/api/library/{id}", self.one),
            Route("/api/library/{id}", self.change, methods=["PATCH"]),
            Route("/api/library/{id}", self.delete, methods=["DELETE"]),
            Route("/api/library/{id}/attach", self.attach, methods=["POST"]),
            Route("/api/library/{id}/file", self.download),
        ]
