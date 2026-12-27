""""All workspaces": a folder of the Library that is there in every workspace of a user."""

from __future__ import annotations

import asyncio
from pathlib import Path

from server import users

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
