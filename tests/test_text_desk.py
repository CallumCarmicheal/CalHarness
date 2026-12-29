"""The chat beside the user's own texts, in which the model changes the drafts."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from server import suggestions
from server.asking import Call
from server.text_desk import Desk, Texting
from server.tools import ToolError

from .test_browser import SHOTS, browser, expect, page
from .test_browser_look import settings
from .test_texts import plugin, rows, save
from .test_users import visitor

FORGE = "Use Forge.\n```forgeui\n<positive>a fox</positive>\n```\nForge's ids are like #forge:fox. FORGE is loud."


@pytest.fixture
def desk():
    return Desk(
        "s",
        "Forge",
        {"prompt": FORGE, "tool/make": "Make it with Forge.", "notes": "Be kind."},
        {"notes": {"how": "after", "text": "Forge is slow."}},
    )


def use(desk, tool, **args):
    return asyncio.run(Texting(desk).run(Call(tool, args)))


def test_replacing_everywhere(desk):
    done = use(desk, "replace_in_texts", find="Forge", replace="Comfy")
    assert (
        desk.now("prompt")
        == "Use Comfy.\n```forgeui\n<positive>a fox</positive>\n```\nComfy's ids are like #forge:fox. FORGE is loud."
    )
    assert desk.now("tool/make") == "Make it with Comfy." and desk.drafts["notes"] == {
        "how": "after",
        "text": "Comfy is slow.",
    }  # The original stays below.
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
    assert "tool/make" in use(desk, "list_texts").text and use(desk, "list_texts", find="forge").text.startswith(
        "prompt: 5×"
    )
    assert (
        use(desk, "read_text", key="notes").text == "Be kind.\n\nForge is slow."
        and use(desk, "read_text", key="notes", original=True).text == "Be kind."
    )
    use(desk, "write_text", key="notes", text="First.", how="before")
    assert desk.now("notes") == "First.\n\nBe kind."
    use(desk, "write_text", key="notes", text="Other.")
    assert desk.now("notes") == "Other."
    use(desk, "use_version", keys=["notes"])
    assert desk.now("notes") == "Be kind." and "Nothing is different" in use(desk, "use_version", keys=["notes"]).text
    for tool, args in (
        ("read_text", {"key": "x"}),
        ("write_text", {"key": "notes", "text": " "}),
        ("write_text", {"key": "notes", "text": "x" * 200_001}),
        ("replace_in_texts", {"find": ""}),
        ("replace_in_texts", {"find": "Be kind.", "replace": "", "keys": ["notes"]}),
        ("use_version", {}),
        ("use_version", {"keys": ["notes"], "version": "earlier_3"}),
        ("read_text", {"key": "notes", "version": "x"}),
        ("replace_in_texts", {"find": "a", "replace": "b", "keys": ["nope"]}),
    ):
        with pytest.raises(ToolError):
            use(desk, tool, **args)
    desk.originals["notes"] = "\n".join(f"line {i}" for i in range(9000))
    first = use(desk, "read_text", key="notes").text
    at = int(first.rsplit("from_line ", 1)[1].split(".")[0])
    assert use(desk, "read_text", key="notes", from_line=at).text.startswith(f"line {at - 1}\n")


def test_the_model_sees_what_is_changed(desk):
    first = use(desk, "show_changes")
    assert (
        first.text.startswith("1 of 3 texts.")
        and "## notes: something put after the original, saved" in first.text
        and "+Forge is slow." in first.text
    )
    assert "is saved" in use(desk, "show_changes", what="unsaved").text
    use(desk, "replace_in_texts", find="Make it", replace="Draw it", keys=["tool/make"])
    unsaved = use(desk, "show_changes", what="unsaved")
    assert (
        "## tool/make: replaced by an own text, not saved yet\n" in unsaved.text
        and "-Make it with Forge.\n+Draw it with Forge." in unsaved.text
        and "notes" not in unsaved.text
    )
    assert (
        "@@ tool/make: not saved yet @@" in unsaved.data["diff"]
        and "replaced by an own text, not saved yet" in use(desk, "list_texts").text
    )
    use(desk, "use_version", keys=["notes"])
    assert (
        "## notes: back to the original, not saved yet\n" in use(desk, "show_changes", what="unsaved").text
        and "notes" not in use(desk, "show_changes").text
    )
    # Too much for one answer: the others are named.
    desk.drafts = {k: {"how": "replace", "text": "\n".join(f"{k} {i}" for i in range(4000))} for k in desk.originals}
    much = use(desk, "show_changes").text
    assert (
        much.startswith("3 of 3") and "call again with these keys: tool/make, notes" in much and "[It goes on." in much
    )
    with pytest.raises(ToolError):
        use(desk, "show_changes", what="yesterday")


OLD = "Be brief.\nUse the lamp.\nSay please.\nEnd well."


@pytest.fixture
def three():
    """Texts whose originals were updated after the user wrote theirs."""
    return Desk(
        "s",
        "Lamps",
        {
            "clear": OLD.replace("End well.", "End very well."),
            "clash": OLD.replace("the lamp", "no lamp"),
            "calm": "Calm.",
        },
        {
            "clear": {"how": "replace", "text": OLD.replace("the lamp", "MY lamp")},
            "clash": {"how": "replace", "text": OLD.replace("the lamp", "MY lamp")},
        },
        bases={"clear": OLD, "clash": OLD},
        earlier={"clear": [{"how": "after", "text": "Once more.", "at": 5}]},
    )


def test_three_versions(three):
    both = use(three, "show_changes").text
    assert (
        "calm" not in both
        and both.count("What the user changed:") == 2
        and both.count("What the update changed in the original:") == 2
    )
    assert (
        "-Use the lamp.\n+Use MY lamp." in both
        and "-End well.\n+End very well." in both
        and "saved, and its original was updated since" in both
    )
    assert (
        "MY lamp" not in use(three, "show_changes", what="update").text
        and "very well" not in use(three, "show_changes", what="mine").text
    )
    places = use(three, "three_way", keys=["clear", "clash"]).text
    assert "Only the user changed this, at line 2" in places and "Only the update changed this, at line 4" in places
    assert (
        "Both changed this, differently, at line 2 of the old original\nold original:\n    Use the lamp.\nmine:\n    Use MY lamp.\nnew original:\n    Use no lamp."
        in places
    )
    assert use(three, "read_text", key="clear", version="old_original").text == OLD
    assert "its original was updated since" in Texting(three).notes() and "calm" not in Texting(three).notes()


def test_merging_an_update(three):
    # A change by the way says that the update is still missing.
    assert "updated since" in use(three, "replace_in_texts", find="MY lamp", replace="OUR lamp", keys=["clear"]).text
    said = use(three, "merge_new_original")
    assert (
        three.now("clear") == "Be brief.\nUse OUR lamp.\nSay please.\nEnd very well."
        and "Merged, not saved yet: clear." in said.text
    )
    assert "clash: left alone" in said.text and "MY lamp" in three.now("clash") and "@@ clear @@" in said.data["diff"]
    assert not three.updated("clear") and three.updated("clash")
    use(three, "merge_new_original", conflicts="new")
    assert "no lamp" in three.now("clash")
    assert (
        "nothing to merge" in use(three, "merge_new_original").text
        and "nothing to compare" in use(three, "three_way").text
    )
    for expected in ("MY lamp",):
        use(three, "undo")
        assert expected in three.now("clash")
    use(three, "undo"), use(three, "undo")
    assert three.now("clear") == OLD.replace("the lamp", "MY lamp")
    with pytest.raises(ToolError):
        use(three, "undo")
    use(three, "use_version", keys=["clear"], version="earlier_1")
    assert three.now("clear").endswith("End very well.\n\nOnce more.")
    use(three, "use_version", keys=["clear"], version="saved")
    assert "MY lamp" in three.now("clear")


def test_an_update_reaches_the_chat(client, requests, tmp_path):
    plugin(client, tmp_path)
    save(client, "prompt", "replace", "Be brief.\nUse MY lamp.\nSay please.")
    plugin(client, tmp_path, prompt="Always.\nBe brief.\nUse the lamp.\nSay please.")
    chat = client.call("POST", "/api/chats", {"temporary": True, "title": "Texts", "model": "fake-good"})["id"]
    at = f"/api/texts/plugin-lamps/desk?chat={chat}"
    client.call("POST", at, {"drafts": {}})
    requests.clear()
    client.send(chat, "call own_texts__merge_new_original {}")
    assert "three versions" in requests[0]["messages"][0][
        "content"
    ] and "- prompt: replaced by an own text, saved, and its original was updated since" in json.dumps(
        requests[0]["messages"], ensure_ascii=False
    )
    drafts = client.call("GET", at)["drafts"]
    assert drafts["prompt"]["text"] == "Always.\nBe brief.\nUse MY lamp.\nSay please."
    client.call("POST", at, {"drafts": drafts})  # As the page does before the next message.
    client.send(chat, "call own_texts__undo {}")
    assert "Always." not in client.call("GET", at)["drafts"].get("prompt", {"text": ""})["text"]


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
    assert {t["function"]["name"] for t in body["tools"]} == {
        f"own_texts__{n}"
        for n in (
            "list_texts",
            "read_text",
            "show_changes",
            "replace_in_texts",
            "three_way",
            "merge_new_original",
            "write_text",
            "use_version",
            "undo",
        )
    }
    assert (
        "“Lamps”" in body["messages"][0]["content"] and "Use the lamp." not in body["messages"][0]["content"]
    )  # It does not follow what it works on.
    drafts = client.call("GET", at)["drafts"]
    assert drafts["prompt"] == {"how": "replace", "text": "A torch story.\n\nBe brief.\nUse the torch.\nSay please."}
    assert (
        drafts["tool/switch_on"]["text"] == "Turns a torch on.\n\nOnly one torch."
        and drafts["tool/switch_on/which"]["text"] == "Which torch."
    )
    assert (
        rows(client)["prompt"]["result"] == "Be brief.\nUse the lamp.\nSay please."
    )  # Nothing counts before it is saved.
    # Neither a chat that is kept nor somebody else.
    client.call("POST", f"/api/texts/plugin-lamps/desk?chat={client.new_chat()}", {"drafts": {}}, expect=400)
    client.call("POST", at, {"drafts": {"prompt": "x"}}, expect=400)
    bob = visitor(client, "Bob")
    assert bob.http.get(at).status_code in (403, 404)
    client.call("DELETE", f"/api/chats/{chat}")
    assert chat not in client.served.app.state.api.agent.desks.of


def test_no_suggestion_renames_what_a_program_reads():
    originals = ["Write this:\n```forgeui\n<positive>\na fox\n</positive>\n```"]
    said = "1. Rename ```forgeui to comfyui\n2. Change the label forgeui.\n3. Rename <positive> to <prompt>\n4. Say what a good prompt is"
    assert suggestions.improvements(said, originals) == ["Say what a good prompt is"]


def test_suggestions_come_from_the_changes(client, requests, tmp_path):
    plugin(client, tmp_path)
    at = "/api/texts/plugin-lamps/improve"
    assert client.call("POST", at, {"drafts": {}, "model": "fake-good"}) == {"suggestions": []}
    save(client, "tool/switch_on", "after", "Only one lamp.")
    requests.clear()
    found = client.call(
        "POST",
        at,
        {
            "drafts": {"prompt": {"how": "replace", "text": "Be brief.\nUse the torch.\nSay please."}},
            "model": "fake-good",
        },
    )
    assert found["suggestions"] == ["Say it in switch_off too", "Make line 3 shorter"]
    said = requests[0]["messages"][1]["content"]
    assert (
        "-Use the lamp.\n+Use the torch." in said and "+Only one lamp." in said and "switch_on/which" not in said
    )  # Drafts and what is saved, and nothing that is as it came.
    client.call("POST", at, {"drafts": {"prompt": 1}, "model": "fake-good"}, expect=400)


def test_side_by_side(page, client, tmp_path):
    long = "Use the lamp. " + "A very long line about a lamp that would push the window wide. " * 8
    plugin(client, tmp_path, prompt=f"{long}\n```lampui\nx\n```", description=long, more=("switch_off",))
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "suggestions": True})
    page.set_viewport_size({"width": 1500, "height": 900})
    page.goto(client.base)
    settings(page)
    page.get_by_role("button", name="What the model is told…").click()
    box = page.get_by_role("region", name="What Lamps tells the model")
    box.get_by_role("button", name="What it tells the model").click()
    box.get_by_role("radio", name="My own text").check()
    wide = "e => e.scrollWidth - e.clientWidth"
    for place in (box, box.locator(".own-list"), box.locator(".own-text-body").first):
        assert place.evaluate(wide) <= 1
    box.get_by_role("textbox", name="Your text").fill("My lamp.\n```lampui\n```")
    box.get_by_role("button", name="Find and replace all mentions of Lamps").click()
    expect(page.locator(".sidebar")).to_be_visible()  # A page beside the chats, not a window over them.
    expect(page.get_by_role("dialog")).to_have_count(0)
    ask = box.get_by_label("Tell the model what to change")
    expect(ask).to_have_value("Find and replace all mentions of Lamps with ")
    # Send is at the right edge of the box, also before there is a chat.
    row, send = (
        box.locator(".composer-row").bounding_box(),
        box.get_by_role("button", name="Send", exact=True).bounding_box(),
    )
    assert abs(row["x"] + row["width"] - send["x"] - send["width"]) < 2
    expect(box.get_by_role("button", name="Send", exact=True).locator("svg")).to_have_css("opacity", "1")
    page.screenshot(path=SHOTS / "text-desk-start.png")
    page.evaluate(
        "() => { Object.assign(document.documentElement.dataset, { backdrop: 'glow', composer: 'line', theme: 'dark', openuiTheme: 'dark' }); }"
    )
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "text-desk-glow.png")
    page.evaluate(
        "() => { Object.assign(document.documentElement.dataset, { backdrop: 'none', composer: 'box', openuiTheme: 'light' }); }"
    )
    ask.fill("call own_texts__replace_in_texts " + json.dumps({"find": "lamp", "replace": "torch"}))
    ask.press("Enter")
    field = box.get_by_role("textbox", name="Your text")
    expect(field).to_have_value("My torch.\n```lampui\n```")
    expect(box.get_by_role("status").filter(has_text="not saved")).to_contain_text("The model changed 5")
    better = box.get_by_role("region", name="Suggested messages")
    expect(better.get_by_role("button")).to_have_text(
        ["Say it in switch_off too", re.compile(r"Make line \d+ shorter")]
    )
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
    settings(page)
    page.get_by_role("button", name="What the model is told…").click()
    expect(box.locator(".desk-chat article").first).to_be_visible()
    box.get_by_role("button", name="Save all").click()
    expect(box.locator(".own-save")).to_have_count(0)
    now = rows(client)
    assert (
        now["prompt"]["result"] == "Your candle."
        and "candle" in now["tool/switch_off"]["result"]
        and now["tool/switch_on/which"]["result"] == "Which candle."
    )
    # What was saved does not come back as a draft.
    box.get_by_role("button", name="Close").click()
    settings(page)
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
