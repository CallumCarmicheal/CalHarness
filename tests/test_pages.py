"""Pages of plugins, see server/pages.py. With a small plugin that has one for a chat and one for a workspace, and the one of Forge."""

from __future__ import annotations

import json

import pytest

from .test_plugins import forge, forged, reply_with, until  # noqa: F401
from .test_users import share, visitor

MANIFEST = {
    "name": "Pantry",
    "settings": [{"key": "jars", "label": "Jars", "type": "names", "default": ["Jam", "Salt"]}],
    "pages": [{"id": "jars", "label": "Jars", "of": "chat"}, {"id": "shelf", "label": "Shelf", "of": "workspace"}],
    "ui": {"script": "ui.js", "components": ["Jar"], "actions": [{"id": "cook", "label": "Cook"}]},
}
CODE = """
from server.plugins import Action, Element, Field, Page, Pressed, Result, Start

async def run(job):
    return Result(f"cooked {job.block.text}")

def page(view):
    if len(view.path) > 1 and view.path[1] != "lid":
        return None
    jars = view.settings["jars"]
    if not view.path:
        return Page("Pantry", body=[Field("switch", "full", "Only full ones", view.state.get("full", False)), Field("long", "note", "Note", view.state.get("note", "")),
            Element("rows", rows=[{"id": j, "title": j, "facts": {"Seen": view.state.get("seen", 0)}, "open": True, "actions": [Action("throw", "Throw away", danger=True), Action("ask", "Ask", off="" if view.ask is None else "x")]} for j in jars], empty="No jars")],
            actions=[Action("look", "Look"), Action("cook", "Cook"), Action("same", "Two of one name")])
    if view.path[0] not in jars:
        return None
    return Page(view.path[0], path=list(view.path), actions=[Action("throw", "Throw away"), Action("on", "Its lid")])

async def press_page(view, action):
    if action == "throw":
        gone = view.row or view.path[0]
        return Pressed(save={"jars": [j for j in view.settings["jars"] if j != gone]}, note=f"{gone} is gone")
    if action == "on":
        return Pressed(go=[*view.path, "lid"])
    if action == "look":
        return Pressed(state=lambda now: {"seen": now.get("seen", 0) + 1})
    if action == "ask":
        return Pressed(note="none" if view.ask is None else await view.ask("Say hello", "hello"))
    return Pressed([Start("cook", "soup", "Soup")])
"""


@pytest.fixture
def pantry(client, tmp_path):
    folder = tmp_path / "plugins" / "pantry"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(MANIFEST))
    (folder / "plugin.py").write_text(CODE)
    (folder / "ui.js").write_text("export default () => []")
    client.call("POST", "/api/plugins/reload", {})
    client.call("PATCH", "/api/plugins/pantry", {"enabled": True})
    return client


def rows(page):
    return next(e["rows"] for e in page["body"] if e["kind"] == "rows")


def test_a_page_its_steps_and_its_buttons(pantry):
    chat, message = reply_with(pantry, "Hello")
    url = f"/api/chats/{chat}/pages/pantry/jars"
    show = lambda *path, expect=None: pantry.call("GET", url + "?" + "&".join(f"path={p}" for p in path), expect=expect)  # noqa: E731
    press = lambda action, expect=202, **more: pantry.call(
        "POST", f"{url}/press", {"action": action, **more}, expect=expect
    )  # noqa: E731
    assert (
        next(p for p in pantry.call("GET", "/api/plugins")["plugins"] if p["id"] == "pantry")["pages"]
        == MANIFEST["pages"]
    )
    page = show()["page"]
    assert page["title"] == "Pantry" and rows(page)[0] == {
        "id": "Jam",
        "title": "Jam",
        "facts": {"Seen": 0},
        "open": True,
        "actions": [{"id": "throw", "label": "Throw away", "danger": True}, {"id": "ask", "label": "Ask"}],
    }
    # What is changed there stays, and only that.
    assert pantry.call("PATCH", url, {"state": {"full": True}})["page"]["body"][0]["value"] is True
    press("look")
    assert rows(press("look")["page"])[0]["facts"] == {"Seen": 2} and show()["page"]["body"][0]["value"] is True
    pantry.call("PATCH", url, {"state": {"full": "yes"}}, expect=400)
    pantry.call("PATCH", url, {"state": {"seen": 9}}, expect=400)  # That is no field.
    pantry.call("PATCH", url, {"state": {"note": "é" * 100_000}}, expect=413)
    # One step further, and back when it is gone.
    assert show("Salt")["page"]["path"] == ["Salt"] and show("Salt", "lid")["page"]["path"] == ["Salt", "lid"]
    for path, expect in ((["Oil"], 404), (["Salt", "top"], 404), (["x" * 201], 400), (["a"] * 9, 400)):
        show(*path, expect=expect)
    done = press("on", path=["Salt"])
    assert done["go"] == ["Salt", "lid"] and done["page"]["path"] == ["Salt", "lid"]
    done = press("throw", path=["Salt"])
    assert done["go"] == [] and [r["id"] for r in rows(done["page"])] == ["Jam"] and done["note"] == "Salt is gone"
    assert (
        "no such button" in press("throw", 400)["error"]
        and "no such button" in press("throw", 400, row="Salt")["error"]
        and "no such button" in press("look", 400, row="Jam")["error"]
    )
    assert press("ask", row="Jam")["note"]
    done = press("throw", row="Jam")
    assert next(e for e in done["page"]["body"] if e["kind"] == "rows") == {
        "kind": "rows",
        "rows": [],
        "empty": "No jars",
    }
    # What it starts goes below the last reply.
    assert press("cook")["started"][0]["tag"] == "pantry:soup-1"
    until(lambda: pantry.message(chat, message)["extras"][0]["status"] == "done")
    assert (
        press("cook", 202)
        and "finished reply"
        in pantry.call(
            "POST", f"/api/chats/{pantry.new_chat()}/pages/pantry/jars/press", {"action": "cook"}, expect=409
        )["error"]
    )
    pantry.call("GET", f"/api/chats/{chat}/pages/pantry/shelf", expect=404)  # That one is of a workspace.
    pantry.call("DELETE", f"/api/chats/{chat}")
    show(expect=404)


