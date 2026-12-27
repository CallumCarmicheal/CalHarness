"""The chat beside the user's own texts, in which the model changes the drafts."""

from __future__ import annotations

import asyncio
import json

import pytest

from server.asking import Call
from server.text_desk import Desk, Texting
from server.tools import ToolError

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_browser_look import settings
from .test_texts import plugin, rows, save
from .test_users import visitor

FORGE = "Use Forge.\n```forgeui\n<positive>a fox</positive>\n```\nForge's ids are like #forge:fox. FORGE is loud."


@pytest.fixture
def desk():
    return Desk("s", "Forge", {"prompt": FORGE, "tool/make": "Make it with Forge.", "notes": "Be kind."}, {"notes": {"how": "after", "text": "Forge is slow."}})


def use(desk, tool, **args):
    return asyncio.run(Texting(desk).run(Call(tool, args)))


def test_replacing_everywhere(desk):
    done = use(desk, "replace_in_texts", find="Forge", replace="Comfy")
    assert desk.now("prompt") == "Use Comfy.\n```forgeui\n<positive>a fox</positive>\n```\nComfy's ids are like #forge:fox. FORGE is loud."
    assert desk.now("tool/make") == "Make it with Comfy." and desk.drafts["notes"] == {"how": "after", "text": "Comfy is slow."}  # The original stays below.
    assert "prompt: 2×" in done.text and "```forgeui" in done.text and "#forge:fox" in done.text
    assert "@@ prompt @@" in done.data["diff"] and "+Make it with Comfy." in done.data["diff"]
    use(desk, "replace_in_texts", find="forge", replace="comfy", match_case=False, whole_words=False, keys=["prompt"])
    assert "forge" not in desk.now("prompt").lower() and "comfyui" in desk.now("prompt")
    # Back and forth is the original again, and not a copy of it.
    use(desk, "replace_in_texts", find="Comfy", replace="Forge", keys=["tool/make"])
    assert desk.drafts["tool/make"] == {"how": "", "text": ""}
    nothing = use(desk, "replace_in_texts", find="Zebra (", replace="x")
    assert "nowhere" in nothing.text and nothing.data is None
    use(desk, "replace_in_texts", find="Be kind.", replace=r"\1 $& {x}")  # No patterns.
    assert desk.now("notes") == "\\1 $& {x}\n\nComfy is slow."


def test_the_other_tools(desk):
    assert "tool/make" in use(desk, "list_texts").text and use(desk, "list_texts", find="forge").text.startswith("prompt: 5×")
    assert use(desk, "read_text", key="notes").text == "Be kind.\n\nForge is slow." and use(desk, "read_text", key="notes", original=True).text == "Be kind."
    use(desk, "write_text", key="notes", text="First.", how="before")
    assert desk.now("notes") == "First.\n\nBe kind."
    use(desk, "write_text", key="notes", text="Other.")
    assert desk.now("notes") == "Other."
    use(desk, "use_original", keys=["notes"])
    assert desk.now("notes") == "Be kind." and "Nothing is different" in use(desk, "use_original", keys=["notes"]).text
    for tool, args in (("read_text", {"key": "x"}), ("write_text", {"key": "notes", "text": " "}), ("write_text", {"key": "notes", "text": "x" * 200_001}), ("replace_in_texts", {"find": ""}),
                       ("replace_in_texts", {"find": "Be kind.", "replace": "", "keys": ["notes"]}), ("use_original", {}), ("replace_in_texts", {"find": "a", "replace": "b", "keys": ["nope"]})):
        with pytest.raises(ToolError):
            use(desk, tool, **args)
    desk.originals["notes"] = "\n".join(f"line {i}" for i in range(9000))
    first = use(desk, "read_text", key="notes").text
    at = int(first.rsplit("from_line ", 1)[1].split(".")[0])
    assert use(desk, "read_text", key="notes", from_line=at).text.startswith(f"line {at - 1}\n")


