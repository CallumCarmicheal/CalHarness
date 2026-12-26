"""Sends image prompts to Forge, through the web API it shares with AUTOMATIC1111's WebUI."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import re
import uuid
from contextlib import suppress
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

import httpx2

from server.plugins import Job, Look, PluginError, Reading, Result, Stopped

BUILT_IN = "Built into the checkpoint"
NO_API = "Forge is running without its API. Start it with --api. If that is set in webui-user.bat, start that file and not webui.bat."
PREVIEW_LIMIT = 4_000_000
TAG = re.compile(r"<(positive|negative)\b([^>]*)>(.*?)(?:</\1\s*>|(?=<(?:positive|negative)\b)|\Z)", re.I | re.S)
TYPE = re.compile(r"type\s*=\s*[\"']?\s*(append|prepend|set)", re.I)
PLACE = "{prompt}"
LISTS = {  # What the settings offer -> where Forge tells it, and under which name.
    "checkpoints": ("sd-models", "title"), "modules": ("sd-modules", "model_name"), "samplers": ("samplers", "name"),
    "schedulers": ("schedulers", "label"), "upscalers": ("upscalers", "name"), "latent": ("latent-upscale-modes", "name"),
}
DETECTORS = "/adetailer/v1/ad_model"  # An extension of Forge. It has no route to run it: it goes along in the request for the picture.


# --- what stands in a block. ui.js reads it the same way ---

def joined(*texts: str) -> str:
    return ", ".join(t.strip().strip(",").strip() for t in texts if t.strip().strip(",").strip())


def parse(text: str) -> tuple[str, str | None, str]:
    """(positive, negative or None, how the negative is used). A block without tags is all positive."""
    found = {m[1].lower(): (m[3].strip(), m[2]) for m in TAG.finditer(text)}
    if "positive" not in found:
        return TAG.sub("", text).strip(), found.get("negative", (None,))[0], "append"
    negative, extra = found.get("negative", (None, ""))
    kind = TYPE.search(extra)
    return found["positive"][0], negative, kind[1].lower() if kind else "append"


def with_positive(own: str, text: str) -> str:
    """The prompt with what the preset adds: where it says {prompt}, or before it."""
    return own.replace(PLACE, text.strip().strip(",")).strip() if PLACE in own else joined(own, text)


def with_negative(own: str, text: str, kind: str) -> str:
    """append: after the preset's own. prepend: before it. set: instead of it."""
    return text.strip() if kind == "set" else joined(text, own) if kind == "prepend" else joined(own, text)


# --- types of models --------------------------------------------------------
# They differ in which settings do something and what is usual for them. plugin.json says both, for the settings and for ui.js as well. Forge finds out itself what a checkpoint is.

PRESETS = next(s for s in json.loads(Path(__file__).with_name("plugin.json").read_text(encoding="utf-8"))["settings"] if s["key"] == "presets")
FPS = 16  # That is how Forge saves them.


def settled(preset: dict) -> dict:
    """A preset with what is usual for its type of model, and without fields that type does not have."""
    kind = preset.get("kind", "")
    other = {f["key"] for f in PRESETS["fields"] if kind not in f.get("only", {}).get("kind", [kind])}
    return {k: v for k, v in {**PRESETS["usual"]["kind"].get(kind, {}), **preset}.items() if k not in other}


def moving(frames: list[bytes]) -> bytes:
    """Frames as one moving picture, which every browser can show."""
    from PIL import Image

    first, *more = [Image.open(io.BytesIO(f)).convert("RGB") for f in frames]
    out = io.BytesIO()
    first.save(out, "WEBP", save_all=True, append_images=more, duration=round(1000 / FPS), loop=0, quality=82, method=2)
    return out.getvalue()


# --- what is sent ---------------------------------------------------------

def preset_of(job: Job) -> dict:
    """The one picked at the block, or else the first. An empty text means none."""
    presets, asked = job.settings.get("presets") or [], job.data.get("preset")
    if asked == "":
        return {}
    return settled(next((p for p in presets if p["id"] == asked), presets[0] if presets else {}))


def rounded(value: float) -> int:
    """As Forge does it, to steps of 64."""
    return math.floor(value / 64 + 0.5) * 64


def seed_of(job: Job, preset: dict) -> int:
    """The one given at the block, or that of the preset. Otherwise -1: Forge takes another one each time."""
    given = job.data.get("seed")
    return given if isinstance(given, int) and not isinstance(given, bool) and 0 <= given < 2**32 else int(preset.get("seed", -1))


