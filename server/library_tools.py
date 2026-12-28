"""The Library for the model. What the files are and where they are is in library.py."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from . import knowledge, library, media, pictures, store, usage, users
from .asking import Ask, Call
from .db import Database
from .prompt import TOOL_SIDE
from .tools import Tool, ToolError, ToolResult, read_on

ID = "library"
IMAGES, LISTED = 10, 100
ITEM = {"type": "string", "description": "Its path, such as notes/plan.md, or its id"}
WRITES = {
    "write_item",
    "edit_item",
    "move_item",
    "create_folder",
    "delete_item",
    "delete_folder",
    "describe_item",
    "order_items",
}


def _line(item: dict[str, Any]) -> str:
    """One item in a list."""
    what = f"image, {item['size'] // 1024 + 1:,} KB" if item["kind"] == "image" else f"{item['size']:,} characters"
    if (item["made"] or {}).get("partial"):
        what += ", not finished"
    about = (
        item["about"]
        or item["summary"]
        or (f"starts with: {item['start'][:100]}" if item["start"] else "")
        or (
            f"made from the prompt: {' '.join(prompt.split())[:160]}"
            if (prompt := (item.get("made") or {}).get("prompt"))
            else ""
        )
    )
    return (
        f"- {item['path']} (id {item['id']}, {what}, {datetime.fromtimestamp(item['updated_at'] / 1000):%Y-%m-%d})"
        + (f": {about}" if about else "")
        + (f" [{item['tags']}]" if item["tags"] else "")
    )


def _from(item: dict[str, Any]) -> str:
    """Who it is from."""
    if made := item.get("made"):
        return f"a picture made with {made.get('title') or 'a plugin'}"
    return (
        "attached to a chat"
        if item["origin"] == "attached" and item["versions"] == 1
        else "written by you"
        if item["by"] == "model"
        else "from the user"
    )


def _whole(args: dict[str, Any], key: str, default: int, least: int, most: int) -> int:
    try:
        return max(least, min(most, int(args[key]))) if args.get(key) is not None else default
    except (TypeError, ValueError):
        raise ToolError(f"{key} must be a whole number.") from None


class _Closed:
    """In a chat of someone else, whose Library is only for them."""

    id, title = ID, "Library"

    def tools(self) -> list[Tool]:
        return []

    def notes(self) -> str:
        return ""


class LibraryTools:
    id, title = ID, "Library"

    def __init__(self, db: Database, folder: Path, media_dir: Path):
        self.db, self.folder, self.media_dir = db, folder, media_dir
        self.forget: Callable[
            [list[str], set[str]], Awaitable[None]
        ]  # Deletes the files of what was taken out. Set by the app.

    async def _on(self, call: Call, work: Callable[..., Any], *args: Any) -> Any:
        """In the Library of the workspace this chat is in, and only for its owner."""
        who = users.current()

        def there(c):
            with library.on(c, library.open_to(c, call.chat_id, who.id if who else "")):
                return work(c, *args)

        return await self.db.run(there)

    async def in_chat(self, chat: dict[str, Any]) -> LibraryTools | _Closed:
        who = users.current()
        mine = await self.db.run(lambda c: library.owner_of(c, chat["workspace_id"]) == (who.id if who else ""))
        return self if mine else _Closed()

    def tools(self) -> list[Tool]:
        def tool(
            name: str,
            description: str,
            needed: list[str],
            free: bool = True,
            vision: bool = False,
            **properties: dict[str, Any],
        ) -> Tool:
            return Tool(
                ID,
                name,
                description,
                {"type": "object", **({"required": needed} if needed else {}), "properties": properties},
                vision,
                free,
            )

        text, flag, number = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}
        return [
            tool(
                "list_items",
                "List a folder of the Library, like ls: the folders in it, and its items with a line about each.",
                [],
                folder={**text, "description": "Which folder. Default: the top one."},
                all={**flag, "description": "Also everything in the folders below, as one list"},
                offset={**number, "description": "How many to skip, for the next page"},
            ),
            tool(
                "search_items",
                "Find text in the items of the Library, like grep. Also finds items by their name, description and tags. Capitals make no difference.",
                ["text"],
                text={**text, "description": "The words, exactly as they stand there"},
                pattern={**flag, "description": "text is a regular expression"},
                folder={**text, "description": "Only in this folder"},
                item={**text, "description": "Only in this item"},
                around={**number, "description": "Lines to show before and after each place, up to 10. Default 1."},
            ),
            tool(
                "view_item",
                "Read a text in the Library. A long one comes in pieces.",
                ["item"],
                item=ITEM,
                from_line={**number, "description": "Line to start at. Default 1."},
                from_character={**number, "description": "Where to start in that line, for very long lines"},
            ),
            tool(
                "view_image",
                f"Look at up to {IMAGES} images in the Library.",
                ["items"],
                vision=True,
                items={"type": "array", "items": ITEM, "minItems": 1, "maxItems": IMAGES},
            ),
            tool(
                "write_item",
                (
                    "Write a text to the Library. Use it for what the user will want to keep, open or change later, such as a document, a draft or a list, and for notes to yourself. "
                    "If there is something at this path, this becomes its new version, and the old one is kept."
                ),
                ["path", "text"],
                path={**text, "description": "Folders and a name with an ending, such as stories/harbour.md"},
                text=text,
                about={**text, "description": "One sentence about what it is, for the list"},
                append={**flag, "description": "Add to the end of what is there"},
            ),
            tool(
                "edit_item",
                "Change part of a text in the Library, without writing all of it again. The old version is kept.",
                ["item", "find", "replace"],
                item=ITEM,
                find={
                    **text,
                    "description": "The part to change, exactly as it stands there, and long enough to be there only once",
                },
                replace={**text, "description": "What goes in its place"},
                all={**flag, "description": "Change every place"},
            ),
            tool(
                "move_item",
                "Rename an item or a folder of the Library, or put it in another folder.",
                ["item", "to"],
                item=ITEM,
                to={**text, "description": "The new path. One that ends with / is a folder to put it in."},
            ),
            tool(
                "order_items",
                "Put the items and folders in a folder of the Library in an order. New ones follow at the end.",
                ["items"],
                folder={**text, "description": "Default: the top one"},
                items={
                    "type": "array",
                    "items": text,
                    "description": "Their names, first to last. The ones you leave out follow as they were. Empty: all by name again.",
                },
            ),
            tool(
                "describe_item",
                "Change the line about an item that the list of the Library shows.",
                ["item", "about"],
                item=ITEM,
                about={**text, "description": "One sentence about what it is"},
            ),
            tool(
                "create_folder",
                "Make an empty folder in the Library. Writing an item makes its folders by itself.",
                ["path"],
                path=text,
            ),
            tool(
                "delete_item",
                "Delete an item of the Library with all its versions, for good. The user is asked first.",
                ["item"],
                free=False,
                item=ITEM,
            ),
            tool(
                "delete_folder",
                "Delete a folder of the Library with everything in it, for good. The user is asked first.",
                ["path"],
                free=False,
                path=text,
            ),
        ]

    def notes(self) -> str:
        return (
            "The Library holds files that belong to this app: what the user attached to messages, what they put there, and what you wrote. It is shared by all chats of this workspace and is not a folder on the computer. "
            f"What is in {library.ROOT}/ is there in the user's other workspaces too: write there only what they want everywhere. "
            "The user can open, change and download everything in it. After you wrote something there, name it in your reply and do not repeat the text."
        )

    async def ask(self, call: Call) -> Ask | None:
        if call.tool in WRITES:
            try:
                if ask := await self._on(call, self._about_shared, call):
                    return ask
                if call.tool in ("write_item", "edit_item", "move_item", "describe_item"):
                    return await self._on(call, self._about_knowledge, call)
            except store.NotFound:
                return None
        if call.tool == "delete_item":
            try:
                item = await self._on(call, library.find, call.args.get("item"))
            except (store.NotFound, store.Invalid):
                return None
            return Ask(f"This deletes {item['path']} from the Library for good, with all its versions.", always=False)
        if call.tool != "delete_folder":
            return None
        try:
            path, items = await self._on(
                call, lambda c: (path := library.known_folder(c, call.args.get("path")), library.listed(c, path))
            )
        except (store.NotFound, store.Invalid):
            return None  # The call itself says what is wrong.
        return Ask(
            f"This deletes the folder {path} of the Library with {len(items)} item{'s' * (len(items) != 1)}, for good.",
            details=[i["path"] for i in items[:20]] + ([f"… and {len(items) - 20} more"] if len(items) > 20 else []),
            always=False,
        )

    @staticmethod
    def _touches_shared(c, args: dict[str, Any]) -> bool:
        """Whether a call changes something in "All workspaces", by a path or by an id."""
        for key in ("path", "item", "to", "folder"):
            try:
                if library.in_shared(library.clean_path(args.get(key))) or library.in_shared(
                    library.find(c, args.get(key))["path"]
                ):
                    return True
            except (store.NotFound, store.Invalid):  # A bad name is refused by the call itself.
                pass
        return False

    def _about_shared(self, c, call: Call) -> Ask | None:
        way = store.get_settings(c, library.owner_of(c, c.shelf))["library_shared"]
        if way == "never" or not self._touches_shared(c, call.args):
            return None
        shut = c.execute("SELECT 1 FROM workspaces WHERE id = ? AND password IS NOT NULL", (c.shelf,)).fetchone()
        if way == "allow" and not shut:
            return None
        return Ask(
            f"This changes “{library.ROOT}” in your Library, which is there in each of your workspaces."
            + (" This workspace has a password, and what is there can be seen without it." if shut else ""),
            always=False,
        )

    @staticmethod
    def _about_knowledge(c, call: Call) -> Ask | None:
        """What the model is told to rely on is only changed with the user's word."""
        if not (bases := knowledge.bases(c)):
            return None
        paths = []
        for key in ("path", "item", "to"):
            try:  # A bad name is refused by the call itself.
                paths.append(library.clean_path(call.args.get(key)))
                paths.append(library.find(c, call.args.get(key))["path"])
            except (store.NotFound, store.Invalid):
                pass
        found = next((b for p in paths if (b := knowledge.of(p + "/", bases))), None)
        return (
            Ask(
                f"This changes your Knowledge Base {found['path']}, which the model relies on in other chats.",
                always=False,
            )
            if found
            else None
        )

    async def run(self, call: Call) -> ToolResult:
        try:
            if call.tool in WRITES:
                if (await self.db.run(store.get_chat, call.chat_id))["temporary"]:
                    raise ToolError(
                        "Nothing is saved from this chat, so you can only read in the Library. Give the text in your reply instead."
                    )
                if call.tool in ("delete_item", "delete_folder"):
                    return await self._delete(call)
                return await self._on(call, self._write, call)
            return await self._read(call)
        except (store.NotFound, store.Invalid) as error:
            raise ToolError(f"{str(error).rstrip('.')}.") from None

    async def _delete(self, call: Call) -> ToolResult:
        def work(c):
            if call.tool == "delete_item":
                item = library.find(c, call.args.get("item"))
                return f"Deleted {item['path']}.", usage.drop(c, [item["id"]])
            gone = usage.drop(c, library.drop_folder(c, call.args.get("path")))
            return f"Deleted the folder with {gone[2]} items.", gone

        said, (versions, names, _) = await self._on(call, work)
        await self.forget(versions, names)
        return ToolResult(said)

    # --- reading ----------------------------------------------------------

    async def _read(self, call: Call) -> ToolResult:
        args = call.args
        page = (call.page or (await self.db.run(store.settings_for, call.chat_id))["tool_result_limit"]) - 300

        if call.tool == "list_items" and args.get("all") is not True:

            def look(c):
                folder = library.clean_path(args.get("folder") or "", empty=True)
                return library.inside(c, folder and library.known_folder(c, folder))

            below, items = await self._on(call, look)
            return ToolResult(
                self._listed(
                    items,
                    args,
                    page,
                    [f"- {path}/ (folder, {count} item{'s' * (count != 1)})" for path, count in below],
                )
            )

        def choose(c) -> list[dict[str, Any]]:
            if call.tool in ("view_item", "view_image"):
                given = args.get("item") if call.tool == "view_item" else args.get("items") or args.get("item")
                given = given[:IMAGES] if isinstance(given, list) else [given]
                return [library.find(c, one) for one in given]
            if args.get("item"):
                return [library.find(c, args["item"])]
            folder = library.clean_path(args.get("folder") or "", empty=True)
            return library.listed(c, folder and library.known_folder(c, folder))

        items = await self._on(call, choose)
        if call.tool == "list_items":
            return ToolResult(self._listed(items, args, page))
        if call.tool == "search_items":
            items.sort(key=lambda i: library.in_shared(i["path"]))  # What this workspace says goes first.
            words = args.get("text")
            if not isinstance(words, str) or not words.strip() or len(words) > 500:
                raise ToolError("text must be what to look for, at most 500 characters.")
            found, more = await asyncio.to_thread(
                library.search, self.folder, items, words, args.get("pattern") is True, _whole(args, "around", 1, 0, 10)
            )
            return ToolResult(self._found(found, more, page))
        if call.tool == "view_image":
            return await asyncio.to_thread(self._look, items)
        if items[0]["kind"] == "image":
            raise ToolError("This is an image. Look at it with view_image.")
        return ToolResult(
            self._piece(items[0], await asyncio.to_thread(library.read, self.folder, items[0]["version"]), args, page)
        )

    @staticmethod
    def _listed(items: list[dict[str, Any]], args: dict[str, Any], page: int, folders: list[str] | None = None) -> str:
        offset = _whole(args, "offset", 0, 0, 10**9)
        whole = [*(folders or []), *items]
        lines, size = [], 0
        for one in whole[offset : offset + LISTED]:
            lines.append(one if isinstance(one, str) else _line(one))
            size += len(lines[-1]) + 1
            if size > page:
                lines.pop()
                break
        if not lines:
            return "There is nothing here." if not offset else "There are no more items."
        after = offset + len(lines)
        return "\n".join(lines) + (
            f"\n\n{len(whole) - after} more. Call again with offset {after}." if after < len(whole) else ""
        )

    @staticmethod
    def _found(found: list[dict[str, Any]], more: bool, page: int) -> str:
        out, size = [], 0
        for one in found:
            item, last, lines = one["item"], None, []
            for line in one["lines"]:
                if last is not None and line["line"] > last + 1:
                    lines.append("  ...")
                lines.append(f"  {line['line']}{':' if line['hit'] else '-'} {line['text']}")
                last = line["line"]
            first = next((x["line"] for x in one["lines"] if x["hit"]), None)
            hint = (
                read_on(ID, "view_image", "To look at it", items=[item["id"]])
                if item["kind"] == "image"
                else read_on(ID, "view_item", item=item["id"], from_line=first)
            )
            out.append(
                "\n".join(
                    [
                        f"Library: {item['path']} (id {item['id']}, {_from(item)})"
                        + (
                            f", {one['places']} place{'s' * (one['places'] != 1)}"
                            if lines
                            else f", by its name{f': {about}' if (about := item['about'] or item['summary']) else ''}"
                        ),
                        *lines,
                        hint,
                    ]
                )
            )
            size += len(out[-1])
            if size > page:
                out[-1] = out[-1][: max(0, len(out[-1]) - (size - page))] + "…"
                more = True
                break
        if not out:
            return "Nothing was found. Try fewer or other words."
        return "\n\n".join(out) + (
            "\n\nThere may be more. Search for something more exact, or in one folder or item." if more else ""
        )

    @staticmethod
    def _piece(item: dict[str, Any], text: str, args: dict[str, Any], page: int) -> str:
        lines = text.split("\n")
        first, inside = _whole(args, "from_line", 1, 1, 10**9), _whole(args, "from_character", 0, 0, 10**9)
        if first > len(lines):
            raise ToolError(f"This text has only {len(lines):,} lines.")
        rest = "\n".join([lines[first - 1][inside:], *lines[first:]])
        head = f"{item['path']} (id {item['id']})"
        share = (
            f"about {round(100 * (len(text) - len(rest) + page) / len(text))}% of it with what comes before"
            if len(rest) > page
            else ""
        )
        if len(rest) <= page:
            return (
                f"{head}, all of it:" if first == 1 and not inside else f"{head}, line {first:,} to the end:"
            ) + f"\n\n{rest}"
        end = rest.rfind("\n", 0, page)
        if end <= 0:  # One line that is longer than a piece.
            return f"{head}, part of line {first:,} of {len(lines):,}, {share}:\n\n{rest[:page]}\n\n{read_on(ID, 'view_item', 'Goes on. Next', item=item['id'], from_line=first, from_character=inside + page)}"
        last = first + rest.count("\n", 0, end)
        return f"{head}, lines {first:,} to {last:,} of {len(lines):,}, {share}:\n\n{rest[:end]}\n\n{read_on(ID, 'view_item', 'Goes on. Next', item=item['id'], from_line=last + 1)}"

    def _look(self, items: list[dict[str, Any]]) -> ToolResult:
        lines, images = [], []
        for item in items:
            try:
                found = media.find(self.media_dir, item["url"].removeprefix("/api/media/")) if item["url"] else None
                if not found:
                    raise pictures.Unreadable("It is not an image." if not item["url"] else "Its file is missing.")
                images.append(pictures.scaled(found[0], TOOL_SIDE))
                lines.append(
                    f"Image {len(images)}: {item['path']}. Its address for an openui-lang block: {item['url']}"
                    + (f"\n{how}" if (how := library.how_made(item)) else "")
                )
            except pictures.Unreadable as error:
                lines.append(f"Not shown: {item['path']}. {error}")
        return ToolResult("\n".join(lines), images, error=not images, captioned=True)

    # --- writing ----------------------------------------------------------

    def _write(self, c, call: Call) -> ToolResult:
        args, tool = call.args, call.tool
        if store.get_settings(c, library.owner_of(c, c.shelf))["library_shared"] == "never" and self._touches_shared(
            c, args
        ):
            raise ToolError(f"The user does not let you change {library.ROOT}. Use another folder of the Library.")

        def done(item: dict[str, Any], what: str) -> ToolResult:
            return ToolResult(
                f"{what} {item['path']} (id {item['id']}).", data={"item": {k: item[k] for k in ("id", "path", "kind")}}
            )

        if tool == "write_item":
            if not isinstance(text := args.get("text"), str):
                raise ToolError("text must be the text to write.")
            path = library.clean_path(args.get("path"))
            try:
                old = library.find(c, path)
            except store.NotFound:
                return done(
                    library.add(
                        c, self.folder, path, text=text, about=args.get("about"), origin="model", chat_id=call.chat_id
                    ),
                    "Written to",
                )
            if args.get("append") is True and old["kind"] == "text":
                before = library.read(self.folder, old["version"])
                text = before + ("" if before.endswith("\n") or text.startswith("\n") else "\n") + text
            new = library.write(c, self.folder, old["id"], text, "model")
            if args.get("about"):
                library.describe(c, old["id"], args["about"])
            return done(new, "Written to" if new["version"] != old["version"] else "Nothing changed in")
        if tool == "edit_item":
            old, find, put = library.find(c, args.get("item")), args.get("find"), args.get("replace")
            if not isinstance(find, str) or not find or not isinstance(put, str):
                raise ToolError("find and replace must be texts, and find cannot be empty.")
            if old["kind"] != "text":
                raise ToolError("This is an image and has no text to change.")
            text = library.read(self.folder, old["version"])
            places = text.count(find)
            if not places:
                raise ToolError(
                    "This part is not in the text. It must be exactly the same, with spaces and line breaks. Read it with view_item."
                )
            if places > 1 and args.get("all") is not True:
                raise ToolError(
                    f"This part is there {places} times. Give more of the text around it, or set all to true."
                )
            return done(
                library.write(c, self.folder, old["id"], text.replace(find, put), "model"),
                f"Changed {places} places in" if places > 1 else "Changed",
            )
        if tool == "move_item":
            try:
                return done(library.move(c, args.get("item"), args.get("to")), "It is now")
            except store.NotFound:
                source = library.known_folder(c, args.get("item"))
                to = str(args.get("to") or "")
                to = to + source.rsplit("/", 1)[-1] if to.endswith("/") else to
                return ToolResult(f"The folder is now {library.move_folder(c, source, to)}.")
        if tool == "order_items":
            if not isinstance(names := args.get("items"), list):
                raise ToolError("items must be a list of names.")
            return ToolResult(
                "The order is now:\n"
                + "\n".join(
                    f"{n}. {name}" for n, name in enumerate(library.arrange(c, args.get("folder") or "", names), 1)
                )
            )
        if tool == "describe_item":
            return done(library.describe(c, args.get("item"), args.get("about")), "Described")
        if tool == "create_folder":
            return ToolResult(f"There is now a folder {library.make_folder(c, args.get('path'))}.")
        raise ToolError("There is no such tool.")
