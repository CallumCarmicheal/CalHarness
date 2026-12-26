"""Sends an image prompt to Forge, through the web API it shares with AUTOMATIC1111's WebUI."""

from __future__ import annotations

import base64

import httpx2

from server.plugins import Job, PluginError, Result


def joined(*texts: str) -> str:
    return ", ".join(t.strip().strip(",") for t in texts if t.strip().strip(","))


def request_body(job: Job) -> dict:
    s = job.settings
    negative = next((b.text for b in job.after if b.label.lower() == "imagegen.negative"), "")
    body = {
        "prompt": joined(s["prefix"], job.block.text), "negative_prompt": joined(negative, s["negative"]),
        "width": int(s["width"]), "height": int(s["height"]), "steps": int(s["steps"]), "cfg_scale": s["cfg"], "seed": -1,
        "save_images": True, "send_images": job.action == "insert",
    }
    for key, name in (("sampler", "sampler_name"), ("scheduler", "scheduler")):
        if s[key].strip():
            body[name] = s[key].strip()
    return body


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
    if job.action == "queue":
        return Result("Finished. The image is in Forge's output folder.")
    images = [base64.b64decode(i.split(",", 1)[-1]) for i in answer.json().get("images") or []]
    if not images:
        raise PluginError("Forge returned no image.")
    return Result(images=[(data, "image/png") for data in images])
