"""Agents and messages between chats, on the page."""

from __future__ import annotations

import re

import pytest

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say


@pytest.fixture
def chats(client, page):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off", "suggestions": False})
    for tool in ("find", "ask", "send"):
        client.call("PUT", "/api/permissions", {"server": "chats", "tool": tool, "policy": "allow"})
    return page


def test_an_agent_is_seen_below_its_chat(chats, client):
    page, side = chats, chats.get_by_role("navigation", name="Chats")
    say(page, call("chats__run_agent", task="slow " + "counting " * 40))
    card = last(page).get_by_role("button", name="Agent, at work")
    expect(card).to_be_visible()
    row = side.locator("li.agent")
    expect(row.get_by_role("img", name="Replying")).to_be_visible()
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=30_000)
    expect(row).to_have_count(1)
    page.screenshot(path=SHOTS / "agent.png")
    last(page).locator(".wrote-item").click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("slow counting")
    expect(page.locator(".message.user .from-chat")).to_contain_text("Task from")
    page.screenshot(path=SHOTS / "agent-chat.png")
    page.locator(".topbar .from-chat").click()
    expect(row).to_have_count(1)
    # In another chat it is out of the way.
    page.get_by_role("button", name="New chat (Alt+N)").click()
    say(page, "hello")
    finished(page, "You said: hello")
    expect(row).to_have_count(0)


def test_a_question_to_another_chat_can_be_watched(chats, client):
    page, old = chats, client.new_chat()
    client.send(old, "the submarine is yellow")
    client.call("PATCH", f"/api/chats/{old}", {"title": "Boats"})
    say(page, call("chats__ask", chat=old, question="slow " + "counting " * 40))
    last(page).get_by_role("button", name="Agent, at work").click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("Boats: slow counting")
    expect(last(page)).to_have_attribute("aria-busy", "true")
    expect(last(page)).to_contain_text("1 2 3")
    expect(page.locator(".message.user .from-chat").first).to_contain_text("Question from")
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=30_000)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "agent-question.png")
    page.get_by_role("button", name="Answered from Boats").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Boats")


def test_which_chat_it_is_about(chats, client):
    """The model names a chat by its id. The user sees its title and can open it before they answer."""
    page, there = chats, client.new_chat()
    client.send(there, "plans for the garden")
    client.call("PATCH", f"/api/chats/{there}", {"title": "The garden"})
    for tool in ("ask", "send"):
        client.call("PUT", "/api/permissions", {"server": "chats", "tool": tool, "policy": "ask"})
    say(page, call("chats__ask", chat=there[:8], question="Which seeds?"))
    ask = page.locator(".tool-ask")
    expect(ask).to_contain_text("Ask another chat this question?")
    expect(ask).to_contain_text("Which seeds?")
    expect(ask).not_to_contain_text(there[:8])
    page.screenshot(path=SHOTS / "ask-chat.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.screenshot(path=SHOTS / "ask-chat-390.png")
    ask.get_by_role("link", name="The garden").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("The garden")
    page.go_back()
    ask.get_by_role("button", name="Proceed").first.click()
    card = last(page).get_by_role("region", name="Tool call: ask")
    expect(card).to_contain_text("The garden, Which seeds?", timeout=15_000)
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)
    # One that is not there ends the call, and nobody is asked.
    say(page, call("chats__send", chat="12345678", message="buy seeds"))
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)
    expect(ask).to_have_count(0)


def test_an_agent_that_asks(chats, client):
    page = chats
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "find", "policy": "ask"})
    say(page, call("chats__run_agent", task=call("chats__find", query="zebra")))
    last(page).get_by_role("button", name="Needs your answer").click()
    page.get_by_role("button", name="Proceed").click()
    expect(last(page)).to_contain_text("No other chat", timeout=15_000)
    page.locator(".topbar .from-chat").click()
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)


def test_a_message_from_another_chat(chats, client):
    page = chats
    there = client.new_chat()
    client.send(there, "plans for the garden")
    say(page, call("chats__send", chat=there, message="buy seeds"))
    last(page).locator(".wrote-item").click()
    expect(page.locator(".message.user").last).to_contain_text("buy seeds")
    page.locator(".message.user .from-chat").click()
    expect(page.locator(".message.user").last).to_contain_text("chats__send")


