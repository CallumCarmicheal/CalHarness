"""How long a model thinks: which levels it has, who says so, and what a request asks for."""

import pytest

from server import efforts

from .test_browser import SHOTS, browser, expect, page
from .test_providers import strata, use

# As the patched Strata answers.
HERETIC = {
    "reasoning": {"can_disable": True},
    "reasoning_options": [{"type": "effort", "values": ["none", "low", "high", "xhigh"]}],
}


def level_sent(server):
    return next(body for what, body in reversed(server.app.state.log) if what == "chat").get("reasoning_effort")


def set_levels(client, levels, model="qwen4-small"):
    return client.call("PATCH", "/api/admin/settings", {"model_rules": {model: {"efforts": levels}}})


def model_of(client):
    return client.call("GET", "/api/status")["models"][0]


@pytest.mark.parametrize(
    ("entry", "levels"),
    [
        (HERETIC, ["none", "low", "high", "xhigh"]),
        ({}, []),
        ({"reasoning": {"can_disable": True}}, ["none"]),
        ({"reasoning": {"can_disable": False}}, []),
        ({"reasoning_options": [{"type": "toggle"}, {"type": "effort", "values": ["low", "High"]}]}, ["none", "low", "high"]),
        ({"reasoning_options": [{"type": "budget_tokens", "min": 1024}]}, []),
        # Nothing odd may stop the list of models.
        ({"reasoning_options": "high", "reasoning": True}, []),
        ({"reasoning_options": [None, {"type": "effort"}, {"type": "effort", "values": [None, 3, "a b", "low", "low"]}]}, ["low"]),
    ],
)  # fmt: skip
def test_what_a_model_list_tells(entry, levels):
    assert efforts.told(entry) == levels


def test_which_level_counts():
    model = {"efforts": ["none", "low", "high", "xhigh"]}
    assert efforts.chosen(model, "") == "high" and efforts.chosen(model, "xhigh") == "xhigh"
    assert efforts.chosen(model, "medium") == "high"  # It does not have that one.
    assert efforts.chosen({"efforts": ["low", "medium"]}, "") == ""
    assert efforts.chosen({}, "high") == efforts.chosen({"efforts": []}, "low") == ""


def test_levels_that_the_server_tells(client, strata):
    server = strata()
    server.app.state.strata.update(HERETIC)
    use(client, server)
    assert model_of(client)["efforts"] == ["none", "low", "high", "xhigh"]
    chat = client.new_chat(model="qwen4-small")
    client.send(chat, "hello")
    assert level_sent(server) == "high"  # The usual one.
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"reasoning_effort": "xhigh"}})
    client.send(chat, "and now?")
    assert level_sent(server) == "xhigh"
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"reasoning_effort": None}})
    client.call("PATCH", "/api/settings", {"reasoning_effort": "low"})
    client.send(chat, "shorter")
    assert level_sent(server) == "low"
    client.call("PATCH", "/api/settings", {"reasoning_effort": "medium"})
    client.send(chat, "a level it does not have")
    assert level_sent(server) == "high"
    for wrong in ("Very High", 3, "x" * 21):
        client.call("PATCH", "/api/settings", {"reasoning_effort": wrong}, expect=400)
        client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"reasoning_effort": wrong}}, expect=400)


def test_levels_by_hand(client, strata):
    server = strata()
    use(client, server)
    chat = client.new_chat(model="qwen4-small")
    client.send(chat, "hello")
    assert model_of(client)["efforts"] == ["none"]  # Strata only tells that it can stop thinking.
    assert level_sent(server) is None  # So nothing is asked by itself.
    rules = set_levels(client, ["low", "high", "ultra"])["rules"]
    assert rules == {"qwen4-small": {"efforts": ["low", "high", "ultra"]}}
    client.send(chat, "again")
    assert level_sent(server) == "high"
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"reasoning_effort": "ultra"}})
    client.send(chat, "longer")
    assert level_sent(server) == "ultra"

    server.app.state.strata.update(HERETIC)  # What an administrator wrote counts more.
    shown = client.call("GET", "/api/admin/settings")["models"][0]
    assert shown["told"]["efforts"] == HERETIC["reasoning_options"][0]["values"]
    assert model_of(client)["efforts"] == ["low", "high", "ultra"]
    assert set_levels(client, [])["rules"] == {"qwen4-small": {"efforts": []}}  # It has none, whatever the server says.
    assert model_of(client)["efforts"] == [] and not model_of(client)["can_skip_thinking"]
    client.call("PATCH", "/api/admin/settings", {"model_rules": {"qwen4-small": {}}})
    assert model_of(client)["efforts"] == ["none", "low", "high", "xhigh"]
    for wrong in ("high", ["High"], ["a b"], ["low", "low"], [1], [""]):
        client.call("PATCH", "/api/admin/settings", {"model_rules": {"x": {"efforts": wrong}}}, expect=400)