def test_a_chat_that_changes_only_drafts(client, requests, tmp_path):
    plugin(client, tmp_path)
    save(client, "tool/switch_on", "after", "Only one lamp.")
    chat = client.call("POST", "/api/chats", {"temporary": True, "title": "Texts", "model": "fake-good"})["id"]
    at = f"/api/texts/plugin-lamps/desk?chat={chat}"
    client.call("GET", at, expect=404)
    client.call("POST", at, {"drafts": {"prompt": {"how": "before", "text": "A lamp story."}}})
    requests.clear()
    client.send(chat, 'call own_texts__replace_in_texts {"find": "lamp", "replace": "torch"}')
    body = requests[0]
    assert {t["function"]["name"] for t in body["tools"]} == {f"own_texts__{n}" for n in ("list_texts", "read_text", "replace_in_texts", "write_text", "use_original")}
    assert "“Lamps”" in body["messages"][0]["content"] and "Use the lamp." not in body["messages"][0]["content"]  # It does not follow what it works on.
    drafts = client.call("GET", at)["drafts"]
    assert drafts["prompt"] == {"how": "replace", "text": "A torch story.\n\nBe brief.\nUse the torch.\nSay please."}
    assert drafts["tool/switch_on"]["text"] == "Turns a torch on.\n\nOnly one torch." and drafts["tool/switch_on/which"]["text"] == "Which torch."
    assert rows(client)["prompt"]["result"] == "Be brief.\nUse the lamp.\nSay please."  # Nothing counts before it is saved.
    # Neither a chat that is kept nor somebody else.
    client.call("POST", f"/api/texts/plugin-lamps/desk?chat={client.new_chat()}", {"drafts": {}}, expect=400)
    client.call("POST", at, {"drafts": {"prompt": "x"}}, expect=400)
    bob = visitor(client, "Bob")
    assert bob.http.get(at).status_code in (403, 404)
    client.call("DELETE", f"/api/chats/{chat}")
    assert chat not in client.served.app.state.api.agent.desks.of


def test_side_by_side(page, client, tmp_path):  # noqa: F811
    long = "Use the lamp. " + "A very long line about a lamp that would push the window wide. " * 8
    plugin(client, tmp_path, prompt=f"{long}\n```lampui\nx\n```", description=long, more=("switch_off",))
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.set_viewport_size({"width": 1500, "height": 900})
    page.goto(client.base)
    settings(page)
    page.get_by_role("button", name="What the model is told…").click()
    box = page.get_by_role("dialog", name="What Lamps tells the model")
    box.get_by_role("button", name="What it tells the model").click()
    box.get_by_role("radio", name="My own text").check()
    wide = "e => e.scrollWidth - e.clientWidth"
    for place in (box, box.locator(".own-list"), box.locator(".own-text-body").first):
        assert place.evaluate(wide) <= 1
    box.get_by_role("textbox", name="Your text").fill("My lamp.\n```lampui\n```")
    box.get_by_role("button", name="Find and replace all mentions of Lamps").click()
    ask = box.get_by_label("Tell the model what to change")
    expect(ask).to_have_value("Find and replace all mentions of Lamps with ")
    page.screenshot(path=SHOTS / "text-desk-start.png")
    ask.fill("call own_texts__replace_in_texts " + json.dumps({"find": "lamp", "replace": "torch"}))
    ask.press("Enter")
    field = box.get_by_role("textbox", name="Your text")
    expect(field).to_have_value("My torch.\n```lampui\n```")
    expect(box.get_by_role("status").filter(has_text="not saved")).to_contain_text("The model changed 5")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "text-desk.png")
    # Back to what the user had typed.
    box.get_by_role("button", name="Take back what the model did").click()
    expect(field).to_have_value("My lamp.\n```lampui\n```")
    expect(box.get_by_text("1 text is not saved")).to_be_visible()
    field.fill("Your lamp.")
    page.wait_for_timeout(600)
    ask.fill('call own_texts__replace_in_texts {"find": "lamp", "replace": "candle"}')
    ask.press("Enter")
    expect(field).to_have_value("Your candle.")
    # The window can be closed meanwhile.
    expect(box.get_by_role("button", name="Save all")).to_be_enabled()
    box.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="What the model is told…").click()
    expect(box.locator(".desk-chat article").first).to_be_visible()
    box.get_by_role("button", name="Save all").click()
    expect(box.locator(".own-save")).to_have_count(0)
    now = rows(client)
    assert now["prompt"]["result"] == "Your candle." and "candle" in now["tool/switch_off"]["result"] and now["tool/switch_on/which"]["result"] == "Which candle."
    # What was saved does not come back as a draft.
    box.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="What the model is told…").click()
    expect(box.locator(".desk-chat article").first).to_be_visible()
    page.wait_for_timeout(500)
    expect(box.locator(".own-save")).to_have_count(0)
    page.set_viewport_size({"width": 420, "height": 800})
    expect(box.locator(".desk-chat")).to_be_hidden()
    box.get_by_role("radio", name="Chat").check()
    expect(box.locator(".own-list")).to_be_hidden()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "text-desk-phone.png")
