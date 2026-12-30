"""A stand-in for Strata with the shapes of version 0.2.44. `app`: the desktop app, which lists what is installed. Otherwise `strata serve` with its one model."""

from __future__ import annotations

import asyncio
import json

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

MODELS = {"qwen4-small": ("Qwen 4 Small", 262144), "hy4-large": ("Hy4 Large", 65536), "broken": ("Broken", 8192)}


def create_fake(
    app: bool = True, loaded: str | None = "qwen4-small", auto_load: bool = True, key: str = ""
) -> Starlette:
    state = {"loaded": [loaded] if loaded else [], "jobs": [], "live": "idle"}
    log: list[tuple[str, dict]] = []

    def entry(id: str) -> dict:
        name, size = MODELS[id]
        return {
            "id": id,
            "object": "model",
            "owned_by": "strata",
            "status": {"value": "loaded" if id in state["loaded"] else "unloaded"},
            "context_length": size,
            "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
            "meta": {"label": name, "n_ctx": size} if app else {"n_ctx": size},
            **{k: state[k] for k in ("reasoning", "reasoning_options") if k in state},
        }

    async def models(request: Request):
        if key and request.headers.get("authorization") != f"Bearer {key}":
            return JSONResponse({"error": "Invalid API key"}, 401)
        return JSONResponse(
            {
                "object": "list",
                "data": [entry(m) for m in (state["loaded"] if app or not auto_load else ["qwen4-small"])],
            }
        )

    async def native(request: Request):
        instances = [
            {
                "id": f"run-{m}",
                "apiModelId": m,
                "model": m,
                "engineVersion": "0.1.84",
                "arch": "qwen4",
                "context": MODELS[m][1],
                "vision": True,
                "parallel": 1,
                "status": "ready",
                "label": MODELS[m][0],
                "metrics": {"live": {"state": state["live"], "queued": 0}},
            }
            for m in state["loaded"]
        ]
        installed = [
            {
                "model": m,
                "model_name": name,
                "context": size,
                "images": "yes",
                "ready": True,
                "diskBytes": 30_000_000_000,
            }
            for m, (name, size) in MODELS.items()
        ]
        return JSONResponse(
            {
                "available": True,
                "instances": instances,
                "installed": {"models": [*installed, {"model": "half", "ready": False}]},
                "jobs": state["jobs"],
                "capabilities": {},
            }
        )

    async def operation(request: Request):
        assert (
            request.headers.get("origin") is None
        )  # Strata takes one with an origin for a web page, which needs its token.
        body = await request.json()
        log.append(("load", body["args"]))
        job = {"id": f"job-{len(state['jobs'])}", "kind": "load", "state": "running"}
        state["jobs"].append(job)

        async def work():
            await asyncio.sleep(0.5)
            if (m := body["args"]["model"]) == "broken":
                job.update(state="error", error="Not enough memory")
                return
            state["loaded"] = [*(state["loaded"] if body["args"]["multiple"] else []), m]
            job.update(state="done", result={"instanceId": f"run-{m}"})

        state["work"] = asyncio.create_task(work())
        return JSONResponse(job, 202)

    async def unload_one(request: Request):
        log.append(("unload", {"id": request.path_params["id"]}))
        state["loaded"] = [m for m in state["loaded"] if f"run-{m}" != request.path_params["id"]]
        return JSONResponse({})

    async def serve_change(request: Request):
        what = request.url.path.rsplit("/", 1)[1]
        log.append((what, await request.json()))
        state["loaded"] = ["qwen4-small"] if what == "load" else []
        return JSONResponse({"status": what + "ed"})

    async def chat(request: Request):
        body = await request.json()
        log.append(("chat", body))
        if body["model"] not in state["loaded"]:
            return JSONResponse(
                {
                    "error": {
                        "message": f'The model "{body["model"]}" is not loaded; currently serving "x".',
                        "code": "model_not_found",
                    }
                },
                404,
            )
        if "too long" in json.dumps(body["messages"]):
            return JSONResponse(
                {"error": {"message": "request exceeds the context window: prompt leaves no room to answer"}}, 400
            )
        slow = "slowly" in json.dumps(body["messages"])

        async def stream():
            def piece(delta: dict, **more) -> str:
                return (
                    "data: "
                    + json.dumps(
                        {
                            "object": "chat.completion.chunk",
                            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
                            **more,
                        }
                    )
                    + "\n\n"
                )

            for read in (1200, 2000, 3000):
                yield (
                    piece(
                        {},
                        prompt_progress={
                            "total": 4000,
                            "cache": 1000,
                            "processed": read,
                            "time_ms": (read - 1000) // 2,
                        },
                    )
                    if body.get("return_progress")
                    else ": ping\n\n"
                )
                await asyncio.sleep(0.6 if slow else 0)
            yield piece({"role": "assistant", "content": ""})
            if body.get("reasoning_effort") != "none":
                yield piece({"reasoning_content": "Thinking about it."})
            for word in ("Hello ", "from ", "Strata."):
                yield piece({"content": word})
            usage = {"prompt_tokens": 4000, "completion_tokens": 12, "total_tokens": 4012}
            timings = {
                "cache_n": 1000,
                "prompt_n": 3000,
                "prompt_per_second": 2000.0,
                "predicted_n": 12,
                "predicted_per_second": 88.5,
                "draft_n": 10,
                "draft_n_accepted": 7,
            }
            yield (
                "data: "
                + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "timings": timings})
                + "\n\n"
            )
            yield "data: " + json.dumps({"choices": [], "usage": usage}) + "\n\ndata: [DONE]\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    def answer(body):
        async def give(request: Request):
            return JSONResponse(body())

        return give

    async def page(request: Request):  # The app answers other addresses with its page.
        return HTMLResponse("<!doctype html><title>Strata</title>")

    routes = [Route("/v1/models", models), Route("/v1/chat/completions", chat, methods=["POST"])]
    if app:
        routes += [
            Route("/api/native", native),
            Route("/api/native/operations", operation, methods=["POST"]),
            Route("/api/native/instances/{id}/unload", unload_one, methods=["POST"]),
            Route("/health", page),
            Route("/metrics", page),
        ]
    else:
        routes += [
            Route("/health", answer(lambda: {"status": "ok", "service": "strata"})),
            Route("/v1/status", answer(lambda: {"service": "strata", "auto_load": auto_load})),
            Route("/metrics", answer(lambda: {"live": {"state": state["live"], "queued": 0}})),
            Route("/v1/load", serve_change, methods=["POST"]),
            Route("/v1/unload", serve_change, methods=["POST"]),
        ]
    fake = Starlette(routes=routes)
    fake.state.strata, fake.state.log = state, log
    return fake
