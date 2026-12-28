"""Pictures as JPG in place of PNG, see server/compress.py. All pictures are drawn here."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import random
import time

import pytest
from PIL import Image, PngImagePlugin

from server import compress, media, picture_info

from .conftest import path_of
from .test_library import attach
from .test_plugins import change, editing, forge, forged  # noqa: F401
from .test_picture_info import GRAPH, TEXT, hide, right
from .test_users import share, visitor


def drawn(size=(360, 480), mode="RGB", seed=1, **text) -> bytes:
    """Soft colours with a little grain, which a PNG is bad at, as with a photograph."""
    dice, small = random.Random(seed), Image.new("RGB", (6, 8))
    small.putdata([tuple(dice.randrange(256) for _ in range(3)) for _ in range(48)])
    grain = Image.frombytes("RGB", size, dice.randbytes(size[0] * size[1] * 3))
    image = Image.blend(small.resize(size, Image.Resampling.BICUBIC), grain, 0.04).convert(mode)
    info, out = PngImagePlugin.PngInfo(), io.BytesIO()
    for key, value in text.items():
        info.add_text(key, value)
    image.save(out, "PNG", pnginfo=info)
    return out.getvalue()


def file(tmp_path, data: bytes):
    path = tmp_path / "a.png"
    path.write_bytes(data)
    return path


# --- one picture ----------------------------------------------------------


def test_how_it_was_made_stays_the_same(tmp_path):
    for texts in (
        {"parameters": TEXT},
        {"prompt": json.dumps(GRAPH), "workflow": "{}"},
        {},
        {
            "parameters": "Ein Fuchs im Schnee, 雪の狐\nSteps: 5, Sampler: Euler, CFG scale: 7, Seed: 7, Size: 360x480, Model: m, Version: f2.0.1"
        },
    ):
        path = file(tmp_path, drawn(**texts))
        before = picture_info.read(path)
        assert bool(before) == bool(texts)
        data = compress.as_jpg(path, 92)
        assert len(data) < path.stat().st_size / 3
        (tmp_path / "b.jpg").write_bytes(data)
        assert picture_info.read(tmp_path / "b.jpg") == before
        with Image.open(tmp_path / "b.jpg") as jpg, Image.open(path) as png:
            assert jpg.size == png.size
    # Other programs look for the prompt where Forge writes it in a JPG itself. Ours is left out here.
    with Image.open(io.BytesIO(compress.as_jpg(file(tmp_path, drawn(parameters=TEXT)), 92))) as jpg:
        jpg.save(tmp_path / "c.jpg", exif=jpg.getexif(), comment=b"")
    right(picture_info.read(tmp_path / "c.jpg"))


@pytest.mark.parametrize("sign", ["stealth_pnginfo", "stealth_pngcomp", "stealth_rgbcomp"])
def test_text_hidden_in_the_pixels(tmp_path, sign, monkeypatch):
    monkeypatch.setattr(compress, "SMALL", 0)
    monkeypatch.setattr(compress, "WORTH", 100)
    path = hide(tmp_path / "a.png", sign, TEXT)
    (tmp_path / "b.jpg").write_bytes(compress.as_jpg(path, 92))
    assert picture_info.read(tmp_path / "b.jpg") == picture_info.read(path)


def test_what_stays_a_png(tmp_path):
    clear, big = Image.open(io.BytesIO(drawn(mode="RGBA"))), io.BytesIO()
    clear.putpixel((3, 3), (0, 0, 0, 0))
    clear.save(big, "PNG")
    flat = io.BytesIO()
    lines = Image.new("RGB", (2400, 2400), "white")
    for y in range(0, 2400, 4):
        lines.paste((y % 255, 0, 0), (y % 7, y, 2400 - y % 11, y + 1))
    lines.save(flat, "PNG", compress_level=1)
    for data, why in (
        (big.getvalue(), "transparent"),
        (drawn((40, 40)), "small already"),
        (flat.getvalue(), "small"),
        (b"\x89PNG\r\n\x1a\n" + b"x" * 99_000, "could not be read"),
        (drawn(note=random.Random(1).randbytes(90_000).hex()), "too long"),
    ):
        with pytest.raises(compress.Kept, match=why):
            compress.as_jpg(file(tmp_path, data), 92)


# --- in the app -----------------------------------------------------------


def name_of(url: str) -> str:
    return url.removeprefix("/api/media/")


@pytest.fixture
def lib(client, monkeypatch):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    monkeypatch.setattr(compress, "LET_GO", 0.05)
    return client


def used(client, data):
    """In a message, and by that in the Library."""
    part, chat = attach(client, "fox.png", data), client.new_chat()
    client.send(chat, "look", attachments=[part])
    return part, chat


def gone(path):
    deadline = time.time() + 5
    while path.exists():
        assert time.time() < deadline
        time.sleep(0.02)


def test_every_place_goes_on_with_the_jpg(lib, tmp_path, requests):
    data = drawn(parameters=TEXT)
    part, chat = used(lib, data)
    url, png = part["url"], tmp_path / "media" / name_of(part["url"])
    link = lib.call("POST", "/api/links", {"kind": "chat", "target": chat, "access": "open", "options": {}})["token"]
    before = lib.state(chat)["messages"][0]["parts"]
    whole = lib.call("GET", f"{url}/file")
    made = whole.pop("made")
    assert whole == {"size": len(data), "compressed": False, "may": True} and made["prompt"]
    done = lib.call("POST", f"{url}/compress")
    gone(png)
    jpg = media.smaller(png)
    small = jpg.read_bytes()
    assert done == {"before": len(data), "size": len(small), "compressed": True, "may": False} and lib.call(
        "GET", f"{url}/file"
    ) == {"size": len(small), "compressed": True, "may": False, "made": made}
    assert "compressed already" in lib.call("POST", f"{url}/compress", expect=409)["error"]
    # No message changed, and the same address gives the new file.
    assert lib.state(chat)["messages"][0]["parts"] == before
    got = lib.http.get(url)
    assert got.content == small and got.headers["content-type"] == "image/jpeg"
    # The Library: its size, a download, and nothing is missing or left over.
    [item] = lib.call("GET", "/api/library")["items"]
    assert item["compressed"] and lib.call("GET", f"/api/library/{item['id']}")["compressed"]
    assert (
        item["size"] == len(small)
        and item["url"] == url
        and lib.call("GET", "/api/library/disk") | {"view": 0, "all": 0}
        == {"strays": [], "missing": [], "view": 0, "all": 0}
    )
    download = lib.http.get(f"/api/library/{item['id']}/file")
    assert download.content == small and "fox.jpg" in download.headers["content-disposition"]
    # The model, and what it looks up.
    lib.send(chat, "and again")
    assert base64.b64encode(small[:300]).decode()[:300] in json.dumps(requests[-1]["messages"])
    # A shared link and a page to save.
    assert lib.http.get(f"/api/s/{link}/media/{name_of(url)}").content == small
    page = lib.http.post(f"/api/chats/{chat}/copy.html", json={"options": {}}, headers={"Origin": lib.base}).text
    assert "data:image/jpeg;base64," + base64.b64encode(small).decode()[:200] in page
    # The sizes of users.
    [me] = lib.call("GET", "/api/admin")["users"]
    assert me["storage"]["pictures"] == len(small)


def test_an_export_can_be_read_again(lib, start_app, tmp_path):
    part, chat = used(lib, drawn(parameters=TEXT))
    lib.call("POST", f"{part['url']}/compress")
    png = tmp_path / "media" / name_of(part["url"])
    gone(png)
    small = media.smaller(png).read_bytes()
    file_ = lib.call("GET", f"/api/chats/{chat}/export.json")
    name = media.name_of(small, "image/jpeg")
    assert list(file_["media"]) == [name] and part["url"] not in json.dumps(file_)
    # Also when the chat and its picture are gone.
    lib.call("DELETE", f"/api/chats/{chat}")
    assert not media.smaller(png).exists()
    back = lib.call("POST", "/api/chats/import", file_, expect=201)["id"]
    shown = path_of(lib.state(back))[0]["parts"][0]
    assert shown["url"] == f"/api/media/{name}" and lib.http.get(shown["url"]).content == small


def test_the_same_png_again_and_deleting(lib, tmp_path):
    data = drawn()
    part, chat = used(lib, data)
    lib.call("POST", f"{part['url']}/compress")
    png = tmp_path / "media" / name_of(part["url"])
    gone(png)
    again = attach(lib, "again.png", data)
    assert again["url"] == part["url"] and not png.exists() and media.smaller(png).exists()
    other = lib.new_chat()
    lib.send(other, "here too", attachments=[again])
    lib.call("DELETE", f"/api/chats/{chat}")
    assert media.smaller(png).exists()
    lib.call("DELETE", f"/api/chats/{other}")
    assert not list((tmp_path / "media").glob("*.jpg"))


def test_only_what_is_all_their_own(lib):
    part, chat = used(lib, drawn())
    ann = visitor(lib, "Ann")
    ann.call("GET", f"{part['url']}/file", expect=404)
    ann.call("POST", f"{part['url']}/compress", expect=404)
    share(lib, "chat", chat, ann, "full")
    assert ann.call("GET", f"{part['url']}/file")["may"] is False
    ann.call("POST", f"{part['url']}/compress", expect=403)
    # Ann has it in a chat of her own now, so it is not only the first user's either.
    ann.send(ann.new_chat(), "mine", attachments=[attach(ann, "hers.png", drawn())])
    lib.call("POST", f"{part['url']}/compress", expect=403)


def run(client, work):
    api = client.served.app.state.api
    return asyncio.run_coroutine_threadsafe(work(), api.describer.loop.get_loop()).result(10)


def as_made(client, *parts):
    api = client.served.app.state.api
    for one in parts:
        run(
            client,
            lambda one=one: api.db.run(
                lambda c: (
                    c.execute(
                        "UPDATE library_items SET made = ? WHERE id = ?", (json.dumps({"plugin": "forge"}), one["id"])
                    )
                    and None
                )
            ),
        )


def test_all_that_are_there(lib, tmp_path):
    first, second, mine = (used(lib, drawn(seed=n))[0] for n in (1, 2, 3))
    as_made(lib, first, second)
    size = sum((tmp_path / "media" / name_of(p["url"])).stat().st_size for p in (first, second))
    assert lib.call("GET", "/api/compress") == {"count": 2, "size": size, "running": False, "done": 0, "saved": 0}
    lib.call("POST", "/api/compress")
    deadline = time.time() + 10
    while (now := lib.call("GET", "/api/compress"))["running"] and time.time() < deadline:
        time.sleep(0.05)
    assert (now["count"], now["done"], now["running"]) == (0, 2, False) and now["saved"] > size / 2
    assert not lib.call("GET", f"{mine['url']}/file")["compressed"]
    ann = visitor(lib, "Ann")
    ann.call("GET", "/api/compress", expect=403)
    ann.call("POST", "/api/compress", expect=403)


def test_by_itself_only_when_switched_on(lib, tmp_path):
    api = lib.served.app.state.api
    part, _ = used(lib, drawn(parameters=TEXT))
    mine, _ = used(lib, drawn(seed=2))
    plain, _ = used(lib, drawn((40, 40), seed=3))
    as_made(lib, part, plain)
    path = lambda one: tmp_path / "media" / name_of(one["url"])  # noqa: E731
    look = lambda: run(lib, api.compressor.look)  # noqa: E731
    for one in (part, mine, plain):
        os.utime(path(one), (time.time() - 90_000,) * 2)
    api.compressor.calm = 0
    assert lib.call("GET", "/api/settings")["compress_pictures"] is False and look() == 0
    lib.call("PATCH", "/api/settings", {"compress_pictures": True, "compress_after": 48})
    assert look() == 0  # Too young.
    lib.call("PATCH", "/api/settings", {"compress_after": 24})
    api.compressor.calm = 1000
    assert look() == 0  # Somebody is here.
    api.compressor.calm = 0
    assert look() == 1 and look() == 0
    gone(path(part))
    assert path(mine).exists() and path(plain).exists()  # What the user brought, and one that is not worth it.
    lib.call("PATCH", "/api/settings", {"compress_quality": 10}, expect=400)


def test_closing_in_the_middle_loses_nothing(tmp_path):
    png = tmp_path / ("a" * 32 + ".png")
    png.write_bytes(drawn())
    (tmp_path / f"{png.name}.half").write_bytes(b"half")
    media.settle(tmp_path)
    assert (
        png.exists()
        and [p.name for p in tmp_path.iterdir()] == [png.name]
        and media.find(tmp_path, png.name)[1] == "image/png"
    )
    compress.replace(tmp_path, png.name, 92)
    assert png.exists() and media.find(tmp_path, png.name)[1] == "image/jpeg"  # Both for a moment.
    media.settle(tmp_path)
    assert not png.exists() and media.find(tmp_path, png.name)[1] == "image/jpeg"


def test_forge_edits_a_compressed_picture(editing, forge, tmp_path):  # noqa: F811
    client = editing[0]
    chat = client.new_chat()
    message = client.send(chat, "a car", attachments=[part := attach(client, "car.png", drawn((600, 400)))])
    client.call("POST", f"{part['url']}/compress")
    small = client.http.get(part["url"]).content
    extra = change(client, chat, message, preset="k")
    assert extra["status"] == "done", extra
    assert extra["from"][0]["url"] == part["url"] and small[:3] == b"\xff\xd8\xff"


def test_many_at_once(lib, tmp_path):
    """Every picture of a larger database is still found by everything that names it, and nothing else on the disk is touched."""
    parts, chats = [], []
    for n in range(40):
        part, chat = used(lib, drawn((200, 240), seed=n))
        parts.append(part)
        chats.append(chat)
    as_made(lib, *parts[:30])
    kept = {p["url"]: lib.http.get(p["url"]).content for p in parts}
    states = [lib.state(c) for c in chats]
    lib.call("POST", "/api/compress")
    deadline = time.time() + 30
    while lib.call("GET", "/api/compress")["running"] and time.time() < deadline:
        time.sleep(0.1)
    time.sleep(0.3)
    assert len(list((tmp_path / "media").glob("*.jpg"))) == 30 and len(list((tmp_path / "media").glob("*.png"))) == 10
    assert [lib.state(c) for c in chats] == states
    for n, part in enumerate(parts):
        now = lib.http.get(part["url"])
        assert now.status_code == 200 and (
            now.content[:3] == b"\xff\xd8\xff" if n < 30 else now.content == kept[part["url"]]
        )
        with Image.open(io.BytesIO(now.content)) as image:
            assert image.size == (200, 240)
    found = lib.call("GET", "/api/library/disk")
    assert found["strays"] == found["missing"] == []
    run(lib, lambda: asyncio.to_thread(media.remove_unused, tmp_path / "media", {name_of(p["url"]) for p in parts}))
    assert len(list((tmp_path / "media").iterdir())) == 40
