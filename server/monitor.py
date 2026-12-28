"""What the model server and this computer are doing, for the monitor page and for the progress shown in a chat.

Three sources, each optional: our own requests, with what the model server tells in its answers (Strata) or its log (LM Studio, lmlog.py), and the
hardware (hardware.py).
The computer is only measured while someone looks. The log is also read while a reply of ours waits for its first
word, because it is the only place that says how far the model is with reading.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import subprocess
import sys
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from .context import CHARS_PER_TOKEN, request_tokens
from .hardware import Hardware
from .lmlog import LogReader, Task
from .programs import Program, Reader, grouped
from .providers import KINDS, LOG, TIMINGS

if TYPE_CHECKING:
    from .llm import LLM

log = logging.getLogger("calharness")
KEPT_POINTS, KEPT_ROWS = 180, 500
LOG_EVERY = 0.2
POWER_EVERY = 0.5
PROGRAMS_EVERY = 2
PLUGIN_LIMIT = 1.5  # Seconds to wait for what a plugin measures.
ALIKE = 2.5  # How far an estimated size may be off and still be the same request.


class Call:
    """One request of ours."""

    count = 0

    def __init__(self, monitor: Monitor, what: str, body: dict[str, Any], notify: Callable[[dict], None] | None):
        Call.count += 1
        self.id, self.monitor, self.what, self.model, self.notify = (
            Call.count,
            monitor,
            what,
            str(body.get("model", "")),
            notify,
        )
        self.size = request_tokens(body.get("messages", []), body.get("tools", []))
        self.started, self.since = time.time(), time.monotonic()
        self.first: float | None = None
        self.task: Task | None = None
        self.told: dict[str, Any] | None = None  # How far it is with the prompt, as the page heard it last.
        self.timings: dict[str, Any] = {}  # From the model server itself, at the end.
        self.phase, self.chunks, self.chars, self.usage = "waiting", 0, 0, {}
        self.ticks: deque[tuple[float, float]] = deque(maxlen=400)
        self.joules: float | None = None

    @property
    def tokens(self) -> int:
        """A piece usually is one token, but with a draft model it can be more."""
        return max(self.chunks, round(self.chars / CHARS_PER_TOKEN))

    def saw(self, kind: str, value: Any) -> None:
        if kind == "usage":
            self.usage = value
        elif kind == "timings":
            self.timings = {k: v for k, v in value.items() if v is not None}
        elif kind == "reading" and self.first is None:
            self.hear(value)
        elif kind in ("text", "reasoning", "tool"):
            self.first = self.first or time.monotonic()
            self.phase = {"text": "writing", "reasoning": "thinking", "tool": "calling a tool"}[kind]
            self.chunks += 1
            self.chars += (
                len(value) if isinstance(value, str) else len(str((value.get("function") or {}).get("arguments") or ""))
            )
            self.ticks.append((time.monotonic(), self.tokens))

    def hear(self, state: dict[str, Any]) -> None:
        if state != self.told:
            self.told = state
            if self.notify:
                self.notify(state)

    def reading(self) -> dict[str, Any] | None:
        """How far it is with the prompt, if anything says so."""
        return None if self.first is not None else self.task.reading() if self.task else self.told

    def speed(self) -> float | None:
        """Over the last two seconds."""
        now = time.monotonic()
        recent = [t for t in self.ticks if now - t[0] < 2]
        return (
            (recent[-1][1] - recent[0][1]) / (recent[-1][0] - recent[0][0])
            if len(recent) > 2 and recent[-1][0] > recent[0][0]
            else None
        )

    def alike(self, tokens: int | None) -> bool:
        return bool(tokens) and abs(math.log(tokens / max(1, self.size))) < math.log(ALIKE)


class Monitor:
    def __init__(self, logs: Path | None, lms: Path | None, models: Callable[[], Awaitable[list[dict[str, Any]]]]):
        self.settings: dict[str, Any] = {}  # Set by the app, and again when they change.
        self.hardware, self.lms, self._models = Hardware(), lms, models
        self.log = LogReader(logs)
        self.calls: dict[int, Call] = {}
        self.rows: deque[dict[str, Any]] = deque(maxlen=KEPT_ROWS)
        self.points: deque[dict[str, Any]] = deque(maxlen=KEPT_POINTS)
        self.viewers: set[asyncio.Queue] = set()
        self.version = 0
        self.save: Callable[[dict[str, Any]], Awaitable[None]] | None = None  # Set by the app.
        self._saving: set[asyncio.Task] = set()
        self.energy: dict[
            str, dict[str, Any]
        ] = {}  # Day -> {"wh", "requests", "tokens"}. Set by the app, as is the next one.
        self.save_energy: Callable[[str, float, int], Awaitable[None]] | None = None
        self._watts: float | None = None
        self._charged = 0.0  # Until when the power was counted.
        self.queued, self.models, self._last_error = 0, [], 0.0
        self.home: Path | None = None  # LM Studio's own folder. Set by the app, as are the next two.
        self.llm: LLM | None = None
        self.plugins: Callable[[], list[tuple]] = list
        self.programs: list[dict[str, Any]] | None = None
        self._reader = Reader()
        self._plugin_work: dict[str, asyncio.Task] = {}
        self._just_read: float | None = None  # Speed of a prompt that was read since the last point.
        self._watch_until = 0.0
        self._tasks: dict[str, asyncio.Task] = {}

    # --- our own requests -------------------------------------------------

    def begin(self, what: str, body: dict[str, Any], notify: Callable[[dict], None] | None) -> Call:
        self._charge()  # Until now it belonged to the others.
        call = Call(self, what, body, notify)
        self.calls[call.id] = call
        self._keep("power", self._power_loop)
        self._read_log(2)
        return call

    def end(self, call: Call, status: str) -> None:
        self._charge()
        self.calls.pop(call.id, None)
        self._read_log(2)  # The engine writes its timings just after the last word.
        now, usage = time.time(), call.usage
        if status == "error":
            self._last_error = now
        row = {
            "id": f"own-{uuid.uuid4().hex[:12]}",
            "ended": now,
            "what": call.what,
            "model": call.model,
            "status": status,
            "prompt": usage.get("prompt_tokens"),
            "output": usage.get("completion_tokens") or call.tokens,
            "reused": None,
            "read_speed": None,
            "seconds": round(time.monotonic() - call.since, 1),
            "speed": round((call.tokens - 1) / (time.monotonic() - call.first), 1)
            if call.first and call.tokens > 2 and time.monotonic() > call.first + 0.05
            else None,
            "accepted": None,
            "drafted": None,
            "size": call.size,
            "logged": False,
            "wh": round(call.joules / 3600, 5) if call.joules is not None else None,
        }
        if t := call.timings:
            row = {
                **row,
                **{
                    k: t[k]
                    for k in ("prompt", "output", "reused", "read_speed", "speed", "accepted", "drafted")
                    if k in t
                },
                "prompt": row["prompt"] or t.get("prompt"),
                "logged": True,
            }
            self._just_read = t.get("read_speed", self._just_read)
        if row["wh"] is not None:
            self._count_energy(row["wh"], row["output"])
        seen = next((r for r in reversed(self.rows) if r["what"] is None and self._same(row, r)), None)
        if seen:
            self.rows.remove(seen)
            row = self._joined(row, seen)
        self.rows.append(row)
        self._keep_row(row)
        self.version += 1

    # --- electricity ------------------------------------------------------

    def _charge(self) -> None:
        """Shares what the graphics cards drew since the last time among the requests that run."""
        now = time.monotonic()
        if self._watts is not None and self.calls:
            for call in self.calls.values():
                call.joules = (call.joules or 0) + self._watts * (now - self._charged) / len(self.calls)
        self._charged = now

    async def _power_loop(self) -> None:
        """Also runs with the monitor closed, but only while a request of ours does."""
        while self.calls:
            try:
                watts = await asyncio.to_thread(self.hardware.power)
            except Exception:
                log.exception("Could not measure the power")
                watts = None
            if self._watts is None:
                self._charged = time.monotonic()
            self._watts = watts if watts is not None else self._watts
            self._charge()
            if watts is None:
                break
            await asyncio.sleep(POWER_EVERY)
        self._watts = None

    def _count_energy(self, wh: float, tokens: int) -> None:
        day = time.strftime("%Y-%m-%d")
        sums = self.energy.setdefault(day, {"wh": 0.0, "requests": 0, "tokens": 0})
        sums["wh"] += wh
        sums["requests"] += 1
        sums["tokens"] += tokens
        if self.save_energy:
            self._save(self.save_energy(day, wh, tokens))

    def _save(self, work: Awaitable[None]) -> None:
        task = asyncio.ensure_future(work)
        self._saving.add(task)
        task.add_done_callback(self._saving.discard)

    def _keep_row(self, row: dict[str, Any]) -> None:
        if self.save:
            self._save(self.save(row))

    @staticmethod
    def _same(own: dict[str, Any], other: dict[str, Any]) -> bool:
        if abs(own["ended"] - other["ended"]) > 6 or not other["prompt"]:
            return False
        if own["prompt"]:
            return own["prompt"] == other["prompt"]
        return abs(math.log(other["prompt"] / max(1, own["size"]))) < math.log(ALIKE)  # A stopped reply has no count.

    @staticmethod
    def _joined(own: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
        found = {
            k: other[k]
            for k in ("prompt", "output", "reused", "read_speed", "speed", "accepted", "drafted")
            if other[k] is not None
        }
        return {**own, **found, "logged": True, "log_id": other["id"]}

    # --- LM Studio's log --------------------------------------------------

    def _reads_log(self) -> bool:
        if self.llm and self.llm.provider and not self.llm.can(LOG):
            return False  # Another program than LM Studio.
        host = urlsplit(self.settings.get("lmstudio_url", "")).hostname
        return bool(
            self.log.folder and self.settings.get("monitor_log", True) and host in ("localhost", "127.0.0.1", "::1")
        )

    def told(self) -> dict[str, bool]:
        """What is known of the requests: how far a prompt is with its time left, and those of other apps."""
        log = self._reads_log()
        return {"timing": log or (self.llm is not None and self.llm.can(TIMINGS)), "others": log}

    def _read_log(self, seconds: float) -> None:
        """Keeps reading for this long, and for as long as something waits."""
        self._watch_until = max(self._watch_until, time.monotonic() + seconds)
        if self._reads_log():
            self._keep("log", self._log_loop)

    async def others(self) -> bool:
        """Whether the model works for another program, as far as that is known."""
        if not self._reads_log():
            return not self.calls and self.llm is not None and await self.llm.busy()
        self._read_log(5)
        await asyncio.sleep(2.5)
        return len(self.log.active) > len(self.calls)

    def _keep(self, name: str, work: Callable[[], Awaitable[None]]) -> None:
        if name not in self._tasks or self._tasks[name].done():
            self._tasks[name] = asyncio.create_task(work())

    async def _log_loop(self) -> None:
        while self._reads_log() and (self.viewers or self.calls or time.monotonic() < self._watch_until):
            try:
                for task in await asyncio.to_thread(self.log.poll):
                    self._ended(task)
                self._tell()
            except Exception:
                log.exception("Could not read LM Studio's log")
                return
            await asyncio.sleep(LOG_EVERY)

    def _tell(self) -> None:
        """Finds out which of our requests each one in the log is, and passes on how far it is."""
        taken = {c.task.id for c in self.calls.values() if c.task}
        for task in self.log.active.values():
            if task.id in taken or not (task.reading() or task.exact):
                continue
            waiting = [
                c
                for c in self.calls.values()
                if not c.task and c.first is None and c.started - 2 < task.started + 1 and c.alike(task.total)
            ]
            if waiting:
                min(waiting, key=lambda c: abs(math.log(task.total / max(1, c.size)))).task = task
        for call in self.calls.values():
            if call.task and (state := call.reading()):
                call.hear(state)

    def _ended(self, task: Task) -> None:
        stopped = task.output is None
        if task.read_speed and time.time() - task.ended < 10:
            self._just_read = task.read_speed
        row = {
            "id": f"log-{task.id}-{int(task.ended)}",
            "ended": task.ended,
            "what": None,
            "model": "",
            "status": "stopped" if stopped else "done",
            "prompt": task.total,
            "output": task.output,
            "reused": task.reused,
            "read_speed": task.read_speed,
            "seconds": round(task.seconds, 1) if task.seconds else None,
            "speed": round(task.speed, 1) if task.speed else None,
            "accepted": task.accepted,
            "drafted": task.drafted,
            "size": 0,
            "logged": True,
            "wh": None,
        }
        if any(row["id"] in (r["id"], r.get("log_id")) for r in self.rows):
            return  # Known from before the restart.
        own = next((r for r in reversed(self.rows) if r["what"] and not r["logged"] and self._same(r, row)), None)
        if own:
            joined = self._joined(own, row)
            self.rows[self.rows.index(own)] = joined
            self._keep_row(joined)
        else:
            self.rows.append(row)
        self.version += 1

    # --- the page ---------------------------------------------------------

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue = asyncio.Queue(maxsize=4)
        self.viewers.add(queue)
        try:
            # After a pause the old points would stand right beside the new ones.
            if self.points and time.time() - self.points[-1]["at"] > 15:
                self.points.clear()
                self.programs = None
            yield {"history": list(self.points), "rows": self._shown_rows(), "energy": self.energy, **self._now(None)}
            self._read_log(1)
            self._keep("sample", self._sample_loop)
            self._keep("programs", self._programs_loop)
            while True:
                yield await queue.get()
        finally:
            self.viewers.discard(queue)

    def _shown_rows(self) -> list[dict[str, Any]]:
        rows = sorted(self.rows, key=lambda r: -r["ended"])
        return [{k: v for k, v in r.items() if k not in ("size", "logged", "log_id")} for r in rows]

    async def _sample_loop(self) -> None:
        turn, sent = 0, -1
        while self.viewers:
            began = time.monotonic()
            try:
                hardware = await asyncio.to_thread(self.hardware.sample)
                if turn % 5 == 0:
                    self.models = [m for m in await self._models() if m["loaded"] is not False]
                if turn % 3 == 0 and (self.calls or self.log.active or self.queued):
                    await self._ask_lms()
            except Exception:
                log.exception("Could not measure")
                return
            now = self._now(hardware)
            self._just_read = None
            self.points.append(now["point"])
            event = {**now, **({"rows": self._shown_rows(), "energy": self.energy} if self.version != sent else {})}
            sent = self.version
            for queue in self.viewers:
                if queue.full():  # A sleeping tab. It gets everything again when it reconnects.
                    queue.get_nowait()
                queue.put_nowait(event)
            turn += 1
            await asyncio.sleep(max(0.1, self.settings.get("monitor_seconds", 1) - (time.monotonic() - began)))

    # --- memory of each program -------------------------------------------

    async def _programs_loop(self) -> None:
        while self.viewers:
            began = time.monotonic()
            try:
                table = await asyncio.to_thread(self._reader.table)
                own = self._servers(table)
                extras: dict[str, dict[str, Any]] = {}
                for name, reading in await asyncio.gather(*(self._ask_plugin(table, *p) for p in self.plugins())):
                    own += reading["programs"]
                    extras[reading["programs"][0].name if reading["programs"] else name] = {
                        "data": reading["data"],
                        "note": reading["note"],
                    }
                me = table.by_id.get(os.getpid())
                own.append(Program("CalHarness", table.with_children([me] if me else [])))
                shown = await asyncio.to_thread(grouped, table, own)
                for name in extras.keys() - {p["name"] for p in shown if p["known"]}:  # Has numbers, but no program.
                    shown.insert(1, {**Program(name).shown(), "known": True})
                self.programs = [{**p, **extras.get(p["name"], {})} if p["known"] else p for p in shown]
            except Exception:
                log.exception("Could not measure the programs")
                self.programs = None
                return
            await asyncio.sleep(max(0.2, PROGRAMS_EVERY - (time.monotonic() - began)))

    def _servers(self, table: Any) -> list[Program]:
        """The programs for models: the one in use, and others that run."""
        used = self.llm and self.llm.provider
        found = [
            (k, Program(k.name, table.find(names=k.programs, folder=str(self.home or "") if LOG in k.features else "")))
            for k in KINDS
            if k.programs
        ]
        found.sort(key=lambda f: not isinstance(used, f[0]))
        return [p for k, p in found if p.processes or isinstance(used, k)]

    async def _ask_plugin(
        self, table: Any, id: str, name: str, measure: Callable, settings: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        """Its code can be anything, so it gets a thread of its own, and nothing waits long for it."""
        from .plugins import Look  # The plugins know nothing of the monitor, and the other way round.

        nothing: dict[str, Any] = {"programs": [], "data": {}, "note": ""}
        work = self._plugin_work.get(id)
        if work is None:
            work = self._plugin_work[id] = asyncio.create_task(asyncio.to_thread(measure, Look(settings, table)))
        await asyncio.wait({work}, timeout=PLUGIN_LIMIT)
        if not work.done():
            return name, {**nothing, "note": "This plugin takes long to measure."}
        del self._plugin_work[id]
        try:
            found = work.result()
            return name, nothing if found is None else {
                "programs": [p for p in found.programs if isinstance(p, Program)],
                "data": {str(k): v for k, v in found.data.items() if isinstance(v, (str, int, float))},
                "note": str(found.note),
            }
        except Exception as error:  # noqa: BLE001 - any code can be in a plugin
            log.warning("Plugin %s could not measure: %r", id, error)
            return name, {**nothing, "note": f"The plugin could not measure: {type(error).__name__}"}

    async def _ask_lms(self) -> None:
        """LM Studio's own tool knows the length of the queue. The API does not."""
        if not self.lms or not self._reads_log():
            return

        def ask() -> list[dict[str, Any]]:
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            done = subprocess.run(
                [self.lms, "ps", "--json"],
                capture_output=True,
                timeout=5,
                creationflags=flags,
                stdin=subprocess.DEVNULL,
            )
            return json.loads(done.stdout)

        try:
            found = [m for m in await asyncio.to_thread(ask) if isinstance(m, dict)]
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            self.lms = None  # It will not work the next time either.
            return
        self.queued = sum(m.get("queued") or 0 for m in found)
        if found and all(m.get("status") == "idle" for m in found) and not self.calls:
            self.log.forget()

    def _now(self, hardware: dict[str, Any] | None) -> dict[str, Any]:
        at = time.monotonic()
        running = [
            {
                "what": c.what,
                "phase": c.phase,
                "tokens": c.tokens,
                "speed": c.speed(),
                "seconds": round(at - c.since, 1),
                "reading": c.reading(),
                "prompt": c.told if c.first is not None else None,
            }
            for c in self.calls.values()
        ]
        # A short prompt is never matched, so what is left over is counted and not named.
        mine = {c.task.id for c in self.calls.values() if c.task}
        others = [t for t in self.log.active.values() if t.id not in mine] if self._reads_log() else []
        others = others[: max(0, len(self.log.active) - len(self.calls))]
        running += [
            {
                "what": None,
                "phase": "writing" if t.writing else "waiting",
                "tokens": None,
                "speed": None,
                "seconds": round(max(0.0, time.time() - t.started), 1),
                "reading": t.reading(),
            }
            for t in others
        ]
        if any(r["phase"] != "waiting" for r in running):
            state = "generating"
        elif running:
            state = "reading"
        else:
            state = "queued" if self.queued else "error" if time.time() - self._last_error < 10 else "idle"
        tells = self._reads_log() or (self.llm is not None and self.llm.can(TIMINGS))
        speeds = [r["speed"] for r in running if r["speed"]]
        reads = [r["reading"]["speed"] for r in running if r["reading"]]
        gpus = (hardware or {}).get("gpus") or []

        def total(key: str) -> float | None:
            found = [g[key] for g in gpus if g[key] is not None]
            return sum(found) if found else None

        point = {
            "at": time.time(),
            "speed": sum(speeds) if speeds else 0 if state != "generating" or self.calls else None,
            # A short prompt is read before the log says anything, so its speed only comes with its end.
            "read": sum(reads) if reads else self._just_read if self._just_read is not None else 0 if tells else None,
            "load": [g["load"] for g in gpus],
            "memory": [g["memory"]["used"] if g["memory"] else None for g in gpus],
            "temperature": [g["temperature"] for g in gpus],
            "power": total("power"),
            "pcie": sum((g["pcie"]["into"] or 0) for g in gpus) if gpus else None,
            "cpu": hardware["cpu"]["load"] if hardware else None,
            "ram": hardware["ram"]["used"] if hardware else None,
            "disk": hardware["disk"]["read"] if hardware and hardware["disk"] else None,
            "programs": {p["name"]: [p["vram"], p["ram"]] for p in self.programs or [] if p["known"]},
        }
        return {
            "state": state,
            "running": running,
            "queued": self.queued,
            "hardware": hardware,
            "models": self.models,
            "cache": self.log.cache if self._reads_log() else None,
            "log": tells,
            "others": self._reads_log(),
            "server": self.llm.about() if self.llm else None,
            "programs": self.programs,
            "point": point,
        }

    async def close(self) -> None:
        if self._saving:
            await asyncio.wait(self._saving)
        for task in self._tasks.values():
            task.cancel()
        if self._tasks:
            await asyncio.wait(self._tasks.values())
