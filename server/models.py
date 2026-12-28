"""Loading and unloading models, where the model server can do that. It changes what is on the user's graphics card, so only ever on a click."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import store, users
from .agent import Agent, Busy
from .providers import LOAD

NUMBERS = {"context_length": (256, 10_000_000), "eval_batch_size": (1, 65_536), "num_experts": (1, 1024)}
SWITCHES = {"flash_attention", "offload_kv_cache_to_gpu"}


def options(given: Any, taken: tuple[str, ...]) -> dict[str, Any]:
    """What is left out is decided by the model server."""
    if not isinstance(given, dict):
        raise store.Invalid("options must be an object")
    out = {k: v for k, v in given.items() if v is not None}
    for key, value in out.items():
        if key not in taken:
            raise store.Invalid(f"Not an option for loading: {key}")
        if key in NUMBERS:
            low, high = NUMBERS[key]
            if type(value) is not int or not low <= value <= high:
                raise store.Invalid(f"{key} must be a whole number from {low:,} to {high:,}")
        elif key not in SWITCHES or not isinstance(value, bool):
            raise store.Invalid(f"Not an option for loading: {key}")
    return out


class Models:
    def __init__(self, agent: Agent, body_of):
        self.agent, self.db, self.body_of = agent, agent.db, body_of
        self.loading: dict[str, Any] | None = None  # What is loaded right now, and since when.

    def routes(self) -> list[Route]:
        return [
            Route("/api/models/load", self.load, methods=["POST"]),
            Route("/api/models/unload", self.unload, methods=["POST"]),
        ]

    def _may(self, settings: dict[str, Any]) -> None:
        """It takes memory from everyone."""
        if not users.current().admin and settings["load_by"] != "everyone":
            raise users.Forbidden("Only administrators can load and unload models here.")

    def _idle(self) -> None:
        if self.loading:
            raise Busy(f"{self.loading['name']} is still being loaded.")
        if self.agent.runs or self.agent.background.tasks:
            raise Busy("The model is at work. Wait until it is done, or stop it first.")

    async def load(self, request: Request) -> Response:
        """`unload` names what has to go first, to make room."""
        body = await self.body_of(request)
        settings = await self.db.run(store.get_settings)
        self._may(settings)
        known = {m["key"]: m for m in await self.agent.list_models(settings, every=True) if m.get("key")}
        llm = self.agent.llm
        if not llm.can(LOAD):
            raise store.Invalid(f"Models cannot be loaded from here in {llm.name}.")
        key, chosen, first = (
            body.get("model"),
            options(body.get("options") or {}, llm.provider.load_options),
            body.get("unload") or [],
        )
        if key not in known or known[key]["off"]:
            raise store.NotFound("There is no such model")
        there = {i["id"] for m in known.values() for i in m.get("instances") or []}
        if not isinstance(first, list) or not all(isinstance(i, str) for i in first):
            raise store.Invalid("unload must be a list of names")
        self._idle()
        self.loading = {"key": key, "name": known[key]["name"], "since": round(time.time() * 1000)}

        async def work() -> dict[str, Any]:
            try:
                for instance in first:
                    if instance in there:
                        await self.agent.llm.unload(settings["lmstudio_url"], instance)
                done = await llm.load(settings["lmstudio_url"], key, chosen, beside=bool(there - set(first)))
                await self.db.run(
                    lambda c: store.set_settings(
                        c, {"load_options": {**store.get_settings(c)["load_options"], key: chosen}}
                    )
                )
                return done
            finally:
                self.loading = None

        # The model server goes on when the page is closed, and so does this.
        done = await asyncio.shield(asyncio.create_task(work()))
        await self.agent.list_models(settings)
        return JSONResponse(
            {
                "id": done.get("instance_id") or key,
                "seconds": done.get("load_time_seconds"),
                "config": done.get("load_config") or {},
            }
        )

    async def unload(self, request: Request) -> Response:
        instance = (await self.body_of(request)).get("id")
        settings = await self.db.run(store.get_settings)
        self._may(settings)
        if not any(
            i["id"] == instance
            for m in await self.agent.list_models(settings, every=True)
            for i in m.get("instances") or []
        ):
            raise store.NotFound("This model is not loaded any more")
        self._idle()
        await self.agent.llm.unload(settings["lmstudio_url"], instance)
        await self.agent.list_models(settings)
        return JSONResponse({"ok": True})
