"""What every program that runs the models has in common, and what only some of them can do.

The app never asks which program it is. It asks for a feature (`LOAD in provider.features`), and what a program cannot do is not offered.
To add one: a file with a class like those in lmstudio.py and strata.py, and its name in `KINDS` (__init__.py).
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx2

from .. import efforts
from ..marks import Marks

LOAD = "load"  # Models can be loaded and unloaded from here: `load`, `unload`, and "key" and "instances" in `models`.
AT_USE = "at_use"  # A model that is not loaded is loaded when it is asked for something.
LOG = "log"  # Its log tells timings, also of requests by other programs (lmlog.py).
TIMINGS = "timings"  # Its answers tell timings: how far it is with the prompt ("reading"), and at the end what was reused and how fast it was ("timings").

THINKS = "thinks"  # It tells which models can answer without thinking.
SLOTS = "slots"  # Its progress of a prompt also comes while it runs several requests at once.


class LLMError(Exception):
    """A failure with a code the UI can explain."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def inside(name: str) -> str:
    """The name within a sentence."""
    return name[0].lower() + name[1:] if name.startswith("The ") else name


def classify_error(text: str, name: str = "The model server") -> LLMError:
    low = text.lower()
    if "context" in low and re.search(
        r"exceed|overflow|length|too (long|large|small)|not enough|greater than|limit", low
    ):
        return LLMError(
            "context_exceeded", f"The conversation no longer fits in the model's context. {name} said: {text}"
        )
    if re.search(r"model .{1,200} is not loaded", low):
        return LLMError(
            "no_model", f"This model is not loaded in {inside(name)}. Load it, or choose one that is, then try again."
        )
    if re.search(
        r"no models? (is |are )?(currently )?loaded|model.*not.*loaded|please load a model|model (is |was )?unloaded",
        low,
    ):
        return LLMError("no_model", f"No model is loaded in {inside(name)}. Load one, then try again.")
    return LLMError("llm_error", f"{name} returned an error: {text}")


def error_text(raw: str) -> str:
    try:
        error = json.loads(raw)
        error = error.get("error", error) if isinstance(error, dict) else error
        return str(error.get("message", error)) if isinstance(error, dict) else str(error)
    except ValueError:
        return raw[:500] or "empty response"


def _partial_suffix(text: str, tag: str) -> int:
    """Length of the longest end of text that could be the start of tag."""
    return next((n for n in range(min(len(tag) - 1, len(text)), 0, -1) if text.endswith(tag[:n])), 0)


class ThinkSplitter:
    """Separates inline <think> blocks from the reply while it streams.

    Only a tag at the very start opens a block, so the word <think> later in a reply stays text.
    Some templates put the opening tag in the prompt, so the output holds only </think>. That is
    reported as ("retag", ""): everything sent so far was reasoning.
    """

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self.mode = "start"
        self.buffer = ""
        self.last = "\n"

    def _emit(self, kind: str, text: str) -> list[tuple[str, str]]:
        if not text:
            return []
        self.last = text[-1]
        return [(kind, text)]

    def saw_reasoning_field(self) -> None:
        """The server separates reasoning itself, so a bare closing tag means nothing special."""
        if self.mode in ("start", "maybe"):
            self.mode = "after"

    def feed(self, text: str) -> list[tuple[str, str]]:
        self.buffer += text
        out: list[tuple[str, str]] = []
        while self.buffer:
            if self.mode == "start":
                stripped = self.buffer.lstrip()
                if stripped.startswith(self.OPEN):
                    self.buffer, self.mode = stripped[len(self.OPEN) :], "think"
                elif self.OPEN.startswith(stripped):
                    break
                else:
                    self.mode = "maybe"
            elif self.mode == "think":
                at = self.buffer.find(self.CLOSE)
                if at >= 0:
                    out += self._emit("reasoning", self.buffer[:at])
                    self.buffer, self.mode = self.buffer[at + len(self.CLOSE) :], "after"
                else:
                    keep = _partial_suffix(self.buffer, self.CLOSE)
                    out += self._emit("reasoning", self.buffer[: len(self.buffer) - keep])
                    self.buffer = self.buffer[len(self.buffer) - keep :]
                    break
            elif self.mode == "after":
                self.buffer = self.buffer.lstrip()
                if self.buffer:
                    self.mode = "text"
            elif self.mode == "maybe":
                at = self.buffer.find(self.CLOSE)
                if at >= 0:
                    before = self.buffer[:at]
                    out += self._emit("text", before)
                    if self.last == "\n":
                        out.append(("retag", ""))
                        self.buffer, self.mode = self.buffer[at + len(self.CLOSE) :], "after"
                    else:
                        out += self._emit("text", self.CLOSE)
                        self.buffer, self.mode = self.buffer[at + len(self.CLOSE) :], "text"
                else:
                    keep = _partial_suffix(self.buffer, self.CLOSE)
                    out += self._emit("text", self.buffer[: len(self.buffer) - keep])
                    self.buffer = self.buffer[len(self.buffer) - keep :]
                    break
            else:
                out += self._emit("text", self.buffer)
                self.buffer = ""
        return out

    def finish(self) -> list[tuple[str, str]]:
        rest, self.buffer = self.buffer, ""
        if self.mode == "after":
            return []
        return self._emit("reasoning" if self.mode == "think" else "text", rest)


