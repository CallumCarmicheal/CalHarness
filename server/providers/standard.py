"""Any other program that speaks the OpenAI API, such as llama.cpp or vLLM. It can chat, and the rest is not offered."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from .base import Provider, numbers


class Standard(Provider):
    id, name = "standard", "The model server"
    start = "Start the server of LM Studio, Strata or whatever runs your models, or change the address in the settings."

    async def models(self) -> list[dict[str, Any]]:
        return [m for entry in await self.listed() if (m := self.model_of(entry))]

    def extras(self, chunk: dict[str, Any]) -> Iterator[tuple[str, Any]]:
        yield from numbers(chunk)  # llama.cpp tells the same without being asked.
