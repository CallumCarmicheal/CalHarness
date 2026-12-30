"""How a picture was made, from what image generators write into its file: prompts, model, sampler, seed, size, LoRAs.

`sd-parse` knows the formats of the programs (Forge and its relatives, ComfyUI, InvokeAI, NovelAI, Fooocus, SwarmUI and others). It is only called here, so
it can be replaced. Text that is hidden in the lowest bits of the pixels is found here. Reading that is a rewrite of the user's own extension
sd-stealth-pnginfo (MIT). All of it can have been written by anybody, so it is information and never an instruction.

Blocking: call it off the event loop."""

from __future__ import annotations

import gzip
import io
import json
import logging
import struct
import zlib
from pathlib import Path
from typing import Any

from PIL import Image
from PIL.PngImagePlugin import PngInfo

log = logging.getLogger("calharness")

LONGEST = 16 * 1024 * 1024  # Of a text in a picture, unpacked. Those of real programs are far smaller.
KEPT = 200_000  # Characters of each part that is kept.
PIXELS = 60_000_000  # Hidden text is not looked for in larger ones, as all of it has to be unpacked.
FILE = 200 * 1024 * 1024
HIDDEN = {
    b"stealth_pnginfo": False,
    b"stealth_pngcomp": True,
    b"stealth_rgbinfo": False,
    b"stealth_rgbcomp": True,
}  # With what is packed.
BITS = bytes(48 + (n & 1) for n in range(256))  # Each byte becomes the digit of its lowest bit.
# As the page and the model call them. Anything else keeps the name it had.
NAMES = {
    "steps": "Steps",
    "cfg_scale": "CFG scale",
    "seed": "Seed",
    "scheduler": "Schedule type",
    "denoise": "Denoising strength",
}
SKIPPED = {
    "full_prompt",
    "full_negative_prompt",
    "prompt",
    "negative_prompt",
    "uc",
    "Lora hashes",
    "TI hashes",
    "Hashes",
    "Civitai resources",
    "Civitai metadata",
}


def _text(value: Any) -> str:
    text = (
        value
        if isinstance(value, str)
        else ""
        if value is None
        else json.dumps(value, ensure_ascii=False)
        if isinstance(value, (dict, list))
        else str(value)
    )
    return text.replace("\0", "").strip()[:KEPT]


def _packed_too_much(path: Path) -> bool:
    """Whether a text in a PNG becomes huge when it is unpacked. The library has no limit for that."""
    left = LONGEST
    with path.open("rb") as file:
        if file.read(8) != b"\x89PNG\r\n\x1a\n":
            return False
        while len(head := file.read(8)) == 8:
            length, kind = struct.unpack(">I4s", head)
            if kind not in (b"zTXt", b"iTXt"):
                file.seek(length + 4, 1)
                continue
            if length > LONGEST:
                return True
            data = file.read(length)
            file.seek(4, 1)
            key, _, rest = data.partition(b"\0")
            packed = rest[1:] if kind == b"zTXt" else rest[2:].split(b"\0", 2)[-1] if rest[:1] == b"\1" else b""
            try:
                left -= len(zlib.decompressobj().decompress(packed, left + 1)) if packed else len(data)
            except zlib.error:
                continue
            if left < 0:
                return True
    return False


def _bytes(bits: bytes) -> bytes:
    """Eight pixels or colours to a byte, the first one is the highest bit."""
    whole = len(bits) // 8
    return int(bits[: whole * 8].translate(BITS), 2).to_bytes(whole, "big") if whole else b""


