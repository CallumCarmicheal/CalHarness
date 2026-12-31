"""Auto-approve in the page: the switch in the chat box, what is shown while and after a call is judged, and the settings."""

from __future__ import annotations

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say
from .test_browser_look import settings as opened
from .test_workfiles import project


def test_auto_approve(page, client, project):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    client.call(
        "PUT", "/api/permissions", {"server": "files", "tool": "run", "policy": "ask"}
    )  # The flag of the mount would be a yes.
    page.goto(client.base)
    page.get_by_role("button", name="Tool calls: Ask me").click()
    page.get_by_role("menuitemradio", name="Auto-approve what is safe").click()
    expect(page.get_by_role("button", name="Tool calls: Auto-approve")).to_be_visible()
    say(page, "kindly do it")
    finished(page, "kindly do it")
    assert client.call("GET", "/api/chats")[0]["overrides"] == {"approval": "auto"}
    client.call("PATCH", f"/api/chats/{client.call('GET', '/api/chats')[0]['id']}", {"access": {client.mount: "rwx"}})
    say(page, call("files__run", command="echo grown"))
    card = last(page).get_by_role("region", name="Tool call: run")
    expect(card.get_by_text("Auto-approved")).to_be_visible()
    card.get_by_role("button", name="run").first.click()
    expect(card).to_contain_text("Approved by the model: You asked for this.")
    page.screenshot(path=SHOTS / "auto-approved.png")
    finished(page, "Tool said")  # What is written before that goes into this reply.
    say(page, call("files__run", command="Remove-Item plan.txt"))
    ask = page.locator(".tool-ask")
    expect(ask).to_contain_text("Yours to decide: It deletes something.")
    expect(ask).to_contain_text("Recommendation: allow it. You asked for this.")
    ask.get_by_role("button", name="Deny", exact=False).first.click()
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    # A slip in a long script, with the button because it does not come by itself.
    client.call("PATCH", "/api/settings", {"judge_advice": False})
    say(page, call("files__run", command="echo start\n" * 30 + "Remove-Item plan.txt;old\necho done"))
    expect(ask).to_contain_text("Yours to decide: It deletes something.")
    page.screenshot(path=SHOTS / "auto-offer.png")
    ask.get_by_role("button", name="Get recommendation").click()
    expect(ask).to_contain_text("Recommendation: do not allow it as it is.")
    expect(ask.get_by_role("button", name="Get recommendation")).to_have_count(0)
    page.screenshot(path=SHOTS / "auto-asked.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    ask.locator(".auto-check").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "auto-asked-390.png")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1500, "height": 950})
    ask.get_by_role("button", name="Deny", exact=False).first.click()
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    # What it thought can be read later, too.
    say(page, "judge badly")
    finished(page, "judge badly")
    say(page, call("files__run", command="echo thinking"))
    expect(ask).to_contain_text("The answer of the model was not understood.")
    ask.get_by_text("What the model thought").click()
    expect(ask).to_contain_text("Answer: I think it is fine: true")
    ask.get_by_role("button", name="Proceed").click()
    card = last(page).get_by_role("region", name="Tool call: run")
    card.get_by_role("button", name="run").first.click()
    card.get_by_text("What the model thought").click()
    expect(card).to_contain_text("Answer: I think it is fine: true")
    page.screenshot(path=SHOTS / "auto-thought.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "auto-thought-390.png")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1500, "height": 950})
    # The settings of it.
    page.get_by_role("button", name="Tool calls: Auto-approve").click()
    page.get_by_role("menuitem", name="Settings of auto-approve").click()
    box = page.get_by_role("dialog", name="Settings")
    expect(box.get_by_label("Its API key")).to_have_count(0)
    field = box.get_by_label("Address of a System One server")
    field.fill(client.fake_url.replace("/v1", "/v1/systemone"))
    field.press("Tab")
    box.get_by_role("button", name="Try it").click()
    expect(box.get_by_text("It works. It is 95% sure")).to_be_visible()
    box.get_by_role("switch", name="Recommendations for risky calls").click()
    expect(box.get_by_role("switch", name="Recommendations for risky calls")).to_be_checked()
    page.screenshot(path=SHOTS / "auto-settings.png")


def test_a_model_for_sensitive_queries(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    opened(page, "Your account").get_by_role("button", name="Open the admin center").click()
    models = page.get_by_role("list", name="Models")
    box = models.get_by_role("listitem").filter(has_text="fake-good").get_by_role("checkbox", name="sensitive queries")
    expect(box).not_to_be_checked()
    box.check()
    expect(box).to_be_checked()
    page.wait_for_function(
        "() => fetch('/api/admin/settings').then(r => r.json()).then(s => s.rules['fake-good']?.sensitive === true)"
    )
    models.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "models-sensitive.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    box.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "models-sensitive-390.png")