def test_choosing_it_on_the_page(page, client, strata):
    server = strata()
    use(client, server)
    page.reload()
    box = page.get_by_role("textbox", name="Message", exact=True)
    expect(box).to_be_visible()
    button = page.get_by_role("button", name="Reasoning effort")
    expect(page.get_by_role("button", name="Tool calls: Ask me")).to_be_visible()
    expect(button).to_have_accessible_name("Reasoning effort: Usual")  # Only told that it can stop thinking.

    client.call("PATCH", "/api/settings", {"default_model": "qwen4-small"})
    page.keyboard.press("Control+Space")
    page.get_by_role("combobox").fill(">admin")
    page.keyboard.press("Enter")
    page.locator(".capabilities > summary").first.click()
    levels = page.get_by_role("group", name="Reasoning levels of Qwen 4 Small")
    for name in ("Extra high", "Low", "High"):
        levels.get_by_role("button", name=name, exact=True).click()
    expect(levels.get_by_role("button", name="High", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(levels.get_by_role("button", name="Medium")).to_have_attribute("aria-pressed", "false")
    page.get_by_label("Qwen 4 Small sees images").select_option("no")
    size = page.get_by_label("Context of Qwen 4 Small in tokens")
    size.fill("32000")
    size.press("Enter")
    levels.get_by_label("Another reasoning level").fill("ultra")
    levels.get_by_label("Another reasoning level").press("Enter")
    levels.get_by_role("button", name="Ultra").click()  # Taken away again.
    expect(levels.get_by_role("button", name="Ultra")).to_have_count(0)
    expect(page.locator(".capabilities > summary").first).to_contain_text("32K")
    levels.scroll_into_view_if_needed()
    for scheme in ("light", "dark"):
        for name, width in (("wide", 1300), ("phone", 390)):
            page.emulate_media(color_scheme=scheme)
            page.set_viewport_size({"width": width, "height": 850})
            page.wait_for_timeout(250)
            levels.scroll_into_view_if_needed()
            page.screenshot(path=SHOTS / f"capabilities-{name}-{scheme}.png")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1600, "height": 900})
    known = model_of(client)
    assert known["efforts"] == ["none", "low", "high", "xhigh"]
    assert known["vision"] is False and known["context_length"] == 32000
    assert known["told"] == {"vision": True, "context_length": 262144, "efforts": ["none"]}
    page.goto(client.base)
    page.reload()
    expect(button).to_have_accessible_name("Reasoning effort: High")
    button.click()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "effort-menu.png")
    page.get_by_role("menuitemcheckbox", name="Extra high").or_(
        page.get_by_role("menuitemradio", name="Extra high")
    ).or_(page.get_by_role("menuitem", name="Extra high")).first.click()
    expect(button).to_have_accessible_name("Reasoning effort: Extra high")
    box.fill("hello")
    box.press("Enter")
    expect(page.get_by_text("Hello from Strata.")).to_be_visible(timeout=15000)
    assert level_sent(server) == "xhigh"
    expect(button).to_have_accessible_name("Reasoning effort: Extra high")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "effort-phone.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_other_capabilities_by_hand(client, strata):
    server = strata()
    use(client, server)
    rule = {"vision": False, "context_length": 32000}
    client.call("PATCH", "/api/admin/settings", {"model_rules": {"qwen4-small": rule}})
    chat = client.new_chat(model="qwen4-small")
    assert client.call("GET", f"/api/chats/{chat}/context")["context_length"] == 32000
    assert model_of(client)["vision"] is False
    shown = client.call("GET", "/api/admin/settings")
    assert shown["models"][0]["told"]["vision"] is True and shown["rules"] == {"qwen4-small": rule}
    client.call("PATCH", "/api/admin/settings", {"model_rules": {}})
    assert model_of(client)["vision"] is True and model_of(client)["context_length"] == 262144
    for wrong in ({"vision": "yes"}, {"vision": None}, {"context_length": 10}, {"context_length": True}):
        client.call("PATCH", "/api/admin/settings", {"model_rules": {"x": wrong}}, expect=400)
