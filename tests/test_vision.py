"""Smart titles, thinking time, and letting the model look at images."""

from __future__ import annotations

import base64
import io
import json
import time

import pytest
from PIL import Image

from server import language, pictures, titles
from server.builtin import view_images
from server.tools import ToolError

from .conftest import path_of, text_of
from .fake_mcp import png
from .tool_helpers import add, allow, config, tool_parts


def picture(path, size, kind=None, **extra):
    Image.new(extra.pop("mode", "RGB"), size, (200, 80, 60)).save(path, kind, **extra)
    return str(path)


def size_of(data_url: str) -> tuple[int, int]:
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",")[1]))).size


# --- titles ---------------------------------------------------------------


def titled(client, chat, title) -> bool:
    deadline = time.time() + 5
    while client.state(chat)["chat"]["title"] != title and time.time() < deadline:
        time.sleep(0.02)
    return client.state(chat)["chat"]["title"] == title


@pytest.fixture
def smart(client):
    client.call("PATCH", "/api/settings", {"smart_titles": True})
    return client


def test_title_is_asked_apart_from_a_chat_that_thinks(smart, requests):
    chat = smart.new_chat(system_prompt="Be brief")
    smart.send(chat, "why do cats purr")
    assert titled(smart, chat, "A fresh name")
    title = requests[-1]  # Turning thinking off inside the chat would make LM Studio read it all again.
    assert title["reasoning_effort"] == "none" and "Be brief" not in str(title) and "why do cats purr" in str(title)


def test_title_asks_inside_a_chat_that_does_not_think(smart, requests):
    chat = smart.new_chat("fake-restart", system_prompt="Be brief")
    smart.send(chat, "why do cats purr")
    assert titled(smart, chat, "A smart name")
    reply, title = requests[-2:]
    assert title["messages"][: len(reply["messages"])] == reply["messages"]  # So the model has read it already.
    assert (
        title["messages"][-1]["content"] == language.fill(titles.ASK, {}) and "reasoning_effort" not in title
    )  # That could change the start of the prompt.
    smart.send(chat, "and dogs?")
    time.sleep(0.2)
    assert len(requests) == 3 and "Write a title" not in str(requests[-1])  # Once, and never part of the chat.


def test_title_is_left_alone(smart, requests):
    chat = smart.new_chat("fake-restart")
    smart.call("PATCH", f"/api/chats/{chat}", {"title": "Mine"})
    smart.send(chat, "hello")
    other = smart.new_chat("fake-restart")
    smart.send(other, "untitled please")  # The model answers with nothing.
    time.sleep(0.3)
    assert smart.state(chat)["chat"]["title"] == "Mine" and smart.state(other)["chat"]["title"] == "untitled please"
    smart.send(other, "something new")
    assert titled(smart, other, "A smart name")  # Another chance after the next reply.


def test_a_new_message_goes_before_the_title(smart, requests):
    chat = smart.new_chat("fake-restart")
    for i in range(3):
        smart.send(chat, f"message {i}")
    assert titled(smart, chat, "A smart name") and len(path_of(smart.state(chat))) == 6


@pytest.mark.parametrize(
    "answer, title",
    [
        ("Why Cats Purr", "Why Cats Purr"),
        ('"Why Cats Purr."\n', "Why Cats Purr"),
        ("**Title: Cats**", "Cats"),
        ("「猫の話」", "猫の話"),
        ("# Cats", "Cats"),
        ("", None),
        ("```openui-lang\nroot = Card([])", None),
        ("root = Card([])", None),
        ("word " * 40, None),
    ],
)
def test_clean_title(answer, title):
    assert titles.clean(answer) == title


# --- thinking -------------------------------------------------------------


def test_thinking_time_is_kept(client):
    chat = client.new_chat()
    for prompt in ("slow think field", "slow think tag", "slow think bare"):
        parts = client.message(chat, client.send(chat, prompt))["parts"]
        assert [p["type"] for p in parts] == ["reasoning", "text"], prompt
        assert 0 <= parts[0]["seconds"] < 20 and "seconds" not in parts[1]
        assert prompt == "slow think field" or parts[0]["seconds"] > 0


# --- looking at images ----------------------------------------------------


