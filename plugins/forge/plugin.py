"""Sends image prompts to Forge, through the web API it shares with AUTOMATIC1111's WebUI."""

from __future__ import annotations

import asyncio
import base64
import copy
import difflib
import io
import json
import math
import random
import re
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace as altered
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

import httpx2

from server.asking import Ask, Control
from server.plugins import (
    Action,
    Element,
    Field,
    Job,
    Look,
    Page,
    PageView,
    Panel,
    PluginError,
    Pressed,
    Reading,
    Reply,
    Result,
    Start,
    Stopped,
    View,
    Wish,
    lasting,
)

BUILT_IN = "Built into the checkpoint"
NO_API = "Forge is running without its API. Start it with --api. If that is set in webui-user.bat, start that file and not webui.bat."
PREVIEW_LIMIT = 4_000_000
TAG = re.compile(r"<(positive|negative)\b([^>]*)>(.*?)(?:</\1\s*>|(?=<(?:positive|negative|set)\b)|\Z)", re.I | re.S)
SET = re.compile(r"<set\b[^>]*>(.*?)(?:</set\s*>|(?=<set\b)|\Z)", re.I | re.S)
TYPE = re.compile(r"type\s*=\s*[\"']?\s*(append|prepend|set)", re.I)
PLACE = "{prompt}"
PARAMETER = re.compile(
    r"<parameter(?:\s+name)?\s*=\s*[\"']?(id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set)[\"']?\s*>",
    re.I,
)
SLIPS = re.compile(r"</parameter\s*>|</?(?:function|tool_call)\b[^>]*>", re.I)
LISTS = {  # What the settings offer -> where Forge tells it, and under which name.
    "checkpoints": ("sd-models", "title"),
    "modules": ("sd-modules", "model_name"),
    "samplers": ("samplers", "name"),
    "schedulers": ("schedulers", "label"),
    "upscalers": ("upscalers", "name"),
    "latent": ("latent-upscale-modes", "name"),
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
    text = SET.sub("", tidied(text))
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


# --- several pictures from one prompt ---------------------------------------
# A set only says what differs from the prompt it belongs to, so a long prompt is written once. ui.js works it out in the same way, with the same cases in the tests.

ARTICLE = re.compile(r"^(?:an?|the) +(?=\S)", re.I)
SAYS = (
    "title",
    "positive",
    "negative",
    "add",
    "size",
    "quality",
    "preset",
)  # Texts in a set. The rest are `replace`, `seed` and `count`.
EDIT_SAYS = (
    "title",
    "instruction",
    "add",
    "size",
    "quality",
    "preset",
)  # The same for an edit, which has `pictures` too.


def _place(old: str, new: str, text: str) -> str:
    """Where it stands, as a pattern: a whole word where there is one. What is taken out goes with its comma."""
    pattern = re.escape(old)
    whole = (r"(?<!\w)" if re.match(r"\w", old) else "") + pattern + (r"(?!\w)" if re.search(r"\w\Z", old) else "")
    pattern = whole if re.search(whole, text) else pattern
    return pattern if new or re.match(r"[\s,]", old) else pattern + (r"\s*" if old.endswith(",") else r"(?:\s*,)?\s*")


def changed(text: str, replace: dict[str, str], add: str = "") -> tuple[str, list[str]]:
    """The prompt with other words in it, and which of the old ones it does not have. All at once, so that a new word is never replaced again.
    With an article on both sides, “a blue car” also changes “the blue car” further down."""
    pairs = dict(replace)
    for old, new in replace.items():
        if ARTICLE.match(old) and ARTICLE.match(new):
            pairs.setdefault(ARTICLE.sub("", old), ARTICLE.sub("", new))
    there = {old: new for old, new in pairs.items() if old in text}
    missing = [
        old
        for old in replace
        if old not in there
        and not (ARTICLE.match(old) and ARTICLE.match(replace[old]) and ARTICLE.sub("", old) in there)
    ]
    if there:
        order = sorted(there, key=len, reverse=True)
        text = re.sub(
            "|".join(f"({_place(old, there[old], text)})" for old in order),
            lambda m: there[order[m.lastindex - 1]],
            text,
        )
        if not all(there.values()):
            text = re.sub(r"[\s,]+\Z", "", text)
    if add.strip():
        text = f"{text.strip()} {add.strip()}" if re.search(r"[.!?]\s*\Z", text) else joined(text, add)
    return text, missing


def _named_after(s: dict) -> str:
    """A title for a set that has none: what differs in it."""
    said = [new.strip() or f"without {old.strip()}" for old, new in s.get("replace", {}).items()]
    said += [s[k] for k in ("add", "size", "quality", "preset") if s.get(k) and _plain(s[k]) != "preset"] + (
        [f"seed {s['seed']}"] if "seed" in s else []
    )
    text = ", ".join(said) or ("Own prompt" if s.get("positive") else "As it is")
    return text[:1].upper() + text[1:60].rstrip(" ,")


def runs_of(main: dict, sets: list[dict]) -> list[dict]:
    """Every set as a picture of its own, with all it needs: what it does not say is as in the main prompt."""
    out, titles = [], set()
    for s in sets:
        run = {
            k: s[k] if k in s else main[k]
            for k in ("negative", "size", "quality", "preset", "seed", "count")
            if k in s or k in main
        }
        run |= {k: "" for k in ("size", "quality") if _plain(run.get(k, "")) == "preset"}
        run["positive"], run["missing"] = changed(
            s.get("positive") or main.get("positive", ""), s.get("replace", {}), s.get("add", "")
        )
        name = title = (s.get("title") or _named_after(s))[:60]
        n = 1
        while title.lower() in titles:
            title = f"{name} {(n := n + 1)}"
        titles.add(title.lower())
        out.append({**run, "title": title})
    return out


def edits_of(main: dict, sets: list[dict]) -> list[dict]:
    """The same for edits: words are replaced in the instruction, and a set can have pictures of its own."""

    def named(s: dict) -> str:
        said = " ".join(s.get("instruction", "").split()[:6]).rstrip(".,") or (
            "" if (name := _named_after(s)) == "As it is" else name
        )
        return ", ".join(t for t in (said, *(f"#{p}" for p in s.get("pictures", []))) if t) or "As it is"

    runs = runs_of(
        {**main, "positive": main.get("instruction", "")},
        [{**s, "title": s.get("title") or named(s), "positive": s.get("instruction", "")} for s in sets],
    )
    return [
        {
            **{k: v for k, v in r.items() if k != "positive"},
            "instruction": r["positive"],
            "pictures": s.get("pictures") or main.get("pictures", []),
        }
        for r, s in zip(runs, sets, strict=True)
    ]


# --- types of models --------------------------------------------------------
# They differ in which settings do something and what is usual for them. plugin.json says both, for the settings and for ui.js as well. Forge finds out itself what a checkpoint is.

PRESETS = next(
    s
    for s in json.loads(Path(__file__).with_name("plugin.json").read_text(encoding="utf-8"))["settings"]
    if s["key"] == "presets"
)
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


def chosen(presets: list[dict], *ids: Any) -> dict | None:
    """The first of these ids that is there, or else the first preset."""
    return next((p for id in ids if id for p in presets if p["id"] == id), presets[0] if presets else None)


def offered(settings: dict) -> dict:
    """The settings without the presets that are turned off in this chat: what the model is told about."""
    off = settings.get("presets_off") or []
    return {**settings, "presets": [p for p in settings.get("presets") or [] if p["id"] not in off]}


def usual_of(settings: dict, presets: list[dict]) -> list[dict]:
    """Of these, those to take one from when nobody named one. All of them when each is turned off. ui.js does the same."""
    off = settings.get("presets_off") or []
    return [p for p in presets if p["id"] not in off] or presets


def preset_of(job: Job) -> dict:
    """The one picked at the block, or else the first. An empty text means none. The size and the hires fix picked at the block go over it."""
    presets, asked = job.settings.get("presets") or [], job.data.get("preset")
    preset = (
        {}
        if asked == ""
        else settled(
            chosen(
                [p for p in presets if p["id"] == asked] or usual_of(job.settings, presets),
                job.settings.get("default_preset"),
            )
            or {}
        )
    )
    size = picked_size(job) or shape_of(job, preset)
    return {**preset, **size, **(by_scale(preset, size) if size else {}), **picked_hires(job)}


def picked_size(job: Job) -> dict:
    """ui.js works it out from the lists of sizes, because it shows it as well."""
    size = {k: job.data.get(k) for k in ("width", "height")}
    return (
        size if all(isinstance(v, int) and not isinstance(v, bool) and 64 <= v <= 4096 for v in size.values()) else {}
    )


def shape_of(job: Job, preset: dict) -> dict:
    """The size from words, such as "9:16". The mixer of the terminal sends them, as it does not know the lists of sizes."""
    s, said = job.settings, job.data.get("shape")
    if not isinstance(said, str):
        return {}
    usual = tuple(int(preset.get(k) or s[k]) for k in ("width", "height"))
    size = wished(said, usual, s.get("sizes") or [], preset.get("kind") or "", s.get("megapixels") or MEGAPIXELS)
    return dict(zip(("width", "height"), size, strict=True)) if size else {}


def by_scale(preset: dict, size: dict) -> dict:
    """A fixed size for the hires fix was meant for the size of the preset. For another one it is as many times larger. ui.js does the same."""
    x, y = preset.get("hires_width") or 0, preset.get("hires_height") or 0
    if not (x or y):
        return {}
    w, h = preset.get("width") or size["width"], preset.get("height") or size["height"]
    times = math.sqrt(x * y / (w * h)) if x and y else x / w if x else y / h
    return {"hires_width": 0, "hires_height": 0, "hires_scale": min(4, max(1, math.floor(times * 100 + 0.5) / 100))}


SHAPES = {
    "square": "1:1",
    "portrait": "2:3",
    "landscape": "3:2",
    "vertical": "9:16",
    "widescreen": "16:9",
    "wide": "16:9",
    "ultrawide": "21:9",
    "super ultrawide": "32:9",
}
MEGAPIXELS = 4.2


EXACT = re.compile(r"(\d{2,5})\s*(?:x|×|\*|by)\s*(\d{2,5})(?: ?(?:px|pixels))?")
HR = re.compile(r"(.*?)[\s,+]*(?<![a-z])(?:hr|hi[ -]?res(?: fix)?)", re.I | re.S)


def asks_hr(size: str) -> bool:
    """Whether a size wants the hires fix as well, such as "544x868 HR". "HR" alone is the size of the preset with it. ui.js does the same."""
    return bool(HR.fullmatch(str(size or "").strip(" \"'")))


def without_hr(size: str) -> str:
    return m[1].strip() if (m := HR.fullmatch(str(size or "").strip(" \"'"))) else str(size or "")


def _is_exact(size: str) -> bool:
    return bool(EXACT.fullmatch(_plain(without_hr(size))))


def sizes_for(kind: str, lists: list[dict]) -> dict:
    """The user's list of sizes and qualities for a type of model."""
    return (
        next((v for v in lists if v.get("kind") and v["kind"] == kind), None)
        or next((v for v in lists if not v.get("kind")), None)
        or (lists[0] if lists else {})
    )


def _called(name: str) -> str:
    """A size by its name in the user's list, however the dash is written, and also with the size behind it as the list shows it."""
    return re.sub(
        r"(?<=\S) \d{2,5} ?[x×] ?\d{2,5}$", "", " ".join(re.sub(r"[-–—,\"']", " ", str(name or "").lower()).split())
    )


def _plain(said: str) -> str:
    return " ".join(str(said or "").lower().replace("-", " ").strip(" \"'").split())


def in_quality(
    said: str,
    size: tuple[int, int] | None,
    exact: bool,
    usual: tuple[int, int],
    lists: list[dict],
    kind: str,
    most: float = MEGAPIXELS,
) -> tuple[int, int] | None:
    """The size once the quality counts too. One that was said exactly stays, and so does everything in the quality the sizes are made for. ui.js does the same."""
    if not (text := _plain(said)):
        return size
    of = sizes_for(kind, lists)
    there = [q for q in of.get("qualities") or [] if q.get("label") and q.get("megapixels")]
    if not (quality := next((q for q in there if _plain(q["label"]) == text), None)):
        raise PluginError(
            f"There is no quality “{str(said)[:40]}”. "
            + (
                f"There are: {', '.join(q['label'] for q in there)}."
                if there
                else "The user has none for this type of model, so leave it out."
            )
        )
    if exact or quality.get("base"):
        return size
    w, h = size or usual
    base = (
        next((q["megapixels"] for q in there if q.get("base")), None)
        if any((s.get("width"), s.get("height")) == (w, h) for s in of.get("sizes") or [])
        else None
    )
    by, step = math.sqrt(quality["megapixels"] / (base or w * h / 1e6)), of.get("step") or 64
    w, h = (min(4096, max(64, math.floor(side * by / step + 0.5) * step)) for side in (w, h))
    if w * h > most * 1e6:
        raise PluginError(
            f"In the quality “{quality['label']}” it would have {w} × {h}, more than the {most:g} megapixels of the user's settings. Take a lower one, or tell the user."
        )
    return w, h


def ratio_of(w: int, h: int) -> str:
    """The usual name of a shape. The sizes of models are only close to it."""
    near = min(
        (
            (x, y)
            for a, b in ((1, 1), (5, 4), (4, 3), (3, 2), (16, 9), (2, 1), (21, 9), (32, 9))
            for x, y in ((a, b), (b, a))
        ),
        key=lambda r: abs(math.log(w * r[1] / (h * r[0]))),
    )
    return f"{near[0]}:{near[1]}" if abs(math.log(w * near[1] / (h * near[0]))) < 0.06 else f"{w / h:.2f}:1"


def wished(
    said: str, usual: tuple[int, int], lists: list[dict], kind: str, most: float = MEGAPIXELS
) -> tuple[int, int] | None:
    """The size that is meant: "1280x1280", a name in the user's list, a ratio such as "3:2", or a shape. None is that of the preset. ui.js does the same, because it shows it.

    A shape or ratio takes the size from the user's list for this type of model, and one that is not in it gets the area of the preset."""
    said = without_hr(said)
    text = _plain(said)
    if text in ("", "preset"):
        return None
    if exact := EXACT.fullmatch(text):
        size = tuple(math.floor(int(n) / 8 + 0.5) * 8 for n in exact.groups())
    elif named := next(
        (
            s
            for s in sizes_for(kind, lists).get("sizes") or []
            if s.get("width") and s.get("height") and _called(s.get("label")) == _called(said)
        ),
        None,
    ):
        size = (named["width"], named["height"])
    else:
        w, h = usual
        if (
            text == "square"
            and abs(w - h) <= 0.05 * h
            or text == "portrait"
            and h > 1.05 * w
            or text == "landscape"
            and w > 1.05 * h
        ):
            return None
        sizes = sizes_for(kind, lists)
        there = [s for s in sizes.get("sizes") or [] if s.get("width") and s.get("height")]
        # A name from the list of another model still says its ratio.
        ratio = re.search(
            r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*[:/]\s*(\d{1,2}(?:\.\d+)?)(?![\d.])", SHAPES.get(text, text)
        )
        if not ratio or not (x := float(ratio[1])) or not (y := float(ratio[2])):
            raise PluginError(
                f"size cannot be “{str(said)[:40]}”. It is exact, such as 1280x720, a ratio such as 3:2, or one of: {', '.join(k for k in SHAPES if k != 'wide')}."
                + (
                    f" The user's own sizes: {'; '.join(str(s['label']) for s in there if s.get('label'))}."
                    if there
                    else ""
                )
            )
        if re.search("portrait|vertical", text) and x > y or "landscape" in text and x < y:
            x, y = y, x  # “Portrait 3:2” means 2:3.
        name = lambda s: re.search(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)", str(s.get("label") or ""))  # noqa: E731
        if found := next((s for s in there if (m := name(s)) and float(m[1]) * y == float(m[2]) * x), None):
            size = (found["width"], found["height"])
        else:
            step, area = sizes.get("step") or 64, w * h
            size = tuple(max(64, math.floor(math.sqrt(area * by) / step + 0.5) * step) for by in (x / y, y / x))
    if not all(64 <= n <= 4096 for n in size) or size[0] * size[1] > most * 1e6:
        raise PluginError(
            f"{size[0]} × {size[1]} is not possible. A side can have 64 to 4096 pixels, and the whole at most {most:g} megapixels by the user's settings. Tell the user, and do not make it smaller without asking."
        )
    return size


HIRES = {"hires_scale": (1, 4), "denoising": (0, 1), "hires_steps": (0, 150), "hires_cfg": (1, 30)}  # As in ui.js.


def picked_hires(job: Job) -> dict:
    """ "off", "on" with what the preset has for it, one of the user's own by its id, or what was typed at the block. A scale goes before a fixed size of the preset."""
    if (asked := job.data.get("hires")) in ("on", "off"):
        return {"hires": asked == "on"}
    if isinstance(asked, dict):
        typed = {
            k: min(most, max(least, round(v) if k == "hires_steps" else v))
            for k, (least, most) in HIRES.items()
            if isinstance(v := asked.get(k), int | float) and not isinstance(v, bool) and math.isfinite(v)
        }
        if isinstance(name := asked.get("upscaler"), str) and name.strip():
            typed["upscaler"] = name.strip()[:200]
        return {**typed, "hires": True, **({"hires_width": 0, "hires_height": 0} if "hires_scale" in typed else {})}
    own = next((h for h in job.settings.get("quick_hires") or [] if h["id"] == asked), None)
    return (
        {
            **{k: v for k, v in own.items() if k not in ("id", "name")},
            "hires": True,
            "hires_width": 0,
            "hires_height": 0,
        }
        if own
        else {}
    )


# --- changing a picture that is there -------------------------------------
# An edit model gets the old picture as a reference next to the noise. Why it is asked for like this is in docs/IMAGE-EDIT.md.

# Types of models that can: the setting of Forge that turns it on, and whether all pictures need the size of the result, as Anima lays them on top of the noise. Another type gets its row once it was tried.
EDITS = {"Anima": ("anima_do_reference", True), "Flux.2 Klein": ("klein_do_reference", False)}
SIDE = 16  # Sizes go in these steps.
USUAL, LEAST = (
    1.05,
    0.5,
)  # Megapixels, when nothing else is picked. A large photo would need far more memory, and both models were trained at about 1.
NO_PRESET = f"No preset supports editing. Turn on “Supports edit” in a preset for {' or '.join(EDITS)}, in the settings of Forge."
STITCH, WILD = "imagestitch integrated", "dynamic prompts"
LORA = re.compile(r"<lora:([^:>]+)", re.I)


def is_edit(job: Job) -> bool:
    return job.action.startswith("edit")


def can_edit(preset: dict) -> bool:
    return preset.get("edit") is True and preset.get("kind") in EDITS


def edit_presets(settings: dict) -> list[dict]:
    return [p for p in map(settled, settings.get("presets") or []) if can_edit(p)]


def edit_size(w: int, h: int, megapixels: float | str | None = None) -> tuple[int, int]:
    """The shape of the picture, at about 1.05 megapixels or as the quality says. With "source" it stays as large as it is. ui.js shows the same."""
    by = min(1 if megapixels == "source" else math.sqrt((megapixels or USUAL) / (w * h / 1e6)), 4096 / max(w, h))
    return tuple(min(4096, max(64, math.floor(side * by / SIDE + 0.5) * SIDE)) for side in (w, h))


def opened(data: bytes) -> Any:
    from PIL import Image, ImageOps

    try:
        picture = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        if picture.has_transparency_data:
            picture = picture.convert("RGBA")
            picture = Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture)
        return picture.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise PluginError("This picture could not be read.") from None


def fitted(pictures: list[bytes], size: tuple[int, int], alike: bool) -> list[str]:
    """The first one in the size of the result, where a few pixels at the edge can be cut. If the result has another shape, it keeps its own where the model can take that. The others keep everything: with a plain border if all have to be `alike`, or else in their own shape."""
    from PIL import Image, ImageOps

    out = []
    for n, data in enumerate(pictures):
        picture, at = opened(data), io.BytesIO()
        if n and alike:
            picture = ImageOps.pad(picture, size, Image.Resampling.LANCZOS, color="white")
        else:
            other = n or not alike and abs(math.log(picture.width * size[1] / (picture.height * size[0]))) > 0.05
            picture = ImageOps.fit(
                picture,
                edit_size(*picture.size, min(USUAL, max(LEAST, picture.width * picture.height / 1e6)))
                if other
                else size,
                Image.Resampling.LANCZOS,
            )
        picture.save(at, "PNG")
        out.append(base64.b64encode(at.getvalue()).decode())
    return out


def size_of_edit(job: Job, preset: dict, real: tuple[int, int]) -> tuple[int, int]:
    """That of the picture, unless a size or quality was picked at the block, or named by the model."""
    said = {k: v if isinstance(v := job.data.get(k), str) else "" for k in ("size", "quality")}
    if (picked := picked_size(job)) or said["size"] or said["quality"]:
        size = (
            (picked["width"], picked["height"])
            if picked
            else edit_wish(said["size"], said["quality"], real, job.settings, preset)
        )
        return tuple(max(64, math.floor(n / SIDE + 0.5) * SIDE) for n in size)
    asked = job.data.get("megapixels")
    return edit_size(
        *real,
        asked
        if asked == "source" or isinstance(asked, int | float) and not isinstance(asked, bool) and 0.1 <= asked <= 4.2
        else None,
    )


def edit_wish(size: str, quality: str, real: tuple[int, int], settings: dict, preset: dict) -> tuple[int, int]:
    """What the model asked for, for a picture of this size. ui.js shows the same."""
    kind, lists, most = preset.get("kind") or "", settings.get("sizes") or [], settings.get("megapixels") or MEGAPIXELS
    usual, source = edit_size(*real), _plain(quality) == "source"
    if other := wished(size, usual, lists, kind, most):
        return in_quality("" if source else quality, other, _is_exact(size), usual, lists, kind, most) or other
    if source:
        return edit_size(*real, "source")
    in_quality(quality, None, False, usual, lists, kind, most)  # Says so when there is no such quality.
    return edit_size(
        *real,
        next(
            (
                q["megapixels"]
                for q in sizes_for(kind, lists).get("qualities") or []
                if quality and _plain(q.get("label")) == _plain(quality)
            ),
            None,
        ),
    )


def _sample(body: dict, preset: dict, get: Callable[[str], Any]) -> None:
    """Puts in how it is sampled. What is empty stays out, so that Forge takes its own."""
    for key, name in (("sampler", "sampler_name"), ("scheduler", "scheduler")):
        if get(key).strip():
            body[name] = get(key).strip()
    if "shift" in preset:
        body["distilled_cfg_scale"] = preset["shift"]  # Forge has one number for both.


def edit_body(job: Job) -> tuple[dict, dict]:
    """(request, preset). The pictures are put in when it is sent, so that they are not kept twice. Quality words, hires fix and ADetailer of the preset stay out: they would change what should stay."""
    able, asked = edit_presets(job.settings), job.data.get("preset")
    preset = chosen(
        [p for p in able if p["id"] == asked] or usual_of(job.settings, able), job.settings.get("default_edit")
    )
    if not preset:
        raise PluginError(NO_PRESET)
    if not job.pictures:
        raise PluginError("There is no picture to change.")
    if not job.block.text.strip():
        raise PluginError("Say what to change.")
    width, height = size_of_edit(job, preset, opened(job.pictures[0].data).size)
    get = lambda key: preset.get(key, job.settings.get(key, ""))  # noqa: E731
    body = {
        "prompt": "\n".join(t for t in (job.block.text.strip(), preset.get("edit_suffix", "").strip()) if t),
        "negative_prompt": "",
        "width": width,
        "height": height,
        "steps": int(preset.get("edit_steps", get("steps"))),
        "cfg_scale": preset.get("edit_cfg", get("cfg")),
        "seed": seed_of(job, {}),
        "batch_size": 1,
        "save_images": True,
        "send_images": True,  # Its code can take only one at a time. Several go one after another.
    }
    _sample(body, preset, get)
    if (count := many(job, {}, "count", 16)) > 1:
        body["n_iter"] = count
    # All pictures go through ImageStitch, which forgets them for the next request. One given to img2img can get into pictures that are made later.
    return with_settings({**body}, {**own_settings(preset), "reference_max_side": 0}, preset["kind"]), preset


def with_settings(body: dict, own: dict, editing: str = "") -> dict:
    """Settings for this picture only. What is picked in Forge itself stays as it is. Whether a model takes pictures as a reference is always said, for only the one that edits, whatever is on in Forge."""
    return {
        **body,
        "override_settings": {**own, **{flag: kind == editing for kind, (flag, _) in EDITS.items()}},
        "override_settings_restore_afterwards": True,
    }


