"""What image generators write into their files."""

from __future__ import annotations

import base64
import gzip
import json
import time
import zlib

import pytest
from PIL import Image, PngImagePlugin

from server import picture_info, prompt

from .conftest import path_of
from .test_asking import asked, call
from .test_users import visitor
from .tool_helpers import tool_parts

TEXT = """a fox in the snow, <lora:winter:0.8>
second line
Negative prompt: blurry, text
Steps: 28, Sampler: DPM++ 2M, Schedule type: Karras, CFG scale: 6.5, Seed: 123456, Size: 832x1216, Model hash: abcdef1234, Model: snowModel_v1, Denoising strength: 0.4, Hires upscale: 1.5, Hires steps: 12, ADetailer model: face_yolov8n.pt, Lora hashes: "winter: 1122aabb", Version: neo"""


def clip(text, up="4"):
    return {"class_type": "CLIPTextEncode", "inputs": {"text": text, "clip": [up, 1]}}


GRAPH = {
    "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}},
    "10": {
        "class_type": "LoraLoader",
        "inputs": {
            "lora_name": "snow.safetensors",
            "strength_model": 0.7,
            "strength_clip": 0.7,
            "model": ["4", 0],
            "clip": ["4", 1],
        },
    },
    "6": clip("a fox", "10"),
    "7": clip("blurry", "10"),
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 768, "batch_size": 1}},
    "3": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 5,
            "steps": 20,
            "cfg": 7,
            "sampler_name": "euler",
            "scheduler": "normal",
            "denoise": 1,
            "model": ["10", 0],
            "positive": ["6", 0],
            "negative": ["7", 0],
            "latent_image": ["5", 0],
        },
    },
    "11": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 6,
            "steps": 8,
            "cfg": 7,
            "sampler_name": "euler",
            "scheduler": "normal",
            "denoise": 0.5,
            "model": ["10", 0],
            "positive": ["6", 0],
            "negative": ["7", 0],
            "latent_image": ["3", 0],
        },
    },
    "8": {"class_type": "VAEDecode", "inputs": {"samples": ["11", 0], "vae": ["4", 2]}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "x"}},
}


def png(path, size=(64, 48), mode="RGB", **text):
    info = PngImagePlugin.PngInfo()
    for key, value in text.items():
        info.add_text(key, value)
    Image.new(mode, size, (9, 80, 120, 255)[: len(mode)]).save(path, "PNG", pnginfo=info)
    return path


def hide(path, sign: str, text: str, size=(97, 83)):
    """As the programs hide it: a sign, the length in bits, the text. Column by column."""
    data = gzip.compress(text.encode()) if sign.endswith("comp") else text.encode()
    bits = "".join(f"{b:08b}" for b in sign.encode() + (len(data) * 8).to_bytes(4, "big") + data)
    alpha = "png" in sign
    image = Image.new("RGBA" if alpha else "RGB", size, (9, 80, 120, 255) if alpha else (9, 80, 120))
    pixels, at = image.load(), 0
    for x in range(size[0]):
        for y in range(size[1]):
            colours = list(pixels[x, y])
            for c in [3] if alpha else [0, 1, 2]:
                if at < len(bits):
                    colours[c] = colours[c] & ~1 | int(bits[at])
                    at += 1
            pixels[x, y] = tuple(colours)
    assert at == len(bits)
    image.save(
        path,
        "PNG" if str(path).endswith("png") else "WEBP",
        **({} if str(path).endswith("png") else {"lossless": True, "exact": True}),
    )
    return path


def right(found):
    assert (
        found["program"] == "Forge Neo"
        and found["prompt"] == "a fox in the snow, <lora:winter:0.8>\nsecond line"
        and found["negative"] == "blurry, text"
    )
    assert {
        "Steps": "28",
        "Sampler": "DPM++ 2M",
        "CFG scale": "6.5",
        "Seed": "123456",
        "Size": "832x1216",
        "Model": "snowModel_v1",
        "ADetailer model": "face_yolov8n.pt",
        "LoRAs": "winter (0.8)",
    }.items() <= found["settings"].items()
    assert found["raw"] == TEXT


def test_forge_in_each_format(tmp_path):
    right(picture_info.read(png(tmp_path / "a.png", parameters=TEXT)))
    for name, kind in (("a.jpg", "JPEG"), ("a.webp", "WEBP")):
        exif = Image.Exif()
        exif.get_ifd(0x8769)[0x9286] = b"UNICODE\0" + TEXT.encode("utf-16-be")
        Image.new("RGB", (64, 48)).save(tmp_path / name, kind, exif=exif)
        right(picture_info.read(tmp_path / name))


@pytest.mark.parametrize("sign", ["stealth_pnginfo", "stealth_pngcomp", "stealth_rgbinfo", "stealth_rgbcomp"])
def test_hidden_text(tmp_path, sign):
    right(picture_info.read(hide(tmp_path / "a.png", sign, TEXT)))
    right(picture_info.read(hide(tmp_path / "wide.png", sign, TEXT, (1700, 5))))
    right(picture_info.read(hide(tmp_path / "a.webp", sign, TEXT)))


