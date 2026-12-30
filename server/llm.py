"""The way to the program that runs the models, whichever it is. It finds that out by itself from the address. See providers/base.py."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from typing import TYPE_CHECKING, Any

import httpx2

from . import efforts
from .providers import KINDS, LLMError, Provider, Standard, ThinkSplitter, classify_error, inside

if TYPE_CHECKING:
    from .monitor import Monitor

__all__ = ["LLM", "SAMPLING_KEYS", "LLMError", "ThinkSplitter", "classify_error"]

SAMPLING_KEYS = {
    "temperature",
    "top_p",
    "top_k",
    "max_tokens",
    "repeat_penalty",
    "presence_penalty",
    "frequency_penalty",
    "seed",
    "stop",
}


def as_ruled(model: dict[str, Any], rule: dict[str, Any]) -> dict[str, Any]:
    """A model as an administrator says it is. What they say nothing about is as the model server tells it, which `told` keeps."""
    levels = model["efforts"]
    if model["can_skip_thinking"] and efforts.NONE not in levels:
        levels = [efforts.NONE, *levels]
    told = {
        "vision": model["vision"],
        "context_length": model["context_length"],
        "efforts": levels,
    }
    can = {k: rule.get(k, v) for k, v in told.items()}
    return {
        **model,
        **can,
        "can_skip_thinking": efforts.NONE in can["efforts"],
        "name": rule.get("name") or model["name"],
        "original": model["name"],
        "off": bool(rule.get("off")),
        "told": told,
    }


class LLM:
    def __init__(self) -> None:
        # Prompt processing can take minutes on a long chat, so only connecting has a short limit.
        self.token = ""
        self.rules: dict[str, dict[str, Any]] = {}  # The setting `model_rules`.
        self.keys: dict[str, str] = {}  # What each model is known by there, by its id here.
        self.monitor: Monitor | None = None  # Set by the app.
        self.before: Callable[[str], Awaitable[None]] | None = (
            None  # Waited for before each request, with what it is for.
        )
        self.after: Callable[[], None] | None = None
        self.provider: Provider | None = None  # The one that answered last.
        self._client = httpx2.AsyncClient(timeout=httpx2.Timeout(None, connect=5.0), trust_env=False)

    async def close(self) -> None:
        await self._client.aclose()

    @property
    def name(self) -> str:
        """For within a sentence."""
        return inside((self.provider or Standard).name)

    def can(self, feature: str) -> bool:
        return self.provider is not None and feature in self.provider.features

    def about(self) -> dict[str, Any] | None:
        """For the page, which shows only what the program can do."""
        p = self.provider
        return (
            {
                "id": p.id,
                "name": p.name,
                "features": sorted(p.features),
                "load_options": list(p.load_options),
                "patched": p.patched,
                "unsure": p.unsure,
            }
            if p
            else None
        )

    def _known(self, url: str) -> Provider | None:
        p = self.provider
        if p is None or p.url != url.rstrip("/"):
            return None
        p.token = self.token
        return p

    # --- what administrators say about models ---

    def rule(self, id: str) -> dict[str, Any]:
        """A model that is loaded twice has a number behind its key."""
        return next((r for k in (self.keys.get(id, id), re.sub(r":\d+$", "", id)) if (r := self.rules.get(k))), {})

    def is_off(self, id: str) -> bool:
        return bool(self.rule(id).get("off"))

    def if_on(self, id: str) -> str:
        return "" if self.is_off(id) else id

    def called(self, id: str) -> str:
        """The name for people."""
        return self.rule(id).get("name") or id

    def refused(self, id: str) -> LLMError:
        return LLMError("model_off", f"{self.called(id)} was switched off by an administrator. Choose another model.")

    async def models(self, url: str, every: bool = False) -> list[dict[str, Any]]:
        """`every`: also those that are switched off."""
        found = await self._ask_models(url)
        self.keys = {m["id"]: m.get("key") or m["id"] for m in found}
        return [as_ruled(m, rule) for m in found if not (rule := self.rule(m["id"])).get("off") or every]

    async def _ask_models(self, url: str) -> list[dict[str, Any]]:
        known = self._known(url)
        kinds = [k for k in KINDS if not isinstance(known, k)]
        # The one from before is asked first. Any server speaks the standard, so that one comes last all the same: another may have taken its place.
        asked = [
            *([known] if known and not isinstance(known, Standard) else []),
            *(k(self._client, url, self.token) for k in kinds),
            *([known] if isinstance(known, Standard) else []),
        ]
        try:
            for provider in asked:
                if (models := await provider.models()) is not None:
                    self.provider = provider
                    return models
        except httpx2.HTTPError as error:
            raise (known or Standard(self._client, url, self.token)).unreachable() from error
        raise LLMError("llm_error", "This server does not say which models it has.")

    async def load(self, url: str, key: str, options: dict[str, Any], beside: bool = False) -> dict[str, Any]:
        return await self._for(url).load(key, options, beside)

    async def unload(self, url: str, instance: str) -> None:
        await self._for(url).unload(instance)

    def _for(self, url: str) -> Provider:
        return self._known(url) or Standard(self._client, url, self.token)

    async def busy(self) -> bool:
        return self.provider is not None and await self.provider.busy()

    async def stream(
        self, url: str, body: dict[str, Any], what: str = "Reply", on_reading: Callable[[dict], None] | None = None
    ) -> AsyncIterator[tuple[str, Any]]:
        """Yields (kind, value): reasoning, text, break, retag, tool, usage, finish. Seen by the monitor.
        `on_reading` hears how far the model is with the prompt, if that is known."""
        if self.is_off(str(body.get("model", ""))):
            raise self.refused(str(body["model"]))
        if self.before:
            await self.before(what)
        call, status = self.monitor.begin(what, body, on_reading) if self.monitor else None, "stopped"
        try:
            if not self._known(url):
                await self.models(url)
            async with aclosing(self._for(url).stream(body)) as events:
                async for kind, value in events:
                    if call:
                        call.saw(kind, value)
                    if kind not in ("reading", "timings"):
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
