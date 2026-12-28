"""Search, attachments, export, import and fitting long chats."""

from __future__ import annotations

import base64
import json

import pytest

from server import context, media
from server.attachments import TEXT_LIMIT

from .conftest import path_of, text_of
from .fake_mcp import png
from .tool_helpers import SECRET, add, allow, config

PNG = png()


def attach(client, name: str, data: bytes, expect: int = 201) -> dict:
    return client.call(
        "POST", "/api/attachments", {"name": name, "data": base64.b64encode(data).decode()}, expect=expect
    )


def found(client, q: str) -> dict[str, list[str]]:
    hits = client.http.get("/api/search", params={"q": q}).json()
    return {h["title"]: [m["snippet"] for m in h["messages"]] for h in hits}


# --- search ---------------------------------------------------------------


def test_search(client):
    first = client.new_chat()
    reply = client.send(first, "Tell me about volcanoes in Iceland")
    second = client.new_chat()
    client.send(second, "明日の東京の天気は?")
    client.call("PATCH", f"/api/chats/{second}", {"title": "100% weather_report"})
    assert list(found(client, "ICELAND volc")) == ["Tell me about volcanoes in Iceland"]  # Any order, parts of words.
    assert len(found(client, "iceland")["Tell me about volcanoes in Iceland"]) == 2  # The question and its echo.
    assert "天気" in found(client, "東京の天気")["100% weather_report"][0] and found(client, "天気")
    assert list(found(client, "0% w")) == ["100% weather_report"] == list(found(client, "r_rep"))
    for nothing in ("", "  ", "iceland tokyo", 'x" OR "iceland', "%", "zz"):
        assert found(client, nothing) == {} or nothing == "%"
    # Edits, other versions and deletions are followed.
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "Something about glaciers"}})
    assert found(client, "glaciers") and len(found(client, "iceland")["Tell me about volcanoes in Iceland"]) == 1
    client.call("DELETE", f"/api/chats/{first}")
    assert found(client, "glaciers") == {} == found(client, "iceland")


def test_search_snippet_shows_the_match(client):
    client.send(client.new_chat(), "word " * 200 + "needle " + "word " * 200)
    piece = next(iter(found(client, "needle").values()))[0]
    assert "needle" in piece and piece.startswith("…") and len(piece) < 160


def test_search_keeps_up_with_old_databases(tmp_path):
    import sqlite3

    from server.db import load_migrations, migrate

    conn = sqlite3.connect(tmp_path / "x.db", isolation_level=None)
    migrate(conn, tmp_path / "x.db", load_migrations()[:3])
    conn.execute("INSERT INTO chats(id, created_at, updated_at) VALUES ('c', 1, 1)")
    conn.execute(
        "INSERT INTO messages(id, chat_id, role, parts, created_at, updated_at) VALUES ('m', 'c', 'user', ?, 1, 1)",
        (json.dumps([{"type": "text", "text": "from before"}]),),
    )
    migrate(conn, tmp_path / "x.db")
    assert conn.execute("SELECT text FROM message_search WHERE message_search MATCH 'before'").fetchone() == (
        "from before",
    )
    conn.close()


# --- attachments ----------------------------------------------------------


def test_image_and_text_reach_the_model(client, requests):
    chat = client.new_chat()
    picture, notes = (
        attach(client, r"C:\fakepath\cat.png", PNG),
        attach(client, "notes.txt", "line one\r\nüber".encode()),
    )
    assert picture["name"] == "cat.png" and {**notes, "id": ""} == {
        "type": "file",
        "id": "",
        "name": "notes.txt",
        "text": "line one\nüber",
    }
    client.send(chat, "what do you see", attachments=[picture, notes])
    content = requests[-1]["messages"][-1]["content"]
    images = [p["image_url"]["url"] for p in content if p["type"] == "image_url"]
    assert images == ["data:image/png;base64," + base64.b64encode(PNG).decode()]
    texts = [p["text"] for p in content if p["type"] == "text"]
    assert (
        picture["url"] in texts[0]
        and texts[1] == '<file name="notes.txt">\nline one\nüber\n</file>'
        and texts[2] == "what do you see"
    )
    # Later requests send exactly the same, so the model does not reread.
    client.send(chat, "and now?")
    assert requests[-1]["messages"][: len(requests[-2]["messages"])] == requests[-2]["messages"]
    # Editing the text keeps the files.
    user = path_of(client.state(chat))[0]
    client.call("PATCH", f"/api/messages/{user['id']}", {"texts": {"2": "what do you see now"}, "regenerate": True})
    assert text_of(path_of(client.wait(chat))[-1]) == "I see 1 images."


