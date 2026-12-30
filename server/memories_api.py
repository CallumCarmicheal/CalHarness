"""The editor of memories: all levels of one workspace, and a box where the user says what to remember and the model picks the level.

Which model that is, and what it is told, is in `Memories.tell`. What is remembered and how a chat gets it is in memories.py."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import memories, store, users
from .context import CHARS_PER_TOKEN, estimate_tokens
from .db import unsaved
from .llm import LLMError
from .memories import HEADLINE, LEVELS, LONGEST, Known, Place

if TYPE_CHECKING:
    from .agent import Agent

Conn = sqlite3.Connection
ASK = "Memories"
SAID = 4000  # Characters of what the user can tell at once.
ROOM = 6000  # Tokens of what is there already, that the model gets to see.

SYSTEM = f"""You look after the memories of a user, for an assistant that chats with them. The user tells you something. Decide what has to change in the memories, and answer with one JSON object and nothing else:
{{"do": [ … ], "say": "one short sentence for the user"}}

What can stand in "do":
{{"do": "save", "place": "P1", "text": "…", "headline": "…"}}
{{"do": "change", "name": "W3", "text": "…", "headline": "…"}}
{{"do": "forget", "name": "W3"}}

- Pick the place where it is true. Who the user is, what they like and how they want things: the workspace. Something about one project or subject: the mount or folder that is about it. Something that only matters in the open chat: that chat. Only the places of the list exist. When the right level is not there, take the nearest wider one, or else the first one.
- When a memory is there about the same thing, change it, with what is still true of it. Never save the same thing twice.
- One fact in each memory, at most {LONGEST} characters, that makes sense by itself: "The user likes using computers." Keep names, numbers, paths and reasons exactly. Add nothing that the user did not say. Write <<in the language of the user>>.
- "headline" only when the text has more than {HEADLINE} characters: what it says, in at most {HEADLINE}.
- Forget only what the user wants gone.
- When the user asks what is remembered, leave "do" empty and answer in "say"."""


def everywhere(c: Conn, access: users.Access, workspace: str, chat: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every place of a workspace that the user may see, with the one it is in. `chat`: the open one, if there is one."""
    whole, own = access.workspace(workspace), access.workspaces.get(workspace)
    out: list[dict[str, Any]] = []

    def add(place: Place, parent: str | None) -> None:
        out.append({"place": place, "parent": parent})

    if whole and own:
        add(Place("workspace", workspace, own["name"], whole >= users.FULL), None)
        for r in c.execute("SELECT id, name FROM mounts WHERE workspace_id = ? ORDER BY position", (workspace,)):
            add(Place("mount", r["id"], r["name"], whole >= users.FULL), workspace)
    for f in sorted(access.folders.values(), key=lambda f: f["position"]):
        if f["workspace_id"] == workspace and (may := access.folder(f["id"])):
            add(Place("folder", f["id"], f["name"], may >= users.FULL), f["parent_id"] or f["mount_id"] or workspace)
    if chat:
        parent = chat["folder_id"] or chat["mount_id"] or workspace
        add(Place("chat", chat["id"], chat["title"], access.chat(chat) >= users.INTERACT), parent)
    return out


def read(text: str) -> dict[str, Any]:
    """The answer of the model. It may have put something around it."""
    try:
        got = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        got = None
    if not isinstance(got, dict) or not isinstance(got.get("do", []), list):
        raise LLMError("empty", "The model did not answer in a way that can be used. Try again, or save it as it is.")
    return {
        "do": [a for a in got.get("do", []) if isinstance(a, dict)],
        "say": got["say"] if isinstance(got.get("say"), str) else "",
    }