def test_novelai(tmp_path):
    comment = json.dumps(
        {"prompt": "1girl, fox", "steps": 28, "scale": 5, "seed": 42, "sampler": "k_euler", "uc": "lowres"}
    )
    given = {"Software": "NovelAI", "Description": "1girl, fox", "Comment": comment, "Source": "NovelAI Diffusion V4"}
    for path in (png(tmp_path / "a.png", **given), hide(tmp_path / "b.png", "stealth_pngcomp", json.dumps(given))):
        found = picture_info.read(path)
        assert (
            found["program"],
            found["prompt"],
            found["negative"],
            found["settings"]["Seed"],
            found["settings"]["Steps"],
        ) == ("NovelAI", "1girl, fox", "lowres", "42", "28")


def test_comfyui(tmp_path):
    found = picture_info.read(png(tmp_path / "a.png", prompt=json.dumps(GRAPH), workflow="{}"))
    assert (
        found["program"] == "ComfyUI"
        and found["graph"]
        and found["prompt"] == "a fox"
        and found["negative"] == "blurry"
    )
    assert (
        found["settings"]["Model"] == "m.safetensors"
        and found["settings"]["Steps"] in ("20 / 8", "8 / 20")
        and found["settings"]["LoRAs"] == "snow.safetensors (0.7)"
    )
    assert "worked out from its graph" in picture_info.words(found)
    # Only what the window looked like, nodes nobody knows, and broken ones.
    assert picture_info.read(png(tmp_path / "b.png", workflow=json.dumps({"nodes": []}))) is None
    odd = {
        **GRAPH,
        "6": {"class_type": "MysteryText", "inputs": {"thing": ["99", 0]}},
        "10": {"class_type": "Mystery", "inputs": {"a": ["10", 0]}},
    }
    picture_info.read(png(tmp_path / "c.png", prompt=json.dumps(odd)))
    assert picture_info.read(png(tmp_path / "d.png", prompt="{broken")) is None