def numbers(chunk: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """Progress and timings under the names of llama.cpp, which others use too."""

    def of(source: dict[str, Any], key: str) -> float | None:
        value = source.get(key)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    if (
        isinstance(p := chunk.get("prompt_progress"), dict)
        and (total := of(p, "total"))
        and (read := of(p, "processed")) is not None
    ):
        reused = of(p, "cache") or 0
        if read > reused and (ms := of(p, "time_ms")):
            speed = (read - reused) / ms * 1000
            yield (
                "reading",
                {
                    "read": int(read),
                    "total": int(total),
                    "reused": int(reused),
                    "speed": round(speed, 1),
                    "seconds_left": round(max(0, total - read) / speed, 1),
                },
            )
    if isinstance(t := chunk.get("timings"), dict):
        new, reused = of(t, "prompt_n"), of(t, "cache_n")
        yield (
            "timings",
            {
                "prompt": None if new is None else int(new + (reused or 0)),
                "reused": reused,
                "read_speed": of(t, "prompt_per_second"),
                "output": of(t, "predicted_n"),
                "speed": of(t, "predicted_per_second"),
                "drafted": of(t, "draft_n"),
                "accepted": of(t, "draft_n_accepted"),
            },
        )


class Provider(ABC):
    """One program at one address."""

    id: str
    name: str
    features: frozenset[str] = frozenset()  # Of those above. An instance may change its own, once it knows more.
    load_options: tuple[str, ...] = ()  # What `load` takes, of the options in models.py.
    programs: tuple[str, ...] = ()  # Names of its processes, for the monitor.
    start = "Start its local server."  # What to do when nothing answers.
    patched = False  # A build that adds to the API of the usual one. Only the settings tell them apart.
    unsure = False  # Whether it can do more than `features` shows only later, for Strata once a model is loaded.

    def __init__(self, client: httpx2.AsyncClient, url: str, token: str):
        self.client, self.url, self.token = client, url.rstrip("/"), token

    # --- what each one has to say -----------------------------------------

    @abstractmethod
    async def models(self) -> list[dict[str, Any]] | None:
        """All models for chats, as `model_of` makes them. None when another program answers at this address."""

    # --- what it may do ---------------------------------------------------

    async def load(self, key: str, options: dict[str, Any], beside: bool) -> dict[str, Any]:
        """Takes as long as reading the file does. Only ever asked for by a click of the user. `beside`: others stay loaded.
        The answer may have instance_id, load_time_seconds and load_config."""
        raise LLMError("llm_error", f"{self.name} cannot load a model from here.")

    async def unload(self, instance: str) -> None:
        raise LLMError("llm_error", f"{self.name} cannot unload a model from here.")

    async def busy(self) -> bool:
        """Whether it works right now, for whomever. Only asked when none of our own requests run. With LOG, the log says it."""
        return False

    def body(self, body: dict[str, Any]) -> dict[str, Any]:
        """The request as this program wants it."""
        return body

    def extras(self, chunk: dict[str, Any]) -> Iterator[tuple[str, Any]]:
        """What a piece of the stream tells beyond the standard. ("reading", {read, total, reused, speed, seconds_left}) or
        ("timings", {prompt, output, reused, read_speed, speed, accepted, drafted}), each only as far as it is known."""
        yield from ()

    def error(self, text: str) -> LLMError:
        return classify_error(text, self.name)

    # --- helpers ----------------------------------------------------------

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def at(self, path: str) -> str:
        """An address beside the standard ones, such as "/health"."""
        parts = urlsplit(self.url)
        return urlunsplit((parts.scheme, parts.netloc, path, "", ""))

    # Errors are kept in chats, which others can read. So none of them says the address.
    def unreachable(self) -> LLMError:
        return LLMError("unreachable", f"{self.name} is not reachable. {self.start}")

    async def look(self, path: str) -> Any:
        """What an address of its own says. None when there is no such thing here."""
        response = await self.client.get(self.at(path), headers=self.headers(), timeout=5.0)
        try:
            return response.json() if response.status_code == 200 else None
        except ValueError:
            return None

    async def listed(self) -> list[dict[str, Any]]:
        """The standard list, as it came."""
        response = await self.client.get(f"{self.url}/models", headers=self.headers(), timeout=5.0)
        if response.status_code == 401:
            raise LLMError("llm_error", f"{self.name} wants an API key. Put it in the settings, under Model server.")
        if response.status_code != 200:
            raise self.error(error_text(response.text))
        try:
            found = response.json()["data"]
            return [m for m in found if isinstance(m["id"], str)]
        except (ValueError, KeyError, TypeError) as error:
            raise LLMError("llm_error", f"{self.name} sent a model list this app does not understand.") from error

    @staticmethod
    def model_of(entry: dict[str, Any]) -> dict[str, Any] | None:
        """A model of the standard list. The standard has only its name, but Strata and others add what they know."""

        def part(key: str) -> dict[str, Any]:
            return entry[key] if isinstance(entry.get(key), dict) else {}

        id, shape, state = entry["id"], part("architecture"), part("status").get("value")
        if "embed" in id.lower() or entry.get("alias_of") or "text" not in (shape.get("output_modalities") or ["text"]):
            return None
        size = next(
            (
                n
                for n in (entry.get("context_length"), entry.get("max_model_len"), part("meta").get("n_ctx"))
                if type(n) is int and n > 0
            ),
            None,
        )
        return {
            "id": id,
            "name": str(part("meta").get("label") or id),
            "loaded": {"loaded": True, "unloaded": False}.get(state) if isinstance(state, str) else None,
            "context_length": size,
            "vision": "image" in shape["input_modalities"] if isinstance(shape.get("input_modalities"), list) else None,
            "tools": None,
            "can_skip_thinking": efforts.NONE in (levels := efforts.told(entry)),
            "efforts": levels,
        }

    async def stream(self, body: dict[str, Any]) -> AsyncIterator[tuple[str, Any]]:
        """Yields (kind, value): reasoning, text, break, retag, tool, usage, finish, and what `extras` tells."""
        body = {**self.body(body), "stream": True, "stream_options": {"include_usage": True}}
        splitter, marks = ThinkSplitter(), Marks()
        finished = False
        try:
            async with self.client.stream(
                "POST", f"{self.url}/chat/completions", headers=self.headers(), json=body
            ) as response:
                if response.status_code != 200:
                    raise self.error(error_text((await response.aread()).decode("utf-8", "replace")))
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        finished = True
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        raise self.error(error_text(data))
                    for item in self.extras(chunk):
                        yield item
                    if chunk.get("usage"):
                        yield "usage", chunk["usage"]
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if reasoning := (delta.get("reasoning_content") or delta.get("reasoning")):
                            splitter.saw_reasoning_field()
                            for item in marks.feed("reasoning", reasoning):
                                yield item
                        if delta.get("content"):
                            for kind, text in splitter.feed(delta["content"]):
                                for item in marks.feed(kind, text) if text else [(kind, text)]:
                                    yield item
                        if delta.get("tool_calls"):
                            for item in marks.finish():
                                yield item
                        for call in delta.get("tool_calls") or []:
                            yield "tool", call
                        if choice.get("finish_reason"):
                            finished = True
                            yield "finish", choice["finish_reason"]
            for kind, text in splitter.finish():
                for item in marks.feed(kind, text):
                    yield item
            for item in marks.finish():
                yield item
        except httpx2.ConnectError as error:
            raise self.unreachable() from error
        except httpx2.HTTPError as error:
            raise LLMError("dropped", f"The connection to {inside(self.name)} was lost during the reply.") from error
        if not finished:
            raise LLMError("dropped", f"{self.name} ended the reply early.")