def test_only_files_and_models_without_vision(client, requests, monkeypatch):
    chat = client.new_chat()
    client.send(chat, "", attachments=[attach(client, "cat.png", PNG)])
    assert client.state(chat)["chat"]["title"] == "cat.png"
    real = client.served.app.state.api.llm.models

    async def blind(url, **more):
        return [{**m, "vision": False} for m in await real(url, **more)]

    monkeypatch.setattr(client.served.app.state.api.llm, "models", blind)
    client.call("GET", "/api/status")
    client.send(chat, "hello")
    assert "image_url" not in str(requests[-1]) and "You cannot see this image" in str(requests[-1])


@pytest.mark.parametrize(
    "data, reason",
    [
        (b"", "empty"),
        (b"%PDF-1.7\0\0\xff", "damaged"),
        (b"GIF89a\0\0", "not a text file"),
        (b"x" * (TEXT_LIMIT + 1), "characters"),
    ],
)
def test_refused_files(client, data, reason):
    assert reason in attach(client, "a.bin", data, expect=400)["error"]


def test_encodings(client):
    assert (
        attach(client, "a", "héllo".encode("utf-16"))["text"]
        == "héllo"
        == attach(client, "a", "héllo".encode("cp1252"))["text"]
    )
    assert attach(client, "a", b"\xef\xbb\xbfBM is not a bitmap")["text"] == "BM is not a bitmap"
    assert attach(client, "a", b"BM is not a bitmap")["text"] == "BM is not a bitmap"


def test_attachments_cannot_name_other_files(client):
    chat = client.new_chat()
    for bad in (
        {"type": "image", "url": "/api/media/../chat.db"},
        {"type": "image", "url": "https://x/y.png"},
        {"type": "image", "url": "/api/media/" + "0" * 32 + ".png"},
        {"type": "tool"},
        "x",
        {"type": "file", "name": "a", "text": 5},
    ):
        client.call("POST", f"/api/chats/{chat}/send", {"text": "x", "attachments": [bad]}, expect=400)
    client.call("POST", f"/api/chats/{chat}/send", {"text": " "}, expect=400)
    assert client.state(chat)["messages"] == []


# --- export and import ----------------------------------------------------


def export(client, chat, kind="json"):
    return client.http.get(f"/api/chats/{chat}/export.{kind}")


@pytest.fixture
def rich(client):
    """A chat with versions, files, tools, images from tools, and settings."""
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "picture", "getSecret")
    chat = client.new_chat(system_prompt="Be brief", sampling={"temperature": 0.5}, title='A "rich" chat: ü/1')
    client.send(
        chat, "look", attachments=[attach(client, "cat.png", png((1, 2, 3))), attach(client, "a.md", b"```\ncode\n```")]
    )
    client.send(chat, "call fake__picture {} >> fake__get_secret {}")
    client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/regenerate")
    client.wait(chat)
    return client, chat


def shape(client, chat):
    state = client.state(chat)
    order = {m["id"]: i for i, m in enumerate(state["messages"])}
    order[None] = None
    return [
        (
            m["role"],
            order[m["parent_id"]],
            order[m["selected_child_id"]],
            m["parts"],
            m["status"],
            m["model"],
            m["created_at"],
        )
        for m in state["messages"]
    ], order[state["chat"]["active_leaf_id"]]


def test_json_round_trip(rich, tmp_path):
    client, chat = rich
    answer = export(client, chat)
    assert (
        SECRET not in answer.text
        and "filename*=UTF-8''A%20%20rich%20%20chat" not in answer.headers["content-disposition"]
    )
    assert answer.headers["content-disposition"] == "attachment; filename*=UTF-8''A%20rich%20chat%20%C3%BC%201.json"
    data = answer.json()
    assert len(data["media"]) == 2
    before = shape(client, chat)
    for file in (tmp_path / "media").iterdir():
        file.unlink()
    new = client.call("POST", "/api/chats/import", data, expect=201)
    assert new["id"] != chat and new["system_prompt"] == "Be brief" and new["sampling"] == {"temperature": 0.5}
    assert json.loads(json.dumps(shape(client, new["id"]))) == json.loads(json.dumps(before).replace(SECRET, "••••••"))
    assert len(list((tmp_path / "media").iterdir())) == 2
    client.send(new["id"], "hello")
    assert len(client.http.get("/api/search", params={"q": "look"}).json()) == 2