class MemoriesApi:
    def __init__(self, agent: Agent, body_of):
        self.agent, self.db, self.body_of = agent, agent.db, body_of

    async def _run(self, request: Request, chat_id: Any, work) -> Any:
        """`work(c, access, there)` for the workspace in the address, and for a chat in it."""
        workspace, who = request.path_params["id"], users.current()
        chat_id = chat_id if isinstance(chat_id, str) else ""

        def look(c):
            access, chat = users.Access(c, who), None
            if chat_id:
                access.need("chat", chat_id, users.READ)
                chat = store.get_chat(c, chat_id)
                if chat["workspace_id"] != workspace:
                    raise store.NotFound("This chat is not in this workspace")
            if access.locked(workspace):
                raise users.Locked("This workspace has a password. Open it first.")
            there = everywhere(c, access, workspace, chat)
            if not there:
                raise store.NotFound("There is no such workspace")
            return work(c, access, there)

        with unsaved(bool(chat_id) and await self.db.is_unsaved(chat_id)):
            return await self.db.run(look)

    @staticmethod
    def _on(c: Conn, workspace: str, there: list[dict[str, Any]], change: bool = False) -> list[Place]:
        on = memories.levels(c, workspace)
        return [t["place"] for t in there if t["place"].kind in on and (t["place"].change or not change)]

    def _place(self, c: Conn, workspace: str, there: list[dict[str, Any]], given: Any) -> Place:
        given = given if isinstance(given, dict) else {}
        for place in self._on(c, workspace, there):
            if (place.kind, place.id) == (given.get("kind"), given.get("place")):
                if not place.change:
                    raise users.Forbidden("You can only read this.")
                return place
        raise store.NotFound("This place is not there, or its memories are switched off")

    async def _all(self, request: Request, chat_id: Any, status: int = 200, **more: Any) -> Response:
        workspace, who = request.path_params["id"], users.current()

        def work(c, access, there):
            on, rows = memories.levels(c, workspace), []
            for t in there:
                place, found = t["place"], memories.shown(c, t["place"])
                rows.append(
                    {
                        "kind": place.kind,
                        "id": place.id,
                        "name": place.name,
                        "parent": t["parent"],
                        "on": place.kind in on,
                        "change": place.change,
                        "count": len(found),
                        "tokens": sum(estimate_tokens(f"{m['name']}. {m['text']}\n") for m in found),
                        "memories": found if place.kind in on else [],  # Off hides them, here as well.
                    }
                )
            row = access.workspaces[workspace]
            chosen = memories.AT_FIRST if row["memory_levels"] is None else json.loads(row["memory_levels"])
            return {
                "on": bool(row["memory_on"]),
                "levels": [level for level in LEVELS if level in chosen],
                "own": access.workspace(workspace) >= users.OWN,
                "budget": store.get_settings(c, who.id)["memory_budget"],
                "places": rows,
            }

        return JSONResponse({**await self._run(request, chat_id, work), **more}, status_code=status)

    async def _changed(self, chat_id: Any) -> None:
        if isinstance(chat_id, str) and chat_id:
            with unsaved(await self.db.is_unsaved(chat_id)):
                await self.agent.publish_state(chat_id)

    async def all(self, request: Request) -> Response:
        return await self._all(request, request.query_params.get("chat"))

    async def add(self, request: Request) -> Response:
        body, workspace = await self.body_of(request), request.path_params["id"]

        def work(c, access, there):
            place = self._place(c, workspace, there, body)
            return memories.add(c, place, body.get("text"), body.get("headline"), body.get("always") is True)

        name = await self._run(request, body.get("chat"), work)
        await self._changed(body.get("chat"))
        return await self._all(request, body.get("chat"), 201, name=name)

    async def one(self, request: Request) -> Response:
        """Changes, moves or forgets one, by its name."""
        body, workspace = await self.body_of(request), request.path_params["id"]
        name = request.path_params["name"]

        def work(c, access, there):
            place, m = memories.find(c, self._on(c, workspace, there), name)
            if not place.change:
                raise users.Forbidden("You can only read this.")
            if request.method == "DELETE":
                memories.forget(c, place, m["number"])
                return name
            if new := {k: body[k] for k in ("text", "headline", "always") if k in body}:
                memories.change(c, place, m["number"], new)
            return (
                memories.move(c, place, m["number"], self._place(c, workspace, there, body["to"]))
                if "to" in body
                else name
            )

        now = await self._run(request, body.get("chat"), work)
        await self._changed(body.get("chat"))
        return await self._all(request, body.get("chat"), name=now)

    async def given(self, request: Request) -> Response:
        """The very text that a chat in this place gets, apart from what stands in its messages."""
        kind, id = request.query_params.get("kind"), request.query_params.get("place")
        workspace, who = request.path_params["id"], users.current()

        def work(c, access, there):
            by_id, chain = {t["place"].id: t for t in there}, []
            at = by_id.get(id)
            if not at or at["place"].kind != kind:
                raise store.NotFound("This place is not there")
            while at and at["place"] not in chain:
                chain.insert(0, at["place"])
                at = by_id.get(at["parent"])
            if chain[-1].kind == "chat" and store.get_chat(c, id).get("temporary") == "chat":
                chain = chain[-1:]
            on = memories.levels(c, workspace)
            chain = [p for p in chain if p.kind in on]
            found = [m for p in chain for m in memories.of_place(c, p)]
            told = Known(chain, found).limit(store.get_settings(c, who.id)["memory_budget"], None).told([])
            text = told[0]["text"] if told else ""
            full = sum(estimate_tokens(f"{m['name']}. {m['text']}\n") for m in found if not m["forgotten"])
            return {"text": text, "tokens": estimate_tokens(text), "full": full}

        return JSONResponse(await self._run(request, id if kind == "chat" else "", work))

    # --- the box --------------------------------------------------------------

    async def tell(self, request: Request) -> Response:
        """What the user says in their own words becomes memories. The answer says what was done, with what was there before, to take it back."""
        body, workspace, who = await self.body_of(request), request.path_params["id"], users.current()
        said = body["text"].strip() if isinstance(body.get("text"), str) else ""
        if not said or len(said) > SAID:
            raise store.Invalid(f"Say something, in at most {SAID:,} characters")

        def look(c, access, there):
            return (
                store.get_settings(c, who.id),
                [
                    (p, [m for m in memories.of_place(c, p) if not m["forgotten"]])
                    for p in self._on(c, workspace, there)
                ],
            )

        settings, known = await self._run(request, body.get("chat"), look)
        targets = {f"P{i}": p for i, p in enumerate((p for p, _ in known if p.change), 1)}
        if not targets:
            raise store.Invalid("Memories are switched off here")
        model = await self.agent.background.loaded(settings)
        if not model:
            raise LLMError("no_model", f"No model is loaded in {self.agent.llm.name}, so nobody can sort this.")
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": self._question(targets, known, said, model.get("context_length"))},
        ]
        got = read(await self.agent.background._ask(settings, model["id"], messages, 1200, ASK))

        def write(c, access, there):
            return [
                done
                for action in got["do"]
                if (done := self._do(c, self._on(c, workspace, there, True), targets, action))
            ]

        done = await self._run(request, body.get("chat"), write)
        await self._changed(body.get("chat"))
        say = got["say"] if done or not got["do"] else "That could not be done. Try it in other words."
        return await self._all(request, body.get("chat"), done=done, say=" ".join(say.split())[:600])

    @staticmethod
    def _question(targets: dict[str, Place], known, said: str, context_length: int | None) -> str:
        names = {(p.kind, p.id): key for key, p in targets.items()}
        lines = [f"{key}: {p.title}" for key, p in targets.items()]
        room = int(min(ROOM, (context_length or 8192) // 3) * CHARS_PER_TOKEN)
        there = [(m, names.get((p.kind, p.id), "read only")) for p, found in known for m in found]
        field = "text" if sum(len(m["text"]) + 12 for m, _ in there) <= room else "headline"
        have: list[str] = []
        for m, place in there:
            line = f"{m['name']} ({place}): {' '.join(m[field].split())}"
            room -= len(line) + 1
            if room < 0:
                break
            have.append(line)
        return (
            "<places>\n" + "\n".join(lines) + "\n</places>\n\n<memories>\n" + ("\n".join(have) or "None yet.")
        ) + f"\n</memories>\n\n<user>\n{said}\n</user>"

    @staticmethod
    def _do(c: Conn, there: list[Place], targets: dict[str, Place], action: dict[str, Any]) -> dict[str, Any] | None:
        """One of the things the model wants. What cannot be done is left out."""
        what, before = action.get("do"), None
        try:
            if what == "save":
                place = targets.get(str(action.get("place")).strip().upper())
                if place not in there:
                    return None
                had = {m["name"] for m in memories.shown(c, place)}
                name = memories.add(c, place, action.get("text"), action.get("headline"))
                what = "there" if name in had else "save"
            elif what in ("change", "forget"):
                place, m = memories.find(c, there, action.get("name"))
                name, before = m["name"], {k: m[k] for k in ("text", "headline", "always")}
                if what == "forget":
                    memories.forget(c, place, m["number"])
                elif str(action.get("text")).strip() == m["text"]:
                    what = "there"
                else:
                    memories.change(c, place, m["number"], {k: action.get(k) for k in ("text", "headline")})
            else:
                return None
        except (store.Invalid, store.NotFound):
            return None
        now = next((m for m in memories.shown(c, place) if m["name"] == name), None)
        return {
            "do": what,
            "name": name,
            "kind": place.kind,
            "place": place.id,
            "title": place.title,
            "text": now["text"] if now else "",
            "before": before,
        }

    def routes(self) -> list[Route]:
        at = "/api/workspaces/{id}/memories"
        return [
            Route(at, self.all, methods=["GET"]),
            Route(at, self.add, methods=["POST"]),
            Route(f"{at}/given", self.given, methods=["GET"]),
            Route(f"{at}/tell", self.tell, methods=["POST"]),
            Route(f"{at}/{{name}}", self.one, methods=["PATCH", "DELETE"]),
        ]