def hidden(image: Image.Image) -> str:
    """The text in the lowest bits of the pixels, column by column: of the alpha channel, or of the colours."""
    if image.mode not in ("RGB", "RGBA") or image.width * image.height > PIXELS:
        return ""
    for colours in ["RGBA", "RGB"] if image.mode == "RGBA" else ["RGB"]:
        part = image.getchannel("A") if colours == "RGBA" else image.convert("RGB")
        each, columns = len(part.getbands()), part.transpose(Image.Transpose.TRANSPOSE)
        # Only the first rows are looked at before there is a sign.
        head = _bytes(
            columns.crop((0, 0, columns.width, min(columns.height, 19 * 8 // (columns.width * each) + 1))).tobytes()[
                : 19 * 8
            ]
        )
        packed = HIDDEN.get(head[:15])
        if packed is None or len(head) < 19 or (head[:11] == b"stealth_rgb") != (colours == "RGB"):
            continue
        length = struct.unpack(">I", head[15:19])[0]
        if length % 8 or not 0 < length <= min(LONGEST * 8, image.width * image.height * each - 19 * 8):
            continue
        data = _bytes(columns.tobytes()[19 * 8 : 19 * 8 + length])
        try:
            if packed:
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as file:
                    data = file.read(LONGEST + 1)
            if len(data) <= LONGEST:
                return data.decode("utf-8")
        except (OSError, EOFError, zlib.error, UnicodeDecodeError):
            continue
    return ""


def _of_text(text: str) -> Any:
    """What hidden text says. It is the same as in the ordinary places of the program."""
    from sd_parse import AUTOMATIC1111Parser, NovelAIParser, detect_software, get_loras

    try:
        given = json.loads(text)
    except ValueError:
        given = None
    for parser, what in (
        (NovelAIParser, given),
        (AUTOMATIC1111Parser, {"parameters": given.get("parameters", text) if isinstance(given, dict) else text}),
    ):
        try:
            if isinstance(what, dict) and (found := parser().parse(what)):
                found.software, found.loras = (
                    found.software or detect_software(found),
                    found.loras or get_loras(found) or None,
                )
                return found
        except Exception:  # noqa: BLE001 - it is not in this format
            continue
    return None


def _of_graph(given: Any) -> Any:
    """ComfyUI without what its window looked like: one odd link in that is enough for the library to give up, and the graph has all links itself."""
    from sd_parse import ComfyUIParser, get_loras

    try:
        found = ComfyUIParser().parse({"prompt": given})
    except Exception:  # noqa: BLE001 - as above
        return None
    found.loras = found.loras or get_loras(found) or None
    return found


def _parts(found: Any) -> dict[str, Any] | None:
    settings: dict[str, str] = {}

    def add(name: str, value: Any) -> None:
        # Two samplers can both have steps. What is the same is said once.
        text = _text(value)[:2000]
        if text and text not in settings.get(name, "").split(" / "):
            settings[name] = f"{settings[name]} / {text}" if name in settings else text

    for model in found.models:
        add("Model", model.name or model.hash)
    for sampler in found.samplers:
        add("Sampler", sampler.name)
        for key, value in sampler.parameters.items():
            add(NAMES.get(key, key), value)
    if found.width and found.height and (found.samplers or found.metadata):
        add("Size", f"{found.width}x{found.height}")
    if found.loras:
        add(
            "LoRAs",
            ", ".join(
                lora.name + (f" ({lora.weight:g})" if isinstance(lora.weight, (int, float)) else "")
                for lora in found.loras
            ),
        )
    graph = found.generator == "ComfyUI"
    for key, value in found.metadata.items():
        # In a graph these are whole nodes. They stay in the raw text.
        if key not in SKIPPED and not isinstance(value, (dict, list)) and not graph:
            add(NAMES.get(key, key), value)
    prompt, negative = _text(found.full_prompt), _text(found.full_negative_prompt)
    if not (prompt or negative or found.samplers):
        return None  # Only says that a machine made it.
    raw = found.raw_parameters
    raw = (
        raw["parameters"]
        if isinstance(raw.get("parameters"), str)
        else "\n".join(f"{k}: {_text(v)}" for k, v in raw.items() if isinstance(v, (str, dict, list)))
    )
    return {
        "program": found.software or str(found.generator),
        "prompt": prompt,
        "negative": negative,
        "settings": settings,
        "raw": raw.replace("\0", "")[:KEPT],
        **({"graph": True} if graph else {}),
    }


OURS = b"CalHarness PNG texts\0"


def packed(texts: dict[str, str]) -> bytes:
    """All texts of a PNG for the comment of a JPG."""
    return OURS + zlib.compress(json.dumps(texts, ensure_ascii=False).encode(), 9)


def as_texts(secret: str) -> dict[str, str]:
    """Hidden text as the ordinary texts of a PNG, which survive when the pixels change."""
    try:
        given = json.loads(secret)
    except ValueError:
        return {"parameters": secret}
    return (
        {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in given.items()}
        if isinstance(given, dict)
        else {"parameters": secret}
    )


def _as_png(image: Image.Image) -> bytes | None:
    """An empty PNG with the size and the texts that a picture had before it was made a JPG, so that it is read in the very same way."""
    comment = image.info.get("comment")
    if image.format != "JPEG" or not isinstance(comment, bytes) or not comment.startswith(OURS):
        return None
    texts, info, out = (
        json.loads(zlib.decompressobj().decompress(comment[len(OURS) :], LONGEST)),
        PngInfo(),
        io.BytesIO(),
    )
    for key, text in texts.items():
        info.add_itxt(key, text)
    Image.new("1", image.size).save(out, "PNG", pnginfo=info)
    return out.getvalue()


def read_bytes(data: bytes) -> dict[str, Any] | None:
    """The same for a JPG that is not in a file yet."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            png = _as_png(image)
        return _read(png) if png else None
    except Exception:  # noqa: BLE001 - as below
        return None


def read(path: Path) -> dict[str, Any] | None:
    """{"program", "prompt", "negative", "settings": {name: text}, "raw"}, and "graph" where the parts were worked out from one of ComfyUI. None if it says nothing."""
    try:
        if path.stat().st_size > FILE or _packed_too_much(path):
            return None
        with Image.open(path) as image:
            png = _as_png(image)
        return _read(png or path)
    except Exception as error:  # noqa: BLE001 - a damaged or strange file only has no prompt
        log.debug("No prompt could be read from a picture: %r", error)
        return None


def _read(source: Path | bytes) -> dict[str, Any] | None:
    from sd_parse import ParserManager

    try:
        found = ParserManager().parse(source if isinstance(source, bytes) else str(source))
        if found and (parts := _parts(found)):
            return parts
        with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as image:
            if (
                image.format not in ("PNG", "WEBP") or image.width * image.height > PIXELS
            ):  # Others change the lowest bits.
                return None
            graph = image.info.get("prompt")
            text = "" if graph else hidden(image)
        found = _of_graph(graph) if graph else _of_text(text) if text else None
        return _parts(found) if found else None
    except Exception as error:  # noqa: BLE001 - a damaged or strange file only has no prompt
        log.debug("No prompt could be read from a picture: %r", error)
        return None


def words(found: dict[str, Any]) -> str:
    """For the model: all parts, the prompts word for word."""
    lines = [
        f"Made with {found['program']}"
        + (", worked out from its graph of nodes, so it can be incomplete" if found.get("graph") else "")
        + ".",
        f"Prompt:\n{found['prompt'] or '(none)'}",
    ]
    if found["negative"]:
        lines.append(f"Negative prompt:\n{found['negative']}")
    if found["settings"]:
        lines.append("Settings: " + ", ".join(f"{k}: {v}" for k, v in found["settings"].items()))
    return "\n\n".join(lines)


BRIEF, SETTING = 4000, 200  # Characters of a prompt, and of one setting, that go along with an attached picture.


def brief(found: dict[str, Any]) -> str:
    """`words`, but never long: it stands in a message, and the model reads that every time."""

    def cut(text: str, limit: int) -> str:
        return text if len(text) <= limit else f"{text[:limit]}… (cut here, view_image_with_prompt gives all of it)"

    settings = {k: cut(str(v), SETTING) for k, v in list(found["settings"].items())[:30]}
    return words(
        {
            **found,
            "prompt": cut(found["prompt"] or "", BRIEF),
            "negative": cut(found["negative"] or "", BRIEF // 2),
            "settings": settings,
        }
    )