def request_body(job: Job) -> dict:
    s, preset = job.settings, preset_of(job)
    get = lambda key: preset.get(key, s.get(key, ""))  # noqa: E731
    wrote, told, kind = parse(job.block.text)
    if isinstance(sent := job.data.get("negative"), str):  # From the plugin's own components, see ui.js.
        told, kind = sent, job.data.get("type") if job.data.get("type") in ("append", "prepend", "set") else "prepend"
    elif told is None:  # A block of its own, as it was before there were tags.
        told, kind = next((b.text for b in job.after if b.label.lower().endswith(".negative")), ""), "prepend"
    if kind == "set" and not told.strip():
        kind = "append"  # Nothing is no reason to throw the user's own away.
    body = {
        "prompt": with_positive(preset.get("positive", s["prefix"]), wrote), "negative_prompt": with_negative(get("negative"), told, kind),
        "width": int(get("width")), "height": int(get("height")), "steps": int(get("steps")), "cfg_scale": get("cfg"), "seed": seed_of(job, preset),
        "save_images": True, "send_images": True,
    }
    for key, name in (("sampler", "sampler_name"), ("scheduler", "scheduler")):
        if get(key).strip():
            body[name] = get(key).strip()
    if "shift" in preset:
        body["distilled_cfg_scale"] = preset["shift"]  # Forge has one number for both.
    if preset.get("frames", 1) > 1:
        body["batch_size"] = (int(preset["frames"]) - 1) // 4 * 4 + 1  # Wan has no other number of them.
    if preset.get("refiner", "").strip():
        body |= {"refiner_checkpoint": preset["refiner"].strip(), "refiner_switch_at": preset.get("refiner_at", 0.875)}
    if preset.get("count", 1) > 1:
        body["n_iter"] = int(preset["count"])
    if preset.get("hires"):
        body |= {"enable_hr": True, "hr_scale": preset.get("hires_scale", 2), "hr_resize_x": int(preset.get("hires_width", 0)), "hr_resize_y": int(preset.get("hires_height", 0)),
                 "hr_second_pass_steps": int(preset.get("hires_steps", 0)), "denoising_strength": preset.get("denoising", 0.6), "hr_upscaler": preset.get("upscaler", "").strip() or "Latent",
                 "hr_cfg": preset.get("hires_cfg", body["cfg_scale"]), "hr_additional_modules": ["Use same choices"]}  # Without the last one, newer versions of Forge fail.
        if (shift := preset.get("hires_shift", preset.get("shift"))) is not None:
            body["hr_distilled_cfg"] = shift
    if preset.get("adetailer") and (parts := [detail(preset, n) for n in ("", "2") if preset.get(f"ad_model{n}", "").strip()]):
        body["alwayson_scripts"] = {"ADetailer": {"args": [True, False, *parts]}}  # On, do not skip the picture itself, then one for each thing to find.
    own = {}
    if preset.get("checkpoint", "").strip():
        own["sd_model_checkpoint"] = preset["checkpoint"].strip()
    if modules := preset.get("modules"):
        own["forge_additional_modules"] = [m for m in modules if m != BUILT_IN]
    if skip := preset.get("clip_skip"):
        own["CLIP_stop_at_last_layers"] = int(skip)
    if low := preset.get("low_bits"):
        own["forge_unet_storage_dtype"] = low
    if own:
        body |= {"override_settings": own, "override_settings_restore_afterwards": True}  # What is picked in Forge itself stays as it is.
    return body


def detail(preset: dict, n: str) -> dict:
    """What ADetailer finds and paints again. What is not here has its own default there."""
    out = {"ad_model": preset[f"ad_model{n}"].strip()}
    given = {"ad_prompt": f"ad_prompt{n}", "ad_denoising_strength": f"ad_denoising{n}", "ad_confidence": "ad_confidence", "ad_inpaint_only_masked_padding": "ad_padding"}
    out |= {name: preset[key] for name, key in given.items() if key in preset}
    if size := preset.get("ad_size"):
        out |= {"ad_use_inpaint_width_height": True, "ad_inpaint_width": int(size), "ad_inpaint_height": int(size)}
    if steps := preset.get("ad_steps"):
        out |= {"ad_use_steps": True, "ad_steps": int(steps)}
    return out


def bare(name: str) -> str:
    """A model's name without its folder, ending and hash, to compare names from different places."""
    name = re.sub(r"\s*\[[0-9a-f]{6,}\]$", "", name.strip())
    return re.sub(r"\.(safetensors|ckpt|pt|pth|gguf|sft|bin)$", "", PureWindowsPath(name).name, flags=re.I).lower()


