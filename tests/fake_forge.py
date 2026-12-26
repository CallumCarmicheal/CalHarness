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

    app = Starlette(routes=[Route("/sdapi/v1/txt2img", txt2img, methods=["POST"])])
    app.state.requests = []
    return app
