"""The user's own words for what plugins and MCP servers tell the model."""

from __future__ import annotations

import json

from server.texts import Texts, changes, merged
from server.tools import Tool

from .test_users import visitor
from .tool_helpers import add, config

CODE = """
async def run(wish):
    raise RuntimeError

def tools(given, settings):
    return [t for t in given if t["name"] != "gone" or settings["more"]]
"""


def plugin(client, tmp_path, prompt="Be brief.\nUse the lamp.\nSay please.", description="Turns a lamp on.", more=()):
    folder = tmp_path / "plugins" / "lamps"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.json").write_text(
        json.dumps(
            {
                "name": "Lamps",
                "prompt": prompt,
                "settings": [{"key": "more", "label": "More", "type": "switch", "default": True}],
                "tools": [
                    {
                        "name": n,
                        "description": description,
                        "parameters": {
                            "type": "object",
                            "properties": {"which": {"type": "string", "description": "Which lamp."}},
                        },
                    }
                    for n in ("switch_on", *more)
                ],
            }
        ),
        encoding="utf-8",
    )
    (folder / "plugin.py").write_text(CODE, encoding="utf-8")
    client.call("POST", "/api/plugins/reload")
    client.call("PATCH", "/api/plugins/lamps", {"enabled": True})


def rows(client, source="plugin-lamps"):
    return {t["key"]: t for t in client.call("GET", f"/api/texts/{source}")["texts"]}


def save(client, key, how, text="", source="plugin-lamps", **more):
    return {
        t["key"]: t
        for t in client.call("PUT", f"/api/texts/{source}", {"key": key, "how": how, "text": text}, **more)["texts"]
    }


def told(client, requests):
    requests.clear()
    client.send(client.new_chat(), "hello")
    body = requests[0]
    return body["messages"][0]["content"], {t["function"]["name"]: t["function"] for t in body.get("tools", [])}


def test_merging():
    base = "one\ntwo\nthree\nfour\nfive"
    assert (
        merged(base, base.replace("two", "TWO"), base.replace("five", "five\nsix"))
        == "one\nTWO\nthree\nfour\nfive\nsix"
    )
    assert merged(base, base.replace("two", "TWO"), base.replace("two", "zwei")) is None
    assert merged(base, base.replace("two", "TWO"), base.replace("three", "drei")) is None  # They touch.
    assert merged(base, base.replace("two", "TWO"), base.replace("two", "TWO")) == base.replace("two", "TWO")
    assert merged(base, base, base + "\nsix") == base + "\nsix"
    assert "-two" in changes(base, "one\nthree\nfour\nfive")


def test_the_tool_of_the_server_is_not_changed():
    texts = Texts(None)
    texts.own = {
        "s": {"tool/x/q": {"how": "replace", "text": "Mine"}, "tool/x/not_there": {"how": "replace", "text": "Mine"}}
    }
    schema = {"type": "object", "properties": {"q": {"type": "string", "description": "Its own"}, "any": True}}
    tool = Tool("s", "x", "Does it", schema)
    assert texts.tool(tool).schema == {
        "type": "object",
        "properties": {"q": {"type": "string", "description": "Mine"}, "any": True},
    }
    assert (
        schema["properties"]["q"]["description"] == "Its own"
        and texts.tool(Tool("other", "x", "", schema)).schema is schema
    )


def test_each_way_reaches_the_model(client, requests, tmp_path):
    plugin(client, tmp_path)
    found = rows(client)
    assert list(found) == ["prompt", "tool/switch_on", "tool/switch_on/which"] and not any(
        r["how"] for r in found.values()
    )
    save(client, "prompt", "before", "First this.")
    save(client, "tool/switch_on", "after", "Only at night.")
    save(client, "tool/switch_on/which", "replace", "Its number.")
    system, tools = told(client, requests)
    assert "First this.\n\nBe brief.\nUse the lamp." in system
    tool = next(t for n, t in tools.items() if n.endswith("switch_on"))
    assert tool["description"] == "Turns a lamp on.\n\nOnly at night." and tool["parameters"]["properties"][
        "which"
    ] == {"type": "string", "description": "Its number."}
    save(client, "prompt", "replace", "Only mine.")
    found = save(client, "prompt", "after", "Last this.")["prompt"]
    assert [e["text"] for e in found["earlier"]] == ["Only mine.", "First this."] and found["result"].endswith(
        "Say please.\n\nLast this."
    )
    found = save(client, "prompt", "")["prompt"]
    assert found["how"] == "" and found["result"] == found["original"] and found["earlier"][0]["text"] == "Last this."
    assert "Last this." not in told(client, requests)[0]
    listed = next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == "lamps")
    assert listed["texts"] == {"own": 2, "changed": 0}
    for body in (
        {"key": "prompt", "how": "around", "text": "x"},
        {"key": "prompt", "how": "replace", "text": " "},
        {"key": "name", "how": "replace", "text": "x"},
    ):
        client.call("PUT", "/api/texts/plugin-lamps", body, expect=400)
    client.call("GET", "/api/texts/nothing", expect=404)


