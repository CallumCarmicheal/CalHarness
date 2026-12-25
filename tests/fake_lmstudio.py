"""A stand-in for LM Studio's server with scripted replies.

The last user message picks the script. The model id picks how Continue behaves:
  fake-good      continues a trailing assistant message correctly
  fake-restart   ignores the prefill and starts the reply again
  fake-empty     treats the prefill as finished and says nothing
  fake-overlap   continues, but repeats the last words first
  fake-hopeless  restarts with other wording, even when instructed
All but fake-hopeless follow the fallback instruction.
"""

from __future__ import annotations

import asyncio
import json
import sys

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

STORY = (
    "The lighthouse keeper climbed the stairs every evening, counting each step under his breath. "
    "On the ninetieth step he always paused, because the window there faced the open sea. "
    "Tonight a small green light blinked far out on the water, patient and slow. "
    "He raised his own lamp and answered it, three long flashes and one short. "
    "By morning the harbour was full of boats, and nobody could say where they had come from."
)
MARKDOWN = (
    "## Three laptops\n\nHere is a **quick** comparison with `inline code`.\n\n"
    "| Model | Price |\n|---|---:|\n| Alpha | 999 |\n| Beta | 1249 |\n\n"
    "```python\ndef total(prices):\n    return sum(prices)\n```\n\n- First point\n- Second point\n"
)
MODELS = ["fake-good", "fake-restart", "fake-empty", "fake-overlap", "fake-hopeless"]
CUT_MARK = "It ended with exactly these characters:"


def text_of(content) -> str:
    return content if isinstance(content, str) else " ".join(p.get("text", "") for p in content)


def script_for(prompt: str) -> str:
    if "markdown" in prompt:
        return MARKDOWN
    if "count" in prompt:
        return " ".join(str(n) for n in range(1, 301))
    if "story" in prompt:
        return STORY
    return f"You said: {prompt}"


def full_reply(messages: list[dict]) -> tuple[str, str]:
    user = [m for m in messages if m["role"] == "user" and CUT_MARK not in text_of(m["content"])]
    prompt = text_of(user[-1]["content"]) if user else ""
    return prompt, script_for(prompt)


def chunk(delta: dict, finish=None) -> str:
    return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"


async def completions(request: Request):
    body = await request.json()
    request.app.state.requests.append(body)
    messages, model = body["messages"], body["model"]
    prompt, full = full_reply(messages)
    last = messages[-1]

    if "no model" in prompt:
        return JSONResponse({"error": {"message": "No models loaded. Please load a model."}}, status_code=404)
    if "too long" in prompt:
        return JSONResponse({"error": {"message": "The number of tokens exceeds the context length"}}, status_code=400)

    partial = None
    if last["role"] == "assistant":
        partial = last["content"]
        behaviour = model
    elif CUT_MARK in text_of(last["content"]):
        partial = messages[-2]["content"]
        behaviour = model if model == "fake-hopeless" else "fake-good"

    text, reasoning, tagged = full, "", ""
    if partial is not None:
        rest = full[len(partial):] if full.startswith(partial) else " and that is the end."
        text = {
            "fake-restart": full,
            "fake-empty": "",
            "fake-overlap": partial[-25:] + rest,
            "fake-hopeless": "Certainly! " + full if last["role"] == "user" else full,
        }.get(behaviour, rest)
    elif "think field" in prompt:
        reasoning = "First I consider the question."
    elif "think tag" in prompt:
        tagged = "<think>Tagged thoughts here.</think>\n\n"
    elif "think bare" in prompt:
        tagged = "Bare thoughts here.\n</think>\n\n"

    delay = 0.05 if "slow" in prompt else 0.001
    limit = body.get("max_tokens") if partial is None else None

    state = request.app.state

    async def stream():
        state.active += 1
        state.most_active = max(state.most_active, state.active)
        try:
            async for piece in reply():
                yield piece
        finally:
            state.active -= 1

    async def reply():
        yield chunk({"role": "assistant"})
        for i in range(0, len(reasoning), 6):
            yield chunk({"reasoning_content": reasoning[i:i + 6]})
        out = tagged + text
        pieces = [out[i:i + 5] for i in range(0, len(out), 5)]
        finish = "stop"
        for n, piece in enumerate(pieces):
            if "drop" in prompt and partial is None and n == 12:
                raise RuntimeError("scripted dropped connection")
            if limit and n >= limit:
                finish = "length"
                break
            yield chunk({"content": piece})
            await asyncio.sleep(delay)
        yield chunk({}, finish)
        usage = {"prompt_tokens": 42, "completion_tokens": len(pieces), "total_tokens": 42 + len(pieces)}
        yield "data: " + json.dumps({"choices": [], "usage": usage}) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


async def native_models(request: Request):
    return JSONResponse({"models": [
        {
            "type": "llm", "key": name, "display_name": name.replace("-", " ").title(),
            "loaded_instances": [{"id": name, "config": {"context_length": 8192}}],
            "max_context_length": 32768, "capabilities": {"vision": True, "trained_for_tool_use": True},
        } for name in MODELS
    ] + [{"type": "embedding", "key": "embed", "display_name": "Embed", "loaded_instances": []}]})


async def models(request: Request):
    return JSONResponse({"data": [{"id": name, "object": "model"} for name in MODELS]})


def create_fake() -> Starlette:
    app = Starlette(routes=[
        Route("/api/v1/models", native_models),
        Route("/v1/models", models),
        Route("/v1/chat/completions", completions, methods=["POST"]),
    ])
    app.state.requests = []
    app.state.active = app.state.most_active = 0
    return app


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 12340
    print(f"Fake LM Studio on http://127.0.0.1:{port}/v1")
    uvicorn.run(create_fake(), host="127.0.0.1", port=port, log_level="warning")
