"""Variables in the system prompt."""

from __future__ import annotations

import json
from datetime import datetime

from server import variables

from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401


def test_filling():
    chat = {"created_at": datetime(2026, 3, 5, 9, 7).timestamp() * 1000}
    assert (
        variables.fill("On {{date}}, a {{ Weekday }} at {{time}}, {{model}}. {{unknown}} {date}", chat, "m")
        == "On 5 March 2026, a Thursday at 09:07, m. {{unknown}} {date}"
    )


def test_a_chat_keeps_its_day(client, requests):
    client.call("PATCH", "/api/settings", {"system_prompt": "It is {{date}}. {{nothing}}", "ui_mode": "off"})
    chat = client.new_chat()
    client.send(chat, "one")
    client.send(chat, "two")
    first, second = (r["messages"][0]["content"] for r in requests[:1] + requests[-1:])
    today = client.call("GET", f"/api/variables?chat={chat}")[0]
    assert first == second and f"It is {today['value']}. {{{{nothing}}}}" in first
    # Not taken for a change, and a branch has the same start.
    branch = client.call("POST", f"/api/messages/{client.state(chat)['chat']['active_leaf_id']}/branch")
    assert branch["created_at"] == client.state(chat)["chat"]["created_at"]
    assert "Changed" not in json.dumps(client.state(chat)["messages"][-1]["usage"])


def test_on_the_page(page, client):  # noqa: F811
    page.get_by_role("button", name="App settings").click()
    dialog = page.get_by_role("dialog", name="Settings")
    dialog.get_by_role("radio", name="Chat", exact=True).check()
    dialog.get_by_role("radio", name="Defaults").check()
    box = page.get_by_label("System prompt")
    box.fill("You live in ")
    page.get_by_role("button", name="{{year}}").click()
    expect(box).to_have_value("You live in {{year}}")
    expect(page.get_by_label("As the model gets it")).to_have_text(f"You live in {datetime.now().year}")
    page.screenshot(path=SHOTS / "variables.png")
    box.blur()
    page.wait_for_timeout(300)
    assert client.call("GET", "/api/settings")["system_prompt"] == "You live in {{year}}"