def test_a_new_version_of_the_plugin(client, requests, tmp_path):
    plugin(client, tmp_path)
    save(client, "prompt", "replace", "Be brief.\nUse MY lamp.\nSay please.")
    save(client, "tool/switch_on", "before", "Careful.")
    plugin(client, tmp_path, prompt="Be brief.  \nUse the lamp.\r\nSay please.\n")  # Only spaces.
    assert client.call("GET", "/api/texts")["changed"] == []
    # Without a clash.
    plugin(
        client,
        tmp_path,
        prompt="Be brief.\nUse the lamp.\nSay please.\nThen\nswitch it off.",
        description="Turns one lamp on.",
    )
    found = rows(client)
    # The last line of the user's text stands beside the first new one, and that one is not theirs.
    assert (
        found["prompt"]["merged"] == "Be brief.\nUse MY lamp.\nSay please.\nThen\nswitch it off."
        and "+switch it off." in found["prompt"]["changes"]
    )
    assert (
        found["prompt"]["result"] == "Be brief.\nUse MY lamp.\nSay please."
        and found["tool/switch_on"]["result"] == "Careful.\n\nTurns one lamp on."
    )
    assert client.call("GET", "/api/texts")["changed"] == [
        {"source": "plugin-lamps", "name": "Lamps", "kind": "plugin", "count": 2}
    ]
    client.call("PUT", "/api/texts/plugin-lamps", {"key": "tool/switch_on", "seen": True})
    save(client, "prompt", "replace", found["prompt"]["merged"])
    assert client.call("GET", "/api/texts")["changed"] == [] and "changes" not in rows(client)["prompt"]
    # With one.
    plugin(client, tmp_path, prompt="Be brief.\nUse no lamp.\nSay please.")
    assert rows(client)["prompt"]["merged"] is None and rows(client)["prompt"]["changes"]
    # Off and on again, and a text that is no longer there.
    client.call("PATCH", "/api/plugins/lamps", {"enabled": False})
    plugin(client, tmp_path, prompt=None)
    found = rows(client)["prompt"]
    assert found["original"] is None and found["how"] == "replace" and "MY lamp" not in told(client, requests)[0]
    client.call("PUT", "/api/texts/plugin-lamps", {"key": "prompt", "how": "replace", "text": "x"}, expect=400)
    save(client, "prompt", "")
    assert "prompt" not in rows(client)


def test_an_mcp_server(client, requests):
    add(client, fake=config())
    client.wait_server("fake")
    assert rows(client, "fake")["notes"]["original"].startswith("Use echo")
    save(client, "notes", "replace", "My notes.", "fake")
    save(client, "tool/echo", "replace", "Say it again.", "fake")
    system, tools = told(client, requests)
    assert (
        '<server name="fake">\nMy notes.\n</server>' in system and tools["fake__echo"]["description"] == "Say it again."
    )
    server = client.servers()["fake"]
    assert server["texts"] == {"own": 2, "changed": 0}
    client.call("POST", "/api/servers/fake/restart")
    client.wait_server("fake")
    assert rows(client, "fake")["notes"]["text"] == "My notes." and client.call("GET", "/api/texts")["changed"] == []


def test_only_for_administrators(client, tmp_path):
    plugin(client, tmp_path)
    bob = visitor(client, "Bob")
    bob.call("GET", "/api/texts", expect=403)
    bob.call("GET", "/api/texts/plugin-lamps", expect=403)
    bob.call("PUT", "/api/texts/plugin-lamps", {"key": "prompt", "how": "replace", "text": "x"}, expect=403)
