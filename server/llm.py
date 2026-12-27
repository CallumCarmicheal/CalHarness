"""LM Studio client: model list and streaming chat completions."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit

import httpx2

from .marks import Marks

if TYPE_CHECKING:
    from .monitor import Monitor

SAMPLING_KEYS = {
    "temperature", "top_p", "top_k", "max_tokens", "repeat_penalty",
    "presence_penalty", "frequency_penalty", "seed", "stop",
}


class LLMError(Exception):
    """A failure with a code the UI can explain."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def classify_error(text: str) -> LLMError:
    low = text.lower()
    if "context" in low and re.search(r"exceed|overflow|length|too (long|large|small)|not enough|greater than|limit", low):
        return LLMError("context_exceeded", f"The conversation no longer fits in the model's context. LM Studio said: {text}")
    if re.search(r"no models? (is |are )?(currently )?loaded|model.*not.*loaded|please load a model|model (is |was )?unloaded", low):
        return LLMError("no_model", "No model is loaded in LM Studio. Load one, then try again.")
    return LLMError("llm_error", f"LM Studio returned an error: {text}")


def _error_text(raw: str) -> str:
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
                    self.buffer, self.mode = stripped[len(self.OPEN):], "think"
                elif self.OPEN.startswith(stripped):
                    break
                else:
                    self.mode = "maybe"
            elif self.mode == "think":
                at = self.buffer.find(self.CLOSE)
                if at >= 0:
                    out += self._emit("reasoning", self.buffer[:at])
                    self.buffer, self.mode = self.buffer[at + len(self.CLOSE):], "after"
                else:
                    keep = _partial_suffix(self.buffer, self.CLOSE)
                    out += self._emit("reasoning", self.buffer[: len(self.buffer) - keep])
                    self.buffer = self.buffer[len(self.buffer) - keep:]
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
                        self.buffer, self.mode = self.buffer[at + len(self.CLOSE):], "after"
                    else:
                        out += self._emit("text", self.CLOSE)
                        self.buffer, self.mode = self.buffer[at + len(self.CLOSE):], "text"
                else:
                    keep = _partial_suffix(self.buffer, self.CLOSE)
                    out += self._emit("text", self.buffer[: len(self.buffer) - keep])
                    self.buffer = self.buffer[len(self.buffer) - keep:]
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


