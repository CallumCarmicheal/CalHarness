"""Background generation. Runs belong to the server, not to the browser tab."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any

from . import context, store
from .continuation import instruction, judge
from .db import Database
from .llm import LLMError, LMStudio
from .prompt import build_messages, sampling_params

log = logging.getLogger("calharness")
SAVE_INTERVAL = 0.5
QUEUE_LIMIT = 5000


class Busy(Exception):
    pass


class Run:
    def __init__(self, message: dict[str, Any]):
        self.chat_id: str = message["chat_id"]
        self.message_id: str = message["id"]
        self.parts: list[dict] = [dict(p) for p in message["parts"]]
        self.usage: dict[str, Any] = dict(message["usage"] or {})
        self.notice: str | None = None
        self.context_changed: list[str] = []
        self.phase = "waiting"
        self.task: asyncio.Task | None = None
        self.stopping = False
        self.saved_at = 0.0


class Stats:
    """Token count and speed for one or more model calls in a run."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.first: float | None = None
        self.chunks = 0
        self.reported: dict[str, Any] | None = None

    def tick(self) -> None:
        self.first = self.first or time.monotonic()
        self.chunks += 1

    def result(self, previous: dict[str, Any], finish: str | None) -> dict[str, Any]:
        reported = self.reported or {}
        tokens = reported.get("completion_tokens") or self.chunks
        seconds = time.monotonic() - self.first if self.first else 0
        return {
            "prompt_tokens": reported.get("prompt_tokens"),
            "completion_tokens": previous.get("completion_tokens", 0) + tokens,
            "estimated": not reported or bool(previous.get("estimated")),
            "tokens_per_second": round(tokens / seconds, 1) if seconds > 0.05 and tokens > 1 else None,
            "time_to_first_token": round(self.first - self.started, 2) if self.first else None,
            "finish_reason": finish,
        }


