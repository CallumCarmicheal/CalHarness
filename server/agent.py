"""Background generation. Runs belong to the server, not to the browser tab."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import (
    attachments,
    background_agents,
    context,
    efforts,
    knowledge,
    library,
    media,
    memories,
    plan,
    plan_first,
    project,
    store,
    tags,
    text_desk,
    undo,
    users,
    whole,
    workspaces,
)
from .asking import BadAnswer, Call, checked, lasted, limit_for
from .background import Background
from .compaction import ROUNDS, Compactor, Earlier, Failed, files, latest, note, numbered, pin_parts
from .continuation import GO_ON, REMEMBERED, instruction, judge
from .db import Database, look_in_memory, unsaved
from .judge import (
    ADVISED,
    GIVE_UP,
    Judge,
    Verdict,
    case,
    needs_user,
    plain,
    said_by_user,
    sensitive,
    shown,
    too_long,
    where,
)
from .library_tools import ID as LIBRARY
from .llm import LLM, LLMError
from .prompt import LoadImage, assistant_messages, build_messages, in_turns, no_images, sampling_params, since
from .providers import AT_USE
from .sources import Sources
from .tools import Options, Source, Toolbox, ToolError, cut, parse_args, written_calls
from .web import read_web

log = logging.getLogger("calharness")
# A reply that is being written is saved whole each time, so a long one is saved less often: about this many characters a second. What is lost by
# pulling the plug is a few seconds of text. The page does not depend on it, for it gets every word by itself.
SAVE_EVERY, SAVE_MOST, SAVE_RATE = 2.0, 30.0, 20_000
QUEUE_LIMIT = 5000
SIZE_EVERY = 1.0


class Busy(Exception):
    pass


def works_for_a_chat(path: list[dict[str, Any]]) -> bool:
    """Whether the last question is a task from another chat, not from the user."""
    question = next((m for m in reversed(path) if m["role"] == "user"), None)
    return any((p.get("from") or {}).get("kind") == "agent" for p in (question or {}).get("parts", []))


def last_data(parts: list[dict[str, Any]], source: str) -> Any:
    return next(
        (
            p["data"]
            for p in reversed(parts)
            if p["type"] == "tool" and p.get("server") == source and p.get("data") is not None
        ),
        None,
    )


def in_context(run: Run, request: Request, source: str) -> list[Any]:
    """What this source of tools gave with its results, of all that the model still gets to see."""
    parts = [*(p for m in request.path[run.left_out :] for p in since(m["parts"])[1]), *since(run.parts)[1]]
    return [p["data"] for p in parts if p["type"] == "tool" and p.get("server") == source and p.get("data") is not None]


def page_of(settings: dict[str, Any], context_length: int | None) -> int:
    """Letters of one piece of a long text. In a small context at most as many as it has tokens, which is about a quarter of it."""
    return min(settings["tool_result_limit"], max(2000, context_length or 10**9))


def kept_data(path: list[dict[str, Any]]) -> dict[str, Any]:
    """What each source of tools kept last on this path."""
    kept = {
        p["server"]: p["data"]
        for m in path
        for p in m["parts"]
        if p["type"] == "tool" and p.get("server") and p.get("data") is not None
    }
    if own := plan.standing(path):  # The user can have changed it since.
        kept[plan.ID] = own[1]
    return kept


# For an agent at its limit. Nobody is there to press Continue, and its last message is all that its chat gets.
SUM_UP = (
    "[This is not from the user. You have reached the limit of tool steps, so you cannot use tools any more. Write your last message now: what you found or did so far, "
    "and what is still missing or not checked.]"
)

CUT_OFFS = 2  # So often a reply goes on after its context ran full in the middle of a thought or an answer.


class Run:
    def __init__(self, message: dict[str, Any]):
        self.message = message
        self.chat_id: str = message["chat_id"]
        self.message_id: str = message["id"]
        self.parts: list[dict] = [dict(p) for p in message["parts"]]
        self.usage: dict[str, Any] = dict(message["usage"] or {})
        self.notice: str | None = None
        self.context_changed: list[str] = []
        self.phase = "waiting"
        self.size: dict[str, Any] | None = None  # How full the context is right now.
        self.sized_at = 0.0
        self.reading: dict[str, Any] | None = None  # How far the model is with the prompt.
        self.task: asyncio.Task | None = None
        self.stopping = False
        self.saved_at, self.save_after = 0.0, SAVE_EVERY
        self.thinking_since: float | None = None
        self.apart = False  # What comes next starts a new block, also when it is of the same kind.
        self.left_out = 0  # Old messages that no longer fit.
        self.has: set[str] = set()  # What plugins made that came with the question, by id.
        self.no_notes = (
            False  # It did not work in this reply, so it is not tried at every step. See `Compactor.inside`.
        )
        self.made_room = False  # Older messages were made into notes early in this reply, or that was no use.
        self.cut_off = 0  # How often it went on after the context ran full while the model was writing.
        self.capped = False  # The user has a limit for the length of a reply.
        self.approvals: dict[str, asyncio.Future[str]] = {}  # By call id: "yes", "no" or "late".
        self.checking: set[str] = set()  # Calls that a judge looks at, or will, before the user is asked.
        self.advise: Callable[[dict[str, Any]], None] | None = None  # Starts the recommendation for a call that waits.
        self.advice: dict[str, asyncio.Task[None]] = {}  # Those that are being written, by call id.
        self.waited = 0.0  # Seconds that calls waited for the user.
        self.refused = 0  # Calls in a row that it did not approve.
        self.timers: dict[str, asyncio.TimerHandle] = {}  # Of a question that does not wait for ever.
        self.places: asyncio.Semaphore | None = None  # Of an agent: it waits for one of these before it begins.
        self.tools: list[tuple[str, str]] = []  # Server and name of every tool this chat may use.


@dataclass
class Request:
    """Everything needed to ask the model, again and again while it uses tools."""

    url: str
    body: dict[str, Any]
    path: list[dict[str, Any]]  # Without the messages that notes stand for.
    system: str
    history: list[dict[str, Any]]  # What is sent of the path, with the system message.
    context_length: int | None
    vision: bool
    scale: float
    toolbox: Toolbox
    settings: dict[str, Any]
    note: dict[str, Any] | None = None  # The notes, if there are any.
    pins: list[tuple[int, dict[str, Any]]] = field(
        default_factory=list
    )  # Pinned messages that the notes stand for, with their place in the chat.
    articles: list[dict[str, Any]] = field(
        default_factory=list
    )  # Of the Knowledge Base, those that always go along in full.
    memories: memories.Known = field(default_factory=memories.Known)  # Of this chat and all levels above it.
    covered: int = 0  # How many messages the notes stand for.
    reads: list[str] = field(default_factory=list)  # The tools for the rest of a long attached text.
    own: dict[str, Source] = field(default_factory=dict)  # Tools that only this chat has.
    data: dict[str, Any] = field(
        default_factory=dict
    )  # What each source kept last in this chat, see `ToolResult.data`.

    def lead(self, start: int) -> list[dict[str, Any]]:
        """What goes in front of the first message that is sent: pinned ones that are not sent in their own place, the notes, and memories that nothing below tells."""
        return [
            *pin_parts([*self.pins, *numbered(self.path[:start], self.covered)]),
            *([self.note] if self.note else []),
            *self.memories.told(self.path[start:]),
        ]

    def messages(self, start: int, end: int, load: LoadImage, notes: bool = True) -> list[dict[str, Any]]:
        """These messages of the path as they are sent, behind the notes."""
        path = self.path[start:end]
        if notes and (lead := self.lead(start)):
            first, rest = (
                (path[0], path[1:]) if path and path[0]["role"] == "user" else ({"role": "user", "parts": []}, path)
            )
            path = [{**first, "parts": [*lead, *first["parts"]]}, *rest]
        return build_messages(
            path, self.system, self.settings["turn_context"], load, self.settings["send_thoughts"] == "all", self.reads
        )

    def tokens(self, start: int, end: int, parts: list[dict[str, Any]] = (), notes: bool = True) -> float:
        """About how large a request with these messages is, and with a reply that is being written."""

        def stand_in(url: str, side: int) -> str | None:
            return "x" if self.vision else None

        messages = self.messages(start, end, stand_in, notes) + assistant_messages(
            list(parts), stand_in, self.settings["send_thoughts"] != "none"
        )
        return context.request_tokens(messages, self.body.get("tools", [])) * self.scale


class ToolCalls:
    """Puts tool calls together from their fragments."""

    def __init__(self) -> None:
        self.calls: dict[int, dict[str, str]] = {}

    def add(self, delta: dict[str, Any]) -> None:
        call = self.calls.setdefault(delta.get("index") or 0, {"name": "", "arguments": ""})
        function = delta.get("function") or {}
        call["name"] += function.get("name") or ""
        call["arguments"] += function.get("arguments") or ""

    def finished(self) -> list[dict[str, str]]:
        return [call for _, call in sorted(self.calls.items()) if call["name"]]


class Stats:
    """Token count and speed for one or more model calls in a run."""

    def __init__(self, prompt_estimate: int) -> None:
        self.prompt_estimate = prompt_estimate
        self.started = time.monotonic()
        self.first: float | None = None
        self.chunks, self.chars = 0, 0
        self.reported: dict[str, Any] | None = None

    def tick(self, text: str = "") -> None:
        self.first = self.first or time.monotonic()
        self.chunks += 1
        self.chars += len(text)

    def in_context(self, scale: float) -> tuple[int, bool]:
        """Tokens of the prompt and what was written so far, and whether the model server counted them."""
        if (told := self.reported) and told.get("prompt_tokens"):
            return told["prompt_tokens"] + (told.get("completion_tokens") or 0), True
        # A piece usually is one token, but with a draft model it can be more.
        return round(self.prompt_estimate * scale) + max(
            self.chunks, round(self.chars / context.CHARS_PER_TOKEN)
        ), False

    def result(self, previous: dict[str, Any], finish: str | None) -> dict[str, Any]:
        reported = self.reported or {}
        tokens = reported.get("completion_tokens") or self.chunks
        seconds = time.monotonic() - self.first if self.first else 0
        return {
            "prompt_tokens": reported.get("prompt_tokens"),
            "prompt_estimate": self.prompt_estimate,
            "completion_tokens": previous.get("completion_tokens", 0) + tokens,
            "estimated": not reported or bool(previous.get("estimated")),
            "tokens_per_second": round(tokens / seconds, 1) if seconds > 0.05 and tokens > 1 else None,
            "time_to_first_token": round(self.first - self.started, 2) if self.first else None,
            "finish_reason": finish,
        }


class Agent:
    def __init__(self, db: Database, llm: LLM, sources: Sources, media_dir: Path):
        self.db, self.llm, self.sources, self.media_dir = db, llm, sources, media_dir
        self.plugin_prompts = lambda chat, visual: ""  # Set by the app.
        self.queue_of: Callable[..., list[dict[str, Any]]] = (
            lambda c, chat_id: []
        )  # Also set by the app, as is the next one.
        self.goals: Any = None  # Set by the app, see goals.py.
        self.desks = text_desk.Desks()
        self.after_reply: Callable[[str, str], Awaitable[bool]] | None = None
        self.said_meanwhile: Callable[[Any, str, str], list[dict[str, Any]]] | None = None  # See `Outbox.give`.
        self.models: dict[str, dict[str, Any]] = {}  # Last known, by id.
        self.models_of = ""  # The address they are from.
        self.runs: dict[str, Run] = {}
        self.background = Background(self)
        self.commands: Any = None  # Those in the background, a BackgroundCommands, see app.py.
        self.compactor = Compactor(self)
        self.judge = Judge(self)
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.subscribers: defaultdict[str, set[asyncio.Queue]] = defaultdict(set)

    # --- live updates -----------------------------------------------------

    async def state(self, chat_id: str) -> dict[str, Any]:
        """The whole chat, with the live reply laid over the last saved one."""

        def read(c):
            messages = store.list_messages(c, chat_id)
            tags.give(c, chat_id, messages)
            whole.tell_newer(c, chat_id, messages)
            for message in messages:
                for extra in message["extras"] or []:
                    extra.pop("job", None)  # The whole prompt of each picture once more. Only the server needs it.
            return (
                store.get_chat(c, chat_id),
                messages,
                self.queue_of(c, chat_id),
                undo.shown(c, chat_id, messages),
                memories.of_chat(c, chat_id),
            )

        chat, messages, queue, changes, remembered = await self.db.run(read)
        run = self.runs.get(chat_id)
        if run:
            for message in messages:
                if message["id"] == run.message_id:
                    message.update(
                        parts=[dict(p) for p in run.parts],
                        status="streaming",
                        phase=run.phase,
                        **({"reading": run.reading} if run.reading else {}),
                        **({"size": run.size} if run.size else {}),
                    )
        return {
            "type": "state",
            "chat": chat,
            "messages": messages,
            "running": run.message_id if run else None,
            "queue": queue,
            "compacting": self.compactor.watched(chat_id),
            "working": self.background.work_of(chat_id),
            "commands": self.commands.of(chat_id) if self.commands else [],
            "changes": changes,
            "memories": remembered,
        }

    def publish(self, chat_id: str, event: dict[str, Any]) -> None:
        for queue in self.subscribers.get(chat_id, ()):
            if queue.qsize() >= QUEUE_LIMIT:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "resync"})
            else:
                queue.put_nowait(event)

    async def publish_state(self, chat_id: str) -> None:
        if self.subscribers.get(chat_id):
            self.publish(chat_id, await self.state(chat_id))

    async def subscribe(self, chat_id: str):
        queue: asyncio.Queue = asyncio.Queue()
        self.subscribers[chat_id].add(queue)
        try:
            resync = True
            while True:
                if resync:
                    look_in_memory(await self.db.is_unsaved(chat_id))  # It can have been kept meanwhile.
                    while True:
                        snapshot = await self.state(chat_id)
                        waiting = [queue.get_nowait() for _ in range(queue.qsize())]
                        # Queued deltas are already in the snapshot. A queued state may be newer.
                        if all(e["type"] in ("delta", "size", "notes", "working") for e in waiting):
                            break
                    yield snapshot
                event = await queue.get()
                resync = event["type"] == "resync"
                if not resync:
                    yield event
        finally:
            self.subscribers[chat_id].discard(queue)
            if not self.subscribers[chat_id]:
                del self.subscribers[chat_id]

    # --- run control ------------------------------------------------------

    def ensure_idle(self, chat_id: str) -> None:
        if chat_id in self.runs:
            raise Busy("A reply is still being written in this chat. Stop it first.")

    def start(self, message: dict[str, Any], resume: bool = False, places: asyncio.Semaphore | None = None) -> None:
        """Begin writing into an assistant message. The caller holds the chat's lock. `places`: it begins once one of them is free."""
        self.ensure_idle(message["chat_id"])
        self.background.stop(message["chat_id"])  # The reply comes first.
        self.background.make_way()
        run = Run(message)
        run.places = places
        self.runs[run.chat_id] = run
        run.task = asyncio.create_task(self._run(run, message, resume))

    async def stop(self, chat_id: str) -> bool:
        run = self.runs.get(chat_id)
        if not run or not run.task:
            return False
        if not run.stopping:
            run.stopping = True
            run.task.cancel()
        await asyncio.wait([run.task])
        return True

    async def shutdown(self) -> None:
        await self.background.close()
        tasks = [r.task for r in self.runs.values() if r.task] + list(self.background.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
        await self.judge.close()

    async def _run(self, run: Run, message: dict[str, Any], resume: bool) -> None:
        outcome: dict[str, Any]
        try:
            if run.places and run.places.locked():
                await self._set_phase(run, "queued")
            async with run.places or contextlib.nullcontext():
                outcome = await (self._continue(run, message) if resume else self._reply(run, message))
                while outcome["status"] == "done" and self._ran_out(run) and (more := await self._go_on(run)):
                    outcome = more
        except asyncio.CancelledError:
            outcome = {"status": "stopped" if run.stopping else "interrupted", "error": None}
        except LLMError as error:
            outcome = {"status": "error", "error": f"{error.code}: {error}"}
        except Exception:
            log.exception("Reply failed")
            outcome = {
                "status": "error",
                "error": "internal: Something went wrong in CalHarness. See the server window.",
            }

        if resume and run.parts == message["parts"]:
            # Continue added nothing, so the reply is exactly as finished as it was before.
            if outcome["error"]:
                run.notice = outcome["error"].split(": ", 1)[1]
            outcome = {"status": message["status"], "error": message["error"], "usage": message["usage"]}
        try:
            if run.context_changed:
                run.usage["context_changed"] = run.context_changed
            if run.waited >= 1:
                run.usage["waited"] = round(run.waited)  # For the user.
            if run.left_out:
                run.usage["left_out"] = run.left_out
            fields = {"parts": run.parts, "usage": run.usage or None, **outcome}
            await self.db.run(store.update_message, run.message_id, **fields)
        except store.NotFound:
            pass
        except Exception:
            log.exception("Could not save the reply")
        finally:
            self.runs.pop(run.chat_id, None)
        went_on = False
        try:
            try:
                went_on = bool(self.after_reply) and await self.after_reply(run.chat_id, outcome["status"])
            except (Busy, asyncio.CancelledError):
                pass  # Someone else was faster, or the server closes.
            if not went_on:
                await self.publish_state(run.chat_id)
        except store.NotFound:
            return
        if run.notice:
            self.publish(run.chat_id, {"type": "notice", "message_id": run.message_id, "text": run.notice})
        if outcome["status"] == "done" and not went_on and run.chat_id not in self.runs:
            self.background.start(run.chat_id, run.message_id)

    # --- writing ----------------------------------------------------------

    def _append(self, run: Run, kind: str, text: str) -> None:
        if not run.parts or run.parts[-1]["type"] != kind or run.apart:
            self._end_thought(run)
            run.apart = False
            run.parts.append({"type": kind, "text": ""})
        if kind == "reasoning" and run.thinking_since is None:
            run.thinking_since = time.monotonic()
        run.parts[-1]["text"] += text
        self.publish(
            run.chat_id,
            {
                "type": "delta",
                "message_id": run.message_id,
                "index": len(run.parts) - 1,
                "kind": kind,
                "text": text,
            },
        )

    def _end_thought(self, run: Run) -> None:
        """Notes how long the model thought, once it does something else."""
        if run.thinking_since is not None and run.parts and run.parts[-1]["type"] == "reasoning":
            run.parts[-1]["seconds"] = round(run.parts[-1].get("seconds", 0) + time.monotonic() - run.thinking_since, 1)
            self.publish(
                run.chat_id,
                {
                    "type": "part",
                    "message_id": run.message_id,
                    "index": len(run.parts) - 1,
                    "part": dict(run.parts[-1]),
                },
            )
        run.thinking_since = None

    async def _set_phase(self, run: Run, phase: str) -> None:
        if run.phase != phase:
            run.phase, run.reading = phase, None
            self.publish(run.chat_id, {"type": "phase", "message_id": run.message_id, "phase": phase})

    def _tell_size(self, run: Run, request: Request, stats: Stats, now: bool = False) -> None:
        """How full the context is, about once a second while a reply is written."""
        if not now and time.monotonic() - run.sized_at < SIZE_EVERY:
            return
        run.sized_at = time.monotonic()
        tokens, exact = stats.in_context(request.scale)
        run.capped = bool(request.body.get("max_tokens"))
        run.size = {
            "tokens": tokens,
            "exact": exact,
            "context_length": request.context_length,
            "left_out": run.left_out,
        }
        self.publish(run.chat_id, {"type": "size", "message_id": run.message_id, "size": run.size})

    def _reading(self, run: Run) -> Callable[[dict[str, Any]], None]:
        def tell(state: dict[str, Any]) -> None:
            run.reading = state
            self.publish(
                run.chat_id, {"type": "phase", "message_id": run.message_id, "phase": "waiting", "reading": state}
            )

        return tell

    async def _save(self, run: Run) -> None:
        if time.monotonic() - run.saved_at >= run.save_after:
            await self._save_now(run)

    async def _save_now(self, run: Run) -> None:
        run.saved_at = time.monotonic()
        size = sum(len(p.get("text") or p.get("result") or "") for p in run.parts)
        run.save_after = min(SAVE_MOST, max(SAVE_EVERY, size / SAVE_RATE))
        await self.db.run(store.update_message, run.message_id, parts=run.parts)

    async def list_models(self, settings: dict[str, Any], every: bool = False) -> list[dict[str, Any]]:
        """Those that can be used. `every`: also the ones that are switched off, for administrators and the monitor."""
        url = settings["lmstudio_url"]
        models = await self.llm.models(url, every=True)
        on = [m for m in models if not m["off"]]
        self.models, self.models_of = {m["id"]: m for m in on}, url
        return models if every else on

    async def model(self, settings: dict[str, Any], id: str) -> dict[str, Any]:
        """What the model server says about a model. Empty if it says nothing."""
        if self.models_of != settings["lmstudio_url"] or not (self.models.get(id) or {}).get("context_length"):
            try:
                await self.list_models(settings)
            except LLMError:
                pass  # The request itself will report it.
        return self.models.get(id) or {}

    async def right_model(self, settings: dict[str, Any], path: list[dict[str, Any]], wanted: str | None) -> str:
        """The wanted model. Another one that is loaded when none was chosen, or when the model server does not have it: a chat may
        still name one of a server that was used before."""
        if wanted and self.llm.is_off(wanted):
            wanted = None
        if wanted and self.models_of == settings["lmstudio_url"] and (wanted in self.models or self.llm.can(AT_USE)):
            return wanted
        if wanted:
            try:
                there = {m["id"] for m in await self.list_models(settings)}
            except LLMError:
                return wanted  # The request itself will report it.
            if not there or wanted in there or self.llm.can(AT_USE):
                return wanted
        return await self.pick_model(settings, path)

    async def pick_model(self, settings: dict[str, Any], path: list[dict[str, Any]]) -> str:
        """A loaded model, for when none was chosen. The one this chat used last, if it is still loaded."""
        loaded = [m for m in await self.list_models(settings) if m["loaded"] is not False]
        if not loaded:
            raise LLMError("no_model", f"No model is loaded in {self.llm.name}. Load one, then try again.")
        last = next((m["model"] for m in reversed(path) if m["model"]), None)
        return last if any(m["id"] == last for m in loaded) else loaded[0]["id"]

    async def prepare(
        self, settings: dict[str, Any], chat: dict[str, Any], path: list[dict[str, Any]], model: str
    ) -> tuple[Request, list]:
        """The request for a reply below this path, and the sections of its system message."""
        if chat.get("asks"):
            settings, other, above = await self.behind(chat)
            request, sections = await self.prepare(settings, other, [*above, *path], model)
            request.body.pop("tools", None)  # It only answers from what was said there.
            request.toolbox = Toolbox([], set(), request.context_length, request.vision, self.sources.texts)
            return request, sections
        chat = store.as_allowed(chat, settings)
        covered = latest(path)
        # Files of a chat that is saved are in the Library. Where the model cannot look there, this chat gives them itself.
        long = [
            p for p in files(path) if p.get("size")
        ]  # Too long for their message, so there is only the start in it.
        offered = bool(covered or long) and await self.sources.offers(chat, LIBRARY, "view_item")
        in_library = offered and not chat["temporary"]
        gives = [
            *({} if in_library else {p["id"]: p for p in files(path[:covered])}).values(),
            *([] if offered else long),
        ]
        own = (
            {
                Earlier.id: Earlier(
                    path[:covered],
                    page_of(settings, (await self.model(settings, model)).get("context_length")),
                    gives,
                    lambda id: self._whole_text(id, chat["id"]),
                )
            }
            if covered or gives
            else {}
        )
        if (
            self.goals and chat["goal"]
        ):  # Also when it is over, so that the prompt stays as it is until the user clears it.
            own[self.goals.id] = self.goals
        own |= self.desks.tools(chat["id"])
        toolbox, known = await self.toolbox(settings, chat, model, own), await self.model(settings, model)
        articles, who = await self._articles(chat), users.current()
        sections, tools = (
            context.baseline(
                context.Source(
                    settings,
                    chat,
                    toolbox,
                    self.plugin_prompts(chat, (chat.get("ui_mode") or settings["ui_mode"]) != "off"),
                    model,
                    project.section(await self.project_of(settings, chat, path, known.get("context_length"))),
                    whole.section(articles),
                    await self.db.run(users.told_name, who.id) if who else "",
                )
            ),
            toolbox.definitions(),
        )
        reads = [
            name
            for name, t in toolbox.all.items()
            if (t.source, t.name)
            in ((LIBRARY, "search_items"), (LIBRARY, "view_item"), (Earlier.id, "read_attachment"))
        ]
        body = {"model": model, **sampling_params(settings["sampling"])}
        if effort := efforts.chosen(known, settings["reasoning_effort"]):
            body["reasoning_effort"] = effort
        if tools:
            body["tools"] = tools
        return Request(
            url=settings["lmstudio_url"],
            body=body,
            path=path[covered:],
            note=note(path, in_library),
            reads=reads,
            pins=numbered(path[:covered]),
            articles=articles,
            memories=(await self.db.run(memories.known, chat, who)).limit(
                settings["memory_budget"], known.get("context_length")
            ),
            covered=covered,
            own=own,
            data=kept_data(path),
            system=context.system_text(sections),
            history=[],
            context_length=known.get("context_length"),
            vision=known.get("vision") is not False,
            scale=context.scale(path),
            toolbox=toolbox,
            settings=settings,
        ), sections

    async def behind(self, chat: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        """The chat that a question is about, as it is now. Whoever wants an answer has to be allowed to read it, each time."""
        who = users.current()

        def read(c):
            if (
                not (
                    row := c.execute(
                        "SELECT * FROM chats WHERE id = ? AND workspace_id = ?",
                        (chat["asks"], workspaces.of_chat(c, chat)),
                    ).fetchone()
                )
                or users.Access(c, who).chat(dict(row)) < users.READ
            ):
                return None
            other = store.get_chat(c, chat["asks"])
            return store.settings_for(c, other["id"]), other, store.answered(c, other)

        with unsaved(False):
            found = await self.db.run(read)
        if not found or not found[2]:
            raise LLMError("chat_gone", "The chat that this question is about cannot be read any more.")
        return found

    async def project_of(
        self,
        settings: dict[str, Any],
        chat: dict[str, Any],
        path: list[dict[str, Any]],
        context_length: int | None,
        save: bool = False,
    ) -> dict[str, Any] | None:
        """What the project says to the model in this chat. The file is only looked at where the model has to read from the start anyway."""
        if not settings["project_notes"]:
            return None
        row, mounts = await self.db.run(lambda c: (project.kept(c, chat["id"]), workspaces.mounts_of(c, chat)))
        below = next((m["id"] for m in reversed(path) if m.get("compact")), "")
        begins = not row and not any(m["role"] == "assistant" for m in path) and not chat["parent_id"]
        who = users.current()
        if not (begins or row and row["below"] != below) or not (who and who.computer):
            return row
        found = await asyncio.to_thread(project.look, mounts, chat, context_length)
        if save and (found or row):
            await self.db.run(project.keep, chat["id"], found, below)
        return found

    async def _articles(self, chat: dict[str, Any]) -> list[dict[str, Any]]:
        """Not for sub-agents, which would each read them again."""
        who = users.current()
        if chat["parent_id"] or not who or not await self.sources.offers(chat, knowledge.ID, "open"):
            return []
        return await self.db.run(knowledge.always, self.sources.builtin[LIBRARY].folder, chat, who.id)

    async def _whole_text(self, id: str, chat_id: str) -> str | None:
        return await self.db.run(library.text_of, self.sources.builtin[LIBRARY].folder, id, chat_id)

    def loader(self, request: Request) -> LoadImage:
        return (lambda url, side: attachments.data_url(self.media_dir, url, side)) if request.vision else no_images

    async def fit(self, request: Request, parts: list[dict[str, Any]]) -> int:
        """Fills in the history, without the oldest turns if they no longer fit. Returns how many messages that is."""

        def work() -> int:
            def measure(left_out: int) -> float:
                return request.tokens(left_out, len(request.path), parts)

            left_out = 0
            if length := request.context_length:
                left_out = context.fit(
                    request.path, measure, length - context.reply_room(length, request.body.get("max_tokens"))
                )
            request.history = request.messages(left_out, len(request.path), self.loader(request))
            return left_out

        return await asyncio.to_thread(work)

    async def toolbox(
        self, settings: dict[str, Any], chat: dict[str, Any], model: str, own: dict[str, Source] | None = None
    ) -> Toolbox:
        def read(c):
            return store.server_options(c), store.permissions(c)

        options, permissions = await self.db.run(read)
        # What some sources offer depends on the chat.
        chosen = [
            (await s.in_chat(chat) if hasattr(s, "in_chat") else s, o) for s, o in self.sources.for_chat(options, chat)
        ] + [(s, Options(loading="always", notes=getattr(s, "tells", False))) for s in (own or {}).values()]
        known = await self.model(settings, model)
        # The user can turn a tool off or on for one chat, also one that is off in general.
        named = {
            *permissions,
            *((server, tool) for server, tools in chat["overrides"].get("tool_policy", {}).items() for tool in tools),
        }
        denied = {key for key in named if self.sources.policy(permissions, chat, *key) == "deny"}
        return Toolbox(
            chosen, denied, known.get("context_length"), known.get("vision") is not False, self.sources.texts
        )

    async def _context(self, run: Run, message: dict[str, Any], rounds: int = ROUNDS) -> Request:
        def read(c):
            return (
                store.settings_for(c, message["chat_id"]),
                store.get_chat(c, message["chat_id"]),
                store.path_to(c, message["parent_id"]),
            )

        settings, chat, path = await self.db.run(read)
        given = {p["made"]["extra"] for p in run.parts if p.get("given")}
        for extra in (e for m in path for e in m["extras"] or []):
            if extra["id"] in given:  # It stands in this reply already.
                extra["shared"] = False
            elif extra.get("shared", True) and tags.usable(extra):
                run.has.add(extra["id"])
        if (chosen := message["model"] or chat["model"]) and self.llm.is_off(chosen):
            raise self.llm.refused(chosen)  # The user picks another one. For a chat that names none, one is found.
        model = await self.right_model(settings, path, message["model"] or chat["model"] or settings["default_model"])
        if model != message["model"]:
            message["model"] = model
            await self.db.run(store.update_message, message["id"], model=model)
        await self.project_of(
            settings, chat, path, (await self.model(settings, model)).get("context_length"), save=True
        )
        request, sections = await self.prepare(settings, chat, path, model)
        request.memories.said = {p.get("call_id") for p in run.parts}  # What this reply saved itself stands in it.
        new = context.fingerprint(sections, request.body.get("tools", []))
        sent = await self.db.run(store.swap_baseline, chat["id"], new)
        if sent is not None and any(m["role"] == "assistant" for m in path):
            run.context_changed = context.changed_sections(sent, new) or run.context_changed
        # Also with everything else left out. Notes would take long and help nothing then.
        await asyncio.to_thread(whole.check, request, (context.turn_starts(request.path) or [0])[-1], run.parts)
        run.left_out = await self.fit(request, run.parts)
        if (
            rounds
            and settings["compact"]
            and (run.left_out or await self._tight(run, request))
            and self.compactor.may_try(chat["id"], path)
        ):
            # Better than dropping the oldest messages. It is usually done after a reply, before it comes to this.
            await self._set_phase(run, "compacting")
            try:
                if await self.compactor.run(chat["id"], path, request, auto=True):
                    return await self._context(run, message, rounds - 1)
            except (LLMError, TimeoutError, Failed) as error:
                log.info("Compaction failed: %s", error)
        await asyncio.to_thread(whole.check, request, run.left_out, run.parts)
        await asyncio.to_thread(self._pins_fit, request, run.left_out)
        return request

    @staticmethod
    def _pins_fit(request: Request, left_out: int) -> None:
        """The oldest messages can be left out, but pinned ones never are. So the user has to hear it when they are too much."""
        length, end = request.context_length, len(request.path)
        if (
            not length
            or not (request.pins or numbered(request.path[:left_out]))
            or request.tokens(left_out, end) < length
        ):
            return
        pinned = request.tokens(left_out, end) - request.tokens(left_out, end, notes=False)
        if pinned > length * 0.2:
            raise LLMError(
                "context_exceeded",
                f"The pinned messages take about {round(pinned):,} of {length:,} tokens, so there is no room for your question. Unpin some of them and try again.",
            )

    async def _reply(self, run: Run, message: dict[str, Any]) -> dict[str, Any]:
        return await self._steps(run, await self._context(run, message))

    async def _steps(self, run: Run, request: Request, used: int = 0) -> dict[str, Any]:
        """Ask the model, run the tools it calls, and ask again until it answers."""
        agent = works_for_a_chat(request.path)
        while used < request.settings["agent_steps" if agent else "max_steps"]:
            calls = await self._turn(run, request)
            if not calls:
                return {"status": "done", "error": None}
            await self._run_calls(run, request, calls)
            used += 1
        if agent:
            await self._turn(run, request, SUM_UP)
        run.usage["finish_reason"] = "max_steps"
        return {"status": "done", "error": None}

    @staticmethod
    async def _tight(run: Run, request: Request) -> bool:
        """Whether a long thought and an answer may not fit any more, although the next step still does."""
        length, most = request.context_length, request.body.get("max_tokens")
        if not length or (room := context.step_room(length, most)) <= context.reply_room(length, most):
            return False
        return await asyncio.to_thread(request.tokens, run.left_out, len(request.path), run.parts) > length - room

    @staticmethod
    def _full(run: Run, request: Request, stats: Stats) -> bool:
        """Some servers drop the start of the chat then, and go on without a word. So the app stops the model itself."""
        return bool(
            request.context_length
            and request.settings["compact"]
            and run.cut_off < CUT_OFFS
            and stats.in_context(request.scale)[0] >= request.context_length
        )

    @staticmethod
    def _ran_out(run: Run) -> bool:
        """Whether this reply ended because the context was full, and not at the limit that the user set."""
        size = run.size or {}
        return bool(
            run.usage.get("finish_reason") == "length"
            and size.get("context_length")
            and size["tokens"] >= size["context_length"] * (0.98 if run.capped else 0.9)
        )

    async def _go_on(self, run: Run, undo: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """The last resort when the context ran full while the model was thinking or writing: notes, and then it goes on where it was.
        None when there is no way, and the reply stays as it is."""
        last = run.parts[-1] if run.parts else {}
        if run.cut_off >= CUT_OFFS or last.get("type") not in ("text", "reasoning") or not last["text"].strip():
            return None
        run.cut_off += 1
        try:
            request = await self._context(run, run.message)
        except LLMError as error:
            log.info("No room for a reply that was cut off: %s", error)
            return None
        if not request.settings["compact"] or not await self.compactor.cut_off(run, request):
            return None
        if undo:
            await self.db.run(store.update_message, run.message_id, undo=undo)
        if last["type"] == "text":
            return await self._write_on(run, {**run.message, "parts": run.parts, "usage": run.usage}, undo)
        run.apart = True
        return await self._reply(run, run.message)

    async def _give(self, run: Run) -> None:
        """What came since the last step: pictures that the user wants the model to see, results of agents in the background, and what the user wrote.
        At the first step the question brings it."""
        who = users.current()

        def work(c):
            agents = background_agents.take(c, run.chat_id, run.message_id)
            said = self.said_meanwhile(c, run.chat_id, who.id if who else users.FIRST) if self.said_meanwhile else []
            return [*store.give_wanted(c, run.message, run.has), *({**p, "given": True} for p in agents), *said]

        if run.parts and (new := await self.db.run(work)):
            run.parts += new
            await self._save_now(run)
            await self.publish_state(run.chat_id)

    async def _turn(self, run: Run, request: Request, last: str = "") -> list[dict[str, str]]:
        """One answer of the model, and the tools it wants to call. `last`: what it is told when it may not call any more."""
        await self._set_phase(run, "waiting")
        await self._give(run)
        # Tool results can fill the context in the middle of a reply.
        before, run.left_out = run.left_out, await self.fit(request, run.parts)
        tight = request.settings["compact"] and not run.made_room and await self._tight(run, request)
        run.made_room = run.made_room or tight
        if tight or run.left_out > before and request.settings["compact"]:
            request.__dict__.update((await self._context(run, run.message)).__dict__)
            await self._set_phase(run, "waiting")
        if request.settings["compact"]:
            await self.compactor.inside(run, request)
        messages = request.history + await asyncio.to_thread(
            assistant_messages, run.parts, self.loader(request), request.settings["send_thoughts"] != "none"
        )
        body = request.body
        if last:
            messages.append({"role": "user", "content": last})
            if "tools" in body:  # They stay in the prompt, so that the server need not read all of it again.
                body = {**body, "tool_choice": "none"}
        first = len(run.parts)
        stats, finish, calls = Stats(context.request_tokens(messages, request.body.get("tools", []))), None, ToolCalls()
        self._tell_size(run, request, stats, now=True)
        stream = self.llm.stream(request.url, {**body, "messages": messages}, on_reading=self._reading(run))
        try:
            async for kind, value in stream:
                if kind in ("text", "reasoning"):
                    stats.tick(value)
                    self._tell_size(run, request, stats)
                    await self._set_phase(run, "writing" if kind == "text" else "thinking")
                    self._append(run, kind, value)
                    await self._save(run)
                    if self._full(run, request, stats):
                        finish = "length"
                        break
                elif kind == "break":
                    self._end_thought(run)
                    run.apart = True
                elif kind == "retag":
                    run.apart = True
                    for part in run.parts[first:]:
                        part["type"] = "reasoning"
                    run.thinking_since = stats.first
                    await self.publish_state(run.chat_id)
                elif kind == "tool":
                    stats.tick((value.get("function") or {}).get("arguments") or "")
                    self._tell_size(run, request, stats)
                    self._end_thought(run)
                    calls.add(value)
                    await self._set_phase(run, "calling")
                elif kind == "usage":
                    stats.reported = value
                elif kind == "finish":
                    finish = value
        except LLMError as error:
            if error.code != "context_exceeded" or len(run.parts) == first or not request.settings["compact"]:
                raise
            finish = "length"  # It ran full in the middle, and this server calls that an error.
        finally:
            await stream.aclose()
            self._end_thought(run)
            run.usage = stats.result(run.usage, finish)
            self._tell_size(run, request, stats, now=True)
            if stats.reported:  # The next step of this reply is estimated better.
                request.scale = context.scale([{"usage": run.usage}])
        return calls.finished() or await self._written_calls(run, request, first)

    async def _written_calls(self, run: Run, request: Request, first: int) -> list[dict[str, str]]:
        """Calls that came as text at the end of this step. They go through the same permissions as any other."""
        part = run.parts[-1] if len(run.parts) > first else None
        if not part or part["type"] != "text" or "<tool_call>" not in part["text"]:
            return []
        text, calls = written_calls(part["text"], request.toolbox)
        if calls:
            log.info("%d tool calls came as text and are run", len(calls))
            part["text"] = text
            if not text:
                run.parts.pop()
            await self.publish_state(run.chat_id)
        return calls

    # --- tools ------------------------------------------------------------

    async def _show(self, run: Run, part: dict[str, Any]) -> None:
        index = next(i for i, p in enumerate(run.parts) if p is part)
        self.publish(run.chat_id, {"type": "part", "message_id": run.message_id, "index": index, "part": dict(part)})
        # That a call begins is not worth writing. What it did is, and so is a question to the user.
        if part["type"] != "tool" or part["status"] not in ("waiting", "running"):
            await self._save_now(run)

    def _part(self, toolbox: Toolbox, call: dict[str, str], step: int) -> dict[str, Any]:
        """What is stored and shown for a call. `args` is what the model sent, `input` what the tool gets."""
        part: dict[str, Any] = {
            "type": "tool",
            "call_id": uuid.uuid4().hex[:12],
            "name": call["name"],
            "step": step,
            "args": {},
            "status": "waiting",
        }
        try:
            part["args"] = parse_args(call["arguments"])
            if call["name"] == "describe_tools" and toolbox.on_demand:
                part.update(
                    server="", tool="describe_tools", result=toolbox.describe(part["args"].get("names")), status="done"
                )
            else:
                tool, given = toolbox.resolve(call["name"], part["args"])
                part.update(server=tool.source, tool=tool.name, input=given)
        except ToolError as error:
            part.update(status="error", result=f"Error: {error}")
            if not part["args"] and call["arguments"].strip():
                part["raw"] = call["arguments"][:2000]
        return part

    async def _run_calls(self, run: Run, request: Request, calls: list[dict[str, str]]) -> None:
        step = 1 + max((p["step"] for p in run.parts if p["type"] == "tool"), default=0)
        parts = [self._part(request.toolbox, call, step) for call in calls]
        policies, chat, settings = await self.db.run(
            lambda c: (store.permissions(c), store.get_chat(c, run.chat_id), store.settings_for(c, run.chat_id))
        )
        run.tools = [(t.source, t.name) for t in request.toolbox.all.values()]
        known = {(t.source, t.name): t for t in request.toolbox.all.values()}
        for part in parts:
            # Only the user's own choice counts here, whatever the server says about its tools.
            allowed = (
                part.get("server") in request.own
                or self.sources.policy(policies, chat, part.get("server"), part.get("tool")) == "allow"
            )
            if settings["approval"] == "plan" and part["status"] == "waiting" and part.get("server") not in request.own:
                tool = known.get((part["server"], part["tool"]))
                held = plan_first.verdict(part, tool, part["server"] in self.sources.builtin)
                if held == "no":
                    part.update(status="denied", result=plan_first.REFUSED)
                elif held == "ask":
                    allowed = False
            if (
                part["status"] == "waiting"
                and (ask := await self._ask(run, request, part))
                and (ask["needed"] or not allowed)
            ):
                part["ask"] = ask
            if part["status"] == "waiting" and (part.get("ask") or not allowed):
                part.update(status="approval", **({"allowed": True} if allowed else {}))
                run.approvals[part["call_id"]] = asyncio.get_running_loop().create_future()
                if settings["approval"] == "auto" and (part.get("ask") or {}).get("kind") != "question":
                    if why := needs_user(part, self.judge.trusts(settings, run.message["model"])) or (
                        "Several calls in a row were not approved, so the rest of this reply is yours to decide."
                        if run.refused >= GIVE_UP
                        else None
                    ):
                        # The user decides, with a recommendation beside the question: by itself, or when they ask for it.
                        part["auto"] = {
                            "ok": False,
                            "reason": why,
                            "by": "rules",
                            **({"piece": line} if (line := where(plain(part), why)) else {}),
                            **(
                                {}
                                if too_long(part, ADVISED)
                                else {"asking" if settings["judge_advice"] else "offer": True}
                            ),
                        }
                        log.info("Auto-approve left %s of %s to the user: %s", part["tool"], part["server"], why)
                    else:
                        part["checking"] = True
                        run.checking.add(part["call_id"])
            run.parts.append(part)
            await self._show(run, part)

        def advise(part: dict[str, Any]) -> None:
            if part["call_id"] not in run.advice:
                run.advice[part["call_id"]] = asyncio.create_task(self._advise(run, request, part))

        run.advise = advise
        together: list[asyncio.Task[None]] = []
        try:
            for part in parts:
                beside_others = part.get("tool") in getattr(self.sources.get(part.get("server")), "together", ())
                if together and not beside_others:
                    await asyncio.gather(*together)  # All others keep their order.
                if part["status"] == "approval" and not (
                    part.get("checking") and await self._judged(run, request, part)
                ):
                    await self._set_phase(run, "approval")
                    if (part.get("auto") or {}).get("asking"):
                        advise(part)
                    try:
                        allowed = await self._allowed(run, request, part)
                    finally:
                        if advice := run.advice.pop(part["call_id"], None):
                            advice.cancel()
                        for key in ("asking", "offer"):
                            (part.get("auto") or {}).pop(key, None)
                    if not allowed:
                        await self._show(run, part)
                        continue
                if part["status"] in ("approval", "waiting"):
                    await self._set_phase(run, "tool")
                    if beside_others:
                        together.append(asyncio.create_task(self._run_call(run, request, part)))
                    else:
                        await self._run_call(run, request, part)
            await asyncio.gather(*together)
        except asyncio.CancelledError:
            for task in together:
                task.cancel()
            await asyncio.gather(*together, return_exceptions=True)
            run.parts[:] = store.settle(run.parts)
            raise
        finally:
            for timer in run.timers.values():
                timer.cancel()
            for advice in run.advice.values():
                advice.cancel()
            run.approvals.clear()
            run.advice.clear()
            run.advise = None
            run.checking.clear()
            run.timers.clear()

    async def _ask(self, run: Run, request: Request, part: dict[str, Any]) -> dict[str, Any] | None:
        """What the tool itself wants to know from the user before it runs. A call that cannot work ends here, so nobody is asked for nothing."""
        source = request.own.get(part["server"]) or self.sources.get(part["server"])
        if not hasattr(source, "ask"):
            return None
        try:
            async with asyncio.timeout(10):  # It may look at a drive that sleeps or is gone.
                ask = await source.ask(
                    Call(
                        part["tool"],
                        part["input"],
                        run.chat_id,
                        context=in_context(run, request, part["server"]),
                        used=tuple({p["server"] for p in run.parts if p["type"] == "tool" and p["status"] == "done"}),
                    )
                )
        except ToolError as error:
            part.update(
                status="error", result=f"Error: {error}", **({"data": error.data} if error.data is not None else {})
            )
            return None
        except Exception:
            log.exception("A tool could not say what it wants to ask")
            return None
        if ask and ask.about:
            part["about"] = ask.about
        return ask.shown() if ask else None

    async def _verdict(self, run: Run, request: Request, part: dict[str, Any], advice: bool = False) -> Verdict:
        """What the judge thinks of a call. `advice`: as a recommendation for the user."""

        def read(c):
            chat = store.get_chat(c, run.chat_id)
            path = own = store.path_to(c, run.message_id)
            if chat["parent_id"] and (
                parent := c.execute("SELECT active_leaf_id FROM chats WHERE id = ?", (chat["parent_id"],)).fetchone()
            ):
                path = store.path_to(c, parent["active_leaf_id"])  # An agent works on what the user wanted there.
            asked = next((m for m in reversed(own) if m["role"] == "user"), None)
            task = (
                "\n".join(p["text"] for p in asked["parts"] if p["type"] == "text")
                if asked and any(p["type"] == "context" and p.get("from") for p in asked["parts"])
                else ""
            )
            return (
                store.settings_for(c, run.chat_id),
                said_by_user(path),
                task,
                workspaces.mounts_of(c, chat)
                if part["server"] == "files"
                else [{"path": f, "access": "r"} for f in store.image_folders(c, run.chat_id)]
                if part["server"] == "images"
                else [],
            )

        settings, said, task, mounts = await self.db.run(read)
        about = next(
            (
                t.description
                for t in request.toolbox.all.values()
                if (t.source, t.name) == (part["server"], part["tool"])
            ),
            "",
        )
        web = read_web([*request.path, {"parts": run.parts}])
        state = await asyncio.to_thread(case, part, said, task, about, mounts, settings["judge_rules"], web)
        model, secret = run.message["model"], sensitive(part)
        if advice:
            return await self.judge.advise(settings, model, state, secret, plain(part))
        return await self.judge.decide(settings, model, state, secret)

    async def _advise(self, run: Run, request: Request, part: dict[str, Any]) -> None:
        """A recommendation for a call that is the user's to decide. It changes nothing but what they read."""
        started = time.monotonic()
        verdict = await self._verdict(run, request, part, advice=True)
        part["auto"].pop("asking", None)
        part["auto"]["judge"] = shown(verdict, started)
        await self._show(run, part)

    async def _judged(self, run: Run, request: Request, part: dict[str, Any]) -> bool:
        """Whether the judge lets this call run. The user can answer while it thinks, and then that counts."""
        id = part["call_id"]
        waiting = run.approvals[id]
        still = lambda c: store.settings_for(c, run.chat_id)["approval"] == "auto"  # noqa: E731
        await self._set_phase(run, "checking")
        started, thinking = time.monotonic(), asyncio.create_task(self._verdict(run, request, part))
        try:
            await asyncio.wait({thinking, waiting}, return_when=asyncio.FIRST_COMPLETED)
            verdict = thinking.result() if thinking.done() else None
            # The user may have turned this off meanwhile.
            ok = bool(verdict and verdict.ok) and await self.db.run(still)
        finally:
            thinking.cancel()
            run.checking.discard(id)
            part.pop("checking", None)
        if waiting.done() or not verdict:
            return False
        part["auto"] = {**shown(verdict, started), "ok": ok}
        run.refused = 0 if ok else run.refused + 1
        if ok:
            run.approvals.pop(id)
            if (part.get("ask") or {}).get("controls"):
                part["answers"] = checked(part["ask"], None)  # As it stands there before anybody chooses.
            return True
        await self._show(run, part)
        return False

    async def _allowed(self, run: Run, request: Request, part: dict[str, Any]) -> bool:
        """Waits for the user, for as long as this tool may. Sets the result when the answer is no."""
        id, seconds = part["call_id"], limit_for(request.settings, part["server"], part["tool"])
        while True:
            waiting = run.approvals[id]
            if seconds and not waiting.done():
                # The time starts when it is this call's turn, not while the ones before it are still open.
                part.update(until=round((time.time() + seconds) * 1000), limit=seconds)
                run.timers[id] = asyncio.get_running_loop().call_later(
                    seconds, lambda asked=waiting: asked.done() or asked.set_result("late")
                )
                await self._show(run, part)
            since = time.monotonic()
            answer = await waiting
            run.waited += time.monotonic() - since
            if timer := run.timers.pop(id, None):
                timer.cancel()
            part.pop("until", None)
            if answer == "late":
                part.update(
                    status="denied",
                    late=True,
                    result=f"The user did not respond within {lasted(seconds)}, so "
                    + (
                        "there is no answer. They may be away."
                        if (part.get("ask") or {}).get("kind") == "question"
                        else "this was not allowed. They may be away. Go on without it, and say so."
                    ),
                )
                return False
            if answer == "no":
                question = (part.get("ask") or {}).get("kind") == "question"
                part.update(
                    status="denied",
                    result=part.get("result")
                    or ("The user did not want to answer this." if question else "The user did not allow this call."),
                )
                return False
            if not part.get("changed"):
                return True
            # The user changed what is sent, so what they allowed may be something else now.
            ask = await self._ask(run, request, part)
            if part["status"] == "error":
                return False
            if ask == part.get("ask") or not ask:
                part.pop("ask", None) if not ask else None
                return True
            part["ask"] = ask
            part.pop("answers", None)
            run.approvals[id] = asyncio.get_running_loop().create_future()
            await self._show(run, part)

    @staticmethod
    def _room(run: Run, request: Request) -> int | None:
        if not (length := request.context_length):
            return None
        return round(
            length
            - context.reply_room(length, request.body.get("max_tokens"))
            - request.tokens(run.left_out, len(request.path), run.parts)
        )

    async def _as_it_is(self, run: Run) -> dict[str, Any]:
        """The message that is being written, with what the user made of the plan meanwhile."""
        own = await self.db.run(lambda c: store.get_message(c, run.message_id)["plan"])
        return {"parts": run.parts, "plan": own}

    async def _plan_now(self, run: Run) -> Any:
        own = plan.standing([await self._as_it_is(run)])
        return own[1] if own else None

    async def _run_call(self, run: Run, request: Request, part: dict[str, Any]) -> None:
        part["status"] = "running"
        await self._show(run, part)

        async def tell(data: Any) -> None:
            part["data"] = data
            await self._show(run, part)

        started, seconds, whole = time.monotonic(), request.settings["tool_timeout"], False
        try:
            source = request.own.get(part["server"]) or self.sources.get(part["server"])
            if not source:
                raise ToolError(f"The server {part['server']} was turned off.")
            async with asyncio.timeout(None if getattr(source, "patient", False) else seconds):
                if hasattr(source, "run"):
                    result = await source.run(
                        Call(
                            part["tool"],
                            part["input"],
                            run.chat_id,
                            part.get("ask"),
                            part.get("answers") or {},
                            lambda: self._room(run, request),
                            tell,
                            in_context(run, request, part["server"]),
                            run.message_id,
                            part["call_id"],
                            page_of(request.settings, request.context_length),
                            (
                                await self._plan_now(run)
                                if part["server"] == plan.ID
                                else last_data(run.parts, part["server"])
                            )
                            or request.data.get(part["server"]),
                        )
                    )
                else:
                    result = await source.call(part["tool"], part["input"])
            whole = result.whole
            texts, images = [result.text] if result.text.strip() else [], []
            for data, kind in result.images:
                url = await asyncio.to_thread(media.save, self.media_dir, data, kind)
                images.append(url) if url else None
                if result.captioned:
                    continue
                texts.append(
                    f"[Image shown to the user. Its address for an openui-lang block: {url}]"
                    if url
                    else f"[an image that cannot be shown: {kind}]"
                )
            text, status = "\n\n".join(texts) or "(no output)", "error" if result.error else "done"
            if images:
                part["images"] = images
            if result.data is not None:
                part["data"] = result.data
            if result.again:
                part["again"] = result.again
        except TimeoutError:
            text, status = f"Error: The tool did not finish within {seconds} seconds and was stopped.", "error"
        except ToolError as error:
            text, status = f"Error: {error}", "error"
            if error.data is not None:
                part["data"] = error.data
        except Exception:
            log.exception("A tool failed")
            text, status = "Error: The tool failed inside CalHarness.", "error"
        part["result"], full = cut(text, len(text) if whole else request.settings["tool_result_limit"])
        if full:
            part["full_length"] = full
        if news := plan.news([*request.path, await self._as_it_is(run)]):
            part["plan_at"], said = news
            part["result"] += f"\n\n[This is not from the tool. {said}]"
        part.update(status=status, seconds=round(time.monotonic() - started, 1))
        await self._show(run, part)

    def waits_for(self, chat_id: str) -> str | None:
        """The call that waits for the user, if one does."""
        run = self.runs.get(chat_id)
        return (
            next((id for id, a in run.approvals.items() if not a.done() and id not in run.checking), None)
            if run
            else None
        )

    def question(self, chat_id: str) -> dict[str, Any]:
        """What the user is asked there, for the list of all that waits for them."""
        id = self.waits_for(chat_id)
        if not id:
            return {"waits_for": None}
        part = next((p for p in self.runs[chat_id].parts if p.get("call_id") == id), {})
        ask = part.get("ask") or {}
        text = " ".join(
            str(ask.get("text") or part.get("tool") or part.get("name") or "")
            .replace("**", "")
            .replace("`", "")
            .split()
        )
        return {
            "waits_for": id,
            "waits_as": "question" if ask.get("kind") == "question" else "approval",
            "waits_text": text[:200],
        }

    async def decide(
        self,
        chat_id: str,
        call_id: str,
        decision: str,
        args: dict[str, Any] | None = None,
        reason: str = "",
        answers: Any = None,
    ) -> None:
        """The user's answer to a call that waits. `args` replaces what the model wanted to send, for this call only.
        "hold" gives the user as long as they need."""
        run = self.runs.get(chat_id)
        waiting = run.approvals.get(call_id) if run else None
        if not run or not waiting or waiting.done():
            raise store.Invalid("This call is no longer waiting for an answer")
        part = next(p for p in run.parts if p.get("call_id") == call_id)
        if decision == "hold":
            if timer := run.timers.pop(call_id, None):
                timer.cancel()
            part.pop("until", None)
            return await self._show(run, part)
        if part.get("ask") and decision != "deny":
            try:
                answers = checked(part["ask"], answers)
            except BadAnswer as error:
                raise store.Invalid(str(error)) from None
        server, allowed = part["server"], set()
        if (part.get("ask") or {}).get("always") is False:
            pass  # Asked every time.
        elif decision == "always":
            allowed = {(server, part["tool"])}
        elif decision == "always_server":
            # Only the tools it has now. One it adds later still asks, and a blocked one stays blocked.
            allowed = {(server, part["tool"])} | {t for t in run.tools if t[0] == server}

        def save(c):
            if decision == "always_chat" and (part.get("ask") or {}).get("always") is not False:
                return store.update_chat(c, chat_id, {"overrides": {"tool_policy": {server: {part["tool"]: "allow"}}}})
            now = store.permissions(c)
            for tool in allowed:
                if now.get(tool) != "deny":
                    store.set_permission(c, *tool, "allow")
            return None

        await self.db.run(save)
        if waiting.done():
            return None
        if decision == "deny":
            if reason:
                part["result"] = f"The user did not allow this call. Their reason: {reason}"
        elif args is not None and args != part["input"]:
            part.update(input=args, changed=True)
        if part.get("ask") and decision != "deny":
            part["answers"] = answers
        waiting.set_result("no" if decision == "deny" else "yes")
        for other in run.parts:
            future = run.approvals.get(other.get("call_id"))
            if (
                future
                and not future.done()
                and (other["server"], other["tool"])
                in (allowed if decision != "always_chat" else {(server, part["tool"])})
                and not other.get("ask")
            ):
                future.set_result("yes")
        return None

    async def recommend(self, chat_id: str, call_id: str) -> None:
        """The user wants to know what the model thinks of a call that waits for them."""
        run = self.runs.get(chat_id)
        part = next((p for p in run.parts if p.get("call_id") == call_id), None) if run else None
        if not run or not run.advise or not part or not (part.get("auto") or {}).pop("offer", None):
            raise store.Invalid("There is no recommendation for this call")
        part["auto"]["asking"] = True
        await self._show(run, part)
        run.advise(part)

    # --- continue ---------------------------------------------------------

    async def _continue(self, run: Run, message: dict[str, Any]) -> dict[str, Any]:
        undo = {k: message[k] for k in ("parts", "status", "error", "usage")}
        parts = message["parts"]
        # What an agent wrote at its limit only sums up. It gets more steps in its place.
        limited = (message["usage"] or {}).get("finish_reason") == "max_steps"
        if not limited and await self._no_room(run, message) and (outcome := await self._go_on(run, undo)):
            return outcome
        if limited or not parts or parts[-1]["type"] != "text" or not parts[-1]["text"].strip():
            if outcome := await self._continue_thought(run, message, undo):
                return outcome
            # There is no text to join, so go on from the last tool result, or from the start.
            await self.db.run(store.update_message, run.message_id, undo=undo)
            last = max(
                (i for i, p in enumerate(run.parts) if p["type"] == "tool" or p.get("given") or p.get("so_far")),
                default=-1,
            )
            run.parts = store.settle(run.parts[: last + 1])
            run.apart = True
            await self.publish_state(run.chat_id)
            return await self._reply(run, message)

        if outcome := await self._write_on(run, message, undo):
            return outcome
        run.notice = "The model had nothing to add, or could not pick up where it stopped. The reply is unchanged."
        return {"status": message["status"], "error": message["error"]}

    async def _no_room(self, run: Run, message: dict[str, Any]) -> bool:
        """Whether the context is too full to continue this reply as it is."""
        request = await self._context(run, message)
        return bool(request.context_length) and (
            await asyncio.to_thread(request.tokens, run.left_out, len(request.path), run.parts)
            > request.context_length - context.reply_room(request.context_length, request.body.get("max_tokens"))
        )

    async def _write_on(self, run: Run, message: dict[str, Any], undo: dict[str, Any] | None) -> dict[str, Any] | None:
        """Writes on inside the last text of this reply. None when the model cannot."""
        await self._context(run, message)  # Settles which model is used.

        def read(c):
            return store.settings_for(c, message["chat_id"])["continue_mode"], store.get_value(
                c, f"{REMEMBERED}{message['model']}"
            )

        mode, remembered = await self.db.run(read)
        methods = {"prefill": ["prefill"], "instruction": ["instruction"]}.get(mode)
        if not methods:
            methods = ["instruction"] if remembered == "instruction" else ["prefill", "instruction"]

        for method in methods:
            result = await self._try_continue(run, message, method, undo)
            if result:
                await self.db.run(store.put_value, f"{REMEMBERED}{message['model']}", method)
                return result
        return None

    async def _continue_thought(self, run: Run, message: dict, undo: dict) -> dict[str, Any] | None:
        """Goes on inside a thought that was stopped, also one that the user changed. None when there is none, or the server cannot do it."""
        parts = list(run.parts)
        while parts and parts[-1]["type"] == "text" and not parts[-1]["text"].strip():
            parts.pop()
        first = len(parts)
        while first and parts[first - 1]["type"] == "reasoning" and not parts[first - 1].get("so_far"):
            first -= 1
        old = "\n\n".join(p["text"] for p in parts[first:])
        if not old.strip():
            return None
        request = await self._context(run, message)
        if request.settings["continue_mode"] == "instruction":
            return None
        before = await asyncio.to_thread(
            assistant_messages, parts[:first], self.loader(request), request.settings["send_thoughts"] != "none"
        )
        history = in_turns([*request.history, *before, {"role": "assistant", "content": "", "reasoning_content": old}])
        held, accepted, last = "", False, len(parts) - 1
        stats, finish, calls = Stats(context.request_tokens(history, request.body.get("tools", []))), None, ToolCalls()

        async def accept(text: str) -> None:
            nonlocal accepted
            await self.db.run(store.update_message, run.message_id, undo=undo)
            accepted = True
            if run.parts != parts:
                run.parts = parts
                await self.publish_state(run.chat_id)
            if text:
                self._append(run, "reasoning", text)

        stream = self.llm.stream(
            request.url, {**request.body, "messages": history, **GO_ON}, "Continue", self._reading(run)
        )
        try:
            async for kind, value in stream:
                if not accepted and kind in ("text", "reasoning", "tool", "break"):
                    held += value if kind == "reasoning" else ""
                    verdict = judge(old, held, final=kind != "reasoning", replay_ok=True)
                    if verdict.kind == "restart":
                        return None
                    if verdict.kind == "wait":
                        stats.tick(value)
                        await self._set_phase(run, "thinking")
                        continue
                    await accept(verdict.text)
                    if kind == "reasoning":
                        stats.tick(value)
                        continue
                if kind in ("text", "reasoning"):
                    stats.tick(value)
                    self._tell_size(run, request, stats)
                    await self._set_phase(run, "writing" if kind == "text" else "thinking")
                    self._append(run, kind, value)
                    await self._save(run)
                elif kind == "break":
                    self._end_thought(run)
                    run.apart = True
                elif kind == "retag":  # What came as text was the rest of the thought.
                    run.parts[last]["text"] += "".join(p["text"] for p in run.parts[last + 1 :] if p["type"] == "text")
                    del run.parts[last + 1 :]
                    run.apart = True
                    await self.publish_state(run.chat_id)
                elif kind == "tool":
                    self._end_thought(run)
                    calls.add(value)
                    await self._set_phase(run, "calling")
                elif kind == "usage":
                    stats.reported = value
                elif kind == "finish":
                    finish = value
            if not accepted:
                verdict = judge(old, held, final=True, replay_ok=True)
                if verdict.kind != "ok":
                    return None
                await accept(verdict.text)
        except LLMError as error:
            if accepted or error.code != "llm_error":
                raise
            return None  # A strict server that does not know GO_ON.
        finally:
            await stream.aclose()
            if accepted:
                self._end_thought(run)
                run.usage = stats.result(message["usage"] or {}, finish)
                self._tell_size(run, request, stats, now=True)
        found = calls.finished() or await self._written_calls(run, request, last + 1)
        if not found:
            return {"status": "done", "error": None}
        await self._run_calls(run, request, found)
        return await self._steps(run, request, used=1)

    async def _try_continue(self, run: Run, message: dict, method: str, undo: dict | None) -> dict[str, Any] | None:
        """Returns the outcome, or None when this method did not produce a continuation."""
        request = await self._context(run, message)
        history = in_turns(
            request.history
            + await asyncio.to_thread(
                assistant_messages,
                message["parts"],
                self.loader(request),
                request.settings["send_thoughts"] != "none",
            )
        )
        if method == "instruction":
            history.append({"role": "user", "content": instruction(message["parts"][-1]["text"])})
        old = message["parts"][-1]["text"]
        held, accepted = "", False
        stats, finish, calls = Stats(context.request_tokens(history, request.body.get("tools", []))), None, ToolCalls()

        async def accept(text: str) -> None:
            nonlocal accepted
            if not accepted:
                await self.db.run(store.update_message, run.message_id, undo=undo)
                accepted = True
                await self._set_phase(run, "writing")
            if text:
                self._append(run, "text", text)
                await self._save(run)

        body = {**request.body, "messages": history, **(GO_ON if method == "prefill" else {})}
        stream = self.llm.stream(request.url, body, "Continue", self._reading(run))
        try:
            async for kind, value in stream:
                if kind == "text":
                    stats.tick(value)
                    self._tell_size(run, request, stats)
                    if accepted:
                        await accept(value)
                        if self._full(run, request, stats):
                            finish = "length"
                            break
                        continue
                    held += value
                    verdict = judge(old, held, final=False, replay_ok=method == "instruction")
                    if verdict.kind == "ok":
                        await accept(verdict.text)
                    elif verdict.kind == "restart":
                        return None
                elif kind == "reasoning":
                    # Fresh thinking cannot go in the middle of a sentence or a code block.
                    stats.tick()
                    if not accepted:
                        await self._set_phase(run, "thinking")
                elif kind == "retag":
                    held = "" if not accepted else held
                elif kind == "tool":
                    calls.add(value)
                elif kind == "usage":
                    stats.reported = value
                elif kind == "finish":
                    finish = value
            if calls.finished() and not accepted and not held.strip():
                await accept("")
            if not accepted:
                verdict = judge(old, held, final=True, replay_ok=method == "instruction")
                if verdict.kind != "ok":
                    return None
                await accept(verdict.text)
        except LLMError as error:
            if accepted or method != "prefill" or error.code != "llm_error":
                raise
            return None  # A strict server that does not know GO_ON.
        finally:
            await stream.aclose()
            if accepted:
                run.usage = stats.result(message["usage"] or {}, finish)
                self._tell_size(run, request, stats, now=True)
        if not calls.finished():
            return {"status": "done", "error": None}
        await self._run_calls(run, request, calls.finished())
        return await self._steps(run, request, used=1)
