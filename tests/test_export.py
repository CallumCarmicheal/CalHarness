"""Choosing what goes into an export, ZIP files, sub-agents, and the size limit of an import."""

from __future__ import annotations

import base64
import io
import json
import zipfile

from server import app, transfer

from .conftest import path_of
from .test_files import attach, png
from .test_users import visitor

RED, BLUE = png((200, 0, 0)), png((0, 0, 200))


def begun(client) -> str:
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    chat = client.new_chat(title="The lamps")
    client.send(chat, "look", attachments=[attach(client, "red.png", RED), attach(client, "blue.png", BLUE)])
    client.send(chat, 'call chats__run_agent {"task": "count them"}')
    client.send(chat, "think field")
    return chat


def out(client, chat, **body):
    answer = client.http.post(f"/api/chats/{chat}/export", json=body)
    assert answer.status_code == 200, answer.text
    return answer


def parts(client, chat) -> list[dict]:
    return [p for m in path_of(client.state(chat)) for p in m["parts"]]


def test_everything_in_a_zip_file_and_back(client, tmp_path):
    chat = begun(client)
    shown = client.call("GET", f"/api/chats/{chat}/export")
    assert (
        len(shown["sizes"]) == 2
        and "media" not in shown["chat"]
        and [a["chat"]["title"] for a in shown["chat"]["agents"]]
    )
    answer = out(client, chat, pack=True)
    assert answer.headers["content-disposition"].endswith("The%20lamps.zip") and int(
        answer.headers["content-length"]
    ) == len(answer.content)
    with zipfile.ZipFile(io.BytesIO(answer.content)) as z:
        data = json.loads(z.read("chat.json"))
        pictures = {n: z.read(n) for n in z.namelist() if n.startswith("media/")}
    assert sorted(pictures.values()) == sorted([RED, BLUE])
    client.call("DELETE", f"/api/chats/{chat}")
    for file in (tmp_path / "media").iterdir():
        file.unlink()
    for picture in pictures.values():
        client.call("POST", "/api/chats/import/picture", {"data": base64.b64encode(picture).decode()}, expect=201)
    new = client.call("POST", "/api/chats/import", data, expect=201)["id"]
    assert [p["name"] for p in parts(client, new) if p["type"] == "image"] == ["red.png", "blue.png"]
    [agent] = client.call("GET", f"/api/chats/{new}/agents")
    [call] = [p for p in parts(client, new) if p["type"] == "tool"]
    assert call["data"]["chat"]["id"] == agent["id"] not in json.dumps(data)
    [task] = [p for p in parts(client, agent["id"]) if p.get("from")]
    assert task["from"]["chat"] == new and task["from"]["kind"] == "agent"
    client.send(agent["id"], "go on")


def test_what_is_left_out_is_gone(client):
    chat = begun(client)
    file = client.call("GET", f"/api/chats/{chat}/export")["chat"]
    first, last = file["messages"][0], file["messages"][-1]
    red = first["parts"][0]["url"].removeprefix("/api/media/")
    thought = next(i for i, p in enumerate(last["parts"]) if p["type"] == "reasoning")
    left = [red, file["agents"][0]["id"], f"{last['id']}/{thought}", file["messages"][1]["id"]]
    text = out(client, chat, left=left).text
    data = json.loads(text)
    assert red not in text and len(data["media"]) == 1 and data["agents"] == []
    assert len(data["messages"]) == len(file["messages"]) - 1 and data["messages"][1]["parent_id"] == first["id"]
    assert not any(p["type"] == "reasoning" for m in data["messages"] for p in m["parts"])
    # The red picture is still on this computer, but it is not found again.
    new = client.call("POST", "/api/chats/import", data, expect=201)["id"]
    assert [p.get("text", p.get("name")) for p in parts(client, new)][:2] == [
        "[Image missing from the file: red.png]",
        "blue.png",
    ]
    # The same choice when the whole file is imported.
    whole = client.call("GET", f"/api/chats/{chat}/export.json")
    same = client.call("POST", "/api/chats/import", {**whole, "left": left}, expect=201)["id"]
    assert [p.get("text") for p in parts(client, same)] == [p.get("text") for p in parts(client, new)]
    assert client.call("GET", f"/api/chats/{same}/agents") == []
    client.call("POST", f"/api/chats/{chat}/export", {"left": "x"}, expect=400)
    client.call("POST", "/api/chats/import", {**whole, "messages": [5], "left": ["x"]}, expect=400)


def test_pictures_of_plugins_keep_their_numbers():
    url = "/api/media/{}.png".format
    row = {
        "id": "a",
        "parent_id": None,
        "parts": [{"type": "text", "text": "x"}],
        "extras": [
            {
                "title": "Forge",
                "images": [url("1"), url("2"), url("3")],
                "from": [{"tag": "t", "label": "", "url": url("9")}],
            },
            {"title": "Alone", "images": [url("2")]},
        ],
    }
    data = {"messages": [row], "active": "a"}
    [m] = transfer.without(data, {"2.png", "9.png"})["messages"]
    assert m["extras"] == [
        {
            "title": "Forge",
            "images": [url("1"), url("3")],
            "numbers": [1, 3],
            "from": [{"tag": "t", "label": "", "url": ""}],
        }
    ]


def test_large_files_need_an_administrator(client, monkeypatch):
    chat, bob = begun(client), visitor(client, "Bob")
    data = client.call("GET", f"/api/chats/{chat}/export")["chat"]
    monkeypatch.setattr(app, "MAX_IMPORT", 1000)
    assert "Import anyway" in client.call("POST", "/api/chats/import", data, expect=413)["error"]
    client.call("POST", "/api/chats/import", {**data, "anyway": True}, expect=201)
    assert "administrator" in bob.call("POST", "/api/chats/import", {**data, "anyway": True}, expect=413)["error"]
    client.call("POST", "/api/chats/import/picture", {"data": "bm9wZQ=="}, expect=400)
    assert (
        bob.http.get(f"/api/chats/{chat}/export").status_code == 404
        and bob.http.post(f"/api/chats/{chat}/export", json={}).status_code == 404
    )
