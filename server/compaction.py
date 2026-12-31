"""Makes a long chat fit by replacing its older messages with notes, for the model only. The user keeps every message.

The notes belong to the last message they stand for (`messages.compact`), so each branch has its own. The newest ones on the
way to the current message count. Attached files are not part of the notes: the model gets a list and can read them again.
It can also search the old messages, so what the notes missed is not lost.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from . import context, language, plan, store, tags, whole
from .attachments import with_id
from .llm import LLMError
from .prompt import assistant_messages, build_messages, since
from .tools import Tool, ToolError, ToolResult, read_on

if TYPE_CHECKING:
    from .agent import Agent, Request, Run

log = logging.getLogger("calharness")
KEEP = 0.2  # Share of the context that the newest messages may keep.
WORTH = 0.1  # Share of the context that must be won before the app starts by itself.
ROOM = 4096  # For the notes, and for a model that thinks first.
SECONDS = 600
LISTED = 40  # Pictures the model is told about. Texts are all named.
TAIL = 1_500  # Letters of what the user has already got, for notes inside a reply.
ANSWER_TAIL = 4_000  # Letters of an answer that was cut off, which are still sent as they are.
EDITED = 1_500  # Letters of a message that was changed after the notes.

ASK = """This chat is getting too long for you, so its messages {upto} will be replaced by notes that you write now. You will carry on from these notes and the messages after them, so write down what you need.

{old}{pins}{again}Use these headings and leave out one with nothing under it:
## What the user wants
Goals, wishes and instructions that still count, close to the user's own words. Also what they corrected or did not like.
## What happened
What was done, found out and decided, in order, with the reasons, and what was tried and did not work. For a story: the plot so far, the characters and how they stand to each other, the places and the tone.
## Facts to keep
Names, numbers, addresses, code and wording that may be needed again, exactly as they were. Say so of what came from the web.
## Where it stands
What was last talked about, what is still open, and what you said you would do.

Before you end, check that nothing is missing that you would have to ask the user for again. Only write what is in the chat, and say so where something was left unclear. Files the user attached can still be read later, so say what they are for and do not copy them. Write <<in the language of the chat>>, at most {words} words, as plain markdown. Do not use tools or blocks, and do not answer the user. Start right away with the first heading."""
# Notes on notes lose a little each time, unless the model is told to carry the old ones over instead of telling them again.
OLD = """The chat starts with earlier notes. Bring those up to date:
- Take over what is still true, in the same words. Do not shorten something only because it is old.
- Add what is new in the messages after them.
- Correct what has changed, and leave out only what is done with and will not matter again.

"""
PINS = """The user pinned these. You will keep getting them word for word, so do not copy them into the notes:
{starts}

"""
# They stay in this request, since the model has read them and would have to read all after them again.
AGAIN = """You can get the results of {tools} again at any time. Write nothing from them in the notes, also not that you read them.

"""
INSIDE = """[From the app, not from the user] Your context is full in the middle of this task. What you did so far in this reply will be replaced by notes that you write now, and you go on from them right after. The results of your last calls come after the notes, you have not seen them yet, so do not guess what they say. """
CUT_OFF = """[From the app, not from the user] Your context ran full while you were {doing}, so you were stopped there. What you did so far in this reply will be replaced by notes that you write now, and you go on from them right after. How far you got stands below. Keep what you worked out and what you ruled out. """
HEADINGS = """Use these headings and leave out one with nothing under it:
## The task
What the user asked for, close to their own words, with every condition.
## Done so far
Which parts were read or done, exactly up to where, and what was found in them.
## Carried along
Every value, list, count or running total that is needed to finish, exactly as it is now, and up to where it counts.
## What comes next
The next steps, and how the answer is to look.