def test_a_page_of_a_workspace(pantry, tmp_path):
    home = next(w["id"] for w in pantry.call("GET", "/api/workspaces")["workspaces"] if w["owner"] is None)
    work = pantry.call("POST", "/api/workspaces", {"name": "Work"})["id"]
    url = lambda id: f"/api/workspaces/{id}/pages/pantry/shelf"  # noqa: E731
    pantry.call("PATCH", url(work), {"state": {"full": True}})
    assert [pantry.call("GET", url(id))["page"]["body"][0]["value"] for id in (home, work)] == [False, True]
    pantry.call("POST", f"{url(work)}/press", {"action": "cook"}, expect=409)
    assert pantry.call("POST", f"{url(work)}/press", {"action": "ask", "row": "Jam"}, expect=202)["note"] == "none"
    pantry.call("GET", "/api/workspaces/nothing/pages/pantry/shelf", expect=404)
    # Not when it is locked, not for others, and gone with the plugin.
    pantry.call("PUT", f"/api/workspaces/{work}/password", {"password": "a long password"})
    pantry.call("POST", f"/api/workspaces/{work}/lock", {})
    pantry.call("GET", url(work), expect=423)
    ann = visitor(pantry, "Ann")
    ann.call("GET", url(home), expect=404)
    share(pantry, "workspace", home, ann, "read")
    ann.call("GET", url(home))
    ann.call("PATCH", url(home), {"state": {"full": True}}, expect=403)
    ann.call("POST", f"{url(home)}/press", {"action": "look"}, expect=403)
    pantry.call("PATCH", "/api/plugins/pantry", {"enabled": False})
    pantry.call("GET", url(home), expect=404)


def test_a_temporary_chat_keeps_its_page(pantry):
    chat = pantry.call("POST", "/api/chats", {"temporary": True})["id"]
    url = f"/api/chats/{chat}/pages/pantry/jars"
    pantry.call("PATCH", url, {"state": {"full": True}})
    pantry.send(chat, "hello")
    pantry.call("POST", f"/api/chats/{chat}/keep")
    assert pantry.call("GET", url)["page"]["body"][0]["value"] is True


def test_the_saved_sets_of_forge(forged):  # noqa: F811
    given = [
        {
            "id": "s1",
            "name": "Weathers",
            "for": "Prompts",
            "sets": '{"title": "Night", "replace": {"morning": "night", "sun": ""}, "size": "3:2"}\n{"title": "Snow", "add": "snow"}',
        },
        {"id": "s2", "name": "Colours", "for": "Edits", "sets": '{"title": "Blue", "instruction": "Make it blue."}'},
        {"id": "s3", "name": "Broken", "for": "Prompts", "sets": "nothing"},
    ]
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"saved_sets": given}})
    chat = forged.new_chat()
    url = f"/api/chats/{chat}/pages/forge/sets"
    press = lambda action, expect=202, **more: forged.call(
        "POST", f"{url}/press", {"action": action, **more}, expect=expect
    )  # noqa: E731
    saved = lambda: next(p for p in forged.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")["values"][
        "saved_sets"
    ]  # noqa: E731
    page = forged.call("GET", url)["page"]
    assert [(r["title"], r["about"], r["facts"]) for r in rows(page)] == [
        ("Weathers", "Night, Snow", {"For": "Prompts", "Sets": 2}),
        ("Colours", "Blue", {"For": "Edits", "Sets": 1}),
        ("Broken", "", {"For": "Prompts", "Sets": 0}),
    ]
    page = forged.call("GET", f"{url}?path=s1")["page"]
    assert (
        page["path"] == ["Weathers"]
        and rows(page)[0]["about"] == "morning → night, without sun, size: 3:2"
        and page["actions"][0]["main"]
    )
    assert (
        "Generate with these sets (“Weathers”)" in (text := press("use", row="s1")["write"])
        and '"add": "snow"' in text
        and press("use", 400, row="s3")
    )
    assert "already" not in press("rename", row="s2", said="Weathers")["note"]  # Those are edits.
    assert "already" in press("rename", 400, row="s3", said="Weathers")["error"]
    done = press("take_out", path=["s1"], row="0")
    assert (
        [r["title"] for r in rows(done["page"])] == ["Snow"]
        and rows(done["page"])[0]["actions"][0]["off"]
        and saved()[0]["sets"] == '{"title": "Snow", "add": "snow"}'
    )
    done = press("delete", path=["s1"])
    assert done["go"] == [] and [s["id"] for s in saved()] == ["s2", "s3"]
    # Others can use them, and change nothing.
    ann = visitor(forged, "Ann", computer=True)
    share(forged, "chat", chat, ann, "interact")
    assert {a["id"]: bool(a.get("off")) for a in rows(ann.call("GET", url)["page"])[0]["actions"]} == {
        "use": False,
        "rename": True,
        "delete": True,
    }
    ann.call("POST", f"{url}/press", {"action": "delete", "row": "s2"}, expect=400)
