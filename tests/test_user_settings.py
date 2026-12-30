"""Settings of the server and of each user, what administrators keep for everyone, and their say in the models."""

from __future__ import annotations

import json
import re
import sqlite3
import time

from server.config import CHAT_LEVEL, DEFAULT_SETTINGS, ROOT, SERVER_LEVEL, USER_LEVEL

from .fake_lmstudio import LOADED
from .test_browser import SHOTS, browser, expect, finished, page, say
from .test_users import PASSWORD, share, visitor


def settings(who):
    return who.call("GET", "/api/settings")


def general(client, **changes):
    return client.call("PATCH", "/api/admin/settings", changes)


def reply(who, chat, text="hello"):
    return who.message(chat, who.send(chat, text))


def test_every_setting_has_one_place():
    assert SERVER_LEVEL <= DEFAULT_SETTINGS.keys() and not SERVER_LEVEL & set(CHAT_LEVEL)
    page = (ROOT / "web/src/settingKeys.ts").read_text("utf-8").split("SETTINGS_OF = {")[1].split("} as const")[0]
    assert {k for line in re.findall(r"\[(.*?)\]", page, re.S) for k in re.findall(r'"(\w+)"', line)} == USER_LEVEL
    table = (ROOT / "docs/ARCHITECTURE.md").read_text("utf-8")
    assert [k for k in DEFAULT_SETTINGS if f"`{k}`" not in table] == []


def test_what_was_set_stays_and_becomes_the_first_users_own():
    before = sorted((ROOT / "server/migrations").glob("*.sql"))
    conn = sqlite3.connect(":memory:", isolation_level=None)
    for file in before:
        if file.name >= "047":
            break
        conn.executescript(file.read_text("utf-8"))
    for key, value in {"system_prompt": "Be brief.", "lmstudio_url": "http://x/v1", "max_steps": 7}.items():
        conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))
    conn.executescript((ROOT / "server/migrations/047_user_settings.sql").read_text("utf-8"))
    assert dict(conn.execute("SELECT key, value FROM user_settings WHERE user_id = 'first'")) == {
        "system_prompt": '"Be brief."',
        "max_steps": "7",
    }
    assert (
        conn.execute(
            "SELECT count(*) FROM settings WHERE key IN ('system_prompt', 'lmstudio_url', 'max_steps')"
        ).fetchone()[0]
        == 3
    )
    text = (ROOT / "server/migrations/047_user_settings.sql").read_text("utf-8")
    since = {
        "during_reply",
        "agent_steps",
        "agents_at_once",
        "reasoning_effort",
        "memory_budget",
        "language",
        "language_2",
        "language_2_models",
        "library_size_colours",
        "library_size_yellow",
        "library_size_red",
        "library_token_colours",
        "library_token_yellow",
        "library_token_red",
    }  # Settings that came later.
    assert set(re.findall(r"'(\w+)'", text)) - {"first"} == USER_LEVEL - since


def test_each_user_has_their_own(client, requests):
    assert (
        client.call("PATCH", "/api/settings", {"system_prompt": "I am mine."})["usual"] == {}
    )  # Alone there is nobody to differ from.
    bob = visitor(client, "Bob")
    general(client, system_prompt="For everyone.")
    assert settings(client)["system_prompt"] == "I am mine." and settings(client)["usual"] == {
        "system_prompt": "For everyone."
    }
    assert settings(bob)["system_prompt"] == "For everyone." and settings(bob)["usual"] == {}
    one, two = client.new_chat(), bob.new_chat()
    reply(client, one), reply(bob, two)
    assert "I am mine." in str(requests[-2]["messages"][0]) and "For everyone." in str(requests[-1]["messages"][0])
    bob.call(
        "PATCH", "/api/settings", {"system_prompt": "From Bob.", "sampling": {"temperature": 0.25}, "max_steps": 3}
    )
    # In a chat of Bob it is as Bob has it, whoever writes.
    share(bob, "chat", two, type("Me", (), {"id": "first"}), "interact")
    reply(client, two, "and I?")
    assert "From Bob." in str(requests[-1]["messages"][0]) and requests[-1]["temperature"] == 0.25
    reply(client, one, "still?")
    assert "I am mine." in str(requests[-1]["messages"][0]) and "temperature" not in requests[-1]
    assert bob.call("PATCH", "/api/settings", {"system_prompt": None})["system_prompt"] == "For everyone."
    # Nothing is left of someone who is gone.
    client.call("DELETE", f"/api/users/{bob.id}")
    assert all(r[0] == "first" for r in rows(client, "SELECT user_id FROM user_settings"))


