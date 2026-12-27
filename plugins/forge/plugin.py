"""Sends image prompts to Forge, through the web API it shares with AUTOMATIC1111's WebUI."""

from __future__ import annotations

import asyncio
import base64
import copy
import io
import json
import math
import random
import re
import uuid
from contextlib import suppress
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

import httpx2

from server.asking import Ask, Control
from server.plugins import Job, Look, PluginError, Reading, Reply, Result, Start, Stopped, Wish

BUILT_IN = "Built into the checkpoint"
NO_API = "Forge is running without its API. Start it with --api. If that is set in webui-user.bat, start that file and not webui.bat."
PREVIEW_LIMIT = 4_000_000
TAG = re.compile(r"<(positive|negative)\b([^>]*)>(.*?)(?:</\1\s*>|(?=<(?:positive|negative)\b)|\Z)", re.I | re.S)
TYPE = re.compile(r"type\s*=\s*[\"']?\s*(append|prepend|set)", re.I)
PLACE = "{prompt}"
PARAMETER = re.compile(r"<parameter(?:\s+name)?\s*=\s*[\"']?(id|title|positive|negative|ideas|preset|seed)[\"']?\s*>", re.I)
SLIPS = re.compile(r"</parameter\s*>|</?(?:function|tool_call)\b[^>]*>", re.I)
LISTS = {  # What the settings offer -> where Forge tells it, and under which name.
    "checkpoints": ("sd-models", "title"), "modules": ("sd-modules", "model_name"), "samplers": ("samplers", "name"),
    "schedulers": ("schedulers", "label"), "upscalers": ("upscalers", "name"), "latent": ("latent-upscale-modes", "name"),
}
DETECTORS = "/adetailer/v1/ad_model"  # An extension of Forge. It has no route to run it: it goes along in the request for the picture.


# --- what stands in a block. ui.js reads it the same way ---

def joined(*texts: str) -> str:
    return ", ".join(t.strip().strip(",").strip() for t in texts if t.strip().strip(",").strip())


def tidied(text: str) -> str:
    """Some models slip into their format for tool calls, see ui.js."""
    return SLIPS.sub("", PARAMETER.sub(r"<\1>", text))


def parse(text: str) -> tuple[str, str | None, str]:
    """(positive, negative or None, how the negative is used). A block without tags is all positive."""
    text = tidied(text)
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
    """The one picked at the block, or else the first. An empty text means none. The size and the hires fix picked at the block go over it."""
    presets, asked = job.settings.get("presets") or [], job.data.get("preset")
    preset = {} if asked == "" else settled(next((p for p in presets if p["id"] == asked), presets[0] if presets else {}))
    return {**preset, **picked_size(job), **picked_hires(job)}


def picked_size(job: Job) -> dict:
    """ui.js works it out from the lists of sizes, because it shows it as well."""
    size = {k: job.data.get(k) for k in ("width", "height")}
    return size if all(isinstance(v, int) and not isinstance(v, bool) and 64 <= v <= 4096 for v in size.values()) else {}


HIRES = {"hires_scale": (1, 4), "denoising": (0, 1), "hires_steps": (0, 150), "hires_cfg": (1, 30)}  # As in ui.js.


def picked_hires(job: Job) -> dict:
    """"off", one of the user's own by its id, or what was typed at the block. A scale goes before a fixed size of the preset."""
    if (asked := job.data.get("hires")) == "off":
        return {"hires": False}
    if isinstance(asked, dict):
        typed = {k: min(most, max(least, round(v) if k == "hires_steps" else v)) for k, (least, most) in HIRES.items()
                 if isinstance(v := asked.get(k), int | float) and not isinstance(v, bool) and math.isfinite(v)}
        if isinstance(name := asked.get("upscaler"), str) and name.strip():
            typed["upscaler"] = name.strip()[:200]
        return {**typed, "hires": True, **({"hires_width": 0, "hires_height": 0} if "hires_scale" in typed else {})}
    own = next((h for h in job.settings.get("quick_hires") or [] if h["id"] == asked), None)
    return {**{k: v for k, v in own.items() if k not in ("id", "name")}, "hires": True, "hires_width": 0, "hires_height": 0} if own else {}


def rounded(value: float) -> int:
    """As Forge does it, to steps of 64."""
    return math.floor(value / 64 + 0.5) * 64


def seed_of(job: Job, preset: dict) -> int:
    """The one given at the block, or that of the preset. Otherwise -1: Forge takes another one each time."""
    given = job.data.get("seed")
    return given if isinstance(given, int) and not isinstance(given, bool) and 0 <= given < 2**32 else int(preset.get("seed", -1))