class LMStudio:
    def __init__(self) -> None:
        # Prompt processing can take minutes on a long chat, so only connecting has a short limit.
        self.token = ""
        self.monitor: Monitor | None = None  # Set by the app.
        self.before: Callable[[str], Awaitable[None]] | None = None  # Waited for before each request, with what it is for.
        self.after: Callable[[], None] | None = None
        self._client = httpx2.AsyncClient(timeout=httpx2.Timeout(None, connect=5.0), trust_env=False)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def native_url(base_url: str) -> str:
        parts = urlsplit(base_url)
        return urlunsplit((parts.scheme, parts.netloc, "/api/v1/models", "", ""))

    async def models(self, base_url: str) -> list[dict[str, Any]]:
        try:
            try:
                response = await self._client.get(self.native_url(base_url), headers=self._headers(), timeout=5.0)
                if response.status_code == 200 and isinstance(response.json().get("models"), list):
                    return [m for entry in response.json()["models"] if (m := self._native_model(entry))]
            except (ValueError, AttributeError, KeyError, TypeError):
                pass  # An older LM Studio or another server. Use the standard endpoint.
            response = await self._client.get(f"{base_url.rstrip('/')}/models", headers=self._headers(), timeout=5.0)
            if response.status_code != 200:
                raise classify_error(_error_text(response.text))
            return [m for entry in response.json().get("data", []) if (m := self._plain_model(entry))]
        except httpx2.HTTPError as error:
            raise LLMError("unreachable", f"LM Studio is not reachable at {base_url}. Start its local server.") from error
        except (ValueError, KeyError, TypeError) as error:
            raise LLMError("llm_error", "LM Studio sent a model list this app does not understand.") from error

    @staticmethod
    def _plain_model(entry: dict[str, Any]) -> dict[str, Any] | None:
        """A model of the standard list. The standard has only its name, but Strata and others add what they know."""
        def part(key: str) -> dict[str, Any]:
            return entry[key] if isinstance(entry.get(key), dict) else {}

        id, shape, state = entry["id"], part("architecture"), part("status").get("value")
        if "embed" in id.lower() or entry.get("alias_of") or "text" not in (shape.get("output_modalities") or ["text"]):
            return None
        size = next((n for n in (entry.get("context_length"), entry.get("max_model_len"), part("meta").get("n_ctx")) if type(n) is int and n > 0), None)
        strata = entry.get("owned_by") == "strata"
        return {
            "id": id, "name": str(part("meta").get("label") or id), "loaded": {"loaded": True, "unloaded": False}.get(state) if isinstance(state, str) else None, "context_length": size,
            "vision": "image" in shape["input_modalities"] if isinstance(shape.get("input_modalities"), list) else None, "tools": None,
            "can_skip_thinking": strata,  # Each of its models takes "none" as the effort.
        }

    @staticmethod
    def _native_model(entry: dict[str, Any]) -> dict[str, Any] | None:
        if entry.get("type", "llm") != "llm":
            return None
        instances = entry.get("loaded_instances") or []
        capabilities = entry.get("capabilities") or {}
        config = instances[0].get("config", {}) if instances else {}
        return {
            "id": instances[0]["id"] if instances else entry["key"],
            "key": entry["key"],
            "instances": [{"id": i["id"], "config": i.get("config") or {}} for i in instances],
            "size": entry.get("size_bytes"),
            "quantization": (entry.get("quantization") or {}).get("name"),
            "name": entry.get("display_name") or entry["key"],
            "loaded": bool(instances),
            "context_length": config.get("context_length"),
            "max_context_length": entry.get("max_context_length"),
            "vision": capabilities.get("vision"),
            "tools": capabilities.get("trained_for_tool_use"),
            "details": {
                "engine": instances[0].get("engine"), "architecture": entry.get("architecture"), "size": entry.get("size_bytes"),
                "quantization": (entry.get("quantization") or {}).get("name"), "config": config,
            } if instances else None,
            "can_skip_thinking": "off" in ((capabilities.get("reasoning") or {}).get("allowed_options") or []),
        }

    async def load(self, base_url: str, model: str, options: dict[str, Any]) -> dict[str, Any]:
        """Takes as long as reading the file does. Only ever asked for by a click of the user."""
        return await self._change(base_url, "load", {"model": model, **options, "echo_load_config": True})

    async def unload(self, base_url: str, instance: str) -> None:
        await self._change(base_url, "unload", {"instance_id": instance})

    async def _change(self, base_url: str, what: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._client.post(f"{self.native_url(base_url)}/{what}", headers=self._headers(), json=body)
        except httpx2.HTTPError as error:
            raise LLMError("unreachable", f"LM Studio is not reachable at {base_url}.") from error
        if response.status_code == 404 and "model" not in response.text.lower():
            raise LLMError("llm_error", f"This version of LM Studio cannot {what} a model from outside.")
        if response.status_code >= 300:
            raise LLMError("llm_error", f"LM Studio could not {what} the model: {_error_text(response.text)}")
        try:
            return response.json()
        except ValueError:
            return {}

    async def stream(self, base_url: str, body: dict[str, Any], what: str = "Reply",
                     on_reading: Callable[[dict], None] | None = None) -> AsyncIterator[tuple[str, Any]]:
        """Like _stream, and seen by the monitor. `on_reading` hears how far the model is with the prompt, if that is known."""
        if self.before:
            await self.before(what)
        call, status = self.monitor.begin(what, body, on_reading) if self.monitor else None, "stopped"
        try:
            async with aclosing(self._stream(base_url, body)) as events:
                async for kind, value in events:
                    if call:
                        call.saw(kind, value)
                    yield kind, value
            status = "done"
        except LLMError:
            status = "error"
            raise
        finally:
            if call:
                self.monitor.end(call, status)
            if self.after and what != "Library summary":
                self.after()

    async def _stream(self, base_url: str, body: dict[str, Any]) -> AsyncIterator[tuple[str, Any]]:
        """Yields (kind, value): reasoning, text, break, retag, tool, usage, finish."""
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
        splitter, marks = ThinkSplitter(), Marks()
        finished = False
        try:
            async with self._client.stream("POST", f"{base_url.rstrip('/')}/chat/completions", headers=self._headers(), json=body) as response:
                if response.status_code != 200:
                    raise classify_error(_error_text((await response.aread()).decode("utf-8", "replace")))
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
                        raise classify_error(_error_text(data))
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
            raise LLMError("unreachable", f"LM Studio is not reachable at {base_url}. Start its local server.") from error
        except httpx2.HTTPError as error:
            raise LLMError("dropped", "The connection to LM Studio was lost during the reply.") from error
        if not finished:
            raise LLMError("dropped", "LM Studio ended the reply early.")