def rows(client, sql):
    with sqlite3.connect(f"file:{client.served.app.state.api.db.path.as_posix()}?mode=ro", uri=True) as c:
        return c.execute(sql).fetchall()


def test_only_administrators_change_what_is_of_the_server(client):
    bob = visitor(client, "Bob")
    for key in SERVER_LEVEL:
        bob.call("PATCH", "/api/settings", {key: DEFAULT_SETTINGS[key]}, expect=403)
    for method in ("GET", "PATCH"):
        bob.call(method, "/api/admin/settings", expect=403)
    client.call(
        "PATCH",
        "/api/settings",
        {"lmstudio_token": "secret-one", "judge_key": "secret-two", "judge_rules": "secret-three", "image_folders": []},
    )
    seen = str(settings(bob))
    assert "secret" not in seen and "••" not in seen and client.fake_url not in seen
    # Together with something that is Bob's, nothing of it counts.
    bob.call("PATCH", "/api/settings", {"max_steps": 9, "monitor_seconds": 5}, expect=403)
    assert settings(bob)["max_steps"] == DEFAULT_SETTINGS["max_steps"]
    bob.call("PATCH", "/api/settings", {"max_steps": 0}, expect=400)
    bob.call("PATCH", "/api/settings", {"unknown": 1}, expect=400)
    bob.call("PATCH", "/api/settings", {"ui_mode": "sometimes"}, expect=400)
    # Who has no use of the computer cannot let calls through by themselves.
    bob.call("PATCH", "/api/settings", {"approval": "auto"}, expect=403)


def test_what_is_kept_for_everyone(client, requests):
    bob = visitor(client, "Bob")
    bob.call("PATCH", "/api/settings", {"system_prompt": "From Bob.", "max_steps": 3})
    chat = bob.new_chat(system_prompt="Of this chat.")
    general(
        client,
        system_prompt="The rule here.",
        setting_access={"system_prompt": "hidden", "max_steps": "see", "sampling": "see"},
    )
    mine = settings(bob)
    assert (
        mine["fixed"] == {"system_prompt": "hidden", "max_steps": "see", "sampling": "see"}
        and mine["system_prompt"] == ""
        and mine["max_steps"] == DEFAULT_SETTINGS["max_steps"]
    )
    assert "The rule here." not in str(mine)
    reply(bob, chat)
    assert "The rule here." in str(requests[-1]["messages"][0]) and "Of this chat." not in str(requests[-1])
    home = bob.call("GET", "/api/workspaces")["workspaces"][0]["id"]
    for method, path, body in (
        ("PATCH", "/api/settings", {"system_prompt": "x"}),
        ("PATCH", "/api/settings", {"max_steps": None}),
        ("PATCH", f"/api/chats/{chat}", {"system_prompt": "x"}),
        ("PATCH", f"/api/chats/{chat}", {"overrides": {"max_steps": 5}}),
        ("PATCH", f"/api/chats/{chat}", {"sampling": {"seed": 1}}),
        ("POST", "/api/chats", {"system_prompt": "x"}),
        ("PATCH", f"/api/workspaces/{home}", {"system_prompt": "x"}),
    ):
        assert "administrator" in bob.http.request(method, path, json=body).json()["error"], (method, path)
        bob.call(method, path, body, expect=400)
    bob.call("PATCH", f"/api/chats/{chat}", {"system_prompt": None, "title": "Fine"})  # Taking it away is.
    # Whoever runs the app is not bound by it.
    assert (
        settings(client)["fixed"] == {} and client.call("PATCH", "/api/settings", {"max_steps": 44})["max_steps"] == 44
    )
    # What Bob had is there again once it is his.
    general(client, setting_access={})
    assert settings(bob)["system_prompt"] == "From Bob." and settings(bob)["max_steps"] == 3
    for wrong in ({"lmstudio_url": "see"}, {"max_steps": "maybe"}, []):
        client.call("PATCH", "/api/admin/settings", {"setting_access": wrong}, expect=400)