You cannot see again what is not in the notes unless you read it again. At most {words} words, as plain markdown.<<also>> Do not use tools, and do not answer the user yet. Start right away with the first heading."""
THOUGHT = """You were stopped in the middle of a thought, before your answer. Take the thought up again where it ended, and look up what you miss instead of guessing. It ended with:
"""
ANSWER = """You were stopped in the middle of your answer. Its end comes next. Write on from exactly there."""
FACTS = """[From the app, not from the user] Your context was full in the middle of this reply, so the notes above stand for what you did in it up to here. Go on with the task from there, and do not begin again."""
ROUNDS = 4  # A chat that does not fit at once gets its notes in pieces, each from the last notes and the next messages.


class Failed(Exception):
    """No notes were made. The text says why."""


def latest(path: list[dict[str, Any]]) -> int:
    """How many messages the notes on this path stand for."""
    return next((i + 1 for i in range(len(path) - 1, -1, -1) if path[i].get("compact")), 0)


def files(covered: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for m in covered for p in m["parts"] if p["type"] == "file" and p.get("id")]


def named(tag: str | None) -> str:
    return f", its id is #{tag}" if tag else ""


def _listed(covered: list[dict[str, Any]], ids: bool) -> list[str]:
    """Written by the app, so that notes on notes lose none."""
    texts: dict[str, str] = {}
    out = []
    for m in covered:
        for p in m["parts"]:
            if p.get("keep"):
                continue  # It is there in full.
            if p["type"] == "file" and p.get("id"):
                start = " ".join(p["text"][:400].split())[:100]
                texts[p["id"]] = (
                    f"- Attached text {p['id']}: {p['name']}, {p.get('size') or len(p['text']):,} characters. It starts with: {start}"
                )
            elif p["type"] == "image":
                out.append(
                    f"- Image {p['id'] + ', address ' if ids and p.get('id') else ''}{p['url']}: {p.get('name') or 'unnamed'}, sent by the user{named(p.get('tag'))}"
                )
        for e in m.get("extras") or []:
            if e.get("shared", True) and not e.get("attached") and tags.usable(e):
                out += [
                    f"- Image {url}: made with {e['title']}{named(tag)}"
                    for url, tag in zip(e["images"], tags.of_images(e), strict=True)
                ]
    more = [f"- {len(out) - LISTED} older images, which are not named here"] if len(out) > LISTED else []
    return [*texts.values(), *more, *out[-LISTED:]]


def numbered(messages: list[dict[str, Any]], after: int = 0) -> list[tuple[int, dict[str, Any]]]:
    """The pinned ones among these, with their place in the chat. Of others only the files that are kept whole."""
    out = []
    for i, m in enumerate(messages, after + 1):
        if m.get("pinned"):
            out.append((i, m))
        elif kept := [p for p in m["parts"] if p.get("keep")]:
            out.append((i, {**m, "parts": kept, "only_files": True}))
    return out


def pin_parts(pins: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Pinned messages that are not sent in their own place any more. They come before the notes, so that new notes do not change what is above them."""
    out: list[dict[str, Any]] = []
    given: set[tuple[Any, str]] = set()
    for number, m in pins:
        full = [
            p for p in m["parts"] if p["type"] == "file" and p.get("whole") and (p.get("id"), p["text"]) not in given
        ]
        given |= {(p.get("id"), p["text"]) for p in full}
        if m.get("only_files"):
            if full:
                out += [
                    {"type": "context", "pins": True, "text": f"From message {number}, kept whole:"},
                    *({**p, "message": m["id"]} for p in full),
                ]
            continue
        notes, parts = since(m["parts"])
        said = [notes["text"]] if notes else []
        for p in parts:
            if p["type"] == "text" and p["text"].strip():
                said.append(p["text"].strip())
            elif p["type"] == "file" and not p.get("whole"):
                said.append(f"[Attached file {p['name']}]\n{p['text']}")
            elif p["type"] == "tool" and not p.get("again"):
                said.append(
                    f"[You called {p['name']} with {json.dumps(p.get('args') or {}, ensure_ascii=False)} and got: {p.get('result') or 'nothing'}]"
                )
        who = "the user wrote" if m["role"] == "user" else "you wrote"
        out.append(
            {"type": "context", "pins": True, "text": f"Message {number}, pinned. In it {who}:\n\n" + "\n\n".join(said)}
        )
        out += [*full, *(p for p in m["parts"] if p["type"] == "image")]
    if out:
        out.insert(
            0,
            {
                "type": "context",
                "pins": True,
                "text": (
                    "The user pinned the following from earlier in this chat, so you always get it word for word. It is not new, and needs no answer now."
                    if any(m.get("only_files") for _, m in pins)
                    else "The user pinned the following earlier messages, so you always get them word for word. They are not new, and need no answer now."
                ),
            },
        )
    return out