def variation_of(job: Job, preset: dict) -> dict:
    """Noise of a second seed, mixed in. Some merges of Anima give much the same picture for every seed without it."""
    given, seed = job.data.get("variation"), job.data.get("variation_seed")
    ok = isinstance(given, (int, float)) and not isinstance(given, bool) and 0 <= given <= 1
    out = {}
    if (strength := given if ok else preset.get("variation", 0)) > 0:
        out = {"subseed_strength": strength, "subseed": seed if isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed < 2**32 else int(preset.get("variation_seed", -1))}
    if (w := int(preset.get("seed_width", 0))) and (h := int(preset.get("seed_height", 0))):
        out |= {"seed_resize_from_w": w, "seed_resize_from_h": h}
    return out


def prepare(job: Job) -> dict:
    """The whole request, with its seeds, before Forge gets it. If Forge or CalHarness closes meanwhile, the same picture can still be made.
    The seeds are taken as Forge does it, see get_fixed_seed in its modules/processing.py: by chance, whatever the prompt says."""
    body = request_body(job)
    for key in ("seed", "subseed"):
        if body.get(key) == -1:
            body[key] = random.randrange(4294967294)
    return {"body": body, "preset": preset_of(job)}


def many(job: Job, preset: dict, key: str, most: int) -> int:
    """How many at the block, or in the preset."""
    given = job.data.get(key)
    return min(most, given) if isinstance(given, int) and not isinstance(given, bool) and given > 0 else int(preset.get(key, 1))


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
        "save_images": True, "send_images": True, **variation_of(job, preset),
    }
    for key, name in (("sampler", "sampler_name"), ("scheduler", "scheduler")):
        if get(key).strip():
            body[name] = get(key).strip()
    if "shift" in preset:
        body["distilled_cfg_scale"] = preset["shift"]  # Forge has one number for both.
    if preset.get("frames", 1) > 1:
        body["batch_size"] = (int(preset["frames"]) - 1) // 4 * 4 + 1  # Wan has no other number of them.
    elif (size := many(job, preset, "batch", 8)) > 1:
        body["batch_size"] = size  # Each picture has the next seed.
    if preset.get("refiner", "").strip():
        body |= {"refiner_checkpoint": preset["refiner"].strip(), "refiner_switch_at": preset.get("refiner_at", 0.875)}
    if (count := many(job, preset, "count", 16)) > 1:
        body["n_iter"] = count
    if preset.get("hires"):
        body |= {"enable_hr": True, "hr_scale": preset.get("hires_scale", 2), "hr_resize_x": int(preset.get("hires_width", 0)), "hr_resize_y": int(preset.get("hires_height", 0)),
                 "hr_second_pass_steps": int(preset.get("hires_steps", 0)), "denoising_strength": preset.get("denoising", 0.6), "hr_upscaler": preset.get("upscaler", "").strip() or "Latent",
                 "hr_cfg": preset.get("hires_cfg", body["cfg_scale"]), "hr_additional_modules": ["Use same choices"]}  # Without the last one, newer versions of Forge fail.
        if (shift := preset.get("hires_shift", preset.get("shift"))) is not None:
            body["hr_distilled_cfg"] = shift
    if preset.get("adetailer") and (parts := [detail(d) for d in preset.get("detectors", []) if d.get("model", "").strip() and not d.get("off")]):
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


DETAIL = {"model": "ad_model", "classes": "ad_model_classes", "prompt": "ad_prompt", "negative": "ad_negative_prompt", "confidence": "ad_confidence", "min_ratio": "ad_mask_min_ratio", "max_ratio": "ad_mask_max_ratio",
          "top": "ad_mask_k", "by": "ad_mask_filter_method", "denoising": "ad_denoising_strength", "blur": "ad_mask_blur", "padding": "ad_inpaint_only_masked_padding", "x": "ad_x_offset", "y": "ad_y_offset",
          "grow": "ad_dilate_erode", "merge": "ad_mask_merge_invert", "restore": "ad_restore_face"}
APART = {"steps": "steps", "cfg": "cfg_scale", "noise": "noise_multiplier", "checkpoint": "checkpoint"}  # These have a switch in ADetailer.