def test_scaling(tmp_path):
    def result(path, side=1024):
        data, kind = pictures.scaled(path, side)
        return Image.open(io.BytesIO(data)).size, kind

    small = tmp_path / "s.png"
    picture(small, (100, 50))
    assert pictures.scaled(small, 1024) == (small.read_bytes(), "image/png")
    assert result(small.read_bytes(), 50) == ((50, 25), "image/jpeg")
    turned = Image.Exif()
    turned[0x0112] = 6
    for name, extra in {"a.jpg": {}, "b.webp": {}, "c.bmp": {}, "d.gif": {}, "e.avif": {}}.items():
        path = tmp_path / name
        picture(path, (3000, 1500), **extra)
        assert result(path) == ((1024, 512), "image/jpeg"), name
    path = tmp_path / "phone.jpg"
    picture(path, (3000, 1500), exif=turned)
    assert result(path)[0] == (512, 1024)
    path = tmp_path / "clear.png"
    picture(path, (3000, 1500), mode="RGBA")
    assert result(path) == ((1024, 512), "image/png")
    path.write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    with pytest.raises(pictures.Unreadable):
        pictures.scaled(path, 1024)


def test_view_images_only_opens_allowed_files(tmp_path):
    pics = tmp_path / "Pics"
    pics.mkdir()
    good, outside = picture(pics / "a b.jpg", (2000, 1000)), picture(tmp_path / "secret.png", (10, 10))
    result = view_images(
        [str(pics)],
        tmp_path / "media",
        {"paths": [good, outside, str(pics / "none.png"), "/api/media/../chat.db", r"\\evil\x.png"]},
    )
    assert (
        len(result.images) == 1
        and not result.error
        and result.text.startswith(f"Image 1: {good}\nNot shown: ")
        and result.text.count("Not shown") == 4
    )
    assert view_images([str(pics)], tmp_path, {"paths": [outside]}).error
    many = view_images([str(pics)], tmp_path, {"paths": [good] * 7})
    assert len(many.images) == 5 and "first 5" in many.text
    for bad in ({}, {"paths": []}, {"paths": [5]}):
        with pytest.raises(ToolError):
            view_images([str(pics)], tmp_path, bad)


@pytest.fixture
def seeing(client, tmp_path):
    (tmp_path / "Pics").mkdir()
    client.call("PATCH", "/api/settings", {"image_folders": [str(tmp_path / "Pics")]})
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    allow(client, "view_images", server="images")
    return client


def test_the_model_sees_the_images(seeing, requests, tmp_path):
    paths = [picture(tmp_path / "Pics" / f"{i}.jpg", (3000, 2000 + i)) for i in range(2)]
    chat = seeing.new_chat()
    message = seeing.message(chat, seeing.send(chat, "call images__view_images " + json.dumps({"paths": paths})))
    assert "[saw 2 images]" in text_of(message)
    content = requests[-1]["messages"][-1]["content"]
    assert content[0]["text"].startswith("Image 1: ") and [size_of(p["image_url"]["url"])[0] for p in content[1:]] == [
        1024,
        1024,
    ]
    part = tool_parts(message)[0]
    assert len(part["images"]) == 2 and "base64" not in json.dumps(message)
    # The next request repeats them exactly, so nothing is reread.
    seeing.send(chat, "thanks")
    assert requests[-1]["messages"][: len(requests[-2]["messages"])] == requests[-2]["messages"]
    assert "base64" not in seeing.http.get(f"/api/chats/{chat}/context").text


def test_not_offered_to_a_model_that_cannot_see(seeing, requests, monkeypatch):
    llm = seeing.served.app.state.api.llm
    real = llm.models

    async def blind(url, **more):
        return [{**m, "vision": False} for m in await real(url, **more)]

    monkeypatch.setattr(llm, "models", blind)
    seeing.call("GET", "/api/status")
    seeing.send(seeing.new_chat(), "hello")
    assert [t["function"]["name"] for t in requests[-1]["tools"]] == [
        "images__list_images",
        "images__view_image_with_prompt",
    ]


def test_images_from_servers_are_seen_too(client, requests):
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "picture")
    chat = client.new_chat()
    assert "[saw 1 images]" in text_of(client.message(chat, client.send(chat, "call fake__picture {}")))
    url = requests[-1]["messages"][-1]["content"][1]["image_url"]["url"]
    assert base64.b64decode(url.split(",")[1]) == png()