class Agent:
    def __init__(self, db: Database, llm: LMStudio):
        self.db = db
        self.llm = llm
        self.runs: dict[str, Run] = {}
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.subscribers: defaultdict[str, set[asyncio.Queue]] = defaultdict(set)

    # --- live updates -----------------------------------------------------

    async def state(self, chat_id: str) -> dict[str, Any]:
        """The whole chat, with the live reply laid over the last saved one."""

        def read(c):
            return store.get_chat(c, chat_id), store.list_messages(c, chat_id)

        chat, messages = await self.db.run(read)
        run = self.runs.get(chat_id)
        if run:
            for message in messages:
                if message["id"] == run.message_id:
                    message.update(parts=[dict(p) for p in run.parts], status="streaming", phase=run.phase)
        return {"type": "state", "chat": chat, "messages": messages, "running": run.message_id if run else None}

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
                    while True:
                        snapshot = await self.state(chat_id)
                        waiting = [queue.get_nowait() for _ in range(queue.qsize())]
                        # Queued deltas are already in the snapshot. A queued state may be newer.
                        if all(e["type"] == "delta" for e in waiting):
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

    def start(self, message: dict[str, Any], resume: bool = False) -> None:
        """Begin writing into an assistant message. The caller holds the chat's lock."""
        self.ensure_idle(message["chat_id"])
        run = Run(message)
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
        tasks = [r.task for r in self.runs.values() if r.task]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)

    async def _run(self, run: Run, message: dict[str, Any], resume: bool) -> None:
        outcome: dict[str, Any]
        try:
            outcome = await (self._continue(run, message) if resume else self._reply(run, message))
        except asyncio.CancelledError:
            outcome = {"status": "stopped" if run.stopping else "interrupted", "error": None}
        except LLMError as error:
            outcome = {"status": "error", "error": f"{error.code}: {error}"}
        except Exception:
            log.exception("Reply failed")
            outcome = {"status": "error", "error": "internal: Something went wrong in CalHarness. See the server window."}

        if resume and run.parts == message["parts"]:
            # Continue added nothing, so the reply is exactly as finished as it was before.
            if outcome["error"]:
                run.notice = outcome["error"].split(": ", 1)[1]
            outcome = {"status": message["status"], "error": message["error"], "usage": message["usage"]}
        try:
            if run.context_changed:
                run.usage["context_changed"] = run.context_changed
            fields = {"parts": run.parts, "usage": run.usage or None, **outcome}
            await self.db.run(store.update_message, run.message_id, **fields)
        except store.NotFound:
            pass
        except Exception:
            log.exception("Could not save the reply")
        finally:
            self.runs.pop(run.chat_id, None)
        try:
            await self.publish_state(run.chat_id)
        except store.NotFound:
            return
        if run.notice:
            self.publish(run.chat_id, {"type": "notice", "message_id": run.message_id, "text": run.notice})

    # --- writing ----------------------------------------------------------

    def _append(self, run: Run, kind: str, text: str) -> None:
        if not run.parts or run.parts[-1]["type"] != kind:
            run.parts.append({"type": kind, "text": ""})
        run.parts[-1]["text"] += text
        self.publish(run.chat_id, {
            "type": "delta", "message_id": run.message_id, "index": len(run.parts) - 1, "kind": kind, "text": text,
        })

    async def _set_phase(self, run: Run, phase: str) -> None:
        if run.phase != phase:
            run.phase = phase
            self.publish(run.chat_id, {"type": "phase", "message_id": run.message_id, "phase": phase})

    async def _save(self, run: Run) -> None:
        if time.monotonic() - run.saved_at >= SAVE_INTERVAL:
            run.saved_at = time.monotonic()
            await self.db.run(store.update_message, run.message_id, parts=run.parts)

    async def _context(self, run: Run, message: dict[str, Any]) -> tuple[str, dict[str, Any], list[dict]]:
        """Server URL, request settings and the messages before this reply."""

        def read(c):
            return store.get_settings(c), store.get_chat(c, message["chat_id"]), store.path_to(c, message["parent_id"])

        settings, chat, path = await self.db.run(read)
        sections = context.baseline(context.Source(settings, chat))
        sent = await self.db.run(store.swap_baseline, chat["id"], context.fingerprint(sections))
        if sent is not None and any(m["role"] == "assistant" for m in path):
            run.context_changed = context.changed_sections(sent, sections) or run.context_changed
        model = message["model"] or chat["model"] or settings["default_model"]
        if not model:
            loaded = [m for m in await self.llm.models(settings["lmstudio_url"]) if m["loaded"] is not False]
            if not loaded:
                raise LLMError("no_model", "No model is loaded in LM Studio. Load one, then try again.")
            model = loaded[0]["id"]
        if model != message["model"]:
            message["model"] = model
            await self.db.run(store.update_message, message["id"], model=model)
        body = {"model": model, **sampling_params(chat["sampling"])}
        return settings["lmstudio_url"], body, build_messages(path, context.system_text(sections), settings["turn_context"])

    async def _reply(self, run: Run, message: dict[str, Any]) -> dict[str, Any]:
        url, body, history = await self._context(run, message)
        stats, finish = Stats(), None
        try:
            async for kind, value in self.llm.stream(url, {**body, "messages": history}):
                if kind in ("text", "reasoning"):
                    stats.tick()
                    await self._set_phase(run, "writing" if kind == "text" else "thinking")
                    self._append(run, kind, value)
                    await self._save(run)
                elif kind == "retag":
                    for part in run.parts:
                        part["type"] = "reasoning"
                    await self.publish_state(run.chat_id)
                elif kind == "usage":
                    stats.reported = value
                elif kind == "finish":
                    finish = value
        finally:
            run.usage = stats.result({}, finish)
        return {"status": "done", "error": None}

    # --- continue ---------------------------------------------------------

    async def _continue(self, run: Run, message: dict[str, Any]) -> dict[str, Any]:
        undo = {k: message[k] for k in ("parts", "status", "error", "usage")}
        parts = message["parts"]
        if not parts or parts[-1]["type"] != "text" or not parts[-1]["text"].strip():
            # Nothing was written yet, so there is no text to join. Write the reply in place.
            await self.db.run(store.update_message, run.message_id, undo=undo)
            run.parts = [p for p in run.parts if p["type"] == "tool"]
            await self.publish_state(run.chat_id)
            return await self._reply(run, message)

        await self._context(run, message)  # Settles which model is used.

        def read(c):
            return store.get_settings(c)["continue_mode"], store.get_value(c, f"continue_method:{message['model']}")

        mode, remembered = await self.db.run(read)
        methods = {"prefill": ["prefill"], "instruction": ["instruction"]}.get(mode)
        if not methods:
            methods = ["instruction"] if remembered == "instruction" else ["prefill", "instruction"]

        for method in methods:
            result = await self._try_continue(run, message, method, undo)
            if result:
                await self.db.run(store.put_value, f"continue_method:{message['model']}", method)
                return result
        run.notice = "The model had nothing to add, or could not pick up where it stopped. The reply is unchanged."
        return {"status": message["status"], "error": message["error"]}

    async def _try_continue(self, run: Run, message: dict, method: str, undo: dict) -> dict[str, Any] | None:
        """Returns the outcome, or None when this method did not produce a continuation."""
        url, body, history = await self._context(run, message)
        history += build_messages([message], "")
        if method == "instruction":
            history.append({"role": "user", "content": instruction(message["parts"][-1]["text"])})
        old = message["parts"][-1]["text"]
        held, accepted = "", False
        stats, finish = Stats(), None

        async def accept(text: str) -> None:
            nonlocal accepted
            if not accepted:
                await self.db.run(store.update_message, run.message_id, undo=undo)
                accepted = True
                await self._set_phase(run, "writing")
            if text:
                self._append(run, "text", text)
                await self._save(run)

        stream = self.llm.stream(url, {**body, "messages": history})
        try:
            async for kind, value in stream:
                if kind == "text":
                    stats.tick()
                    if accepted:
                        await accept(value)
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
                elif kind == "usage":
                    stats.reported = value
                elif kind == "finish":
                    finish = value
            if not accepted:
                verdict = judge(old, held, final=True, replay_ok=method == "instruction")
                if verdict.kind != "ok":
                    return None
                await accept(verdict.text)
        finally:
            await stream.aclose()
            if accepted:
                run.usage = stats.result(message["usage"] or {}, finish)
        return {"status": "done", "error": None}
