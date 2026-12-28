"""Tools, MCP servers and approvals, against tests/fake_mcp.py."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from server.builtin import list_images
from server.tools import NAME_LIMIT, Options, Tool, Toolbox, ToolError, api_names, cut, written_calls

from .conftest import path_of, text_of
from .tool_helpers import add, allow, config, fake_server, tool_parts, wait_part  # noqa: F401

# --- the loop -------------------------------------------------------------


def test_a_call_asks_first_then_runs(fake_server, requests):
    client, chat = fake_server, fake_server.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "hi"}', wait=False)
    part = wait_part(client, chat, reply, "approval")
    assert (part["server"], part["tool"], part["input"]) == (
        "fake",
        "echo",
        {"text": "hi"},
    )  # Even though it claims to be read-only.
    assert client.state(chat)["running"] and len(requests) == 1
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"})
    message = path_of(client.wait(chat))[-1]
    assert text_of(message) == "Tool said: echo: hi" and message["status"] == "done"
    part = tool_parts(message)[0]
    assert part["status"] == "done" and part["result"] == "echo: hi" and part["seconds"] >= 0
    sent = requests[-1]["messages"]
    assert [m["role"] for m in sent][-3:] == ["user", "assistant", "tool"]
    assert sent[-1]["tool_call_id"] == sent[-2]["tool_calls"][0]["id"] == part["call_id"]
    assert client.servers()["fake"]["tools"][1]["policy"] == "ask"  # Once means once.
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"}, expect=400)


def test_always_allow_covers_the_other_waiting_call(fake_server):
    client, chat = fake_server, fake_server.new_chat()
    reply = client.send(
        chat, 'call fake__echo {"text": "a"} ;; fake__echo {"text": "b"} >> fake__echo {"text": "c"}', wait=False
    )
    first = wait_part(client, chat, reply, "approval")
    wait_part(client, chat, reply, "approval", index=1)
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": first["call_id"], "decision": "always"})
    message = path_of(client.wait(chat))[-1]
    assert text_of(message) == "Tool said: echo: a | echo: b | echo: c"
    parts = tool_parts(message)
    assert [p["step"] for p in parts] == [1, 1, 2] and len({p["call_id"] for p in parts}) == 3


def test_each_step_extends_the_previous_request(fake_server, requests):
    client = fake_server
    allow(client, "echo")
    client.send(
        client.new_chat(), 'call fake__echo {"text": "a"} >> fake__echo {"text": "b"} >> fake__echo {"text": "c"}'
    )
    for before, after in zip(requests, requests[1:]):
        assert after["messages"][: len(before["messages"])] == before["messages"] and after["tools"] == before["tools"]
    assert len(requests) == 4


def test_deny_is_told_to_the_model(fake_server, requests):
    client, chat = fake_server, fake_server.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "hi"}', wait=False)
    part = wait_part(client, chat, reply, "approval")
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "deny"})
    message = path_of(client.wait(chat))[-1]
    assert tool_parts(message)[0]["status"] == "denied" and "did not allow" in requests[-1]["messages"][-1]["content"]


def test_deny_with_a_reason(fake_server, requests):
    client, chat = fake_server, fake_server.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "hi"}', wait=False)
    part = wait_part(client, chat, reply, "approval")
    body = {"call_id": part["call_id"], "decision": "deny"}
    client.call("POST", f"/api/chats/{chat}/approve", {**body, "reason": 5}, expect=400)
    client.call("POST", f"/api/chats/{chat}/approve", {**body, "reason": " use German "})
    client.wait(chat)
    assert requests[-1]["messages"][-1]["content"] == "The user did not allow this call. Their reason: use German"


def test_changed_arguments_run_and_the_model_is_told(fake_server, requests):
    client, chat = fake_server, fake_server.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "hi"}', wait=False)
    part = wait_part(client, chat, reply, "approval")
    body = {"call_id": part["call_id"], "decision": "once"}
    client.call("POST", f"/api/chats/{chat}/approve", {**body, "args": ["no"]}, expect=400)
    client.call("POST", f"/api/chats/{chat}/approve", {**body, "args": {"text": "bye"}})
    part = tool_parts(path_of(client.wait(chat))[-1])[0]
    assert (part["args"], part["input"], part["changed"], part["result"]) == (
        {"text": "hi"},
        {"text": "bye"},
        True,
        "echo: bye",
    )
    told = requests[-1]["messages"][-1]["content"]
    assert "changed the arguments" in told and '{"text": "bye"}' in told and told.endswith("echo: bye")


def test_always_allow_a_whole_server_keeps_blocked_tools_blocked(fake_server):
    client, chat = fake_server, fake_server.new_chat()
    client.call("PUT", "/api/permissions", {"server": "fake", "tool": "fail", "policy": "deny"})
    reply = client.send(
        chat, 'call fake__echo {"text": "a"} ;; fake__big {"length": 5} >> fake__echo {"text": "c"}', wait=False
    )
    first = wait_part(client, chat, reply, "approval")
    wait_part(client, chat, reply, "approval", index=1)
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": first["call_id"], "decision": "always_server"})
    assert [p["status"] for p in tool_parts(path_of(client.wait(chat))[-1])] == ["done"] * 3
    policies = {t["name"]: t["policy"] for t in client.servers()["fake"]["tools"]}
    assert policies.pop("fail") == "deny" and set(policies.values()) == {"allow"}


@pytest.mark.parametrize(
    "call, expected",
    [
        ('fake__echo {"text": ', "not valid JSON"),
        ("fake__echo [1]", "one JSON object"),
        ("nonsense__tool {}", "no tool called"),
        ('fake__echo {"wrong": 1}', "text"),
        ('fake__fail {"reason": "it broke"}', "it broke"),
    ],
)
def test_failures_go_back_to_the_model(fake_server, requests, call, expected):
    client = fake_server
    allow(client, "echo", "fail")
    chat = client.new_chat()
    message = client.message(chat, client.send(chat, f"call {call}"))
    part = tool_parts(message)[0]
    assert part["status"] == "error" and expected in part["result"] and message["status"] == "done"
    json.loads(requests[-1]["messages"][-2]["tool_calls"][0]["function"]["arguments"])  # Templates parse this.


def test_limits(fake_server):
    client = fake_server
    allow(client, "echo", "big", "slow")
    client.call("PATCH", "/api/settings", {"max_steps": 3, "tool_result_limit": 1000, "tool_timeout": 1})
    chat = client.new_chat()
    message = client.message(chat, client.send(chat, 'call loop fake__echo {"text": "x"}'))
    assert len(tool_parts(message)) == 3 and message["usage"]["finish_reason"] == "max_steps"
    part = tool_parts(client.message(chat, client.send(chat, 'call fake__big {"length": 5000}')))[0]
    assert part["full_length"] == 5000 and "first 1,000 of 5,000" in part["result"]
    part = tool_parts(client.message(chat, client.send(chat, 'call fake__slow {"seconds": 30}')))[0]
    assert part["status"] == "error" and "within 1 seconds" in part["result"]
    client.call("PATCH", "/api/settings", {"max_steps": 0}, expect=400)


def test_stop_cancels_a_running_tool(fake_server, tmp_path):
    client = fake_server
    allow(client, "slow", "echo")
    marker, chat = tmp_path / "marker", client.new_chat()
    reply = client.send(chat, "call fake__slow " + json.dumps({"seconds": 60, "marker": str(marker)}), wait=False)
    wait_part(client, chat, reply, "running")
    time.sleep(0.3)
    client.call("POST", f"/api/chats/{chat}/stop")
    message = client.message(chat, reply)
    assert message["status"] == "stopped" and tool_parts(message)[0]["status"] == "cancelled"
    deadline = time.time() + 5
    while not marker.exists() and time.time() < deadline:
        time.sleep(0.05)
    assert marker.read_text() == "cancelled"
    client.send(chat, 'call fake__echo {"text": "still here"}')
    assert "still here" in text_of(path_of(client.state(chat))[-1])


def test_approval_survives_reload_and_restart(start_app, requests):
    client = start_app()
    add(client, fake=config())
    client.wait_server("fake")
    chat = client.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "hi"}', wait=False)
    part = wait_part(client, chat, reply, "approval")
    # A fresh page gets the card from the first event.
    event = next(client.events(chat, lambda e: True))
    assert event["running"] == reply and tool_parts(event["messages"][-1])[0] == part
    client.served.stop()
    client = start_app()
    message = client.message(chat, reply)
    assert message["status"] == "interrupted" and tool_parts(message)[0]["status"] == "cancelled"
    # Continue goes on from the unfinished call without repeating anything.
    client.call("POST", f"/api/messages/{reply}/continue")
    message = path_of(client.wait(chat))[-1]
    assert message["id"] == reply and text_of(message).startswith("Tool said: This call was stopped")


def test_image_results(fake_server):
    client = fake_server
    allow(client, "picture")
    chat = client.new_chat()
    part = tool_parts(client.message(chat, client.send(chat, "call fake__picture {}")))[0]
    url = part["images"][0]
    image = client.http.get(url)
    assert (
        image.headers["content-type"] == "image/png" and image.content.startswith(b"\x89PNG") and url in part["result"]
    )
    for bad in ("..%2f..%2fchat.db", "../chat.db", "a.png"):
        assert client.http.get(f"/api/media/{bad}").status_code == 404


# --- what the model is told ------------------------------------------------


def test_prompt_has_rules_and_notes_only_with_tools(fake_server, requests):
    client = fake_server
    chat = client.new_chat()
    client.send(chat, "hello")
    system = requests[-1]["messages"][0]["content"]
    assert (
        "## Tools" in system
        and '<server name="fake">\nUse echo for repeating.' in system
        and system.count("</server>") == 1
    )
    names = [t["function"]["name"] for t in requests[-1]["tools"]]
    assert names == sorted(names) and "fake__get_secret" in names
    client.call("PATCH", "/api/servers/fake", {"notes": False})
    client.send(chat, "hello")
    assert "Use echo" not in str(requests[-1]["messages"])
    client.call("PATCH", f"/api/chats/{chat}", {"servers": []})
    client.send(chat, "hello")
    assert "tools" not in requests[-1] and requests[-1]["messages"][0]["role"] == "user"
    changed = path_of(client.state(chat))[-1]["usage"]["context_changed"]
    assert changed == ["Tool rules", "Tools"]


def test_never_allowed_tools_are_not_offered(fake_server, requests):
    client = fake_server
    client.call("PUT", "/api/permissions", {"server": "fake", "tool": "crash", "policy": "deny"})
    chat = client.new_chat()
    message = client.message(chat, client.send(chat, "call fake__crash {}"))
    assert "fake__crash" not in str(requests[-1]["tools"]) and "no tool called" in tool_parts(message)[0]["result"]


def test_on_demand_tools(fake_server, requests):
    client = fake_server
    client.call("PATCH", "/api/servers/fake", {"loading": "demand"})
    chat = client.new_chat()
    reply = client.send(
        chat,
        'call describe_tools {"names": ["fake__echo", "nope"]} >> use_tool {"name": "fake__echo", "arguments": {"text": "hi"}}',
        wait=False,
    )
    part = wait_part(client, chat, reply, "approval", index=1)
    assert (part["name"], part["server"], part["tool"], part["input"]) == ("use_tool", "fake", "echo", {"text": "hi"})
    assert [t["function"]["name"] for t in requests[-1]["tools"]] == ["describe_tools", "use_tool"]
    assert "- fake__echo: Repeat the text." in requests[-1]["messages"][0]["content"]
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"})
    parts = tool_parts(path_of(client.wait(chat))[-1])
    described, _ = json.JSONDecoder().raw_decode(parts[0]["result"])
    assert (
        described[0]["parameters"]["required"] == ["text"]
        and "error" in described[1]
        and parts[1]["result"] == "echo: hi"
    )
    assert requests[-1]["messages"][-2]["tool_calls"][0]["function"]["name"] == "use_tool"


ECHO = "<tool_call>\n<function=fake__echo>\n<parameter=text>\nhi\n</parameter>\n</function>\n</tool_call>"


def test_a_call_that_came_as_text_is_run(fake_server, requests):
    """Of a tool on demand that the model calls directly. The model server does not know it, so it takes the call for text."""
    client = fake_server
    client.call("PATCH", "/api/servers/fake", {"loading": "demand"})
    chat = client.new_chat()
    reply = client.send(chat, f"write out Let me look.\n\n{ECHO}", wait=False)
    part = wait_part(client, chat, reply, "approval")  # It asks as any other.
    assert (part["name"], part["server"], part["tool"], part["input"]) == ("fake__echo", "fake", "echo", {"text": "hi"})
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"})
    parts = path_of(client.wait(chat))[-1]["parts"]
    assert [p.get("text") or p.get("result") for p in parts if p["type"] != "reasoning"] == [
        "Let me look.",
        "echo: hi",
        "Tool said: echo: hi",
    ]
    # A tool there is not, and one that is shown as code, stay text.
    for text in (ECHO.replace("echo", "nothing"), f"```\n{ECHO}\n```"):
        message = client.message(chat, client.send(chat, f"write out {text}"))
        assert message["status"] == "done" and not tool_parts(message) and "<tool_call>" in str(message["parts"])


def test_which_written_calls_count():
    schema = {
        "type": "object",
        "properties": {"item": {"type": "string"}, "from_line": {"type": "integer"}, "items": {"type": "array"}},
    }
    box = Toolbox([(Stub("s", 2, schema=schema), Options(loading="demand"))], set(), 40000)
    one = lambda body, name="s__tool0": f"<tool_call>\n<function={name}>\n{body}\n</function>\n</tool_call>"  # noqa: E731
    first, second = (
        one("<parameter=item>\n71553\n</parameter>\n<parameter=from_line>\n1\n</parameter>"),
        one('<parameter=items>\n["a"]\n</parameter>', "s__tool1"),
    )
    text, calls = written_calls(f"Reading.\n{first}{second}\n", box)
    assert text == "Reading." and [(c["name"], json.loads(c["arguments"])) for c in calls] == [
        ("s__tool0", {"item": "71553", "from_line": 1}),
        ("s__tool1", {"items": ["a"]}),
    ]
    text, [call] = written_calls(
        '<tool_call>{"name": "use_tool", "arguments": {"name": "s__tool0", "arguments": {}}}</tool_call>', box
    )
    assert text == "" and call["name"] == "use_tool"
    assert (
        written_calls(one("<parameter=item>\na\nb <x> c\n</parameter>"), box)[1][0]["arguments"]
        == '{"item": "a\\nb <x> c"}'
    )
    for left in (
        f"{first} and so on",
        first[:-5],
        one("junk"),
        first + one("", "s__other"),
        "<tool_call>{broken}</tool_call>",
        "Only <tool_call> as a word.",
    ):
        assert written_calls(left, box) == (left, []), left


class Stub:
    def __init__(self, id, count, text="x", schema=None):
        self.id = self.title = id
        self._tools = [Tool(id, f"tool{i}", text, schema or {"type": "object"}) for i in range(count)]

    def tools(self):
        return self._tools

    def notes(self):
        return "n" * 5000


def test_large_servers_move_on_demand_first():
    small, large, kept = Stub("small", 3), Stub("large", 40, "y" * 300), Stub("kept", 40, "z" * 300)
    box = Toolbox([(small, Options()), (large, Options()), (kept, Options(loading="always"))], set(), 40000)
    assert "large" in box.on_demand and "kept" not in box.on_demand
    assert Toolbox([(small, Options()), (large, Options())], set(), 200000).on_demand == set()
    assert len(box.views[0].notes) == 2000 and [v.id for v in box.views] == ["kept", "large", "small"]


def test_api_names_are_short_unique_and_stable():
    tools = [
        Tool("My Server", "getThing", "", {}),
        Tool("my-server", "get_thing", "", {}),
        Tool("s", "n" * 90, "", {}),
        Tool("s", "日本", "", {}),
    ]
    names = api_names(tools)
    assert len(names) == 4 and list(names) == list(api_names(reversed(tools)))
    assert (
        all(len(n) <= NAME_LIMIT and n.isascii() and n == n.lower() for n in names) and "my_server__get_thing" in names
    )


def test_cut():
    assert cut("abc", 3) == ("abc", None) and cut("abcd", 3)[1] == 4


# --- the built-in image tool ----------------------------------------------


def test_list_images(tmp_path):
    top, outside = tmp_path / "Pics", tmp_path / "Pics private"
    (top / "Trip").mkdir(parents=True)
    outside.mkdir()
    for i, path in enumerate(
        [top / "old.jpg", top / "new.png", top / "Trip" / "a.webp", top / "notes.txt", outside / "x.png"]
    ):
        path.write_bytes(b"x")
        os.utime(path, (1000 + i, 1000 + i))
    seen = json.loads(list_images([str(top)], {}))
    assert (
        [Path(p).name for p in seen["images"]] == ["new.png", "old.jpg"]
        and seen["subfolders"] == ["Trip"]
        and "\\" not in seen["folder"]
    )
    assert json.loads(list_images([str(top)], {"include_subfolders": True}))["total"] == 3
    assert json.loads(list_images([str(top)], {"folder": "Trip"}))["total"] == 1
    page = json.loads(list_images([str(top)], {"limit": 1, "offset": 1}))
    assert len(page["images"]) == 1 and page["total"] == 2
    assert "allowed_folders" in list_images([str(top), str(outside)], {})
    for bad in (str(outside), "..", str(tmp_path), r"\\evil\share", "nothing"):
        with pytest.raises(ToolError):
            list_images([str(top)], {"folder": bad})
    with pytest.raises(ToolError):
        list_images([], {})


def test_image_tool_in_a_chat(client, tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "cat.png").write_bytes(b"x")
    client.call("PATCH", "/api/settings", {"image_folders": [str(tmp_path / "p")]})
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    chat = client.new_chat()
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})
    reply = client.send(chat, "call images__list_images {}", wait=False)
    part = wait_part(client, chat, reply, "approval")
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"})
    assert "p/cat.png" in text_of(path_of(client.wait(chat))[-1])


def test_a_tool_result_can_be_edited(fake_server, requests):
    client = fake_server
    allow(client, "echo")
    chat = client.new_chat()
    reply = client.send(chat, 'call fake__echo {"text": "wrong"}')
    at = next(i for i, p in enumerate(client.message(chat, reply)["parts"]) if p["type"] == "tool")
    edit = lambda text: client.call("PATCH", f"/api/messages/{reply}", {"texts": {str(at): text}})  # noqa: E731
    edit("right")
    edit("right again")
    part = client.message(chat, reply)["parts"][at]
    assert (part["result"], part["original"]) == ("right again", "echo: wrong")
    client.send(chat, "next")
    assert [m["content"] for m in requests[-1]["messages"] if m["role"] == "tool"] == ["right again"]
    edit("echo: wrong")
    assert "original" not in client.message(chat, reply)["parts"][at]


def test_turning_a_tool_on_again_brings_back_its_permission(fake_server):
    policy = lambda: {t["name"]: t["policy"] for t in fake_server.servers()["fake"]["tools"]}  # noqa: E731
    allow(fake_server, "echo")
    names = list(policy())
    put = lambda value: fake_server.call("PUT", "/api/permissions", {"server": "fake", "tools": names, "policy": value})  # noqa: E731
    put("deny")
    put("deny")  # A second time must not forget it.
    assert set(policy().values()) == {"deny"} and fake_server.servers()["fake"]["tokens"] == 0
    put("on")
    assert policy() == {**{n: "ask" for n in names}, "echo": "allow"}


def test_tools_of_one_chat(fake_server, requests):
    offered = lambda: [t["function"]["name"] for t in requests[-1].get("tools", [])]  # noqa: E731
    choose = lambda chat, policy, expect=None: fake_server.call(
        "PATCH", f"/api/chats/{chat}", {"overrides": {"tool_policy": policy}}, expect=expect
    )  # noqa: E731
    chat, other = fake_server.new_chat(), fake_server.new_chat()
    choose(chat, {"fake": {"echo": "deny"}})
    fake_server.send(chat, "hello")
    assert offered() and "fake__echo" not in offered()
    fake_server.send(other, "hello")
    assert "fake__echo" in offered()
    # Allowed here, while it is off for all others.
    fake_server.call("PUT", "/api/permissions", {"server": "fake", "tool": "echo", "policy": "deny"})
    choose(chat, {"fake": {"echo": "allow"}})
    fake_server.send(chat, 'call fake__echo {"text": "one"}')
    assert "fake__echo" in offered()
    fake_server.send(other, "hello")
    assert "fake__echo" not in offered()
    for wrong in ({"fake": "echo"}, {"fake": ["echo"]}, {"fake": {"echo": "on"}}):
        choose(chat, wrong, expect=400)
    assert choose(chat, None)["overrides"] == {}


def test_always_in_this_chat_only(fake_server):
    chat, other = fake_server.new_chat(), fake_server.new_chat()
    fake_server.send(chat, 'call fake__echo {"text": "one"}', wait=False)
    from .test_asking import answer, waiting

    part = waiting(fake_server, chat)
    answer(fake_server, chat, part, "always_chat")
    fake_server.wait(chat)
    assert fake_server.state(chat)["chat"]["overrides"] == {"tool_policy": {"fake": {"echo": "allow"}}}
    fake_server.send(chat, 'call fake__echo {"text": "two"}')  # Not asked any more.
    fake_server.send(other, 'call fake__echo {"text": "one"}', wait=False)
    answer(fake_server, other, waiting(fake_server, other), "deny")
    fake_server.wait(other)


def test_calls_and_thoughts_can_be_edited(fake_server, requests):
    allow(fake_server, "echo")
    chat = fake_server.new_chat()
    reply = fake_server.send(chat, 'call pondering fake__echo {"text": "one"}')
    edit = lambda expect=None, **texts: fake_server.call(
        "PATCH", f"/api/messages/{reply}", {"texts": texts["of"]}, expect=expect
    )  # noqa: E731
    parts = lambda: fake_server.message(chat, reply)["parts"]  # noqa: E731
    at = next(i for i, p in enumerate(parts()) if p["type"] == "tool")
    for bad in (
        {f"{at}:args": "nope"},
        {f"{at}:args": "[1]"},
        {"0:args": "{}"},
        {f"{at}:other": "{}"},
        {str(len(parts()) - 1): None},
        {f"{at}:args": None},
    ):
        edit(400, of=bad)
    edit(of={"0": "Another thought", f"{at}:args": '{"text": "two"}', str(at): "echo: two"})
    assert parts()[0]["text"] == "Another thought" and parts()[at]["args"] == {"text": "two"}
    for mode, there in (("all", True), ("reply", False), ("none", False)):
        fake_server.call("PATCH", "/api/settings", {"send_thoughts": mode})
        fake_server.send(chat, "next")
        sent = json.dumps(requests[-1]["messages"])
        assert "two" in sent and ("Another thought" in sent) == there
        other = fake_server.new_chat()
        fake_server.send(other, 'call pondering fake__echo {"text": "one"}')  # Between the calls of one reply.
        assert ("I should call the echo tool" in json.dumps(requests[-1]["messages"])) == (mode != "none")
    edit(of={"0": None, str(at): None})
    assert [p["type"] for p in parts()] == ["text"]
    fake_server.send(chat, "again")
    assert not any(m.get("tool_calls") for m in requests[-1]["messages"])
