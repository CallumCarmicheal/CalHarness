""""All workspaces": a folder of the Library that is there in every workspace of a user."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

from server import users

from .fake_mcp import png
from .test_asking import call, waiting
from .test_browser import SHOTS, browser, expect, last, page, say  # noqa: F401
from .tool_helpers import tool_parts


def lib(client, method: str, path: str, workspace: str, body: dict | None = None, expect: int | None = None):
    return client.call(method, f"/api/library{path}{'&' if '?' in path else '?'}workspace={workspace}", body, expect)


def paths(client, workspace: str) -> list[str]:
    return [i["path"] for i in lib(client, "GET", "", workspace)["items"]]


def two(client) -> tuple[str, str]:
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    client.call("POST", "/api/workspaces", {"name": "Work"})
    return tuple(w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"])[:2]


def text(client, workspace: str, name: str, words: str = "x", folder: str = "") -> dict:
    return lib(client, "POST", "", workspace, {"name": name, "folder": folder, "text": words})


def test_it_is_one_place_for_all_of_them(client):
    a, b = two(client)
    assert lib(client, "GET", "", a)["folders"] == ["All workspaces"]
    note = text(client, a, "style.md", "British English", "all workspaces/guides")
    text(client, a, "own.md")
    assert paths(client, a) == ["All workspaces/guides/style.md", "own.md"] and paths(client, b) == ["All workspaces/guides/style.md"]
    lib(client, "PATCH", f"/{note['id']}", b, {"text": "American English"})
    assert client.call("GET", f"/api/library/{note['id']}")["text"] == "American English"

    # In and out again, with the same id, and the folder with its mark too.
    own = lib(client, "GET", "", a)["items"][1]["id"]
    lib(client, "PATCH", f"/{own}", a, {"path": "All workspaces/own.md"})
    assert "All workspaces/own.md" in paths(client, b)
    lib(client, "PATCH", f"/{own}", b, {"path": "mine/own.md"})
    assert paths(client, b)[-1] == "mine/own.md" and len(paths(client, a)) == 1
    lib(client, "PUT", "/knowledge", b, {"path": "mine", "about": "My things"})
    ids = {n["path"]: n["id"] for n in lib(client, "GET", "/names", b)["items"]}
    lib(client, "PATCH", "/folders", b, {"path": "mine", "to": "All workspaces/mine"})
    assert lib(client, "GET", "", a)["knowledge"] == [{"path": "All workspaces/mine", "about": "My things", "listed": False}]
    assert {n["path"]: n["id"] for n in lib(client, "GET", "/names", a)["items"]}["All workspaces/mine"] == ids["mine"]
    text(client, a, "own.md", "taken", "mine")
    lib(client, "POST", "/move", a, {"folder": "All workspaces/mine", "to": a})
    assert sorted(paths(client, a))[1:] == ["mine/own (2).md", "mine/own.md"] and [k["path"] for k in lib(client, "GET", "", a)["knowledge"]] == ["mine"]
    assert paths(client, b) == ["All workspaces/guides/style.md"]

    lib(client, "DELETE", "/folders", b, {"path": "All workspaces/guides"})
    assert [i["path"] for i in lib(client, "GET", "", a)["deleted"]] == ["All workspaces/guides/style.md"]
    lib(client, "POST", "/restore", a, {"id": note["id"]})
    client.call("DELETE", f"/api/workspaces/{b}")
    assert "All workspaces/guides/style.md" in paths(client, a)


def test_the_folder_itself_stays(client):
    a, _ = two(client)
    text(client, a, "x.md", folder="things")
    for method, body in (("DELETE", {"path": "All workspaces"}), ("PATCH", {"path": "All workspaces", "to": "Other"}), ("PATCH", {"path": "things", "to": "all workspaces"}), ("POST", {"path": "All workspaces"})):
        lib(client, method, "/folders", a, body, 400)
    lib(client, "POST", "", a, {"name": "All workspaces", "text": "x"}, 400)
    client.call("PATCH", f"/api/workspaces/{a}", {"shared_library": False})
    shown = lib(client, "GET", "", a)
    assert shown["folders"] == ["things"] and not shown["shared"]
    lib(client, "PATCH", "/folders", a, {"path": "things", "to": "All workspaces/things"}, 400)


def test_a_folder_that_had_the_name(start_app):
    client = start_app()
    db = client.served.app.state.api.db

    def before(c):
        c.execute("INSERT INTO library_folders VALUES ('default', 'All workspaces/deep')")
        sql = (Path(__file__).parents[1] / "server/migrations/045_shared_library.sql").read_text()
        for line in sql.splitlines()[2:]:
            c.execute(line)
        return [r["path"] for r in c.execute("SELECT path FROM library_folders")]

    assert asyncio.run(db.run(before)) == ["All workspaces (own)/deep"]


def test_only_for_its_user(client):
    a, _ = two(client)
    note = text(client, a, "secret.md", "zebra", "All workspaces")
    made = client.call("POST", "/api/users", {"name": "Ann", "email": "ann@example.com", "password": "a long password"})
    api = client.served.app.state.api

    def look(c):
        access = users.Access(c, users.Who(made["id"], "Ann", False, False))
        return access.workspace("all:first"), access.workspace(f"all:{made['id']}")

    assert asyncio.run(api.db.run(look)) == (0, users.OWN)
    assert note["workspace_id"] == "all:first"


def test_the_model_asks_before_it_writes_there(client):
    a, b = two(client)
    text(client, b, "guide.md", "The lamp is 40 cm.", "All workspaces")
    text(client, a, "own.md", "The lamp is 20 cm.")
    chat = client.new_chat()
    tool = lambda name, **args: call(f"library__{name}", **args)  # noqa: E731
    found = tool_parts(client.message(chat, client.send(chat, tool("search_items", text="lamp"))))[0]["result"]
    assert found.index("own.md") < found.index("All workspaces/guide.md")
    client.send(chat, tool("write_item", path="All workspaces/new.md", text="hi"), wait=False)
    asked = waiting(client, chat)
    assert "All workspaces" in asked["ask"]["text"] and "password" not in asked["ask"]["text"]
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": asked["call_id"], "decision": "deny"})
    client.wait(chat)
    client.call("PATCH", "/api/settings", {"library_shared": "never"})
    part = tool_parts(client.message(chat, client.send(chat, tool("edit_item", item="All workspaces/guide.md", find="40", replace="50"))))[0]
    assert part["status"] == "error" and "does not let you" in part["result"]
    client.call("PATCH", "/api/settings", {"library_shared": "allow"})
    assert tool_parts(client.message(chat, client.send(chat, tool("write_item", path="All workspaces/new.md", text="hi"))))[0]["status"] == "done"
    assert "All workspaces/new.md" in paths(client, b)


def test_a_workspace_with_a_password(client):
    a, b = two(client)
    chat = client.call("POST", "/api/chats", {"model": "fake-good", "workspace_id": b, "title": "Zebra plans"})["id"]
    part = {"type": "file", "name": "plan.txt", "text": "stripes"}
    client.send(chat, "look", attachments=[part])
    item = lib(client, "GET", "", b)["items"][0]
    assert item["chat_title"] == "Zebra plans"
    client.call("PUT", f"/api/workspaces/{b}/password", {"password": "pw"})
    client.http.post(f"/api/workspaces/{b}/unlock", json={"password": "pw"})
    lib(client, "PATCH", f"/{item['id']}", b, {"path": "All workspaces/plan.txt"})
    # The model there always asks, whatever is set: what it writes can be seen without the password.
    client.call("PATCH", "/api/settings", {"library_shared": "allow"})
    client.send(chat, call("library__write_item", path="All workspaces/out.md", text="hi"), wait=False)
    assert "password" in waiting(client, chat)["ask"]["text"]
    client.call("POST", f"/api/chats/{chat}/stop")
    client.wait(chat)
    client.call("POST", f"/api/workspaces/{b}/lock")
    assert client.http.get(f"/api/library?workspace={b}").status_code >= 400
    shown = client.http.get(f"/api/library?workspace={a}").text + client.http.get(f"/api/library/{item['id']}").text + client.http.get("/api/tasks").text
    assert "plan.txt" in shown and "Zebra" not in shown and chat not in shown


def test_in_the_page(page, client):  # noqa: F811
    a, _ = two(client)
    text(client, a, "style.md", "British English")
    page.reload()
    page.get_by_role("button", name="Library", exact=True).click()
    rows = page.locator(".library-list > li")
    expect(rows.first).to_contain_text("All workspaces")
    page.get_by_role("button", name="More for style.md").click()
    page.get_by_role("menuitem", name="Move to All workspaces").click()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("1 item")
    page.screenshot(path=SHOTS / "shared-library.png")
    page.get_by_role("button", name="More for the folder All workspaces").click()
    expect(page.get_by_role("menuitem", name="Delete")).to_have_count(0)
    page.keyboard.press("Escape")
    rows.first.get_by_role("button", name="All workspaces").first.click()
    page.get_by_role("button", name="More for style.md").click()
    page.get_by_role("menuitem", name="Move to Work").click()
    expect(page.get_by_text("This folder is empty.")).to_be_visible()


def test_copying(client):
    a, b = two(client)
    note = text(client, a, "a.md", "red lamp", "guides/deep")
    lib(client, "PATCH", f"/{note['id']}", a, {"about": "On lamps", "text": "blue lamp"})
    lib(client, "PUT", "/knowledge", a, {"path": "guides", "about": "Lamps", "listed": True})
    assert lib(client, "POST", "/copy", a, {"folder": "guides", "to": "All workspaces/guides"}) == {"copied": 1}
    there = lib(client, "GET", "", b)
    [copy] = there["items"]
    assert copy["path"] == "All workspaces/guides/deep/a.md" and copy["id"] != note["id"] and copy["about"] == "On lamps" and copy["versions"] == 1
    assert there["knowledge"] == [{"path": "All workspaces/guides", "about": "Lamps", "listed": True}]
    assert len(lib(client, "GET", "", a)["knowledge"]) == 2
    # Each is on its own from now on.
    lib(client, "PATCH", f"/{copy['id']}", b, {"text": "green lamp"})
    assert client.call("GET", f"/api/library/{note['id']}")["text"] == "blue lamp"
    # The same name again: a number for the folder, or one folder with a number for the file.
    lib(client, "POST", "/copy", a, {"folder": "guides", "to": "All workspaces/guides"})
    lib(client, "POST", "/copy", a, {"folder": "guides", "to": "All workspaces/guides", "clash": "merge"})
    lib(client, "POST", "/copy", b, {"id": copy["id"], "to": "a.md"})
    assert sorted(paths(client, b)) == ["All workspaces/guides (2)/deep/a.md", "All workspaces/guides/deep/a (2).md", "All workspaces/guides/deep/a.md", "a.md"]
    lib(client, "POST", "/copy", a, {"folder": "guides", "to": "guides/more"}, 400)
    lib(client, "POST", "/copy", a, {"folder": "guides", "to": "All workspaces"}, 400)
    lib(client, "POST", "/copy", b, {"id": note["id"], "to": "stolen.md"}, 404)
    # A picture is one file for both, and stays as long as one of them does.
    data = base64.b64encode(png()).decode()
    red = lib(client, "POST", "", a, {"name": "red.png", "folder": "", "data": data})
    lib(client, "POST", "/copy", a, {"id": red["id"], "to": "All workspaces/red.png"})
    lib(client, "DELETE", f"/{red['id']}", a)
    lib(client, "POST", "/remove", a, {"id": red["id"]})
    [kept] = [i for i in lib(client, "GET", "", b)["items"] if i["kind"] == "image"]
    assert kept["url"] == red["url"] and client.http.get(kept["url"]).status_code == 200


def test_a_name_that_is_taken(client):
    a, b = two(client)
    for place, about in (("guides", "Mine"), ("All workspaces/guides", "Theirs")):
        text(client, a, "a.md", about, place)
        lib(client, "PUT", "/knowledge", a, {"path": place, "about": about})
    lib(client, "PATCH", "/folders", a, {"path": "guides", "to": "All workspaces/guides"}, 400)
    lib(client, "PATCH", "/folders", a, {"path": "guides", "to": "All workspaces/guides", "clash": "merge"})
    assert sorted(paths(client, a)) == ["All workspaces/guides/a (2).md", "All workspaces/guides/a.md"]
    assert [k["about"] for k in lib(client, "GET", "", a)["knowledge"]] == ["Theirs"]
    text(client, a, "b.md", folder="guides")
    lib(client, "PATCH", "/folders", a, {"path": "guides", "to": "All workspaces/guides", "clash": "number"})
    assert "All workspaces/guides (2)/b.md" in paths(client, b)
    one = text(client, a, "a.md", folder="x")
    lib(client, "PATCH", f"/{one['id']}", a, {"path": "All workspaces/guides/a.md"}, 400)
    lib(client, "PATCH", f"/{one['id']}", a, {"path": "All workspaces/guides/a.md", "clash": "number"})
    assert "All workspaces/guides/a (3).md" in paths(client, b)
    text(client, b, "z.md", folder="guides")
    lib(client, "POST", "/move", a, {"folder": "All workspaces/guides (2)", "to": b})
    lib(client, "POST", "/move", a, {"folder": "All workspaces/guides", "to": b, "clash": "number"})
    assert {"guides (2)/b.md", "guides (3)/a.md", "guides/z.md"} <= set(paths(client, b)) and paths(client, a) == []


def test_a_knowledge_base_that_one_workspace_does_not_use(client, requests):
    a, b = two(client)
    text(client, a, "a.md", "Lamps are 40 cm.", "All workspaces/lamps")
    lib(client, "PUT", "/knowledge", a, {"path": "All workspaces/lamps", "about": "About zebra lamps"})
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    client.call("PATCH", "/api/servers/knowledge", {"enabled": True})

    def told(workspace: str) -> bool:
        chat = client.call("POST", "/api/chats", {"model": "fake-good", "workspace_id": workspace})["id"]
        client.send(chat, "hello")
        return "About zebra lamps" in json.dumps(next(r for r in reversed(requests) if "hello" in json.dumps(r["messages"][-1])))

    assert told(a) and told(b)
    client.call("PATCH", f"/api/workspaces/{b}", {"knowledge_off": ["all workspaces/lamps", "own"]})
    assert told(a) and not told(b)
    lib(client, "PATCH", "/folders", a, {"path": "All workspaces/lamps", "to": "All workspaces/lights"})
    assert not told(b)
    assert {w["id"]: w["knowledge_off"] for w in client.call("GET", "/api/workspaces")["workspaces"]} == {a: [], b: ["All workspaces/lights"]}
    # Out of there it is an ordinary one again.
    lib(client, "POST", "/move", a, {"folder": "All workspaces/lights", "to": b})
    assert told(b) and not told(a)
    client.call("PATCH", f"/api/workspaces/{b}", {"knowledge_off": "x"}, 400)


def test_removing_a_workspace_can_share_its_library(client):
    a, b = two(client)
    text(client, b, "a.md", folder="guides")
    gone = text(client, b, "old.md")
    lib(client, "DELETE", f"/{gone['id']}", b)
    text(client, a, "x.md", folder="All workspaces/Work")
    client.call("DELETE", f"/api/workspaces/{b}", {"library": "shared"})
    now = lib(client, "GET", "", a)
    assert [i["path"] for i in now["items"]] == ["All workspaces/Work/x.md", "All workspaces/Work (2)/guides/a.md"] and now["deleted"][0]["path"] == "All workspaces/Work (2)/old.md"


def test_clashes_and_copies_in_the_page(page, client):  # noqa: F811
    a, b = two(client)
    text(client, a, "a.md", folder="guides")
    text(client, a, "b.md", folder="All workspaces/guides")
    lib(client, "PUT", "/knowledge", a, {"path": "All workspaces/guides", "about": "x"})
    page.reload()
    page.get_by_role("button", name="Library", exact=True).click()
    more = page.get_by_role("button", name="More for the folder guides")
    more.click()
    page.get_by_role("menuitem", name="Copy to All workspaces").click()
    ask = page.get_by_role("dialog", name="There is already a folder guides")
    page.screenshot(path=SHOTS / "shared-clash.png")
    ask.get_by_role("button", name="Keep both").click()
    expect(page.locator(".library-list > li").first).to_contain_text("2 items")
    more.click()
    page.get_by_role("menuitem", name="Move to All workspaces").click()
    ask.get_by_role("button", name="Merge").click()
    expect(more).to_have_count(0)
    assert sorted(paths(client, b)) == ["All workspaces/guides (2)/a.md", "All workspaces/guides/a.md", "All workspaces/guides/b.md"]
    page.locator(".library-list > li").first.get_by_role("button").first.click()
    page.locator(".library-list > li", has_text="Knowledge Base").first.get_by_role("button").first.click()
    page.get_by_role("switch", name="Use it in Home").click()
    expect(page.get_by_role("switch", name="Use it in Home")).not_to_be_checked()
    page.screenshot(path=SHOTS / "shared-base.png")
    assert client.call("GET", "/api/workspaces")["workspaces"][0]["knowledge_off"] == ["All workspaces/guides"]


def test_the_settings_of_a_workspace_and_removing_it(page, client):  # noqa: F811
    a, b = two(client)
    text(client, b, "a.md")
    text(client, b, "b.md", folder="All workspaces/guides")
    lib(client, "PUT", "/knowledge", b, {"path": "All workspaces/guides", "about": "x"})
    page.reload()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitemradio", name="Work").or_(page.get_by_role("menuitem", name="Work", exact=True)).first.click()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    box = page.get_by_role("dialog", name="Workspace")
    box.get_by_role("switch", name="guides").click()
    expect(box.get_by_role("switch", name="guides")).not_to_be_checked()
    assert {w["id"]: w["knowledge_off"] for w in client.call("GET", "/api/workspaces")["workspaces"]} == {a: [], b: ["All workspaces/guides"]}
    box.get_by_role("switch", name="guides").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "shared-settings.png")
    box.get_by_role("button", name="Delete this workspace…").click()
    ask = page.get_by_role("dialog", name="Delete Work?")
    ask.get_by_role("group", name="Library").get_by_role("radio", name="All workspaces").click()
    page.screenshot(path=SHOTS / "shared-remove.png")
    ask.get_by_role("button", name="Delete", exact=True).click()
    expect(ask).to_have_count(0)
    expect(page.locator(".workspace-button")).to_contain_text("Home")
    assert "All workspaces/Work/a.md" in paths(client, a)