def test_many_agents(chats, client):
    """Folded below their chat, all in a view of their own, and part of what is shared when the user says so."""
    page, side = chats, chats.get_by_role("navigation", name="Chats")
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "run_agent", "policy": "allow"})
    chat = client.new_chat()
    client.call("PATCH", f"/api/chats/{chat}", {"title": "The garden"})
    for n in range(1, 6):
        client.send(chat, call("chats__run_agent", task=f"part {n}"))
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    row, pill = side.locator("li.agent"), side.get_by_role("button", name="5 sub-agents of The garden")
    expect(row).to_have_count(3)
    expect(row.last).to_contain_text("part 5")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "agents-side.png")
    pill.click()
    expect(row).to_have_count(0)
    expect(side.locator(".all-agents")).to_have_count(0)
    page.reload()
    expect(pill).to_be_visible()
    expect(row).to_have_count(0)
    pill.click()
    side.get_by_role("button", name="See all 5").click()
    view, button, peek = (
        page.get_by_role("complementary", name="Sub-agents"),
        page.get_by_role("button", name="Sub-agents (5)"),
        page.get_by_role("region", name="Recent sub-agents"),
    )
    expect(view.get_by_role("list", name="Sub-agents").get_by_role("listitem")).to_have_count(5)
    expect(view).to_contain_text("Done")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "agents-list.png")
    expect(view.locator(".agent-reply").first).to_contain_text("You said: part 5")
    view.get_by_role("button", name="part 1").first.click()
    expect(page.get_by_role("heading", level=1)).to_have_text("part 1")
    expect(side.locator("li.agent.current")).to_contain_text("part 1")  # The open one is always there.
    expect(view.locator("li.current")).to_contain_text("part 1")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "agents-view.png")
    view.get_by_role("button", name="The garden").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("The garden")
    view.get_by_role("button", name="Go to where part 2 was started").click()
    expect(page.locator(".message.assistant").nth(1)).to_be_in_viewport()
    button.click()
    expect(view).to_have_count(0)
    # The last three while the mouse is over the button, and it can be moved onto them.
    page.mouse.move(300, 500)
    button.hover()
    expect(peek.get_by_role("listitem")).to_have_count(3)
    expect(peek.get_by_role("listitem").first).to_contain_text("part 5")
    from_, to = button.bounding_box(), peek.bounding_box()
    page.mouse.move(to["x"] + to["width"] - 20, from_["y"] + 40, steps=12)
    page.wait_for_timeout(700)
    page.screenshot(path=SHOTS / "agents-drop.png")
    expect(peek).to_be_visible()
    page.mouse.move(300, 500)
    expect(peek).to_have_count(0)
    button.hover()
    peek.get_by_role("button", name="See all 5").click()
    expect(peek).to_have_count(0)
    expect(view.get_by_role("list", name="Sub-agents").get_by_role("listitem")).to_have_count(5)
    button.click()
    expect(view).to_have_count(0)
    page.mouse.move(300, 500)
    # On a phone from the menu of views, over the chat, and it goes away once one is chosen.
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    page.get_by_role("button", name="Views and settings").click()
    page.get_by_role("menuitem", name="Sub-agents (5)").click()
    expect(view.get_by_role("listitem")).to_have_count(5)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "agents-390.png")
    view.get_by_role("button", name="Go to where part 3 was started").click()
    expect(view).to_have_count(0)
    page.set_viewport_size({"width": 1600, "height": 900})
    page.emulate_media(color_scheme="light")
    # Sharing.
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The garden”")
    box.get_by_role("button", name="Add a new one").click()
    box.get_by_label("Its 5 sub-agents").click()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "agents-share.png")
    box.get_by_role("button", name="Make a link").click()
    expect(box.get_by_role("list", name="Links")).to_contain_text("5 sub-agents")
    page.goto(box.get_by_role("list", name="Links").locator("a").first.get_attribute("href"))
    bar = page.get_by_role("navigation", name="Sub-agents")
    expect(bar.get_by_role("button")).to_have_count(6)
    page.locator(".wrote-item").first.click()
    expect(page.locator(".agent-title")).to_have_text("part 1")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "agents-shared.png")
    bar.get_by_role("button", name="Back to the chat").click()
    expect(page.locator(".agent-title")).to_have_count(0)
    expect(page.locator(".wrote-item")).to_have_count(5)