def detail(d: dict) -> dict:
    """What ADetailer finds and paints again. What is not here has its own default there, and a name it does not know makes it leave out the detector."""
    number = lambda v: int(v) if isinstance(v, float) and v == int(v) else v  # noqa: E731
    out = {name: number(d[key]) for key, name in DETAIL.items() if key in d}
    for key, name in APART.items():
        if key in d:
            out |= {f"ad_use_{name}": True, f"ad_{name}": number(d[key])}
    if d.get("width") or d.get("height"):
        out |= {"ad_use_inpaint_width_height": True, "ad_inpaint_width": int(d.get("width") or d["height"]), "ad_inpaint_height": int(d.get("height") or d["width"])}
    if d.get("sampler") or d.get("scheduler"):
        out |= {"ad_use_sampler": True, "ad_sampler": d.get("sampler", "Use same sampler"), "ad_scheduler": d.get("scheduler", "Use same scheduler")}
    if d.get("whole"):
        out["ad_inpaint_only_masked"] = False
    return out


def upgrade(saved: dict) -> dict:
    """Presets had two detectors at most, with fields of their own."""
    def one(preset: dict) -> dict:
        if not isinstance(preset, dict) or "detectors" in preset or not ({"ad_model", "ad_model2"} & preset.keys()):
            return preset
        found = []
        for n in ("", "2"):
            if preset.get(f"ad_model{n}"):
                size = preset.get("ad_size")
                d = {"model": preset[f"ad_model{n}"], "prompt": preset.get(f"ad_prompt{n}"), "denoising": preset.get(f"ad_denoising{n}"), "confidence": preset.get("ad_confidence"),
                     "padding": preset.get("ad_padding"), "steps": preset.get("ad_steps"), "width": size, "height": size}
                found.append({"id": n or "1", **{k: v for k, v in d.items() if v is not None}})
        return {**{k: v for k, v in preset.items() if not k.startswith("ad_")}, "detectors": found}

    return {**saved, "presets": [one(p) for p in saved["presets"]]} if isinstance(saved.get("presets"), list) else saved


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
            if name := part.get("ad_checkpoint"):
                if not (found := match(name, await names(client, url, "checkpoints"))):
                    raise PluginError(f"Forge has no checkpoint called {name}. Change it in the preset.")
                part["ad_checkpoint"] = found
        if left := len(parts) - await room(client, url, len(parts)):
            args = body["alwayson_scripts"]["ADetailer"]["args"]
            del args[-left:]
            return f"Forge took only {len(parts) - left} of the {len(parts)} detectors. “Max Tabs” in its settings for ADetailer allows up to 8, after a restart of its page."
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


async def room(client: httpx2.AsyncClient, url: str, wanted: int) -> int:
    """How many of these detectors Forge takes. It has as many places as its page has tabs, and leaves out the rest without a word."""
    with suppress(httpx2.HTTPError, ValueError, TypeError, KeyError):
        answer = await client.get(f"{url}/sdapi/v1/script-info")
        places = [len(s["args"]) - 2 for s in answer.json() if s["name"].lower() == "adetailer" and not s["is_img2img"]]
        if places and places[0] > 0:
            return min(wanted, places[0])
    return wanted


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


async def watch(job: Job, url: str, task: str, shown: list[bool]) -> None:
    """Tells how far Forge is, with its preview if it makes one. `shown` is no longer empty once there was one."""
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
                if fine:
                    shown[:] = [True]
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


def asked_for(body: dict, preset: dict) -> dict[str, str | int | float]:
    """The same as far as it is known before Forge has answered."""
    known = {"seed": "Seed", "steps": "Steps", "cfg_scale": "CFG scale", "sampler_name": "Sampler"}
    model = (body.get("override_settings") or {}).get("sd_model_checkpoint")
    out = {**({"Preset": preset["name"]} if preset.get("name") else {}), **({"Model": PureWindowsPath(model.split(" [")[0]).stem} if model else {}), **{name: body[key] for key, name in known.items() if isinstance(body.get(key), (str, int, float)) and body[key] != -1}}
    return {**out, "Size": f"{body['width']} × {body['height']}"} if body.get("width") and body.get("height") else out


def picked(found: dict) -> tuple[list[str], list[int], str | None]:
    """The pictures, the seed of each, and the grid that shows all of them, which Forge puts before them if its settings say so."""
    images = found.get("images") or []
    try:
        info = json.loads(found.get("info") or "{}")
        first, seeds = int(info.get("index_of_first_image") or 0), [int(s) for s in info.get("all_seeds") or []]
    except (ValueError, TypeError):
        return images, [], None
    return (images[first:], seeds, images[0]) if 0 < first < len(images) else (images, seeds, None)


def size_of(body: dict) -> str:
    """The size after hires fix."""
    x, y, w, h = body["hr_resize_x"], body["hr_resize_y"], body["width"], body["height"]
    if not x and not y:
        x, y = w * body["hr_scale"], h * body["hr_scale"]
    return f"{rounded(x or y * w / h)} × {rounded(y or x * h / w)}"


