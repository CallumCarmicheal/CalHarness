"""Knowledge Bases: folders of the Library whose texts the model can search by meaning of words and open in parts.

The articles are ordinary items of the Library, so they have its versions and are changed there. This file adds the marks on
folders and an index of the sections, and offers `search` and `open` to the model.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

from . import library, store, users
from .asking import Call
from .db import Database
from .store import now
from .tools import CHARS_PER_TOKEN, Tool, ToolError, ToolResult, read_on

Conn = sqlite3.Connection
ID = "knowledge"
SHOWN = 6000  # Characters of an article that are given at first.
FOUND, PER_ARTICLE, PIECE = 8, 3, 1800
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
# Words of a question that say nothing about its subject. In a small collection the index cannot tell by itself.
FILLER = set(
    "a an and are as at be but by can could did do does for from had has have how i if in into is it its me my of on or our should so that the their them then there these "
    "they this to was we what when where which who why will with would you your".split()
)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


# --- articles -------------------------------------------------------------


def front(text: str) -> tuple[dict[str, str], str]:
    """Simple `name: value` lines between --- at the top, as skills have them, and the rest."""
    if not (m := re.match(r"---\s*\n(.*?)\n---\s*(?:\n|$)", text[:20_000], re.S)):
        return {}, text
    found = re.findall(r"^([\w-]+):[ \t]*(.+)$", m[1], re.M)
    return {k.lower(): v.strip().strip("\"'") for k, v in found}, text[m.end() :]


def sections(text: str) -> list[tuple[str, int, int]]:
    """Heading, start and end of each part of a text. The part before the first heading has none."""
    out, at, start, heading, fence = [], 0, 0, "", ""
    for line in text.split("\n"):
        mark = FENCE.match(line)
        if mark and not fence:
            fence = mark[1]
        elif mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence):
            fence = ""
        elif not fence and (m := HEADING.match(line)):
            if text[start:at].strip():
                out.append((heading, start, at))
            heading, start = m[2], at
        at += len(line) + 1
    if text[start:].strip():
        out.append((heading, start, len(text)))
    return out


def title_of(path: str, text: str) -> str:
    facts, rest = front(text)
    first = next((m for line in rest[:2000].split("\n") if (m := HEADING.match(line))), None)
    name = PurePosixPath(path)
    return (facts.get("name") or (first and len(first[1]) == 1 and first[2]) or name.stem)[:200]


def _pieces(text: str) -> list[str]:
    """Short enough that the place that fits can be told from the rest of a long section."""
    out, piece = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        if piece and len(piece) + len(paragraph) > PIECE:
            out.append(piece)
            piece = ""
        piece += ("\n\n" if piece else "") + paragraph
        while len(piece) > PIECE * 2:
            out.append(piece[:PIECE])
            piece = piece[PIECE:]
    return [*out, piece] if piece.strip() else out


# --- which folders --------------------------------------------------------


def bases(c: Conn) -> list[dict[str, Any]]:
    """The marked folders that are there. One that was deleted keeps its mark, for when it is restored."""
    known = {f.lower() for f in library.folders(c)}
    return [
        {**dict(r), "listed": bool(r["listed"])}
        for r in c.execute(
            "SELECT path, about, listed FROM knowledge WHERE on_shelf(workspace_id) ORDER BY path COLLATE NOCASE"
        )
        if r["path"].lower() in known
    ]


def mark(c: Conn, path: Any, on: bool, about: Any = None, listed: Any = None) -> None:
    path = library.known_folder(c, path)
    if not on:
        c.execute("DELETE FROM knowledge WHERE workspace_id = spot(path) AND path = ?", (path,))
        return
    c.execute(
        "INSERT OR IGNORE INTO knowledge(workspace_id, path, created_at) VALUES (spot(?1), ?1, ?2)", (path, now())
    )
    if about is not None:
        c.execute(
            "UPDATE knowledge SET about = ? WHERE workspace_id = spot(path) AND path = ?",
            (" ".join(str(about).split())[: library.ABOUT], path),
        )
    if listed is not None:
        c.execute(
            "UPDATE knowledge SET listed = ? WHERE workspace_id = spot(path) AND path = ?", (int(bool(listed)), path)
        )


def of(path: str, among: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The base this item is in."""
    return next(
        (b for b in sorted(among, key=lambda b: -len(b["path"])) if path.lower().startswith(b["path"].lower() + "/")),
        None,
    )


