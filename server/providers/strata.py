"""Strata, in both ways it runs: the desktop app, and `strata serve` without it.

The app lists what is installed, loads and unloads at /api/native, the address its own page uses. A program on this computer may use it too, a
web page may not. `strata serve` has one model and /v1/load and /v1/unload. Both tell in the answer how far the prompt was read, and timings.

The patched one is the user's own build (branch `crc`), which adds to the API: `reasoning.can_disable` and `reasoning_options` at each model, and the progress of every request
when several run at once. It does not say its name, so it is known by what only it has, and that shows once a model is loaded.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

import httpx2

from .. import efforts
from .base import LOAD, SLOTS, THINKS, TIMINGS, LLMError, Provider, error_text, numbers

APP = "/api/native"
ADDED = frozenset({THINKS, SLOTS})
KEEP = 1.5  # Seconds that an answer of the app counts. It is large, and several ask for it at once.


class Strata(Provider):
    id, name = "strata", "Strata"
    features = frozenset({LOAD, TIMINGS})
    programs = ("strata-desktop.exe", "strata-desktop", "strata.exe", "strata", "strata-vision.exe", "strata-vision")
    start = "Start Strata and load a model there. Its app shows the address under Serving."

    def __init__(self, client: httpx2.AsyncClient, url: str, token: str):
        super().__init__(client, url, token)
        self.app: bool | None = None  # Whether the desktop app answers here. Not known before the first look.
        self._state: tuple[float, dict[str, Any]] = (0.0, {})
        self.unsure = True  # Whether it is the patched one.

    async def _native(self, fresh: bool = False) -> dict[str, Any]:
        """The state of the desktop app. Empty where there is none."""
        if self.app is False:
            return {}
        at, state = self._state
        if fresh or not state or time.monotonic() - at > KEEP:
            found = await self.look(APP)
            self.app = isinstance(found, dict) and isinstance(found.get("instances"), list)
            state = found if self.app else {}
            self._state = time.monotonic(), state
        return state

    async def models(self) -> list[dict[str, Any]] | None:
        entries = await self.listed()
        if not any(m.get("owned_by") == "strata" for m in entries):
            if entries or not (await self._native() or await self._serves()):
                return None  # An empty list says nothing, so it was asked who it is.
        state = await self._native()
        self._tell_apart(entries, state)
        models = [{**m, "can_skip_thinking": self._can_skip(e)} for e in entries if (m := self.model_of(e))]
        if state:
            return self._of_app(models, state)
        able = bool(((await self.look("/v1/status")) or {}).get("auto_load"))
        if not able:
            self.features -= {LOAD}
        return (
            [
                {
                    **m,
                    "key": m["id"],
                    "instances": [{"id": m["id"], "config": {"context_length": m["context_length"]}}]
                    if m["loaded"]
                    else [],
                }
                for m in models
            ]
            if able
            else models
        )

    def _tell_apart(self, entries: list[dict[str, Any]], state: dict[str, Any]) -> None:
        """Once it was seen to be the patched one, it stays that, also with nothing loaded."""
        if not self.patched:
            running = [i for i in state.get("instances") or [] if isinstance(i, dict)]
            if any(isinstance(e.get("reasoning"), dict) for e in entries) or any("vramTargetGiB" in i for i in running):
                self.patched, self.unsure = True, False
            elif entries:
                self.unsure = False
        self.features = Strata.features | (ADDED if self.patched else frozenset())

    @staticmethod
    def _can_skip(entry: dict[str, Any]) -> bool:
        """All of its models take "none" as the effort, and nearly all then do not think. Only newer versions tell which do not."""
        told, levels = entry.get("reasoning"), efforts.told(entry)
        return efforts.NONE in levels or not (levels or isinstance(told, dict) and told.get("can_disable") is False)

    async def _serves(self) -> bool:
        return ((await self.look("/health")) or {}).get("service") == "strata"

    @staticmethod
    def _of_app(models: list[dict[str, Any]], state: dict[str, Any]) -> list[dict[str, Any]]:
        installed = {
            m["model"]: m
            for m in (state.get("installed") or {}).get("models") or []
            if isinstance(m, dict) and m.get("model")
        }
        running = {i.get("apiModelId"): i for i in state["instances"] if isinstance(i, dict) and i.get("id")}
        out = []
        for m in models:
            if i := running.get(m["id"]):
                file = installed.get(i.get("model")) or {}
                size = file.get("custom_bytes") or file.get("diskBytes") or None
                config = {"context_length": i.get("context"), "parallel": i.get("parallel"), "vision": i.get("vision")}
                m = {
                    **m,
                    "key": i.get("model"),
                    "instances": [{"id": i["id"], "config": config}],
                    "size": size,
                    "quantization": None,
                    "max_context_length": m["context_length"],
                    "details": {
                        "engine": " ".join(["Strata", str(i.get("engineVersion") or "")]).strip(),
                        "architecture": i.get("arch"),
                        "size": size,
                        "quantization": None,
                        "config": config,
                    },
                }
            out.append(m)
        busy = {i.get("model") for i in running.values()}
        return out + [
            {
                "id": key,
                "key": key,
                "name": file.get("display_name") or file.get("model_name") or key,
                "loaded": False,
                "instances": [],
                "context_length": None,
                "max_context_length": file.get("context"),
                "vision": file.get("images") == "yes",
                "tools": None,
                "can_skip_thinking": True,
                "efforts": [],
                "size": file.get("custom_bytes") or file.get("diskBytes") or None,
                "quantization": None,
                "details": None,
            }
            for key, file in installed.items()
            if key not in busy and file.get("ready") is not False
        ]

    # --- loading ----------------------------------------------------------

    async def _ask(self, path: str, body: dict[str, Any], what: str) -> dict[str, Any]:
        try:
            response = await self.client.post(self.at(path), headers=self.headers(), json=body)
        except httpx2.HTTPError as error:
            raise self.unreachable() from error
        if response.status_code >= 300:
            raise LLMError("llm_error", f"Strata could not {what} the model: {error_text(response.text)}")
        try:
            return response.json()
        except ValueError:
            return {}

    async def load(self, key: str, options: dict[str, Any], beside: bool) -> dict[str, Any]:
        began = time.monotonic()
        try:
            if not await self._native():
                await self._ask("/v1/load", {"model": key}, "load")
                return {"instance_id": key, "load_time_seconds": round(time.monotonic() - began, 1)}
            job = (
                await self._ask(
                    f"{APP}/operations", {"kind": "load", "args": {"model": key, "multiple": beside}}, "load"
                )
            ).get("id")
            while True:  # It answers at once and goes on by itself.
                await asyncio.sleep(1)
                now = next((j for j in (await self._native(fresh=True)).get("jobs") or [] if j.get("id") == job), None)
                if now is None:
                    raise LLMError(
                        "llm_error",
                        "Strata does not know any more what became of loading this model. Look in its window.",
                    )
                if now.get("state") == "done":
                    return {
                        "instance_id": (now.get("result") or {}).get("instanceId"),
                        "load_time_seconds": round(time.monotonic() - began, 1),
                    }
                if now.get("state") != "running":
                    raise LLMError(
                        "llm_error",
                        f"Strata could not load the model: {now.get('error') or now.get('summary') or 'it was stopped there'}",
                    )
        except httpx2.HTTPError as error:
            raise self.unreachable() from error

    async def unload(self, instance: str) -> None:
        try:
            if await self._native():
                await self._ask(f"{APP}/instances/{quote(instance, safe='')}/unload", {}, "unload")
                self._state = 0.0, {}
            elif (await self._ask("/v1/unload", {"model": instance}, "unload")).get("status") == "unsupported":
                raise LLMError("llm_error", "This Strata cannot unload its model.")
        except httpx2.HTTPError as error:
            raise self.unreachable() from error

    async def busy(self) -> bool:
        try:
            state = await self._native()
            seen = [i.get("metrics") for i in state["instances"]] if state else [await self.look("/metrics")]
        except httpx2.HTTPError:
            return False
        lives = [(m.get("live") or {}) for m in seen if isinstance(m, dict)]
        return any(live.get("state") not in (None, "idle") or live.get("queued") for live in lives)

    # --- replies ----------------------------------------------------------

    def body(self, body: dict[str, Any]) -> dict[str, Any]:
        return {**body, "return_progress": True}

    def extras(self, chunk: dict[str, Any]) -> Iterator[tuple[str, Any]]:
        yield from numbers(chunk)