def match(name: str, there: list[str]) -> str | None:
    return name if name in there else next((t for t in there if bare(t) == bare(name)), None)


async def settle(client: httpx2.AsyncClient, url: str, body: dict) -> str:
    """Puts names as this Forge has them, and says what had to be left out. It would otherwise leave out what it does not know, and quietly make the picture with another model."""
    own = body.get("override_settings", {})
    for given, key in ((own, "sd_model_checkpoint"), (body, "refiner_checkpoint")):
        if name := given.get(key):
            if not (found := match(name, await names(client, url, "checkpoints"))):
                raise PluginError(f"Forge has no checkpoint called {name}. Change it in the preset.")
            given[key] = found
    if wanted := own.get("forge_additional_modules"):
        try:
            there = await names(client, url, "modules")
        except PluginError:
            raise PluginError("This Forge cannot be told which VAE and text encoder to use. Take them out of the preset.") from None
        found = [match(m, there) for m in wanted]
        if missing := [m for m, f in zip(wanted, found, strict=True) if not f]:
            raise PluginError(f"Forge has no VAE or text encoder called {', '.join(missing)}. Change it in the preset.")
        own["forge_additional_modules"] = found
    if parts := body.get("alwayson_scripts", {}).get("ADetailer", {}).get("args", [])[2:]:
        there = await detectors(client, url)
        if not there:
            del body["alwayson_scripts"]
            return "This Forge has no ADetailer, so that step was left out."
        for part in parts:
            if not (found := match(part["ad_model"], there)):
                raise PluginError(f"ADetailer has no model called {part['ad_model']}. Change it in the preset.")
            part["ad_model"] = found
    return ""


# --- talking to Forge -----------------------------------------------------

def address(settings: dict) -> str:
    return settings["url"].strip().rstrip("/")


def client_for(wait: float | None) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(timeout=httpx2.Timeout(wait, connect=5), trust_env=False)


async def names(client: httpx2.AsyncClient, url: str, what: str) -> list[str]:
    path, key = LISTS[what]
    answer = await client.get(f"{url}/sdapi/v1/{path}")
    if answer.status_code != 200:
        raise PluginError(NO_API if answer.status_code == 404 else f"Forge refused this: {answer.text[:300]}")
    return [n for item in answer.json() if isinstance(n := item.get(key), str) and n]


async def detectors(client: httpx2.AsyncClient, url: str) -> list[str]:
    with suppress(httpx2.HTTPError, ValueError, AttributeError):
        answer = await client.get(url + DETECTORS)
        if answer.status_code == 200:
            return [n for n in answer.json().get("ad_model") or [] if isinstance(n, str)]
    return []


async def choices(settings: dict) -> dict[str, list[str]]:
    """The names this Forge knows, for the settings."""
    url = address(settings)
    try:
        async with client_for(10) as client:
            found = {"checkpoints": await names(client, url, "checkpoints")}  # First alone: without the API, none of the others is there.
            rest = [k for k in LISTS if k != "checkpoints"]
            for key, got in zip(rest, await asyncio.gather(*(names(client, url, k) for k in rest), return_exceptions=True), strict=True):
                found[key] = got if isinstance(got, list) else []
            found["detectors"] = await detectors(client, url)
    except (httpx2.HTTPError, httpx2.InvalidURL):
        raise PluginError(f"Forge is not answering at {url}, so its models cannot be listed. Names can still be typed.") from None
    found["upscalers"] = [*found.pop("latent"), *(u for u in found["upscalers"] if u != "None")]
    if found["modules"]:
        found["modules"].insert(0, BUILT_IN)
    return found


async def interrupt(client: httpx2.AsyncClient, url: str, task: str) -> str:
    """Stops this one if it is the one being made: "stopped". Forge's own stop hits whatever it is busy with, also what was started elsewhere, so it is asked first."""
    with suppress(httpx2.HTTPError, ValueError):
        now = (await client.post(f"{url}/internal/progress", json={"id_task": task, "live_preview": False})).json()
        if now.get("active"):
            await client.post(f"{url}/sdapi/v1/interrupt")
            return "stopped"
        return "over" if now.get("completed") else "queued" if now.get("queued") else "unknown"
    return "unknown"


_dropping: set[asyncio.Task] = set()