def test_models_that_are_off_answer_nobody(client, requests):
    bob = visitor(client, "Bob")
    general(client, default_model="fake-empty", smart_titles=True, summary_model="fake-overlap")
    chat = bob.new_chat(model="fake-restart")
    reply(bob, chat)
    until = time.time() + 10
    while len(requests) < 2 and time.time() < until:
        time.sleep(0.02)  # Its title.
    asked = len(requests)
    assert asked == 2
    general(
        client,
        model_rules={
            "fake-restart": {"off": True},
            "fake-empty": {"off": True},
            "fake-overlap": {"off": True, "name": "Small one"},
        },
    )
    for who in (bob, client):
        assert not {"fake-restart", "fake-empty", "fake-overlap"} & {
            m["id"] for m in who.call("GET", "/api/status")["models"]
        }
    answer = reply(bob, chat, "again")
    assert (
        answer["status"] == "error" and "switched off by an administrator" in answer["error"] and len(requests) == asked
    )
    # A chat that names none gets one that is there, and so do its title and its summaries.
    other = bob.new_chat()
    assert reply(bob, other)["model"] == "fake-good"
    client.call("POST", "/api/models/load", {"model": "fake-restart"}, expect=404)
    bob.call("PATCH", f"/api/chats/{chat}", {"model": "fake-good"})
    assert reply(bob, chat, "and now")["status"] != "error"
    assert {r["model"] for r in requests[asked:]} == {"fake-good"}
    # The administrator still finds it.
    there = client.call("GET", "/api/admin/settings")
    assert "fake-restart" in {m["key"] for m in there["models"]} and there["rules"]["fake-overlap"] == {
        "name": "Small one",
        "off": True,
    }


def test_names_for_models(client, requests):
    bob = visitor(client, "Bob")
    chat = bob.new_chat(model="fake-good")
    reply(bob, chat)
    assert general(client, model_rules={"fake-good": {"name": "  The   good one "}, "fake-empty": {"name": ""}})[
        "rules"
    ] == {"fake-good": {"name": "The good one"}}
    status = bob.call("GET", "/api/status")
    model = next(m for m in status["models"] if m["id"] == "fake-good")
    assert (
        model["name"] == "The good one"
        and model["original"] != model["name"]
        and status["names"] == {"fake-good": "The good one"}
    )
    reply(bob, chat, "more")
    assert requests[-1]["model"] == "fake-good"  # The server knows it by its id only.
    assert "## The good one" in bob.http.get(f"/api/chats/{chat}/export.md").text
    copied = json.dumps(bob.http.request("POST", f"/api/chats/{chat}/copy.json", json={}).json())
    assert "The good one" in copied and "fake-good" not in copied
    for wrong in ({"a": "b"}, {"a": {"name": "x" * 101}}, {"a": {"off": 1}}, {"a": {"else": True}}):
        client.call("PATCH", "/api/admin/settings", {"model_rules": wrong}, expect=400)


def test_who_loads_models(client, fake):
    before = dict(LOADED)
    bob = visitor(client, "Bob")
    try:
        bob.call("POST", "/api/models/unload", {"id": "fake-empty"}, expect=403)
        bob.call("POST", "/api/models/load", {"model": "fake-empty"}, expect=403)
        assert general(client, load_by="everyone")["load_by"] == "everyone"
        bob.call("POST", "/api/models/unload", {"id": "fake-empty"})
        bob.call("POST", "/api/models/load", {"model": "fake-empty"})
        client.call("PATCH", "/api/admin/settings", {"load_by": "nobody"}, expect=400)
    finally:
        LOADED.clear()
        LOADED.update(before)