def for_chat(c: Conn, chat: dict[str, Any]) -> list[dict[str, Any]]:
    place = c.execute("SELECT knowledge_off FROM workspaces WHERE id = ?", (chat["workspace_id"],)).fetchone()
    off = {
        p.lower()
        for p in [*chat["overrides"].get("knowledge_off", []), *json.loads(place and place["knowledge_off"] or "[]")]
    }
    return [b for b in bases(c) if b["path"].lower() not in off]


def always(c: Conn, folder: Path, chat: dict[str, Any], user: str) -> list[dict[str, Any]]:
    """Articles that this chat gets in full, from the Knowledge Bases it uses."""
    try:
        shelf = library.open_to(c, chat["id"], user)
    except store.NotFound:  # A chat of someone else.
        return []
    with library.on(c, shelf):
        mine, out = for_chat(c, chat), []
        for item in library.listed(c) if mine else []:
            if item["always"] and item["kind"] == "text" and of(item["path"], mine):
                try:
                    out.append({"id": item["id"], "path": item["path"], "text": library.read(folder, item["version"])})
                except store.NotFound:
                    continue
        return sorted(out, key=lambda a: a["path"].lower())


# --- index ----------------------------------------------------------------


def refresh(c: Conn, folder: Path) -> dict[str, dict[str, Any]]:
    """Brings the index up to date for this Library and gives what is in it, by item."""
    marked = bases(c)
    there = {i["id"]: i for i in library.listed(c) if i["kind"] == "text" and of(i["path"], marked)} if marked else {}
    known = {
        r["item_id"]: dict(r)
        for r in c.execute(
            "SELECT * FROM knowledge_indexed WHERE item_id NOT IN (SELECT id FROM library_items WHERE NOT on_shelf(workspace_id))"
        )
    }
    for id, old in known.items():
        if id not in there or there[id]["version"] != old["version"] or there[id]["path"] != old["path"]:
            c.execute("DELETE FROM knowledge_sections WHERE item_id = ?", (id,))
            c.execute("DELETE FROM knowledge_indexed WHERE item_id = ?", (id,))
    for id, item in there.items():
        if id in known and known[id]["version"] == item["version"] and known[id]["path"] == item["path"]:
            continue
        try:
            text = library.read(folder, item["version"])
        except store.NotFound:
            text = ""
        title = title_of(item["path"], text)
        c.execute(
            "INSERT INTO knowledge_indexed(item_id, version, path, title, about) VALUES (?, ?, ?, ?, ?)",
            (id, item["version"], item["path"], title, front(text)[0].get("description", "")[: library.ABOUT]),
        )
        text = front(text)[1]
        for heading, start, end in sections(text):
            c.executemany(
                "INSERT INTO knowledge_sections(title, heading, text, item_id) VALUES (?, ?, ?, ?)",
                [(title, heading, piece, id) for piece in _pieces(text[start:end])],
            )
    return {
        r["item_id"]: {
            **dict(r),
            "about": there[r["item_id"]]["about"] or r["about"],
            "size": there[r["item_id"]]["size"],
        }
        for r in c.execute("SELECT * FROM knowledge_indexed")
        if r["item_id"] in there
    }


MINE = "item_id IN (SELECT id FROM library_items WHERE on_shelf(workspace_id))"


def search(c: Conn, articles: dict[str, dict[str, Any]], words: str) -> list[dict[str, Any]]:
    """The parts that fit best. Not every word has to be there, so a question works too."""
    terms = list(dict.fromkeys(re.findall(r"\w+", words.lower())))[:24]
    terms = [t for t in terms if t not in FILLER] or terms
    if not terms:
        return []
    select = "SELECT item_id, heading, text, snippet(knowledge_sections, 2, '', '', '…', 40) AS place FROM knowledge_sections"
    rows = c.execute(
        f"{select} WHERE knowledge_sections MATCH ? AND {MINE} ORDER BY bm25(knowledge_sections, 6, 4, 1) LIMIT 200",
        (" OR ".join(f'"{t}"' for t in terms),),
    ).fetchall()
    if not rows:  # Parts of words, and languages that are written without spaces.
        fits = " OR ".join("instr(lower(title || ' ' || heading || ' ' || text), ?)" for _ in terms)
        rows = [
            {**dict(r), "place": _around(r["text"], terms)}
            for r in c.execute(f"{select} WHERE ({fits}) AND {MINE} LIMIT 200", terms)
        ]
    out, count, seen = [], Counter(), set()
    for r in rows:
        key = (r["item_id"], r["heading"])
        if r["item_id"] not in articles or key in seen or count[r["item_id"]] == PER_ARTICLE:
            continue
        seen.add(key)
        count[r["item_id"]] += 1
        out.append(
            {"article": articles[r["item_id"]], "heading": r["heading"], "place": " ".join(r["place"].split())[:400]}
        )
        if len(out) == FOUND:
            break
    return sorted(out, key=lambda f: library.in_shared(f["article"]["path"]))  # What this workspace says goes first.