async def drop(url: str, task: str) -> None:
    """Forge cannot take a waiting picture out of its queue, so it is stopped once its turn comes."""
    unknown = 0
    async with client_for(10) as client:
        while unknown < 10 and (how := await interrupt(client, url, task)) not in ("stopped", "over"):
            unknown = unknown + 1 if how == "unknown" else 0
            await asyncio.sleep(0.5)


async def watch(job: Job, url: str, task: str) -> None:
    """Tells how far Forge is, with its preview if it makes one."""
    seen = -1
    async with client_for(10) as client:
        while True:
            await asyncio.sleep(1)
            with suppress(httpx2.HTTPError, ValueError):
                answer = await client.post(f"{url}/internal/progress", json={"id_task": task, "id_live_preview": seen, "live_preview": True})
                if answer.status_code != 200:
                    return  # Another version of Forge. The picture comes all the same.
                now = answer.json()
                if not now.get("active"):
                    job.tell(note="Waiting for Forge" if now.get("queued") else None)
                    continue
                picture, left = now.get("live_preview"), now.get("eta")
                seen = now.get("id_live_preview") if isinstance(now.get("id_live_preview"), int) else seen
                fine = isinstance(picture, str) and picture.startswith("data:image/") and len(picture) < PREVIEW_LIMIT
                job.tell(share=now.get("progress"), picture=picture if fine else None, note=f"about {math.ceil(left)} s left" if isinstance(left, (int, float)) and left >= 1 else "")


def facts(info: str | None) -> dict[str, str | int | float]:
    """What Forge really used. It sends this as JSON inside its JSON."""
    try:
        used = json.loads(info or "{}")
    except ValueError:
        return {}
    known = {"sd_model_name": "Model", "seed": "Seed", "steps": "Steps", "cfg_scale": "CFG scale", "sampler_name": "Sampler"}
    out = {name: used[key] for key, name in known.items() if isinstance(used.get(key), (str, int, float))}
    return {**out, "Size": f"{used['width']} × {used['height']}"} if used.get("width") and used.get("height") else out


def size_of(body: dict) -> str:
    """The size after hires fix."""
    x, y, w, h = body["hr_resize_x"], body["hr_resize_y"], body["width"], body["height"]
    if not x and not y:
        x, y = w * body["hr_scale"], h * body["hr_scale"]
    return f"{rounded(x or y * w / h)} × {rounded(y or x * h / w)}"


async def run(job: Job) -> Result:
    url, body, task = address(job.settings), request_body(job), f"task(calharness-{uuid.uuid4().hex[:12]})"
    watcher = asyncio.create_task(watch(job, url, task))

    async def make() -> tuple[str, httpx2.Response]:
        # Forge works through waiting requests one after another, so this can take as long as its queue.
        async with client_for(None) as client:
            note = await settle(client, url, body)
            return note, await client.post(f"{url}/sdapi/v1/txt2img", json={**body, "force_task_id": task})

    made, stop = asyncio.create_task(make()), asyncio.create_task(job.stopping.wait())
    try:
        await asyncio.wait({made, stop}, return_when=asyncio.FIRST_COMPLETED)
        if not made.done():
            async with client_for(10) as client:
                if await interrupt(client, url, task) == "stopped":
                    await asyncio.wait({made}, timeout=30)  # It still hands over what it has.
            if not made.done():
                _dropping.add(late := asyncio.create_task(drop(url, task)))
                late.add_done_callback(_dropping.discard)
                raise Stopped()
        note, answer = await made
    except httpx2.ConnectError:
        raise PluginError(f"Forge is not answering at {url}. Is it running?") from None
    except (httpx2.HTTPError, httpx2.InvalidURL) as error:
        raise PluginError(f"The connection to Forge broke: {error}") from None
    finally:
        for one in (watcher, made, stop):
            one.cancel()
    if answer.status_code == 404:
        raise PluginError(NO_API)
    if answer.status_code != 200:
        raise PluginError(f"Forge refused this: {answer.text[:300]}")
    found = answer.json()
    images = [base64.b64decode(i.split(",", 1)[-1]) for i in found.get("images") or []]
    if job.stopping.is_set():
        images = images[:-body.get("batch_size", 1)]  # The last one is not finished.
        if not images:
            raise Stopped()
        note = "Stopped before the rest was made."
    if not images:
        raise PluginError("Forge returned no image.")
    if (count := body.get("batch_size", 1)) > 1 and len(images) % count == 0:
        images = [await asyncio.to_thread(moving, images[i:i + count]) for i in range(0, len(images), count)]
    data = facts(found.get("info"))
    if name := preset_of(job).get("name"):
        data = {"Preset": name, **data}
    if body.get("batch_size", 1) > 1:
        data["Frames"] = body["batch_size"]
    if "distilled_cfg_scale" in body:
        data["Distilled CFG" if preset_of(job).get("kind") == "Flux.1" else "Shift"] = body["distilled_cfg_scale"]
    if body.get("enable_hr"):
        data["Hires fix"] = size_of(body)
    if "alwayson_scripts" in body:
        data["ADetailer"] = ", ".join(bare(p["ad_model"]) for p in body["alwayson_scripts"]["ADetailer"]["args"][2:])
    if job.data.get("edited") is True:
        data["Prompt"] = parse(job.block.text)[0]
    return Result(note, images=[(image, "image/png") for image in images], data=data)


