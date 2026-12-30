"""What the page does with the Library. Everything here is an act of the user, and about the Library that `users._shelf` found for the request."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import attachments, describing, gallery, knowledge, library, library_tags, media, store, usage, users
from .config import Config
from .db import Database

Body = Callable[[Request], Awaitable[dict[str, Any]]]


def _names(body: dict[str, Any], key: str, empty: bool = False) -> list[str]:
    given = body.get(key, [] if empty else None)
    if not isinstance(given, list) or not (given or empty) or not all(isinstance(one, str) for one in given):
        raise HTTPException(400, f"{key} must be a list of names")
    return given


async def _nobody() -> None:
    pass


class LibraryApi:
    def __init__(
        self, db: Database, config: Config, body_of: Body, tidy: Callable[..., Any], describer: describing.Describer
    ):
        self.describer = describer
        self.changed: Callable[[], Awaitable[None]] = _nobody  # Set by the app: chats may have this text in full.
        self.in_use: Callable[
            [], Awaitable[set[str]]
        ]  # The names of all pictures that something still needs. Set by the app.
        self.db, self.folder, self.media_dir, self.body_of, self.tidy = (
            db,
            config.library_dir,
            config.media_dir,
            body_of,
            tidy,
        )

    async def _on(self, request: Request, work: Callable[..., Any], *args: Any, **more: Any) -> Any:
        def there(c):
            with library.on(c, request.state.shelf):
                return work(c, *args, **more)

        return await self.db.run(there)

    def _titles(self, c, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        titles = {
            r["id"]: r["title"]
            for r in c.execute("SELECT id, title FROM chats WHERE id IN (SELECT chat_id FROM library_items)")
        }
        # What is in "All workspaces" is seen without the password of the workspace it came from, so it does not say where that was.
        shut = {
            r["id"]
            for r in c.execute(
                "SELECT c.id FROM chats c JOIN workspaces w ON w.id = c.workspace_id WHERE w.password IS NOT NULL"
            )
        }
        return [
            {**i, "chat_id": None, "chat_title": None}
            if i["chat_id"] in shut and library.in_shared(i["path"])
            else {**i, "chat_title": titles.get(i["chat_id"])}
            for i in items
        ]

    async def all(self, request: Request) -> Response:
        def read(c):
            items = [
                {**i, "made": {k: True for k in ("partial", "read") if (i["made"] or {}).get(k)} or None}
                for i in library.listed(c)
            ]  # The rest is on its own page.
            folders = library.folders(c)
            if c.shared and library.ROOT not in folders:  # Also while it is empty, or nobody could put something there.
                folders.insert(0, library.ROOT)
            return {
                "items": self._titles(c, items),
                "folders": folders,
                "knowledge": knowledge.bases(c),
                "shared": bool(c.shared),
                "files": library.files_of(c),
            }

        def sizes(files):
            return {id: library.on_disk(self.folder, self.media_dir, of) for id, of in files.items()}

        told = await self._on(request, read)
        disk = await asyncio.to_thread(sizes, told.pop("files"))
        smaller = await asyncio.to_thread(media.compressed, self.media_dir)
        return JSONResponse(
            {
                **told,
                "items": [
                    {
                        **i,
                        "disk": disk.get(i["id"], 0),
                        **(
                            {"compressed": True} if i["url"] and i["url"].removeprefix("/api/media/") in smaller else {}
                        ),
                    }
                    for i in told["items"]
                ],
            }
        )

    async def pictures(self, request: Request) -> Response:
        """Only the pictures, newest first, see gallery.py."""
        words, limit = gallery.asked(request.query_params)
        found = await self._on(request, lambda c: gallery.of_library(c, self._titles(c, library.listed(c)), words))
        return JSONResponse(
            await asyncio.to_thread(gallery.page, self.media_dir, found, limit), headers={"Cache-Control": "no-store"}
        )

    async def names(self, request: Request) -> Response:
        """What can be named in a message, with the id it is kept by."""
        return JSONResponse(await self._on(request, library_tags.names))

    async def find(self, request: Request) -> Response:
        words = request.query_params.get("q", "")[:200].strip()
        if not words:
            raise HTTPException(400, "q is required")
        items = await self._on(request, library.listed)
        found, more = await asyncio.to_thread(library.search, self.folder, items, words, most=200)
        return JSONResponse(
            {
                "found": [{"id": f["item"]["id"], "places": f["places"], "lines": f["lines"][:3]} for f in found],
                "more": more,
            }
        )

    async def _shown(self, request: Request, id: str, version: str = "") -> dict[str, Any]:
        def read(c):
            item = library.find(c, id)
            return {**self._titles(c, [item])[0], "history": library.versions(c, item["id"])}

        item = await self._on(request, read)
        wanted = version or item["version"]
        if wanted not in [v["id"] for v in item["history"]]:
            raise store.NotFound("There is no such version")
        if item["url"] and media.is_smaller(
            (media.find(self.media_dir, item["url"].removeprefix("/api/media/")) or (self.media_dir,))[0]
        ):
            item["compressed"] = True
        return {
            **item,
            "text": await asyncio.to_thread(library.read, self.folder, wanted) if item["kind"] == "text" else None,
        }

    async def one(self, request: Request) -> Response:
        return JSONResponse(
            await self._shown(request, request.path_params["id"], request.query_params.get("version", ""))
        )

    async def download(self, request: Request) -> Response:
        item = await self._shown(request, request.path_params["id"], request.query_params.get("version", ""))
        name = PurePosixPath(item["path"]).name
        if item["kind"] == "image" and (found := media.find(self.media_dir, item["url"].removeprefix("/api/media/"))):
            name = media.saved_as(name, found[0])
        # Never shown as a page of this app, whatever is in it.
        headers = {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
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
            return JSONResponse(
                await self._on(request, library.add, self.folder, path, text=body["text"], about=about), status_code=201
            )
        part = await asyncio.to_thread(attachments.receive, self.media_dir, name, str(body.get("data") or ""))
        path = f"{folder}/{part['name']}"
        if part["type"] == "file":
            item = await self._on(request, library.add, self.folder, path, text=part["text"])
        else:
            file = media.find(self.media_dir, own := part["url"].removeprefix("/api/media/"))[0]
            item = await self._on(request, library.add, self.folder, path, media=own, size=file.stat().st_size)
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
        versions, names, _ = await self._on(request, usage.drop, [request.path_params["id"]])
        await self.forget(versions, names)
        return JSONResponse({"ok": True})

    async def remove(self, request: Request) -> Response:
        """Several at once. `unused`: only those that no chat uses by now."""
        body = await self.body_of(request)
        ids = set(_names(body, "ids"))

        def work(c):
            return usage.drop(
                c, [i["id"] for i in library.listed(c) if i["id"] in ids], body.get("unused") is True
            )  # One may be gone since the list was made.

        versions, names, count = await self._on(request, work)
        await self.forget(versions, names)
        return JSONResponse({"removed": count})

    async def forget(self, versions: list[str], names: set[str]) -> None:
        """The files of what was taken out of the database. A picture stays while something else needs it."""
        await asyncio.to_thread(library.clean_up, self.folder, versions)
        async with self.tidy(names=names, leaves_nothing=True):
            pass

    # --- what uses what, and what is left over ---

    @staticmethod
    def _told(c, used: dict[str, set[str]]) -> dict[str, Any]:
        """The chats of each item, with their titles. Those that this user cannot open now are only counted."""
        titles = usage.titles(c, users.Access(c, users.current()), set().union(*used.values()))
        return {
            "uses": {
                i: seen
                for i, chats in used.items()
                if (seen := sorted(chats & titles.keys(), key=lambda id: titles[id].lower()))
            },
            "hidden": {i: n for i, chats in used.items() if (n := len(chats - titles.keys()))},
            "chats": titles,
        }

    async def uses(self, request: Request) -> Response:
        who = users.current()  # The database is another thread.

        def work(c):
            with users.acting(who):
                return self._told(c, usage.of(c, library.listed(c)))

        return JSONResponse(await self._on(request, work))

    async def unused(self, request: Request) -> Response:
        return JSONResponse({"items": await self._on(request, usage.unused)})

    async def of_chat(self, chat_id: str) -> dict[str, Any]:
        """What goes with a chat and what stays. For someone who is not the owner of its Library there is nothing."""
        who = users.current()

        def work(c):
            try:
                shelf = library.open_to(c, chat_id, who.id if who else "")
            except store.NotFound:
                return {"mine": False, "go": [], "stay": [], "uses": {}, "hidden": {}, "chats": {}}
            with library.on(c, shelf), users.acting(who):
                go, stay, used = usage.of_chat(c, chat_id)
                return {"mine": True, "go": go, "stay": stay, **self._told(c, {i["id"]: used[i["id"]] for i in stay})}

        return await self.db.run(work)

    async def _strays(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            usage.strays, self.folder, self.media_dir, await self.db.run(usage.versions), await self.in_use()
        )

    async def _alone(self) -> bool:
        """Whether there is only one user. A file that nothing knows has no owner, so with more of them nobody is shown what is in it."""
        return await self.db.run(lambda c: c.execute("SELECT count(*) FROM users").fetchone()[0] == 1)

    async def disk(self, request: Request) -> Response:
        """The files on the disk against the database. Only an administrator learns what belongs to nobody."""
        admin = users.current().admin
        if request.method == "POST":
            body = await self.body_of(request)
            wanted, items = set(_names(body, "files", empty=True)), _names(body, "items", empty=True)
            if wanted and not admin:
                raise HTTPException(403, "Only an administrator can delete these files")
            here = (
                [f for f in await self._strays() if f["name"] in wanted] if wanted else []
            )  # Something may need one of them by now.
            await self.forget([f["name"] for f in here if f["kind"] == "text"], set())
            await asyncio.to_thread(
                media.remove,
                self.media_dir,
                {f["name"] for f in here if f["kind"] == "image"},
                time.time() - usage.FRESH,
            )
            gone = {i["id"] for i in await self._missing(request)}
            versions, names, count = await self._on(request, usage.drop, [i for i in items if i in gone])
            await self.forget(versions, names)
            return JSONResponse({"removed": len(here) + count})
        return JSONResponse(
            {
                "strays": await self._strays() if admin else [],
                "missing": [{**i, "keep": ""} for i in await self._missing(request)],
                "view": admin and await self._alone(),
                "all": admin,
            }
        )

    async def _missing(self, request: Request) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            usage.missing, self.folder, self.media_dir, await self._on(request, library.listed)
        )

    async def stray(self, request: Request) -> Response:
        name = request.path_params["name"]
        if not await self._alone() or not (found := next((f for f in await self._strays() if f["name"] == name), None)):
            raise HTTPException(404, "Not found")
        if found["kind"] == "text":
            return JSONResponse(
                {"text": await asyncio.to_thread(usage.start_of, self.folder, name)},
                headers={"Cache-Control": "no-store"},
            )
        path, kind = media.find(self.media_dir, name)
        return FileResponse(path, media_type=kind, headers={"Cache-Control": "no-store"})

    async def folders(self, request: Request) -> Response:
        body = await self.body_of(request)
        path = body.get("path")

        def work(c):
            if request.method == "POST":
                return {"path": library.make_folder(c, path)}
            if request.method == "PATCH":
                to = library.free_folder(c, body.get("to")) if body.get("clash") == "number" else body.get("to")
                return {"path": library.move_folder(c, path, to, merge=body.get("clash") == "merge")}
            versions, names, count = usage.drop(c, library.drop_folder(c, path))
            return {"deleted": count, "gone": (versions, names)}

        done = await self._on(request, work)
        if gone := done.pop("gone", None):
            await self.forget(*gone)
        return JSONResponse(done)

    async def move(self, request: Request) -> Response:
        """An item or a folder goes to the Library of another workspace of this user."""
        body, who = await self.body_of(request), users.current()

        def work(c):
            to = str(body.get("to") or "")
            users.Access(c, who).need("workspace", to, users.OWN)
            return library.transfer(
                c,
                to,
                item=str(body.get("id") or ""),
                folder=str(body.get("folder") or ""),
                number=body.get("clash") == "number",
            )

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
            return JSONResponse(
                {"about": await self.describer.of_folder(request.state.shelf, str(body.get("path") or ""))}
            )
        except TimeoutError:
            raise HTTPException(504, "The model took too long.") from None

    async def mark(self, request: Request) -> Response:
        """Makes a folder a Knowledge Base, or an ordinary folder again."""
        body = await self.body_of(request)
        await self._on(
            request,
            knowledge.mark,
            body.get("path"),
            body.get("on") is not False,
            body.get("about"),
            body.get("listed"),
        )
        return JSONResponse({"ok": True})

    async def attach(self, request: Request) -> Response:
        """The item as a file for a message. It keeps its id, so that both are known to be the same."""
        item = await self._shown(request, request.path_params["id"])
        name = PurePosixPath(item["path"]).name
        part = (
            {"type": "file", "name": name, "text": item["text"]}
            if item["kind"] == "text"
            else {"type": "image", "name": name, "url": item["url"]}
        )
        return JSONResponse({**part, "id": item["id"]})

    def routes(self) -> list[Route]:
        return [
            Route("/api/library", self.all),
            Route("/api/library", self.add, methods=["POST"]),
            Route("/api/library/names", self.names),
            Route("/api/library/pictures", self.pictures),
            Route("/api/library/search", self.find),
            Route("/api/library/uses", self.uses),
            Route("/api/library/unused", self.unused),
            Route("/api/library/disk", self.disk, methods=["GET", "POST"]),
            Route("/api/library/disk/{name}", self.stray),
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
