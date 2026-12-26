"""Turns stored messages into an OpenAI-style request."""

from __future__ import annotations

import json
from typing import Any

from .llm import SAMPLING_KEYS


def assistant_messages(parts: list[dict]) -> list[dict[str, Any]]:
    """One stored reply can hold several model turns. Reasoning is never sent back."""
    out: list[dict[str, Any]] = []
    text, calls, results, step = "", [], [], None

    def flush() -> None:
        nonlocal text, calls, results
        if text or calls:
            message: dict[str, Any] = {"role": "assistant", "content": text}
            if calls:
                message["tool_calls"] = calls
            out.append(message)
            out.extend(results)
        text, calls, results = "", [], []

    for part in parts:
        if part["type"] == "text":
            if calls:
                flush()
            text += part["text"]
        elif part["type"] == "tool":
            if calls and part.get("step") != step:
                flush()  # The model saw the earlier results before it made this call.
            step = part.get("step")
            calls.append({
                "id": part["call_id"], "type": "function",
                "function": {"name": part["name"], "arguments": json.dumps(part.get("args") or {}, ensure_ascii=False)},
            })
            content = part.get("result") or "This call did not finish."
            results.append({"role": "tool", "tool_call_id": part["call_id"], "content": content})
    flush()
    return out


def user_content(parts: list[dict], context: bool = True) -> str | list[dict]:
    """Timed facts are left out when the user has turned them off. Context from a pressed button stays."""
    parts = [
        {"type": "text", "text": f"<context>\n{p['text']}\n</context>"} if p["type"] == "context" else p
        for p in parts
        if context or not (p["type"] == "context" and p.get("at"))
    ]
    if all(p["type"] == "text" for p in parts):
        return "\n\n".join(p["text"] for p in parts)
    return [
        {"type": "text", "text": p["text"]} if p["type"] == "text" else {"type": "image_url", "image_url": {"url": p["url"]}}
        for p in parts
        if p["type"] in ("text", "image")
    ]


def _as_list(content: str | list[dict]) -> list[dict]:
    return content if isinstance(content, list) else [{"type": "text", "text": content}]


def build_messages(path: list[dict], system_prompt: str, context: bool = True) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}] if system_prompt.strip() else []
    for message in path:
        if message["role"] == "assistant":
            out.extend(assistant_messages(message["parts"]))
            continue
        content = user_content(message["parts"], context)
        if not content:
            continue
        # A failed reply leaves two user turns in a row, which many chat templates reject.
        if out and out[-1]["role"] == "user":
            previous = out[-1]["content"]
            both_text = isinstance(previous, str) and isinstance(content, str)
            out[-1]["content"] = f"{previous}\n\n{content}" if both_text else _as_list(previous) + _as_list(content)
        else:
            out.append({"role": "user", "content": content})
    return out


def sampling_params(sampling: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in sampling.items() if k in SAMPLING_KEYS and v is not None and v != ""}