async def run(job: Job) -> Result:
    job.saved = job.saved or prepare(job)
    url, body, preset, task = address(job.settings), copy.deepcopy(job.saved["body"]), job.saved["preset"], f"task(calharness-{uuid.uuid4().hex[:12]})"
    shown: list[bool] = []
    job.tell(data=asked_for(body, preset))  # Kept with what there is of the picture, should it be stopped or fail.
    watcher = asyncio.create_task(watch(job, url, task, shown))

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
    sent, seeds, grid = picked(found)
    images = [base64.b64decode(i.split(",", 1)[-1]) for i in sent]
    if job.stopping.is_set():
        last, images = sent[-1:], images[:-body.get("batch_size", 1)]  # The last one is not finished.
        if not images:
            if last and shown:  # Larger and clearer than the preview.
                job.tell(picture=f"data:image/png;base64,{last[0].split(',', 1)[-1]}")
            raise Stopped()
        note = "Stopped before the rest was made."
    if not images:
        raise PluginError("Forge returned no image.")
    frames = preset.get("frames", 1) > 1
    if frames and len(images) % (count := body["batch_size"]) == 0:
        images = [await asyncio.to_thread(moving, images[i:i + count]) for i in range(0, len(images), count)]
    data = facts(found.get("info"))
    if name := preset.get("name"):
        data = {"Preset": name, **data}
    if frames:
        data["Frames"] = body["batch_size"]
    elif len(images) > 1 and len(seeds) >= len(images):
        data["Seeds"] = ", ".join(map(str, dict.fromkeys(seeds[:len(images)])))
    if "subseed_strength" in body:
        data |= {"Variation": body["subseed_strength"], "Variation seed": body["subseed"]}
    if "distilled_cfg_scale" in body:
        data["Distilled CFG" if preset.get("kind") == "Flux.1" else "Shift"] = body["distilled_cfg_scale"]
    if body.get("enable_hr"):
        data["Hires fix"] = size_of(body)
    if "alwayson_scripts" in body:
        data["ADetailer"] = ", ".join(bare(p["ad_model"]) for p in body["alwayson_scripts"]["ADetailer"]["args"][2:])
    if job.data.get("edited") is True:
        data["Prompt"] = parse(job.block.text)[0]
    sheet = (base64.b64decode(grid.split(",", 1)[-1]), "image/png") if grid and len(images) > 1 and not frames and not job.stopping.is_set() else None
    return Result(note, images=[(image, "image/png") for image in images], data=data, sheet=sheet)


# --- a tool for the model ---------------------------------------------------

WAYS = {"Generate": "generate", "Generate and review": "review", "Show the prompt": "show"}


def _said(wish: Wish, key: str) -> str:
    text = wish.args.get(key)
    return re.sub(r"</?(id|title|positive|negative|ideas|preset|seed)\b", "", text, flags=re.I).strip() if isinstance(text, str) else ""


def _last_preset(wish: Wish) -> str:
    """The one of the last picture in this chat, or else the first."""
    presets, used = wish.settings["presets"], next((e["data"].get("Preset") for e in reversed(wish.made) if e.get("data")), None)
    return next((p["id"] for p in presets if p.get("name") == used), presets[0]["id"] if presets else "")


def ask(wish: Wish) -> Ask | None:
    if not _said(wish, "positive"):
        raise PluginError("positive must be the whole prompt.")
    if wish.settings["direct"] in WAYS:
        return None
    presets = wish.settings["presets"]
    return Ask(f"Make the image “{_said(wish, 'title') or 'Image'}”?", [
        Control("way", "choice", "", [
            {"value": "generate", "label": "Queue it in Forge"},
            {"value": "review", "label": "Queue it, and let the model review it"},
            {"value": "show", "label": "Show me the prompt first", "hint": "With all its buttons. Nothing is generated yet."},
        ], default="generate"),
        *([Control("preset", "choice", "Preset", [{"value": p["id"], "label": p.get("name") or "Preset"} for p in presets], default=_last_preset(wish))] if len(presets) > 1 else []),
    ], details=[_said(wish, "positive")], always=False)