# --- a preset from a picture ----------------------------------------------

FACT = re.compile(r'\s*([\w /.-]+):\s*("(?:\\.|[^"\\])+"|[^,]*)(?:,|$)')
NUMBERS = {"Steps": "steps", "CFG scale": "cfg", "Shift": "shift", "Distilled CFG Scale": "shift", "Hires upscale": "hires_scale", "Hires steps": "hires_steps", "Denoising strength": "denoising",
           "Hires CFG Scale": "hires_cfg", "Clip skip": "clip_skip", "Refiner switch at": "refiner_at", "Hires Shift": "hires_shift", "Hires Distilled CFG Scale": "hires_shift",
           "ADetailer denoising strength": "ad_denoising", "ADetailer denoising strength 2nd": "ad_denoising2", "ADetailer confidence": "ad_confidence", "ADetailer inpaint padding": "ad_padding"}
TEXTS = {"Sampler": "sampler", "Schedule type": "scheduler", "Model": "checkpoint", "Refiner": "refiner", "Diffusion in Low Bits": "low_bits", "Hires upscaler": "upscaler", "ADetailer model": "ad_model", "ADetailer model 2nd": "ad_model2"}


def settings_in(text: str) -> dict:
    """A preset from the text Forge writes into a picture. The prompt itself is left out: it belongs to that picture."""
    said = {name.strip(): value.strip().strip('"') for name, value in FACT.findall(text.strip().rsplit("\n", 1)[-1])}
    if "Steps" not in said:
        return {}
    out: dict = {key: said[name] for name, key in TEXTS.items() if said.get(name)}
    for name, key in NUMBERS.items():
        with suppress(KeyError, ValueError):
            number = float(said[name])
            out[key] = int(number) if number == int(number) else number
    if size := re.fullmatch(r"(\d+)x(\d+)", said.get("Size", "")):
        out["width"], out["height"] = int(size[1]), int(size[2])
    if size := re.fullmatch(r"(\d+)x(\d+)", said.get("Hires resize", "")):
        out["hires_width"], out["hires_height"] = int(size[1]), int(size[2])
    if modules := [value for name, value in said.items() if re.fullmatch(r"Module \d+", name)]:
        out["modules"] = modules
    if "upscaler" in out or "hires_scale" in out or "hires_width" in out:
        out["hires"] = True
    if "ad_model" in out:
        out["adetailer"] = True
    if "hires" not in out:
        out.pop("denoising", None)
    return out


def read(data: bytes) -> dict:
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as picture:
            text = picture.info.get("parameters")
            if not text and (exif := picture.getexif().get_ifd(0x8769).get(0x9286)):  # JPEG and WebP have it in a comment.
                text = exif[8:].decode("utf-16-be" if exif[:7] == b"UNICODE" else "utf-8", "ignore") if isinstance(exif, bytes) else str(exif)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise PluginError("This is no picture that can be read.") from None
    found = settings_in(text) if isinstance(text, str) else {}
    if not found:
        raise PluginError("Nothing from Forge is written in this picture. Use the file as Forge saved it.")
    return found


# --- the monitor ----------------------------------------------------------

def monitor(look: Look) -> Reading:
    """How much memory Forge uses. Only looks at the list of programs and never asks Forge itself."""
    folder = look.settings["folder"].strip().strip('"')
    if folder:
        note = "" if Path(folder).is_dir() else "The Forge folder in the settings does not exist."
        return Reading([look.program("Forge", folder=folder)], note=note)
    at = urlsplit(look.settings["url"])
    here = at.hostname in ("127.0.0.1", "localhost", "::1")
    return Reading([look.program("Forge", port=at.port or 80 if here else None)])