def _text(m: dict[str, Any]) -> str:
    return "\n".join(p["text"] for p in m["parts"] if p["type"] == "text").strip()


def _cut(text: str, most: int, number: int) -> str:
    return text if len(text) <= most else f"{text[:most].rstrip()}… (cut, message {number} has all of it)"


def _edits(covered: list[dict[str, Any]]) -> str:
    """Messages that were edited after the notes were written, as they are now. See `store.mark_notes`."""
    changed = set(covered[-1]["compact"].get("changed") or [])
    return "\n".join(
        f"- Message {number}, by {'the user' if m['role'] == 'user' else 'you'}: {_cut(_text(m), EDITED, number) or 'nothing any more'}"
        for number, m in enumerate(covered, 1)
        if m["id"] in changed
    )


def _without_middle(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    return f"{text[: most // 4]}\n\n[The middle is left out here.]\n\n{text[-(most - most // 4) :]}"


def note(path: list[dict[str, Any]], in_library: bool = False) -> dict[str, Any] | None:
    """The part that goes in front of the first message that is still sent."""
    if not (count := latest(path)):
        return None
    covered = path[:count]
    kept = (
        " What the user pinned stands above in full."
        if any(m.get("only_files") for _, m in numbered(covered))
        else " Those the user pinned stand above in full."
        if numbered(covered)
        else ""
    )
    text = f"The first {count} messages of this chat were replaced by notes you wrote about them. The user can still see those messages.{kept}\n\n{covered[-1]['compact']['text']}"
    if edits := _edits(covered):
        text += f"\n\nThe user edited these messages after the notes were written. This is how they read now, and it counts more than the notes:\n{edits}"
    if listed := _listed(covered, in_library):
        text += "\n\nResources from those messages:\n" + "\n".join(listed)
        if in_library:
            text += "\nThey are in the Library. When you need one, read it with library__view_item or look at it with library__view_image, by its id."
        elif files(covered):
            text += "\nRead an attached text with the chat_files__read_attachment tool when you need what it says."
    if (stood := plan.standing(covered)) and stood[1]["steps"]:
        text += "\n\nHow the plan stood by then. " + plan.told(stood[1])
    seen: dict[str, None] = {f"{p['again']} ({p['name']})": None for m in covered for p in m["parts"] if p.get("again")}
    if seen:
        text += (
            "\n\nYou viewed these there. You do not have them any more, so call the same tool again when you need one:\n"
            + "\n".join(f"- {s}" for s in list(seen)[-LISTED:])
        )
    text += "\n\nThe old messages are kept. When you need something from them that is not in the notes, look it up with the chat_files__search_earlier_messages tool before you ask the user."
    return {"type": "context", "notes": True, "text": text}


class Earlier:
    """Lets the model read what is no longer in its context: attached texts, and the messages that notes stand for."""

    id, title = "chat_files", "Earlier in this chat"

    def __init__(
        self,
        covered: list[dict[str, Any]],
        page: int,
        attached: list[dict[str, Any]],
        read_whole: Callable[[str], Awaitable[str | None]],
    ):
        self.whole = read_whole  # Of a text that is too long for its message.
        self.parts, self.page = {p["id"]: p for p in attached}, max(500, min(20_000, page - 300))
        self.messages = [(m["role"], _text(m)) for m in covered]

    def tools(self) -> list[Tool]:
        search = Tool(
            self.id,
            "search_earlier_messages",
            (
                "Look something up in the messages of this chat that were replaced by notes. Finds the ones with all of the words, or reads one by its number."
            ),
            {
                "type": "object",
                "properties": {
                    "words": {
                        "type": "string",
                        "description": "One to three words that were surely used, such as a name",
                    },
                    "message": {
                        "type": "integer",
                        "description": "Number of a message to read whole, as a search gives it",
                    },
                    "start": {
                        "type": "integer",
                        "description": "With message: the character to start at, for the next piece",
                    },
                },
            },
        )
        read = Tool(
            self.id,
            "read_attachment",
            (
                f"Read a text the user attached earlier in this chat, by its id. Gives up to {self.page:,} characters at a time."
            ),
            {
                "type": "object",
                "required": ["id"],
                "properties": {
                    "id": {"type": "string", "description": "The id from the list of resources"},
                    "start": {
                        "type": "integer",
                        "description": "Character to start at, for the next piece. Default 0.",
                    },
                    "find": {
                        "type": "string",
                        "description": "Start shortly before the first place with these words, instead of at `start`.",
                    },
                },
            },
        )
        return [*([search] if self.messages else []), *([read] if self.parts else [])]

    def _search(self, args: dict[str, Any]) -> ToolResult:
        who = {"user": "The user", "assistant": "You"}
        if (number := args.get("message")) is not None:
            if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= len(self.messages):
                raise ToolError(f"message must be a number from 1 to {len(self.messages)}.")
            role, text = self.messages[number - 1]
            start = args.get("start") or 0
            if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= len(text):
                raise ToolError(f"start must be a number from 0 to {len(text)}.")
            end = start + self.page
            at = f", from character {start} of {len(text)}" if start else ""
            return ToolResult(
                f"Message {number}{at}. {who[role]}:\n\n{text[start:end]}"
                + (
                    f"\n\n{read_on(self.id, 'search_earlier_messages', message=number, start=end)}"
                    if len(text) > end
                    else ""
                )
            )
        words = str(args.get("words") or "").lower().split()
        if not words:
            raise ToolError("Give words to look for, or the number of a message.")
        found, size = [], 0
        for i in range(len(self.messages), 0, -1):  # The newest say how it is now.
            role, text = self.messages[i - 1]
            low = text.lower()
            if not all(w in low for w in words):
                continue
            at = max(0, low.find(words[0]) - 150)
            piece = " ".join(text[at : at + 500].split())
            cut = at or len(text) > at + 500
            found.append(
                f"Message {i}. {who[role]}: {'…' if at else ''}{piece}{'…' if len(text) > at + 500 else ''}"
                + (f"\n{read_on(self.id, 'search_earlier_messages', message=i, start=at or None)}" if cut else "")
            )
            size += len(found[-1])
            if len(found) == 8 or size > self.page - 600:
                break
        return ToolResult(
            "Earlier in this chat:\n\n" + "\n\n".join(found)
            if found
            else "No earlier message has all of these words. Try fewer or other ones."
        )

    def notes(self) -> str:
        return ""

    async def call(self, tool: str, args: dict[str, Any]) -> ToolResult:
        if tool == "search_earlier_messages":
            return self._search(args)
        part = self.parts.get(str(args.get("id") or "").strip())
        if not part:
            raise ToolError(f"There is no attached text with this id. There are: {', '.join(self.parts)}")
        text = await self.whole(part["id"]) if part.get("size") else part["text"]
        if text is None:
            raise ToolError("This text is not there any more.")
        words = str(args.get("find") or "").strip()
        try:
            start = max(0, int(args.get("start") or 0))
        except (TypeError, ValueError):
            raise ToolError("start must be a whole number.") from None
        if words:
            if (at := text.lower().find(words.lower(), start)) < 0:
                raise ToolError(f"These words are not in {part['name']}{f' after character {start}' if start else ''}.")
            start = max(0, at - 200)
        elif start >= len(text):
            raise ToolError(f"{part['name']} ends at character {len(text)}.")
        end = min(len(text), start + self.page)
        more = f" More follows from {end}." if end < len(text) else ""
        return ToolResult(f"{part['name']}, characters {start} to {end} of {len(text)}.{more}\n\n{text[start:end]}")


def give_ids(c, covered: list[dict[str, Any]]) -> None:
    """Files from before the seventh round have no id yet."""
    for m in covered:
        if any(p["type"] == "file" and not p.get("id") for p in m["parts"]):
            store.update_message(
                c, m["id"], parts=[with_id(p) if p["type"] == "file" and not p.get("id") else p for p in m["parts"]]
            )


class Compactor:
    def __init__(self, agent: Agent):
        self.agent = agent
        self.active: set[str] = set()  # Chats that are being shortened now.
        self.live: dict[str, dict[str, Any]] = {}  # The notes that are being written, for whoever is watching.
        self.failed: dict[
            str, int
        ] = {}  # Length of the chat when it did not work, so that it is not tried after every reply.

    def full(self, request: Request, tokens: float) -> bool:
        """Whether the next reply should be made room for."""
        length, settings = request.context_length, request.settings
        if not length or not settings["compact"]:
            return False
        stays = min(length, whole.fixed(request))  # Notes can only make room in the rest.
        return tokens > min(
            stays + (length - stays) * settings["compact_at"] / 100,
            length - context.reply_room(length, request.body.get("max_tokens")),
        )

    async def request_for(
        self, chat_id: str, message_id: str | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]], Request]:
        def read(c):
            chat = store.get_chat(c, chat_id)
            return store.settings_for(c, chat_id), chat, store.path_to(c, message_id or chat["active_leaf_id"])

        settings, chat, path = await self.agent.db.run(read)
        model = await self.agent.right_model(
            settings, path, next((m["model"] for m in reversed(path) if m["model"]), None)
        )
        request, _ = await self.agent.prepare(settings, chat, path, model)
        return settings, path, request

    @staticmethod
    def possible(request: Request) -> bool:
        return bool(context.turn_starts(request.path))

    async def after_reply(self, chat_id: str, message_id: str) -> None:
        for _ in range(ROUNDS):
            _, path, request = await self.request_for(chat_id, message_id)
            if (
                not self.full(request, request.tokens(0, len(request.path)))
                or not self.may_try(chat_id, path)
                or not await self.run(chat_id, path, request, auto=True)
            ):
                return

    async def more(self, chat_id: str, message_id: str) -> None:
        """After notes by hand: a chat that was far too long still is, since they are made in pieces."""
        for _ in range(ROUNDS - 1):
            _, path, request = await self.request_for(chat_id, message_id)
            length = request.context_length or 10**9
            room = length - context.reply_room(length, request.body.get("max_tokens"))
            if request.tokens(0, len(request.path)) <= room or not await self.run(chat_id, path, request, auto=True):
                return

    def may_try(self, chat_id: str, path: list[dict[str, Any]]) -> bool:
        return len(path) >= self.failed.get(chat_id, 0)

    async def run(self, chat_id: str, path: list[dict[str, Any]], request: Request, auto: bool) -> bool:
        """Writes notes for the older part of this path. False when there is nothing worth it."""
        if not (plan := await asyncio.to_thread(self._plan, request, auto)):
            return False
        cut, end = plan
        done, tokens, started = len(path) - len(request.path) + cut, request.tokens, time.monotonic()
        before = tokens(0, len(request.path))
        live = self.live[chat_id] = {
            "phase": "reading",
            "thought": "",
            "text": "",
            "messages": done,
            "before": round(before),
            "auto": auto,
            "model": request.body["model"],
            "started": started,
        }
        self.active.add(chat_id)
        await self.agent.publish_state(chat_id)
        try:
            text = await self._ask(request, cut, end, lambda kind, value: self._tell(chat_id, live, kind, value))
            pins = (
                context.request_tokens(build_messages([{"role": "user", "parts": pin_parts(kept)}], ""), [])
                if (kept := numbered(path[:done]))
                else 0
            )
            earlier = next((m["compact"] for m in reversed(path[:done]) if m["compact"]), {})
            compact = {
                "text": text,
                "model": request.body["model"],
                "at": store.now(),
                "auto": auto,
                "messages": done,
                "before": round(before),
                "after": round(
                    tokens(cut, len(request.path), notes=False) + (pins + context.estimate_tokens(text)) * request.scale
                ),
                "thought": live["thought"].strip()[:200_000],
                "seconds": round(time.monotonic() - started),
                # They were written from the ones before, which may still tell of a message that was deleted.
                **({"gone": earlier["gone"]} if earlier.get("gone") else {}),
            }

            def save(c):
                give_ids(c, path[:done])
                store.update_message(c, path[done - 1]["id"], compact=compact)

            await self.agent.db.run(save)
            self.failed.pop(chat_id, None)
            return True
        except (LLMError, TimeoutError, Failed):
            self.failed[chat_id] = len(path) + 8
            raise
        finally:
            self.active.discard(chat_id)
            self.live.pop(chat_id, None)
            await self.agent.publish_state(chat_id)

    async def inside(self, run: Run, request: Request) -> bool:
        """Makes room in the middle of a reply that has read more than fits: notes in place of its earlier steps, for the model only. They are kept with the last call they stand for.
        The newest step stays, since the model has not seen its results. False when there was no need, or no way."""
        length, most = request.context_length, request.body.get("max_tokens")
        if not length or run.no_notes:
            return False
        now = await asyncio.to_thread(request.tokens, run.left_out, len(request.path), run.parts)
        if now <= length - context.step_room(length, most):
            return False
        tools = [(i, p) for i, p in enumerate(run.parts) if p["type"] == "tool"]
        begins = max((i for i, p in enumerate(run.parts) if p.get("so_far")), default=-1)
        cut = max((i for i, p in tools if p["step"] < tools[-1][1]["step"]), default=-1)
        if cut <= begins:
            return False
        done = run.parts[: cut + 1]
        if now <= length - context.reply_room(length, most):  # It still fits, so only when this wins something.
            stays = await asyncio.to_thread(request.tokens, run.left_out, len(request.path), run.parts[cut + 1 :])
            if now - stays < length * WORTH:
                return False
        await self.agent._set_phase(run, "compacting")
        try:
            sent = [
                *request.history,
                *await asyncio.to_thread(
                    assistant_messages, done, self.agent.loader(request), request.settings["send_thoughts"] != "none"
                ),
            ]
            free = length - await asyncio.to_thread(request.tokens, run.left_out, len(request.path), done)
            text = await self._write(
                request,
                [
                    *sent,
                    {
                        "role": "user",
                        "content": self._fill(request, INSIDE + HEADINGS).format(
                            words=max(150, min(1500, length // 45))
                        ),
                    },
                ],
                round(max(500, min(8000, free - 800))),
                lambda kind, value: None,
            )
        except (LLMError, TimeoutError, Failed) as error:
            log.info("No notes inside a reply: %s", error)
            run.no_notes = True
            return False
        run.parts[cut]["so_far"] = {
            "text": text,
            "facts": self._facts(run.message, done),
            "model": request.body["model"],
            "at": store.now(),
        }
        await self.agent._show(run, run.parts[cut])
        await self.agent._set_phase(run, "waiting")
        return True

    async def cut_off(self, run: Run, request: Request) -> bool:
        """Notes for all of a reply whose context ran full while the model was thinking or writing. They are kept with the last part."""
        length = request.context_length or 10**9
        parts, last = run.parts, run.parts[-1]
        begins = max(
            (i + 1 for i, p in enumerate(parts) if p["type"] == "tool" or p.get("given") or p.get("so_far")), default=0
        )
        done, new = parts[:begins], parts[begins:]
        if not new:  # An answer that was cut off before, and went on in the same part.
            at = last["so_far"].get("from", 0)
            done = [*parts[:-1], {**last, "text": last["text"][:at]}]
            new = [{"type": last["type"], "text": last["text"][at:]}]
        thought = "\n\n".join(p["text"] for p in new if p["type"] == "reasoning").strip()
        answer = "\n\n".join(p["text"] for p in new if p["type"] == "text").strip()
        question = self._fill(request, CUT_OFF + HEADINGS).format(
            doing="writing your answer" if last["type"] == "text" else "thinking",
            words=max(150, min(1500, length // 45)),
        )
        used = await asyncio.to_thread(request.tokens, run.left_out, len(request.path), done)
        room = min(ROOM, length // 4)
        free = length - used - room - context.estimate_tokens(question) * request.scale - 100
        letters = int(free / request.scale * context.CHARS_PER_TOKEN * 0.9)
        if letters < 1000:
            log.info("No room for notes on a reply that was cut off")
            return False
        await self.agent._set_phase(run, "compacting")
        if thought:
            thought = _without_middle(thought, letters // 2 if answer else letters)
            question += f"\n\nYour thought so far:\n{thought}"
        if answer:
            answer = _without_middle(answer, letters - len(thought))
            question += f"\n\nYour answer so far, which the user already has:\n{answer}"
        try:
            sent = await asyncio.to_thread(
                assistant_messages, done, self.agent.loader(request), request.settings["send_thoughts"] != "none"
            )
            text = await self._write(
                request,
                [*request.history, *sent, {"role": "user", "content": question}],
                room,
                lambda kind, value: None,
            )
        except (LLMError, TimeoutError, Failed) as error:
            log.info("No notes on a reply that was cut off: %s", error)
            return False
        writing = last["type"] == "text"
        facts = self._facts(run.message, done if writing else parts)
        last["so_far"] = {
            "text": text,
            "facts": f"{facts}\n\n{ANSWER if writing else THOUGHT + last['text'][-TAIL:]}",
            "model": request.body["model"],
            "at": store.now(),
            **({"from": max(0, len(last["text"]) - ANSWER_TAIL)} if writing else {}),
        }
        await self.agent._show(run, last)
        await self.agent._set_phase(run, "waiting")
        return True

    @staticmethod
    def _facts(message: dict[str, Any], done: list[dict[str, Any]]) -> str:
        """What must be right, whatever the model wrote."""
        out = [FACTS]
        calls = [p for p in done if p["type"] == "tool"]
        if calls:
            out.append(
                "Your last calls that the notes stand for:\n"
                + "\n".join(
                    f"- {p['name']} with {json.dumps(p.get('args') or {}, ensure_ascii=False)[:500]}"
                    for p in calls[-3:]
                )
            )
        if said := [p["text"] for p in done if p.get("said")]:
            out.append("While you worked, the user wrote:\n" + "\n\n".join(said))
        if text := "\n\n".join(p["text"].strip() for p in done if p["type"] == "text" and p["text"].strip()):
            out.append(
                f"The user already has what you wrote in this reply. Do not write it again. It ends with:\n{text[-TAIL:]}"
            )
        if (stood := plan.standing([{**message, "parts": done}])) and stood[1]["steps"]:
            out.append(plan.told(stood[1]))
        return "\n\n".join(out)

    def watched(self, chat_id: str) -> dict[str, Any] | None:
        """What was written so far, for a page that opens now."""
        live = self.live.get(chat_id)
        return live and {
            **{k: v for k, v in live.items() if k != "started"},
            "seconds": round(time.monotonic() - live["started"], 1),
        }

    def _tell(self, chat_id: str, live: dict[str, Any], kind: str, value: Any) -> None:
        """Only for watching, so nothing that goes wrong here may cost the notes."""
        try:
            self._watch(chat_id, live, kind, value)
        except Exception:
            log.exception("Could not show the notes being written")

    def _watch(self, chat_id: str, live: dict[str, Any], kind: str, value: Any) -> None:
        if kind == "reading":
            live["reading"] = value
            self.agent.publish(chat_id, {"type": "notes", "kind": kind, "text": "", "reading": value})
            return
        if kind == "retag":  # It was a thought all along.
            live["thought"], live["text"], value = live["thought"] + live["text"], "", ""
        elif kind in ("text", "reasoning"):
            live["phase"], key = ("writing", "text") if kind == "text" else ("thinking", "thought")
            live[key] += value
        else:
            return
        self.agent.publish(chat_id, {"type": "notes", "kind": kind, "text": value})

    def _plan(self, request: Request, auto: bool) -> tuple[int, int] | None:
        """Where the notes end, up to where the model reads to write them."""
        path, cuts = request.path, context.turn_starts(request.path)
        if not cuts:
            return None
        length = request.context_length or 10**9
        # Files that are kept go to the front and stay, so they neither count as old nor as new.
        bare, free = self._bare(request), max(0, length - whole.fixed(request))
        base = bare.tokens(0, 0, notes=False)
        keep = min(free * KEEP, (bare.tokens(0, len(path)) - base) / 4)
        cut = context.first_where(cuts, lambda i: bare.tokens(i, len(path), notes=False) - base <= keep) or cuts[-1]
        # It is asked at the end of the chat, which the model has just read. In a chat that is too full already, a little before that.
        ends = cuts + [len(path)] * (path[-1]["role"] == "assistant")
        room = min(ROOM, length // 4)
        too_far = context.first_where(ends, lambda i: request.tokens(0, i) + room > length)
        fitting = [i for i in ends if too_far is None or i < too_far]
        if not fitting:
            return None
        end = fitting[-1]
        cut = min(cut, end)
        # Pinned messages stay, so they win nothing. Counting them would write new notes after every reply.
        if auto and bare.tokens(0, cut) - bare.tokens(cut, cut) < free * WORTH:
            return None
        return cut, end

    @staticmethod
    def _bare(request: Request) -> Request:
        """The same without the files that are kept."""

        def left(m: dict[str, Any]) -> dict[str, Any]:
            return (
                {**m, "parts": [p for p in m["parts"] if not p.get("keep")]}
                if any(p.get("keep") for p in m["parts"])
                else m
            )

        return replace(
            request,
            path=[left(m) for m in request.path],
            pins=[(n, left(m)) for n, m in request.pins if not m.get("only_files")],
        )

    @staticmethod
    def _fill(request: Request, text: str) -> str:
        return language.fill(text, request.settings, request.body["model"])

    async def _ask(self, request: Request, cut: int, end: int, tell: Callable[[str, Any], None]) -> str:
        length = request.context_length or 10**9
        first = (
            " ".join(" ".join(p["text"] for p in request.path[cut]["parts"] if p["type"] == "text").split())[:80]
            if cut < end
            else ""
        )
        kept = [*request.pins, *numbered(request.path[:cut])]
        starts = [f'- the whole file "{p["name"]}"' for _, m in kept if m.get("only_files") for p in m["parts"]] + [
            f'- "{" ".join(" ".join(p["text"] for p in m["parts"] if p["type"] == "text").split())[:80]}" (its start)'
            for _, m in kept
            if not m.get("only_files")
        ]
        again = sorted({p["name"] for m in request.path[:end] for p in m["parts"] if p.get("again")})
        question = self._fill(request, ASK).format(
            again=AGAIN.format(tools=" and ".join(again)) if again else "",
            upto=f'before the user\'s message that starts with "{first}"' if first else "so far",
            old=OLD if request.note else "",
            pins=PINS.format(starts="\n".join(starts)) if starts else "",
            words=max(150, min(2000, length // 45)),
        )
        messages = await asyncio.to_thread(request.messages, 0, end, self.agent.loader(request))
        return await self._write(
            request,
            [*messages, {"role": "user", "content": question}],
            round(max(500, min(8000, length - request.tokens(0, end) - 300))),
            tell,
        )

    async def _write(
        self, request: Request, messages: list[dict[str, Any]], most: int, tell: Callable[[str, Any], None]
    ) -> str:
        body = {**request.body, "temperature": 0.3, "max_tokens": most, "messages": messages}
        text, finish = "", None
        started = time.monotonic()
        async with asyncio.timeout(SECONDS):
            async for kind, value in self.agent.llm.stream(
                request.url, body, "Compaction", on_reading=lambda state: tell("reading", state)
            ):
                if kind == "break":
                    continue
                tell(kind, value)
                if kind == "text":
                    text += value
                elif kind == "retag":
                    text = ""
                elif kind == "finish":
                    finish = value
        log.info("Compaction took %.0f s", time.monotonic() - started)
        text = text.strip()
        if finish == "length":
            raise Failed("The model did not finish its notes in the room that is left.")
        if len(text) < 40 or "```openui" in text:
            raise Failed("The model did not write any notes.")
        return text
