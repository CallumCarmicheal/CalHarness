"""Sends an image prompt to Forge, through the web API it shares with AUTOMATIC1111's WebUI."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx2

from server.plugins import Job, Look, PluginError, Reading, Result


def joined(*texts: str) -> str:
    return ", ".join(t.strip().strip(",") for t in texts if t.strip().strip(","))


def request_body(job: Job) -> dict:
    s = job.settings
    sent = job.data.get("negative")  # From the plugin's own components, see ui.js.
    negative = sent if isinstance(sent, str) else next((b.text for b in job.after if b.label.lower().endswith(".negative")), "")
    body = {
        "prompt": joined(s["prefix"], job.block.text), "negative_prompt": joined(negative, s["negative"]),
        "width": int(s["width"]), "height": int(s["height"]), "steps": int(s["steps"]), "cfg_scale": s["cfg"], "seed": -1,
        "save_images": True, "send_images": True,
    }
    for key, name in (("sampler", "sampler_name"), ("scheduler", "scheduler")):
        if s[key].strip():
            body[name] = s[key].strip()
    return body


def facts(info: str | None) -> dict[str, str | int | float]:
    """What Forge really used. It sends this as JSON inside its JSON."""
    try:
        used = json.loads(info or "{}")
    except ValueError:
        return {}
    names = {"sd_model_name": "Model", "seed": "Seed", "steps": "Steps", "cfg_scale": "CFG scale", "sampler_name": "Sampler"}
    out = {name: used[key] for key, name in names.items() if isinstance(used.get(key), (str, int, float))}
    return {**out, "Size": f"{used['width']} × {used['height']}"} if used.get("width") and used.get("height") else out


def monitor(look: Look) -> Reading:
    """How much memory Forge uses. Only looks at the list of programs and never asks Forge itself."""
    folder = look.settings["folder"].strip().strip('"')
    if folder:
        note = "" if Path(folder).is_dir() else "The Forge folder in the settings does not exist."
        return Reading([look.program("Forge", folder=folder)], note=note)
    address = urlsplit(look.settings["url"])
    here = address.hostname in ("127.0.0.1", "localhost", "::1")
    return Reading([look.program("Forge", port=address.port or 80 if here else None)])


async def run(job: Job) -> Result:
    url = job.settings["url"].strip().rstrip("/")
    try:
        # Forge works through waiting requests one after another, so this can take as long as its queue.
        async with httpx2.AsyncClient(timeout=httpx2.Timeout(None, connect=5), trust_env=False) as client:
            answer = await client.post(f"{url}/sdapi/v1/txt2img", json=request_body(job))
    except httpx2.ConnectError:
        raise PluginError(f"Forge is not answering at {url}. Is it running?") from None
    except (httpx2.HTTPError, httpx2.InvalidURL) as error:
        raise PluginError(f"The connection to Forge broke: {error}") from None
    if answer.status_code == 404:
        raise PluginError("Forge is running without its API. Start it with --api.")
    if answer.status_code != 200:
        raise PluginError(f"Forge refused this: {answer.text[:300]}")
    found = answer.json()
    images = [base64.b64decode(i.split(",", 1)[-1]) for i in found.get("images") or []]
    if not images:
        raise PluginError("Forge returned no image.")
    return Result(images=[(data, "image/png") for data in images], data={**facts(found.get("info")), **({"Prompt": job.block.text} if job.data.get("edited") is True else {})})
