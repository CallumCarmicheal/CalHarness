"""Finding the cards of plugins in the text of a reply, and what stands there in place of their code."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from .chat import Message, one_line

# As in server/plugins.py: which block it is comes as a number.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`\n]*\n(.*?)^ {0,3}\1[`~]*[ \t]*$", re.M | re.S)


def wanted(message: Message, labels: set[str]) -> bool:
    """Whether a reply can have cards."""
    if message["role"] != "assistant" or message["status"] == "streaming" or not labels:
        return False
    return any(
        str(((p.get("data") or {}).get("show") or {}).get("label")).lower() in labels
        if p.get("type") == "tool"
        else p.get("type") == "text" and any(m[2].lower() in labels for m in FENCE.finditer(p["text"]))
        for p in message["parts"]
    )


def plain_markdown(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~&])", r"\\\1", one_line(text, 200))


def with_cards(text: str, part: int, cards: list[dict[str, Any]], sign: str) -> str:
    """The text of a reply with a line in place of each card's code."""
    mine, count = {c["block"]: c for c in cards if c["part"] == part}, -1

    def line(m: re.Match[str]) -> str:
        nonlocal count
        count += 1
        if not (card := mine.get(count)):
            return m[0]
        panel = card["panel"] or {"title": "This card", "about": card.get("error", "")}
        about = plain_markdown(panel.get("problem") or panel.get("about") or "")
        return f"[{sign} {plain_markdown(panel['title'])}](card:{quote(card['id'], safe='')})" + (
            f"  {about}" if about else ""
        )

    return FENCE.sub(line, text) if mine else text
