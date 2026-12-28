"""Reads timings from LM Studio's own log, for all apps that use it.

The API does not say how far it is with reading a prompt, how fast it reads, or how much it could reuse. Its engine
writes that to a log file on this computer. Only lines about a request's timing are looked at. The log can hold what
people wrote, so nothing else is kept. The format is not documented: a line that does not match is ignored.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

TAIL = 2 * 1024 * 1024
STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]")
SLOT = re.compile(r"\bslot +[\w()]+: id +(\d+) \| task (\d+) \| +(.*)")
CACHE = re.compile(r"cache state: (\d+) prompts, ([\d.]+) MiB \(limits: ([\d.]+) MiB")
CACHED = re.compile(r"cached n_tokens = (\d+)")
PROGRESS = re.compile(
    r"prompt processing, n_tokens = +(\d+), progress = ([\d.]+), t = +([\d.]+) s / +([\d.]+) tokens per second"
)
READY = re.compile(r"init sampler.* total = (\d+)")
TIMING = re.compile(
    r"^(prompt eval|eval|total) time = +([\d.]+) ms / +(\d+) tokens(?:.*, +([\d.]+) tokens per second)?"
)
DRAFT = re.compile(r"draft acceptance = [\d.]+ \( *(\d+) accepted / +(\d+) generated")


@dataclass
class Task:
    """One request, as the engine sees it."""

    id: int
    started: float  # Wall clock, whole seconds.
    ended: float = 0
    reused: int | None = None
    read: int = 0
    total: int | None = None  # Size of the prompt. Worked out from the progress until the engine states it.
    exact: bool = False
    read_speed: float | None = None
    output: int | None = None
    speed: float | None = None
    seconds: float | None = None
    accepted: int | None = None
    drafted: int | None = None
    writing: bool = False

    def reading(self) -> dict | None:
        """How far it is with the prompt, once the engine has said so."""
        if self.writing or not self.read_speed or not self.total:
            return None
        left = max(0, self.total - self.read)
        return {
            "read": self.read,
            "total": self.total,
            "reused": self.reused or 0,
            "speed": self.read_speed,
            "seconds_left": round(left / self.read_speed, 1),
        }


class LogReader:
    def __init__(self, folder: Path | None):
        self.folder = folder
        self.active: dict[int, Task] = {}
        self.cache: dict[str, float] | None = None
        self._file: Path | None = None
        self._at, self._rest, self._looked = 0, b"", 0.0
        self._clock = 0.0

    def poll(self) -> list[Task]:
        """Reads what is new. Returns the requests that ended. Call it on a thread."""
        if not self.folder:
            return []
        try:
            if not self._file or time.monotonic() - self._looked > 5:
                self._looked = time.monotonic()
                newest = max(self.folder.glob("*/*.log"), key=lambda p: p.stat().st_mtime, default=None)
                if newest and newest != self._file:
                    # A log that is already there may be large, and only its end is of interest.
                    self._at = 0 if self._file else max(0, newest.stat().st_size - TAIL)
                    self._file, self._rest = newest, b""
            if not self._file or self._file.stat().st_size <= self._at:
                return []
            with self._file.open("rb") as f:
                f.seek(self._at)
                data = f.read(TAIL)
                self._at = f.tell()
        except OSError:
            return []
        *lines, self._rest = (self._rest + data).split(b"\n")
        self._rest = self._rest[-10_000:]
        return [task for line in lines if (task := self._line(line[:1000].decode("utf-8", "replace").rstrip()))]

    def forget(self) -> None:
        """For when LM Studio says it is idle, so what is still open here ended without a word."""
        self.active.clear()

    def _line(self, line: str) -> Task | None:
        if stamp := STAMP.match(line):
            try:
                self._clock = datetime.strptime(stamp[1], "%Y-%m-%d %H:%M:%S").timestamp()
            except ValueError:
                pass
        if found := CACHE.search(line):
            self.cache = {
                "prompts": int(found[1]),
                "used": float(found[2]) * 1024 * 1024,
                "limit": float(found[3]) * 1024 * 1024,
            }
            return None
        if not (found := SLOT.search(line)):
            return None
        id, said = int(found[2]), found[3]
        if said.startswith("processing task"):
            self.active[id] = Task(id, self._clock or time.time())
            return None
        if not (task := self.active.get(id)):
            return None
        if found := PROGRESS.match(said):
            task.read, task.read_speed = int(found[1]), float(found[4]) or None
            if not task.exact and float(found[2]) > 0:
                task.total = max(task.read, round(task.read / float(found[2])))
        elif (found := CACHED.match(said)) and task.reused is None:
            task.reused = task.read = int(found[1])
        elif found := READY.match(said):
            task.total, task.exact, task.writing = int(found[1]), True, True
        elif found := TIMING.match(said):
            kind, ms, tokens, speed = found[1], float(found[2]), int(found[3]), float(found[4] or 0) or None
            if kind == "prompt eval":
                task.read_speed = speed
                task.total = task.total or tokens
                task.reused = max(0, task.total - tokens)
            elif kind == "eval":
                task.output, task.speed = tokens, speed
            else:
                task.seconds = ms / 1000
        elif found := DRAFT.match(said):
            task.accepted, task.drafted = int(found[1]), int(found[2])
        elif said.startswith("stop processing"):
            task.ended = self._clock or time.time()
            return self.active.pop(id)
        return None
