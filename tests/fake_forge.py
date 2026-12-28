"""Stands in for Forge's web API."""

from __future__ import annotations

import asyncio
import base64
import json

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .fake_mcp import png


def create_forge() -> Starlette:
    async def txt2img(request: Request) -> JSONResponse:
        body = await request.json()
        app.state.requests.append(body)
        task, state = body.get("force_task_id"), app.state
        state.waiting.append(task)
        while state.busy or state.now:  # One at a time. `busy` is with a picture someone else started.
            await asyncio.sleep(0.02)
        state.waiting.remove(task)
        state.now, state.interrupted = task, False
        end = (
            asyncio.get_running_loop().time()
            + 1.5 * ("slow" in body["prompt"])
            + 5 * ("very slow" in body["prompt"])
            + 60 * ("endless" in body["prompt"])
        )
        while asyncio.get_running_loop().time() < end and not state.interrupted:
            await asyncio.sleep(0.02)
        state.now = None
        if state.interrupted and "trips" in body["prompt"]:
            return JSONResponse({"error": "TypeError"}, status_code=500)
        state.over.append(task)
        if "refuse" in body["prompt"]:
            return JSONResponse(
                {"detail": "Sampler not found"}, status_code=404 if "missing" in body["prompt"] else 422
            )
        # A changed picture is green, and as large as asked for, unlike the others.
        edited = bool(body.get("alwayson_scripts", {}).get("imagestitch integrated", {}).get("args", [False])[0])

        def paint(n):
            return png(
                (40, 170 - 9 * n, 90)
                if edited
                else (60, 120, 200 - 9 * n)
                if not app.state.varied
                else (len(body["prompt"]) * 53 % 200, 90, 60 + n),
                (body["width"], body["height"]) if edited else (320, 200),
            )

        picture = base64.b64encode(png((60, 120, 210), (320, 200))).decode()
        count = body.get("n_iter", 1) * body.get("batch_size", 1)
        first = 4242 if body["seed"] < 0 else body["seed"]
        grid = int(count > 1)  # The sheet with all of them comes first.
        shown = [base64.b64encode(paint(n)).decode() for n in range(count)]
        return JSONResponse(
            {
                "images": [picture] * grid + shown if body["send_images"] else [],
                "parameters": {},
                "info": json.dumps(
                    {
                        "index_of_first_image": grid,
                        "all_seeds": [first + n for n in range(count)],
                        "seed": 4242 if body["seed"] < 0 else body["seed"],
                        "steps": body["steps"],
                        "cfg_scale": body["cfg_scale"],
                        "sampler_name": "Euler a",
                        "width": body["width"],
                        "height": body["height"],
                        "sd_model_name": "fake-xl",
                    }
                ),
            }
        )

    def names(key: str, *values: str):
        async def given(_: Request) -> JSONResponse:
            return JSONResponse([{key: v} for v in values])

        return given

    async def detectors(_: Request) -> JSONResponse:
        return JSONResponse(
            {"ad_model": ["face_yolov8n.pt", "hand_yolov8n.pt"]} if app.state.adetailer else {"detail": "Not Found"},
            status_code=200 if app.state.adetailer else 404,
        )

    async def script_info(_: Request) -> JSONResponse:
        return JSONResponse(
            [
                {"name": "adetailer", "is_img2img": False, "args": [{}] * 5},
                *({"name": n, "is_img2img": i, "args": []} for n in app.state.scripts for i in (False, True)),
            ]
        )

    async def options(_: Request) -> JSONResponse:
        return JSONResponse(app.state.options)

    async def progress(request: Request) -> JSONResponse:
        app.state.asked.append(asked := await request.json())
        if (task := asked["id_task"]) != app.state.now:
            return JSONResponse(
                {
                    "active": False,
                    "queued": task in app.state.waiting,
                    "completed": task in app.state.over,
                    "id_live_preview": -1,
                }
            )
        return JSONResponse(
            {
                "active": True,
                "queued": False,
                "completed": False,
                "progress": 0.4,
                "eta": 11.2,
                "live_preview": "data:image/png;base64,"
                + base64.b64encode(png((9, 9, len(app.state.asked) * 40 % 250), (64, 40))).decode(),
                "id_live_preview": 3,
            }
        )

    async def interrupt(_: Request) -> JSONResponse:
        app.state.interrupts.append(app.state.now or "someone else")
        app.state.interrupted = True
        return JSONResponse({})

    api = "/sdapi/v1"
    app = Starlette(
        routes=[
            Route(f"{api}/txt2img", txt2img, methods=["POST"]),
            Route("/internal/progress", progress, methods=["POST"]),
            Route(f"{api}/interrupt", interrupt, methods=["POST"]),
            Route("/adetailer/v1/ad_model", detectors),
            Route(f"{api}/script-info", script_info),
            Route(f"{api}/options", options),
            Route(f"{api}/loras", names("name", "AnimeEditV2")),
            Route(
                f"{api}/sd-models",
                names("title", "Anima\\anima-x.safetensors [0123456789]", "xl.safetensors", "klein.safetensors"),
            ),
            Route(f"{api}/sd-modules", names("model_name", "qwen_vae.safetensors", "qwen_te.safetensors")),
            Route(f"{api}/samplers", names("name", "Euler a", "ER SDE")),
            Route(f"{api}/schedulers", names("label", "Simple")),
            Route(f"{api}/upscalers", names("name", "None", "ESRGAN")),
            Route(f"{api}/latent-upscale-modes", names("name", "Latent")),
        ]
    )
    app.state.asked, app.state.adetailer = [], True
    app.state.varied = False  # Whether each prompt gives a picture of its own.
    app.state.scripts, app.state.options = (
        ["imagestitch integrated", "dynamic prompts v2.17.1"],
        {"anima_do_reference": False, "klein_do_reference": True},
    )
    (
        app.state.requests,
        app.state.interrupts,
        app.state.waiting,
        app.state.over,
        app.state.now,
        app.state.busy,
        app.state.interrupted,
    ) = [], [], [], [], None, False, False
    return app