async def edit_scripts(client: httpx2.AsyncClient, url: str, body: dict, kind: str) -> dict:
    """What else goes along, once it is sure that this Forge can edit. It would leave out what it does not know without a word, and make some other picture."""

    async def get(what: str) -> Any:
        answer = await client.get(f"{url}/sdapi/v1/{what}")
        if answer.status_code != 200:
            raise PluginError(NO_API if answer.status_code == 404 else f"Forge refused this: {answer.text[:300]}")
        return answer.json()

    scripts, wanted = await get("script-info"), LORA.findall(body["prompt"])
    there = {s["name"].lower() for s in scripts if not s["is_img2img"]}
    if EDITS[kind][0] not in body["override_settings"] or STITCH not in there:
        raise PluginError(
            f"This Forge cannot edit pictures with {kind} yet. Update it, and leave its extension ImageStitch on."
        )
    if wanted:
        known = {str(lora.get(key)).lower() for lora in await get("loras") for key in ("name", "alias")}
        if missing := [name for name in dict.fromkeys(wanted) if name.strip().lower() not in known]:
            raise PluginError(f"Forge has no LoRA called {', '.join(missing)}. Change it in the preset, under Edit.")
    # An instruction can have {…} in it, which is none of theirs.
    return {STITCH: {"args": [True, []]}, **{name: {"args": [False]} for name in there if name.startswith(WILD)}}


def rounded(value: float) -> int:
    """As Forge does it, to steps of 64."""
    return math.floor(value / 64 + 0.5) * 64


def seed_of(job: Job, preset: dict) -> int:
    """The one given at the block, or that of the preset. Otherwise -1: Forge takes another one each time."""
    given = job.data.get("seed")
    return (
        given
        if isinstance(given, int) and not isinstance(given, bool) and 0 <= given < 2**32
        else int(preset.get("seed", -1))
    )


def variation_of(job: Job, preset: dict) -> dict:
    """Noise of a second seed, mixed in. Some merges of Anima give much the same picture for every seed without it."""
    given, seed = job.data.get("variation"), job.data.get("variation_seed")
    ok = isinstance(given, (int, float)) and not isinstance(given, bool) and 0 <= given <= 1
    out = {}
    if (strength := given if ok else preset.get("variation", 0)) > 0:
        out = {
            "subseed_strength": strength,
            "subseed": seed
            if isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed < 2**32
            else int(preset.get("variation_seed", -1)),
        }
    if (w := int(preset.get("seed_width", 0))) and (h := int(preset.get("seed_height", 0))):
        out |= {"seed_resize_from_w": w, "seed_resize_from_h": h}
    return out


def prepare(job: Job) -> dict:
    """The whole request, with its seeds, before Forge gets it. If Forge or CalHarness closes meanwhile, the same picture can still be made.
    The seeds are taken as Forge does it, see get_fixed_seed in its modules/processing.py: by chance, whatever the prompt says."""
    if job.of:
        finish(job)
    body, preset = edit_body(job) if is_edit(job) else (request_body(job), preset_of(job))
    for key in ("seed", "subseed"):
        if body.get(key) == -1:
            body[key] = random.randrange(4294967294)
    if not preset.get("frames"):
        job.many = (body.get("n_iter") or 1) * (body.get("batch_size") or 1)
    return {"body": body, "preset": preset, "task": new_task()}


def finish(job: Job) -> None:
    """The same picture once more, now with a hires fix: that of its preset, also when it is off there, or else the first quick one, or else the usual. Of several made at once, only the one that is meant."""
    facts_, number, presets = job.of["data"], job.of["number"], job.settings["presets"]
    if {"Hires fix", "Instruction", "Frames"} & facts_.keys():
        raise PluginError("This one has a hires fix already, or cannot have one.")
    if not isinstance(facts_.get("Seed"), int):
        raise PluginError("The seed of this picture is not known, so it cannot be made again.")
    data = {k: v for k, v in job.data.items() if k not in ("hires", "count", "batch", "variation_seed")} | {
        "count": 1,
        "batch": 1,
        "variation": 0,
    }
    preset = {}
    if name := facts_.get("Preset"):
        preset = next((p for p in presets if p.get("name") == name), None) or next(
            (p for p in presets if p["id"] == data.get("preset")), None
        )
        if not preset:
            raise PluginError(f"The preset “{name}” is not there any more.")
    data["preset"] = preset.get("id", "")
    seeds = str(facts_.get("Seeds") or "").split(", ")
    data["seed"] = int(seeds[number - 1]) if len(seeds) >= number and seeds[number - 1].isdigit() else facts_["Seed"]
    if "Variation" in facts_:  # Then Forge counts up the second seed in place of the first.
        data |= {
            "seed": facts_["Seed"],
            "variation": facts_["Variation"],
            "variation_seed": facts_["Variation seed"] + number - 1,
        }
    if size := re.fullmatch(r"(\d+) × (\d+)", str(facts_.get("Size"))):
        data |= {"width": int(size[1]), "height": int(size[2])}
    if not preset.get("hires"):
        has_own = any(
            f["key"] in preset for f in PRESETS["fields"] if f.get("group") == "Hires fix" and f["key"] != "hires"
        )
        data["hires"] = "on" if has_own else next((h["id"] for h in job.settings.get("quick_hires") or []), {})
    job.data = data


def new_task() -> str:
    return f"task(calharness-{uuid.uuid4().hex[:12]})"


TAKES = (
    *("width", "height", "steps", "sampler_name", "scheduler", "batch_size", "refiner_checkpoint", "refiner_switch_at"),
    *(
        "enable_hr",
        "hr_scale",
        "hr_resize_x",
        "hr_resize_y",
        "hr_second_pass_steps",
        "hr_upscaler",
        "denoising_strength",
    ),
)  # Of a request, what decides how long it takes.
DETECTOR_TAKES = ("ad_model", "ad_checkpoint", "ad_steps", "ad_inpaint_width", "ad_inpaint_height", "ad_mask_k")


def profile(job: Job) -> tuple[list, int]:
    """Pictures with the same profile take about as long, and how often it is made in one go. Prompts and seeds do not matter, and a CFG scale only when it is 1, which is twice as fast."""
    body = job.saved["body"]
    parts = body.get("alwayson_scripts", {}).get("ADetailer", {}).get("args", [])[2:]
    return [
        body.get("override_settings"),
        {k: body.get(k) for k in TAKES},
        [body.get(k) == 1 for k in ("cfg_scale", "hr_cfg")],
        [{k: p.get(k) for k in DETECTOR_TAKES} for p in parts],
        len(job.pictures),
    ], body.get("n_iter", 1)


def prepare_again(job: Job) -> dict:
    """The same picture as a new request. Forge may still have an old one: it goes on without whoever asked. When this one never got its turn, that is one from before it."""
    old = job.saved.get("old") or []
    old = [old] if isinstance(old, str) else old  # It was only one until 30 Dec 2026.
    return {**job.saved, "task": new_task(), "old": [*old, job.saved.get("task")][-5:]}


def many(job: Job, preset: dict, key: str, most: int) -> int:
    """How many at the block, or in the preset."""
    given = job.data.get(key)
    return (
        min(most, given)
        if isinstance(given, int) and not isinstance(given, bool) and given > 0
        else int(preset.get(key, 1))
    )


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
        "prompt": with_positive(preset.get("positive", s["prefix"]), wrote),
        "negative_prompt": with_negative(get("negative"), told, kind),
        "width": int(get("width")),
        "height": int(get("height")),
        "steps": int(get("steps")),
        "cfg_scale": get("cfg"),
        "seed": seed_of(job, preset),
        "save_images": True,
        "send_images": True,
        **variation_of(job, preset),
    }
    _sample(body, preset, get)
    if preset.get("frames", 1) > 1:
        body["batch_size"] = (int(preset["frames"]) - 1) // 4 * 4 + 1  # Wan has no other number of them.
    elif (size := many(job, preset, "batch", 8)) > 1:
        body["batch_size"] = size  # Each picture has the next seed.
    if preset.get("refiner", "").strip():
        body |= {"refiner_checkpoint": preset["refiner"].strip(), "refiner_switch_at": preset.get("refiner_at", 0.875)}
    if (count := many(job, preset, "count", 16)) > 1:
        body["n_iter"] = count
    if preset.get("hires"):
        body |= {
            "enable_hr": True,
            "hr_scale": preset.get("hires_scale", 2),
            "hr_resize_x": int(preset.get("hires_width", 0)),
            "hr_resize_y": int(preset.get("hires_height", 0)),
            "hr_second_pass_steps": int(preset.get("hires_steps", 0)),
            "denoising_strength": preset.get("denoising", 0.6),
            "hr_upscaler": preset.get("upscaler", "").strip() or "Latent",
            "hr_cfg": preset.get("hires_cfg", body["cfg_scale"]),
            "hr_additional_modules": ["Use same choices"],
        }  # Without the last one, newer versions of Forge fail.
        if (shift := preset.get("hires_shift", preset.get("shift"))) is not None:
            body["hr_distilled_cfg"] = shift
    if preset.get("adetailer") and (
        parts := [detail(d) for d in preset.get("detectors", []) if d.get("model", "").strip() and not d.get("off")]
    ):
        body["alwayson_scripts"] = {
            "ADetailer": {"args": [True, False, *parts]}
        }  # On, do not skip the picture itself, then one for each thing to find.
    return with_settings(body, own_settings(preset))


def own_settings(preset: dict) -> dict:
    """What Forge has as settings, for this one picture."""
    own = {}
    if preset.get("checkpoint", "").strip():
        own["sd_model_checkpoint"] = preset["checkpoint"].strip()
    if modules := preset.get("modules"):
        own["forge_additional_modules"] = [m for m in modules if m != BUILT_IN]
    if skip := preset.get("clip_skip"):
        own["CLIP_stop_at_last_layers"] = int(skip)
    if low := preset.get("low_bits"):
        own["forge_unet_storage_dtype"] = low
    return own


DETAIL = {
    "model": "ad_model",
    "classes": "ad_model_classes",
    "prompt": "ad_prompt",
    "negative": "ad_negative_prompt",
    "confidence": "ad_confidence",
    "min_ratio": "ad_mask_min_ratio",
    "max_ratio": "ad_mask_max_ratio",
    "top": "ad_mask_k",
    "by": "ad_mask_filter_method",
    "denoising": "ad_denoising_strength",
    "blur": "ad_mask_blur",
    "padding": "ad_inpaint_only_masked_padding",
    "x": "ad_x_offset",
    "y": "ad_y_offset",
    "grow": "ad_dilate_erode",
    "merge": "ad_mask_merge_invert",
    "restore": "ad_restore_face",
}
APART = {
    "steps": "steps",
    "cfg": "cfg_scale",
    "noise": "noise_multiplier",
    "checkpoint": "checkpoint",
}  # These have a switch in ADetailer.


def detail(d: dict) -> dict:
    """What ADetailer finds and paints again. What is not here has its own default there, and a name it does not know makes it leave out the detector."""
    number = lambda v: int(v) if isinstance(v, float) and v == int(v) else v  # noqa: E731
    out = {name: number(d[key]) for key, name in DETAIL.items() if key in d}
    for key, name in APART.items():
        if key in d:
            out |= {f"ad_use_{name}": True, f"ad_{name}": number(d[key])}
    if d.get("width") or d.get("height"):
        out |= {
            "ad_use_inpaint_width_height": True,
            "ad_inpaint_width": int(d.get("width") or d["height"]),
            "ad_inpaint_height": int(d.get("height") or d["width"]),
        }
    if d.get("sampler") or d.get("scheduler"):
        out |= {
            "ad_use_sampler": True,
            "ad_sampler": d.get("sampler", "Use same sampler"),
            "ad_scheduler": d.get("scheduler", "Use same scheduler"),
        }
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
                d = {
                    "model": preset[f"ad_model{n}"],
                    "prompt": preset.get(f"ad_prompt{n}"),
                    "denoising": preset.get(f"ad_denoising{n}"),
                    "confidence": preset.get("ad_confidence"),
                    "padding": preset.get("ad_padding"),
                    "steps": preset.get("ad_steps"),
                    "width": size,
                    "height": size,
                }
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
    if flags := [flag for flag, _ in EDITS.values() if flag in own]:
        known: dict = {}
        with suppress(httpx2.HTTPError, ValueError):
            known = (await client.get(f"{url}/sdapi/v1/options")).json()
        for flag in flags:
            if flag not in known:
                del own[flag]  # An older Forge refuses what it does not know.
    for given, key in ((own, "sd_model_checkpoint"), (body, "refiner_checkpoint")):
        if name := given.get(key):
            if not (found := match(name, await names(client, url, "checkpoints"))):
                raise PluginError(f"Forge has no checkpoint called {name}. Change it in the preset.")
            given[key] = found
    if wanted := own.get("forge_additional_modules"):
        try:
            there = await names(client, url, "modules")
        except PluginError:
            raise PluginError(
                "This Forge cannot be told which VAE and text encoder to use. Take them out of the preset."
            ) from None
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
            found = {
                "checkpoints": await names(client, url, "checkpoints")
            }  # First alone: without the API, none of the others is there.
            rest = [k for k in LISTS if k != "checkpoints"]
            for key, got in zip(
                rest, await asyncio.gather(*(names(client, url, k) for k in rest), return_exceptions=True), strict=True
            ):
                found[key] = got if isinstance(got, list) else []
            found["detectors"] = await detectors(client, url)
    except (httpx2.HTTPError, httpx2.InvalidURL):
        raise PluginError(
            f"Forge is not answering at {url}, so its models cannot be listed. Names can still be typed."
        ) from None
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


def later(url: str, task: str) -> None:
    _dropping.add(one := asyncio.create_task(drop(url, task)))
    one.add_done_callback(_dropping.discard)


async def watch(job: Job, url: str, task: str, shown: list[bool]) -> None:
    """Tells how far Forge is, with its preview if it makes one. `shown` is no longer empty once there was one."""
    seen = -1
    async with client_for(10) as client:
        while True:
            await asyncio.sleep(1)
            with suppress(httpx2.HTTPError, ValueError):
                answer = await client.post(
                    f"{url}/internal/progress", json={"id_task": task, "id_live_preview": seen, "live_preview": True}
                )
                if answer.status_code != 200:
                    return  # Another version of Forge. The picture comes all the same.
                now = answer.json()
                if not now.get("active"):
                    if now.get("queued"):  # Somebody else's picture is before it.
                        job.tell(note="Waiting for Forge", queued=True)
                    continue
                picture, left = now.get("live_preview"), now.get("eta")
                seen = now.get("id_live_preview") if isinstance(now.get("id_live_preview"), int) else seen
                fine = isinstance(picture, str) and picture.startswith("data:image/") and len(picture) < PREVIEW_LIMIT
                if fine:
                    shown[:] = [True]
                job.tell(
                    share=now.get("progress"),
                    picture=picture if fine else None,
                    note=f"about {math.ceil(left)} s left" if isinstance(left, (int, float)) and left >= 1 else "",
                )


def facts(info: str | None) -> dict[str, str | int | float]:
    """What Forge really used. It sends this as JSON inside its JSON."""
    try:
        used = json.loads(info or "{}")
    except ValueError:
        return {}
    known = {
        "sd_model_name": "Model",
        "seed": "Seed",
        "steps": "Steps",
        "cfg_scale": "CFG scale",
        "sampler_name": "Sampler",
    }
    out = {name: used[key] for key, name in known.items() if isinstance(used.get(key), (str, int, float))}
    return {**out, "Size": f"{used['width']} × {used['height']}"} if used.get("width") and used.get("height") else out


def shown_name(preset: dict) -> str:
    """What the user wants to see in place of the name of the checkpoint. Without a checkpoint Forge may use any."""
    return preset.get("shown", "").strip() if preset.get("checkpoint", "").strip() else ""


def asked_for(body: dict, preset: dict) -> dict[str, str | int | float]:
    """The same as far as it is known before Forge has answered."""
    known = {"seed": "Seed", "steps": "Steps", "cfg_scale": "CFG scale", "sampler_name": "Sampler"}
    model = (body.get("override_settings") or {}).get("sd_model_checkpoint")
    out = {
        **({"Preset": preset["name"]} if preset.get("name") else {}),
        **({"Model": shown_name(preset) or PureWindowsPath(model.split(" [")[0]).stem} if model else {}),
        **{
            name: body[key]
            for key, name in known.items()
            if isinstance(body.get(key), (str, int, float)) and body[key] != -1
        },
    }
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
    url, body, preset, task = (
        address(job.settings),
        copy.deepcopy(job.saved["body"]),
        job.saved["preset"],
        job.saved.get("task") or new_task(),
    )
    old = job.saved.get("old") or []
    for one in [old] if isinstance(old, str) else old:
        later(url, one)  # So that it is not made twice.
    shown: list[bool] = []
    job.tell(data=asked_for(body, preset))  # Kept with what there is of the picture, should it be stopped or fail.
    watcher = asyncio.create_task(watch(job, url, task, shown))

    async def make() -> tuple[str, httpx2.Response]:
        # Forge works through waiting requests one after another, so this can take as long as its queue.
        async with client_for(None) as client:
            note, more = await settle(client, url, body), {}
            if is_edit(job):
                more = {"alwayson_scripts": await edit_scripts(client, url, body, preset["kind"])}
                more["alwayson_scripts"][STITCH]["args"][1] = await asyncio.to_thread(
                    fitted, [p.data for p in job.pictures], (body["width"], body["height"]), EDITS[preset["kind"]][1]
                )
            return note, await client.post(f"{url}/sdapi/v1/txt2img", json={**body, **more, "force_task_id": task})

    made, stop = asyncio.create_task(make()), asyncio.create_task(job.stopping.wait())
    try:
        await asyncio.wait({made, stop}, return_when=asyncio.FIRST_COMPLETED)
        if not made.done():
            async with client_for(10) as client:
                if await interrupt(client, url, task) == "stopped":
                    await asyncio.wait({made}, timeout=30)  # It still hands over what it has.
            if not made.done():
                later(url, task)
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
        if job.stopping.is_set():
            raise Stopped()  # Stopped before the first step, Forge trips over the picture that is not there.
        if "Sizes of tensors must match" in answer.text:
            raise PluginError(
                "Forge could not lay the pictures on top of each other, as they had different sizes there. Set “Maximum Side Length for Reference Images” to 0 in its settings, under Stable Diffusion."
            )
        raise PluginError(f"Forge refused this: {answer.text[:300]}")
    found = answer.json()
    sent, seeds, grid = picked(found)
    images = [base64.b64decode(i.split(",", 1)[-1]) for i in sent]
    if job.stopping.is_set():
        last, images = sent[-1:], images[: -body.get("batch_size", 1)]  # The last one is not finished.
        if not images:
            if last and shown:  # Larger and clearer than the preview.
                job.tell(picture=f"data:image/png;base64,{last[0].split(',', 1)[-1]}")
            raise Stopped()
        note = "Stopped before the rest was made."
    if not images:
        raise PluginError("Forge returned no image.")
    frames = preset.get("frames", 1) > 1
    if frames and len(images) % (count := body["batch_size"]) == 0:
        images = [await asyncio.to_thread(moving, images[i : i + count]) for i in range(0, len(images), count)]
    data = facts(found.get("info"))
    if shown := shown_name(preset):
        data["Model"] = shown
    if name := preset.get("name"):
        data = {"Preset": name, **data}
    if frames:
        data["Frames"] = body["batch_size"]
    elif len(images) > 1 and len(seeds) >= len(images):
        data["Seeds"] = ", ".join(map(str, dict.fromkeys(seeds[: len(images)])))
    if "subseed_strength" in body:
        data |= {"Variation": body["subseed_strength"], "Variation seed": body["subseed"]}
    if "distilled_cfg_scale" in body:
        data["Distilled CFG" if preset.get("kind") == "Flux.1" else "Shift"] = body["distilled_cfg_scale"]
    if body.get("enable_hr"):
        data["Hires fix"] = size_of(body)
    if "alwayson_scripts" in body:
        data["ADetailer"] = ", ".join(bare(p["ad_model"]) for p in body["alwayson_scripts"]["ADetailer"]["args"][2:])
    if is_edit(job):
        data["Instruction"] = job.block.text.strip()
    elif job.data.get("edited") is True:
        data["Prompt"] = parse(job.block.text)[0]
    sheet = (
        (base64.b64decode(grid.split(",", 1)[-1]), "image/png")
        if grid and len(images) > 1 and not frames and not job.stopping.is_set()
        else None
    )
    return Result(note, images=[(image, "image/png") for image in images], data=data, sheet=sheet)


# --- a tool for the model ---------------------------------------------------

WAYS = {"Generate": "generate", "Generate and review": "review", "Show the prompt": "show"}


def _said(wish: Wish, key: str) -> str:
    text = wish.args.get(key)
    return (
        re.sub(
            r"</?(id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit)\b", "", text, flags=re.I
        ).strip()
        if isinstance(text, str)
        else ""
    )


def _last_preset(wish: Wish) -> str:
    """The user's default, or that of the last picture in this chat, or else the first. Of several that were made together, the first counts, as the others can be tries with another preset."""
    presets, last = wish.settings["presets"], next((e for e in reversed(wish.made) if e.get("data")), None)
    if last and last.get("press"):
        last = next(e for e in wish.made if e.get("data") and (e.get("press") or {}).get("id") == last["press"]["id"])
    used = last["data"].get("Preset") if last else None
    return (
        chosen(
            usual_of(wish.settings, presets),
            wish.settings.get("default_preset"),
            next((p["id"] for p in presets if p.get("name") == used), None),
        )
        or {"id": ""}
    )["id"]


ASKED = "The user is asked whether to start it at once or to see the prompt first."  # Also in plugin.json.
AT_ONCE = {  # What happens instead, by the setting “When the model wants to make or edit an image”.
    "Generate": "It starts at once. The user chose in the settings not to be asked, so do not ask them either.",
    "Generate and review": "It starts at once, and you are asked to review the finished image. The user chose in the settings not to be asked first, so do not ask them either.",
    "Show the prompt": "The user chose in the settings to see the prompt first, with a button to start it. So nothing is made by the call itself.",
}
STARTS = "\n\n## Making images yourself\n\nThe user chose in the settings that `generate_image` and `edit_image` start at once, without asking them. So when they want images and you have these tools, call them: one call for each prompt, with `sets` for several images from it. Do not ask first, and do not show the prompts in blocks before. Write blocks when they want prompts or ideas."
NEW = (
    "Make a new image with the user's image generator. Use this in place of a forgeui block when the user asked you to generate, make or show an image. Also for another version of one that is there, such as “Try again” or “The same, at night from above”: "
    "take its prompt with `from`, and say in `replace` what changes. When a picture that is there should stay as it is but for one thing, use edit_image. "
    f"{ASKED} For several images from one prompt, use `sets` in one call. Write a forgeui block instead when they want a prompt or ideas to choose from."
)

SETS = """

## Several images from one prompt

The long prompt is written once at most, and never again to change a few words. What differs stands in sets, one for each image the user wants, no more and no fewer. For every combination, such as two subjects in two sizes, write all four.
- With `generate_image` that is always one call. An image is there already and the user wants it again with a change, or more tries of it: `from` with its id, and no `positive`. This also holds when you give `sets`.
- A set only says what differs. {{}} is the main prompt unchanged: only when the user wants that one too. What differs never stands at the top as well: with one size for some and the normal one for others, the size stands in those sets and not at the top.
- `replace` takes short pieces copied exactly from the prompt, only the words that change: {{"blue racing car": "red motorbike"}}. When that makes other words untrue, replace those too, such as early morning and sunlight when it becomes night. “Without” something means "" in its place: {{"film grain": ""}}. Never “no film grain”, since the image model draws what it reads.{kinds}
Examples:
- “The cat and a brown dog, each as it is and in 1:1”: {{"positive": "…", "sets": [{{}}, {{"replace": {{"a white cat": "a brown dog"}}}}, {{"size": "1:1"}}, {{"replace": {{"a white cat": "a brown dog"}}, "size": "1:1"}}]}}
- “Again with a hat, and once in winter”: {{"from": "#forge:cat-garden-1.1", "sets": [{{"replace": {{"a white cat": "a white cat with a straw hat"}}}}, {{"replace": {{"summer garden": "snowy garden"}}}}]}}{example}
In a forgeui block each set is a line of its own after the prompt, such as `<set>{{"title": "Brown dog", "replace": {{"a white cat": "a brown dog"}}}}</set>`."""
SETS_KINDS = "\n- Another type of model needs its own wording: that set has the `preset` and a whole `positive` of its own, and no `replace`."
SETS_KIND = '\n- “That one with the preset {name} too”: {{"from": "#forge:cat-garden-1.1", "sets": [{{"preset": "{name}", "positive": "the whole scene again, worded for that model"}}]}}'