def tool(wish: Wish) -> Reply:
    title, positive, negative = _said(wish, "title")[:100] or "Image", _said(wish, "positive"), _said(wish, "negative")
    if not positive:
        raise PluginError("positive must be the whole prompt.")
    way = WAYS.get(wish.settings["direct"]) or next(iter(wish.answers.get("way") or []), "show")
    preset = next(iter(wish.answers.get("preset") or []), "") or _last_preset(wish)
    seed = next((e["data"]["Seed"] for e in reversed(wish.made) if isinstance((e.get("data") or {}).get("Seed"), int)), None) if wish.args.get("same_seed") is True else None
    block = "\n".join([*([f"<id>{name}</id>"] if (name := _said(wish, "id")[:60]) else []), f"<title>{title}</title>", f"<positive>\n{positive}\n</positive>", *([f"<negative>{negative}</negative>"] if negative else []),
                       *([f"<preset>{preset}</preset>"] if preset else []), *([f"<seed>{seed}</seed>"] if seed is not None else [])])
    if way == "show":
        return Reply("The user sees the prompt with buttons to change it and to start the image. Nothing is generated yet. Do not write the prompt again.", ("forgeui", block))
    data = {"negative": negative, "type": "append", "preset": preset, **({"id": name} if name else {}), **({"seed": seed} if seed is not None else {})}
    return Reply("It is queued. The image appears in the chat by itself when it is finished, " + ("and you are then asked to review it. " if way == "review" else "for the user only. ")
                 + "You cannot see it yet, so do not describe it. Do not write the prompt again. Say in one short sentence what you changed or made.",
                 ("forgeui", block), Start(way, positive, title, title, data))


# --- a preset from a picture ----------------------------------------------

FACT = re.compile(r'\s*([\w /.-]+):\s*("(?:\\.|[^"\\])+"|[^,]*)(?:,|$)')
NUMBERS = {"Steps": "steps", "Variation seed strength": "variation", "CFG scale": "cfg", "Shift": "shift", "Distilled CFG Scale": "shift", "Hires upscale": "hires_scale", "Hires steps": "hires_steps", "Denoising strength": "denoising",
           "Hires CFG Scale": "hires_cfg", "Clip skip": "clip_skip", "Refiner switch at": "refiner_at", "Hires Shift": "hires_shift", "Hires Distilled CFG Scale": "hires_shift"}
FOUND = {"model": "model", "confidence": "confidence", "denoising strength": "denoising", "inpaint padding": "padding", "mask blur": "blur", "steps": "steps", "CFG scale": "cfg", "dilate erode": "grow",
         "x offset": "x", "y offset": "y", "mask only top k": "top", "mask min ratio": "min_ratio", "mask max ratio": "max_ratio"}
TEXTS = {"Sampler": "sampler", "Schedule type": "scheduler", "Model": "checkpoint", "Refiner": "refiner", "Diffusion in Low Bits": "low_bits", "Hires upscaler": "upscaler"}


def settings_in(text: str) -> dict:
    """A preset from the text Forge writes into a picture. Its negative prompt comes along. The positive one belongs to that picture."""
    said = {name.strip(): value.strip().strip('"') for name, value in FACT.findall(text.strip().rsplit("\n", 1)[-1])}
    if "Steps" not in said:
        return {}
    out: dict = {key: said[name] for name, key in TEXTS.items() if said.get(name)}
    if (negative := re.search(r"(?:^|\n)Negative prompt:(.*)\n[^\n]*$", text.strip(), re.S)) and negative[1].strip():
        out["negative"] = negative[1].strip()
    for name, key in NUMBERS.items():
        with suppress(KeyError, ValueError):
            number = float(said[name])
            out[key] = int(number) if number == int(number) else number
    if size := re.fullmatch(r"(\d+)x(\d+)", said.get("Size", "")):
        out["width"], out["height"] = int(size[1]), int(size[2])
    if size := re.fullmatch(r"(\d+)x(\d+)", said.get("Seed resize from", "")):
        out["seed_width"], out["seed_height"] = int(size[1]), int(size[2])
    if size := re.fullmatch(r"(\d+)x(\d+)", said.get("Hires resize", "")):
        out["hires_width"], out["hires_height"] = int(size[1]), int(size[2])
    if modules := [value for name, value in said.items() if re.fullmatch(r"Module \d+", name)]:
        out["modules"] = modules
    if "upscaler" in out or "hires_scale" in out or "hires_width" in out:
        out["hires"] = True
    found = {}
    for name, value in said.items():
        if (m := re.fullmatch(r"ADetailer (.+?)(?: (\d+)(?:st|nd|rd|th))?", name)) and (key := FOUND.get(m[1])):
            with suppress(ValueError):
                found.setdefault(int(m[2] or 1), {})[key] = value if key == "model" else float(value) if "." in value else int(value)
    if parts := [{"id": str(n), **d} for n, d in sorted(found.items()) if "model" in d]:
        out |= {"adetailer": True, "detectors": parts}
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
