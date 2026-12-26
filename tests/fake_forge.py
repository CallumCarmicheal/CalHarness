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
        if "slow" in body["prompt"]:
            await asyncio.sleep(1.5)
        if "refuse" in body["prompt"]:
            return JSONResponse({"detail": "Sampler not found"}, status_code=404 if "missing" in body["prompt"] else 422)
        picture = base64.b64encode(png((60, 120, 200), (320, 200))).decode()
        return JSONResponse({"images": [picture] if body["send_images"] else [], "parameters": {}, "info": json.dumps({
            "seed": 4242, "steps": body["steps"], "cfg_scale": body["cfg_scale"], "sampler_name": "Euler a", "width": body["width"], "height": body["height"],
            "sd_model_name": "fake-xl"})})

    def names(key: str, *values: str):
        async def given(_: Request) -> JSONResponse:
            return JSONResponse([{key: v} for v in values])
        return given

    async def detectors(_: Request) -> JSONResponse:
        return JSONResponse({"ad_model": ["face_yolov8n.pt", "hand_yolov8n.pt"]} if app.state.adetailer else {"detail": "Not Found"}, status_code=200 if app.state.adetailer else 404)

    async def progress(request: Request) -> JSONResponse:
        app.state.asked.append(await request.json())
        return JSONResponse({"active": True, "queued": False, "completed": False, "progress": 0.4, "eta": 11.2, "live_preview": "data:image/png;base64," + base64.b64encode(png((9, 9, 9), (64, 40))).decode(), "id_live_preview": 3})

    api = "/sdapi/v1"
    app = Starlette(routes=[
        Route(f"{api}/txt2img", txt2img, methods=["POST"]), Route("/internal/progress", progress, methods=["POST"]), Route("/adetailer/v1/ad_model", detectors),
        Route(f"{api}/sd-models", names("title", "Anima\\anima-x.safetensors [0123456789]", "xl.safetensors")), Route(f"{api}/sd-modules", names("model_name", "qwen_vae.safetensors", "qwen_te.safetensors")),
        Route(f"{api}/samplers", names("name", "Euler a", "ER SDE")), Route(f"{api}/schedulers", names("label", "Simple")),
        Route(f"{api}/upscalers", names("name", "None", "ESRGAN")), Route(f"{api}/latent-upscale-modes", names("name", "Latent")),
    ])
    app.state.asked, app.state.adetailer = [], True
    app.state.requests = []
    return app