EDITING = """

## Changing a picture that is there

The image generator can also edit. It takes a picture of this chat and changes only what an instruction says. You find the id of each picture before it, such as #forge:red-car-1.1 for one it made, or #img:2 for one the user attached.

A picture that was made here appears for the user when it is finished. When the user goes on, they mean **the one that was made last**, not the one it was made from: after “give her a scarf”, “now make her jumper blue” is about the picture with the scarf. Give `edit_image` ["latest"] for it, or ["ask"] when you are not sure which picture is meant. If that one is still being made, you can have it all the same: call `wait_for_picture` with the id it was queued as, then edit it by the id you get. You do not see it by itself. Look at it with `view_picture` when the instruction needs something you do not know, such as what she wears now. For a block, get its id with `last_pictures`.

First decide what the user wants:
- Something in a picture that is there should be different, and the rest should stay: “make the car blue”, “take off her hat”, “put snow on the roof”. Edit that picture. Call `edit_image` if you have it, or else write this block, which the user starts with a button:

```forgeedit
<title>Blue car</title>
<picture>#forge:red-car-1.1</picture>
<edit>
Change the car's red paint to deep metallic blue.
Keep the car model, wheels, background, lighting and camera angle unchanged. Let the reflections match the new paint.
</edit>
```

- A new picture, another scene, or “try again”: that is a new image, made as above from its prompt.
- Only the wording of a prompt: change the prompt."""

EDIT_SETS = """

**Several edits at once**: one call of `edit_image` with `sets`, one for each picture that should come out. Each starts from the picture as it is now, not from what another set makes. A set only says what differs from the top:
- “The car in red, green and black”: the instruction at the top for red, and {"sets": [{"title": "Red"}, {"title": "Green", "replace": {"deep red": "dark green"}}, {"title": "Black", "replace": {"deep red": "glossy black"}}]}
- “Put snow on both”: {"sets": [{"pictures": ["#img:1"]}, {"pictures": ["#forge:red-car-1.1"]}]}, with one instruction at the top that is true for all of them.
- Changes that have nothing in common: a whole `instruction` in each set.
Two changes that should be in the same picture are one instruction, not two sets. In a forgeedit block each set is a line of its own at the end, such as `<set>{"title": "Green", "replace": {"deep red": "dark green"}}</set>`."""

EDIT_HOW = """

How to write the instruction:
- Plain English sentences, not tags. No quality words, no weights such as (blue:1.2), no `<lora:…>`, nothing to keep out. The user's preset adds what the model needs, and the prompt of the picture is not needed.
- First what changes, with its exact place and its new colour, material or shape: “Change the car's red paint to deep metallic blue”, not “make it blue”. Say “replace … with …” for a swap, and “remove … and fill the place with …” to take something away.
- Then one sentence with what has to stay. Name what you see near the change: “Keep her face, hair, pose, the background and the light unchanged”.
- Change only what was asked. One change at a time, or two that belong together. For more, do one edit after another, each on the last result.
- Never promise that a face or a detail stays exactly the same.

What each model is good at:
{models}

When an edit is not right, look at what went wrong. Go back to the picture before it with a clearer instruction and `older: true`, and do not edit the failed one again. The same instruction can also work with another seed, so you can suggest to start it once more."""

EDIT_STYLE = {
    "Anima": "for drawn and realistic pictures alike, as its checkpoint goes. Good with people and characters: faces, expressions, hair, clothes, accessories, anatomy and adult content. Large changes of pose or scene are less sure, so go in small steps. Give it one picture.",
    "Flux.2 Klein": "good with photos and drawings alike. Colours, materials, clothes, objects, backgrounds, light and poses work. It can put up to four pictures together: name them all in order, and say in the instruction what each is for, "
    "such as “Using image 1 as the scene, replace the person on the right with the person from image 2. Match the light and perspective of image 1”.",
}

SIZES = """

## Size and quality

Without a size, an image gets that of the preset{sizes}. Without a quality it is made in {usual}. So leave both out, unless you want something specific:
- A size when the user asks for one, or when the picture clearly needs another shape than the preset has. Best by a name from the user's list, as a ratio such as 16:9 or as a shape such as portrait. Each takes the right size for the model.{names} An exact one such as 1280x720 is taken as it is.
- HR behind a size, such as `3:2 HR`, or alone, when the user asks for the hires fix: a second pass that makes the picture larger.
- A quality when the user wants a quick try, or more detail: {qualities}. It makes the size smaller or larger and keeps its shape.

In a block they are lines of their own after the title, `<size>16:9</size>` and `<quality>{example}</quality>`. Keep them in later versions of that scene."""
RECOMMENDED = """

## Recommended sizes

The user recommends these sizes, by preset:
{presets}

For a prompt with one of these presets, choose the size from its list whose shape suits the picture best, also when nobody asked for a size. Give it exactly as it stands there, such as `<size>{example}</size>`. HR belongs to it: it turns on the hires fix, a second pass that makes the picture larger. A size or shape the user asks for goes first."""
EDIT_SIZES = "\nAn edit keeps the shape of its picture and makes about 1 megapixel. A forgeedit block takes both lines too, and the quality Source keeps the picture as large as it is. Give an edit a size only when the picture itself should get another shape."

CHOOSING = """

## Which preset

The user has these presets. Each sets the image model, the size with its ratio, and more:
{presets}

You can choose one for a prompt with a line of its own in the block, after the title: `<preset>{example}</preset>`, with the name exactly as above. In an ImagePrompt it comes after the id. The user sees it picked and can still take another one.
- Choose one when the user names it or asks for a style that it is clearly for, and write the prompt the way it wants.
- Otherwise leave it out. Then it is {usual}.
- Keep the one you chose in later versions of the same scene, until the user wants another."""

EDIT_CHOICE = "\n- A forgeedit block takes `<preset>` too. These can edit: {names}."

WORDING = """

## Words for each model

The user's presets are for different models, and each wants another kind of prompt:
{models}

Write for the preset that will be used: the one the user names, else {first}. When you choose another one, write for that. When you cannot tell which one the user wants, ask."""

TAGGED = "comma-separated tags or short phrases, as its checkpoint wants. Illustrious and similar ones want booru tags. First how many and who, then looks, clothes, expression and pose, framing, place, light, and the medium."
STYLE = {
    "SDXL": TAGGED,
    "Anima": "for drawn and photographic images alike, as its checkpoint goes. Tags for the subject, looks and medium, and then sentences for actions, composition and where things are. For a photo, write like a photographer and leave out anime words. For a drawing, leave out camera words.",
    "Flux.2 Klein": "Flowing sentences, as if you describe a photo or a painting to somebody. Never a list of tags, quality words or weights. Who or what it is and how it looks, then the surroundings, composition and camera, light and colours, "
    "the medium such as a photo or an oil painting, and the details that matter. Leave the negative prompt out: it does nothing here.",
}
OTHERS = "comma-separated tags or short sentences, in the user's way of writing prompts."


GUIDES = """

## The user's guides for their presets

The user wrote down how to write prompts for these presets. Follow this where it differs from what stands above:
{guides}"""
MORE = "\n\nWhere it says “full guide”, there is much more, such as tags, styles and examples. It is not shown here. Read it with `read_preset_guide` when the short text does not tell you enough for what the user wants."
PART = 8000  # Letters of a full guide at a time, so that it also fits a small context.


DETAILS = "\n\n## More about prompts\n\n`read_image_guide` has more on these, with examples. Read a chapter when you are not sure how to write for a model, when a request is complicated, or when the last image missed what the user wanted:\n{chapters}"


def _chapters() -> dict[str, tuple[str, set[str], str]]:
    """guide.md: each chapter with what is in it and the models it is for. It begins with a line such as <!-- anima | what is in it | Anima -->."""
    found = re.split(
        r"^<!-- (.+?) -->\n", Path(__file__).with_name("guide.md").read_text(encoding="utf-8"), flags=re.M
    )[1:]
    out = {}
    for head, text in zip(found[::2], found[1::2], strict=True):
        name, about, *kinds = (p.strip() for p in head.split("|"))
        out[name] = (about, {k.strip() for k in kinds[0].split(",")} if kinds else set(), text.strip())
    return out


CHAPTERS = _chapters()


def _useful(settings: dict) -> dict[str, tuple[str, str]]:
    """The chapters for the user's own models. All models count when the type of one is not known."""
    settings = offered(settings)
    presets, able = list(map(settled, settings.get("presets") or [])), {p["kind"] for p in edit_presets(settings)}
    kinds = {p.get("kind") for p in presets}
    if not presets or not all(kinds):
        kinds |= {k for _, of, _ in CHAPTERS.values() for k in of if not k.endswith("edit")}
    has = {*kinds, *(["edit"] if able else []), *(f"{k} edit" for k in able)}
    return {name: (about, text) for name, (about, of, text) in CHAPTERS.items() if not of or of & has}


def _image_guide(wish: Wish) -> Reply:
    there, name = _useful(wish.settings), _said(wish, "chapter").lower()
    if name not in there:
        raise PluginError(f"There is no chapter “{name[:80]}”. There are: {', '.join(there)}.")
    return Reply(there[name][1])


def _text_of(preset: dict, key: str) -> str:
    return str(preset.get(key) or "").strip()


def _guides(presets: list[dict]) -> str:
    """The short ones in full, and that there is a longer one."""
    lines = [
        f"- “{p.get('name')}”: "
        + (" ".join(_text_of(p, "guide").split()) or "no short text.")
        + (" (full guide)" if _text_of(p, "manual") else "")
        for p in presets
        if _text_of(p, "guide") or _text_of(p, "manual")
    ]
    return (
        GUIDES.format(guides="\n".join(lines)) + (MORE if any(_text_of(p, "manual") for p in presets) else "")
        if lines
        else ""
    )


