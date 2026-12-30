"""LM Studio: its own model list, loading and unloading. Its timings come from its log, see lmlog.py."""

from __future__ import annotations

from typing import Any

import httpx2

from .. import efforts
from .base import AT_USE, LOAD, LOG, THINKS, LLMError, Provider, error_text

LIST = "/api/v1/models"


class LMStudio(Provider):
    id, name = "lmstudio", "LM Studio"
    features = frozenset({LOAD, AT_USE, LOG, THINKS})
    load_options = ("context_length", "eval_batch_size", "num_experts", "flash_attention", "offload_kv_cache_to_gpu")
    programs = ("LM Studio.exe", "LM Studio", "llmster.exe", "llmster")

    async def models(self) -> list[dict[str, Any]] | None:
        try:
            return [m for entry in (await self.look(LIST))["models"] if (m := self._native_model(entry))]
        except (AttributeError, KeyError, TypeError):
            return None  # An older LM Studio counts as any other server.

    @staticmethod
    def _native_model(entry: dict[str, Any]) -> dict[str, Any] | None:
        if entry.get("type", "llm") != "llm":
            return None
        instances = entry.get("loaded_instances") or []
        capabilities = entry.get("capabilities") or {}
        config = instances[0].get("config", {}) if instances else {}
        # It says "off" for what a request calls "none", and "on" for a model without levels.
        allowed = (capabilities.get("reasoning") or {}).get("allowed_options") or []
        levels = efforts.tidy([{"off": efforts.NONE}.get(o, o) for o in allowed if o != "on"])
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
                "engine": instances[0].get("engine"),
                "architecture": entry.get("architecture"),
                "size": entry.get("size_bytes"),
                "quantization": (entry.get("quantization") or {}).get("name"),
                "config": config,
            }
            if instances
            else None,
            "can_skip_thinking": efforts.NONE in levels,
            "efforts": levels,
        }

    async def load(self, key: str, options: dict[str, Any], beside: bool) -> dict[str, Any]:
        return await self._change("load", {"model": key, **options, "echo_load_config": True})

    async def unload(self, instance: str) -> None:
        await self._change("unload", {"instance_id": instance})

    async def _change(self, what: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self.client.post(self.at(f"{LIST}/{what}"), headers=self.headers(), json=body)
        except httpx2.HTTPError as error:
            raise self.unreachable() from error
        if response.status_code == 404 and "model" not in response.text.lower():
            raise LLMError("llm_error", f"This version of LM Studio cannot {what} a model from outside.")
        if response.status_code >= 300:
            raise LLMError("llm_error", f"LM Studio could not {what} the model: {error_text(response.text)}")
        try:
            return response.json()
        except ValueError:
            return {}