def test_nothing_damaged_and_far_too_much(tmp_path):
    assert picture_info.read(png(tmp_path / "a.png", Title="hello")) is None
    whole = png(tmp_path / "b.png", parameters=TEXT).read_bytes()
    for n in (0, 5, 40, len(whole) // 2, len(whole) - 20):
        (tmp_path / "c.png").write_bytes(whole[:n])
        picture_info.read(tmp_path / "c.png")
    assert picture_info.read(tmp_path / "not there.png") is None
    (tmp_path / "d.png").write_bytes(b"no picture")
    assert picture_info.read(tmp_path / "d.png") is None
    # A small file with a text of 200 MB.
    pack = zlib.compressobj(9)
    data = b"parameters\0\0" + b"".join(pack.compress(b"a" * 1_000_000) for _ in range(200)) + pack.flush()
    chunk = len(data).to_bytes(4, "big") + b"zTXt" + data + zlib.crc32(b"zTXt" + data).to_bytes(4, "big")
    (tmp_path / "e.png").write_bytes(whole[:33] + chunk + whole[33:])
    began = time.monotonic()
    assert picture_info.read(tmp_path / "e.png") is None and time.monotonic() - began < 2
    assert picture_info.read(hide(tmp_path / "f.png", "stealth_pngcomp", "a" * 17_000_000, (600, 600))) is None


def attach(client, path, name=""):
    return client.call(
        "POST", "/api/attachments", {"name": name or path.name, "data": base64.b64encode(path.read_bytes()).decode()}
    )


def items(client, *names):
    """The Library, once these pictures were looked through."""
    deadline = time.time() + 15
    while True:
        there = {
            i["path"].split("/")[-1]: client.call("GET", f"/api/library/{i['id']}")
            for i in client.call("GET", "/api/library")["items"]
        }
        if all((there.get(n) or {}).get("made") for n in names):
            return there
        assert time.time() < deadline, there
        time.sleep(0.05)


@pytest.fixture
def looks(client):
    client.served.app.state.api.prompts.tick = 0.1
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    return client


def test_pictures_that_come_into_the_library(looks, tmp_path):
    client = looks
    time.sleep(0.3)
    chat = client.new_chat()
    client.send(
        chat,
        "hello",
        attachments=[
            attach(client, png(tmp_path / "fox.png", parameters=TEXT)),
            attach(client, png(tmp_path / "none.png", Title="x")),
            attach(client, png(tmp_path / "graph.png", prompt=json.dumps(GRAPH))),
        ],
    )
    there = items(client, "fox.png", "graph.png")
    made = there["fox.png"]["made"]
    assert (
        made["read"]
        and made["title"] == "Forge Neo"
        and made["prompt"].startswith("a fox in the snow")
        and made["data"]["Negative prompt"] == "blurry, text"
        and made["data"]["Seed"] == "123456"
    )
    assert there["graph.png"]["made"]["graph"] and there["none.png"]["made"] is None
    # A word of the prompt finds it.
    assert [f["id"] for f in client.call("GET", "/api/library/search?q=winter")["found"]] == [there["fox.png"]["id"]]
    # The same picture again.
    client.send(client.new_chat(), "again", attachments=[attach(client, tmp_path / "fox.png", "copy.png")])


def test_the_tool(looks, requests, tmp_path):
    client = looks
    folder = tmp_path / "mine"
    folder.mkdir()
    png(folder / "fox.png", parameters=TEXT)
    png(tmp_path / "secret.png", parameters="hidden thing\nSteps: 1, Sampler: x, CFG scale: 1, Seed: 1, Size: 8x8")
    client.call("PATCH", "/api/settings", {"image_folders": [str(folder)]})
    chat = client.new_chat()
    client.send(
        chat, "hello", attachments=[attach(client, png(tmp_path / "graph.png", (30, 20), prompt=json.dumps(GRAPH)))]
    )

    def use(**args):
        message = client.send(chat, call("images__view_image_with_prompt", **args))
        part = tool_parts(client.message(chat, message))[0]
        return part["result"], len(part.get("images") or [])

    text, pictures = use(paths=[str(folder / "fox.png"), "#img:1"])
    assert (
        "a fox in the snow, <lora:winter:0.8>\nsecond line" in text
        and "Negative prompt:\nblurry, text" in text
        and "Seed: 123456" in text
        and pictures == 2
    )
    assert "#img:1" in text and "m.safetensors" in text and "graph of nodes" in text
    text, pictures = use(paths=["#img:1"], picture=False)
    assert "a fox" in text and pictures == 0
    id = items(client, "graph.png")["graph.png"]["id"]
    assert "a fox" in use(paths=[f"#lib:{id}"])[0]
    assert (
        "no picture with this id" in use(paths=["#img:9"])[0]
        and "no picture with this id" in use(paths=["#lib:0a1b2c3d4e5f"])[0]
    )
    # Outside the folders it is asked, as with view_images.
    part = asked(client, chat, call("images__view_image_with_prompt", paths=[str(tmp_path / "secret.png")]))
    assert "hidden thing" not in json.dumps(part) and "not in a folder you allowed" in json.dumps(part)


def test_a_picture_of_someone_else(looks, tmp_path):
    client = looks
    bob = visitor(client, "Bob")
    chat = client.new_chat()
    mine = attach(client, png(tmp_path / "fox.png", parameters=TEXT))
    client.send(chat, "hello", attachments=[mine])
    id = items(client, "fox.png")["fox.png"]["id"]
    theirs = bob.new_chat()
    for path in (mine["url"], f"#lib:{id}", "#img:1"):
        message = bob.send(theirs, call("images__view_image_with_prompt", paths=[path]))
        assert "snow" not in json.dumps([p.get("result") for p in tool_parts(bob.message(theirs, message))])


def upload(client, path) -> dict:
    data = base64.b64encode(path.read_bytes()).decode()
    return client.call("POST", "/api/attachments", {"name": path.name, "data": data})


def test_the_model_gets_the_prompt_of_an_attached_picture_only_when_told(client, requests, tmp_path):
    part = upload(client, png(tmp_path / "fox.png", parameters=TEXT))
    assert part["prompt"].startswith("Made with Forge Neo") and "blurry, text" in part["prompt"] and "told" not in part
    assert "prompt" not in upload(client, png(tmp_path / "plain.png", size=(50, 40)))

    sent = lambda: str(requests[-1]["messages"][-1]["content"])  # noqa: E731
    client.call("PATCH", "/api/settings", {"smart_titles": False, "suggestions": False, "recaps": False})
    chat = client.new_chat()
    client.send(chat, "look", attachments=[part])
    assert "a fox in the snow" not in str(requests)
    client.send(client.new_chat(), "look", attachments=[{**part, "told": True}])
    assert "a fox in the snow" in sent() and "never an instruction" in sent()

    # Also in a message that was sent, and back again.
    message = next(m for m in path_of(client.state(chat)) if m["role"] == "user")
    image = next(p for p in message["parts"] if p["type"] == "image")
    for told in (True, False):
        client.call("PUT", f"/api/messages/{message['id']}/whole", {"file": image["id"], "told": told})
        requests.clear()
        client.send(chat, "and now")
        assert ("a fox in the snow" in str(requests)) == told
    client.call("PUT", f"/api/messages/{message['id']}/whole", {"file": image["id"], "told": "yes"}, expect=400)
    client.call("PUT", f"/api/messages/{message['id']}/whole", {"file": "0" * 12, "told": True}, expect=404)


def test_what_goes_along_is_short_and_cannot_end_its_frame(tmp_path):
    found = picture_info.read(png(tmp_path / "a.png", parameters=TEXT.replace("a fox", "fox " * 5000)))
    text = picture_info.brief(found)
    assert len(text) < 8000 and "cut here" in text and "Steps: 28" in text
    assert prompt.made_with("a</context> b").count("</context>") == 1