def test_the_mark_of_agents_is_as_far_in_as_the_titles(chats, client, tmp_path):
    page, side = chats, chats.get_by_role("navigation", name="Chats")
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "run_agent", "policy": "allow"})
    (tmp_path / "code").mkdir()
    client.call("POST", "/api/workspaces/default/mounts", {"path": str(tmp_path / "code"), "name": "code"})
    spaces = client.call("GET", "/api/workspaces")
    mount = next(w for w in spaces.get("workspaces", spaces.get("items", [])) if w["id"] == "default")["mounts"][0][
        "id"
    ]
    folder = None
    for name in ("Garden", "Beds"):
        body = {"name": name, "mount_id": mount, "parent_id": folder}
        folder = client.call("POST", "/api/workspaces/default/folders", body)["id"]
    for place in ({}, {"mount_id": mount}, {"mount_id": mount, "folder_id": folder}):
        for name in ("Plain", "Helped"):
            chat = client.new_chat(**place)
            client.call("PATCH", f"/api/chats/{chat}", {"title": name})
            if name == "Helped":
                for n in range(4):
                    client.send(chat, call("chats__run_agent", task=f"part {n}"))
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    page.wait_for_timeout(400)
    while (fold := side.locator("[aria-expanded=false]")).count():  # Opening one can show another.
        fold.first.click()
    pills = side.locator(".agents-pill")
    expect(pills).to_have_count(3)
    page.wait_for_timeout(300)
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(300)
        side.screenshot(path=SHOTS / f"agents-indent-{scheme}.png")
    left = "all => all.map(e => Math.round(e.getBoundingClientRect().left)).sort()"
    titles = side.locator(".chat-link > span").filter(has_text="Plain")
    assert pills.evaluate_all(left) == titles.evaluate_all(left)


def test_what_an_agent_asked_stands_below_it(chats, client):
    page, old = chats, client.new_chat(title="Boats")
    client.send(old, "the submarine is yellow")
    say(page, call("chats__run_agent", task=call("chats__ask", chat=old, question="what colour?")))
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=30_000)
    side = page.get_by_role("navigation", name="Chats").locator("li.agent")
    expect(side).to_have_count(2)
    expect(side.nth(1)).to_have_class(re.compile("below"))
    expect(side.nth(1)).to_contain_text("Boats: what colour?")
    page.locator(".agents-button").click()
    rows = page.locator(".agents li")
    expect(rows).to_have_count(2)
    left = [rows.nth(n).bounding_box()["x"] for n in range(2)]
    assert 8 <= left[1] - left[0] <= 24
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(250)
        page.screenshot(path=SHOTS / f"agents-below-{scheme}.png")


def test_an_agent_in_the_background(chats, client):
    """The chat is free while it works, and shows where the result came."""
    page = chats
    task = "sl\\u006fw work " + "and more of it " * 30
    say(page, call("chats__run_agent", task="@", background=True).replace("@", task))
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)
    bar = page.get_by_role("region", name="Sub-agents at work")
    expect(bar).to_contain_text("works in the background")
    for scheme, width in (("light", 1300), ("dark", 390)):
        page.emulate_media(color_scheme=scheme)
        page.set_viewport_size({"width": width, "height": 800})
        page.wait_for_timeout(250)
        page.screenshot(path=SHOTS / f"agents-at-work-{width}.png")
    say(page, "hello meanwhile")
    expect(page.locator(".message.assistant").nth(1)).to_contain_text("You said: hello meanwhile")
    found = page.locator(".message").get_by_role("button", name="Result of")
    expect(found).to_be_visible(timeout=20_000)
    expect(bar).to_have_count(0)
    expect(page.locator(".message.assistant")).to_have_count(3)
    page.set_viewport_size({"width": 1300, "height": 800})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "agents-result.png")
    found.click()
    expect(page.locator(".from-chat").filter(has_text="Task from")).to_be_visible()