def test_markdown(rich):
    client, chat = rich
    text = export(client, chat, "md").text
    assert text.startswith(
        '# A "rich" chat: ü/1\n\n## You\n\n*Image: cat.png*\n\n*File: a.md*\n\n````\n```\ncode\n```\n````\n\nlook\n'
    )
    assert "## fake-good" in text and "*Tool: picture*" in text and SECRET not in text and "<context>" not in text
    assert export(client, chat, "exe").status_code == 404


def test_import_refuses_or_cleans_bad_files(rich):
    client, chat = rich
    good = export(client, chat).json()
    count = len(client.call("GET", "/api/chats"))

    def refused(change) -> None:
        data = json.loads(json.dumps(good))
        change(data)
        client.call("POST", "/api/chats/import", data, expect=400)

    refused(lambda d: d.update(format="x"))
    refused(lambda d: d.update(version=99))
    refused(lambda d: d.update(messages="x"))
    refused(lambda d: d["messages"][1].update(parent_id="nobody"))
    refused(lambda d: d["messages"][0].update(parent_id=d["messages"][0]["id"]))
    refused(lambda d: d["messages"][1].update(id=d["messages"][0]["id"]))
    refused(lambda d: d["messages"][0].update(parts=[{"type": "script"}]))
    refused(lambda d: d["messages"][0].update(parts=[5]))
    refused(lambda d: d.update(media={"a.png": 5}))
    assert len(client.call("GET", "/api/chats")) == count  # Nothing half-imported.

    odd = json.loads(json.dumps(good))
    odd["chat"].update(sampling={"temperature": "hot", "evil": 1}, ui_mode="x", servers=["fake"], id="mine")
    odd["messages"][0]["parts"] = [{"type": "image", "url": "/api/media/../chat.db", "name": "n"}]
    odd["messages"][3]["parts"] = [{"type": "tool", "call_id": "1", "name": "x", "args": {}, "status": "approval"}]
    new = client.call("POST", "/api/chats/import", odd, expect=201)
    assert new["sampling"] == {} and new["ui_mode"] is None and new["servers"] is None and new["id"] != "mine"
    messages = client.state(new["id"])["messages"]
    assert "missing" in messages[0]["parts"][0]["text"] and messages[3]["parts"][0]["status"] == "cancelled"


def test_media_types():
    assert media.sniff(PNG) == "image/png" and media.sniff(b"<svg onload=x>") is None and media.sniff(b"") is None


# --- long chats -----------------------------------------------------------


