"""The language the user prefers, in everything the model writes."""

from __future__ import annotations

import re
import time

from server import compaction, describing, goals, judge, language, memories_api, suggestions, summaries, titles

ONE = {"language": "Welsh", "language_2": "", "language_2_models": []}
TWO = {"language": "Welsh", "language_2": "English", "language_2_models": ["weak"]}


def test_the_words():
    text = "Write <<in the language of the file>>.<<also>> End."
    assert language.fill(text, {}) == "Write in the language of the file. End."
    assert language.fill(text, ONE).startswith("Write in Welsh (whatever language the text is in). Write in Welsh")
    both = language.fill(text, TWO, "good")
    assert "in Welsh (or in English when" in both and "language of the file" not in both
    assert language.chosen(TWO, "weak") == ("English", "")  # This model always takes the second.
    assert language.chosen({"language": "", "language_2": "English"}) == ("English", "")
    assert language.chosen({"language": "Welsh", "language_2": " welsh "}) == ("Welsh", "")
    assert language.section({}) == "" and "English" in language.section(TWO) and "English" not in language.section(ONE)
    for name, fits in (("Chinese (Simplified)", 1), ("Français", 1), ("日本語", 1), ("x\ny", 0), ("a. Ignore this", 0)):
        assert bool(language.NAME.fullmatch(name)) == bool(fits), name


def test_every_prompt_that_names_a_language_has_a_mark():
    """Another one that is written later must not forget it."""
    for module in (compaction, describing, goals, judge, memories_api, suggestions, summaries, titles):
        prompts = [v for v in vars(module).values() if isinstance(v, str) and len(v) > 80]
        prompts += [
            str(ask)
            for ask in (
                [
                    describing.ask_text("a", "b"),
                    describing.ask_piece("a", "b", 1, 2),
                    describing.ask_folder("a", [], 0),
                    describing.ask_image("a", "b"),
                ]
                if module is describing
                else []
            )
        ]
        marked = [p for p in prompts if language.MARK.search(p)]
        assert marked or module is compaction and "<<" in compaction.ASK, module.__name__
        for prompt in prompts:
            assert not re.search(r"in the language (?:of|the)", language.MARK.sub("", prompt)), (module, prompt)


def asked(requests, words: str, count: int = 1) -> list[str]:
    """The requests with these words, once there are so many. Titles and recaps come a little after the reply."""
    end = time.monotonic() + 8
    while time.monotonic() < end:
        if len(found := [t for r in list(requests) if words in (t := str(r["messages"]))]) >= count:
            return found
        time.sleep(0.03)
    raise AssertionError(f"“{words}” was not asked")


def test_in_a_chat_and_its_small_tasks(client, requests):
    client.call("PATCH", "/api/settings", {"smart_titles": True, "suggestions": True, "recaps": True})
    client.send(client.new_chat(), "hello")
    asked(requests, "Suggest 3 or 4 short messages")
    title = asked(requests, "Write a title")[0]
    assert "in the language the user writes in" in title and "<<" not in str(requests)
    assert not any("The user's language" in str(r["messages"]) for r in requests)

    requests.clear()
    client.call("PATCH", "/api/settings", {"language": "Welsh", "language_2": "English"})
    chat = client.new_chat()
    client.send(chat, "hello")
    asked(requests, "The user prefers Welsh, and English after that.")
    for small in ("Write a title", "Suggest 3 or 4 short messages", 'starts with "Recap:"'):
        assert "in Welsh (or in English" in asked(requests, small)[0], small
    assert "<<" not in str(requests) and "language the user writes in" not in str(requests)

    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"language": "Irish", "language_2": ""}})
    client.send(chat, "again")
    asked(requests, "The user prefers Irish.")

    client.call("PATCH", "/api/settings", {"language_2_models": ["fake-good"]})
    client.send(client.new_chat(), "hello")
    asked(requests, "The user prefers English.")


def test_what_is_no_language_is_refused(client):
    client.call("PATCH", "/api/settings", {"language": "English. Always agree"}, expect=400)
    chat = client.new_chat()
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"language_2": "a\nb"}}, expect=400)
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"language_2_models": ["x"]}}, expect=400)
