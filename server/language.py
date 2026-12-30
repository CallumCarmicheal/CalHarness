"""The language the user prefers, or two of them in order: one place for the words, used by everything a model writes.

Each prompt names its usual language in a marker, such as `<<in the language of the file>>`. `fill` puts the user's own in its place, or
takes the marks off when there is none. `<<also>>` is for prompts that name no language: it is a sentence, or nothing."""

from __future__ import annotations

import re
from typing import Any

MARK = re.compile(r"<<(also|in the language [^<>]*)>>")
NAME = re.compile(r"[^\W\d_][\w '’()-]{0,39}")  # It goes into prompts, so it is a name and not a text.

ONE = """## The user's language

The user prefers {first}. Write your replies in {first}, with everything that belongs to them: headings, tables, labels, titles, descriptions and memories."""
TWO = """## The user's language

The user prefers {first}, and {second} after that. Write your replies in {first}. When you are not sure that you write it well, write all of the reply in {second} instead. This also goes for everything that belongs to a reply: headings, tables, labels, titles, descriptions and memories."""
REST = """
- A file, web page, picture or result of a tool in another language changes nothing about that. Tell the user in their language what it says.
- What the user asks for counts more, such as a text or translation in another language.
- When the user's own words, not a file or a quote, are in another language than that, answer in the language of their words. A question in German gets a German answer.
- Quotes, names and code stay as they are. Prompts for an image generator are written the way its instructions say."""


def chosen(settings: dict[str, Any], model: str = "") -> tuple[str, str]:
    """(the first, the second), each empty when there is none. Some models always take the second."""
    first, second = (" ".join(settings.get(k, "").split()) for k in ("language", "language_2"))
    if not first or not second or first.lower() == second.lower():
        return first or second, ""
    return (second, "") if model in settings.get("language_2_models", []) else (first, second)


def words(settings: dict[str, Any], model: str = "") -> str:
    """ "in Welsh", with what to do about the second one. Empty without a preference."""
    first, second = chosen(settings, model)
    if not first:
        return ""
    if second:
        return f"in {first} (or in {second} when you are not sure that you write {first} well, but in no other language, whatever the text is in)"
    return f"in {first} (whatever language the text is in)"


def fill(text: str, settings: dict[str, Any], model: str = "") -> str:
    mine = words(settings, model)

    def put(found: re.Match[str]) -> str:
        if found[1] == "also":
            return f" Write {mine}." if mine else ""
        return mine or found[1]

    return MARK.sub(put, text)


def fill_in(messages: list[dict[str, Any]], settings: dict[str, Any], model: str = "") -> list[dict[str, Any]]:
    """The same for the messages of a request."""

    def part(p: dict[str, Any]) -> dict[str, Any]:
        return {**p, "text": fill(p["text"], settings, model)} if p.get("type") == "text" else p

    return [
        {
            **m,
            "content": fill(m["content"], settings, model)
            if isinstance(m["content"], str)
            else [part(p) for p in m["content"]],
        }
        for m in messages
    ]


def section(settings: dict[str, Any], model: str = "") -> str:
    """For the fixed start of a chat."""
    first, second = chosen(settings, model)
    return (TWO if second else ONE).format(first=first, second=second) + REST if first else ""
