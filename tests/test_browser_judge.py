"""Auto-approve in the page: the switch in the chat box, what is shown while and after a call is judged, and the settings."""

from __future__ import annotations

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401
from .test_workfiles import project  # noqa: F401


def test_auto_approve(page, client, project):  # noqa: F811
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    client.call("PUT", "/api/permissions", {"server": "files", "tool": "run", "policy": "ask"})  # The flag of the mount would be a yes.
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
    say(page, call("files__run", command="Remove-Item plan.txt"))
    ask = page.locator(".tool-ask")
    expect(ask).to_contain_text("Not approved automatically: It deletes something.")
    page.screenshot(path=SHOTS / "auto-asked.png")
    ask.get_by_role("button", name="Deny", exact=False).first.click()
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    # The settings of it.
    page.get_by_role("button", name="Tool calls: Auto-approve").click()
    page.get_by_role("menuitem", name="Settings of auto-approve").click()
    box = page.get_by_role("dialog", name="Settings")
    expect(box.get_by_label("Calls that would ask you")).to_be_visible()
    expect(box.get_by_label("Its API key")).to_have_count(0)
    field = box.get_by_label("Address of a System One server")
    field.fill(client.fake_url.replace("/v1", "/v1/systemone"))
    field.press("Tab")
    box.get_by_role("button", name="Try it").click()
    expect(box.get_by_text("It works. It is 95% sure")).to_be_visible()
    page.screenshot(path=SHOTS / "auto-settings.png")
