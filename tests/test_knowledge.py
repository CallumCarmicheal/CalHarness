"""Knowledge Bases: folders of the Library that the model searches."""

from __future__ import annotations

import json

import pytest

from server import knowledge

from .conftest import path_of, text_of
from .test_asking import answer, asked, call, end
from .test_library import attach

LAMPS = (
    """# Lamps

About all lamps.

## Cleaning
Wipe the glass shade with vinegar.

### Brass
Never use vinegar on brass.

```
# not a heading
```

## Repairs
Change the fuse first.
"""
    + "\n\nMore about wiring." * 60
)


@pytest.fixture
def kb(client):
    for own in ("library", "knowledge"):
        client.call("PATCH", f"/api/servers/{own}", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    for name, text in (
        ("lamps.md", LAMPS),
        ("bread.md", '---\nname: Baking bread\ndescription: "How to bake"\n---\nKnead the dough. 毎日パンを焼く。'),
    ):
        client.call("POST", "/api/library", {"name": name, "folder": "house", "text": text})
    client.call("POST", "/api/library", {"name": "secret.md", "text": "vinegar, but not in the base"})
    return client


def does(client, chat, name, **args):
    client.send(chat, call(name, **args))
    part = next(p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool")
    return part["result"]


def names(request):
    return [t["function"]["name"] for t in request.get("tools", [])]


def test_sections_and_titles():
    assert [h for h, _, _ in knowledge.sections(LAMPS)] == ["Lamps", "Cleaning", "Brass", "Repairs"]
    assert (
        knowledge.title_of("a/b c.txt", "no heading\n## small") == "b c"
        and knowledge.title_of("a.md", LAMPS) == "Lamps"
    )
    assert knowledge.front("---\nname: 'x'\n---\nrest") == ({"name": "x"}, "rest") and knowledge.front("--- a") == (
        {},
        "--- a",
    )
    assert knowledge.sections("") == [] and max(map(len, knowledge._pieces("a" * 9000 + "\n\nb"))) <= 3700


def test_nothing_is_offered_until_a_folder_is_marked(kb, requests):
    chat = kb.new_chat()
    kb.send(chat, "hello")
    assert "knowledge__search" not in names(requests[-1]) and "Knowledge" not in json.dumps(requests[-1])
    kb.call("PUT", "/api/library/knowledge", {"path": "nowhere"}, expect=404)
    kb.call("PUT", "/api/library/knowledge", {"path": "House", "about": "Lamps and bread"})
    kb.send(chat, "again")
    system = requests[-1]["messages"][0]["content"]
    assert (
        "knowledge__search" in names(requests[-1])
        and "- house: Lamps and bread" in system
        and "Baking bread" not in system
    )
    kb.call("PUT", "/api/library/knowledge", {"path": "house", "listed": True})
    kb.send(chat, "and again")
    assert (
        "- Baking bread (id " in requests[-1]["messages"][0]["content"]
        and "How to bake" in requests[-1]["messages"][0]["content"]
    )
    # One chat can do without it.
    kb.call("PATCH", f"/api/chats/{chat}", {"overrides": {"knowledge_off": ["house"]}})
    kb.send(chat, "last")
    assert "knowledge__search" not in names(requests[-1])
    kb.call("PATCH", f"/api/chats/{chat}", {"overrides": {"knowledge_off": "house"}}, expect=400)


def test_searching(kb):
    kb.call("PUT", "/api/library/knowledge", {"path": "house"})
    chat = kb.new_chat()
    found = does(kb, chat, "knowledge__search", query="How do I clean brass with vinegar?")
    assert (
        found.startswith("Knowledge Base ")
        and ": Lamps (id " in found
        and 'section "Brass"]' in found
        and "section Brass" in found
        and "secret" not in found
        and "bread" not in found.lower()
    )
    assert "Baking bread" in does(kb, chat, "knowledge__search", query="パン")
    assert "Nothing in" in does(kb, chat, "knowledge__search", query="submarine")
    assert "no Knowledge Base called x" in does(kb, chat, "knowledge__search", query="brass", base="x")
    # It follows the Library: a change, a new place, a deleted item.
    lamps = next(i for i in kb.call("GET", "/api/library")["items"] if i["path"] == "house/lamps.md")["id"]
    kb.call("PATCH", f"/api/library/{lamps}", {"text": "# Lamps\nNow about submarines."})
    assert "submarines" in does(kb, chat, "knowledge__search", query="submarine")
    kb.call("PATCH", "/api/library/folders", {"path": "house", "to": "home/all"})
    assert kb.call("GET", "/api/library")["knowledge"][0]["path"] == "home/all" and "submarines" in does(
        kb, chat, "knowledge__search", query="submarine", base="all"
    )
    kb.call("DELETE", f"/api/library/{lamps}")
    assert "Nothing in" in does(kb, chat, "knowledge__search", query="submarine")
    # A chat that is not saved can read it too.
    ghost = kb.call("POST", "/api/chats", {"temporary": True})["id"]
    assert "Baking bread" in does(kb, ghost, "knowledge__search", query="kneading")


def test_opening_in_parts(kb, monkeypatch):
    monkeypatch.setattr(knowledge, "SHOWN", 900)  # The stand-in writes slowly.
    kb.call("PUT", "/api/library/knowledge", {"path": "house"})
    chat = kb.new_chat()
    first = does(kb, chat, "knowledge__open", article="Lamps")
    assert "Its sections: Cleaning; Brass; Repairs" in first and 900 < len(first) < 1300
    at = int(first.rsplit("use offset ", 1)[1].split(",")[0])
    assert "the rest of it:\n\n\nMore about" in does(kb, chat, "knowledge__open", article="lamps", offset=at)
    part = does(kb, chat, "knowledge__open", article="Lamps", section="cleaning")
    assert "Never use vinegar" in part and "fuse" not in part
    assert "There is no section 'x'" in does(kb, chat, "knowledge__open", article="Lamps", section="x")
    assert "no article 'secret.md'" in does(kb, chat, "knowledge__open", article="secret.md")
    # All of it, over the limit for results, but only when there is room. The stand-in has 8,192 tokens.
    kb.call("PATCH", "/api/settings", {"tool_result_limit": 1000})
    assert does(kb, kb.new_chat(), "knowledge__open", article="Lamps", full=True).count("More about wiring") == 60
    bread = next(i for i in kb.call("GET", "/api/library")["items"] if i["path"] == "house/bread.md")["id"]
    kb.call("PATCH", f"/api/library/{bread}", {"text": "word " * 5000})
    assert "there is only room for" in does(kb, kb.new_chat(), "knowledge__open", article="bread", full=True)


@pytest.mark.parametrize(
    "name, args",
    [
        ("write_item", {"path": "/house//new.md", "text": "x"}),
        ("write_item", {"path": "HOUSE\\lamps.md", "text": "x"}),
        ("edit_item", {"item": "house/lamps.md", "find": "fuse", "replace": "x"}),
        ("move_item", {"item": "secret.md", "to": "house/"}),
        ("move_item", {"item": "secret.md", "to": "house"}),
        ("move_item", {"item": "house", "to": "x"}),
    ],
)
def test_the_model_changes_it_only_with_a_yes(kb, name, args):
    kb.call("PUT", "/api/library/knowledge", {"path": "house"})
    before = [(i["path"], i["version"]) for i in kb.call("GET", "/api/library")["items"]]
    chat = kb.new_chat()
    part = asked(kb, chat, call(f"library__{name}", **args))
    assert "Knowledge Base house" in part["ask"]["text"] and part["ask"]["always"] is False
    answer(kb, chat, part, "deny")
    end(kb, chat)
    assert [(i["path"], i["version"]) for i in kb.call("GET", "/api/library")["items"]] == before
    assert "Written" in does(kb, chat, "library__write_item", path="other.md", text="x")  # Elsewhere nothing is asked.