def test_on_the_page(page, browser, client):
    bob = visitor(client, "Bob")
    general(client, max_steps=12, default_model="fake-good")
    page.reload()
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.get_by_role("button", name="Signed in as Me").click()
    page.get_by_role("menuitem", name="Admin center").click()
    page.get_by_label("Name for Fake Good").fill("Our model")
    page.get_by_label("Name for Fake Good").blur()
    page.get_by_role("switch", name="Fake Restart can be used").click()
    expect(page.get_by_role("switch", name="Fake Restart can be used")).not_to_be_checked()
    page.get_by_role("list", name="Models").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "admin-models.png")
    page.locator(".admin-settings summary", has_text="Limits").click()
    page.get_by_label("Tool steps per reply: what users can do").select_option("see")
    page.get_by_label("Seconds per tool call: what users can do").select_option("hidden")
    expect(page.get_by_text("2 kept by you")).to_be_visible()
    client.call("PATCH", "/api/settings", {"tool_result_limit": 5000})
    page.get_by_role("list", name="Limits").scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "admin-settings.png")

    there = browser.new_context(viewport={"width": 1500, "height": 1000})
    try:
        two = there.new_page()
        two.goto(client.base)
        two.get_by_label("Email or name").fill(bob.mail)
        two.get_by_label("Password").fill(PASSWORD)
        two.get_by_role("button", name="Sign in").click()
        say(two, "hello")
        finished(two, "You said: hello")
        expect(two.get_by_role("button", name="Model: Our model")).to_be_visible()
        two.get_by_role("button", name="Model: Our model").click()
        expect(two.get_by_text("Load or unload models…")).to_have_count(0)
        expect(two.get_by_role("option", name="Fake Restart")).to_have_count(0)
        for words in ("our mod", "fake-good"):  # By either of its names.
            two.get_by_role("combobox", name="Search models").fill(words)
            expect(two.get_by_role("option", name="Our model").first).to_be_visible()
        two.keyboard.press("Escape")
        two.locator(".rail").get_by_role("button", name="Settings", exact=True).click()
        dialog = two.get_by_role("dialog", name="Settings")
        expect(dialog.get_by_text("Load remote images")).to_be_visible()
        expect(dialog.get_by_role("button", name="Thinking and tool calls")).to_be_visible()
        for server in (
            "Model server",
            "Image folders",
            "Delete files that nothing uses",
            "Address of a System One server",
            "Monitor",
        ):
            expect(dialog.get_by_text(server)).to_have_count(0)
        two.screenshot(path=SHOTS / "settings-of-bob.png")
        dialog.get_by_role("radio", name="Chat", exact=True).check()
        dialog.get_by_role("radio", name="Defaults").check()
        expect(dialog.get_by_label("Tool steps per reply")).to_be_disabled()
        expect(dialog.get_by_label("Tool steps per reply")).to_have_value("12")
        expect(dialog.get_by_text("An administrator set this for everyone.")).to_have_count(1)
        expect(dialog.get_by_label("Seconds per tool call")).to_have_count(0)
        box = dialog.get_by_label("Characters per tool result")
        box.fill("4000")
        box.blur()
        expect(dialog.get_by_text("For everyone: 30,000")).to_be_visible()
        box.scroll_into_view_if_needed()
        two.wait_for_timeout(300)
        two.screenshot(path=SHOTS / "settings-of-bob-limits.png")
        dialog.get_by_role("button", name="Use that").click()
        expect(box).to_have_value("30000")
        assert settings(bob)["usual"] == {}
    finally:
        there.close()


def test_the_model_is_told_a_name_only_when_the_user_wants_that(client, requests):
    def told():
        reply(client, client.new_chat())
        return str(requests[-1]["messages"][0])

    def me(who=client, **changes):
        id = who.call("GET", "/api/me")["user"]["id"]
        who.call("PATCH", f"/api/users/{id}", changes)

    me(name="Alex Morgan", nickname="  Lexi ")
    assert client.call("GET", "/api/me")["user"]["nickname"] == "Lexi"
    assert "Alex" not in (text := told()) and "Lexi" not in text
    me(tell_name=True)
    assert "The user's nickname is Lexi." in (text := told()) and "Alex" not in text
    me(nickname="")
    assert "The user's name is Alex Morgan." in told()
    client.call("PATCH", "/api/settings", {"turn_context": False})  # Without the rest of the basics, too.
    assert "The user's name is Alex Morgan." in told()
    # Each user for themselves.
    bob = visitor(client, "Bob")
    reply(bob, bob.new_chat())
    assert "Alex" not in str(requests[-1]["messages"][0])
    id = bob.call("GET", "/api/me")["user"]["id"]
    client.call("PATCH", f"/api/users/{id}", {"tell_name": True}, expect=403)
    first = client.call("GET", "/api/me")["user"]["id"]
    client.call("PATCH", f"/api/users/{first}", {"nickname": "x" * 61}, expect=400)
    client.call("PATCH", f"/api/users/{first}", {"nickname": 5}, expect=400)