def test_oldest_turns_are_left_out_and_the_cut_stays(client, requests):
    client.call("PATCH", "/api/settings", {"system_prompt": "Always be kind"})
    chat = client.new_chat()
    size = lambda: client.call("GET", f"/api/chats/{chat}/size")  # noqa: E731
    assert size()["tokens"] < 100 and size()["context_length"] == 8192
    cuts = []
    for i in range(9):
        client.send(chat, f"question {i} " + "lorem ipsum " * 250)  # About 800 tokens, and as much again as an echo.
        cuts.append(path_of(client.state(chat))[-1]["usage"].get("left_out", 0))
        sent = requests[-1]["messages"]
        assert sent[0] == {"role": "system", "content": "Always be kind"} and f"question {i} " in sent[-1]["content"]
        assert [m["role"] for m in sent[1:]] == ["user", "assistant"] * ((len(sent) - 2) // 2) + ["user"]
        assert context.request_tokens(sent, []) < 8192
    changes = [b for a, b in zip(cuts, cuts[1:]) if a != b]
    assert cuts[0] == 0 and cuts[-1] > 0 and 1 <= len(changes) <= 3 and cuts == sorted(cuts), cuts
    seen = client.call("GET", f"/api/chats/{chat}/context")
    assert seen["left_out"] == size()["left_out"] > 0 and size()["tokens"] <= size()["room"]
    assert len(client.state(chat)["messages"]) == 18  # Nothing is deleted.


def test_a_question_too_long_alone_is_still_sent(client, requests):
    chat = client.new_chat()
    client.send(chat, "hello")
    client.send(chat, "lorem ipsum " * 4000)
    assert requests[-1]["messages"][0]["content"].startswith("lorem") and len(requests[-1]["messages"]) == 1


def test_estimate_learns_from_real_counts():
    path = [{"usage": {"prompt_tokens": 30_000, "prompt_estimate": 10_000}}, {"usage": None}]
    assert (
        2.9 < context.scale(path) <= 3
        and context.scale([{"usage": {"prompt_tokens": 40, "prompt_estimate": 10}}]) < 1.1
    )  # A short prompt says little.
    assert (
        context.scale([]) == 1
        and context.scale([{"usage": {"prompt_tokens": 1000, "prompt_estimate": 100_000}}]) == 0.4
    )


def test_meter_counts_what_the_next_question_will_send(client):
    chat = client.new_chat()
    client.send(chat, "hello")
    client.send(chat, "lorem ipsum " * 2100)
    size = client.call("GET", f"/api/chats/{chat}/size")
    assert size["left_out"] == 4 and size["tokens"] < 1000  # Even the long turn will not fit next time.


def test_images_that_were_never_sent_are_removed_at_the_next_start(start_app, tmp_path):
    import os

    client = start_app()
    kept, gone, fresh = (attach(client, "a.png", png((n, 0, 0))) for n in (1, 2, 3))
    client.send(client.new_chat(), "x", attachments=[kept])
    folder = tmp_path / "media"
    (folder / "my own file.txt").write_text("not ours")
    for part in (kept, gone):
        os.utime(folder / part["url"].rsplit("/", 1)[1], (1, 1))
    os.utime(folder / "my own file.txt", (1, 1))
    client.served.stop()
    start_app()
    assert {p.name for p in folder.iterdir()} == {
        kept["url"].rsplit("/", 1)[1],
        fresh["url"].rsplit("/", 1)[1],
        "my own file.txt",
    }


# --- files nothing uses any more ------------------------------------------


def stored(client, part: dict) -> bool:
    return client.http.get(part["url"]).status_code == 200


def test_an_image_goes_with_the_last_message_that_uses_it(client):
    chat = client.new_chat()
    client.send(chat, "hello")
    image = attach(client, "cat.png", PNG)
    reply = client.send(chat, "look", attachments=[image])
    fork = client.call("POST", f"/api/messages/{reply}/branch")["id"]
    asked = path_of(client.state(chat))[-2]["id"]
    client.call("DELETE", f"/api/messages/{asked}")
    assert stored(client, image)  # The fork still shows it.
    client.call("DELETE", f"/api/chats/{fork}")
    assert not stored(client, image)


def test_an_image_taken_out_before_sending(client):
    image, other = attach(client, "cat.png", PNG), attach(client, "same.png", PNG)
    assert image["url"] == other["url"]
    drop = lambda: client.call("DELETE", "/api/attachments/" + image["url"].split("/")[-1])  # noqa: E731
    drop()
    assert stored(client, image)  # Added twice, taken out once.
    chat = client.new_chat()
    client.send(chat, "look", attachments=[other])
    drop()
    assert stored(client, image)  # It has been sent.
    client.call("DELETE", f"/api/chats/{chat}")
    assert not stored(client, image)
    client.call("DELETE", "/api/attachments/calharness.db", expect=404)


def test_a_draft_keeps_its_image_and_the_setting_keeps_all(client):
    chat = client.new_chat()
    image = attach(client, "cat.png", PNG)
    client.send(chat, "look", attachments=[image])
    attach(client, "again.png", PNG)  # Waits in the box of another chat.
    client.call("DELETE", f"/api/chats/{chat}")
    assert stored(client, image)
    client.call("PATCH", "/api/settings", {"delete_unused_files": False})
    client.call("DELETE", "/api/attachments/" + image["url"].split("/")[-1])
    assert stored(client, image)


def test_a_queued_image_goes_with_its_message(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    image = attach(client, "cat.png", PNG)
    client.call("POST", f"/api/chats/{chat}/send", {"text": "look", "attachments": [image], "queue": True})
    item = next(e for e in client.events(chat, lambda e: True))["queue"][0]["id"]
    assert stored(client, image)
    client.call("DELETE", f"/api/queue/{item}")
    assert not stored(client, image)