def _around(text: str, terms: list[str]) -> str:
    at = max(0, min((found for t in terms if (found := text.lower().find(t)) >= 0), default=0) - 80)
    return ("…" if at else "") + text[at : at + 300]


# --- tools ----------------------------------------------------------------


class Knowledge:
    id, title = ID, "Knowledge Base"

    def __init__(self, db: Database, folder: Path):
        self.db, self.folder = db, folder

    def tools(self) -> list[Tool]:
        return [
            Tool(
                ID,
                "search",
                (
                    "Search the Knowledge Base for a subject or a question. Gives the parts of articles that fit best. Look here first when a question touches one of its subjects."
                ),
                {
                    "type": "object",
                    "required": ["query"],
                    "properties": {
                        "query": {"type": "string", "description": "The words that matter, or the question"},
                        "base": {
                            "type": "string",
                            "description": "Only this one, by its name in the list. Default: all.",
                        },
                    },
                },
                free=True,
            ),
            Tool(
                ID,
                "open",
                (
                    f"Read an article of the Knowledge Base. A long one is cut after {SHOWN:,} characters, and the answer says how to go on."
                ),
                {
                    "type": "object",
                    "required": ["article"],
                    "properties": {
                        "article": {"type": "string", "description": "Its id, as a search gives it"},
                        "section": {"type": "string", "description": "Only the part with this heading"},
                        "offset": {"type": "integer", "description": "Character to go on from"},
                        "full": {
                            "type": "boolean",
                            "description": "All of it at once, if that fits. Only when you need the whole article.",
                        },
                    },
                },
                free=True,
            ),
        ]

    def notes(self) -> str:
        return ""

    async def in_chat(self, chat: dict[str, Any]) -> _InChat:
        def read(c):
            try:
                shelf = library.open_to(c, chat["id"], who.id if who else "")
            except store.NotFound:  # A chat of someone else.
                return [], []
            with library.on(c, shelf):
                mine = for_chat(c, chat)
                return mine, [
                    (b, a)
                    for a in (refresh(c, self.folder).values() if any(b["listed"] for b in mine) else [])
                    if (b := of(a["path"], mine)) and b["listed"]
                ]

        who = users.current()

        return _InChat(self, *await self.db.run(read))

    async def run(self, call: Call) -> ToolResult:
        def read(c):
            mine = for_chat(c, store.get_chat(c, call.chat_id))
            articles = {id: a for id, a in refresh(c, self.folder).items() if of(a["path"], mine)}
            if call.tool == "open":
                return self._article(articles, call.args.get("article"))
            query = call.args.get("query")
            if not isinstance(query, str) or not query.strip():
                raise ToolError("query must be the words to look for.")
            if wanted := str(call.args.get("base") or "").strip().strip("/").lower():
                only = [b for b in mine if b["path"].lower() == wanted or b["path"].lower().endswith("/" + wanted)]
                if not only:
                    raise ToolError(
                        f"There is no Knowledge Base called {call.args['base']}. There are: {', '.join(b['path'] for b in mine) or 'none'}"
                    )
                articles = {id: a for id, a in articles.items() if of(a["path"], only)}
            return [{**f, "base": of(f["article"]["path"], mine)["path"]} for f in search(c, articles, query)]

        who = users.current()

        def work(c):
            with library.on(c, library.open_to(c, call.chat_id, who.id if who else "")):
                return read(c)

        try:
            found = await self.db.run(work)
        except store.NotFound as error:
            raise ToolError(f"{error}.") from None
        if call.tool == "open":
            return self._open(found, await asyncio.to_thread(library.read, self.folder, found["version"]), call)
        if not found:
            return ToolResult("Nothing in the Knowledge Base fits. Try other words, or answer without it and say so.")

        def shown(f: dict[str, Any]) -> str:
            article, section = (
                f["article"],
                f["heading"] if f["heading"] and f["heading"] != f["article"]["title"] else None,
            )
            return (
                f"Knowledge Base {f['base']}: {article['title']} (id {article['item_id']}, {article['path']})"
                + (f", section {section}" if section else "")
                + f"\n{f['place']}\n{read_on(ID, 'open', article=article['item_id'], section=section)}"
            )

        return ToolResult("\n\n".join(map(shown, found)))

    @staticmethod
    def _article(articles: dict[str, dict[str, Any]], wanted: Any) -> dict[str, Any]:
        wanted = str(wanted or "").strip()
        found = articles.get(wanted) or next(
            (a for a in articles.values() if wanted and wanted.lower() in (a["title"].lower(), a["path"].lower())), None
        )
        if not found:
            raise ToolError(f"There is no article {wanted!r} in the Knowledge Base. Search for it first.")
        return found

    @staticmethod
    def _open(article: dict[str, Any], text: str, call: Call) -> ToolResult:
        args, parts = call.args, sections(text)
        about = f"{article['title']} (id {article['item_id']})"
        names = [h for h, _, _ in parts if h and h != article["title"]]
        contents = f"\nIts sections: {'; '.join(names[:40])}" if len(names) > 1 else ""
        if section := " ".join(str(args.get("section") or "").lstrip("# ").split()):
            at = next((i for i, (h, _, _) in enumerate(parts) if h.lower() == section.lower()), None)
            if at is None:
                raise ToolError(f"There is no section {section!r}.{contents or ' This article has no sections.'}")
            start = parts[at][1]
            level = len(HEADING.match(text[start:].split("\n", 1)[0])[1])
            # What is below it in rank belongs to it.
            end = next(
                (s for h, s, _ in parts[at + 1 :] if len(HEADING.match(text[s:].split("\n", 1)[0])[1]) <= level),
                len(text),
            )
            text, about = text[start:end].rstrip(), f"{about}, section {parts[at][0]}"
        try:
            offset = max(0, int(args.get("offset") or 0))
        except (TypeError, ValueError):
            raise ToolError("offset must be a whole number.") from None
        rest = text[offset:]
        if not rest:
            raise ToolError(f"This text has only {len(text):,} characters.")
        if args.get("full") is True and len(rest) > SHOWN:
            room = call.room() if call.room else None
            if room is not None and len(rest) / CHARS_PER_TOKEN > room * 0.7:
                raise ToolError(
                    f"This is about {round(len(rest) / CHARS_PER_TOKEN):,} tokens, and there is only room for about {max(0, round(room * 0.7)):,}. Read the sections you need.{contents}"
                )
            return ToolResult(f"{about}, {len(text):,} characters:\n\n{rest}", whole=True)
        if len(rest) <= SHOWN:
            return ToolResult(f"{about}{', the rest of it' if offset else ''}:\n\n{rest}")
        end = max(rest.rfind("\n", SHOWN // 2, SHOWN), rest.rfind(". ", SHOWN // 2, SHOWN) + 1)
        end = end if end > 0 else SHOWN
        return ToolResult(
            f"{about}, characters {offset:,} to {offset + end:,} of {len(text):,}:\n\n{rest[:end]}\n\n[Goes on. For the next part use offset {offset + end}, for one part section, or full for all of it.]{contents}"
        )


class _InChat:
    """As one chat sees it. Without a Knowledge Base there is nothing to offer, and it costs nothing."""

    id, title = ID, Knowledge.title
    notes_limit = 8000  # Of the user's own making, and a list of articles can be long.

    def __init__(
        self, whole: Knowledge, mine: list[dict[str, Any]], listed: list[tuple[dict[str, Any], dict[str, Any]]]
    ):
        self.whole, self.mine, self.listed = whole, mine, listed

    def tools(self) -> list[Tool]:
        return self.whole.tools() if self.mine else []

    def notes(self) -> str:
        if not self.mine:
            return ""
        out = [
            "The user gathered articles for you in these Knowledge Bases. Search them before you answer on their subjects, and say which article an answer comes from:"
        ]
        for b in self.mine:
            out.append(f"- {b['path']}" + (f": {b['about']}" if b["about"] else ""))
            out += [
                f"  - {a['title']} (id {a['item_id']})" + (f": {a['about']}" if a["about"] else "")
                for base, a in sorted(self.listed, key=lambda x: x[1]["path"].lower())
                if base["path"] == b["path"]
            ]
        if self.listed:
            out.insert(1, "Where articles are listed, open the one that fits the task before you start.")
        return "\n".join(out)