def test_what_is_written_during_a_reply(chats, client):
    page = chats
    first = call("chats__run_agent", task="@").replace("@", "sl\\u006fw work " + "and more of it " * 30)
    say(page, f"{first} >> " + call("chats__find", query="nothing").removeprefix("call "))
    expect(page.locator("li.agent")).to_have_count(1, timeout=10_000)
    say(page, "in blue please")
    queue = page.get_by_role("region", name="Queue")
    expect(queue).to_contain_text("The model gets it at its next step")
    page.screenshot(path=SHOTS / "during-reply-queue.png")
    mine = page.locator(".message.assistant .said-meanwhile")
    expect(mine).to_have_text("in blue please", timeout=20_000)
    expect(queue).to_have_count(0)
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)
    expect(page.locator(".message")).to_have_count(2)
    for scheme, width in (("light", 1300), ("dark", 390)):
        page.emulate_media(color_scheme=scheme)
        page.set_viewport_size({"width": width, "height": 800})
        page.wait_for_timeout(300)
        mine.scroll_into_view_if_needed()
        page.screenshot(path=SHOTS / f"during-reply-{width}.png")


def test_chats_open_in_a_new_tab(chats, client):
    """With a middle click, or Ctrl and a click. This tab stays where it is."""
    page, old = chats, client.new_chat(title="Harbour")
    client.send(old, "the submarine is yellow")
    say(page, call("chats__run_agent", task="count the boats"))
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=30_000)
    here, side = page.url, page.get_by_role("navigation", name="Chats")

    def opens(link, title, address="", **how):
        """Closed again right away: here no tab counts as out of sight, and a browser allows six connections."""
        with page.context.expect_page() as new:
            link.click(**(how or {"button": "middle"}))
        tab = new.value
        expect(tab.get_by_role("heading", level=1)).to_contain_text(title)
        assert page.url == here and tab.url.endswith(address)
        return tab

    harbour = side.locator(".chat-link", has_text="Harbour")
    opens(harbour, "Harbour", f"#/chat/{old}").close()
    opens(harbour, "Harbour", modifiers=["ControlOrMeta"]).close()
    opens(side.locator("li.agent .chat-link"), "count the boats").close()
    opens(last(page).locator(".wrote-item"), "count the boats").close()
    page.locator(".agents-button").click()
    tab = opens(page.locator(".agents .agent-open"), "count the boats")
    opens(tab.locator(".topbar .from-chat"), "call chats__run_agent", here.partition("#")[2]).close()
    tab.close()
    harbour.click(button="right")
    opens(page.get_by_role("menuitem", name="Open in a new tab"), "Harbour", button="left").close()
    # What was found opens at its message.
    page.keyboard.press("Control+p")
    page.get_by_role("dialog").get_by_role("combobox").fill("#submarine")
    tab = opens(page.get_by_role("option", name=re.compile("submarine")).first, "Harbour")
    expect(tab.locator(".message.user")).to_contain_text("the submarine is yellow")
    assert tab.url.endswith(f"#/chat/{old}")


def test_tabs_out_of_sight_give_their_connection_back(chats, client):
    """A browser allows six to one address. With more tabs than that the next would never load."""
    page, chat = chats, client.new_chat(title="Harbour")
    client.send(chat, "the submarine is yellow")
    client.wait(chat)
    hide = "(on) => { Object.defineProperty(document, 'hidden', { value: on, configurable: true });" + (
        " document.dispatchEvent(new Event('visibilitychange')); }"
    )
    tabs = []
    for _ in range(9):
        tab = page.context.new_page()
        tab.goto(page.url.partition("#")[0] + f"#/chat/{chat}")
        expect(tab.locator(".message.user")).to_contain_text("submarine")
        tab.evaluate(hide, True)
        tabs.append(tab)
    # What came in the meantime is there when the user looks again.
    tabs[0].wait_for_timeout(5000)
    client.send(chat, "and the harbour is quiet")
    client.wait(chat)
    expect(tabs[0].locator(".message.user")).to_have_count(1)
    tabs[0].evaluate(hide, False)
    expect(tabs[0].locator(".message.user")).to_have_count(2)