def _parts(text: str) -> list[str]:
    """Cut between paragraphs, or else between lines, or else anywhere."""
    out = []
    while len(text) > PART:
        at = next((i for cut in ("\n\n", "\n", " ") if (i := text.rfind(cut, PART // 2, PART)) > 0), PART)
        out.append(text[:at].strip())
        text = text[at:].strip()
    return [*out, text]


def _found(text: str, words: list[str]) -> str:
    """The paragraphs with all these words, each below its heading."""
    out, heading, told = [], "", ""
    for piece in re.split(r"\n\s*\n", text):
        if title := re.match(r"#{1,6} .+", piece.strip()):
            heading = title[0]
        if all(w in f"{heading}\n{piece}".lower() for w in words):
            if heading and heading != told and not piece.strip().startswith(heading):
                out.append(heading)
            told = heading
            out.append(piece.strip())
    return "\n\n".join(out)


def _guide(wish: Wish) -> Reply:
    having = [p for p in offered(wish.settings)["presets"] if _text_of(p, "manual")]
    if not having:
        raise PluginError("No preset has a full guide.")
    id = _named_preset(wish, having)
    if not id and len(having) > 1:
        raise PluginError(f"Say in preset whose guide you want. There are: {', '.join(p['name'] for p in having)}.")
    preset = next((p for p in having if p["id"] == id), having[0])
    text, words = _text_of(preset, "manual"), _said(wish, "find").lower().split()
    if words:
        if not (text := _found(text, words)):
            return Reply(
                f"Nothing in the guide for {preset['name']} has “{' '.join(words)[:80]}”. Try one other word, or read it without find."
            )
    parts, given = _parts(text), wish.args.get("part")
    n = min(max(given if type(given) is int else 1, 1), len(parts))
    more = (
        f"\n\n[Part {n} of {len(parts)}. "
        + (f"Go on with part {n + 1} if you still need it.]" if n < len(parts) else "This is the end.]")
        if len(parts) > 1
        else ""
    )
    return Reply(f"The user's guide for {preset['name']}:\n\n{parts[n - 1]}{more}")


def _listed(presets: list[dict], about: dict[str, str], other: str = "") -> str:
    kinds = dict.fromkeys(p.get("kind", "") for p in presets)
    named = lambda kind: ", ".join(f"“{p['name']}”" for p in presets if p.get("kind", "") == kind and p.get("name"))  # noqa: E731
    return "\n".join(f"- {named(kind)}{f' ({kind})' if kind else ''}: {about.get(kind, other)}" for kind in kinds)


def _size_in(preset: dict, settings: dict) -> str:
    w, h = int(preset.get("width") or settings["width"]), int(preset.get("height") or settings["height"])
    return f"{w} × {h}, {ratio_of(w, h)}"


def _recommended(preset: dict) -> str:
    """The sizes the user wrote down for the model, as they are given in `size`."""
    return ", ".join(preset.get("recommended") or [])


def _qualities(presets: list[dict], settings: dict) -> list[str]:
    """Their names, over all types of models these presets are for."""
    return list(
        dict.fromkeys(
            q["label"]
            for p in presets
            for q in sizes_for(p.get("kind") or "", settings.get("sizes") or []).get("qualities") or []
            if q.get("label") and q.get("megapixels")
        )
    )


def _size_names(presets: list[dict], settings: dict) -> str:
    return "; ".join(
        dict.fromkeys(
            str(s["label"])
            for p in presets or [{}]
            for s in sizes_for(p.get("kind") or "", settings.get("sizes") or []).get("sizes") or []
            if s.get("label") and s.get("width") and s.get("height")
        )
    )


def _usual_quality(presets: list[dict], settings: dict) -> str:
    base = next(
        (
            q["label"]
            for p in presets or [{}]
            for q in sizes_for(p.get("kind") or "", settings.get("sizes") or []).get("qualities") or []
            if q.get("base") and q.get("label")
        ),
        "",
    )
    return f"“{base}”" if base else "exactly that size"


def told(prompt: str, settings: dict) -> str:
    """The guide for editing once a preset can, and how to write for each model once one wants it in another way."""
    settings = offered(settings)
    presets, able = list(map(settled, settings.get("presets") or [])), edit_presets(settings)
    full, chapters = settings.get("details") == "Full", _useful(settings)
    named = [p for p in presets if str(p.get("name") or "").strip()]
    if len(named) > 1:
        usual = next((p for p in named if p["id"] == settings.get("default_preset")), None)
        prompt += CHOOSING.format(
            presets="\n".join(
                f"- {p['name']} [{_size_in(p, settings)}]"
                + (f": {about}" if (about := " ".join(_text_of(p, "about").split())) else "")
                for p in named
            ),
            example=named[-1]["name"],
            usual=f"“{usual['name']}”, the user's default" if usual else "the one the user picked last",
        )
        if editing := [p for p in able if p in named]:
            prompt += EDIT_CHOICE.format(names=", ".join(f"“{p['name']}”" for p in editing))
    if labels := _qualities(presets or [{}], settings):
        prompt += SIZES.format(
            names=f" The list: {names}." if (names := _size_names(presets, settings)) else "",
            sizes=", as it stands behind each name"
            if len(named) > 1
            else f", {_size_in(next(iter(presets), {}), settings)}",
            usual=_usual_quality(presets, settings),
            qualities=", ".join(labels),
            example=labels[-1],
        ) + (EDIT_SIZES if able else "")
    if having := [p for p in named if _recommended(p)]:
        prompt += RECOMMENDED.format(
            presets="\n".join(f"- {p['name']}: {_recommended(p)}" for p in having), example=having[0]["recommended"][0]
        )
    if any(p.get("kind") in STYLE for p in presets):
        prompt += WORDING.format(
            models=_listed(presets, dict.fromkeys(STYLE, "see its chapter below.") if full else STYLE, OTHERS),
            first=f"“{chosen(presets, settings['default_preset'])['name']}”"
            if chosen(presets, settings["default_preset"]) in presets and settings["default_preset"]
            else f"that of the last picture in this chat, else “{presets[0].get('name')}”",
        )
    other = next((p["name"] for p in named if not _alike(p.get("kind"), named[0].get("kind"))), "")
    prompt += SETS.format(kinds=SETS_KINDS if other else "", example=SETS_KIND.format(name=other) if other else "")
    if able:
        prompt += EDITING + EDIT_SETS + ("" if full else EDIT_HOW.format(models=_listed(able, EDIT_STYLE)))
    if settings.get("direct") in ("Generate", "Generate and review"):
        prompt += STARTS
    prompt += (
        "".join(f"\n\n{text}" for _, text in chapters.values())
        if full
        else DETAILS.format(chapters="\n".join(f"- {name}: {about}" for name, (about, _) in chapters.items()))
    )
    return prompt + _guides(presets)


def tools(given: list[dict], settings: dict) -> list[dict]:
    settings = offered(settings)
    presets, able = list(map(settled, settings.get("presets") or [])), edit_presets(settings)
    out = []
    for t in given:
        if t["name"] == "read_image_guide":
            if settings.get("details") != "Full":  # Then it is all there already.
                t["parameters"]["properties"]["chapter"]["enum"] = list(_useful(settings))
                out.append(t)
            continue
        if t["name"] == "read_preset_guide":
            if having := [p["name"] for p in presets if _text_of(p, "manual")]:
                t["parameters"]["properties"]["preset"]["enum"] = having
                out.append(t)
            continue
        mine = able if t["name"] == "edit_image" else presets
        if (t["name"] in ("edit_image", "last_pictures", "wait_for_picture", "view_picture") and not able) or (
            t["name"] == "list_presets" and len(presets) < 2
        ):
            continue
        if t["name"] == "generate_image" and able:
            t["description"] = NEW
        if (now := AT_ONCE.get(settings.get("direct"))) and t["name"] in ("generate_image", "edit_image"):
            t["description"] = (
                t["description"].replace(ASKED, now) if ASKED in t["description"] else f"{t['description']} {now}"
            )
        if len(mine) > 1 and t["name"] in ("generate_image", "edit_image"):
            t["parameters"]["properties"]["preset"] = {
                "type": "string",
                "enum": [p["name"] for p in mine],
                "description": "Which of the user's presets. Leave it out for their default. When another one may fit better, look with list_presets what each is for, and ask the user if you are not sure.",
            }
        if t["name"] in ("generate_image", "edit_image"):
            editing, given_ = t["name"] == "edit_image", t["parameters"]["properties"]
            if labels := _qualities(mine or [{}], settings):
                given_["quality"] = {
                    "type": "string",
                    "enum": [*labels, *(["Source"] if editing else [])],
                    "description": "Only when the user wants a quick try or more detail. It makes the picture smaller or larger and keeps its shape. "
                    + (
                        "Source keeps the size of the picture it starts from. Default: about 1 megapixel."
                        if editing
                        else f"Default: {_usual_quality(mine, settings)}"
                    ),
                }
            if names := _size_names(mine, settings):
                given_["size"]["description"] += " Or a name from the user's list" + (
                    ", as at generate_image." if editing else f": {names}."
                )
            # Short, without the names a second time: the tools of Forge should still be sent in full where the context is 32K.
            given_["sets"]["items"]["properties"] |= {
                k: {"type": "string", "description": "One of those at the top"}
                for k in ("quality", "preset")
                if k in given_
            }
            if not editing:
                usual = next(
                    (p for p in mine if p["id"] == settings.get("default_preset")),
                    mine[0] if len(mine) == 1 else None if mine else {},
                )
                given_["size"]["description"] += (
                    f" Without it: {_size_in(usual, settings)}, from the preset."
                    if usual is not None
                    else " Without it, that of the preset."
                )
                if any(map(_recommended, mine)):
                    given_["size"]["description"] += (
                        " The user recommends sizes for "
                        + "; ".join(f"“{p['name']}”: {_recommended(p)}" for p in mine if _recommended(p))
                        + ". Choose from those the one that suits the picture, also when nobody asked."
                    )
        out.append(t)
    return out


def _wished(wish: Wish, preset: str, size: str | None = None, quality: str | None = None) -> tuple[int, int] | None:
    """The size the model asked for, with this preset."""
    s = wish.settings
    found = settled(next((p for p in s["presets"] if p["id"] == preset), {}))
    usual, kind, lists, most, said = (
        (found.get("width") or s["width"], found.get("height") or s["height"]),
        found.get("kind") or "",
        s.get("sizes") or [],
        s.get("megapixels") or MEGAPIXELS,
        _said(wish, "size") if size is None else size,
    )
    return in_quality(
        _said(wish, "quality") if quality is None else quality,
        wished(said, usual, lists, kind, most),
        _is_exact(said),
        usual,
        lists,
        kind,
        most,
    )


def _named_preset(wish: Wish, presets: list[dict], name: str | None = None) -> str:
    """The one the model asked for by its name."""
    if not (name := _said(wish, "preset") if name is None else name):
        return ""
    found = next((p["id"] for p in presets if name.lower() in (str(p.get("name", "")).lower(), p["id"].lower())), "")
    off = wish.settings.get("presets_off") or []
    if found and found not in off:
        return found
    names = ", ".join(p.get("name", "") for p in presets if p["id"] not in off)
    if found:
        raise PluginError(
            f"The user turned off the preset “{name[:80]}” in this chat. "
            + (f"There are: {names}." if names else "Leave preset out.")
        )
    raise PluginError(
        f"There is no preset “{name[:80]}”{' that can edit' if wish.tool == 'edit_image' else ''}. There are: {names}."
    )


def _presets(wish: Wish) -> Reply:
    """What there is to choose from, in the user's own words."""
    out, all_ = [], list(map(settled, offered(wish.settings)["presets"]))
    for p in all_:
        notes = [
            *(["can edit pictures"] if can_edit(p) else []),
            *(["has a full guide"] if _text_of(p, "manual") else []),
            *(["the default for new images"] if p["id"] == wish.settings.get("default_preset") else []),
            *(["the default for edits"] if can_edit(p) and p["id"] == wish.settings.get("default_edit") else []),
        ]
        out.append(
            f"- {p['name']}"
            + (f" ({p['kind']})" if p.get("kind") else "")
            + f", {_size_in(p, wish.settings)}"
            + (f", recommended sizes: {sizes}" if (sizes := _recommended(p)) else "")
            + (f": {p['about'].strip()}" if p.get("about", "").strip() else "")
            + (f" [{', '.join(notes)}]" if notes else "")
        )
    return Reply(
        "The user's presets, for `preset`:\n" + "\n".join(out)
        if out
        else "There are no presets. The image generator uses the general settings."
    )


def _results(wish: Wish) -> list[tuple[dict, list[dict]]]:
    """What was made here with the pictures that are left of it, oldest first."""
    of = lambda e, tag: tag in e["ids"] if "ids" in e else tag == e.get("tag") or tag.startswith(f"{e.get('tag')}.")  # noqa: E731
    made = [
        (e, [p for p in wish.pictures if of(e, p["tag"])])
        for e in sorted(wish.made, key=lambda e: e.get("started") or 0)
    ]
    return [(e, its) for e, its in made if its]


def _set_of(wish: Wish, last: dict, line: set | None = None) -> list[dict]:
    """All pictures of one prompt or edit: one click can make several, and its button can be pressed again. They are versions of the same, so none of them is newer than the others.
    So are those of all sets that were started together. With `line` only edits of the pictures in it."""

    def same(e):
        return (
            e["press"]["id"]
            if e.get("press")
            else (e.get("message"), e.get("source"), e.get("label"), [f.get("tag") for f in e.get("from") or []])
        )

    return [
        p
        for e, its in _results(wish)
        if same(e) == same(last) and (line is None or (e.get("from") or [{}])[0].get("tag") in line)
        for p in its
    ]


def _latest(wish: Wish) -> list[dict]:
    """The pictures that came last: what the user attached after everything that was made, or all of the newest prompt."""
    if wish.pictures and wish.pictures[-1]["tag"].startswith("img:"):
        return wish.pictures[-1:]
    return _set_of(wish, made[-1][0]) if (made := _results(wish)) else wish.pictures[-1:]


def _since(wish: Wish, tag: str) -> tuple[dict, list[dict]] | None:
    """The newest version of a picture that was changed since, over any number of steps."""
    line, newest = {tag, _run_of(wish, tag)}, None
    for extra, its in _results(wish):
        if (extra.get("from") or [{}])[0].get("tag") in line:
            line |= {p["tag"] for p in its} | {extra["tag"]}
            newest = extra
    return (newest, _set_of(wish, newest, line)) if newest else None


def _coming(wish: Wish, tag: str) -> dict | None:
    """An edit of this picture, or of a later version of it, that is still being made."""
    line = {tag, _run_of(wish, tag)}  # An older edit can name a run without the number of its only picture.
    for extra, its in _results(wish):
        if (extra.get("from") or [{}])[0].get("tag") in line:
            line |= {p["tag"] for p in its} | {extra["tag"]}
    return next((e for e in reversed(wish.running) if (e.get("from") or [{}])[0].get("tag") in line), None)


def _newest(running: list[dict]) -> dict:
    return max(running, key=lambda e: e.get("started") or 0)


def _together(running: list[dict]) -> list[dict]:
    """The newest one, with all that were started together with it."""
    last = _newest(running)
    return [e for e in running if e.get("press") and e["press"] == last.get("press")] or [last]


def _run_of(wish: Wish, name: str) -> str:
    """The id of the start a picture is from: forge:scarf-2 for forge:scarf-2.1. While it is being made, that is the only id there is. One more start at the same card is forge:scarf-2.2 itself."""
    plain = name.replace("@", "-")
    return next(
        (
            e["tag"]
            for e in (*wish.made, *wish.running, *wish.waited)
            if e.get("tag") and (plain == e["tag"] or plain in e.get("ids", ()))
        ),
        plain.partition(".")[0],
    )


def _unfinished(extra: dict) -> str:
    return (
        f'“{extra.get("label") or "The last picture"}” (#{extra["tag"]}) is still being made. You can get it: call wait_for_picture with ["{extra["tag"]}"], which gives you the id of the picture when it is finished. '
        "Then call this again with that id. Do not take the older picture instead."
    )


def _wait(wish: Wish) -> Reply:
    """Only for the runs that are meant. Others may be in the queue before and after them."""
    results, running = _results(wish), {e["tag"]: e for e in wish.running if e.get("tag")}
    ready, failed = {e["tag"]: (e, its) for e, its in results}, {e["tag"]: e for e in wish.waited if e.get("tag")}
    if named := list(dict.fromkeys(_run_of(wish, n) for n in _names(wish) if n not in ("latest", "ask"))):
        if missing := [n for n in named if n not in running and n not in ready and n not in failed]:
            raise PluginError(
                f"#{missing[0]} is not being made, and there is no such picture. "
                + (f"Being made now: {', '.join(f'#{t}' for t in running)}." if running else "Nothing is being made.")
            )
    elif failed:
        named = list(failed)
    elif running:
        named = [e["tag"] for e in _together(wish.running)]
    else:
        return Reply(
            f"Nothing is being made. The latest is {_ids(latest)}."
            if (latest := _latest(wish))
            else "Nothing is being made, and there is no picture in this chat yet."
        )
    if left := [running[n]["id"] for n in named if n in running]:
        return Reply("", wait=left)
    out, done = [], []
    for n in named:
        if n in ready:
            e, its = ready[n]
            source = ", ".join(f"#{p['tag']}" for p in e.get("from") or [])
            out.append(
                f"- “{e.get('label') or 'Picture'}” is finished: {_ids(its)}"
                + (f", edited from {source}" if source else "")
            )
            done += its
        else:
            out.append(
                f"- “{failed[n].get('label') or 'Picture'}” (#{n}) was not finished: {failed[n].get('note') or 'It failed.'}"
            )
    out += [f"- “{e.get('label') or 'Picture'}” (#{t}) is still being made." for t, e in running.items()]
    text = "\n".join(out)
    if done:
        return Reply(
            f"{text}\n"
            + (
                "The user sees it, and you do not yet. Look at it with view_picture if you need to know how it looks. To change it, use its id in edit_image."
                if len(done) == 1
                else 'The user sees them, and you do not yet. Look at them with view_picture if you need to know how they look. To change one, use its id in edit_image, or ["ask"] if the user did not say which one, so they pick it.'
            )
        )
    return Reply(f"{text}\nTell the user, and ask whether to try it again or to go on from the picture before it.")


def _view(wish: Wish) -> Reply:
    if not _names(wish):
        raise PluginError('Say in pictures which ones to look at, such as ["latest"].')
    seen, results = _picture(wish), {p["tag"]: e for e, its in _results(wish) for p in its}
    lines = []
    for i, p in enumerate(seen, 1):
        said = str((results.get(p["tag"], {}).get("data") or {}).get("Instruction") or "")
        lines.append(
            f"Image {i}: #{p['tag']}, “{p['label']}”" + (f". What was changed in it: {said[:300]}" if said else "")
        )
    return Reply("\n".join(lines), pictures=[p["tag"] for p in seen])


def _ids(pictures: list[dict]) -> str:
    """The ids, where many of one run are one entry: #forge:fox-1.1 to #forge:fox-1.20."""
    runs: dict[str, list[str]] = {}
    for p in pictures:
        whole, _, number = p["tag"].partition(".")
        runs.setdefault(whole if number else p["tag"], []).append(p["tag"])
    return ", ".join(
        f"#{t[0]} to #{t[-1]} ({len(t)} pictures)" if len(t) > 4 else ", ".join(f"#{x}" for x in t)
        for t in runs.values()
    )


def _last_pictures(wish: Wish) -> Reply:
    asked, latest = wish.args.get("count"), {p["tag"] for p in _latest(wish)}
    made = [(e, its) for e, its in reversed(_results(wish))]
    own = [(None, [p]) for p in reversed(wish.pictures) if p["tag"].startswith("img:")]
    order = [*[x for x in own if x[1][0]["tag"] in latest], *made, *[x for x in own if x[1][0]["tag"] not in latest]]
    out = [
        f"- “{e.get('label') or 'Picture'}” (#{e['tag']}) is still being made. Call wait_for_picture with that id to get the picture."
        for e in reversed(wish.running)
    ]
    for e, its in order[: min(20, max(1, asked)) if type(asked) is int else 5]:
        notes = ["the latest"] if its[0]["tag"] in latest else []
        if not e:
            out.append(f"- {_ids(its)}: attached by the user" + (f" [{notes[0]}]" if notes else ""))
            continue
        source, said = (
            ", ".join(f"#{p['tag']}" for p in e.get("from") or []),
            str((e.get("data") or {}).get("Instruction") or "").strip(),
        )
        changed = {_ids(newer[1]) for p in its if (newer := _since(wish, p["tag"]))}
        if changed:
            notes.append(f"changed since, now {', '.join(sorted(changed))}")
        out.append(
            f"- {_ids(its)}: “{e.get('label') or 'Picture'}”"
            + (f", edited from {source}" if source else ", a new picture")
            + (f": {said[:300]}" if said else "")
            + (f" [{', '.join(notes)}]" if notes else "")
        )
    return Reply(
        "The pictures of this chat, the newest first:\n" + "\n".join(out)
        if out
        else "There is no picture in this chat yet."
    )


def _exact(name: str, known) -> str:
    """The id as it is in the chat. “scarf-2” is enough where that run has one picture, and “scarf@2.1” is understood."""
    plain = name.replace("@", "-")
    parts = [t for t in known if t.startswith(f"{plain}.")]
    return plain if plain in known else parts[0] if len(parts) == 1 else name


def _names(named: Any) -> list[str]:
    """What the model wrote in pictures, without # and brackets."""
    named = named.args.get("pictures") if isinstance(named, Wish) else named
    named = [named] if isinstance(named, str) else named if isinstance(named, list) else []
    return [n.strip().strip("[]").lstrip("#").lower() for n in named if isinstance(n, str) and n.strip()]


def _which(wish: Wish) -> Control | None:
    """The question which picture is meant, when the model does not know. The page shows the pictures beside their ids."""
    names = _names(wish)
    several = (
        _latest(wish)
        if names == ["latest"] and not wish.running
        else wish.pictures
        if not names or "ask" in names
        else []
    )
    if len(several) < 2:
        return None
    newest = [p["tag"] for p in reversed(several)][:12]
    return Control(
        "picture",
        "choice",
        "Which picture?",
        [{"value": t, "label": f"#{t}", **({"hint": "The latest"} if t == newest[0] else {})} for t in newest],
        default=newest[0],
    )


def _picture(wish: Wish) -> list[dict]:
    """The pictures the model named. Without a name only when there is no doubt."""
    named, known, picked = (
        _names(wish),
        {p["tag"]: p for p in wish.pictures},
        next(iter(wish.answers.get("picture") or []), ""),
    )
    listed = ", ".join(f"#{t}" for t in list(known)[-12:])
    if picked:
        named = [picked if n == "ask" else n for n in named] if "ask" in named else [picked]
    elif "ask" in named and known:  # There is only one, so there is no question.
        named = [next(iter(known)) if n == "ask" else n for n in named]
    if "latest" in named and wish.running:
        raise PluginError(_unfinished(_newest(wish.running)))
    if soon := next((e for n in named for e in wish.running if e.get("tag") == _run_of(wish, n)), None):
        raise PluginError(_unfinished(soon))
    if not known:
        raise PluginError(
            "There is no picture in this chat that could be changed. The user can attach one, or you make a new one with generate_image."
        )
    if not named:
        if len(known) > 1:
            raise PluginError(f"Say in pictures which one to change. There are: {listed}.")
        named = list(known)
    out = []
    if len(named) > 4:
        raise PluginError(
            "At most four pictures go into one edit. To change each of them by itself, give each a set with its own pictures."
        )
    named = [p["tag"] if p else name for name in named for p in (_latest(wish) if name == "latest" else [None])]
    if wish.tool != "view_picture" and len(_names(wish)) == 1 and len(named) > 1:
        raise PluginError(
            f"The latest are several pictures. Name one of them: {', '.join(f'#{n}' for n in named)}. Ask the user if you do not know which. If they want all of them changed, give each a set with its own pictures."
        )
    if len(named) > 4:
        raise PluginError(
            f"The latest are {len(named)} pictures: {_ids([known[n] for n in named])}. Name up to four of them."
        )
    for name in named:
        name = _exact(name, known)
        if name not in known:
            parts = [t for t in known if t.startswith(f"{name}.")]
            raise PluginError(
                f'#{name} made several pictures: {_ids([known[t] for t in parts])}. Name one of them, or use ["ask"] so the user picks it.'
                if parts
                else f"There is no picture #{name} in this chat. There are: {listed}."
            )
        out.append(known[name])
    if wish.tool == "view_picture":
        return out
    free = picked or wish.args.get("older") is True

    def exact(e):
        return out[0]["tag"] in wish.named and not e.get(
            "since"
        )  # The user named the older one, knowing the newer. What this reply itself made of it is another matter.

    if not free and (soon := _coming(wish, out[0]["tag"])) and not exact(soon):
        raise PluginError(_unfinished(soon))
    if (
        not free
        and (newer := _since(wish, out[0]["tag"]))
        and not exact(newer[0])
        and not {p["tag"] for p in newer[1]} & {p["tag"] for p in out}
    ):
        name, several = newer[0].get("label") or "Edit", len(newer[1]) > 1
        raise PluginError(
            f"#{out[0]['tag']} was changed since. "
            + (
                f'There are several new versions: {_ids(newer[1])} (“{name}”). Call this again with ["ask"], so the user picks one, or with the one they named'
                if several
                else f"Its newest version is {_ids(newer[1])} (“{name}”), and that is most likely the one the user means. Call this again with it"
            )
            + ", or with older: true if the user clearly wants to start from the old one."
        )
    return out


def _edit_preset(wish: Wish, pictures: list[dict]) -> tuple[str, list[dict]]:
    """The one the model names, or the user's default, or that the picture was made with, or that of the last edit, or the first that can."""
    able = edit_presets(wish.settings)
    if not able:
        raise PluginError(NO_PRESET)
    base = _run_of(wish, pictures[0]["tag"])
    used = [
        e["data"].get("Preset")
        for e in (*(e for e in wish.made if e.get("tag") == base), *(e for e in reversed(wish.made) if e.get("from")))
        if e.get("data")
    ]
    return _named_preset(wish, able) or chosen(
        usual_of(wish.settings, able),
        wish.settings.get("default_edit"),
        *(p["id"] for name in used for p in able if p.get("name") == name),
    )["id"], able


def base_of(tag: str) -> str:
    """The name of its scene, which an edit keeps: `forge:red-car-1.2` is "red-car"."""
    found = re.fullmatch(r"forge:(.+?)-\d+(?:\.\d+)?", tag)
    return found[1] if found else ""


WAY = [
    {"value": "generate", "label": "Queue it in Forge"},
    {"value": "review", "label": "Queue it, and let the model review it"},
]
WAY_ALL = [
    {"value": "generate", "label": "Queue them in Forge"},
    {"value": "review", "label": "Queue them, and let the model review them together"},
]


def _again() -> Control:
    return lasting("Ask me again", "Do this without asking in this chat", "Do this without asking in every chat")


def _ways(what: str, presets: list[dict], default: str, *, many: bool = False) -> list[Control]:
    """What the user is asked before something is made: how, with which preset when there are several, and whether to ask again."""
    show = {
        "value": "show",
        "label": f"Show me the {what} first",
        "hint": f"With all {'their' if what.endswith('s') else 'its'} buttons. Nothing is generated yet.",
    }
    named = [{"value": p["id"], "label": p.get("name") or "Preset"} for p in presets]
    return [
        Control("way", "choice", "", [*(WAY_ALL if many else WAY), show], default="generate"),
        *([Control("preset", "choice", "Preset", named, default=default)] if len(named) > 1 else []),
        _again(),
    ]


def _kept(wish: Wish) -> dict:
    """The way the user chose, as the setting that stops the question."""
    way = next(iter(wish.answers.get("way") or []), "")
    return {"direct": name} if (name := next((k for k, v in WAYS.items() if v == way), "")) else {}


def _planned_edits(wish: Wish) -> dict:
    """All edits of a call with sets, each from its own picture as it is now, not from what another one makes. What is wrong is said before anything is queued."""
    top, sets = (
        _fields({k: v for k, v in wish.args.items() if k in (*EDIT_SAYS, "count")}, "The call", EDIT_SAYS),
        _given_sets(wish) or [{}],
    )
    if any("ask" in s.get("pictures", []) for s in sets):
        raise PluginError("In sets, name each picture by its id. last_pictures lists them.")
    own = lambda names: [p["tag"] for p in _picture(altered(wish, args={**wish.args, "pictures": names}, answers={}))]  # noqa: E731
    main = {**{k: top[k] for k in ("instruction", "size", "quality") if k in top}}
    if any("pictures" not in s for s in sets):
        main["pictures"] = [p["tag"] for p in _picture(wish)]
    told = [
        {
            **{k: top[k] for k in ("count",) if k in top},
            **s,
            **({"pictures": own(s["pictures"])} if "pictures" in s else {}),
        }
        for s in sets
    ]
    able, picked = edit_presets(wish.settings), next(iter(wish.answers.get("preset") or []), "")
    known = {p["tag"]: p for p in wish.pictures}
    first = main.get("pictures") or told[0]["pictures"]
    main["preset"] = usual = picked or _edit_preset(wish, [known[t] for t in first])[0]
    runs = edits_of(main, told)
    seen: set = set()
    for run, s in zip(runs, told, strict=True):
        if run["missing"]:
            raise PluginError(
                f"“{run['missing'][0][:200]}” does not stand in the instruction, so it cannot be replaced. Copy the text exactly as it is there, or give that set a whole instruction of its own."
            )
        if not run["instruction"].strip():
            raise PluginError("instruction must say what to change, and what stays.")
        run["preset"] = s["preset"] = _named_preset(wish, able, s["preset"]) if "preset" in s else usual
        edit_wish(
            run.get("size", ""), run.get("quality", ""), (1024, 1024), wish.settings, _preset_in(wish, run["preset"])
        )
        me = (
            run["instruction"],
            *run["pictures"],
            run["preset"],
            _plain(run.get("size", "")),
            _plain(run.get("quality", "")),
            run.get("seed"),
        )
        if me in seen:
            raise _Twice(
                "Two of these edits would be exactly the same. {} means just as at the top, so say in each set what differs: other pictures, other words, or a whole instruction of its own. For several tries of one, use count."
            )
        seen.add(me)
        if s["preset"] == usual:
            del s["preset"]
    many_, most = [run.get("count", 1) for run in runs], int(wish.settings.get("most") or 8)
    if sum(many_) > most:
        raise PluginError(
            f"This would be {sum(many_)} pictures, and the user allows {most} in one call. Do not call this again now, also not in parts. Tell them the number and ask which ones they want."
        )
    if len(runs) > 1:  # One for all, so that only what was asked for differs.
        main["seed"] = random.randrange(4294967294)
        runs = [{"seed": main["seed"], **run} for run in runs]
    return {
        "title": _said(wish, "title")[:100] or "Edit",
        "main": main,
        "sets": [{**s, "title": r["title"]} for s, r in zip(told, runs, strict=True)],
        "runs": runs,
        "many": many_,
    }


def _several(wish: Wish) -> bool:
    return any(wish.args.get(k) not in (None, "", [], {}, 1) for k in ("sets", "count"))


def _ask_edits(wish: Wish) -> Ask | None:
    sets = _given_sets(wish)
    which = _which(wish) if any("pictures" not in s for s in sets or [{}]) else None
    title = _said(wish, "title") or "Edit"
    plan = _plan(wish if not which else altered(wish, answers={**wish.answers, "picture": [which.default]}))
    runs, able, known = plan["runs"], edit_presets(wish.settings), {p["tag"]: p for p in wish.pictures}
    details = [
        plan["main"].get("instruction") or runs[0]["instruction"],
        *(
            f"{s['title']}: {_differs({**s, 'preset': _preset_in(wish, s['preset']).get('name', '')} if 'preset' in s else s)}"
            for s in plan["sets"]
            if len(runs) > 1
        ),
    ]
    if wish.settings["direct"] in WAYS:
        return Ask(f"Which picture is “{title}” about?", [which], details=details, always=False) if which else None
    total = sum(plan["many"])
    shown = list(
        dict.fromkeys(
            t for r, s in zip(runs, plan["sets"], strict=True) if "pictures" in s or not which for t in r["pictures"]
        )
    )
    return Ask(
        f"Make {total} edited pictures “{title}”?" if total > 1 else f"Change this picture: “{title}”?",
        [
            *([which] if which else []),
            *_ways(
                "edits",
                [] if any("preset" in s for s in plan["sets"]) else able,
                plan["main"]["preset"],
                many=total > 1,
            ),
        ],
        details=details,
        images=[known[t]["url"] for t in shown],
        always=False,
        auto=not which,
    )


def _start_edits(wish: Wish) -> Reply:
    plan = _plan(wish)
    title, main, runs = plan["title"], plan["main"], plan["runs"]
    way, alone = WAYS.get(wish.settings["direct"]) or next(iter(wish.answers.get("way") or []), "show"), len(runs) == 1
    first = runs[0] if alone else {**main, "pictures": main.get("pictures") or runs[0]["pictures"]}
    sets = ([{"count": runs[0]["count"]}] if runs[0].get("count", 1) > 1 else []) if alone else plan["sets"]
    block = "\n".join(
        [
            f"<title>{title}</title>",
            f"<picture>{' '.join(f'#{n}' for n in first['pictures'])}</picture>",
            f"<edit>\n{first.get('instruction', '')}\n</edit>",
            f"<preset>{first['preset']}</preset>",
            *(f"<{k}>{first[k]}</{k}>" for k in ("size", "quality") if first.get(k)),
            *([f"<seed>{first['seed']}</seed>"] if "seed" in first else []),
            *(f"<set>{json.dumps(s, ensure_ascii=False)}</set>" for s in sets),
        ]
    )
    if way == "show":
        return Reply(
            f"The user sees the edit{'' if alone else f' with its {len(runs)} sets'}, with buttons to change it and to start it. Nothing is made yet. Do not write the instruction again.",
            ("forgeedit", block),
        )
    press, starts, order = (
        {"id": uuid.uuid4().hex[:12], "of": len(runs)},
        [],
        list(dict.fromkeys(r["preset"] for r in runs)),
    )
    for n in sorted(
        range(len(runs)), key=lambda n: order.index(runs[n]["preset"])
    ):  # Forge loads a model only once this way.
        run = runs[n]
        name, label = base_of(run["pictures"][0]), title if alone else f"{title}, {run['title']}"
        data = {
            "preset": run["preset"],
            **{k: run[k] for k in ("size", "quality", "seed") if run.get(k) not in (None, "")},
            **({"count": run["count"]} if run.get("count", 1) > 1 else {}),
            **({"id": name} if name else {}),
            **({} if alone else {"press": press}),
        }
        starts.append(
            (
                n,
                Start(
                    "edit-review" if way == "review" else "edit",
                    run["instruction"],
                    label,
                    label,
                    data,
                    run["pictures"],
                ),
            )
        )
    place, tries = (
        {n: at for at, (n, _) in enumerate(starts, 1)},
        lambda n: f", {plan['many'][n]} tries" if plan["many"][n] > 1 else "",
    )
    listed = (
        f"It is queued as {{id}}{tries(0)}."
        if alone
        else "They are queued:\n"
        + "\n".join(
            f"- {run['title']}: {{id{place[n]}}}, from {', '.join(f'#{t}' for t in run['pictures'])}{tries(n)}"
            for n, run in enumerate(runs)
        )
        + "\n"
    )
    return Reply(
        f"{listed} The changed pictures appear in the chat by themselves when they are finished, "
        + ("and you are then asked once to review them all together. " if way == "review" else "for the user only. ")
        + "The old ones stay as they are. You cannot see the new ones yet, so do not say how they look or that they are done. Say in one short sentence what you asked for. If the user then wants something else changed, go on from the new one they mean: call wait_for_picture with its id first.",
        ("forgeedit", block),
        starts[0][1] if alone else [start for _, start in starts],
    )


def _ask_edit(wish: Wish) -> Ask | None:
    if _several(wish):
        return _ask_edits(wish)
    if not (text := _said(wish, "instruction")):
        raise PluginError("instruction must say what to change, and what stays.")
    which, title = _which(wish), _said(wish, "title") or "Edit"
    pictures = [] if which else _picture(wish)
    preset, able = _edit_preset(wish, pictures or _latest(wish))
    _can_be(wish, preset)
    details = [text, *(f"{name.capitalize()}: {said}" for name in ("size", "quality") if (said := _said(wish, name)))]
    if wish.settings["direct"] in WAYS:
        return Ask(f"Which picture is “{title}” about?", [which], details=details, always=False) if which else None
    return Ask(
        f"Make “{title}” from these pictures?" if len(pictures) > 1 else f"Change this picture: “{title}”?",
        [
            *([which] if which else []),
            *_ways("edit", able, preset),
        ],
        details=details,
        images=[p["url"] for p in pictures],
        always=False,
        auto=not which,
    )


def _can_be(wish: Wish, preset: str) -> None:
    """Says now what is not possible. How large it gets shows once the picture is opened."""
    edit_wish(
        _said(wish, "size"),
        _said(wish, "quality"),
        (1024, 1024),
        wish.settings,
        settled(next((p for p in wish.settings["presets"] if p["id"] == preset), {})),
    )


def _edit(wish: Wish) -> Reply:
    if _several(wish):
        return _start_edits(wish)
    text, pictures = _said(wish, "instruction"), _picture(wish)
    if not text:
        raise PluginError("instruction must say what to change, and what stays.")
    title, name, names = _said(wish, "title")[:100] or "Edit", base_of(pictures[0]["tag"]), [p["tag"] for p in pictures]
    preset = next(iter(wish.answers.get("preset") or []), "") or _edit_preset(wish, pictures)[0]
    _can_be(wish, preset)
    more = {k: said for k in ("size", "quality") if (said := _said(wish, k))}
    way = WAYS.get(wish.settings["direct"]) or next(iter(wish.answers.get("way") or []), "show")
    block = "\n".join(
        [
            f"<title>{title}</title>",
            f"<picture>{' '.join(f'#{n}' for n in names)}</picture>",
            f"<edit>\n{text}\n</edit>",
            f"<preset>{preset}</preset>",
            *(f"<{k}>{said}</{k}>" for k, said in more.items()),
        ]
    )
    if way == "show":
        return Reply(
            "The user sees the edit with buttons to change it and to start it. Nothing is made yet. Do not write the instruction again.",
            ("forgeedit", block),
        )
    return Reply(
        "It is queued as {id}. The changed picture appears in the chat by itself when it is finished, "
        + ("and you are then asked to review it. " if way == "review" else "for the user only. ")
        + 'The old one stays as it is. You cannot see the new one yet, so do not say how it looks or that it is done. Say in one short sentence what you asked for. If the user then wants something else changed, go on from the new one, not from the old one: call wait_for_picture with ["{id}"] first.',
        ("forgeedit", block),
        Start(
            "edit-review" if way == "review" else "edit",
            text,
            title,
            title,
            {"preset": preset, **more, **({"id": name} if name else {})},
            names,
        ),
    )


def ask(wish: Wish) -> Ask | None:
    if wish.tool == "edit_image":
        return _ask_edit(wish)
    if wish.tool in (
        "list_presets",
        "read_preset_guide",
        "read_image_guide",
        "last_pictures",
        "wait_for_picture",
        "view_picture",
    ):
        return None
    if _by_sets(wish):
        return _ask_sets(wish)
    if not _said(wish, "positive"):
        raise PluginError(NO_PROMPT)
    size = _wished(
        wish, _named_preset(wish, wish.settings["presets"]) or _last_preset(wish)
    )  # Said now when it is not possible, not after the user agreed.
    if wish.settings["direct"] in WAYS:
        return None
    presets = wish.settings["presets"]
    return Ask(
        f"Make the image “{_said(wish, 'title') or 'Image'}”?",
        [
            *_ways("prompt", presets, _named_preset(wish, presets) or _last_preset(wish)),
        ],
        details=[_said(wish, "positive"), *_size_line(size, _said(wish, "size"))],
        always=False,
        auto=True,
    )


def _size_line(size: tuple[int, int] | None, said: str) -> list[str]:
    """What the user reads about the size before they agree."""
    parts = [*([_times(size)] if size else []), *(["with the hires fix"] if asks_hr(said) else [])]
    return [f"Size: {', '.join(parts)}"] if parts else []


NO_PROMPT = "positive must be the whole prompt. Or give in from the id of a picture whose prompt to take."


def _by_sets(wish: Wish) -> bool:
    """Whether the call uses what came with the sets. Any other goes the way it always went."""
    return (
        any(wish.args.get(k) not in (None, "", [], {}) for k in ("from", "sets", "replace", "add", "seed", "count"))
        or not _said(wish, "positive")
        and bool(_same_scene(wish))
    )


def _clean(text: str) -> str:
    return re.sub(
        r"</?(id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set)\b", "", text, flags=re.I
    ).strip()


def _fields(raw: Any, where: str, says: tuple[str, ...] = SAYS) -> dict:
    """What stands in a set, or at the top of the call. Models write numbers as text at times, and whole objects too."""
    if isinstance(raw, str):
        with suppress(ValueError):
            raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise PluginError(
            f'{where} must be an object that says what differs, such as {{"replace": {{"blue car": "red bike"}}}}, or {{}} for the main prompt as it is.'
        )
    out: dict = {}
    for key, value in raw.items():
        if value in (None, "", [], {}) or key == "id":
            continue
        if key == "pictures" and says is EDIT_SAYS:
            out[key] = _names(value)
        elif key in says and isinstance(value, str):
            if text := _clean(value):
                out[key] = text
        elif key in ("seed", "count") and re.fullmatch(r"\d{1,10}(\.0)?", str(value)) and not isinstance(value, bool):
            number = int(float(value))
            if number > (0 if key == "count" else -1) and number < 2**32:
                out[key] = number
        elif (
            key == "replace"
            and isinstance(value, dict)
            and all(isinstance(v, str | int | float | None) for v in value.values())
        ):
            out[key] = {
                _clean(old): _clean("" if new is None else str(new)) for old, new in value.items() if _clean(old)
            }
        else:
            raise PluginError(
                f"{where} cannot have “{str(key)[:40]}” like that. It can have replace (an object: text in the {'instruction' if says is EDIT_SAYS else 'prompt'} -> what stands there instead), {', '.join(says)}{', pictures' if says is EDIT_SAYS else ''}, seed and count."
            )
    return out


def _given_sets(wish: Wish) -> list[dict]:
    given = wish.args.get("sets")
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            raise PluginError("sets must be a list of objects, one for each image.") from None
    given = given if isinstance(given, list) else [given] if given else []
    return [_fields(s, f"Set {n}", EDIT_SAYS if wish.tool == "edit_image" else SAYS) for n, s in enumerate(given, 1)]


def _slug(name: str) -> str:
    """As the app makes the name of a picture of it."""
    return re.sub(r"[\W_]+", "-", name.lower()).strip("-")[:40].strip("-")


def _same_scene(wish: Wish) -> str:
    """The newest picture of the same scene that was made from a prompt."""
    name = _slug(_said(wish, "id"))
    return next(
        (
            its[0]["tag"]
            for e, its in reversed(_results(wish))
            if name and base_of(its[0]["tag"]) == name and "Instruction" not in (e.get("data") or {})
        ),
        "",
    )


def _source(wish: Wish) -> dict | None:
    """How the picture was made that the call starts from: its prompt, preset, size and seed."""
    said = wish.args.get("from")
    said = said[0] if isinstance(said, list) and said else said
    name = said.strip().strip("[]\"'").lstrip("#").lower() if isinstance(said, str) else ""
    if not name and _said(wish, "positive"):
        return None
    known, made = {p["tag"]: p for p in wish.pictures}, {p["tag"]: e for e, its in _results(wish) for p in its}
    if name == "latest":
        latest = _latest(wish)
        if len(latest) > 1:
            raise PluginError(
                f"The latest are several pictures: {_ids(latest)}. Name one of them in from. Ask the user if you do not know which."
            )
        name = latest[0]["tag"] if latest else ""
    name = name or _same_scene(wish)
    if not name:
        raise PluginError(NO_PROMPT)
    if going := next((e for e in wish.running if e.get("tag") == _run_of(wish, name)), None):
        tag, extra = going["tag"], going  # Its prompt is known already.
    else:
        tag = _exact(name, known)
        tag = tag if tag in known else next((t for t in known if t.startswith(f"{tag}.")), "")
        if not tag:
            raise PluginError(
                f"There is no picture #{name} in this chat."
                + (
                    f" There are: {', '.join(f'#{t}' for t in list(known)[-12:])}."
                    if known
                    else " Give the whole prompt in positive."
                )
            )
        extra = made.get(tag) or {}
    if "Instruction" in (extra.get("data") or {}) or extra.get("from"):
        raise PluginError(
            f"#{tag} was made by an edit, so it has no prompt. Change it with edit_image, or start from the picture it was made from: {', '.join('#' + p['tag'] for p in extra.get('from') or [])}."
        )
    again, kept = extra.get("again") or {}, known.get(tag, {}).get("made") or {}
    job = extra.get("job") or (
        {"text": again["blocks"][0]["text"], "data": again.get("data")} if again.get("blocks") else {}
    )
    data, facts_ = job.get("data") or {}, {**(kept.get("data") or {}), **(extra.get("data") or {})}
    text, negative, kind = (
        parse(str(job.get("text") or ""))
        if job
        else (str(kept.get("prompt") or ""), facts_.get("Negative prompt"), "append")
    )
    if isinstance(data.get("negative"), str):
        negative, kind = (
            data["negative"],
            data.get("type") if data.get("type") in ("append", "prepend", "set") else "append",
        )
    if not text.strip():
        raise PluginError(f"The prompt of #{tag} is not known. Give the whole prompt in positive.")
    presets, name = wish.settings["presets"], facts_.get("Preset")
    preset = next((p["id"] for p in presets if name and p.get("name") == name), "") or next(
        (p["id"] for p in presets if p["id"] == data.get("preset")), ""
    )
    size = re.search(
        r"(\d{2,5})\s*[x×]\s*(\d{2,5})", str(facts_.get("Size") or f"{data.get('width')}x{data.get('height')}")
    )
    seeds, number = (
        str(facts_.get("Seeds") or "").split(", "),
        int(tag.partition(".")[2] or 1) - int(str(extra.get("tag") or "").partition(".")[2] or 1) + 1,
    )
    seed = (
        seeds[number - 1]
        if len(seeds) >= number > 0 and seeds[0]
        else facts_.get("Seed", (((again.get("saved") or {}).get("body")) or {}).get("seed"))
    )
    return {
        "tag": tag,
        "positive": text.strip(),
        "negative": (negative or "").strip(),
        "type": kind,
        "preset": preset,
        "size": (int(size[1]), int(size[2])) if size else None,
        "hires": "Hires fix" in facts_,
        "seed": int(seed) if re.fullmatch(r"\d{1,10}", str(seed)) else None,
    }


def _preset_in(wish: Wish, id: str) -> dict:
    return settled(next((p for p in wish.settings["presets"] if p["id"] == id), {}))


def _size_as(wish: Wish, source: dict, preset: str, quality: str) -> str:
    """The size of the picture it starts from, in words for this preset. Empty when it is just that of the preset."""
    size = _shape_as(wish, source, preset, quality)
    # Only a recommended one takes its hires fix along. A picture that was finished by hand started as a draft.
    if not source["hires"] or not source["size"] or _preset_in(wish, preset).get("hires"):
        return size
    for said in filter(asks_hr, _preset_in(wish, preset).get("recommended") or []):
        with suppress(PluginError):
            if (
                _wished(wish, preset, said, "") or _wished(wish, preset, "{}x{}".format(*_usual_size(wish, preset)), "")
            ) == source["size"]:
                return f"{size} HR".strip()
    return size


def _usual_size(wish: Wish, preset: str) -> tuple[int, int]:
    own = _preset_in(wish, preset)
    return int(own.get("width") or wish.settings["width"]), int(own.get("height") or wish.settings["height"])


def _shape_as(wish: Wish, source: dict, preset: str, quality: str) -> str:
    old, new = _preset_in(wish, source["preset"] or preset), _preset_in(wish, preset)
    if not source["size"] or source["size"] == (
        old.get("width") or wish.settings["width"],
        old.get("height") or wish.settings["height"],
    ):
        return ""
    # Another quality or type of model has other sizes in the same shape.
    return (
        ratio_of(*source["size"]) if quality or old.get("kind") != new.get("kind") else "{}x{}".format(*source["size"])
    )


def _alike(one: str | None, other: str | None) -> bool:
    """Whether a prompt for one type of model does for the other. Nothing is known about a preset without a type."""
    return not one or not other or one == other or {one, other} <= {"SD 1.5", "SDXL", "Anima"}


class _Twice(PluginError):
    """Two pictures of a call would be the same."""


def _plan(wish: Wish) -> dict:
    """As `_planned`, or `_planned_edits` for edits. Models like to write the size of some sets at the top as well, and then those without one come out twice. They mean the normal one."""
    planned = _planned_edits if wish.tool == "edit_image" else _planned
    try:
        return planned(wish)
    except _Twice:
        said = _given_sets(wish)
        both = {
            k
            for k in ("size", "quality", "preset")
            if any(k in s and _plain(s[k]) == _plain(_said(wish, k)) for s in said) and any(k not in s for s in said)
        }
        if not both:
            raise
        return planned(altered(wish, args={k: v for k, v in wish.args.items() if k not in both}))


def _planned(wish: Wish) -> dict:
    """All pictures the call would make, and the block that says the same. Whatever is wrong is said here, before anything is queued."""
    top, sets, source = (
        _fields({k: v for k, v in wish.args.items() if k in (*SAYS, "seed", "count", "replace")}, "The call"),
        _given_sets(wish),
        _source(wish),
    )
    presets, picked = wish.settings["presets"], next(iter(wish.answers.get("preset") or []), "")
    usual = (
        picked
        or _named_preset(wish, presets, top.get("preset", ""))
        or (source or {}).get("preset")
        or _last_preset(wish)
    )
    main = {
        **({k: source[k] for k in ("positive", "negative") if source[k]} if source else {}),
        **{k: v for k, v in top.items() if k in ("positive", "negative", "size", "quality")},
        "preset": usual,
    }
    main_kind = _preset_in(
        wish, source["preset"] if source and source["preset"] and "positive" not in top else usual
    ).get("kind")
    if source and "size" not in top and (size := _size_as(wish, source, usual, top.get("quality", ""))):
        main["size"] = size
    told = []
    for s in sets or [{}]:
        own = "positive" in s
        s = {**{k: top[k] for k in ("count",) if k in top}, **s}
        if not own and (replace := {**top.get("replace", {}), **s.get("replace", {})}):
            s["replace"] = replace
        if not own and (add := joined(top.get("add", ""), s.get("add", ""))):
            s["add"] = add
        if "preset" in s:
            s["preset"] = _named_preset(wish, presets, s["preset"])
        if (
            source
            and "size" not in s
            and "size" not in top
            and (size := _size_as(wish, source, s.get("preset", usual), s.get("quality", top.get("quality", ""))))
            != main.get("size", "")
        ):
            s["size"] = size or "preset"
        kind = _preset_in(wish, s.get("preset", usual)).get("kind")
        if not own and not _alike(kind, main_kind) and not (picked and "preset" not in s):
            raise PluginError(
                f"“{_preset_in(wish, s.get('preset', usual)).get('name')}” is for another type of model ({kind}, and the prompt is for {main_kind}), which wants other wording. "
                + (
                    "Give that set a whole positive of its own, written for it, and no replace."
                    if sets
                    else "Give the whole prompt in positive, written for it."
                )
            )
        told.append(s)
    # The words of a set go by what is written in the call. Its name for a preset is an id by now.
    named = [{**s, "preset": _preset_in(wish, s["preset"]).get("name", "")} if "preset" in s else s for s in told]
    runs = [{**r, "preset": s.get("preset", usual)} for r, s in zip(runs_of(main, named), told, strict=True)]
    seen: set = set()
    for run in runs:
        if run["missing"]:
            raise PluginError(
                f"“{run['missing'][0][:200]}” does not stand in the prompt, so it cannot be replaced. Copy the text exactly as it is there"
                + ("." if "positive" in top else f". The prompt is:\n{main.get('positive', '')}")
            )
        if not run["positive"].strip():
            raise PluginError(NO_PROMPT)
        run["pixels"] = _wished(wish, run["preset"], run.get("size", ""), run.get("quality", ""))
        run["hr"] = asks_hr(run.get("size", ""))
        me = (run["positive"], run.get("negative"), run["preset"], run["pixels"], run["hr"], run.get("seed"))
        if me in seen:
            raise _Twice(
                'Two of these images would be exactly the same. {} means just as at the top, so take out of the top what differs between the images, or use "size": "preset". For several tries of one, use count.'
            )
        seen.add(me)
    many_ = [
        run["count"]
        if "count" in run
        else int(p.get("count", 1)) * (1 if p.get("frames", 1) > 1 else int(p.get("batch", 1)))
        for run in runs
        for p in [_preset_in(wish, run["preset"])]
    ]
    most = int(wish.settings.get("most") or 8)
    if sum(many_) > most and (len(runs) > 1 or "count" in runs[0]):
        raise PluginError(
            f"This would be {sum(many_)} images, and the user allows {most} in one call. Do not call this again now, also not in parts. Tell them the number and ask which ones they want."
        )
    # One seed for all, so that only what was asked for differs. A picture that is there already would only come out again, so more tries of it get another one.
    seed = top.get(
        "seed",
        next(
            (e["data"]["Seed"] for e in reversed(wish.made) if isinstance((e.get("data") or {}).get("Seed"), int)), None
        )
        if wish.args.get("same_seed") is True
        else (source or {}).get("seed"),
    )
    asked = [dict(s) for s in told]
    shared = seed if seed is not None or len(runs) < 2 else random.randrange(4294967294)
    for run, s in zip(runs, told, strict=True):
        again = (
            source
            and "seed" not in top
            and (run["positive"], run.get("negative", ""), run["preset"], run["hr"], run["pixels"] or None)
            == (
                source["positive"],
                source["negative"],
                source["preset"],
                asks_hr(_size_as(wish, source, run["preset"], "")),
                _wished(wish, run["preset"], _size_as(wish, source, run["preset"], ""), ""),
            )
        )
        if "seed" in s:
            continue
        if again and (len(runs) == 1 or run.get("count", 1) > 1):
            if len(runs) > 1:
                run["seed"] = s["seed"] = random.randrange(4294967294)
        elif shared is not None and (seed is not None or "seed" not in _preset_in(wish, run["preset"])):
            run["seed"] = shared
    if any(run.get("seed") == shared for run in runs) and shared is not None:
        main["seed"] = shared
    return {
        "title": _said(wish, "title")[:100] or "Image",
        "id": _said(wish, "id")[:60],
        "type": (source or {}).get("type", "append") if "negative" not in top else "append",
        "main": main,
        "sets": [{**s, "title": r["title"]} for s, r in zip(told, runs, strict=True)],
        "runs": runs,
        "asked": asked,
        "from": (source or {}).get("tag", ""),
        "many": many_,
    }


def _differs(s: dict) -> str:
    """What a set changes, in a line for the user."""
    said = [f"“{old}” becomes “{new}”" if new else f"without “{old}”" for old, new in s.get("replace", {}).items()]
    said += [s[k] for k in ("positive", "instruction") if k in s]
    said += [f"from {', '.join(f'#{t}' for t in s['pictures'])}"] if "pictures" in s else []
    said += [f"and {s['add']}"] if "add" in s else []
    said += [f"{k.capitalize()}: {s[k]}" for k in ("size", "quality", "preset", "negative", "seed") if k in s] + (
        [f"{s['count']} tries"] if s.get("count", 1) > 1 else []
    )
    return "; ".join(said) or "as it is above"


def _ask_sets(wish: Wish) -> Ask | None:
    plan = _plan(wish)
    if wish.settings["direct"] in WAYS:
        return None
    runs, total, presets = plan["runs"], sum(plan["many"]), wish.settings["presets"]
    called = [
        {
            **s,
            **({"preset": _preset_in(wish, s["preset"]).get("name", "")} if "preset" in s else {}),
            "title": r["title"],
        }
        for s, r in zip(plan["asked"], runs, strict=True)
    ]
    if len(runs) == 1:
        details = [runs[0]["positive"], *_size_line(runs[0]["pixels"], runs[0].get("size", ""))]
    else:
        details = [
            plan["main"].get("positive") or runs[0]["positive"],
            *(f"{s['title']}: {_differs(s)}" for s in called),
        ]
    return Ask(
        f"Make {total} images “{plan['title']}”?" if total > 1 else f"Make the image “{plan['title']}”?",
        [
            *_ways(
                "prompt", [] if any("preset" in s for s in plan["sets"]) else presets, runs[0]["preset"], many=total > 1
            ),
        ],
        details=details,
        always=False,
        auto=True,
    )


def _start_sets(wish: Wish) -> Reply:
    plan = _plan(wish)
    title, name, main, runs = plan["title"], plan["id"], plan["main"], plan["runs"]
    way, alone = WAYS.get(wish.settings["direct"]) or next(iter(wish.answers.get("way") or []), "show"), len(runs) == 1
    first = {**runs[0], "seed": runs[0].get("seed")} if alone else main
    sets = ([{"count": runs[0]["count"]}] if runs[0].get("count", 1) > 1 else []) if alone else plan["sets"]
    negative, kind = first.get("negative", ""), "" if plan["type"] == "append" else f' type="{plan["type"]}"'
    block = "\n".join(
        [
            *([f"<id>{name}</id>"] if name else []),
            f"<title>{title}</title>",
            f"<positive>\n{first.get('positive', '')}\n</positive>",
            *([f"<negative{kind}>{negative}</negative>"] if negative else []),
            *([f"<preset>{first['preset']}</preset>"] if first["preset"] else []),
            *(f"<{k}>{first[k]}</{k}>" for k in ("size", "quality") if first.get(k)),
            *([f"<seed>{first['seed']}</seed>"] if first.get("seed") is not None else []),
            *(f"<set>{json.dumps(s, ensure_ascii=False)}</set>" for s in sets),
        ]
    )

    def size(run):
        return _size_in(
            dict(zip(("width", "height"), run["pixels"], strict=True))
            if run["pixels"]
            else _preset_in(wish, run["preset"]),
            wish.settings,
        ) + (", before the hires fix" if run["hr"] else "")

    source, tries = (
        f" The prompt is that of #{plan['from']}." if plan["from"] else "",
        lambda n: f", {plan['many'][n]} tries" if plan["many"][n] > 1 else "",
    )
    if way == "show":
        return Reply(
            (
                "The user sees the prompt with buttons to change it and to start the image."
                if alone
                else f"The user sees the prompt with its {len(runs)} sets ({', '.join(r['title'] for r in runs)}), and buttons to change them and to start them together or one by one."
            )
            + f" Nothing is generated yet. Do not write the prompt again.{source}",
            ("forgeui", block),
        )
    press, starts = {"id": uuid.uuid4().hex[:12], "of": len(runs)}, []
    order = list(dict.fromkeys(r["preset"] for r in runs))
    for n in sorted(
        range(len(runs)), key=lambda n: order.index(runs[n]["preset"])
    ):  # Forge loads a model only once this way.
        run = runs[n]
        data = {
            "negative": run.get("negative", ""),
            "type": plan["type"],
            "preset": run["preset"],
            **({"id": name} if name else {}),
            **({"seed": run["seed"]} if run.get("seed") is not None else {}),
            **({"width": run["pixels"][0], "height": run["pixels"][1]} if run["pixels"] else {}),
            **({"hires": "on"} if run["hr"] else {}),
            **({"count": run["count"], "batch": 1} if "count" in run else {}),
            **({} if alone else {"press": press}),
        }
        label = title if alone else f"{title}, {run['title']}"
        starts.append((n, Start(way, run["positive"], label, label, data)))
    after = " Do not write the prompt again. Say in one short sentence what you changed or made."
    if alone:
        many = plan["many"][0] > 1
        return Reply(
            "It is queued as {id}"
            + tries(0)
            + f". Its size is {size(runs[0])}.{source} The image{'s appear' if many else ' appears'} in the chat by {'themselves' if many else 'itself'} when finished, "
            + ("and you are then asked to review. " if way == "review" else "for the user only. ")
            + f"You cannot see {'them' if many else 'it'} yet, so do not describe {'them' if many else 'it'}."
            + after,
            ("forgeui", block),
            starts[0][1],
        )
    place = {n: at for at, (n, _) in enumerate(starts, 1)}
    listed = "\n".join(f"- {run['title']}: {{id{place[n]}}}, {size(run)}{tries(n)}" for n, run in enumerate(runs))
    return Reply(
        f"They are queued:\n{listed}\n{source.strip()}{' ' if source else ''}The images appear in the chat by themselves when they are finished, "
        + ("and you are then asked once to review them all together. " if way == "review" else "for the user only. ")
        + "You cannot see them yet, so do not describe them."
        + after,
        ("forgeui", block),
        [start for _, start in starts],
    )


SMART = """You write {what}s for an image {generator}. The user has a card with several pictures, each with {a} {what} and settings of its own. One of them is selected, and the user says what should be different. You write the new entry. It is added at the end of the card, and those that are there stay as they are.

Answer with JSON alone, such as {{"sets": [{{"title": "Yellow bike", "{key}": "the whole new {what}"}}]}}
- `{key}`: the whole new {what}. Take the selected one word for word and change only what the user asks for, in every place where it stands, and what no longer fits because of it. Keep its order, style and length. If only settings change, leave it out.
- `title`: two to five words for what differs from the others.
- Only what the user asks for, otherwise leave it out: {more}`size` (a ratio such as 3:2, portrait, landscape, or exact such as 1280x720{sizes}), `quality` ({qualities}), `preset` ({presets}), `seed` (a number), `count` (how many tries).
- One entry, unless the user asks for several. Then one for each, eight at most.
- The user can name others of the card by title, number or what is in them, to take something over from them.{wording}"""
MOST_SMART = 8


def _json_in(text: str) -> Any:
    """The first object or list in an answer, whatever the model wrote around it."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    for m in re.finditer(r"[{\[]", text):
        with suppress(ValueError):
            return json.JSONDecoder(strict=False).raw_decode(text, m.start())[0]
    return None


def _smart_sets(answer: str, editing: bool, presets: list[dict], tags: set[str]) -> list[dict]:
    """What the model wrote, as sets. What it got wrong is left out where the rest still makes sense."""
    found, key = _json_in(answer), "instruction" if editing else "positive"
    found = found.get("sets", found) if isinstance(found, dict) else found
    names, out = {str(p.get("name") or "").lower(): p["name"] for p in presets if p.get("name")}, []
    for raw in found if isinstance(found, list) else [found]:
        if not isinstance(raw, dict):
            continue
        raw = {key if k in ("prompt", "positive", "instruction") else k: v for k, v in raw.items()}
        one: dict = {}
        for k, v in raw.items():
            if k in ("title", key, "size", "quality", "preset", "seed", "count", "pictures" if editing else "negative"):
                with suppress(PluginError):
                    one |= _fields({k: v}, "A set", EDIT_SAYS if editing else SAYS)
        if "preset" in one and not (name := names.get(one["preset"].lower())):
            del one["preset"]
        elif "preset" in one:
            one["preset"] = name
        if "pictures" in one and not (one["pictures"] and set(one["pictures"]) <= tags):
            del one["pictures"]
        if set(one) - {"title"}:
            out.append(one)
    return out[:MOST_SMART]


async def think(data: dict, settings: dict, ask: Any) -> dict:
    """ "Smart" in a card with sets: new sets from what the user wants different in the selected one. ui.js adds them."""
    settings = offered(settings)
    editing, wish = data.get("edit") is True, str(data.get("wish") or "").strip()[:4000]
    given = [s for s in data.get("sets") or [] if isinstance(s, dict)][:60]
    at = next((n for n, s in enumerate(given) if s.get("title") == data.get("open")), None)
    if not wish or at is None:
        raise PluginError("Say what should be different.")
    presets = [settled(p) for p in (edit_presets(settings) if editing else settings.get("presets") or [])]
    key, what = ("instruction", "instruction") if editing else ("prompt", "prompt")
    kinds = {p.get("kind") or "" for p in presets}
    style = _listed(presets, EDIT_STYLE if editing else STYLE, "" if editing else OTHERS) if len(kinds) > 1 else ""
    sizes = _size_names(presets, settings)
    system = SMART.format(
        what=what,
        a="an" if editing else "a",
        key=key,
        generator="editor" if editing else "generator",
        more="`pictures` (their ids, the one to change first), "
        if editing
        else "`negative` (what to keep out, all of it), ",
        sizes=f"; the list has {sizes}" if sizes else "",
        qualities=", ".join(f"“{q}”" for q in _qualities(presets or [{}], settings)) or "none here",
        presets=", ".join(f"“{p['name']}”" for p in presets if p.get("name")) or "none here",
        wording=f"\n- With another preset, word it for that type of model:\n{style}" if style else "",
    )

    def told_of(n: int, s: dict) -> str:
        text = str(s.get("positive") or "")
        shown = {
            "title": s.get("title"),
            key: text if n == at or len(text) <= 1500 else text[:1500] + " …",
            **{
                k: s[k]
                for k in ("negative", "size", "quality", "preset", "seed", "count", "pictures")
                if s.get(k) not in (None, "", [])
            },
        }
        return f"{n + 1}. {json.dumps(shown, ensure_ascii=False)}"

    asked = (
        "The card:\n"
        + "\n".join(told_of(n, s) for n, s in enumerate(given))
        + f"\n\nSelected: {at + 1}, “{given[at].get('title')}”\n\nWhat the user wants: {wish}"
    )
    tags = {str(t) for s in given for t in s.get("pictures") or []}
    for _ in range(2):
        if sets := _smart_sets(await ask(system, asked), editing, presets, tags):
            return {"sets": sets}
    raise PluginError(
        "The model did not answer with a prompt that can be used. Try it again, or say it in another way."
    )


def write(wish: Wish) -> tuple[str, str]:
    """The block for /forge:gen and /forge:edit, from what the user wrote after it."""
    text = _said(wish, "text")
    if wish.tool == "gen":
        text, _, negative = (re.split(r"(?:^|\s)(negative(?: prompt)?:)\s*", text, maxsplit=1, flags=re.I) + ["", ""])[
            :3
        ]
        words = re.findall(r"[^\W_][\w'’-]*", text)
        title = " ".join(words[:6]).capitalize()[:60] or "Image prompt"
        return "forgeui", "\n".join(
            [
                *([f"<id>{'-'.join(words[:3]).lower()[:60]}</id>"] if words else []),
                f"<title>{title}</title>",
                f"<positive>\n{text.strip().strip(',')}\n</positive>",
                *([f"<negative>\n{negative.strip()}\n</negative>"] if negative.strip() else []),
            ]
        )
    if wish.tool == "on":
        return "forgeui", _card_of(wish, text)
    if not edit_presets(wish.settings):
        raise PluginError(NO_PRESET)
    text = re.sub(r"#img(?=\d)", "#img:", text)
    known, named = {p["tag"] for p in wish.pictures}, []

    def name(m: re.Match) -> str:
        if (tag := _exact(m[1].lower(), known)) not in known:
            raise PluginError(
                f"There is no picture #{tag} in this chat, or it made several and needs a number, such as #{tag}.1."
            )
        named.append(tag) if tag not in named else None
        return f"image {named.index(tag) + 1}"

    said = re.sub(r"#((?:img|forge):[^\W_][\w-]*(?:\.\d+)?)", name, text)
    if len(named) == 1 and not wish.args["attached"]:
        said = re.sub(
            r"#(?:img|forge):[^\W_][\w-]*(?:\.\d+)?\s*", "", text
        ).strip()  # There is only one, so the instruction needs no name for it.
    tags = [*named, *(t for t in wish.args["attached"] if t not in named)] or [p["tag"] for p in _latest(wish)[-1:]]
    if not tags:
        raise PluginError("There is no picture in this chat yet. Attach one, or make one with /forge:gen.")
    words = said.split()
    return "forgeedit", "\n".join(
        [
            f"<title>{' '.join(words[:6])[:60] or 'Edit'}</title>",
            f"<picture>{' '.join(f'#{t}' for t in tags[:4])}</picture>",
            f"<edit>\n{said}\n</edit>",
        ]
    )


def _card_of(wish: Wish, tag: str) -> str:
    """A card with what one picture was made with, to change it from there."""
    wish.args["from"] = tag.strip() or "latest"
    was = _source(wish)
    label = next((e.get("label") for e in wish.made if e.get("tag") == _run_of(wish, was["tag"])), "") or "Image prompt"
    own = settled(next((p for p in wish.settings["presets"] if p["id"] == was["preset"]), {}))
    usual = tuple(int(own.get(k, wish.settings[k])) for k in ("width", "height"))
    scene = re.fullmatch(r"forge:(.+?)-\d+(?:\.\d+)?", was["tag"])

    def clean(said):
        return re.sub(r"</?(id|title|positive|negative|ideas|preset|seed|size|quality|set)\b", "", said, flags=re.I)

    return "\n".join(
        [
            *([f"<id>{scene[1]}</id>"] if scene else []),
            f"<title>{clean(label)}</title>",
            f"<positive>\n{clean(was['positive'])}\n</positive>",
            *([f'<negative type="{was["type"]}">\n{clean(was["negative"])}\n</negative>'] if was["negative"] else []),
            *([f"<preset>{was['preset']}</preset>"] if was["preset"] else []),
            *([f"<size>{was['size'][0]}x{was['size'][1]}</size>"] if was["size"] and was["size"] != usual else []),
            *([f"<seed>{was['seed']}</seed>"] if was["seed"] is not None else []),
        ]
    )


def tool(wish: Wish) -> Reply:
    reply = _answer(wish)
    reply.keep = _kept(wish)
    return reply


def _answer(wish: Wish) -> Reply:
    if wish.tool == "read_preset_guide":
        return _guide(wish)
    if wish.tool == "read_image_guide":
        return _image_guide(wish)
    if other := {"last_pictures": _last_pictures, "wait_for_picture": _wait, "view_picture": _view}.get(wish.tool):
        return other(wish)
    if wish.tool in ("edit_image", "list_presets"):
        return _edit(wish) if wish.tool == "edit_image" else _presets(wish)
    if _by_sets(wish):
        return _start_sets(wish)
    title, positive, negative = _said(wish, "title")[:100] or "Image", _said(wish, "positive"), _said(wish, "negative")
    if not positive:
        raise PluginError(NO_PROMPT)
    way = WAYS.get(wish.settings["direct"]) or next(iter(wish.answers.get("way") or []), "show")
    preset = (
        next(iter(wish.answers.get("preset") or []), "")
        or _named_preset(wish, wish.settings["presets"])
        or _last_preset(wish)
    )
    size, hr = _wished(wish, preset), asks_hr(_said(wish, "size"))
    seed = (
        next(
            (e["data"]["Seed"] for e in reversed(wish.made) if isinstance((e.get("data") or {}).get("Seed"), int)), None
        )
        if wish.args.get("same_seed") is True
        else None
    )
    block = "\n".join(
        [
            *([f"<id>{name}</id>"] if (name := _said(wish, "id")[:60]) else []),
            f"<title>{title}</title>",
            f"<positive>\n{positive}\n</positive>",
            *([f"<negative>{negative}</negative>"] if negative else []),
            *([f"<preset>{preset}</preset>"] if preset else []),
            *(f"<{k}>{said}</{k}>" for k in ("size", "quality") if (size or hr) and (said := _said(wish, k))),
            *([f"<seed>{seed}</seed>"] if seed is not None else []),
        ]
    )
    own = settled(next((p for p in wish.settings["presets"] if p["id"] == preset), {}))
    made = f" Its size is {_size_in(dict(zip(('width', 'height'), size, strict=True)) if size else own, wish.settings)}{'' if size else ', from the preset'}{', before the hires fix' if hr or own.get('hires') else ''}."
    if way == "show":
        return Reply(
            "The user sees the prompt with buttons to change it and to start the image. Nothing is generated yet. Do not write the prompt again."
            + made,
            ("forgeui", block),
        )
    data = {
        "negative": negative,
        "type": "append",
        "preset": preset,
        **({"id": name} if name else {}),
        **({"seed": seed} if seed is not None else {}),
        **({"width": size[0], "height": size[1]} if size else {}),
        **({"hires": "on"} if hr else {}),
    }
    return Reply(
        "It is queued as {id}."
        + made
        + " The image appears in the chat by itself when it is finished, "
        + ("and you are then asked to review it. " if way == "review" else "for the user only. ")
        + "You cannot see it yet, so do not describe it. Do not write the prompt again. Say in one short sentence what you changed or made.",
        ("forgeui", block),
        Start(way, positive, title, title, data),
    )


# --- the card as data, for programs that cannot run ui.js ------------------
# The same card as `Prompt` and `Start` there, with the same names in the state, so a change made in one is there in the other. What only ui.js knew about "Generate" is here
# once more: tests/test_forge_panel.py presses both and compares what they start.

CARD_TAGS = "id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set"
CARD_TAG = re.compile(rf"<({CARD_TAGS})\b([^>]*)>([\s\S]*?)(?:</\1\s*>|(?=<(?:{CARD_TAGS})\b)|\Z)", re.I)
TYPES = {"append": "after the preset's", "prepend": "before the preset's", "set": "instead of the preset's"}
HIRES_FIELDS = (
    ("hires_scale", "Upscale by", False),
    ("denoising", "Denoising", False),
    ("hires_steps", "Hires steps", True),
    ("hires_cfg", "Hires CFG", False),
)
SOURCE, MOST_PICTURES = (
    "auto:source",
    4,
)  # Of an edit: the quality that keeps the picture as large as it is, and as many pictures as the models can take.
OWN = "own"  # In place of a listed size or hires fix: what was typed.


def _read_set(body: str) -> dict | None:
    """What stands in one <set>, or None when it cannot be read. `readSet` in ui.js does the same."""
    try:
        raw = json.loads(body)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    out = {k: raw[k].strip() for k in SAYS if isinstance(raw.get(k), str) and raw[k].strip()}
    for key, least in (("seed", 0), ("count", 1)):
        if re.fullmatch(r"\d{1,10}", str(raw.get(key, ""))) and least <= int(raw[key]) < 2**32:
            out[key] = int(raw[key])
    if isinstance(raw.get("replace"), dict) and (
        pairs := {old.strip(): str(new or "").strip() for old, new in raw["replace"].items() if old.strip()}
    ):
        out["replace"] = pairs
    return out


def _read_edit(body: str) -> dict | None:
    """The same for a set of an edit, `readEdit` in ui.js."""
    if (out := _read_set(body)) is None:
        return None
    raw = json.loads(body)
    out.pop("positive", None)
    if isinstance(said := raw.get("instruction"), str) and said.strip():
        out["instruction"] = said.strip()
    named = raw.get("pictures")
    if tags := _tags_in(" ".join(p for p in (named if isinstance(named, list) else [named]) if isinstance(p, str))):
        out["pictures"] = tags
    return out


def _tags_in(text: str) -> list[str]:
    return [m.lower() for m in re.findall(r"#?([a-z][\w-]*:[^\W_][\w-]*(?:\.\d+)?)", text, re.I)]


def _in_tags(text: str, read: Any) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """What stands between the tags of a card, each with what else is in its tag, and the sets. One set that cannot be read is no set."""
    found, sets = {}, []
    for m in CARD_TAG.finditer(tidied(text)):
        name, more, body = m[1].lower(), m[2], m[3]
        if name != "set":
            found.setdefault(
                "picture" if name == "pictures" else name, (re.sub(r"</?[a-z]*$", "", body, flags=re.I).strip(), more)
            )
        elif body.strip() and (re.search(r"</set\s*>$", m[0], re.I) or read(body) is not None):
            sets.append(body.strip())
    return found, [] if len(sets) == 1 and read(sets[0]) is None else sets


def edit_in(text: str) -> dict | None:
    """What stands in a forgeedit block, or None without tags. `parseEdit` and `view` in ui.js do the same."""
    found, sets = _in_tags(text, _read_edit)
    if not found:
        return None
    said = lambda key: found.get(key, ("", ""))[0]  # noqa: E731
    card = {
        "title": said("title") or "Edit",
        "instruction": said("edit"),
        "pictures": _tags_in(said("picture")),
        **{k: said(k) for k in ("preset", "size", "quality")},
        "seed": said("seed") if re.fullmatch(r"\d+", said("seed")) else "",
        "count": 0,
        "sets": sets,
    }
    if len(sets) == 1:  # One set is the same as none.
        run = edits_of(
            {k: card[k] for k in ("instruction", "pictures", "size", "quality", "preset") if card[k]},
            [_read_edit(sets[0])],
        )[0]
        if not run["missing"]:
            card |= {
                "instruction": run["instruction"],
                "pictures": run["pictures"],
                **{k: str(run[k]) for k in ("size", "quality", "preset", "seed") if k in run},
                "count": min(run["count"], 16) if run.get("count", 0) > 1 else 0,
                "sets": [],
            }
    return card


def card_in(text: str) -> dict | None:
    """What stands in a forgeui block, or None without tags. `parse` and `view` in ui.js do the same."""
    found, sets = _in_tags(text, _read_set)
    if not found:
        return None
    said = lambda key: found.get(key, ("", ""))[0]  # noqa: E731
    kind = TYPE.search(found.get("negative", ("", ""))[1])
    card = {
        "title": said("title") or "Image prompt",
        "positive": said("positive"),
        "negative": said("negative"),
        "type": kind[1].lower() if kind else "append",
        "id": re.sub(r"[\s_]+", "-", said("id").strip().lower()),
        "preset": said("preset"),
        "seed": said("seed") if re.fullmatch(r"\d+", said("seed")) else "",
        "size": said("size"),
        "quality": said("quality"),
        "count": 0,
        "sets": sets,
        "ideas": [i for part in re.split(r"[|\n]", said("ideas")) if (i := re.sub(r"^[-*\s]+", "", part).strip())][:6],
    }
    if len(sets) == 1 and (alone := _read_set(sets[0])) is not None:  # One set is the same as none.
        run = runs_of({k: card[k] for k in ("positive", "negative", "size", "quality", "preset") if card[k]}, [alone])[
            0
        ]
        if not run["missing"]:
            card |= {
                "positive": run["positive"],
                **{k: str(run[k]) for k in ("negative", "size", "quality", "preset", "seed") if k in run},
                "count": run.get("count", 0) if run.get("count", 0) > 1 else 0,
                "sets": [],
            }
    return card


def _half_up(n: float) -> int:
    """As Math.round does it."""
    return math.floor(n + 0.5)


def _typed(value: Any) -> float | None:
    """A number that is kept as text, as somebody typed it."""
    try:
        n = (
            float(str(value).strip().replace(",", "."))
            if isinstance(value, str | int | float) and str(value).strip()
            else math.nan
        )
    except ValueError:
        return None
    return (int(n) if n == int(n) else n) if math.isfinite(n) else None


def _by_quality(size: tuple[int, int], quality: dict | None, of: dict, listed: bool) -> tuple[int, int]:
    """`sized` in ui.js: a listed size is made for the quality marked as `base`, so the others go from there. Any other size goes by its area."""
    if not (quality or {}).get("megapixels") or (listed and quality.get("base")):
        return size
    base = next((q.get("megapixels") for q in of.get("qualities") or [] if q.get("base")), None) if listed else None
    by, step = math.sqrt(quality["megapixels"] / (base or size[0] * size[1] / 1e6)), of.get("step") or 64
    return tuple(min(4096, max(64, _half_up(side * by / step) * step)) for side in size)


def _preset_said(presets: list[dict], said: str) -> str | None:
    """`presetNamed` in ui.js: “Klein 4B” is enough for “Flux: Klein 4B”, as long as no other one fits too."""
    plain = lambda text: str(text or "").strip().strip("\"'“”").lower()  # noqa: E731
    if not (wanted := plain(said)):
        return None
    exact = next((p for p in presets if p["id"] == said.strip()), None) or next(
        (p for p in presets if plain(p.get("name")) == wanted), None
    )
    near = [p for p in presets if (name := plain(p.get("name"))) and (wanted in name or name in wanted)]
    return exact["id"] if exact else near[0]["id"] if len(near) == 1 else None


def _card(view: View, card: dict) -> dict:
    """All a card comes to: what counts now for each field, and the `data` of its job."""
    title, s = card["title"], view.settings
    kept = lambda name, usual=None: view.state.get(f"{title}: {name}", usual)  # noqa: E731
    text_of = lambda name, usual: v if isinstance(v := kept(name), str) else usual  # noqa: E731
    text, negative = text_of("prompt", card["positive"]), text_of("negative", card["negative"])
    kind = v if (v := kept("type")) in TYPES else card["type"]
    presets, notes = s.get("presets") or [], []
    # A card shows what it was made with, whatever is picked further down later.
    used = next((e.get("data") or {} for e in reversed(view.made) if e.get("source") == title), {}).get("Preset")
    named, known = _preset_said(presets, card["preset"]), {"", *(p["id"] for p in presets)}
    pick = next(
        (
            id
            for id in (
                kept("preset"),
                named,
                next((p["id"] for p in presets if used and p.get("name") == used), None),
                s.get("default_preset") or None,
            )
            if id is not None and id in known
        ),
        presets[0]["id"] if presets else "",
    )
    preset = settled(next((p for p in presets if p["id"] == pick), {})) if pick else {}
    if card["preset"] and not named:
        notes.append(
            f"There is no preset “{card['preset'][:80]}”, so this takes "
            + (f"“{preset.get('name')}”." if preset else "none.")
        )

    of = sizes_for(preset.get("kind", ""), s.get("sizes") or [])
    sizes = [x for x in of.get("sizes") or [] if x.get("label") and x.get("width") and x.get("height")]
    qualities = [q for q in of.get("qualities") or [] if q.get("label") and q.get("megapixels")]
    size, usual = (
        text_of("size", "asked"),
        (int(preset.get("width", s["width"])), int(preset.get("height", s["height"]))),
    )
    most = s.get("megapixels") or MEGAPIXELS
    try:
        wish = wished(card["size"], usual, s.get("sizes") or [], preset.get("kind", ""), most)
    except PluginError:
        wish = None
        notes.append(
            f"The model asked for the size “{card['size'][:40]}”, which is not possible here, so this takes that of the preset."
        )
    listed, own_size = next((x for x in sizes if x["label"] == size), None), text_of("own size", "")
    own = (
        tuple(min(4096, max(64, _half_up(int(n) / 8) * 8)) for n in m.groups())
        if (m := re.fullmatch(r"\s*(\d{2,4})\s*[x×*, ]\s*(\d{2,4})\s*", own_size, re.I))
        else None
    )
    start = (
        (wish or usual)
        if size == "asked"
        else (listed["width"], listed["height"])
        if listed
        else own
        if size == OWN and own
        else usual
    )
    in_list = bool(listed) or any((x["width"], x["height"]) == start for x in sizes)
    if flipped := kept("flipped") is True and size != OWN:
        start = start[::-1]
    asked = (
        next((q for q in qualities if _plain(q["label"]) == _plain(card["quality"])), None) if card["quality"] else None
    )
    asks = asked if asked and not asked.get("base") and not (size == "asked" and _is_exact(card["size"])) else None
    large = _by_quality(start, asks, of, in_list)
    if not_so := bool(card["quality"].strip()) and not asked or bool(asks) and large[0] * large[1] > most * 1e6:
        if text_of("quality", "asked") == "asked":
            notes.append(
                f"The model asked for the quality “{card['quality'][:40]}”, which is not possible here, so this takes the usual one."
            )
    quality = text_of("quality", "asked")
    better = (
        asks if quality == "asked" and not not_so else next((q for q in qualities if q["label"] == quality), None)
    ) or (next((q for q in qualities if q.get("base")), None) if in_list else None)
    final = _by_quality(start, better, of, in_list)

    hr = asks_hr(card["size"])
    hires, typed = text_of("hires", "asked"), kept("own hires") if isinstance(kept("own hires"), dict) else {}
    own_hires = {
        k: min(high, max(low, _half_up(n) if k == "hires_steps" else n))
        for k, (low, high) in HIRES.items()
        if (n := _typed(typed.get(k))) is not None
    }
    if isinstance(typed.get("upscaler"), str) and typed["upscaler"]:
        own_hires["upscaler"] = typed["upscaler"]
    quick = [q for q in s.get("quick_hires") or [] if q.get("name")]
    hires = (
        "asked"
        if hires == "asked" and hr
        else hires
        if hires in ("on", "off", OWN) or any(q["id"] == hires for q in quick)
        else ""
    )

    seed, vary = text_of("seed", card["seed"]), _typed(text_of("variation", ""))
    count, batch = (
        text_of(key, usual)
        for key, usual in (
            ("batches", str(card["count"]) if card["count"] else ""),
            ("batch size", "1" if card["count"] else ""),
        )
    )
    data = {
        **({"id": card["id"]} if card["id"] else {}),
        "negative": negative,
        "type": kind,
        "edited": (text, negative, kind) != (card["positive"], card["negative"], card["type"]),
        "preset": pick,
        **{key: int(value) for key, value in (("seed", seed), ("count", count), ("batch", batch)) if value.isdecimal()},
        **({} if vary is None else {"variation": min(1, vary)}),
        **({"width": final[0], "height": final[1]} if final != usual else {}),
        **({"hires": own_hires if hires == OWN else "on" if hires == "asked" else hires} if hires else {}),
    }
    return {
        "title": title,
        "text": text,
        "negative": negative,
        "type": kind,
        "presets": presets,
        "preset": preset,
        "pick": pick,
        "notes": notes,
        "data": data,
        "usual": usual,
        "wish": wish,
        "size": size if listed or size == OWN or (size == "asked" and wish) else "",
        "sizes": sizes,
        "qualities": qualities,
        "better": better,
        "start": start,
        "in_list": in_list,
        "of": of,
        "final": final,
        "own_size": own_size,
        "flipped": flipped,
        "size_problem": size == OWN and bool(own_size.strip()) and not own,
        "hires": hires,
        "hr": hr,
        "quick": quick,
        "typed": typed,
        "seed": seed,
        "variation": vary,
        "count": count,
        "batch": batch,
    }


def _edit_card(view: View, card: dict) -> dict:
    """The same for an edit, `Edit` in ui.js."""
    title, s = card["title"], view.settings
    kept = lambda name, usual=None: view.state.get(f"{title}: {name}", usual)  # noqa: E731
    text_of = lambda name, usual: v if isinstance(v := kept(name), str) else usual  # noqa: E731
    text, notes = text_of("instruction", card["instruction"]), []
    named = kept("which") if isinstance(kept("which"), list) else card["pictures"]
    named, picks = (
        [t for t in named if isinstance(t, str)][:8],
        kept("pictures") if isinstance(kept("pictures"), dict) else {},
    )
    found = []
    for tag in named:
        images = [p for p in view.pictures if p["tag"] == tag] or [p for p in view.pictures if p["run"] == tag]
        found.append(
            {
                "tag": tag,
                "images": images,
                "one": next((p for p in images if p["tag"] == picks.get(tag)), images[0] if len(images) == 1 else None),
            }
        )

    able = edit_presets(s)
    by = lambda name: next((p["id"] for p in able if name and p.get("name") == name), None)  # noqa: E731
    used = next((e.get("data") or {} for e in reversed(view.made) if e.get("source") == title), {}).get("Preset")
    wanted, from_ = (
        _preset_said(able, card["preset"]),
        (found[0]["one"] or (found[0]["images"] or [{}])[0]).get("data", {}).get("Preset") if found else None,
    )
    preset = (
        chosen(
            able,
            *(
                id
                for id in (kept("preset"), wanted, by(used), s.get("default_edit"), by(from_))
                if any(p["id"] == id for p in able)
            ),
        )
        or {}
    )
    if able and card["preset"] and not wanted:
        notes.append(f"There is no preset “{card['preset'][:80]}” that can edit, so this takes “{preset.get('name')}”.")

    of = sizes_for(preset.get("kind", ""), s.get("sizes") or [])
    qualities, sizes = (
        [q for q in of.get("qualities") or [] if q.get("label") and q.get("megapixels")],
        [x for x in of.get("sizes") or [] if x.get("label") and x.get("width") and x.get("height")],
    )
    said, picked = _plain(card["quality"]), text_of("quality", "asked")
    quality = (
        picked
        if picked != "asked"
        else SOURCE
        if said == "source"
        else next((q["label"] for q in qualities if said and _plain(q["label"]) == said), "")
    )
    better = (
        {"megapixels": "source"} if quality == SOURCE else next((q for q in qualities if q["label"] == quality), None)
    )
    if picked == "asked" and said and not better:
        notes.append(
            f"The model asked for the quality “{card['quality'][:40]}”, which is not possible here, so this takes the usual one."
        )

    real = view.measure(found[0]["one"]["tag"]) if found and found[0]["one"] else None
    size, wish = text_of("size", "asked"), None
    if real:
        try:
            wish = wished(
                card["size"],
                edit_size(*real),
                s.get("sizes") or [],
                preset.get("kind", ""),
                s.get("megapixels") or MEGAPIXELS,
            )
        except PluginError:
            if size == "asked":
                notes.append(
                    f"The model asked for the size “{card['size'][:40]}”, which is not possible here, so it stays as the picture is."
                )
    listed = next((x for x in sizes if x["label"] == size), None)
    other = wish if size == "asked" else (listed["width"], listed["height"]) if listed else None
    in_list, exact = (
        bool(other) and any((x["width"], x["height"]) == tuple(other) for x in sizes),
        size == picked == "asked" and _is_exact(card["size"]),
    )

    def sized(q: dict | None) -> tuple[int, int] | None:
        """How large it gets in this quality."""
        if other:
            return tuple(
                max(64, _half_up(n / SIDE) * SIDE)
                for n in _by_quality(
                    tuple(other), None if exact or (q or {}).get("megapixels") == "source" else q, of, in_list
                )
            )
        return edit_size(*real, (q or {}).get("megapixels")) if real else None

    seed, count, final = (
        text_of("seed", card["seed"]),
        text_of("batches", str(card["count"]) if card["count"] else ""),
        sized(better),
    )
    scene = re.match(r"forge:(.+?)-\d+(?:\.\d+)?$", found[0]["tag"]) if found else None
    data = {
        "preset": preset.get("id", ""),
        **({"id": scene[1]} if scene else {}),
        **{key: int(value) for key, value in (("seed", seed), ("count", count)) if value.isdecimal()},
        **(
            {"width": final[0], "height": final[1]} if other else {"megapixels": better["megapixels"]} if better else {}
        ),
    }
    return {
        "title": title,
        "text": text,
        "named": named,
        "found": found,
        "able": able,
        "preset": preset,
        "notes": notes,
        "sizes": sizes,
        "qualities": qualities,
        "size": size if listed or (size == "asked" and wish) else "",
        "wish": wish,
        "other": other,
        "quality": quality if better and not (other and quality == SOURCE) else "",
        "sized": sized,
        "final": final,
        "seed": seed,
        "count": count,
        "data": data,
    }


def _times(size: tuple[int, int]) -> str:
    return f"{size[0]} × {size[1]}"


def _facts_of(now: dict, settings: dict) -> dict[str, str]:
    """What it comes to, as below the card on the page."""
    preset = preset_of(Job("generate", None, [], settings, now["data"]))
    get = lambda key: preset.get(key, settings.get(key))  # noqa: E731
    w, h = now["final"]
    size = _times((w, h))
    if preset.get("hires"):
        x, y, by = preset.get("hires_width") or 0, preset.get("hires_height") or 0, preset.get("hires_scale", 2)
        size += f" → {_times(tuple(rounded(n) for n in ((x or y * w / h, y or x * h / w) if x or y else (w * by, h * by))))}"
    out = {
        "Preset": now["preset"].get("name") or "None",
        "Size": size,
        "Steps": f"{get('steps'):g}",
        "CFG": f"{get('cfg'):g}",
    }
    if preset.get("frames", 1) > 1:
        out["Frames"] = f"{preset['frames']:g}"
    if (vary := now["data"].get("variation", preset.get("variation", 0))) > 0:
        out["Variation"] = f"{vary:g}"
    count, batch = (now["data"].get(key) or preset.get(key) or 1 for key in ("count", "batch"))
    if count * batch > 1 and not preset.get("frames", 1) > 1:
        out["Pictures"] = f"{count} × {batch}" if min(count, batch) > 1 else str(max(count, batch))
    return out


@lru_cache(maxsize=1)
def _of_page() -> tuple[dict, ...]:
    return tuple(json.loads(Path(__file__).with_name("plugin.json").read_text(encoding="utf-8"))["ui"]["actions"])


def _buttons(component: str | None, off: str) -> list[Action]:
    """Those the page has at this card, the main one first."""
    return [
        Action(a["id"], a["label"], a.get("hint", ""), main=not n, off=off)
        for n, a in enumerate(a for a in _of_page() if a.get("for") == component)
    ]


def _option(value: str, label: str, hint: str = "", group: str = "") -> dict[str, str]:
    return {"value": value, "label": label, **({"hint": hint} if hint else {}), **({"group": group} if group else {})}


def _last_seed(view: View, title: str) -> int | None:
    return next(
        (
            e["data"]["Seed"]
            for e in reversed(view.made)
            if e.get("source") == title and e["status"] == "done" and "Seed" in (e.get("data") or {})
        ),
        None,
    )


def _keep(last: int | None, seed: str, why: str) -> list[Action]:
    return (
        [Action("keep_seed", "Keep the last seed", f"{last}, {why}", more=True)]
        if last is not None and seed != str(last)
        else []
    )


def _image_fields(view: View, now: dict) -> tuple[list, dict[str, str], str]:
    """(what stands in the card, the facts, why it cannot be started)."""
    title, s, preset = now["title"], view.settings, now["preset"]
    key = lambda name: f"{title}: {name}"  # noqa: E731
    option = _option
    shape = lambda label: re.split(r"\s[—–-]\s", label)[0]  # noqa: E731
    shapes = [shape(x["label"]) for x in now["sizes"]]
    better, start, usual = now["better"], now["start"], now["usual"]
    body: list = [
        Field("long", key("prompt"), "Prompt", now["text"], rows=6, placeholder="What the image should show"),
        Field(
            "long",
            key("negative"),
            "Negative prompt",
            now["negative"],
            rows=2,
            empty=True,
            hint="What to keep out, besides what the preset has",
        ),
    ]
    if now["negative"]:
        body.append(Field("choice", key("type"), "Goes", now["type"], options=[option(k, v) for k, v in TYPES.items()]))
        if float(preset.get("cfg", s["cfg"])) <= 1:
            body.append(Element("text", "At CFG 1, what to keep out does nothing.", tone="muted"))
    if now["presets"]:
        body.append(
            Field(
                "choice",
                key("preset"),
                "Preset",
                now["pick"],
                options=[
                    *(option(p["id"], p.get("name") or "Without a name", p.get("kind", "")) for p in now["presets"]),
                    option("", "No preset"),
                ],
            )
        )
    if now["sizes"]:
        body.append(
            Field(
                "choice",
                key("size"),
                "Size",
                now["size"],
                hint="Before the hires fix",
                options=[
                    *([option("asked", "As the model chose", _times(now["wish"]))] if now["wish"] else []),
                    option("", "As the preset", _times(usual)),
                    *(
                        option(
                            x["label"],
                            x["label"],
                            _times(_by_quality((x["width"], x["height"]), better, now["of"], True)),
                            shape(x["label"]) if shapes.count(shape(x["label"])) > 1 else "",
                        )
                        for x in now["sizes"]
                    ),
                    option(OWN, "Another size"),
                ],
            )
        )
        if now["size"] == OWN:
            body.append(
                Field(
                    "text",
                    key("own size"),
                    "Width and height",
                    now["own_size"],
                    placeholder="960x1680",
                    limit=14,
                    empty=True,
                    problem="Write it like 960x1680. Until then it is that of the preset."
                    if now["size_problem"]
                    else "",
                )
            )
    if now["size"] != OWN and start[0] != start[1]:
        body.append(
            Field(
                "switch",
                key("flipped"),
                "Flip width and height",
                now["flipped"],
                hint=f"Now {_times(now['final'])}",
            )
        )
    if now["qualities"]:
        body.append(
            Field(
                "choice",
                key("quality"),
                "Quality",
                (better or {}).get("label", ""),
                hint="More pixels take longer and need more memory",
                options=[
                    *(
                        []
                        if now["in_list"] and any(q.get("base") for q in now["qualities"])
                        else [option("", "As it is")]
                    ),
                    *(
                        option(q["label"], q["label"], _times(_by_quality(start, q, now["of"], now["in_list"])))
                        for q in now["qualities"]
                    ),
                ],
            )
        )
    body.append(
        Field(
            "choice",
            key("hires"),
            "Hires fix",
            now["hires"],
            hint="Makes the picture larger in a second pass",
            options=[
                *([option("asked", "As the model chose", "on")] if now["hr"] else []),
                option("", "As the preset", "on" if preset.get("hires") else "off"),
                *([] if preset.get("hires") else [option("on", "On")]),
                option("off", "Off"),
                *(option(q["id"], q["name"]) for q in now["quick"]),
                option(OWN, "Custom"),
            ],
        )
    )
    if now["hires"] == OWN:
        fixed = preset.get("hires") and (preset.get("hires_width") or preset.get("hires_height"))
        for name, label, whole in HIRES_FIELDS:
            low, high = HIRES[name]
            body.append(
                Field(
                    "number",
                    key("own hires"),
                    label,
                    _typed(now["typed"].get(name)),
                    part=name,
                    usual=preset.get(
                        name, {"hires_scale": "fixed" if fixed else 2, "denoising": 0.6}.get(name, "same")
                    ),
                    min=low,
                    max=high,
                    whole=whole,
                    empty=True,
                    as_text=True,
                )
            )
        there = view.choices.get("upscalers") or [
            x["upscaler"] for x in (*now["presets"], *now["quick"]) if x.get("upscaler")
        ]
        picked = now["typed"].get("upscaler") or ""
        body.append(
            Field(
                "choice",
                key("own hires"),
                "Upscaler",
                picked,
                part="upscaler",
                options=[
                    option("", "As the preset", preset.get("upscaler") or "Latent"),
                    *(option(u, u) for u in dict.fromkeys([*there, *([picked] if picked else [])])),
                ],
            )
        )
    last = _last_seed(view, title)

    def number(name, label, value, usual_, most, whole=True, hint=""):
        return Field(
            "number",
            key(name),
            label,
            _typed(value),
            usual=usual_,
            min=0 if name in ("seed", "variation") else 1,
            max=most,
            whole=whole,
            empty=True,
            as_text=True,
            hint=hint,
        )

    body += [
        number(
            "seed",
            "Seed",
            now["seed"],
            preset.get("seed", "random"),
            4294967295,
            hint="The same seed gives the same picture again"
            + (f". The last one was {last}" if last is not None else ""),
        ),
        number(
            "variation",
            "Variation",
            now["variation"],
            preset.get("variation", 0),
            1,
            False,
            "Mixes in the noise of a second seed, from 0 to 1",
        ),
        number(
            "batches",
            "Batches",
            now["count"],
            preset.get("count", 1),
            16,
            hint="One after another, each with another seed",
        ),
        *(
            []
            if preset.get("frames", 1) > 1
            else [
                number(
                    "batch size",
                    "Batch size",
                    now["batch"],
                    preset.get("batch", 1),
                    8,
                    hint="Made at once. Takes more memory",
                )
            ]
        ),
        *(Element("text", note, tone="muted") for note in now["notes"]),
    ]
    facts_ = _facts_of(now, s)
    body.append(Element("facts", facts=facts_))
    return body, facts_, "" if now["text"].strip() else "There is no prompt yet."


def _edit_fields(view: View, now: dict) -> tuple[list, dict[str, str], str]:
    title = now["title"]
    key = lambda name: f"{title}: {name}"  # noqa: E731
    found, preset, sized, last = now["found"], now["preset"], now["sized"], _last_seed(view, title)
    sized_ = lambda q: _times(size) if (size := sized(q)) else ""  # noqa: E731
    several = len(found) > 1
    body: list = (
        [
            Element(
                "pictures",
                pictures=[
                    {
                        "tag": p["one"]["tag"],
                        "label": (f"Image {n}: " if several else "") + p["one"]["label"],
                        "url": p["one"]["url"],
                    }
                    for n, p in enumerate(found, 1)
                    if p["one"]
                ],
            )
        ]
        if any(p["one"] for p in found)
        else []
    )
    body.append(
        Field(
            "picture",
            key("which"),
            "Pictures",
            now["named"],
            most=MOST_PICTURES,
            hint="The first one is changed. The others are image 2, image 3 and so on in the instruction, to take something from.",
        )
    )
    for n, p in enumerate(found):
        if len(p["images"]) > 1 and p["tag"] not in [q["tag"] for q in found[:n]]:
            body.append(
                Field(
                    "choice",
                    key("pictures"),
                    f"Which one of #{p['tag']}",
                    p["one"]["tag"] if p["one"] else "",
                    part=p["tag"],
                    options=[_option(i["tag"], f"#{i['tag']}") for i in p["images"]],
                    problem="" if p["one"] else "It has several pictures. Choose one.",
                )
            )
        elif not p["images"]:
            body.append(Element("text", f"There is no finished picture #{p['tag']} in this chat.", tone="bad"))
    body.append(
        Field(
            "long",
            key("instruction"),
            "What to change",
            now["text"],
            rows=3,
            placeholder="Change the car's red paint to deep metallic blue. Keep everything else as it is.",
        )
    )
    if suffix := preset.get("edit_suffix", "").strip():
        body.append(Element("text", suffix, "Added by the preset", "muted"))
    elif preset.get("kind") == "Anima":
        body.append(
            Element("text", "Anima usually needs an edit LoRA. Enter it in the preset, under Edit.", tone="muted")
        )
    if now["able"]:
        body.append(
            Field(
                "choice",
                key("preset"),
                "Preset",
                preset["id"],
                options=[_option(p["id"], p.get("name") or "Without a name", p.get("kind", "")) for p in now["able"]],
            )
        )
        if now["sizes"]:
            body.append(
                Field(
                    "choice",
                    key("size"),
                    "Size",
                    now["size"],
                    hint="In place of the shape of the picture. Flux.2 Klein fills the new space, Anima cuts the picture to the shape",
                    options=[
                        *([_option("asked", "As the model chose", _times(now["wish"]))] if now["wish"] else []),
                        _option("", "As the picture"),
                        *(_option(x["label"], x["label"], _times((x["width"], x["height"]))) for x in now["sizes"]),
                    ],
                )
            )
        body.append(
            Field(
                "choice",
                key("quality"),
                "Quality",
                now["quality"],
                hint="More pixels take longer and need more memory",
                options=[
                    _option("", "Auto" if now["other"] else "Auto (Match Aspect Ratio)", sized_(None)),
                    *(
                        []
                        if now["other"]
                        else [_option(SOURCE, "Auto (Match Source)", sized_({"megapixels": "source"}))]
                    ),
                    *(_option(q["label"], q["label"], sized_(q)) for q in now["qualities"]),
                ],
            )
        )
        body += [
            Field(
                "number",
                key("seed"),
                "Seed",
                _typed(now["seed"]),
                usual="random",
                min=0,
                max=4294967295,
                whole=True,
                empty=True,
                as_text=True,
                hint="Another seed gives another try at the same change"
                + (f". The last one was {last}" if last is not None else ""),
            ),
            Field(
                "number",
                key("batches"),
                "Batches",
                _typed(now["count"]),
                usual=1,
                min=1,
                max=16,
                whole=True,
                empty=True,
                as_text=True,
                hint="Several tries, one after another, each with another seed",
            ),
        ]
    body += [Element("text", note, tone="muted") for note in now["notes"]]
    get = lambda name: preset.get(f"edit_{name}", preset.get(name, view.settings.get(name)))  # noqa: E731
    facts_ = {
        "Preset": preset.get("name") or "None",
        **({"Size": _times(now["final"])} if now["final"] else {}),
        "Steps": f"{get('steps'):g}",
        "CFG": f"{get('cfg'):g}",
    }
    body.append(Element("facts", facts=facts_))
    off = (
        "There is no picture to change yet."
        if not found
        else "Choose which picture is meant."
        if any(not p["one"] and p["images"] for p in found)
        else "A picture is missing."
        if any(not p["one"] for p in found)
        else ""
        if now["text"].strip()
        else "Say what to change."
    )
    return body, facts_, off


# --- several sets in one card, `Sets` in ui.js. A set in the state has its instruction as `positive`, as the page keeps it.

SETS_AT_ONCE, COMBINE = 24, ("combine", "combine with")
SHORT = {"done": "made", "running": "is being made", "error": "failed"}


def _kept_set(raw: Any, editing: bool) -> dict | None:
    """One that was added in the card. An empty text says something here: nothing is kept out, or the size is that of the preset."""
    if not isinstance(raw, dict):
        return None
    out: dict = {k: raw[k] for k in SAYS if isinstance(raw.get(k), str)}
    out |= {k: raw[k] for k in ("seed", "count") if type(raw.get(k)) is int and 0 <= raw[k] < 2**32}
    if isinstance(raw.get("replace"), dict):
        out["replace"] = {old: new for old, new in raw["replace"].items() if old and isinstance(new, str)}
    if editing:
        if "positive" in out:
            out["instruction"] = out.pop("positive")
        if isinstance(raw.get("pictures"), list):
            out["pictures"] = [p for p in raw["pictures"] if isinstance(p, str)]
    return out


def _to_keep(one: dict) -> dict:
    return {"positive" if k == "instruction" else k: v for k, v in one.items()}


def _set_card(view: View, card: dict, editing: bool) -> dict:
    """The sets of a card, each as a card of its own (`card`, `now`)."""
    title, wrote = card["title"], "instruction" if editing else "positive"
    kept = lambda name, kind: v if isinstance(v := view.state.get(f"{title}: {name}"), kind) else kind()  # noqa: E731
    if grown := kept("as sets", dict):  # It was one prompt, and got sets by hand.
        card = {
            **card,
            **{
                k: str(grown[k])
                for k in ("negative", "type", "size", "quality", "preset", "seed")
                if isinstance(grown.get(k), str | int)
            },
            **({"instruction": grown["text"]} if editing and isinstance(grown.get("text"), str) else {}),
            **({"positive": grown["positive"]} if not editing and isinstance(grown.get("positive"), str) else {}),
            **(
                {"pictures": [p for p in grown["pictures"] if isinstance(p, str)]}
                if editing and isinstance(grown.get("pictures"), list)
                else {}
            ),
        }
    written = [{}] if grown else [(_read_edit if editing else _read_set)(s) for s in card["sets"]]
    added = [_kept_set(s, editing) for s in kept("added", list)]
    read = [s for s in (*written, *added) if s is not None]
    main = {
        k: card[k] for k in (wrote, *(("pictures",) if editing else ("negative",)), "size", "quality", "preset")
    } | ({"seed": card["seed"]} if card["seed"] else {})
    every = []
    for n, r in enumerate((edits_of if editing else runs_of)(main, read)):
        if editing:
            r["pictures"] = read[n].get("pictures", main["pictures"])
        one = {
            **card,
            "title": f"{title}, {r['title']}",
            wrote: r[wrote],
            **{k: str(r.get(k, "")) for k in ("size", "quality", "preset", "seed")},
            "sets": [],
        }
        one |= (
            {"count": min(r["count"], 16) if r.get("count", 0) > 1 else 0, "pictures": r["pictures"]}
            if editing
            else {"negative": r.get("negative", ""), "count": r.get("count", 0)}
        )
        every.append(
            {
                "title": r["title"],
                "n": n,
                "set": read[n],
                "missing": r["missing"],
                "card": one,
                "now": (_edit_card if editing else _card)(view, one),
                "last": next((e["status"] for e in reversed(view.made) if e.get("source") == one["title"]), ""),
                "fresh": not any(
                    e["status"] != "error" or e.get("stopped") or e.get("partial") or e.get("images")
                    for e in view.made
                    if e.get("source") == one["title"]
                ),  # As in ui.js.
            }
        )
    gone, off = kept("taken out", list), kept("left out", list)
    runs = [r for r in every if r["title"] not in gone] or every
    return {
        "title": title,
        "wrote": wrote,
        "main": main,
        "read": read,
        "own": len([s for s in written if s is not None]),
        "unread": len(written) + len(added) - len(read),
        "every": every,
        "runs": runs,
        "gone": [r["title"] for r in every if r not in runs],
        "off": off,
        "grown": bool(grown),
        "at": next((r for r in runs if r["title"] == view.state.get(f"{title}: open")), runs[0]),
        "ticked": [r for r in runs if r["title"] not in off],
    }


def _picked(view: View, run: dict, editing: bool) -> dict:
    """What was chosen by hand in a card, in the words of a set."""
    card, now = run["card"], run["now"]
    kept = lambda name: view.state.get(f"{card['title']}: {name}")  # noqa: E731
    out: dict = {"preset": now["preset"]["name"]} if kept("preset") and now["preset"].get("name") else {}
    if isinstance(size := kept("size"), str) and size != "asked":
        listed = next((x for x in now["sizes"] if x["label"] == size), None)
        out["size"] = (
            (f"{listed['width']}x{listed['height']}" if listed else "")
            if editing
            else "x".join(map(str, now["start"]))
            if size
            else "preset"
        )
    if isinstance(quality := kept("quality"), str) and quality != "asked":
        out["quality"] = "source" if quality == SOURCE else quality if editing else quality or "preset"
    if now["seed"].isdecimal() and now["seed"] != card["seed"]:
        out["seed"] = int(now["seed"])
    return out


def _tags_now(run: dict) -> list[str]:
    return [p["one"]["tag"] if p["one"] else p["tag"] for p in run["now"]["found"]]


def _as_is(view: View, run: dict, editing: bool) -> dict:
    """A set as it stands in the card now, with what was changed in it by hand."""
    now, out = run["now"], {k: v for k, v in run["set"].items() if k != "title"}
    wrote = "instruction" if editing else "positive"
    if editing:
        out["pictures"] = _tags_now(run)
    elif now["negative"] != run["card"]["negative"]:
        out["negative"] = now["negative"]
    if now["text"] != run["card"][wrote] or not editing and now["data"]["edited"]:
        out = {k: v for k, v in out.items() if k not in ("replace", "add")} | {wrote: now["text"]}
    return out | _picked(view, run, editing)


def _says(one: dict) -> bool:
    return any(v not in (None, "") for k, v in one.items() if k != "title")


def _all_as_is(view: View, all_: dict, editing: bool) -> list[dict]:
    """Those that say something, each with its name."""
    out = []
    for r in all_["runs"]:
        one = {**_as_is(view, r, editing), "title": r["title"]}
        if editing and one["pictures"] == all_["main"]["pictures"]:
            del one["pictures"]
        if _says(one):
            out.append(one)
    return out


def _combined(one: dict, other: dict, editing: bool) -> dict | None:
    """Two sets in one, or None when both change the same words or both have a whole prompt. `combined` in ui.js does the same."""
    if (
        one.get("replace", {}).keys() & other.get("replace", {}).keys()
        or not editing
        and one.get("positive")
        and other.get("positive")
    ):
        return None
    out = {**one, **other, "title": f"{one.get('title', '')[:28]} + {other.get('title', '')[:28]}"}
    if one.get("replace") and other.get("replace"):
        out["replace"] = {**one["replace"], **other["replace"]}
    out |= {k: joined(one[k], other[k]) for k in ("add", "negative") if one.get(k) and other.get(k)}
    return out | {
        k: a if a == b else f"{a}\n{b}"
        for k in ("positive", "instruction")
        if (a := one.get(k)) and (b := other.get(k))
    }


def _pairs(view: View, all_: dict, editing: bool) -> tuple[list[dict], list[str], list[str], list[dict], int]:
    """(the sets there are, those on the one side, those on the other, what comes of them, how many cannot be)."""
    sets = _all_as_is(view, all_, editing)
    names, open_ = (
        [s["title"] for s in sets],
        next((s for s in sets if s["title"] == all_["at"]["title"]), sets[0] if sets else {}),
    )
    given = [view.state.get(f"{all_['title']}: {name}") for name in COMBINE]
    # Those that change the same words as the open one are probably one list, and the rest the other.
    first = (
        [n for n in names if n in given[0]]
        if isinstance(given[0], list)
        else [s["title"] for s in sets if s is open_ or _combined(open_, s, editing) is None]
    )
    second = [n for n in (given[1] if isinstance(given[1], list) else names) if n in names and n not in first]
    pairs = [_combined(a, b, editing) for a in sets if a["title"] in first for b in sets if b["title"] in second]
    made = [p for p in pairs if p]
    return sets, first, second, made[:SETS_AT_ONCE], len(pairs) - len(made)


def _saving(view: View, all_: dict, editing: bool) -> tuple[list[dict], int]:
    """What can be kept for another prompt: without what belongs to this chat. And how many cannot."""
    sets = [s for s in _all_as_is(view, all_, editing) if s["title"] not in all_["off"]]
    if not editing:
        fit = [s for s in sets if not s.get("positive")]
        return fit, len(sets) - len(fit)
    texts = {r["title"]: r["now"]["text"] for r in all_["runs"]}
    out = [
        {
            **{k: v for k, v in s.items() if k not in ("pictures", "replace", "add", "instruction")},
            **({"instruction": t} if (t := texts[s["title"]]) and t != all_["main"]["instruction"] else {}),
        }
        for s in sets
    ]
    return [s for s in out if _says(s)], 0


def _saved_sets(settings: dict, editing: bool) -> list[tuple[dict, list[dict]]]:
    read = _read_edit if editing else _read_set
    all_ = [
        (s, [one for line in str(s.get("sets") or "").split("\n") if line.strip() and (one := read(line)) is not None])
        for s in settings.get("saved_sets") or []
        if (s.get("for") == "Edits") == editing
    ]
    return [(s, sets) for s, sets in all_ if sets]


def _what_changed(main: str, text: str) -> Element | None:
    """The text of a set with the words that are not as in the main one, and those that went."""
    if main == text or not main.strip() or not text.strip():
        return None
    old, new = (re.findall(r"\s+|[^\s,.;:()]+|[,.;:()]", t) for t in (main, text))
    out, marks = "", []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        for words, mark in ((old[a:b], "gone"), (new[c:d], "added")) if kind != "equal" else ((new[c:d], ""),):
            if part := "".join(words):
                if mark and part.strip():
                    marks.append((len(out), len(out) + len(part), mark))
                out += part + (" " if mark == "gone" and new[c:d] and not part.endswith(" ") else "")
    return Element("text", out, "Against the main one", marks=marks)


def _sets_panel(view: View, card: dict, editing: bool) -> Panel:
    all_, title = _set_card(view, card, editing), card["title"]
    runs, at, ticked, key = all_["runs"], all_["at"], all_["ticked"], lambda name: f"{title}: {name}"
    names, verb = [r["title"] for r in runs], "Edit" if editing else "Generate"
    fields_, _, off = (_edit_fields if editing else _image_fields)(view, at["now"])
    left = lambda r: r["title"] in all_["off"]  # noqa: E731
    body: list = [
        Element(
            "tabs",
            name=key("open"),
            value=at["title"],
            options=[
                _option(
                    r["title"],
                    r["title"],
                    ", ".join(x for x in (SHORT.get(r["last"], ""), "left out" if left(r) else "") if x),
                )
                for r in runs
            ],
        )
    ]
    if len(runs) > 1:
        body.append(
            Field(
                "choices",
                key("left out"),
                "Left out",
                [r["title"] for r in runs if left(r)],
                options=[_option(n, n) for n in names],
                hint="They stay in the card, and are not made with the others",
            )
        )
    body.append(Element("heading", at["title"]))
    if at["missing"]:
        body.append(
            Element(
                "text",
                " and ".join(f"“{m[:80]}”" for m in at["missing"])
                + f" {'do' if len(at['missing']) > 1 else 'does'} not stand in the {'instruction' if editing else 'prompt'}, so nothing was changed for it.",
                tone="muted",
            )
        )
    if changes_ := _what_changed(all_["main"][all_["wrote"]], at["now"]["text"]):
        body.append(changes_)
    body += fields_
    sets, first, second, made, clash = _pairs(view, all_, editing)
    if len(sets) > 1:
        options = [_option(s["title"], s["title"]) for s in sets]
        body += [
            Element("heading", "Combine sets", fold=True),
            Field("choices", key(COMBINE[0]), "Each of", first, options=options),
            Field("choices", key(COMBINE[1]), "with each of", second, options=options),
        ]
        if clash:
            body.append(
                Element(
                    "text",
                    f"{clash} left out, as both sets change the same words{'' if editing else ' or have a whole prompt'}.",
                    tone="muted",
                )
            )
    if all_["unread"]:
        body.append(
            Element(
                "text",
                f"{'One set' if all_['unread'] == 1 else str(all_['unread']) + ' sets'} could not be read, so {'it is' if all_['unread'] == 1 else 'they are'} left out.",
                tone="muted",
            )
        )

    failed, alone = [r for r in runs if r["last"] == "error"], "There is only this one." if len(runs) < 2 else ""
    main_ = _buttons("ImageEdit" if editing else None, "" if ticked else "All of them are left out.")
    main_[0].label = f"{verb} all {len(runs)}" if len(ticked) == len(runs) else f"{verb} {len(ticked)} of {len(runs)}"
    keep, cannot = _saving(view, all_, editing)
    more = [
        Action("this", "Only this one", f"Starts only “{at['title']}”", off=off),
        *(
            [
                Action(
                    "failed", "Only the one that failed" if len(failed) == 1 else f"Only the {len(failed)} that failed"
                )
            ]
            if 0 < len(failed) < len(runs)
            else []
        ),
        Action("add", "Add a set", f"Another one, starting from “{at['title']}”"),
        Action(
            "smart",
            "Smart",
            "The model writes a new set, beside the chat",
            asks=f"What should be different from “{at['title']}”?",
        ),
        *([Action("all", "Select all", "All sets are made", more=True)] if len(ticked) < len(runs) else []),
        *([Action("none", "Select none", "Then choose those to make", more=True)] if ticked and not alone else []),
        *(
            [
                Action(
                    "new",
                    "Select new",
                    "Those without a picture, and with none on the way",
                    more=True,
                    off="" if any(r["fresh"] for r in runs) else "All of them have a picture, or one on the way",
                )
            ]
            if not alone
            else []
        ),
        Action("alone", "Leave out all others", more=True, off=alone),
        Action("take_out", "Take it out", f"“{at['title']}” can be brought back", more=True, danger=True, off=alone),
        *(Action(f"back:{name}", f"Bring back {name}", more=True) for name in all_["gone"]),
        *(
            [
                Action(
                    "combine",
                    f"Add {len(made)} combined {'set' if len(made) == 1 else 'sets'}",
                    "Each of the one list with each of the other. Those that went into them are left out",
                    more=True,
                    off="" if made else "Choose sets for both lists, under “Combine sets”.",
                )
            ]
            if len(sets) > 1
            else []
        ),
        *(
            Action(
                f"saved:{s['id']}",
                f"Add “{s.get('name') or 'Saved sets'}”",
                ", ".join(x["title"] for x in read if x.get("title"))[:80],
                more=True,
            )
            for s, read in _saved_sets(view.settings, editing)
        ),
        *(
            [
                Action(
                    "save",
                    "Save these sets",
                    "To use them with another prompt"
                    + (f". {cannot} left out, as they have a whole prompt" if cannot else ""),
                    more=True,
                    asks="Name of these sets",
                    off="" if keep else "There is nothing in them that another prompt could use.",
                )
            ]
            if view.may_save
            else []
        ),
        *(
            [Action("one", "Back to one edit" if editing else "Back to one prompt", more=True)]
            if all_["grown"] and len(runs) == 1 and runs[0]["n"] == 0
            else []
        ),
        *([] if editing else [_refine(off)]),
        *_keep(_last_seed(view, at["card"]["title"]), at["now"]["seed"], "for this set"),
    ]
    return Panel(
        title,
        f"{len(runs)} sets, {sum(r['last'] == 'done' for r in runs)} made" if len(runs) > 1 else "One set",
        body,
        [*main_, *more],
        problem=NO_PRESET if editing and not edit_presets(view.settings) else "",
    )


def _refine(off: str, ideas: list[str] | None = None) -> Action:
    return Action(
        "refine",
        "Change something…",
        "Asks the model for another version in the chat" + (f". Its ideas: {', '.join(ideas)}" if ideas else ""),
        more=True,
        off=off,
        asks="What to change",
    )


def _of(view: View) -> tuple[dict | None, bool, bool]:
    """(the card, whether it is an edit, whether it has sets)."""
    editing = view.label.lower() == "forgeedit"
    card = (edit_in if editing else card_in)(view.text)
    return card, editing, bool(card and (card["sets"] or view.state.get(f"{card['title']}: as sets")))


def panel(view: View) -> Panel | None:
    card, editing, several = _of(view)
    if not card:
        return None  # As it was before there were tags: the page shows it as code too, with the buttons of `blocks`.
    if several:
        return _sets_panel(view, card, editing)
    now, title = (_edit_card if editing else _card)(view, card), card["title"]
    body, facts_, off = (_edit_fields if editing else _image_fields)(view, now)
    more = Action(
        "several",
        "Several edits of this picture" if editing else "Several pictures from this prompt",
        "Each differs in a few words, a size or a preset",
        more=True,
        off="" if (now["found"] if editing else now["text"].strip()) else off,
    )
    return Panel(
        title,
        ", ".join(facts_[k] for k in ("Size", "Preset") if k in facts_),
        body,
        [
            *_buttons("ImageEdit" if editing else None, off),
            *_keep(
                _last_seed(view, title),
                now["seed"],
                "to try another instruction with the same chance"
                if editing
                else "so the picture stays alike while you change the prompt or the preset",
            ),
            *([] if editing else [_refine(off, card["ideas"])]),
            more,
        ],
        problem=NO_PRESET if editing and not now["able"] else "",
    )


async def press(view: View, action: str) -> Pressed:
    card, editing, several = _of(view)
    if several:
        return await _press_sets(view, card, action, editing)
    now, title = (_edit_card if editing else _card)(view, card), card["title"]
    if action == "keep_seed":
        return Pressed(state={f"{title}: seed": str(_last_seed(view, title))})
    if action == "refine":
        return _ask_for(view, card, now)
    if action == "several":
        picked = _picked(view, {"card": card, "now": now}, editing)
        return Pressed(
            state={
                f"{title}: as sets": {"text": now["text"], "pictures": _tags_now({"now": now}), **picked}
                if editing
                else {"positive": now["text"], "negative": now["negative"], "type": now["type"], **picked}
            }
        )
    return Pressed([_start(action, now)])


def _start(action: str, now: dict, more: dict | None = None) -> Start:
    return Start(
        action,
        now["text"],
        now["title"],
        now["title"],
        {**(more or {}), **now["data"]},
        [p["one"]["tag"] for p in now.get("found", [])],
    )


def _ask_for(view: View, card: dict, now: dict) -> Pressed:
    """The same message as from the line below the prompt on the page."""
    named = f" ({card['id']})" if card["id"] else ""
    text, negative = (
        f"Change the image prompt “{now['title']}”{named}: {view.said.strip()}.",
        now["negative"],
    )
    since = (
        "I changed this prompt myself. Start from it as it is now"
        if now["data"]["edited"]
        else "Start from this version of the prompt, which can be older than the last one"
    )
    return Pressed(
        send=(text, f"{since}:\n{now['text']}" + (f"\n\nKept out of the image:\n{negative}" if negative else ""))
    )


async def _press_sets(view: View, card: dict, action: str, editing: bool) -> Pressed:
    all_, title = _set_card(view, card, editing), card["title"]
    key, at, runs = (lambda name: f"{title}: {name}"), all_["at"], all_["runs"]

    def append(sets: list[dict], out: list[str] | None = None) -> Callable[[dict], dict]:
        """At the end, and the first of them is opened. From what is there by then, since the model may have taken a while."""

        def change(state: dict) -> dict:
            now = _set_card(altered(view, state=state), card, editing)
            there = now["read"]
            added = [_to_keep(s) for s in (*there[now["own"] :], *sets)]
            name = (edits_of if editing else runs_of)(now["main"], [*there, *sets])[len(there)]["title"]
            return {
                key("added"): added,
                key("open"): name,
                **(
                    {
                        key("left out"): list(dict.fromkeys([*now["off"], *out])),
                        key(COMBINE[0]): None,
                        key(COMBINE[1]): None,
                    }
                    if out
                    else {}
                ),
            }

        return change

    if action == "keep_seed":
        return Pressed(state={f"{at['card']['title']}: seed": str(_last_seed(view, at["card"]["title"]))})
    if action == "refine":
        return _ask_for(view, at["card"], at["now"])
    if action == "one":
        return Pressed(state={key("as sets"): None})
    if action in ("all", "none"):
        return Pressed(state={key("left out"): [r["title"] for r in runs] if action == "none" else []})
    if action == "new":
        return Pressed(state={key("left out"): [r["title"] for r in runs if not r["fresh"]]})
    if action == "alone":
        return Pressed(state={key("left out"): [r["title"] for r in runs if r is not at]})
    if action == "take_out":
        n = runs.index(at)
        return Pressed(
            state={
                key("taken out"): [*all_["gone"], at["title"]],
                key("open"): (runs[n + 1] if n + 1 < len(runs) else runs[n - 1])["title"],
            }
        )
    if action.startswith("back:"):
        name = action.removeprefix("back:")
        return Pressed(state={key("taken out"): [t for t in all_["gone"] if t != name], key("open"): name})
    if action == "add":
        return Pressed(state=append([{**_as_is(view, at, editing), "title": f"{at['title'][:50]}, changed"}]))
    if action.startswith("saved:"):
        return Pressed(
            state=append(
                next(
                    sets for s, sets in _saved_sets(view.settings, editing) if s["id"] == action.removeprefix("saved:")
                )
            )
        )
    if action == "combine":
        _, first, second, made, _ = _pairs(view, all_, editing)
        return Pressed(state=append(made, [*first, *second]))
    if action == "save":
        sets, cannot = _saving(view, all_, editing)
        name, kind, saved = (
            view.said.strip()[:60],
            "Edits" if editing else "Prompts",
            view.settings.get("saved_sets") or [],
        )
        there = next((s for s in saved if s.get("name") == name and s.get("for") == kind), None)
        one = {
            "id": there["id"] if there else f"s{uuid.uuid4().hex[:10]}",
            "name": name,
            "for": kind,
            "sets": "\n".join(json.dumps(s, ensure_ascii=False) for s in sets),
        }
        return Pressed(
            save={"saved_sets": [one if s is there else s for s in saved] if there else [*saved, one]},
            note=("Replaced" if there else "Saved as") + f" “{name}”." + (f" {cannot} left out." if cannot else ""),
        )
    if action == "smart":
        told = [
            {
                "title": r["title"],
                "positive": r["now"]["text"],
                **{
                    k: v
                    for k, v in r["card"].items()
                    if k in ("negative", "size", "quality", "preset", "seed", "count")
                },
                **({"pictures": _tags_now(r)} if editing else {"negative": r["now"]["negative"]}),
                **_picked(view, r, editing),
            }
            for r in runs
        ]
        found = await think(
            {"edit": editing, "wish": view.said, "open": at["title"], "sets": told}, view.settings, view.ask
        )
        from_, sets = _as_is(view, at, editing), []
        for s in found["sets"]:
            text = s.get("positive") or s.get("instruction")
            base = {k: v for k, v in from_.items() if not text or k not in ("replace", "add")}
            sets.append(
                {
                    **base,
                    **{k: v for k, v in s.items() if k not in ("positive", "instruction")},
                    "title": s.get("title") or view.said.strip()[:60],
                    **({all_["wrote"]: text} if text else {}),
                }
            )
        return Pressed(state=append(sets))

    if action == "this":
        if editing and any(not p["one"] for p in at["now"]["found"]):
            raise PluginError("A picture is missing.")
        return Pressed([_start("edit" if editing else "generate", at["now"])])
    which = [r for r in runs if r["last"] == "error"] if action == "failed" else all_["ticked"]
    ready = [
        r
        for r in which
        if r["now"]["text"].strip()
        and (not editing or r["now"]["found"] and all(p["one"] for p in r["now"]["found"]) and r["now"]["preset"])
    ]
    if not ready:
        raise PluginError(
            "None of them is ready. Look whether "
            + ("the picture is there and what to change is said." if editing else "they have a prompt.")
        )
    # Forge loads a model only once when those with the same preset follow each other.
    order = list(dict.fromkeys(r["now"]["data"]["preset"] for r in ready))
    ready.sort(key=lambda r: order.index(r["now"]["data"]["preset"]))
    seed, press_ = (
        random.randrange(4294967294),
        {"press": {"id": uuid.uuid4().hex[:16], "of": len(ready)}} if len(ready) > 1 else {},
    )
    not_ = [r["title"] for r in which if r not in ready]
    action = ("edit" if editing else "generate") if action == "failed" else action
    return Pressed(
        [
            _start(
                action, r["now"], {**press_, **({} if not editing and "seed" in r["now"]["preset"] else {"seed": seed})}
            )
            for r in ready
        ],
        note=f"Not ready, so left out: {', '.join(not_)}." if not_ else "",
    )


# --- the page "Saved sets" ----------------------------------------------------


def _all_saved(settings: dict) -> list[tuple[dict, bool, list[dict]]]:
    """(the entry of the settings, whether it is for edits, its sets), in the order of the settings."""
    out = []
    for s in settings.get("saved_sets") or []:
        editing = s.get("for") == "Edits"
        out.append((s, editing, next((read for one, read in _saved_sets({"saved_sets": [s]}, editing)), [])))
    return out


def _about_set(one: dict) -> str:
    """What differs in it, in one line."""
    said = [f"{old} → {new}" if new else f"without {old}" for old, new in one.get("replace", {}).items()]
    said += [str(one[k]) for k in ("positive", "instruction", "add") if one.get(k)] + [
        f"{k}: {one[k]}"
        for k in ("negative", "size", "quality", "preset", "seed", "count")
        if one.get(k) not in (None, "")
    ]
    return ", ".join(said)


def _saved_buttons(view: PageView, sets: list[dict], main: bool) -> list[Action]:
    off = "" if view.may_save else "Only an administrator can change what is saved."
    return [
        Action(
            "use",
            "Use for the next pictures",
            "Writes them into the message box, for the model",
            main=main,
            off="" if sets else "None of these sets can be read.",
        ),
        Action("rename", "Rename", asks="Name of these sets", off=off),
        Action("delete", "Delete", "They are gone for good. Pictures made with them stay", danger=True, off=off),
    ]


def page(view: PageView) -> Page | None:
    all_ = _all_saved(view.settings)
    if not view.path:
        return Page(
            "Saved sets",
            f"{len(all_)} saved" if all_ else "",
            [
                Element(
                    "rows",
                    rows=[
                        {
                            "id": s["id"],
                            "title": s.get("name") or "Without a name",
                            "about": ", ".join(one.get("title") or _about_set(one) for one in sets)[:200],
                            "facts": {"For": "Edits" if editing else "Prompts", "Sets": len(sets)},
                            "open": True,
                            "actions": _saved_buttons(view, sets, False),
                        }
                        for s, editing, sets in all_
                    ],
                    empty="Nothing is saved yet. A card with sets has “Save these sets”, to use them with another prompt.",
                )
            ],
        )
    found = next(((s, editing, sets) for s, editing, sets in all_ if s["id"] == view.path[0]), None)
    if not found or len(view.path) > 1:
        return None
    s, editing, sets = found
    off = (
        "Only an administrator can change what is saved."
        if not view.may_save
        else "It is the only one. Delete all of it instead."
        if len(sets) < 2
        else ""
    )
    name = s.get("name") or "Without a name"
    return Page(
        name,
        f"{len(sets)} {'set' if len(sets) == 1 else 'sets'} for {'edits' if editing else 'prompts'}",
        [
            Element(
                "rows",
                rows=[
                    {
                        "id": str(n),
                        "title": one.get("title") or f"Set {n + 1}",
                        "about": _about_set(one)[:1000],
                        "actions": [Action("take_out", "Take it out", danger=True, off=off)],
                    }
                    for n, one in enumerate(sets)
                ],
                empty="None of these sets can be read. They can be changed in the settings of Forge.",
            )
        ],
        _saved_buttons(view, sets, True),
        path=[name],
    )


def press_page(view: PageView, action: str) -> Pressed:
    id = view.path[0] if view.path else view.row
    saved, (one, editing, sets) = (
        view.settings["saved_sets"],
        next(x for x in _all_saved(view.settings) if x[0]["id"] == id),
    )
    name = one.get("name") or "Without a name"
    if action == "use":
        lines = "\n".join(json.dumps(s, ensure_ascii=False) for s in sets)
        return Pressed(
            write=f"{'Edit' if editing else 'Generate'} with these sets (“{name}”):\n{lines}\n\n{'The picture and what to change' if editing else 'The prompt'}: "
        )
    if action == "delete":
        return Pressed(save={"saved_sets": [s for s in saved if s is not one]}, go=[], note=f"“{name}” is deleted.")
    if action == "rename":
        new = view.said.strip()[:60]
        if any(s is not one and s.get("name") == new and s.get("for") == one.get("for") for s in saved):
            raise PluginError(f"There are saved sets called “{new}” already.")
        changed_ = {**one, "name": new}
    else:
        changed_ = {
            **one,
            "sets": "\n".join(json.dumps(s, ensure_ascii=False) for n, s in enumerate(sets) if str(n) != view.row),
        }
    return Pressed(save={"saved_sets": [changed_ if s is one else s for s in saved]})


# --- a preset from a picture ----------------------------------------------

FACT = re.compile(r'\s*([\w /.-]+):\s*("(?:\\.|[^"\\])+"|[^,]*)(?:,|$)')
NUMBERS = {
    "Steps": "steps",
    "Variation seed strength": "variation",
    "CFG scale": "cfg",
    "Shift": "shift",
    "Distilled CFG Scale": "shift",
    "Hires upscale": "hires_scale",
    "Hires steps": "hires_steps",
    "Denoising strength": "denoising",
    "Hires CFG Scale": "hires_cfg",
    "Clip skip": "clip_skip",
    "Refiner switch at": "refiner_at",
    "Hires Shift": "hires_shift",
    "Hires Distilled CFG Scale": "hires_shift",
}
FOUND = {
    "model": "model",
    "confidence": "confidence",
    "denoising strength": "denoising",
    "inpaint padding": "padding",
    "mask blur": "blur",
    "steps": "steps",
    "CFG scale": "cfg",
    "dilate erode": "grow",
    "x offset": "x",
    "y offset": "y",
    "mask only top k": "top",
    "mask min ratio": "min_ratio",
    "mask max ratio": "max_ratio",
}
TEXTS = {
    "Sampler": "sampler",
    "Schedule type": "scheduler",
    "Model": "checkpoint",
    "Refiner": "refiner",
    "Diffusion in Low Bits": "low_bits",
    "Hires upscaler": "upscaler",
}


def positive_in(text: str) -> str:
    """The prompt in the text Forge writes into a picture: all before the negative one, or before the line with the settings."""
    before = re.split(r"(?:^|\n)Negative prompt:", text.strip(), maxsplit=1)
    return (before[0] if len(before) > 1 else text.strip().rpartition("\n")[0]).strip()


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
                found.setdefault(int(m[2] or 1), {})[key] = (
                    value if key == "model" else float(value) if "." in value else int(value)
                )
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
            if not text and (
                exif := picture.getexif().get_ifd(0x8769).get(0x9286)
            ):  # JPEG and WebP have it in a comment.
                text = (
                    exif[8:].decode("utf-16-be" if exif[:7] == b"UNICODE" else "utf-8", "ignore")
                    if isinstance(exif, bytes)
                    else str(exif)
                )
    except (OSError, ValueError, Image.DecompressionBombError):
        raise PluginError("This is no picture that can be read.") from None
    found = settings_in(text) if isinstance(text, str) else {}
    if not found:
        raise PluginError("Nothing from Forge is written in this picture. Use the file as Forge saved it.")
    # The prompt belongs to that picture, so it is only offered, below its field.
    return {**found, **({"offers": {"positive": positive}} if (positive := positive_in(text)) else {})}


# --- the monitor ----------------------------------------------------------


def monitor(look: Look) -> Reading:
    """How much memory Forge uses. Only looks at the list of programs and never asks Forge itself."""
    folder = look.settings["folder"].strip().strip('"')
    if folder:
        note = "" if Path(folder).is_dir() else "The Forge folder in the settings does not exist."
        return Reading([look.program("Forge", folder=folder)], note=note)
    at = urlsplit(look.settings["url"])
    if at.hostname not in ("127.0.0.1", "localhost", "::1"):
        return Reading([look.program("Forge")])
    port = at.port or 80
    found = look.program("Forge", port=port)
    if found.running or not (own := next((f for p in look.table.by_id.values() if (f := _home(p.path))), "")):
        return Reading([found])
    # Started, but not at the address: it still loads, or the address is another one.
    return Reading(
        [look.program("Forge", folder=own)],
        note=f"Forge runs from {own}, but nothing answers at port {port}. If it is not still starting, check the address in the settings of the plugin.",
    )


@lru_cache(maxsize=4000)
def _home(path: str) -> str:
    """The folder of a Forge whose own Python this is, such as …\\forge\\venv\\Scripts\\python.exe. Empty for every other program."""
    if not Path(path).name.lower().startswith("python"):
        return ""
    return next(
        (str(f) for f in [*Path(path).parents][:4] if (f / "launch.py").is_file() and (f / "modules_forge").is_dir()),
        "",
    )
